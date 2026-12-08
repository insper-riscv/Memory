-- =============================================================================
-- Ponte entre o core (i_clk_cpu) e o controlador da SDRAM (outro clock)
--
-- Lado do core: o acesso fica em addr/wdata/byteena/rden/wren enquanto o estágio
-- de memória está parado. ready sobe quando o acesso termina e permanece em nível
-- alto até mem_advance indicar que o pipeline andou. O dado lido (rdata) só muda
-- nessa mesma borda, porque o load que ainda está no estágio de write-back lê o
-- valor anterior até lá.
--
-- Com early_rdata, o dado de uma leitura aparece em rdata já no ciclo do ready, como num chip de FLASH, e continua
-- depois do avanço. É o que a ponte de instruções precisa quando não há cache: a busca sem cache toma o dado na
-- mesma borda em que o consome, e sem isso receberia o da leitura anterior.
--
-- Um acesso de linha (line = '1' com rden ou wren) move as quatro palavras que
-- começam em addr (alinhado em 16 bytes): a palavra 0 em wdata/byteena/rdata,
-- como numa palavra, e as palavras 1 a 3 em wdata_x/byteena_x/rdata_x (32 bits
-- cada, a palavra 1 nos bits mais baixos). As mesmas regras valem para as
-- palavras extras.
--
-- Com line_words = 8, line_wide = '1' (junto com line) pede uma linha larga de oito palavras alinhada em 32 bytes, e as
-- palavras 4 a 7 viajam em wdata_y/byteena_y/rdata_y pelas mesmas regras. Com line_words = 4 esses sinais não geram
-- hardware e line_wide é ignorado.
--
-- Lado do controlador: um pedido é a inversão de req_tog com a palavra em
-- c_we/c_addr/c_wdata/c_be; o controlador responde invertendo ack_tog. ack_tog
-- e init_done vêm do clock do controlador e são sincronizados aqui com dois
-- flip-flops. Os barramentos de pedido mudam na mesma borda que inverte req_tog
-- e ficam estáveis até ack_tog inverter; o controlador só os amostra depois de
-- ver a inversão, então precisam de uma restrição de atraso apenas no caminho de
-- dados (menor que a latência do sincronizador), não de sincronizadores.
--
-- Janela no chip: o endereço de palavra enviado ao controlador é o do core (bits addr_bits+1 a 2), com o bit mais
-- significativo forçado por fixed_msb e depois somado a word_offset (módulo 2**addr_bits). Com os padrões ('U' e 0) o
-- endereço passa sem nenhuma lógica. Assim uma mesma SDRAM serve duas regiões de tamanhos quaisquer (FLASH e RAM): a
-- ponte de cada região recebe, do platform.yaml, o bit fixo da sua metade (regiões de 32 MiB) ou o deslocamento
-- dentro do chip (outras divisões, como 16/48 ou 48/16 MiB).
-- =============================================================================

library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;
use work.config_pkg.all;

