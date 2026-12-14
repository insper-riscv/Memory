"""Testa o cache_pkg com o cocotb.

Cobre o teste da janela e a largura do índice de linha, nas bordas da
região e dos tamanhos que as caches aceitam.
"""

import cocotb
from cocotb.triggers import Timer

from tests.python.unittests.checks import check_equal
from tests.python.unittests.dut import Dut

# Região de instruções do mapa padrão, em KiB.
BASE_KIB = 524288
END_KIB = 1048576
KIB = 1024


async def window(dut: Dut, addr: int, base_kib: int, end_kib: int) -> int:
    """Devolve o in_window de um endereço e de uma região."""
    dut.i_addr.value = addr
    dut.i_base_kib.value = base_kib
    dut.i_end_kib.value = end_kib
    await Timer(1, unit="ns")
    return int(dut.o_in_window.value)


@cocotb.test()
async def test_edges_of_the_region(dut: Dut):
    """Verifica os endereços na base, no fim e ao lado deles."""
    base, end = BASE_KIB * KIB, END_KIB * KIB
    for addr, wanted in (
        (base - 1, 0),
        (base, 1),
        (base + 1, 1),
        (end - 1, 1),
        (end, 0),
        (end + 1, 0),
        (0, 0),
        (0xFFFFFFFF, 0),
    ):
        got = await window(dut, addr, BASE_KIB, END_KIB)
        check_equal(got, wanted, f"address {addr:#x}")


@cocotb.test()
async def test_empty_region(dut: Dut):
    """Verifica que uma região com base igual ao fim é vazia."""
    for addr in (0, KIB * 7 - 1, KIB * 7, KIB * 7 + 1):
        check_equal(await window(dut, addr, 7, 7), 0, f"address {addr:#x}")
    check_equal(await window(dut, 0, 0, 0), 0, "zero region")


@cocotb.test()
async def test_region_up_to_the_top(dut: Dut):
    """Verifica uma região que termina no último KiB do espaço."""
    top = (1 << 22) - 1
    check_equal(await window(dut, (top - 1) * KIB - 1, top - 1, top), 0)
    check_equal(await window(dut, (top - 1) * KIB, top - 1, top), 1)
    check_equal(await window(dut, top * KIB - 1, top - 1, top), 1)
    check_equal(await window(dut, top * KIB, top - 1, top), 0)
    check_equal(await window(dut, 0xFFFFFFFF, top - 1, top), 0)


@cocotb.test()
async def test_index_bits(dut: Dut):
    """Verifica a largura do índice nos tamanhos menor e usuais."""
    for size_log2, wanted in ((8, 1), (9, 2), (12, 5), (16, 9), (20, 13)):
        dut.i_size_log2.value = size_log2
        await Timer(1, unit="ns")
        check_equal(int(dut.o_index_bits.value), wanted, f"2**{size_log2}")
