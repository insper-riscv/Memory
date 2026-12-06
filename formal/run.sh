#!/usr/bin/env bash
# Formal verification of the SDRAM arbiter with SymbiYosys (see docs/FORMAL.md). Needs ghdl, yosys,
# sby and the solver of the engine (FORMAL_ENGINE), all in insper-riscv/Infra's toolchain image. Run
# from the root of the repository:  bash formal/run.sh
# The proofs run side by side (see formal/common.sh).
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
block=sdram_arbiter
src="$root/src/RAM/SoC/sdram/sdram_arbiter.vhd"
props="$root/formal/sdram_arbiter/props.sv"
out="$root/build/formal"
rm -rf "$out"; mkdir -p "$out"; cd "$out"

fail=0
# shellcheck source=formal/common.sh
source "$root/formal/common.sh"

# netlist <vhdl> <name>: the GHDL netlist of sdram_arbiter, and a copy of it that exposes the
# registers the invariants need as outputs (the logic is the same). The chains of the two synchronizers
# (inst_sync_a and inst_sync_ins) are registers of the synchronizer module, so that module gets an output with
# the chain, in the order the invariants read it (bit 1 is the last stage), and the arbiter passes it on.
netlist() {
  local work="$out/work_$2"; mkdir -p "$work"
  ghdl_run -a --std=08 --workdir="$work" "$root/src/common/src/utils_pkg.vhd" "$root/src/common/src/config_pkg.vhd" "$(formal_vhdl "$root/src/common/src/synchronizer.vhd" "synchronizer_$2")" "$1"
  ghdl_run --synth --std=08 --workdir="$work" --out=verilog sdram_arbiter > "$2.v"
  sed -e 's/^   output o_d);/   output o_d,\n   output [1:0] dbg_chain);/' \
      -e 's/^\(  assign o_d = .*\)$/\1\n  assign dbg_chain = {chain[0], chain[1]};/' \
      -e 's/^    \.o_d(a_s));/    .o_d(a_s),\n    .dbg_chain(dbg_a_s));/' \
      -e 's/^    \.o_d(ins_s));/    .o_d(ins_s),\n    .dbg_chain(dbg_i_s));/' \
      -e 's/input  \[95:0\] i_c_rdata_x);/input  [95:0] i_c_rdata_x,\n  output dbg_st, output dbg_grant_b, output dbg_last_b, output dbg_a_tog_l, output [1:0] dbg_a_s, output dbg_grant_i, output dbg_last_i, output dbg_i_tog_l, output [1:0] dbg_i_s);/' \
      -e '/^module sdram_arbiter/,$ s/^endmodule/  assign dbg_st = st;\n  assign dbg_grant_b = grant_b;\n  assign dbg_last_b = last_b;\n  assign dbg_a_tog_l = a_tog_l;\n  assign dbg_grant_i = grant_i;\n  assign dbg_last_i = last_i;\n  assign dbg_i_tog_l = ins_tog_l;\nendmodule/' \
      "$2.v" > "$2_dbg.v"
  grep -q dbg_st "$2_dbg.v" || { echo "the netlist has no register named st: the exposure did not apply"; exit 1; }
  grep -q dbg_chain "$2_dbg.v" || { echo "the netlist has no synchronizer chain: the exposure did not apply"; exit 1; }
}

echo "sdram_arbiter"
netlist "$src" arb

# The longest proofs start first.
start prove arb_dbg.v bmc   60 '-DFAIRNESS -DW=20' wait20
start prove arb_dbg.v bmc   60 '-DFAIRNESS -DW=19' wait19
start prove arb_dbg.v prove 30 ''                  safety
start prove arb_dbg.v cover 40 '-DCOVER'            cover

# Mutants of the VHDL: each defect must make the safety proof fail.
start_mutant rdata_swap   "s/a_rdata_i <= i_c_rdata;/a_rdata_i <= b_rdata_i;/"
start_mutant no_wait_ctrl "s/if i_c_ack_tog = c_req_i then/if true then/"
start_mutant rdata_swap_i "s/ins_rdata_i <= i_c_rdata;/ins_rdata_i <= b_rdata_i;/"
wait

expect "safety, unbounded (k-induction)"                    PASS safety
expect "cover: every situation is reachable"                 PASS cover
expect "a request is answered within 20 clocks (depth 60)"   PASS wait20
expect "19 clocks are not enough (the bound is tight)"       FAIL wait19
for m in rdata_swap no_wait_ctrl rdata_swap_i; do
  expect "mutant $m is caught" FAIL "mut_$m"
done

[ "$fail" -eq 0 ] && echo "formal: all expectations met" || { echo "formal: FAILED (logs in build/formal)"; exit 1; }
