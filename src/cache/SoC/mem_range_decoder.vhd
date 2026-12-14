-- =============================================================================
-- Decodificador de faixas de um mestre para vários chips de memória
--
-- Junta vários chips numa memória só, de endereços contíguos. O lado do mestre é o do chip de FLASH quando o bloco
-- só lê (pedido de palavra ou de linha de quatro palavras em i_addr, i_rden e i_line até o_ready, que é um nível até
-- i_advance) e o da porta de dados do chip de RAM quando também escreve (i_wren, i_wdata, i_byteena e i_wdata_x), e
-- cada escravo fala o mesmo contrato. O escravo 0 começa base_kib KiB depois do início da janela e ocupa size_kib(0)
-- KiB, o escravo 1 vem logo em seguida, e assim por diante.
--
-- Endereço. A faixa sai só dos bits window_bits-1 a 10 de i_addr, porque o mesmo byte chega pelo endereço do mapa
-- ou pelo alias que as caches usam, que diferem nos bits de cima. O endereço segue aos escravos sem mudança: quem
-- precisa do deslocamento dentro do chip o calcula na ligação do escravo.
--
-- Faixas soltas. Com bases_kib, a faixa do escravo n começa em bases_kib(n) KiB dentro da janela, em vez de logo
-- depois da anterior. A ordem é livre, as faixas não se sobrepõem e o que fica entre elas é fora de qualquer faixa.
-- Um mestre que copia a linha nos ciclos seguintes ao avanço, como as caches, conta que o dado não mude tão cedo, o
-- que um chip garante com a latência dele. Com buracos ao alcance do programa, hole_wait atrasa a resposta fora de
-- faixa por esses ciclos, para o zero não chegar no meio da cópia.
--
-- Transação. O escravo é escolhido na primeira borda do pedido e fica registrado até a borda em que o_ready e
-- i_advance valem juntos, então o endereço pode mudar no meio sem trocar o escravo. o_ready só sobe a partir do
-- ciclo seguinte ao do pedido, e o caminho do endereço até o_ready e até o dado lido passa por um registrador. Um
-- escravo não pode responder no próprio ciclo em que o pedido começa. Uma linha de cache é uma transação só e não
-- cruza faixas, porque as faixas são múltiplos de 1 KiB.
--
-- Fora de qualquer faixa o pedido não chega a escravo algum: o_ready sobe no ciclo seguinte, mais hole_wait ciclos, e
-- o dado é zero, já no ciclo do o_ready ou, com late_outside, só depois do avanço.
--
-- Dado lido. O mestre vê sempre o dado do escravo da última leitura concluída. Um escravo comum (o chip de FLASH
-- e os controladores de FLASH) já mostra o dado novo no ciclo do o_ready, e o decodificador o mostra nesse ciclo.
-- Um escravo atrasado (late_rdata verdadeiro, a ponte da SDRAM) só troca o dado na borda do i_advance, e até lá o
-- mestre continua a ver o dado do pedido anterior, mesmo o de outro escravo.
--
-- Escrita. i_wren é um pedido como o de leitura: a faixa, o registro do escravo, o o_ready e o fim são os mesmos.
-- Endereço, dado, habilitação de bytes e linha seguem a todos os escravos, e só o o_s_wren da faixa sobe. Uma escrita
-- não muda o dado que o mestre vê, que continua o da última leitura concluída, então o escravo que aceita escrita não
-- pode mudar o próprio dado lido nela (é o caso dos chips de RAM). Com leitura e escrita juntas, vale a escrita. Fora
-- de qualquer faixa a escrita é descartada. Sem uso das portas de escrita (todas têm padrão) o bloco só lê.
--
-- Este bloco tem um só mestre. Um árbitro entre mestres entra antes dele (FLASH) ou entre ele e cada chip (RAM).
-- =============================================================================

library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;
use work.config_pkg.all;

