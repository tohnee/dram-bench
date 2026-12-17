// Public solution for the synthetic monitor. Clock counts advance at posedge.
module window_monitor #(parameter integer CK_PS = 750)(
    input wire clk, input wire rst, input wire [2:0] cmd, input wire [1:0] bank,
    output reg [8:0] faults
);
    function automatic integer gap(input integer ticks, input integer ps);
        integer q;
        begin
            q = (ps + CK_PS - 1) / CK_PS;
            gap = q < ticks ? ticks : q;
        end
    endfunction
    localparam integer RP = gap(3,3100), RCD = gap(2,2300), RAS = gap(4,5300);
    localparam integer RRD = gap(2,1800), W = gap(7,7300), RFC = gap(3,4200);
    localparam integer G = 24500 / CK_PS;
    reg [3:0] opened;
    integer act_time [0:3];
    integer pre_time [0:3];
    integer now, recent, previous, last_refresh, countdown, debt;
    integer i, due;
    reg [8:0] m;
    always @(posedge clk) begin
        if (rst) begin
            opened <= 0;
            faults <= 0;
            now <= 1;
            debt <= 0;
            countdown <= G;
            recent <= -100;
            previous <= -100;
            last_refresh <= -100;
            for (i=0; i<4; i=i+1) begin
                act_time[i] <= -100;
                pre_time[i] <= -100;
            end
        end else begin
            now <= now + 1;
            countdown <= (countdown == 1) ? G : (countdown - 1);
            due = debt;
            if (countdown == 1) due = due + 1;
            m = 0;
            if (cmd == 1) begin
                m[0] = opened[bank];
                m[1] = now - pre_time[bank] < RP;
                for (i=0; i<4; i=i+1)
                    if (i != bank && now - act_time[i] < RRD) m[4] = 1;
                m[5] = now - previous < W;
            end
            if (cmd == 2 || cmd == 3) begin
                m[0] = !opened[bank];
                m[2] = cmd == 2 && opened[bank] && now - act_time[bank] < RCD;
                m[3] = cmd == 3 && opened[bank] && now - act_time[bank] < RAS;
            end
            if (cmd == 4) begin
                m[0] = |opened;
                for (i=0; i<4; i=i+1)
                    if (now - pre_time[i] < RP) m[1] = 1;
                m[7] = due == 0;
            end
            m[6] = cmd != 0 && now - last_refresh < RFC;
            if (m[7:0] == 0) begin
                if (cmd == 1) begin
                    opened[bank] <= 1;
                    act_time[bank] <= now;
                    recent <= now;
                    previous <= recent;
                end
                if (cmd == 3) begin
                    opened[bank] <= 0;
                    pre_time[bank] <= now;
                end
                if (cmd == 4) begin
                    last_refresh <= now;
                    due = due - 1;
                end
            end
            debt <= due;
            m[8] = due >= 2;
            faults <= m;
        end
    end
endmodule
