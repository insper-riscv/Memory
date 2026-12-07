#!/bin/bash
# Verificação formal do controlador de acesso do usuário à EPCS com o
# SymbiYosys (veja docs/pt-br/formal/formal.md). Precisa de ghdl, yosys, sby e
# do solver do engine (FORMAL_ENGINE), todos na imagem de toolchain do
# insper-riscv/Infra. Roda da raiz do repositório:
#   bash formal/epcs_ctrl/run.sh
# As provas são limitadas e rodam lado a lado (veja formal/common.sh). O chip
# tem 128 KB (dois setores de 64 KB) com a região do usuário a partir de
# 64 KB, e o clock do SPI roda à metade do clock do sistema; a lógica não
# depende dos tamanhos. As propriedades estão só nos pinos do SPI: a
# instrução, o endereço e os dados de cada quadro que o controlador envia
# (veja props.sv).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
readonly ROOT
readonly BLOCK=epcs_ctrl
readonly CMD_SRC="${ROOT}/src/ROM/SoC/epcs_cmd.vhd"
readonly SPI_SRC="${ROOT}/src/ROM/SoC/epcs_spi.vhd"
readonly TOP_SRC="${ROOT}/src/ROM/SoC/epcs_ctrl.vhd"
readonly SRC="${CMD_SRC}"
readonly PROPS="${ROOT}/formal/epcs_ctrl/props.sv"
readonly OUT="${ROOT}/build/formal_epcs_ctrl"
# O engine bitwuzla alcança os objetivos de cover mas nunca termina de
# escrever o trace do último (profundidade 97 e 118), então pula
# exatamente estas tags. O yices fecha as duas (134 s e 320 s sozinho), e o
# formal/aggregate.sh ainda exige uma resposta de algum engine para cada
# uma. Nos runners self-hosted, com as outras provas do job rodando ao
# lado, o yices precisou de 1222 s para o cover_se e não fechou o cover_pp
# em 1500 s (NO ANSWER no aggregate), então o limite deste bloco é 3000 s.
readonly BITWUZLA_SLOW=" cover_se cover_pp "
fail=0
# shellcheck source=formal/common.sh
source "${ROOT}/formal/common.sh"

# netlist <vhdl> <nome>: o netlist; o arquivo substitui o epcs_cmd, ou o
# epcs_spi quando MUT_KIND é spi.
netlist() {
  local work="${OUT}/work_$2" cmd="${CMD_SRC}" spi="${SPI_SRC}"
  mkdir -p "${work}"
  if [ "${MUT_KIND:-cmd}" = spi ]; then spi="$1"; else cmd="$1"; fi
  ghdl_run -a --std=08 --workdir="${work}" "${spi}" "${cmd}" "${TOP_SRC}"
  ghdl_run --synth --std=08 --workdir="${work}" --out=verilog \
    -gsize_bytes=131072 -guser_base=65536 -gclk_div=1 -ggap_ticks=1 \
    epcs_ctrl >"$2.v"
}

# mutant_run <nome> <sed>: como em formal/common.sh, mas o arquivo mutado é
# o de MUT_KIND.
mutant_run() {
  local file="${CMD_SRC}"
  if [ "${MUT_KIND:-cmd}" = spi ]; then file="${SPI_SRC}"; fi
  sed "$2" "${file}" >"${OUT}/mut_$1.vhd"
  if cmp -s "${file}" "${OUT}/mut_$1.vhd"; then
    echo "ERROR the edit of the mutant did not change the file" \
      >"${OUT}/mut_$1.res"
    return
  fi
  netlist "${OUT}/mut_$1.vhd" "mut_$1"
  prove "mut_$1.v" bmc "${MUT_DEPTH:-30}" "${MUT_DEFS:-}" "mut_$1"
}

# mutant <tipo> <cenário> <profundidade> <nome> <sed>: um mutante do tipo e
# do cenário dados.
mutant() {
  MUT_KIND="$1" MUT_DEFS="-DSC_$2" MUT_DEPTH="$3" start_mutant "$4" "$5"
}

