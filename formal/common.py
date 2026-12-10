#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.14"
# dependencies = []
# ///
"""Infraestrutura comum das provas formais com o SymbiYosys.

Os scripts ``formal/*/run.sh`` carregam ``formal/common.sh``, que chama
os subcomandos deste arquivo; os ``run.py`` o importam. O contexto de
cada chamada vem de variáveis de ambiente (``FORMAL_ENGINE``,
``FORMAL_OUT``, ``FORMAL_BLOCK``, ``FORMAL_PROPS``,
``FORMAL_BITWUZLA_SLOW`` e ``FORMAL_LONG_TAGS``), e o estado entre as
chamadas fica em arquivos do diretório de saída (``<tag>.res``,
``<tag>.info`` e ``results.jsonl``), que o ``formal/aggregate.py`` lê.

Um aviso do GHDL, do Yosys ou do SymbiYosys é um erro: a causa se
corrige no código ou nas propriedades, e nunca com uma opção que
esconda o aviso.

Subcomandos::

    common.py prove NETLIST MODO PROFUNDIDADE DEFINES TAG
    common.py expect ROTULO ESPERADO TAG
    common.py expose ARQUIVO SINAL[:BIT_ALTO]...
    common.py formal-vhdl VHDL NOME
    common.py ghdl-run ARGUMENTOS_DO_GHDL...
    common.py warnings-in LOG [ROTULO]
"""

import atexit
import contextlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import NoReturn

ENGINES = ("yices", "bitwuzla", "abc-bmc3")
SBY_PASS = 0
SBY_FAIL = 2
SBY_TIMEOUT = 124
SBY_NOT_FOUND = 127
LABEL_WIDTH = 52
MAX_JOBS = 8
SLOT_WAIT_S = 0.5
FIRST_LINE_WIDTH = 200

# As únicas notas aceitas, e só no engine abc-bmc3: as três mensagens do
# ABC sobre o clock sem driver do módulo de propriedades, os bits sem
# driver e as saídas lidas como restrições.
ABC_NOTES = re.compile(
    r"aig: Warning: Treating undriven bit props\.\\clk like \$anyseq\.$"
    r"|aig: Warning: Treating a total of [0-9]+ undriven bits in props "
    r"like \$anyseq\.$"
    r"|engine_0: Warning: The last ([0-9]+ outputs are|output is) "
    r"interpreted as (a )?constraints?\.$"
)
# Um diagnóstico é a palavra "warning" ou "warnings", em qualquer
# caixa e
# inteira. Um nome que só a contém (no_warnings.sv) não casa, e o resumo
# do Yosys com contagem zero informa que não há aviso.
WARNING_WORD = re.compile(r"(^|[^a-z0-9_./-])warnings?($|[^a-z0-9_./-])")
WARNING_SUMMARY = "warnings: 0 unique messages, 0 total"
GHDL_NOTE = ":note: found RAM"
CARET_LINE = re.compile(r"^[ \t]*\^")
END_WITH_SEMICOLON = re.compile(r";[ \t]*$")
ALTERA_ATTRIBUTE = re.compile(r"^[ \t]*attribute[ \t]+altera_attribute")
MODULE_END = re.compile(r"\);[ \t]*$")


REPO = Path(__file__).resolve().parents[1]
UTILS = REPO / "src/common/src/utils_pkg.vhd"
CONFIG = REPO / "src/common/src/config_pkg.vhd"
CACHE_PKG = REPO / "src/cache/SoC/cache_pkg.vhd"


def windows() -> list[str]:
    """Larguras da janela de tag (FORMAL_WINDOWS; padrão "26 27")."""
    return (os.environ.get("FORMAL_WINDOWS") or "26 27").split()


def per_window(rows: Sequence[Sequence[str]]) -> list[tuple[str, ...]]:
    """Repete cada linha de provas para cada largura da janela."""
    return [
        tuple(field.format(w=w) for field in row)
        for w in windows()
        for row in rows
    ]


