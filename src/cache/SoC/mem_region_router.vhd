-- =============================================================================
-- Roteador de região dos pedidos de uma cache
--
-- Leva o pedido de um mestre (o lado da memória de uma cache) para a SDRAM ou para
-- a memória de instruções conforme o endereço esteja na região de instruções, [instr_base_kib, instr_end_kib), e
-- devolve o ready e o dado da região escolhida. O contrato é o da ponte da SDRAM: o pedido fica no barramento
-- até ready, ready é um nível que só cai com advance, e o dado lido só muda no
-- pedido seguinte. A escolha é combinacional sobre o endereço, que o mestre
-- mantém estável durante o pedido.
--
-- Dois pedidos à memória de instruções não chegam ao chip. Um store (i_wren) é concluído aqui, sem
-- efeito, como num chip protegido contra escrita; e uma leitura fora da janela de 1 MB
-- (a partir de instr_base_kib + instr_window_kib) devolve zero. Nos dois casos ready
-- sobe um clock depois do pedido e fica em nível até advance. O mestre baixa o
-- pedido na borda em que vê ready, como as caches fazem.
--
-- Para uma cache só de leitura, i_wren fica em '0' e o caso do store não ocorre.
--
-- hold_rdata: com um mestre que não guarda o dado lido (o núcleo ligado direto, sem cache de dados), o endereço
-- continua mudando depois que o pedido termina, e escolher o dado lido por ele faria o estágio de write-back ler
-- a região errada. Com hold_rdata, o_rdata e o_rdata_x seguem a região do último pedido concluído (o_ready e
-- i_advance em '1' com i_rden ou i_wren), registrada na mesma borda em que o chip troca o dado lido, e não
-- mudam até o próximo pedido concluir. Sem hold_rdata a escolha é combinacional sobre o endereço, o que basta
-- a uma cache, que guarda o dado ao terminar o pedido.
-- =============================================================================

library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;
use work.config_pkg.all;
use work.cache_pkg.all;

entity mem_region_router is
    generic (
        -- Base, em KiB, da região de instruções (0x20000000 por padrão). Origem: o espaço de endereços da
        -- região de instruções que as caches do Memory enxergam, não o mapa do Core, por isso o padrão
        -- difere dos defaults do Core.
        instr_base_kib   : natural := 524288;
        -- Fim exclusivo, em KiB, da região de instruções (0x40000000 por padrão). Origem: o espaço de
        -- endereços da região de instruções que as caches do Memory enxergam, não o mapa do Core, por isso o
        -- padrão difere dos defaults do Core.
        instr_end_kib    : natural := 1048576;
        -- Tamanho, em KiB, da janela que o chip da FLASH atende a partir da base; a leitura além dela devolve zero.
        instr_window_kib : natural := 1024;
        -- O dado lido segue a região do último pedido concluído, e não o endereço atual (mestre sem cache de dados).
        hold_rdata     : boolean := false
    );
    port (
        -- Clock do módulo.
        i_clk : in    std_logic;
        -- Reset, ativo em '1'.
        i_rst : in    std_logic;

        -- Mestre: endereço do pedido.
        i_addr    : in    addr_st;
        -- Mestre: dado de escrita (palavra 0).
        i_wdata   : in    word_st;
        -- Mestre: habilita de bytes da escrita.
        i_byteena : in    std_logic_vector(XLEN / 8 - 1 downto 0);
        -- Mestre: pedido de leitura ('1').
        i_rden    : in    std_logic;
        -- Mestre: pedido de escrita ('1').
        i_wren    : in    std_logic;
        -- Mestre: pedido de linha de quatro palavras ('1').
        i_line    : in    std_logic;
        -- Mestre: palavras 1 a 3 do dado de escrita da linha.
        i_wdata_x : in    std_logic_vector(3 * XLEN - 1 downto 0) := (others => '0');
        -- Mestre: o pedido foi consumido neste ciclo.
        i_advance : in    std_logic;
        -- Mestre: pedido concluído, o dado lido é válido ('1').
        o_ready   : out   std_logic;
        -- Mestre: palavra lida (a palavra 0 da linha).
        o_rdata   : out   word_st;
        -- Mestre: palavras 1 a 3 da linha lida.
        o_rdata_x : out   std_logic_vector(3 * XLEN - 1 downto 0);

        -- SDRAM: endereço do pedido.
        o_s_addr    : out   addr_st;
        -- SDRAM: dado de escrita (palavra 0).
        o_s_wdata   : out   word_st;
        -- SDRAM: habilita de bytes da escrita.
        o_s_byteena : out   std_logic_vector(XLEN / 8 - 1 downto 0);
        -- SDRAM: pedido de leitura ('1' só para endereços da SDRAM).
        o_s_rden    : out   std_logic;
        -- SDRAM: pedido de escrita ('1' só para endereços da SDRAM).
        o_s_wren    : out   std_logic;
        -- SDRAM: pedido de linha.
        o_s_line    : out   std_logic;
        -- SDRAM: palavras 1 a 3 do dado de escrita da linha.
        o_s_wdata_x : out   std_logic_vector(3 * XLEN - 1 downto 0);
        -- SDRAM: o pedido foi consumido (só para endereços da SDRAM).
        o_s_advance : out   std_logic;
        -- SDRAM: pedido concluído.
        i_s_ready   : in    std_logic;
        -- SDRAM: palavra lida.
        i_s_rdata   : in    word_st;
        -- SDRAM: palavras 1 a 3 da linha lida.
        i_s_rdata_x : in    std_logic_vector(3 * XLEN - 1 downto 0) := (others => '0');

        -- Instruções: endereço do pedido.
        o_imem_addr    : out   addr_st;
        -- Instruções: pedido de leitura ('1' só para leituras de instruções dentro da janela).
        o_imem_rden    : out   std_logic;
        -- Instruções: pedido de linha.
        o_imem_line    : out   std_logic;
        -- Instruções: o pedido foi consumido (só para endereços de instruções).
        o_imem_advance : out   std_logic;
        -- Instruções: pedido concluído.
        i_imem_ready   : in    std_logic;
        -- Instruções: palavra lida.
        i_imem_rdata   : in    word_st;
        -- Instruções: palavras 1 a 3 da linha lida.
        i_imem_rdata_x : in    std_logic_vector(3 * XLEN - 1 downto 0) := (others => '0')
    );
