-- =============================================================================
-- Mestre de debug da SDRAM
--
-- Lê e escreve palavras da SDRAM em nome do hospedeiro, pelo árbitro, no clock
-- do controlador. Um comando é a inversão de cmd_tog (de qualquer clock,
-- sincronizada aqui) com op/be/addr/data estáveis da inversão até a resposta,
-- uma inversão de done_tog. O resultado (rsp_*) fica estável desde antes dessa
-- inversão até o próximo comando ser aceito.
--
-- Comandos (op):
--
--   0  nada
--   1  lê a palavra em addr
--   2  escreve data na palavra em addr, bytes por be
--   3  preenche count palavras a partir de addr com data (todos os bytes);
--      count vem do comando 4
--   4  define o count do comando 3 como data(24:0), até 2**24 palavras: a SDRAM inteira
--   5  lê a palavra seguinte à acessada por último
--   6  escreve data na palavra seguinte à acessada por último, bytes por be
--   7  controle, escolhido pelos bits 2 a 0 de be:
--        0  hold: o_core_hold recebe data(0), o núcleo fica parado enquanto vale '1'
--        1  crc32: lê count = data(24:0) palavras a partir de addr, calcula o CRC-32 (o do zlib, com os bytes de cada
--           palavra do menor para o maior endereço, valor inicial e final todo em 1) e devolve o resultado em rsp_data
--        2  seek: reservado ao núcleo JTAG (aponta o fluxo de rajada), aqui só responde
--        3 a 7  só respondem
--
-- O código usa os bits 2 a 0 de op. Com addr_bits igual a 25 (a SDRAM de 128 MB da
-- DE2-115), o bit 3 de op é o bit 24 do endereço de palavra do comando, o que cabe no
-- mesmo quadro de 64 bits da porta de depuração; com 24 (o padrão) o bit 3 é ignorado.
--
-- rsp_addr é a última palavra acessada (seus 24 bits baixos), rsp_data o que uma leitura devolveu e
-- rsp_status: bit 1 indica que o controlador não respondeu (o comando foi
-- descartado), bit 2 que a SDRAM está inicializada e bit 4 que o hold está ativo.
-- =============================================================================

library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

entity sdram_dbg_master is
    generic (
        -- Ciclos de espera pela resposta do controlador antes de descartar o comando.
        timeout_cycles : natural                := 1 * 2 ** 16;
        -- Bits do endereço de palavra da SDRAM (23, 24 ou 25: 32 MB, 64 MB ou 128 MB); com 25, o bit 3 de i_op é o bit
        -- 24 do endereço.
        addr_bits      : natural range 23 to 25 := 24
    );
    port (
        -- Clock do módulo.
        i_clk : in    std_logic;
        -- Reset, ativo em '1'.
        i_rst : in    std_logic;

        -- Alternância que pede um comando: cada inversão é um comando novo.
        i_cmd_tog    : in    std_logic;
        -- Alternância que confirma o comando concluído.
        o_done_tog   : out   std_logic;
        -- Código do comando de debug (0 a 7 nos bits 2 a 0) e, com addr_bits igual a 25, o bit 24 do endereço no bit 3.
        i_op         : in    std_logic_vector(3 downto 0);
        -- Habilita de bytes das escritas.
        i_be         : in    std_logic_vector(3 downto 0);
        -- Endereço de palavra do comando.
        i_addr       : in    std_logic_vector(23 downto 0);
        -- Dado de escrita ou, no comando 4, a quantidade de palavras do preenchimento.
        i_data       : in    std_logic_vector(31 downto 0);
        -- Última palavra acessada.
        o_rsp_addr   : out   std_logic_vector(23 downto 0);
        -- Dado devolvido pela última leitura.
        o_rsp_data   : out   std_logic_vector(31 downto 0);
        -- Status do último comando: bit 1 sem resposta do controlador, bit 2 SDRAM inicializada, bit 4 hold ativo.
        o_rsp_status : out   std_logic_vector(7 downto 0);

        -- A inicialização da SDRAM terminou ('1').
        i_init_done : in    std_logic;

        -- Porta do mestre B (porta de debug): alternância que pede um acesso, cada inversão é um pedido novo.
        o_b_req_tog : out   std_logic;
        -- Porta do mestre B (porta de debug): alternância que confirma o acesso, igual a req_tog quando o pedido foi
        -- atendido.
        i_b_ack_tog : in    std_logic;
        -- Porta do mestre B (porta de debug): escrita ('1') ou leitura ('0').
        o_b_we      : out   std_logic;
        -- Porta do mestre B (porta de debug): endereço de palavra.
        o_b_addr    : out   std_logic_vector(addr_bits - 1 downto 0);
        -- Porta do mestre B (porta de debug): dado de escrita.
        o_b_wdata   : out   std_logic_vector(31 downto 0);
        -- Porta do mestre B (porta de debug): habilita de bytes da escrita.
        o_b_be      : out   std_logic_vector(3 downto 0);
        -- Porta do mestre B (porta de debug): dado lido.
        i_b_rdata   : in    std_logic_vector(31 downto 0);

        -- Pede ao SoC que mantenha o núcleo em reset ('1'), ligado pelo comando 7 com be = 0; zera no reset do módulo.
        o_core_hold : out   std_logic
    );
