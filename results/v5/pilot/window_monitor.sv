module window_monitor #(
    parameter integer CK_PS = 750
)(
    input wire clk, input wire rst,
    input wire [2:0] cmd, input wire [1:0] bank,
    output reg [8:0] faults
);
    localparam [2:0] NOP = 3'd0, ACT = 3'd1, RD = 3'd2,
                     PRE = 3'd3, REF = 3'd4;

    localparam integer PRE_CK = (3100 + CK_PS - 1) / CK_PS;
    localparam integer RD_CK  = (2300 + CK_PS - 1) / CK_PS;
    localparam integer AP_CK  = (5300 + CK_PS - 1) / CK_PS;
    localparam integer AA_CK  = (1800 + CK_PS - 1) / CK_PS;
    localparam integer WIN_CK = (7300 + CK_PS - 1) / CK_PS;
    localparam integer REF_CK = (4200 + CK_PS - 1) / CK_PS;

    localparam integer PRE_GAP = (PRE_CK > 3) ? PRE_CK : 3;
    localparam integer RD_GAP  = (RD_CK  > 2) ? RD_CK  : 2;
    localparam integer AP_GAP  = (AP_CK  > 4) ? AP_CK  : 4;
    localparam integer AA_GAP  = (AA_CK  > 2) ? AA_CK  : 2;
    localparam integer W       = (WIN_CK > 7) ? WIN_CK : 7;
    localparam integer REF_GAP = (REF_CK > 3) ? REF_CK : 3;
    localparam integer G = 24500 / CK_PS;

    // tick is the issue time of the next sample. Zero denotes absent history.
    integer tick, debt;
    reg [3:0] bank_open;
    integer last_pre [0:3];
    integer last_act [0:3];
    integer newest_act, second_act, last_ref;

    integer b;
    integer next_debt;
    reg [8:0] mask;

    always @(posedge clk) begin
        if (rst) begin
            tick <= 1;
            debt <= 0;
            faults <= 9'd0;
            bank_open <= 4'd0;
            newest_act <= 0;
            second_act <= 0;
            last_ref <= 0;
            for (b = 0; b < 4; b = b + 1) begin
                last_pre[b] <= 0;
                last_act[b] <= 0;
            end
        end else begin
            tick <= tick + 1;
            next_debt = debt;
            if ((tick % G) == 0)
                next_debt = debt + 1;

            mask = 9'd0;
            mask[6] = (cmd != NOP) && (last_ref != 0) &&
                      (tick - last_ref < REF_GAP);
            case (cmd)
                ACT: begin
                    mask[0] = bank_open[bank];
                    mask[1] = (last_pre[bank] != 0) &&
                              (tick - last_pre[bank] < PRE_GAP);
                    for (b = 0; b < 4; b = b + 1) begin
                        if ((b != bank) && (last_act[b] != 0) &&
                            (tick - last_act[b] < AA_GAP))
                            mask[4] = 1'b1;
                    end
                    // Two earlier ACTs are in the window iff the older
                    // of the two most recent ACTs is still in it.
                    mask[5] = (second_act != 0) && (tick - second_act < W);
                end
                RD: begin
                    mask[0] = !bank_open[bank];
                    mask[2] = bank_open[bank] && (tick - last_act[bank] < RD_GAP);
                end
                PRE: begin
                    mask[0] = !bank_open[bank];
                    mask[3] = bank_open[bank] && (tick - last_act[bank] < AP_GAP);
                end
                REF: begin
                    mask[0] = |bank_open;
                    for (b = 0; b < 4; b = b + 1) begin
                        if ((last_pre[b] != 0) && (tick - last_pre[b] < PRE_GAP))
                            mask[1] = 1'b1;
                    end
                    mask[7] = (next_debt == 0);
                end
                default: begin end
            endcase

            if (mask[7:0] == 8'd0) begin
                case (cmd)
                    ACT: begin
                        bank_open[bank] <= 1'b1;
                        last_act[bank] <= tick;
                        second_act <= newest_act;
                        newest_act <= tick;
                    end
                    PRE: begin
                        bank_open[bank] <= 1'b0;
                        last_pre[bank] <= tick;
                    end
                    REF: begin
                        last_ref <= tick;
                        next_debt = next_debt - 1;
                    end
                    default: begin end
                endcase
            end

            mask[8] = (next_debt >= 2);
            debt <= next_debt;
            faults <= mask;
        end
    end
endmodule
