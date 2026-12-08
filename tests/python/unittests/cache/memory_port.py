"""Apoio dos testes da dcache: o lado escravo e a partida do DUT."""

from collections.abc import Awaitable, Callable, Sequence

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge

from tests.python.unittests.dut import Dut

CLOCK_NS = 10  # Período do clock do teste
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
