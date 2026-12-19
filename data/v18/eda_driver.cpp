// Drive a timing-enabled, unmodified SystemVerilog testbench for bounded time.
// Error limits avoid stopping at the first assertion. Preserve every diagnostic.
#include "Vstudy.h"
#include <iostream>

int main(int argc, char **argv) {
    VerilatedContext ctx;
    ctx.commandArgs(argc, argv);
    Vstudy top{&ctx};
    int n = 0;
    for (; n < 2048 && !ctx.gotFinish(); ++n) {
        top.eval();
        if (!top.eventsPending()) break;
        ctx.time(top.nextTimeSlot());
    }
    top.final();
    std::cout << "STOP " << n << " " << ctx.time() << " "
              << ctx.gotError() << " " << ctx.gotFinish() << std::endl;
}
