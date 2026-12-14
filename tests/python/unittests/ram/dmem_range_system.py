"""Três chips de RAM na memória de dados do SoC.

As portas são a de dados e a de instruções. O sistema junta uma SRAM,
uma block RAM emulada e um par de bridges de SDRAM em faixas contíguas
de 4 KiB. Cada porta segue o contrato de dados do chip de RAM, em que o
ready é um nível até o advance e o dado de leitura só muda no advance de
uma leitura. Cada transação é conferida contra uma memória de
referência, e o dado de leitura é conferido a cada clock.
"""

from dataclasses import dataclass

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, Timer

from tests.python.unittests.checks import (
    Prng,
    check_equal,
    check_true,
)
from tests.python.unittests.clocking import settle, wait_clocks
from tests.python.unittests.dut import Dut

MASK32 = 0xFFFFFFFF
RANGE = 4096
RANGES = 3
END = RANGES * RANGE
# A cache de dados alcança a memória de dados por este alias da janela.
BASE = 0x40000000
# O lado de instruções só lê a metade alta de cada faixa enquanto o lado
# de dados escreve a metade baixa, então ambos têm um valor esperado.
HALF = RANGE // 2
# Requisições de cada porta no teste concorrente.
REQUESTS = 600
# Nenhuma espera chega a isso, só o acesso próprio e um da outra porta.
LONGEST_WAIT = 120
DATA_INPUTS = (
    "i_dmemd_addr",
    "i_dmemd_wdata",
    "i_dmemd_byteena",
    "i_dmemd_rden",
    "i_dmemd_wren",
    "i_dmemd_line",
    "i_dmemd_advance",
    "i_dmemd_wdata_x",
)
INSTRUCTION_INPUTS = (
    "i_dmemi_addr",
    "i_dmemi_rden",
    "i_dmemi_line",
    "i_dmemi_advance",
)


@dataclass
class Access:
    """Uma requisição de uma porta.

    Attributes
    ----------
    offset : int
        Offset em bytes a partir do início da memória de dados.
    line : bool
        Uma linha de quatro palavras.
    write : bool
        Uma escrita em vez de uma leitura.
    data : int
        Palavras a escrever, palavra 0 nos bits baixos.
    byteena : int
        Byte enables de uma escrita de palavra, e uma linha escreve
        todos os bytes.
    hold : int
        Clocks entre o ready e o advance. Um valor negativo mantém o
        advance alto durante a requisição inteira, como uma cache faz.
    """

    offset: int
    line: bool = False
    write: bool = False
    data: int = 0
    byteena: int = 0xF
    hold: int = 0


