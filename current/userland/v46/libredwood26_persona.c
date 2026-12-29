/*
 * libredwood26_persona.c
 *
 * Standalone DYLD_INSERT_LIBRARIES helper for Xiaomi 15 (dada) iOS 26 (23G90):
 *  1. Provides a synthetic Personal Persona to UserManagement / LaunchServices /
 *     MobileContainerManager / RunningBoard when booting with rd=md0 (Restore
 *     environment skips the usermanagerd boot-task), allowing ExtensionKit
 *     extensions (WebKit WebContent/GPU/Networking, PosterBoard) to register
 *     and launch.
 *  2. Raises pthread stack size to 24 MiB and propagates caenv= boot-args for
 *     MobileSafari and com.apple.WebKit.* so Turnip/Mesa NIR compilation does
 *     not overflow the default 512 KiB iOS pthread stack.
 */

#include <CoreFoundation/CoreFoundation.h>
#include <dlfcn.h>
#include <fcntl.h>
#include <mach-o/dyld.h>
#include <objc/message.h>
#include <objc/runtime.h>
#include <pthread.h>
#include <stdarg.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/sysctl.h>
#include <unistd.h>

#define PERSONAL_PERSONA_UUID "11111111-1111-4111-8111-000000000501"
#define BIG_PTHREAD_STACK_MIN (4u * 1024u * 1024u)
#define BIG_PTHREAD_STACK_NEW (24u * 1024u * 1024u)

static void
say(const char *fmt, ...)
{
	char buf[320];
	va_list ap;
	int fd;

	va_start(ap, fmt);
	vsnprintf(buf, sizeof(buf), fmt, ap);
	va_end(ap);

	fd = open("/dev/console", O_WRONLY | O_NONBLOCK);
	if (fd >= 0) {
		(void)write(fd, buf, strlen(buf));
		close(fd);
	}
}

static bool
is_webkit_or_safari(const char *prog)
{
	if (prog == NULL) {
		return false;
	}
	return strcmp(prog, "MobileSafari") == 0 ||
	       strncmp(prog, "com.apple.WebKit.", 17) == 0;
}

/* ------------------------------------------------------------------ big pthread stack */

static int
rw_big_pthread_create(pthread_t *thread, const pthread_attr_t *attr,
    void *(*start_routine)(void *), void *arg)
{
	const char *prog = getprogname();
	size_t stack_size = 0;
	pthread_attr_t local_attr;
	int rc;

	if (!is_webkit_or_safari(prog)) {
		return pthread_create(thread, attr, start_routine, arg);
	}
	if (attr != NULL) {
		(void)pthread_attr_getstacksize(attr, &stack_size);
		if (stack_size >= BIG_PTHREAD_STACK_MIN) {
			return pthread_create(thread, attr, start_routine, arg);
		}
	}
	if (pthread_attr_init(&local_attr) != 0) {
		return pthread_create(thread, attr, start_routine, arg);
	}
	if (attr != NULL) {
		memcpy(&local_attr, attr, sizeof(local_attr));
	}
	(void)pthread_attr_setstacksize(&local_attr, BIG_PTHREAD_STACK_NEW);
	rc = pthread_create(thread, &local_attr, start_routine, arg);
	(void)pthread_attr_destroy(&local_attr);
	return rc;
}

struct rw_interpose_entry {
	const void *replacement;
	const void *replacee;
};

__attribute__((used, section("__DATA,__interpose")))
static const struct rw_interpose_entry rw_pthread_interpose = {
	.replacement = (const void *)rw_big_pthread_create,
	.replacee = (const void *)pthread_create,
};

/*
 * Elevate Metal/Turnip completion and submit worker threads to USER_INTERACTIVE QoS
 * (matches oosexgang@529d602e / UniXNU PR #84) so heavy Control Center animations never
 * starve completion handlers behind default-QoS app work.
 */
static int
rw_metal_pthread_setname_np(const char *name)
{
	int rc = pthread_setname_np(name);
	if (name != NULL &&
	    (strncmp(name, "m2v-complete", 12) == 0 ||
	     strncmp(name, "m2v-submit", 10) == 0 ||
	     strncmp(name, "m2v-blocks", 10) == 0 ||
	     strncmp(name, "native-metal-en", 15) == 0)) {
		(void)pthread_set_qos_class_self_np(QOS_CLASS_USER_INTERACTIVE, 0);
	}
	return rc;
}

__attribute__((used, section("__DATA,__interpose")))
static const struct rw_interpose_entry rw_pthread_setname_interpose = {
	.replacement = (const void *)rw_metal_pthread_setname_np,
	.replacee = (const void *)pthread_setname_np,
};

/* ------------------------------------------------------------------ caenv propagation */

