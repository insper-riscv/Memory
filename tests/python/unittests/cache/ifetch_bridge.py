"""Testa o ifetch_bridge.

Cobre a ponte de busca de instruções sem cache, sozinha, contra um
modelo de memória com latência variável. A ponte pede a linha de 16
bytes que contém o endereço de busca, então o código sequencial paga a
latência uma vez por linha.

"""

from dataclasses import dataclass, field

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, Timer

from tests.python.unittests.checks import check_equal, check_true
from tests.python.unittests.dut import Dut

BASE = 0x40000000
FLASH = 0x20000000
LAT = 5
LINE_BYTES = 16


def word(addr: int, version: int = 0) -> int:
    """Devolve o conteúdo do modelo de memória em um endereço."""
    return ((addr * 2654435761) ^ (0xA5A50000 + version)) & 0xFFFFFFFF


@dataclass(eq=False)
class Memory:
    """Responde a cada pedido após uma latência e os registra.

    O modelo se liga ao DUT.
    """

    dut: Dut
    latency: int = LAT
    version: int = field(init=False, default=0)
    requests: list[int] = field(init=False, default_factory=list[int])
    lines: list[int] = field(init=False, default_factory=list[int])
    misses: int = field(init=False, default=0)

    async def run(self):
        """Dirige o lado escravo da porta, ciclo a ciclo."""
        dut = self.dut
        dut.i_d_ready.value = 0
        while True:
            await RisingEdge(dut.i_clk)
            self.misses += int(dut.o_miss.value)
            if int(dut.o_d_rden.value) == 1:
                addr = int(dut.o_d_addr.value)
                line = int(dut.o_d_line.value)
                self.requests.append(addr)
                self.lines.append(line)
                for _ in range(self.latency):
                    await RisingEdge(dut.i_clk)
                    # O pedido é mantido até ser respondido.
                    check_equal(int(dut.o_d_rden.value), 1)
                    check_equal(int(dut.o_d_addr.value), addr)
                words = [word(addr + 4 * i, self.version) for i in range(4)]
                dut.i_d_rdata.value = words[0]
                dut.i_d_rdata_x.value = (
                    words[1] | (words[2] << 32) | (words[3] << 64)
                )
                dut.i_d_ready.value = 1
                await RisingEdge(dut.i_clk)
                check_equal(int(dut.o_d_advance.value), 1)
                dut.i_d_ready.value = 0


async def start(dut: Dut):
    """Inicia o clock e reinicia o DUT."""
    cocotb.start_soon(Clock(dut.i_clk, 10, unit="ns").start())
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
    return mem


async def fetch(dut: Dut, addr: int, timeout: int = 200):
    """Segura o addr até o ready, como faz o núcleo.

    Devolve (dado, ciclos esperados).

    """
    dut.i_addr.value = addr
    dut.i_sel.value = 1
    for n in range(timeout):
        await Timer(1, unit="ns")
        if int(dut.o_ready.value) == 1:
            return int(dut.o_data.value), n
        await RisingEdge(dut.i_clk)
    raise AssertionError(f"no ready for {addr:#x} after {timeout} clocks")


async def pulse_invalidate(dut: Dut):
    """Levanta o i_invalidate por um ciclo, como faz um fence.i."""
    dut.i_invalidate.value = 1
    await RisingEdge(dut.i_clk)
    dut.i_invalidate.value = 0


@cocotb.test()
async def test_miss_then_hits_in_the_line(dut: Dut):
    """Verifica que um erro espera e o resto da linha não."""
    mem = await start(dut)
    base = BASE + 0x1230
    data, waited = await fetch(dut, base)
    check_equal(data, word(base))
    check_true(waited > LAT, "the first fetch has to wait for the memory")
    check_equal(mem.requests, [base])
    check_equal(mem.lines, [1])
    for i in range(1, 4):
        data, waited = await fetch(dut, base + 4 * i)
        check_equal(data, word(base + 4 * i))
        check_equal(waited, 0, f"word {i} of the held line waited")
    check_equal(mem.requests, [base], "no second request for the line")


@cocotb.test()
async def test_sequential_code_across_lines(dut: Dut):
    """Verifica que o código sequencial pede 1 linha por 4 palavras."""
    mem = await start(dut)
    for i in range(64):
        a = BASE + 4 * i
        data, _ = await fetch(dut, a)
        check_equal(data, word(a), f"{a:#x}")
    check_equal(mem.requests, [BASE + 16 * k for k in range(16)])


