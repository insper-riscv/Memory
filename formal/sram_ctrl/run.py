"""Verificação formal do controlador da SRAM assíncrona.

Veja docs/pt-br/formal/formal.md. Precisa de ghdl, yosys, sby e do
solver do engine (FORMAL_ENGINE), todos na imagem de toolchain do
insper-riscv/Infra.

Roda da raiz do repositório::

    uv run --no-project python -m formal.sram_ctrl.run

As provas são limitadas e rodam lado a lado (veja formal/common.py). O
chip tem 64 bytes: a lógica não depende do tamanho. A configuração A tem
um clock em cada fase de leitura e de escrita (todo tempo do chip igual
ao período do clock); a configuração B (-DCFG_B) tem três clocks em cada
fase, para que a prova veja o número de clocks seguir os genéricos de
tempo. Cada configuração tem um cenário de leitura e um de escrita (veja
props.sv).
"""

import sys
from pathlib import Path

from formal import common

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src/RAM/SoC/sram_ctrl.vhd"
BLOCK = common.Block(
    "sram_ctrl",
    SRC,
    ROOT / "formal/sram_ctrl/props.sv",
    ROOT / "build/formal_sram_ctrl",
)

UTILS = ROOT / "src/common/src/utils_pkg.vhd"
CONFIG = ROOT / "src/common/src/config_pkg.vhd"
LATENCY = ROOT / "src/latency/SoC/latency_counter.vhd"
TIMING = ROOT / "src/ROM/SoC/chip_timing_pkg.vhd"
RAM_PKG = ROOT / "src/RAM/SoC/ram_pkg.vhd"
# Os tempos do chip, em ns: a configuração A tem um clock em cada fase
# (o período do clock); a B tem três clocks em cada fase.
TIMES = {
    "A": dict.fromkeys(["aa", "rc", "wc", "sce", "aw", "pwe", "sd", "ha"], 10)
    | {"hd": 0},
    "B": {
        "aa": 30,
        "rc": 20,
        "wc": 70,
        "sce": 20,
        "aw": 20,
        "pwe": 30,
        "sd": 20,
        "ha": 20,
        "hd": 0,
    },
}


def netlist(vhdl: Path, name: str, config: str = "A") -> None:
    """Gera o netlist da configuração e uma cópia que expõe o estado."""
    times = [f"-gt_{key}_ns={ns}" for key, ns in TIMES[config].items()]
    common.synthesize(
        BLOCK.out,
        common.Netlist(
            name,
            "sram_ctrl",
            [UTILS, CONFIG, LATENCY, TIMING, RAM_PKG, vhdl],
            generics=["-gclk_period_ns=10", "-gsize_bytes=64", *times],
            exposed=["st:2"],
            marker=(
                "dbg_st",
                "the netlist has no register named st: "
                "the exposure did not apply",
            ),
        ),
    )


def netlists() -> None:
    """Gera o netlist das duas configurações."""
    netlist(SRC, "a", "A")
    netlist(SRC, "b", "B")


