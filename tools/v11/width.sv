module test;
 parameter MODE=0;
 localparam W=32>>MODE;
 localparam B=W/8;
 reg clk=0,reset_n=0,go=0,last=0;
 reg [W-1:0] slice;
 wire [W-1:0] w;
 wire [B-1:0] en;
 reg [31:0] word_in,word_out;
 reg [3:0] mask;
 wire wr_next,rd_valid,wr_last,rd_last;
 wire [31:0] r;
 sdrc_bs_convert #(.SDR_DW(W),.SDR_BW(B)) dut(
   clk,reset_n,MODE[1:0],1'b0,1'b0,last,last,slice,go,w,en,go,
   word_in,mask,wr_next,wr_last,r,rd_valid,rd_last);
 integer i,j;
 task tick;begin #2;clk=1;#2;clk=0; end endtask
 initial begin
   tick();tick();reset_n=1;
   for(i=0;i<128;i=i+1) begin
     word_in=32'hDEAD7801^(i*234567);
     word_out=32'h91FC4378^(i*1234567);
     mask=i%16;
     for(j=0;j<(1<<MODE);j=j+1) begin
       if((i+j)%3==1) begin
         go=0;last=0;#1;
         if(wr_next!==0 || rd_valid!==0) $fatal;
         tick();
       end
       go=1;last=(j+1==(1<<MODE));
       slice=word_out>>(j*W);
       #1;
       if({wr_next,rd_valid,wr_last,rd_last}!=={4{last}} ||
          w!==word_in[j*W+:W] || en!==mask[j*B+:B] ||
          (last && r!==word_out)) $fatal;
       tick();
     end
   end
   $display("ACCEPT 128"); $finish;
 end
endmodule