def leave_virtualenv() -> None:
    """Tira o ambiente do `uv run` do PATH das ferramentas externas.

    O sby e o yosys usam o `python3` do sistema, com as dependências
    deles; o `python3` do ambiente temporário do uv não as tem.
    """
    if sys.prefix == sys.base_prefix:
        return
    venv_bin = str(Path(sys.prefix) / "bin")
    entries = os.environ.get("PATH", "").split(os.pathsep)
    kept = [entry for entry in entries if entry != venv_bin]
    os.environ["PATH"] = os.pathsep.join(kept)
    os.environ.pop("VIRTUAL_ENV", None)


def engine() -> str:
    """Devolve o engine das provas, escolhido por FORMAL_ENGINE."""
    return os.environ.get("FORMAL_ENGINE", "bitwuzla")


def split_lines(text: str) -> list[str]:
    """Separa o texto em linhas, sem a quebra final."""
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    return lines


def read_lines(path: Path) -> list[str]:
    """Lê as linhas de um arquivo, preservando bytes não UTF-8."""
    return split_lines(
        path.read_bytes().decode("utf-8", errors="surrogateescape")
    )


def write_lines(path: Path, lines: Sequence[str]) -> None:
    """Grava as linhas, cada uma terminada em quebra de linha."""
    text = "".join(f"{line}\n" for line in lines)
    path.write_bytes(text.encode("utf-8", errors="surrogateescape"))


def emit(stream: int, text: str) -> None:
    """Escreve texto bruto em stdout (1) ou stderr (2)."""
    data = text.encode("utf-8", errors="surrogateescape")
    target = sys.stdout if stream == 1 else sys.stderr
    target.flush()
    target.buffer.write(data)
    target.buffer.flush()


def is_warning(line: str, abc_notes_ok: bool) -> bool:
    """Diz se a linha de um log é um aviso que conta como erro."""
    lowered = line.lower()
    if not WARNING_WORD.search(lowered) or WARNING_SUMMARY in lowered:
        return False
    return not (abc_notes_ok and ABC_NOTES.search(line))


def warnings_in(log: Path, label: str | None = None) -> list[str]:
    """Lista os avisos de um log como ``rótulo:linha: texto``.

    O rótulo é o próprio caminho do log por padrão. Só o log do engine
    abc-bmc3, e nunca a saída do GHDL, pode trazer as notas do ABC.
    """
    name = str(log) if label is None else label
    abc_notes_ok = engine() == "abc-bmc3" and label != "ghdl"
    return [
        f"{name}:{number}: {line}"
        for number, line in enumerate(read_lines(log), start=1)
        if is_warning(line, abc_notes_ok)
    ]


def sby_script(netlist: str, mode: str, depth: str, defines: str) -> str:
    """Monta o arquivo ``.sby`` de uma prova."""
    props = os.environ["FORMAL_PROPS"]
    abc = engine() == "abc-bmc3"
    lines = ["[options]", f"mode {mode}", f"depth {depth}"]
    if abc:
        lines += ["aigsmt none", "[engines]", "abc bmc3"]
    else:
        lines += ["[engines]", f"smtbmc {engine()}"]
    lines += [
        "[script]",
        f"read_verilog -formal -sv {defines} {netlist} {props}",
        "prep -top props",
        "memory_map",
    ]
    if abc:
        lines += ["techmap", "opt -fast", "setundef -anyseq"]
    lines += ["[files]", netlist, props]
    return "".join(f"{line}\n" for line in lines)


def skip_reason(mode: str, tag: str) -> str | None:
    """Diz por que o engine não roda a prova, se for o caso."""
    if engine() == "abc-bmc3" and mode != "bmc":
        return f"abc-bmc3 runs only bounded checks, not mode {mode}"
    slow = os.environ.get("FORMAL_BITWUZLA_SLOW", "")
    if engine() == "bitwuzla" and f" {tag} " in slow:
        return "bitwuzla does not close this proof within FORMAL_TIMEOUT"
    return None


