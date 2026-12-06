#!/bin/bash
# Verificação formal do controlador da SRAM assíncrona com o SymbiYosys (veja
# docs/pt-br/formal/formal.md). Precisa de ghdl, yosys, sby e do solver do
# engine (FORMAL_ENGINE), todos na imagem de toolchain do
# insper-riscv/Infra. Roda da raiz do repositório:
#   bash formal/sram_ctrl/run.sh
# As provas são limitadas e rodam lado a lado (veja formal/common.sh). O chip
# tem 64 bytes: a lógica não depende do tamanho. A configuração A tem um
# clock em cada fase de leitura e de escrita (todo tempo do chip igual ao
# período do clock); a configuração B (-DCFG_B) tem três clocks em cada fase,
# para que a prova veja o número de clocks seguir os genéricos de tempo. Cada
# configuração tem um cenário de leitura e um de escrita (veja props.sv).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
readonly ROOT
readonly BLOCK=sram_ctrl
readonly SRC="${ROOT}/src/RAM/SoC/sram_ctrl.vhd"
readonly PROPS="${ROOT}/formal/sram_ctrl/props.sv"
readonly OUT="${ROOT}/build/formal_sram_ctrl"
fail=0
# shellcheck source=formal/common.sh
source "${ROOT}/formal/common.sh"

# netlist <vhdl> <nome> [A|B]: o netlist e uma cópia que expõe o estado.
netlist() {
  local cfg="${3:-${MUT_CFG:-A}}" work="${OUT}/work_$2"
  local -a times
  mkdir -p "${work}"
  if [ "${cfg}" = B ]; then
    times=(-gt_aa_ns=30 -gt_rc_ns=20 -gt_wc_ns=70 -gt_sce_ns=20
      -gt_aw_ns=20 -gt_pwe_ns=30 -gt_sd_ns=20 -gt_ha_ns=20 -gt_hd_ns=0)
  else
    times=(-gt_aa_ns=10 -gt_rc_ns=10 -gt_wc_ns=10 -gt_sce_ns=10
      -gt_aw_ns=10 -gt_pwe_ns=10 -gt_sd_ns=10 -gt_ha_ns=10 -gt_hd_ns=0)
  fi
  ghdl_run -a --std=08 --workdir="${work}" \
    "${ROOT}/src/common/src/utils_pkg.vhd" \
    "${ROOT}/src/common/src/config_pkg.vhd" \
    "${ROOT}/src/latency/SoC/latency_counter.vhd" \
    "${ROOT}/src/ROM/SoC/chip_timing_pkg.vhd" \
    "${ROOT}/src/RAM/SoC/ram_pkg.vhd" "$1"
  ghdl_run --synth --std=08 --workdir="${work}" --out=verilog \
    -gclk_period_ns=10 -gsize_bytes=64 "${times[@]}" sram_ctrl >"$2.v"
  cp "$2.v" "$2_dbg.v"
  expose "$2_dbg.v" st:2
  if ! grep -q dbg_st "$2_dbg.v"; then
    echo "the netlist has no register named st: the exposure did not apply"
    exit 1
  fi
}

# mutant <cfg> <cenário> <profundidade> <nome> <sed>: cada defeito do VHDL
# tem de fazer a prova de segurança do seu cenário falhar.
mutant() {
  MUT_CFG="$1" MUT_DEFS="$([ "$1" = B ] && echo -DCFG_B) -DSC_$2" \
  MUT_DEPTH="$3" start_mutant "$4" "$5"
}