@cocotb.test()
async def test_ready_drops_when_the_address_leaves_the_line(dut: Dut):
    """Verifica que o ready cai com o endereço, não um ciclo depois."""
    await start(dut)
    base = BASE + 0x200
    await fetch(dut, base)
    dut.i_addr.value = base + 16
    await Timer(1, unit="ns")
    check_equal(int(dut.o_ready.value), 0)


@cocotb.test()
async def test_a_held_address_makes_no_new_request(dut: Dut):
    """Verifica que uma parada do núcleo não rebusca."""
    mem = await start(dut)
    a = BASE + 0x340
    await fetch(dut, a)
    for _ in range(50):
        await RisingEdge(dut.i_clk)
        await Timer(1, unit="ns")
        check_equal(int(dut.o_ready.value), 1)
        check_equal(int(dut.o_data.value), word(a))
    check_equal(len(mem.requests), 1)


@cocotb.test()
async def test_branches_refetch_the_target(dut: Dut):
    """Verifica que um desvio para fora da linha pede a de destino."""
    mem = await start(dut)
    a, b = BASE + 0x400, BASE + 0x900
    for addr in (a, a + 4, b, b + 8, a + 4, b):
        data, _ = await fetch(dut, addr)
        check_equal(data, word(addr), f"{addr:#x}")
    check_equal(mem.requests, [a, b, a, b])


@cocotb.test()
async def test_the_flash_region_keeps_its_base(dut: Dut):
    """Verifica que o pedido leva a base da região."""
    mem = await start(dut)
    a = FLASH + 0x1230
    data, _ = await fetch(dut, a)
    check_equal(data, word(a))
    check_equal(mem.requests, [a])


@cocotb.test()
async def test_not_selected_never_ready_or_requests(dut: Dut):
    """Verifica que um endereço não selecionado não responde."""
    mem = await start(dut)
    dut.i_addr.value = 0x00000100
    dut.i_sel.value = 0
    asked = 0
    for _ in range(40):
        await RisingEdge(dut.i_clk)
        await Timer(1, unit="ns")
        asked |= int(dut.o_d_rden.value) | int(dut.o_ready.value)
    check_equal(asked, 0)
    check_equal(mem.requests, [])


@cocotb.test()
async def test_invalidate_drops_the_held_line(dut: Dut):
    """Verifica que o fence.i faz a busca ler a memória de novo."""
    mem = await start(dut)
    a = BASE + 0x100
    await fetch(dut, a)
    mem.version = 1  # O programa gravou código novo atrás da ponte
    data, _ = await fetch(dut, a)
    check_equal(data, word(a, 0))
    await pulse_invalidate(dut)
    data, _ = await fetch(dut, a)
    check_equal(data, word(a, 1), "after the invalidate")
    check_equal(len(mem.requests), 2)


@cocotb.test()
async def test_invalidate_during_a_request_drops_its_word(dut: Dut):
    """Verifica que uma palavra após o fence.i não é guardada."""
    mem = await start(dut)
    a = BASE + 0x300
    dut.i_addr.value = a
    dut.i_sel.value = 1
    for _ in range(4):  # O pedido está em andamento
        await RisingEdge(dut.i_clk)
    check_equal(len(mem.requests), 1)
    mem.version = 1
    await pulse_invalidate(dut)
    data, _ = await fetch(dut, a)
    check_equal(data, word(a, 1))
    check_equal(len(mem.requests), 2)


@cocotb.test()
async def test_address_change_during_a_request(dut: Dut):
    """Verifica que um desvio durante um pedido recebe o destino."""
    mem = await start(dut)
    a, b = BASE + 0x500, BASE + 0x900
    dut.i_addr.value = a
    for _ in range(3):
        await RisingEdge(dut.i_clk)
    data, _ = await fetch(dut, b)
    check_equal(data, word(b))
    check_equal(mem.requests, [a, b])


@cocotb.test()
async def test_one_miss_pulse_per_request(dut: Dut):
    """Verifica que o o_miss pulsa uma vez por pedido."""
    mem = await start(dut)
    for i in range(16):
        await fetch(dut, BASE + 4 * i)
    await RisingEdge(dut.i_clk)
    check_equal(len(mem.requests), 4)
    check_equal(mem.misses, 4)


@cocotb.test()
async def test_reset_drops_the_held_line(dut: Dut):
    """Verifica que o reset esquece a linha mantida."""
    mem = await start(dut)
    a = BASE + 0x700
    await fetch(dut, a)
    dut.i_rst.value = 1
    await RisingEdge(dut.i_clk)
    dut.i_rst.value = 0
    await Timer(1, unit="ns")
    check_equal(int(dut.o_ready.value), 0)
    await fetch(dut, a)
    check_equal(len(mem.requests), 2)
