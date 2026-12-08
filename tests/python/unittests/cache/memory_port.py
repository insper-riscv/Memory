"""Apoio dos testes da dcache: o lado escravo e a partida do DUT."""

from collections.abc import Awaitable, Callable, Sequence

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, Timer

from tests.python.unittests.dut import Dut

CLOCK_NS = 10  # Período do clock do teste
DCACHE_IDLE = (
    "i_rden",
    "i_wren",
    "i_mem_advance",
    "i_flush",
    "i_invalidate",
    "i_inval_region",
    "i_d_ready",
)  # Entradas da dcache que ficam em zero no reset
RESET_CLOCKS = 3  # Ciclos com o reset ativo


async def serve(
    dut: Dut,
    answer_read: Callable[[], Awaitable[None]],
    answer_write: Callable[[], Awaitable[None]],
):
    """Dirige o lado escravo da porta de memória, ciclo a ciclo."""
    dut.i_d_ready.value = 0
    while True:
        await RisingEdge(dut.i_clk)
        if int(dut.o_d_rden.value) == 1:
            await answer_read()
        elif int(dut.o_d_wren.value) == 1:
            await answer_write()


def begin(dut: Dut, idle: Sequence[str]):
    """Inicia o clock, ativa o reset e zera os sinais ociosos.

    Zera também os dados e põe todos os bytes em ``i_byteena``.

    """
    cocotb.start_soon(Clock(dut.i_clk, CLOCK_NS, unit="ns").start())
    dut.i_rst.value = 1
    for name in idle:
        getattr(dut, name).value = 0
    dut.i_wdata.value = 0
    dut.i_byteena.value = 0xF
    dut.i_d_rdata.value = 0
    dut.i_d_rdata_x.value = 0


async def release(dut: Dut):
    """Mantém o reset por alguns ciclos e o libera."""
    for _ in range(RESET_CLOCKS):
        await RisingEdge(dut.i_clk)
    dut.i_rst.value = 0


async def wait_clocks(dut: Dut, count: int):
    """Espera ``count`` bordas de subida do clock."""
    for _ in range(count):
        await RisingEdge(dut.i_clk)


async def pulse_ready(dut: Dut):
    """Põe o ready da memória em um por um clock."""
    dut.i_d_ready.value = 1
    await RisingEdge(dut.i_clk)
    dut.i_d_ready.value = 0


async def reset_core(dut: Dut, base: int, extra: Sequence[str] = ()) -> None:
    """Reinicia o DUT e põe o endereço em ``base``."""
    begin(dut, (*DCACHE_IDLE, *extra))
    dut.i_addr.value = base
    await release(dut)


async def access(
    dut: Dut,
    addr: int,
    wr: int | None = None,
    be: int = 0xF,
    timeout: int = 400,
):
    """Faz um acesso do núcleo.

    Devolve (valor lido ou None, ciclos até o ready).

    """
    dut.i_addr.value = addr
    dut.i_byteena.value = be
    if wr is None:
        dut.i_rden.value = 1
    else:
        dut.i_wren.value = 1
        dut.i_wdata.value = wr
    for n in range(timeout):
        await RisingEdge(dut.i_clk)
        await Timer(1, unit="ns")
        if int(dut.o_ready.value) == 1:
            dut.i_mem_advance.value = 1
            await RisingEdge(dut.i_clk)
            await Timer(1, unit="ns")
            dut.i_rden.value = 0
            dut.i_wren.value = 0
            dut.i_mem_advance.value = 0
            return (int(dut.o_rdata.value) if wr is None else None), n
    raise AssertionError(f"no ready for {addr:#x}")
