"""O sram_model.

O modelo do chip de SRAM assíncrona dirigido pino a pino. Os ciclos
válidos passam sem violação, as faixas de byte seguem LB# e UB#, e cada
regra de tempo ou de uso que ele confere pulsa o_violation quando é
quebrada (o modelo roda aqui com abort_on_violation falso, para o teste
poder ver o pulso).
"""

from dataclasses import dataclass, field

import cocotb
from cocotb.triggers import RisingEdge, Timer

from tests.python.unittests.checks import check_equal, check_true
from tests.python.unittests.dut import Dut

T_AA, T_RC, T_WC, T_SCE, T_AW, T_PWE, T_SD = 10, 10, 10, 8, 8, 8, 6
# Pulsos de o_violation esperados quando uma regra de tempo é violada.
MIN_PULSES = 2


@dataclass(eq=False)
class Counter:
    """Conta os pulsos de o_violation.

    Começa a vigiar os pulsos.
    """

    dut: Dut
    count: int = field(init=False, default=0)

    def __post_init__(self) -> None:
        """Começa a vigiar os pulsos."""
        cocotb.start_soon(self._watch(self.dut))

    async def _watch(self, dut: Dut) -> None:
        """Conta cada borda de subida."""
        while True:
            await RisingEdge(dut.o_violation)
            self.count += 1


async def idle(dut: Dut):
    """Leva os pinos ao estado ocioso."""
    dut.i_sram_ce_n.value = 1
    dut.i_sram_oe_n.value = 1
    dut.i_sram_we_n.value = 1
    dut.i_sram_lb_n.value = 1
    dut.i_sram_ub_n.value = 1
    dut.i_sram_addr.value = 0
    dut.i_sram_dq.value = 0
    await Timer(50, unit="ns")


@dataclass(frozen=True)
class WriteOptions:
    """Opções de write."""

    lb: int = 0
    ub: int = 0
    pwe: int = T_PWE
    setup: int = 10


WRITE_DEFAULT = WriteOptions()


def select(
    dut: Dut, addr: int, dq: int, oe_n: int, bytes_n: tuple[int, int] = (0, 0)
):
    """Seleciona o chip e põe o endereço, o dado e os bytes."""
    dut.i_sram_addr.value = addr
    dut.i_sram_dq.value = dq
    dut.i_sram_ce_n.value = 0
    dut.i_sram_oe_n.value = oe_n
    dut.i_sram_lb_n.value, dut.i_sram_ub_n.value = bytes_n


async def end_write(dut: Dut):
    """Sobe WE#, espera e solta o chip."""
    dut.i_sram_we_n.value = 1
    await Timer(5, unit="ns")
    dut.i_sram_ce_n.value = 1
    await Timer(10, unit="ns")


async def write(
    dut: Dut,
    addr: int,
    data: int,
    *,
    options: WriteOptions = WRITE_DEFAULT,
):
    """Faz um ciclo de escrita com WE# baixo por pwe e recupera."""
    select(dut, addr, data, 1, (options.lb, options.ub))
    await Timer(options.setup, unit="ns")
    dut.i_sram_we_n.value = 0
    await Timer(options.pwe, unit="ns")
    await end_write(dut)


async def read(
    dut: Dut, addr: int, hold: int = T_AA, lb: int = 0, ub: int = 0
) -> str:
    """Lê uma palavra com CE# e OE# baixos por hold; devolve texto."""
    dut.i_sram_dq.value = "Z" * 16
    dut.i_sram_addr.value = addr
    dut.i_sram_lb_n.value = lb
    dut.i_sram_ub_n.value = ub
    dut.i_sram_ce_n.value = 0
    dut.i_sram_oe_n.value = 0
    await Timer(hold + 1, unit="ns")
    value = str(dut.o_sram_dq.value)
    dut.i_sram_oe_n.value = 1
    dut.i_sram_ce_n.value = 1
    await Timer(10, unit="ns")
    return value


@cocotb.test()
async def test_valid_cycles_have_no_violation(dut: Dut):
    """Verifica uma escrita, a leitura de volta e as faixas de byte."""
    counter = Counter(dut)
    await idle(dut)
    await write(dut, 0x123, 0xBEEF)
    check_equal(await read(dut, 0x123), format(0xBEEF, "016b"), "word")
    await write(dut, 0x123, 0x0012, options=WriteOptions(lb=0, ub=1))
    check_equal(
        await read(dut, 0x123), format(0xBE12, "016b"), "low byte only"
    )
    check_equal(
        await read(dut, 0x123, ub=1),
        "ZZZZZZZZ" + format(0x12, "08b"),
        "the high lane released",
    )
    check_equal(counter.count, 0, "no violation")


@cocotb.test()
async def test_timing_violations(dut: Dut):
    """Verifica os tempos de acesso e de escrita, os setups e o uso."""
    counter = Counter(dut)
    await idle(dut)
    await read(dut, 0x40, hold=T_AA - 4)
    check_equal(counter.count, 1, "read cut short")
    await write(dut, 0x41, 0x1234, options=WriteOptions(pwe=T_PWE - 3))
    await Timer(2, unit="ns")
    check_equal(counter.count, 2, "short WE# pulse")
    select(dut, 0x42, 0x1111, 1)
    await Timer(10, unit="ns")
    dut.i_sram_we_n.value = 0
    await Timer(5, unit="ns")
    dut.i_sram_dq.value = 0x2222
    await Timer(T_SD - 3, unit="ns")
    await end_write(dut)
    check_true(
        counter.count > MIN_PULSES, "data changed too late before WE# rises"
    )
    n = counter.count
    select(dut, 0x50, 0xFFFF, 0)
    await Timer(30, unit="ns")
    dut.i_sram_dq.value = 0x0000
    await Timer(2, unit="ns")
    check_true(counter.count > n, "controller driving the data during a read")
