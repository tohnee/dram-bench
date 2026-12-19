// Measurement inputs use ordinary request pins. No state forcing or corruptions.
module tb;
  import hbm4_ctrl_pkg::*;
  logic clk=0,rst=0;
  logic req,we,ready,cv,take,refreq,rack;
  cmd_e cmd;
  logic ce,ue,pop,lv,active,throttle;
  logic [15:0] ca,ua,addr,head;
  ras_err_type_e tag;
  hbm4_ctrl_bank_fsm b(.clk_i(clk),.rst_ni(rst),.req_valid_i(req),.req_row_i(15'd7),
    .req_col_i(6'd2),.req_we_i(we),.req_ready_o(ready),.cmd_valid_o(cv),.cmd_o(cmd),
    .cmd_accepted_i(take),.refresh_req_i(refreq),.refresh_ack_o(rack));
  hbm4_ctrl_ras #(.INJECT_EN(0)) e(.clk_i(clk),.rst_ni(rst),.ce_i(ce),.ue_i(ue),
    .err_bank_i(4'd1),.err_addr_i(addr),.inject_ce_i(1'b0),.inject_ue_i(1'b0),
    .ce_clr_i(1'b0),.ue_clr_i(1'b0),.ce_count_o(ca),.ue_count_o(ua),.log_valid_o(lv),
    .log_addr_o(head),.log_type_o(tag),.log_pop_i(pop));
  hbm4_ctrl_pmu p(.clk_i(clk),.rst_ni(rst),.cmd_valid_i(active),.throttle_o(throttle));
  task step;
    #1 clk=1; #1 clk=0; #1;
  endtask
  integer m,a,c,d,f,g,j,t,k,n,cas,act,refn,ack,accepted;
  initial begin
    while($fscanf(32'h80000000,"%d %d %d %d %d %d",m,a,c,d,f,g)==6) begin
      rst=0; req=0; we=0; take=0; refreq=0; ce=0; ue=0; pop=0; addr=0; active=0;
      step();rst=1;cas=0;act=0;refn=0;ack=0;accepted=0;
      if(m==0) begin
        for(t=0;t<128;t=t+1) begin
          req=(t==0);we=g;refreq=(t==d);
          #1;
          take=cv && ((cmd==ACT)? t>=a : (cmd==RD||cmd==WR)? t>=c : (cmd==PRE)? t>=f:1);
          #1;
          if(req && ready) accepted=accepted+1;
          if(cv && take) begin
            if (cmd==ACT) act=act+1;
            if (cmd==REF) refn=refn+1;
            if (cmd==(we?WR:RD)) cas=cas+1;
            if (cmd==(we?RD:WR)) $fatal;
          end
          step();
          if(rack) ack=ack+1;
        end
        $display("B %0d %0d %0d %0d %0d",accepted,act,cas,refn,ack);
      end else if (m==1) begin
        n=0;
        for(t=0;t<32;t=t+1) begin
          ce=(t<20)&&((a>>t)&1); ue=(t<20)&&((c>>t)&1); addr=t;
          pop=t>=20 || ((d>>t)&1);
          #1;
          if(lv && pop) begin
            if(head>=20 || (tag!=(((c>>head)&1)?ERR_UE:ERR_CE))) $fatal;
            if((n>>head)&1) $fatal;
            n=n|(1<<head);
          end
          step();
        end
        $display("R %0d %0d %0d",ca,ua,n);
      end else begin
        for(t=0;t<1024;t=t+1) begin
          active=(t==1023)? c : (((t*f+d)%1023)<a);
          step();
        end
        $display("P %0d",throttle);
      end
    end
  end
endmodule

