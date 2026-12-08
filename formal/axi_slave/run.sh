#!/bin/bash
# Verificação formal do axi_slave_word_bridge com o SymbiYosys. Precisa de
# ghdl, yosys, sby e do solver do engine (FORMAL_ENGINE), todos na imagem de
# toolchain do insper-riscv/Infra. Roda da raiz do repositório:
#   bash formal/axi_slave/run.sh
# As provas rodam lado a lado (veja formal/common.sh).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
readonly ROOT
readonly BLOCK=axi_slave
readonly SRC="${ROOT}/src/barramento/SoC/axi_slave_word_bridge.vhd"
readonly PROPS="${ROOT}/formal/axi_slave/props.sv"
readonly OUT="${ROOT}/build/formal_axi_slave"
fail=0
# shellcheck source=formal/common.sh
source "${ROOT}/formal/common.sh"

# netlist <vhdl> <nome>: o netlist e uma cópia que expõe os registradores
# de estado que os invariantes leem (a lógica é a mesma).
netlist() {
  local work="${OUT}/work_$2"
  mkdir -p "${work}"
  ghdl_run -a --std=08 --workdir="${work}" \
    "${ROOT}/src/common/src/utils_pkg.vhd" \
    "${ROOT}/src/common/src/config_pkg.vhd" "$1"
  ghdl_run --synth --std=08 --workdir="${work}" --out=verilog \
    axi_slave_word_bridge >"$2.v"
  local e_ports e_assign
  e_ports='s/input  \[95:0\] i_rdata_x);/input  [95:0] i_rdata_x,\n  '
  e_ports+='output [2:0] dbg_st, output dbg_we, output dbg_bad, '
  e_ports+='output dbg_fast, output [1:0] dbg_k, output [7:0] dbg_left);/'
  e_assign='s/^endmodule/  assign dbg_st = st;\n  assign dbg_we = we_l;\n'
  e_assign+='  assign dbg_bad = bad_l;\n  assign dbg_fast = fast_l;\n'
  e_assign+='  assign dbg_k = k;\n  assign dbg_left = left_l;\nendmodule/'
  sed -e "${e_ports}" -e "${e_assign}" "$2.v" >"$2_dbg.v"
  if ! grep -q dbg_st "$2_dbg.v"; then
    echo "the netlist has no register named st: the exposure did not apply"
    exit 1
  fi
}

main() {
  rm -rf "${OUT}"
  mkdir -p "${OUT}"
  cd "${OUT}"
  echo "axi_slave_word_bridge"
  netlist "${SRC}" bridge

  # As provas mais longas começam primeiro.
  start prove bridge_dbg.v bmc 55 '' safety
  start prove bridge_dbg.v bmc 50 "-DFAIRNESS -DW=${W:-40}" live
  start prove bridge_dbg.v cover 40 '-DCOVER' cover

  # Mutantes do VHDL: cada defeito tem de fazer a prova de segurança falhar.
  local expr
  start_mutant read_over_write \
    "s/ and i_s_awvalid = '0' else '0';/ else '0';/"
  start_mutant aw_twice \
    "s/awr[[:space:]]*<= '1' when st = ST_IDLE else '0';/awr <= '1';/"
  expr="s/(fast_l = '1' and k = last_k) or (fast_l = '0' and left_l = 0)) "
  expr+="else '0'/(fast_l = '1' and k = 2) or (fast_l = '0' and left_l = 0)) "
  expr+="else '0'/"
  start_mutant rlast_early "${expr}"
  start_mutant serves_unaligned \
    "s/ or a(1 downto 0) \\/= \"00\" then/ then/"
  expr="s/            if i_s_bready = '1' then/"
  expr+="            if true then/"
  start_mutant no_wait_resp "${expr}"
  start_mutant advance_early "s/if i_ready = '1' then/if true then/"
  wait

  expect "safety, 55 clocks from reset" PASS safety
  expect "cover: every situation is reachable" PASS cover
  expect "an access is done within W clocks" PASS live
  local m
  for m in read_over_write aw_twice rlast_early serves_unaligned \
    no_wait_resp advance_early; do
    expect "mutant ${m} is caught" FAIL "mut_${m}"
  done
  finish "formal axi" "build/formal_axi_slave"
}

main "$@"
