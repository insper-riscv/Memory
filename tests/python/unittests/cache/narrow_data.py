"""Testa a dcache com o endereço físico estreito.

Escreve em linhas que disputam o mesmo índice e confere que a escrita de
volta e o preenchimento usam o endereço inteiro, com 14 e com 28 bits.

"""

from dataclasses import dataclass, field

import cocotb
from cocotb.triggers import RisingEdge

from tests.python.unittests.cache.line_memory import word
from tests.python.unittests.cache.memory_port import (
    access,
    pulse_ready,
    reset_core,
    serve,
)
from tests.python.unittests.cache.narrow_map import NarrowMap, narrow_map
from tests.python.unittests.checks import check_equal
from tests.python.unittests.clocking import pulse_inval_region
from tests.python.unittests.dut import Dut

CACHE_BYTES = 4096  # Distância entre linhas de mesmo índice


@dataclass(eq=False)
class Memory:
    """Memória de linhas atrás da dcache, com os endereços pedidos."""

    dut: Dut
    words: dict[int, int] = field(default_factory=dict[int, int])
    reads: list[int] = field(default_factory=list[int])
    writes: list[int] = field(default_factory=list[int])

    def read(self, addr: int) -> int:
        """Devolva a palavra em um endereço."""
        return self.words.get(addr, word(addr))

    async def answer_read(self) -> None:
        """Responde a um pedido de linha."""
        dut = self.dut
        addr = int(dut.o_d_addr.value)
        self.reads.append(addr)
        line = [self.read(addr + 4 * i) for i in range(4)]
        dut.i_d_rdata.value = line[0]
        dut.i_d_rdata_x.value = line[1] | (line[2] << 32) | (line[3] << 64)
        await pulse_ready(dut)

    async def answer_write(self) -> None:
        """Guarda uma linha escrita de volta."""
        dut = self.dut
        addr = int(dut.o_d_addr.value)
        self.writes.append(addr)
        rest = int(dut.o_d_wdata_x.value)
        self.words[addr] = int(dut.o_d_wdata.value)
        for i in range(3):
            self.words[addr + 4 * (i + 1)] = (rest >> (32 * i)) & 0xFFFFFFFF
        await pulse_ready(dut)


async def start(dut: Dut) -> tuple[Memory, NarrowMap]:
    """Reinicia o DUT e liga a memória."""
    area = narrow_map(dut)
    await reset_core(dut, area.data)
    memory = Memory(dut)
    cocotb.start_soon(serve(dut, memory.answer_read, memory.answer_write))
    return memory, area


@cocotb.test()
async def test_write_back_keeps_every_address_bit(dut: Dut) -> None:
    """Verifica a escrita de volta e o preenchimento."""
    memory, area = await start(dut)
    first = area.data + 0x230
    second = first + CACHE_BYTES
    await access(dut, first, wr=0x1234)
    value, _ = await access(dut, second)
    check_equal(value, word(second))
    check_equal(memory.writes, [first])
    check_equal(memory.reads, [first, second])
    value, _ = await access(dut, first)
    check_equal(value, 0x1234)


@cocotb.test()
async def test_region_invalidation_uses_every_bit(dut: Dut) -> None:
    """Verifica que a invalidação por região alcança a linha."""
    memory, area = await start(dut)
    addr = area.data + 0x120
    await access(dut, addr)
    memory.words[addr] = 0xCAFE
    await pulse_inval_region(dut, addr, addr + 3)
    for _ in range(4):
        await RisingEdge(dut.i_clk)
    value, _ = await access(dut, addr)
    check_equal(value, 0xCAFE)