def time_limit(tag: str) -> str:
    """Devolve o limite de tempo da prova, em segundos."""
    limit = os.environ.get("FORMAL_TIMEOUT", "600")
    if f" {tag} " in os.environ.get("FORMAL_LONG_TAGS", ""):
        limit = os.environ.get("FORMAL_TIMEOUT_LONG") or limit
    return limit


def run_sby(tag: str, limit: str) -> int:
    """Roda o sby com limite de tempo e devolve o código de saída."""
    with Path(f"{tag}.log").open("wb") as log:
        try:
            return subprocess.run(
                ["timeout", limit, "sby", "-f", f"{tag}.sby"],
                stdout=log,
                stderr=subprocess.STDOUT,
                check=False,
            ).returncode
        except FileNotFoundError:
            return SBY_NOT_FOUND


def verdict_text(code: int, limit: str, tag: str) -> str:
    """Traduz o código de saída do sby no veredito de ``.res``."""
    if code == SBY_PASS:
        return "PASS"
    if code == SBY_FAIL:
        return "FAIL"
    if code == SBY_TIMEOUT:
        return (
            f"SKIP the engine did not finish within FORMAL_TIMEOUT ({limit} s)"
        )
    return f"ERROR sby exited with code {code}, not a verdict (see {tag}.log)"


def prove(netlist: str, mode: str, depth: str, defines: str, tag: str) -> None:
    """Roda o sby e grava ``<tag>.res`` e ``<tag>.info``."""
    reason = skip_reason(mode, tag)
    if reason is not None:
        Path(f"{tag}.res").write_text(f"SKIP {reason}\n", encoding="utf-8")
        Path(f"{tag}.info").write_text("- 0.0\n", encoding="utf-8")
        return
    Path(f"{tag}.sby").write_text(
        sby_script(netlist, mode, depth, defines), encoding="utf-8"
    )
    limit = time_limit(tag)
    start = time.time()
    code = run_sby(tag, limit)
    seconds = time.time() - start
    label = f"{os.environ.get('FORMAL_OUT', '.')}/{tag}.log"
    found = warnings_in(Path(f"{tag}.log"), label)
    if found:
        # Um aviso é um erro, qualquer que tenha sido o veredito.
        emit(
            2,
            "formal: the log of the proof has warnings, which are "
            "errors:\n" + "\n".join(found) + "\n",
        )
        result = (
            "ERROR warning in the log of the proof, first at "
            + found[0][:FIRST_LINE_WIDTH]
        )
    else:
        result = verdict_text(code, limit, tag)
    temp = Path(f"{tag}.res.tmp")
    temp.write_text(result + "\n", encoding="utf-8")
    Path(f"{tag}.info").write_text(f"{code} {seconds:.1f}\n", encoding="utf-8")
    temp.replace(f"{tag}.res")


def json_text(text: str) -> str:
    """Escapa o texto como conteúdo de uma string JSON."""
    return text.replace("\\", "\\\\").replace('"', '\\"')


def read_info(tag: str) -> tuple[str, str]:
    """Lê o código de saída e os segundos de ``<tag>.info``."""
    try:
        text = (Path(os.environ["FORMAL_OUT"]) / f"{tag}.info").read_text(
            encoding="utf-8"
        )
    except OSError:
        return "-", "0.0"
    fields = text.split("\n", maxsplit=1)[0].split(maxsplit=1)
    code = fields[0] if fields else ""
    return code, fields[1] if len(fields) > 1 else ""


def record(
    tag: str, label: str, wanted: str, verdict: str, detail: str
) -> None:
    """Acrescenta uma linha a ``results.jsonl`` para o aggregate.py."""
    code, seconds = read_info(tag)
    row = (
        f'{{"engine":"{engine()}","block":"{os.environ["FORMAL_BLOCK"]}",'
        f'"tag":"{tag}","label":"{json_text(label)}","expected":"{wanted}",'
        f'"verdict":"{verdict}","rc":"{code}","seconds":{seconds},'
        f'"detail":"{json_text(detail)}"}}\n'
    )
    results = Path(os.environ["FORMAL_OUT"]) / "results.jsonl"
    with results.open("a", encoding="utf-8") as handle:
        handle.write(row)


