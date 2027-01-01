/* No Objective-C, logging, allocation or dladdr between suspend and resume.
 * Read only our task's frame chain. A failed VM read shortens the sample. */
static bool readframes112(thread_t th,uintptr_t lo,uintptr_t hi,uintptr_t *pc,unsigned *n) {
    arm_thread_state64_t state;
    mach_msg_type_number_t count=ARM_THREAD_STATE64_COUNT;
    *n=0;
    if(thread_suspend(th)!=KERN_SUCCESS)return false;
    if(thread_get_state(th,ARM_THREAD_STATE64,(thread_state_t)&state,&count)==KERN_SUCCESS &&
        count==ARM_THREAD_STATE64_COUNT){
        uintptr_t fp=(uintptr_t)__darwin_arm_thread_state64_get_fp(state);
        pc[(*n)++]=(uintptr_t)__darwin_arm_thread_state64_get_pc(state);
        pc[(*n)++]=(uintptr_t)__darwin_arm_thread_state64_get_lr(state);
        while(*n<FR112 && frame112(fp,lo,hi)){
            uintptr_t pair[2];vm_size_t copied=0;
            if(vm_read_overwrite(mach_task_self(),fp,sizeof(pair),(vm_address_t)pair,&copied)!=KERN_SUCCESS ||
                copied!=sizeof(pair))break;
            if(pair[1])pc[(*n)++]=pair[1];
            if(pair[0]<=fp)break;
            fp=pair[0];
        }
    }
    kern_return_t res=thread_resume(th);
    if(res!=KERN_SUCCESS && res!=KERN_INVALID_ARGUMENT)res=thread_resume(th);
    return res==KERN_SUCCESS && *n;
}