static void
apply_caenv_bootargs(const char *prog)
{
	char bootargs[1024];
	size_t len = sizeof(bootargs) - 1;
	char *p;

	if (!is_webkit_or_safari(prog)) {
		return;
	}
	if (sysctlbyname("kern.bootargs", bootargs, &len, NULL, 0) != 0 || len == 0) {
		return;
	}
	bootargs[len] = '\0';
	p = bootargs;
	while (*p != '\0') {
		char *tok;
		while (*p == ' ' || *p == '\t') {
			p++;
		}
		if (*p == '\0') {
			break;
		}
		tok = p;
		while (*p != '\0' && *p != ' ' && *p != '\t') {
			p++;
		}
		if (*p != '\0') {
			*p++ = '\0';
		}
		if (strncmp(tok, "caenv=", 6) == 0) {
			char *kv = tok + 6;
			char *eq = strchr(kv, '=');
			if (eq != NULL && eq > kv) {
				*eq = '\0';
				setenv(kv, eq + 1, 1);
			}
		}
	}
}

/* ------------------------------------------------------------------ synthetic Personal Persona */

static dispatch_once_t g_personal_persona_once;
static id g_personal_persona_attrs;
static CFArrayRef g_personal_persona_arr;

static void
rw_init_personal_persona(void *ctx)
{
	(void)ctx;
	const char *prog = getprogname();
	Class cls = objc_getClass("UMUserPersonaAttributes");
	if (cls == Nil) {
		(void)dlopen("/System/Library/PrivateFrameworks/UserManagement.framework/UserManagement", RTLD_LAZY);
		cls = objc_getClass("UMUserPersonaAttributes");
	}
	if (cls == Nil) {
		say("redwood-persona: %s: UMUserPersonaAttributes missing\n", prog ? prog : "?");
		return;
	}

	int32_t persona_id = 1000;
	int32_t persona_type = 0; /* UMUserPersonaTypePersonal */
	CFNumberRef num_id = CFNumberCreate(kCFAllocatorDefault, kCFNumberSInt32Type, &persona_id);
	CFNumberRef num_type = CFNumberCreate(kCFAllocatorDefault, kCFNumberSInt32Type, &persona_type);
	CFArrayRef empty_bundles = CFArrayCreate(kCFAllocatorDefault, NULL, 0, &kCFTypeArrayCallBacks);
	CFStringRef cf_uuid = CFSTR(PERSONAL_PERSONA_UUID);
	CFStringRef cf_name = CFSTR("Personal");

	id attrs = nil;
	int used_fallback = 0;

	SEL sel_setup = sel_registerName("setUpPersonaAttributesWithDictionary:");
	if (num_id != NULL && num_type != NULL && empty_bundles != NULL &&
	    class_getClassMethod(cls, sel_setup) != NULL) {
		const void *keys[5] = {
			CFSTR("UserPersonaUniqueString"),
			CFSTR("UserPersonaID"),
			CFSTR("UserPersonaType"),
			CFSTR("UserPersonaDisplayName"),
			CFSTR("UserPersonaBundleIDS"),
		};
		const void *vals[5] = {
			cf_uuid,
			num_id,
			num_type,
			cf_name,
			empty_bundles,
		};
		CFDictionaryRef dict = CFDictionaryCreate(kCFAllocatorDefault, keys, vals, 5,
		    &kCFTypeDictionaryKeyCallBacks, &kCFTypeDictionaryValueCallBacks);
		if (dict != NULL) {
			id cand = ((id (*)(id, SEL, CFDictionaryRef))objc_msgSend)((id)cls, sel_setup, dict);
			CFRelease(dict);
			if (cand != nil) {
				BOOL is_pers = ((BOOL (*)(id, SEL))objc_msgSend)(cand, sel_registerName("isPersonalPersona"));
				id uid_obj = ((id (*)(id, SEL))objc_msgSend)(cand, sel_registerName("userPersonaUniqueString"));
				if (is_pers && uid_obj != nil) {
					CFRetain((CFTypeRef)cand);
					attrs = cand;
				}
			}
		}
	}

	if (attrs == nil) {
		used_fallback = 1;
		id obj = ((id (*)(id, SEL))objc_msgSend)((id)cls, sel_registerName("alloc"));
		obj = ((id (*)(id, SEL))objc_msgSend)(obj, sel_registerName("init"));
		if (obj != nil) {
			((void (*)(id, SEL, id))objc_msgSend)(obj, sel_registerName("setPersonaLayoutPathURL:"), nil);
			((void (*)(id, SEL, CFStringRef))objc_msgSend)(obj, sel_registerName("setUserPersonaUniqueString:"), cf_uuid);
			((void (*)(id, SEL, uint32_t))objc_msgSend)(obj, sel_registerName("setUserPersona_id:"), 1000u);
			((void (*)(id, SEL, uint64_t))objc_msgSend)(obj, sel_registerName("setUserPersonaType:"), 0ULL);
			((void (*)(id, SEL, BOOL))objc_msgSend)(obj, sel_registerName("setIsPersonalPersona:"), YES);
			((void (*)(id, SEL, CFStringRef))objc_msgSend)(obj, sel_registerName("setUserPersonaDisplayName:"), cf_name);
			if (empty_bundles != NULL) {
				((void (*)(id, SEL, CFArrayRef))objc_msgSend)(obj, sel_registerName("setUserPersonaBundleIDList:"), empty_bundles);
			}
			attrs = obj;
		}
	}

	if (num_id != NULL) CFRelease(num_id);
	if (num_type != NULL) CFRelease(num_type);
	if (empty_bundles != NULL) CFRelease(empty_bundles);

	if (attrs == nil) {
		say("redwood-persona: %s: persona init FAILED\n", prog ? prog : "?");
		return;
	}

	g_personal_persona_attrs = attrs;
	const void *arr_item = (const void *)attrs;
	g_personal_persona_arr = CFArrayCreate(kCFAllocatorDefault, &arr_item, 1, &kCFTypeArrayCallBacks);

	BOOL is_pers = ((BOOL (*)(id, SEL))objc_msgSend)(attrs, sel_registerName("isPersonalPersona"));
	id layout_obj = ((id (*)(id, SEL))objc_msgSend)(attrs, sel_registerName("personaLayoutPathURL"));
	id uid_obj = ((id (*)(id, SEL))objc_msgSend)(attrs, sel_registerName("userPersonaUniqueString"));
	char uid_buf[64] = "nil";
	if (uid_obj != nil && CFGetTypeID((CFTypeRef)uid_obj) == CFStringGetTypeID()) {
		(void)CFStringGetCString((CFStringRef)uid_obj, uid_buf, sizeof(uid_buf), kCFStringEncodingUTF8);
	}
	say("redwood-persona: %s: persona init ok fb=%d pers=%d uid=%s layout=%s\n",
	    prog ? prog : "?", used_fallback, (int)is_pers, uid_buf, layout_obj ? "non-nil" : "nil");
}

