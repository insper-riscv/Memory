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


async def release_reset(dut: Dut) -> None:
    """Segura o reset por três clocks, o solta e espera mais três."""
    await wait_clocks(dut, 3)
    dut.i_rst.value = 0
    await wait_clocks(dut, 3)


async def wait_ready(dut: Dut, addr: int, timeout: int) -> int:
    """Espera o o_ready e devolve os clocks que levou."""
    for n in range(1, timeout):
        await settle(dut)
        if int(dut.o_ready.value) == 1:
            return n
    raise AssertionError(f"no ready for {addr:#x}")


async def advance_once(dut: Dut) -> None:
    """Avança o pipeline por uma borda e solta o pedido."""
    dut.i_mem_advance.value = 1
    await RisingEdge(dut.i_clk)
    await Timer(SETTLE_NS, unit="ns")
    dut.i_mem_advance.value = 0
    dut.i_rden.value = 0


async def pulse_inval_region(dut: Dut, first: int, last: int) -> None:
    """Levanta a invalidação da região por um ciclo."""
    dut.i_inval_first.value = first
    dut.i_inval_last.value = last
    dut.i_inval_region.value = 1
    await RisingEdge(dut.i_clk)
    dut.i_inval_region.value = 0
