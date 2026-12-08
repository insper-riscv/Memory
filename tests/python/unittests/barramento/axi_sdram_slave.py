"""Escravo AXI4 da SDRAM, com o sistema SDRAM por trás.

O testbench faz o papel do mestre AXI4. Um burst de quatro beats
alinhado a 16 bytes é um acesso de linha da memória. Qualquer outro
burst INCR é um acesso de palavra por beat. O que o escravo não atende
(tamanho diferente de 4 bytes, tipo de burst diferente de INCR,
endereço não alinhado a 4 bytes) recebe SLVERR e nunca chega ao chip.
Todo teste compara o chip com uma cópia em Python.
"""

from collections.abc import Coroutine
from typing import Any

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, Timer

from tests.python.unittests.barramento.axi_burst import (
    OKAY,
    WriteBurstOptions,
    read_burst,
    write_burst,
)
from tests.python.unittests.checks import check_equal, check_true, log_info
from tests.python.unittests.dut import Dut
from tests.python.unittests.ram.sdram_helpers import (
    CPU_NS,
    MEM_NS,
    merge,
    model_word,
)

# Índice do último beat de um burst de quatro beats.
LAST_BEAT = 3

SLVERR = 2
INCR, FIXED, WRAP = 1, 0, 2
BASE = 0x40000000


async def setup(dut: Dut):
    """Reseta o DUT e inicia seu clock e seus escravos."""
    for sig in ("awvalid", "wvalid", "arvalid", "bready", "rready"):
        getattr(dut, f"i_s_{sig}").value = 0
    for ch in ("aw", "ar"):
        getattr(dut, f"i_s_{ch}len").value = 0
        getattr(dut, f"i_s_{ch}size").value = 2
        getattr(dut, f"i_s_{ch}burst").value = 1
    dut.i_s_wlast.value = 1
    dut.i_dbg_word_addr.value = 0
    dut.i_rst.value = 1
    dut.i_rst_mem.value = 1
    cocotb.start_soon(Clock(dut.i_clk_mem, MEM_NS, unit="ns").start())
    cocotb.start_soon(Clock(dut.i_clk, CPU_NS, unit="ns").start())
    for _ in range(6):
        await RisingEdge(dut.i_clk)
    dut.i_rst.value = 0
    dut.i_rst_mem.value = 0
    for _ in range(int(2 * 200_000 / CPU_NS)):
        await RisingEdge(dut.i_clk)
        await Timer(1, unit="ns")
        if int(dut.o_init_done.value) and int(dut.o_dbg_init_ok.value):
            return
    raise AssertionError("the controller never finished its power-up sequence")


def word_of(addr: int):
    """Devolve o índice da palavra de um endereço de byte."""
    return (addr - BASE) >> 2


@cocotb.test()
async def test_a_line_burst_is_written_and_read_whole(dut: Dut):
    """Verifica se um burst de linha é escrito e lido inteiro."""
    await setup(dut)
    addr = BASE + 0x1230
    beats = [(0xA0000000 + i, 0xF) for i in range(4)]
    check_equal(await write_burst(dut, addr, beats), OKAY)
    for i in range(4):
        check_equal(await model_word(dut, word_of(addr) + i), 0xA0000000 + i)
    got = await read_burst(dut, addr, 4)
    check_equal(
        got,
        [(0xA0000000 + i, OKAY, 1 if i == LAST_BEAT else 0) for i in range(4)],
        got,
    )


@cocotb.test()
async def test_byte_strobes_of_a_line_burst(dut: Dut):
    """Verifica os strobes de byte de um burst de linha."""
    await setup(dut)
    addr = BASE + 0x2000
    check_equal(
        await write_burst(
            dut, addr, [(0x11111111 * (i + 1), 0xF) for i in range(4)]
        ),
        OKAY,
    )
    new = [0xA1B2C3D4, 0x55667788, 0x99AABBCC, 0x0F1E2D3C]
    strobes = [0x3, 0xC, 0x5, 0xA]
    burst = list(zip(new, strobes, strict=True))
    check_equal(await write_burst(dut, addr, burst), OKAY)
    for i in range(4):
        want = merge(0x11111111 * (i + 1), new[i], strobes[i])
        check_equal(
            await model_word(dut, word_of(addr) + i), want, f"word {i}"
        )


