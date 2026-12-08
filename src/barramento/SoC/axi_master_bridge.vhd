-- =============================================================================
-- Ponte entre a porta de dados externa do core e uma porta escravo AXI4
--
-- O core é o mestre.
--
-- Lado do core, o mesmo contrato da sdram_cpu_bridge: o acesso fica em
-- addr/wdata/byteena/rden/wren enquanto o estágio de memória está parado; ready
-- sobe quando o acesso termina e permanece em nível alto até mem_advance indicar
-- que o pipeline andou; rdata/rdata_x só mudam nessa mesma borda, porque o load
-- ainda no estágio de write-back lê o valor anterior até lá. err sobe junto com
-- ready quando o escravo respondeu SLVERR ou DECERR (o core ainda não tem como
-- usá-lo). Um acesso de linha (line = '1'; addr alinhado em 16 bytes) é uma
-- rajada de quatro beats, INCR, de 32 bits: a palavra 0 em wdata/byteena/rdata e
-- as palavras 1 a 3 em wdata_x/byteena_x/rdata_x (a palavra 1 nos bits mais
-- baixos), como na sdram_cpu_bridge. Sem line é um beat. Toda transação usa o ID
-- 0 (os sinais são omitidos), tamanho de 4 bytes, sem lock e sem atributos de
-- cache.
--
-- Com line_words = 8, line_wide = '1' (junto com line; addr alinhado em 32 bytes) é uma rajada de oito beats, e as
-- palavras 4 a 7 viajam em wdata_y/byteena_y/rdata_y. Com line_words = 4 esses sinais não geram hardware.
--
-- Lado AXI, uma transação por vez (sem transações pendentes, logo sem regras de
-- ordenação):
--
--   escrita  AW é oferecido até ser aceito e os beats de W seguem em ordem, cada
--            um retido até o seu ready; o acesso termina quando B chega. wstrb é
--            o habilita de bytes do beat.
--   leitura  AR é oferecido até ser aceito; o acesso termina quando o último beat
--            de R chega. Uma leitura sempre pede palavras inteiras; byteena não
--            é usado.
--
-- O endereço e os dados são copiados quando o acesso começa e ficam no barramento,
-- então permanecem estáveis enquanto um valid está alto, aconteça o que acontecer
-- no core. bready e rready só sobem depois de o pedido ser aceito, então uma
-- resposta que chega antes disso não é aceita. Uma leitura cujo último beat não
-- traz rlast é sinalizada em err.
-- =============================================================================

library ieee;
use ieee.std_logic_1164.all;
use work.config_pkg.all;

