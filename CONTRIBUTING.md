# Guia de Contribuição

🌐 [Português](CONTRIBUTING.md) · [English](CONTRIBUTING.en.md)

Este documento define as regras obrigatórias de organização estrutural e verificação para qualquer contribuição ao repositório `Memory`. As regras de código por linguagem ficam nos [guias de contribuição da organização](https://github.com/insper-riscv/.github/blob/main/contributing/README.md), e este documento acrescenta as que são só deste repositório.

| Linguagem | Guia da organização |
| :--- | :--- |
| VHDL | [vhdl.md](https://github.com/insper-riscv/.github/blob/main/contributing/pt-br/vhdl.md) |
| C | [c.md](https://github.com/insper-riscv/.github/blob/main/contributing/pt-br/c.md) |
| Python | [python.md](https://github.com/insper-riscv/.github/blob/main/contributing/pt-br/python.md) |
| Bash | [bash.md](https://github.com/insper-riscv/.github/blob/main/contributing/pt-br/bash.md) |
| Markdown | [markdown.md](https://github.com/insper-riscv/.github/blob/main/contributing/pt-br/markdown.md) |

## 1. Normas VHDL e Compatibilidade de Síntese

Todo código de hardware do projeto é escrito e validado sob a norma **IEEE 1076-2008 (VHDL-2008)**, compilado no GHDL com a flag `--std=08` e sintetizado no Quartus Prime.

| Regra | Especificação |
| :--- | :--- |
| Norma da linguagem | VHDL-2008 (`--std=08`) em todos os arquivos `.vhd` |
| Pacotes IEEE permitidos | Apenas `ieee.std_logic_1164.all` e `ieee.numeric_std.all` |
| Pacotes proibidos | `std_logic_arith`, `std_logic_unsigned` e `std_logic_signed` nunca devem ser utilizados |
| Instanciação de módulos | Instanciação direta de entidade (`inst_nome : entity work.nome_da_entidade`) para todo código do projeto, sem exceção e sem declaração `component`. A única exceção é a lista estreita de primitivas de fabricante sem entidade visível ao VHDL, definida em `vendor_primitives.yaml` do `riscv-tools`; `altsyncram` e `sld_virtual_jtag` (exigem `library altera_mf;`) e `sdram_platform_pll` (sem biblioteca) levam `component`, porque o Quartus Lite 25.1 recusa a instanciação direta delas (erro 10481). As macros de ROM e de SRAM da `block_ram` do ASIC, caixas-pretas sem arquitetura no projeto, também levam `component`. PLL gerado e documentado e as cascas finas de IP e de primitiva de fabricante entram em `tree.vhdl_style.exclude` do `paths.yaml` |
| Mapeamento de portas (`port map`) | Associar sempre por nome (`i_porta => sinal`) e utilizar sinais intermediários para expressões lógicas ou fatias dinâmicas, pois o GHDL exige expressões globalmente estáticas nos formais/atuais de porta |
| Inferência de latches | Todo sinal atribuído em processo combinacional ou atribuição condicional deve receber valor padrão explícito em todos os ramos (`else` / `when others =>`) |

A norma de referência é a [IEEE Std 1076-2008, IEEE Standard VHDL Language Reference Manual](https://standards.ieee.org/ieee/1076/3666/). Em trabalhos acadêmicos, cite-a com a entrada BibTeX abaixo:

```bibtex
@misc{ieee1076,
  title        = {IEEE Standard VHDL Language Reference Manual},
  author       = {{IEEE}},
  year         = {2008},
  note         = {IEEE Std 1076-2008},
  howpublished = {\url{https://standards.ieee.org/ieee/1076/3666/}}
}
```

A organização em blocos reutilizáveis com interfaces e parâmetros explícitos segue a [IEEE Std 1685, IEEE Standard for IP-XACT](https://standards.ieee.org/ieee/1685/10583/), cuja entrada BibTeX é:

```bibtex
@misc{ieee1685,
  title        = {IEEE Standard for IP-XACT, Standard Structure for Packaging, Integrating, and Reusing IP within Tool Flows},
  author       = {{IEEE}},
  year         = {2022},
  note         = {IEEE Std 1685-2022},
  howpublished = {\url{https://standards.ieee.org/ieee/1685/10583/}}
}
```

A metodologia de projeto para reuso de blocos de hardware segue o livro *Reuse Methodology Manual for System-on-a-Chip Designs* (3ª edição, Springer, 2002), de Keating e Bricaud, obra com direitos autorais cujo acesso depende de compra ou de biblioteca institucional:

```bibtex
@book{keating2002rmm,
  title     = {Reuse Methodology Manual for System-on-a-Chip Designs},
  author    = {Keating, Michael and Bricaud, Pierre},
  edition   = {3},
  year      = {2002},
  publisher = {Springer},
  isbn      = {978-1402071416}
}
```

## 2. Norma C e Programas de Teste

Todo código em C do projeto, onde quer que esteja (programas de teste, runtime e código de inicialização das plataformas), é escrito sob a norma **ISO/IEC 9899:2024 (C23)** e compilado com a flag `-std=gnu23`. O C é a linguagem dos programas que exercitam o processador, e é por meio deles que os módulos de hardware são verificados na simulação e na placa.

| Regra | Especificação |
| :--- | :--- |
| Norma da linguagem | C23 com extensões do GCC (`-std=gnu23`) em todos os arquivos `.c` e `.h` |
| Extensões do compilador | Não utilizar extensões GNU quando houver equivalente na norma |
| Biblioteca padrão | picolibc, conforme a imagem de toolchain do Infra |

A norma de referência é a [ISO/IEC 9899:2024, Programming languages: C](https://www.iso.org/standard/82075.html). Em trabalhos acadêmicos, cite-a com a entrada BibTeX abaixo:

```bibtex
@misc{iso9899,
  title        = {Programming languages --- C},
  author       = {{ISO/IEC}},
  year         = {2024},
  note         = {ISO/IEC 9899:2024},
  howpublished = {\url{https://www.iso.org/standard/82075.html}}
}
```

## 3. Nomenclatura e Prefixos Obrigatórios em VHDL

Todos os identificadores de código devem ser escritos em **inglês**, enquanto todos os comentários e cabeçalhos devem ser escritos em **português**.

| Elemento VHDL | Convenção | Exemplos |
| :--- | :--- | :--- |
| Entidades, arquiteturas e pacotes | `snake_case` | `icache`, `sdram_ctrl`, `flash_arbiter`, `rtl` |
| Portas de entrada (`in`) | Prefixo obrigatório `i_` + `snake_case` | `i_clk`, `i_rst`, `i_addr`, `i_invalidate` |
| Portas de saída (`out`) | Prefixo obrigatório `o_` + `snake_case` | `o_data`, `o_d_addr`, `o_d_advance` |
| Generics | `snake_case` descritivo | `size_bits`, `tck_ps`, `init_cycles`, `refresh_cycles` |
| Constantes (`constant`) | `UPPER_SNAKE_CASE` | `INDEX_BITS`, `TAG_BITS`, `C_RCD` |
| Tipos (`type`) | `snake_case` com sufixo `_t` | `state_t`, `data_t`, `tag_t` |
| Subtipos (`subtype`) | `snake_case` com sufixo `_st` | `word_st`, `addr_st` |
| Sinais e variáveis internas | `snake_case` | `data_ram`, `tag_ram`, `valid` |
| Rótulos de instância | Prefixo `inst_` + `snake_case` | `inst_sync_req` |
| Rótulos de generate | Prefixo `gen_` + `snake_case` | `gen_has_m`, `gen_lanes` |
| Rótulos de processo | Prefixo `proc_` + `snake_case`, obrigatório em todo processo e repetido em `end process` | `proc_regs`, `proc_next_state`, `proc_sync_done` |

## 4. Cabeçalhos (Headers) e Docstrings em VHDL

### 4.1. Cabeçalho Obrigatório de Arquivo

Todo arquivo `.vhd` deve iniciar com um bloco de cabeçalho (`-- ====...====`) em português descrevendo a responsabilidade arquitetural do pacote ou da entidade. Nenhuma linha de VHDL passa de 120 caracteres, o padrão do VSG, e nenhum arquivo passa de 2000 linhas nem processo de 500:

```vhdl
-- ============================================================================
-- <Título curto do pacote ou entidade>
-- ============================================================================
-- <Descrição clara em português da função do módulo no processador,
--  interfaces principais, invariantes de ciclo/latência ou parâmetros.>
-- ============================================================================
```

Seções internas de uma arquitetura devem utilizar separadores com hífens simples (`-- ----...----`).

### 4.2. Docstring Individual Acima de Cada Declaração

Cada declaração individual de `generic`, `port`, `constant`, `subtype`, `type`, `signal`, `alias` e `variable` deve possuir seu próprio comentário descritivo em português imediatamente na linha acima. Comentários na mesma linha (inline ao final da linha) não substituem a docstring acima da declaração:

```vhdl
entity mux_2x1 is
    generic(
        -- Largura em bits dos barramentos de entrada e saída
        data_width : natural := 32
    );
    port(
        -- Entrada selecionada quando i_sel vale '0'
        i_d0  : in  std_logic_vector(data_width - 1 downto 0);
        -- Entrada selecionada quando i_sel vale '1'
        i_d1  : in  std_logic_vector(data_width - 1 downto 0);
        -- Bit seletor entre i_d0 ('0') e i_d1 ('1')
        i_sel : in  std_logic;
        -- Saída multiplexada resultante
        o_out : out std_logic_vector(data_width - 1 downto 0)
    );
end entity mux_2x1;
```

## 5. Projeto para Reuso e Proibição de Duplicação

O projeto segue a prática de *Design for Reuse* descrita no *Reuse Methodology Manual* (Keating e Bricaud). Cada regra abaixo se traduz em um critério verificável em revisão:

| # | Regra | Critério de revisão |
| :--- | :--- | :--- |
| 1 | **Blocos de propósito único:** separar controle, caminho de dados e interface de protocolo em entidades distintas | Uma entidade com mais de uma função deve ser dividida; um topo estrutural apenas conecta instâncias |
| 2 | **Parametrização por `generic` e constantes de pacote:** nenhuma largura, profundidade ou recurso fixado dentro da arquitetura | Nenhum literal mágico na lógica; códigos, endereços e seletores residem em pacotes de constantes |
| 3 | **Interfaces padronizadas e intercambiáveis:** entidades com a mesma assinatura de portas podem ser trocadas sem alterar quem as instancia | Trocar a arquitetura de um bloco não pode mudar suas portas nem seu comportamento observável de fora |
| 4 | **Portas enxutas:** a entidade expõe somente as portas e os generics que usa | Sinais ou generics "para uso futuro" não entram em uma entidade |
| 5 | **Dependência apenas das portas:** o nível superior conhece a declaração da entidade, nunca detalhes internos de sua arquitetura | O topo nunca carrega lógica fina de implementação |
| 6 | **Composição com blocos-folha já verificados:** reaproveitar primitivos existentes | Não reimplementar com processos ou operadores redundantes o que um primitivo ou um sinal já calculado fornece |
| 7 | **Fabricante isolado do RTL portável:** o que depende de IP ou primitiva da Cyclone V fica em `Cyclone-V/`, e o RTL sintetizável em qualquer FPGA e os modelos de simulação ficam em `SoC/` | Nenhum arquivo de `SoC/` instancia IP ou biblioteca de fabricante |

## 6. Normas Python

Todo código Python (runner e testes em `tests/python/`) segue o guia da organização [Python](https://github.com/insper-riscv/.github/blob/main/contributing/pt-br/python.md), que define o estilo (PEP 8), as docstrings (PEP 257 e NumPy), a tipagem estrita, as ferramentas de qualidade e a lista de comandos de verificação. Os comandos que o CI deste repositório roda estão na seção 8.

## 7. Regras de Documentação Markdown

Todo arquivo `.md` segue o guia da organização [Markdown](https://github.com/insper-riscv/.github/blob/main/contributing/pt-br/markdown.md), que define as versões espelhadas em português e inglês, o seletor de idioma, o rodapé, as seções numeradas, a pontuação e as regras de conteúdo. A documentação em `docs/` mantém as pastas espelhadas `docs/pt-br/` e `docs/en/`.

## 8. Verificação Obrigatória Antes de Abrir Pull Request

Qualquer alteração em código, configuração ou documentação deve passar sem erros pelos comandos abaixo antes do envio:

```bash
make check     # Verifica a sintaxe VHDL-2008 de todos os fontes em ordem topológica
make test      # Executa os testes por entidade (cocotb + GHDL)
make paths     # Confere os caminhos de paths.yaml e a árvore do repositório (riscv-tools check-tree)
make formal    # Executa as provas formais (SymbiYosys) com o engine de FORMAL_ENGINE (bitwuzla por padrão)
```

Os jobs `VHDL: Formal (yices)`, `VHDL: Formal (bitwuzla)` e `VHDL: Formal (abc-bmc3)` do CI rodam as provas uma vez por engine e o job agregador `VHDL: Formal` decide a partir dos resultados: cada prova precisa ter uma resposta e os engines que responderam precisam concordar entre si e com o esperado. O nome `VHDL: Formal` é o check que o ruleset Only-PR da branch padrão exige, então renomeá-lo exige atualizar o ruleset junto; os jobs `VHDL: Formal (<engine>)` não são exigidos. Cada job `VHDL: Formal (<engine>)` tem limite de 120 minutos no CI, porque as provas completas levam mais de uma hora em uma máquina local.

Warning no formal é erro. O fluxo de verificação formal varre a saída do GHDL e os logs do Yosys e do SymbiYosys depois de cada passo, inclusive nos mutantes, e falha apontando o arquivo e a linha do aviso. A correção é sempre no código ou nas propriedades, nunca em uma opção que esconda o aviso (`-Wno-*`). Os detalhes estão em [docs/pt-br/formal/formal.md](docs/pt-br/formal/formal.md).

O job `Python: Lint` do CI roda `ruff`, `pycodestyle`, `pydocstyle` (convenção NumPy), `pylint`, `pyright`, `pyrefly`, `deptry`, `complexipy`, `codeclone`, `semgrep` e `uv audit` sobre os arquivos Python, e o nome do job é o check que o ruleset Only-PR da branch padrão exige, então renomeá-lo exige atualizar o ruleset junto.

Os jobs `Repository: Guides` e `Repository: Tree` rodam nos workflows `lint.yml` e `tree.yml`, sem passar pelo `CI: Reuse`, e o ruleset ainda não os exige. O `Repository: Guides` roda o `riscv-tools check-guides` sobre o Markdown e os scripts Bash (shellcheck, shfmt e o limite de 100 linhas por script), e o `Python: Lint` segue como o job do Python. O `Repository: Tree` roda o `riscv-tools check-tree --kind memory` (seguido do `riscv-tools check-names`, que recusa nomes antigos), que confere os arquivos padrão, o espelho entre `docs/pt-br` e `docs/en` e o `paths.yaml`. Antes do push, rode `riscv-tools --root . check-guides --lang markdown,bash` e corrija o que aparecer, sem suprimir o aviso.

Ao adicionar, renomear ou remover qualquer arquivo versionado, atualize imediatamente:
- `paths.yaml`
- `tests/python/tests.json`
- `docs/`
- `README.md`, `README.en.md` e a documentação afetada

O CI roda essas verificações em cada pull request e em cada push na `main`. O job `Repository: Version-Bump` exige que um pull request suba a versão do `pyproject.toml` e do `uv.lock` acima da versão da `main`, salvo quando ele só muda documentação, arquivos de CI ou ponteiros de submódulo. Num pull request de alguém de fora do projeto, ele só começa depois que um membro que pode fazer o merge aprova a execução na página do pull request.

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](LICENSE).
