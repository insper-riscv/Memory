#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.14"
# dependencies = []
# ///
"""Confere o formal/aggregate.sh com resultados escritos à mão.

Cada cenário diz com que código de saída a agregação deve terminar.
Testa também a guarda do formal/common.py que faz de um aviso do GHDL,
do Yosys ou do SymbiYosys um erro. Precisa de jq, que o aggregate.sh
usa. Roda da raiz do repositório::

    uv run --script formal/check_aggregate.py
"""

import os
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COMMON = ROOT / "formal/common.py"
AGGREGATE = ROOT / "formal/aggregate.sh"
ABC = "abc-bmc3"
TIMESTAMP = "SBY 12:00:03 [safety] "
SBY_ABC_CLK = (
    TIMESTAMP + r"aig: Warning: Treating undriven bit props.\clk like $anyseq."
)
SBY_ABC_BITS = (
    TIMESTAMP
    + "aig: Warning: Treating a total of 7 undriven bits in props like "
    "$anyseq."
)
SBY_ABC_OUTS = (
    TIMESTAMP
    + "engine_0: Warning: The last 2 outputs are interpreted as constraints."
)


@dataclass
class Suite:
    """Cenários e casos de guarda de uma execução do teste."""

    work: Path
    failures: int = 0
    notes: list[str] = field(default_factory=list[str])

    def row(
        self, scenario: str, engine: str, tag: str, expected: str, verdict: str
    ) -> None:
        """Acrescenta a linha de resultado de um engine ao cenário."""
        folder = self.work / scenario
        folder.mkdir(parents=True, exist_ok=True)
        line = (
            f'{{"engine":"{engine}","block":"axi_slave","tag":"{tag}",'
            f'"label":"{tag}","expected":"{expected}","verdict":"{verdict}",'
            '"rc":"0","seconds":1.0,"detail":""}\n'
        )
        with (folder / f"result-{engine}.jsonl").open("a") as handle:
            handle.write(line)

    def check(self, scenario: str, wanted: int, shows: str) -> None:
        """Roda a agregação do cenário e confere o código de saída."""
        folder = self.work / scenario
        done = subprocess.run(
            ["bash", str(AGGREGATE), str(folder)],
            capture_output=True,
            text=True,
            check=False,
        )
        if done.returncode == wanted:
            print(f"ok    {shows}")
            return
        print(
            f"WRONG {shows}: wanted exit code {wanted}, got {done.returncode}"
        )
        for line in (done.stdout + done.stderr).splitlines():
            print(f"        {line}")
        self.failures += 1

    def guard_case(
        self, wanted: str, line: str, shows: str, engine: str = "bitwuzla"
    ) -> None:
        """Confere se a guarda acha um aviso numa linha de log."""
        log = self.work / "guard.log"
        log.write_text(line + "\n", encoding="utf-8")
        done = subprocess.run(
            [
                "uv",
                "run",
                "--script",
                "--quiet",
                str(COMMON),
                "warnings-in",
                str(log),
            ],
            env={**os.environ, "FORMAL_ENGINE": engine},
            capture_output=True,
            text=True,
            check=False,
        )
        found = done.stdout.strip()
        if (wanted == "warn") == bool(found):
            print(f"ok    guard: {shows}")
            return
        print(f"WRONG guard: {shows} (wanted {wanted}, found '{found}')")
        self.failures += 1


def run_scenarios(suite: Suite) -> None:
    """Os nove cenários de agregação entre engines."""
    row, check = suite.row, suite.check
    for e in ("yices", "bitwuzla"):
        row("agree", e, "safety", "pass", "pass")
        row("agree", e, "mut_a", "fail", "fail")
    check("agree", 0, "the engines agree with what is expected")

    for e in ("yices", "bitwuzla"):
        row("error_one", e, "safety", "pass", "pass")
    row("error_one", ABC, "safety", "pass", "error")
    check(
        "error_one",
        0,
        "an engine with an error does not stop the others from deciding",
    )

    row("skip_one", "bitwuzla", "cover", "pass", "pass")
    row("skip_one", ABC, "cover", "pass", "skip")
    check(
        "skip_one",
        0,
        "an engine that cannot run a kind of proof does not count",
    )

    row("disagree", "yices", "safety", "pass", "pass")
    row("disagree", "bitwuzla", "safety", "pass", "fail")
    check(
        "disagree", 1, "a pass and a fail of the same proof are a disagreement"
    )

    for e in ("yices", "bitwuzla"):
        row("none", e, "safety", "pass", "error")
    row("none", ABC, "safety", "pass", "skip")
    check("none", 1, "a proof that only has errors and skips is not decided")

    for e in ("yices", "bitwuzla"):
        row("wrong", e, "mut_a", "fail", "pass")
    check("wrong", 1, "a mutant that is not caught fails the proof")

    row("only_broken", "yices", "safety", "pass", "error")
    check("only_broken", 1, "a single engine in error decides nothing")

    row("broken_and_ok", "yices", "safety", "pass", "error")
    row("broken_and_ok", "bitwuzla", "safety", "pass", "pass")
    check(
        "broken_and_ok",
        0,
        "a broken engine does not fail a proof another engine decided",
    )

    (suite.work / "empty").mkdir(parents=True, exist_ok=True)
    check("empty", 1, "no results at all")


