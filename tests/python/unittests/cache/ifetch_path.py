"""Testa o caminho de busca da FLASH sem cache, de ponta a ponta.

Cobre a ponte de busca, dois roteadores de região, o árbitro da FLASH e
o chip, com o chip a 24 ciclos da primeira palavra e 4 entre palavras.

"""

import cocotb
from cocotb.triggers import RisingEdge, Timer

from tests.python.unittests.cache.flash_path import (
    FLASH,
    SDRAM,
    start,
    word,
)
from tests.python.unittests.checks import check_equal, check_true, log_info
from tests.python.unittests.dut import Dut

FIRST_LATENCY = 24  # Ciclos até a primeira palavra do chip
NEXT_LATENCY = 4  # Ciclos entre duas palavras de uma linha do chip
LINE_WORDS = 4


async def fetch(dut: Dut, addr: int, timeout: int = 400):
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
    raise AssertionError(f"no instruction for {addr:#x}")


async def run_trace(dut: Dut, trace: list[int]):
    """Busca um traço do contador de programa e confere cada palavra.

    O PC só passa à entrada seguinte quando o ready está alto, e o faz
    na borda do clock, como no estágio de busca do núcleo. Devolve os
    ciclos que o traço inteiro levou.

    """
    total = 0
    for addr in trace:
        data, waited = await fetch(dut, addr)
        check_equal(data, word(addr), f"{addr:#x}")
        total += waited + 1
        await RisingEdge(dut.i_clk)
    return total


async def b_request(dut: Dut, addr: int, timeout: int = 400):
    """Lê uma linha na porta B e a devolve como quatro palavras."""
    dut.i_b_addr.value = addr
    dut.i_b_rden.value = 1
    dut.i_b_line.value = 1
    for _ in range(timeout):
        await RisingEdge(dut.i_clk)
        await Timer(1, unit="ns")
        if int(dut.o_b_ready.value) == 1:
            r, rx = int(dut.o_b_rdata.value), int(dut.o_b_rdata_x.value)
            dut.i_b_advance.value = 1
            await RisingEdge(dut.i_clk)
            await Timer(1, unit="ns")
            dut.i_b_rden.value = 0
            dut.i_b_advance.value = 0
            return [r] + [(rx >> (32 * i)) & 0xFFFFFFFF for i in range(3)]
    raise AssertionError(f"no ready for B at {addr:#x}")


async def pulse_invalidate(dut: Dut):
    """Levanta o i_invalidate por um ciclo, como faz um fence.i."""
    dut.i_invalidate.value = 1
    await RisingEdge(dut.i_clk)
    dut.i_invalidate.value = 0


def chip_requests(dut: Dut) -> int:
    """Devolve quantos pedidos o chip aceitou."""
    return int(dut.o_chip_reqs.value)


@cocotb.test()
async def test_first_fetch_waits_for_the_chip(dut: Dut):
    """Verifica que a primeira instrução leva a latência do chip."""
    await start(dut)
    a = FLASH + 0x10230
    data, waited = await fetch(dut, a)
    check_equal(data, word(a))
    check_true(waited > FIRST_LATENCY, f"waited only {waited} clocks")
    check_equal(chip_requests(dut), 1)
    check_equal(int(dut.o_si_rden.value), 0)


