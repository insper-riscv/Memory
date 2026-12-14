"""O onchip_ram_port com base_kib igual a 8.

A memória de dados começa 8 KiB dentro da região de 64 MB, então o
endereço nela é o endereço da região menos a base.
"""

import cocotb

from tests.python.unittests.dut import Dut
from tests.python.unittests.ram.onchip_ram_port import (
    WINDOW,
    debug_word,
    start,
)
from tests.python.unittests.ram.ram_chip import (
    check_offset_base,
    check_offset_outside,
)


@cocotb.test()
async def test_the_ram_starts_at_the_base(dut: Dut):
    """Verifica que a primeira palavra é a palavra da base."""
    await start(dut)
    await check_offset_base(dut, debug_word)


@cocotb.test()
async def test_outside_the_ram_is_zero(dut: Dut):
    """Verifica a palavra antes da base e a seguinte ao fim."""
    await start(dut)
    await check_offset_outside(dut, WINDOW)
