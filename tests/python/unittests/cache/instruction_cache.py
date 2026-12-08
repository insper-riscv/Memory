"""Testa a icache.

Cobre a cache de instruções sozinha, contra um modelo de memória com
latência variável.

"""

from dataclasses import dataclass, field

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, Timer

from tests.python.unittests.checks import check_equal, check_true
from tests.python.unittests.dut import Dut

BASE = 0x40000000
LAT = 5
SETTLE = 6  # Ciclos após o pulso até as linhas sumirem
SWEEP = 270  # Ciclos da varredura que zera a validade de 256 linhas


def word(addr: int, version: int = 0) -> int:
    """Devolve o conteúdo do modelo de memória em um endereço."""
    return ((addr * 2654435761) ^ (0xA5A50000 + version)) & 0xFFFFFFFF


@dataclass(eq=False)
class Memory:
    """Responde a cada pedido de linha após uma latência e os conta.

    O modelo se liga ao DUT.
    """

    dut: Dut
    latency: int = LAT
    version: int = field(init=False, default=0)
    requests: list[int] = field(init=False, default_factory=list[int])

    async def run(self):
        """Dirige o lado escravo da porta, ciclo a ciclo."""
        dut = self.dut
        dut.i_d_ready.value = 0
        while True:
            await RisingEdge(dut.i_clk)
            if int(dut.o_d_rden.value) == 1 and int(dut.o_d_line.value) == 1:
                addr = int(dut.o_d_addr.value)
                self.requests.append(addr)
                for _ in range(self.latency):
                    await RisingEdge(dut.i_clk)
                words = [word(addr + 4 * i, self.version) for i in range(4)]
                dut.i_d_rdata.value = words[0]
                dut.i_d_rdata_x.value = (
                    words[1] | (words[2] << 32) | (words[3] << 64)
                )
                dut.i_d_ready.value = 1
                await RisingEdge(dut.i_clk)
                dut.i_d_ready.value = 0


async def start(dut: Dut):
    """Inicia o clock e reinicia o DUT."""
    cocotb.start_soon(Clock(dut.i_clk, 10, unit="ns").start())
    # O mesmo clock nas duas entradas: o comportamento é o de um clock
    # só.
    cocotb.start_soon(Clock(dut.i_clk_cpu, 10, unit="ns").start())
    dut.i_rst.value = 1
    dut.i_addr.value = BASE
    dut.i_sel.value = 1
    dut.i_invalidate.value = 0
    dut.i_d_ready.value = 0
    dut.i_d_rdata.value = 0
    for _ in range(3):
        await RisingEdge(dut.i_clk)
    dut.i_rst.value = 0
    mem = Memory(dut)
    cocotb.start_soon(mem.run())
    dut.i_sel.value = 0
    for _ in range(
        SWEEP
    ):  # A varredura do reset zera a validade de toda linha
        await RisingEdge(dut.i_clk)
    dut.i_sel.value = 1
    return mem


async def fetch(dut: Dut, addr: int, timeout: int = 600):
    """Segura o addr até o ready, como faz o núcleo.

    Devolve (dado, ciclos esperados).

    """
    dut.i_addr.value = addr
    dut.i_sel.value = 1
    for n in range(timeout):
        await RisingEdge(dut.i_clk)
        await Timer(1, unit="ns")
        if int(dut.o_ready.value) == 1:
            return int(dut.o_data.value), n
    raise AssertionError(f"no ready for {addr:#x} after {timeout} clocks")


@cocotb.test()
async def test_miss_then_hits_in_the_line(dut: Dut):
    """Verifica que um erro é seguido de acertos na linha."""
    mem = await start(dut)
    base = BASE + 0x1230
    data, waited = await fetch(dut, base)
    check_equal(data, word(base))
    check_true(waited > LAT, "the first fetch has to wait for the line")
    check_equal(mem.requests, [base])
    for i in range(1, 4):
        data, waited = await fetch(dut, base + 4 * i)
        check_equal(data, word(base + 4 * i))
        check_true(
            waited <= 1, f"word {i} of a line in the cache waited {waited}"
        )
    check_equal(mem.requests, [base], "no second request for the same line")


