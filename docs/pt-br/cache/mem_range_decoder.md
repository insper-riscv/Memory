# mem_range_decoder

🌐 [Português](../../pt-br/cache/mem_range_decoder.md) · [English](../../en/cache/mem_range_decoder.md)

## 1. Função do componente no SoC

O decodificador de faixas faz vários chips de memória de leitura parecerem um só, em faixas de endereço contíguas ou soltas. Ele fica entre a porta de FLASH do SoC e os controladores dos chips, e escolhe pela faixa de endereço qual deles atende cada pedido. O mestre e todos os escravos usam o contrato do [chip de FLASH](../rom/flash_chip.md), então o SoC, as caches e os controladores não mudam.

O bloco só lê. Um árbitro entre dois mestres, como o [flash_arbiter](flash_arbiter.md), entra antes dele.

## 2. Interface

### 2.1. Generics

| Generic | Tipo | Padrão | Significado |
| :--- | :--- | :--- | :--- |
| `slaves` | positive | 2 | Número de escravos |
| `window_bits` | natural de 26 a 29 | 26 | Bits baixos do endereço que a janela da memória cobre |
| `base_kib` | natural | 4 | Início da faixa do escravo 0 dentro da janela, em KiB, nas faixas contíguas |
| `bases_kib` | integer_vector | (0 => -1) | Início de cada faixa dentro da janela, em KiB, um elemento por escravo; o padrão, um elemento negativo, deixa as faixas contíguas |
| `hole_wait` | natural de 0 a 15 | 0 | Ciclos a mais antes do `o_ready` de um pedido fora de todas as faixas (seção 3.3) |
| `size_kib` | integer_vector | (1024, 1024) | Tamanho de cada faixa em KiB, um elemento por escravo, o escravo 0 primeiro |
| `late_rdata` | boolean_vector | (false, false) | Marca os escravos de dado atrasado (seção 3.4), um elemento por escravo, o escravo 0 primeiro |

Com um só escravo os vetores são escritos com associação por nome, como `(0 => 1024)`.

### 2.2. Portas do mestre

| Porta | Direção | Largura | Significado |
| :--- | :--- | ---: | :--- |
| `i_clk` | entrada | 1 | Clock do módulo |
| `i_rst` | entrada | 1 | Reset, ativo em 1 |
| `i_addr` | entrada | 32 | Endereço de byte do pedido |
| `i_rden` | entrada | 1 | Pedido de leitura |
| `i_line` | entrada | 1 | Pedido de linha de quatro palavras |
| `i_advance` | entrada | 1 | O pedido foi consumido neste ciclo |
| `o_ready` | saída | 1 | Pedido concluído |
| `o_busy` | saída | 1 | Algum escravo está ocupado |
| `o_rdata` | saída | 32 | Palavra lida (palavra 0 da linha) |
| `o_rdata_x` | saída | 96 | Palavras 1 a 3 da linha lida |

### 2.3. Portas dos escravos

Com $N$ escravos, o bit ou a fatia $i$ é do escravo $i$.

| Porta | Direção | Largura | Significado |
| :--- | :--- | ---: | :--- |
| `o_s_addr` | saída | 32 | Endereço do pedido, o mesmo para todos |
| `o_s_line` | saída | 1 | Pedido de linha, o mesmo para todos |
| `o_s_rden` | saída | $N$ | Pedido de leitura |
| `o_s_advance` | saída | $N$ | O pedido foi consumido |
| `i_s_ready` | entrada | $N$ | Pedido concluído |
| `i_s_busy` | entrada | $N$ | Escravo ocupado (padrão zeros) |
| `i_s_rdata` | entrada | $32N$ | Palavra lida |
| `i_s_rdata_x` | entrada | $96N$ | Palavras 1 a 3 da linha lida (padrão zeros) |

## 3. Comportamento

### 3.1. Faixas

Com $B$ igual a `base_kib`, $T_i$ o tamanho do escravo $i$ e $w$ igual a `window_bits`, o endereço $A$ pertence ao escravo $i$ conforme a expressão abaixo.

$$
K = \left\lfloor \frac{A \bmod 2^{w}}{1024} \right\rfloor, \qquad S_i = B + \sum_{j<i} T_j, \qquad S_i \le K < S_i + T_i
$$

Os bits do endereço a partir de $w$ são ignorados, porque o mesmo byte chega pelo endereço do mapa ou pelo alias que as caches usam. Toda faixa precisa caber na janela, o que a elaboração confere. Uma linha de 16 bytes nunca cruza duas faixas.

