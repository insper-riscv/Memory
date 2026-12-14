"""Verificação formal do decodificador de faixas de memória.

Veja docs/pt-br/formal/formal.md. Precisa de ghdl, yosys, sby e do
solver do engine (FORMAL_ENGINE), todos na imagem de ferramentas do
insper-riscv/Infra. Roda da raiz do repositório::

    uv run --no-project python -m formal.mem_range_decoder.run

As provas rodam lado a lado (veja formal/common.py).
"""

import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from formal import common

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src/cache/SoC/mem_range_decoder.vhd"
BLOCK = common.Block(
    "mem_range_decoder",
    SRC,
    ROOT / "formal/mem_range_decoder/props.sv",
    ROOT / "build/formal_mem_range_decoder",
)
MUTANT_DEPTH = "12"


@dataclass(frozen=True)
class Variant:
    """Faixas da prova: quais escravos atrasam e se há buracos."""

    late: str = "(false, false, true)"
    outside: str = "false"
    bases: str = "(0 => -1)"
    wait: str = "0"
    extra: tuple[str, ...] = ()


# Com a variante flash só o último escravo é atrasado; com ram os três
# são, e late_outside vale true, como diante da memória de dados. Com
# holes as faixas da flash ficam soltas, fora de ordem e com buracos
# entre elas, e ram_holes faz o mesmo com a ram. Com espera há o
# registrador que a conta; sem ela, a síntese não o cria.
VARIANTS = {
    "flash": Variant(),
    "ram": Variant(late="(true, true, true)", outside="true"),
    "holes": Variant(bases="(4, 256, 128)", wait="3", extra=("waited_q:3",)),
    "ram_holes": Variant(
        late="(true, true, true)",
        outside="true",
        bases="(4, 256, 128)",
        wait="3",
        extra=("waited_q:3",),
    ),
}
# (variante, defines, nome, expressão do sed): cada defeito tem de fazer
# a prova de segurança falhar.
MUTANTS = (
    (
        "flash",
        "",
        "selection_follows_addr",
        "s/sel <= sel_q when busy_q = '1' else hit;/sel <= hit;/",
    ),
    (
        "flash",
        "",
        "end_inclusive",
        "s/kib < start_kib(i) + SIZES(i)/kib <= start_kib(i) + SIZES(i)/",
    ),
    (
        "flash",
        "",
        "outside_hangs",
        "s/(sel_q = NONE or (sel_q and i_s_ready) \\/= NONE)/(sel_q and i_s_r"
        "eady) \\/= NONE/",
    ),
    (
        "flash",
        "",
        "ready_from_any_slave",
        "s/(sel_q and i_s_ready) \\/= NONE/i_s_ready \\/= NONE/",
    ),
    (
        "flash",
        "",
        "advance_to_all",
        "s/o_s_advance <= sel_q when/o_s_advance <= (others => '1') when/",
    ),
    ("flash", "", "late_shown_early", "s/and (sel_q and LATE_BITS) = NONE$//"),
    (
        "flash",
        "",
        "data_follows_addr",
        "s/rd_sel   <= sel_q when show_now = '1' else rd_q;/rd_sel   <= hit;/",
    ),
    ("flash", "", "last_not_kept", "s/rd_q <= sel_q;/null;/"),
    (
        "flash",
        "",
        "alias_not_ignored",
        "s/kib <= resize(shift_right(unsigned(i_addr), 10), window_bits - 10)"
        ";/kib <= resize(shift_right(unsigned(i_addr), 10), window_bits - 10)"
        " when i_addr(31 downto 26) = \"000000\" else (others => '1');/",
    ),
    (
        "flash",
        "",
        "write_to_all",
        "s/o_s_wren    <= sel when i_wren = '1' else NONE;/o_s_wren <= (other"
        "s => i_wren);/",
    ),
    (
        "flash",
        "",
        "write_updates_data",
        "s/if write_q = '0' then/if write_q = write_q then/",
    ),
    (
        "flash",
        "",
        "write_shown_early",
        "s/ready = '1' and write_q = '0' and/ready = '1' and/",
    ),
    (
        "flash",
        "",
        "write_hangs",
        "s/elsif i_rden = '1' or i_wren = '1' then/elsif i_rden = '1' then/",
    ),
    (
        "flash",
        "",
        "write_kind_follows",
        "s/if busy_q = '0' then/if true then/",
    ),
    (
        "ram",
        "-DRAM",
        "outside_shown_early",
        "s/and not (late_outside and sel_q = NONE) else/else/",
    ),
    (
        "holes",
        "-DHOLES",
        "bases_shifted",
        "s/v_start := BASES(i);/v_start := BASES(i) + 1;/",
    ),
    (
        "holes",
        "-DHOLES",
        "hole_answers_early",
        "s/(waited_q = hole_wait or sel_q \\/= NONE)/(waited_q <= hole_wait o"
        "r sel_q \\/= NONE)/",
    ),
)
# (variante da prova, nome do netlist, defines, sufixo da tag).
PROOFS = (
    ("flash", "decoder", "", ""),
    ("ram", "ram", "-DRAM ", "_ram"),
    ("holes", "holes", "-DHOLES ", "_holes"),
    ("ram_holes", "ram_holes", "-DRAM -DHOLES ", "_ram_holes"),
)


