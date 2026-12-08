"""Verificação formal do controlador de acesso do usuário à EPCS.

Veja docs/pt-br/formal/formal.md. Precisa de ghdl, yosys, sby e do
solver do engine (FORMAL_ENGINE), todos na imagem de toolchain do
insper-riscv/Infra.

Roda da raiz do repositório::

    uv run --no-project python -m formal.epcs_ctrl.run

As provas são limitadas e rodam lado a lado (veja formal/common.py). O
chip tem 128 KB (dois setores de 64 KB) com a região do usuário a partir
de 64 KB, e o clock do SPI roda à metade do clock do sistema; a lógica
não depende dos tamanhos. As propriedades estão só nos pinos do SPI: a
instrução, o endereço e os dados de cada quadro que o controlador envia
(veja props.sv).
"""

import sys
from pathlib import Path

from formal import common

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src/ROM/SoC/epcs_cmd.vhd"
BLOCK = common.Block(
    "epcs_ctrl",
    SRC,
    ROOT / "formal/epcs_ctrl/props.sv",
    ROOT / "build/formal_epcs_ctrl",
)

CMD_SRC = SRC
SPI_SRC = ROOT / "src/ROM/SoC/epcs_spi.vhd"
TOP_SRC = ROOT / "src/ROM/SoC/epcs_ctrl.vhd"
# O engine bitwuzla alcança os objetivos de cover mas nunca termina de
# escrever o trace do último (profundidade 97 e 118), então pula
# exatamente estas tags. O yices fecha as duas (134 s e 320 s
# sozinho), e o formal/aggregate.py ainda exige uma resposta de algum
# engine para cada uma. Nos runners self-hosted, com as outras provas
# do job rodando ao lado, o yices precisou de 1222 s para o cover_se e
# não fechou o cover_pp em 1500 s (NO ANSWER no aggregate), então o
# limite deste bloco é 3000 s.
BITWUZLA_SLOW = " cover_se cover_pp "


def netlist(vhdl: Path, name: str, kind: str = "cmd") -> None:
    """Gera o netlist; ``vhdl`` substitui o epcs_cmd, ou o epcs_spi."""
    spi, cmd = (vhdl, CMD_SRC) if kind == "spi" else (SPI_SRC, vhdl)
    common.synthesize(
        BLOCK.out,
        common.Netlist(
            name,
            "epcs_ctrl",
            [spi, cmd, TOP_SRC],
            generics=[
                "-gsize_bytes=131072",
                "-guser_base=65536",
                "-gclk_div=1",
                "-ggap_ticks=1",
            ],
        ),
    )


def mutated(kind: str) -> Path:
    """O VHDL em que o defeito entra: o epcs_cmd ou o epcs_spi."""
    return SPI_SRC if kind == "spi" else CMD_SRC


def netlists() -> None:
    """Gera o netlist do controlador."""
    netlist(CMD_SRC, "ctrl")


