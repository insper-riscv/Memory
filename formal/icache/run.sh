#!/bin/bash
# Verificação formal da cache de instruções com o SymbiYosys (veja
# docs/pt-br/formal/formal.md). Precisa de ghdl, yosys, sby e do solver do
# engine (FORMAL_ENGINE), todos na imagem de toolchain do
# insper-riscv/Infra. Roda da raiz do repositório:
#   bash formal/icache/run.sh
# As provas são limitadas e rodam lado a lado (veja formal/common.sh). A
# cache tem duas linhas de 128 bits (size_bits = 256): a lógica não depende
# do tamanho. As provas rodam para cada largura da janela de tag em
# FORMAL_WINDOWS (padrão "26 27": 64 MiB e 128 MiB); os mutantes rodam na
# largura padrão.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
readonly ROOT
readonly BLOCK=icache
readonly SRC="${ROOT}/src/cache/SoC/icache.vhd"
readonly PROPS="${ROOT}/formal/icache/props.sv"
readonly OUT="${ROOT}/build/formal_icache"
fail=0
# shellcheck source=formal/common.sh
source "${ROOT}/formal/common.sh"

# netlist <vhdl> <nome> [window_bits]: o netlist e uma cópia com os sinais
# expostos.
netlist() {
  local work="${OUT}/work_$2"
  mkdir -p "${work}"
  ghdl_run -a --std=08 --workdir="${work}" \
    "${ROOT}/src/common/src/utils_pkg.vhd" \
    "${ROOT}/src/common/src/config_pkg.vhd" \
    "${ROOT}/src/cache/SoC/cache_pkg.vhd" "$1"
  ghdl_run --synth --std=08 --workdir="${work}" --out=verilog \
    -gsize_bits=256 "-gwindow_bits=${3:-26}" icache >"$2.v"
  cp "$2.v" "$2_dbg.v"
  expose "$2_dbg.v"
}

main() {
  rm -rf "${OUT}"
  mkdir -p "${OUT}"
  cd "${OUT}"
  local m w e windows
  local -a ws
  echo "icache"
  windows="${FORMAL_WINDOWS:-26 27}"
  read -ra ws <<<"${windows}"
  for w in "${ws[@]}"; do
    netlist "${SRC}" "ic_w${w}" "${w}"
    start prove "ic_w${w}_dbg.v" bmc 28 "-DWINDOW=${w}" "safety_w${w}"
    start prove "ic_w${w}_dbg.v" cover 28 "-DWINDOW=${w} -DCOVER" \
      "cover_w${w}"
    start prove "ic_w${w}_dbg.v" bmc 32 "-DWINDOW=${w} -DREGION" \
      "region_w${w}"
    start prove "ic_w${w}_dbg.v" cover 32 "-DWINDOW=${w} -DREGION -DCOVER" \
      "cover_region_w${w}"
  done

  # Mutantes do VHDL: cada defeito tem de fazer a prova de segurança falhar.
  export MUT_DEPTH=28
  start_mutant invalidate_keeps \
    "s/^ \{20\}blocked <= '1';/                    null;/"
  e="s/early_ok  <= sel_eff and (not blocked) when/"
  e+="early_ok  <= sel_eff when/"
  start_mutant hit_while_blocked "${e}"
  e="s/tag_match <= '1' when tag_rd = (flash_q \& "
  e+="addr_q(window_bits - 1 downto TAG_LOW)) else '0';/tag_match <= '1';/"
  start_mutant tag_always_matches "${e}"
  e="s/addr_same <= '1' when (not check_addr) or addr_q = i_addr else '0';/"
  e+="addr_same <= '1';/"
  start_mutant ready_without_addr "${e}"
  e="s/i_d_rdata_x(XLEN - 1 downto 0)[[:space:]]*when cnt = \"01\" else/"
  e+="i_d_rdata_x(2 * XLEN - 1 downto XLEN) when cnt = \"01\" else/"
  start_mutant fill_word_swapped "${e}"
  e="s/early_ok  <= sel_eff and (not blocked) when/"
  e+="early_ok  <= (not blocked) when/"
  start_mutant hit_without_sel "${e}"
  start_mutant partial_line "s/o_d_line    <= d_line_i;/o_d_line    <= '0';/"
  wait
  # Os mutantes da região precisam do modo REGION.
  export MUT_DEPTH=32 MUT_DEFS='-DREGION'
  start_mutant region_ignored \
    "s/pend_first <= rq_first;/pend_first <= rq_first + 1;/"
  start_mutant big_region_partial \
    "s/if span_m1 >= LINES - 1 then/if false then/"
  wait
  export MUT_DEPTH=28
  unset MUT_DEFS

  for w in "${ws[@]}"; do
    e="hit data, invalidation and bus requests (bounded, 28 clocks, "
    e+="window ${w})"
    expect "${e}" PASS "safety_w${w}"
    e="cover: a hit on the watched word, a miss and an invalidation during "
    e+="a fill are reachable (window ${w})"
    expect "${e}" PASS "cover_w${w}"
    e="after a region, a hit is the current data (bounded, 32 clocks, "
    e+="window ${w})"
    expect "${e}" PASS "region_w${w}"
    e="cover: a region that changes the word, a hit on the old data and a "
    e+="region off the index are reachable (window ${w})"
    expect "${e}" PASS "cover_region_w${w}"
  done
  for m in region_ignored big_region_partial; do
    expect "mutant ${m} is caught" FAIL "mut_${m}"
  done
  for m in invalidate_keeps hit_while_blocked tag_always_matches \
    ready_without_addr fill_word_swapped hit_without_sel partial_line; do
    expect "mutant ${m} is caught" FAIL "mut_${m}"
  done

  finish "formal icache" "build/formal_icache"
}

main "$@"
