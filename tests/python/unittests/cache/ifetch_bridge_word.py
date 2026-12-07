"""Testa o ifetch_bridge com fetch_line falso.

A ponte pede só a palavra do endereço de busca, então cada endereço novo
paga a latência da memória.

"""

import cocotb

from tests.python.unittests.cache.ifetch_bridge import (
    BASE,
    fetch,
    start,
    word,
)
from tests.python.unittests.checks import check_equal
from tests.python.unittests.dut import Dut


@cocotb.test()
async def test_every_word_is_a_word_request(dut: Dut):
    """Verifica que cada palavra sequencial é um pedido próprio."""
    mem = await start(dut)
    for i in range(8):
        a = BASE + 4 * i
        data, _ = await fetch(dut, a)
        check_equal(data, word(a), f"{a:#x}")
    check_equal(mem.requests, [BASE + 4 * i for i in range(8)])
    check_equal(mem.lines, [0] * 8)


@cocotb.test()
async def test_a_held_word_makes_no_new_request(dut: Dut):
    """Verifica que a palavra do endereço mantido é servida de novo."""
    mem = await start(dut)
    a = BASE + 0x344
    await fetch(dut, a)
    data, waited = await fetch(dut, a)
    check_equal(data, word(a))
    check_equal(waited, 0)
    check_equal(mem.requests, [a])
