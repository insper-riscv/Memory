"""Executa os testes cocotb a partir do tests.json."""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any, TypedDict, Unpack

# O cocotb 2.0 separou a API do runner de testes do pacote principal
# e a levou para o cocotb-tools, importado como cocotb_tools.runner.
# O requirements.txt deste repositório pega o cocotb sem versão fixa,
# que agora resolve para 2.x, então o antigo import `cocotb.runner`
# falha. O módulo sim_runner do insper-riscv/Tools tem a mesma
# migração.
from cocotb_tools.check_results import get_results
from cocotb_tools.runner import get_runner


def _resolve_parameter(value: bool | int | str, repo_root: Path) -> str:
    """Devolve um generic do projeto como o simulador o espera.

    Booleanos viram literais VHDL, inteiros viram texto decimal e um
    caminho vira absoluto, a partir do diretório atual ou, na falta
    dele, da raiz do repositório. Qualquer outro valor fica como está.
    """
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    for candidate in (Path(value), repo_root / value):
        if candidate.exists():
            return str(candidate.resolve())
    return value


def _build_dir(tests_root: Path, test_module: str, toplevel: str) -> Path:
    """Devolve o diretório de build de um teste, um por grupo."""
    if ".entities." in test_module:
        group = "entities"
    elif ".instructions." in test_module:
        group = "instructions"
    else:
        group = "misc"

    name = (
        test_module.rsplit(".", maxsplit=1)[-1]
        if group == "instructions"
        else toplevel
    )
    return tests_root / "python/sim_build" / group / name


class SimArgs(TypedDict, total=False):
    """Argumentos extras do compilador e do simulador."""

    build_args: list[str] | None
    test_args: list[str] | None


def run_cocotb_test(
    toplevel: str,
    sources: list[str],
    test_module: str,
    parameters: dict[str, bool | int | str] | None = None,
    **sim_args: Unpack[SimArgs],
) -> None:
    """Compila o projeto e roda um módulo de teste cocotb."""
    tests_root = Path(__file__).resolve().parents[1]
    repo_root = Path(__file__).resolve().parents[2]
    sys.path.append(str(repo_root))

    sim = os.getenv("SIM", "ghdl")
    vhdl_sources = [repo_root / src for src in sources]

    runner = get_runner(sim)

    build_dir = _build_dir(tests_root, test_module, toplevel)
    build_dir.mkdir(parents=True, exist_ok=True)

    parameters = {
        k: _resolve_parameter(v, repo_root)
        for k, v in (parameters or {}).items()
    }

    runner.build(
        vhdl_sources=vhdl_sources,
        hdl_toplevel=toplevel,
        always=True,
        build_dir=build_dir,
        parameters=parameters or {},
        build_args=sim_args.get("build_args") or [],
    )

    wave_file = build_dir / "waves.ghw"
    plusargs = [f"--wave={wave_file}"]

    results_xml = runner.test(
        hdl_toplevel=toplevel,
        hdl_toplevel_lang="vhdl",
        test_module=test_module,
        build_dir=build_dir,
        plusargs=plusargs,
        test_args=sim_args.get("test_args") or [],
    )

    print(f"Waves: {wave_file} (gerado)")

    # O runner.test() retorna normalmente quando um teste cocotb
    # falha, pois as falhas só aparecem no results.xml.
    total, failed = get_results(results_xml)
    if failed:
        raise RuntimeError(f"{failed} of {total} cocotb tests failed")


def _load_configs(json_path: Path) -> dict[str, dict[str, Any]]:
    """Lê as configurações de teste, saindo se o arquivo for inútil."""
    try:
        with json_path.open() as f:
            return json.load(f)
    except FileNotFoundError:
        print(f"Erro: Arquivo de configuração '{json_path}' não encontrado.")
    except json.JSONDecodeError:
        print(f"Erro: O arquivo JSON '{json_path}' está mal formatado.")
    sys.exit(1)


def _run_config(config: dict[str, Any]) -> None:
    """Roda uma configuração, sem as chaves de exclusão."""
    run_cocotb_test(
        **{k: v for k, v in config.items() if k not in ("skip", "skip_reason")}
    )


def _sweep_one(name: str, config: dict[str, Any]) -> bool:
    """Roda um teste da varredura "all" e devolve True se falhou.

    "skip"/"skip_reason" é uma exclusão no nível da configuração (e
    não uma remoção) para um teste sabidamente quebrado por um motivo
    alheio à mudança em teste. O espírito é o dos arquivos .off da
    suíte asm/c, adaptado ao tests.json único desta suíte, em vez de
    um arquivo por teste. O teste só é pulado na varredura "all".
    Rodá-lo pelo nome (`runner.py <name>`) ainda o tenta, por exemplo
    para checar se uma correção de fato o resolveu.
    """
    if config.get("skip"):
        reason = config.get("skip_reason", "no reason given")
        print(f"\n{'=' * 20} PULANDO TESTE: {name.upper()} {'=' * 20}")
        print(f"[SKIP] {reason}")
        return False
    print(f"\n{'=' * 20} INICIANDO TESTE: {name.upper()} {'=' * 20}")
    try:
        _run_config(config)
    except (
        RuntimeError,
        OSError,
        subprocess.SubprocessError,
        ValueError,
        KeyError,
        TypeError,
    ) as e:
        print(f"[ERRO] O teste '{name}' falhou: {e}")
        return True
    print(f"{'-' * 20} TESTE {name.upper()} FINALIZADO COM SUCESSO {'-' * 20}")
    return False


def _run_all(test_configs: dict[str, dict[str, Any]]) -> None:
    """Roda todo teste do tests.json e sai com 1 se algum falhou."""
    print("Executando TODOS os testes definidos em tests.json...")
    failures = [
        name
        for name, config in test_configs.items()
        if _sweep_one(name, config)
    ]
    print("\nTodos os testes foram executados.")
    if failures:
        print(
            f"[ERRO] {len(failures)} teste(s) falharam: {', '.join(failures)}"
        )
        sys.exit(1)


def _run_named(name: str, config: dict[str, Any]) -> None:
    """Roda um teste pedido pelo nome, mesmo marcado como skip."""
    print(f"Executando teste específico: {name}")
    if config.get("skip"):
        print(
            f"[AVISO] '{name}' está marcado como skip "
            f"({config.get('skip_reason', 'no reason given')}) -- "
            "rodando mesmo assim, por ter sido pedido explicitamente."
        )
    _run_config(config)
    print(f"\nTeste {name} finalizado.")


def main() -> None:
    """Roda os testes cocotb citados no tests.json."""
    tests_root = Path(__file__).resolve().parents[1]
    test_configs = _load_configs(tests_root / "python/tests.json")

    parser = argparse.ArgumentParser(
        description="Runner de Testes Cocotb para o projeto RV32I"
    )
    parser.add_argument(
        "test_name",
        nargs="?",
        default="all",
        help=(
            f"Nome do teste a ser executado. Opções: {[*test_configs, 'all']}"
        ),
    )
    args = parser.parse_args()

    if args.test_name == "all":
        _run_all(test_configs)
    elif args.test_name in test_configs:
        _run_named(args.test_name, test_configs[args.test_name])
    else:
        print(f"Erro: Teste '{args.test_name}' não encontrado em tests.json.")
        print(f"Opções disponíveis: {[*test_configs, 'all']}")
        sys.exit(1)


if __name__ == "__main__":
    main()
