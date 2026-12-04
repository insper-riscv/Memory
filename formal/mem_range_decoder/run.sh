#!/usr/bin/env bash
# Formal verification of the memory range decoder with SymbiYosys (see docs/pt-br/formal/formal.md). Needs ghdl,
# yosys, sby and the solver of the engine (FORMAL_ENGINE), all in insper-riscv/Infra's toolchain image. Run from
# the root of the repository:  bash formal/mem_range_decoder/run.sh
# The proofs run side by side (see formal/common.sh).
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
block=mem_range_decoder
src="$root/src/cache/SoC/mem_range_decoder.vhd"
props="$root/formal/mem_range_decoder/props.sv"
out="$root/build/formal_mem_range_decoder"
rm -rf "$out"; mkdir -p "$out"; cd "$out"

fail=0
# shellcheck source=formal/common.sh
source "$root/formal/common.sh"

# netlist <vhdl> <name>: the netlist of the decoder with the ranges of the proof (three slaves, the last one late,
# set as the defaults of the generics) and a copy that exposes its registers. With variant=holes the ranges are loose:
# out of order and with holes between them.
variant=contiguous
netlist() {
  local work="$out/work_$2"; mkdir -p "$work"
  local bases='(0 => -1)' wait=0 extra=''
  # Com espera há o registrador que a conta; sem ela, a síntese não o cria.
  if [ "$variant" = holes ]; then bases='(4, 256, 128)'; wait=3; extra='waited_q:3'; fi
  sed -e 's/slaves      : positive               := 2;/slaves      : positive               := 3;/' \
    -e "s/bases_kib   : integer_vector         := (0 => -1);/bases_kib   : integer_vector         := $bases;/" \
    -e "s/hole_wait   : natural range 0 to 15  := 0;/hole_wait   : natural range 0 to 15  := $wait;/" \
    -e 's/size_kib    : integer_vector         := (1024, 1024);/size_kib    : integer_vector         := (64, 128, 4);/' \
    -e 's/late_rdata  : boolean_vector         := (false, false)/late_rdata  : boolean_vector         := (false, false, true)/' \
    "$1" > "$work/dut.vhd"
  [ "$(grep -cE '(positive +:= 3;|\(64, 128, 4\)|\(false, false, true\))' "$work/dut.vhd")" -eq 3 ] \
    && grep -qF "bases_kib   : integer_vector         := $bases;" "$work/dut.vhd" \
    && grep -qF "hole_wait   : natural range 0 to 15  := $wait;" "$work/dut.vhd" \
    || { echo "the defaults of the generics were not replaced"; exit 1; }
  ghdl_run -a --std=08 --workdir="$work" "$root/src/common/src/utils_pkg.vhd" "$root/src/common/src/config_pkg.vhd" "$work/dut.vhd"
  ghdl_run --synth --std=08 --workdir="$work" --out=verilog mem_range_decoder > "$2.v"
  cp "$2.v" "$2_dbg.v"
  expose "$2_dbg.v" busy_q sel_q:2 rd_q:2 $extra
  grep -q 'assign dbg_busy_q = busy_q;' "$2_dbg.v" || { echo "the netlist has no register named busy_q: the exposure did not apply"; exit 1; }
}

echo "mem_range_decoder"
netlist "$src" decoder
variant=holes
netlist "$src" holes
variant=contiguous

start prove decoder_dbg.v prove 6  '' safety
start prove decoder_dbg.v cover 24 '-DCOVER' cover
start prove holes_dbg.v prove 6  '-DHOLES' safety_holes
start prove holes_dbg.v cover 24 '-DHOLES -DCOVER' cover_holes

# Mutants of the VHDL: each defect must make the safety proof fail.
export MUT_DEPTH=12
start_mutant selection_follows_addr "s/sel <= sel_q when busy_q = '1' else hit;/sel <= hit;/"
start_mutant end_inclusive          "s/kib < start_kib(i) + SIZES(i)/kib <= start_kib(i) + SIZES(i)/"
start_mutant outside_hangs          "s/(sel_q = NONE or (sel_q and i_s_ready) \/= NONE)/(sel_q and i_s_ready) \/= NONE/"
start_mutant ready_from_any_slave   "s/(sel_q and i_s_ready) \/= NONE/i_s_ready \/= NONE/"
start_mutant advance_to_all         "s/o_s_advance <= sel_q when/o_s_advance <= (others => '1') when/"
start_mutant late_shown_early       "s/and (sel_q and LATE_BITS) = NONE else/else/"
start_mutant data_follows_addr      "s/rd_sel   <= sel_q when show_now = '1' else rd_q;/rd_sel   <= hit;/"
start_mutant last_not_kept          "s/rd_q   <= sel_q;/null;/"
start_mutant alias_not_ignored      "s/kib <= unsigned(i_addr(window_bits - 1 downto 10));/kib <= unsigned(i_addr(window_bits - 1 downto 10)) when i_addr(31 downto 26) = \"000000\" else (others => '1');/"
variant=holes
export MUT_DEFS='-DHOLES'
start_mutant bases_shifted          "s/v_start := BASES(i);/v_start := BASES(i) + 1;/"
start_mutant hole_answers_early     "s/(waited_q = hole_wait or sel_q \/= NONE)/(waited_q <= hole_wait or sel_q \/= NONE)/"
wait

expect "safety, unbounded (k-induction)"     PASS safety
expect "cover: every situation is reachable" PASS cover
expect "safety with loose ranges and holes"  PASS safety_holes
expect "cover with loose ranges and holes"   PASS cover_holes
for m in selection_follows_addr end_inclusive outside_hangs ready_from_any_slave advance_to_all late_shown_early \
  data_follows_addr last_not_kept alias_not_ignored bases_shifted hole_answers_early; do
  expect "mutant $m is caught" FAIL "mut_$m"
done

[ "$fail" -eq 0 ] && echo "formal mem_range_decoder: all expectations met" || { echo "formal mem_range_decoder: FAILED (logs in build/formal_mem_range_decoder)"; exit 1; }
