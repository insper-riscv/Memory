"""Contador dos pulsos de o_violation dos modelos de chip."""

from dataclasses import dataclass, field

import cocotb
from cocotb.triggers import RisingEdge

from tests.python.unittests.dut import Dut

# Pulsos de o_violation esperados quando uma regra de tempo é violada.
MIN_PULSES = 2


@dataclass(eq=False)
class Counter:
    """Conta os pulsos de o_violation, observando-os desde a criação."""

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
