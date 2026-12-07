"""Verificação formal da porta de comando do modelo do chip FLASH.

Veja docs/pt-br/formal/formal.md. Precisa de ghdl, yosys, sby e do
solver do engine (FORMAL_ENGINE), todos na imagem de toolchain do
insper-riscv/Infra.

Roda da raiz do repositório::

    uv run --no-project python -m formal.flash_cmd_port.run

As provas são limitadas e rodam lado a lado (veja formal/common.py). O
chip tem 64 bytes, com setores de 16 bytes e páginas de 8 bytes: a
lógica não depende dos tamanhos.
"""

import sys
from pathlib import Path

from formal import common

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src/cache/SoC/flash_cmd_port.vhd"
BLOCK = common.Block(
    "flash_cmd_port",
    SRC,
    ROOT / "formal/flash_cmd_port/props.sv",
    ROOT / "build/formal_flash_cmd_port",
)

UTILS = ROOT / "src/common/src/utils_pkg.vhd"
CONFIG = ROOT / "src/common/src/config_pkg.vhd"
TIMING = ROOT / "src/ROM/SoC/chip_timing_pkg.vhd"


def netlist(vhdl: Path, name: str) -> None:
    """Gera o netlist e uma cópia que expõe o latch e a proteção."""
    common.synthesize(
        BLOCK.out,
        common.Netlist(
            name,
            "flash_cmd_port",
            [UTILS, CONFIG, TIMING, vhdl],
            generics=[
                "-gsize_bytes=64",
                "-gsector_bytes=16",
                "-gpage_bytes=8",
                "-gerase_latency=1",
                "-gprogram_latency=1",
                "-gbase_addr=00100000000000000000000000000000",
            ],
            exposed=["wel", "prot:3", "is_erase"],
            marker=(
                "dbg_prot",
                "the netlist has no register named prot: "
                "the exposure did not apply",
            ),
        ),
    )


def netlists() -> None:
    """Gera o netlist da porta de comando."""
    netlist(SRC, "cmd")


# (netlist, modo, profundidade, defines, tag).
PROOFS = (
    ("cmd_dbg.v", "bmc", "40", "", "safety"),
    ("cmd_dbg.v", "cover", "40", "-DCOVER", "cover"),
)
# Cada grupo começa junto e é esperado antes do seguinte.
MUTANTS = (
    (
        common.Mutant(
            "program_overwrites",
            "s/wdata_q <= i_mem_data and i_buf_data;/wdata_q <= i_buf_data;/",
            "40",
            "",
        ),
        common.Mutant(
            "erase_writes_zero",
            "s/wdata_q <= (others => '1');/wdata_q <= (others => '0');/",
            "40",
            "",
        ),
        common.Mutant(
            "ignores_the_latch",
            "s/(i_cmd_op = CMD_ERASE or i_cmd_op = CMD_PROGRAM) and wel = "
            "'1' then/(i_cmd_op = CMD_ERASE or i_cmd_op = CMD_PROGRAM) then/",
            "40",
            "",
        ),
        common.Mutant(
            "protection_ignored",
            "s/if out_win or prot(sec) = '1' then/if out_win then/",
            "40",
            "",
        ),
        common.Mutant(
            "window_ignored",
            "s/if out_win or prot(sec) = '1' then/if prot(sec) = '1' then/",
            "40",
            "",
        ),
        common.Mutant(
            "latch_stays",
            "/inval_q <= '1';/{n;s/wel     <= '0';/null;/}",
            "40",
            "",
        ),
        common.Mutant(
            "refusal_keeps_latch",
            "/refused <= '1';/{n;s/wel     <= '0';/null;/}",
            "40",
            "",
        ),
        common.Mutant(
            "short_by_one",
            "s/if word_n = last_n then/if word_n = last_n - 1 then/",
            "40",
            "",
        ),
        common.Mutant(
            "stride_of_eight",
            "s/addr_q  <= addr_q + 4;/addr_q  <= addr_q + 8;/",
            "40",
            "",
        ),
        common.Mutant(
            "unprotect_all",
            "s/prot(sec) <= '0';/prot <= (others => '0');/",
            "40",
            "",
        ),
        common.Mutant(
            "region_one_short",
            "s/first_a + to_unsigned(4 \\* (last_n + 1) - 1, "
            "ADDR_BITS)/first_a + to_unsigned(4 * (last_n + 1) - 2, "
            "ADDR_BITS)/",
            "40",
            "",
        ),
        common.Mutant(
            "page_unaligned",
            "/base_off <= off(WINDOW_BITS - 1 downto "
            "PAGE_BITS)$/{N;s/.*/base_off <= off;/}",
            "40",
            "",
        ),
    ),
)
# (rótulo, veredito esperado, tag), na ordem do relatório.
EXPECTATIONS = (
    (
        "writes, latch, protection, region and bounds (bounded, 40 clocks)",
        "PASS",
        "safety",
    ),
    (
        "cover: an erase, a program, a refusal, an ignored command and the "
        "pulse are reachable",
        "PASS",
        "cover",
    ),
    ("mutant program_overwrites is caught", "FAIL", "mut_program_overwrites"),
    ("mutant erase_writes_zero is caught", "FAIL", "mut_erase_writes_zero"),
    ("mutant ignores_the_latch is caught", "FAIL", "mut_ignores_the_latch"),
    ("mutant protection_ignored is caught", "FAIL", "mut_protection_ignored"),
    ("mutant window_ignored is caught", "FAIL", "mut_window_ignored"),
    ("mutant latch_stays is caught", "FAIL", "mut_latch_stays"),
    (
        "mutant refusal_keeps_latch is caught",
        "FAIL",
        "mut_refusal_keeps_latch",
    ),
    ("mutant short_by_one is caught", "FAIL", "mut_short_by_one"),
    ("mutant stride_of_eight is caught", "FAIL", "mut_stride_of_eight"),
    ("mutant unprotect_all is caught", "FAIL", "mut_unprotect_all"),
    ("mutant region_one_short is caught", "FAIL", "mut_region_one_short"),
    ("mutant page_unaligned is caught", "FAIL", "mut_page_unaligned"),
)


def main() -> int:
    """Roda o bloco inteiro e devolve o código de saída."""
    return common.run_plan(
        common.Plan(
            BLOCK,
            netlists,
            lambda vhdl, tag, _variant: netlist(vhdl, tag),
            PROOFS,
            MUTANTS,
            EXPECTATIONS,
        )
    )


if __name__ == "__main__":
    sys.exit(main())