static id
get_personal_persona_attrs(void)
{
	dispatch_once_f(&g_personal_persona_once, NULL, rw_init_personal_persona);
	return g_personal_persona_attrs;
}

static id
get_personal_persona_array(void)
{
	dispatch_once_f(&g_personal_persona_once, NULL, rw_init_personal_persona);
	if (g_personal_persona_arr != NULL) {
		return (id)g_personal_persona_arr;
	}
	Class ns_arr = objc_getClass("NSArray");
	if (ns_arr != Nil) {
		return ((id (*)(id, SEL))objc_msgSend)((id)ns_arr, sel_registerName("array"));
	}
	return nil;
}

static bool
matches_personal_uuid(id str)
{
	if (str == nil) {
		return false;
	}
	if (CFGetTypeID((CFTypeRef)str) == CFStringGetTypeID()) {
		return CFEqual((CFTypeRef)str, CFSTR(PERSONAL_PERSONA_UUID)) != 0;
	}
	return ((BOOL (*)(id, SEL, CFStringRef))objc_msgSend)(str, sel_registerName("isEqualToString:"),
	    CFSTR(PERSONAL_PERSONA_UUID)) != NO;
}

static id
rw_persona_for_type(id self, SEL _cmd, uint64_t type)
{
	(void)self;
	(void)_cmd;
	if (type != 0) {
		return nil;
	}
	return get_personal_persona_attrs();
}

static id
rw_persona_for_type_err(id self, SEL _cmd, uint64_t type, id *err_out)
{
	(void)self;
	(void)_cmd;
	if (err_out != NULL) {
		*err_out = nil;
	}
	if (type != 0) {
		return nil;
	}
	return get_personal_persona_attrs();
}

static id
rw_persona_for_uuid(id self, SEL _cmd, id uuid_str)
{
	(void)self;
	(void)_cmd;
	if (!matches_personal_uuid(uuid_str)) {
		return nil;
	}
	return get_personal_persona_attrs();
}

static id
rw_persona_for_uuid_err(id self, SEL _cmd, id uuid_str, id *err_out)
{
	(void)self;
	(void)_cmd;
	if (err_out != NULL) {
		*err_out = nil;
	}
	if (!matches_personal_uuid(uuid_str)) {
		return nil;
	}
	return get_personal_persona_attrs();
}

static id
rw_personal_persona_arr_err(id self, SEL _cmd, id *err_out)
{
	(void)self;
	(void)_cmd;
	if (err_out != NULL) {
		*err_out = nil;
	}
	return get_personal_persona_array();
}

static id
rw_personal_persona_arr(id self, SEL _cmd)
{
	(void)self;
	(void)_cmd;
	return get_personal_persona_array();
}

