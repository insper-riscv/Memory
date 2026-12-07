"""Verifica se o chip_timing_pkg traz os tempos do catálogo de chips.

Os controladores e os modelos de chip das memórias de dispositivo
tiram seus tempos padrão de src/ROM/SoC/chip_timing_pkg.vhd. O
catálogo de chips em chips/ é a fonte desses tempos, então esta
verificação falha quando uma constante do pacote difere do catálogo
(o pacote é a forma do catálogo que o VHDL lê, até ser gerado a
partir dele).
"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

# Campo do catálogo para constante do pacote, por chip.
MAP = {
    "S29GL064N90": {
        "access_ns": "NOR_T_ACC_NS",
        "page_access_ns": "NOR_T_PACC_NS",
        "oe_ns": "NOR_T_OE_NS",
        "write_cycle_ns": "NOR_T_WC_NS",
        "write_pulse_ns": "NOR_T_WP_NS",
        "write_high_ns": "NOR_T_WPH_NS",
        "data_setup_ns": "NOR_T_DS_NS",
        "addr_hold_ns": "NOR_T_AH_NS",
        "busy_ns": "NOR_T_BUSY_NS",
        "reset_pulse_ns": "NOR_T_RP_NS",
        "reset_ready_ns": "NOR_T_RH_NS",
        "program_ns": "NOR_T_PROG_NS",
        "sector_erase_ns": "NOR_T_ERASE_NS",
    },
    "IS61WV102416BLL-10": {
        "access_ns": "SRAM_T_AA_NS",
        "read_cycle_ns": "SRAM_T_RC_NS",
        "write_cycle_ns": "SRAM_T_WC_NS",
        "ce_write_ns": "SRAM_T_SCE_NS",
        "addr_write_ns": "SRAM_T_AW_NS",
        "write_pulse_ns": "SRAM_T_PWE_NS",
        "data_setup_ns": "SRAM_T_SD_NS",
        "addr_hold_ns": "SRAM_T_HA_NS",
        "data_hold_ns": "SRAM_T_HD_NS",
    },
}


def read_constants() -> dict[str, int]:
    """Devolve as constantes naturais do pacote de tempos."""
    package = (ROOT / "src/ROM/SoC/chip_timing_pkg.vhd").read_text()
    return {
        m.group(1): int(m.group(2))
        for m in re.finditer(
            r"constant\s+(\w+)\s*:\s*natural\s*:=\s*(\d+);", package
        )
    }


def read_timing(chip: str) -> dict[str, int]:
    """Devolve os campos de tempo de um chip do catálogo."""
    text = (ROOT / "chips" / f"{chip}.yaml").read_text()
    timing = re.search(r"^timing:\s*\{(.*)\}", text, re.MULTILINE)
    if timing is None:
        return {}
    return {
        k.strip(): int(v)
        for k, v in re.findall(r"(\w+):\s*(\d+)", timing.group(1))
    }


def count_differences(chip: str, constants: dict[str, int]) -> int:
    """Conta os campos de um chip que diferem do pacote."""
    values = read_timing(chip)
    bad = 0
    for field, name in MAP[chip].items():
        if values.get(field) != constants.get(name):
            got = values.get(field)
            print(f"{chip}.{field}={got} but {name}={constants.get(name)}")
            bad += 1
    return bad


def main() -> int:
    """Compara o catálogo com o pacote e devolve o código de saída."""
    constants = read_constants()
    bad = sum(count_differences(chip, constants) for chip in MAP)
    print("chip timing OK" if not bad else f"{bad} difference(s)")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
