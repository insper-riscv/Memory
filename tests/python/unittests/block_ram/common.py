"""Acesso às portas da block_ram nos testes do alvo ASIC."""

from cocotb.triggers import Timer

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