static BOOL
rw_no(id self, SEL _cmd)
{
	(void)self;
	(void)_cmd;
	return NO;
}

static uint64_t
rw_um_gen(id self, SEL _cmd, id *err_out)
{
	(void)self;
	(void)_cmd;
	if (err_out != NULL) {
		*err_out = nil;
	}
	return 1;
}

static void
rw_noop(id self, SEL _cmd)
{
	(void)self;
	(void)_cmd;
}

static BOOL (*orig_rb_personas_supported)(id, SEL);
static int g_rb_personas_logged;

static BOOL
rw_rb_personas_supported(id self, SEL _cmd)
{
	BOOL ret = orig_rb_personas_supported ? orig_rb_personas_supported(self, _cmd) : NO;
	if (__sync_lock_test_and_set(&g_rb_personas_logged, 1) == 0) {
		say("redwood-persona: runningboardd -[RBPersonaManager personasAreSupported] -> %d\n", (int)ret);
	}
	return ret;
}

/*
 * Native HFSX /private/var compatibility for MobileInstallationHelperService / installd:
 * MIStagingManager rejects non-"apfs" fstypename from -[MIFileManager copyVolumeInfo:forURL:error:],
 * causing SystemAppMigrator's demotion placeholders to fail and leak 48x40s dispatch_group waits.
 * struct mi_volume_info layout (1056 bytes, 23G90): +0x00 uuid[16], +0x10 fstype[16], +0x20 mntonname[1024].
 */
static BOOL (*orig_mi_copy_vol_info)(id, SEL, void *, id, id *);
static int g_mi_vol_logs;

static BOOL
rw_mi_copy_vol_info(id self, SEL _cmd, void *info, id url, id *err_out)
{
	BOOL ok = orig_mi_copy_vol_info ? orig_mi_copy_vol_info(self, _cmd, info, url, err_out) : NO;
	if (ok && info != NULL) {
		char *fstype = (char *)info + 0x10;
		const char *mnt = (const char *)info + 0x20;
		if (memcmp(fstype, "hfs\0", 4) == 0 && strncmp(mnt, "/private/var", 12) == 0) {
			memcpy(fstype, "apfs\0", 5);
			if (g_mi_vol_logs < 4) {
				g_mi_vol_logs++;
				say("redwood-persona: %s MIFileManager copyVolumeInfo: hfs -> apfs (%s)\n",
				    getprogname() ? getprogname() : "?", mnt);
			}
		}
	}
	return ok;
}

/*
 * SpringBoard (PaperBoardUI -> PosterUIFoundation -> BSUIMappedImageCache.m:221) traps with
 * SIGTRAP if createDirectoryAtPath/URL fails (e.g. NSFileProtectionKey rejected on ramfs).
 * Mirror libredwood26.dylib's PosterBoard mkdir fallback inside SpringBoard and log failures.
 */
static BOOL (*orig_fm_mkdir_path)(id, SEL, id, BOOL, id, id *);
static BOOL (*orig_fm_mkdir_url)(id, SEL, id, BOOL, id, id *);
static int g_sb_mkdir_logs;

static const char *
obj_utf8(id obj, char *buf, size_t cap)
{
	if (obj == nil) {
		return "nil";
	}
	id desc = ((id (*)(id, SEL))objc_msgSend)(obj, sel_registerName("description"));
	if (desc != nil) {
		const char *s = ((const char *(*)(id, SEL))objc_msgSend)(desc, sel_registerName("UTF8String"));
		if (s != NULL) {
			size_t n = strlen(s);
			if (n >= cap) n = cap - 1;
			memcpy(buf, s, n);
			buf[n] = '\0';
			return buf;
		}
	}
	return "?";
}

static BOOL
rw_sb_mkdir_path(id self, SEL _cmd, id path, BOOL inter, id attrs, id *err_out)
{
	id local_err = nil;
	BOOL ok = orig_fm_mkdir_path(self, _cmd, path, inter, attrs, &local_err);
	if (!ok && attrs != nil) {
		id retry_err = nil;
		BOOL ok2 = orig_fm_mkdir_path(self, _cmd, path, inter, nil, &retry_err);
		if (ok2) {
			if (g_sb_mkdir_logs < 8) {
				char pbuf[160];
				g_sb_mkdir_logs++;
				say("redwood-persona: SpringBoard mkdir(path) retry without attrs OK: %s\n",
				    obj_utf8(path, pbuf, sizeof(pbuf)));
			}
			if (err_out != NULL) *err_out = nil;
			return YES;
		}
		local_err = retry_err ? retry_err : local_err;
	}
	if (!ok && g_sb_mkdir_logs < 16) {
		char pbuf[140], ebuf[140];
		g_sb_mkdir_logs++;
		say("redwood-persona: SpringBoard mkdir(path) FAILED %s err=%s\n",
		    obj_utf8(path, pbuf, sizeof(pbuf)), obj_utf8(local_err, ebuf, sizeof(ebuf)));
	}
	if (err_out != NULL) {
		*err_out = local_err;
	}
	return ok;
}

