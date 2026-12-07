"""Verificação formal da cache de instruções.

Veja docs/pt-br/formal/formal.md. Precisa de ghdl, yosys, sby e do
solver do engine (FORMAL_ENGINE), todos na imagem de toolchain do
insper-riscv/Infra.

Roda da raiz do repositório::

    uv run --no-project python -m formal.icache.run

As provas são limitadas e rodam lado a lado (veja formal/common.py). A
cache tem duas linhas de 128 bits (size_bits = 256): a lógica não
depende do tamanho. As provas rodam para cada largura da janela de tag
em FORMAL_WINDOWS (padrão "26 27": 64 MiB e 128 MiB); os mutantes rodam
na largura padrão.
"""

import os
import sys
from pathlib import Path

from formal import common

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src/cache/SoC/icache.vhd"
BLOCK = common.Block(
    "icache",
    SRC,
    ROOT / "formal/icache/props.sv",
    ROOT / "build/formal_icache",
)

UTILS = ROOT / "src/common/src/utils_pkg.vhd"
CONFIG = ROOT / "src/common/src/config_pkg.vhd"
CACHE_PKG = ROOT / "src/cache/SoC/cache_pkg.vhd"
DEFAULT_WINDOW = "26"


def windows() -> list[str]:
    """Larguras da janela de tag (FORMAL_WINDOWS; padrão "26 27")."""
    return (os.environ.get("FORMAL_WINDOWS") or "26 27").split()


def netlist(vhdl: Path, name: str, window: str = DEFAULT_WINDOW) -> None:
    """Gera o netlist e uma cópia com os sinais expostos."""
    common.synthesize(
        BLOCK.out,
        common.Netlist(
            name,
            "icache",
            [UTILS, CONFIG, CACHE_PKG, vhdl],
            generics=[
                "-gsize_bits=256",
                f"-gwindow_bits={window}",
            ],
            exposed=[],
        ),
    )


def netlists() -> None:
    """Gera o netlist de cada largura de janela."""
    for window in windows():
        netlist(SRC, f"ic_w{window}", window)


# (netlist, modo, profundidade, defines, tag) de cada largura {w}.
PROOFS = (
    ("ic_w{w}_dbg.v", "bmc", "28", "-DWINDOW={w}", "safety_w{w}"),
    ("ic_w{w}_dbg.v", "cover", "28", "-DWINDOW={w} -DCOVER", "cover_w{w}"),
    ("ic_w{w}_dbg.v", "bmc", "32", "-DWINDOW={w} -DREGION", "region_w{w}"),
    (
        "ic_w{w}_dbg.v",
        "cover",
        "32",
        "-DWINDOW={w} -DREGION -DCOVER",
        "cover_region_w{w}",
    ),
)
# (rótulo, veredito esperado, tag) de cada largura {w}.
EXPECTATIONS = (
    (
        "hit data, invalidation and bus requests (bounded, 28 clocks, "
        "window {w})",
        "PASS",
        "safety_w{w}",
    ),
    (
        "cover: a hit on the watched word, a miss and an invalidation "
        "during a fill are reachable (window {w})",
        "PASS",
        "cover_w{w}",
    ),
    (
        "after a region, a hit is the current data (bounded, 32 clocks, "
        "window {w})",
        "PASS",
        "region_w{w}",
    ),
    (
        "cover: a region that changes the word, a hit on the old data and a "
        "region off the index are reachable (window {w})",
        "PASS",
        "cover_region_w{w}",
    ),
)
# Os mutantes rodam na largura padrão da janela.
MUTANT_EXPECTATIONS = (
    ("mutant region_ignored is caught", "FAIL", "mut_region_ignored"),
    ("mutant big_region_partial is caught", "FAIL", "mut_big_region_partial"),
    ("mutant invalidate_keeps is caught", "FAIL", "mut_invalidate_keeps"),
    ("mutant hit_while_blocked is caught", "FAIL", "mut_hit_while_blocked"),
    ("mutant tag_always_matches is caught", "FAIL", "mut_tag_always_matches"),
    ("mutant ready_without_addr is caught", "FAIL", "mut_ready_without_addr"),
    ("mutant fill_word_swapped is caught", "FAIL", "mut_fill_word_swapped"),
    ("mutant hit_without_sel is caught", "FAIL", "mut_hit_without_sel"),
    ("mutant partial_line is caught", "FAIL", "mut_partial_line"),
)
# Cada grupo começa junto e é esperado antes do seguinte.
MUTANTS = (
    (
        common.Mutant(
            "invalidate_keeps",
            "s/^ \\{20\\}blocked <= '1';/                    null;/",
            "28",
            "",
        ),
        common.Mutant(
            "hit_while_blocked",
            "s/early_ok  <= sel_eff and (not blocked) when/early_ok  <= "
            "sel_eff when/",
            "28",
            "",
        ),
        common.Mutant(
            "tag_always_matches",
            "s/tag_match <= '1' when tag_rd = (flash_q \\& "
            "addr_q(window_bits - 1 downto TAG_LOW)) else '0';/tag_match <= "
            "'1';/",
            "28",
            "",
        ),
        common.Mutant(
            "ready_without_addr",
            "s/addr_same <= '1' when (not check_addr) or addr_q = i_addr "
            "else '0';/addr_same <= '1';/",
            "28",
            "",
        ),
        common.Mutant(
            "fill_word_swapped",
            's/i_d_rdata_x(XLEN - 1 downto 0)[[:space:]]*when cnt = "01" '
            'else/i_d_rdata_x(2 * XLEN - 1 downto XLEN) when cnt = "01" '
            "else/",
            "28",
            "",
        ),
        common.Mutant(
            "hit_without_sel",
            "s/early_ok  <= sel_eff and (not blocked) when/early_ok  <= "
            "(not blocked) when/",
            "28",
            "",
        ),
        common.Mutant(
            "partial_line",
            "s/o_d_line    <= d_line_i;/o_d_line    <= '0';/",
            "28",
            "",
        ),
    ),
    (
        common.Mutant(
            "region_ignored",
            "s/pend_first <= rq_first;/pend_first <= rq_first + 1;/",
            "32",
            "-DREGION",
        ),
        common.Mutant(
            "big_region_partial",
            "s/if span_m1 >= LINES - 1 then/if false then/",
            "32",
            "-DREGION",
        ),
    ),
)


def plan() -> common.Plan:
    """O plano do bloco, com as provas de cada largura da janela."""
    proofs = [
        tuple(field.format(w=w) for field in proof)
        for w in windows()
        for proof in PROOFS
    ]
    expectations = [
        tuple(field.format(w=w) for field in expectation)
        for w in windows()
        for expectation in EXPECTATIONS
    ] + list(MUTANT_EXPECTATIONS)
    return common.Plan(
        BLOCK,
        netlists,
        lambda vhdl, tag, _variant: netlist(vhdl, tag),
        proofs,
        MUTANTS,
        expectations,
    )


def main() -> int:
    """Roda o bloco inteiro e devolve o código de saída."""
    return common.run_plan(plan())


if __name__ == "__main__":
    sys.exit(main())
