"""Testa o mem_range_system, o decodificador sobre dois chips e a ponte.

Cada memória responde com a sua tag no byte alto e o endereço que viu no
resto, então uma palavra diz quem respondeu e com qual endereço.

"""

import cocotb
from cocotb.triggers import ClockCycles, RisingEdge, Timer, with_timeout
from cocotb.utils import get_sim_time

from tests.python.unittests import flashface
from tests.python.unittests.checks import check_equal
from tests.python.unittests.dut import Dut

# (Primeiro byte, tag, byte subtraído do endereço pela ligação)
RANGES = ((4096, 0xA1, 0), (8192, 0xB2, 8192), (12288, 0xC3, 0))
END = 16384
ALIAS = 0x20000000


def expected(addr: int, line: int) -> list[int]:
    """Devolve as palavras que o sistema responde a um pedido."""
    if line:
        base = addr & ~15
        return [expected(base + 4 * i, 0)[0] for i in range(4)]
    offset = addr & 0x3FFFFFF
    if not RANGES[0][0] <= offset < END:
        return [0]
    _, tag, minus = [r for r in RANGES if offset >= r[0]][-1]
    return [(tag << 24) | ((addr - minus) & 0x00FFFFFC)]


async def read(dut: Dut, addr: int, line: int) -> int:
    """Pede, espera o ready, avança e confere o dado.

    O dado é conferido após o advance, o momento a partir do qual todo
    tipo de memória o mostra. Devolve os ciclos até o ready.
    """
    begin = get_sim_time("ns")
    dut.i_line.value = line
    dut.i_addr.value = addr
    dut.i_rden.value = 1
    await with_timeout(RisingEdge(dut.o_ready), 4000, "ns")
    # O pedido começa 1 ns após uma borda do clock de 10 ns.
    clocks = (int(get_sim_time("ns") - begin) + 9) // 10
    await Timer(1, unit="ns")
    dut.i_advance.value = 1
    await ClockCycles(dut.i_clk, 1)
    await Timer(1, unit="ns")
    dut.i_rden.value = 0
    dut.i_advance.value = 0
    words = [int(dut.o_rdata.value)]
    if line:
        x = int(dut.o_rdata_x.value)
        words += [(x >> (32 * i)) & 0xFFFFFFFF for i in range(3)]
    check_equal(words, expected(addr, line), hex(addr))
    return clocks


@cocotb.test()
async def test_a_program_across_the_three_memories(dut: Dut):
    """Busca linhas de antes da primeira faixa a depois."""
    await flashface.start(dut)
    for addr in range(4096 - 64, 4096 + 64, 16):
        await read(dut, ALIAS + addr, 1)
    for edge in (8192, 12288, END):
        for addr in range(edge - 64, edge + 64, 16):
            await read(dut, ALIAS + addr, 1)


@cocotb.test()
async def test_jumps_between_memories_with_words(dut: Dut):
    """Alterna as memórias palavra a palavra, com endereços do mapa."""
    await flashface.start(dut)
    for k in range(12):
        for start, _, _ in RANGES:
            await read(dut, start + 4 * k, 0)
        await read(dut, END + 4 * k, 0)


@cocotb.test()
async def test_each_memory_keeps_its_latency(dut: Dut):
    """Verifica que uma linha custa o que a sua própria memória leva."""
    await flashface.start(dut)
    slow = await read(dut, 4096, 1)
    fast = await read(dut, 8192, 1)
    bridge = await read(dut, 12288, 1)
    outside = await read(dut, END, 1)
    check_equal(outside, 1, "outside answers in one clock")
    check_equal(fast < bridge < slow, True, (slow, fast, bridge))