entity axi_master_bridge is
    generic (
        -- Palavras de uma linha larga: 4 (sem os sinais _y) ou 8 (aceita também a rajada de oito beats).
        line_words : positive range 4 to 8 := 4
    );
    port (
        -- Clock do módulo.
        i_clk : in    std_logic;
        -- Reset, ativo em '1'.
        i_rst : in    std_logic;

        -- Endereço do acesso.
        i_addr        : in    addr_st;
        -- Dado de escrita.
        i_wdata       : in    word_st;
        -- Habilita de bytes da escrita, um bit por byte.
        i_byteena     : in    std_logic_vector(XLEN / 8 - 1 downto 0);
        -- Pedido de leitura ('1' = lê).
        i_rden        : in    std_logic;
        -- Pedido de escrita ('1' = escreve).
        i_wren        : in    std_logic;
        -- O pipeline avançou neste ciclo, o acesso em andamento pode ser concluído.
        i_mem_advance : in    std_logic;
        -- Acesso concluído, o dado lido é válido ('1').
        o_ready       : out   std_logic;
        -- Dado lido.
        o_rdata       : out   word_st;
        -- Acesso de linha, quatro palavras seguidas ('1').
        i_line        : in    std_logic                     := '0';
        -- Palavras 1 a 3 do dado de escrita da linha.
        i_wdata_x     : in    std_logic_vector(3 * XLEN - 1 downto 0) := (others => '0');
        -- Habilita de bytes das palavras 1 a 3 da linha.
        i_byteena_x   : in    std_logic_vector(3 * XLEN / 8 - 1 downto 0) := (others => '0');
        -- Palavras 1 a 3 do dado lido da linha.
        o_rdata_x     : out   std_logic_vector(3 * XLEN - 1 downto 0);
        -- Acesso de linha larga, oito palavras seguidas ('1', junto com i_line); só vale com line_words = 8.
        i_line_wide   : in    std_logic                     := '0';
        -- Palavras 4 a 7 do dado de escrita da linha larga.
        i_wdata_y     : in    std_logic_vector(4 * XLEN - 1 downto 0) := (others => '0');
        -- Habilita de bytes das palavras 4 a 7 da linha larga.
        i_byteena_y   : in    std_logic_vector(4 * XLEN / 8 - 1 downto 0) := (others => '0');
        -- Palavras 4 a 7 do dado lido da linha larga.
        o_rdata_y     : out   std_logic_vector(4 * XLEN - 1 downto 0);
        -- Resposta de erro do barramento ('1').
        o_err         : out   std_logic;

        -- Porta mestre AXI4, canal de endereço de escrita: validade da transferência ('1' = válida).
        o_m_awvalid : out   std_logic;
        -- Porta mestre AXI4, canal de endereço de escrita: destino pronto para aceitar a transferência ('1').
        i_m_awready : in    std_logic;
        -- Porta mestre AXI4, canal de endereço de escrita: endereço do primeiro beat.
        o_m_awaddr  : out   addr_st;
        -- Porta mestre AXI4, canal de endereço de escrita: número de beats da rajada menos um.
        o_m_awlen   : out   std_logic_vector(7 downto 0);
        -- Porta mestre AXI4, canal de endereço de escrita: log2 do número de bytes por beat.
        o_m_awsize  : out   std_logic_vector(2 downto 0);
        -- Porta mestre AXI4, canal de endereço de escrita: tipo de rajada (1 = INCR).
        o_m_awburst : out   std_logic_vector(1 downto 0);
        -- Porta mestre AXI4, canal de endereço de escrita: atributos de proteção.
        o_m_awprot  : out   std_logic_vector(2 downto 0);
        -- Porta mestre AXI4, canal de dados de escrita: validade da transferência ('1' = válida).
        o_m_wvalid  : out   std_logic;
        -- Porta mestre AXI4, canal de dados de escrita: destino pronto para aceitar a transferência ('1').
        i_m_wready  : in    std_logic;
        -- Porta mestre AXI4, canal de dados de escrita: dados.
        o_m_wdata   : out   word_st;
        -- Porta mestre AXI4, canal de dados de escrita: habilita de bytes.
        o_m_wstrb   : out   std_logic_vector(XLEN / 8 - 1 downto 0);
        -- Porta mestre AXI4, canal de dados de escrita: último beat da rajada ('1').
        o_m_wlast   : out   std_logic;
        -- Porta mestre AXI4, canal de resposta de escrita: validade da transferência ('1' = válida).
        i_m_bvalid  : in    std_logic;
        -- Porta mestre AXI4, canal de resposta de escrita: destino pronto para aceitar a transferência ('1').
        o_m_bready  : out   std_logic;
        -- Porta mestre AXI4, canal de resposta de escrita: resposta (0 = OKAY, 2 = SLVERR).
        i_m_bresp   : in    std_logic_vector(1 downto 0);
        -- Porta mestre AXI4, canal de endereço de leitura: validade da transferência ('1' = válida).
        o_m_arvalid : out   std_logic;
        -- Porta mestre AXI4, canal de endereço de leitura: destino pronto para aceitar a transferência ('1').
        i_m_arready : in    std_logic;
        -- Porta mestre AXI4, canal de endereço de leitura: endereço do primeiro beat.
        o_m_araddr  : out   addr_st;
        -- Porta mestre AXI4, canal de endereço de leitura: número de beats da rajada menos um.
        o_m_arlen   : out   std_logic_vector(7 downto 0);
        -- Porta mestre AXI4, canal de endereço de leitura: log2 do número de bytes por beat.
        o_m_arsize  : out   std_logic_vector(2 downto 0);
        -- Porta mestre AXI4, canal de endereço de leitura: tipo de rajada (1 = INCR).
        o_m_arburst : out   std_logic_vector(1 downto 0);
        -- Porta mestre AXI4, canal de endereço de leitura: atributos de proteção.
        o_m_arprot  : out   std_logic_vector(2 downto 0);
        -- Porta mestre AXI4, canal de dados de leitura: validade da transferência ('1' = válida).
        i_m_rvalid  : in    std_logic;
        -- Porta mestre AXI4, canal de dados de leitura: destino pronto para aceitar a transferência ('1').
        o_m_rready  : out   std_logic;
        -- Porta mestre AXI4, canal de dados de leitura: dados.
        i_m_rdata   : in    word_st;
        -- Porta mestre AXI4, canal de dados de leitura: resposta (0 = OKAY, 2 = SLVERR).
        i_m_rresp   : in    std_logic_vector(1 downto 0);
        -- Porta mestre AXI4, canal de dados de leitura: último beat da rajada ('1').
        i_m_rlast   : in    std_logic
    );
