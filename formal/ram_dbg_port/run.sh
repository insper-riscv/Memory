#!/usr/bin/env bash
# Formal verification of the host port of a one-port RAM chip with SymbiYosys (see docs/pt-br/formal/formal.md).
# Needs ghdl, yosys, sby and the solver of the engine (FORMAL_ENGINE), all in insper-riscv/Infra's toolchain image.
# Run from the root of the repository:  bash formal/ram_dbg_port/run.sh
# The proofs run side by side (see formal/common.sh).
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
block=ram_dbg_port
src="$root/src/RAM/SoC/ram_dbg_port.vhd"
props="$root/formal/ram_dbg_port/props.sv"
out="$root/build/formal_ram_dbg_port"
rm -rf "$out"; mkdir -p "$out"; cd "$out"

fail=0
# shellcheck source=formal/common.sh
source "$root/formal/common.sh"

netlist() {  # <vhdl> <name>: the netlist and a copy that exposes the registers of the port
  local work="$out/work_$2"; mkdir -p "$work"
  ghdl_run -a --std=08 --workdir="$work" "$root/src/common/src/utils_pkg.vhd" "$root/src/common/src/config_pkg.vhd" "$1"
  ghdl_run --synth --std=08 --workdir="$work" --out=verilog ram_dbg_port > "$2.v"
  cp "$2.v" "$2_dbg.v"
  expose "$2_dbg.v" state:2 last_cpu we_q
  grep -q 'assign dbg_state = state;' "$2_dbg.v" || { echo "the netlist has no register named state: the exposure did not apply"; exit 1; }
}

echo "ram_dbg_port"
netlist "$src" port

# The longest proofs start first.
start prove port_dbg.v bmc   40 "-DFAIRNESS -DN=${N:-13}" wait
start prove port_dbg.v bmc   40 "-DFAIRNESS -DN=${N_TIGHT:-12}" wait_tight
start prove port_dbg.v prove 8  ''                     safety
start prove port_dbg.v cover 30 '-DCOVER'               cover

# Mutants of the VHDL: each defect must make the safety proof fail.
export MUT_DEPTH=20
start_mutant ready_in_drain  "s/o_ready       <= i_ready when state = S_CPU else '0';/o_ready       <= i_ready;/"
start_mutant release_early   "s/elsif i_ready = '1' and i_advance = '1' then/elsif i_advance = '1' then/"
start_mutant live_address    "s/o_addr    <= addr_q;/o_addr    <= i_addr;/"
start_mutant data_not_held   "s/o_rdata       <= i_rdata when state = S_CPU_DATA else cpu_data_q;/o_rdata       <= i_rdata;/"
start_mutant data_not_kept   "s/cpu_data_q <= i_rdata;/null;/"
start_mutant ack_before_data "s/state <= S_DBG_DATA;/state <= S_DBG_DATA; ack_q <= i_dbg_req_tog;/"
start_mutant host_data_lost  "s/dbg_data_q <= i_rdata;/null;/"
export MUT_DEPTH=40 MUT_DEFS='-DFAIRNESS'
start_mutant core_always_first "s/ and (dbg_pend = '0' or last_cpu = '0') then/ then/"
# Sem o abandono, o reset do núcleo no meio de um acesso prende o chip e o hospedeiro não é mais atendido.
start_mutant reset_ignored     "s/state <= S_DRAIN;/null;/"
wait

expect "safety, unbounded (k-induction)"                    PASS safety
expect "cover: every situation is reachable"                 PASS cover
expect "a request is answered within N clocks (depth 40)"    PASS wait
expect "N - 1 clocks are not enough (the bound is tight)"    FAIL wait_tight
for m in ready_in_drain release_early reset_ignored live_address data_not_held data_not_kept ack_before_data \
  host_data_lost core_always_first; do
  expect "mutant $m is caught" FAIL "mut_$m"
done

[ "$fail" -eq 0 ] && echo "formal ram_dbg_port: all expectations met" || { echo "formal ram_dbg_port: FAILED (logs in build/formal_ram_dbg_port)"; exit 1; }
