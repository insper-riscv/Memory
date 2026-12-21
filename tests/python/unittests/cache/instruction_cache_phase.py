"""Testa a icache com os dois clocks defasados (Issue #146).

A icache lê as RAMs no clock de busca (``i_clk``) e roda a máquina de
estados no clock do núcleo (``i_clk_cpu``). Os testes antigos ligam os
dois ao mesmo sinal; aqui o clock do núcleo é atrasado em frações do
período, como o PLL da plataforma pode entregá-lo, e o núcleo amostra
``o_ready`` e ``o_data`` na sua própria borda.

"""

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, Timer

from tests.python.unittests.cache.line_memory import LineMemory, word
from tests.python.unittests.checks import check_equal
from tests.python.unittests.dut import Dut
from tests.python.unittests.startup import fetch_idle

BASE = 0x40000000
PERIOD_NS = 20  # Período dos dois clocks
QUARTERS = (0, 1, 2, 3)  # Atrasos do clock do núcleo, em quartos de período
SWEEP = 270  # Ciclos da varredura que zera a validade de 256 linhas
SAMPLE_NS = 1  # Atraso da amostragem depois da borda do núcleo
WORDS = 96  # Palavras da busca sequencial
CONFLICT = 0x1000  # Distância que cai no mesmo índice com outra tag
TIMEOUT = 600  # Ciclos de núcleo que uma busca pode esperar


async def start(dut: Dut, quarter: int):
    """Inicia os clocks com o do núcleo atrasado e reinicia o DUT."""
    cocotb.start_soon(Clock(dut.i_clk, PERIOD_NS, unit="ns").start())
    if quarter:
        await Timer(quarter * PERIOD_NS // 4, unit="ns")
    cocotb.start_soon(Clock(dut.i_clk_cpu, PERIOD_NS, unit="ns").start())
    dut.i_rst.value = 1
    for name, value in fetch_idle(BASE).items():
        getattr(dut, name).value = value
    for _ in range(3):
        await RisingEdge(dut.i_clk_cpu)
    dut.i_rst.value = 0
    dut.i_sel.value = 0
    for _ in range(SWEEP):
        await RisingEdge(dut.i_clk_cpu)
    mem = LineMemory(dut)
    cocotb.start_soon(mem.run())
    return mem


async def core_fetch(dut: Dut, addr: int) -> int:
    """Segura o endereço até o ready, amostrando na borda do núcleo."""
    dut.i_addr.value = addr
    dut.i_sel.value = 1
    for _ in range(TIMEOUT):
        await RisingEdge(dut.i_clk_cpu)
        await Timer(SAMPLE_NS, unit="ns")
        if int(dut.o_ready.value) == 1:
            return int(dut.o_data.value)
    raise AssertionError(f"no ready for {addr:#x}")


async def run_phase(dut: Dut, quarter: int) -> None:
    """Busca código sequencial e conflitos com o clock defasado."""
    mem = await start(dut, quarter)
    where = f"cpu clock {quarter} quarter(s) of the period late"
    for i in range(WORDS):
        addr = BASE + 4 * i
        check_equal(await core_fetch(dut, addr), word(addr), where)
    check_equal(len(mem.requests), WORDS // 4, where)
    a, b = BASE + 0x040, BASE + 0x040 + CONFLICT
    for addr in (a, b, a, a + 4, b + 8):
        check_equal(await core_fetch(dut, addr), word(addr), where)


@cocotb.test()
async def test_the_cpu_clock_in_phase(dut: Dut):
    """Verifica a busca com os dois clocks em fase."""
    await run_phase(dut, QUARTERS[0])


@cocotb.test()
async def test_the_cpu_clock_a_quarter_late(dut: Dut):
    """Verifica a busca com o clock do núcleo um quarto atrasado."""
    await run_phase(dut, QUARTERS[1])


@cocotb.test()
async def test_the_cpu_clock_half_a_period_late(dut: Dut):
    """Verifica a busca com o clock do núcleo meio período atrasado."""
    await run_phase(dut, QUARTERS[2])


@cocotb.test()
async def test_the_cpu_clock_three_quarters_late(dut: Dut):
    """Verifica a busca com o clock do núcleo três quartos atrasado."""
    await run_phase(dut, QUARTERS[3])
