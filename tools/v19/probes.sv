// Distinct queue implementations. Driver samples grant on the accepting edge.
module fifo(input clk, reset, stall, input [3:0] ready, output integer grant);
  integer head;
  always @(posedge clk) begin
    grant <= -1;
    if (reset) head <= 0;
    else if (!stall && head < 4 && ready[head]) begin
      grant <= head;
      head <= head+1;
    end
  end
endmodule

module issue(input clk, reset, stall, input [3:0] ready, output integer grant);
  reg [3:0] pending;
  wire [3:0] valid = pending & ready;
  wire [3:0] one = valid & (~valid + 4'd1);
  always @(posedge clk) begin
    grant <= -1;
    if (reset) pending <= 4'b1111;
    else if (!stall) begin
      pending <= pending & ~one;
      case(one)
        1: grant <= 0;
        2: grant <= 1;
        4: grant <= 2;
        8: grant <= 3;
      endcase
    end
  end
endmodule

module entry(input clk, reset, offer, accept, input integer mode, tag, output integer delivered);
  integer slot;
  always @(posedge clk) begin
    delivered <= -1;
    if (reset) slot <= -1;
    else if (slot == -1) begin
      if (offer && accept && mode==3) delivered <= tag;
      else if (offer) slot <= tag;
    end else if (!accept) begin
      case(mode)
        1: if (offer) slot <= tag;
        5: slot <= -1;
      endcase
    end else begin
      delivered <= slot;
      if (offer && mode!=2) slot <= tag;
      else if (offer || mode!=4) slot <= -1;
    end
  end
endmodule

module tb;
  reg clk=0,reset=0,stall=0,offer=0,accept=0;
  reg [3:0] ready;
  integer mode,tag,fh,n,what;
  wire signed [31:0] a,b,z;
  fifo ordered(clk,reset,stall,ready,a);
  issue unordered(clk,reset,stall,ready,b);
  entry buffer(clk,reset,offer,accept,mode,tag,z);
  initial begin
    fh=$fopen("vectors","r");
    while (!$feof(fh)) begin
      n=$fscanf(fh,"%d %d %d %d %d %d %d %d\n",what,reset,stall,ready,offer,accept,mode,tag);
      if(n==8) begin
        #1 clk=1; #1 clk=0;
        if (!reset) case(what)
          0: $display("%0d",a);
          1: $display("%0d",b);
          2: $display("%0d",z);
        endcase
      end
    end
    $finish;
  end
endmodule
