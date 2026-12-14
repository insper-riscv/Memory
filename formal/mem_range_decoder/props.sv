// Propriedades do mem_range_decoder, verificadas na netlist Verilog que o GHDL sintetiza do VHDL, com três faixas
// contíguas a partir de 4 KiB dentro da janela de 26 bits: o escravo 0 de 64 KiB, o 1 de 128 KiB e o 2 de 4 KiB, o
// único de dado atrasado. Com -DRAM os três são atrasados e late_outside é verdadeiro, a configuração das portas da
// memória de dados. Com -DHOLES as faixas são soltas (bases_kib): o escravo 0 em 4 KiB, o 2 em 128 KiB e o 1 em
// 256 KiB, fora de ordem e com buracos entre elas, e o pedido fora delas espera 3 ciclos a mais (hole_wait). As duas
// definições juntas são as portas da memória de dados com buracos. O mestre e os três escravos são entradas livres;
// os registradores (transação em andamento, escravo dela, se ela é uma escrita, escravo da última leitura concluída
// e, com espera, os ciclos já esperados) são expostos. Nada se supõe sobre o endereço, a leitura ou a escrita: eles
// podem mudar no meio de um pedido, e a seleção não pode mudar.
// pedido, e a seleção não pode mudar.
module props (input clk);
  // Começo e fim (exclusivo), em KiB, da faixa de cada escravo.
`ifdef HOLES
  localparam [15:0] B0 = 16'd4, E0 = 16'd68, B1 = 16'd256, E1 = 16'd384, B2 = 16'd128, E2 = 16'd132;
  localparam [3:0] WAIT = 4'd3;
`else
  localparam [15:0] B0 = 16'd4, E0 = 16'd68, B1 = 16'd68, E1 = 16'd196, B2 = 16'd196, E2 = 16'd200;
  localparam [3:0] WAIT = 4'd0;
`endif
`ifdef RAM
  localparam [2:0] LATE = 3'b111;
  localparam LATE_OUT = 1'b1;
`else
  localparam [2:0] LATE = 3'b100;
  localparam LATE_OUT = 1'b0;
`endif
  (* anyseq *) wire rst;
  (* anyseq *) wire [31:0] addr;
  (* anyseq *) wire rden, line, advance, wren;
  (* anyseq *) wire [31:0] wdata;
  (* anyseq *) wire [3:0] byteena;
  (* anyseq *) wire [95:0] wdata_x;
  (* anyseq *) wire [2:0] s_ready, s_busy;
  (* anyseq *) wire [95:0] s_rdata;
  (* anyseq *) wire [287:0] s_rdata_x;
  wire ready, busy, sline, d_busy;
  wire [31:0] rdata, saddr;
  wire [95:0] rdata_x;
  wire [2:0] srden, sadv, swren, d_sel, d_rd;
  wire [31:0] swdata;
  wire [3:0] sbyteena;
  wire [95:0] swdata_x;
  wire d_write;
