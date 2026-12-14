# mem_range_decoder

🌐 [Português](../../pt-br/cache/mem_range_decoder.md) · [English](../../en/cache/mem_range_decoder.md)

## 1. Função do componente no SoC

O decodificador de faixas faz vários chips de memória parecerem um só, em faixas de endereço contíguas ou soltas, e escolhe pela faixa de endereço qual deles atende cada pedido. Ele serve a dois lugares do SoC, e em nenhum deles o SoC, as caches ou os controladores mudam.

| Lugar | Contrato do mestre e dos escravos | Configuração |
| :--- | :--- | :--- |
| Porta de FLASH | [chip de FLASH](../rom/flash_chip.md), só leitura | Portas de escrita sem conexão |
| Porta de dados da RAM | Dados do [chip de RAM](../ram/ram_chip.md), leitura e escrita | Escravos atrasados e `late_outside` verdadeiro |
| Porta de instruções da RAM | Instruções do [chip de RAM](../ram/ram_chip.md), só leitura | A mesma, com as portas de escrita sem conexão |

O bloco tem um só mestre. Na memória de instruções, o árbitro entre a busca e os dados ([flash_arbiter](flash_arbiter.md)) entra antes dele. Na memória de dados, cada porta do SoC tem o seu decodificador, e um chip de uma porta só recebe os dois pelo [ram_port_arbiter](../ram/ram_port_arbiter.md).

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
| `late_outside` | boolean | false | O pedido fora de todas as faixas segue o dado atrasado (seção 3.4) |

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
| `i_wren` | entrada | 1 | Pedido de escrita (padrão 0) |
| `i_wdata` | entrada | 32 | Dado de escrita, a palavra 0 da linha (padrão zeros) |
| `i_byteena` | entrada | 4 | Habilita de bytes da escrita (padrão zeros) |
| `i_wdata_x` | entrada | 96 | Palavras 1 a 3 da linha escrita (padrão zeros) |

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
| `o_s_wren` | saída | $N$ | Pedido de escrita |
| `o_s_wdata` | saída | 32 | Dado de escrita, o mesmo para todos |
| `o_s_byteena` | saída | 4 | Habilita de bytes, a mesma para todos |
| `o_s_wdata_x` | saída | 96 | Palavras 1 a 3 da linha escrita, as mesmas para todos |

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
| Ciclo do pedido | O escravo da faixa recebe a leitura ou a escrita |
| Borda do pedido | O escravo escolhido é registrado e vale até o fim, mesmo que o endereço mude |
| Ciclos seguintes | `o_ready` repete o do escravo escolhido |
| Borda em que `o_ready` e `i_advance` valem | A transação termina e o ciclo seguinte pode começar outra |

`o_ready` não sobe no ciclo do próprio pedido, então um escravo não pode responder nele. Com isso o endereço não tem caminho combinacional até `o_ready` nem até o dado lido. Uma linha de cache é uma transação só, com as quatro palavras entregues juntas.

Um pedido fora de todas as faixas não chega a escravo algum. `o_ready` sobe no ciclo seguinte ao do pedido, mais `hole_wait` ciclos, e fica em 1 até o avanço. A leitura devolve zero e a escrita é descartada.

Um mestre que copia a linha nos ciclos seguintes ao avanço, como as caches, conta que o dado não mude tão cedo, o que um chip garante com a latência dele. Um sistema em que o programa alcança endereços fora das faixas usa `hole_wait` de 3, o que mantém o dado anterior até o fim da cópia.

### 3.4. Dado lido

O mestre vê o dado do escravo da última leitura concluída, e zero depois do reset. A exceção é o ciclo do `o_ready`, em que o decodificador reproduz o que o escravo escolhido faria sozinho.

| Escravo | `late_rdata` | Dado durante o `o_ready` |
| :--- | :--- | :--- |
| Chip de FLASH, [FLASH NOR](../rom/nor_flash_ctrl.md) | false | O do pedido em andamento |
| [Ponte da SDRAM](../ram/sdram_cpu_bridge.md) | true | O do pedido anterior, mesmo que de outro escravo |
| Fora de todas as faixas, `late_outside` falso | não se aplica | Zero |
| Fora de todas as faixas, `late_outside` verdadeiro | não se aplica | O do pedido anterior |

