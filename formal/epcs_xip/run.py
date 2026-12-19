"""Verificação formal do adaptador de leitura direta da flash serial.

Veja docs/pt-br/formal/formal.md. Precisa de ghdl, yosys, sby e do
solver do engine (FORMAL_ENGINE), todos na imagem de toolchain do
insper-riscv/Infra.

Roda da raiz do repositório::

    uv run --no-project python -m formal.epcs_xip.run

As provas são limitadas e rodam lado a lado (veja formal/common.py). A
janela tem 64 bytes a partir do byte 128 do chip e o clock do SPI roda à
metade do clock do sistema; a lógica não depende dos tamanhos. As
propriedades estão só nos pinos do SPI: a instrução, o endereço e o
tamanho de cada quadro que o adaptador envia e os dados que ele devolve
(veja props.sv).
"""

import os
from pathlib import Path

from formal import common

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src/ROM/SoC/epcs_xip.vhd"
BLOCK = common.Block(
    "epcs_xip",
    SRC,
    ROOT / "formal/epcs_xip/props.sv",
    ROOT / "build/formal_epcs_xip",
)

SPI_SRC = ROOT / "src/ROM/SoC/epcs_spi.vhd"


def netlist(vhdl: Path, name: str, fast_read: str = "false") -> None:
    """Gera o netlist do adaptador e do mestre SPI.

    O arquivo ``vhdl`` substitui o adaptador.
    """
    common.synthesize(
        BLOCK.out,
        common.Netlist(
            name,
            "epcs_xip",
            [common.UTILS, common.CONFIG, SPI_SRC, vhdl],
            generics=[
                "-gwindow_bytes=64",
                "-gchip_offset=128",
                "-gclk_div=1",
                "-ggap_ticks=1",
                f"-gfast_read={fast_read}",
            ],
        ),
    )


def netlists() -> None:
    """Gera o netlist com a leitura normal e o com a leitura rápida."""
    netlist(SRC, "xip")
    netlist(SRC, "fast", "true")


# (netlist, modo, profundidade, defines, tag).
PROOFS = (
    ("xip.v", "bmc", "170", "-DSC_WORD", "safety_word"),
    ("xip.v", "bmc", "380", "-DSC_LINE", "safety_line"),
    ("fast.v", "bmc", "190", "-DSC_WORD -DFAST", "safety_fast"),
    ("xip.v", "cover", "170", "-DSC_WORD -DCOVER", "cover_word"),
    ("xip.v", "cover", "380", "-DSC_LINE -DCOVER", "cover_line"),
)
# Cada grupo começa junto e é esperado antes do seguinte.
MUTANTS = (
    (
        common.Mutant(
            "write_instruction",
            "s/spi_op   <= OP_FAST_READ when fast_read else OP_READ;/spi_op "
            '<= "110";/',
            "170",
            "-DSC_WORD",
        ),
        common.Mutant(
            "offset_ignored",
            "s/to_unsigned(chip_offset, 24) + resize/resize/",
            "170",
            "-DSC_WORD",
        ),
        common.Mutant(
            "word_unaligned",
            "s/rd_addr := unsigned(i_addr(i_addr'high downto 2))"
            ' \\& "00";/rd_addr '
            ":= unsigned(i_addr);/",
            "170",
            "-DSC_WORD",
        ),
        common.Mutant(
            "line_unaligned",
            "s/rd_addr := unsigned(i_addr(i_addr'high downto 4)) \\& "
            '"0000";/rd_addr := unsigned(i_addr);/',
            "380",
            "-DSC_LINE",
        ),
        common.Mutant(
            "word_length_wrong",
            "s/to_unsigned(4, 9)/to_unsigned(8, 9)/",
            "170",
            "-DSC_WORD",
        ),
        common.Mutant(
            "line_length_wrong",
            "s/to_unsigned(16, 9)/to_unsigned(12, 9)/",
            "380",
            "-DSC_LINE",
        ),
        common.Mutant(
            "window_ignored",
            "s/if rd_outw = '1' then/if false then/",
            "170",
            "-DSC_WORD",
        ),
        common.Mutant(
            "bytes_swapped",
            "s/line_q(8 \\* i + 7 downto 8 \\* i) <= rx_data;/line_q(8 * (4 "
            "* (i \\/ 4) + 3 - i mod 4) + 7 downto 8 * (4 * (i \\/ 4) + 3 - "
            "i mod 4)) <= rx_data;/",
            "170",
            "-DSC_WORD",
        ),
        common.Mutant(
            "ready_before_frame",
            "s/if spi_done = '1' then/if rx_v = '1' then/",
            "170",
            "-DSC_WORD",
        ),
        common.Mutant(
            "ready_not_held",
            "s/if i_advance = '1' then/if true then/",
            "170",
            "-DSC_WORD",
        ),
    ),
)
# (rótulo, veredito esperado, tag), na ordem do relatório.
EXPECTATIONS = (
    (
        "scenario word: instruction, address, frame length, data and window "
        "(bounded)",
        "PASS",
        "safety_word",
    ),
    ("scenario word: cover", "PASS", "cover_word"),
    (
        "scenario line: instruction, address, frame length, data and window "
        "(bounded)",
        "PASS",
        "safety_line",
    ),
    ("scenario line: cover", "PASS", "cover_line"),
    (
        "scenario word with FAST_READ: instruction, dummy byte, address, "
        "data (bounded)",
        "PASS",
        "safety_fast",
    ),
    ("mutant write_instruction is caught", "FAIL", "mut_write_instruction"),
    ("mutant offset_ignored is caught", "FAIL", "mut_offset_ignored"),
    ("mutant word_unaligned is caught", "FAIL", "mut_word_unaligned"),
    ("mutant line_unaligned is caught", "FAIL", "mut_line_unaligned"),
    ("mutant word_length_wrong is caught", "FAIL", "mut_word_length_wrong"),
    ("mutant line_length_wrong is caught", "FAIL", "mut_line_length_wrong"),
    ("mutant window_ignored is caught", "FAIL", "mut_window_ignored"),
    ("mutant bytes_swapped is caught", "FAIL", "mut_bytes_swapped"),
    ("mutant ready_before_frame is caught", "FAIL", "mut_ready_before_frame"),
    ("mutant ready_not_held is caught", "FAIL", "mut_ready_not_held"),
)


# A leitura de uma linha é a prova mais profunda do bloco (380 clocks).
# Na CI ela e o mutante do tamanho da linha ficam na borda do
# FORMAL_TIMEOUT: só o bitwuzla fechava a prova (638 s), e em outra
# rodada passou de 1500 s. Os dois recebem FORMAL_TIMEOUT_LONG (4800 s);
# as outras provas ficam com FORMAL_TIMEOUT.
LONG_TAGS = " safety_line mut_line_length_wrong "


PLAN = common.Plan(
    block=BLOCK,
    netlists=netlists,
    mutant_netlist=common.plain(netlist),
    proofs=PROOFS,
    tuning=common.Tuning(
        mutant_suffix=".v", timeout="1500", long_tags=LONG_TAGS
    ),
    mutants=MUTANTS,
    expectations=EXPECTATIONS,
)


if __name__ == "__main__":
    os.environ["FORMAL_TIMEOUT_LONG"] = (
        os.environ.get("FORMAL_TIMEOUT_LONG") or "4800"
    )
    common.run_cli(PLAN)