@cocotb.test()
async def test_other_lengths_are_one_word_per_beat(dut: Dut):
    """Testa 1, 2, 3, 5 e 8 beats, alinhados ou não a 16 bytes.

    Cada beat é um acesso de palavra.
    """
    await setup(dut)
    for n, off in [
        (1, 0x40),
        (2, 0x84),
        (3, 0x108),
        (5, 0x200),
        (8, 0x330),
        (8, 0x430),
        (4, 0x504),
    ]:
        addr = BASE + 0x3000 + off
        beats = [(0xC0DE0000 + 16 * n + i, 0xF) for i in range(n)]
        check_equal(
            await write_burst(dut, addr, beats),
            OKAY,
            f"{n} beats at +{off:#x}",
        )
        for i in range(n):
            check_equal(
                await model_word(dut, word_of(addr) + i),
                beats[i][0],
                f"{n} beats at +{off:#x}, word {i}",
            )
        got = await read_burst(dut, addr, n)
        check_equal(
            got,
            [(beats[i][0], OKAY, 1 if i == n - 1 else 0) for i in range(n)],
            f"{n} beats at +{off:#x}: {got}",
        )


@cocotb.test()
async def test_what_it_does_not_serve_is_slverr_and_touches_nothing(dut: Dut):
    """Verifica se o que não é atendido dá SLVERR e não toca em nada."""
    await setup(dut)
    addr = BASE + 0x4000
    check_equal(await write_burst(dut, addr, [(0x77777777, 0xF)]), OKAY)
    before = await model_word(dut, word_of(addr))
    # Cada caso traz nome, tamanho, tipo de burst, endereço e beats.
    cases = [
        ("wrap", 2, WRAP, addr, 4),
        ("fixed", 2, FIXED, addr, 4),
        ("half-word size", 1, INCR, addr, 2),
        ("byte size", 0, INCR, addr, 3),
        ("8-byte size", 3, INCR, addr, 2),
        ("unaligned", 2, INCR, addr + 2, 1),
    ]
    for name, size, burst, a, n in cases:
        resp = await write_burst(
            dut,
            a,
            [(0xBAD00000 + i, 0xF) for i in range(n)],
            options=WriteBurstOptions(size=size, burst=burst),
        )
        check_equal(resp, SLVERR, f"{name}: write answered {resp}")
        got = await read_burst(dut, a, n, size=size, burst=burst)
        check_equal(
            got,
            [(0, SLVERR, 1 if i == n - 1 else 0) for i in range(n)],
            f"{name}: {got}",
        )
        check_equal(
            await model_word(dut, word_of(addr)),
            before,
            f"{name} reached the chip",
        )
    # O escravo ainda atende um pedido válido depois de todos eles.
    check_equal(await write_burst(dut, addr, [(0x12345678, 0xF)]), OKAY)
    check_equal(await model_word(dut, word_of(addr)), 0x12345678)


@cocotb.test()
async def test_a_line_read_is_faster_than_four_single_reads(dut: Dut):
    """Verifica se ler uma linha é mais rápido que quatro leituras."""
    await setup(dut)
    addr = BASE + 0x5000

    async def timed(coro: Coroutine[Any, Any, object]) -> int:
        t = [0]

        async def count():
            while True:
                await RisingEdge(dut.i_clk)
                t[0] += 1

        c = cocotb.start_soon(count())
        await coro
        c.cancel()
        return t[0]

    line = await timed(read_burst(dut, addr, 4))
    singles = 0
    for i in range(4):
        singles += await timed(read_burst(dut, addr + 4 * i, 1))
    log_info(f"a line read took {line} clocks, four word reads {singles}")
    check_true(line < singles - 4, f"{line} against {singles}")
