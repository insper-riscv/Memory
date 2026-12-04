// Propriedades do ram_dbg_port, verificadas na netlist Verilog que o GHDL sintetiza do VHDL. O núcleo e o mestre de
// depuração são entradas livres, presas aos próprios contratos: o núcleo mantém o pedido até o ready e o advance
// valerem juntos, salvo no reset dele, e o hospedeiro só faz um pedido novo depois da resposta, com os sinais parados
// até ela. O chip é um modelo do contrato de dados da RAM: aceita um pedido quando está livre, registra o pedido,
// responde depois de um tempo qualquer, mantém o ready até o advance e só troca o dado lido no advance de uma leitura.
`ifndef K
`define K 2      // o chip responde em até K ciclos (só a vivacidade usa)
`endif
`ifndef N
`define N 13     // um pedido é atendido em até N ciclos
`endif

module props (input clk);
  (* anyseq *) wire rst, cpu_rst;
  (* anyseq *) wire [31:0] addr, wdata, dbg_wdata;
  (* anyseq *) wire [3:0] be, dbg_be;
  (* anyseq *) wire [95:0] wdata_x;
  (* anyseq *) wire rden, wren, line, adv, dbg_req, dbg_we;
  (* anyseq *) wire [22:0] dbg_addr;
  (* anyseq *) wire c_answer;
  (* anyseq *) wire [31:0] c_new;
  (* anyseq *) wire [95:0] c_new_x;
  wire ready, dbg_ack, o_rden, o_wren, o_line, o_adv, c_ready;
  wire [31:0] rdata, dbg_rdata, o_addr, o_wdata;
  wire [3:0] o_be;
  wire [95:0] rdata_x, o_wdata_x;
  wire [2:0] d_state;
  wire d_last_cpu, d_we;
  reg [31:0] c_data = 0;
  reg [95:0] c_data_x = 0;

  ram_dbg_port dut (.i_clk(clk), .i_rst(rst), .i_cpu_rst(cpu_rst),
    .i_addr(addr), .i_rden(rden), .i_wren(wren), .i_wdata(wdata), .i_byteena(be), .i_line(line),
    .i_wdata_x(wdata_x), .i_advance(adv), .o_ready(ready), .o_rdata(rdata), .o_rdata_x(rdata_x),
    .i_dbg_req_tog(dbg_req), .o_dbg_ack_tog(dbg_ack), .i_dbg_we(dbg_we), .i_dbg_addr(dbg_addr),
    .i_dbg_wdata(dbg_wdata), .i_dbg_be(dbg_be), .o_dbg_rdata(dbg_rdata),
    .o_addr(o_addr), .o_rden(o_rden), .o_wren(o_wren), .o_wdata(o_wdata), .o_byteena(o_be), .o_line(o_line),
    .o_wdata_x(o_wdata_x), .o_advance(o_adv), .i_ready(c_ready), .i_rdata(c_data), .i_rdata_x(c_data_x),
    .dbg_state(d_state), .dbg_last_cpu(d_last_cpu), .dbg_we_q(d_we));

  localparam [2:0] S_IDLE = 3'd0, S_CPU = 3'd1, S_DBG = 3'd2, S_DRAIN = 3'd3, S_CPU_DATA = 3'd4, S_DBG_DATA = 3'd5;

  // ---- o chip ----
  localparam [1:0] C_IDLE = 2'd0, C_BUSY = 2'd1, C_DONE = 2'd2;
  reg [1:0] c_state = C_IDLE;
  reg c_write = 0;
  reg [31:0] c_addr = 0;
  assign c_ready = c_state == C_DONE;
  always @(posedge clk) begin
    if (rst) begin
      c_state <= C_IDLE;
      c_data <= 0;
      c_data_x <= 0;
    end else case (c_state)
      C_IDLE: if (o_rden || o_wren) begin c_state <= C_BUSY; c_write <= o_wren; c_addr <= o_addr; end
      C_BUSY: if (c_answer) c_state <= C_DONE;
      default: if (o_adv) begin
        c_state <= C_IDLE;
        if (!c_write) begin c_data <= c_new; c_data_x <= c_new_x; end
      end
    endcase
  end

  // ---- o histórico ----
  wire done = ready && adv && !cpu_rst;
  wire pend = dbg_req != dbg_ack;
  reg f_past_valid = 0, p_rst = 1, p_cpu_rst = 1;
  reg p_rden = 0, p_wren = 0, p_done = 0, p_read_done = 0, p_pend = 0, p_dbg_req = 0, p_dbg_ack = 0, p_dbg_we = 0;
  reg [31:0] p_addr = 0, p_wdata = 0, p_rdata = 0, p_dbg_wdata = 0, p_dbg_rdata = 0, p_o_addr = 0;
  reg [95:0] p_wdata_x = 0, p_rdata_x = 0;
  reg [22:0] p_dbg_addr = 0;
  reg [3:0] p_be = 0, p_dbg_be = 0;
  reg p_line = 0;
  reg [2:0] p_state = 0;
  reg [4:0] cpu_wait = 0, dbg_wait = 0;
  reg [2:0] c_wait = 0;
  always @(posedge clk) begin
    f_past_valid <= 1;
    p_rst <= rst; p_cpu_rst <= cpu_rst;
    p_rden <= rden; p_wren <= wren; p_done <= done; p_read_done <= done && !c_write;
    p_addr <= addr; p_wdata <= wdata; p_wdata_x <= wdata_x; p_be <= be; p_line <= line;
    p_rdata <= rdata; p_rdata_x <= rdata_x; p_dbg_rdata <= dbg_rdata;
    p_pend <= pend; p_dbg_req <= dbg_req; p_dbg_ack <= dbg_ack; p_dbg_we <= dbg_we;
    p_dbg_addr <= dbg_addr; p_dbg_wdata <= dbg_wdata; p_dbg_be <= dbg_be;
    p_state <= d_state; p_o_addr <= o_addr;
    cpu_wait <= (!rst && !cpu_rst && (rden || wren) && !ready) ? cpu_wait + 1 : 0;
    dbg_wait <= (!rst && pend) ? dbg_wait + 1 : 0;
    c_wait <= (c_state == C_BUSY) ? c_wait + 1 : 0;
  end

  // ---- o ambiente ----
  always @* if (!f_past_valid) assume (rst && cpu_rst && !dbg_req);
  always @* if (f_past_valid) assume (!rst);
  always @(posedge clk) if (f_past_valid && !p_rst) begin
    // o núcleo mantém o pedido até o fim dele, salvo no reset do núcleo
    if ((p_rden || p_wren) && !p_done && !p_cpu_rst && !cpu_rst)
      assume (rden == p_rden && wren == p_wren && addr == p_addr && line == p_line && wdata == p_wdata
              && wdata_x == p_wdata_x && be == p_be);
    // o hospedeiro mantém o pedido até a resposta e não pede outro antes dela
    if (p_pend) assume (dbg_req == p_dbg_req && dbg_we == p_dbg_we && dbg_addr == p_dbg_addr
                        && dbg_wdata == p_dbg_wdata && dbg_be == p_dbg_be);
  end

  // ---- invariantes e propriedades ----
  always @* if (f_past_valid) begin
    assert (d_state <= S_DBG_DATA);
    // 1. O chip só trabalha enquanto há um acesso, e o acesso que ele registrou é o que o bloco mantém.
    if (c_state != C_IDLE) assert (d_state == S_CPU || d_state == S_DBG || d_state == S_DRAIN);
    if (c_state != C_IDLE) assert (c_write == d_we && c_addr == o_addr);
    if (d_state == S_CPU || d_state == S_DBG || d_state == S_DRAIN) assert (o_rden != o_wren);
    else assert (!o_rden && !o_wren && !o_adv);
    // 2. Só o acesso do núcleo recebe o ready dele.
    if (ready) assert (d_state == S_CPU && c_ready);
    // O pedido do hospedeiro em atendimento segue pendente, e o tipo registrado é o dele.
    if (d_state == S_DBG || d_state == S_DBG_DATA) assert (pend && d_we == dbg_we);
    // O ciclo do dado só existe depois de uma leitura.
    if (d_state == S_DBG_DATA || d_state == S_CPU_DATA) assert (!d_we);
  end

  always @(posedge clk) if (f_past_valid && !p_rst && !rst) begin
    // 3. O endereço do chip não muda no meio de um acesso.
    if ((p_state == S_CPU || p_state == S_DBG || p_state == S_DRAIN) && d_state != S_IDLE) assert (o_addr == p_o_addr);
    // 4. O dado do núcleo só muda no fim de uma leitura dele ou no reset dele: o hospedeiro não o troca.
    if (p_read_done) assert (rdata == c_data && rdata_x == c_data_x);
    else if (!p_cpu_rst) assert (rdata == p_rdata && rdata_x == p_rdata_x);
    // 5. A resposta ao hospedeiro é a do pedido pendente, e o dado lido muda só junto dela.
    if (dbg_ack != p_dbg_ack) assert (p_pend && dbg_ack == p_dbg_req);
    if (dbg_ack != p_dbg_ack && !p_dbg_we) assert (dbg_rdata == c_data);
    if (dbg_ack == p_dbg_ack) assert (dbg_rdata == p_dbg_rdata);
  end

`ifdef FAIRNESS
  // 6. Com o chip respondendo em até K ciclos e o advance no próprio ciclo do ready, o núcleo (fora do reset) e o
  // hospedeiro são atendidos em até N ciclos, qualquer que seja o outro.
  always @* begin
    assume (adv == ready);
    assume (!(c_state == C_BUSY && c_wait == `K - 1 && !c_answer));
  end
  always @* if (f_past_valid) begin
    assert (cpu_wait <= `N);
    assert (dbg_wait <= `N);
  end
`endif

`ifdef COVER
  reg dropped = 0;
  always @(posedge clk) if (d_state == S_DRAIN) dropped <= 1;
  always @(posedge clk) if (f_past_valid) begin
    cover (p_read_done);
    cover (dbg_ack != p_dbg_ack && !p_dbg_we);
    cover (dbg_ack != p_dbg_ack && p_dbg_we);
    cover (dropped && done);
    cover (cpu_rst && dbg_ack != p_dbg_ack);
    cover (d_state == S_DBG && (rden || wren));
    cover (d_state == S_CPU && pend);
  end
`endif
endmodule
