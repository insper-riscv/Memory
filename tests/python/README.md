# `tests/python`: testes unitários VHDL por entidade (cocotb + GHDL)

🌐 [Português](README.md) · [English](README.en.md)

Testbenches cocotb dos modelos de simulação deste repositório. Eles acionam as portas da entidade direto do Python, sem o compilador nem o fluxo de simulação do `riscv-tools`.

## 1. Estrutura

```text
tests/python/
├── runner.py                    # carregador do catálogo e driver cocotb/GHDL
├── tests.json                   # catálogo: nome -> {toplevel, sources, test_module, ...}
├── unittests/{barramento,block_ram,cache,latency,ram,rom,sim}/  # um arquivo por entidade ou por modelo de simulação
│   └── rom/data/                # fixtures lidas por um teste (por exemplo testROM.hex)
├── ../vhdl/                     # wrappers de testbench que um teste cocotb precisa
└── sim_build/                   # gerado: <grupo>/<nome>/{waves.ghw, ...} por teste
```

## 2. Execução

```bash
make test                # toda entrada de tests.json (pula as com "skip": true)
make test TEST=RAM       # uma entrada, pela chave em tests.json
```

A variável `SIM` escolhe o simulador (o padrão é `ghdl`).

## 3. O catálogo (`tests.json`)

| Campo | Significado |
| :--- | :--- |
| `toplevel` | A entidade VHDL sob teste |
| `sources` | Os arquivos-fonte dela, relativos à raiz deste repositório, em ordem de dependência |
| `test_module` | O módulo Python com os testes cocotb |
| `skip`, `skip_reason` | Opcionais: `true` deixa a entrada fora de uma execução completa |
| `parameters` | Opcional: generics passados ao simulador (os caminhos são resolvidos a partir da raiz) |

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../LICENSE).
