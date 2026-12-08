"""epcs_xip.

Adaptador de leitura direta da flash de configuração serial contra o
modelo de chip SPI: leituras de palavra e de linha com o contrato do
chip de flash, a janela que começa na região do usuário, o zero de uma
leitura fora da janela e os clocks de um quadro, que crescem com o
divisor do clock SPI e com os bytes lidos. O modelo do chip sinaliza
uma violação quando o adaptador envia uma instrução inútil para uma
leitura, por isso todo teste confere esse sinal também.

"""

import struct

import cocotb
from cocotb.triggers import RisingEdge, Timer

from tests.python.unittests.checks import Prng, check_equal, check_true
from tests.python.unittests.clocking import settle
from tests.python.unittests.dut import Dut
from tests.python.unittests.flashface import read, start

WORD, LINE = 0, 1


def pattern(addr: int) -> int:
    """Retorna o byte inicial do modelo do chip em um endereço."""
    return (addr * 37 + addr // 256 * 11 + 5) % 251


def generic(dut: Dut, name: str) -> int:
    """Retorna um generic inteiro do projeto."""
    return int(getattr(dut, name).value)


def expected(dut: Dut, addr: int, line: int) -> list[int]:
    """Retorna as palavras do chip para um pedido dentro da janela."""
    window = generic(dut, "window_bytes")
    offset = generic(dut, "chip_offset")
    size = 16 if line else 4
    first = addr & ~(size - 1)
    base = offset + (first & (window - 1))
    data = bytes(pattern(base + i) for i in range(size))
    return list(struct.unpack("<" + "I" * (size // 4), data))


def frame_clocks(dut: Dut, line: int) -> int:
    """Retorna os clocks do pedido até o ready.

    Um byte leva oito bits de 2 x clk_div clocks e um clock para
    carregar. O quadro termina com mais meio período e o intervalo de
    CS# alto, e o pedido, a captura e o ready levam três clocks.
    """
    div = generic(dut, "clk_div")
    header = 5 if generic(dut, "fast_read") else 4
    count = header + (16 if line else 4)
    gap = (generic(dut, "gap_ticks") + 1) * div
    return count * (16 * div + 1) + gap + 3


async def check_chip(dut: Dut) -> None:
    """Verifica que o modelo do chip não viu instrução fora da lista."""
    await Timer(1, unit="ns")
    check_equal(int(dut.o_violation.value), 0, "chip model violation")


@cocotb.test()
async def test_word_reads_the_window_from_the_chip_offset(dut: Dut):
    """Verifica que ler uma palavra devolve os bytes do chip."""
    await start(dut)
    window = generic(dut, "window_bytes")
    for addr in (0, 4, 0x40, window - 4, 0x1234 & ~3):
        words, _ = await read(dut, addr, WORD)
        check_equal(words, expected(dut, addr, WORD), f"word {addr:#x}")
    await check_chip(dut)


@cocotb.test()
async def test_line_reads_four_words_aligned_to_the_line(dut: Dut):
    """Verifica que a linha começa no endereço alinhado a 16 bytes."""
    await start(dut)
    window = generic(dut, "window_bytes")
    for addr in (0, 0x10, 0x20, window - 16, 0x30):
        words, _ = await read(dut, addr, LINE)
        check_equal(words, expected(dut, addr, LINE), f"line {addr:#x}")
    words, _ = await read(dut, 0x4C, LINE)
    check_equal(words, expected(dut, 0x40, LINE), "unaligned line address")
    words, _ = await read(dut, 0x4E, WORD)
    check_equal(words, expected(dut, 0x4C, WORD), "unaligned word address")
    await check_chip(dut)


@cocotb.test()
async def test_read_outside_the_window_is_zero_without_the_chip(dut: Dut):
    """Verifica que ler além da janela dá zero e mantém CS# alto."""
    await start(dut)
    window = generic(dut, "window_bytes")
    for line in (WORD, LINE):
        dut.i_addr.value = window
        dut.i_line.value = line
        dut.i_rden.value = 1
        touched = False
        for _ in range(8):
            await settle(dut)
            touched = touched or int(dut.o_cs_n.value) == 0
        check_equal(int(dut.o_ready.value), 1, "answers at once")
        check_equal(int(dut.o_rdata.value), 0, "word 0 is zero")
        if line:
            check_equal(int(dut.o_rdata_x.value), 0, "words 1 to 3 are zero")
        check_true(not touched, "the chip is not selected")
        dut.i_rden.value = 0
        dut.i_advance.value = 1
        await RisingEdge(dut.i_clk)
        dut.i_advance.value = 0
        await Timer(1, unit="ns")
    words, _ = await read(dut, 0, LINE)
    check_equal(words, expected(dut, 0, LINE), "the next read is normal")
    await check_chip(dut)


@cocotb.test()
async def test_latency_follows_the_frame(dut: Dut):
    """Verifica os clocks de um quadro: divisor, intervalo e bytes."""
    await start(dut)
    _, word = await read(dut, 0x100, WORD)
    _, line = await read(dut, 0x100, LINE)
    check_equal(word, frame_clocks(dut, WORD), "word frame")
    check_equal(line, frame_clocks(dut, LINE), "line frame")
    await check_chip(dut)


@cocotb.test()
async def test_random_requests(dut: Dut):
    """Verifica uma sequência de leituras de palavra e linha no chip."""
    await start(dut)
    rng = Prng(0x5EED)
    window = generic(dut, "window_bytes")
    for _ in range(24):
        addr = rng.randrange(window)
        line = rng.randrange(2)
        words, _ = await read(dut, addr, line)
        check_equal(words, expected(dut, addr, line), f"{addr:#x} {line}")
    await check_chip(dut)