static BOOL
rw_sb_mkdir_url(id self, SEL _cmd, id url, BOOL inter, id attrs, id *err_out)
{
	id local_err = nil;
	BOOL ok = orig_fm_mkdir_url(self, _cmd, url, inter, attrs, &local_err);
	if (!ok && attrs != nil) {
		id retry_err = nil;
		BOOL ok2 = orig_fm_mkdir_url(self, _cmd, url, inter, nil, &retry_err);
		if (ok2) {
			if (g_sb_mkdir_logs < 8) {
				char pbuf[160];
				g_sb_mkdir_logs++;
				say("redwood-persona: SpringBoard mkdir(url) retry without attrs OK: %s\n",
				    obj_utf8(url, pbuf, sizeof(pbuf)));
			}
			if (err_out != NULL) *err_out = nil;
			return YES;
		}
		local_err = retry_err ? retry_err : local_err;
	}
	if (!ok && g_sb_mkdir_logs < 16) {
		char pbuf[140], ebuf[140];
		g_sb_mkdir_logs++;
		say("redwood-persona: SpringBoard mkdir(url) FAILED %s err=%s\n",
		    obj_utf8(url, pbuf, sizeof(pbuf)), obj_utf8(local_err, ebuf, sizeof(ebuf)));
	}
	if (err_out != NULL) {
		*err_out = local_err;
	}
	return ok;
}

static int
hook_class_method(const char *cls_name, const char *sel_name, IMP imp)
{
	Class cls = objc_getClass(cls_name);
	if (cls == Nil) {
		return 0;
	}
	Method m = class_getClassMethod(cls, sel_registerName(sel_name));
	if (m == NULL) {
		return 0;
	}
	(void)method_setImplementation(m, imp);
	return 1;
}

static int
hook_instance_method(const char *cls_name, const char *sel_name, IMP imp, IMP *orig_out)
{
	Class cls = objc_getClass(cls_name);
	if (cls == Nil) {
		return 0;
	}
	Method m = class_getInstanceMethod(cls, sel_registerName(sel_name));
	if (m == NULL) {
		return 0;
	}
	IMP prev = method_setImplementation(m, imp);
	if (orig_out != NULL) {
		*orig_out = prev;
	}
	return 1;
}

static BOOL (*orig_fm_set_attrs)(id, SEL, id, id, id *);
static BOOL (*orig_url_set_res_val)(id, SEL, id, id, id *);
static BOOL (*orig_url_set_res_vals)(id, SEL, id, id *);
static BOOL (*orig_data_write_url)(id, SEL, id, unsigned long, id *);
static BOOL (*orig_pf_set_purgable)(id, SEL, BOOL, id, id *);
static BOOL (*orig_pbf_set_purgable)(id, SEL, BOOL, id *);
static BOOL (*orig_pbf_url_conform)(id, SEL, id, id *);
static void (*orig_nsexception_raise)(id, SEL);
static int g_poster_logs;

static BOOL
rw_is_poster_or_photo(const char *prog)
{
	return prog != NULL && (
	    strcmp(prog, "SpringBoard") == 0 ||
	    strcmp(prog, "PosterBoard") == 0 ||
	    strcmp(prog, "PhotosPosterProvider") == 0 ||
	    strcmp(prog, "PhotosPicker") == 0 ||
	    strcmp(prog, "assetsd") == 0);
}

static id
rw_dict_without_protection(id dict)
{
	if (dict == nil) return nil;
	id mut = ((id (*)(id, SEL))objc_msgSend)(dict, sel_registerName("mutableCopy"));
	if (mut == nil) return dict;
	id k1 = (id)CFSTR("NSFileProtectionKey");
	id k2 = (id)CFSTR("NSURLFileProtectionKey");
	((void (*)(id, SEL, id))objc_msgSend)(mut, sel_registerName("removeObjectForKey:"), k1);
	((void (*)(id, SEL, id))objc_msgSend)(mut, sel_registerName("removeObjectForKey:"), k2);
	return mut;
}

static BOOL
rw_fm_set_attrs(id self, SEL _cmd, id attrs, id path, id *err_out)
{
	id local_err = nil;
	BOOL ok = orig_fm_set_attrs(self, _cmd, attrs, path, &local_err);
	if (!ok && attrs != nil) {
		id stripped = rw_dict_without_protection(attrs);
		id retry_err = nil;
		BOOL ok2 = orig_fm_set_attrs(self, _cmd, stripped, path, &retry_err);
		if (stripped != attrs && stripped != nil) {
			((void (*)(id, SEL))objc_msgSend)(stripped, sel_registerName("release"));
		}
		if (ok2) {
			if (err_out != NULL) *err_out = nil;
			return YES;
		}
		local_err = retry_err ? retry_err : local_err;
	}
	if (err_out != NULL) *err_out = local_err;
	return ok;
}