end entity axi_master_bridge;

architecture rtl of axi_master_bridge is

    -- palavra k (1 a 3) das três palavras extras e seus quatro habilita de bytes

    function word_x (v : std_logic_vector(3 * XLEN - 1 downto 0); k : natural) return word_st is
    begin

        if k = 0 then
            return (XLEN - 1 downto 0 => '0');
        end if;

        return v(XLEN * k - 1 downto XLEN * (k - 1));

    end function word_x;

    function be_x (v : std_logic_vector(3 * XLEN / 8 - 1 downto 0); k : natural) return std_logic_vector is
    begin

        if k = 0 then
            return (XLEN / 8 - 1 downto 0 => '0');
        end if;

        return v(XLEN / 8 * k - 1 downto XLEN / 8 * (k - 1));

    end function be_x;

    -- palavra k (0 a 3) das palavras 4 a 7 e seus quatro habilita de bytes

    function word_y (v : std_logic_vector(4 * XLEN - 1 downto 0); k : natural) return word_st is
    begin

        return v(XLEN * (k + 1) - 1 downto XLEN * k);

    end function word_y;

    function be_y (v : std_logic_vector(4 * XLEN / 8 - 1 downto 0); k : natural) return std_logic_vector is
    begin

        return v(XLEN / 8 * (k + 1) - 1 downto XLEN / 8 * k);

    end function be_y;

    -- Estados da ponte: livre, escrita, leitura e acesso concluído aguardando o avanço do pipeline.
    type state_t is (ST_IDLE, ST_WR, ST_RD, ST_DONE);

    -- Estado atual da ponte.
    signal st : state_t := ST_IDLE;

    -- O endereço de escrita está sendo oferecido (AWVALID).
    signal awv       : std_logic                     := '0';
    -- Um beat de escrita está sendo oferecido (WVALID).
    signal wv        : std_logic                     := '0';
    -- O endereço de leitura está sendo oferecido (ARVALID).
    signal arv       : std_logic                     := '0';
    -- Beat em W, ou o próximo beat de R.
    signal beat      : natural range 0 to line_words - 1 := 0;
    -- Último beat da transação: 7 para uma linha larga, 3 para uma linha, 0 para uma palavra.
    signal last_b    : natural range 0 to line_words - 1 := 0;
    -- Endereço do acesso, copiado ao iniciar.
    signal addr_l    : addr_st := (others => '0');
    -- Dado de escrita da palavra 0, copiado ao iniciar.
    signal wdata_l   : word_st := (others => '0');
    -- Habilita de bytes da palavra 0, copiado ao iniciar.
    signal strb_l    : std_logic_vector(XLEN / 8 - 1 downto 0)  := (others => '0');
    -- Palavras 1 a 3 de escrita, copiadas ao iniciar.
    signal wdx_l     : std_logic_vector(3 * XLEN - 1 downto 0) := (others => '0');
    -- Habilita de bytes das palavras 1 a 3, copiado ao iniciar.
    signal bex_l     : std_logic_vector(3 * XLEN / 8 - 1 downto 0) := (others => '0');
    -- Palavras 4 a 7 de escrita, copiadas ao iniciar.
    signal wdy_l     : std_logic_vector(4 * XLEN - 1 downto 0) := (others => '0');
    -- Habilita de bytes das palavras 4 a 7, copiado ao iniciar.
    signal bey_l     : std_logic_vector(4 * XLEN / 8 - 1 downto 0) := (others => '0');
    -- Palavras 4 a 7 lidas, à espera do avanço do pipeline.
    signal pending_y : std_logic_vector(4 * XLEN - 1 downto 0) := (others => '0');
    -- Palavras 4 a 7 entregues ao core.
    signal rdy_q     : std_logic_vector(4 * XLEN - 1 downto 0) := (others => '0');
    -- Palavra do beat de escrita 4 a 7 (zero com line_words = 4).
    signal wy_word   : word_st;
    -- Habilita de bytes do beat de escrita 4 a 7 (zero com line_words = 4).
    signal wy_be     : std_logic_vector(XLEN / 8 - 1 downto 0);
    -- O acesso em andamento é uma escrita.
    signal we_l      : std_logic                     := '0';
    -- O escravo respondeu com erro, ou faltou rlast na leitura.
    signal err_l     : std_logic                     := '0';
    -- Palavra 0 lida, à espera do avanço do pipeline.
    signal pending   : word_st := (others => '0');
    -- Palavras 1 a 3 lidas, à espera do avanço do pipeline.
    signal pending_x : std_logic_vector(3 * XLEN - 1 downto 0) := (others => '0');
    -- Palavra 0 entregue ao core.
    signal rdata_q   : word_st := (others => '0');
    -- Palavras 1 a 3 entregues ao core.
    signal rdx_q     : std_logic_vector(3 * XLEN - 1 downto 0) := (others => '0');

