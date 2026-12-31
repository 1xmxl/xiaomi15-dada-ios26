void
IOMobileFramebufferUserClient::vsyncFired(thread_call_param_t self, thread_call_param_t due)
{
	((IOMobileFramebufferUserClient *) self)->vsync((uint64_t)(uintptr_t)due);
}

void
IOMobileFramebufferUserClient::vsync(uint64_t due)
{
	OSAsyncReference64 ref;
	io_user_reference_t args[6];
	mach_port_t port = MACH_PORT_NULL;
	uint64_t now;
	bool send = false;

	IOLockLock(fLock);
	if (due != fVSyncTime) {
		IOLockUnlock(fLock);
		return;
	}
	now = fVSyncTime;
	if (fClosed || fCallbacks[kFBNotifyVSync] == 0 || fPorts[kFBNotifyVSync] == NULL) {
		fVSyncRunning = false;
	} else {
		fVSyncCount++;
		fVSyncLastSent = now;
		port = ipc_port_copy_send_mqueue(fPorts[kFBNotifyVSync]);
		if (port && port != (mach_port_t)~(uintptr_t)0)
			setAsyncReference64(ref, port, fCallbacks[kFBNotifyVSync], fRefcons[kFBNotifyVSync], fTask);
		args[0] = (uint32_t) now;
		args[1] = now >> 32;
		args[2] = (uint32_t) now;
		args[3] = now >> 32;
		args[4] = (uint32_t) fVSyncCount;
		args[5] = fVSyncCount >> 32;
		send = port && port != (mach_port_t)~(uintptr_t)0;
		armVSync();
	}
	IOLockUnlock(fLock);
	if (send) {
		uint64_t fired = gVSyncTrace ? mach_absolute_time() : 0;
		IOReturn result = sendAsyncResult64WithOptions(ref, kIOReturnSuccess, args, 6, kIOUserNotifyOptionCanDrop);
		ipc_port_release_send(port);
		if (traceTouch(fired)) {
			uint64_t count = args[4] | args[5] << 32;
			redwood_tl("tl: vsync %llu scheduled %llu send %llu result %#x\n", count,
			    micros(now), micros(fired), result);
		}
	}
}

