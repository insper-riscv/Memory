"""O sram_ctrl.

O controlador de SRAM assíncrona contra o modelo do chip. Cobre o
contrato do chip de RAM (acessos de palavra e de linha, byte enables, a
janela, o ready mantido até o advance e o dado mudando no advance) e os
clocks por acesso que decorrem dos generics de tempo. O modelo do chip
falha a simulação quando o controlador quebra um tempo do chip, então um
teste que termina também provou o tempo.
"""

import math
from dataclasses import dataclass

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, Timer

from tests.python.unittests.checks import Prng, check_equal
from tests.python.unittests.dut import Dut

REGION = 0x40000000
SIZE = 65536
MASK32 = 0xFFFFFFFF


class Chip:
    """O conteúdo de referência do chip, em bytes.

    Começa com zeros, como o modelo faz.
    """

    def __init__(self) -> None:
        """Inicializa Chip."""
        self.mem = bytearray(SIZE)

    def write(self, off: int, value: int, be: int) -> None:
        """Escreve os bytes habilitados de uma palavra alinhada."""
        for b in range(4):
            if (be >> b) & 1:
                self.mem[off + b] = (value >> (8 * b)) & 0xFF

    def word(self, off: int) -> int:
        """Devolve a palavra em um offset alinhado à palavra."""
        end = off + 4
        return int.from_bytes(self.mem[off:end], "little")

    def line(self, off: int) -> list[int]:
        """Devolve as quatro palavras da linha que contém o offset."""
        base = off & ~15
        return [self.word(base + 4 * i) for i in range(4)]


# O chip mantém seu conteúdo de um teste para o seguinte, então a
# referência também.
CHIP = Chip()


def generic(dut: Dut, name: str) -> int:
    """Devolve um generic inteiro do design."""
    return int(getattr(dut, name).value)


def window_base(dut: Dut) -> int:
    """Devolve o endereço do primeiro byte do chip."""
    return REGION + generic(dut, "base_kib") * 1024


async def start(dut: Dut):
    """Inicia o clock e reinicia o DUT."""
    cocotb.start_soon(
        Clock(dut.i_clk, generic(dut, "clk_period_ns"), unit="ns").start()
    )
    dut.i_rst.value = 1
    for name in ("i_rden", "i_wren", "i_advance", "i_line"):
        getattr(dut, name).value = 0
    dut.i_addr.value = 0
    dut.i_wdata.value = 0
    dut.i_byteena.value = 0xF
    dut.i_wdata_x.value = 0
    dut.i_byteena_x.value = 0xFFF
    for _ in range(3):
        await RisingEdge(dut.i_clk)
    dut.i_rst.value = 0
    for _ in range(3):
        await RisingEdge(dut.i_clk)


async def access(dut: Dut, addr: int, timeout: int = 400):
    """Segura o acesso até o ready e então avança.

    Devolve a palavra 0, as palavras 1 a 3 e os clocks até o ready.
    """
    dut.i_addr.value = addr
    for n in range(1, timeout):
        await RisingEdge(dut.i_clk)
        await Timer(1, unit="ns")
        if int(dut.o_ready.value) == 1:
            before = (int(dut.o_rdata.value), int(dut.o_rdata_x.value))
            # O ready se mantém e o dado fica até o pipeline avançar.
            await RisingEdge(dut.i_clk)
            await Timer(1, unit="ns")
            check_equal(int(dut.o_ready.value), 1, "ready has to hold")
            check_equal(
                (int(dut.o_rdata.value), int(dut.o_rdata_x.value)),
                before,
                "data holds until advance",
            )
            dut.i_advance.value = 1
            await RisingEdge(dut.i_clk)
            await Timer(1, unit="ns")
            result = (int(dut.o_rdata.value), int(dut.o_rdata_x.value), n)
            dut.i_advance.value = 0
            dut.i_rden.value = 0
            dut.i_wren.value = 0
            dut.i_line.value = 0
            check_equal(int(dut.o_ready.value), 0, "ready drops on advance")
            return result
    raise AssertionError(f"no ready for {addr:#x}")


async def load(dut: Dut, addr: int, line: bool = False):
    """Lê uma palavra, ou uma linha."""
    dut.i_line.value = int(line)
    dut.i_rden.value = 1
    return await access(dut, addr)


@dataclass(frozen=True)
class StoreOptions:
    """Opções de store."""

    be: int = 0xF
    words_x: int | None = None
    be_x: int = 0xFFF


STORE_DEFAULT = StoreOptions()


async def store(
    dut: Dut,
    addr: int,
    value: int,
    *,
    options: StoreOptions = STORE_DEFAULT,
):
    """Escreve uma palavra, ou uma linha com words_x preenchido.

    O words_x guarda as palavras 1 a 3 da linha.
    """
    dut.i_line.value = int(options.words_x is not None)
    dut.i_wdata.value = value
    dut.i_byteena.value = options.be
    dut.i_wdata_x.value = options.words_x or 0
    dut.i_byteena_x.value = options.be_x
    dut.i_wren.value = 1
    return await access(dut, addr)