end entity sdram_dbg_master;

architecture rtl of sdram_dbg_master is

    -- Estados do mestre: livre, esperando a resposta, avançando para a próxima palavra do preenchimento ou do CRC e
    -- publicando o resultado do CRC.
    type state_t is (ST_IDLE, ST_WAIT, ST_NEXT, ST_FIN);

    -- Estado atual do mestre.
    signal st : state_t := ST_IDLE;

    -- Toggle de comando do hospedeiro, sincronizado com i_clk.
    signal cmd_sync : std_logic_vector(0 downto 0);
    -- Toggle de conclusão (registrado).
    signal done_i   : std_logic := '0';
    -- Toggle de pedido ao árbitro (registrado).
    signal req_i    : std_logic := '0';
    -- Há um comando novo pendente.
    signal pending  : std_logic;

    -- Comando em execução.
    signal op_l      : std_logic_vector(3 downto 0)      := (others => '0');
    -- Habilita de bytes do comando em execução.
    signal be_l      : std_logic_vector(3 downto 0)      := (others => '0');
    -- Dado do comando em execução.
    -- Largura física do dispositivo ou do protocolo (32 bits), não do núcleo.
    signal data_l    : std_logic_vector(31 downto 0)     := (others => '0');
    -- Palavra sendo acessada.
    signal cur_addr  : unsigned(addr_bits - 1 downto 0)  := (others => '0');
    -- Palavra acessada por último.
    signal last      : unsigned(addr_bits - 1 downto 0)  := (others => '0');
    -- Endereço de palavra do comando na entrada: i_addr e, com addr_bits igual a 25, o bit 3 de i_op acima dele.
    signal cmd_addr  : unsigned(addr_bits - 1 downto 0);
    -- Quantidade definida para o comando 3 (até 2**24).
    signal count     : unsigned(24 downto 0)             := (others => '0');
    -- Palavras do preenchimento ainda por escrever.
    signal left      : unsigned(24 downto 0)             := (others => '0');
    -- Contador de ciclos da espera pela resposta do controlador.
    signal wcnt      : natural range 0 to timeout_cycles := 0;
    -- O controlador não respondeu no prazo (registrado).
    signal err       : std_logic                         := '0';
    -- init_done do controlador, sincronizado com i_clk.
    signal init_sync : std_logic_vector(0 downto 0);
    -- Dado lido devolvido ao hospedeiro (registrado).
    signal rdata_i   : std_logic_vector(31 downto 0)     := (others => '0');
    -- Acumulador do CRC-32 do comando 7 com be = 1.
    signal crc       : std_logic_vector(31 downto 0)     := (others => '1');
    -- Pedido de parada do núcleo (registrado).
    signal hold_i    : std_logic                         := '0';

    -- Polinômio do CRC-32 (IEEE 802.3, o do zlib), refletido: o bit menos significativo sai primeiro.
    constant CRC_POLY : std_logic_vector(31 downto 0) := x"EDB88320";

    -- Acumula uma palavra no CRC-32: os bits entram do menos significativo ao mais significativo, o que equivale aos
    -- quatro bytes na ordem do menor para o maior endereço (palavra little-endian).
    function crc32_word (
        c : std_logic_vector(31 downto 0);
        w : std_logic_vector(31 downto 0)
    ) return std_logic_vector is
        -- Acumulador local do CRC durante as 32 iterações.
        variable r : std_logic_vector(31 downto 0);
    begin

        r := c;
        for i in 0 to 31 loop
            if (r(0) xor w(i)) = '1' then
                r := ('0' & r(31 downto 1)) xor CRC_POLY;
            else
                r := '0' & r(31 downto 1);
            end if;
        end loop;

        return r;

    end function crc32_word;