def read_verdict(tag: str) -> str:
    """Lê o veredito gravado por ``prove``, sem as quebras do fim."""
    path = Path(os.environ["FORMAL_OUT"]) / f"{tag}.res"
    try:
        return path.read_text(encoding="utf-8").rstrip("\n")
    except OSError:
        return "ERROR no verdict was written"


def expect(label: str, wanted: str, tag: str) -> int:
    """Compara o veredito de ``prove`` com o esperado e o registra.

    Um ERROR nunca casa, nem com FAIL esperado, e um SKIP não é certo
    nem errado: o engine não deu resposta. Devolve 1 numa falha.
    """
    got = read_verdict(tag)
    low = wanted.lower()
    pad = f"{label:<{LABEL_WIDTH}}"
    if got.startswith("ERROR"):
        detail = got.removeprefix("ERROR ")
        print(f"  ERROR {pad} {detail}")
        record(tag, label, low, "error", detail)
        return 1
    if got.startswith("SKIP"):
        detail = got.removeprefix("SKIP ")
        print(f"  skip  {pad} {detail}")
        record(tag, label, low, "skip", detail)
        return 0
    if got == wanted:
        print(f"  ok    {pad} {got}")
        record(tag, label, low, low, "")
        return 0
    print(f"  WRONG {pad} wanted {wanted}, got {got}")
    record(tag, label, low, got.lower(), "")
    return 1


def drives(lines: Sequence[str], name: str) -> bool:
    """Diz se o último módulo declara ``name`` como reg ou wire."""
    found = False
    for line in lines:
        if line.startswith("module "):
            found = False
        fields = line.split()
        if (
            fields
            and fields[-1] == f"{name};"
            and any(field in ("reg", "wire") for field in fields[:-1])
        ):
            found = True
    return found


def expose(path: Path, signals: Sequence[str]) -> None:
    """Acrescenta os fios do último módulo como saídas ``dbg_<sinal>``.

    A lógica é a mesma; a prova enuncia seus invariantes sobre esses
    registradores. Um sinal que o netlist já não tem (o GHDL descarta o
    que ninguém lê) sai como 0, e nenhum fio é lido sem driver.
    """
    lines = read_lines(path)
    ports = ""
    assigns = ""
    for spec in signals:
        name = spec.split(":", maxsplit=1)[0]
        width = 1
        wire = ""
        if spec != name:
            high = int(spec.split(":", maxsplit=1)[1])
            wire = f"[{high}:0] "
            width = high + 1
        ports += f",\n   output {wire}dbg_{name}"
        source = name if drives(lines, name) else f"{width}'b0"
        assigns += f"  assign dbg_{name} = {source};\n"
    write_exposed(path, lines, ports, assigns)


def last_line(lines: Sequence[str], prefix: str) -> int:
    """Índice da última linha que começa com ``prefix``, ou -1."""
    return max(
        (n for n, ln in enumerate(lines) if ln.startswith(prefix)), default=-1
    )


def write_exposed(
    path: Path, lines: Sequence[str], ports: str, assigns: str
) -> None:
    """Grava o netlist com as portas e as atribuições inseridas."""
    first = last_line(lines, "module ")
    last = last_line(lines, "endmodule")
    done = False
    out: list[str] = []
    for number, line in enumerate(lines):
        text = line
        if number >= first and not done and MODULE_END.search(line):
            text = MODULE_END.sub(lambda _m: ports + ");", line, count=1)
            done = True
        if number == last and assigns:
            out.extend(assigns.rstrip("\n").split("\n"))
        out.append(text)
    temp = path.with_name(path.name + ".tmp")
    write_lines(temp, out)
    temp.replace(path)


