"""O ram_chip com base_kib igual a 8.

O chip começa 8 KiB dentro da região de 64 MB, então o endereço do chip
é o endereço da região menos a base. Uma RAM fora do início da região
ainda cabe na janela.
"""

import cocotb

from tests.python.unittests.checks import check_equal
from tests.python.unittests.dut import Dut
from tests.python.unittests.ram.ram_chip import (
    BASE,
    debug_word,
    load,
    start,
    store,
)

OFFSET = 8 * 1024
WINDOW = 1 << 12  # 4 KB, o size_bytes da entrada.


@cocotb.test()
async def test_the_chip_starts_at_the_base(dut: Dut):
    """Verifica que a primeira palavra do chip é a palavra da base."""
    await start(dut)
    await store(dut, BASE + OFFSET, 0x11112222)
    value, _, _ = await load(dut, BASE + OFFSET)
    check_equal(value, 0x11112222)
    check_equal(await debug_word(dut, 0), 0x11112222)


@cocotb.test()
async def test_outside_the_chip_is_zero(dut: Dut):
    """Verifica a palavra antes da base e a seguinte ao fim."""
    await start(dut)
    await store(dut, BASE + OFFSET, 0xAAAA0001)
    await store(dut, BASE + OFFSET - 4, 0xBBBB0002)
    await store(dut, BASE + OFFSET + WINDOW, 0xCCCC0003)
    value, _, _ = await load(dut, BASE + OFFSET - 4)
    check_equal(value, 0, "the word before the base is outside")
    value, _, _ = await load(dut, BASE + OFFSET + WINDOW)
    check_equal(value, 0, "the word after the end is outside")
    value, _, _ = await load(dut, BASE + OFFSET)
    check_equal(value, 0xAAAA0001, "the stores outside did not wrap around")
