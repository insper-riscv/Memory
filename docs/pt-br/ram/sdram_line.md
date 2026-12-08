# Pedidos de linha do controlador da SDRAM

## 1. O que é um pedido de linha

Um pedido com `line = 1` move as quatro palavras que começam no endereço de palavra dado (seus dois bits baixos são ignorados), os 16 bytes de uma linha de cache, numa só abertura da linha de memória.

| Parte | Acesso de palavra | Acesso de linha |
| :--- | :--- | :--- |
| Comandos (página fechada) | ACTIVE, um READ ou WRITE com auto-precharge | ACTIVE, quatro READ ou WRITE com dois clocks de intervalo, auto-precharge no último |
| Comandos (página aberta) | READ ou WRITE direto se a linha está aberta, senão PRECHARGE e ACTIVE antes | os quatro READ ou WRITE com dois clocks de intervalo, sem auto-precharge, com o PRECHARGE e o ACTIVE antes se a linha não está aberta |
| Beats nos pinos de dados | 2 | 8, sem intervalo |
| Handshakes entre domínios de clock | 1 | 1 |
| Dados | `wdata`, `be`, `rdata` | palavra 0 como antes; palavras 1 a 3 em `wdata_x`, `be_x`, `rdata_x`, 32 bits cada, com a palavra 1 nos bits mais baixos |

As quatro palavras de uma linha ficam na mesma linha de memória e no mesmo banco, porque a linha de cache é alinhada em 16 bytes e a coluna são os bits baixos do endereço de palavra.

### 1.1. Linha larga de oito palavras

Com o generic `line_words` igual a 8, o controlador também atende um pedido de linha larga (`line = 1` e `line_wide = 1`), que move as oito palavras alinhadas em 32 bytes numa só abertura: ACTIVE, oito READ ou WRITE com dois clocks de intervalo (com `dq_width` igual a 16, 16 beats nos pinos, um comando por palavra) e auto-precharge no último na página fechada. As palavras 4 a 7 viajam em `wdata_y`, `be_y` e `rdata_y` (128 bits e 16 bits de habilita de bytes), com a palavra 4 nos bits mais baixos. A coluna do chip perde mais um bit baixo (três bits de palavra na linha em vez de dois), e as oito palavras ficam na mesma linha e no mesmo banco porque 32 bytes alinhados são no máximo 16 colunas de um chip de 1024 colunas. O último comando sai $7 \cdot \text{BEATS}$ clocks depois do primeiro (14 com `dq_width` igual a 16), bem depois de tRAS, então o auto-precharge não viola nenhum tempo do chip; o intervalo até o próximo ACTIVE é o maior entre tRC, $t_{RCD} + 7 B + CL + B + 2$ e $t_{RCD} + 8 B + t_{WR} + t_{RP}$, com $B$ os beats por palavra. O pedido de linha de quatro palavras continua valendo ao lado (a busca de instruções o usa), e com `line_words` igual a 4 o sinal `line_wide` é ignorado e nenhum registrador para as palavras 4 a 7 é gerado.

## 2. Tempo

| Item | Regra |
| :--- | :--- |
| Espaçamento dos comandos | 2 clocks, o tamanho de uma rajada de dois |
| Dado de leitura | O beat m (0 a 7, e até 15 numa linha larga) é amostrado CAS latency + 2 + m clocks depois do primeiro READ |
| Próximo ACTIVE depois de uma linha | O maior entre tRC, o último READ mais a latência CAS e a rajada, e o último WRITE mais a rajada, tWR e tRP |
| Modelo do chip | Aceita um segundo READ dois clocks depois do primeiro numa linha aberta; reprova a simulação em qualquer violação de tempo |

## 3. Onde é usado

O árbitro leva um pedido de linha do mestre A (a ponte do core) com as palavras extras e responde com as palavras extras; o mestre B (a porta de depuração) move uma palavra por vez. A ponte do core (`sdram_cpu_bridge`) recebe `line` com `rden` ou `wren` e mantém o contrato de que `rdata` e `rdata_x` só mudam em `mem_advance`.

Uma leitura de linha leva 7 clocks do core, contra 20 de quatro leituras de palavra no teste de sistema (clock do core 8 vezes mais lento que o da SDRAM).

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../../LICENSE).