def synchronizer_copy(synchronizer: Path, name: str) -> Path:
    """Copia o sincronizador sem o atributo, para este netlist."""
    return Path(formal_vhdl(synchronizer, f"synchronizer_{name}"))


def formal_vhdl(vhdl: Path, name: str) -> str:
    """Grava a cópia do VHDL sem o atributo ``altera_attribute``.

    O atributo diz à Quartus como posicionar um sincronizador e nada
    significa para o GHDL, que avisa que não o trata. A lógica é a
    mesma; devolve o caminho da cópia.
    """
    out: list[str] = []
    skipping = False
    for line in read_lines(vhdl):
        if skipping:
            skipping = not END_WITH_SEMICOLON.search(line)
            continue
        if ALTERA_ATTRIBUTE.match(line):
            skipping = not END_WITH_SEMICOLON.search(line)
            continue
        out.append(line)
    target = Path(os.environ["FORMAL_OUT"]) / f"{name}.vhd"
    write_lines(target, out)
    return str(target)


def drop_ram_notes(text: str) -> list[str]:
    """Tira as notas "found RAM" do GHDL, com fonte e cursor."""
    kept: list[str] = []
    skipping = False
    for line in split_lines(text) if text else []:
        if GHDL_NOTE in line:
            skipping = True
        elif skipping:
            skipping = not CARET_LINE.match(line)
        else:
            kept.append(line)
    return kept


def ghdl_run(arguments: Sequence[str], stdout: Path | None = None) -> int:
    """Roda o ghdl sem as notas informativas e trata aviso como erro.

    A saída padrão do ghdl vai para ``stdout`` quando ele é dado.
    """
    try:
        if stdout is None:
            done = subprocess.run(
                ["ghdl", *arguments], stderr=subprocess.PIPE, check=False
            )
        else:
            with stdout.open("wb") as target:
                done = subprocess.run(
                    ["ghdl", *arguments],
                    stdout=target,
                    stderr=subprocess.PIPE,
                    check=False,
                )
        code, raw = done.returncode, done.stderr
    except FileNotFoundError:
        code, raw = SBY_NOT_FOUND, b"ghdl: command not found\n"
    kept = drop_ram_notes(raw.decode("utf-8", errors="surrogateescape"))
    emit(2, "".join(f"{line}\n" for line in kept))
    with tempfile.TemporaryDirectory() as folder:
        log = Path(folder) / "ghdl.log"
        write_lines(log, kept)
        found = warnings_in(log, "ghdl")
    if found:
        emit(
            2,
            "formal: ghdl has warnings, which are errors (the file and "
            "line are in the text of each):\n" + "\n".join(found) + "\n",
        )
        return 1
    return code


class FormalError(Exception):
    """Falha de um bloco que interrompe só o passo em andamento."""


def job_limit() -> int:
    """Número de provas ao mesmo tempo, até 8."""
    jobs = int(os.environ.get("FORMAL_JOBS") or os.process_cpu_count() or 1)
    return min(jobs, MAX_JOBS)


def slots_folder() -> Path:
    """Diretório dos slots, dividido entre os blocos simultâneos."""
    current = os.environ.get("FORMAL_SLOTS")
    if current:
        return Path(current)
    folder = tempfile.mkdtemp()
    os.environ["FORMAL_SLOTS"] = folder
    atexit.register(shutil.rmtree, folder, ignore_errors=True)
    return Path(folder)


def acquire_slot() -> Path:
    """Espera um slot livre e o devolve; o mkdir é atômico."""
    folder = slots_folder()
    while True:
        for number in range(1, job_limit() + 1):
            slot = folder / str(number)
            try:
                slot.mkdir()
            except OSError:
                continue
            return slot
        time.sleep(SLOT_WAIT_S)


