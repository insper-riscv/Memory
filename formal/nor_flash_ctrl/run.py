"""Verificação formal do controlador da FLASH NOR com o SymbiYosys.

Veja docs/pt-br/formal/formal.md. Precisa de ghdl, yosys, sby e do
solver do engine (FORMAL_ENGINE), todos na imagem de ferramentas do
insper-riscv/Infra. Roda da raiz do repositório::

    uv run --no-project python -m formal.nor_flash_ctrl.run

As provas são limitadas e rodam lado a lado (veja formal/common.py). O
chip tem 8 KB, com dois setores de 4 KB e páginas de 8 bytes: a lógica
não depende dos tamanhos. A configuração A tem um clock em cada fase de
leitura e de escrita (todo tempo do chip igual ao período do clock); a
configuração B (-DCFG_B) tem fases diferentes (3, 2, 2, 3, 5, 2 e 3
clocks), para que a prova veja o número de clocks acompanhar os
generics de tempo.
"""

import os
import sys
from pathlib import Path

from formal import common

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src/ROM/SoC/nor_flash_ctrl.vhd"
BLOCK = common.Block(
    "nor_flash_ctrl",
    SRC,
    ROOT / "formal/nor_flash_ctrl/props.sv",
    ROOT / "build/formal_nor_flash_ctrl",
)
SYNCHRONIZER = ROOT / "src/common/src/synchronizer.vhd"
TIMES = [
    "gt_acc_ns",
    "gt_pacc_ns",
    "gt_wp_ns",
    "gt_ah_ns",
    "gt_ds_ns",
    "gt_wph_ns",
    "gt_wc_ns",
    "gt_busy_ns",
    "gt_rp_ns",
    "gt_rh_ns",
]
# Tempos de cada configuração, na ordem de TIMES (em ns).
CONFIG_TIMES = {
    "A": [10, 10, 10, 10, 10, 10, 10, 10, 10, 10],
    "B": [30, 20, 10, 20, 20, 30, 40, 20, 20, 30],
}
GENERICS = [
    "-gclk_period_ns=10",
    "-gsize_bytes=8192",
    "-gsector_bytes=4096",
    "-gpage_bytes=8",
    "-gbase_addr=00100000000000000000000000000000",
]
# O engine bitwuzla não fecha duas das provas limitadas dentro de
# FORMAL_TIMEOUT (o cenário de programação da configuração A, com
# profundidade 80, e o de leitura da B, com 60), e por isso pula
# exatamente estas, como o abc-bmc3 pula o que não faz. O yices fecha as
# duas (773 s e 62 s), e o formal/aggregate.py continua exigindo uma
# resposta de algum engine para cada uma.
BITWUZLA_SLOW = " safety_a_program safety_b_read "
# O cenário de programação da configuração A é a prova mais funda
# (profundidade 80): sozinho, o abc-bmc3 fecha em 149 s e o yices em
# 773 s, mas num runner de CI com as outras provas ao lado passou de
# FORMAL_TIMEOUT em todo engine e ficou sem resposta. Ele recebe
# FORMAL_TIMEOUT_LONG (4800 s, dentro dos 120 minutos do job); as outras
# provas ficam com FORMAL_TIMEOUT.
LONG_TAGS = " safety_a_program "
# (configuração, cenário, profundidade, nome, expressão do sed): cada
# defeito tem de fazer a prova de segurança do seu cenário falhar. Os
# dos comandos do chip, do protocolo e dos dados rodam na configuração
# A; os do número de clocks de uma fase rodam na B.
MUTANTS = (
    (
        "A",
        "ERASE",
        "50",
        "unlock_wrong",
        "s/addr_o := UNLOCK_B;/addr_o := UNLOCK_A;/",
    ),
    (
        "A",
        "PROGRAM",
        "80",
        "program_cmd_wrong",
        's/data_o := x"A0";/data_o := x"A1";/',
    ),
    (
        "A",
        "ERASE",
        "50",
        "erase_cmd_wrong",
        's/data_o := x"80";/data_o := x"81";/',
    ),
    (
        "A",
        "ERASE",
        "50",
        "sector_cmd_wrong",
        's/data_o := x"30";/data_o := x"31";/',
    ),
    (
        "A",
        "ERASE",
        "50",
        "sector_unaligned",
        "s/sec_off := off(WINDOW_BITS - 1 downto SECTOR_BITS) \\& (SECTOR_BIT"
        "S - 1 downto 0 => '0');/sec_off := off;/",
    ),
    (
        "A",
        "PROGRAM",
        "80",
        "ff_not_skipped",
        's/if byte_dat = x"FF" then/if byte_dat = x"FE" then/',
    ),
    (
        "A",
        "CMD",
        "26",
        "window_ignored",
        "s/if cmd_out or prot(sec) = '1' then/if prot(sec) = '1' then/",
    ),
    (
        "A",
        "CMD",
        "26",
        "protection_ignored",
        "s/if cmd_out or prot(sec) = '1' then/if cmd_out then/",
    ),
    (
        "A",
        "CMD",
        "26",
        "latch_ignored",
        "s/(i_cmd_op = CMD_ERASE or i_cmd_op = CMD_PROGRAM) and wel = '1' the"
        "n/(i_cmd_op = CMD_ERASE or i_cmd_op = CMD_PROGRAM) then/",
    ),
    (
        "A",
        "ERASE",
        "50",
        "ry_not_awaited",
        "s/if ry_s(0) = '1' then/if ry_s(0) = '1' or true then/",
    ),
    (
        "A",
        "CMD",
        "26",
        "hardware_protect",
        "s/o_fl_wp_n     <= '1';/o_fl_wp_n     <= '0';/",
    ),
    (
        "A",
        "READ",
        "48",
        "read_stride_two",
        "s/addr_q <= addr_q + 1;/addr_q <= addr_q + 2;/",
    ),
    (
        "A",
        "READ",
        "48",
        "line_unaligned",
        "s/rd_addr := unsigned(i_addr(i_addr'high downto 4))"
        ' \\& "0000";/rd_addr := '
        "unsigned(i_addr);/",
    ),
    (
        "A",
        "ERASE",
        "50",
        "region_one_short",
        "s/last_q  <= first_a + to_unsigned(region - 1, ADDR_BITS);/last_q  <"
        "= first_a + to_unsigned(region - 2, ADDR_BITS);/",
    ),
    (
        "A",
        "READ",
        "48",
        "data_bus_in_read",
        "/oe_n_q  <= '0';/{n;s/dq_oe_q <= '0';/dq_oe_q <= '1';/}",
    ),
    (
        "A",
        "ERASE",
        "50",
        "oe_with_we",
        "s/we_n_q <= '0';/we_n_q <= '0'; oe_n_q <= '0';/",
    ),
    (
        "B",
        "ERASE",
        "60",
        "we_width_wp_only",
        "s/max_natural(t_wp_ns, max_natural(t_ah_ns, t_ds_ns))/t_wp_ns/",
    ),
    (
        "B",
        "ERASE",
        "60",
        "we_high_wc_only",
        "s/N_WH    : positive := max_natural(cycles_of(t_wph_ns, clk_period_n"
        "s, margin_ns),/N_WH    : positive := max_natural(1,/",
    ),
    (
        "B",
        "ERASE",
        "60",
        "busy_not_waited",
        "s/cycles_of(t_busy_ns, clk_period_ns, margin_ns) + 3/cycles_of(t_bus"
        "y_ns, clk_period_ns, margin_ns)/",
    ),
    (
        "B",
        "READ",
        "60",
        "page_uses_random",
        "s/N_NEXT  : positive := cycles_of(t_pacc_ns/N_NEXT  : positive := cy"
        "cles_of(t_acc_ns/",
    ),
    (
        "B",
        "READ",
        "60",
        "first_uses_page",
        "s/N_FIRST : positive := cycles_of(t_acc_ns/N_FIRST : positive := cyc"
        "les_of(t_pacc_ns/",
    ),
    (
        "B",
        "CMD",
        "26",
        "reset_pulse_short",
        "s/N_RP    : positive := cycles_of(t_rp_ns/N_RP    : positive := cycl"
        "es_of(t_rh_ns/",
    ),
)
# (configuração, cenário, profundidade, com cover): uma prova por
# cenário, cada uma funda o bastante para alcançar o fim da operação. A
# configuração B não tem o cenário de programação (fundo demais).
PROOFS = (
    ("a", "PROGRAM", 80, True),
    ("a", "ERASE", 50, True),
    ("a", "READ", 48, True),
    ("a", "CMD", 26, True),
    ("b", "ERASE", 60, True),
    ("b", "READ", 60, True),
    ("b", "CMD", 26, False),
)
# Cenários conferidos, na ordem do relatório.
SCENARIOS = ("program", "erase", "read", "cmd")


