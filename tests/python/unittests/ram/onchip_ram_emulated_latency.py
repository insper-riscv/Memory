"""Latência emulada da memória de dados on-chip, igual à do ram_chip.

A entrada LATENCY de 9 roda no adaptador sobre o bloco
(OnchipRamEmulated) e no ram_chip (OnchipRamEmulatedChip), com o mesmo
módulo. Uma palavra e uma linha levam LATENCY clocks depois daquele que
vê a requisição, em leitura e em escrita, em qualquer endereço e fora da
janela.
"""

import cocotb

from tests.python.unittests.checks import check_equal
from tests.python.unittests.dut import Dut
from tests.python.unittests.ram.onchip_ram_port import start
from tests.python.unittests.ram.ram_chip import BASE, load, store, word

LATENCY = 9
CLOCKS = LATENCY + 1  # Bordas até o ready ser visto, contando a primeira.


@cocotb.test()
async def test_a_word_takes_the_emulated_latency(dut: Dut):
    """Verifica os mesmos clocks na leitura e na escrita de palavra."""
    await start(dut)
    for a in (0x0, 0x44, 0xFFC):
        _, _, waited = await store(dut, BASE + a, word(a))
        check_equal(waited, CLOCKS, f"store at {a:#x}")
        value, _, waited = await load(dut, BASE + a)
        check_equal(waited, CLOCKS, f"load at {a:#x}")
        check_equal(value, word(a), f"data at {a:#x}")


@cocotb.test()
async def test_a_line_takes_the_emulated_latency(dut: Dut):
    """Verifica que uma linha custa os mesmos clocks que uma palavra."""
    await start(dut)
    for a in (0x0, 0x40, 0xFF0):
        _, _, waited = await store(dut, BASE + a, 1, words_x=2)
        check_equal(waited, CLOCKS, f"line store at {a:#x}")
        _, _, waited = await load(dut, BASE + a, line=True)
        check_equal(waited, CLOCKS, f"line load at {a:#x}")


@cocotb.test()
async def test_the_outside_of_the_window_takes_the_same_time(dut: Dut):
    """Verifica que um acesso além da janela não é mais rápido."""
    await start(dut)
    value, _, waited = await load(dut, BASE + 0x1000)
    check_equal(waited, CLOCKS)
    check_equal(value, 0)
