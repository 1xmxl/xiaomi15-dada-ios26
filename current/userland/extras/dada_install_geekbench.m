/*
 * dada-install-geekbench: downloads work/v37/geekbench5.tar over the PC hotspot (192.168.137.1:18899),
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

#define GB5_BUNDLE_ID   "store.ipa.geekbench5"
#define GB5_UUID        "GB500000-5440-4000-8000-000000005440"
#define GB5_CONT_DIR    "/private/var/containers/Bundle/Application/" GB5_UUID
#define GB5_APP_DIR     GB5_CONT_DIR "/Geekbench 5.app"
#define GB5_MARKER      "/private/var/db/.dada_gb5_v1"
#define HOST_IP         "192.168.137.1"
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
	for (int attempt = 1; attempt <= 20; attempt++) {
		int s = socket(AF_INET, SOCK_STREAM, 0);
		if (s < 0) return -1;
		struct timeval tv = { .tv_sec = 5, .tv_usec = 0 };
		setsockopt(s, SOL_SOCKET, SO_RCVTIMEO, &tv, sizeof(tv));
		setsockopt(s, SOL_SOCKET, SO_SNDTIMEO, &tv, sizeof(tv));
		struct sockaddr_in sa;
		memset(&sa, 0, sizeof(sa));
		sa.sin_family = AF_INET;
		sa.sin_port = htons(HOST_PORT);
		inet_pton(AF_INET, HOST_IP, &sa.sin_addr);
		if (connect(s, (struct sockaddr *)&sa, sizeof(sa)) == 0) {
			struct timeval tv2 = { .tv_sec = 30, .tv_usec = 0 };
			setsockopt(s, SOL_SOCKET, SO_RCVTIMEO, &tv2, sizeof(tv2));
			return s;
		}
		close(s);
		if (attempt == 1 || attempt % 5 == 0) {
			say("DADA_GB5: waiting for host %s:%d (attempt %d, errno %d)\n", HOST_IP, HOST_PORT, attempt, errno);
		}
		sleep(3);
	}
	return -1;
}

static bool
download_and_extract(void)
{
	int s = connect_host();
	if (s < 0) {
		say("DADA_GB5: could not connect to %s:%d\n", HOST_IP, HOST_PORT);
		return false;
	}
	const char *req = "GET /geekbench5.tar HTTP/1.0\r\nHost: " HOST_IP "\r\n\r\n";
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
		say("DADA_GB5: bad HTTP header: %.80s\n", hdr);
		close(s);
		return false;
	}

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
				say("DADA_GB5: open %s failed: %s\n", dst, strerror(errno));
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
					say("DADA_GB5: truncated stream on %s\n", fullrel);
					return false;
				}
				if (write(fd, io, chunk) != (ssize_t)chunk) {
					close(fd);
					free(io);
					close(s);
					say("DADA_GB5: write error on %s: %s\n", dst, strerror(errno));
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
	(void)chmod(GB5_APP_DIR "/Geekbench 5", 0755);
	say("DADA_GB5: extracted %u files (%llu bytes) into %s\n", files, (unsigned long long)total_bytes, GB5_APP_DIR);
	return files > 0;
}

static bool
register_geekbench(void)
{
	/* Write bundle container metadata plist */
	NSDictionary *meta = @{
		@"MCMMetadataContentClass": @1,
		@"MCMMetadataIdentifier": @GB5_BUNDLE_ID,
		@"MCMMetadataUUID": @GB5_UUID,
		@"MCMMetadataVersion": @2,
	};
	NSString *metaPath = @GB5_CONT_DIR "/.com.apple.mobile_container_manager.metadata.plist";
	[meta writeToFile:metaPath atomically:YES];
	chown([metaPath UTF8String], 33, 33);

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
			say("DADA_GB5: MCMAppDataContainer err: %s\n", err ? [[err localizedDescription] UTF8String] : "nil");
		}
	}
	if (dataPath == nil) {
		dataPath = @"/private/var/mobile/Containers/Data/Application/GB5DATA0-5440-4000-8000-000000005440";
		mkdir_p([dataPath UTF8String], 0755);
		mkdir_p([[dataPath stringByAppendingPathComponent:@"Documents"] UTF8String], 0755);
		mkdir_p([[dataPath stringByAppendingPathComponent:@"Library/Caches"] UTF8String], 0755);
		mkdir_p([[dataPath stringByAppendingPathComponent:@"Library/Preferences"] UTF8String], 0755);
		mkdir_p([[dataPath stringByAppendingPathComponent:@"tmp"] UTF8String], 0755);
		chown([dataPath UTF8String], 501, 501);
	}

	Class lsCls = NSClassFromString(@"LSApplicationWorkspace");
	if (lsCls == Nil) {
		(void)dlopen("/System/Library/Frameworks/CoreServices.framework/CoreServices", RTLD_NOW);
		lsCls = NSClassFromString(@"LSApplicationWorkspace");
	}
	id ws = lsCls ? ((id (*)(id, SEL))objc_msgSend)(lsCls, sel_registerName("defaultWorkspace")) : nil;
	if (ws == nil) {
		say("DADA_GB5: LSApplicationWorkspace unavailable\n");
		return false;
	}

	NSDictionary *reg = @{
		@"ApplicationType": @"User",
		@"BundleNameIsLocalized": @NO,
		@"CFBundleIdentifier": @GB5_BUNDLE_ID,
		@"CodeInfoIdentifier": @GB5_BUNDLE_ID,
		@"Container": dataPath,
		@"HasAppGroupContainers": @NO,
		@"HasSystemGroupContainers": @NO,
		@"IsContainerized": @YES,
		@"Path": @GB5_APP_DIR,
		@"SignerIdentity": @"Apple iPhone OS Application Signing",
	};
	BOOL ok = ((BOOL (*)(id, SEL, id))objc_msgSend)(ws, sel_registerName("registerApplicationDictionary:"), reg);
	say("DADA_GB5: registerApplicationDictionary(%s) -> %d (data=%s)\n",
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
			say("DADA_GB5: bundle already present, verifying registration\n");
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
		/* If either photo import or Geekbench install wrote new state, flush to /dev/rufs_var now. */
		if (stat("/private/var/tmp/.dada_need_var_save", &st) == 0) {
			unlink("/private/var/tmp/.dada_need_var_save");
			say("DADA_GB5: persisting /private/var via /redwood/bin/var_store save\n");
			pid_t pid = fork();
			if (pid == 0) {
				char *argv[] = { (char *)"/redwood/bin/var_store", (char *)"save", NULL };
				execv("/redwood/bin/var_store", argv);
				_exit(127);
			} else if (pid > 0) {
				int status = 0;
				(void)waitpid(pid, &status, 0);
				say("DADA_GB5: var_store save exited status=0x%x\n", status);
			}
		}
		return ok ? 0 : 1;
	}
}
