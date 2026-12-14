"""Testa a icache com window_bits igual a 27.

A janela de 128 MiB da DE2-115: a tag guarda o bit 26 do endereço, então
dois endereços a 64 MiB de distância são duas linhas, e o pedido à
memória leva o endereço inteiro.

"""

import cocotb

from tests.python.unittests.cache.instruction_cache import (
    BASE,
    fetch,
    start,
    word,
)
from tests.python.unittests.checks import check_equal, check_true
from tests.python.unittests.dut import Dut

HALF_WINDOW = 64 << 20  # O bit 26 que a janela de 64 MiB deixava de fora
WINDOW = 128 << 20
FLASH = 0x20000000
LINE = 0xF


@cocotb.test()
async def test_addresses_64_mib_apart_are_not_confused(dut: Dut):
    """Verifica que o bit 26 faz parte da tag."""
    mem = await start(dut)
    a = BASE + 0x1230
    b = a + HALF_WINDOW
    for addr in (a, b, a):
        data, waited = await fetch(dut, addr)
        check_equal(data, word(addr), f"{addr:#x}")
        check_true(waited > 0, f"{addr:#x} hit a line of the other half")
    check_equal(mem.requests, [a & ~LINE, b & ~LINE, a & ~LINE])


@cocotb.test()
async def test_the_last_line_of_the_window_is_requested_whole(dut: Dut):
    """Verifica o pedido da última linha dos 128 MiB."""
    mem = await start(dut)
    top = BASE + WINDOW - 16
    for i in range(4):
        data, _ = await fetch(dut, top + 4 * i)
        check_equal(data, word(top + 4 * i), f"{top + 4 * i:#x}")
    check_equal(mem.requests, [top])


@cocotb.test()
async def test_the_flash_and_the_upper_half_are_told_apart(dut: Dut):
    """Verifica que o bit de região ainda separa as instruções."""
    mem = await start(dut)
    f = FLASH + 0x1230
    s = BASE + HALF_WINDOW + 0x1230
    for addr in (f, s, f):
        data, _ = await fetch(dut, addr)
        check_equal(data, word(addr), f"{addr:#x}")
    check_equal(mem.requests, [f & ~LINE, s & ~LINE, f & ~LINE])
