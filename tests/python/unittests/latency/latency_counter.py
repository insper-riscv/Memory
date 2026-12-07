"""Testes cocotb do latency_counter.

É a máquina de contagem de latência compartilhada pelos modelos de
memória. A última borda de uma contagem de N vem N bordas depois da
que a carrega, uma nova carga na última borda reinicia a contagem e
um reset a encerra.
"""

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, Timer

from tests.python.unittests.checks import check_equal
from tests.python.unittests.dut import Dut

MAX_COUNT = 255


async def start(dut: Dut):
    """Inicia o clock e reseta o DUT."""
    cocotb.start_soon(Clock(dut.i_clk, 10, unit="ns").start())
    dut.i_rst.value = 1
    dut.i_load.value = 0
    dut.i_count.value = 0
    for _ in range(3):
        await RisingEdge(dut.i_clk)
    dut.i_rst.value = 0
    await Timer(1, unit="ns")


async def load(dut: Dut, count: int):
    """Carrega uma contagem na próxima borda e volta depois dela."""
    dut.i_count.value = count
    dut.i_load.value = 1
    await RisingEdge(dut.i_clk)
    await Timer(1, unit="ns")
    dut.i_load.value = 0


async def watch(dut: Dut, count: int):
    """Verifica as duas saídas nas bordas que seguem uma carga.

    O valor lido depois da borda k - 1 é o que o dono vê na borda k.
    """
    effective = max(count, 1)
    for k in range(1, effective + 1):
        check_equal(int(dut.o_last.value), int(k == effective), f"last at {k}")
        check_equal(int(dut.o_wait.value), int(k < effective), f"wait at {k}")
        await RisingEdge(dut.i_clk)
        await Timer(1, unit="ns")
    check_equal(int(dut.o_last.value), 0, "last once")
    check_equal(int(dut.o_wait.value), 0, "free after the count")


@cocotb.test()
async def test_the_last_edge_is_the_nth(dut: Dut):
    """Verifica a última borda para contagens de zero a dezenas."""
    await start(dut)
    for count in [*range(0, 40), 100, MAX_COUNT]:
        await load(dut, count)
        await watch(dut, count)


@cocotb.test()
async def test_idle_is_quiet(dut: Dut):
    """Verifica se nada sobe sem uma carga."""
    await start(dut)
    for _ in range(20):
        check_equal(int(dut.o_last.value), 0)
        check_equal(int(dut.o_wait.value), 0)
        await RisingEdge(dut.i_clk)
        await Timer(1, unit="ns")


@cocotb.test()
async def test_a_load_on_the_last_edge_restarts(dut: Dut):
    """Verifica as contagens encadeadas de uma linha, a carga vence."""
    await start(dut)
    await load(dut, 6)
    for _ in range(5):
        await RisingEdge(dut.i_clk)
        await Timer(1, unit="ns")
    check_equal(int(dut.o_last.value), 1)
    await load(dut, 4)
    await watch(dut, 4)


@cocotb.test()
async def test_a_load_in_the_middle_replaces_the_count(dut: Dut):
    """Verifica se uma carga antes do fim reinicia a contagem."""
    await start(dut)
    await load(dut, 10)
    for _ in range(3):
        await RisingEdge(dut.i_clk)
        await Timer(1, unit="ns")
    await load(dut, 5)
    await watch(dut, 5)


@cocotb.test()
async def test_reset_ends_the_count(dut: Dut):
    """Verifica se um reset no meio não deixa última borda."""
    await start(dut)
    await load(dut, 8)
    for _ in range(2):
        await RisingEdge(dut.i_clk)
        await Timer(1, unit="ns")
    dut.i_rst.value = 1
    await RisingEdge(dut.i_clk)
    await Timer(1, unit="ns")
    dut.i_rst.value = 0
    for _ in range(12):
        check_equal(int(dut.o_last.value), 0)
        check_equal(int(dut.o_wait.value), 0)
        await RisingEdge(dut.i_clk)
        await Timer(1, unit="ns")