begin

    -- A palavra do núcleo tem XLEN bits, mas a linha de 4 palavras, o mapa de bits do endereço e a largura física do
    -- dispositivo deste bloco supõem a palavra de 32 bits e só elaboram com XLEN = 32.
    assert XLEN = 32
        report "este bloco só elabora com XLEN = 32"
        severity failure;

    o_m_awvalid <= awv;
    o_m_awaddr  <= addr_l;
    o_m_awlen   <= "00000111" when line_words = 8 and last_b = 7 else
                   "00000011" when last_b = 3 else
                   "00000000";
    o_m_awsize  <= "010"; -- 4 bytes
    o_m_awburst <= "01";  -- INCR
    o_m_awprot  <= "000"; -- sem privilégio, seguro, dados
    o_m_wvalid  <= wv;
    o_m_wdata   <= wdata_l when beat = 0 else
                   word_x(wdx_l, beat) when line_words = 4 or beat < 4 else
                   wy_word;
    o_m_wstrb   <= strb_l when beat = 0 else
                   be_x(bex_l, beat) when line_words = 4 or beat < 4 else
                   wy_be;
    o_m_wlast   <= '1' when beat = last_b else '0';
    o_m_arvalid <= arv;
    o_m_araddr  <= addr_l;
    o_m_arlen   <= "00000111" when line_words = 8 and last_b = 7 else
                   "00000011" when last_b = 3 else
                   "00000000";
    o_m_arsize  <= "010";
    o_m_arburst <= "01";
    o_m_arprot  <= "000";

    -- uma resposta só é tomada depois de o pedido que ela responde ter sido aceito
    o_m_bready <= '1' when st = ST_WR and awv = '0' and wv = '0' else '0';
    o_m_rready <= '1' when st = ST_RD and arv = '0' else '0';

    o_ready   <= '1' when st = ST_DONE else '0';
    o_rdata   <= rdata_q;
    o_rdata_x <= rdx_q;
    o_rdata_y <= rdy_q;
    o_err     <= err_l when st = ST_DONE else '0';

    gen_wide_regs : if line_words = 8 generate

        proc_wide_regs : process (i_clk) is
        begin

            if rising_edge(i_clk) then
                if st = ST_IDLE and (i_rden = '1' or i_wren = '1') then
                    wdy_l <= i_wdata_y;
                    bey_l <= i_byteena_y;
                end if;
            end if;

        end process proc_wide_regs;

    end generate gen_wide_regs;

    gen_no_wide_regs : if line_words = 4 generate
        wdy_l   <= (others => '0');
        bey_l   <= (others => '0');
        wy_word <= (others => '0');
        wy_be   <= (others => '0');
    end generate gen_no_wide_regs;

    gen_wide_mux : if line_words = 8 generate
        wy_word <= word_y(wdy_l, beat mod 4);
        wy_be   <= be_y(bey_l, beat mod 4);
    end generate gen_wide_mux;

    proc_bridge_fsm : process (i_clk) is
    begin

        if rising_edge(i_clk) then
            if i_rst = '1' then
                st    <= ST_IDLE;
                awv   <= '0';
                wv    <= '0';
                arv   <= '0';
                we_l  <= '0';
                err_l <= '0';
                beat  <= 0;
            else

                case st is

                    when ST_IDLE =>

                        if i_rden = '1' or i_wren = '1' then
                            -- palavras inteiras; o habilita de bytes escolhe os bytes
                            addr_l  <= i_addr(31 downto 2) & "00";
                            wdata_l <= i_wdata;
                            strb_l  <= i_byteena;
                            wdx_l   <= i_wdata_x;
                            bex_l   <= i_byteena_x;
                            we_l    <= i_wren;
                            beat    <= 0;
                            err_l   <= '0';
                            if line_words = 8 and i_line = '1' and i_line_wide = '1' then
                                last_b <= 7;
                            elsif i_line = '1' then
                                last_b <= 3;
                            else
                                last_b <= 0;
                            end if;
                            if i_wren = '1' then
                                awv <= '1';
                                wv  <= '1';
                                st  <= ST_WR;
                            else
                                arv <= '1';
                                st  <= ST_RD;
                            end if;
                        end if;

                    when ST_WR =>

                        if awv = '1' and i_m_awready = '1' then
                            awv <= '0';
                        end if;
                        if wv = '1' and i_m_wready = '1' then
                            if beat = last_b then
                                wv   <= '0';
                                beat <= 0;
                            else
                                beat <= beat + 1;
                            end if;
                        end if;
                        if i_m_bvalid = '1' and awv = '0' and wv = '0' then
                            err_l <= i_m_bresp(1);
                            st    <= ST_DONE;
                        end if;

                    when ST_RD =>

                        if arv = '1' and i_m_arready = '1' then
                            arv <= '0';
                        end if;
                        if i_m_rvalid = '1' and arv = '0' then
                            if beat = 0 then
                                pending <= i_m_rdata;
                            elsif line_words = 4 or beat < 4 then
                                pending_x(XLEN * beat - 1 downto XLEN * (beat - 1)) <= i_m_rdata; -- aqui os beats 1 a 3
                            else
                                pending_y(XLEN * (beat - 4) + XLEN - 1 downto XLEN * (beat - 4)) <= i_m_rdata; -- beats 4 a 7
                            end if;
                            if i_m_rresp(1) = '1' then
                                err_l <= '1';
                            end if;
                            if (i_m_rlast = '1') /= (beat = last_b) then
                                -- a rajada tem comprimento diferente do pedido
                                err_l <= '1';
                            end if;
                            if beat = last_b or i_m_rlast = '1' then
                                st <= ST_DONE;
                            else
                                beat <= beat + 1;
                            end if;
                        end if;

                    when ST_DONE =>

                        if i_mem_advance = '1' then
                            if we_l = '0' then
                                rdata_q <= pending;
                                rdx_q   <= pending_x;
                                if line_words = 8 then
                                    rdy_q <= pending_y;
                                end if;
                            end if;
                            st <= ST_IDLE;
                        end if;

                end case;

            end if;
        end if;

    end process proc_bridge_fsm;

end architecture rtl;
