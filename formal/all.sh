#!/usr/bin/env bash
# Every formal proof of the repository at once: the blocks (the SDRAM arbiter, the SDRAM controller and its CPU
# bridge, the AXI master and slave bridges, the flash arbiter, the command port of the flash chip, the latency counting machine, the region router, the range decoder and the two caches) run side by side and share the FORMAL_JOBS slots (see formal/common.sh), with the engine chosen by
# FORMAL_ENGINE. Each block prints its result when it ends, in the order below, and the results of the blocks go
# to build/formal-results/result-<engine>.jsonl, which formal/aggregate.sh reads. Run from the root of the
# repository:  bash formal/all.sh
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$root"

FORMAL_ENGINE="${FORMAL_ENGINE:-bitwuzla}"
export FORMAL_ENGINE
echo "formal: engine $FORMAL_ENGINE"

FORMAL_SLOTS="$(mktemp -d)"
export FORMAL_SLOTS
trap 'rm -rf "$FORMAL_SLOTS"' EXIT

blocks=(formal/run.sh formal/axi_master/run.sh formal/axi_slave/run.sh formal/flash_arbiter/run.sh formal/flash_cmd_port/run.sh formal/latency_counter/run.sh formal.nor_flash_ctrl.run formal/max10_flash/run.sh formal/epcs_ctrl/run.sh formal/epcs_xip/run.sh formal/max10_xip/run.sh formal/sram_ctrl/run.sh formal/mem_region_router/run.sh
  formal.mem_range_decoder.run formal/ram_port_arbiter/run.sh formal/ram_dbg_port/run.sh formal/sdram_cpu_bridge/run.sh formal/sdram_ctrl/run.sh formal/icache/run.sh formal/dcache/run.sh)
# A script .sh roda com o bash; um nome de módulo (formal.<bloco>.run) roda com uv.
run_block() {
  case "$1" in
    *.sh) bash "$1" ;;
    *) uv run --no-project python -m "$1" ;;
  esac
}
pids=()
for i in "${!blocks[@]}"; do
  run_block "${blocks[$i]}" > "$FORMAL_SLOTS/log.$i" 2>&1 &
  pids+=("$!")
done

status=0
for i in "${!blocks[@]}"; do
  wait "${pids[$i]}" || status=1
  cat "$FORMAL_SLOTS/log.$i"
done

# The results of the blocks in one file, even when a block ended in failure: the aggregation needs them.
rm -rf build/formal-results
mkdir -p build/formal-results
cat build/formal/results.jsonl build/formal_axi/results.jsonl build/formal_axi_slave/results.jsonl \
  build/formal_flash_arbiter/results.jsonl build/formal_flash_cmd_port/results.jsonl build/formal_latency_counter/results.jsonl build/formal_nor_flash_ctrl/results.jsonl build/formal_max10_flash/results.jsonl build/formal_epcs_ctrl/results.jsonl build/formal_epcs_xip/results.jsonl build/formal_max10_xip/results.jsonl build/formal_sram_ctrl/results.jsonl build/formal_mem_region_router/results.jsonl build/formal_mem_range_decoder/results.jsonl build/formal_ram_port_arbiter/results.jsonl build/formal_ram_dbg_port/results.jsonl build/formal_sdram_cpu_bridge/results.jsonl \
  build/formal_sdram_ctrl/results.jsonl build/formal_icache/results.jsonl build/formal_dcache/results.jsonl \
  > "build/formal-results/result-$FORMAL_ENGINE.jsonl" 2> /dev/null || true
exit "$status"
