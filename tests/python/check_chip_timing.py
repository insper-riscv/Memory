"""Verifica se os pacotes de tempos trazem os do catálogo de chips.

Os controladores e os modelos de chip das memórias de dispositivo
tiram seus tempos padrão de src/ROM/SoC/chip_timing_pkg.vhd (NOR e
SRAM) e de src/RAM/SoC/sdram/sdram_pkg.vhd (SDRAM). O catálogo de
chips em chips/ é a fonte desses tempos, então esta verificação falha
quando uma constante do pacote difere do catálogo (o pacote é a forma
do catálogo que o VHDL lê, até ser gerado a partir dele).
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
    "IS42S16320D-7": {
        "tck_ps": "T_CK_PS",
        "trcd_ps": "T_RCD_PS",
        "trp_ps": "T_RP_PS",
        "tras_ps": "T_RAS_PS",
        "trc_ps": "T_RC_PS",
        "trfc_ps": "T_RFC_PS",
        "twr_ps": "T_WR_PS",
        "tmrd_ck": "T_MRD_CK",
        "tinit_ps": "T_INIT_PS",
        "trefi_ps": "T_REFI_PS",
        "init_refreshes": "INIT_REFRESHES",
        "tck_cl2_ps": "T_CK_CL2_PS",
    },
}


PACKAGES = (
    "src/ROM/SoC/chip_timing_pkg.vhd",
    "src/RAM/SoC/sdram/sdram_pkg.vhd",
)


def read_constants() -> dict[str, int]:
    """Devolve as constantes naturais dos pacotes de tempos."""
    constants: dict[str, int] = {}
    for path in PACKAGES:
        package = (ROOT / path).read_text()
        for m in re.finditer(
            r"constant\s+(\w+)\s*:\s*natural\s*:=\s*([\d_]+);", package
        ):
            constants[m.group(1)] = int(m.group(2).replace("_", ""))
    return constants


def read_timing(chip: str) -> dict[str, int]:
    """Devolve os campos de tempo de um chip do catálogo.

    O bloco ``timing`` vem em uma linha (``{a: 1, b: 2}``) ou em linhas
    indentadas, e ``tck_cl2_ps`` fica fora dele.
    """
    text = (ROOT / "chips" / f"{chip}.yaml").read_text()
    top = re.findall(r"^(tck_cl2_ps):\s*(\d+)", text, re.MULTILINE)
    flow = re.search(r"^timing:\s*\{(.*)\}", text, re.MULTILINE)
    block = re.search(
        r"^timing:\s*\n((?:[ \t]+\w+:.*\n?)+)", text, re.MULTILINE
    )
    body = flow or block
    inner = re.findall(r"(\w+):\s*(\d+)", body.group(1)) if body else []
    return {k.strip(): int(v) for k, v in top + inner}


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
