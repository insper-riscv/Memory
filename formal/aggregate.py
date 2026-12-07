#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.14"
# dependencies = []
# ///
"""Decide, entre os engines, se toda prova formal vale.

Veja docs/pt-br/formal/formal.md, seção 9. Lê os arquivos
``result-<engine>.jsonl`` que ``make formal FORMAL_ENGINE=<engine>``
escreve (formal/all.sh), na pasta dada e nas abaixo dela. Roda de
qualquer pasta::

    uv run --script formal/aggregate.py <pasta>

Para cada prova, um engine responde pass ou fail; um error (a
ferramenta não chegou a um veredito) ou um skip (o engine não roda
aquele tipo de prova) não é resposta. A prova vale quando tem ao menos
uma resposta, as respostas não se contradizem e são a esperada. O
código de saída é 0 quando toda prova vale. A tabela das provas por
engine vai para a saída e, com GITHUB_STEP_SUMMARY definida, para o
resumo do job.
"""

import json
import os
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

USAGE = (
    "usage: uv run --script formal/aggregate.py <directory with the "
    "result-<engine>.jsonl files>"
)
ANSWERS = ("pass", "fail")


@dataclass(frozen=True)
class Proof:
    """O que os engines responderam a uma prova, e a decisão."""

    key: str
    label: str
    expected: list[str]
    cells: dict[str, tuple[str, str]]
    result: str


def text(value: object) -> str:
    """O texto de um campo do JSON, com o número como foi escrito."""
    return value if isinstance(value, str) else str(value)


def decide(rows: Sequence[dict[str, object]]) -> Proof:
    """Decide uma prova a partir das linhas dos engines."""
    expected = sorted({text(row["expected"]) for row in rows})
    cells = {
        text(row["engine"]): (text(row["verdict"]), text(row["seconds"]))
        for row in rows
    }
    answers = sorted(
        {text(row["verdict"]) for row in rows if row["verdict"] in ANSWERS}
    )
    if len(expected) != 1:
        result = "the engines expect different results"
    elif not answers:
        result = "NO ANSWER"
    elif len(answers) > 1:
        result = "DISAGREEMENT"
    elif answers[0] != expected[0]:
        result = "WRONG"
    else:
        result = "ok"
    first = rows[0]
    key = f"{text(first['block'])}/{text(first['tag'])}"
    return Proof(key, text(first["label"]), expected, cells, result)


def read_rows(files: Sequence[Path]) -> list[dict[str, object]]:
    """Lê as linhas de todos os arquivos, ignorando as vazias."""
    rows: list[dict[str, object]] = []
    for path in files:
        lines = path.read_text(encoding="utf-8").splitlines()
        rows.extend(
            json.loads(line, parse_float=str) for line in lines if line.strip()
        )
    return rows


def decide_all(rows: Sequence[dict[str, object]]) -> list[Proof]:
    """Alinha as colunas, com dois espaços após cada célula."""
    groups: dict[str, list[dict[str, object]]] = {}
    for row in rows:
        key = f"{text(row['block'])}/{text(row['tag'])}"
        groups.setdefault(key, []).append(row)
    return [decide(groups[key]) for key in sorted(groups)]


def cell_text(cell: tuple[str, str] | None) -> str:
    """Formata a célula de um engine: veredito e segundos, ou ``-``."""
    if cell is None:
        return "-"
    verdict, seconds = cell
    return verdict if verdict == "skip" else f"{verdict} {seconds}s"


def table(proofs: Sequence[Proof], engines: Sequence[str]) -> list[list[str]]:
    """Monta o cabeçalho e uma linha por prova."""
    rows = [["proof", "expected", *engines, "result"]]
    rows += [
        [
            proof.key,
            proof.expected[0],
            *(cell_text(proof.cells.get(engine)) for engine in engines),
            proof.result,
        ]
        for proof in proofs
    ]
    return rows


def aligned(rows: Sequence[Sequence[str]]) -> list[str]:
    """Alinha as colunas, com dois espaços depois de cada célula."""
    widths = [max(len(row[i]) for row in rows) for i in range(len(rows[0]))]
    return [
        "".join(f"{cell:<{widths[i]}}  " for i, cell in enumerate(row))
        for row in rows
    ]


def write_summary(rows: Sequence[Sequence[str]], bad: int, total: int) -> None:
    """Acrescenta a tabela em Markdown ao resumo do job."""
    lines = ["### formal: proofs by engine", ""]
    lines.append(f"| {' | '.join(rows[0])} |")
    lines.append("|" + " :--- |" * len(rows[0]))
    lines += [f"| {' | '.join(row)} |" for row in rows[1:]]
    lines.append("")
    if bad == 0:
        lines.append("Every proof holds.")
    else:
        lines.append(f"**{bad} of {total} proofs do not hold.**")
    path = Path(os.environ["GITHUB_STEP_SUMMARY"])
    with path.open("a", encoding="utf-8") as handle:
        handle.write("\n".join(lines) + "\n")


def report(proofs: Sequence[Proof]) -> int:
    """Imprime a tabela e o resumo e devolve o código de saída."""
    engines = sorted({name for proof in proofs for name in proof.cells})
    rows = table(proofs, engines)
    bad = [proof for proof in proofs if proof.result != "ok"]
    print(f"formal: {len(proofs)} proofs, engines: {' '.join(engines)}")
    print("\n".join(aligned(rows)))
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        write_summary(rows, len(bad), len(proofs))
    if bad:
        print(
            f"formal: {len(bad)} of {len(proofs)} proofs do not hold:",
            file=sys.stderr,
        )
        for proof in bad:
            print(
                f"  {proof.key} ({proof.label}): {proof.result}",
                file=sys.stderr,
            )
        return 1
    print("formal: every proof holds")
    return 0


def main(argv: Sequence[str]) -> int:
    """Agrega os resultados da pasta e devolve o código de saída."""
    folder_arg = argv[1] if argv[1:] else ""
    if not folder_arg:
        print(USAGE, file=sys.stderr)
        return 1
    folder = Path(folder_arg)
    files = sorted(
        path
        for path in folder.rglob("result-*.jsonl")
        if path.is_file() and path.stat().st_size > 0
    )
    if not files:
        print(
            f"formal: no engine left results in {folder}, "
            "so no proof was decided",
            file=sys.stderr,
        )
        return 1
    proofs = decide_all(read_rows(files))
    if not proofs:
        print("formal: the results hold no proof", file=sys.stderr)
        return 1
    return report(proofs)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