@cocotb.test()
async def test_sequential_pc_pays_the_latency_once_per_line(dut: Dut):
    """Verifica os ciclos de uma sequência de 64 instruções."""
    await start(dut)
    base = FLASH + 0x400
    total = await run_trace(dut, [base + 4 * i for i in range(64)])
    check_equal(chip_requests(dut), 64 // LINE_WORDS)
    line_clocks = FIRST_LATENCY + NEXT_LATENCY * (LINE_WORDS - 1)
    per_line = total / (64 // LINE_WORDS)
    log_info(f"sequential: {total / 64:.2f} clocks per instruction")
    check_true(line_clocks <= per_line <= line_clocks + 12, per_line)


@cocotb.test()
async def test_branches_get_the_right_word(dut: Dut):
    """Verifica desvios para frente e para trás e um laço curto."""
    await start(dut)
    base = FLASH + 0x800
    trace = [base, base + 4, base + 0x200, base + 0x204, base + 4, base]
    trace += [base + 0x400] * 3 + [base + 0x404]
    await run_trace(dut, trace)


@cocotb.test()
async def test_a_branch_during_the_wait_pays_the_rest_of_it(dut: Dut):
    """Verifica que um desvio durante a espera do chip ainda acerta."""
    await start(dut)
    a, b = FLASH + 0x500, FLASH + 0x900
    dut.i_addr.value = a
    for _ in range(8):  # Bem dentro dos 24 ciclos do chip
        await RisingEdge(dut.i_clk)
    data, waited = await fetch(dut, b)
    check_equal(data, word(b))
    check_true(waited > FIRST_LATENCY - 8, "the old request cannot abort")
    check_equal(chip_requests(dut), 2)


@cocotb.test()
async def test_the_pc_holds_while_ready_is_low(dut: Dut):
    """Verifica que o ready fica baixo na espera e depois alto."""
    await start(dut)
    a = FLASH + 0xC00
    dut.i_addr.value = a
    dut.i_sel.value = 1
    low = 0
    for _ in range(FIRST_LATENCY // 2):
        await RisingEdge(dut.i_clk)
        await Timer(1, unit="ns")
        low += 1 - int(dut.o_ready.value)
    check_equal(low, FIRST_LATENCY // 2)
    data, _ = await fetch(dut, a)
    check_equal(data, word(a))
    for _ in range(30):  # O núcleo para em outro ponto e nada muda
        await RisingEdge(dut.i_clk)
        await Timer(1, unit="ns")
        check_equal(int(dut.o_ready.value), 1)
        check_equal(int(dut.o_data.value), word(a))
    check_equal(chip_requests(dut), 1)


@cocotb.test()
async def test_fence_i_refetches_the_word(dut: Dut):
    """Verifica que o fence.i não deixa nada da linha mantida."""
    await start(dut)
    a = FLASH + 0xA00
    await fetch(dut, a)
    check_equal(chip_requests(dut), 1)
    await pulse_invalidate(dut)
    await Timer(1, unit="ns")
    check_equal(int(dut.o_ready.value), 0)
    data, _ = await fetch(dut, a)
    check_equal(data, word(a))
    check_equal(chip_requests(dut), 2)


@cocotb.test()
async def test_fence_i_during_the_wait_drops_the_arriving_word(dut: Dut):
    """Verifica que uma palavra que chega após o fence.i é rebuscada."""
    await start(dut)
    a = FLASH + 0xE00
    dut.i_addr.value = a
    for _ in range(10):
        await RisingEdge(dut.i_clk)
    await pulse_invalidate(dut)
    data, _ = await fetch(dut, a)
    check_equal(data, word(a))
    check_equal(chip_requests(dut), 2)


@cocotb.test()
async def test_the_data_master_shares_the_chip(dut: Dut):
    """Verifica que a leitura da porta B e a busca recebem o seu."""
    await start(dut)
    b = cocotb.start_soon(b_request(dut, FLASH + 0x800))
    data, _ = await fetch(dut, FLASH + 0x100)
    got = await b
    check_equal(data, word(FLASH + 0x100))
    check_equal(got, [word(FLASH + 0x800 + 4 * i) for i in range(4)])
    check_equal(chip_requests(dut), 2)


@cocotb.test()
async def test_a_sdram_address_goes_to_the_sdram_side(dut: Dut):
    """Verifica que a região do endereço escolhe o lado."""
    await start(dut)
    dut.i_addr.value = SDRAM + 0x40
    dut.i_sel.value = 1
    seen = 0
    for _ in range(30):
        await RisingEdge(dut.i_clk)
        await Timer(1, unit="ns")
        seen |= int(dut.o_si_rden.value)
    check_equal(seen, 1, "the fetch has to be steered to the SDRAM side")
    check_equal(chip_requests(dut), 0)