entity sdram_cpu_bridge is
    generic (
        -- Bits do endereço de palavra de 32 bits do chip (linha, banco e coluna da palavra; 24 no padrão da DE0-CV).
        addr_bits : natural := 24;
        -- Bit mais significativo do endereço de palavra do chip: '0' ou '1' o força nesse valor (a ponte alcança só a
        -- metade do chip que o bit escolhe); qualquer outro valor ('U', o padrão) deixa o bit como veio do core.
        fixed_msb   : std_logic := 'U';
        -- Deslocamento constante, em palavras de 32 bits, somado ao endereço depois do bit fixo (módulo 2**addr_bits);
        -- 0 (o padrão) não gera somador. Coloca no chip uma região que não começa numa fronteira de metade.
        word_offset : natural   := 0;
        -- O dado lido aparece já no ciclo do ready (true), e não só na borda do avanço (false, o padrão).
        early_rdata : boolean   := false;
        -- Palavras de uma linha larga: 4 (sem os sinais _y) ou 8 (repassa também a linha larga de oito palavras).
        line_words  : positive range 4 to 8 := 4
    );
    port (
        -- Clock do lado do core.
        i_clk_cpu : in    std_logic;
        -- Reset do lado do core, ativo em '1'.
        i_rst_cpu : in    std_logic;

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

        -- Alternância que pede um acesso ao controlador: cada inversão é um pedido novo.
        o_req_tog   : out   std_logic;
        -- Alternância do controlador que confirma o acesso (sincronizada aqui).
        i_ack_tog   : in    std_logic;
        -- A inicialização da SDRAM terminou ('1').
        i_init_done : in    std_logic;
        -- Porta do controlador SDRAM: escrita ('1') ou leitura ('0').
        o_c_we      : out   std_logic;
        -- Porta do controlador SDRAM: endereço de palavra.
        o_c_addr    : out   std_logic_vector(addr_bits - 1 downto 0);
        -- Porta do controlador SDRAM: dado de escrita.
        o_c_wdata   : out   word_st;
        -- Porta do controlador SDRAM: habilita de bytes da escrita.
        o_c_be      : out   std_logic_vector(XLEN / 8 - 1 downto 0);
        -- Porta do controlador SDRAM: dado lido.
        i_c_rdata   : in    word_st;
        -- Porta do controlador SDRAM: acesso de linha de quatro palavras ('1').
        o_c_line    : out   std_logic;
        -- Porta do controlador SDRAM: palavras 1 a 3 do dado de escrita da linha.
        o_c_wdata_x : out   std_logic_vector(3 * XLEN - 1 downto 0);
        -- Porta do controlador SDRAM: habilita de bytes das palavras 1 a 3.
        o_c_be_x    : out   std_logic_vector(3 * XLEN / 8 - 1 downto 0);
        -- Porta do controlador SDRAM: palavras 1 a 3 do dado lido da linha.
        i_c_rdata_x : in    std_logic_vector(3 * XLEN - 1 downto 0);
        -- Porta do controlador SDRAM: acesso de linha larga de oito palavras ('1').
        o_c_line_wide : out   std_logic := '0';
        -- Porta do controlador SDRAM: palavras 4 a 7 do dado de escrita da linha larga.
        o_c_wdata_y : out   std_logic_vector(4 * XLEN - 1 downto 0);
        -- Porta do controlador SDRAM: habilita de bytes das palavras 4 a 7.
        o_c_be_y    : out   std_logic_vector(4 * XLEN / 8 - 1 downto 0);
        -- Porta do controlador SDRAM: palavras 4 a 7 do dado lido da linha larga.
        i_c_rdata_y : in    std_logic_vector(4 * XLEN - 1 downto 0) := (others => '0')
    );
end entity sdram_cpu_bridge;

architecture rtl of sdram_cpu_bridge is

    -- Estados da ponte: livre, esperando o controlador e acesso concluído aguardando o avanço do pipeline.
    type state_t is (ST_IDLE, ST_WAIT, ST_DONE);

    -- Estado atual da ponte.
    signal st : state_t := ST_IDLE;

    -- Toggle de pedido ao controlador (registrado).
    signal req_i     : std_logic                     := '0';
    -- Toggle de confirmação do controlador, sincronizado com i_clk_cpu.
    signal ack_sync  : std_logic_vector(0 downto 0);
    -- init_done do controlador, sincronizado com i_clk_cpu.
    signal init_sync : std_logic_vector(0 downto 0);
    -- O acesso em andamento é uma escrita.
    signal we_l      : std_logic                     := '0';
    -- Palavra 0 do dado lido, à espera do avanço do pipeline.
    signal pending   : word_st := (others => '0');
    -- Palavra 0 do dado lido entregue ao core.
    signal rdata_q   : word_st := (others => '0');
    -- Palavras 1 a 3 do dado lido, à espera do avanço do pipeline.
    signal pending_x : std_logic_vector(3 * XLEN - 1 downto 0) := (others => '0');
    -- Palavras 1 a 3 do dado lido entregues ao core.
    signal rdx_q     : std_logic_vector(3 * XLEN - 1 downto 0) := (others => '0');
    -- Palavras 4 a 7 do dado lido, à espera do avanço do pipeline.
    signal pending_y : std_logic_vector(4 * XLEN - 1 downto 0) := (others => '0');
    -- Palavras 4 a 7 do dado lido entregues ao core.
    signal rdy_q     : std_logic_vector(4 * XLEN - 1 downto 0) := (others => '0');
    -- O acesso em andamento é de linha larga.
    signal wide_l    : std_logic                     := '0';
    -- O acesso em andamento é de linha.
    signal line_l    : std_logic                     := '0';
    -- A leitura terminada é mostrada antes do avanço (só com early_rdata).
    signal show_pend : boolean;

    -- Endereço de palavra do chip que corresponde ao endereço do core: bit mais significativo forçado por fixed_msb e
    -- deslocamento word_offset.
    function chip_addr (
        a : std_logic_vector(addr_bits - 1 downto 0)
    ) return std_logic_vector is
        -- Endereço de palavra do chip em construção: o do core, depois o bit fixo e o deslocamento.
        variable v : unsigned(addr_bits - 1 downto 0);
    begin

        v := unsigned(a);
        if fixed_msb = '0' or fixed_msb = '1' then
            v(addr_bits - 1) := fixed_msb;
        end if;
        if word_offset /= 0 then
            v := v + to_unsigned(word_offset, addr_bits);
        end if;

        return std_logic_vector(v);

    end function chip_addr;

