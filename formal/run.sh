#!/bin/bash
# Verificação formal do árbitro da SDRAM com o SymbiYosys (veja
# docs/pt-br/formal/formal.md). Precisa de ghdl, yosys, sby e do solver do
# engine (FORMAL_ENGINE), todos na imagem de toolchain do
# insper-riscv/Infra. Roda da raiz do repositório:  bash formal/run.sh
# As provas rodam lado a lado (veja formal/common.sh).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
readonly ROOT
readonly BLOCK=sdram_arbiter
readonly SRC="${ROOT}/src/RAM/SoC/sdram/sdram_arbiter.vhd"
readonly PROPS="${ROOT}/formal/sdram_arbiter/props.sv"
readonly OUT="${ROOT}/build/formal"
fail=0
# shellcheck source=formal/common.sh
source "${ROOT}/formal/common.sh"

# netlist <vhdl> <nome>: o netlist do sdram_arbiter e uma cópia que expõe
# os registradores que os invariantes leem como saídas (a lógica é a
# mesma). As cadeias dos dois sincronizadores (inst_sync_a e inst_sync_ins) são
# registradores do módulo do sincronizador, então ele ganha uma saída com a
# cadeia, na ordem em que os invariantes a leem (o bit 1 é o último
# estágio), e o árbitro a repassa.
netlist() {
  local work="${OUT}/work_$2"
  mkdir -p "${work}"
  ghdl_run -a --std=08 --workdir="${work}" \
    "${ROOT}/src/common/src/utils_pkg.vhd" \
    "${ROOT}/src/common/src/config_pkg.vhd" \
    "$(formal_vhdl "${ROOT}/src/common/src/synchronizer.vhd" \
      "synchronizer_$2")" "$1"
  ghdl_run --synth --std=08 --workdir="${work}" --out=verilog \
    sdram_arbiter >"$2.v"
  local e_port e_chain e_a_s e_i_s e_ports e_assign
  e_port='s/^   output o_d);/   output o_d,\n   output [1:0] dbg_chain);/'
  e_chain='s/^\(  assign o_d = .*\)$/\1\n  assign dbg_chain = '
  e_chain+='{chain[0], chain[1]};/'
  e_a_s='s/^    \.o_d(a_s));/    .o_d(a_s),\n    .dbg_chain(dbg_a_s));/'
  e_i_s='s/^    \.o_d(ins_s));/    .o_d(ins_s),\n    '
  e_i_s+='.dbg_chain(dbg_i_s));/'
  e_ports='s/input  \[95:0\] i_c_rdata_x);/input  [95:0] i_c_rdata_x,\n  '
  e_ports+='output dbg_st, output dbg_grant_b, output dbg_last_b, output '
  e_ports+='dbg_a_tog_l, output [1:0] dbg_a_s, output dbg_grant_i, output '
  e_ports+='dbg_last_i, output dbg_i_tog_l, output [1:0] dbg_i_s);/'
  e_assign='/^module sdram_arbiter/,$ s/^endmodule/  assign dbg_st = st;\n  '
  e_assign+='assign dbg_grant_b = grant_b;\n  assign dbg_last_b = last_b;\n  '
  e_assign+='assign dbg_a_tog_l = a_tog_l;\n  assign dbg_grant_i = grant_i;\n  '
  e_assign+='assign dbg_last_i = last_i;\n  assign dbg_i_tog_l = ins_tog_l;\n'
  e_assign+='endmodule/'
  sed -e "${e_port}" -e "${e_chain}" -e "${e_a_s}" -e "${e_i_s}" \
    -e "${e_ports}" -e "${e_assign}" "$2.v" >"$2_dbg.v"
  if ! grep -q dbg_st "$2_dbg.v"; then
    echo "the netlist has no register named st: the exposure did not apply"
    exit 1
  fi
  if ! grep -q dbg_chain "$2_dbg.v"; then
    echo "the netlist has no synchronizer chain: the exposure did not apply"
    exit 1
  fi
}

main() {
  rm -rf "${OUT}"
  mkdir -p "${OUT}"
  cd "${OUT}"
  echo "sdram_arbiter"
  netlist "${SRC}" arb

  # As provas mais longas começam primeiro.
  start prove arb_dbg.v bmc 60 '-DFAIRNESS -DW=20' wait20
  start prove arb_dbg.v bmc 60 '-DFAIRNESS -DW=19' wait19
  start prove arb_dbg.v prove 30 '' safety
  start prove arb_dbg.v cover 40 '-DCOVER' cover

  # Mutantes do VHDL: cada defeito tem de fazer a prova de segurança falhar.
  start_mutant rdata_swap "s/a_rdata_i <= i_c_rdata;/a_rdata_i <= b_rdata_i;/"
  start_mutant no_wait_ctrl \
    "s/if i_c_ack_tog = c_req_i then/if true then/"
  start_mutant rdata_swap_i \
    "s/ins_rdata_i <= i_c_rdata;/ins_rdata_i <= b_rdata_i;/"
  wait

  expect "safety, unbounded (k-induction)" PASS safety
  expect "cover: every situation is reachable" PASS cover
  expect "a request is answered within 20 clocks (depth 60)" PASS wait20
  expect "19 clocks are not enough (the bound is tight)" FAIL wait19
  local m
  for m in rdata_swap no_wait_ctrl rdata_swap_i; do
    expect "mutant ${m} is caught" FAIL "mut_${m}"
  done
  finish "formal" "build/formal"
}

main "$@"
