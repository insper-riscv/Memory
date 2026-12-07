#!/bin/bash
# Verificação formal do controlador da flash do usuário do MAX 10 com o
# SymbiYosys (veja docs/pt-br/formal/formal.md). Precisa de ghdl, yosys, sby e
# do solver do engine (FORMAL_ENGINE), todos na imagem de toolchain do
# insper-riscv/Infra. Roda da raiz do repositório:
#   bash formal/max10_flash/run.sh
# As provas são limitadas e rodam lado a lado (veja formal/common.sh). O
# ambiente é livre (barramento, wait request, read data valid e as palavras
# do CSR), então a prova cobre qualquer comportamento da megafunção.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
readonly ROOT
readonly BLOCK=max10_flash
readonly SRC="${ROOT}/src/ROM/SoC/max10_flash.vhd"
readonly PROPS="${ROOT}/formal/max10_flash/props.sv"
readonly OUT="${ROOT}/build/formal_max10_flash"
fail=0
# shellcheck source=formal/common.sh
source "${ROOT}/formal/common.sh"

# netlist <vhdl> <nome>: o netlist e uma cópia que expõe o write enable.
netlist() {
  local work="${OUT}/work_$2"
  mkdir -p "${work}"
  ghdl_run -a --std=08 --workdir="${work}" "$1"
  ghdl_run --synth --std=08 --workdir="${work}" --out=verilog \
    -gdata_addr_bits=4 max10_flash >"$2.v"
  cp "$2.v" "$2_dbg.v"
  expose "$2_dbg.v" wen
  if ! grep -q dbg_wen "$2_dbg.v"; then
    echo "the netlist has no register named wen: the exposure did not apply"
    exit 1
  fi
}

main() {
  rm -rf "${OUT}"
  mkdir -p "${OUT}"
  cd "${OUT}"
  local expr label m

  echo "max10_flash"
  netlist "${SRC}" ctrl

  start prove ctrl_dbg.v bmc 40 '' safety
  start prove ctrl_dbg.v cover 40 '-DCOVER' cover

  # Mutantes do VHDL: cada defeito tem de fazer a prova de segurança falhar.
  export MUT_DEPTH=40
  start_mutant write_without_enable \
    "s/accept := wen = '1';/accept := true;/"
  start_mutant erase_without_enable \
    "s/accept := wen = '1' and permit;/accept := permit;/"
  start_mutant erase_allowed_ignored \
    "s/ and erase_allowed(k - 1) = '1'//"
  start_mutant sector_below_allowed "s/if sec = k and/if sec <= k and/"
  start_mutant sector_above_allowed "s/if sec = k and/if sec >= k and/"
  expr="s/CTRL_ENABLE(31 downto 23) \& sector_q \& PAGE_NOT_SET/"
  expr+="CTRL_ENABLE(31 downto 23) \& sector_q \& x\"00000\"/"
  start_mutant page_erase_requested "${expr}"
  expr="s/                            err <= '1';\$/"
  expr+="                            err <= '1'; wen <= '1';/"
  start_mutant refusal_enables "${expr}"
  start_mutant disable_keeps_enable \
    "s/ctrl_q <= CTRL_DISABLE;\$/ctrl_q <= CTRL_ENABLE;/"
  start_mutant enable_unprotects_none \
    "s/ctrl_q <= CTRL_ENABLE;\$/ctrl_q <= CTRL_DISABLE;/"
  wait

  label="write guard, erase guard, control words and enable latch "
  label+="(bounded, 40 clocks)"
  expect "${label}" PASS safety
  expect \
    "cover: a write, an erase, an enable and a refusal are reachable" \
    PASS cover
  for m in write_without_enable erase_without_enable erase_allowed_ignored \
    sector_below_allowed sector_above_allowed page_erase_requested \
    refusal_enables disable_keeps_enable enable_unprotects_none; do
    expect "mutant ${m} is caught" FAIL "mut_${m}"
  done

  finish "formal max10_flash" "build/formal_max10_flash"
}

main "$@"
