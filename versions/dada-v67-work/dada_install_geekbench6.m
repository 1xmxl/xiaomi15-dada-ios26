/*
 * dada-install-geekbench: downloads work/v37/geekbench5.tar over the PC hotspot (BUILD_HOST:18899),
 * unpacks Geekbench 5.app into /private/var/containers/Bundle/Application/<UUID>/, creates its
 * MobileContainerManager metadata + data container, and registers it with LSApplicationWorkspace.
 */
#import <Foundation/Foundation.h>
#import <objc/message.h>
#import <objc/runtime.h>
#include <arpa/inet.h>
#include <dlfcn.h>
#include <errno.h>
#include <fcntl.h>
#include <netinet/in.h>
#include <stdarg.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <unistd.h>

#define GB5_BUNDLE_ID   "com.primatelabs.ios.geekbench6"
#define GB5_UUID        "GB600000-6100-4000-8000-000000006100"
#define GB5_CONT_DIR    "/private/var/dada-apps"
#define GB5_APP_DIR     GB5_CONT_DIR "/Geekbench 6.app"
#define GB5_MARKER      "/private/var/db/.dada_gb6_v1"
#define HOST_IP         "BUILD_HOST"
#define HOST_IP_ALT     "BUILD_HOST"
#define HOST_IP_ALT2    "BUILD_HOST"
#define HOST_PORT       18899

static void
say(const char *fmt, ...)
{
	char buf[512];
	va_list ap;
	va_start(ap, fmt);
	vsnprintf(buf, sizeof(buf), fmt, ap);
	va_end(ap);
	int fd = open("/dev/console", O_WRONLY | O_NONBLOCK);
	if (fd >= 0) {
		(void)write(fd, buf, strlen(buf));
		close(fd);
	}
	fputs(buf, stdout);
	fflush(stdout);
}

static void
mkdir_p(const char *path, mode_t mode)
{
	char tmp[1024];
	size_t len = strlcpy(tmp, path, sizeof(tmp));
	if (len == 0 || len >= sizeof(tmp)) return;
	for (char *p = tmp + 1; *p; p++) {
		if (*p == '/') {
			*p = '\0';
			(void)mkdir(tmp, mode);
			*p = '/';
		}
	}
	(void)mkdir(tmp, mode);
}

static bool
read_exact(int fd, void *buf, size_t n)
{
	uint8_t *p = (uint8_t *)buf;
	while (n > 0) {
		ssize_t r = read(fd, p, n);
		if (r <= 0) {
			if (r < 0 && errno == EINTR) continue;
			return false;
		}
		p += (size_t)r;
		n -= (size_t)r;
	}
	return true;
}

static uint64_t
parse_octal(const char *s, size_t n)
{
	uint64_t v = 0;
	for (size_t i = 0; i < n; i++) {
		if (s[i] >= '0' && s[i] <= '7') {
			v = (v << 3) | (uint64_t)(s[i] - '0');
		}
	}
	return v;
}

static int
connect_host(void)
{
	static const char *const hosts[] = { HOST_IP, HOST_IP_ALT, HOST_IP_ALT2 };
	for (int attempt = 1; attempt <= 180; attempt++) {
		for (int hi = 0; hi < 3; hi++) {
			int s = socket(AF_INET, SOCK_STREAM, 0);
			if (s < 0) return -1;
			struct timeval tv = { .tv_sec = 2, .tv_usec = 0 };
			setsockopt(s, SOL_SOCKET, SO_RCVTIMEO, &tv, sizeof(tv));
			setsockopt(s, SOL_SOCKET, SO_SNDTIMEO, &tv, sizeof(tv));
			struct sockaddr_in sa;
			memset(&sa, 0, sizeof(sa));
			sa.sin_family = AF_INET;
			sa.sin_port = htons(HOST_PORT);
			inet_pton(AF_INET, hosts[hi], &sa.sin_addr);
			if (connect(s, (struct sockaddr *)&sa, sizeof(sa)) == 0) {
				struct timeval tv2 = { .tv_sec = 120, .tv_usec = 0 };
				setsockopt(s, SOL_SOCKET, SO_RCVTIMEO, &tv2, sizeof(tv2));
				say("DADA_GB6: connected to %s:%d on attempt %d\n", hosts[hi], HOST_PORT, attempt);
				return s;
			}
			int err = errno;
			close(s);
			if (hi == 0 && (attempt == 1 || attempt % 5 == 0)) {
				say("DADA_GB6: waiting for host %s/%s:%d (attempt %d, errno %d)\n",
				    HOST_IP, HOST_IP_ALT, HOST_PORT, attempt, err);
			}
		}
		sleep(2);
	}
	return -1;
}