@cocotb.test()
async def test_sequential_code_across_lines(dut: Dut):
    """Verifica o código sequencial através das linhas."""
    mem = await start(dut)
    for i in range(64):
        a = BASE + 4 * i
        data, _ = await fetch(dut, a)
        check_equal(data, word(a), f"{a:#x}")
    check_equal(len(mem.requests), 16)
    check_equal(mem.requests, [BASE + 16 * k for k in range(16)])


@cocotb.test()
async def test_conflict_evicts_the_line(dut: Dut):
    """Verifica que um conflito remove a linha."""
    mem = await start(dut)
    a, b = BASE + 0x040, BASE + 0x040 + 0x1000  # Mesmo índice, tag diferente
    for addr in (a, b, a):
        data, _ = await fetch(dut, addr)
        check_equal(data, word(addr))
    check_equal(mem.requests, [a & ~0xF, b & ~0xF, a & ~0xF])


@cocotb.test()
async def test_not_selected_never_hits_or_fills(dut: Dut):
    """Verifica que um endereço não selecionado não acerta nem enche."""
    mem = await start(dut)
    dut.i_addr.value = 0x00000100
    dut.i_sel.value = 0
    for _ in range(40):
        await RisingEdge(dut.i_clk)
        await Timer(1, unit="ns")
        check_equal(int(dut.o_ready.value), 0)
    check_equal(mem.requests, [])


@cocotb.test()
async def test_invalidate_drops_every_line(dut: Dut):
    """Verifica que o invalidate descarta toda linha."""
    mem = await start(dut)
    addrs = [BASE + 0x100, BASE + 0x2F0, BASE + 0x1008]
    for a in addrs:
        await fetch(dut, a)
    mem.version = 1  # O programa gravou código novo atrás da cache
    for a in addrs:  # As linhas ainda guardam as palavras antigas
        data, _ = await fetch(dut, a)
        check_equal(data, word(a, 0))
    dut.i_invalidate.value = 1
    await RisingEdge(dut.i_clk)
    dut.i_invalidate.value = 0
    del mem.requests[:]
    for a in addrs:
        data, _ = await fetch(dut, a)
        check_equal(data, word(a, 1), f"{a:#x} after the invalidate")
    check_equal(len(mem.requests), 3)


@cocotb.test()
async def test_invalidate_during_a_fill_drops_that_line(dut: Dut):
    """Verifica que um invalidate durante um fill descarta a linha."""
    mem = await start(dut)
    a = BASE + 0x300
    dut.i_addr.value = a
    dut.i_sel.value = 1
    for _ in range(6):  # O preenchimento está em andamento
        await RisingEdge(dut.i_clk)
    check_equal(len(mem.requests), 1)
    mem.version = 1
    dut.i_invalidate.value = 1
    await RisingEdge(dut.i_clk)
    dut.i_invalidate.value = 0
    data, _ = await fetch(
        dut, a
    )  # A linha anterior ao invalidate não pode ficar
    check_equal(data, word(a, 1))
    check_equal(len(mem.requests), 2)


@cocotb.test()
async def test_address_change_during_a_fill(dut: Dut):
    """Verifica a troca de endereço durante um preenchimento."""
    await start(dut)
    a, b = BASE + 0x500, BASE + 0x900
    dut.i_addr.value = a
    for _ in range(4):
        await RisingEdge(dut.i_clk)
    data, _ = await fetch(
        dut, b
    )  # Um desvio moveu o PC enquanto a linha de a chegava
    check_equal(data, word(b))
    data, waited = await fetch(dut, a)  # E a linha de a acabou na cache
    check_equal(data, word(a))
    check_true(waited <= 1)


FLASH = 0x20000000


@cocotb.test()
async def test_regions_do_not_alias(dut: Dut):
    """Verifica que as regiões não se sobrepõem."""
    mem = await start(dut)
    # Mesmo índice e mesmos bits 25:12, região diferente.
    s, f = BASE + 0x1230, FLASH + 0x1230
    for addr in (s, f):
        data, waited = await fetch(dut, addr)
        check_equal(data, word(addr))
        check_true(waited > LAT, f"{addr:#x} must be a miss of its own")
    check_equal(mem.requests, [s & ~0xF, f & ~0xF])
    # A linha da FLASH substituiu a da SDRAM, então a linha da SDRAM
    # erra de novo.
    data, waited = await fetch(dut, s)
    check_true(data == word(s) and waited > LAT)
    check_equal(mem.requests[-1], s & ~0xF)