@dataclass(frozen=True)
class Mutant:
    """Um defeito do VHDL e a prova de segurança que tem de pegá-lo."""

    name: str
    expression: str
    depth: str
    defines: str = ""
    variant: str = ""


def fill_word_swapped(depth: str, defines: str = "") -> Mutant:
    """O defeito que troca as palavras 1 e 2 do preenchimento."""
    return Mutant(
        "fill_word_swapped",
        's/i_d_rdata_x(XLEN - 1 downto 0)[[:space:]]*when cnt = "01" '
        'else/i_d_rdata_x(2 * XLEN - 1 downto XLEN) when cnt = "01" '
        "else/",
        depth,
        defines,
    )


@dataclass
class Block:
    """Um bloco de provas: o contexto, os passos em paralelo e o fim."""

    name: str
    src: Path
    props: Path
    out: Path
    fail: bool = False
    threads: list[threading.Thread] = field(
        default_factory=list[threading.Thread]
    )

    def setup(self, bitwuzla_slow: str = "", long_tags: str = "") -> None:
        """Recria a pasta de saída, entra nela e fixa o contexto."""
        if engine() not in ENGINES:
            print(
                "FORMAL_ENGINE must be yices, bitwuzla or abc-bmc3, "
                f"not '{engine()}'",
                file=sys.stderr,
            )
            sys.exit(2)
        shutil.rmtree(self.out, ignore_errors=True)
        self.out.mkdir(parents=True)
        os.chdir(self.out)
        os.environ["FORMAL_OUT"] = str(self.out)
        os.environ["FORMAL_BLOCK"] = self.name
        os.environ["FORMAL_PROPS"] = str(self.props)
        os.environ["FORMAL_BITWUZLA_SLOW"] = bitwuzla_slow
        os.environ["FORMAL_LONG_TAGS"] = long_tags
        slots_folder()

    def start(self, function: Callable[..., None], *args: object) -> None:
        """Roda o passo em segundo plano quando houver um slot livre."""

        def job() -> None:
            slot = acquire_slot()
            try:
                function(*args)
            except FormalError as error:
                print(error)
            finally:
                # Como o `rmdir || true` do Bash: o slot pode já ter
                # sido liberado pelo protocolo dos scripts .sh.
                with contextlib.suppress(FileNotFoundError):
                    slot.rmdir()

        thread = threading.Thread(target=job)
        thread.start()
        self.threads.append(thread)

    def start_prove(self, *args: str) -> None:
        """Inicia uma prova com os argumentos de ``prove``."""
        self.start(prove, *args)

    def wait(self) -> None:
        """Espera todos os passos iniciados."""
        for thread in self.threads:
            thread.join()
        self.threads.clear()

    def check(self, label: str, wanted: str, tag: str) -> None:
        """Confere o veredito de uma prova; uma falha marca o bloco."""
        if expect(label, wanted, tag):
            self.fail = True

    def mutant(
        self,
        mutant: Mutant,
        netlist: Callable[[Path, str], None],
        suffix: str = "_dbg.v",
        source: Path | None = None,
    ) -> None:
        """Inicia a prova de segurança sobre um VHDL com um defeito."""
        self.start(self.mutant_run, mutant, netlist, suffix, source)

    def mutant_run(
        self,
        mutant: Mutant,
        netlist: Callable[[Path, str], None],
        suffix: str = "_dbg.v",
        source: Path | None = None,
    ) -> None:
        """Aplica o defeito com o sed e prova o netlist resultante.

        O defeito entra em ``source`` (o VHDL do bloco, por padrão); o
        netlist que a prova lê é ``mut_<nome><suffix>``.
        """
        original = source or self.src
        tag = f"mut_{mutant.name}"
        target = self.out / f"{tag}.vhd"
        with target.open("wb") as handle:
            subprocess.run(
                ["sed", mutant.expression, str(original)],
                stdout=handle,
                check=True,
            )
        if target.read_bytes() == original.read_bytes():
            (self.out / f"{tag}.res").write_text(
                "ERROR the edit of the mutant did not change the file\n",
                encoding="utf-8",
            )
            return
        netlist(target, tag)
        prove(f"{tag}{suffix}", "bmc", mutant.depth, mutant.defines, tag)

    def finish(self) -> int:
        """Imprime o resumo do bloco e devolve o código de saída."""
        if not self.fail:
            print(f"formal {self.name}: all expectations met")
            return 0
        print(f"formal {self.name}: FAILED (logs in build/{self.out.name})")
        return 1