main() {
  rm -rf "${OUT}"
  mkdir -p "${OUT}"
  cd "${OUT}"
  echo "sram_ctrl"
  netlist "${SRC}" a A
  netlist "${SRC}" b B

  export FORMAL_TIMEOUT="${FORMAL_TIMEOUT:-1500}"
  start prove a_dbg.v bmc 44 '-DSC_WRITE' safety_a_write
  start prove a_dbg.v cover 44 '-DSC_WRITE -DCOVER' cover_a_write
  start prove a_dbg.v bmc 24 '-DSC_READ' safety_a_read
  start prove a_dbg.v cover 24 '-DSC_READ -DCOVER' cover_a_read
  start prove b_dbg.v bmc 34 '-DCFG_B -DSC_WRITE' safety_b_write
  start prove b_dbg.v cover 34 '-DCFG_B -DSC_WRITE -DCOVER' cover_b_write
  start prove b_dbg.v bmc 40 '-DCFG_B -DSC_READ' safety_b_read
  start prove b_dbg.v cover 40 '-DCFG_B -DSC_READ -DCOVER' cover_b_read

  # Mutantes do VHDL: cada defeito tem de fazer a prova de segurança do seu
  # cenário falhar.
  local expr
  expr="s/lb_n_q  <= not be_q(2 \* half_n);/"
  expr+="lb_n_q  <= not be_q(2 * half_n + 1);/"
  mutant A WRITE 44 lanes_swapped "${expr}"
  expr='s/elsif be_q(2 \* half_n + 1 downto 2 \* half_n) = "00" then/'
  expr+='elsif be_q(2 * half_n + 1 downto 2 * half_n) = "11" then/'
  mutant A WRITE 44 empty_half_written "${expr}"
  mutant A WRITE 44 stride_two \
    "s/addr_q <= addr_q + 1;/addr_q <= addr_q + 2;/"
  expr='s/o_rdata      <= rdata_q(XLEN - 1 downto 0);/'
  expr+='o_rdata      <= pend_q(XLEN - 1 downto 0);/'
  mutant A READ 24 data_early "${expr}"
  mutant A READ 24 window_ignored \
    "s/if acc_outw = '1' then/if false then/"
  mutant A READ 24 data_bus_in_read \
    "/ub_n_q  <= '0';/{n;s/dq_oe_q <= '0';/dq_oe_q <= '1';/}"
  mutant A WRITE 44 oe_with_we \
    "s/we_n_q <= '0';/we_n_q <= '0'; oe_n_q <= '0';/"
  expr='s/N_WL[[:space:]]*: positive := '
  expr+='max_natural(cycles_of(t_pwe_ns, clk_period_ns, margin_ns),/'
  expr+='N_WL : positive := max_natural(1,/'
  mutant B WRITE 34 we_pulse_dropped "${expr}"
  expr='s/max_natural(cycles_of(t_wc_ns, clk_period_ns, margin_ns), '
  expr+='N_WL + 2) - N_WL - 1/1/'
  mutant B WRITE 34 we_high_wc_dropped "${expr}"
  expr='s/cycles_of(max_natural(t_aa_ns, t_rc_ns), clk_period_ns, margin_ns)/'
  expr+='cycles_of(t_rc_ns, clk_period_ns, margin_ns)/'
  mutant B READ 40 read_wait_rc_only "${expr}"
  wait

  local sc m label
  for sc in write read; do
    label="configuration A, scenario ${sc}: pins, bytes, phases, data and "
    label+="contract (bounded)"
    expect "${label}" PASS "safety_a_${sc}"
    expect "configuration A, scenario ${sc}: cover" PASS "cover_a_${sc}"
    label="configuration B (three clocks per phase), scenario ${sc}: "
    label+="the same properties (bounded)"
    expect "${label}" PASS "safety_b_${sc}"
    expect "configuration B, scenario ${sc}: cover" PASS "cover_b_${sc}"
  done
  for m in lanes_swapped empty_half_written stride_two data_early \
    window_ignored data_bus_in_read oe_with_we we_pulse_dropped \
    we_high_wc_dropped read_wait_rc_only; do
    expect "mutant ${m} is caught" FAIL "mut_${m}"
  done

  finish "formal sram_ctrl" "build/formal_sram_ctrl"
}

main "$@"
