#!/usr/bin/env bash
# Formal verification of the RAM port arbiter with SymbiYosys (see docs/pt-br/formal/formal.md). Needs ghdl, yosys,
# sby and the solver of the engine (FORMAL_ENGINE), all in insper-riscv/Infra's toolchain image. Run from the
# root of the repository:  bash formal/ram_port_arbiter/run.sh
# The proofs run side by side (see formal/common.sh).
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
block=ram_port_arbiter
src="$root/src/RAM/SoC/ram_port_arbiter.vhd"
props="$root/formal/ram_port_arbiter/props.sv"
out="$root/build/formal_ram_port_arbiter"
rm -rf "$out"; mkdir -p "$out"; cd "$out"

fail=0
# shellcheck source=formal/common.sh
source "$root/formal/common.sh"

netlist() {  # <vhdl> <name>: the netlist and a copy that exposes the registers of the arbiter
  local work="$out/work_$2"; mkdir -p "$work"
  ghdl_run -a --std=08 --workdir="$work" "$root/src/common/src/utils_pkg.vhd" "$root/src/common/src/config_pkg.vhd" "$1"
  ghdl_run --synth --std=08 --workdir="$work" --out=verilog ram_port_arbiter > "$2.v"
  cp "$2.v" "$2_dbg.v"
  expose "$2_dbg.v" owner:1 last_a a_write_q a_fresh_q b_fresh_q
  grep -q 'assign dbg_owner = owner;' "$2_dbg.v" || { echo "the netlist has no register named owner: the exposure did not apply"; exit 1; }
}

echo "ram_port_arbiter"
netlist "$src" arb

# The longest proofs start first.
start prove arb_dbg.v bmc   40 "-DFAIRNESS -DN=${N:-9}" wait
start prove arb_dbg.v bmc   40 "-DFAIRNESS -DN=${N_TIGHT:-8}" wait_tight
start prove arb_dbg.v prove 8  ''                     safety
start prove arb_dbg.v cover 30 '-DCOVER'               cover

# Mutants of the VHDL: each defect must make the safety proof fail.
export MUT_DEPTH=20
start_mutant ready_to_both      "s/o_b_ready   <= i_ready when owner = O_B else '0';/o_b_ready   <= i_ready;/"
start_mutant b_release_wrong    "s/if i_b_advance = '1' and i_ready = '1' then/if i_a_advance = '1' and i_ready = '1' then/"
start_mutant release_too_early  "s/if i_a_advance = '1' and i_ready = '1' then/if i_a_advance = '1' then/"
start_mutant write_from_idle    "s/o_wren    <= i_a_wren when owner = O_A else '0';/o_wren    <= i_a_wren;/"
start_mutant owner_b_gets_a     "s/o_addr    <= i_a_addr when owner = O_A else i_b_addr;/o_addr    <= i_a_addr;/"
start_mutant data_not_held      "s/o_a_rdata   <= i_rdata when a_fresh_q = '1' else a_data_q;/o_a_rdata   <= i_rdata;/"
start_mutant line_not_held      "s/o_b_rdata_x <= i_rdata_x when b_fresh_q = '1' else b_line_q;/o_b_rdata_x <= i_rdata_x;/"
start_mutant data_not_kept      "s/a_data_q <= i_rdata;/null;/"
start_mutant write_takes_data   "s/a_fresh_q <= not a_write_q;/a_fresh_q <= '1';/"
start_mutant data_before_end    "s/o_b_rdata   <= i_rdata when b_fresh_q = '1' else b_data_q;/o_b_rdata   <= i_rdata when owner = O_B else b_data_q;/"
export MUT_DEPTH=40 MUT_DEFS='-DFAIRNESS'
start_mutant a_always_first     "s/ and (i_b_rden = '0' or last_a = '0') then/ then/"
wait

expect "safety, unbounded (k-induction)"                    PASS safety
expect "cover: every situation is reachable"                 PASS cover
expect "a request is answered within N clocks (depth 40)"    PASS wait
expect "N - 1 clocks are not enough (the bound is tight)"    FAIL wait_tight
for m in ready_to_both b_release_wrong release_too_early write_from_idle owner_b_gets_a data_not_held line_not_held \
  data_not_kept write_takes_data data_before_end a_always_first; do
  expect "mutant $m is caught" FAIL "mut_$m"
done

[ "$fail" -eq 0 ] && echo "formal ram_port_arbiter: all expectations met" || { echo "formal ram_port_arbiter: FAILED (logs in build/formal_ram_port_arbiter)"; exit 1; }
