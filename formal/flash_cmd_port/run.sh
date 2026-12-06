#!/bin/bash
# Verificação formal da porta de comando do modelo do chip FLASH com o
# SymbiYosys (veja docs/pt-br/formal/formal.md). Precisa de ghdl, yosys, sby
# e do solver do engine (FORMAL_ENGINE), todos na imagem de toolchain do
# insper-riscv/Infra. Roda da raiz do repositório:
#   bash formal/flash_cmd_port/run.sh
# As provas são limitadas e rodam lado a lado (veja formal/common.sh). O chip
# tem 64 bytes, com setores de 16 bytes e páginas de 8 bytes: a lógica não
# depende dos tamanhos.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
readonly ROOT
readonly BLOCK=flash_cmd_port
readonly SRC="${ROOT}/src/cache/SoC/flash_cmd_port.vhd"
readonly PROPS="${ROOT}/formal/flash_cmd_port/props.sv"
readonly OUT="${ROOT}/build/formal_flash_cmd_port"
fail=0
# shellcheck source=formal/common.sh
source "${ROOT}/formal/common.sh"

# netlist <vhdl> <nome>: o netlist e uma cópia que expõe o latch, a
# proteção e a operação.
netlist() {
  local work="${OUT}/work_$2"
  mkdir -p "${work}"
  ghdl_run -a --std=08 --workdir="${work}" \
    "${ROOT}/src/common/src/utils_pkg.vhd" \
    "${ROOT}/src/common/src/config_pkg.vhd" \
    "${ROOT}/src/ROM/SoC/chip_timing_pkg.vhd" "$1"
  ghdl_run --synth --std=08 --workdir="${work}" --out=verilog \
    -gsize_bytes=64 -gsector_bytes=16 -gpage_bytes=8 \
    -gerase_latency=1 -gprogram_latency=1 \
    -gbase_addr=00100000000000000000000000000000 \
    flash_cmd_port >"$2.v"
  cp "$2.v" "$2_dbg.v"
  expose "$2_dbg.v" wel prot:3 is_erase
  if ! grep -q dbg_prot "$2_dbg.v"; then
    echo "the netlist has no register named prot: the exposure did not apply"
    exit 1
  fi
}

main() {
  rm -rf "${OUT}"
  mkdir -p "${OUT}"
  cd "${OUT}"
  echo "flash_cmd_port"
  netlist "${SRC}" cmd

  start prove cmd_dbg.v bmc 40 '' safety
  start prove cmd_dbg.v cover 40 '-DCOVER' cover

  # Mutantes do VHDL: cada defeito tem de fazer a prova de segurança falhar.
  export MUT_DEPTH=40
  local expr
  start_mutant program_overwrites \
    "s/wdata_q <= i_mem_data and i_buf_data;/wdata_q <= i_buf_data;/"
  start_mutant erase_writes_zero \
    "s/wdata_q <= (others => '1');/wdata_q <= (others => '0');/"
  expr="s/(i_cmd_op = CMD_ERASE or i_cmd_op = CMD_PROGRAM) "
  expr+="and wel = '1' then/(i_cmd_op = CMD_ERASE or i_cmd_op = CMD_PROGRAM) "
  expr+="then/"
  start_mutant ignores_the_latch "${expr}"
  start_mutant protection_ignored \
    "s/if out_win or prot(sec) = '1' then/if out_win then/"
  start_mutant window_ignored \
    "s/if out_win or prot(sec) = '1' then/if prot(sec) = '1' then/"
  start_mutant latch_stays \
    "/inval_q <= '1';/{n;s/wel     <= '0';/null;/}"
  start_mutant refusal_keeps_latch \
    "/refused <= '1';/{n;s/wel     <= '0';/null;/}"
  start_mutant short_by_one \
    "s/if word_n = last_n then/if word_n = last_n - 1 then/"
  start_mutant stride_of_eight \
    "s/addr_q  <= addr_q + 4;/addr_q  <= addr_q + 8;/"
  start_mutant unprotect_all \
    "s/prot(sec) <= '0';/prot <= (others => '0');/"
  expr="s/first_a + to_unsigned(4 \* (last_n + 1) - 1, ADDR_BITS)/"
  expr+="first_a + to_unsigned(4 * (last_n + 1) - 2, ADDR_BITS)/"
  start_mutant region_one_short "${expr}"
  expr="/base_off <= off(WINDOW_BITS - 1 "
  expr+="downto PAGE_BITS)\$/{N;s/.*/base_off <= off;/}"
  start_mutant page_unaligned "${expr}"
  wait

  local label
  expect \
    "writes, latch, protection, region and bounds (bounded, 40 clocks)" \
    PASS safety
  label="cover: an erase, a program, a refusal, an ignored command "
  label+="and the pulse are reachable"
  expect "${label}" PASS cover
  local m
  for m in program_overwrites erase_writes_zero ignores_the_latch \
    protection_ignored window_ignored latch_stays refusal_keeps_latch \
    short_by_one stride_of_eight unprotect_all region_one_short \
    page_unaligned; do
    expect "mutant ${m} is caught" FAIL "mut_${m}"
  done
  finish "formal flash_cmd_port" "build/formal_flash_cmd_port"
}

main "$@"
