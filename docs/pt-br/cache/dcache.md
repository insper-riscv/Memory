# dcache

## 1. Função do componente no SoC

A dcache é a cache de dados do core. Fica no caminho de memória dos endereços da SDRAM e da FLASH, entre o estágio de memória do pipeline e uma porta de memória que move uma palavra por vez, uma linha de quatro palavras ou, com `line_words` igual a 8, uma linha de oito palavras. Os periféricos nunca passam por ela. O pipeline fica parado enquanto um acesso está em andamento, de modo que a cache atende um acesso por vez.

| Propriedade | Valor |
| :--- | :--- |
| Organização | Mapeamento direto, linhas de 16 bytes (quatro palavras) ou de 32 bytes (oito palavras, genérico `line_words`) |
| Tamanho | Genérico `size_bits` (4 KB por padrão) |
| Política de escrita | Write-back com write-allocate, ou write-through com write-around (genérico `write_through`) |
| Regiões atendidas | SDRAM e FLASH, distinguidas por um bit da tag |
| Leitura das RAMs | Registrada, como nas RAMs de bloco da FPGA |

A visão geral do caminho do core até a SDRAM, as medições de custo e as escolhas de projeto estão em [dcache_axi.md](../barramento/dcache_axi.md) e [dcache_axi_decisions.md](../barramento/dcache_axi_decisions.md). O motivo da política write-through nas plataformas com porta de debug está em [CACHE_HOST_COHERENCE.md](../bugs/CACHE_HOST_COHERENCE.md).

## 2. Interface

### 2.1. Generics

| Generic | Tipo | Padrão | Significado |
| :--- | :--- | :--- | :--- |
| `size_bits` | positive | 32768 | Tamanho da cache em bits, potência de dois de pelo menos duas linhas (256 com `line_words` igual a 4, 512 com 8). 32768 é 4 KB e 4096 é 4 kbit |
| `window_bits` | natural de 26 a 29 | 26 | Largura da janela de endereços da cache: $2^{\texttt{window\_bits}}$ bytes (26 é 64 MiB, 27 é 128 MiB). A tag guarda os bits abaixo dela |
| `base_sdram` | vetor de 6 bits | `010000` | Bits 31 a 26 dos endereços da SDRAM no lado da memória (0x40000000); entram só os bits de 31 até `window_bits` |
| `base_flash` | vetor de 6 bits | `001000` | Bits 31 a 26 dos endereços da FLASH no lado da memória (0x20000000); entram só os bits de 31 até `window_bits` |
| `flash_base_kib` | natural | 524288 | Base da região da FLASH em KiB; o que cai nela é tratado como FLASH (0x20000000) |
| `flash_end_kib` | natural | 1048576 | Fim exclusivo da região da FLASH em KiB (0x40000000) |
| `write_through` | boolean | falso | Verdadeiro faz todo store ir também à memória e a falha de store não trazer a linha |
| `write_buffer` | natural de 0 a 16 | 0 | Palavras da fila de escrita entre o core e a memória; exige `write_through`, e 0 não tem fila |
| `scratch_kib` | natural de 0 a 256 | 0 | Tamanho em KiB da memória interna dentro da janela da SDRAM, uma potência de dois; 0 não tem memória interna |
| `scratch_base_kib` | natural | 0 | Base da memória interna em KiB, um múltiplo do tamanho dela |
| `hit_latency` | natural de 1 a 2 | 2 | Clocks de um acerto. Com 2, a cache lê as RAMs no ciclo do acesso; com 1, lê um ciclo antes com `i_addr_nx` e o acerto fica pronto um clock mais cedo (seção 3.12). Com 2, o hardware é o de sempre |
| `line_words` | positive de 4 a 8 | 4 | Palavras de cada linha, 4 ou 8. Com 8, a falta e a escrita de volta de uma linha da SDRAM são um pedido de linha larga numa só abertura da linha do chip; com 4, o hardware é o de sempre |

### 2.2. Portas do lado do core

