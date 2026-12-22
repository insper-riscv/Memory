# Registro de Mudanças

🌐 [Português](CHANGELOG.md) · [English](CHANGELOG.en.md)

O formato segue o [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/), e a versão é a de `pyproject.toml`. Cada versão ganha uma tag `vX.Y.Z` no commit que a entrega.

## 1. Versão 0.21.6

- Registro de mudanças, `CODEOWNERS` e versão no `CITATION.cff`.

## 2. Versão 0.21.5

- Os blocos de depuração e de ponte passam a constar no `paths.yaml` e no README com as provas formais que existem.
- Os cabeçalhos da `dcache` descrevem o pedido de linha que o código emite.

## 3. Versão 0.21.4

- Os tamanhos e os intervalos dos generics dos blocos de fabricante e das flashes ganham `assert` de elaboração.
- Nenhuma linha de VHDL passa de 120 colunas, e os arquivos de fabricante deixam de usar tabulação.
- O `Makefile` chama o Python por `uv run`, o `formal/common.sh` começa em `#!/bin/bash` e o `paths.yaml` deixa de listar exceções que o `check-tree` recusa.

## 4. Versão 0.21.3

- A `sdram_ctrl` deriva os padrões de `init_cycles` e `refresh_cycles` de `tck_ps`, confere o refresh contra o tREFI do chip e recebe os tempos do chip por generics.
- O `check_chip_timing.py` confere também a SDRAM contra o catálogo `chips/`.

## 5. Versão 0.21.2

- A `icache` passa a ser testada com o clock do núcleo defasado em frações do período do clock de busca.

## 6. Versão 0.21.1

- A `dcache` limpa a flag de linha e a habilita de bytes no reset, não perde a escrita de um acerto que coincide com a invalidação por região e acumula o pedido de invalidação de um flush.

## 7. Versão 0.21.0

- Versão anterior à auditoria de 2026-12-21.

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](LICENSE).
