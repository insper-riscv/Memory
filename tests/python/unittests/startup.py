"""Partida comum dos testes: clock, reset e entradas em repouso."""

from collections.abc import Mapping, Sequence

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge

from tests.python.unittests.dut import Dut, Signal

RESET_CLOCKS = 3  # Clocks com o reset ativo


async def reset(
    dut: Dut,
    values: Mapping[str, int],
    period_ns: int = 10,
    also: Sequence[Signal] = (),
) -> None:
    """Inicia o clock, põe as entradas em ``values`` e solta o reset.

    Os sinais de ``also`` recebem um clock igual ao principal.
    """
    cocotb.start_soon(Clock(dut.i_clk, period_ns, unit="ns").start())
    for clock in also:
        cocotb.start_soon(Clock(clock, period_ns, unit="ns").start())
    dut.i_rst.value = 1
    for name, value in values.items():
        getattr(dut, name).value = value
    for _ in range(RESET_CLOCKS):
        await RisingEdge(dut.i_clk)
    dut.i_rst.value = 0


def flash_idle() -> dict[str, int]:
    """As entradas em repouso do controlador NOR e da sua face."""
    names = ("i_rden", "i_line", "i_advance", "i_cmd_valid", "i_buf_we")
    names += ("i_addr", "i_cmd_op", "i_cmd_addr", "i_buf_widx", "i_buf_wdata")
    return dict.fromkeys(names, 0)


def fetch_idle(base: int) -> dict[str, int]:
    """As entradas em repouso de uma ponte de busca de instruções."""
    zeros = dict.fromkeys(("i_invalidate", "i_d_ready", "i_d_rdata"), 0)
    return {"i_addr": base, "i_sel": 1, **zeros}