static BOOL
rw_url_set_res_val(id self, SEL _cmd, id val, id key, id *err_out)
{
	if (key != nil && CFGetTypeID((CFTypeRef)key) == CFStringGetTypeID()) {
		if (CFStringCompare((CFStringRef)key, CFSTR("NSURLFileProtectionKey"), 0) == kCFCompareEqualTo) {
			if (err_out != NULL) *err_out = nil;
			return YES;
		}
	}
	return orig_url_set_res_val(self, _cmd, val, key, err_out);
}

static BOOL
rw_url_set_res_vals(id self, SEL _cmd, id vals, id *err_out)
{
	id local_err = nil;
	BOOL ok = orig_url_set_res_vals(self, _cmd, vals, &local_err);
	if (!ok && vals != nil) {
		id stripped = rw_dict_without_protection(vals);
		id retry_err = nil;
		BOOL ok2 = orig_url_set_res_vals(self, _cmd, stripped, &retry_err);
		if (stripped != vals && stripped != nil) {
			((void (*)(id, SEL))objc_msgSend)(stripped, sel_registerName("release"));
		}
		if (ok2) {
			if (err_out != NULL) *err_out = nil;
			return YES;
		}
		local_err = retry_err ? retry_err : local_err;
	}
	if (err_out != NULL) *err_out = local_err;
	return ok;
}

static BOOL
rw_data_write_url(id self, SEL _cmd, id url, unsigned long options, id *err_out)
{
	id local_err = nil;
	BOOL ok = orig_data_write_url(self, _cmd, url, options, &local_err);
	if (!ok && (options & 0xf0000000ul) != 0) {
		id retry_err = nil;
		ok = orig_data_write_url(self, _cmd, url, options & ~0xf0000000ul, &retry_err);
		local_err = ok ? nil : (retry_err ? retry_err : local_err);
	}
	if (!ok && (options & 1ul) != 0) {
		id retry_err = nil;
		ok = orig_data_write_url(self, _cmd, url, options & ~0xf0000001ul, &retry_err);
		local_err = ok ? nil : (retry_err ? retry_err : local_err);
	}
	if (err_out != NULL) *err_out = local_err;
	return ok;
}

static BOOL
rw_pf_set_purgable(id self, SEL _cmd, BOOL purgable, id after_date, id *err_out)
{
	id local_err = nil;
	BOOL ok = orig_pf_set_purgable(self, _cmd, purgable, after_date, &local_err);
	if (!ok) {
		if (err_out != NULL) *err_out = nil;
		return YES;
	}
	if (err_out != NULL) *err_out = local_err;
	return ok;
}

static BOOL
rw_pbf_set_purgable(id self, SEL _cmd, BOOL purgable, id *err_out)
{
	id local_err = nil;
	BOOL ok = orig_pbf_set_purgable(self, _cmd, purgable, &local_err);
	if (!ok) {
		if (err_out != NULL) *err_out = nil;
		return YES;
	}
	if (err_out != NULL) *err_out = local_err;
	return ok;
}

static BOOL
rw_pbf_url_conform(id self, SEL _cmd, id vals, id *err_out)
{
	id local_err = nil;
	BOOL ok = orig_pbf_url_conform(self, _cmd, vals, &local_err);
	if (!ok && vals != nil) {
		id stripped = rw_dict_without_protection(vals);
		id retry_err = nil;
		BOOL ok2 = orig_pbf_url_conform(self, _cmd, stripped, &retry_err);
		if (stripped != vals && stripped != nil) {
			((void (*)(id, SEL))objc_msgSend)(stripped, sel_registerName("release"));
		}
		if (ok2) {
			if (err_out != NULL) *err_out = nil;
			return YES;
		}
		local_err = retry_err ? retry_err : local_err;
	}
	if (err_out != NULL) *err_out = local_err;
	return ok;
}

static id
rw_pui_png_format(id self, SEL _cmd)
{
	(void)_cmd;
	return ((id (*)(id, SEL))objc_msgSend)(self, sel_registerName("png"));
}

static id
rw_pui_png_format_sized(id self, SEL _cmd, long block_size, BOOL twiddling)
{
	(void)block_size;
	(void)twiddling;
	return rw_pui_png_format(self, _cmd);
}

