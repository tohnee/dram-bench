#include "Vwitness.h"
#include <cstdio>
#include <cstdint>
int main() {
    Vwitness d;
    auto tick=[&](){ d.clk=1; d.eval(); d.clk=0; d.eval(); };
    unsigned v,upper,n,mask,stall;
    while(std::scanf("%u%u%u%u%u",&v,&upper,&n,&mask,&stall)==5) {
        d.rst_n=0; d.start=d.send=d.respond=d.accept=0;
        d.variant=v; d.upper=upper; d.len=n-1;
        tick(); tick();
        d.rst_n=1; d.start=1;
        unsigned aw=0,in=0,out=0,wait=0,b=0;
        unsigned beats=(upper+n+1)/2;
        for(unsigned t=0;t<220;t++) {
            d.send=in<n; d.final_in=in+1==n;
            d.mask=((mask<<(in%8))|(mask>>(8-in%8)))&255;
            d.word=0x13579BDACE02468FULL+0x0808080808080808ULL*in;
            d.accept=wait==stall;
            d.respond=aw==1 && out==beats;
            d.eval();
            bool a=d.start && d.took_aw, w=d.send && d.took_w, resp=d.done;
            if(d.aw) {
                aw++;
                if(unsigned(d.length)+1!=beats || d.size!=4) return 2;
            }
            if(d.valid) {
                std::printf("%u %u %llu %llu\n",unsigned(d.strobes),unsigned(d.last),
                    (unsigned long long)d.low,(unsigned long long)d.high);
                if(d.accept){out++; wait=0;}else wait++;
            } else if(wait) return 4;
            tick();
            if(a) d.start=0;
            if(w) in++;
            if(resp) { b++; break; }
        }
        if(d.start || aw!=1 || in!=n || out!=beats || b!=1 || wait) return 3;
        std::puts("END");
    }
    d.final();
}

