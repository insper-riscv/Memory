"""Verificação formal da cache de dados no modo write-through.

Veja docs/pt-br/formal/formal.md. Precisa de ghdl, yosys, sby e do
solver do engine (FORMAL_ENGINE), todos na imagem de toolchain do
insper-riscv/Infra.

Roda da raiz do repositório::

    uv run --no-project python -m formal.dcache.run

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
SRC = ROOT / "src/cache/SoC/dcache.vhd"
BLOCK = common.Block(
    "dcache",
    SRC,
    ROOT / "formal/dcache/props.sv",
    ROOT / "build/formal_dcache",
)

UTILS = ROOT / "src/common/src/utils_pkg.vhd"
CONFIG = ROOT / "src/common/src/config_pkg.vhd"
CACHE_PKG = ROOT / "src/cache/SoC/cache_pkg.vhd"
DEFAULT_WINDOW = "26"


def windows() -> list[str]:
    """Larguras da janela de tag (FORMAL_WINDOWS; padrão "26 27")."""
    return (os.environ.get("FORMAL_WINDOWS") or "26 27").split()


def netlist(vhdl: Path, name: str, window: str = DEFAULT_WINDOW) -> None:
    """Gera o netlist e uma cópia que expõe a validade."""
    common.synthesize(
        BLOCK.out,
        common.Netlist(
            name,
            "dcache",
            [UTILS, CONFIG, CACHE_PKG, vhdl],
            generics=[
                "-gsize_bits=256",
                "-gwrite_through=true",
                f"-gwindow_bits={window}",
            ],
            exposed=["valid:1", "inv_run"],
            marker=(
                "dbg_valid",
                "the netlist has no register named valid: "
                "the exposure did not apply",
            ),
        ),
    )


def netlists() -> None:
    """Gera o netlist de cada largura de janela."""
    for window in windows():
        netlist(SRC, f"dc_w{window}", window)


# (netlist, modo, profundidade, defines, tag) de cada largura {w}.
PROOFS = (
    ("dc_w{w}_dbg.v", "bmc", "24", "-DWINDOW={w} -DDATA", "stores_w{w}"),
    ("dc_w{w}_dbg.v", "bmc", "40", "-DWINDOW={w} -DINV", "invalidate_w{w}"),
    (
        "dc_w{w}_dbg.v",
        "cover",
        "24",
        "-DWINDOW={w} -DDATA -DCOVER",
        "cover_w{w}",
    ),
    (
        "dc_w{w}_dbg.v",
        "cover",
        "40",
        "-DWINDOW={w} -DINV -DCOVER",
        "cover_inv_w{w}",
    ),
    ("dc_w{w}_dbg.v", "bmc", "22", "-DWINDOW={w} -DREGION", "region_w{w}"),
    (
        "dc_w{w}_dbg.v",
        "cover",
        "40",
        "-DWINDOW={w} -DREGION -DCOVER",
        "cover_region_w{w}",
    ),
)
# (rótulo, veredito esperado, tag) de cada largura {w}.
EXPECTATIONS = (
    (
        "store order and data of every hit and fill (bounded, 24 clocks, "
        "window {w})",
        "PASS",
        "stores_w{w}",
    ),
    (
        "a flush with invalidation leaves every line invalid (bounded, 40 "
        "clocks, window {w})",
        "PASS",
        "invalidate_w{w}",
    ),
    (
        "cover: a store, a load after a fill and a load hit are reachable "
        "(window {w})",
        "PASS",
        "cover_w{w}",
    ),
    (
        "cover: a flush with invalidation is reachable (window {w})",
        "PASS",
        "cover_inv_w{w}",
    ),
    (
        "after a region, a load is the current data of the lower memory "
        "(bounded, 22 clocks, window {w})",
        "PASS",
        "region_w{w}",
    ),
    (
        "cover: a region that changes the word and loads before and after "
        "it are reachable (window {w})",
        "PASS",
        "cover_region_w{w}",
    ),
)
# Os mutantes rodam na largura padrão da janela.
MUTANT_EXPECTATIONS = (
    ("mutant region_ignored is caught", "FAIL", "mut_region_ignored"),
    ("mutant fill_stays_valid is caught", "FAIL", "mut_fill_stays_valid"),
    ("mutant fill_not_marked is caught", "FAIL", "mut_fill_not_marked"),
    ("mutant region_one_short is caught", "FAIL", "mut_region_one_short"),
    (
        "mutant hit_store_not_cached is caught",
        "FAIL",
        "mut_hit_store_not_cached",
    ),
    (
        "mutant hit_store_data_lost is caught",
        "FAIL",
        "mut_hit_store_data_lost",
    ),
    (
        "mutant hit_store_byteena_lost is caught",
        "FAIL",
        "mut_hit_store_byteena_lost",
    ),
    (
        "mutant hit_store_address_lost is caught",
        "FAIL",
        "mut_hit_store_address_lost",
    ),
    ("mutant write_back_on_hit is caught", "FAIL", "mut_write_back_on_hit"),
    ("mutant byteena_lost is caught", "FAIL", "mut_byteena_lost"),
    ("mutant fill_word_swapped is caught", "FAIL", "mut_fill_word_swapped"),
    ("mutant hit_ignores_tag is caught", "FAIL", "mut_hit_ignores_tag"),
    ("mutant hit_ignores_valid is caught", "FAIL", "mut_hit_ignores_valid"),
    ("mutant store_acked_early is caught", "FAIL", "mut_store_acked_early"),
    ("mutant store_data_lost is caught", "FAIL", "mut_store_data_lost"),
    ("mutant inv_inverted is caught", "FAIL", "mut_inv_inverted"),
)
# Cada grupo começa junto e é esperado antes do seguinte.
MUTANTS = (
    (
        common.Mutant(
            "hit_store_not_cached",
            "/if st = S_LOOK and hit = '1' and i_wren = '1' and is_rom = "
            "'0' and i_bypass = '0' and is_scr = '0' then/{n;s/wr_q <= "
            "'1';/wr_q <= '0';/}",
            "24",
            "-DDATA",
        ),
        common.Mutant(
            "hit_store_data_lost",
            "s/wr_d_q <= i_wdata;/wr_d_q <= (others => '0');/",
            "24",
            "-DDATA",
        ),
        common.Mutant(
            "hit_store_byteena_lost",
            "s/wr_b_q <= i_byteena;/wr_b_q <= (others => '1');/",
            "24",
            "-DDATA",
        ),
        common.Mutant(
            "hit_store_address_lost",
            "s/wr_a_q <= i_addr(INDEX_BITS + 3 downto 2);/wr_a_q <= (others "
            "=> '0');/",
            "24",
            "-DDATA",
        ),
        common.Mutant(
            "write_back_on_hit",
            "s/elsif (write_through or is_rom = '1' or i_bypass = '1') and "
            "i_wren = '1' then/elsif (is_rom = '1' or i_bypass = '1') and "
            "i_wren = '1' then/",
            "24",
            "-DDATA",
        ),
        common.Mutant(
            "byteena_lost",
            "s/d_be_i    <= i_byteena;/d_be_i    <= (others => '1');/",
            "24",
            "-DDATA",
        ),
        common.Mutant(
            "fill_word_swapped",
            's/i_d_rdata_x(XLEN - 1 downto 0)[[:space:]]*when cnt = "01" '
            'else/i_d_rdata_x(2 * XLEN - 1 downto XLEN) when cnt = "01" '
            "else/",
            "24",
            "-DDATA",
        ),
        common.Mutant(
            "hit_ignores_tag",
            "s/hit     <= valid_rd and not rq_q when tag_rd = req_tag else "
            "'0';/hit     <= valid_rd and not rq_q;/",
            "24",
            "-DDATA",
        ),
        common.Mutant(
            "hit_ignores_valid",
            "s/hit     <= valid_rd and not rq_q when tag_rd = req_tag else "
            "'0';/hit     <= '1' when tag_rd = req_tag else '0';/",
            "24",
            "-DDATA",
        ),
        common.Mutant(
            "store_acked_early",
            "s/            st        <= S_WT_WAIT;/            st        <= "
            "S_DONE;/",
            "24",
            "-DDATA",
        ),
        common.Mutant(
            "store_data_lost",
            "s/d_wdata_i <= i_wdata;/d_wdata_i <= (others => '0');/",
            "24",
            "-DDATA",
        ),
    ),
    (
        common.Mutant(
            "inv_inverted",
            "s/if inv_run = '1' then/if inv_run = '0' then/",
            "40",
            "-DINV",
        ),
    ),
    (
        common.Mutant(
            "region_ignored",
            "s/if in_region(i, rq_first, rq_off, rq_all) and dirty(i) = '0' "
            "then/if false then/",
            "22",
            "-DREGION",
        ),
        common.Mutant(
            "fill_stays_valid",
            "s/valid(ci) <= not stale;/valid(ci) <= '1';/",
            "22",
            "-DREGION",
        ),
        common.Mutant(
            "fill_not_marked",
            "/if (st = S_FILL_REQ or st = S_FILL_WAIT or st = "
            "S_FILL_GET)$/{N;s/.*/                    if false then/}",
            "22",
            "-DREGION",
        ),
        common.Mutant(
            "region_one_short",
            "s/return all_lines = '1' or (to_unsigned(i, first'length) - "
            "first) <= off;/return all_lines = '1' or (to_unsigned(i, "
            "first'length) - first) < off;/",
            "22",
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