begin

    -- A palavra do núcleo tem XLEN bits, mas a linha de 4 palavras, o mapa de bits do endereço e a largura física do
    -- dispositivo deste bloco supõem a palavra de 32 bits e só elaboram com XLEN = 32.
    assert XLEN = 32
        report "este bloco só elabora com XLEN = 32"
        severity failure;

    assert word_offset < 2 ** addr_bits
        report "word_offset não cabe no endereço de palavra do chip"
        severity failure;

    -- Leva o toggle de confirmação e o init_done do clock do controlador ao do core.
    inst_sync_ack : entity work.synchronizer
        port map (
            i_clk  => i_clk_cpu,
            i_rst  => i_rst_cpu,
            i_d(0) => i_ack_tog,
            o_d    => ack_sync
        );

    inst_sync_init : entity work.synchronizer
        port map (
            i_clk  => i_clk_cpu,
            i_rst  => i_rst_cpu,
            i_d(0) => i_init_done,
            o_d    => init_sync
        );

    o_req_tog <= req_i;
    o_c_we    <= we_l;
    o_ready   <= '1' when st = ST_DONE else '0';
    show_pend <= early_rdata and st = ST_DONE and we_l = '0';
    o_rdata   <= pending when show_pend else rdata_q;
    o_rdata_x <= pending_x when show_pend else rdx_q;
    o_c_line  <= line_l;
    o_rdata_y <= pending_y when show_pend else rdy_q;
    o_c_line_wide <= wide_l;

    -- Os registradores da linha larga seguem os mesmos eventos do processo principal: o pedido, a resposta do
    -- controlador e a entrega ao core.
    gen_wide_regs : if line_words = 8 generate

        proc_wide_regs : process (i_clk_cpu) is
        begin

            if rising_edge(i_clk_cpu) then
                if st = ST_IDLE and (i_rden = '1' or i_wren = '1') and init_sync(0) = '1' then
                    wide_l      <= i_line_wide;
                    o_c_wdata_y <= i_wdata_y;
                    o_c_be_y    <= i_byteena_y;
                end if;
                if st = ST_WAIT and ack_sync(0) = req_i then
                    pending_y <= i_c_rdata_y;
                end if;
                if st = ST_DONE and i_mem_advance = '1' and we_l = '0' then
                    rdy_q <= pending_y;
                end if;
            end if;

        end process proc_wide_regs;

    end generate gen_wide_regs;

    gen_no_wide_regs : if line_words = 4 generate
        wide_l      <= '0';
        o_c_wdata_y <= (others => '0');
        o_c_be_y    <= (others => '0');
        pending_y   <= (others => '0');
        rdy_q       <= (others => '0');
    end generate gen_no_wide_regs;

    proc_bridge_fsm : process (i_clk_cpu) is
    begin

        if rising_edge(i_clk_cpu) then
            if i_rst_cpu = '1' then
                st    <= ST_IDLE;
                req_i <= '0';
                we_l  <= '0';
            else

                case st is

                    when ST_IDLE =>

                        if (i_rden = '1' or i_wren = '1') and init_sync(0) = '1' then
                            o_c_addr    <= chip_addr(i_addr(addr_bits + 1 downto 2));
                            o_c_wdata   <= i_wdata;
                            o_c_be      <= i_byteena;
                            line_l      <= i_line;
                            o_c_wdata_x <= i_wdata_x;
                            o_c_be_x    <= i_byteena_x;
                            we_l        <= i_wren;
                            req_i       <= not req_i;
                            st          <= ST_WAIT;
                        end if;

                    when ST_WAIT =>

                        if ack_sync(0) = req_i then
                            pending   <= i_c_rdata;
                            pending_x <= i_c_rdata_x;
                            st        <= ST_DONE;
                        end if;

                    when ST_DONE =>

                        if i_mem_advance = '1' then
                            if we_l = '0' then
                                rdata_q <= pending;
                                rdx_q   <= pending_x;
                            end if;
                            st <= ST_IDLE;
                        end if;

                end case;

            end if;
        end if;

    end process proc_bridge_fsm;

end architecture rtl;
