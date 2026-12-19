// Two BGs, single rank, BL16, open rows. Only accepted writes update deadlines.
module write_guard(
  input logic clk, reset, accept, bg, masked, known,
  input logic [15:0] tick, short_gap,
  output logic ready
);
  logic [15:0] bus, jw[0:1], rmw[0:1];
  assign ready = (tick >= bus) && (tick >= ((known && !masked) ? jw[bg] : rmw[bg]));
  always_ff @(posedge clk) begin
    if (reset) begin
      bus <= 0;
      jw[0] <= 0; jw[1] <= 0;
      rmw[0] <= 0; rmw[1] <= 0;
    end else if (accept && ready) begin
      bus <= tick + 8;
      jw[bg] <= tick + short_gap;
      rmw[bg] <= tick + (short_gap<<1);
    end
  end
endmodule

`ifndef SYNTHESIS
module tb;
  logic clk=0, reset, accept, bg, masked, known, ready;
  logic [15:0] tick, short_gap;
  write_guard dut(.*);
  initial begin
    while ($fscanf(32'h80000000,"%d %d %d %d %d %d %d",reset,accept,bg,masked,known,tick,short_gap)==7) begin
      #1;
      if (!reset) $display("%b",ready);
      #1 clk=1; #1 clk=0;
    end
  end
endmodule
`endif