@dataclass(frozen=True)
class Netlist:
    """Um netlist Verilog a gerar com o GHDL.

    ``sources`` são os VHDL, na ordem de análise. Com ``exposed``, o
    netlist ganha uma cópia ``<nome>_dbg.v`` com esses fios como
    saídas; ``marker`` é o texto que ela tem de conter e a mensagem do
    erro se faltar.
    """

    name: str
    top: str
    sources: Sequence[Path]
    generics: Sequence[str] = ()
    exposed: Sequence[str] | None = None
    marker: tuple[str, str] | None = None


def synthesize(out: Path, spec: Netlist) -> None:
    """Gera o netlist ``<nome>.v`` e, se pedido, o ``<nome>_dbg.v``."""
    work = out / f"work_{spec.name}"
    work.mkdir(parents=True, exist_ok=True)
    base = ["--std=08", f"--workdir={work}"]
    if ghdl_run(["-a", *base, *map(str, spec.sources)]):
        raise FormalError("ghdl failed to analyze the sources")
    netlist = out / f"{spec.name}.v"
    synth = ["--synth", *base, "--out=verilog", *spec.generics, spec.top]
    if ghdl_run(synth, netlist):
        raise FormalError("ghdl failed to synthesize the netlist")
    if spec.exposed is None:
        return
    debug = out / f"{spec.name}_dbg.v"
    debug.write_bytes(netlist.read_bytes())
    expose(debug, spec.exposed)
    if spec.marker and spec.marker[0] not in debug.read_text(encoding="utf-8"):
        raise FormalError(spec.marker[1])


@dataclass(frozen=True)
class Tuning:
    """O que um bloco ajusta além das provas: sufixo, fonte e tempos.

    ``mutant_suffix`` e ``mutant_source`` dizem onde está o netlist de
    cada mutante; ``bitwuzla_slow`` e ``long_tags`` são as listas de
    provas que o ``Block.setup`` recebe, e ``timeout`` é o tempo de uma
    prova em segundos.
    """

    mutant_suffix: str = "_dbg.v"
    mutant_source: Callable[[str], Path] | None = None
    bitwuzla_slow: str = ""
    long_tags: str = ""
    timeout: str = ""


TUNING_DEFAULT = Tuning()


@dataclass(frozen=True)
class Plan:
    """O que um bloco prova: netlists, provas, mutantes e vereditos.

    ``proofs`` são os argumentos de ``prove``; cada grupo de
    ``mutants`` começa junto e é esperado antes do seguinte;
    ``expectations`` são os argumentos de ``Block.check``, na ordem do
    relatório.
    """

    block: Block
    netlists: Callable[[], None]
    mutant_netlist: Callable[[Path, str, str], None]
    proofs: Sequence[Sequence[str]]
    mutants: Sequence[Sequence[Mutant]]
    expectations: Sequence[Sequence[str]]
    tuning: Tuning = TUNING_DEFAULT


def plain(
    netlist: Callable[[Path, str], None],
) -> Callable[[Path, str, str], None]:
    """Adapta o netlist de um bloco sem variantes ao ``Plan``."""

    def adapter(vhdl: Path, tag: str, _variant: str) -> None:
        netlist(vhdl, tag)

    return adapter


