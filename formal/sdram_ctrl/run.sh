#!/bin/bash
# Verificação formal do controlador da SDRAM com o SymbiYosys (veja
# docs/pt-br/formal/formal.md). Precisa de ghdl, yosys, sby e do solver do
# engine (FORMAL_ENGINE), todos na imagem de toolchain do
# insper-riscv/Infra. Roda da raiz do repositório:
#   bash formal/sdram_ctrl/run.sh
# As provas são limitadas (só a inicialização leva cerca de cem clocks) e
# rodam lado a lado (veja formal/common.sh).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
readonly ROOT
readonly BLOCK=sdram_ctrl
readonly SRC="${ROOT}/src/RAM/SoC/sdram/sdram_ctrl.vhd"
readonly PROPS="${ROOT}/formal/sdram_ctrl/props.sv"
readonly OUT="${ROOT}/build/formal_sdram_ctrl"
fail=0
# shellcheck source=formal/common.sh
source "${ROOT}/formal/common.sh"

# netlist <vhdl> <nome> [período do clock em ps] [largura do DQ em bits]
# [latência CAS]: a espera de 200 us e o período de refresh encolhem para
# INIT e REFC clocks; os tempos do chip continuam os do projeto.
netlist() {
  local work="${OUT}/work_$2"
  mkdir -p "${work}"
  ghdl_run -a --std=08 --workdir="${work}" \
    "${ROOT}/src/common/src/utils_pkg.vhd" \
    "${ROOT}/src/common/src/config_pkg.vhd" \
    "${ROOT}/src/RAM/SoC/sdram/sdram_pkg.vhd" \
    "${ROOT}/src/ROM/SoC/chip_timing_pkg.vhd" \
    "$(formal_vhdl "${ROOT}/src/common/src/synchronizer.vhd" \
      "synchronizer_$2")" "$1"
  ghdl_run --synth --std=08 --workdir="${work}" --out=verilog \
    -gtck_ps="${3:-7000}" -gdq_width="${4:-16}" -gcas_ck="${5:-3}" \
    -ginit_cycles=6 -grefresh_cycles=24 sdram_ctrl >"$2.v"
  cp "$2.v" "$2_dbg.v"
  expose "$2_dbg.v"
}

main() {
  rm -rf "${OUT}"
  mkdir -p "${OUT}"
  cd "${OUT}"
  local m l
  echo "sdram_ctrl"
  netlist "${SRC}" ctrl
  # O mesmo controlador no clock de 10 ns (100 MHz): tRCD e tRP em 2
  # ciclos, tRC em 6 e tRFC em 7.
  netlist "${SRC}" ctrl10 10000
  # O chip de 32 bits (DE2-115): rajada de um beat, DQM de 4 bits e
  # endereço de palavra de 25 bits.
  netlist "${SRC}" ctrl32 7000 32
  # Latência CAS 2 no clock de 7,5 ns (133,33 MHz): tRCD e tRP em 2
  # ciclos, tRC em 8 e tRFC em 9.
  netlist "${SRC}" ctrlcl2 7500 16 2

  # As provas mais longas começam primeiro.
  start prove ctrl_dbg.v bmc 150 '' safety
  start prove ctrl_dbg.v cover 150 '-DCOVER' cover

  start prove ctrl32_dbg.v bmc 150 '-DDQ=32' safety32
  start prove ctrl32_dbg.v cover 150 '-DCOVER -DDQ=32' cover32

  start prove ctrlcl2_dbg.v bmc 150 \
    '-DCL=2 -DC_RCD=2 -DC_RP=2 -DC_RC=8' safetycl2
  start prove ctrlcl2_dbg.v cover 150 \
    '-DCOVER -DCL=2 -DC_RCD=2 -DC_RP=2 -DC_RC=8' covercl2

  start prove ctrl10_dbg.v bmc 150 \
    '-DC_RCD=2 -DC_RP=2 -DC_RC=6 -DC_RFC=7' safety10
  start prove ctrl10_dbg.v cover 150 \
    '-DCOVER -DC_RCD=2 -DC_RP=2 -DC_RC=6 -DC_RFC=7' cover10

  # Mutantes do VHDL: cada defeito tem de fazer a prova de segurança falhar.
  export MUT_DEPTH=150
  start_mutant no_precharge "s/st <= ST_INIT_PRE;/st <= ST_INIT_REF;/"
  start_mutant few_refreshes \
    "s/if init_ref = INIT_REFRESHES - 1 then/if init_ref = 1 then/"
  start_mutant init_wait_short \
    "s/wcnt     <= init_cycles;/wcnt     <= 1;/"
  start_mutant mode_wrong \
    "s/o_dram_addr <= MODE_A;/o_dram_addr <= (others => '0');/"
  start_mutant init_done_early \
    "s/when ST_INIT_PRE =>/when ST_INIT_PRE =>\n            init_i <= '1';/"
  start_mutant trcd_short \
    "s/goto_after(C_RCD, ST_RW);/goto_after(1, ST_RW);/"
  start_mutant trp_short \
    "s/goto_after(C_RP, ST_INIT_REF);/goto_after(1, ST_INIT_REF);/"
  l="s/act_cnt <= C_RFC;/act_cnt <= 0;/;"
  l+="s/goto_after(C_RFC, ST_IDLE);/goto_after(2, ST_IDLE);/"
  start_mutant trfc_short "${l}"
  start_mutant trc_short "s/act_cnt <= ACT_TO_ACT;/act_cnt <= 1;/"
  start_mutant refresh_never "s/ref_due <= '1';/ref_due <= '0';/"
  wait

  l="init sequence, chip timings, refresh period and answers "
  l+="(bounded, 150 clocks)"
  expect "${l}" PASS safety
  expect "cover: init, refresh, word and line reads and writes are reachable" \
    PASS cover
  l="32-bit chip: init sequence with the burst-of-1 mode register, chip "
  l+="timings, refresh period and answers"
  expect "${l}" PASS safety32
  expect "32-bit chip: cover of init, refresh, word and line reads and writes" \
    PASS cover32
  l="10 ns clock: init sequence, chip timings (2, 2, 6, 7 cycles), refresh "
  l+="period and answers"
  expect "${l}" PASS safety10
  expect "10 ns clock: cover of init, refresh, word and line reads and writes" \
    PASS cover10
  l="CAS latency 2 at 7.5 ns: init sequence with its mode register, chip "
  l+="timings, refresh period and answers"
  expect "${l}" PASS safetycl2
  l="CAS latency 2 at 7.5 ns: cover of init, refresh, word and line reads "
  l+="and writes"
  expect "${l}" PASS covercl2
  for m in no_precharge few_refreshes init_wait_short mode_wrong \
    init_done_early trcd_short trp_short trfc_short trc_short \
    refresh_never; do
    expect "mutant ${m} is caught" FAIL "mut_${m}"
  done

  finish "formal sdram_ctrl" "build/formal_sdram_ctrl"
}

main "$@"
