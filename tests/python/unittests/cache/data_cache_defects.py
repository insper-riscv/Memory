"""Testa os defeitos da dcache no modo write-back (Issue #145).

Cada teste reproduz um defeito achado na auditoria: o reset que deixa a
flag de linha e a habilita de bytes sujas, a escrita de um acerto que a
invalidação por região apaga no mesmo ciclo e a invalidação pendente que
um flush simples seguinte descarta.

"""

import cocotb

from tests.python.unittests.cache.data_cache_flash import (
    FLASH,
    LAT,
    SDRAM,
    start,
    word,
)
from tests.python.unittests.cache.memory_port import access
from tests.python.unittests.checks import check_equal, check_true
from tests.python.unittests.clocking import (
    pulse_inval_region,
    settle,
    wait_clocks,
)
from tests.python.unittests.dut import Dut

STORED = 0xCAFE0002  # Palavra que o teste grava
SWEEP = 6  # Atrasos do pulso de região, em relação ao início do store
LINE_MASK = 0xF  # Habilita de bytes de uma escrita de linha inteira
FLUSH_CLOCKS = 2000  # Clocks que um flush de todas as linhas pode levar


async def wait_memory_read(dut: Dut) -> None:
    """Espera o pedido de leitura de linha chegar à memória."""
    for _ in range(40):
        await settle(dut)
        if int(dut.o_d_rden.value) == 1:
            return
    raise AssertionError("the fill never reached the memory")


async def hot_reset(dut: Dut) -> None:
    """Aplica um reset de três clocks e o solta."""
    dut.i_rst.value = 1
    await wait_clocks(dut, 3)
    dut.i_rst.value = 0
    await wait_clocks(dut, 2)


@cocotb.test()
async def test_a_hot_reset_clears_the_line_flag_and_byte_enables(dut: Dut):
    """Verifica que o reset a quente limpa a flag de linha e os bytes."""
    await start(dut)
    # Um reset no meio de um preenchimento deixaria o_d_line ligado.
    dut.i_addr.value = SDRAM + 0x100
    dut.i_rden.value = 1
    await wait_memory_read(dut)
    check_equal(int(dut.o_d_line.value), 1, "the fill is a line request")
    dut.i_rden.value = 0
    await hot_reset(dut)
    check_equal(int(dut.o_d_line.value), 0, "the line flag survived reset")
    # Um store de um byte sem cache deixa a habilita parcial no meio da
    # espera; o reset nesse ponto não pode vazar para a escrita seguinte.
    dut.i_bypass.value = 1
    dut.i_addr.value = SDRAM + 0x200
    dut.i_wdata.value = 0x11
    dut.i_byteena.value = 0x1
    dut.i_wren.value = 1
    for _ in range(40):
        await settle(dut)
        if int(dut.o_d_wren.value) == 1:
            break
    check_equal(int(dut.o_d_byteena.value), 0x1, "the store is one byte")
    check_equal(int(dut.o_d_line.value), 0, "a word store is not a line")
    dut.i_wren.value = 0
    dut.i_bypass.value = 0
    await hot_reset(dut)
    check_equal(
        int(dut.o_d_byteena.value),
        LINE_MASK,
        "the byte enables survived reset",
    )


@cocotb.test()
async def test_a_store_hit_is_not_lost_to_a_region_pulse(dut: Dut):
    """Verifica que a escrita de um acerto sobrevive à região do mesmo ciclo."""
    for delay in range(SWEEP):
        mem = await start(dut)
        line = SDRAM + 0x540
        await access(dut, line)  # A linha entrou limpa
        check_equal(len(mem.reads), 1)
        job = cocotb.start_soon(access(dut, line, wr=STORED))
        await wait_clocks(dut, delay)
        await pulse_inval_region(dut, FLASH + 0x540, FLASH + 0x54F)
        await job
        await wait_clocks(dut, SWEEP)
        value = (await access(dut, line))[0]
        check_equal(
            value,
            STORED,
            f"the store was lost with the region pulse {delay} clocks late",
        )
        dut.i_rst.value = 1
        await wait_clocks(dut, 1)


@cocotb.test()
async def test_a_plain_flush_keeps_the_pending_invalidation(dut: Dut):
    """Verifica que um flush simples não apaga a invalidação pendente."""
    mem = await start(dut)
    line = SDRAM + 0x300
    job = cocotb.start_soon(access(dut, line, timeout=FLUSH_CLOCKS))
    await wait_memory_read(dut)
    # A cache está ocupada: o flush com invalidação fica pendente e o
    # flush simples do ciclo seguinte não pode desfazê-lo.
    dut.i_flush.value = 1
    dut.i_invalidate.value = 1
    await wait_clocks(dut, 1)
    dut.i_invalidate.value = 0
    await wait_clocks(dut, 1)
    dut.i_flush.value = 0
    # O acesso em andamento espera o flush e, se a invalidação valeu,
    # traz a linha de novo: são duas leituras de linha, e não uma.
    value, _ = await job
    check_equal(value, word(line))
    check_equal(
        len(mem.reads),
        2,
        "the line survived the flush with invalidation",
    )