def run_guard_cases(suite: Suite) -> None:
    """Cada caso é uma linha de log e se a guarda deve achar aviso."""
    case = suite.guard_case
    case(
        "warn",
        "/work/src/synchronizer.vhd:62:19:warning: unhandled "
        'attribute "altera_attribute" [-Wunhandled-attribute]',
        "a warning of GHDL",
    )
    case(
        "warn",
        "SBY 12:00:01 [mut_x] base: Warning: Wire "
        r"flash_arbiter.\dbg_last_a is used but has no driver.",
        "a warning of Yosys in the log of SymbiYosys",
    )
    case("warn", "WARNING: something", "the word in capitals")
    case(
        "warn",
        "Warnings: 2 unique messages, 2 total",
        "a summary of Yosys with a count above zero",
    )
    case(
        "clean",
        "Warnings: 0 unique messages, 0 total",
        "a summary of Yosys with a count of zero",
    )
    case(
        "clean",
        "reading formal/no_warnings.sv",
        "a file name that contains the word",
    )
    case(
        "clean",
        "assert property warning_free passed",
        "a property name that contains the word",
    )
    case("clean", SBY_ABC_CLK, "an ABC message, in the abc-bmc3 engine", ABC)
    case(
        "clean",
        SBY_ABC_BITS,
        "an ABC message with a count, in the abc-bmc3 engine",
        ABC,
    )
    case(
        "clean",
        SBY_ABC_OUTS,
        "an ABC message about constraints, in the abc-bmc3 engine",
        ABC,
    )
    case(
        "warn", SBY_ABC_CLK, "the same ABC message in another engine", "yices"
    )
    case(
        "warn",
        TIMESTAMP + r"base: Warning: Wire props.\x is used but "
        "has no driver.",
        "any other warning, in the abc-bmc3 engine",
        ABC,
    )
    case(
        "clean",
        "SBY 12:00:02 [safety] summary: engine_0 (smtbmc "
        "bitwuzla) returned pass",
        "an ordinary line",
    )


def fake_tools(folder: Path) -> dict[str, str]:
    """Cria ghdl e sby de mentira, que só imprimem um aviso."""
    folder.mkdir(parents=True, exist_ok=True)
    scripts = {
        "ghdl": '#!/bin/sh\necho "x.vhd:3:4:warning: invented" >&2\n',
        "sby": '#!/bin/sh\necho "Warning: invented" \n',
    }
    for name, text in scripts.items():
        path = folder / name
        path.write_text(text, encoding="utf-8")
        path.chmod(0o755)
    return {
        **os.environ,
        "PATH": f"{folder}:{os.environ['PATH']}",
        "FORMAL_ENGINE": "bitwuzla",
    }


def run_tool_cases(suite: Suite) -> None:
    """Confere que ghdl-run e prove viram erro diante de um aviso."""
    env = fake_tools(suite.work / "fake")
    base = ["uv", "run", "--script", "--quiet", str(COMMON)]
    done = subprocess.run(
        [*base, "ghdl-run", "-a", "x.vhd"],
        env=env,
        capture_output=True,
        check=False,
    )
    if done.returncode == 0:
        print("WRONG guard: ghdl_run accepted a warning")
        suite.failures += 1
    else:
        print("ok    guard: ghdl_run fails on a warning")
    folder = suite.work / "prove"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "n.v").write_text("", encoding="utf-8")
    subprocess.run(
        [*base, "prove", "n.v", "bmc", "5", "", "t"],
        cwd=folder,
        env={**env, "FORMAL_PROPS": "p.sv"},
        capture_output=True,
        check=False,
    )
    result = folder / "t.res"
    text = result.read_text(encoding="utf-8") if result.exists() else ""
    if text.startswith("ERROR warning"):
        print(
            "ok    guard: prove turns a warning of sby with exit code 0 "
            "into an ERROR"
        )
    else:
        print(f"WRONG guard: prove did not fail on a warning ({text.strip()})")
        suite.failures += 1


def main() -> int:
    """Roda todos os cenários e devolve 1 se algum falhar."""
    with tempfile.TemporaryDirectory() as folder:
        suite = Suite(Path(folder))
        run_scenarios(suite)
        run_guard_cases(suite)
        run_tool_cases(suite)
    if suite.failures == 0:
        print("aggregate: all scenarios met")
        return 0
    print(f"aggregate: {suite.failures} scenario(s) failed")
    return 1


if __name__ == "__main__":
    sys.exit(main())
