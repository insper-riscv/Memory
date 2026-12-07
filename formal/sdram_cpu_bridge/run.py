"""Verificação formal da ponte da CPU com a SDRAM.

Veja docs/pt-br/formal/formal.md. Precisa de ghdl, yosys, sby e do
solver do engine (FORMAL_ENGINE), todos na imagem de toolchain do
insper-riscv/Infra.

Roda da raiz do repositório::

    uv run --no-project python -m formal.sdram_cpu_bridge.run

As provas rodam lado a lado (veja formal/common.py).
"""

import sys
from pathlib import Path

from formal import common

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src/RAM/SoC/sdram/sdram_cpu_bridge.vhd"
BLOCK = common.Block(
    "sdram_cpu_bridge",
    SRC,
    ROOT / "formal/sdram_cpu_bridge/props.sv",
    ROOT / "build/formal_sdram_cpu_bridge",
)

UTILS = ROOT / "src/common/src/utils_pkg.vhd"
CONFIG = ROOT / "src/common/src/config_pkg.vhd"
SYNCHRONIZER = ROOT / "src/common/src/synchronizer.vhd"
# Os generics de cada variante do netlist: a janela da ponte no chip
# (bit mais significativo forçado e offset) e a ponte que mostra o dado
# lido junto com o ready (early_rdata).
GENERICS = {
    "": [],
    "window": ["-gfixed_msb='1'", "-gword_offset=16"],
    "early": ["-gearly_rdata=true"],
}


def netlist(vhdl: Path, name: str, variant: str = "") -> None:
    """Gera o netlist e uma cópia que expõe o estado da ponte.

    A cópia mostra também as saídas dos sincronizadores e o toggle do
    pedido.
    """
    synchronizer = Path(
        common.formal_vhdl(SYNCHRONIZER, f"synchronizer_{name}")
    )
    common.synthesize(
        BLOCK.out,
        common.Netlist(
            name,
            "sdram_cpu_bridge",
            [UTILS, CONFIG, synchronizer, vhdl],
            generics=GENERICS[variant],
            exposed=["st:1", "ack_sync", "init_sync", "req_i"],
            marker=(
                "dbg_st",
                "the netlist has no register named st: "
                "the exposure did not apply",
            ),
        ),
    )


def netlists() -> None:
    """Gera o netlist padrão, o da janela e o do early_rdata."""
    netlist(SRC, "bridge")
    netlist(SRC, "window", "window")
    netlist(SRC, "early", "early")


