"""Latência emulada menor do que o bloco consegue.

Com LATENCY igual a 3 o adaptador pede 4 clocks para ver uma palavra
pronta, mais que os 3 do bloco, e mantém os 6 estruturais de uma linha,
nunca menos.
"""

import cocotb

from tests.python.unittests.checks import check_equal
from tests.python.unittests.dut import Dut
from tests.python.unittests.ram.onchip_ram_port import start
from tests.python.unittests.ram.ram_chip import BASE, load, store, word

WORD_CLOCKS = 4  # A latência 3 pede 4 bordas, mais que as 3 do bloco.
LINE_CLOCKS = 6  # As 4 palavras de uma linha levam 6, mais que a latência.


@cocotb.test()
async def test_the_structural_minimum_holds(dut: Dut):
    """Verifica uma palavra e uma linha contra a latência maior."""
    await start(dut)
    _, _, waited = await store(dut, BASE + 0x10, word(1))
    check_equal(waited, WORD_CLOCKS)
    value, _, waited = await load(dut, BASE + 0x10)
    check_equal(waited, WORD_CLOCKS)
    check_equal(value, word(1))
    _, _, waited = await load(dut, BASE + 0x20, line=True)
    check_equal(waited, LINE_CLOCKS)