entity mem_range_decoder is
    generic (
        -- Número de escravos.
        slaves      : positive               := 2;
        -- Bits baixos do endereço que a janela da memória cobre (26 é 64 MiB); os de cima são ignorados.
        window_bits : natural range 26 to 29 := 26;
        -- Início da faixa do escravo 0 dentro da janela, em KiB.
        base_kib    : natural                := 4;
        -- Início de cada faixa dentro da janela, em KiB, o escravo 0 primeiro. O padrão, um só elemento negativo,
        -- deixa as faixas contíguas a partir de base_kib.
        bases_kib   : integer_vector         := (0 => -1);
        -- Ciclos a mais antes do o_ready de um pedido fora de todas as faixas.
        hole_wait   : natural range 0 to 15  := 0;
        -- Tamanho da faixa de cada escravo em KiB, o escravo 0 primeiro.
        size_kib    : integer_vector         := (1024, 1024);
        -- Verdadeiro para o escravo cujo dado lido só muda na borda do avanço, o escravo 0 primeiro.
        late_rdata  : boolean_vector         := (false, false);
        -- Verdadeiro faz o pedido fora de todas as faixas seguir o dado atrasado: o zero só aparece depois do avanço,
        -- como nos chips de RAM. Falso o mostra já no ciclo do ready, como no chip de FLASH.
        late_outside : boolean               := false
    );
    port (
        -- Clock do módulo.
        i_clk : in    std_logic;
        -- Reset, ativo em '1'.
        i_rst : in    std_logic;

        -- Mestre: endereço de byte do pedido.
        i_addr    : in    addr_st;
        -- Mestre: pedido de leitura ('1').
        i_rden    : in    std_logic;
        -- Mestre: pedido de linha de quatro palavras ('1').
        i_line    : in    std_logic;
        -- Mestre: o pedido foi consumido neste ciclo.
        i_advance : in    std_logic;
        -- Mestre: pedido concluído.
        o_ready   : out   std_logic;
        -- Mestre: algum escravo está ocupado com um acesso.
        o_busy    : out   std_logic;
        -- Mestre: palavra lida (a palavra 0 da linha).
        o_rdata   : out   word_st;
        -- Mestre: palavras 1 a 3 da linha lida.
        o_rdata_x : out   std_logic_vector(3 * XLEN - 1 downto 0);

        -- Escravos: endereço do pedido, o mesmo para todos.
        o_s_addr    : out   addr_st;
        -- Escravos: pedido de linha, o mesmo para todos.
        o_s_line    : out   std_logic;
        -- Escravos: pedido de leitura, o bit i é o do escravo i.
        o_s_rden    : out   std_logic_vector(slaves - 1 downto 0);
        -- Escravos: o pedido foi consumido, o bit i é o do escravo i.
        o_s_advance : out   std_logic_vector(slaves - 1 downto 0);
        -- Escravos: pedido concluído, o bit i é o do escravo i.
        i_s_ready   : in    std_logic_vector(slaves - 1 downto 0);
        -- Escravos: ocupado com um acesso, o bit i é o do escravo i.
        i_s_busy    : in    std_logic_vector(slaves - 1 downto 0) := (others => '0');
        -- Escravos: palavra lida, a do escravo i nos bits XLEN i + XLEN - 1 a XLEN i.
        i_s_rdata   : in    std_logic_vector(slaves * XLEN - 1 downto 0);
        -- Escravos: palavras 1 a 3 da linha, as do escravo i nos bits 3 XLEN i + 3 XLEN - 1 a 3 XLEN i.
        i_s_rdata_x : in    std_logic_vector(slaves * 3 * XLEN - 1 downto 0) := (others => '0');

        -- Mestre: pedido de escrita ('1').
        i_wren    : in    std_logic                                   := '0';
        -- Mestre: dado de escrita (a palavra 0 da linha).
        i_wdata   : in    word_st                                      := (others => '0');
        -- Mestre: habilita de bytes da escrita, um bit por byte.
        i_byteena : in    std_logic_vector(XLEN / 8 - 1 downto 0)     := (others => '0');
        -- Mestre: palavras 1 a 3 do dado de escrita da linha.
        i_wdata_x : in    std_logic_vector(3 * XLEN - 1 downto 0)     := (others => '0');
        -- Escravos: pedido de escrita, o bit i é o do escravo i.
        o_s_wren    : out   std_logic_vector(slaves - 1 downto 0);
        -- Escravos: dado de escrita, o mesmo para todos.
        o_s_wdata   : out   word_st;
        -- Escravos: habilita de bytes, a mesma para todos.
        o_s_byteena : out   std_logic_vector(XLEN / 8 - 1 downto 0);
        -- Escravos: palavras 1 a 3 do dado de escrita, as mesmas para todos.
        o_s_wdata_x : out   std_logic_vector(3 * XLEN - 1 downto 0)
    );