# (netlist, modo, profundidade, defines, tag).
PROOFS = (
    ("ctrl.v", "bmc", "120", "-DSC_SE", "safety_se"),
    ("ctrl.v", "cover", "120", "-DSC_SE -DCOVER", "cover_se"),
    ("ctrl.v", "bmc", "150", "-DSC_PP", "safety_pp"),
    ("ctrl.v", "cover", "150", "-DSC_PP -DCOVER", "cover_pp"),
)
# Cada grupo começa junto e é esperado antes do seguinte.
MUTANTS = (
    (
        common.Mutant(
            "se_without_wren_frame",
            "s/if link_op = LINK_WREN then/if true then/",
            "120",
            "-DSC_SE",
            "cmd",
        ),
        common.Mutant(
            "se_without_latch",
            "s/accept := wel = '1' and sector_a >= user_base/accept := "
            "sector_a >= user_base/",
            "120",
            "-DSC_SE",
            "cmd",
        ),
        common.Mutant(
            "se_below_user_region",
            "s/sector_a >= user_base and a < size_bytes/a < size_bytes/",
            "120",
            "-DSC_SE",
            "cmd",
        ),
        common.Mutant(
            "se_unaligned",
            "s/link_addr <= std_logic_vector(to_unsigned(sector_a, "
            "24));/null;/",
            "120",
            "-DSC_SE",
            "cmd",
        ),
        common.Mutant(
            "se_past_the_chip",
            "s/sector_a >= user_base and a < size_bytes/sector_a >= "
            "user_base/",
            "120",
            "-DSC_SE",
            "cmd",
        ),
        common.Mutant(
            "pp_without_latch",
            "s/accept := wel = '1' and n >= 1 and n <= PAGE_BYTES/accept := "
            "n >= 1 and n <= PAGE_BYTES/",
            "150",
            "-DSC_PP",
            "cmd",
        ),
        common.Mutant(
            "pp_below_user_region",
            "s/PAGE_BYTES and a >= user_base/PAGE_BYTES and a >= 0/",
            "150",
            "-DSC_PP",
            "cmd",
        ),
        common.Mutant(
            "pp_crosses_the_page",
            "s/ and (a mod PAGE_BYTES) + n <= PAGE_BYTES//",
            "150",
            "-DSC_PP",
            "cmd",
        ),
        common.Mutant(
            "pp_past_the_chip",
            "s/ + n <= PAGE_BYTES and a + n <= size_bytes;/ + n <= "
            "PAGE_BYTES;/",
            "150",
            "-DSC_PP",
            "cmd",
        ),
        common.Mutant(
            "pp_empty",
            "s/accept := wel = '1' and n >= 1 and n <= PAGE_BYTES/accept := "
            "wel = '1' and n <= PAGE_BYTES/",
            "150",
            "-DSC_PP",
            "cmd",
        ),
        common.Mutant(
            "bulk_erase_instruction",
            "s/constant INS_SE        : std_logic_vector(7 downto 0) := "
            'x"D8";/constant INS_SE        : std_logic_vector(7 downto 0) '
            ':= x"C7";/',
            "120",
            "-DSC_SE",
            "spi",
        ),
        common.Mutant(
            "status_write_instruction",
            "s/constant INS_PP        : std_logic_vector(7 downto 0) := "
            'x"02";/constant INS_PP        : std_logic_vector(7 downto 0) '
            ':= x"01";/',
            "150",
            "-DSC_PP",
            "spi",
        ),
        common.Mutant(
            "address_order_swapped",
            "s/return a(23 downto 16);/return a(7 downto 0);/",
            "120",
            "-DSC_SE",
            "spi",
        ),
    ),
)
# (rótulo, veredito esperado, tag), na ordem do relatório.
EXPECTATIONS = (
    (
        "scenario se: instructions, WREN before PP and SE, region, "
        "alignment, frame length (bounded)",
        "PASS",
        "safety_se",
    ),
    ("scenario se: cover", "PASS", "cover_se"),
    (
        "scenario pp: instructions, WREN before PP and SE, region, "
        "alignment, frame length (bounded)",
        "PASS",
        "safety_pp",
    ),
    ("scenario pp: cover", "PASS", "cover_pp"),
    (
        "mutant se_without_wren_frame is caught",
        "FAIL",
        "mut_se_without_wren_frame",
    ),
    ("mutant se_without_latch is caught", "FAIL", "mut_se_without_latch"),
    (
        "mutant se_below_user_region is caught",
        "FAIL",
        "mut_se_below_user_region",
    ),
    ("mutant se_unaligned is caught", "FAIL", "mut_se_unaligned"),
    ("mutant se_past_the_chip is caught", "FAIL", "mut_se_past_the_chip"),
    ("mutant pp_without_latch is caught", "FAIL", "mut_pp_without_latch"),
    (
        "mutant pp_below_user_region is caught",
        "FAIL",
        "mut_pp_below_user_region",
    ),
    (
        "mutant pp_crosses_the_page is caught",
        "FAIL",
        "mut_pp_crosses_the_page",
    ),
    ("mutant pp_past_the_chip is caught", "FAIL", "mut_pp_past_the_chip"),
    ("mutant pp_empty is caught", "FAIL", "mut_pp_empty"),
    (
        "mutant bulk_erase_instruction is caught",
        "FAIL",
        "mut_bulk_erase_instruction",
    ),
    (
        "mutant status_write_instruction is caught",
        "FAIL",
        "mut_status_write_instruction",
    ),
    (
        "mutant address_order_swapped is caught",
        "FAIL",
        "mut_address_order_swapped",
    ),
)


def main() -> int:
    """Roda o bloco inteiro e devolve o código de saída."""
    return common.run_plan(
        common.Plan(
            BLOCK,
            netlists,
            netlist,
            PROOFS,
            MUTANTS,
            EXPECTATIONS,
            tuning=common.Tuning(
                mutant_suffix=".v",
                mutant_source=mutated,
                bitwuzla_slow=BITWUZLA_SLOW,
                timeout="3000",
            ),
        )
    )


if __name__ == "__main__":
    sys.exit(main())
