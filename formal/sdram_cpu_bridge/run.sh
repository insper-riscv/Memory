#!/bin/bash
# Verificação formal da ponte da CPU com a SDRAM com o SymbiYosys (veja
# docs/pt-br/formal/formal.md). Precisa de ghdl, yosys, sby e do solver do
# engine (FORMAL_ENGINE), todos na imagem de toolchain do
# insper-riscv/Infra. Roda da raiz do repositório:
#   bash formal/sdram_cpu_bridge/run.sh
# As provas rodam lado a lado (veja formal/common.sh).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
readonly ROOT
readonly BLOCK=sdram_cpu_bridge
readonly SRC="${ROOT}/src/RAM/SoC/sdram/sdram_cpu_bridge.vhd"
readonly PROPS="${ROOT}/formal/sdram_cpu_bridge/props.sv"
readonly OUT="${ROOT}/build/formal_sdram_cpu_bridge"
fail=0
# shellcheck source=formal/common.sh
source "${ROOT}/formal/common.sh"

# netlist <vhdl> <nome>: o netlist e uma cópia que expõe o estado, as
# saídas dos sincronizadores e o toggle do pedido. Os generics da janela,
# se houver, vêm em NETLIST_G: as flags do ghdl, como -gword_offset=16.
netlist() {
  local work="${OUT}/work_$2"
  local -a gen=()
  read -ra gen <<<"${NETLIST_G:-}"
  mkdir -p "${work}"
  ghdl_run -a --std=08 --workdir="${work}" \
    "${ROOT}/src/common/src/utils_pkg.vhd" \
    "${ROOT}/src/common/src/config_pkg.vhd" \
    "$(formal_vhdl "${ROOT}/src/common/src/synchronizer.vhd" \
      "synchronizer_$2")" "$1"
  ghdl_run --synth --std=08 --workdir="${work}" --out=verilog \
    "${gen[@]}" sdram_cpu_bridge >"$2.v"
  cp "$2.v" "$2_dbg.v"
  expose "$2_dbg.v" st:1 ack_sync init_sync req_i
  if ! grep -q dbg_st "$2_dbg.v"; then
    echo "the netlist has no register named st: the exposure did not apply"
    exit 1
  fi
}

main() {
  rm -rf "${OUT}"
  mkdir -p "${OUT}"
  cd "${OUT}"
  local e m window_generics early_generics
  echo "sdram_cpu_bridge"
  netlist "${SRC}" bridge

  start prove bridge_dbg.v bmc 30 '' safety
  start prove bridge_dbg.v cover 40 '-DCOVER' cover

  # A janela da ponte no chip (bit mais significativo forçado e offset):
  # as mesmas propriedades, com o endereço que a janela dá, num netlist
  # com generics diferentes do padrão.
  window_generics="-gfixed_msb='1' -gword_offset=16"
  NETLIST_G="${window_generics}" netlist "${SRC}" window
  start prove window_dbg.v bmc 30 '-DWINDOW -DFMSB=1 -DWOFF=16' \
    safety_window
  start prove window_dbg.v cover 40 '-DWINDOW -DFMSB=1 -DWOFF=16 -DCOVER' \
    cover_window

  # Mutantes do VHDL: cada defeito tem de fazer a prova de segurança falhar.
  export MUT_DEPTH=30
  start_mutant wrong_rdata \
    "s/pending   <= i_c_rdata;/pending   <= i_wdata;/"
  start_mutant rdata_x_zero \
    "s/pending_x <= i_c_rdata_x;/pending_x <= (others => '0');/"
  start_mutant init_ignored "s/ and init_sync(0) = '1' then/ then/"
  start_mutant ack_unsynced \
    "s/if ack_sync(0) = req_i then/if i_ack_tog = req_i then/"
  start_mutant no_advance_wait \
    "s/            if i_mem_advance = '1' then/            if true then/"
  start_mutant write_as_read "s/we_l[[:space:]]*<= i_wren;/we_l <= '0';/"
  e="s/chip_addr(i_addr(addr_bits + 1 downto 2))/"
  e+="chip_addr(i_addr(addr_bits downto 1))/"
  start_mutant address_shifted "${e}"
  start_mutant request_lost \
    "s/req_i[[:space:]]*<= not req_i;/req_i <= req_i;/"
  start_mutant write_updates_rdata "s/if we_l = '0' then/if true then/"

  # Mutantes da janela: cada defeito tem de fazer a prova de segurança da
  # janela falhar (o netlist mantém os generics).
  export NETLIST_G="${window_generics}"
  MUT_DEFS="-DWINDOW -DFMSB=1 -DWOFF=16"
  start_mutant win_msb_free "s/v(addr_bits - 1) := fixed_msb;/null;/"
  start_mutant win_offset_lost \
    "s/v := v + to_unsigned(word_offset, addr_bits);/null;/"
  e="s/to_unsigned(word_offset, addr_bits)/"
  e+="to_unsigned(word_offset + 1, addr_bits)/"
  start_mutant win_offset_off "${e}"
  unset MUT_DEFS NETLIST_G

  # A ponte que mostra o dado lido junto com o ready (early_rdata), o
  # caminho de instruções sem cache: as mesmas propriedades, com o dado de
  # uma leitura terminada já sendo o capturado.
  early_generics="-gearly_rdata=true"
  NETLIST_G="${early_generics}" netlist "${SRC}" early
  start prove early_dbg.v bmc 30 '-DEARLY' safety_early
  start prove early_dbg.v cover 40 '-DEARLY -DCOVER' cover_early
  export NETLIST_G="${early_generics}"
  MUT_DEFS="-DEARLY"
  e="s/o_rdata   <= pending when show_pend else rdata_q;/"
  e+="o_rdata   <= rdata_q;/"
  start_mutant early_not_shown "${e}"
  start_mutant early_on_write "s/ and we_l = '0';/;/"
  unset MUT_DEFS NETLIST_G
  wait

  expect "safety, bounded (30 clocks)" PASS safety
  expect "cover: every situation is reachable" PASS cover
  expect "safety of the window, bounded (30 clocks)" PASS safety_window
  expect "cover of the window: the address is moved" PASS cover_window
  expect "safety with early_rdata, bounded (30 clocks)" PASS safety_early
  expect "cover with early_rdata" PASS cover_early
  for m in win_msb_free win_offset_lost win_offset_off early_not_shown \
    early_on_write; do
    expect "mutant ${m} is caught" FAIL "mut_${m}"
  done
  for m in wrong_rdata rdata_x_zero init_ignored ack_unsynced \
    no_advance_wait write_as_read address_shifted request_lost \
    write_updates_rdata; do
    expect "mutant ${m} is caught" FAIL "mut_${m}"
  done

  finish "formal sdram_cpu_bridge" "build/formal_sdram_cpu_bridge"
}

main "$@"