static bool
download_and_extract(void)
{
	int s = connect_host();
	if (s < 0) {
		say("DADA_GB6: could not connect to %s:%d\n", HOST_IP, HOST_PORT);
		return false;
	}
	const char *req = "GET /geekbench6.tar HTTP/1.0\r\nHost: " HOST_IP "\r\n\r\n";
	if (write(s, req, strlen(req)) != (ssize_t)strlen(req)) {
		close(s);
		return false;
	}
	/* Read HTTP response headers byte-by-byte until \r\n\r\n */
	char hdr[2048];
	size_t hlen = 0;
	bool got_hdr = false;
	while (hlen + 1 < sizeof(hdr)) {
		char c;
		if (!read_exact(s, &c, 1)) break;
		hdr[hlen++] = c;
		if (hlen >= 4 && hdr[hlen - 4] == '\r' && hdr[hlen - 3] == '\n' &&
		    hdr[hlen - 2] == '\r' && hdr[hlen - 1] == '\n') {
			got_hdr = true;
			break;
		}
	}
	hdr[hlen] = '\0';
	if (!got_hdr || strstr(hdr, " 200 ") == NULL) {
		say("DADA_GB6: bad HTTP header: %.80s\n", hdr);
		close(s);
		return false;
	}

	/* Only replace an existing bundle after the host HTTP 200 stream is actually ready. */
	[[NSFileManager defaultManager] removeItemAtPath:@GB5_APP_DIR error:nil];
	mkdir_p(GB5_APP_DIR, 0755);
	uint8_t blk[512];
	uint8_t *io = (uint8_t *)malloc(256 * 1024);
	if (io == NULL) {
		close(s);
		return false;
	}
	unsigned files = 0;
	uint64_t total_bytes = 0;
	while (read_exact(s, blk, 512)) {
		bool all_zero = true;
		for (int i = 0; i < 512; i++) {
			if (blk[i] != 0) { all_zero = false; break; }
		}
		if (all_zero) break;

		char name[256];
		char prefix[156];
		memcpy(name, blk, 100); name[100] = '\0';
		memcpy(prefix, blk + 345, 155); prefix[155] = '\0';
		char fullrel[512];
		if (prefix[0] != '\0') {
			snprintf(fullrel, sizeof(fullrel), "%s/%s", prefix, name);
		} else {
			strlcpy(fullrel, name, sizeof(fullrel));
		}
		uint64_t fsize = parse_octal((const char *)blk + 124, 12);
		mode_t fmode = (mode_t)parse_octal((const char *)blk + 100, 8);
		char typeflag = (char)blk[156];

		char dst[1024];
		snprintf(dst, sizeof(dst), "%s/%s", GB5_CONT_DIR, fullrel);

		if (typeflag == '5') {
			mkdir_p(dst, 0755);
		} else if (typeflag == '0' || typeflag == '\0') {
			char *slash = strrchr(dst, '/');
			if (slash != NULL) {
				*slash = '\0';
				mkdir_p(dst, 0755);
				*slash = '/';
			}
			int fd = open(dst, O_WRONLY | O_CREAT | O_TRUNC, fmode ? fmode : 0644);
			if (fd < 0) {
				say("DADA_GB6: open %s failed: %s\n", dst, strerror(errno));
				free(io);
				close(s);
				return false;
			}
			uint64_t rem = fsize;
			while (rem > 0) {
				size_t chunk = rem > (256 * 1024) ? (256 * 1024) : (size_t)rem;
				if (!read_exact(s, io, chunk)) {
					close(fd);
					free(io);
					close(s);
					say("DADA_GB6: truncated stream on %s\n", fullrel);
					return false;
				}
				if (write(fd, io, chunk) != (ssize_t)chunk) {
					close(fd);
					free(io);
					close(s);
					say("DADA_GB6: write error on %s: %s\n", dst, strerror(errno));
					return false;
				}
				rem -= chunk;
			}
			close(fd);
			(void)chmod(dst, fmode ? fmode : 0644);
			(void)chown(dst, 33, 33);
			files++;
			total_bytes += fsize;
			size_t pad = (512 - (fsize & 511)) & 511;
			if (pad > 0 && !read_exact(s, blk, pad)) {
				free(io);
				close(s);
				return false;
			}
		} else {
			/* Skip non-regular/non-dir payload if any */
			uint64_t skip = (fsize + 511) & ~511ULL;
			while (skip > 0) {
				size_t chunk = skip > 512 ? 512 : (size_t)skip;
				if (!read_exact(s, blk, chunk)) break;
				skip -= chunk;
			}
		}
	}
	free(io);
	close(s);
	(void)chown(GB5_CONT_DIR, 33, 33);
	(void)chmod(GB5_CONT_DIR, 0755);
	(void)chown(GB5_APP_DIR, 33, 33);
	(void)chmod(GB5_APP_DIR, 0755);
	(void)chmod(GB5_APP_DIR "/Geekbench 6", 0755);
	say("DADA_GB6: extracted %u files (%llu bytes) into %s\n", files, (unsigned long long)total_bytes, GB5_APP_DIR);
	return files > 0;
}