main() {
  rm -rf "${OUT}"
  mkdir -p "${OUT}"
  cd "${OUT}"
  local expr label sc m

  echo "epcs_ctrl"
  netlist "${CMD_SRC}" ctrl

  # Uma prova por cenário (veja props.sv): o erase e o program, cada um
  # fundo o bastante para chegar ao fim do seu quadro.
  export FORMAL_TIMEOUT="${FORMAL_TIMEOUT:-3000}"
  start prove ctrl.v bmc 120 '-DSC_SE' safety_se
  start prove ctrl.v cover 120 '-DSC_SE -DCOVER' cover_se
  start prove ctrl.v bmc 150 '-DSC_PP' safety_pp
  start prove ctrl.v cover 150 '-DSC_PP -DCOVER' cover_pp

  # Mutantes do VHDL: cada defeito tem de fazer a prova de segurança do seu
  # cenário falhar.
  mutant cmd SE 120 se_without_wren_frame \
    "s/if link_op = LINK_WREN then/if true then/"
  expr="s/accept := wel = '1' and sector_a >= user_base/"
  expr+="accept := sector_a >= user_base/"
  mutant cmd SE 120 se_without_latch "${expr}"
  mutant cmd SE 120 se_below_user_region \
    "s/sector_a >= user_base and a < size_bytes/a < size_bytes/"
  mutant cmd SE 120 se_unaligned \
    "s/link_addr <= std_logic_vector(to_unsigned(sector_a, 24));/null;/"
  mutant cmd SE 120 se_past_the_chip \
    "s/sector_a >= user_base and a < size_bytes/sector_a >= user_base/"
  expr="s/accept := wel = '1' and n >= 1 and n <= PAGE_BYTES/"
  expr+="accept := n >= 1 and n <= PAGE_BYTES/"
  mutant cmd PP 150 pp_without_latch "${expr}"
  mutant cmd PP 150 pp_below_user_region \
    "s/PAGE_BYTES and a >= user_base/PAGE_BYTES and a >= 0/"
  mutant cmd PP 150 pp_crosses_the_page \
    "s/ and (a mod PAGE_BYTES) + n <= PAGE_BYTES//"
  mutant cmd PP 150 pp_past_the_chip \
    "s/ + n <= PAGE_BYTES and a + n <= size_bytes;/ + n <= PAGE_BYTES;/"
  expr="s/accept := wel = '1' and n >= 1 and n <= PAGE_BYTES/"
  expr+="accept := wel = '1' and n <= PAGE_BYTES/"
  mutant cmd PP 150 pp_empty "${expr}"
  expr="s/constant INS_SE        : std_logic_vector(7 downto 0) := "
  expr+="x\"D8\";/"
  expr+="constant INS_SE        : std_logic_vector(7 downto 0) := "
  expr+="x\"C7\";/"
  mutant spi SE 120 bulk_erase_instruction "${expr}"
  expr="s/constant INS_PP        : std_logic_vector(7 downto 0) := "
  expr+="x\"02\";/"
  expr+="constant INS_PP        : std_logic_vector(7 downto 0) := "
  expr+="x\"01\";/"
  mutant spi PP 150 status_write_instruction "${expr}"
  mutant spi SE 120 address_order_swapped \
    "s/return a(23 downto 16);/return a(7 downto 0);/"
  wait

  for sc in se pp; do
    label="scenario ${sc}: instructions, WREN before PP and SE, region, "
    label+="alignment, frame length (bounded)"
    expect "${label}" PASS "safety_${sc}"
    expect "scenario ${sc}: cover" PASS "cover_${sc}"
  done
  for m in se_without_wren_frame se_without_latch se_below_user_region \
    se_unaligned se_past_the_chip pp_without_latch pp_below_user_region \
    pp_crosses_the_page pp_past_the_chip pp_empty bulk_erase_instruction \
    status_write_instruction address_order_swapped; do
    expect "mutant ${m} is caught" FAIL "mut_${m}"
  done

  finish "formal epcs_ctrl" "build/formal_epcs_ctrl"
}

main "$@"