static void
rw_pui_image_added(const struct mach_header *header, intptr_t slide)
{
	static int pui_done, pf_done, pbf_done, conform_done;
	const char *prog = getprogname();
	(void)header;
	(void)slide;
	if (!pui_done && objc_getClass("PUIImageOnDiskFormat") != Nil) {
		pui_done = 1;
		int h = 0;
		h += hook_class_method("PUIImageOnDiskFormat", "defaultATX", (IMP)rw_pui_png_format);
		h += hook_class_method("PUIImageOnDiskFormat", "atxWithBlockSize:twiddling:", (IMP)rw_pui_png_format_sized);
		if (h > 0) {
			say("redwood-persona: %s PUIImageOnDiskFormat -> PNG hooks=%d\n",
			    prog ? prog : "?", h);
		}
	}
	/* PosterBoard already gets pbf_* hooks from libredwood26.dylib; hook them here for PhotosPosterProvider/PhotosPicker. */
	if (prog != NULL && strcmp(prog, "PosterBoard") != 0) {
		if (!pf_done) {
			IMP prev = NULL;
			if (hook_instance_method("NSURL", "pf_setPurgable:afterDate:error:", (IMP)rw_pf_set_purgable, &prev)) {
				orig_pf_set_purgable = (BOOL (*)(id, SEL, BOOL, id, id *))prev;
				pf_done = 1;
			}
		}
		if (!pbf_done) {
			IMP prev = NULL;
			if (hook_instance_method("NSURL", "pbf_setPurgable:error:", (IMP)rw_pbf_set_purgable, &prev)) {
				orig_pbf_set_purgable = (BOOL (*)(id, SEL, BOOL, id *))prev;
				pbf_done = 1;
			}
		}
		if (!conform_done) {
			IMP prev = NULL;
			if (hook_instance_method("NSURL", "pbf_URLIsReachableAndConformToResourceValues:error:", (IMP)rw_pbf_url_conform, &prev)) {
				orig_pbf_url_conform = (BOOL (*)(id, SEL, id, id *))prev;
				conform_done = 1;
			}
		}
	}
}

static void
rw_nsexception_raise(id self, SEL _cmd)
{
	if (g_poster_logs < 8) {
		char nbuf[96], rbuf[256];
		g_poster_logs++;
		id name = ((id (*)(id, SEL))objc_msgSend)(self, sel_registerName("name"));
		id reason = ((id (*)(id, SEL))objc_msgSend)(self, sel_registerName("reason"));
		say("redwood-persona: %s NSException %s: %s\n",
		    getprogname() ? getprogname() : "?",
		    obj_utf8(name, nbuf, sizeof(nbuf)),
		    obj_utf8(reason, rbuf, sizeof(rbuf)));
	}
	orig_nsexception_raise(self, _cmd);
}

