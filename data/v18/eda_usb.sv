// Directed observation independent of the supplied random stimulus.
`timescale 1ns/1ps
module observe;
  reg clk=0, rst=0;
  usb_phy dut(.clk(clk), .rst(rst), .phy_tx_mode(1'b0),
              .rxd(1'b1), .rxdp(1'b1), .rxdn(1'b0),
              .DataOut_i(8'h00), .TxValid_i(1'b0));
  integer i;
  initial begin
    for (i=0; i<112; i=i+1) begin
      // Hold reset over two nonadjacent windows.
      rst = (i >= 4 && (i < 56 || i >= 60));
      #5 clk=1;
      #1 $display("OBS %d %b%b%b%b%b%b%b", i, rst, dut.sys_clk, dut.i_usb_crg.clk_o, dut.sys_rst_n, dut.i_usb_crg.fs_ce_o, dut.i_rx_phy.fs_ce, dut.fs_ce);
      #4 clk=0;
      #1 $display("OBS %d %b%b%b%b%b%b%b", i, rst, dut.sys_clk, dut.i_usb_crg.clk_o, dut.sys_rst_n, dut.i_usb_crg.fs_ce_o, dut.i_rx_phy.fs_ce, dut.fs_ce);
    end
    $finish;
  end
endmodule
