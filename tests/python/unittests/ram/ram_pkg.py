"""Testes cocotb do ram_pkg.

O offset de um endereço dentro da janela de um chip de memória, com a
base em zero, longe de zero e abaixo da base.
"""

import cocotb
from cocotb.triggers import Timer

from tests.python.unittests.checks import check_equal
from tests.python.unittests.dut import Dut

KIB = 1024
# Máscara dos 26 bits baixos, a região de 64 MiB.
MASK26 = (1 << 26) - 1


async def offset(dut: Dut, addr: int, base_kib: int) -> int:
    """Devolve window_offset para um endereço e uma base."""
    dut.i_addr.value = addr
    dut.i_base_kib.value = base_kib
    await Timer(1, unit="ns")
    return int(dut.o_offset.value)


@cocotb.test()
async def test_base_zero(dut: Dut):
    """Verifica que a base zero deixa os 26 bits baixos do endereço."""
    for addr in (0, 4, 0xFFC, 0x3FFFFFF):
        check_equal(await offset(dut, addr, 0), addr, f"address {addr:#x}")
    check_equal(await offset(dut, 0x23FFFFFF, 0), 0x3FFFFFF, "bits above 26")


@cocotb.test()
async def test_base_away_from_zero(dut: Dut):
    """Verifica o offset junto, após e longe da base de 512 KiB."""
    base = 512
    for addr, wanted in (
        (base * KIB, 0),
        (base * KIB + 4, 4),
        (base * KIB + 0xFFC, 0xFFC),
        (0x20000000 + base * KIB + 8, 8),
    ):
        check_equal(await offset(dut, addr, base), wanted, f"{addr:#x}")


@cocotb.test()
async def test_below_the_base(dut: Dut):
    """Verifica que um endereço abaixo da base dá a volta em 26 bits."""
    base = 512
    for addr in (base * KIB - 4, 0):
        wanted = (addr - base * KIB) & MASK26
        check_equal(await offset(dut, addr, base), wanted, f"{addr:#x}")