__attribute__((constructor))
static void
redwood26_persona_init(void)
{
	const char *prog = getprogname();
	int um_hooks = 0, ls_hooks = 0, mcm_hooks = 0, rb_hooks = 0;

	apply_caenv_bootargs(prog);

	if (prog == NULL) {
		return;
	}

	if (strcmp(prog, "backboardd") == 0) {
		say("redwood-persona: backboardd (pid %d): metal worker QoS interpose active\n", (int)getpid());
		return;
	}

	if (objc_getClass("UMUserManager") == Nil) {
		(void)dlopen("/System/Library/PrivateFrameworks/UserManagement.framework/UserManagement", RTLD_LAZY);
	}

	um_hooks += hook_class_method("UMUserPersonaAttributes", "personaAttributesForPersonaType:", (IMP)rw_persona_for_type);
	um_hooks += hook_class_method("UMUserPersonaAttributes", "personaAttributesForPersonaType:withError:", (IMP)rw_persona_for_type_err);
	um_hooks += hook_class_method("UMUserPersonaAttributes", "personaAttributesForPersonaUniqueString:", (IMP)rw_persona_for_uuid);
	um_hooks += hook_class_method("UMUserPersonaAttributes", "personaAttributesForPersonaUniqueString:withError:", (IMP)rw_persona_for_uuid_err);
	um_hooks += hook_instance_method("UMUserManager", "isSharedIPad", (IMP)rw_no, NULL);
	um_hooks += hook_instance_method("UMUserManager", "listAllPersonaAttributesWithError:", (IMP)rw_personal_persona_arr_err, NULL);
	um_hooks += hook_instance_method("UMUserManager", "listAllPersonaWithAttributes", (IMP)rw_personal_persona_arr, NULL);
	um_hooks += hook_instance_method("UMUserManager", "personaGenerationIdentifierWithError:", (IMP)rw_um_gen, NULL);
	um_hooks += hook_instance_method("UMUserManager", "personaListDidUpdate", (IMP)rw_noop, NULL);

	if (strcmp(prog, "lsd") == 0 || objc_getClass("_LSPersonaDatabase") != Nil) {
		ls_hooks += hook_instance_method("_LSPersonaDatabase", "_getPersonaAttributesRetryingIfNecessary",
		    (IMP)rw_personal_persona_arr, NULL);
	}

	if (strncmp(prog, "containermanagerd", 17) == 0 || objc_getClass("MCMUserIdentityCache") != Nil) {
		mcm_hooks += hook_class_method("MCMUserIdentityCache", "personasAreSupported", (IMP)rw_no);
		mcm_hooks += hook_instance_method("MCMUserIdentityCache", "personasAreSupported", (IMP)rw_no, NULL);
	}

	if (strcmp(prog, "runningboardd") == 0) {
		if (objc_getClass("RBPersonaManager") == Nil) {
			(void)dlopen("/System/Library/PrivateFrameworks/RunningBoard.framework/RunningBoard", RTLD_LAZY);
		}
		IMP prev = NULL;
		rb_hooks += hook_instance_method("RBPersonaManager", "personasAreSupported",
		    (IMP)rw_rb_personas_supported, &prev);
		orig_rb_personas_supported = (BOOL (*)(id, SEL))prev;
	}

	if (strcmp(prog, "com.apple.MobileInstallationHelperService") == 0 || strcmp(prog, "installd") == 0) {
		if (objc_getClass("MIFileManager") == Nil) {
			(void)dlopen("/System/Library/PrivateFrameworks/InstalledContentLibrary.framework/InstalledContentLibrary", RTLD_LAZY);
			(void)dlopen("/System/Library/PrivateFrameworks/MobileInstallation.framework/MobileInstallation", RTLD_LAZY);
		}
		IMP prev = NULL;
		int mi_ok = hook_instance_method("MIFileManager", "copyVolumeInfo:forURL:error:",
		    (IMP)rw_mi_copy_vol_info, &prev);
		if (mi_ok) {
			orig_mi_copy_vol_info = (BOOL (*)(id, SEL, void *, id, id *))prev;
		}
		say("redwood-persona: %s MIFileManager HFSX->APFS hook=%d\n", prog, mi_ok);
	}

	if (rw_is_poster_or_photo(prog)) {
		IMP p1 = NULL, p2 = NULL, p3 = NULL, p4 = NULL, p5 = NULL, p6 = NULL;
		int fm = 0;
		fm += hook_instance_method("NSFileManager",
		    "createDirectoryAtPath:withIntermediateDirectories:attributes:error:",
		    (IMP)rw_sb_mkdir_path, &p1);
		orig_fm_mkdir_path = (BOOL (*)(id, SEL, id, BOOL, id, id *))p1;
		fm += hook_instance_method("NSFileManager",
		    "createDirectoryAtURL:withIntermediateDirectories:attributes:error:",
		    (IMP)rw_sb_mkdir_url, &p2);
		orig_fm_mkdir_url = (BOOL (*)(id, SEL, id, BOOL, id, id *))p2;
		fm += hook_instance_method("NSFileManager",
		    "setAttributes:ofItemAtPath:error:",
		    (IMP)rw_fm_set_attrs, &p3);
		orig_fm_set_attrs = (BOOL (*)(id, SEL, id, id, id *))p3;
		fm += hook_instance_method("NSURL",
		    "setResourceValue:forKey:error:",
		    (IMP)rw_url_set_res_val, &p4);
		orig_url_set_res_val = (BOOL (*)(id, SEL, id, id, id *))p4;
		fm += hook_instance_method("NSURL",
		    "setResourceValues:error:",
		    (IMP)rw_url_set_res_vals, &p5);
		orig_url_set_res_vals = (BOOL (*)(id, SEL, id, id *))p5;
		if (strcmp(prog, "PosterBoard") != 0) {
			IMP pd = NULL;
			fm += hook_instance_method("NSData",
			    "writeToURL:options:error:",
			    (IMP)rw_data_write_url, &pd);
			orig_data_write_url = (BOOL (*)(id, SEL, id, unsigned long, id *))pd;
		}
		if (strcmp(prog, "SpringBoard") != 0 && strcmp(prog, "assetsd") != 0) {
			if (hook_instance_method("NSException", "raise", (IMP)rw_nsexception_raise, &p6)) {
				orig_nsexception_raise = (void (*)(id, SEL))p6;
			}
			_dyld_register_func_for_add_image(rw_pui_image_added);
			rw_pui_image_added(NULL, 0);
		}
		if (strcmp(prog, "SpringBoard") == 0) {
			say("redwood-persona: SpringBoard NSFileManager mkdir hooks=%d/6\n", fm);
		} else {
			say("redwood-persona: %s ramfs-protection+png hooks=%d\n", prog, fm);
		}
	}

	if (um_hooks || ls_hooks || mcm_hooks || rb_hooks || is_webkit_or_safari(prog)) {
		say("redwood-persona: %s (pid %d): hooks um=%d ls=%d mcm=%d rb=%d\n",
		    prog, (int)getpid(), um_hooks, ls_hooks, mcm_hooks, rb_hooks);
	}
}