| Porta | Direção | Largura | Significado |
| :--- | :--- | ---: | :--- |
| `i_clk` | entrada | 1 | Clock do módulo |
| `i_rst` | entrada | 1 | Reset, ativo em 1; invalida todas as linhas |
| `i_addr` | entrada | 32 | Endereço do acesso |
| `i_wdata` | entrada | 32 | Dado de escrita |
| `i_byteena` | entrada | 4 | Habilita de bytes da escrita, um bit por byte |
| `i_rden` | entrada | 1 | Pedido de leitura |
| `i_wren` | entrada | 1 | Pedido de escrita |
| `i_addr_nx` | entrada | 32 | Endereço que `i_addr` terá no próximo avanço do pipeline (o `o_ex_ea` do núcleo); só é usado com `hit_latency` igual a 1 e pode ficar em 0 com 2 |
| `i_mem_advance` | entrada | 1 | O pipeline avançou, o acesso concluído pode ser liberado |
| `o_ready` | saída | 1 | Acesso concluído; permanece em 1 até `i_mem_advance` |
| `o_rdata` | saída | 32 | Dado lido; só muda na borda em que o pipeline avança |
| `i_flush` | entrada | 1 | Pede a escrita de todas as linhas sujas; um pulso basta |
| `i_invalidate` | entrada | 1 | Em 1 no mesmo ciclo de `i_flush`, derruba todas as linhas depois da escrita de volta (padrão 0) |
| `i_bypass` | entrada | 1 | O acesso não passa pela cache (padrão 0) |
| `o_miss` | saída | 1 | Pulso de um ciclo no início de cada preenchimento de linha |
| `i_inval_region` | entrada | 1 | Pulso que derruba as linhas limpas da região de `i_inval_first` a `i_inval_last` (padrão 0) |
| `i_inval_first` | entrada | 32 | Primeiro endereço de byte da região a derrubar (padrão 0) |
| `i_inval_last` | entrada | 32 | Último endereço de byte da região a derrubar, incluído (padrão 0) |
| `o_flush_done` | saída | 1 | Pulso de um ciclo ao fim do flush |
| `o_busy` | saída | 1 | Há flush pendente ou em andamento |

### 2.3. Portas do lado da memória

| Porta | Direção | Largura | Significado |
| :--- | :--- | ---: | :--- |
| `o_d_addr` | saída | 32 | Endereço do pedido, com a base da região nos bits 31 a `window_bits` |
| `o_d_wdata` | saída | 32 | Dado de escrita (palavra 0 numa escrita de linha) |
| `o_d_byteena` | saída | 4 | Habilita de bytes da escrita |
| `o_d_rden` | saída | 1 | Pedido de leitura |
| `o_d_wren` | saída | 1 | Pedido de escrita |
| `o_d_line` | saída | 1 | O pedido é de uma linha de quatro palavras, ou de oito com `o_d_line_wide` |
| `o_d_line_wide` | saída | 1 | Com `o_d_line`, a linha tem oito palavras alinhadas em 32 bytes; só sobe com `line_words` igual a 8, e nunca num pedido à FLASH |
| `o_d_wdata_x` | saída | 96 | Palavras 1 a 3 do dado de escrita da linha |
| `o_d_wdata_y` | saída | 128 | Palavras 4 a 7 do dado de escrita da linha larga (zeros com `line_words` igual a 4) |
| `o_d_advance` | saída | 1 | Igual a `i_d_ready`; a cache consome a resposta no mesmo ciclo |
| `i_d_ready` | entrada | 1 | Pedido concluído |
| `i_d_rdata` | entrada | 32 | Dado lido (palavra 0 numa leitura de linha) |
| `i_d_rdata_x` | entrada | 96 | Palavras 1 a 3 da linha lida (padrão zeros) |
| `i_d_rdata_y` | entrada | 128 | Palavras 4 a 7 da linha larga lida (padrão zeros) |

## 3. Comportamento

### 3.1. Divisão do endereço

Com $L$ palavras por linha (`line_words`), $B = \log_2 L + 2$ bits de deslocamento dentro da linha e $I = \log_2(\texttt{size\_bits}) - B - 5$ bits de índice, a cache tem $2^I$ linhas e o endereço se divide como na tabela. Com $L = 4$ vale $B = 4$ e $I = \log_2(\texttt{size\_bits}) - 7$; com $L = 8$ vale $B = 5$ e a palavra na linha ocupa três bits.