@cocotb.test()
async def test_fill_addresses_carry_the_region_base(dut: Dut):
    """Verifica que os endereços do fill levam a base da região."""
    mem = await start(dut)
    for addr in (FLASH + 0x40, BASE + 0x40, FLASH + 0x7FFF0, BASE + 0x3FFFFF0):
        await fetch(dut, addr)
    check_equal([a >> 28 for a in mem.requests], [0x2, 0x4, 0x2, 0x4])
    check_equal(
        mem.requests,
        [
            (FLASH + 0x40) & ~0xF,
            (BASE + 0x40) & ~0xF,
            (FLASH + 0x7FFF0) & ~0xF,
            (BASE + 0x3FFFFF0) & ~0xF,
        ],
    )


@cocotb.test()
async def test_flash_line_hits_in_the_line(dut: Dut):
    """Verifica que uma linha da flash acerta dentro da linha."""
    mem = await start(dut)
    base = FLASH + 0x2230
    await fetch(dut, base)
    for i in range(1, 4):
        data, waited = await fetch(dut, base + 4 * i)
        check_true(data == word(base + 4 * i) and waited <= 1)
    check_equal(mem.requests, [base])


@cocotb.test()
async def test_invalidate_drops_the_lines_of_both_regions(dut: Dut):
    """Verifica que o invalidate descarta as linhas das duas regiões."""
    mem = await start(dut)
    addrs = [FLASH + 0x100, BASE + 0x2F0]
    for a in addrs:
        await fetch(dut, a)
    mem.version = 1
    dut.i_invalidate.value = 1
    await RisingEdge(dut.i_clk)
    dut.i_invalidate.value = 0
    del mem.requests[:]
    for a in addrs:
        data, _ = await fetch(dut, a)
        check_equal(data, word(a, 1))
    check_equal(len(mem.requests), 2)


async def count_misses(dut: Dut, cycles: int):
    """Conta os ciclos com o_miss alto em `cycles` ciclos."""
    seen = 0
    for _ in range(cycles):
        await RisingEdge(dut.i_clk)
        await Timer(1, unit="ns")
        seen += int(dut.o_miss.value)
    return seen


@cocotb.test()
async def test_one_miss_pulse_per_filled_line(dut: Dut):
    """Verifica que há um pulso de erro por linha preenchida."""
    await start(dut)
    monitor = cocotb.start_soon(count_misses(dut, 1200))
    for base in (BASE + 0x100, BASE + 0x200, BASE + 0x100, FLASH + 0x100):
        await fetch(dut, base)
        await fetch(dut, base + 4)  # Mesma linha, um acerto
    check_equal(
        await monitor, 3, "three lines filled, the repeated one is a hit"
    )


async def pulse_region(dut: Dut, mem: Memory, first: int, last: int):
    """Levanta a invalidação da região por um ciclo e espera assentar.

    Os pedidos da memória são contados a partir do pulso. O núcleo
    ainda segura o último endereço, então uma linha da região pode ser
    buscada de novo enquanto as linhas assentam.
    """
    del mem.requests[:]
    dut.i_inval_first.value = first
    dut.i_inval_last.value = last
    dut.i_inval_region.value = 1
    await RisingEdge(dut.i_clk)
    dut.i_inval_region.value = 0
    for _ in range(SETTLE + SWEEP):
        await RisingEdge(dut.i_clk)


async def refetch(dut: Dut, mem: Memory, addrs: list[int]):
    """Busca cada endereço e devolve as palavras e os pedidos."""
    words = [(await fetch(dut, a))[0] for a in addrs]
    return words, sorted(mem.requests)


