#!/bin/bash
# Todas as provas formais do repositório de uma vez: os blocos (o árbitro
# da SDRAM, o controlador da SDRAM e a ponte da CPU, as pontes AXI mestre
# e escrava, o árbitro da flash, a porta de comando do chip da flash, a
# máquina de contagem de latência, o roteador de região, o decodificador
# de faixas e as duas caches) rodam lado a lado e dividem os slots de
# FORMAL_JOBS (veja formal/common.sh), com o engine de FORMAL_ENGINE. Cada
# bloco imprime o resultado ao terminar, na ordem abaixo, e os resultados
# vão para build/formal-results/result-<engine>.jsonl, que o
# formal/aggregate.sh lê. Roda da raiz do repositório:  bash formal/all.sh
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
readonly ROOT
# Scripts .sh rodam com o bash; um nome de módulo roda com o uv.
readonly BLOCKS=(
  formal/run.sh formal/axi_master/run.sh formal/axi_slave/run.sh
  formal/flash_arbiter/run.sh formal/flash_cmd_port/run.sh
  formal/latency_counter/run.sh formal.nor_flash_ctrl.run
  formal/max10_flash/run.sh formal/epcs_ctrl/run.sh formal/epcs_xip/run.sh
  formal/max10_xip/run.sh formal/sram_ctrl/run.sh
  formal/mem_region_router/run.sh formal.mem_range_decoder.run
  formal/ram_port_arbiter/run.sh formal/ram_dbg_port/run.sh
  formal/sdram_cpu_bridge/run.sh formal/sdram_ctrl/run.sh
  formal/icache/run.sh formal/dcache/run.sh
)
# Pastas de saída dos blocos, na ordem de BLOCKS.
readonly DIRS=(
  formal formal_axi formal_axi_slave formal_flash_arbiter
  formal_flash_cmd_port formal_latency_counter formal_nor_flash_ctrl
  formal_max10_flash formal_epcs_ctrl formal_epcs_xip formal_max10_xip
  formal_sram_ctrl formal_mem_region_router formal_mem_range_decoder
  formal_ram_port_arbiter formal_ram_dbg_port formal_sdram_cpu_bridge
  formal_sdram_ctrl formal_icache formal_dcache
)

# run_block <script.sh ou módulo>: roda um bloco.
run_block() {
  case "$1" in
    *.sh) bash "$1" ;;
    *) uv run --no-project python -m "$1" ;;
  esac
}

# Junta os resultados dos blocos num arquivo, mesmo que um bloco tenha
# falhado: a agregação precisa deles.
collect_results() {
  local files=() dir
  for dir in "${DIRS[@]}"; do
    files+=("build/${dir}/results.jsonl")
  done
  rm -rf build/formal-results
  mkdir -p build/formal-results
  cat "${files[@]}" \
    >"build/formal-results/result-${FORMAL_ENGINE}.jsonl" 2>/dev/null || true
}

main() {
  cd "${ROOT}"
  FORMAL_ENGINE="${FORMAL_ENGINE:-bitwuzla}"
  export FORMAL_ENGINE
  echo "formal: engine ${FORMAL_ENGINE}"
  FORMAL_SLOTS="$(mktemp -d)"
  export FORMAL_SLOTS
  trap 'rm -rf "${FORMAL_SLOTS}"' EXIT

  local i status=0 pids=()
  for i in "${!BLOCKS[@]}"; do
    run_block "${BLOCKS[${i}]}" >"${FORMAL_SLOTS}/log.${i}" 2>&1 &
    pids+=("$!")
  done
  for i in "${!BLOCKS[@]}"; do
    wait "${pids[${i}]}" || status=1
    cat "${FORMAL_SLOTS}/log.${i}"
  done
  collect_results
  exit "${status}"
}

main "$@"