| Campo | Bits do endereço | Largura |
| :--- | :--- | ---: |
| Palavra na linha | $B-1$ a 2 | $B-2$ |
| Índice | $I+B-1$ a $B$ | $I$ |
| Tag | `window_bits`$-1$ a $I+B$ | $W-B-I$ |
| Região | Calculada a partir de `flash_base_kib` e `flash_end_kib`; vira o bit mais significativo da tag | 1 |

$$
\text{TAG\_BITS} = W + 1 - B - I
$$

Aqui $W$ é `window_bits`. Os bits de 31 a $W$ não são guardados. Num pedido ao lado da memória, a cache os reconstrói com os bits de 5 a $W-26$ de `base_flash` (região da FLASH) ou `base_sdram`. Com o tamanho padrão e `window_bits` igual a 26, $I = 8$ (256 linhas) e a tag tem 15 bits; com 27, a janela cobre os 128 MiB da SDRAM da DE2-115 e a tag tem 16 bits. A largura é fixada em geração pelo mapa da plataforma (`D_CACHE_WINDOW_BITS`).

A escolha da base, no preenchimento e na escrita de volta, usa o bit mais significativo da tag (o bit de região), para qualquer tamanho.

### 3.2. Contrato do lado do core

O acesso fica em `i_addr`, `i_wdata`, `i_byteena`, `i_rden` e `i_wren` enquanto o estágio de memória está parado. `o_ready` sobe quando o acesso termina e permanece em 1 até `i_mem_advance`. `o_rdata` recebe o dado lido só na borda em que `i_mem_advance` conclui um acesso de leitura.

### 3.3. Máquina de estados

| Grupo | Estados | Função |
| :--- | :--- | :--- |
| Acesso | `S_IDLE`, `S_LOOK`, `S_DONE` | Espera, consulta das RAMs e entrega do resultado |
| Escrita de volta | `S_WB_RD`, `S_WB_CAP`, `S_WB_REQ`, `S_WB_WAIT` | Lê as palavras da linha suja (quatro ou oito) e as escreve na memória num pedido de linha |
| Preenchimento | `S_FILL_REQ`, `S_FILL_WAIT`, `S_FILL_GET` | Pede a linha e grava as palavras nas RAMs |
| Flush | `S_FL_TAG`, `S_FL_CHK`, `S_FL_NEXT` | Varre as linhas uma a uma |
| Escrita direta | `S_WT_REQ`, `S_WT_WAIT` | Repassa o store de uma palavra à memória |
| Sem cache | `S_BY_REQ`, `S_BY_WAIT`, `S_BY_GET` | Lê uma palavra da memória sem consultar a cache |

Em `S_IDLE`, um flush pendente tem prioridade sobre um acesso. Em `S_LOOK`, a decisão segue a ordem da tabela.

| Ordem | Condição | Próximo estado | Efeito |
| ---: | :--- | :--- | :--- |
| 1 | `i_bypass` em 1 e `i_wren` em 0 | `S_BY_REQ` | Load de uma palavra direto da memória |
| 2 | `i_wren` em 1 e (`write_through` ou endereço na FLASH ou `i_bypass` em 1) | `S_WT_REQ` | Store repassado à memória |
| 3 | Acerto | `S_DONE` | Load guarda a palavra lida; store marca a linha como suja |
| 4 | Falha, linha válida e suja | `S_WB_RD` | Escrita de volta e depois preenchimento |
| 5 | Falha, linha limpa ou inválida | `S_FILL_REQ` | Preenchimento |

O acerto é a validade da linha com a tag lida igual à tag do endereço. A validade e a marca de linha suja são lidas em registradores na mesma borda que a tag, e uma invalidação por região aplicada nessa borda impede o acerto, de modo que a seleção da linha entre todas as linhas da cache não fica no caminho do acerto. Essa seleção é dividida pelo registrador: antes dele sai a posição dentro de cada grupo de linhas, pelos bits baixos do índice, e depois dele sai o grupo, pelos bits altos. Num store que segue a ordem 2 e acerta, as RAMs também recebem a palavra, exceto se o endereço está na FLASH ou se `i_bypass` está em 1. A palavra do store que acerta é escrita nas RAMs no ciclo seguinte ao `S_LOOK`, a partir do endereço, do dado e dos habilita de bytes registrados nesse ciclo, de modo que o acerto, que depende da tag lida, alimenta só registradores e não a habilitação de escrita das RAMs. A escrita termina antes da consulta do acesso seguinte, então o resultado e a latência do acesso não mudam. Um store à FLASH nunca altera a cache, nem num acerto nem numa falha; ele só é repassado à memória, onde o roteador de região o conclui sem efeito.

