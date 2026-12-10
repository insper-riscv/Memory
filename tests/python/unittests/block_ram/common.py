"""Acesso às portas da block_ram nos testes do alvo ASIC."""

from collections.abc import Callable, Sequence

from cocotb.triggers import Timer

from tests.python.unittests.checks import check_equal
from tests.python.unittests.dut import Dut


async def cycle(dut: Dut) -> None:
    """Dê uma subida nos dois clocks e espere a saída assentar."""
    dut.i_clk_a.value = 0
    dut.i_clk_b.value = 0
    await Timer(1, unit="ns")
    dut.i_clk_a.value = 1
    dut.i_clk_b.value = 1
    await Timer(1, unit="ns")


def idle(dut: Dut) -> None:
    """Desligue leitura e escrita das duas portas."""
    for port in ("a", "b"):
        getattr(dut, f"i_rden_{port}").value = 0
        getattr(dut, f"i_wren_{port}").value = 0
        getattr(dut, f"i_address_{port}").value = 0
        getattr(dut, f"i_data_{port}").value = 0


async def read_both_ports(
    dut: Dut,
    words: Sequence[int],
    quiet: Callable[[Dut], None] = idle,
) -> None:
    """Leia o conteúdo inicial nas duas portas, em endereços opostos."""
    quiet(dut)
    dut.i_rden_a.value = 1
    dut.i_rden_b.value = 1
    for address, word in enumerate(words):
        dut.i_address_a.value = address
        dut.i_address_b.value = 15 - address
        await cycle(dut)
        check_equal(int(dut.o_q_a.value), word, f"porta A em {address}")
        check_equal(int(dut.o_q_b.value), words[15 - address], "porta B")


def drive_write_b(dut: Dut, address: int, data: int) -> None:
    """Prepare uma escrita pela porta B."""
    dut.i_address_b.value = address
    dut.i_data_b.value = data
    dut.i_wren_b.value = 1


def drive_read(dut: Dut, port: str, address: int) -> None:
    """Prepare uma leitura numa porta."""
    getattr(dut, f"i_address_{port}").value = address
    getattr(dut, f"i_rden_{port}").value = 1


async def write_b(
    dut: Dut,
    address: int,
    data: int,
    quiet: Callable[[Dut], None] = idle,
) -> None:
    """Escreva uma palavra pela porta B e deixe as portas em repouso."""
    quiet(dut)
    drive_write_b(dut, address, data)
    await cycle(dut)
    quiet(dut)
