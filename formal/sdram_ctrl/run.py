"""Verificação formal do controlador da SDRAM.

Veja docs/pt-br/formal/formal.md. Precisa de ghdl, yosys, sby e do
solver do engine (FORMAL_ENGINE), todos na imagem de toolchain do
insper-riscv/Infra.

Roda da raiz do repositório::

    uv run --no-project python -m formal.sdram_ctrl.run

As provas são limitadas (só a inicialização leva cerca de cem clocks) e
rodam lado a lado (veja formal/common.py).
"""

import sys
from pathlib import Path

from formal import common

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src/RAM/SoC/sdram/sdram_ctrl.vhd"
BLOCK = common.Block(
    "sdram_ctrl",
    SRC,
    ROOT / "formal/sdram_ctrl/props.sv",
    ROOT / "build/formal_sdram_ctrl",
)

UTILS = ROOT / "src/common/src/utils_pkg.vhd"
CONFIG = ROOT / "src/common/src/config_pkg.vhd"
SDRAM_PKG = ROOT / "src/RAM/SoC/sdram/sdram_pkg.vhd"
TIMING = ROOT / "src/ROM/SoC/chip_timing_pkg.vhd"
SYNCHRONIZER = ROOT / "src/common/src/synchronizer.vhd"


def netlist(
    vhdl: Path,
    name: str,
    clock_ps: str = "7000",
    dq_width: str = "16",
    cas_clocks: str = "3",
) -> None:
    """Gera o netlist e uma cópia que expõe os fios de depuração.

    A espera de 200 us e o período de refresh encolhem para 6 e 24
    clocks; os tempos do chip continuam os do projeto.
    """
    synchronizer = Path(
        common.formal_vhdl(SYNCHRONIZER, f"synchronizer_{name}")
    )
    common.synthesize(
        BLOCK.out,
        common.Netlist(
            name,
            "sdram_ctrl",
            [UTILS, CONFIG, SDRAM_PKG, TIMING, synchronizer, vhdl],
            generics=[
                f"-gtck_ps={clock_ps}",
                f"-gdq_width={dq_width}",
                f"-gcas_ck={cas_clocks}",
                "-ginit_cycles=6",
                "-grefresh_cycles=24",
            ],
            exposed=[],
        ),
    )


def netlists() -> None:
    """Gera os netlists dos quatro chips e clocks da prova."""
    netlist(SRC, "ctrl")
    # O mesmo controlador no clock de 10 ns (100 MHz): tRCD e tRP em 2
    # ciclos, tRC em 6 e tRFC em 7.
    netlist(SRC, "ctrl10", "10000")
    # O chip de 32 bits (DE2-115): rajada de um beat, DQM de 4 bits e
    # endereço de palavra de 25 bits.
    netlist(SRC, "ctrl32", "7000", "32")
    # Latência CAS 2 no clock de 7,5 ns (133,33 MHz): tRCD e tRP em 2
    # ciclos, tRC em 8 e tRFC em 9.
    netlist(SRC, "ctrlcl2", "7500", "16", "2")


