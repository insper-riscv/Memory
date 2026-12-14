#!/bin/bash
# Verificação formal do roteador de regiões de memória com o SymbiYosys (veja
# docs/pt-br/formal/formal.md). Precisa de ghdl, yosys, sby e do solver do
# engine (FORMAL_ENGINE), todos na imagem de toolchain do
# insper-riscv/Infra. Roda da raiz do repositório:
#   bash formal/mem_region_router/run.sh
# As provas rodam lado a lado (veja formal/common.sh).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
readonly ROOT
readonly BLOCK=mem_region_router
readonly SRC="${ROOT}/src/cache/SoC/mem_region_router.vhd"
readonly PROPS="${ROOT}/formal/mem_region_router/props.sv"
readonly OUT="${ROOT}/build/formal_mem_region_router"
fail=0
# shellcheck source=formal/common.sh
source "${ROOT}/formal/common.sh"

# netlist <vhdl> <nome>: o netlist e uma cópia que expõe o registrador da
# resposta local.
netlist() {
  local work="${OUT}/work_$2"
  mkdir -p "${work}"
  ghdl_run -a --std=08 --workdir="${work}" \
    "${ROOT}/src/common/src/utils_pkg.vhd" \
    "${ROOT}/src/common/src/config_pkg.vhd" \
    "${ROOT}/src/cache/SoC/cache_pkg.vhd" "$1"
  ghdl_run --synth --std=08 --workdir="${work}" --out=verilog \
    mem_region_router >"$2.v"
  cp "$2.v" "$2_dbg.v"
  expose "$2_dbg.v" local_ready
  if ! grep -q dbg_local_ready "$2_dbg.v"; then
    echo "the netlist has no register named local_ready:" \
      "the exposure did not apply"
    exit 1
  fi
}

main() {
  rm -rf "${OUT}"
  mkdir -p "${OUT}"
  cd "${OUT}"
  echo "mem_region_router"
  netlist "${SRC}" router

  start prove router_dbg.v prove 6 '' safety
  start prove router_dbg.v cover 12 '-DCOVER' cover

  # Mutantes do VHDL: cada defeito tem de fazer a prova de segurança falhar.
  export MUT_DEPTH=12
  local expr
  expr='s/is_instr <= in_window(i_addr, instr_base_kib, instr_end_kib);/'
  expr+='is_instr <= in_window(i_addr, instr_base_kib, instr_end_kib + 1) '
  expr+='when i_addr(9 downto 0) = "0000000000" else '
  expr+='in_window(i_addr, instr_base_kib, instr_end_kib);/'
  start_mutant end_inclusive "${expr}"
  expr='s/is_local <= is_instr and (i_wren or (i_rden and beyond));/'
  expr+='is_local <= is_instr and (i_rden and beyond);/'
  start_mutant write_not_local "${expr}"
  start_mutant slave_sees_flash \
    "s/o_s_rden    <= i_rden and not is_instr;/o_s_rden    <= i_rden;/"
  expr="s/o_rdata[[:space:]]*<= (others => '0') when rd_local = '1' else/"
  expr+="o_rdata <= i_imem_rdata when rd_local = '1' else/"
  start_mutant local_not_zero "${expr}"
  start_mutant local_hangs \
    "s/elsif is_local = '1' then/elsif false then/"
  expr='s/o_imem_rden    <= i_rden and is_instr and not is_local;/'
  expr+='o_imem_rden    <= i_rden and is_instr;/'
  start_mutant flash_gets_local "${expr}"
  start_mutant window_by_base \
    "s/instr_base_kib + instr_window_kib/instr_base_kib/"
  start_mutant advance_to_both \
    "s/o_s_advance <= i_advance and not is_instr;/o_s_advance <= i_advance;/"
  wait

  expect "safety, unbounded (k-induction)" PASS safety
  expect "cover: every situation is reachable" PASS cover
  local m
  for m in end_inclusive write_not_local slave_sees_flash local_not_zero \
    local_hangs flash_gets_local window_by_base advance_to_both; do
    expect "mutant ${m} is caught" FAIL "mut_${m}"
  done

  finish "formal mem_region_router" "build/formal_mem_region_router"
}

main "$@"
