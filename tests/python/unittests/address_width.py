"""Teste das fatias de endereço em duas larguras de ADDR_BITS.

Cada controlador de memória é sintetizado pelo GHDL com o endereço
físico de 14 e de 32 bits, o que confere as fatias do endereço,
inclusive as que só falham na elaboração. Num espaço menor que a janela
pedida, as caches usam o endereço inteiro na tag, e só recusam um espaço
menor que elas mesmas.
"""

import shutil
import subprocess
import tempfile
from pathlib import Path

import cocotb

from tests.python.runner import narrow_config
from tests.python.unittests.checks import check_equal, check_true
from tests.python.unittests.dut import Dut

ROOT = Path(__file__).resolve().parents[3]
CONFIG = ROOT / "src/common/src/config_pkg.vhd"

# Entidades que aceitam qualquer largura de endereço.
CONTROLLERS = (
    "axi_master_bridge",
    "axi_slave_word_bridge",
    "epcs_xip",
    "flash_arbiter",
    "flash_chip",
    "flash_cmd_port",
    "max10_xip",
    "mem_range_decoder",
    "mem_region_router",
    "nor_flash_ctrl",
    "onchip_ram_port",
    "ram_dbg_port",
    "ram_port_arbiter",
    "sdram_cpu_bridge",
    "sram_ctrl",
)
# Entidades que montam o endereço do barramento pela janela.
CACHES = ("dcache", "icache", "ifetch_bridge")


def _tool(name: str) -> str:
    """Devolva o caminho de uma ferramenta da imagem de CI."""
    path = shutil.which(name)
    check_true(path is not None, f"{name} not found")
    return str(path)


def _sources(config: Path) -> list[str]:
    """Devolva os fontes na ordem de análise."""
    found = [
        ROOT / "src/common/src/utils_pkg.vhd",
        ROOT / "src/common/src/synchronizer.vhd",
        CONFIG,
    ]
    for folder in ("bus", "cache", "latency", "RAM", "ROM", "sim"):
        found += sorted(
            path
            for path in (ROOT / "src" / folder / "SoC").glob("*.vhd")
            # As memórias em LUT dependem do src/block_ram.
            if not path.name.startswith("lut_")
        )
    found += sorted((ROOT / "src/RAM/SoC/sdram").glob("*.vhd"))
    done = subprocess.run(
        [_tool("riscv-tools"), "vhdl-sort", *map(str, found)],
        capture_output=True,
        text=True,
        check=True,
    )
    return [
        str(config) if name == str(CONFIG) else name
        for name in done.stdout.split()
    ]


def _synthesize(
    width: int, entities: tuple[str, ...], *generics: str
) -> dict[str, str]:
    """Sintetize as entidades e devolva o erro das que falharam."""
    failed: dict[str, str] = {}
    with tempfile.TemporaryDirectory() as work:
        config = Path(work) / "config_pkg.vhd"
        text = CONFIG.read_text(encoding="utf-8")
        config.write_text(narrow_config(text, width), encoding="utf-8")
        flags = ["--std=08", "-frelaxed", f"--workdir={work}"]
        subprocess.run(
            [_tool("ghdl"), "-a", *flags, *_sources(config)],
            capture_output=True,
            text=True,
            check=True,
        )
        for entity in entities:
            done = subprocess.run(
                [_tool("ghdl"), "--synth", *flags, *generics, entity],
                capture_output=True,
                text=True,
                check=False,
            )
            if done.returncode != 0:
                failed[entity] = done.stderr
    return failed


@cocotb.test()
async def test_address_slices_at_32_bits(dut: Dut) -> None:
    """Cheque os controladores e as caches com 32 bits."""
    del dut
    failed = _synthesize(32, CONTROLLERS + CACHES)
    check_equal(sorted(failed), [], failed)


@cocotb.test()
async def test_address_slices_below_the_window(dut: Dut) -> None:
    """Cheque tudo com 14 bits, abaixo da janela pedida às caches."""
    del dut
    failed = _synthesize(14, CONTROLLERS + CACHES)
    check_equal(sorted(failed), [], failed)


@cocotb.test()
async def test_caches_reject_a_space_smaller_than_them(dut: Dut) -> None:
    """Cheque que 64 KB de cache não cabem num espaço de 14 bits."""
    del dut
    failed = _synthesize(14, ("dcache", "icache"), "-gsize_bits=524288")
    check_equal(sorted(failed), ["dcache", "icache"], failed)
    for message in failed.values():
        check_true("falta bit de tag" in message, message)
