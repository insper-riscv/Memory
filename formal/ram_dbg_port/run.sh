#!/bin/bash
# Verificação formal da porta do hospedeiro de um chip de RAM de uma porta
# com o SymbiYosys (veja docs/pt-br/formal/formal.md). Precisa de ghdl,
# yosys, sby e do solver do engine (FORMAL_ENGINE), todos na imagem de
# toolchain do insper-riscv/Infra. Roda da raiz do repositório:
#   bash formal/ram_dbg_port/run.sh
# As provas rodam lado a lado (veja formal/common.sh).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
readonly ROOT
readonly BLOCK=ram_dbg_port
readonly SRC="${ROOT}/src/RAM/SoC/ram_dbg_port.vhd"
readonly PROPS="${ROOT}/formal/ram_dbg_port/props.sv"
readonly OUT="${ROOT}/build/formal_ram_dbg_port"
fail=0
# shellcheck source=formal/common.sh
source "${ROOT}/formal/common.sh"

# netlist <vhdl> <nome>: o netlist e uma cópia que expõe os registradores da
# porta.
netlist() {
  local work="${OUT}/work_$2"
  mkdir -p "${work}"
  ghdl_run -a --std=08 --workdir="${work}" \
    "${ROOT}/src/common/src/utils_pkg.vhd" \
    "${ROOT}/src/common/src/config_pkg.vhd" "$1"
  ghdl_run --synth --std=08 --workdir="${work}" --out=verilog \
    ram_dbg_port >"$2.v"
  cp "$2.v" "$2_dbg.v"
  expose "$2_dbg.v" state:2 last_cpu we_q
  if ! grep -q 'assign dbg_state = state;' "$2_dbg.v"; then
    echo "the netlist has no register named state:" \
      "the exposure did not apply"
    exit 1
  fi
}

main() {
  rm -rf "${OUT}"
  mkdir -p "${OUT}"
  cd "${OUT}"
  echo "ram_dbg_port"
  netlist "${SRC}" port

  # As provas mais longas começam primeiro.
  start prove port_dbg.v bmc 40 "-DFAIRNESS -DN=${N:-13}" wait
  start prove port_dbg.v bmc 40 "-DFAIRNESS -DN=${N_TIGHT:-12}" wait_tight
  start prove port_dbg.v prove 8 '' safety
  start prove port_dbg.v cover 30 '-DCOVER' cover

  # Mutantes do VHDL: cada defeito tem de fazer a prova de segurança falhar.
  export MUT_DEPTH=20
  local expr
  expr="s/o_ready       <= i_ready when state = S_CPU else '0';/"
  expr+="o_ready       <= i_ready;/"
  start_mutant ready_in_drain "${expr}"
  expr="s/elsif i_ready = '1' and i_advance = '1' then/"
  expr+="elsif i_advance = '1' then/"
  start_mutant release_early "${expr}"
  start_mutant live_address \
    "s/o_addr    <= addr_q;/o_addr    <= i_addr;/"
  expr="s/o_rdata       <= i_rdata when state = S_CPU_DATA else cpu_data_q;/"
  expr+="o_rdata       <= i_rdata;/"
  start_mutant data_not_held "${expr}"
  start_mutant data_not_kept "s/cpu_data_q <= i_rdata;/null;/"
  start_mutant ack_before_data \
    "s/state <= S_DBG_DATA;/state <= S_DBG_DATA; ack_q <= i_dbg_req_tog;/"
  start_mutant host_data_lost "s/dbg_data_q <= i_rdata;/null;/"
  export MUT_DEPTH=40 MUT_DEFS='-DFAIRNESS'
  start_mutant core_always_first \
    "s/ and (dbg_pend = '0' or last_cpu = '0') then/ then/"
  # Sem o abandono, o reset do núcleo no meio de um acesso prende o chip e o
  # hospedeiro não é mais atendido.
  start_mutant reset_ignored "s/state <= S_DRAIN;/null;/"
  wait

  expect "safety, unbounded (k-induction)" PASS safety
  expect "cover: every situation is reachable" PASS cover
  expect "a request is answered within N clocks (depth 40)" PASS wait
  expect "N - 1 clocks are not enough (the bound is tight)" FAIL wait_tight
  local m
  for m in ready_in_drain release_early reset_ignored live_address \
    data_not_held data_not_kept ack_before_data host_data_lost \
    core_always_first; do
    expect "mutant ${m} is caught" FAIL "mut_${m}"
  done

  finish "formal ram_dbg_port" "build/formal_ram_dbg_port"
}

main "$@"