# (netlist, modo, profundidade, defines, tag).
PROOFS = (
    ("ctrl_dbg.v", "bmc", "150", "", "safety"),
    ("ctrl_dbg.v", "cover", "150", "-DCOVER", "cover"),
    ("ctrl32_dbg.v", "bmc", "150", "-DDQ=32", "safety32"),
    ("ctrl32_dbg.v", "cover", "150", "-DCOVER -DDQ=32", "cover32"),
    (
        "ctrlcl2_dbg.v",
        "bmc",
        "150",
        "-DCL=2 -DC_RCD=2 -DC_RP=2 -DC_RC=8",
        "safetycl2",
    ),
    (
        "ctrlcl2_dbg.v",
        "cover",
        "150",
        "-DCOVER -DCL=2 -DC_RCD=2 -DC_RP=2 -DC_RC=8",
        "covercl2",
    ),
    (
        "ctrl10_dbg.v",
        "bmc",
        "150",
        "-DC_RCD=2 -DC_RP=2 -DC_RC=6 -DC_RFC=7",
        "safety10",
    ),
    (
        "ctrl10_dbg.v",
        "cover",
        "150",
        "-DCOVER -DC_RCD=2 -DC_RP=2 -DC_RC=6 -DC_RFC=7",
        "cover10",
    ),
)
# Cada grupo começa junto e é esperado antes do seguinte.
MUTANTS = (
    (
        common.Mutant(
            "no_precharge",
            "s/st <= ST_INIT_PRE;/st <= ST_INIT_REF;/",
            "150",
            "",
        ),
        common.Mutant(
            "few_refreshes",
            "s/if init_ref = INIT_REFRESHES - 1 then/if init_ref = 1 then/",
            "150",
            "",
        ),
        common.Mutant(
            "init_wait_short",
            "s/wcnt     <= init_cycles;/wcnt     <= 1;/",
            "150",
            "",
        ),
        common.Mutant(
            "mode_wrong",
            "s/o_dram_addr <= MODE_A;/o_dram_addr <= (others => '0');/",
            "150",
            "",
        ),
        common.Mutant(
            "init_done_early",
            "s/when ST_INIT_PRE =>/when ST_INIT_PRE =>\\n            init_i "
            "<= '1';/",
            "150",
            "",
        ),
        common.Mutant(
            "trcd_short",
            "s/goto_after(C_RCD, ST_RW);/goto_after(1, ST_RW);/",
            "150",
            "",
        ),
        common.Mutant(
            "trp_short",
            "s/goto_after(C_RP, ST_INIT_REF);/goto_after(1, ST_INIT_REF);/",
            "150",
            "",
        ),
        common.Mutant(
            "trfc_short",
            "s/act_cnt <= C_RFC;/act_cnt <= 0;/;s/goto_after(C_RFC, "
            "ST_IDLE);/goto_after(2, ST_IDLE);/",
            "150",
            "",
        ),
        common.Mutant(
            "trc_short", "s/act_cnt <= ACT_TO_ACT;/act_cnt <= 1;/", "150", ""
        ),
        common.Mutant(
            "refresh_never", "s/ref_due <= '1';/ref_due <= '0';/", "150", ""
        ),
    ),
)
# (rótulo, veredito esperado, tag), na ordem do relatório.
EXPECTATIONS = (
    (
        "init sequence, chip timings, refresh period and answers (bounded, "
        "150 clocks)",
        "PASS",
        "safety",
    ),
    (
        "cover: init, refresh, word and line reads and writes are reachable",
        "PASS",
        "cover",
    ),
    (
        "32-bit chip: init sequence with the burst-of-1 mode register, chip "
        "timings, refresh period and answers",
        "PASS",
        "safety32",
    ),
    (
        "32-bit chip: cover of init, refresh, word and line reads and writes",
        "PASS",
        "cover32",
    ),
    (
        "10 ns clock: init sequence, chip timings (2, 2, 6, 7 cycles), "
        "refresh period and answers",
        "PASS",
        "safety10",
    ),
    (
        "10 ns clock: cover of init, refresh, word and line reads and writes",
        "PASS",
        "cover10",
    ),
    (
        "CAS latency 2 at 7.5 ns: init sequence with its mode register, "
        "chip timings, refresh period and answers",
        "PASS",
        "safetycl2",
    ),
    (
        "CAS latency 2 at 7.5 ns: cover of init, refresh, word and line "
        "reads and writes",
        "PASS",
        "covercl2",
    ),
    ("mutant no_precharge is caught", "FAIL", "mut_no_precharge"),
    ("mutant few_refreshes is caught", "FAIL", "mut_few_refreshes"),
    ("mutant init_wait_short is caught", "FAIL", "mut_init_wait_short"),
    ("mutant mode_wrong is caught", "FAIL", "mut_mode_wrong"),
    ("mutant init_done_early is caught", "FAIL", "mut_init_done_early"),
    ("mutant trcd_short is caught", "FAIL", "mut_trcd_short"),
    ("mutant trp_short is caught", "FAIL", "mut_trp_short"),
    ("mutant trfc_short is caught", "FAIL", "mut_trfc_short"),
    ("mutant trc_short is caught", "FAIL", "mut_trc_short"),
    ("mutant refresh_never is caught", "FAIL", "mut_refresh_never"),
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
