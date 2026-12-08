"""Esperas de clock dos testes: bordas e o tempo de assentar."""

from cocotb.triggers import RisingEdge, Timer

from tests.python.unittests.dut import Dut

SETTLE_NS = 1  # Tempo para a lógica combinacional assentar após a borda


async def wait_clocks(dut: Dut, count: int) -> None:
    """Espera ``count`` bordas de subida do clock."""
    for _ in range(count):
        await RisingEdge(dut.i_clk)


async def settle(dut: Dut) -> None:
    """Espera uma borda de subida e deixa as saídas assentarem."""
    await RisingEdge(dut.i_clk)
    await Timer(SETTLE_NS, unit="ns")


async def count_misses(dut: Dut, cycles: int) -> int:
    """Conta os ciclos com o_miss alto em ``cycles`` ciclos."""
    seen = 0
    for _ in range(cycles):
        await settle(dut)
        seen += int(dut.o_miss.value)
    return seen
