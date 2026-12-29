/* Optional Dual32 diagnostics. Read only aggregate counters for the two
 * migration services and the status fields of one migration preference.
 * An unavailable counter or preference is never evidence of inactivity. */
#include <sys/resource.h>
#include <sys/stat.h>
#ifdef DADA_INSTALL_REPAIR
#include "install_activity.h"
#endif

extern int proc_pid_rusage(int, int, rusage_info_t *);

static int
rw_build_match(CFDictionaryRef dict, CFStringRef key)
{
	CFTypeRef value = CFDictionaryGetValue(dict, key);
	if (!value || CFGetTypeID(value) != CFStringGetTypeID())
		return -1;
	return CFEqual(value, CFSTR("23G90")) ? 1 : 0;
}

static void
rw_migration_status(int sec)
{
	const char *path = "/private/var/mobile/Library/Preferences/com.apple.migration.plist";
	struct stat st;
	UInt8 bytes[8192];
	int fd = open(path, O_RDONLY | O_NOFOLLOW | O_NONBLOCK | O_CLOEXEC);
	if (fd < 0) {
		say("redwood: migration t=%d pref=unavailable errno=%d\n", sec, errno);
		return;
	}
	ssize_t n = -1;
	if (fstat(fd, &st) == 0 && S_ISREG(st.st_mode) && st.st_size > 0 && st.st_size <= sizeof(bytes))
		n = read(fd, bytes, (size_t)st.st_size);
	close(fd);
	if (n <= 0 || n != st.st_size) {
		say("redwood: migration t=%d pref=unreadable\n", sec);
		return;
	}
	CFDataRef data = CFDataCreate(NULL, bytes, n);
	CFPropertyListRef pref = data ? CFPropertyListCreateWithData(NULL, data, kCFPropertyListImmutable, NULL, NULL) : NULL;
	if (data)
		CFRelease(data);
	if (pref && CFGetTypeID(pref) == CFDictionaryGetTypeID()) {
		CFDictionaryRef result = CFDictionaryGetValue(pref, CFSTR("DMLastMigrationResults"));
		int success = -1, build = -1;
		if (result && CFGetTypeID(result) == CFDictionaryGetTypeID()) {
			CFBooleanRef v = CFDictionaryGetValue(result, CFSTR("success"));
			if (v && CFGetTypeID(v) == CFBooleanGetTypeID())
				success = CFBooleanGetValue(v) ? 1 : 0;
			build = rw_build_match(result, CFSTR("buildVersion"));
		}
		say("redwood: migration t=%d pref=parsed last=%d success=%d build=%d mtime=%lld.%09ld\n",
		    sec, rw_build_match(pref, CFSTR("LastSystemVersion")), success, build,
		    (long long)st.st_mtimespec.tv_sec, st.st_mtimespec.tv_nsec);
	} else {
		say("redwood: migration t=%d pref=unrecognized\n", sec);
	}
	if (pref)
		CFRelease(pref);
}

static void
rw_migration_activity(void *context)
{
	const char *tag = context;
	struct rusage_info_v2 ru = { 0 };
	if (!strcmp(tag, "backboardd")) {
		mach_timebase_info_data_t tb;
		int sec = -1;
		if (mach_timebase_info(&tb) == KERN_SUCCESS && tb.denom)
			sec = (int)((double)mach_absolute_time() * tb.numer / tb.denom / NSEC_PER_SEC);
		rw_migration_status(sec);
		return;
	}
#ifdef DADA_INSTALL_REPAIR
	if (!strcmp(tag, "migrationpluginwrapper"))
		ix_observe();
#endif
	if (proc_pid_rusage(getpid(), RUSAGE_INFO_V2, (rusage_info_t *)&ru) != 0) {
		say("redwood: migration service=%s pid=%d counters=unavailable errno=%d\n",
		    tag, getpid(), errno);
		return;
	}
	say("redwood: migration service=%s pid=%d start=%llu at=%llu cpu_ticks=%llu read=%llu write=%llu\n",
	    tag, getpid(), (unsigned long long)ru.ri_proc_start_abstime, (unsigned long long)mach_absolute_time(),
	    (unsigned long long)(ru.ri_user_time + ru.ri_system_time),
	    (unsigned long long)ru.ri_diskio_bytesread, (unsigned long long)ru.ri_diskio_byteswritten);
}
