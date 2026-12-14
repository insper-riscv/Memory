"""Teste das fatias de endereço em duas larguras de ADDR_BITS.

Cada controlador de memória é sintetizado pelo GHDL com o endereço
físico de 14 e de 32 bits, o que confere as fatias do endereço,
inclusive as que só falham na elaboração. As caches montam o endereço do
barramento pela janela de 26 bits ou mais, então recusam o de 14 bits.
"""

import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import cocotb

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
# Entidades que montam o endereço do barramento pela janela do chip.
CACHES = ("dcache", "icache", "ifetch_bridge")

# Largura do mapa escrito no config_pkg.
DEFAULT_WIDTH = 32
# Mapa compacto, que cabe em 14 bits.
COMPACT = (
    ("INSTR_BASE", "0400"),
    ("INSTR_END", "1000"),
    ("DATA_BASE", "1000"),
    ("DATA_END", "4000"),
)


def _tool(name: str) -> str:
    """Devolva o caminho de uma ferramenta da imagem de CI."""
    path = shutil.which(name)
    check_true(path is not None, f"{name} not found")
    return str(path)


def _config(width: int) -> str:
    """Devolva o config_pkg padrão com o endereço de width bits."""
    text = CONFIG.read_text(encoding="utf-8")
    text, count = re.subn(
        r"(constant ADDR_BITS\s*:\s*natural\s*:= )[^;]+;",
        rf"\g<1>{width};",
        text,
    )
    check_equal(count, 1, "ADDR_BITS")
    if width < DEFAULT_WIDTH:
        for name, value in COMPACT:
            text, count = re.subn(
                rf"(constant {name}\s*:\s*map_addr_st := \w+\(unsigned'\(x\")"
                r"[0-9A-F]+",
                rf"\g<1>{value}",
                text,
            )
            check_equal(count, 1, name)
    return text


def _sources(config: Path) -> list[str]:
    """Devolva os fontes na ordem de análise."""
    found = [
        ROOT / "src/common/src/utils_pkg.vhd",
        ROOT / "src/common/src/synchronizer.vhd",
        CONFIG,
    ]
    for folder in ("barramento", "cache", "latency", "RAM", "ROM", "sim"):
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


def _synthesize(width: int, entities: tuple[str, ...]) -> dict[str, str]:
    """Sintetize as entidades e devolva o erro das que falharam."""
    failed: dict[str, str] = {}
    with tempfile.TemporaryDirectory() as work:
        config = Path(work) / "config_pkg.vhd"
        config.write_text(_config(width), encoding="utf-8")
        flags = ["--std=08", "-frelaxed", f"--workdir={work}"]
        subprocess.run(
            [_tool("ghdl"), "-a", *flags, *_sources(config)],
            capture_output=True,
            text=True,
            check=True,
        )
        for entity in entities:
            done = subprocess.run(
                [_tool("ghdl"), "--synth", *flags, entity],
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
async def test_address_slices_at_14_bits(dut: Dut) -> None:
    """Cheque os controladores com 14 bits e a recusa das caches."""
    del dut
    failed = _synthesize(14, CONTROLLERS + CACHES)
    check_equal(sorted(failed), sorted(CACHES), failed)
    for message in failed.values():
        check_true("window_bits maior que ADDR_BITS" in message, message)