def netlist(vhdl: Path, name: str, config: str = "A") -> None:
    """Gera o netlist e uma cópia que expõe os registradores."""
    work = BLOCK.out / f"work_{name}"
    work.mkdir(parents=True, exist_ok=True)
    flags = [
        f"-{key}={value}"
        for key, value in zip(TIMES, CONFIG_TIMES[config], strict=True)
    ]
    base = ["--std=08", f"--workdir={work}"]
    sync = common.formal_vhdl(SYNCHRONIZER, f"synchronizer_{name}")
    sources = [
        ROOT / "src/common/src/utils_pkg.vhd",
        ROOT / "src/common/src/config_pkg.vhd",
        sync,
        ROOT / "src/latency/SoC/latency_counter.vhd",
        ROOT / "src/ROM/SoC/chip_timing_pkg.vhd",
        vhdl,
    ]
    common.ghdl_run(["-a", *base, *map(str, sources)])
    common.ghdl_run(
        [
            "--synth",
            *base,
            "--out=verilog",
            *GENERICS,
            *flags,
            "nor_flash_ctrl",
        ],
        BLOCK.out / f"{name}.v",
    )
    debug = BLOCK.out / f"{name}_dbg.v"
    debug.write_bytes((BLOCK.out / f"{name}.v").read_bytes())
    common.expose(debug, ["wel", "prot:1", "is_erase", "st:3", "ry_s"])
    if "dbg_prot" not in debug.read_text(encoding="utf-8"):
        raise common.FormalError(
            "the netlist has no register named prot: "
            "the exposure did not apply"
        )


