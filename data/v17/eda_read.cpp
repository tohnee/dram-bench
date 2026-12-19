#include "Vwitness.h"
#include <cstdio>
#include <cstdint>

int main() {
    Vwitness d;
    auto tick=[&](){ d.clk=1; d.eval(); d.clk=0; d.eval(); };
    unsigned v,u,n,stall,mode,err;
    while(std::scanf("%u%u%u%u%u%u",&v,&u,&n,&stall,&mode,&err)==6) {
        d.rst_n=0; d.issue=d.respond=d.ready=0; d.variant=v;
        tick(); tick(); d.rst_n=1;
        unsigned count=mode ? 2 : 1, sent=0, requests=0, retired=0, beats[2]={}, wait=0;
        unsigned curr=(mode==2), drained=0;
        for(unsigned t=0;t<256;t++) {
            d.issue=sent<count; d.sid=sent ? 3 : 1;
            d.upper=u^(sent==1); d.len=n-1;
            d.respond=(requests==count && retired<count);
            d.mid=curr ? 3 : 1;
            unsigned b=beats[curr], total=((u^curr)+n+1)/2;
            d.last=(b+1==total); d.error=(err && d.last) ? 2 : 0;
            d.tag=(b+curr)&1;
            d.low=0x1223445566778899ULL+curr*0x1000000000000000ULL+2*b;
            d.high=d.low+1;
            d.ready=wait==stall;
            d.eval();
            bool a=d.issue && d.accepted, r=d.respond && d.consumed;
            if(d.req){
                std::printf("A %u %u %u %u\n",unsigned(d.requested),unsigned(d.address),unsigned(d.size),unsigned(d.length));
                requests++;
            }
            if(d.valid){
                std::printf("R %u %u %u %u %u %llu\n",unsigned(d.ready),unsigned(d.returned),
                    unsigned(d.finish),unsigned(d.status),unsigned(d.user_bit),(unsigned long long)d.data);
                if(d.ready)wait=0;else wait++;
            } else if(wait)std::puts("DROP");
            tick();
            if(a)sent++;
            if(r){
                if(++beats[curr]==total){ retired++; curr^=1; }
                else if(mode==3 && retired==0)curr^=1;
            }
            if(retired==count && ++drained==5)break;
        }
        std::printf("Z %u %u %u\nEND\n",sent,requests,retired);
    }
    d.final();
}
