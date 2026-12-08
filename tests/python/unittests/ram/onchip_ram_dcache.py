"""A cache de dados na frente do onchip_ram_port.

O mesmo tráfego roda na frente do adaptador e na frente do ram_chip
(generic USE_CHIP), e toda leitura é comparada com uma cópia da memória
em Python, de modo que as duas memórias são intercambiáveis atrás da
cache. A janela tem 4 KB e a cache 4 kbit (512 bytes), então palavras
separadas por 512 bytes conflitam na cache.
"""

from dataclasses import dataclass

import cocotb

from tests.python.unittests.checks import (
    Prng,
    check_equal,
    check_true,
)
from tests.python.unittests.dut import Dut
from tests.python.unittests.ram.onchip_ram_port import (
    advance,
    clock_edges,
    debug_word,
    drive,
    start,
)
from tests.python.unittests.ram.ram_chip import BASE
from tests.python.unittests.ram.sdram_helpers import merge

CAPACITY = 512  # Bytes que a cache de 4 kbit guarda.
WORDS = 1024  # Palavras da janela de 4 KB.
HALF = 0.5  # Probabilidade das escolhas aleatórias.
TIMEOUT = 100  # Clocks que o ready pode levar.
FLUSH_LIMIT = 2000  # Clocks que um flush pode levar.


@dataclass(frozen=True)
class AccessOptions:
    """Opções de access."""

    be: int = 0xF
    hold: int = 0


ACCESS_DEFAULT = AccessOptions()


async def access(
    dut: Dut,
    we: bool,
    w: int,
    data: int = 0,
    *,
    options: AccessOptions = ACCESS_DEFAULT,
):
    """Faz um acesso do core à palavra w e devolve (dado, clocks)."""
    drive(
        dut,
        i_addr=BASE + 4 * w,
        i_wdata=data,
        i_byteena=options.be,
        i_wren=int(we),
        i_rden=int(not we),
    )
    clocks = 0
    while True:
        await clock_edges(dut)
        clocks += 1
        if int(dut.o_ready.value):
            break
        check_true(clocks < TIMEOUT, "ready never came")
    for _ in range(options.hold):
        check_equal(int(dut.o_ready.value), 1, "ready dropped")
        await clock_edges(dut)
    await advance(dut)
    drive(dut, i_wren=0)
    return int(dut.o_rdata.value), clocks


async def flush(dut: Dut):
    """Escreve de volta toda linha suja."""
    drive(dut, i_flush=1)
    await clock_edges(dut)
    drive(dut, i_flush=0)
    for _ in range(FLUSH_LIMIT):
        if int(dut.o_flush_done.value):
            return
        await clock_edges(dut)
    raise AssertionError("flush never finished")


class Mirror:
    """O conteúdo esperado da memória, zero no início.

    Liga a cópia ao DUT.
    """

    def __init__(self, dut: Dut):
        """Inicializa Mirror."""
        self.dut = dut
        self.mem: dict[int, int] = {}

    async def write(self, w: int, data: int, be: int = 0xF):
        """Escreve uma palavra através da cache."""
        self.mem[w] = merge(self.mem.get(w, 0), data, be)
        await access(self.dut, True, w, data, options=AccessOptions(be=be))

    async def read(self, w: int, hold: int = 0):
        """Lê uma palavra através da cache e a compara."""
        got, _ = await access(
            self.dut, False, w, options=AccessOptions(hold=hold)
        )
        want = self.mem.get(w, 0)
        check_equal(got, want, f"word {w:#x}: {got:#010x} != {want:#010x}")

    async def check_memory(self):
        """Confere a memória atrás da cache com a cópia."""
        for w, v in self.mem.items():
            got = await debug_word(self.dut, w)
            check_equal(got, v, f"word {w:#x} in the memory")


@cocotb.test()
async def test_write_then_read(dut: Dut):
    """Verifica uma palavra pela cache e, após o flush, na memória."""
    await start(dut)
    m = Mirror(dut)
    await m.write(0x123, 0xCAFEBABE)
    await m.read(0x123)
    await flush(dut)
    check_equal(await debug_word(dut, 0x123), 0xCAFEBABE)


@cocotb.test()
async def test_byte_enables(dut: Dut):
    """Verifica que cada máscara escreve só os bytes habilitados."""
    await start(dut)
    m = Mirror(dut)
    for be in range(16):
        w = 0x20 + be
        await m.write(w, 0x11223344)
        await m.write(w, 0xA5B6C7D8, be)
        await m.read(w)
    await flush(dut)
    await m.check_memory()


@cocotb.test()
async def test_eviction_writes_back(dut: Dut):
    """Verifica que palavras da mesma linha guardam o seu valor."""
    await start(dut)
    m = Mirror(dut)
    stride = CAPACITY // 4
    ws = [0x10 + k * stride for k in range(WORDS // stride)]
    for i, w in enumerate(ws):
        await m.write(w, 0x1000 + i)
    for w in ws:
        await m.read(w, hold=3)
    await flush(dut)
    await m.check_memory()


@cocotb.test()
async def test_random_traffic(dut: Dut):
    """Verifica acessos aleatórios sobre linhas conflitantes."""
    await start(dut)
    m = Mirror(dut)
    rng = Prng(11)
    stride = CAPACITY // 4
    words = [b + k * stride for b in (0, 1, 2, 3, 4, 31) for k in range(8)]
    for _ in range(300):
        w = rng.choice(words)
        if rng.random() < HALF:
            await m.write(
                w,
                rng.getrandbits(32),
                rng.choice([0xF, 0xF, 0x3, 0xC, 0x1, 0x8, 0x5]),
            )
        else:
            await m.read(w, hold=rng.choice([0, 0, 0, 2]))
    await flush(dut)
    await m.check_memory()
    for w in words:
        await m.read(w)
