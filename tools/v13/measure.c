// Original, bounded, user-space random-read trial. No privileged memory or device controls.
#define _POSIX_C_SOURCE 200809L
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <time.h>

static uint32_t state;
static uint32_t next_rand(void) {
    state ^= state << 13;
    state ^= state >> 17;
    state ^= state << 5;
    return state;
}
static uint64_t now(void) {
    struct timespec ts;
    if (clock_gettime(CLOCK_MONOTONIC, &ts)) exit(3);
    return (uint64_t)ts.tv_sec * 1000000000 + ts.tv_nsec;
}
int main(void) {
    unsigned size, lanes, seed;
    while (scanf("%u %u %u", &size, &lanes, &seed)==3) {
        if (!size || size>64 || !lanes || lanes>16 || (lanes & (lanes-1)) || !seed) return 2;
        state=seed;
        const uint32_t n=size*8192; // one node per 128-byte block
        uint32_t *mem=calloc(n*32,sizeof(*mem)), *order=malloc(n*sizeof(*order));
        if (!mem || !order) return 3;
        for (uint32_t i=0; i<n; ++i) order[i]=i*32;
        for (uint32_t i=n-1; i; --i) {
            uint32_t j=next_rand()%(i+1), t=order[i];
            order[i]=order[j]; order[j]=t;
        }
        uint32_t ix[16];
        for (unsigned i=0;i<lanes;i++) ix[i]=order[i];
        for (unsigned i=0;i<n;i++) mem[order[i]]=order[(i+lanes)%n];
        // Warm one full traversal. Timed loop always executes 262144 loads.
        for (int pass=0;pass<2;pass++) {
            uint32_t count=pass ? 262144 : n;
            uint64_t t=now();
            for (unsigned k=0;k<count;k+=lanes)
                for (unsigned j=0;j<lanes;j++) ix[j]=mem[ix[j]];
            t=now()-t;
            for (unsigned j=0;j<lanes;j++) if (ix[j]!=order[count%n+j]) return 4;
            if (pass) printf("%llu\n",(unsigned long long)t);
        }
        free(mem); free(order); fflush(stdout);
    }
    return ferror(stdin) ? 5 : 0;
}
