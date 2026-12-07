-- =============================================================================
-- Modelo de simulação da macro sram_2rw (SRAM de duas portas de palavra inteira)
--
-- Duas portas de leitura e escrita com o mesmo contrato da porta da sram_1rw: conteúdo
-- indefinido na partida, um ciclo de latência, saída indefinida num ciclo de escrita com leitura
-- e saída conservada sem leitura. Duas escritas no mesmo endereço ou uma leitura no endereço que
-- a outra porta escreve na mesma borda não têm resultado garantido pelo projeto. Só para
-- simulação.
-- =============================================================================

library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

entity sram_2rw is
    generic (
        -- Quantidade de palavras.
        word_count    : positive := 1024;
        -- Largura do endereço de palavra, em bits.
        address_width : positive := 10;
        -- Largura da palavra, em bits.
        data_width    : positive := 32
    );
    port (
        -- Clock da porta A.
        i_clk_a     : in    std_logic;
        -- Índice da palavra da porta A.
        i_address_a : in    std_logic_vector(address_width - 1 downto 0);
        -- Dado de escrita da porta A.
        i_data_a    : in    std_logic_vector(data_width - 1 downto 0);
        -- Habilita a leitura da porta A.
        i_rden_a    : in    std_logic;
        -- Habilita a escrita da porta A.
        i_wren_a    : in    std_logic;
        -- Palavra lida pela porta A.
        o_q_a       : out   std_logic_vector(data_width - 1 downto 0);
        -- Clock da porta B.
        i_clk_b     : in    std_logic;
        -- Índice da palavra da porta B.
        i_address_b : in    std_logic_vector(address_width - 1 downto 0);
        -- Dado de escrita da porta B.
        i_data_b    : in    std_logic_vector(data_width - 1 downto 0);
        -- Habilita a leitura da porta B.
        i_rden_b    : in    std_logic;
        -- Habilita a escrita da porta B.
        i_wren_b    : in    std_logic;
        -- Palavra lida pela porta B.
        o_q_b       : out   std_logic_vector(data_width - 1 downto 0)
    );
end entity sram_2rw;

architecture model of sram_2rw is

    -- Vetor de palavras da SRAM.
    type words_t is array (0 to word_count - 1) of std_logic_vector(data_width - 1 downto 0);

    -- Conteúdo alocado dinamicamente: uma memória grande não cabe na pilha do simulador.
    type words_ptr_t is access words_t;

    -- Conteúdo compartilhado pelas duas portas.
    type memory_t is protected

        -- Grava a palavra do índice dado.
        procedure write (index : natural; data : std_logic_vector(data_width - 1 downto 0));

        -- Lê a palavra do índice dado.
        impure function read (index : natural) return std_logic_vector;

    end protected memory_t;

    -- Corpo da memória compartilhada.
    type memory_t is protected body

        -- Palavras guardadas, alocadas no primeiro acesso.
        variable words : words_ptr_t;

        procedure write (index : natural; data : std_logic_vector(data_width - 1 downto 0)) is
        begin

            if words = null then
                words := new words_t;
            end if;

            words(index) := data;

        end procedure write;

        impure function read (index : natural) return std_logic_vector is
        begin

            if words = null then
                words := new words_t;
            end if;

            return words(index);

        end function read;

    end protected body memory_t;

    -- Memória do modelo.
    shared variable memory : memory_t;

    -- Executa o acesso de uma porta e devolve a saída nova dela.
    impure function access_port (
        address : std_logic_vector;
        data    : std_logic_vector;
        rden    : std_logic;
        wren    : std_logic;
        held    : std_logic_vector
    ) return std_logic_vector is

        -- Saída da porta depois da borda.
        variable result : std_logic_vector(data_width - 1 downto 0) := held;
        -- Índice da palavra pedida.
        variable index  : natural;

    begin

        if wren /= '1' and rden /= '1' then
            return result;
        end if;

        if is_x(address) then
            return (data_width - 1 downto 0 => 'X');
        end if;

        index := to_integer(unsigned(address));

        if index >= word_count then
            return (data_width - 1 downto 0 => 'X');
        end if;

        if wren = '1' then
            memory.write(index, data);

            if rden = '1' then
                result := (others => 'X');
            end if;

            return result;
        end if;

        return memory.read(index);

    end function access_port;

begin

    proc_port_a : process (i_clk_a) is
    begin

        if rising_edge(i_clk_a) then
            o_q_a <= access_port(i_address_a, i_data_a, i_rden_a, i_wren_a, o_q_a);
        end if;

    end process proc_port_a;

    proc_port_b : process (i_clk_b) is
    begin

        if rising_edge(i_clk_b) then
            o_q_b <= access_port(i_address_b, i_data_b, i_rden_b, i_wren_b, o_q_b);
        end if;

    end process proc_port_b;

end architecture model;
