"""Testa o flash_arbiter, com dois mestres de leitura na FLASH.

Os empates se alternam e uma concessão nunca é cortada.

"""

from dataclasses import dataclass, field

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, Timer

from tests.python.unittests.checks import check_equal
from tests.python.unittests.dut import Dut

LAT = 4


def word(addr: int):
    """Devolve a palavra que os modelos guardam em um endereço."""
    return ((addr * 2654435761) ^ 0x33330000) & 0xFFFFFFFF


@dataclass(eq=False)
class Chip:
    """Modela um chip com latência que segura o ready até o advance.

    Registra os pedidos que atendeu e se liga ao DUT.

    """

    dut: Dut
    log: list[int] = field(init=False, default_factory=list[int])
    busy: bool = field(init=False, default=False)

    async def run(self):
        """Dirige o lado escravo da porta, ciclo a ciclo."""
        dut = self.dut
        state, count = "idle", 0
        dut.i_ready.value = 0
        while True:
            await RisingEdge(dut.i_clk)
            if state == "idle" and int(dut.o_rden.value) == 1:
                self.log.append(int(dut.o_addr.value))
                state, count = "wait", LAT
            elif state == "wait":
                count -= 1
                if count == 0:
                    a = self.log[-1]
                    dut.i_rdata.value = word(a)
                    dut.i_ready.value = 1
                    state = "done"
            elif state == "done" and int(dut.o_advance.value) == 1:
                dut.i_ready.value = 0
                state = "idle"


async def start(dut: Dut):
    """Inicia o clock e reinicia o DUT."""
    cocotb.start_soon(Clock(dut.i_clk, 10, unit="ns").start())
    dut.i_rst.value = 1
    for n in (
        "i_a_rden",
        "i_a_advance",
        "i_b_rden",
        "i_b_advance",
        "i_a_line",
        "i_b_line",
    ):
        getattr(dut, n).value = 0
    dut.i_a_addr.value = 0
    dut.i_b_addr.value = 0
    dut.i_rdata_x.value = 0
    dut.i_rdata.value = 0
    dut.i_ready.value = 0
    for _ in range(3):
        await RisingEdge(dut.i_clk)
    dut.i_rst.value = 0
    chip = Chip(dut)
    cocotb.start_soon(chip.run())
    return chip


@dataclass(frozen=True)
class MasterOptions:
    """Opções de master."""

    start_delay: int = 0
    hold_after: int = 0


MASTER_DEFAULT = MasterOptions()


async def master(
    dut: Dut,
    who: str,
    addr: int,
    results: list[tuple[str, int, int, int]],
    *,
    options: MasterOptions = MASTER_DEFAULT,
):
    """Modela um mestre como uma cache.

    Segura o pedido até o ready, avança e o solta na mesma borda.

    """
    for _ in range(options.start_delay):
        await RisingEdge(dut.i_clk)
    rden = getattr(dut, f"i_{who}_rden")
    adv = getattr(dut, f"i_{who}_advance")
    ready = getattr(dut, f"o_{who}_ready")
    rdata = getattr(dut, f"o_{who}_rdata")
    getattr(dut, f"i_{who}_addr").value = addr
    rden.value = 1
    clocks = 0
    while True:
        await RisingEdge(dut.i_clk)
        await Timer(1, unit="ns")
        clocks += 1
        if int(ready.value) == 1:
            results.append((who, addr, int(rdata.value), clocks))
            adv.value = 1
            await RisingEdge(dut.i_clk)
            await Timer(1, unit="ns")
            rden.value = 0
            adv.value = 0
            for _ in range(options.hold_after):
                await RisingEdge(dut.i_clk)
            return


@cocotb.test()
async def test_single_requests(dut: Dut):
    """Verifica os pedidos isolados."""
    chip = await start(dut)
    res: list[tuple[str, int, int, int]] = []
    await master(dut, "a", 0x20000010, res)
    await master(dut, "b", 0x20000020, res)
    check_equal(
        [(w, a) for w, a, _, _ in res],
        [
            ("a", 0x20000010),
            ("b", 0x20000020),
        ],
    )
    check_equal(
        [d for _, _, d, _ in res], [word(0x20000010), word(0x20000020)]
    )
    check_equal(chip.log, [0x20000010, 0x20000020])


@cocotb.test()
async def test_a_wins_a_tie_then_b_follows(dut: Dut):
    """Verifica que a vence um empate e b vem em seguida."""
    chip = await start(dut)
    res: list[tuple[str, int, int, int]] = []
    ta = cocotb.start_soon(master(dut, "a", 0x20000100, res))
    tb = cocotb.start_soon(master(dut, "b", 0x20000200, res))
    await ta
    await tb
    check_equal([w for w, _, _, _ in res], ["a", "b"])
    check_equal(chip.log, [0x20000100, 0x20000200])


@cocotb.test()
async def test_a_grant_is_not_cut(dut: Dut):
    """Verifica que uma concessão não é cortada."""
    chip = await start(dut)
    res: list[tuple[str, int, int, int]] = []
    tb = cocotb.start_soon(master(dut, "b", 0x20000300, res))
    # A aparece enquanto B está sendo atendido.
    ta = cocotb.start_soon(
        master(dut, "a", 0x20000400, res, options=MasterOptions(start_delay=2))
    )
    await tb
    await ta
    check_equal([w for w, _, _, _ in res], ["b", "a"])
    check_equal(chip.log, [0x20000300, 0x20000400])
    # Cada mestre recebeu a sua própria palavra.
    check_equal(
        {a: d for _, a, d, _ in res},
        {
            0x20000300: word(0x20000300),
            0x20000400: word(0x20000400),
        },
    )


@cocotb.test()
async def test_b_is_not_starved_by_back_to_back_requests_of_a(dut: Dut):
    """Verifica que b não passa fome com pedidos seguidos de a."""
    await start(dut)
    res: list[tuple[str, int, int, int]] = []

    async def a_twice():
        await master(dut, "a", 0x20000500, res)
        await master(dut, "a", 0x20000510, res)

    ta = cocotb.start_soon(a_twice())
    tb = cocotb.start_soon(
        master(dut, "b", 0x20000600, res, options=MasterOptions(start_delay=3))
    )
    await ta
    await tb
    order = [w for w, _, _, _ in res]
    check_equal(order, ["a", "b", "a"], order)