# (netlist, modo, profundidade, defines, tag).
PROOFS = (
    ("a_dbg.v", "bmc", "44", "-DSC_WRITE", "safety_a_write"),
    ("a_dbg.v", "cover", "44", "-DSC_WRITE -DCOVER", "cover_a_write"),
    ("a_dbg.v", "bmc", "24", "-DSC_READ", "safety_a_read"),
    ("a_dbg.v", "cover", "24", "-DSC_READ -DCOVER", "cover_a_read"),
    ("b_dbg.v", "bmc", "34", "-DCFG_B -DSC_WRITE", "safety_b_write"),
    ("b_dbg.v", "cover", "34", "-DCFG_B -DSC_WRITE -DCOVER", "cover_b_write"),
    ("b_dbg.v", "bmc", "40", "-DCFG_B -DSC_READ", "safety_b_read"),
    ("b_dbg.v", "cover", "40", "-DCFG_B -DSC_READ -DCOVER", "cover_b_read"),
)
# Cada grupo começa junto e é esperado antes do seguinte.
MUTANTS = (
    (
        common.Mutant(
            "lanes_swapped",
            "s/lb_n_q  <= not be_q(2 \\* half_n);/lb_n_q  <= not be_q(2 * "
            "half_n + 1);/",
            "44",
            " -DSC_WRITE",
            "A",
        ),
        common.Mutant(
            "empty_half_written",
            's/elsif be_q(2 \\* half_n + 1 downto 2 \\* half_n) = "00" '
            'then/elsif be_q(2 * half_n + 1 downto 2 * half_n) = "11" '
            "then/",
            "44",
            " -DSC_WRITE",
            "A",
        ),
        common.Mutant(
            "stride_two",
            "s/addr_q <= addr_q + 1;/addr_q <= addr_q + 2;/",
            "44",
            " -DSC_WRITE",
            "A",
        ),
        common.Mutant(
            "data_early",
            "s/o_rdata      <= rdata_q(XLEN - 1 downto 0);/o_rdata      <= "
            "pend_q(XLEN - 1 downto 0);/",
            "24",
            " -DSC_READ",
            "A",
        ),
        common.Mutant(
            "window_ignored",
            "s/if acc_outw = '1' then/if false then/",
            "24",
            " -DSC_READ",
            "A",
        ),
        common.Mutant(
            "data_bus_in_read",
            "/ub_n_q  <= '0';/{n;s/dq_oe_q <= '0';/dq_oe_q <= '1';/}",
            "24",
            " -DSC_READ",
            "A",
        ),
        common.Mutant(
            "oe_with_we",
            "s/we_n_q <= '0';/we_n_q <= '0'; oe_n_q <= '0';/",
            "44",
            " -DSC_WRITE",
            "A",
        ),
        common.Mutant(
            "we_pulse_dropped",
            "s/N_WL[[:space:]]*: positive := max_natural(cycles_of(t_pwe_ns,"
            " clk_period_ns, margin_ns),/N_WL : positive := max_natural(1,/",
            "34",
            "-DCFG_B -DSC_WRITE",
            "B",
        ),
        common.Mutant(
            "we_high_wc_dropped",
            "s/max_natural(cycles_of(t_wc_ns, clk_period_ns, margin_ns), "
            "N_WL + 2) - N_WL - 1/1/",
            "34",
            "-DCFG_B -DSC_WRITE",
            "B",
        ),
        common.Mutant(
            "read_wait_rc_only",
            "s/cycles_of(max_natural(t_aa_ns, t_rc_ns), clk_period_ns, "
            "margin_ns)/cycles_of(t_rc_ns, clk_period_ns, margin_ns)/",
            "40",
            "-DCFG_B -DSC_READ",
            "B",
        ),
    ),
)
# (rótulo, veredito esperado, tag), na ordem do relatório.
EXPECTATIONS = (
    (
        "configuration A, scenario write: pins, bytes, phases, data and "
        "contract (bounded)",
        "PASS",
        "safety_a_write",
    ),
    ("configuration A, scenario write: cover", "PASS", "cover_a_write"),
    (
        "configuration B (three clocks per phase), scenario write: the same "
        "properties (bounded)",
        "PASS",
        "safety_b_write",
    ),
    ("configuration B, scenario write: cover", "PASS", "cover_b_write"),
    (
        "configuration A, scenario read: pins, bytes, phases, data and "
        "contract (bounded)",
        "PASS",
        "safety_a_read",
    ),
    ("configuration A, scenario read: cover", "PASS", "cover_a_read"),
    (
        "configuration B (three clocks per phase), scenario read: the same "
        "properties (bounded)",
        "PASS",
        "safety_b_read",
    ),
    ("configuration B, scenario read: cover", "PASS", "cover_b_read"),
    ("mutant lanes_swapped is caught", "FAIL", "mut_lanes_swapped"),
    ("mutant empty_half_written is caught", "FAIL", "mut_empty_half_written"),
    ("mutant stride_two is caught", "FAIL", "mut_stride_two"),
    ("mutant data_early is caught", "FAIL", "mut_data_early"),
    ("mutant window_ignored is caught", "FAIL", "mut_window_ignored"),
    ("mutant data_bus_in_read is caught", "FAIL", "mut_data_bus_in_read"),
    ("mutant oe_with_we is caught", "FAIL", "mut_oe_with_we"),
    ("mutant we_pulse_dropped is caught", "FAIL", "mut_we_pulse_dropped"),
    ("mutant we_high_wc_dropped is caught", "FAIL", "mut_we_high_wc_dropped"),
    ("mutant read_wait_rc_only is caught", "FAIL", "mut_read_wait_rc_only"),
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
            tuning=common.Tuning(timeout="1500"),
        )
    )


if __name__ == "__main__":
    sys.exit(main())
