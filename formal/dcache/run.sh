#!/bin/bash
# Verificação formal da cache de dados no modo write-through com o
# SymbiYosys (veja docs/pt-br/formal/formal.md). Precisa de ghdl, yosys, sby
# e do solver do engine (FORMAL_ENGINE), todos na imagem de toolchain do
# insper-riscv/Infra. Roda da raiz do repositório:
#   bash formal/dcache/run.sh
# As provas são limitadas e rodam lado a lado (veja formal/common.sh). A
# cache tem duas linhas de 128 bits (size_bits = 256): a lógica não depende
# do tamanho. As provas rodam para cada largura da janela de tag em
# FORMAL_WINDOWS (padrão "26 27": 64 MiB e 128 MiB); os mutantes rodam na
# largura padrão.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
readonly ROOT
readonly BLOCK=dcache
readonly SRC="${ROOT}/src/cache/SoC/dcache.vhd"
readonly PROPS="${ROOT}/formal/dcache/props.sv"
readonly OUT="${ROOT}/build/formal_dcache"
fail=0
# shellcheck source=formal/common.sh
source "${ROOT}/formal/common.sh"

# netlist <vhdl> <nome> [window_bits]: o netlist e uma cópia que expõe os
# bits de validade e a flag de invalidação.
netlist() {
  local work="${OUT}/work_$2"
  mkdir -p "${work}"
  ghdl_run -a --std=08 --workdir="${work}" \
    "${ROOT}/src/common/src/utils_pkg.vhd" \
    "${ROOT}/src/common/src/config_pkg.vhd" \
    "${ROOT}/src/cache/SoC/cache_pkg.vhd" "$1"
  ghdl_run --synth --std=08 --workdir="${work}" --out=verilog \
    -gsize_bits=256 -gwrite_through=true "-gwindow_bits=${3:-26}" \
    dcache >"$2.v"
  cp "$2.v" "$2_dbg.v"
  expose "$2_dbg.v" valid:1 inv_run
  if ! grep -q dbg_valid "$2_dbg.v"; then
    echo "the netlist has no register named valid: the exposure did not apply"
    exit 1
  fi
}

