// Independent scoreboard for the public single-beat Wishbone bridge.
module test;
  reg wb=0, mem=0, reset=1, cyc=0, stb=0, we=0;
  always #5 wb=~wb;
  always #7 mem=~mem;
  reg [25:0] addr;
  reg [31:0] din;
  reg [3:0] sel;
  wire [31:0] dout,wdata;
  wire [3:0] mask;
  wire [25:0] req_addr;
  wire [8:0] len;
  wire ack, req, rd;
  reg return_valid=0, take=0;
  reg [31:0] response;
  wb2sdrc dut(reset,wb,stb,ack,addr,we,din,sel,dout,cyc,3'd0,
              mem,!reset,req,req_addr,len,rd,take,1'b1,mask,take&&!rd,
              return_valid,return_valid,wdata,response);
  integer i, issued=0, seen=0, done=0;
  task fail(input integer code);
    begin $display("REJECT %0d %0d", code,i); $finish; end
  endtask
  initial begin #90000;fail(9);end
  always @(posedge wb) begin
    if(!reset && (!cyc || !stb) && ack !== 0) fail(1);
    if(!reset && cyc && stb && ack) begin
      if(!we && dout !== response) fail(2);
      done=done+1;
    end
  end
  always @(negedge mem) begin
    take=0;
    return_valid=0;
    if(!reset && req) begin
      if(seen>=issued || req_addr!==addr || rd!==!we || len!==1) fail(3);
      if(we && (wdata!==din || mask!==~sel)) fail(4);
      seen=seen+1;
      take=1;
      if(rd) begin
        response=32'hbed123ac ^ req_addr;
        return_valid=1;
      end
    end
  end
  initial begin
    i=0;addr=0;din=0;sel=0;
    repeat(5) @(negedge wb);
    reset=0;
    repeat(6) @(negedge wb);
    for(i=0;i<64;i=i+1) begin
      addr=26'h24b43 ^ (i*93);
      din=32'ha03f41dc ^ (i*1234567);
      sel=1+((i>>1)%15);
      we=(i%2==0);
      cyc=1;stb=1;issued=issued+1;
      @(negedge wb);
      while(done<issued) @(negedge wb);
      cyc=0;stb=0;
      while(seen<issued) @(negedge wb);
      repeat(10) @(negedge wb);
    end
    $display("ACCEPT %0d",done);
    $finish;
  end
endmodule
