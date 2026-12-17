// The checker gets only stimulus. No expected values are mounted.
module stimulus_driver;
    reg clk;
    reg [5:0] pins;
    wire [8:0] fast, slow;
    reg [17:0] sampled;
    integer handle, index, value, ok;
    window_monitor #(.CK_PS(750)) f(.clk(clk),.rst(pins[5]),.cmd(pins[4:2]),.bank(pins[1:0]),.faults(fast));
    window_monitor #(.CK_PS(1250)) s(.clk(clk),.rst(pins[5]),.cmd(pins[4:2]),.bank(pins[1:0]),.faults(slow));
    initial begin
        clk=0;
        handle=$fopen("/work/stim","r");
        index=0;
        ok=$fscanf(handle,"%d",value);
        while (ok == 1) begin
            pins=value[5:0];
            #3;
            if(index>0 && sampled !== {fast,slow}) $fatal(1,"unstable on input");
            clk=1;
            #2;
            sampled={fast,slow};
            $display("E %0d %09b %09b",index,fast,slow);
            #1;
            clk=0;
            #2;
            if(sampled !== {fast,slow}) $fatal(1,"unstable on falling edge");
            index=index+1;
            ok=$fscanf(handle,"%d",value);
        end
        $display("END %0d",index);
    end
endmodule