def split_x(x: int) -> list[int]:
    """Separa os 96 bits das palavras 1 a 3 em palavras."""
    return [(x >> (32 * i)) & MASK32 for i in range(3)]


@cocotb.test()
async def test_read_clocks_follow_the_timing_generics(dut: Dut):
    """Confere os clocks até o ready contra a fórmula."""
    await start(dut)
    period = generic(dut, "clk_period_ns")
    margin = generic(dut, "margin_ns")
    n_rd = max(
        1,
        math.ceil(
            (max(generic(dut, "t_aa_ns"), generic(dut, "t_rc_ns")) + margin)
            / period
        ),
    )
    base = window_base(dut)
    _, _, clocks = await load(dut, base + 0x100)
    check_equal(clocks, 1 + 2 * n_rd, "word")
    _, _, clocks = await load(dut, base + 0x110, line=True)
    check_equal(clocks, 1 + 8 * n_rd, "line")


@cocotb.test()
async def test_words_with_byte_enables(dut: Dut):
    """Verifica stores de palavra com toda máscara e os loads."""
    await start(dut)
    base = window_base(dut)
    prng = Prng(0x5352)
    for mask in range(16):
        off = 0x200 + 16 * mask
        value = prng.getrandbits(32)
        await store(dut, base + off, value, options=StoreOptions(be=mask))
        CHIP.write(off, value, mask)
        word, _, _ = await load(dut, base + off)
        check_equal(hex(word), hex(CHIP.word(off)), f"mask {mask:#x}")
    # Stores em sequência na mesma palavra acumulam os bytes.
    for byte in range(4):
        await store(
            dut, base + 0x300, 0x11223344, options=StoreOptions(be=1 << byte)
        )
        CHIP.write(0x300, 0x11223344, 1 << byte)
    word, _, _ = await load(dut, base + 0x300)
    check_equal(hex(word), "0x11223344", "bytes accumulate")


async def store_line(
    dut: Dut, addr: int, words: list[int], be0: int, be_x: int
):
    """Escreve uma linha no DUT e na referência."""
    off = addr - window_base(dut)
    await store(
        dut,
        addr,
        words[0],
        options=StoreOptions(
            be=be0,
            words_x=words[1] | (words[2] << 32) | (words[3] << 64),
            be_x=be_x,
        ),
    )
    CHIP.write(off, words[0], be0)
    for i in range(3):
        CHIP.write(off + 4 * (i + 1), words[i + 1], (be_x >> (4 * i)) & 0xF)


@cocotb.test()
async def test_lines(dut: Dut):
    """Verifica stores e loads de linha contra a referência."""
    await start(dut)
    base = window_base(dut)
    prng = Prng(0x4C494E45)
    for n in range(10):
        off = prng.randrange(SIZE) & ~15
        words = [prng.getrandbits(32) for _ in range(4)]
        be_x = prng.getrandbits(12) if n % 2 else 0xFFF
        be0 = prng.getrandbits(4) if n % 2 else 0xF
        await store_line(dut, base + off, words, be0, be_x)
        w0, x, _ = await load(dut, base + off + 4 * (n % 4), line=True)
        want = CHIP.line(off)
        check_equal(
            [hex(w0)] + [hex(w) for w in split_x(x)],
            [hex(w) for w in want],
            f"line {off:#x}",
        )


@cocotb.test()
async def test_random_accesses_match_the_reference(dut: Dut):
    """Verifica uma mistura aleatória de acessos contra a referência."""
    await start(dut)
    base = window_base(dut)
    prng = Prng(0x52414E44)
    for _ in range(80):
        off = prng.randrange(SIZE) & ~3
        kind = prng.randrange(4)
        if kind == 0:
            value, be = prng.getrandbits(32), prng.getrandbits(4)
            await store(dut, base + off, value, options=StoreOptions(be=be))
            CHIP.write(off, value, be)
        elif kind == 1:
            w0, x, _ = await load(dut, base + off, line=True)
            check_equal(
                [hex(w0)] + [hex(w) for w in split_x(x)],
                [hex(w) for w in CHIP.line(off)],
                f"line {off:#x}",
            )
        else:
            word, _, _ = await load(dut, base + off)
            check_equal(hex(word), hex(CHIP.word(off)), f"word {off:#x}")


@cocotb.test()
async def test_the_window(dut: Dut):
    """Verifica que acessos fora do chip leem zero."""
    await start(dut)
    base = window_base(dut)
    await store(dut, base + 0x40, 0xCAFEF00D)
    CHIP.write(0x40, 0xCAFEF00D, 0xF)
    word, _, _ = await load(dut, base + SIZE + 0x40)
    check_equal(word, 0, "above the chip reads zero")
    word, x, _ = await load(dut, base + SIZE, line=True)
    check_equal((word, x), (0, 0), "above the chip, line")
    await store(dut, base + SIZE + 0x40, 0xFFFFFFFF)
    if base > REGION:
        word, _, _ = await load(dut, base - 4)
        check_equal(word, 0, "below the chip reads zero")
        await store(dut, base - 4, 0xFFFFFFFF)
    word, _, _ = await load(dut, base + 0x40)
    check_equal(hex(word), "0xcafef00d", "the chip is intact")
