// Bounded history monitor. CK measured at command start. Prefix is accepted.
// ACT=0 RD=1 WR=2 PREpb=3 PREab=4 REFab=5
module history(input wire [31:0] rate, width, mask, count, now_ck, op, grp, bank,
    input wire [31:0] t[0:3], cmd[0:3], g[0:3], b[0:3],
    output reg ready);
integer j, dt, samebank, fast, acts, first_act;
function automatic integer lim(input integer idx, normal);
    lim = normal - ((mask >> idx) & 1) + ((mask >> (13+idx)) & 1);
endfunction
always @* begin
    ready = 1;
    fast = rate == 5600;
    acts = 0;
    first_act = 0;
    for(j=0;j<count;j=j+1) begin
        samebank = g[j]==grp && b[j]==bank;
        dt = now_ck - t[j];
        case (cmd[j])
        0: begin
            if(acts==0) first_act = t[j];
            acts = acts + 1;
            if(samebank && op==1 && dt<lim(0,fast?45:39)) ready=0;
            if(samebank && op==2 && dt<lim(1,fast?45:39)) ready=0;
            if(samebank && op==3 && dt<lim(2,fast?91:78)) ready=0;
            if(op==4 && dt<lim(3,fast?91:78)) ready=0;
            if(op==0 && !samebank && dt<(g[j]==grp ? lim(5,fast?14:12) : lim(6,8))) ready=0;
        end
        1: begin
            if(op==1 && dt<(g[j]==grp ? lim(7,fast?14:12) : lim(8,8))) ready=0;
            if(samebank && op==3 && dt<lim(9,fast?22:19)) ready=0;
        end
        3: if(samebank && op==0 && dt<lim(4,fast?44:38)) ready=0;
        5: begin
            if(op==0 && dt<lim(11,fast?823:707)) ready=0;
            if(op==5 && dt<lim(12,fast?824:708)) ready=0;
        end
        endcase
    end
    if(op==0 && acts==4 && now_ck-first_act<lim(10,width==8?32:40)) ready=0;
end
endmodule