begin

    -- Levam o toggle de comando e o init_done de outros clocks ao de i_clk.
    inst_sync_cmd : entity work.synchronizer
        port map (
            i_clk  => i_clk,
            i_rst  => i_rst,
            i_d(0) => i_cmd_tog,
            o_d    => cmd_sync
        );

    inst_sync_init : entity work.synchronizer
        port map (
            i_clk  => i_clk,
            i_rst  => i_rst,
            i_d(0) => i_init_done,
            o_d    => init_sync
        );

    o_done_tog   <= done_i;
    o_b_req_tog  <= req_i;
    o_rsp_addr   <= std_logic_vector(resize(last, 24));
    cmd_addr     <= unsigned(i_op(3 downto 3) & i_addr) when addr_bits = 25 else resize(unsigned(i_addr), addr_bits);
    o_rsp_data   <= rdata_i;
    o_rsp_status <= "000" & hold_i & '0' & init_sync(0) & err & '0';
    o_core_hold  <= hold_i;
    pending      <= '1' when cmd_sync(0) /= done_i else '0';

    proc_dbg_master : process (i_clk) is

        procedure issue (
            a  : unsigned(addr_bits - 1 downto 0);
            we : std_logic;
            -- Largura física do dispositivo ou do protocolo (32 bits), não do núcleo.
            d  : std_logic_vector(31 downto 0);
            b  : std_logic_vector(3 downto 0)
        ) is
        begin

            o_b_addr  <= std_logic_vector(a);
            o_b_we    <= we;
            o_b_wdata <= d;
            o_b_be    <= b;
            cur_addr  <= a;
            req_i     <= not req_i;
            wcnt      <= 0;
            st        <= ST_WAIT;

        end procedure issue;

    begin

        if rising_edge(i_clk) then
            if i_rst = '1' then
                st     <= ST_IDLE;
                done_i <= '0';
                req_i  <= '0';
                err    <= '0';
                last   <= (others => '0');
                hold_i <= '0';
                count  <= to_unsigned(1, 25);
            else

                case st is

                    when ST_IDLE =>

                        if pending = '1' then
                            -- os barramentos de comando estão estáveis desde a inversão de cmd_tog
                            op_l   <= i_op;
                            be_l   <= i_be;
                            data_l <= i_data;
                            err    <= '0';

                            case i_op(2 downto 0) is

                                when "001" =>

                                    issue(cmd_addr, '0', (others => '0'), "1111");

                                when "010" =>

                                    issue(cmd_addr, '1', i_data, i_be);

                                when "011" =>

                                    if count = 0 then
                                        done_i <= cmd_sync(0);
                                    else
                                        left <= count - 1;
                                        issue(cmd_addr, '1', i_data, "1111");
                                    end if;

                                when "100" =>

                                    count  <= unsigned(i_data(24 downto 0));
                                    done_i <= cmd_sync(0);

                                when "101" =>

                                    issue(last + 1, '0', (others => '0'), "1111");

                                when "110" =>

                                    issue(last + 1, '1', i_data, i_be);

                                when "111" =>

                                    case i_be(2 downto 0) is

                                        when "000" =>

                                            hold_i <= i_data(0);
                                            done_i <= cmd_sync(0);

                                        when "001" =>

                                            crc <= (others => '1');
                                            if unsigned(i_data(24 downto 0)) = 0 then
                                                rdata_i <= (others => '0');
                                                done_i  <= cmd_sync(0);
                                            else
                                                left <= unsigned(i_data(24 downto 0)) - 1;
                                                issue(cmd_addr, '0', (others => '0'), "1111");
                                            end if;

                                        when others =>

                                            done_i <= cmd_sync(0);

                                    end case;
                                when others =>

                                    done_i <= cmd_sync(0);

                            end case;

                        end if;

                    when ST_WAIT =>

                        if i_b_ack_tog = req_i then
                            last    <= cur_addr;
                            rdata_i <= i_b_rdata;
                            st      <= ST_NEXT;
                        elsif wcnt = timeout_cycles then
                            err    <= '1';
                            done_i <= cmd_sync(0);
                            st     <= ST_IDLE;
                        else
                            wcnt <= wcnt + 1;
                        end if;

                    when ST_NEXT =>

                        if op_l(2 downto 0) = "111" then
                            -- CRC: acumula a palavra lida e, na última, publica o resultado invertido.
                            crc <= crc32_word(crc, rdata_i);
                            if left /= 0 then
                                left <= left - 1;
                                issue(cur_addr + 1, '0', (others => '0'), "1111");
                            else
                                rdata_i <= not crc32_word(crc, rdata_i);
                                st      <= ST_FIN;
                            end if;
                        elsif op_l(2 downto 0) = "011" and left /= 0 then
                            left <= left - 1;
                            issue(cur_addr + 1, '1', data_l, "1111");
                        else
                            done_i <= cmd_sync(0);
                            st     <= ST_IDLE;
                        end if;

                    when ST_FIN =>

                        -- O resultado já está em rdata_i, estável antes da inversão de done_tog.
                        done_i <= cmd_sync(0);
                        st     <= ST_IDLE;

                end case;

            end if;
        end if;

    end process proc_dbg_master;

end architecture rtl;
