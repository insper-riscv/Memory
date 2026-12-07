#!/bin/bash
# Verificação formal do axi_master_bridge com o SymbiYosys. Precisa de ghdl,
# yosys, sby e do solver do engine (FORMAL_ENGINE), todos na imagem de
# toolchain do insper-riscv/Infra. Roda da raiz do repositório:
#   bash formal/axi_master/run.sh
# As provas rodam lado a lado (veja formal/common.sh).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
readonly ROOT
readonly BLOCK=axi_master
readonly SRC="${ROOT}/src/barramento/SoC/axi_master_bridge.vhd"
readonly PROPS="${ROOT}/formal/axi_master/props.sv"
readonly OUT="${ROOT}/build/formal_axi"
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
    axi_master_bridge >"$2.v"
  local e_ports e_assign
  e_ports='s/input  i_m_rlast);/input  i_m_rlast,\n  output [1:0] dbg_st, '
  e_ports+='output dbg_awv, output dbg_wv, output dbg_arv, output dbg_we, '
  e_ports+='output [1:0] dbg_beat, output [1:0] dbg_last, '
  e_ports+='output [95:0] dbg_wdx, output [11:0] dbg_bex);/'
  e_assign='s/^endmodule/  assign dbg_st = st;\n  assign dbg_awv = awv;\n'
  e_assign+='  assign dbg_wv = wv;\n  assign dbg_arv = arv;\n'
  e_assign+='  assign dbg_we = we_l;\n  assign dbg_beat = beat;\n'
  e_assign+='  assign dbg_last = last_b;\n  assign dbg_wdx = wdx_l;\n'
  e_assign+='  assign dbg_bex = bex_l;\nendmodule/'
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
  echo "axi_master_bridge"
  netlist "${SRC}" bridge

  # A prova mais longa começa primeiro.
  start prove bridge_dbg.v bmc 40 "-DFAIRNESS -DW=${W:-20}" live
  start prove bridge_dbg.v prove 20 '' safety
  start prove bridge_dbg.v cover 40 '-DCOVER' cover

  # Mutantes do VHDL: cada defeito tem de fazer a prova de segurança falhar.
  local expr
  expr="s/o_m_bready[[:space:]]*<= '1' when st = ST_WR and awv = '0' "
  expr+="and wv = '0' else '0';/o_m_bready  <= '1' when st = ST_WR "
  expr+="else '0';/"
  start_mutant no_wait_aw "${expr}"
  start_mutant strb_wrong \
    "s/strb_l  <= i_byteena;/strb_l  <= (others => '1');/"
  start_mutant drop_w \
    "s/if wv = '1' and i_m_wready = '1' then/if wv = '1' then/"
  start_mutant ready_pulse "s/if i_mem_advance = '1' then/if true then/"
  start_mutant wlast_always \
    "s/o_m_wlast   <= '1' when beat = last_b else '0';/o_m_wlast <= '1';/"
  expr="s/o_m_arlen   <= \"00000011\" when last_b = 3 else \"00000000\";/"
  expr+="o_m_arlen <= \"00000001\" when last_b = 3 else \"00000000\";/"
  start_mutant arlen_wrong "${expr}"
  wait

  expect "safety, unbounded (k-induction)" PASS safety
  expect "cover: every situation is reachable" PASS cover
  expect "an access is done within W clocks" PASS live
  local m
  for m in no_wait_aw strb_wrong drop_w ready_pulse wlast_always \
    arlen_wrong; do
    expect "mutant ${m} is caught" FAIL "mut_${m}"
  done
  finish "formal axi" "build/formal_axi"
}

main "$@"
