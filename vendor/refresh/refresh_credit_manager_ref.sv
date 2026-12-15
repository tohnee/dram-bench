module refresh_credit_manager #(
  parameter int MAX_DEBT = 4,
  parameter int URGENT_THRESHOLD = 3,
  parameter int WIDTH = $clog2(MAX_DEBT + 1)
) (
  input  logic             clk,
  input  logic             rst,
  input  logic             interval_tick,
  input  logic             refresh_accept,
  output logic [WIDTH-1:0] debt,
  output logic             refresh_request,
  output logic             urgent
);
  logic retire_existing;
  logic [WIDTH:0] created_and_retained;

  always_comb begin
    retire_existing = refresh_accept && (debt != 0);
    created_and_retained = debt + (interval_tick ? 1 : 0)
                                - (retire_existing ? 1 : 0);
  end

  always_ff @(posedge clk) begin
    if (rst) begin
      debt <= '0;
    end else if (created_and_retained >= MAX_DEBT) begin
      debt <= MAX_DEBT[WIDTH-1:0];
    end else begin
      debt <= created_and_retained[WIDTH-1:0];
    end
  end

  assign refresh_request = (debt != 0);
  assign urgent = (debt >= URGENT_THRESHOLD);
endmodule