Depois da borda do avanço de uma leitura, o dado é o do pedido concluído em todos os casos. Uma escrita não muda o dado que o mestre vê, nem no `o_ready` nem depois, então um escravo que aceita escrita não pode mudar o próprio dado lido nela.

### 3.5. Escrita

A escrita é uma transação como a leitura, com a mesma escolha de faixa e o mesmo fim. Só o `o_s_wren` do escravo escolhido sobe, e com os dois pedidos juntos vale a escrita, como no chip de RAM. A porta da memória de dados do SoC não tem habilita de bytes das palavras 1 a 3 de uma linha, e quem liga cada chip a fixa como faz com um chip só.

### 3.6. Ocupado

`o_busy` é o ou de `i_s_busy`.

## 4. Integração

A instância abaixo junta dois chips, o primeiro de 1 MiB a partir de 4 KiB e o segundo de 8 MiB, este com a ponte da SDRAM.

```vhdl
inst_range : entity work.mem_range_decoder
    generic map (
        slaves     => 2,
        base_kib   => 4,
        size_kib   => (1024, 8192),
        late_rdata => (false, true)
    )
```

O sistema de teste em [mem_range_system.vhd](../../../src/cache/SoC/sim/mem_range_system.vhd) liga o decodificador a dois chips de FLASH de latências diferentes e à ponte da SDRAM, com a subtração da seção 3.2 no segundo chip.

Na RAM, o decodificador de cada porta liga cada faixa ao chip dela como abaixo. O endereço de cada faixa leva a subtração da seção 3.2.

| Chip da faixa | Porta de dados | Porta de instruções |
| :--- | :--- | :--- |
| SDRAM | Ponte de dados | Ponte de instruções, as duas no árbitro da SDRAM |
| SRAM | Mestre A do `ram_port_arbiter` | Mestre B do mesmo árbitro |
| RAM emulada em bloco | Mestre A do `ram_port_arbiter` | Mestre B do mesmo árbitro |
| Modelo de chip de simulação | Porta de dados | Porta de instruções |

O sistema de teste em [dmem_range_system.vhd](../../../src/RAM/SoC/sim/dmem_range_system.vhd) monta os três primeiros casos atrás das duas portas.

## 5. Verificação

Os testes são cocotb em `tests/python/unittests/cache`, registrados em `tests/python/tests.json`. A prova formal está em [blocks.md](../formal/blocks.md).

| Entrada de `tests.json` | Módulo de teste | O que cobre |
| :--- | :--- | :--- |
| `MemRangeDecoder` | [mem_range_decoder.py](../../../tests/python/unittests/cache/mem_range_decoder.py) | Três escravos de latências diferentes, um deles atrasado; bordas e travessia das faixas, pedidos fora de todas, alias, `o_ready` mantido, endereço que muda durante o pedido, escritas dentro e fora das faixas e tráfego aleatório de linhas e palavras |
| `MemRangeDecoderHoles` | o mesmo | Três faixas soltas, fora de ordem e com buracos, com `hole_wait` de 3 |
| `MemRangeDecoderRamHoles` | o mesmo | As faixas soltas com os três escravos atrasados e `late_outside` verdadeiro |
| `MemRangeDecoderOne` | o mesmo | Um só escravo, atrasado |
| `MemRangeDecoderRam` | o mesmo | Três escravos atrasados e `late_outside` verdadeiro |
| `DmemRangeSystem`, `DmemRangeSystemSlow` | [dmem_range_system.py](../../../tests/python/unittests/ram/dmem_range_system.py) | Leitura e escrita nas três memórias de dados, habilita de bytes, fronteiras, fora de faixa, latências diferentes e as duas portas ao mesmo tempo |
| `MemRangeSystem` | [mem_range_system.py](../../../tests/python/unittests/cache/mem_range_system.py) | Leitura em sequência através das três memórias, saltos entre elas e a latência própria de cada uma |

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../../LICENSE).