end entity mem_range_decoder;

architecture rtl of mem_range_decoder is

    -- Tamanhos das faixas com o índice de zero a slaves - 1.
    constant SIZES : integer_vector(0 to slaves - 1) := size_kib;
    -- Marcas de dado atrasado com o índice de zero a slaves - 1.
    constant LATE  : boolean_vector(0 to slaves - 1) := late_rdata;

    -- Início de cada faixa como pedido, com o índice a partir de zero.
    constant BASES      : integer_vector(0 to bases_kib'length - 1) := bases_kib;
    -- As faixas seguem uma à outra a partir de base_kib.
    constant CONTIGUOUS : boolean                                   := BASES'length = 1 and BASES(0) < 0;

    -- Início em KiB da faixa do escravo n.

    function start_kib (n : natural) return natural is

        -- Soma da base e das faixas anteriores, ou o início pedido.
        variable v_start : natural := base_kib;

    begin

        -- Os laços cobrem tudo e filtram pelo índice, porque o Quartus avisa de um laço de faixa nula.
        for i in 0 to slaves - 1 loop

            if CONTIGUOUS and i < n then
                v_start := v_start + SIZES(i);
            end if;

        end loop;

        for i in BASES'range loop

            if not CONTIGUOUS and i = n and BASES(i) >= 0 then
                v_start := BASES(i);
            end if;

        end loop;

        return v_start;

    end function start_kib;

    -- A faixa do escravo n não toca a de outro.

    function is_alone (n : natural) return boolean is

        -- Nenhuma outra faixa se sobrepõe até aqui.
        variable v_alone : boolean := true;

    begin

        for i in 0 to slaves - 1 loop

            if i /= n and start_kib(i) < start_kib(n) + SIZES(n) and start_kib(n) < start_kib(i) + SIZES(i) then
                v_alone := false;
            end if;

        end loop;

        return v_alone;

    end function is_alone;

    -- Escravos atrasados, um bit por escravo.

    function late_mask return std_logic_vector is

        -- Máscara em construção.
        variable v_mask : std_logic_vector(slaves - 1 downto 0) := (others => '0');

    begin

        for i in 0 to slaves - 1 loop

            if LATE(i) then
                v_mask(i) := '1';
            end if;

        end loop;

        return v_mask;

    end function late_mask;

    -- Máscara dos escravos atrasados.
    constant LATE_BITS : std_logic_vector(slaves - 1 downto 0) := late_mask;
    -- Nenhum escravo.
    constant NONE      : std_logic_vector(slaves - 1 downto 0) := (others => '0');

    -- Endereço em KiB dentro da janela.
    signal kib      : unsigned(window_bits - 11 downto 0);
    -- Faixa que contém o endereço atual, um bit por escravo; zero fora de todas.
    signal hit      : std_logic_vector(slaves - 1 downto 0);
    -- Escravo do pedido: o registrado numa transação em andamento, ou o do endereço atual.
    signal sel      : std_logic_vector(slaves - 1 downto 0);
    -- Há uma transação em andamento.
    signal busy_q   : std_logic                             := '0';
    -- Escravo da transação em andamento; zero é um pedido fora de todas as faixas.
    signal sel_q    : std_logic_vector(slaves - 1 downto 0) := (others => '0');
    -- A transação em andamento é uma escrita, que não troca o dado que o mestre vê.
    signal write_q  : std_logic                             := '0';
    -- Escravo da última leitura concluída; zero deixa o dado lido em zero.
    signal rd_q     : std_logic_vector(slaves - 1 downto 0) := (others => '0');
    -- Escravo cujo dado o mestre vê.
    signal rd_sel   : std_logic_vector(slaves - 1 downto 0);
    -- Ciclos já esperados pela transação em andamento, até hole_wait.
    signal waited_q : natural range 0 to 15                 := 0;
    -- Pedido concluído neste ciclo.
    signal ready    : std_logic;
    -- O escravo da transação mostra o dado novo já no ciclo do ready.
    signal show_now : std_logic;

begin

    -- A palavra do núcleo tem XLEN bits, mas a linha de 4 palavras e o mapa de bits do endereço deste bloco supõem a
    -- palavra de 32 bits e só elaboram com XLEN = 32.
    assert XLEN = 32
        report "este bloco só elabora com XLEN = 32"
        severity failure;

    assert size_kib'length = slaves and late_rdata'length = slaves
        report "size_kib e late_rdata têm um elemento por escravo"
        severity failure;
    assert CONTIGUOUS or BASES'length = slaves
        report "bases_kib tem um elemento por escravo, ou o padrão"
        severity failure;

    kib <= resize(shift_right(unsigned(i_addr), 10), window_bits - 10);

    gen_range : for i in 0 to slaves - 1 generate
    begin

        assert SIZES(i) > 0
            report "toda faixa de size_kib tem pelo menos 1 KiB"
            severity failure;

        assert start_kib(i) + SIZES(i) <= 2 ** (window_bits - 10)
            report "as faixas não cabem na janela de window_bits bits"
            severity failure;
        assert is_alone(i)
            report "as faixas de bases_kib não podem se sobrepor"
            severity failure;

        hit(i) <= '1' when kib >= start_kib(i) and kib < start_kib(i) + SIZES(i) else '0';

    end generate gen_range;

    sel <= sel_q when busy_q = '1' else hit;

    -- Fora de todas as faixas (sel_q zero) não há escravo a esperar.
    ready    <= '1' when busy_q = '1' and (sel_q = NONE or (sel_q and i_s_ready) /= NONE)
                         and (waited_q = hole_wait or sel_q /= NONE) else
                '0';
    show_now <= '1' when ready = '1' and write_q = '0' and (sel_q and LATE_BITS) = NONE
                         and not (late_outside and sel_q = NONE) else
                '0';
    rd_sel   <= sel_q when show_now = '1' else rd_q;

    o_ready     <= ready;
    o_busy      <= '1' when i_s_busy /= NONE else '0';
    o_s_addr    <= i_addr;
    o_s_line    <= i_line;
    o_s_rden    <= sel when i_rden = '1' else NONE;
    o_s_advance <= sel_q when busy_q = '1' and i_advance = '1' else NONE;
    o_s_wren    <= sel when i_wren = '1' else NONE;
    o_s_wdata   <= i_wdata;
    o_s_byteena <= i_byteena;
    o_s_wdata_x <= i_wdata_x;

    proc_data_mux : process (rd_sel, i_s_rdata, i_s_rdata_x) is

        -- Palavra do escravo escolhido.
        variable v_data : word_st;
        -- Palavras 1 a 3 do escravo escolhido.
        variable v_line : std_logic_vector(3 * XLEN - 1 downto 0);

    begin

        v_data := (others => '0');
        v_line := (others => '0');

        for i in 0 to slaves - 1 loop

            if rd_sel(i) = '1' then
                v_data := v_data or i_s_rdata(XLEN * i + XLEN - 1 downto XLEN * i);
                v_line := v_line or i_s_rdata_x(3 * XLEN * i + 3 * XLEN - 1 downto 3 * XLEN * i);
            end if;

        end loop;

        o_rdata   <= v_data;
        o_rdata_x <= v_line;

    end process proc_data_mux;

    proc_transaction : process (i_clk) is
    begin

        if rising_edge(i_clk) then
            if i_rst = '1' then
                busy_q  <= '0';
                sel_q   <= (others => '0');
                write_q <= '0';
                rd_q    <= (others => '0');
            else
                sel_q <= sel;
                if busy_q = '0' then
                    write_q <= i_wren;
                end if;
                if ready = '1' and i_advance = '1' then
                    busy_q <= '0';
                    if write_q = '0' then
                        rd_q <= sel_q;
                    end if;
                elsif i_rden = '1' or i_wren = '1' then
                    busy_q <= '1';
                end if;
            end if;
        end if;

    end process proc_transaction;

    proc_hole_wait : process (i_clk) is
    begin

        if rising_edge(i_clk) then
            if i_rst = '1' or busy_q = '0' then
                waited_q <= 0;
            elsif waited_q < hole_wait then
                waited_q <= waited_q + 1;
            end if;
        end if;

    end process proc_hole_wait;

end architecture rtl;
