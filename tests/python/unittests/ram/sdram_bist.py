"""O autoteste da SDRAM sobre o controlador e o modelo do chip.

O modelo do chip falha a simulação em qualquer regra de chip quebrada,
então uma execução aprovada também prova que o controlador obedece ao
chip. O teste de controle inverte um bit guardado e o autoteste precisa
achá-lo.
"""

from collections.abc import Awaitable, Callable

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, Timer

from tests.python.unittests.checks import check_equal, check_true
from tests.python.unittests.dut import Dut

READ_PHASE = 2  # Fase do autoteste que lê de volta.

WINDOW = 1 << 8
SWEEP = 1 << 10
RANDOM = 1 << 8


async def start(dut: Dut):
    """Inicia o clock e reinicia o DUT."""
    dut.i_rst.value = 1
    dut.i_start.value = 0
    dut.i_mode.value = 0
    dut.i_dbg_word_addr.value = 0
    dut.i_dbg_flip.value = 0
    dut.i_dbg_flip_addr.value = 0
    dut.i_dbg_flip_bit.value = 0
    cocotb.start_soon(Clock(dut.i_clk, 7, unit="ns").start())
    for _ in range(6):
        await RisingEdge(dut.i_clk)
    dut.i_rst.value = 0
    for _ in range(40_000):  # 200 us de espera da energização.
        await RisingEdge(dut.i_clk)
        if int(dut.o_init_done.value):
            break
    else:
        raise AssertionError(
            "the controller never finished its power-up sequence"
        )
    for _ in range(4):
        await RisingEdge(dut.i_clk)


async def run(
    dut: Dut,
    mode: int,
    on_phase: Callable[[int], Awaitable[None]] | None = None,
    limit: int = 2_000_000,
):
    """Inicia uma execução e espera que ela termine.

    A função on_phase(phase) é chamada a cada clock.
    """
    dut.i_mode.value = mode
    dut.i_start.value = 1
    for _ in range(3):
        await RisingEdge(dut.i_clk)
    dut.i_start.value = 0
    for _ in range(limit):
        await RisingEdge(dut.i_clk)
        await Timer(1, unit="ns")
        if on_phase:
            await on_phase(int(dut.o_phase.value))
        if int(dut.o_done.value) and not int(dut.o_busy.value):
            return
    raise AssertionError("the run never finished")


def result(dut: Dut):
    """Devolve o resultado do autoteste embutido."""
    return {
        "fail": int(dut.o_fail.value),
        "timeout": int(dut.o_timeout.value),
        "errors": int(dut.o_err_count.value),
        "ops": int(dut.o_ops_done.value),
    }


async def _passes(dut: Dut, mode: int, ops: int):
    await start(dut)
    await run(dut, mode)
    r = result(dut)
    check_true(r["fail"] == 0 and r["errors"] == 0 and r["timeout"] == 0, r)
    check_equal(r["ops"], ops, f"{r['ops']} words moved, expected {ops}")


@cocotb.test()
async def test_quick_with_byte_masks(dut: Dut):
    """Verifica o modo 0, com 7 fases de uma janela."""
    await _passes(dut, 0, 7 * WINDOW)


@cocotb.test()
async def test_patterns(dut: Dut):
    """Modo 1: oito padrões, cada um escrito e lido de volta."""
    await _passes(dut, 1, 16 * WINDOW)


@cocotb.test()
async def test_sweep(dut: Dut):
    """Modo 2: endereço como dado e seu complemento na faixa."""
    await _passes(dut, 2, 4 * SWEEP)


@cocotb.test()
async def test_random_addresses(dut: Dut):
    """Modo 3: endereços pseudoaleatórios, escritos e lidos."""
    await _passes(dut, 3, 2 * RANDOM)


@cocotb.test()
async def test_a_flipped_bit_is_found(dut: Dut):
    """Verifica o teste de controle.

    Um bit invertido no chip entre a escrita e a leitura é reportado com
    seu endereço e o bit exato.
    """
    await start(dut)
    flipped = False

    async def on_phase(phase: int):
        nonlocal flipped
        if (
            phase == READ_PHASE and not flipped
        ):  # A primeira passada de leitura, logo no seu início.
            flipped = True
            dut.i_dbg_flip_addr.value = 0x23
            dut.i_dbg_flip_bit.value = 5
            dut.i_dbg_flip.value = 1
            await Timer(5, unit="ns")
            dut.i_dbg_flip.value = 0

    await run(dut, 0, on_phase)
    r = result(dut)
    check_true(flipped and r["fail"] == 1, r)
    check_true(r["errors"] >= 1, r)
    check_equal(
        int(dut.o_first_addr.value), 0x23, hex(int(dut.o_first_addr.value))
    )
    check_equal(
        int(dut.o_first_exp.value) ^ int(dut.o_first_got.value), 1 << 5
    )