def start_mutants(plan: Plan, group: Sequence[Mutant]) -> None:
    """Inicia os mutantes do grupo, cada um na sua variante."""
    for mutant in group:

        def netlist(
            vhdl: Path, tag: str, variant: str = mutant.variant
        ) -> None:
            plan.mutant_netlist(vhdl, tag, variant)

        make_source = plan.tuning.mutant_source
        source = make_source(mutant.variant) if make_source else None
        plan.block.mutant(mutant, netlist, plan.tuning.mutant_suffix, source)


def run_plan(plan: Plan) -> int:
    """Roda o bloco inteiro e devolve o código de saída."""
    leave_virtualenv()
    if plan.tuning.timeout:
        os.environ["FORMAL_TIMEOUT"] = (
            os.environ.get("FORMAL_TIMEOUT") or plan.tuning.timeout
        )
    block = plan.block
    block.setup(plan.tuning.bitwuzla_slow, plan.tuning.long_tags)
    print(block.name)
    try:
        plan.netlists()
    except FormalError as error:
        print(error)
        return 1
    for proof in plan.proofs:
        block.start_prove(*proof)
    for group in plan.mutants:
        start_mutants(plan, group)
        block.wait()
    block.wait()
    for expectation in plan.expectations:
        block.check(*expectation)
    return block.finish()


def window_plan(
    block: Block,
    netlists: Callable[[], None],
    netlist: Callable[[Path, str], None],
    tables: tuple[
        Sequence[Sequence[str]],
        Sequence[Sequence[Mutant]],
        Sequence[Sequence[str]],
        Sequence[Sequence[str]],
    ],
) -> Plan:
    """Monta o plano de um bloco cujas provas se repetem por janela.

    As ``tables`` são as provas, os mutantes, as expectativas de cada
    janela e as dos mutantes, que não dependem dela.
    """
    proofs, mutants, expectations, mutant_expectations = tables
    return Plan(
        block,
        netlists,
        plain(netlist),
        per_window(proofs),
        mutants,
        [*per_window(expectations), *mutant_expectations],
    )


def run_cli(plan: Plan) -> NoReturn:
    """Roda o plano e sai com o código de saída."""
    sys.exit(run_plan(plan))


def run_block(
    block: Block,
    build: Callable[[], None],
    start: Callable[[], None],
    check: Callable[[], None],
) -> int:
    """Gera os netlists, roda as provas e confere os vereditos."""
    try:
        build()
    except FormalError as error:
        print(error)
        return 1
    start()
    block.wait()
    check()
    return block.finish()


def cmd_prove(args: list[str]) -> int:
    """Subcomando ``prove``."""
    prove(*args)
    return 0


def cmd_expect(args: list[str]) -> int:
    """Subcomando ``expect``."""
    return expect(*args)


def cmd_expose(args: list[str]) -> int:
    """Subcomando ``expose``."""
    expose(Path(args[0]), args[1:])
    return 0


def cmd_formal_vhdl(args: list[str]) -> int:
    """Subcomando ``formal-vhdl``."""
    print(formal_vhdl(Path(args[0]), args[1]))
    return 0


def cmd_ghdl_run(args: list[str]) -> int:
    """Subcomando ``ghdl-run``."""
    return ghdl_run(args)


def cmd_warnings_in(args: list[str]) -> int:
    """Subcomando ``warnings-in``."""
    label = args[1] if len(args) > 1 else None
    for line in warnings_in(Path(args[0]), label):
        emit(1, line + "\n")
    return 0


COMMANDS = {
    "prove": cmd_prove,
    "expect": cmd_expect,
    "expose": cmd_expose,
    "formal-vhdl": cmd_formal_vhdl,
    "ghdl-run": cmd_ghdl_run,
    "warnings-in": cmd_warnings_in,
}


def main(argv: Sequence[str]) -> int:
    """Despacha o subcomando e devolve o código de saída."""
    leave_virtualenv()
    if len(argv) <= 1 or argv[1] not in COMMANDS:
        print(__doc__, file=sys.stderr)
        return 2
    return COMMANDS[argv[1]](list(argv[2:]))


if __name__ == "__main__":
    sys.exit(main(sys.argv))