# (netlist, modo, profundidade, defines, tag).
PROOFS = (
    ("bridge_dbg.v", "bmc", "30", "", "safety"),
    ("bridge_dbg.v", "cover", "40", "-DCOVER", "cover"),
    (
        "window_dbg.v",
        "bmc",
        "30",
        "-DWINDOW -DFMSB=1 -DWOFF=16",
        "safety_window",
    ),
    (
        "window_dbg.v",
        "cover",
        "40",
        "-DWINDOW -DFMSB=1 -DWOFF=16 -DCOVER",
        "cover_window",
    ),
    ("early_dbg.v", "bmc", "30", "-DEARLY", "safety_early"),
    ("early_dbg.v", "cover", "40", "-DEARLY -DCOVER", "cover_early"),
)
# Cada grupo começa junto e é esperado antes do seguinte.
MUTANTS = (
    (
        common.Mutant(
            "wrong_rdata",
            "s/pending   <= i_c_rdata;/pending   <= i_wdata;/",
            "30",
            "",
        ),
        common.Mutant(
            "rdata_x_zero",
            "s/pending_x <= i_c_rdata_x;/pending_x <= (others => '0');/",
            "30",
            "",
        ),
        common.Mutant(
            "init_ignored", "s/ and init_sync(0) = '1' then/ then/", "30", ""
        ),
        common.Mutant(
            "ack_unsynced",
            "s/if ack_sync(0) = req_i then/if i_ack_tog = req_i then/",
            "30",
            "",
        ),
        common.Mutant(
            "no_advance_wait",
            "s/            if i_mem_advance = '1' then/            if true "
            "then/",
            "30",
            "",
        ),
        common.Mutant(
            "write_as_read",
            "s/we_l[[:space:]]*<= i_wren;/we_l <= '0';/",
            "30",
            "",
        ),
        common.Mutant(
            "address_shifted",
            "s/chip_addr(i_addr(addr_bits + 1 downto "
            "2))/chip_addr(i_addr(addr_bits downto 1))/",
            "30",
            "",
        ),
        common.Mutant(
            "request_lost",
            "s/req_i[[:space:]]*<= not req_i;/req_i <= req_i;/",
            "30",
            "",
        ),
        common.Mutant(
            "write_updates_rdata",
            "s/if we_l = '0' then/if true then/",
            "30",
            "",
        ),
        common.Mutant(
            "win_msb_free",
            "s/v(addr_bits - 1) := fixed_msb;/null;/",
            "30",
            "-DWINDOW -DFMSB=1 -DWOFF=16",
            "window",
        ),
        common.Mutant(
            "win_offset_lost",
            "s/v := v + to_unsigned(word_offset, addr_bits);/null;/",
            "30",
            "-DWINDOW -DFMSB=1 -DWOFF=16",
            "window",
        ),
        common.Mutant(
            "win_offset_off",
            "s/to_unsigned(word_offset, addr_bits)/to_unsigned(word_offset "
            "+ 1, addr_bits)/",
            "30",
            "-DWINDOW -DFMSB=1 -DWOFF=16",
            "window",
        ),
        common.Mutant(
            "early_not_shown",
            "s/o_rdata   <= pending when show_pend else rdata_q;/o_rdata   "
            "<= rdata_q;/",
            "30",
            "-DEARLY",
            "early",
        ),
        common.Mutant(
            "early_on_write", "s/ and we_l = '0';/;/", "30", "-DEARLY", "early"
        ),
    ),
)
# (rótulo, veredito esperado, tag), na ordem do relatório.
EXPECTATIONS = (
    ("safety, bounded (30 clocks)", "PASS", "safety"),
    ("cover: every situation is reachable", "PASS", "cover"),
    ("safety of the window, bounded (30 clocks)", "PASS", "safety_window"),
    ("cover of the window: the address is moved", "PASS", "cover_window"),
    ("safety with early_rdata, bounded (30 clocks)", "PASS", "safety_early"),
    ("cover with early_rdata", "PASS", "cover_early"),
    ("mutant win_msb_free is caught", "FAIL", "mut_win_msb_free"),
    ("mutant win_offset_lost is caught", "FAIL", "mut_win_offset_lost"),
    ("mutant win_offset_off is caught", "FAIL", "mut_win_offset_off"),
    ("mutant early_not_shown is caught", "FAIL", "mut_early_not_shown"),
    ("mutant early_on_write is caught", "FAIL", "mut_early_on_write"),
    ("mutant wrong_rdata is caught", "FAIL", "mut_wrong_rdata"),
    ("mutant rdata_x_zero is caught", "FAIL", "mut_rdata_x_zero"),
    ("mutant init_ignored is caught", "FAIL", "mut_init_ignored"),
    ("mutant ack_unsynced is caught", "FAIL", "mut_ack_unsynced"),
    ("mutant no_advance_wait is caught", "FAIL", "mut_no_advance_wait"),
    ("mutant write_as_read is caught", "FAIL", "mut_write_as_read"),
    ("mutant address_shifted is caught", "FAIL", "mut_address_shifted"),
    ("mutant request_lost is caught", "FAIL", "mut_request_lost"),
    (
        "mutant write_updates_rdata is caught",
        "FAIL",
        "mut_write_updates_rdata",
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
        )
    )


if __name__ == "__main__":
    sys.exit(main())
