#!/bin/bash
# Verificação formal do adaptador de leitura direta da flash serial com o
# SymbiYosys (veja docs/pt-br/formal/formal.md). Precisa de ghdl, yosys, sby e
# do solver do engine (FORMAL_ENGINE), todos na imagem de toolchain do
# insper-riscv/Infra. Roda da raiz do repositório:
#   bash formal/epcs_xip/run.sh
# As provas são limitadas e rodam lado a lado (veja formal/common.sh). A
# janela tem 64 bytes a partir do byte 128 do chip e o clock do SPI roda à
# metade do clock do sistema; a lógica não depende dos tamanhos. As
# propriedades estão só nos pinos do SPI: a instrução, o endereço e o
# tamanho de cada quadro que o adaptador envia e os dados que ele devolve
# (veja props.sv).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
readonly ROOT
readonly BLOCK=epcs_xip
readonly SRC="${ROOT}/src/ROM/SoC/epcs_xip.vhd"
readonly SPI_SRC="${ROOT}/src/ROM/SoC/epcs_spi.vhd"
readonly PROPS="${ROOT}/formal/epcs_xip/props.sv"
readonly OUT="${ROOT}/build/formal_epcs_xip"
fail=0
# shellcheck source=formal/common.sh
source "${ROOT}/formal/common.sh"

# netlist <vhdl> <nome> [fast_read]: o netlist do adaptador e do mestre SPI;
# o arquivo substitui o adaptador.
netlist() {
  local work="${OUT}/work_$2"
  mkdir -p "${work}"
  ghdl_run -a --std=08 --workdir="${work}" \
    "${ROOT}/src/common/src/utils_pkg.vhd" \
    "${ROOT}/src/common/src/config_pkg.vhd" \
    "${SPI_SRC}" "$1"
  ghdl_run --synth --std=08 --workdir="${work}" --out=verilog \
    -gwindow_bytes=64 -gchip_offset=128 -gclk_div=1 \
    -ggap_ticks=1 -gfast_read="${3:-false}" epcs_xip >"$2.v"
}

# mutant_run <nome> <sed>: como em formal/common.sh, com o cenário e a
# profundidade de que o mutante precisa.
mutant_run() {
  sed "$2" "${SRC}" >"${OUT}/mut_$1.vhd"
  if cmp -s "${SRC}" "${OUT}/mut_$1.vhd"; then
    echo "ERROR the edit of the mutant did not change the file" \
      >"${OUT}/mut_$1.res"
    return
  fi
  netlist "${OUT}/mut_$1.vhd" "mut_$1"
  prove "mut_$1.v" bmc "${MUT_DEPTH:-170}" "${MUT_DEFS:-}" "mut_$1"
}

# mutant <cenário> <profundidade> <nome> <sed>: um mutante do cenário dado.
mutant() {
  MUT_DEFS="-DSC_$1" MUT_DEPTH="$2" start_mutant "$3" "$4"
}

main() {
  rm -rf "${OUT}"
  mkdir -p "${OUT}"
  cd "${OUT}"
  local expr sc m

  echo "epcs_xip"
  netlist "${SRC}" xip
  netlist "${SRC}" fast true

  # Uma prova por cenário (veja props.sv): a palavra e a linha, cada uma
  # funda o bastante para chegar ao fim do seu quadro.
  export FORMAL_TIMEOUT="${FORMAL_TIMEOUT:-1500}"
  start prove xip.v bmc 170 '-DSC_WORD' safety_word
  start prove xip.v bmc 380 '-DSC_LINE' safety_line
  start prove fast.v bmc 190 '-DSC_WORD -DFAST' safety_fast
  start prove xip.v cover 170 '-DSC_WORD -DCOVER' cover_word
  start prove xip.v cover 380 '-DSC_LINE -DCOVER' cover_line

  # Mutantes do VHDL: cada defeito tem de fazer a prova do seu cenário
  # falhar.
  expr="s/spi_op   <= OP_FAST_READ when fast_read else OP_READ;/"
  expr+="spi_op <= \"110\";/"
  mutant WORD 170 write_instruction "${expr}"
  mutant WORD 170 offset_ignored \
    "s/to_unsigned(chip_offset, 24) + resize/resize/"
  expr="s/rd_addr := unsigned(i_addr(31 downto 2)) \& \"00\";/"
  expr+="rd_addr := unsigned(i_addr);/"
  mutant WORD 170 word_unaligned "${expr}"
  expr="s/rd_addr := unsigned(i_addr(31 downto 4)) \& \"0000\";/"
  expr+="rd_addr := unsigned(i_addr);/"
  mutant LINE 380 line_unaligned "${expr}"
  mutant WORD 170 word_length_wrong \
    "s/to_unsigned(4, 9)/to_unsigned(8, 9)/"
  mutant LINE 380 line_length_wrong \
    "s/to_unsigned(16, 9)/to_unsigned(12, 9)/"
  mutant WORD 170 window_ignored "s/if rd_outw = '1' then/if false then/"
  expr="s/line_q(8 \* i + 7 downto 8 \* i) <= rx_data;/"
  expr+="line_q(8 * (4 * (i \/ 4) + 3 - i mod 4) + 7 downto "
  expr+="8 * (4 * (i \/ 4) + 3 - i mod 4)) <= rx_data;/"
  mutant WORD 170 bytes_swapped "${expr}"
  mutant WORD 170 ready_before_frame \
    "s/if spi_done = '1' then/if rx_v = '1' then/"
  mutant WORD 170 ready_not_held "s/if i_advance = '1' then/if true then/"
  wait

  for sc in word line; do
    expect "scenario ${sc}: instruction, address, frame length, data and \
window (bounded)" PASS "safety_${sc}"
    expect "scenario ${sc}: cover" PASS "cover_${sc}"
  done
  expect "scenario word with FAST_READ: instruction, dummy byte, address, \
data (bounded)" PASS safety_fast
  for m in write_instruction offset_ignored word_unaligned line_unaligned \
    word_length_wrong line_length_wrong window_ignored bytes_swapped \
    ready_before_frame ready_not_held; do
    expect "mutant ${m} is caught" FAIL "mut_${m}"
  done

  finish "formal epcs_xip" "build/formal_epcs_xip"
}

main "$@"