Terminado o preenchimento, a máquina volta a `S_IDLE` e refaz a consulta, de modo que o acesso que causou a falha é atendido como acerto. Num store sem `write_through`, isso marca a linha como suja (write-allocate).

### 3.4. Latências

Contadas em ciclos de `i_clk`, do ciclo em que o acesso aparece com a máquina em `S_IDLE` até o primeiro ciclo com `o_ready` em 1. Seja $k$ o número de ciclos que a memória leva para responder, contado nos ciclos de espera do estado correspondente ($k \ge 1$).

| Acesso | Ciclos |
| :--- | :--- |
| Acerto de load ou store (sem escrita direta) | $2$ ($1$ com `hit_latency` igual a 1 e a leitura adiantada válida) |
| Falha com linha limpa ou inválida | $9 + k$ |
| Falha com linha suja | $18 + k_w + k_r$, com $k_w$ na escrita de volta e $k_r$ no preenchimento |
| Store com escrita direta | $3 + k$ |
| Load sem cache | $4 + k$ |

O ciclo extra do load sem cache é o de `S_BY_GET`, que lê `i_d_rdata` um ciclo depois de `i_d_ready`, porque o dado só muda na borda em que a memória avança. A mesma regra vale no preenchimento, onde `S_FILL_GET` percorre as palavras 0 a 3 em quatro ciclos.

### 3.5. Escrita de volta

Cada palavra da linha é lida da RAM (`S_WB_RD` e `S_WB_CAP`, dois ciclos por palavra) e acumulada em um registrador de $32 L$ bits. O pedido de linha usa o endereço $\text{base} \,\Vert\, \text{tag} \,\Vert\, \text{índice} \,\Vert\, 0_B$, com a palavra 0 em `o_d_wdata`, as palavras 1 a 3 em `o_d_wdata_x` e, com `line_words` igual a 8, as palavras 4 a 7 em `o_d_wdata_y` e `o_d_line_wide` em 1. Ao receber `i_d_ready`, a linha fica limpa. Se a escrita de volta nasceu de um flush, a varredura segue; senão, segue o preenchimento.

### 3.6. Linha de oito palavras

Com `line_words` igual a 8, a falta de uma linha da SDRAM é um único pedido de linha larga (`o_d_line` e `o_d_line_wide` em 1, endereço alinhado em 32 bytes), e o preenchimento grava as oito palavras (as quatro últimas vêm de `i_d_rdata_y`) em oito ciclos de `S_FILL_GET`. O custo fixo do pedido (ACTIVE, tRCD, latência CAS e travessia de clocks) é pago uma vez para 32 bytes, em vez de duas para os mesmos 32 bytes em duas linhas de 16 bytes, e a segunda metade da linha vem de graça para uma leitura sequencial.

A FLASH não tem pedido de linha larga: uma falta numa linha da FLASH faz dois pedidos de linha de quatro palavras seguidos (`o_d_line_wide` em 0), a primeira metade em `base` e a segunda em `base + 16`, e a linha só é validada depois da segunda. O pulso `o_miss` sai uma vez por linha. A invalidação por região (3.7) e o endereço de linha passam a ser de 32 bytes.

### 3.7. Flush e invalidate

| Passo | Descrição |
| :--- | :--- |
| Pedido | Um ciclo com `i_flush` em 1 registra o pedido, e `o_busy` sobe no ciclo seguinte. O valor de `i_invalidate` no último ciclo de `i_flush` decide se a varredura derruba as linhas |
| Início | Em `S_IDLE`, antes de qualquer acesso que espere. Um acesso já em `S_LOOK` ou adiante termina antes, e um acesso que chega depois espera o fim |
| Varredura | Para cada linha, `S_FL_TAG`, `S_FL_CHK` e `S_FL_NEXT`; uma linha válida e suja passa antes pela escrita de volta |
| Fim | Ao fim da última linha, `o_flush_done` pulsa e `o_busy` cai no mesmo ciclo; com invalidate, todas as linhas ficam inválidas |