def start_proofs() -> None:
    """Inicia as provas de segurança e de cover de cada cenário."""
    for config, scenario, depth, with_cover in PROOFS:
        defines = ("-DCFG_B " if config == "b" else "") + f"-DSC_{scenario}"
        tag = f"{config}_{scenario.lower()}"
        BLOCK.start_prove(
            f"{config}_dbg.v", "bmc", str(depth), defines, f"safety_{tag}"
        )
        if with_cover:
            BLOCK.start_prove(
                f"{config}_dbg.v",
                "cover",
                str(depth),
                f"{defines} -DCOVER",
                f"cover_{tag}",
            )


def start_mutants() -> None:
    """Inicia os mutantes, cada um na sua configuração."""
    for config, scenario, depth, name, expression in MUTANTS:
        defines = f"{'-DCFG_B' if config == 'B' else ''} -DSC_{scenario}"

        def netlist_of(vhdl: Path, tag: str, cfg: str = config) -> None:
            netlist(vhdl, tag, cfg)

        BLOCK.mutant(
            common.Mutant(name, expression, str(depth), defines), netlist_of
        )


def check_results() -> None:
    """Confere cada veredito, na ordem do relatório."""
    for scenario in SCENARIOS:
        BLOCK.check(
            f"configuration A, scenario {scenario}: pins, phases, command "
            "sequence, data, completion, read and commands (bounded)",
            "PASS",
            f"safety_a_{scenario}",
        )
        BLOCK.check(
            f"configuration A, scenario {scenario}: cover",
            "PASS",
            f"cover_a_{scenario}",
        )
    for scenario in ("erase", "read"):
        BLOCK.check(
            f"configuration B (other phase lengths), scenario {scenario}: "
            "the same properties (bounded)",
            "PASS",
            f"safety_b_{scenario}",
        )
        BLOCK.check(
            f"configuration B, scenario {scenario}: cover",
            "PASS",
            f"cover_b_{scenario}",
        )
    BLOCK.check(
        "configuration B, scenario cmd: the same properties (bounded)",
        "PASS",
        "safety_b_cmd",
    )
    for _config, _scenario, _depth, name, _expression in MUTANTS:
        BLOCK.check(f"mutant {name} is caught", "FAIL", f"mut_{name}")


def start_all() -> None:
    """Começa as provas e os mutantes do controlador NOR."""
    start_proofs()
    start_mutants()


def main() -> int:
    """Roda o bloco inteiro e devolve o código de saída."""
    common.leave_virtualenv()
    os.environ["FORMAL_TIMEOUT"] = os.environ.get("FORMAL_TIMEOUT") or "1500"
    os.environ["FORMAL_TIMEOUT_LONG"] = (
        os.environ.get("FORMAL_TIMEOUT_LONG") or "4800"
    )
    BLOCK.setup(BITWUZLA_SLOW, LONG_TAGS)
    print("nor_flash_ctrl")

    def build() -> None:
        netlist(SRC, "a", "A")
        netlist(SRC, "b", "B")

    return common.run_block(BLOCK, build, start_all, check_results)


if __name__ == "__main__":
    sys.exit(main())