end entity mem_region_router;

architecture rtl of mem_region_router is

    -- O pedido é da memória de instruções.
    signal is_instr    : std_logic;
    -- O endereço está além da janela que o chip da FLASH atende.
    signal beyond      : std_logic;
    -- O pedido de instruções é concluído aqui (store ou leitura fora da janela).
    signal is_local    : std_logic;
    -- O pedido local já foi visto, ready sobe e fica até advance.
    signal local_ready : std_logic := '0';
    -- Região que escolhe o dado lido: a do endereço atual, ou a do último pedido concluído com hold_rdata.
    signal rd_instr    : std_logic;
    -- Idem para o dado local (zero).
    signal rd_local    : std_logic;
    -- Pedido concluído da região do endereço atual.
    signal ready_sel   : std_logic;

begin

    -- A palavra do núcleo tem XLEN bits, mas a linha de 4 palavras, o mapa de bits do endereço e a largura física do
    -- dispositivo deste bloco supõem a palavra de 32 bits e só elaboram com XLEN = 32.
    assert XLEN = 32
        report "este bloco só elabora com XLEN = 32"
        severity failure;

    is_instr <= in_window(i_addr, instr_base_kib, instr_end_kib);
    beyond   <= '1' when resize(unsigned(i_addr), KIB_ADDR_BITS) >=
                          shift_left(to_unsigned(instr_base_kib + instr_window_kib, KIB_ADDR_BITS), 10) else '0';
    is_local <= is_instr and (i_wren or (i_rden and beyond));

    o_s_addr    <= i_addr;
    o_s_wdata   <= i_wdata;
    o_s_byteena <= i_byteena;
    o_s_rden    <= i_rden and not is_instr;
    o_s_wren    <= i_wren and not is_instr;
    o_s_line    <= i_line;
    o_s_wdata_x <= i_wdata_x;
    o_s_advance <= i_advance and not is_instr;

    o_imem_addr    <= i_addr;
    o_imem_rden    <= i_rden and is_instr and not is_local;
    o_imem_line    <= i_line;
    o_imem_advance <= i_advance and is_instr and not is_local;

    ready_sel <= local_ready when is_local = '1' else
                 i_imem_ready when is_instr = '1' else
                 i_s_ready;
    o_ready   <= ready_sel;
    o_rdata   <= (others => '0') when rd_local = '1' else
                 i_imem_rdata when rd_instr = '1' else
                 i_s_rdata;
    o_rdata_x <= (others => '0') when rd_local = '1' else
                 i_imem_rdata_x when rd_instr = '1' else
                 i_s_rdata_x;

    -- O dado lido segue o endereço atual.

    gen_live : if not hold_rdata generate
    begin
        rd_instr <= is_instr;
        rd_local <= is_local;
    end generate gen_live;

    -- O dado lido segue a região do último pedido concluído, guardada na borda em que o chip troca o dado.

    gen_hold : if hold_rdata generate
        -- O dado lido que o mestre vê vem da memória de instruções.
        signal held_instr : std_logic := '0';
        -- O dado lido que o mestre vê é zero (o último pedido concluído foi local).
        signal held_local : std_logic := '0';
        -- O pedido atual conclui neste ciclo: acesso pedido, consumido e pronto.
        signal completes  : std_logic;
    begin
        completes <= (i_rden or i_wren) and i_advance and ready_sel;
        rd_instr  <= held_instr;
        rd_local  <= held_local;

        proc_hold_regs : process (i_clk) is
        begin

            if rising_edge(i_clk) then
                if i_rst = '1' then
                    held_instr <= '0';
                    held_local <= '0';
                elsif completes = '1' then
                    held_instr <= is_instr;
                    held_local <= is_local;
                end if;
            end if;

        end process proc_hold_regs;

    end generate gen_hold;

    proc_local_ready : process (i_clk) is
    begin

        if rising_edge(i_clk) then
            if i_rst = '1' then
                local_ready <= '0';
            elsif local_ready = '1' then
                if i_advance = '1' then
                    local_ready <= '0';
                end if;
            elsif is_local = '1' then
                local_ready <= '1';
            end if;
        end if;

    end process proc_local_ready;

end architecture rtl;