`ifdef HOLES
  wire [3:0] d_waited;
`endif

  mem_range_decoder dut (.i_clk(clk), .i_rst(rst),
    .i_addr(addr), .i_rden(rden), .i_line(line), .i_advance(advance), .o_ready(ready), .o_busy(busy),
    .o_rdata(rdata), .o_rdata_x(rdata_x), .o_s_addr(saddr), .o_s_line(sline), .o_s_rden(srden), .o_s_advance(sadv),
    .i_s_ready(s_ready), .i_s_busy(s_busy), .i_s_rdata(s_rdata), .i_s_rdata_x(s_rdata_x),
    .i_wren(wren), .i_wdata(wdata), .i_byteena(byteena), .i_wdata_x(wdata_x),
    .o_s_wren(swren), .o_s_wdata(swdata), .o_s_byteena(sbyteena), .o_s_wdata_x(swdata_x),
`ifdef HOLES
    .dbg_waited_q(d_waited),
`endif
    .dbg_busy_q(d_busy), .dbg_sel_q(d_sel), .dbg_rd_q(d_rd), .dbg_write_q(d_write));

  // A faixa do endereço atual: só os bits 25 a 10 contam.
  wire [15:0] kib = addr[25:10];
  wire [2:0] range = {kib >= B2 && kib < E2, kib >= B1 && kib < E1, kib >= B0 && kib < E0};

  function [31:0] word_of(input [2:0] who);
    word_of = ({32{who[0]}} & s_rdata[31:0]) | ({32{who[1]}} & s_rdata[63:32]) | ({32{who[2]}} & s_rdata[95:64]);
  endfunction
  function [95:0] line_of(input [2:0] who);
    line_of = ({96{who[0]}} & s_rdata_x[95:0]) | ({96{who[1]}} & s_rdata_x[191:96])
            | ({96{who[2]}} & s_rdata_x[287:192]);
  endfunction

  // O modelo de referência: há uma transação, o escravo escolhido quando ela começou, se ela é uma escrita, o escravo
  // da última leitura concluída e os ciclos já passados na transação, até WAIT.
  reg f_busy = 0, f_write = 0;
  reg [2:0] f_sel = 0, f_last = 0;
  reg [3:0] f_waited = 0;
  wire req = f_busy || rden || wren;
  wire [2:0] cur = f_busy ? f_sel : range;
  wire done = ready && advance;
  always @(posedge clk) begin
    if (rst) begin
      f_busy <= 0; f_sel <= 0; f_last <= 0; f_write <= 0; f_waited <= 0;
    end else begin
      f_busy <= req && !done;
      f_sel <= cur;
      if (!f_busy) f_write <= wren;
      if (done && !f_write) f_last <= f_sel;
      if (!f_busy) f_waited <= 0;
      else if (f_waited < WAIT) f_waited <= f_waited + 1;
    end
  end

  reg f_past_valid = 0;
  reg p_busy = 0, p_rden = 0, p_ready = 0, p_adv = 0, p_wren = 0, p_write = 0;
  reg [2:0] p_last = 0;
  reg p_rst = 1;
  always @(posedge clk) begin
    f_past_valid <= 1;
    p_busy <= f_busy; p_rden <= rden; p_ready <= ready; p_adv <= advance; p_last <= f_last; p_rst <= rst;
    p_wren <= wren; p_write <= f_write;
  end

  // ---- o ambiente ----
  always @* if (!f_past_valid) assume (rst);
  always @* if (f_past_valid) assume (!rst);

  always @* if (f_past_valid) begin
    // 0. Os registradores do decodificador são os do modelo de referência.
    assert (d_busy == f_busy && d_rd == f_last);
    if (f_busy) assert (d_sel == f_sel && d_write == f_write);
    assert ($onehot0(f_sel) && $onehot0(f_last));
    // 1. No máximo um escravo recebe o pedido, e é o da faixa do começo da transação.
    assert ($onehot0(srden) && $onehot0(sadv));
    assert (srden == (rden ? cur : 3'b000));
    assert ($onehot0(swren) && swren == (wren ? cur : 3'b000));
    assert (swdata == wdata && sbyteena == byteena && swdata_x == wdata_x);
    // 2. O avanço só vai ao escravo da transação em andamento.
    assert (sadv == ((f_busy && advance) ? f_sel : 3'b000));
    // 3. A resposta é a do escravo escolhido; fora de todas as faixas, sobe sem escravo algum no ciclo seguinte e
    // mais os WAIT de espera.
    assert (f_waited <= WAIT);
`ifdef HOLES
    assert (d_waited == f_waited);
`endif
    if (!f_busy) assert (!ready);
    if (f_busy && f_sel == 3'b000) assert (ready == (f_waited == WAIT));
    if (f_busy && f_sel != 3'b000) assert (ready == |(f_sel & s_ready));
    // 4. O dado visto é o do escravo da transação no ready de uma leitura de escravo comum (ou fora de todas as faixas
    // sem late_outside) e o da última leitura concluída no resto.
    if (ready && !f_write && (f_sel & LATE) == 3'b000 && !(LATE_OUT && f_sel == 3'b000))
      assert (rdata == word_of(f_sel) && rdata_x == line_of(f_sel));
    else assert (rdata == word_of(f_last) && rdata_x == line_of(f_last));
    // 5. Endereço e pedido de linha passam sem mudar, e o ocupado é o de algum escravo.
    assert (saddr == addr && sline == line && busy == |s_busy);
  end

  // 6. Sem travar: sem espera, um pedido fora de todas as faixas está pronto na borda seguinte à do pedido; a
  // propriedade 3 conta a espera.
  always @(posedge clk)
    if (f_past_valid && !p_rst && !p_busy && (p_rden || p_wren) && f_sel == 3'b000 && WAIT == 0) assert (ready);
  // 7. Depois do avanço de uma leitura concluída, o dado fica no escravo dela até a próxima leitura concluir; uma
  // escrita concluída não o muda.
  always @(posedge clk) if (f_past_valid && !p_rst && (!(p_ready && p_adv) || p_write)) assert (d_rd == p_last);

`ifdef COVER
  reg [3:0] seen = 0;
  reg crossed = 0;
  reg [2:0] wrote = 0;
  always @(posedge clk) if (!rst && done) begin
    if (f_write) wrote <= wrote | f_sel;
    if (f_sel == 3'b000) seen[3] <= 1;
    else seen[2:0] <= seen[2:0] | f_sel;
    if (f_last == 3'b001 && f_sel == 3'b010 && line) crossed <= 1;
  end
  always @* if (f_past_valid) begin
    cover (seen == 4'b1111);
    cover (crossed);
    cover (ready && f_sel == 3'b100 && f_last == 3'b001 && rdata != word_of(3'b100));
    cover (wrote == 3'b111);
    cover (ready && advance && f_write && f_sel == 3'b010 && f_last == 3'b001);
    cover (ready && advance && f_sel == 3'b000);
    cover (f_busy && f_sel == 3'b001 && range == 3'b010);
`ifdef HOLES
    // Um pedido num buraco entre duas faixas, leitura ou escrita, conclui sem escravo.
    cover (ready && advance && !f_write && f_sel == 3'b000 && kib >= E0 && kib < B2);
    cover (ready && advance && f_write && f_sel == 3'b000 && kib >= E0 && kib < B2);
`endif
  end
`endif
endmodule
