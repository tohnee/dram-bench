module public_tb;
  localparam int MAX_DEBT = 4;
  localparam int URGENT_THRESHOLD = 3;
  localparam int WIDTH = $clog2(MAX_DEBT + 1);

  logic clk = 0;
  logic rst = 1;
  logic interval_tick = 0;
  logic refresh_accept = 0;
  logic [WIDTH-1:0] debt;
  logic refresh_request;
  logic urgent;

  refresh_credit_manager #(
    .MAX_DEBT(MAX_DEBT),
    .URGENT_THRESHOLD(URGENT_THRESHOLD)
  ) dut (.*);
  always #5 clk = ~clk;

  task automatic drive(input logic tick, input logic accept, input int expected);
    interval_tick = tick;
    refresh_accept = accept;
    @(posedge clk);
    #1;
    if (debt !== expected[WIDTH-1:0]) begin
      $fatal(1, "debt=%0d expected=%0d tick=%0b accept=%0b", debt, expected, tick, accept);
    end
    if (refresh_request !== (expected > 0)) $fatal(1, "request mismatch");
    if (urgent !== (expected >= URGENT_THRESHOLD)) $fatal(1, "urgent mismatch");
  endtask

  initial begin
    repeat (2) @(posedge clk);
    #1 rst = 0;
    drive(0, 1, 0); // empty acceptance cannot retire a future credit
    drive(1, 0, 1);
    drive(1, 1, 1); // simultaneous creation and retirement
    drive(1, 0, 2);
    drive(1, 0, 3); // urgent boundary
    drive(1, 0, 4);
    drive(1, 0, 4); // saturation
    drive(0, 1, 3);
    $display("PASS");
    $finish;
  end
endmodule
