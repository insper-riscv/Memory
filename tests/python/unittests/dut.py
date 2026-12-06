"""Tipo do handle do projeto sob teste nos testes cocotb."""

from typing import Any

# O simulador resolve os sinais do projeto pelo nome quando o teste
# roda, então o handle não tem atributos que um verificador de tipos
# conheça. Cada testbench lê e aciona as portas que sua entity declara.
type Dut = Any

# Um sinal do projeto, cujo valor é lido e acionado como `.value`.
type Signal = Any