A varredura de uma cache sem linhas sujas leva $3 \cdot 2^I$ ciclos, mais o ciclo de partida. Um novo `i_flush` durante a varredura agenda mais uma varredura. `i_invalidate` sozinho, sem `i_flush`, não tem efeito.

### 3.8. Invalidação por região

Um pulso em `i_inval_region` derruba as linhas **limpas** dos endereços de `i_inval_first` a `i_inval_last`, que é o que o controlador de FLASH pede ao fim de um apagar ou gravar. A cache guarda a tag, não o endereço completo, então derruba por índice: toda linha limpa cujo índice contém algum endereço da região, inclusive a de outra região com o mesmo índice. Com $N$ linhas na região e $L$ linhas na cache, a região derruba as linhas de índice $i$ tais que

$$
(i - i_{primeira}) \bmod L < N \qquad \text{ou} \qquad N \ge L
$$

em que $i_{primeira}$ é o índice do endereço `i_inval_first`. Uma região com `i_inval_last` menor que `i_inval_first` não tem efeito.

1. Uma linha suja nunca é derrubada. Só a SDRAM tem linhas sujas, e a FLASH nunca é escrita pela cache.
2. O pedido é registrado e aplicado no ciclo seguinte; nenhuma linha da região acerta a partir do terceiro ciclo depois do pulso.
3. Um preenchimento em andamento cuja linha cai na região não valida a linha. O acesso que a pediu volta a `S_IDLE`, consulta de novo, falha e traz a linha outra vez, já com o dado novo.

### 3.9. Pulso de falha

`o_miss` fica em 1 em `S_FILL_REQ`, um ciclo por preenchimento. Loads sem cache e escritas diretas não geram pulso.

### 3.10. Fila de escrita

Com `write_buffer` maior que zero, um store que chega a `S_WT_REQ` entra numa fila de `write_buffer` palavras (endereço de memória, dado e habilita de bytes) e a máquina segue direto a `S_DONE`, sem esperar a memória. Um bloco de escrita da própria cache esvazia a fila na ordem, uma palavra por vez, no mesmo contrato de pedido e `i_d_ready` do lado da memória. Com a fila cheia, o store espera em `S_WT_REQ` uma vaga.

| Situação | Comportamento |
| :--- | :--- |
| Preenchimento de linha e load sem cache | O pedido só sai com a fila vazia e o bloco de escrita parado, então nenhum load passa à frente de um store e a memória vê os stores na ordem do programa |
| Flush | O flush só termina, e `o_busy` só cai, com a fila vazia |
| Store com a fila livre | , no lugar de  + k0

### 3.11. Memória interna

Com `scratch_kib` maior que zero, os endereços de `scratch_base_kib` a `scratch_base_kib + scratch_kib` KiB são atendidos por RAMs de bloco da própria cache, uma por faixa de byte, sem passar pela tag, pelas linhas nem pela memória. A janela é alinhada ao próprio tamanho, então a seleção compara só os bits do endereço acima do endereço de palavra. Em `S_LOOK` o acesso à janela tem prioridade sobre as demais decisões e vai a `S_DONE`; a leitura entrega a palavra lida das RAMs e a escrita fica registrada e é aplicada no ciclo seguinte, como a escrita de um acerto. A latência é a de um acerto, 2 ciclos.

A memória interna guarda só o que o programa escreve depois do reset, porque o hospedeiro carrega a SDRAM por trás da cache e não enxerga a janela. Um acesso a ela nunca gera pedido à memória e não altera a cache.

### 3.12. Acerto de um clock

Com `hit_latency` igual a 1, as RAMs de dados e de tags e a memória interna são lidas um ciclo antes do acesso, com `i_addr_nx`, que é o endereço efetivo do acesso que está em EX (a saída do somador da ULA, `o_ex_ea` do núcleo). A leitura adiantada acontece em `S_IDLE` sem pedido e em `S_DONE`, os dois estados em que o próximo acesso pode chegar; com um pedido em `S_IDLE`, as RAMs leem o endereço do pedido, como no caminho de dois clocks.

