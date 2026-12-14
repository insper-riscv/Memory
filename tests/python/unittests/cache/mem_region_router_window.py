"""Testa o mem_region_router com instruções de vários MiB no chip SDRAM.

A região de instruções começa após os 4 KiB da BOOT_MEMORY e a janela do
chip cobre tudo (flash_window_kib = flash_end_kib - flash_base_kib),
então uma leitura bem acima da janela padrão de 1 MiB ainda chega ao
chip. O teste toma o tamanho dessa região dos genéricos, e o tests.json
o roda com 16, 32 e 48 MiB.

"""

import cocotb

from tests.python.unittests.cache.mem_region_router import (
    RequestOptions,
    line_words,
    request,
    start,
)
from tests.python.unittests.checks import check_equal, check_true
from tests.python.unittests.dut import Dut

KIB = 1024
MIB = 1 << 20
LINE = 16  # Bytes de uma linha


def edges(dut: Dut) -> tuple[int, int]:
    """Devolve o primeiro byte e o fim (exclusivo) das instruções."""
    return (
        int(dut.flash_base_kib.value) * KIB,
        int(dut.flash_end_kib.value) * KIB,
    )


@cocotb.test()
async def test_reads_across_the_whole_flash_reach_the_chip(dut: Dut):
    """Verifica a primeira linha, uma em 1 MiB ou acima, e a última."""
    s, f = await start(dut)
    base, end = edges(dut)
    probes = [base, base + MIB, end // 2, end - LINE]
    for addr in probes:
        r, rx, _ = await request(
            dut, addr, options=RequestOptions(rd=1, line=1)
        )
        got = [r, rx & 0xFFFFFFFF, (rx >> 32) & 0xFFFFFFFF, rx >> 64]
        check_equal(got, line_words(0x22220000, addr), f"{addr:#x}")
    check_equal([a for a, _, _ in f.requests], probes)
    check_equal(s.requests, [], "nothing went to the SDRAM")


@cocotb.test()
async def test_the_edges_of_the_region(dut: Dut):
    """Verifica que a SDRAM responde abaixo e acima das instruções."""
    s, f = await start(dut)
    base, end = edges(dut)
    below, above = base - LINE, end
    await request(dut, below, options=RequestOptions(rd=1, line=1))
    await request(dut, above, options=RequestOptions(rd=1, line=1))
    check_equal([a for a, _, _ in s.requests], [below, above])
    check_equal(f.requests, [], "nothing went to the FLASH")


@cocotb.test()
async def test_a_store_is_absorbed_anywhere_in_the_flash(dut: Dut):
    """Verifica que um store alto nas instruções não chega ao chip."""
    s, f = await start(dut)
    base, end = edges(dut)
    for addr in (base + 0x40, base + 2 * MIB, end - 0x40):
        await request(dut, addr, options=RequestOptions(wr=1))
    check_true(s.requests == [] and f.requests == [], "a store got out")
