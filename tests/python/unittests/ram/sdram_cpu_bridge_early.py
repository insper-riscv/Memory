"""O bridge com `early_rdata`, o caminho de instruções sem cache.

Uma busca sem cache pega a palavra na mesma borda que consome a
resposta, então o dado de leitura já deve ser o novo enquanto o ready
está alto e permanecer depois do advance. Uma escrita o deixa como
estava.
"""

import cocotb

from tests.python.unittests.checks import check_equal
from tests.python.unittests.dut import Dut
from tests.python.unittests.ram.sdram_cpu_bridge import (
    CPU_100_PS,
    AccessOptions,
    access,
    advance,
    start,
    word_of,
)


def line_words(dut: Dut) -> list[int]:
    """Devolve as quatro palavras que o bridge mostra."""
    extra = int(dut.o_rdata_x.value)
    return [int(dut.o_rdata.value)] + [
        (extra >> (32 * i)) & 0xFFFFFFFF for i in range(3)
    ]


@cocotb.test()
async def test_the_word_is_new_while_ready_is_up(dut: Dut):
    """Verifica que cada leitura mostra a própria palavra.

    Isso vale antes e depois do advance.
    """
    await start(dut, CPU_100_PS)
    for word in (0x100, 0x2345, 0x100, 0x7):
        got, _ = await access(dut, False, word)
        check_equal(got, word_of(word), "word at ready")
        await advance(dut)
        check_equal(int(dut.o_rdata.value), word_of(word), "word after")


@cocotb.test()
async def test_the_line_is_new_while_ready_is_up(dut: Dut):
    """Verifica que a linha lida mostra as quatro antes do advance."""
    await start(dut, CPU_100_PS)
    for word in (0x2000, 0x3000):
        await access(dut, False, word, options=AccessOptions(line=True))
        expected = [word_of(word + i) for i in range(4)]
        check_equal(line_words(dut), expected, "line at ready")
        await advance(dut)
        check_equal(line_words(dut), expected, "line after")


@cocotb.test()
async def test_a_write_keeps_the_read_data(dut: Dut):
    """Verifica que uma escrita não mexe no dado da última leitura."""
    await start(dut, CPU_100_PS)
    await access(dut, False, 0x55)
    await advance(dut)
    await access(dut, True, 0x66, 0xDEADBEEF)
    check_equal(int(dut.o_rdata.value), word_of(0x55), "during the write")
    await advance(dut)
    check_equal(int(dut.o_rdata.value), word_of(0x55), "after the write")