Com `bases_kib`, $S_i$ é o elemento $i$ dele em vez da soma, e `base_kib` não conta. As faixas podem vir em qualquer ordem e deixar buracos, e a elaboração recusa duas que se sobrepõem. Um endereço num buraco está fora de todas as faixas.

### 3.2. Endereço entregue ao escravo

O endereço segue aos escravos sem mudança. Um controlador que espera o deslocamento dentro do próprio chip o recebe com o início da faixa subtraído na ligação, $A - 1024\,S_i$. É o caso de um segundo chip de FLASH, que responde zero ao que passa do tamanho dele.

### 3.3. Transação

| Momento | Efeito |
| :--- | :--- |
| Ciclo do pedido | O escravo da faixa recebe a leitura |
| Borda do pedido | O escravo escolhido é registrado e vale até o fim, mesmo que o endereço mude |
| Ciclos seguintes | `o_ready` repete o do escravo escolhido |
| Borda em que `o_ready` e `i_advance` valem | A transação termina e o ciclo seguinte pode começar outra |

`o_ready` não sobe no ciclo do próprio pedido, então um escravo não pode responder nele. Com isso o endereço não tem caminho combinacional até `o_ready` nem até o dado lido. Uma linha de cache é uma transação só, com as quatro palavras entregues juntas.

Um pedido fora de todas as faixas não chega a escravo algum. `o_ready` sobe no ciclo seguinte ao do pedido, mais `hole_wait` ciclos, fica em 1 até o avanço, e o dado lido é zero.

Um mestre que copia a linha nos ciclos seguintes ao avanço, como as caches, conta que o dado não mude tão cedo, o que um chip garante com a latência dele. Um sistema em que o programa alcança endereços fora das faixas usa `hole_wait` de 3, o que mantém o dado anterior até o fim da cópia.

### 3.4. Dado lido

O mestre vê o dado do escravo do último pedido concluído, e zero depois do reset. A exceção é o ciclo do `o_ready`, em que o decodificador reproduz o que o escravo escolhido faria sozinho.

| Escravo | `late_rdata` | Dado durante o `o_ready` |
| :--- | :--- | :--- |
| Chip de FLASH, [FLASH NOR](../rom/nor_flash_ctrl.md) | false | O do pedido em andamento |
| [Ponte da SDRAM](../ram/sdram_cpu_bridge.md) | true | O do pedido anterior, mesmo que de outro escravo |
| Fora de todas as faixas | não se aplica | Zero |

Depois da borda do avanço, o dado é o do pedido concluído nos três casos.

### 3.5. Ocupado

`o_busy` é o ou de `i_s_busy`.

## 4. Integração

A instância abaixo junta dois chips, o primeiro de 1 MiB a partir de 4 KiB e o segundo de 8 MiB, este com a ponte da SDRAM.

```vhdl
u_range : entity work.mem_range_decoder
    generic map (
        slaves     => 2,
        base_kib   => 4,
        size_kib   => (1024, 8192),
        late_rdata => (false, true)
    )
```

O sistema de teste em [mem_range_system.vhd](../../../src/cache/SoC/sim/mem_range_system.vhd) liga o decodificador a dois chips de FLASH de latências diferentes e à ponte da SDRAM, com a subtração da seção 3.2 no segundo chip.

## 5. Verificação

Os testes são cocotb em `tests/python/unittests/cache`, registrados em `tests/python/tests.json`. A prova formal está em [blocks.md](../formal/blocks.md).

| Entrada de `tests.json` | Módulo de teste | O que cobre |
| :--- | :--- | :--- |
| `MemRangeDecoder` | [mem_range_decoder.py](../../../tests/python/unittests/cache/mem_range_decoder.py) | Três escravos de latências diferentes, um deles atrasado; bordas e travessia das faixas, pedidos fora de todas, alias, `o_ready` mantido, endereço que muda durante o pedido e tráfego aleatório de linhas e palavras |
| `MemRangeDecoderHoles` | o mesmo | Três faixas soltas, fora de ordem e com buracos, com `hole_wait` de 3 |
| `MemRangeDecoderOne` | o mesmo | Um só escravo, atrasado |
| `MemRangeSystem` | [mem_range_system.py](../../../tests/python/unittests/cache/mem_range_system.py) | Leitura em sequência através das três memórias, saltos entre elas e a latência própria de cada uma |

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../../LICENSE).
