// Bounded, unprivileged foreground copy with concurrent read-modify-write traffic.
#define _POSIX_C_SOURCE 200809L
#include <pthread.h>
#include <sched.h>
#include <stdatomic.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <time.h>

static atomic_int started, stop;
struct slot { uint64_t *a, laps; size_t n; };

static void *traffic(void *arg) {
    struct slot *s = arg;
    do {
        for (size_t i = 0; i < s->n; ++i) s->a[i] += 13;
        if (++s->laps == 1) atomic_fetch_add(&started, 1);
    } while (!atomic_load(&stop));
    return NULL;
}

static uint64_t tick(void) {
    struct timespec t;
    if (clock_gettime(CLOCK_MONOTONIC, &t)) exit(3);
    return (uint64_t)t.tv_sec * 1000000000 + t.tv_nsec;
}

int main(void) {
    unsigned mib, stride, workers, seed;
    while (scanf("%u%u%u%u", &mib, &stride, &workers, &seed)==4) {
        if (mib<16 || mib>64 || !stride || stride>16 || workers>4) return 2;
        size_t n=(size_t)mib*131072;
        uint64_t *a=malloc(8*n), *b=malloc(8*n);
        if (!a || !b || n % stride) return 3;
        for (size_t i=0; i<n; ++i) {
            a[i]=(i+seed)*UINT64_C(11400714819323198485);
            b[i]=~a[i];
        }
        struct slot slots[4];
        pthread_t thread[4];
        atomic_store(&started,0);
        atomic_store(&stop,0);
        for (unsigned k=0; k<workers; ++k) {
            slots[k]=(struct slot){calloc(2097152,8),0,2097152};
            if (!slots[k].a || pthread_create(&thread[k],NULL,traffic,&slots[k])) return 4;
        }
        while ((unsigned)atomic_load(&started)<workers) sched_yield();
        uint64_t dt=tick();
        for (unsigned j=0; j<stride; ++j)
            for (size_t i=j; i<n; i+=stride) b[i]=a[i];
        dt=tick()-dt;
        atomic_store(&stop,1);
        uint64_t laps=0, faults=0;
        for (unsigned k=0; k<workers; ++k) {
            if (pthread_join(thread[k],NULL)) return 5;
            laps+=slots[k].laps;
            for (size_t i=0; i<slots[k].n; i++) faults+=(slots[k].a[i]!=slots[k].laps*13);
            free(slots[k].a);
        }
        for (size_t i=0; i<n; ++i)
            faults+=(b[i]!=(i+seed)*UINT64_C(11400714819323198485));
        free(a); free(b);
        printf("%llu %llu %llu\n",(unsigned long long)dt,(unsigned long long)faults,(unsigned long long)laps);
        fflush(stdout);
    }
    return ferror(stdin) ? 6 : 0;
}
