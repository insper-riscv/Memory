#!/bin/bash
# Verificação formal da máquina de contagem de latência com o SymbiYosys
# (veja docs/pt-br/formal/formal.md). Precisa de ghdl, yosys, sby e do solver
# do engine (FORMAL_ENGINE), todos na imagem de toolchain do
# insper-riscv/Infra. Roda da raiz do repositório:
#   bash formal/latency_counter/run.sh
# As provas rodam lado a lado (veja formal/common.sh). O contador é provado
# com max_count 6: a lógica não depende da largura.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
readonly ROOT
readonly BLOCK=latency_counter
readonly SRC="${ROOT}/src/latency/SoC/latency_counter.vhd"
readonly PROPS="${ROOT}/formal/latency_counter/props.sv"
readonly OUT="${ROOT}/build/formal_latency_counter"
fail=0
# shellcheck source=formal/common.sh
source "${ROOT}/formal/common.sh"

# netlist <vhdl> <nome>: o netlist e uma cópia que expõe o registrador de
# contagem.
netlist() {
  local work="${OUT}/work_$2"
  mkdir -p "${work}"
  ghdl_run -a --std=08 --workdir="${work}" "$1"
  ghdl_run --synth --std=08 --workdir="${work}" --out=verilog \
    -gmax_count=6 latency_counter >"$2.v"
  cp "$2.v" "$2_dbg.v"
  expose "$2_dbg.v" cnt:2
  if ! grep -q dbg_cnt "$2_dbg.v"; then
    echo "the netlist has no register named cnt: the exposure did not apply"
    exit 1
  fi
}

main() {
  rm -rf "${OUT}"
  mkdir -p "${OUT}"
  cd "${OUT}"
  echo "latency_counter"
  netlist "${SRC}" cnt

  start prove cnt_dbg.v prove 12 '' safety
  start prove cnt_dbg.v cover 30 '-DCOVER' cover

  # Mutantes do VHDL: cada defeito tem de fazer a prova falhar.
  export MUT_DEPTH=12
  start_mutant zero_hangs "s/cnt <= 1;/cnt <= 0;/"
  start_mutant one_too_long "s/cnt <= i_count;/cnt <= i_count + 1;/"
  start_mutant restart_ignored \
    "s/elsif i_load = '1' then/elsif i_load = '1' and cnt = 0 then/"
  start_mutant last_never_ends \
    "/elsif cnt > 1 then/{n;n;n;s/cnt <= 0;/cnt <= cnt;/}"
  start_mutant reset_ignored "/i_rst = '1' then/{n;s/cnt <= 0;/null;/}"
  start_mutant wait_from_zero \
    "s/o_wait <= '1' when cnt > 1/o_wait <= '1' when cnt > 0/"
  start_mutant last_at_two \
    "s/o_last <= '1' when cnt = 1/o_last <= '1' when cnt = 2/"
  wait

  expect "end, wait and count register, unbounded (k-induction)" \
    PASS safety
  expect "cover: ends, restarts, resets and the zero count are reachable" \
    PASS cover
  local m
  for m in zero_hangs one_too_long restart_ignored last_never_ends \
    reset_ignored wait_from_zero last_at_two; do
    expect "mutant ${m} is caught" FAIL "mut_${m}"
  done
  finish "formal latency_counter" "build/formal_latency_counter"
}

main "$@"
