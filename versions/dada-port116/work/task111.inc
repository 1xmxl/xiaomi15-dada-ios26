#include "top111.h"
void dada_task111(task_t task,struct t111 *now,struct t111 *prior,struct t111 *best,struct top115_counts *skipped);
void dada_task111(task_t task,struct t111 *now,struct t111 *prior,struct t111 *best,struct top115_counts *skipped)
{
    thread_t th;
    task_lock(task);
    queue_iterate(&task->threads,th,thread_t,task_threads) {
        uint64_t id=thread_tid(th);
        struct t111 *row=insert115(now,id,skipped);
        if(!row) continue;
        struct recount_times_mach times=recount_thread_times(th);
        *row=(struct t111){id,times.rtm_user,times.rtm_system};
        if(best) rank111(best,*row,lookup111(prior,id));
    }
    task_unlock(task);
}
