"""Testa o ifetch_bridge com uma instrução partida entre duas linhas.

Com Zca uma instrução de 32 bits começa na última meia palavra de uma
linha (ou palavra) e termina na seguinte. O núcleo lê a primeira parte,
pede a segunda e, numa falta, descarta o que leu, apresenta por um ciclo
o endereço que vem depois e volta à primeira parte. A busca tem de
terminar com qualquer latência da memória.

"""

import cocotb
from cocotb.triggers import RisingEdge, Timer

from tests.python.unittests.cache.fetch_port import fetch_early
from tests.python.unittests.cache.ifetch_bridge import (
    BASE,
    pulse_invalidate,
    start,
)
from tests.python.unittests.cache.line_memory import word
from tests.python.unittests.checks import check_equal
from tests.python.unittests.dut import Dut

LATENCIES = 16  # Latências da memória exercitadas, de 0 a 15
TRIES = 8  # Voltas do núcleo à primeira parte antes de desistir


async def split_fetch(dut: Dut, first: int, second: int) -> None:
    """Busca as duas partes como o alinhador do núcleo."""
    for _ in range(TRIES):
        data, _ = await fetch_early(dut, first)
        check_equal(data, word(first))
        await RisingEdge(dut.i_clk)
        dut.i_addr.value = second
        await Timer(1, unit="ns")
        if int(dut.o_ready.value) == 1:
            check_equal(int(dut.o_data.value), word(second))
            return
        await RisingEdge(dut.i_clk)
        dut.i_addr.value = second + 4  # Ciclo da repetição
        await RisingEdge(dut.i_clk)
    raise AssertionError(f"livelock between {first:#x} and {second:#x}")


@cocotb.test()
async def test_split_instruction_always_completes(dut: Dut) -> None:
    """Verifica a instrução partida em toda latência."""
    mem = await start(dut)
    for latency in range(LATENCIES):
        mem.latency = latency
        await pulse_invalidate(dut)
        first = BASE + 0x100 * latency + 0x0C
        await split_fetch(dut, first, first + 4)
