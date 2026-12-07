"""Verificação formal do árbitro de portas da RAM.

Veja docs/pt-br/formal/formal.md. Precisa de ghdl, yosys, sby e do
solver do engine (FORMAL_ENGINE), todos na imagem de toolchain do
insper-riscv/Infra.

Roda da raiz do repositório::

    uv run --no-project python -m formal.ram_port_arbiter.run

As provas rodam lado a lado (veja formal/common.py).
"""

import sys
from pathlib import Path

from formal import common

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src/RAM/SoC/ram_port_arbiter.vhd"
BLOCK = common.Block(
    "ram_port_arbiter",
    SRC,
    ROOT / "formal/ram_port_arbiter/props.sv",
    ROOT / "build/formal_ram_port_arbiter",
)

UTILS = ROOT / "src/common/src/utils_pkg.vhd"
CONFIG = ROOT / "src/common/src/config_pkg.vhd"


def netlist(vhdl: Path, name: str) -> None:
    """Gera o netlist e uma cópia que expõe os registradores."""
    common.synthesize(
        BLOCK.out,
        common.Netlist(
            name,
            "ram_port_arbiter",
            [UTILS, CONFIG, vhdl],
            exposed=[
                "owner:1",
                "last_a",
                "a_write_q",
                "a_fresh_q",
                "b_fresh_q",
            ],
            marker=(
                "assign dbg_owner = owner;",
                "the netlist has no register named owner: "
                "the exposure did not apply",
            ),
        ),
    )


def netlists() -> None:
    """Gera o netlist do árbitro."""
    netlist(SRC, "arb")


# (netlist, modo, profundidade, defines, tag).
PROOFS = (
    ("arb_dbg.v", "bmc", "40", "-DFAIRNESS -DN=9", "wait"),
    ("arb_dbg.v", "bmc", "40", "-DFAIRNESS -DN=8", "wait_tight"),
    ("arb_dbg.v", "prove", "8", "", "safety"),
    ("arb_dbg.v", "cover", "30", "-DCOVER", "cover"),
)
# Cada grupo começa junto e é esperado antes do seguinte.
MUTANTS = (
    (
        common.Mutant(
            "ready_to_both",
            "s/o_b_ready   <= i_ready when owner = O_B else '0';/o_b_ready  "
            " <= i_ready;/",
            "20",
            "",
        ),
        common.Mutant(
            "b_release_wrong",
            "s/if i_b_advance = '1' and i_ready = '1' then/if i_a_advance = "
            "'1' and i_ready = '1' then/",
            "20",
            "",
        ),
        common.Mutant(
            "release_too_early",
            "s/if i_a_advance = '1' and i_ready = '1' then/if i_a_advance = "
            "'1' then/",
            "20",
            "",
        ),
        common.Mutant(
            "write_from_idle",
            "s/o_wren    <= i_a_wren when owner = O_A else '0';/o_wren    "
            "<= i_a_wren;/",
            "20",
            "",
        ),
        common.Mutant(
            "owner_b_gets_a",
            "s/o_addr    <= i_a_addr when owner = O_A else i_b_addr;/o_addr "
            "   <= i_a_addr;/",
            "20",
            "",
        ),
        common.Mutant(
            "data_not_held",
            "s/o_a_rdata   <= i_rdata when a_fresh_q = '1' else "
            "a_data_q;/o_a_rdata   <= i_rdata;/",
            "20",
            "",
        ),
        common.Mutant(
            "line_not_held",
            "s/o_b_rdata_x <= i_rdata_x when b_fresh_q = '1' else "
            "b_line_q;/o_b_rdata_x <= i_rdata_x;/",
            "20",
            "",
        ),
        common.Mutant(
            "data_not_kept", "s/a_data_q <= i_rdata;/null;/", "20", ""
        ),
        common.Mutant(
            "write_takes_data",
            "s/a_fresh_q <= not a_write_q;/a_fresh_q <= '1';/",
            "20",
            "",
        ),
        common.Mutant(
            "data_before_end",
            "s/o_b_rdata   <= i_rdata when b_fresh_q = '1' else "
            "b_data_q;/o_b_rdata   <= i_rdata when owner = O_B else "
            "b_data_q;/",
            "20",
            "",
        ),
        common.Mutant(
            "a_always_first",
            "s/ and (i_b_rden = '0' or last_a = '0') then/ then/",
            "40",
            "-DFAIRNESS",
        ),
    ),
)
# (rótulo, veredito esperado, tag), na ordem do relatório.
EXPECTATIONS = (
    ("safety, unbounded (k-induction)", "PASS", "safety"),
    ("cover: every situation is reachable", "PASS", "cover"),
    ("a request is answered within N clocks (depth 40)", "PASS", "wait"),
    ("N - 1 clocks are not enough (the bound is tight)", "FAIL", "wait_tight"),
    ("mutant ready_to_both is caught", "FAIL", "mut_ready_to_both"),
    ("mutant b_release_wrong is caught", "FAIL", "mut_b_release_wrong"),
    ("mutant release_too_early is caught", "FAIL", "mut_release_too_early"),
    ("mutant write_from_idle is caught", "FAIL", "mut_write_from_idle"),
    ("mutant owner_b_gets_a is caught", "FAIL", "mut_owner_b_gets_a"),
    ("mutant data_not_held is caught", "FAIL", "mut_data_not_held"),
    ("mutant line_not_held is caught", "FAIL", "mut_line_not_held"),
    ("mutant data_not_kept is caught", "FAIL", "mut_data_not_kept"),
    ("mutant write_takes_data is caught", "FAIL", "mut_write_takes_data"),
    ("mutant data_before_end is caught", "FAIL", "mut_data_before_end"),
    ("mutant a_always_first is caught", "FAIL", "mut_a_always_first"),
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
