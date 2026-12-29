/* V98d. Only publish counts and references to known, preinstalled 23G90
 * apps. A reference is not proof an application is blocking migration. */
#include <dirent.h>
static const char *const ix_apps[] = {
	"AppStore","Bridge","DocumentsApp","EmojiPoster","Fitness","GenerativePlaygroundApp",
	"GradientPoster","Health","Home","Magnifier","Maps","MobileAddressBook","MobileSMS",
	"MobileStore","Music","NanoUniverse.AegirProxyApp","Passbook","Passwords",
	"Posters.KaleidoscopePosterApp","Posters.UnityPosterApp","Posters.WeatherPosterApp",
	"Preview","PridePoster","Translate","VoiceMemos","calculator","camera","compass",
	"facetime","findmy","freeform","games","iBooks","journal","measure","mobilecal",
	"mobilemail","mobilenotes","mobilesafari","mobileslideshow","mobiletimer","news",
	"podcasts","reminders","shortcuts","stocks","tips","tv","visionproapp","weather"
};
#define IX_APPS (sizeof(ix_apps) / sizeof(ix_apps[0]))

static void
ix_match(const char *name, uint64_t *mask)
{
	if (strncmp(name, "com.apple.", 10))
		return;
	for (unsigned i = 0; i < IX_APPS; i++)
		if (!strcmp(name + 10, ix_apps[i]))
			*mask |= UINT64_C(1) << i;
}

static int
ix_entries(int root, const char *child, uint64_t *mask)
{
	int fd = openat(root, child, O_RDONLY | O_DIRECTORY | O_CLOEXEC | O_NOFOLLOW);
	if (fd < 0)
		return -errno;
	DIR *dir = fdopendir(fd);
	if (!dir) {
		int err = errno;
		close(fd);
		return -err;
	}
	int n = 0;
	while (n < 512) {
		errno = 0;
		struct dirent *entry = readdir(dir);
		if (!entry) {
			if (errno)
				n = -errno;
			break;
		}
		if (entry->d_name[0] != '.') {
			n++;
			ix_match(entry->d_name, mask);
		}
	}
	closedir(dir);
	return n;
}

struct ix_scan { uint64_t mask; int budget, depth; };
static void ix_visit(CFTypeRef value, struct ix_scan *scan);

static void
ix_pair(const void *key, const void *value, void *ctx)
{
	ix_visit(key, ctx);
	ix_visit(value, ctx);
}

static void
ix_visit(CFTypeRef value, struct ix_scan *scan)
{
	if (!value || scan->depth >= 8 || scan->budget <= 0)
		return;
	scan->budget--;
	scan->depth++;
	CFTypeID type = CFGetTypeID(value);
	if (type == CFStringGetTypeID()) {
		char buf[96];
		if (CFStringGetCString(value, buf, sizeof(buf), kCFStringEncodingUTF8))
			ix_match(buf, &scan->mask);
	} else if (type == CFDictionaryGetTypeID()) {
		CFDictionaryApplyFunction(value, ix_pair, scan);
	} else if (type == CFArrayGetTypeID()) {
		CFIndex n = CFArrayGetCount(value);
		for (CFIndex i = 0; i < n && scan->budget; i++)
			ix_visit(CFArrayGetValueAtIndex(value, i), scan);
	}
	scan->depth--;
}

static void
ix_observe(void)
{
	static const char *const paths[] = {
	    "/private/var/containers/Shared/SystemGroup/systemgroup.com.apple.installcoordinationd/Library/InstallCoordination",
	    "/private/var/InstallCoordination", "/private/var/mobile/Library/InstallCoordination" };
	static UInt8 bytes[65536];
	for (int i = 0; i < 3; i++) {
		int root = open(paths[i], O_RDONLY | O_DIRECTORY | O_CLOEXEC | O_NOFOLLOW_ANY);
		if (root < 0) {
			say("redwood: IX root=%d errno=%d\n", i, errno);
			continue;
		}
		struct ix_scan scan = { .budget = 4096 };
		int jobs = ix_entries(root, "Coordinators", &scan.mask);
		int promises = ix_entries(root, "DataPromises", &scan.mask);
		int fd = openat(root, "PendingWork.plist", O_RDONLY | O_CLOEXEC | O_NOFOLLOW | O_NONBLOCK);
		int status = fd < 0 ? -errno : 0;
		struct stat st;
		long long mt = -1;
		if (fd >= 0) {
			if (!fstat(fd, &st) && S_ISREG(st.st_mode) && st.st_size > 0 && st.st_size <= sizeof(bytes)) {
				mt = st.st_mtimespec.tv_sec;
				if (read(fd, bytes, st.st_size) == st.st_size) {
					CFDataRef data = CFDataCreate(NULL, bytes, st.st_size);
					CFPropertyListRef p = data ? CFPropertyListCreateWithData(NULL, data, kCFPropertyListImmutable, NULL, NULL) : NULL;
					if (p) {
						ix_visit(p, &scan);
						status = 1;
						CFRelease(p);
					}
					if (data)
						CFRelease(data);
				}
			}
			close(fd);
		}
		close(root);
		say("redwood: IX root=%d jobs=%d promises=%d pending=%d mtime=%lld refs=%llx\n",
		    i, jobs, promises, status, mt, (unsigned long long)scan.mask);
		for (unsigned j = 0; j < IX_APPS; j++)
			if (scan.mask & (UINT64_C(1) << j))
				say("redwood: IX root=%d reference=com.apple.%s\n", i, ix_apps[j]);
	}
}