No primeiro ciclo de um acesso, a tag lida adiantada, comparada com a do `i_addr`, e o bit de validade, lido junto com a tag de uma RAM de um bit (`valid_ram`), decidem o acerto, sem mux largo no caminho. O estado seguinte é `S_DONE`, e `o_ready` sobe no ciclo seguinte a partir de um registrador, sem caminho combinacional da RAM até o ready. Um store de escrita direta com a fila livre entra nela nesse mesmo primeiro ciclo.

A cache confere sozinha que a leitura adiantada vale. Ela só é usada quando o índice e a palavra de `i_addr` são os do `i_addr_nx` registrado, quando o último ciclo foi de leitura adiantada e quando nenhuma escrita na RAM caiu na mesma borda e na mesma palavra (o load logo depois de um store à mesma palavra lê o dado velho). Fora disso, e na falha de cache, o acesso segue o caminho de dois clocks (`S_IDLE`, `S_LOOK`, `S_DONE`), então um `i_addr_nx` errado, um acesso que cruza a palavra, uma falha, um flush ou uma invalidação por região só perdem o ganho e nunca mudam o dado devolvido. O vetor `valid` continua sendo a validade do caminho de dois clocks. `valid_ram` vale 1 só para a linha válida que um preenchimento ou um acerto do caminho de dois clocks marcou; o reset, o flush com `i_invalidate` e a invalidação por região a zeram por uma varredura de uma linha por ciclo (`fast_off`), e enquanto ela roda a leitura adiantada fica desligada e os acessos seguem o caminho de dois clocks. Por isso a invalidação por região vale, para a leitura adiantada, a partir do ciclo seguinte ao pulso.

| Caminho | Ciclos do acesso em MEM |
| :--- | ---: |
| Acerto com a leitura adiantada válida | 2 |
| Acerto sem ela (caminho de dois clocks) | 3 |

O núcleo já entrega o `o_ex_ea`, de modo que o SoC liga `o_ex_ea` a `i_addr_nx` e escolhe `hit_latency` pelo generic `dcache_hit_latency`.

## 4. Integração

| Instância | Arquivo | Conexão |
| :--- | :--- | :--- |
| `inst_cache` | `ext_axi_interconnect` do repositório Insper-RISC-V | Lado da memória ligado ao mestre AXI4 (`axi_master_bridge`) por um multiplexador com o acesso direto do core; `i_flush` recebe o pedido do periférico 7 e `i_invalidate` o bit 1 do dado escrito nele; `i_bypass` fica no padrão |
| `inst_cache` | `src/cache/SoC/sim/sdram_dcache_system.vhd` | Lado da memória ligado a `axi_master_bridge`, `axi_slave_word_bridge` e ao controlador de SDRAM, para simulação |

No interconector, os generics de região ficam nos padrões e apenas `base_sdram` e `write_through` são repassados. Os acessos a periféricos e à última janela de 4 KB da SDRAM não chegam à cache, pois o interconector os desvia. O arranjo completo do caminho está em [dcache_axi.md](../barramento/dcache_axi.md), e a disputa pelo mestre AXI4 entre a cache e o acesso direto do core em [CACHE_MASTER_SHARING.md](../bugs/CACHE_MASTER_SHARING.md).

Para a FLASH, o lado da memória da cache pode passar por um [mem_region_router](mem_region_router.md), que separa SDRAM e FLASH e conclui sem efeito os stores à FLASH. A busca de instruções usa a [icache](icache.md).

## 5. Verificação

Os testes são cocotb em `tests/python/unittests/cache`, registrados em `tests/python/tests.json`. A prova formal está em `formal/dcache/` (ver [blocks](../formal/blocks.md)).

