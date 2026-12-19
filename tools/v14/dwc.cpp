#include "Vwitness.h"
#include <cstdio>
#include <cstdint>

int main() {
    Vwitness dut;
    auto tick = [&]() { dut.clk=1; dut.eval(); dut.clk=0; dut.eval(); };
    unsigned v, upper, mask, stall;
    unsigned long long data;
    while (std::scanf("%u%u%u%u%llu",&v,&upper,&mask,&stall,&data)==5) {
        dut.rst_n=0; dut.start=0; dut.send=0; dut.respond=0;
        dut.accept=0; dut.variant=v; dut.mask=mask; dut.upper=upper; dut.word=data;
        tick(); tick();
        dut.rst_n=1; dut.start=1; dut.send=1;
        unsigned aw=0, w=0, wait=0, resp=0;
        for (unsigned i=0;i<40;i++) {
            dut.accept=(wait>=stall);
            dut.respond=(aw==1 && w==1);
            dut.eval();
            bool a=dut.took_aw, d=dut.took_w, b=dut.done;
            if (dut.aw) aw++;
            if (dut.valid) {
                std::printf("W %u %u %llu %llu\n",unsigned(dut.strobes),unsigned(dut.last),
                    (unsigned long long)dut.low,(unsigned long long)dut.high);
                if (dut.accept) w++;
                else wait++;
            } else if (wait>0 && !w) return 2;
            tick();
            if (a) dut.start=0;
            if (d) dut.send=0;
            if (b) { resp++;break; }
        }
        if (aw!=1 || w!=1 || resp!=1 || wait!=stall || dut.start || dut.send) return 3;
        std::puts("END");
    }
    dut.final();
    return 0;
}
