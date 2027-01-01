#include <kern/task.h>
#include "top111.h"
/* A single cputop thread owns both tables. XNU's thread_id is system-wide. */
static struct t111 top111[2][T111_MAX];
static unsigned bank111;
static struct top115_counts skipped111;
static void top111_task(task_t task,int pid,const char *name,uint64_t elapsed,bool known)
{
    uint64_t ns;
    absolutetime_to_nanoseconds(elapsed,&ns);
    bool show=known && (ns >= (uint64_t)cputop_seconds*300000000ull ||
        !strcmp(name,"SpringBoard") || !strncmp(name,"EmojiPoster",11));
    struct t111 best[3]={{0}};
    extern void dada_task111(task_t,struct t111 *,struct t111 *,struct t111 *,struct top115_counts *);
    dada_task111(task,top111[bank111],top111[1-bank111],show?best:NULL,&skipped111);
    if(show) for(unsigned j=0;j<3 && best[j].tid;j++){
        uint64_t u,k;
        absolutetime_to_nanoseconds(best[j].usr,&u); absolutetime_to_nanoseconds(best[j].sys,&k);
        redwood_tl("D111 thread %s pid=%d rank=%u tid=%llu user_ms=%llu sys_ms=%llu\n",
            name,pid,j+1,best[j].tid,u/1000000ull,k/1000000ull);
    }
}
static void top111_rotate(void)
{
    unsigned n=skipped111.invalid+skipped111.probe+skipped111.full;
    if(n) redwood_tl("D111 thread overflow=%u invalid=%u probe=%u full=%u used=%u\n",
        n,skipped111.invalid,skipped111.probe,skipped111.full,skipped111.used);
    skipped111=(struct top115_counts){0}; bank111^=1;
    bzero(top111[bank111],sizeof(top111[bank111]));
}