| Entrada de `tests.json` | Módulo de teste | O que cobre |
| :--- | :--- | :--- |
| `DataCache` | [data_cache.py](../../../tests/python/unittests/cache/data_cache.py) | Escrita e leitura de volta, latência de acerto e de falha, habilita de bytes, estabilidade de `o_ready` e `o_rdata`, evicção com escrita de volta, tráfego aleatório, flush mantendo as linhas válidas; compara a memória do chip com uma cópia em Python |
| `DataCacheWriteThrough` | [data_cache_write_through.py](../../../tests/python/unittests/cache/data_cache_write_through.py) | Store chega ao chip sem flush, falha de store não traz a linha, acerto atualiza linha e chip, tráfego aleatório |
| `DataCacheFlash` | [data_cache_flash.py](../../../tests/python/unittests/cache/data_cache_flash.py) | Load da FLASH em cache, store nunca altera a linha da FLASH, regiões sem alias, store à SDRAM ainda atualiza a linha, `i_bypass` em load e store, um pulso de falha por linha |
| `DataCacheRegion` | [data_cache_region.py](../../../tests/python/unittests/cache/data_cache_region.py) | Invalidação por região no modo write-back: derruba só a linha da região, região de várias linhas com volta do índice, linha suja do mesmo índice preservada, região do tamanho da cache, região invertida, preenchimento em andamento dentro da região não valida a linha |
| `DataCacheSmall` | [data_cache_small.py](../../../tests/python/unittests/cache/data_cache_small.py) | `size_bits` igual a 4096 com `write_through`, capacidade de 32 linhas e conflito a 512 bytes; usa apenas endereços da SDRAM |
| `DataCacheWriteBuffer` | [data_cache_write_buffer.py](../../../tests/python/unittests/cache/data_cache_write_buffer.py) | Store completa sem esperar o chip, load depois de store vê o dado, rajada maior que a fila, tráfego aleatório com máscaras de bytes com o chip conferido depois de cada flush |
| `DataCacheScratch` | [data_cache_scratch.py](../../../tests/python/unittests/cache/data_cache_scratch.py) | Acesso à janela na latência de um acerto e sem chegar ao chip, habilita de bytes e palavras sem alias, vizinhos da janela passam pela cache |
| `DataCachePipe`, `DataCachePipeWriteBuffer`, `DataCachePipeHit2`, `DataCachePipeWriteBufferHit2` | [data_cache_hit1.py](../../../tests/python/unittests/cache/data_cache_hit1.py) | Um modelo do pipeline do núcleo (EX e MEM, bolhas, paradas de fora, endereço adiantado certo e errado) conduz a cache: dado de cada load contra uma cópia em Python, um clock de parada por acerto, load depois de store à mesma palavra e a outra palavra, conflitos de índice, flush, memória interna e flush com invalidate depois de o chip mudar por trás da cache; os quatro valem para `hit_latency` 1 e 2 |
| Todos os `DataCache*Hit1` | Os mesmos módulos de teste acima, com `hit_latency` igual a 1: `access` entrega o `i_addr_nx` um ciclo antes do pedido |
| `DataCacheLine8`, `DataCacheLine8Dq32`, `DataCacheLine8Cl2`, `DataCacheWriteThroughLine8`, `DataCacheWriteBufferLine8`, `DataCacheScratchLine8` | Os mesmos módulos de teste acima, com `line_words` igual a 8, sem nenhuma alteração (chip de 16 e de 32 bits, latência CAS 2 e 3, write-through, fila de escrita e memória interna) |
| `DataCacheLine8System`, `DataCacheLine8System32`, `DataCacheLine8SystemCl2` | [data_cache_line8_system.py](../../../tests/python/unittests/cache/data_cache_line8_system.py) | Conta os comandos do controlador: uma falta limpa é um ACTIVE e oito READ, uma falta suja são dois ACTIVE, oito WRITE e oito READ; as oito palavras voltam ao chip antes do flush, máscaras de bytes nas oito palavras, flush e tráfego aleatório comparado com a cópia em Python |
| `DataCacheLine8Unit` | [data_cache_line8.py](../../../tests/python/unittests/cache/data_cache_line8.py) | Lado da memória com um modelo em Python: pedido largo alinhado em 32 bytes na SDRAM, duas buscas de quatro palavras na FLASH, escrita de volta larga, flush com e sem invalidate, invalidação por região em linhas de 32 bytes, bypass, store à FLASH e tráfego aleatório |

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../../LICENSE).
