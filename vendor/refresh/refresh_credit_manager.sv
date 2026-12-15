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
  // Publicly injected defect: the if/else ordering mishandles simultaneous
  // tick and accept. The candidate must implement the README mini-spec.
  always_ff @(posedge clk) begin
    if (rst) begin
      debt <= '0;
    end else if (interval_tick && debt < MAX_DEBT) begin
      debt <= debt + 1'b1;
    end else if (refresh_accept && debt > 0) begin
      debt <= debt - 1'b1;
    end
  end

  assign refresh_request = (debt != 0);
  assign urgent = (debt >= URGENT_THRESHOLD);
endmodule
