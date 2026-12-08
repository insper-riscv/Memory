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
from dataclasses import dataclass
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


@dataclass(frozen=True)
class NetlistOptions:
    """Opções de netlist."""

    clock_ps: str = "7000"
    dq_width: str = "16"
    cas_clocks: str = "3"
    open_page: bool = False


NETLIST_DEFAULT = NetlistOptions()


def netlist(
    vhdl: Path,
    name: str,
    *,
    options: NetlistOptions = NETLIST_DEFAULT,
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
                f"-gtck_ps={options.clock_ps}",
                f"-gdq_width={options.dq_width}",
                f"-gcas_ck={options.cas_clocks}",
                f"-gopen_page={str(options.open_page).lower()}",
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
    netlist(SRC, "ctrl10", options=NetlistOptions(clock_ps="10000"))
    # O chip de 32 bits (DE2-115): rajada de um beat, DQM de 4 bits e
    # endereço de palavra de 25 bits.
    netlist(
        SRC, "ctrl32", options=NetlistOptions(clock_ps="7000", dq_width="32")
    )
    # Latência CAS 2 no clock de 7,5 ns (133,33 MHz): tRCD e tRP em 2
    # ciclos, tRC em 8 e tRFC em 9.
    netlist(
        SRC,
        "ctrlcl2",
        options=NetlistOptions(clock_ps="7500", dq_width="16", cas_clocks="2"),
    )
    # A política de página aberta, nas mesmas quatro configurações: tRAS
    # em 6, 5, 6 e 6 ciclos.
    netlist(
        SRC,
        "ctrlop",
        options=NetlistOptions(
            clock_ps="7000", dq_width="16", cas_clocks="3", open_page=True
        ),
    )
    netlist(
        SRC,
        "ctrlop10",
        options=NetlistOptions(
            clock_ps="10000", dq_width="16", cas_clocks="3", open_page=True
        ),
    )
    netlist(
        SRC,
        "ctrlop32",
        options=NetlistOptions(
            clock_ps="7000", dq_width="32", cas_clocks="3", open_page=True
        ),
    )
    netlist(
        SRC,
        "ctrlopcl2",
        options=NetlistOptions(
            clock_ps="7500", dq_width="16", cas_clocks="2", open_page=True
        ),
    )


def mutant_netlist(vhdl: Path, tag: str, variant: str) -> None:
    """Gera o netlist de um mutante na variante pedida.

    A variante vazia é a página fechada de 16 bits; ``op`` é a página
    aberta de 16 bits e ``op32`` a de 32 bits.
    """
    if variant == "":
        netlist(vhdl, tag)
    else:
        dq_width = "32" if variant == "op32" else "16"
        netlist(
            vhdl,
            tag,
            options=NetlistOptions(
                clock_ps="7000",
                dq_width=dq_width,
                cas_clocks="3",
                open_page=True,
            ),
        )


# O refresh espera mais na página aberta, que fecha as linhas antes.
OPEN = "-DOPEN -DREFSLACK=34"
CL2_OPEN = "-DCL=2 -DC_RCD=2 -DC_RP=2 -DC_RC=8"
TIMES_10 = "-DC_RCD=2 -DC_RP=2 -DC_RC=6 -DC_RFC=7 -DC_RAS=5"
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
    ("ctrlop_dbg.v", "bmc", "150", OPEN, "safetyop"),
    ("ctrlop_dbg.v", "cover", "150", f"-DCOVER {OPEN}", "coverop"),
    (
        "ctrlop32_dbg.v",
        "bmc",
        "150",
        f"{OPEN} -DDQ=32 -DC_RAS=6 -DC_WR=2",
        "safetyop32",
    ),
    (
        "ctrlop32_dbg.v",
        "cover",
        "150",
        f"-DCOVER {OPEN} -DDQ=32",
        "coverop32",
    ),
    ("ctrlopcl2_dbg.v", "bmc", "150", f"{OPEN} {CL2_OPEN}", "safetyopcl2"),
    (
        "ctrlopcl2_dbg.v",
        "cover",
        "150",
        f"-DCOVER {OPEN} {CL2_OPEN}",
        "coveropcl2",
    ),
    ("ctrlop10_dbg.v", "bmc", "150", f"{OPEN} {TIMES_10}", "safetyop10"),
    (
        "ctrlop10_dbg.v",
        "cover",
        "150",
        f"-DCOVER {OPEN} {TIMES_10}",
        "coverop10",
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
        # Mutantes da página aberta; os de tRAS usam o chip de 32 bits,
        # onde um ACTIVE, uma escrita e um erro de linha deixam o
        # PRECHARGE antes de tRAS.
        common.Mutant(
            "op_tras_short",
            "s/max_natural(v_pre, C_RAS - 1)/max_natural(v_pre, 0)/",
            "150",
            f"{OPEN} -DDQ=32",
            "op32",
        ),
        common.Mutant(
            "op_pre_no_wait",
            "s/if pre_cnt = 0 then/if true then/",
            "150",
            f"{OPEN} -DDQ=32",
            "op32",
        ),
        common.Mutant(
            "op_trp_short",
            "s/goto_after(C_RP, ST_IDLE);/goto_after(1, ST_IDLE);/",
            "150",
            OPEN,
            "op",
        ),
        common.Mutant(
            "op_refresh_open",
            "s/if open_q \\/= (NBANKS - 1 downto 0 => '0') then/"
            "if false then/",
            "150",
            OPEN,
            "op",
        ),
        common.Mutant(
            "op_flag_ignored",
            "s/v_hit  := open_q(v_bank) = '1'/"
            "v_hit  := (true or open_q(v_bank) = '1')/",
            "150",
            OPEN,
            "op",
        ),
        common.Mutant(
            "op_trc_short",
            "s/act_cnt                            <= C_RC - 1;/act_cnt <= 0;/",
            "150",
            OPEN,
            "op",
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
    (
        "open page: init, chip timings, one row per bank, no auto-precharge, "
        "tRAS, tWR, refresh period and answers",
        "PASS",
        "safetyop",
    ),
    (
        "open page: cover of row hits, row misses and the PRECHARGE ALL of "
        "the refresh",
        "PASS",
        "coverop",
    ),
    ("open page, 32-bit chip: the same properties", "PASS", "safetyop32"),
    ("open page, 32-bit chip: cover", "PASS", "coverop32"),
    (
        "open page, 10 ns clock: the same properties (tRAS 5 cycles)",
        "PASS",
        "safetyop10",
    ),
    ("open page, 10 ns clock: cover", "PASS", "coverop10"),
    (
        "open page, CAS latency 2 at 7.5 ns: the same properties",
        "PASS",
        "safetyopcl2",
    ),
    ("open page, CAS latency 2 at 7.5 ns: cover", "PASS", "coveropcl2"),
    ("mutant refresh_never is caught", "FAIL", "mut_refresh_never"),
    ("mutant op_tras_short is caught", "FAIL", "mut_op_tras_short"),
    ("mutant op_pre_no_wait is caught", "FAIL", "mut_op_pre_no_wait"),
    ("mutant op_trp_short is caught", "FAIL", "mut_op_trp_short"),
    ("mutant op_refresh_open is caught", "FAIL", "mut_op_refresh_open"),
    ("mutant op_flag_ignored is caught", "FAIL", "mut_op_flag_ignored"),
    ("mutant op_trc_short is caught", "FAIL", "mut_op_trc_short"),
)


def main() -> int:
    """Roda o bloco inteiro e devolve o código de saída."""
    return common.run_plan(
        common.Plan(
            BLOCK,
            netlists,
            mutant_netlist,
            PROOFS,
            MUTANTS,
            EXPECTATIONS,
        )
    )


if __name__ == "__main__":
    sys.exit(main())
