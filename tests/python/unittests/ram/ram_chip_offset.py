"""O ram_chip com base_kib igual a 8.

O chip começa 8 KiB dentro da região de 64 MB, então o endereço do chip
é o endereço da região menos a base. Uma memória fora do início da
região ainda cabe na janela.
"""

import cocotb

from tests.python.unittests.dut import Dut
from tests.python.unittests.ram.ram_chip import (
    check_offset_base,
    check_offset_outside,
    debug_word,
    start,
)

WINDOW = 1 << 12  # 4 KB, o size_bytes da entrada.


@cocotb.test()
async def test_the_chip_starts_at_the_base(dut: Dut):
    """Verifica que a primeira palavra do chip é a palavra da base."""
    await start(dut)
    await check_offset_base(dut, debug_word)


@cocotb.test()
async def test_outside_the_chip_is_zero(dut: Dut):
    """Verifica a palavra antes da base e a seguinte ao fim."""
    await start(dut)
    await check_offset_outside(dut, WINDOW)