main() {
  rm -rf "${OUT}"
  mkdir -p "${OUT}"
  cd "${OUT}"
  local m w e windows
  local -a ws
  echo "dcache"
  windows="${FORMAL_WINDOWS:-26 27}"
  read -ra ws <<<"${windows}"
  for w in "${ws[@]}"; do
    netlist "${SRC}" "dc_w${w}" "${w}"
    start prove "dc_w${w}_dbg.v" bmc 24 "-DWINDOW=${w} -DDATA" \
      "stores_w${w}"
    start prove "dc_w${w}_dbg.v" bmc 40 "-DWINDOW=${w} -DINV" \
      "invalidate_w${w}"
    start prove "dc_w${w}_dbg.v" cover 24 "-DWINDOW=${w} -DDATA -DCOVER" \
      "cover_w${w}"
    start prove "dc_w${w}_dbg.v" cover 40 "-DWINDOW=${w} -DINV -DCOVER" \
      "cover_inv_w${w}"
    start prove "dc_w${w}_dbg.v" bmc 22 "-DWINDOW=${w} -DREGION" \
      "region_w${w}"
    start prove "dc_w${w}_dbg.v" cover 40 "-DWINDOW=${w} -DREGION -DCOVER" \
      "cover_region_w${w}"
  done

  # Mutantes do VHDL: cada defeito tem de fazer uma prova falhar.
  export MUT_DEPTH=24 MUT_DEFS='-DDATA'
  e="/if st = S_LOOK and hit = '1' and i_wren = '1' and is_rom = '0' and "
  e+="i_bypass = '0' and is_scr = '0' then/{n;s/wr_q <= '1';/wr_q <= '0';/}"
  start_mutant hit_store_not_cached "${e}"
  start_mutant hit_store_data_lost \
    "s/wr_d_q <= i_wdata;/wr_d_q <= (others => '0');/"
  start_mutant hit_store_byteena_lost \
    "s/wr_b_q <= i_byteena;/wr_b_q <= (others => '1');/"
  start_mutant hit_store_address_lost \
    "s/wr_a_q <= i_addr(INDEX_BITS + 3 downto 2);/wr_a_q <= (others => '0');/"
  e="s/elsif (write_through or is_rom = '1' or i_bypass = '1') and "
  e+="i_wren = '1' then/elsif (is_rom = '1' or i_bypass = '1') and "
  e+="i_wren = '1' then/"
  start_mutant write_back_on_hit "${e}"
  start_mutant byteena_lost \
    "s/d_be_i    <= i_byteena;/d_be_i    <= (others => '1');/"
  e="s/i_d_rdata_x(XLEN - 1 downto 0)[[:space:]]*when cnt = \"01\" else/"
  e+="i_d_rdata_x(2 * XLEN - 1 downto XLEN) when cnt = \"01\" else/"
  start_mutant fill_word_swapped "${e}"
  e="s/hit     <= valid_rd and not rq_q when tag_rd = req_tag else '0';/"
  e+="hit     <= valid_rd and not rq_q;/"
  start_mutant hit_ignores_tag "${e}"
  e="s/hit     <= valid_rd and not rq_q when tag_rd = req_tag else '0';/"
  e+="hit     <= '1' when tag_rd = req_tag else '0';/"
  start_mutant hit_ignores_valid "${e}"
  start_mutant store_acked_early \
    "s/            st        <= S_WT_WAIT;/            st        <= S_DONE;/"
  start_mutant store_data_lost \
    "s/d_wdata_i <= i_wdata;/d_wdata_i <= (others => '0');/"
  wait
  # O mutante da invalidação precisa do modo INV.
  export MUT_DEPTH=40 MUT_DEFS='-DINV'
  mutant_run inv_inverted "s/if inv_run = '1' then/if inv_run = '0' then/"
  # Os mutantes da região precisam do modo REGION.
  export MUT_DEPTH=22 MUT_DEFS='-DREGION'
  e="s/if in_region(i, rq_first, rq_off, rq_all) and dirty(i) = '0' then/"
  e+="if false then/"
  start_mutant region_ignored "${e}"
  start_mutant fill_stays_valid \
    "s/valid(ci) <= not stale;/valid(ci) <= '1';/"
  e="/if (st = S_FILL_REQ or st = S_FILL_WAIT or st = S_FILL_GET)$/"
  e+="{N;s/.*/                    if false then/}"
  start_mutant fill_not_marked "${e}"
  e="s/return all_lines = '1' or (to_unsigned(i, first'length) - first) "
  e+="<= off;/return all_lines = '1' or (to_unsigned(i, first'length) - "
  e+="first) < off;/"
  start_mutant region_one_short "${e}"
  wait

  for w in "${ws[@]}"; do
    e="store order and data of every hit and fill (bounded, 24 clocks, "
    e+="window ${w})"
    expect "${e}" PASS "stores_w${w}"
    e="a flush with invalidation leaves every line invalid (bounded, 40 "
    e+="clocks, window ${w})"
    expect "${e}" PASS "invalidate_w${w}"
    e="cover: a store, a load after a fill and a load hit are reachable "
    e+="(window ${w})"
    expect "${e}" PASS "cover_w${w}"
    expect "cover: a flush with invalidation is reachable (window ${w})" \
      PASS "cover_inv_w${w}"
    e="after a region, a load is the current data of the lower memory "
    e+="(bounded, 22 clocks, window ${w})"
    expect "${e}" PASS "region_w${w}"
    e="cover: a region that changes the word and loads before and after it "
    e+="are reachable (window ${w})"
    expect "${e}" PASS "cover_region_w${w}"
  done
  for m in region_ignored fill_stays_valid fill_not_marked \
    region_one_short; do
    expect "mutant ${m} is caught" FAIL "mut_${m}"
  done
  for m in hit_store_not_cached hit_store_data_lost hit_store_byteena_lost \
    hit_store_address_lost write_back_on_hit byteena_lost \
    fill_word_swapped hit_ignores_tag hit_ignores_valid store_acked_early \
    store_data_lost inv_inverted; do
    expect "mutant ${m} is caught" FAIL "mut_${m}"
  done

  finish "formal dcache" "build/formal_dcache"
}

main "$@"