def substitutions(variant: Variant) -> list[str]:
    """Expressões do sed que trocam os defaults dos generics."""
    return [
        "s/slaves      : positive               := 2;/"
        "slaves      : positive               := 3;/",
        "s/bases_kib   : integer_vector         := (0 => -1);/"
        f"bases_kib   : integer_vector         := {variant.bases};/",
        "s/hole_wait   : natural range 0 to 15  := 0;/"
        f"hole_wait   : natural range 0 to 15  := {variant.wait};/",
        "s/size_kib    : integer_vector         := (1024, 1024);/"
        "size_kib    : integer_vector         := (64, 128, 4);/",
        "s/late_rdata  : boolean_vector         := (false, false);/"
        f"late_rdata  : boolean_vector         := {variant.late};/",
        "s/late_outside : boolean               := false/"
        f"late_outside : boolean               := {variant.outside}/",
    ]


def replaced_defaults(text: str, variant: Variant) -> bool:
    """Confere que os defaults dos generics foram trocados."""
    markers = (
        "positive               := 3;",
        "(64, 128, 4)",
        f":= {variant.late};",
        f"late_outside : boolean               := {variant.outside}",
    )
    count = sum(any(m in line for m in markers) for line in text.split("\n"))
    return (
        count == len(markers)
        and f"bases_kib   : integer_vector         := {variant.bases};" in text
        and f"hole_wait   : natural range 0 to 15  := {variant.wait};" in text
    )


def netlist(vhdl: Path, name: str, variant_name: str) -> None:
    """Gera o netlist do decodificador e uma cópia que expõe registros.

    O decodificador sai com as faixas da prova (três escravos, como
    defaults dos generics).
    """
    variant = VARIANTS[variant_name]
    work = BLOCK.out / f"work_{name}"
    work.mkdir(parents=True, exist_ok=True)
    expressions = [
        arg
        for expression in substitutions(variant)
        for arg in ("-e", expression)
    ]
    with (work / "dut.vhd").open("wb") as handle:
        subprocess.run(
            ["sed", *expressions, str(vhdl)], stdout=handle, check=True
        )
    text = (work / "dut.vhd").read_text(encoding="utf-8")
    if not replaced_defaults(text, variant):
        raise common.FormalError(
            "the defaults of the generics were not replaced"
        )
    base = ["--std=08", f"--workdir={work}"]
    sources = [
        ROOT / "src/common/src/utils_pkg.vhd",
        ROOT / "src/common/src/config_pkg.vhd",
        work / "dut.vhd",
    ]
    common.ghdl_run(["-a", *base, *map(str, sources)])
    common.ghdl_run(
        ["--synth", *base, "--out=verilog", "mem_range_decoder"],
        BLOCK.out / f"{name}.v",
    )
    debug = BLOCK.out / f"{name}_dbg.v"
    debug.write_bytes((BLOCK.out / f"{name}.v").read_bytes())
    common.expose(
        debug, ["busy_q", "sel_q:2", "rd_q:2", "write_q", *variant.extra]
    )
    if "assign dbg_busy_q = busy_q;" not in debug.read_text(encoding="utf-8"):
        raise common.FormalError(
            "the netlist has no register named busy_q: "
            "the exposure did not apply"
        )


def start_proofs() -> None:
    """Segurança e cover de cada variante das faixas."""
    for _variant, name, defines, suffix in PROOFS:
        BLOCK.start_prove(
            f"{name}_dbg.v", "prove", "6", defines.strip(), f"safety{suffix}"
        )
        BLOCK.start_prove(
            f"{name}_dbg.v",
            "cover",
            "24",
            f"{defines}-DCOVER",
            f"cover{suffix}",
        )


def start_mutants() -> None:
    """Inicia os mutantes, cada um na variante das suas faixas."""
    for variant, defines, name, expression in MUTANTS:

        def netlist_of(vhdl: Path, tag: str, which: str = variant) -> None:
            netlist(vhdl, tag, which)

        BLOCK.mutant(
            common.Mutant(name, expression, MUTANT_DEPTH, defines), netlist_of
        )


def check_results() -> None:
    """Confere cada veredito, na ordem do relatório."""
    BLOCK.check("safety, unbounded (k-induction)", "PASS", "safety")
    BLOCK.check("cover: every situation is reachable", "PASS", "cover")
    BLOCK.check("safety of the RAM configuration", "PASS", "safety_ram")
    BLOCK.check("cover of the RAM configuration", "PASS", "cover_ram")
    BLOCK.check("safety with loose ranges and holes", "PASS", "safety_holes")
    BLOCK.check("cover with loose ranges and holes", "PASS", "cover_holes")
    BLOCK.check(
        "safety of the RAM configuration, holes", "PASS", "safety_ram_holes"
    )
    BLOCK.check(
        "cover of the RAM configuration, holes", "PASS", "cover_ram_holes"
    )
    for _variant, _defines, name, _expression in MUTANTS:
        BLOCK.check(f"mutant {name} is caught", "FAIL", f"mut_{name}")


def start_all() -> None:
    """Começa as provas e os mutantes da decodificação de faixas."""
    start_proofs()
    start_mutants()


def main() -> int:
    """Roda o bloco inteiro e devolve o código de saída."""
    common.leave_virtualenv()
    BLOCK.setup()
    print("mem_range_decoder")

    def build() -> None:
        for variant, name, _defines, _suffix in PROOFS:
            netlist(SRC, name, variant)

    return common.run_block(BLOCK, build, start_all, check_results)


if __name__ == "__main__":
    sys.exit(main())