@cocotb.test()
async def test_region_drops_only_the_lines_of_the_region(dut: Dut):
    """Verifica que a região descarta sua linha e mantém as outras."""
    mem = await start(dut)
    inside, outside = BASE + 0x1230, BASE + 0x2450
    for a in (inside, outside):
        await fetch(dut, a)
    mem.version = 1
    await pulse_region(dut, mem, inside, inside + 3)
    words, requests = await refetch(dut, mem, [outside, inside])
    check_equal(words, [word(outside, 0), word(inside, 1)])
    check_equal(requests, [inside & ~0xF])


@cocotb.test()
async def test_region_drops_every_line_it_covers(dut: Dut):
    """Verifica uma região de quatro linhas e as suas vizinhas."""
    mem = await start(dut)
    lines = [BASE + 0x100 + 16 * k for k in range(4)]
    near = [BASE + 0xF0, BASE + 0x140]
    for a in lines + near:
        await fetch(dut, a)
    mem.version = 1
    await pulse_region(dut, mem, BASE + 0x100, BASE + 0x13F)
    words, requests = await refetch(dut, mem, near + lines)
    check_equal(
        words, [word(a, 0) for a in near] + [word(a, 1) for a in lines]
    )
    check_equal(requests, sorted(lines))


@cocotb.test()
async def test_region_wraps_around_the_index(dut: Dut):
    """Verifica uma região que cruza a última linha do índice."""
    mem = await start(dut)
    last_idx, first_idx = BASE + 0xFF0, BASE + 0x1000
    others = [BASE + 0xFE0, BASE + 0x1010]
    for a in [last_idx, first_idx, *others]:
        await fetch(dut, a)
    mem.version = 1
    await pulse_region(dut, mem, last_idx, first_idx + 15)
    words, requests = await refetch(dut, mem, [*others, last_idx, first_idx])
    check_equal(words[:2], [word(a, 0) for a in others])
    check_equal(words[2:], [word(last_idx, 1), word(first_idx, 1)])
    check_equal(requests, sorted([last_idx, first_idx]))


@cocotb.test()
async def test_a_region_as_big_as_the_cache_drops_everything(dut: Dut):
    """Verifica que 4 KB de região não deixam nenhuma linha."""
    mem = await start(dut)
    addrs = [BASE + 0x100, BASE + 0x6F0, BASE + 0xA08]
    for a in addrs:
        await fetch(dut, a)
    mem.version = 1
    await pulse_region(dut, mem, BASE + 0x40000, BASE + 0x40FFF)
    words, requests = await refetch(dut, mem, addrs)
    check_equal(words, [word(a, 1) for a in addrs])
    check_equal(requests, sorted(a & ~0xF for a in addrs))


@cocotb.test()
async def test_a_backwards_region_does_nothing(dut: Dut):
    """Verifica que um último abaixo do primeiro é ignorado."""
    mem = await start(dut)
    a = BASE + 0x700
    await fetch(dut, a)
    mem.version = 1
    await pulse_region(dut, mem, a + 0x100, a)
    words, requests = await refetch(dut, mem, [a])
    check_equal(words, [word(a, 0)])
    check_equal(requests, [])


@cocotb.test()
async def test_region_during_a_fill_drops_that_line(dut: Dut):
    """Verifica que um preenchimento em curso na região é descartado."""
    mem = await start(dut)
    a = BASE + 0x300
    dut.i_addr.value = a
    dut.i_sel.value = 1
    for _ in range(6):
        await RisingEdge(dut.i_clk)
    check_equal(len(mem.requests), 1)
    mem.version = 1
    await pulse_region(dut, mem, a, a + 15)
    data, _ = await fetch(dut, a)
    check_equal(data, word(a, 1))
    check_equal(len(mem.requests), 1)


@cocotb.test()
async def test_region_during_a_fill_elsewhere_keeps_it(dut: Dut):
    """Verifica que um fill fora da região ainda vira válido."""
    mem = await start(dut)
    a = BASE + 0x300
    dut.i_addr.value = a
    dut.i_sel.value = 1
    for _ in range(6):
        await RisingEdge(dut.i_clk)
    await pulse_region(dut, mem, BASE + 0x900, BASE + 0x90F)
    data, _ = await fetch(dut, a)
    check_equal(data, word(a, 0))
    check_equal(len(mem.requests), 0)
