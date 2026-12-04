# lut_ram

🌐 [Português](../../pt-br/block_ram/lut_ram.md) · [English](../../en/block_ram/lut_ram.md)

Memória que guarda o conteúdo em lógica da FPGA, e não nos blocos de RAM. Os generics e os nomes das portas são os da [block_ram](block_ram.md), para quem instancia trocar uma pela outra. É VHDL inferido, sem biblioteca de fabricante.

## 1. Modos

| `operation_mode` | Portas que acessam | Como fica na FPGA |
| :--- | :--- | :--- |
| `"ROM"` | A lê | Tabelas de consulta (ALUT ou LE) |
| `"SINGLE_PORT"` | A lê e escreve, com um habilita por byte | MLAB ou registradores, conforme `ram_style` |
| `"DUAL_PORT"` | A lê, B lê e escreve | Duas cópias do conteúdo, escritas juntas, uma para cada porta de leitura |

A memória em lógica tem uma só porta de escrita. O modo de duas portas verdadeiras da `block_ram` não existe aqui e falha na elaboração, assim como uma escrita pela porta A no modo `"DUAL_PORT"`.

## 2. Generics

| Generic | Valor |
| :--- | :--- |
| `word_count` | Palavras, sempre $2^{address\_width}$ |
| `address_width` | Bits do endereço de palavra |
| `data_width` | Bits da palavra |
| `byte_lanes` | Bytes habilitáveis, só no modo de uma porta |
| `init_file` | Arquivo `.mif` do conteúdo inicial, ou `"UNUSED"` |
| `ram_style` | `"MLAB, no_rw_check"` ou `"logic"`, nos modos com escrita |

## 3. Comportamento

| Situação | Comportamento |
| :--- | :--- |
| Leitura | A borda de subida captura o endereço e a palavra sai um ciclo depois |
| Leitura desabilitada | A saída conserva o valor |
| Leitura no ciclo de uma escrita no mesmo endereço | Palavra indefinida |
| Partida sem `init_file` | Conteúdo zero |
| Partida com `init_file` | Conteúdo do arquivo |

Com `byte_lanes` maior que 1 a memória não aceita `init_file`.

## 4. Famílias

| Memória | Com MLAB (Cyclone V) | Sem MLAB (Cyclone IV E, MAX 10) |
| :--- | :--- | :--- |
| ROM | Tabelas de consulta, com o conteúdo | Tabelas de consulta, com o conteúdo |
| RAM sem conteúdo inicial | MLAB | Um registrador por bit |
| RAM com conteúdo inicial | MLAB | Recusada na elaboração |

Os registradores não recebem o conteúdo de um arquivo no Quartus. O conteúdo não é alcançado pelo In-System Memory Content Editor, que só regrava blocos de RAM.

Na 5CEBA4 há 484 blocos MLAB. Cada 8 palavras de uma memória com escrita ocupam o equivalente a um bloco, tanto com quatro faixas de byte quanto no modo de duas leituras, então uma memória de 8 KiB usa 256 blocos e uma de 16 KiB não cabe.

## 5. Verificação

Os testes `LutRamRom`, `LutRamSingle`, `LutRamRegisters` e `LutRamDual` simulam os modos no GHDL, que lê o arquivo `.mif` pelo leitor dos modelos do ASIC. Quem simula analisa também o pacote desse leitor, do componente `asic_macro_models`, que a síntese ignora.

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../../LICENSE).
