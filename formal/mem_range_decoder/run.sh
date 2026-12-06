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

# netlist <vhdl> <name>: the netlist of the decoder with the ranges of the proof (three slaves, set as the defaults
# of the generics) and a copy that exposes its registers. With variant=flash only the last slave is late; with
# variant=ram the three are late and late_outside is true, as in front of the RAM ports. With variant=holes the
# ranges of the flash one are loose, out of order and with holes between them, and variant=ram_holes does the same
# with the ram one.
variant=flash
netlist() {
  local work="$out/work_$2"; mkdir -p "$work"
  local late='(false, false, true)' outside=false bases='(0 => -1)' wait=0 extra=''
  case "$variant" in ram | ram_holes) late='(true, true, true)'; outside=true ;; esac
  # Com espera há o registrador que a conta; sem ela, a síntese não o cria.
  case "$variant" in holes | ram_holes) bases='(4, 256, 128)'; wait=3; extra='waited_q:3' ;; esac
  sed -e 's/slaves      : positive               := 2;/slaves      : positive               := 3;/' \
    -e "s/bases_kib   : integer_vector         := (0 => -1);/bases_kib   : integer_vector         := $bases;/" \
    -e "s/hole_wait   : natural range 0 to 15  := 0;/hole_wait   : natural range 0 to 15  := $wait;/" \
    -e 's/size_kib    : integer_vector         := (1024, 1024);/size_kib    : integer_vector         := (64, 128, 4);/' \
    -e "s/late_rdata  : boolean_vector         := (false, false);/late_rdata  : boolean_vector         := $late;/" \
    -e "s/late_outside : boolean               := false/late_outside : boolean               := $outside/" \
    "$1" > "$work/dut.vhd"
  [ "$(grep -cF -e 'positive               := 3;' -e '(64, 128, 4)' -e ":= $late;" -e "late_outside : boolean               := $outside" "$work/dut.vhd")" -eq 4 ] \
    && grep -qF "bases_kib   : integer_vector         := $bases;" "$work/dut.vhd" \
    && grep -qF "hole_wait   : natural range 0 to 15  := $wait;" "$work/dut.vhd" \
    || { echo "the defaults of the generics were not replaced"; exit 1; }
  ghdl_run -a --std=08 --workdir="$work" "$root/src/common/src/utils_pkg.vhd" "$root/src/common/src/config_pkg.vhd" "$work/dut.vhd"
  ghdl_run --synth --std=08 --workdir="$work" --out=verilog mem_range_decoder > "$2.v"
  cp "$2.v" "$2_dbg.v"
  expose "$2_dbg.v" busy_q sel_q:2 rd_q:2 write_q $extra
  grep -q 'assign dbg_busy_q = busy_q;' "$2_dbg.v" || { echo "the netlist has no register named busy_q: the exposure did not apply"; exit 1; }
}

echo "mem_range_decoder"
netlist "$src" decoder
variant=ram
netlist "$src" ram
variant=holes
netlist "$src" holes
variant=ram_holes
netlist "$src" ram_holes
variant=flash

start prove decoder_dbg.v prove 6  '' safety
start prove decoder_dbg.v cover 24 '-DCOVER' cover
start prove ram_dbg.v prove 6  '-DRAM' safety_ram
start prove ram_dbg.v cover 24 '-DRAM -DCOVER' cover_ram
start prove holes_dbg.v prove 6  '-DHOLES' safety_holes
start prove holes_dbg.v cover 24 '-DHOLES -DCOVER' cover_holes
start prove ram_holes_dbg.v prove 6  '-DRAM -DHOLES' safety_ram_holes
start prove ram_holes_dbg.v cover 24 '-DRAM -DHOLES -DCOVER' cover_ram_holes

# Mutants of the VHDL: each defect must make the safety proof fail.
export MUT_DEPTH=12
start_mutant selection_follows_addr "s/sel <= sel_q when busy_q = '1' else hit;/sel <= hit;/"
start_mutant end_inclusive          "s/kib < start_kib(i) + SIZES(i)/kib <= start_kib(i) + SIZES(i)/"
start_mutant outside_hangs          "s/(sel_q = NONE or (sel_q and i_s_ready) \/= NONE)/(sel_q and i_s_ready) \/= NONE/"
start_mutant ready_from_any_slave   "s/(sel_q and i_s_ready) \/= NONE/i_s_ready \/= NONE/"
start_mutant advance_to_all         "s/o_s_advance <= sel_q when/o_s_advance <= (others => '1') when/"
start_mutant late_shown_early       "s/and (sel_q and LATE_BITS) = NONE$//"
start_mutant data_follows_addr      "s/rd_sel   <= sel_q when show_now = '1' else rd_q;/rd_sel   <= hit;/"
start_mutant last_not_kept          "s/rd_q <= sel_q;/null;/"
start_mutant alias_not_ignored      "s/kib <= unsigned(i_addr(window_bits - 1 downto 10));/kib <= unsigned(i_addr(window_bits - 1 downto 10)) when i_addr(31 downto 26) = \"000000\" else (others => '1');/"
start_mutant write_to_all           "s/o_s_wren    <= sel when i_wren = '1' else NONE;/o_s_wren <= (others => i_wren);/"
start_mutant write_updates_data     "s/if write_q = '0' then/if write_q = write_q then/"
start_mutant write_shown_early      "s/ready = '1' and write_q = '0' and/ready = '1' and/"
start_mutant write_hangs            "s/elsif i_rden = '1' or i_wren = '1' then/elsif i_rden = '1' then/"
start_mutant write_kind_follows     "s/if busy_q = '0' then/if true then/"
variant=ram
export MUT_DEFS='-DRAM'
start_mutant outside_shown_early    "s/and not (late_outside and sel_q = NONE) else/else/"
variant=holes
export MUT_DEFS='-DHOLES'
start_mutant bases_shifted          "s/v_start := BASES(i);/v_start := BASES(i) + 1;/"
start_mutant hole_answers_early     "s/(waited_q = hole_wait or sel_q \/= NONE)/(waited_q <= hole_wait or sel_q \/= NONE)/"
wait

expect "safety, unbounded (k-induction)"          PASS safety
expect "cover: every situation is reachable"      PASS cover
expect "safety of the RAM configuration"          PASS safety_ram
expect "cover of the RAM configuration"           PASS cover_ram
expect "safety with loose ranges and holes"       PASS safety_holes
expect "cover with loose ranges and holes"        PASS cover_holes
expect "safety of the RAM configuration, holes"   PASS safety_ram_holes
expect "cover of the RAM configuration, holes"    PASS cover_ram_holes
for m in selection_follows_addr end_inclusive outside_hangs ready_from_any_slave advance_to_all late_shown_early \
  data_follows_addr last_not_kept alias_not_ignored write_to_all write_updates_data write_shown_early \
  write_hangs write_kind_follows outside_shown_early bases_shifted hole_answers_early; do
  expect "mutant $m is caught" FAIL "mut_$m"
done

[ "$fail" -eq 0 ] && echo "formal mem_range_decoder: all expectations met" || { echo "formal mem_range_decoder: FAILED (logs in build/formal_mem_range_decoder)"; exit 1; }
