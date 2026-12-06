#!/bin/bash
# Verificação formal do árbitro de portas da RAM com o SymbiYosys (veja
# docs/pt-br/formal/formal.md). Precisa de ghdl, yosys, sby e do solver do
# engine (FORMAL_ENGINE), todos na imagem de toolchain do
# insper-riscv/Infra. Roda da raiz do repositório:
#   bash formal/ram_port_arbiter/run.sh
# As provas rodam lado a lado (veja formal/common.sh).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
readonly ROOT
readonly BLOCK=ram_port_arbiter
readonly SRC="${ROOT}/src/RAM/SoC/ram_port_arbiter.vhd"
readonly PROPS="${ROOT}/formal/ram_port_arbiter/props.sv"
readonly OUT="${ROOT}/build/formal_ram_port_arbiter"
fail=0
# shellcheck source=formal/common.sh
source "${ROOT}/formal/common.sh"

# netlist <vhdl> <nome>: o netlist e uma cópia que expõe os registradores do
# árbitro.
netlist() {
  local work="${OUT}/work_$2"
  mkdir -p "${work}"
  ghdl_run -a --std=08 --workdir="${work}" \
    "${ROOT}/src/common/src/utils_pkg.vhd" \
    "${ROOT}/src/common/src/config_pkg.vhd" "$1"
  ghdl_run --synth --std=08 --workdir="${work}" --out=verilog \
    ram_port_arbiter >"$2.v"
  cp "$2.v" "$2_dbg.v"
  expose "$2_dbg.v" owner:1 last_a a_write_q a_fresh_q b_fresh_q
  if ! grep -q 'assign dbg_owner = owner;' "$2_dbg.v"; then
    echo "the netlist has no register named owner:" \
      "the exposure did not apply"
    exit 1
  fi
}

main() {
  rm -rf "${OUT}"
  mkdir -p "${OUT}"
  cd "${OUT}"
  echo "ram_port_arbiter"
  netlist "${SRC}" arb

  # As provas mais longas começam primeiro.
  start prove arb_dbg.v bmc 40 "-DFAIRNESS -DN=${N:-9}" wait
  start prove arb_dbg.v bmc 40 "-DFAIRNESS -DN=${N_TIGHT:-8}" wait_tight
  start prove arb_dbg.v prove 8 '' safety
  start prove arb_dbg.v cover 30 '-DCOVER' cover

  # Mutantes do VHDL: cada defeito tem de fazer a prova de segurança falhar.
  export MUT_DEPTH=20
  local expr
  expr="s/o_b_ready   <= i_ready when owner = O_B else '0';/"
  expr+="o_b_ready   <= i_ready;/"
  start_mutant ready_to_both "${expr}"
  expr="s/if i_b_advance = '1' and i_ready = '1' then/"
  expr+="if i_a_advance = '1' and i_ready = '1' then/"
  start_mutant b_release_wrong "${expr}"
  expr="s/if i_a_advance = '1' and i_ready = '1' then/"
  expr+="if i_a_advance = '1' then/"
  start_mutant release_too_early "${expr}"
  expr="s/o_wren    <= i_a_wren when owner = O_A else '0';/"
  expr+="o_wren    <= i_a_wren;/"
  start_mutant write_from_idle "${expr}"
  expr='s/o_addr    <= i_a_addr when owner = O_A else i_b_addr;/'
  expr+='o_addr    <= i_a_addr;/'
  start_mutant owner_b_gets_a "${expr}"
  expr="s/o_a_rdata   <= i_rdata when a_fresh_q = '1' else a_data_q;/"
  expr+="o_a_rdata   <= i_rdata;/"
  start_mutant data_not_held "${expr}"
  expr="s/o_b_rdata_x <= i_rdata_x when b_fresh_q = '1' else b_line_q;/"
  expr+="o_b_rdata_x <= i_rdata_x;/"
  start_mutant line_not_held "${expr}"
  start_mutant data_not_kept "s/a_data_q <= i_rdata;/null;/"
  start_mutant write_takes_data \
    "s/a_fresh_q <= not a_write_q;/a_fresh_q <= '1';/"
  expr="s/o_b_rdata   <= i_rdata when b_fresh_q = '1' else b_data_q;/"
  expr+="o_b_rdata   <= i_rdata when owner = O_B else b_data_q;/"
  start_mutant data_before_end "${expr}"
  export MUT_DEPTH=40 MUT_DEFS='-DFAIRNESS'
  start_mutant a_always_first \
    "s/ and (i_b_rden = '0' or last_a = '0') then/ then/"
  wait

  expect "safety, unbounded (k-induction)" PASS safety
  expect "cover: every situation is reachable" PASS cover
  expect "a request is answered within N clocks (depth 40)" PASS wait
  expect "N - 1 clocks are not enough (the bound is tight)" FAIL wait_tight
  local m
  for m in ready_to_both b_release_wrong release_too_early \
    write_from_idle owner_b_gets_a data_not_held line_not_held \
    data_not_kept write_takes_data data_before_end a_always_first; do
    expect "mutant ${m} is caught" FAIL "mut_${m}"
  done

  finish "formal ram_port_arbiter" "build/formal_ram_port_arbiter"
}

main "$@"
