#!/bin/bash
# Verificação formal do árbitro da flash com o SymbiYosys (veja
# docs/pt-br/formal/formal.md). Precisa de ghdl, yosys, sby e do solver do
# engine (FORMAL_ENGINE), todos na imagem de toolchain do
# insper-riscv/Infra. Roda da raiz do repositório:
#   bash formal/flash_arbiter/run.sh
# As provas rodam lado a lado (veja formal/common.sh).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
readonly ROOT
readonly BLOCK=flash_arbiter
readonly SRC="${ROOT}/src/cache/SoC/flash_arbiter.vhd"
readonly PROPS="${ROOT}/formal/flash_arbiter/props.sv"
readonly OUT="${ROOT}/build/formal_flash_arbiter"
fail=0
# shellcheck source=formal/common.sh
source "${ROOT}/formal/common.sh"

# netlist <vhdl> <nome>: o netlist e uma cópia que expõe o dono e o último
# mestre atendido.
netlist() {
  local work="${OUT}/work_$2"
  mkdir -p "${work}"
  ghdl_run -a --std=08 --workdir="${work}" \
    "${ROOT}/src/common/src/utils_pkg.vhd" \
    "${ROOT}/src/common/src/config_pkg.vhd" "$1"
  ghdl_run --synth --std=08 --workdir="${work}" --out=verilog \
    flash_arbiter >"$2.v"
  cp "$2.v" "$2_dbg.v"
  expose "$2_dbg.v" owner:1 last_a
  if ! grep -q dbg_owner "$2_dbg.v"; then
    echo "the netlist has no register named owner: the exposure did not apply"
    exit 1
  fi
}

main() {
  rm -rf "${OUT}"
  mkdir -p "${OUT}"
  cd "${OUT}"
  echo "flash_arbiter"
  netlist "${SRC}" arb

  # As provas mais longas começam primeiro.
  start prove arb_dbg.v bmc 40 "-DFAIRNESS -DN=${N:-6}" wait
  start prove arb_dbg.v bmc 40 "-DFAIRNESS -DN=${N_TIGHT:-5}" wait_tight
  start prove arb_dbg.v prove 8 '' safety
  start prove arb_dbg.v cover 30 '-DCOVER' cover

  # Mutantes do VHDL: cada defeito tem de fazer uma prova falhar.
  export MUT_DEPTH=40 MUT_DEFS='-DFAIRNESS'
  local expr
  expr="s/if i_a_rden = '1' and (i_b_rden = '0' or last_a = '0') then/"
  expr+="if i_a_rden = '1' then/"
  start_mutant a_always_first "${expr}"
  expr="s/o_b_ready   <= i_ready when owner = O_B else '0';/"
  expr+="o_b_ready   <= i_ready;/"
  start_mutant ready_to_both "${expr}"
  expr="s/if i_b_advance = '1' and i_ready = '1' then/"
  expr+="if i_a_advance = '1' and i_ready = '1' then/"
  start_mutant b_release_wrong "${expr}"
  expr="s/o_addr[[:space:]]*<= i_a_addr[[:space:]]*when owner = O_A "
  expr+="else i_b_addr;/o_addr <= i_a_addr;/"
  start_mutant owner_b_gets_a "${expr}"
  start_mutant data_swapped \
    "s/o_b_rdata   <= i_rdata;/o_b_rdata   <= not i_rdata;/"
  expr="/i_b_rden[[:space:]]*when owner = O_B else\$/{N;s/.*/"
  expr+="                 i_b_rden;/}"
  start_mutant rden_without_owner "${expr}"
  wait

  expect "safety, unbounded (k-induction)" PASS safety
  expect "cover: every situation is reachable" PASS cover
  expect "a request is answered within N clocks (depth 40)" PASS wait
  expect "N - 1 clocks are not enough (the bound is tight)" FAIL wait_tight
  local m
  for m in a_always_first ready_to_both b_release_wrong owner_b_gets_a \
    data_swapped rden_without_owner; do
    expect "mutant ${m} is caught" FAIL "mut_${m}"
  done
  finish "formal flash_arbiter" "build/formal_flash_arbiter"
}

main "$@"
