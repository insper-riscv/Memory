"""Porta JTAG dos registradores de depuração, acionada nos testes."""

from cocotb.triggers import Timer

from tests.python.unittests.dut import Dut

HALF_TCK_NS: int = 40


async def tck(dut: Dut, port: str = "jtag_", **states: bool) -> None:
    """Dá um pulso de TCK com os estados de varredura dados.

    O `port` é o prefixo entre `i_` e o nome do sinal. No sistema SDRAM
    vale `jtag_` e no próprio núcleo JTAG fica vazio.
    """
    for name in ("cdr", "sdr", "udr", "uir"):
        getattr(dut, f"i_{port}state_{name}").value = (
            1 if states.get(name) else 0
        )
    getattr(dut, f"i_{port}tck").value = 0
    await Timer(HALF_TCK_NS, unit="ns")
    getattr(dut, f"i_{port}tck").value = 1
    await Timer(HALF_TCK_NS, unit="ns")
    getattr(dut, f"i_{port}tck").value = 0
    for name in ("cdr", "sdr", "udr", "uir"):
        getattr(dut, f"i_{port}state_{name}").value = 0


async def load_ir(dut: Dut, value: int, port: str = "jtag_") -> None:
    """Carrega um valor no registrador de instrução."""
    getattr(dut, f"i_{port}ir_in").value = value
    await tck(dut, port, uir=True)


async def shift_dr(
    dut: Dut, length: int, value: int, port: str = "jtag_"
) -> int:
    """Captura, desloca `length` bits (LSB primeiro) e atualiza.

    Devolve os bits deslocados para fora.
    """
    await tck(dut, port, cdr=True)
    out = 0
    for i in range(length):
        getattr(dut, f"i_{port}tdi").value = (value >> i) & 1
        await Timer(1, unit="ns")
        out |= int(getattr(dut, f"o_{port}tdo").value) << i
        await tck(dut, port, sdr=True)
    await tck(dut, port, udr=True)
    return out
