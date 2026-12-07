#!/bin/bash
# Verificação formal do adaptador de leitura direta da flash do MAX 10 com o
# SymbiYosys (veja docs/pt-br/formal/formal.md). Precisa de ghdl, yosys, sby e
# do solver do engine (FORMAL_ENGINE), todos na imagem de toolchain do
# insper-riscv/Infra. Roda da raiz do repositório:
#   bash formal/max10_xip/run.sh
# As provas são limitadas e rodam lado a lado (veja formal/common.sh). A
# janela tem 64 bytes a partir da palavra 8 de um espaço de dados de 6 bits de
# endereço. O ambiente é livre (requisição, wait, read data valid e read
# data), então a prova cobre qualquer comportamento da megafunção.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
readonly ROOT
readonly BLOCK=max10_xip
readonly SRC="${ROOT}/src/ROM/SoC/max10_xip.vhd"
readonly PROPS="${ROOT}/formal/max10_xip/props.sv"
readonly OUT="${ROOT}/build/formal_max10_xip"
fail=0
# shellcheck source=formal/common.sh
source "${ROOT}/formal/common.sh"

# netlist <vhdl> <nome>: o netlist.
netlist() {
  local work="${OUT}/work_$2"
  mkdir -p "${work}"
  ghdl_run -a --std=08 --workdir="${work}" \
    "${ROOT}/src/common/src/utils_pkg.vhd" \
    "${ROOT}/src/common/src/config_pkg.vhd" "$1"
  ghdl_run --synth --std=08 --workdir="${work}" --out=verilog \
    -gdata_addr_bits=6 -gwindow_bytes=64 -gbase_word=8 \
    max10_xip >"$2.v"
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
  prove "mut_$1.v" bmc "${MUT_DEPTH:-40}" "${MUT_DEFS:-}" "mut_$1"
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

  echo "max10_xip"
  netlist "${SRC}" xip

  start prove xip.v bmc 30 '-DSC_WORD' safety_word
  start prove xip.v bmc 30 '-DSC_LINE' safety_line
  start prove xip.v cover 30 '-DSC_WORD -DCOVER' cover_word
  start prove xip.v cover 30 '-DSC_LINE -DCOVER' cover_line

  # Mutantes do VHDL: cada defeito tem de fazer a prova do seu cenário
  # falhar.
  mutant WORD 30 base_ignored \
    "s/to_unsigned(base_word, data_addr_bits) + resize/resize/"
  expr="s/win_word := unsigned(i_addr(WINDOW_BITS - 1 downto 4)) \& \"00\";/"
  expr+="win_word := unsigned(i_addr(WINDOW_BITS - 1 downto 2));/"
  mutant LINE 30 line_unaligned "${expr}"
  mutant LINE 30 line_of_three "s/last_n   <= 3;/last_n   <= 2;/"
  mutant LINE 30 address_not_stepped \
    "s/addr_q <= addr_q + 1;/addr_q <= addr_q;/"
  mutant WORD 30 window_ignored "s/if rd_outw = '1' then/if false then/"
  expr="s/line_q(32 \* i + 31 downto 32 \* i) <= i_data_rdata;/"
  expr+="line_q(32 * (3 - i) + 31 downto 32 * (3 - i)) <= i_data_rdata;/"
  mutant LINE 30 words_swapped "${expr}"
  mutant WORD 30 read_not_held \
    "s/if i_data_wait = '0' then/if true then/"
  mutant LINE 30 ready_early \
    "s/if word_n = last_n then/if word_n = last_n or word_n = 1 then/"
  mutant WORD 30 ready_not_held "s/if i_advance = '1' then/if true then/"
  wait

  for sc in word line; do
    expect "scenario ${sc}: address, order, hold, window and data (bounded)" \
      PASS "safety_${sc}"
    expect "scenario ${sc}: cover" PASS "cover_${sc}"
  done
  for m in base_ignored line_unaligned line_of_three address_not_stepped \
    window_ignored words_swapped read_not_held ready_early \
    ready_not_held; do
    expect "mutant ${m} is caught" FAIL "mut_${m}"
  done

  finish "formal max10_xip" "build/formal_max10_xip"
}

main "$@"
