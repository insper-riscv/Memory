"""Verificação formal do adaptador de leitura direta da flash do MAX 10.

Veja docs/pt-br/formal/formal.md. Precisa de ghdl, yosys, sby e do
solver do engine (FORMAL_ENGINE), todos na imagem de toolchain do
insper-riscv/Infra.

Roda da raiz do repositório::

    uv run --no-project python -m formal.max10_xip.run

As provas são limitadas e rodam lado a lado (veja formal/common.py). A
janela tem 64 bytes a partir da palavra 8 de um espaço de dados de 6
bits de endereço. O ambiente é livre (requisição, wait, read data valid
e read data), então a prova cobre qualquer comportamento da megafunção.
"""

import sys
from pathlib import Path

from formal import common

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src/ROM/SoC/max10_xip.vhd"
BLOCK = common.Block(
    "max10_xip",
    SRC,
    ROOT / "formal/max10_xip/props.sv",
    ROOT / "build/formal_max10_xip",
)

UTILS = ROOT / "src/common/src/utils_pkg.vhd"
CONFIG = ROOT / "src/common/src/config_pkg.vhd"


def netlist(vhdl: Path, name: str) -> None:
    """Gera o netlist, com a janela de 64 bytes da prova."""
    common.synthesize(
        BLOCK.out,
        common.Netlist(
            name,
            "max10_xip",
            [UTILS, CONFIG, vhdl],
            generics=[
                "-gdata_addr_bits=6",
                "-gwindow_bytes=64",
                "-gbase_word=8",
            ],
        ),
    )


def netlists() -> None:
    """Gera o netlist do adaptador."""
    netlist(SRC, "xip")


# (netlist, modo, profundidade, defines, tag).
PROOFS = (
    ("xip.v", "bmc", "30", "-DSC_WORD", "safety_word"),
    ("xip.v", "bmc", "30", "-DSC_LINE", "safety_line"),
    ("xip.v", "cover", "30", "-DSC_WORD -DCOVER", "cover_word"),
    ("xip.v", "cover", "30", "-DSC_LINE -DCOVER", "cover_line"),
)
# Cada grupo começa junto e é esperado antes do seguinte.
MUTANTS = (
    (
        common.Mutant(
            "base_ignored",
            "s/to_unsigned(base_word, data_addr_bits) + resize/resize/",
            "30",
            "-DSC_WORD",
        ),
        common.Mutant(
            "line_unaligned",
            "s/win_word := unsigned(i_addr(WINDOW_BITS - 1 downto 4)) \\& "
            '"00";/win_word := unsigned(i_addr(WINDOW_BITS - 1 downto '
            "2));/",
            "30",
            "-DSC_LINE",
        ),
        common.Mutant(
            "line_of_three",
            "s/last_n   <= 3;/last_n   <= 2;/",
            "30",
            "-DSC_LINE",
        ),
        common.Mutant(
            "address_not_stepped",
            "s/addr_q <= addr_q + 1;/addr_q <= addr_q;/",
            "30",
            "-DSC_LINE",
        ),
        common.Mutant(
            "window_ignored",
            "s/if rd_outw = '1' then/if false then/",
            "30",
            "-DSC_WORD",
        ),
        common.Mutant(
            "words_swapped",
            "s/line_q(32 \\* i + 31 downto 32 \\* i) <= "
            "i_data_rdata;/line_q(32 * (3 - i) + 31 downto 32 * (3 - i)) <= "
            "i_data_rdata;/",
            "30",
            "-DSC_LINE",
        ),
        common.Mutant(
            "read_not_held",
            "s/if i_data_wait = '0' then/if true then/",
            "30",
            "-DSC_WORD",
        ),
        common.Mutant(
            "ready_early",
            "s/if word_n = last_n then/if word_n = last_n or word_n = 1 then/",
            "30",
            "-DSC_LINE",
        ),
        common.Mutant(
            "ready_not_held",
            "s/if i_advance = '1' then/if true then/",
            "30",
            "-DSC_WORD",
        ),
    ),
)
# (rótulo, veredito esperado, tag), na ordem do relatório.
EXPECTATIONS = (
    (
        "scenario word: address, order, hold, window and data (bounded)",
        "PASS",
        "safety_word",
    ),
    ("scenario word: cover", "PASS", "cover_word"),
    (
        "scenario line: address, order, hold, window and data (bounded)",
        "PASS",
        "safety_line",
    ),
    ("scenario line: cover", "PASS", "cover_line"),
    ("mutant base_ignored is caught", "FAIL", "mut_base_ignored"),
    ("mutant line_unaligned is caught", "FAIL", "mut_line_unaligned"),
    ("mutant line_of_three is caught", "FAIL", "mut_line_of_three"),
    (
        "mutant address_not_stepped is caught",
        "FAIL",
        "mut_address_not_stepped",
    ),
    ("mutant window_ignored is caught", "FAIL", "mut_window_ignored"),
    ("mutant words_swapped is caught", "FAIL", "mut_words_swapped"),
    ("mutant read_not_held is caught", "FAIL", "mut_read_not_held"),
    ("mutant ready_early is caught", "FAIL", "mut_ready_early"),
    ("mutant ready_not_held is caught", "FAIL", "mut_ready_not_held"),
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
            tuning=common.Tuning(mutant_suffix=".v"),
        )
    )


if __name__ == "__main__":
    sys.exit(main())
