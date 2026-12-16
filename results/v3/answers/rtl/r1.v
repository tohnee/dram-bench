module queue(input clk, rst, flush, push, pop, input [7:0] din, output [2:0] used, output [7:0] head);
  reg [2:0] count;
  reg [7:0] first, second, third;

  assign used = count;
  assign head = (count == 3'd0) ? 8'hff : first;

  always @(posedge clk) begin
    if (rst) begin
      count <= 3'd0;
      first <= 8'd0;
      second <= 8'd0;
      third <= 8'd0;
    end else if (flush) begin
      count <= push ? 3'd1 : 3'd0;
      if (push)
        first <= din;
    end else if (pop && count != 3'd0) begin
      if (push) begin
        case (count)
          3'd1: first <= din;
          3'd2: begin
            first <= second;
            second <= din;
          end
          3'd3: begin
            first <= second;
            second <= third;
            third <= din;
          end
        endcase
      end else begin
        count <= count - 3'd1;
        first <= second;
        second <= third;
      end
    end else if (push && count < 3'd3) begin
      case (count)
        3'd0: first <= din;
        3'd1: second <= din;
        3'd2: third <= din;
      endcase
      count <= count + 3'd1;
    end
  end
endmodule