static bool
register_geekbench(void)
{
	/* Ensure container dir exists and remove any stale orphan under /private/var/containers/Bundle/Application. */
	mkdir_p(GB5_CONT_DIR, 0755);
	(void)chown(GB5_CONT_DIR, 33, 33);
	[[NSFileManager defaultManager] removeItemAtPath:@"/private/var/containers/Bundle/Application/" GB5_UUID error:nil];

	/* Create/fetch app data container via MobileContainerManager */
	(void)dlopen("/System/Library/PrivateFrameworks/MobileContainerManager.framework/MobileContainerManager", RTLD_NOW);
	NSString *dataPath = nil;
	Class mcmCls = NSClassFromString(@"MCMAppDataContainer");
	if (mcmCls != Nil) {
		BOOL existed = NO;
		NSError *err = nil;
		id cont = ((id (*)(id, SEL, id, BOOL, BOOL *, id *))objc_msgSend)(
		    mcmCls, sel_registerName("containerWithIdentifier:createIfNecessary:existed:error:"),
		    @GB5_BUNDLE_ID, YES, &existed, &err);
		if (cont != nil) {
			NSURL *u = ((id (*)(id, SEL))objc_msgSend)(cont, sel_registerName("url"));
			dataPath = u.path;
		} else {
			say("DADA_GB6: MCMAppDataContainer err: %s\n", err ? [[err localizedDescription] UTF8String] : "nil");
		}
	}
	if (dataPath == nil) {
		dataPath = @"/private/var/mobile/Containers/Data/Application/GB6DATA0-6100-4000-8000-000000006100";
		NSArray<NSString *> *subs = @[
			dataPath,
			[dataPath stringByAppendingPathComponent:@"Documents"],
			[dataPath stringByAppendingPathComponent:@"Library"],
			[dataPath stringByAppendingPathComponent:@"Library/Caches"],
			[dataPath stringByAppendingPathComponent:@"Library/Preferences"],
			[dataPath stringByAppendingPathComponent:@"tmp"],
		];
		for (NSString *dir in subs) {
			mkdir_p([dir UTF8String], 0755);
			(void)chown([dir UTF8String], 501, 501);
			(void)chmod([dir UTF8String], 0755);
		}
		/* Clear any root-owned shader cache left in tmp/m2v-msl from prior run. */
		[[NSFileManager defaultManager] removeItemAtPath:[dataPath stringByAppendingPathComponent:@"tmp/m2v-msl"] error:nil];
	}

	Class lsCls = NSClassFromString(@"LSApplicationWorkspace");
	if (lsCls == Nil) {
		(void)dlopen("/System/Library/Frameworks/CoreServices.framework/CoreServices", RTLD_NOW);
		lsCls = NSClassFromString(@"LSApplicationWorkspace");
	}
	id ws = lsCls ? ((id (*)(id, SEL))objc_msgSend)(lsCls, sel_registerName("defaultWorkspace")) : nil;
	if (ws == nil) {
		say("DADA_GB6: LSApplicationWorkspace unavailable\n");
		return false;
	}

	/* Unregister any stale legacy User-container entry before registering as System app at /private/var/dada-apps. */
	if ([ws respondsToSelector:sel_registerName("unregisterApplication:")]) {
		((BOOL (*)(id, SEL, id))objc_msgSend)(ws, sel_registerName("unregisterApplication:"),
		    [NSURL fileURLWithPath:@"/private/var/containers/Bundle/Application/" GB5_UUID "/Geekbench 6.app"]);
		((BOOL (*)(id, SEL, id))objc_msgSend)(ws, sel_registerName("unregisterApplication:"),
		    [NSURL fileURLWithPath:@"/private/var/containers/Bundle/Application/" GB5_UUID]);
	}

	NSDictionary *reg = @{
		@"ApplicationType": @"System",
		@"BundleNameIsLocalized": @NO,
		@"CFBundleIdentifier": @GB5_BUNDLE_ID,
		@"CodeInfoIdentifier": @GB5_BUNDLE_ID,
		@"CompatibilityState": @0,
		@"Container": dataPath,
		@"EnvironmentVariables": @{
			@"CFFIXED_USER_HOME": dataPath,
			@"HOME": dataPath,
			@"TMPDIR": [dataPath stringByAppendingPathComponent:@"tmp"],
		},
		@"HasAppGroupContainers": @NO,
		@"HasSystemGroupContainers": @NO,
		@"IsAdHocSigned": @YES,
		@"IsContainerized": @YES,
		@"LSInstallType": @1,
		@"Path": @GB5_APP_DIR,
		@"SignerIdentity": @"Apple iPhone OS Application Signing",
		@"SignerOrganization": @"Apple Inc.",
		@"SignatureVersion": @132352,
	};
	BOOL ok = ((BOOL (*)(id, SEL, id))objc_msgSend)(ws, sel_registerName("registerApplicationDictionary:"), reg);
	say("DADA_GB6: registerApplicationDictionary(%s) -> %d (data=%s)\n",
	    GB5_BUNDLE_ID, (int)ok, [dataPath UTF8String]);
	return ok;
}

int
main(void)
{
	@autoreleasepool {
		struct stat st;
		bool installed = (stat(GB5_MARKER, &st) == 0 && stat(GB5_APP_DIR "/Info.plist", &st) == 0);
		bool ok = true;
		if (!installed) {
			ok = download_and_extract();
		} else {
			say("DADA_GB6: bundle already present, verifying registration\n");
		}
		if (ok) {
			ok = register_geekbench();
		}
		if (ok && !installed) {
			int fd = open(GB5_MARKER, O_WRONLY | O_CREAT | O_TRUNC, 0644);
			if (fd >= 0) {
				(void)write(fd, "ok\n", 3);
				close(fd);
			}
			int sfd = open("/private/var/tmp/.dada_need_var_save", O_WRONLY | O_CREAT | O_TRUNC, 0644);
			if (sfd >= 0) {
				close(sfd);
			}
		}
		sync();
		say("DADA_GB6: synced native HFSX /private/var\n");
		return ok ? 0 : 1;
	}
}