class Reference:
    """O conteúdo esperado da memória, uma palavra por entrada.

    Começa com toda palavra em zero.
    """

    def __init__(self) -> None:
        """Inicializa Reference."""
        self.words = [0] * (END // 4)

    def read(self, offset: int, count: int) -> list[int]:
        """Devolve as palavras de offset, e zero fora de toda faixa."""
        if offset >= END:
            return [0] * count
        first = offset // 4
        end = first + count
        return self.words[first:end]

    def write(self, access: Access) -> None:
        """Aplica uma escrita, que fora de toda faixa é descartada."""
        if access.offset >= END:
            return
        count = 4 if access.line else 1
        enable = 0xF if access.line else access.byteena
        mask = sum(0xFF << (8 * b) for b in range(4) if (enable >> b) & 1)
        for i in range(count):
            index = access.offset // 4 + i
            new = (access.data >> (32 * i)) & MASK32
            self.words[index] = (self.words[index] & ~mask) | (new & mask)


class Port:
    """Uma porta da memória de dados do SoC, que dirige requisições e as confere.

    Liga a porta com o prefixo `name` (dmemd ou dmemi).
    """

    def __init__(self, dut: Dut, name: str, reference: Reference):
        """Inicializa Port."""
        self.dut = dut
        self.name = name
        self.reference = reference
        self.word: int | None = 0
        self.upper: int | None = 0
        self.longest = 0
        self.done = 0

    def _set(self, signal: str, value: int) -> None:
        getattr(self.dut, f"i_{self.name}_{signal}").value = value

    def _out(self, signal: str) -> int:
        return int(getattr(self.dut, f"o_{self.name}_{signal}").value)

    def check_held(self, where: str) -> None:
        """Confere que o dado da última leitura continua na porta."""
        if self.word is not None:
            check_equal(self._out("rdata"), self.word, f"{self.name} {where}")
        if self.upper is not None:
            check_equal(self._out("rdata_x"), self.upper, where)

    def _drive(self, access: Access) -> None:
        self._set("addr", BASE + access.offset)
        self._set("line", int(access.line))
        self._set("advance", int(access.hold < 0))
        if self.name == "dmemi":
            self._set("rden", 1)
            return
        self._set("rden", int(not access.write))
        self._set("wren", int(access.write))
        self._set("wdata", access.data & MASK32)
        self._set("wdata_x", access.data >> 32)
        # Uma linha é escrita com todos os bytes, como a cache faz.
        self._set("byteena", 0xF if access.line else access.byteena)

    def _release(self) -> None:
        self._set("rden", 0)
        self._set("advance", 0)
        if self.name == "dmemd":
            self._set("wren", 0)

    async def _wait_ready(self) -> int:
        for clocks in range(1, 400):
            await RisingEdge(self.dut.i_clk)
            await Timer(1, unit="ns")
            self.check_held("while waiting")
            if self._out("ready") == 1:
                return clocks
        raise AssertionError(f"{self.name}: no ready")

    async def run(self, access: Access) -> int:
        """Executa uma transação e devolve os clocks até o ready."""
        self._drive(access)
        await Timer(1, unit="ns")
        check_equal(self._out("ready"), 0, "no ready at the request")
        clocks = await self._wait_ready()
        for _ in range(max(access.hold, 0)):
            await RisingEdge(self.dut.i_clk)
            await Timer(1, unit="ns")
            check_equal(self._out("ready"), 1, "ready is a level")
            self.check_held("while ready")
        self._set("advance", 1)
        await RisingEdge(self.dut.i_clk)
        self._release()
        await Timer(1, unit="ns")
        check_equal(self._out("ready"), 0, "ready drops on advance")
        self._finish(access)
        self.longest = max(self.longest, clocks)
        self.done += 1
        return clocks

    def _finish(self, access: Access) -> None:
        if access.write:
            self.reference.write(access)
            self.check_held("after a write")
            return
        count = 4 if access.line else 1
        words = self.reference.read(access.offset, count)
        self.word = words[0]
        # As palavras 1 a 3 de uma leitura de palavra não fazem parte do
        # contrato.
        self.upper = None
        if access.line:
            self.upper = sum(w << (32 * i) for i, w in enumerate(words[1:]))
        self.check_held(f"read {access.offset:#x}")


async def start(dut: Dut) -> tuple[Port, Port]:
    """Inicia o clock, reinicia e devolve as portas de dados e busca."""
    cocotb.start_soon(Clock(dut.i_clk, 20, unit="ns").start())
    dut.i_rst.value = 1
    for name in (*DATA_INPUTS, *INSTRUCTION_INPUTS):
        getattr(dut, name).value = 0
    await wait_clocks(dut, 3)
    dut.i_rst.value = 0
    await settle(dut)
    reference = Reference()
    data = Port(dut, "dmemd", reference)
    fetch = Port(dut, "dmemi", reference)
    return data, fetch


def pattern(offset: int, count: int = 4) -> int:
    """Devolve palavras distintas por offset, a palavra 0 embaixo."""
    return sum(
        ((0xA5000000 + offset + 4 * i) & MASK32) << (32 * i)
        for i in range(count)
    )


async def fill(data: Port, offsets: list[int]) -> None:
    """Escreve uma linha com seu padrão em cada offset."""
    for offset in offsets:
        await data.run(
            Access(offset, line=True, write=True, data=pattern(offset))
        )


@cocotb.test()
async def test_write_and_read_every_chip(dut: Dut):
    """Escreve cada chip e o lê de volta pelas duas portas."""
    data, fetch = await start(dut)
    for chip in range(RANGES):
        base = chip * RANGE
        await fill(data, [base, base + 64])
        await data.run(Access(base + 128, write=True, data=0x12345678 + chip))
        for offset in (base, base + 64):
            await data.run(Access(offset, line=True))
            await fetch.run(Access(offset, line=True))
        for offset in (base + 4, base + 128):
            await data.run(Access(offset, hold=2))
            await fetch.run(Access(offset, hold=-1))


@cocotb.test()
async def test_every_byte_enable(dut: Dut):
    """Verifica que cada padrão de byte enable muda só os seus bytes."""
    data, _ = await start(dut)
    for chip in range(RANGES):
        offset = chip * RANGE + 32
        for byteena in range(16):
            await data.run(Access(offset, write=True, data=0xFFFFFFFF))
            await data.run(
                Access(offset, write=True, data=0x11223344, byteena=byteena)
            )
            await data.run(Access(offset))


@cocotb.test()
async def test_boundaries(dut: Dut):
    """Verifica que as duas linhas de cada fronteira são distintas."""
    data, fetch = await start(dut)
    edges = [RANGE * i for i in range(1, RANGES)]
    offsets = [0, END - 16]
    for edge in edges:
        offsets += [edge - 16, edge]
    await fill(data, offsets)
    for offset in offsets:
        await data.run(Access(offset, line=True))
        await fetch.run(Access(offset, line=True, hold=-1))
    for edge in edges:
        await data.run(Access(edge - 4, write=True, data=0x0BADF00D))
        await data.run(Access(edge, write=True, data=0xCAFED00D))
        await data.run(Access(edge - 4))
        await data.run(Access(edge))
        await fetch.run(Access(edge - 4))


@cocotb.test()
async def test_outside_every_range(dut: Dut):
    """Verifica leitura zero e escrita descartada fora das faixas."""
    data, fetch = await start(dut)
    await fill(data, [0, END - 16])
    for offset in (END, END + RANGE, 0x03FFFFF0):
        await data.run(Access(0, line=True))
        clocks = await data.run(Access(offset, write=True, data=0xDEADBEEF))
        check_equal(clocks, 1, "a dropped write takes one clock")
        check_equal(await data.run(Access(offset, line=True)), 1)
        check_equal(await fetch.run(Access(offset, line=True)), 1)
    for offset in (0, END - 16):
        await data.run(Access(offset, line=True))


@cocotb.test()
async def test_each_chip_keeps_its_latency(dut: Dut):
    """Verifica que os três chips respondem em clocks diferentes."""
    data, _ = await start(dut)
    await fill(data, [chip * RANGE for chip in range(RANGES)])
    clocks = [
        await data.run(Access(chip * RANGE, line=True))
        for chip in range(RANGES)
    ]
    check_equal(len(set(clocks)), RANGES, f"latencies {clocks}")


@cocotb.test()
async def test_each_port_keeps_its_data(dut: Dut):
    """Verifica que leituras de uma porta não mudam o da outra."""
    data, fetch = await start(dut)
    for chip in range(RANGES):
        base = chip * RANGE
        await fill(data, [base, base + HALF, base + HALF + 16])
        await data.run(Access(base, line=True))
        for offset in (base + HALF, base + HALF + 16):
            await fetch.run(Access(offset, line=True))
            data.check_held("after a fetch of the same chip")
        await data.run(Access(base + HALF + 8))
        fetch.check_held("after a load of the same chip")


@cocotb.test()
async def test_a_fetch_sees_the_store(dut: Dut):
    """Verifica que uma busca após um store lê a palavra nova."""
    data, fetch = await start(dut)
    for chip in range(RANGES):
        offset = chip * RANGE + 256
        for value in (0x01010101, 0x80000001):
            await data.run(Access(offset, write=True, data=value))
            await fetch.run(Access(offset))


async def data_traffic(data: Port, rng: Prng, count: int) -> None:
    """Faz loads e stores aleatórios na metade baixa de cada faixa."""
    for _ in range(count):
        chip = rng.randrange(RANGES + 1)
        line = rng.randrange(3) == 0
        step = 16 if line else 4
        offset = chip * RANGE + step * rng.randrange(64 // step)
        words = sum(rng.getrandbits(32) << (32 * i) for i in range(4))
        await data.run(
            Access(
                offset,
                line=line,
                write=rng.randrange(2) == 0,
                data=words,
                byteena=rng.randrange(16),
                hold=rng.randrange(4) - 1,
            )
        )
        for _ in range(rng.randrange(3)):
            await RisingEdge(data.dut.i_clk)
        await Timer(1, unit="ns")
        data.check_held("idle")


async def fetch_traffic(fetch: Port, rng: Prng, count: int) -> None:
    """Faz buscas aleatórias na metade alta de cada faixa."""
    for _ in range(count):
        chip = rng.randrange(RANGES)
        line = rng.randrange(2) == 0
        step = 16 if line else 4
        offset = chip * RANGE + HALF + step * rng.randrange(64 // step)
        await fetch.run(Access(offset, line=line, hold=rng.randrange(4) - 1))
        for _ in range(rng.randrange(2)):
            await RisingEdge(fetch.dut.i_clk)
        await Timer(1, unit="ns")
        fetch.check_held("idle")


@cocotb.test()
async def test_data_and_instruction_together(dut: Dut):
    """Verifica as duas portas juntas, no mesmo chip e em outros."""
    data, fetch = await start(dut)
    for chip in range(RANGES):
        base = chip * RANGE
        await fill(data, [base + 16 * i for i in range(4)])
        await fill(data, [base + HALF + 16 * i for i in range(4)])
    tasks = [
        cocotb.start_soon(data_traffic(data, Prng(0x1234), REQUESTS)),
        cocotb.start_soon(fetch_traffic(fetch, Prng(0x9876), REQUESTS)),
    ]
    for task in tasks:
        await task
    check_true(fetch.done >= REQUESTS, "the fetches finished")
    check_true(data.longest < LONGEST_WAIT, f"data {data.longest}")
    check_true(fetch.longest < LONGEST_WAIT, f"fetch {fetch.longest}")
