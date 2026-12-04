// Propriedades do ram_port_arbiter, verificadas na netlist Verilog que o GHDL sintetiza do VHDL. Os dois mestres (a
// porta de dados, que lê e escreve, e a de instruções, que só lê) são entradas livres, presas ao contrato por uma só
// suposição: o pedido fica no barramento até o ready e o advance valerem juntos. O advance é livre. O chip é um modelo
// do contrato de dados da RAM: aceita um pedido quando está livre, responde depois de um tempo qualquer, mantém o
// ready até o advance e só troca o dado lido na borda do advance de uma leitura.
`ifndef K
`define K 2      // o chip responde em até K ciclos (só a vivacidade usa)
`endif
`ifndef N
`define N 9      // um mestre é atendido em até N ciclos depois de pedir
`endif

module props (input clk);
  (* anyseq *) wire rst;
  (* anyseq *) wire [31:0] a_addr, b_addr, a_wdata;
  (* anyseq *) wire [3:0] a_be;
  (* anyseq *) wire [95:0] a_wdata_x;
  (* anyseq *) wire a_rden, a_wren, a_line, a_adv, b_rden, b_line, b_adv;
  (* anyseq *) wire c_answer;
  (* anyseq *) wire [31:0] c_new;
  (* anyseq *) wire [95:0] c_new_x;
  wire a_ready, b_ready, o_rden, o_wren, o_line, o_adv, c_ready;
  wire [31:0] a_rdata, b_rdata, o_addr, o_wdata;
  wire [3:0] o_be;
  wire [95:0] a_rdata_x, b_rdata_x, o_wdata_x;
  wire [1:0] d_owner;
  wire d_last_a, d_a_write, d_a_fresh, d_b_fresh;
  reg [31:0] c_data = 0;
  reg [95:0] c_data_x = 0;

  ram_port_arbiter dut (.i_clk(clk), .i_rst(rst),
    .i_a_addr(a_addr), .i_a_rden(a_rden), .i_a_wren(a_wren), .i_a_wdata(a_wdata), .i_a_byteena(a_be), .i_a_line(a_line),
    .i_a_wdata_x(a_wdata_x), .i_a_advance(a_adv), .o_a_ready(a_ready), .o_a_rdata(a_rdata), .o_a_rdata_x(a_rdata_x),
    .i_b_addr(b_addr), .i_b_rden(b_rden), .i_b_line(b_line), .i_b_advance(b_adv), .o_b_ready(b_ready),
    .o_b_rdata(b_rdata), .o_b_rdata_x(b_rdata_x),
    .o_addr(o_addr), .o_rden(o_rden), .o_wren(o_wren), .o_wdata(o_wdata), .o_byteena(o_be), .o_line(o_line),
    .o_wdata_x(o_wdata_x), .o_advance(o_adv), .i_ready(c_ready), .i_rdata(c_data), .i_rdata_x(c_data_x),
    .dbg_owner(d_owner), .dbg_last_a(d_last_a), .dbg_a_write_q(d_a_write), .dbg_a_fresh_q(d_a_fresh),
    .dbg_b_fresh_q(d_b_fresh));

  // ---- o chip ----
  localparam [1:0] C_IDLE = 2'd0, C_BUSY = 2'd1, C_DONE = 2'd2;
  reg [1:0] c_state = C_IDLE;
  reg c_write = 0;
  assign c_ready = c_state == C_DONE;
  always @(posedge clk) begin
    if (rst) begin
      c_state <= C_IDLE;
      c_data <= 0;
      c_data_x <= 0;
    end else case (c_state)
      C_IDLE: if (o_rden || o_wren) begin c_state <= C_BUSY; c_write <= o_wren; end
      C_BUSY: if (c_answer) c_state <= C_DONE;
      default: if (o_adv) begin
        c_state <= C_IDLE;
        if (!c_write) begin c_data <= c_new; c_data_x <= c_new_x; end
      end
    endcase
  end

  // ---- o histórico ----
  wire a_done = a_ready && a_adv;
  wire b_done = b_ready && b_adv;
  reg f_past_valid = 0, p_rst = 1;
  reg p_a_rden = 0, p_a_wren = 0, p_b_rden = 0, p_a_done = 0, p_b_done = 0, p_a_read_done = 0;
  reg [31:0] p_a_addr = 0, p_b_addr = 0, p_a_wdata = 0, p_a_rdata = 0, p_b_rdata = 0;
  reg [95:0] p_a_wdata_x = 0, p_a_rdata_x = 0, p_b_rdata_x = 0;
  reg [3:0] p_a_be = 0;
  reg p_a_line = 0, p_b_line = 0;
  reg [1:0] p_owner = 0;
  reg [4:0] a_wait = 0, b_wait = 0;
  reg [2:0] c_wait = 0;
  always @(posedge clk) begin
    f_past_valid <= 1;
    p_rst <= rst;
    p_a_rden <= a_rden; p_a_wren <= a_wren; p_b_rden <= b_rden;
    p_a_done <= a_done; p_b_done <= b_done;
    p_a_read_done <= a_done && !c_write;
    p_a_addr <= a_addr; p_b_addr <= b_addr; p_a_wdata <= a_wdata; p_a_wdata_x <= a_wdata_x; p_a_be <= a_be;
    p_a_line <= a_line; p_b_line <= b_line;
    p_a_rdata <= a_rdata; p_a_rdata_x <= a_rdata_x; p_b_rdata <= b_rdata; p_b_rdata_x <= b_rdata_x;
    p_owner <= d_owner;
    a_wait <= (!rst && (a_rden || a_wren) && !a_ready) ? a_wait + 1 : 0;
    b_wait <= (!rst && b_rden && !b_ready) ? b_wait + 1 : 0;
    c_wait <= (c_state == C_BUSY) ? c_wait + 1 : 0;
  end

  // ---- o ambiente ----
  always @* if (!f_past_valid) assume (rst);
  always @* if (f_past_valid) assume (!rst);
  // um mestre mantém o pedido, com o endereço e o dado, até o ready e o advance valerem juntos
  always @(posedge clk) if (f_past_valid && !p_rst) begin
    if ((p_a_rden || p_a_wren) && !p_a_done)
      assume (a_rden == p_a_rden && a_wren == p_a_wren && a_addr == p_a_addr && a_line == p_a_line
              && a_wdata == p_a_wdata && a_wdata_x == p_a_wdata_x && a_be == p_a_be);
    if (p_b_rden && !p_b_done) assume (b_rden && b_addr == p_b_addr && b_line == p_b_line);
  end

  // ---- invariantes e propriedades ----
  always @* if (f_past_valid) begin
    assert (d_owner != 2'd3);
    // o chip só trabalha para um dono, que mantém o pedido, e o tipo do acesso é o que o árbitro registrou
    if (c_state != C_IDLE) assert (d_owner != 2'd0);
    if (d_owner == 2'd1) assert ((a_rden || a_wren) && d_a_write == a_wren);
    if (d_owner == 2'd2) assert (b_rden);
    if (d_owner == 2'd1 && c_state != C_IDLE) assert (c_write == a_wren);
    if (d_owner == 2'd2 && c_state != C_IDLE) assert (!c_write);
    if (d_a_fresh || d_b_fresh) assert (d_owner == 2'd0 && !(d_a_fresh && d_b_fresh));
    // 1. Exclusão: nunca os dois mestres recebem a resposta ao mesmo tempo.
    assert (!(a_ready && b_ready));
    // 2. Só o dono recebe a resposta e só o dono dirige o chip; só a porta de dados escreve, com o próprio dado.
    if (a_ready) assert (d_owner == 2'd1 && c_ready);
    if (b_ready) assert (d_owner == 2'd2 && c_ready);
    if (d_owner == 2'd1) assert (o_addr == a_addr && o_rden == a_rden && o_wren == a_wren && o_line == a_line
                                 && o_adv == a_adv && a_ready == c_ready);
    if (d_owner == 2'd2) assert (o_addr == b_addr && o_rden && !o_wren && o_line == b_line && o_adv == b_adv
                                 && b_ready == c_ready);
    if (d_owner == 2'd0) assert (!o_rden && !o_wren && !o_adv && !a_ready && !b_ready);
    if (o_wren) assert (o_wdata == a_wdata && o_be == a_be && o_wdata_x == a_wdata_x);
  end

  always @(posedge clk) if (f_past_valid && !p_rst && !rst) begin
    // 3. A concessão fica com o mesmo mestre até o fim do acesso dele.
    if (p_owner == 2'd1 && !p_a_done) assert (d_owner == 2'd1);
    if (p_owner == 2'd2 && !p_b_done) assert (d_owner == 2'd2);
    // 4. O dado de um mestre só muda no fim de uma leitura dele, e passa a ser o do chip: o outro mestre não o troca.
    if (p_a_read_done) assert (a_rdata == c_data && a_rdata_x == c_data_x);
    else assert (a_rdata == p_a_rdata && a_rdata_x == p_a_rdata_x);
    if (p_b_done) assert (b_rdata == c_data && b_rdata_x == c_data_x);
    else assert (b_rdata == p_b_rdata && b_rdata_x == p_b_rdata_x);
  end

`ifdef FAIRNESS
  // 5. Com o chip respondendo em até K ciclos e o advance no próprio ciclo do ready, todo pedido é atendido em até N
  // ciclos, qualquer que seja o outro mestre.
  always @* begin
    assume (a_adv == a_ready);
    assume (b_adv == b_ready);
    assume (!(c_state == C_BUSY && c_wait == `K - 1 && !c_answer));
  end
  always @* if (f_past_valid) begin
    assert (a_wait <= `N);
    assert (b_wait <= `N);
  end
`endif

`ifdef COVER
  reg wrote = 0;
  always @(posedge clk) if (!rst && a_done && c_write) wrote <= 1;
  always @(posedge clk) if (f_past_valid) begin
    cover (a_done && !c_write);
    cover (b_done);
    cover (a_done && b_rden);
    cover (b_done && (a_rden || a_wren));
    cover (wrote && b_done);
    cover (d_owner == 2'd2 && a_rdata != c_data);
    cover (d_owner == 2'd1 && a_wren && a_ready && !a_adv);
  end
`endif
endmodule
