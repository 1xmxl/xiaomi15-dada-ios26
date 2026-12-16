/*
 * The data volume of iOS between two boots: /private/var packed into the phone's flash and
 * unpacked out of it again.
 *
 * /private/var is a memory filesystem (bsd/miscfs/ramfs), mounted empty by init at every boot and
 * given the directories of the template iOS ships with (ios165/mkvarskel.py), so nothing iOS keeps
 * there outlives the boot that wrote it: no home screen layout, no application data, no baked
 * wallpaper. The kernel's APFS driver reads and does not write, and writing APFS is not the point
 * here -- what is needed is that the bytes come back. So the tree is packed into a plain archive
 * and the archive is written into the one place on the phone's flash this port owns and nothing of
 * it uses: the partition darwin, past the iOS volume and both cryptexes. The kernel takes those
 * writes on /dev/rufs_darwin alone and refuses anything else (bsd/dev/redwood_ufs.c, ufs_write=1).
 *
 *   var_store save          pack /private/var into the store
 *   var_store load          unpack the newest good store into /private/var (init, at boot)
 *   var_store watch [SECS]  stay and save by itself: when the kernel says the run is ending, and
 *                           every SECS seconds besides (a launchd job of ours does this)
 *   var_store show          what the store holds, both slots
 *   var_store erase         forget both slots (the next boot starts empty again)
 *   var_store stamp PATH    write a line into PATH saying when: a marker for a run
 *   var_store bootok        tell the loader's boot guard that this generation came up
 *
 * Nobody has to remember to save. `watch` registers with the kernel (kern.redwood.var_save), and
 * on the orderly way back to the loader -- the run's time up, or "xl stop" -- the kernel asks it
 * for the volume and waits, bounded, before it goes (bsd/dev/redwood_ufs.c,
 * redwood_var_save_on_return). A save every SECS seconds is there as well but is not the default:
 * one costs seconds of the run and a hundred-odd megabytes of flash, and while it runs the
 * storage is read through the loader rather than through this kernel's own driver.
 *
 * One saver at a time: a write to the store is refused unless the writer holds the claim
 * (kern.redwood.var_busy), so two of them cannot interleave into one slot. Even if they did, the
 * slot being written is never the one holding the newest good archive, and a header is written
 * last and over a zeroed one -- so the worst an interrupted or doubled save can do is lose itself.
 *
 * Two slots, written in turn: the one not holding the newest good archive is the one written, its
 * header first zeroed, the archive next, the header last. So a save that does not finish -- the
 * phone reset in the middle of it -- loses nothing: the other slot still holds the archive from
 * before, and `load` takes the newest slot whose header and contents both check out.
 *
 * `load` reads the archive twice: once to see that its checksum is the one in the header, and only
 * then to make files. A store that was torn or is half a different archive therefore leaves
 * /private/var as init made it rather than half filled.
 *
 * The boot guard (xnuloader/flashboot.c in hakios-xnu-kernel): the loader counts every start of a boot
 * bundle in a block of darwin's boot area and gives up on a generation that was started three times
 * without coming up. `bootok` is the "came up": the watcher says it once the run has lasted
 * BOOTOK_AFTER seconds, so a kernel or a userland that dies early is rolled back by itself.
 *
 * What is left out: sockets and devices, which the daemons of a new boot make for themselves, and
 * the directories in SKIP below, which hold what only this boot can mean (its runtime sockets, its
 * swap, its logs) or what is grafted from a read-only image at every boot anyway.
 */
#include "mini.h"

#define BLOCK           4096
#define BUFFER          (4u << 20)              /* the loader's own buffer: one request a write */
#define STORE_AT        0x100000LL            /* darwin's block 2097152: past the cryptexes, with room to spare */
#define SLOT_BYTES      0x400000000LL            /* 2 GiB a slot, two slots */
#define SLOTS           2
#define DEVICE          "/dev/rufs_var"
#define STATE_AT        0x10000LL            /* darwin's block 2091520: the boot state (common/flash/bundlefmt.py) */
#define BOOTOK_AFTER    60                      /* seconds of a run that make it a good start */
#define WATCH_DEFAULT   600                     /* seconds between background saves (matches nx789j; avoids 7s UFS stalls) */
#define WATCH_MIN       600                     /* floor so DSU plist's 45s arg does not rewrite 1.1+ GB every minute */
#define ROOT            "/private/var"
#define MAX_PATH        1024
#define MAX_DEPTH       32
#define MAX_XATTR       (256u << 10)            /* one attribute's value; iOS keeps small ones */
#define XPACK           (512u << 10)            /* all the attributes of one file, packed */
#define LINKS           8192                    /* names remembered for hard links */
#define LINK_PATH       256
/*
 * The file flags put back: omit UF_IMMUTABLE (0x2u) so restored ramfs directories never block
 * daemon writes (e.g. installcoordinationd), and omit UF_COMPRESSED / superuser-only flags.
 */
#define FLAGS_KEPT      (0x1u | 0x4u | 0x8u | 0x8000u)          /* nodump, opaque, append, hidden */

/* the directories whose contents are not kept (the directory itself is) */
static const char *const SKIP[] = {
	"tmp",                  /* its name says it */
	"run",                  /* runtime sockets and pid files: this boot's, not the last one's */
	"vm",                   /* the compressor's swap */
	"log", "logs",          /* what the last boot said */
	"db/diagnostics", "db/uuidtext",        /* logd's archive: tens of MB a boot, and remade */
	"mobile/Library/Logs",                  /* crash reports and transient logs */
	"mobile/Library/Caches/com.apple.dyld", /* regenerated dyld caches */
	"mobile/Library/Caches/GeoServices",    /* transient map tiles */
	"mobile/Library/Caches/com.apple.mobilesafari",          /* transient Safari HTTP/page caches */
	"mobile/Library/Caches/com.apple.WebKit.Networking",     /* transient WebKit network cache */
	"mobile/Library/Caches/com.apple.WebKit.WebContent",     /* transient WebKit JIT/page caches */
	"mobile/Library/Caches/com.apple.WebKit.GPU",            /* transient WebKit GPU caches */
	"mobile/Library/Caches/com.apple.Safari.SafeBrowsing",   /* re-fetched SafeBrowsing blobs */
	"mobile/Library/Caches/CloudKit",                        /* transient CloudKit caches */
	"mobile/Library/Caches/com.apple.spotlightknowledged",   /* transient Spotlight knowledge caches */
	"jb",                   /* the package prefix, grafted from the read-only image at every boot */
	NULL,
};

enum { ENT_DIR = 1, ENT_FILE = 2, ENT_SYMLINK = 3, ENT_HARDLINK = 4, ENT_DIRTIME = 5 };

#define HEAD_MAGIC      "RDWVAR\0"
#define HEAD_VERSION    1

struct head {
	char     magic[8];
	uint32_t version;
	uint32_t slot;
	uint64_t generation;            /* the newest good slot is the one with the highest */
	uint64_t bytes;                 /* the archive, without the padding to a whole block */
	uint64_t entries;
	uint64_t seconds;               /* when it was written */
	uint32_t crc;                   /* of those bytes */
	uint32_t head_crc;              /* of this structure with head_crc zero */
};

struct entry {
	uint32_t kind;
	uint32_t mode;                  /* permission bits */
	uint32_t uid, gid;
	uint32_t flags;                 /* st_flags */
	uint32_t pathlen;
	uint32_t nxattr;
	uint32_t mtime_nsec;
	int64_t  mtime_sec;
	uint64_t size;                  /* a file's contents, a link's target, a hard link's first name */
};

/* ---- the kernel's side of it: the boot-arg, the handshake, the claim ---- */

#define VAR_SAVE_NONE   0
#define VAR_SAVE_IDLE   1
#define VAR_SAVE_WANTED 2
#define VAR_SAVE_DONE   3

/* Is NAME=VALUE among the kernel's arguments? (as init.c reads them) */
static int
boot_arg_is(const char *name, const char *value)
{
	static char args[2048];
	size_t len = sizeof(args) - 1, n = strlen(name), v = strlen(value);

	if (sysctlbyname("kern.bootargs", args, &len, NULL, 0) != 0) {
		return 0;
	}
	args[len < sizeof(args) ? len : sizeof(args) - 1] = 0;
	for (char *p = args; *p;) {
		while (*p == ' ') {
			p++;
		}
		if (strncmp(p, name, n) == 0 && p[n] == '=' && strncmp(p + n + 1, value, v) == 0 &&
		    (p[n + 1 + v] == 0 || p[n + 1 + v] == ' ')) {
			return 1;
		}
		while (*p && *p != ' ') {
			p++;
		}
	}
	return 0;
}

static long
parse_number(const char *text)
{
	long value = 0;

	for (; *text >= '0' && *text <= '9'; text++) {
		value = value * 10 + (*text - '0');
	}
	return value;
}

static int
sysctl_int(const char *name, int *value)
{
	size_t len = sizeof(*value);

	return sysctlbyname(name, value, &len, NULL, 0);
}

static int
sysctl_set_int(const char *name, int value)
{
	return sysctlbyname(name, NULL, NULL, &value, sizeof(value));
}

/* The claim on the store: nothing may be written without it, and only one program may hold it. */
static int
claim(void)
{
	if (sysctl_set_int("kern.redwood.var_busy", 1) != 0) {
		printf("var_store: the store is claimed by another saver (%s)\n", strerror(errno));
		return 0;
	}
	return 1;
}

static void
release(void)
{
	(void)sysctl_set_int("kern.redwood.var_busy", 0);
}

/* ---- checksum (the same one the loader reads a write back with) ---- */

static uint32_t crc_table[256];

static void
crc_init(void)
{
	for (uint32_t i = 0; i < 256; i++) {
		uint32_t c = i;

		for (int k = 0; k < 8; k++) {
			c = (c >> 1) ^ (0xedb88320u & (0u - (c & 1)));
		}
		crc_table[i] = c;
	}
}

static uint32_t
crc_add(uint32_t c, const void *p, uint64_t n)
{
	const uint8_t *b = p;

	for (uint64_t i = 0; i < n; i++) {
		c = crc_table[(c ^ b[i]) & 0xff] ^ (c >> 8);
	}
	return c;
}

static uint32_t
head_checksum(const struct head *h)
{
	struct head copy = *h;

	copy.head_crc = 0;
	return crc_add(0xffffffffu, &copy, sizeof(copy)) ^ 0xffffffffu;
}

/* ---- the store, as a stream of bytes in one slot ---- */

static int fd = -1;
static uint8_t *buffer;
static uint8_t *already;                /* what the slot holds there now, to not write it again */
static uint64_t skipped_blocks, written_blocks;
static uint64_t buffered;               /* bytes in the buffer: to be written, or still to be read */
static uint64_t taken;                  /* of those, already read out (load) */
static off_t at;                        /* where in the device the buffer begins */
static uint64_t stream_bytes;           /* the archive's own bytes so far */
static uint64_t stream_left;            /* bytes of the archive still to come (load) */
static off_t stream_limit;              /* the end of the slot: nothing is read or written past it */
static uint32_t stream_crc;
static uint64_t entries;

static off_t
slot_at(int slot)
{
	return STORE_AT + (off_t)slot * SLOT_BYTES;
}

static int
device_write(off_t where, const void *data, uint64_t n)
{
	const uint8_t *p = data;

	while (n > 0) {
		ssize_t wrote = pwrite(fd, p, (size_t)n, where);

		if (wrote <= 0) {
			printf("var_store: writing %llu bytes at %lld: %s\n", (unsigned long long)n,
			    (long long)where, strerror(errno));
			return 0;
		}
		p += wrote;
		where += wrote;
		n -= (uint64_t)wrote;
	}
	return 1;
}

static int
device_read(off_t where, void *data, uint64_t n)
{
	uint8_t *p = data;

	while (n > 0) {
		ssize_t got = pread(fd, p, (size_t)n, where);

		if (got <= 0) {
			printf("var_store: reading %llu bytes at %lld: %s\n", (unsigned long long)n,
			    (long long)where, strerror(errno));
			return 0;
		}
		p += got;
		where += got;
		n -= (uint64_t)got;
	}
	return 1;
}

/* ---- writing the archive out ---- */

static int
out_flush(int last)
{
	uint64_t n = buffered;

	if (n == 0) {
		return 1;
	}
	if (last) {
		/* whole blocks only: the tail is padded, and the header says where the archive ends */
		while (n % BLOCK != 0) {
			buffer[n++] = 0;
		}
	}
	if (at + (off_t)n > stream_limit) {
		printf("var_store: the archive does not fit in its slot: nothing more is written\n");
		return 0;
	}
	/*
	 * What is already there is read first, and if it is what we were about to write, it is not
	 * written. A volume that iOS has stopped touching packs to the very same bytes -- measured:
	 * two saves a minute apart came out with the same checksum -- and the slots hold alternate
	 * copies of it, so a save that changes nothing then costs reads and no writes at all. Reads
	 * of this storage are several times cheaper than writes, and flash wears by writing.
	 */
	if (already != NULL && device_read(at, already, n) && memcmp(already, buffer, (size_t)n) == 0) {
		skipped_blocks += n / BLOCK;
	} else if (!device_write(at, buffer, n)) {
		return 0;
	} else {
		written_blocks += n / BLOCK;
	}
	at += (off_t)n;
	buffered = 0;
	return 1;
}

static int
out(const void *data, uint64_t n)
{
	const uint8_t *p = data;

	stream_crc = crc_add(stream_crc, data, n);
	stream_bytes += n;
	while (n > 0) {
		uint64_t room = BUFFER - buffered;

		if (room == 0) {
			if (!out_flush(0)) {
				return 0;
			}
			continue;
		}
		if (room > n) {
			room = n;
		}
		memcpy(buffer + buffered, p, (size_t)room);
		buffered += room;
		p += room;
		n -= room;
	}
	return 1;
}

static int
out_pad(void)
{
	static const uint8_t zero[8] = { 0 };
	uint64_t over = stream_bytes % 8;

	return over == 0 ? 1 : out(zero, 8 - over);
}

/* ---- reading the archive in ---- */

static int
in(void *data, uint64_t n)
{
	uint8_t *p = data;

	if (n > stream_left) {
		printf("var_store: the archive ends in the middle of an entry\n");
		return 0;
	}
	stream_left -= n;
	stream_bytes += n;
	while (n > 0) {
		uint64_t have = buffered - taken;

		if (have == 0) {
			uint64_t want = BUFFER;

			if (at + (off_t)want > stream_limit) {
				want = (uint64_t)(stream_limit - at);
			}
			if (want == 0 || !device_read(at, buffer, want)) {
				return 0;
			}
			at += (off_t)want;
			buffered = want;
			taken = 0;
			continue;
		}
		if (have > n) {
			have = n;
		}
		if (p != NULL) {
			memcpy(p, buffer + taken, (size_t)have);
			p += have;
		}
		stream_crc = crc_add(stream_crc, buffer + taken, have);
		taken += have;
		n -= have;
	}
	return 1;
}

/* n bytes of the archive passed over, their checksum counted in */
static int
in_skip(uint64_t n)
{
	uint8_t waste[512];

	while (n > 0) {
		uint64_t piece = n > sizeof(waste) ? sizeof(waste) : n;

		if (!in(waste, piece)) {
			return 0;
		}
		n -= piece;
	}
	return 1;
}

static int
in_pad(void)
{
	uint64_t over = stream_bytes % 8;

	return over == 0 ? 1 : in_skip(8 - over);
}

static void
stream_start(int slot, uint64_t bytes)
{
	at = slot_at(slot) + BLOCK;
	stream_limit = slot_at(slot) + SLOT_BYTES;
	buffered = taken = 0;
	stream_bytes = 0;
	stream_left = bytes;
	stream_crc = 0xffffffffu;
}

/* ---- the slots ---- */

/* The slot's header, if it is one of ours and says of itself what it should. */
static int
read_head(int slot, struct head *into)
{
	static uint8_t block[BLOCK];
	struct head *h = (struct head *)block;

	if (!device_read(slot_at(slot), block, BLOCK)) {
		return 0;
	}
	if (memcmp(h->magic, HEAD_MAGIC, sizeof(h->magic)) != 0 || h->version != HEAD_VERSION ||
	    h->slot != (uint32_t)slot || h->bytes > (uint64_t)SLOT_BYTES - BLOCK ||
	    h->head_crc != head_checksum(h)) {
		return 0;
	}
	*into = *h;
	return 1;
}

/* The newest slot whose header checks out, or -1. */
static int
newest(struct head *out_head)
{
	int best = -1;

	for (int slot = 0; slot < SLOTS; slot++) {
		struct head h;

		if (!read_head(slot, &h)) {
			continue;
		}
		if (best < 0 || h.generation > out_head->generation) {
			best = slot;
			*out_head = h;
		}
	}
	return best;
}

/* ---- packing ---- */

/*
 * How much of this save is new since the last one: an entry whose time of writing is later than
 * the second the previous generation was saved at. It costs nothing to count -- the walk has every
 * entry's time in hand anyway -- and it is what says whether saving only the difference would be
 * worth building, or whether iOS rewrites the volume faster than any such thing could help.
 */
static uint64_t last_saved_at, changed_entries, changed_bytes;

static char path[MAX_PATH];               /* the whole path, under ROOT */
static struct { uint64_t ino; char path[LINK_PATH]; } *links;
static uint64_t skipped_kinds, skipped_big;
static uint64_t icon_files, icon_bytes, icon_failures, icon_logged;

static int
is_icon_cache_path(const char *relative)
{
	static const char *const components[] = {
		"com.apple.iconservices",
		"com.apple.iconservicesagent",
		"systemgroup.com.apple.lsd.iconscache",
		"com.apple.IconsCache",
		"store.index",
	};
	size_t rlen = strlen(relative);

	if (rlen >= 7 && memcmp(relative + rlen - 7, ".isdata", 7) == 0) {
		return 1;
	}
	for (const char *p = relative; *p != 0; p++) {
		if (p != relative && p[-1] != '/') {
			continue;
		}
		for (size_t i = 0; i < sizeof(components) / sizeof(components[0]); i++) {
			size_t n = strlen(components[i]);
			if (strncmp(p, components[i], n) == 0 &&
			    (p[n] == 0 || p[n] == '.' || p[n] == '/')) {
				return 1;
			}
		}
	}
	return 0;
}

static void
log_icon_cache_file(const char *verb, const char *relative, uint64_t size, uint32_t uid, uint32_t gid, uint32_t mode)
{
	if (icon_logged < 12) {
		printf("var_store: icon %s: %s (%llu B uid=%u gid=%u mode=0x%x)\n", verb, relative,
		    (unsigned long long)size, uid, gid, mode);
		icon_logged++;
	}
}

static void
report_icon_cache(const char *verb)
{
	printf("var_store: icon cache %s: %llu files, %llu bytes, %llu failures\n",
	    verb, (unsigned long long)icon_files, (unsigned long long)icon_bytes,
	    (unsigned long long)icon_failures);
}

static int
is_skipped(const char *relative)
{
	for (int i = 0; SKIP[i] != NULL; i++) {
		if (strcmp(relative, SKIP[i]) == 0) {
			return 1;
		}
	}
	return 0;
}

/* The name this inode was first met under, if it has one; otherwise this one is remembered. */
static const char *
link_name(uint64_t ino, const char *relative)
{
	uint64_t slot = (ino * 2654435761u) % LINKS;

	for (uint64_t tries = 0; tries < LINKS; tries++, slot = (slot + 1) % LINKS) {
		if (links[slot].ino == ino) {
			return links[slot].path;
		}
		if (links[slot].ino == 0) {
			if (strlen(relative) < LINK_PATH) {
				links[slot].ino = ino;
				strcpy(links[slot].path, relative);
			}
			return NULL;
		}
	}
	return NULL;                    /* the table is full: this one is written out whole */
}

/*
 * The extended attributes of path -- iOS keeps container metadata and much else in them -- packed
 * into a buffer of their own, because the entry's head says how many there are and has to go out
 * before them. One that does not fit is left out and counted.
 */
static uint8_t xpack[XPACK];

static uint64_t
pack_xattrs(uint32_t *count)
{
	static char names[16384];
	static uint8_t value[MAX_XATTR];
	ssize_t n = listxattr(path, names, sizeof(names), XATTR_NOFOLLOW);
	uint64_t used = 0;

	*count = 0;
	if (n <= 0) {
		return 0;
	}
	for (ssize_t i = 0; i < n && i < (ssize_t)sizeof(names); i += (ssize_t)strlen(names + i) + 1) {
		uint32_t namelen = (uint32_t)strlen(names + i), vlen;
		ssize_t size = getxattr(path, names + i, value, sizeof(value), 0, XATTR_NOFOLLOW);

		if (size < 0) {
			continue;
		}
		vlen = (uint32_t)size;
		if (used + 8 + namelen + vlen > XPACK) {
			skipped_big++;
			continue;
		}
		memcpy(xpack + used, &namelen, sizeof(namelen));
		memcpy(xpack + used + 4, &vlen, sizeof(vlen));
		memcpy(xpack + used + 8, names + i, namelen);
		memcpy(xpack + used + 8 + namelen, value, vlen);
		used += 8 + namelen + vlen;
		(*count)++;
	}
	return used;
}

/* One entry: its head, its name, its extended attributes, its contents. */
static int
pack_one(const char *relative, const struct stat *st)
{
	struct entry e;
	static char target[MAX_PATH];
	const char *first;
	uint32_t kind = 0;
	uint64_t size = 0;
	const void *tail = NULL;
	int in_fd = -1, icon_cache = 0;

	switch (st->st_mode & S_IFMT) {
	case S_IFDIR:
		kind = ENT_DIR;
		break;
	case S_IFLNK: {
		ssize_t n = readlink(path, target, sizeof(target));

		if (n <= 0) {
			return 1;
		}
		kind = ENT_SYMLINK;
		size = (uint64_t)n;
		tail = target;
		break;
	}
	case S_IFREG:
		kind = ENT_FILE;
		size = (uint64_t)st->st_size;
		if (st->st_nlink > 1) {
			first = link_name(st->st_ino, relative);
			if (first != NULL) {
				kind = ENT_HARDLINK;
				size = strlen(first);
				tail = first;
				break;
			}
		}
		icon_cache = is_icon_cache_path(relative);
		in_fd = open(path, O_RDONLY, 0);
		if (in_fd < 0) {
			icon_failures += icon_cache;
			return 1;       /* gone, or not ours to read: it is not in the archive */
		}
		break;
	default:
		skipped_kinds++;        /* a socket, a fifo, a device: a new boot makes its own */
		return 1;
	}

	memset(&e, 0, sizeof(e));
	e.kind = kind;
	e.mode = st->st_mode & 07777;
	e.uid = st->st_uid;
	e.gid = st->st_gid;
	e.flags = st->st_flags & FLAGS_KEPT;
	e.pathlen = (uint32_t)strlen(relative);
	e.mtime_sec = st->st_mtimespec.tv_sec;
	e.mtime_nsec = (uint32_t)st->st_mtimespec.tv_nsec;
	e.size = size;
	if (last_saved_at != 0 && (uint64_t)st->st_mtimespec.tv_sec > last_saved_at) {
		changed_entries++;
		changed_bytes += size;
	}
	{
		uint64_t xlen = pack_xattrs(&e.nxattr);

		if (!out(&e, sizeof(e)) || !out(relative, e.pathlen) || !out(xpack, xlen)) {
			if (in_fd >= 0) {
				close(in_fd);
			}
			return 0;
		}
	}
	if (tail != NULL && !out(tail, size)) {
		if (in_fd >= 0) {
			close(in_fd);
		}
		return 0;
	}
	if (in_fd >= 0) {
		static uint8_t piece[256 * 1024];
		uint64_t left = size;
		int read_failed = 0;

		while (left > 0) {
			uint64_t want = left > sizeof(piece) ? sizeof(piece) : left;
			ssize_t got = read(in_fd, piece, (size_t)want);

			if (got <= 0) {
				read_failed = 1;
				/* the file shrank under us: the rest is zeros, so the archive stays whole */
				memset(piece, 0, (size_t)want);
				got = (ssize_t)want;
			}
			if (!out(piece, (uint64_t)got)) {
				close(in_fd);
				return 0;
			}
			left -= (uint64_t)got;
		}
		close(in_fd);
		if (icon_cache) {
			icon_files++;
			icon_bytes += size;
			icon_failures += read_failed;
			log_icon_cache_file("save", relative, size, e.uid, e.gid, e.mode);
		}
	}
	if (!out_pad()) {
		return 0;
	}
	entries++;
	return 1;
}

/* The directory's own times once more, after its contents: making them moved them. */
static int
pack_dirtime(const char *relative, const struct stat *st)
{
	struct entry e;

	memset(&e, 0, sizeof(e));
	e.kind = ENT_DIRTIME;
	e.flags = st->st_flags & FLAGS_KEPT;
	e.pathlen = (uint32_t)strlen(relative);
	e.mtime_sec = st->st_mtimespec.tv_sec;
	e.mtime_nsec = (uint32_t)st->st_mtimespec.tv_nsec;
	if (!out(&e, sizeof(e)) || !out(relative, e.pathlen) || !out_pad()) {
		return 0;
	}
	entries++;
	return 1;
}

/*
 * The names of one directory, gathered and sorted. The archive is meant to come out the same
 * bytes for the same tree: the order getdirentries gives shifts as a directory is written to, and
 * then every byte after it in the archive moves, which is the difference between a save that
 * writes nothing into the flash and one that writes all of itself. Both arenas are used as stacks
 * -- a level marks them on the way in and gives them back on the way out.
 */
#define NAME_ARENA      (2u << 20)
#define NAME_MAX_NAMES  65536

static char name_arena[NAME_ARENA];
static uint32_t name_at[NAME_MAX_NAMES];
static uint64_t arena_used, names_used, unsorted_dirs;

static void
sort_names(uint32_t *at, uint64_t n)
{
	/* insertion sort: a directory holds tens of names, and this keeps the program small */
	for (uint64_t i = 1; i < n; i++) {
		uint32_t v = at[i];
		uint64_t j = i;

		while (j > 0 && strcmp(name_arena + at[j - 1], name_arena + v) > 0) {
			at[j] = at[j - 1];
			j--;
		}
		at[j] = v;
	}
}

/* Every name in the open directory into the arena, sorted. Returns the count, or -1 if it did not fit. */
static long
gather_names(int dir_fd, char *buf, size_t bufsize, uint64_t mark_a, uint64_t mark_n)
{
	off_t position = 0;
	ssize_t n;

	while ((n = getdirentries(dir_fd, buf, bufsize, &position)) > 0) {
		for (ssize_t i = 0; i < n;) {
			struct dirent *d = (struct dirent *)(buf + i);
			const char *name = d->d_name;
			size_t len = strlen(name);

			i += d->d_reclen;
			if (strcmp(name, ".") == 0 || strcmp(name, "..") == 0) {
				continue;
			}
			if (arena_used + len + 1 > NAME_ARENA || names_used >= NAME_MAX_NAMES) {
				arena_used = mark_a;
				names_used = mark_n;
				return -1;
			}
			name_at[names_used++] = (uint32_t)arena_used;
			strcpy(name_arena + arena_used, name);
			arena_used += len + 1;
		}
	}
	sort_names(name_at + mark_n, names_used - mark_n);
	return (long)(names_used - mark_n);
}

/* relative: the path under ROOT, "" for ROOT itself. path holds the whole of it. */
static int
pack_tree(const char *relative)
{
	static char dirbuf[MAX_DEPTH][4096];    /* one read buffer a level */
	static int depth;
	struct stat st;
	size_t base = strlen(path), rbase = strlen(relative);
	int dir_fd, ok = 1;

	if (lstat(path, &st) != 0) {
		return 1;
	}
	if (relative[0] != 0 && !pack_one(relative, &st)) {
		return 0;
	}
	if ((st.st_mode & S_IFMT) != S_IFDIR || (relative[0] != 0 && is_skipped(relative))) {
		return 1;
	}
	if (depth >= MAX_DEPTH) {
		printf("var_store: %s: deeper than this program walks\n", path);
		return 1;
	}
	if ((dir_fd = open(path, O_RDONLY | O_DIRECTORY, 0)) < 0) {
		return 1;
	}
	depth++;
	{
		uint64_t mark_a = arena_used, mark_n = names_used;
		long count = gather_names(dir_fd, dirbuf[depth - 1], sizeof(dirbuf[0]), mark_a, mark_n);

		if (count < 0) {
			/* more names than the arena holds: this one goes in whatever order it is given */
			unsorted_dirs++;
		}
		for (long k = 0; ok && k < count; k++) {
			const char *name = name_arena + name_at[mark_n + k];
			char child[MAX_PATH];           /* the caller's while this one recurses: not static */

			if (base + 1 + strlen(name) >= MAX_PATH || rbase + 1 + strlen(name) >= MAX_PATH) {
				printf("var_store: %s/%s: the path is too long\n", path, name);
				continue;
			}
			path[base] = '/';
			strcpy(path + base + 1, name);
			if (rbase > 0) {
				memcpy(child, relative, rbase);
				child[rbase] = '/';
				strcpy(child + rbase + 1, name);
			} else {
				strcpy(child, name);
			}
			ok = pack_tree(child);
			path[base] = 0;
		}
		arena_used = mark_a;
		names_used = mark_n;
	}
	depth--;
	close(dir_fd);
	if (ok && relative[0] != 0 && lstat(path, &st) == 0) {
		ok = pack_dirtime(relative, &st);
	}
	return ok;
}

static int
save(void)
{
	struct head old, h;
	int slot, best;
	static uint8_t block[BLOCK];

	memset(&old, 0, sizeof(old));
	best = newest(&old);
	slot = best < 0 ? 0 : (best + 1) % SLOTS;
	printf("var_store: saving into slot %d (slot %d holds generation %llu)\n", slot, best,
	    best < 0 ? 0ULL : (unsigned long long)old.generation);

	/* the slot's header first, so that a save cut short cannot leave an old header over a new archive */
	memset(block, 0, sizeof(block));
	if (!device_write(slot_at(slot), block, BLOCK)) {
		return 0;
	}
	stream_start(slot, 0);
	entries = 0;
	last_saved_at = best < 0 ? 0 : old.seconds;
	changed_entries = changed_bytes = 0;
	skipped_blocks = written_blocks = 0;
	arena_used = names_used = unsorted_dirs = 0;
	/* a watcher saves more than once: nothing of the save before is carried into this one */
	memset(links, 0, LINKS * sizeof(*links));
	skipped_kinds = skipped_big = 0;
	icon_files = icon_bytes = icon_failures = icon_logged = 0;
	strcpy(path, ROOT);
	if (!pack_tree("") || !out_flush(1)) {
		return 0;
	}
	memset(&h, 0, sizeof(h));
	memcpy(h.magic, HEAD_MAGIC, sizeof(h.magic));
	h.version = HEAD_VERSION;
	h.slot = (uint32_t)slot;
	h.generation = (best < 0 ? 0 : old.generation) + 1;
	h.bytes = stream_bytes;
	h.entries = entries;
	{
		struct timeval tv = { 0, 0 };

		gettimeofday(&tv, NULL);
		h.seconds = (uint64_t)tv.tv_sec;
	}
	h.crc = stream_crc ^ 0xffffffffu;
	h.head_crc = head_checksum(&h);
	if (h.bytes > (uint64_t)SLOT_BYTES - BLOCK) {
		printf("var_store: the archive is %llu bytes, more than a slot holds (%llu): nothing saved\n",
		    (unsigned long long)h.bytes, (unsigned long long)(SLOT_BYTES - BLOCK));
		return 0;
	}
	memset(block, 0, sizeof(block));
	memcpy(block, &h, sizeof(h));
	if (!device_write(slot_at(slot), block, BLOCK)) {
		return 0;
	}
	printf("var_store: slot %d: generation %llu, %llu entries, %llu bytes, crc %08x%s%s\n", slot,
	    (unsigned long long)h.generation, (unsigned long long)h.entries, (unsigned long long)h.bytes,
	    h.crc, skipped_kinds ? " (sockets and the like left out)" : "",
	    skipped_big ? " (something too big left out)" : "");
	report_icon_cache("saved");
	if (last_saved_at != 0) {
		uint64_t ago = h.seconds >= last_saved_at ? h.seconds - last_saved_at : 0;
		printf("var_store: %llu entries and %llu bytes of it were written since the last save "
		    "(%llu seconds ago)\n", (unsigned long long)changed_entries,
		    (unsigned long long)changed_bytes, (unsigned long long)ago);
	}
	printf("var_store: %llu blocks into the flash, %llu left alone (they held this already)%s\n",
	    (unsigned long long)written_blocks, (unsigned long long)skipped_blocks,
	    unsorted_dirs ? " (a directory was too big to put in order)" : "");
	return 1;
}

/* ---- unpacking ---- */

static uint64_t made_dirs, made_files, made_links, made_bytes, short_files, lost_bytes;
/*
 * A belt, after the braces: the memory filesystem no longer answers ENOSPC for want of a page
 * (bsd/miscfs/ramfs, ramfs_grow_slots now takes an array found without the mount lock), so a short
 * write here means the volume really is full. Waiting a little and trying again still earns its
 * place -- the pageout path cannot wait for an array either, and it may be what answered -- but
 * the whole restore spends at most RETRY_MS on it, so a volume that is truly full does not turn
 * the boot into a crawl.
 */
#define RETRY_MS        2000
static uint64_t retry_ms_left = RETRY_MS;

static int
whole_path(const char *relative, uint32_t len)
{
	if (len == 0 || len >= MAX_PATH - sizeof(ROOT) - 1 || relative[0] == '/') {
		return 0;
	}
	for (uint32_t i = 0; i + 1 < len; i++) {
		if (relative[i] == '.' && relative[i + 1] == '.' &&
		    (i == 0 || relative[i - 1] == '/') && (i + 2 == len || relative[i + 2] == '/')) {
			return 0;       /* nothing of this archive is unpacked outside ROOT */
		}
	}
	strcpy(path, ROOT);
	path[sizeof(ROOT) - 1] = '/';
	memcpy(path + sizeof(ROOT), relative, len);
	path[sizeof(ROOT) + len] = 0;
	return 1;
}

static void
set_times(const struct entry *e)
{
	struct timeval times[2];

	times[0].tv_sec = (long)e->mtime_sec;
	times[0].tv_usec = (int)(e->mtime_nsec / 1000);
	times[1] = times[0];
	utimes(path, times);
}

/*
 * One entry out of the archive and into /private/var. make: with 0, the entry is only read past
 * (the first pass, which proves the archive's checksum before anything is made).
 */
static int
unpack_one(int make)
{
	struct entry e;
	static char relative[MAX_PATH];
	static uint8_t value[MAX_XATTR];
	static char name[1024];
	int out_fd = -1, ok = 1;

	if (!in(&e, sizeof(e))) {
		return 0;
	}
	if (e.pathlen >= MAX_PATH || e.nxattr > 4096) {
		printf("var_store: an entry this program cannot read (kind %u, path %u bytes)\n", e.kind,
		    e.pathlen);
		return 0;
	}
	if (!in(relative, e.pathlen)) {
		return 0;
	}
	relative[e.pathlen] = 0;
	if (make && !whole_path(relative, e.pathlen)) {
		make = 0;               /* read past it: an archive is not to make names of its own choosing */
	}
	if (make) {
		switch (e.kind) {
		case ENT_DIR:
			if (mkdir(path, (int)e.mode) == 0) {
				made_dirs++;
			}
			break;
		case ENT_FILE:
			out_fd = open(path, O_WRONLY | O_CREAT | O_TRUNC, (int)e.mode);
			if (out_fd < 0) {
				printf("var_store: %s cannot be made: %s\n", path, strerror(errno));
			} else {
				made_files++;
			}
			break;
		default:
			break;
		}
	}
	/* the attributes, before the contents, as they were packed */
	for (uint32_t i = 0; i < e.nxattr; i++) {
		uint32_t namelen, vlen;

		if (!in(&namelen, sizeof(namelen)) || !in(&vlen, sizeof(vlen))) {
			ok = 0;
			break;
		}
		if (namelen >= sizeof(name) || vlen > sizeof(value)) {
			ok = in_skip(namelen) && in_skip(vlen);
			skipped_big++;
			continue;
		}
		if (!in(name, namelen) || !in(value, vlen)) {
			ok = 0;
			break;
		}
		name[namelen] = 0;
		if (make && e.kind != ENT_HARDLINK) {
			setxattr(path, name, value, vlen, 0, XATTR_NOFOLLOW);
		}
	}
	if (!ok) {
		if (out_fd >= 0) {
			close(out_fd);
		}
		return 0;
	}
	/* the contents */
	if (e.kind == ENT_FILE) {
		static uint8_t piece[256 * 1024];
		uint64_t left = e.size, in_file = 0;

		while (left > 0) {
			uint64_t want = left > sizeof(piece) ? sizeof(piece) : left, done = 0;

			if (!in(piece, want)) {
				ok = 0;
				break;
			}
			/*
			 * A whole data volume goes in at once, faster than the memory filesystem can find
			 * pages for it, and it then says ENOSPC for want of one page rather than for want
			 * of room (bsd/miscfs/ramfs, ramfs_grow_slots and the page limit). So a short write
			 * is waited out and tried again, and only a file that will not go in at all after a
			 * second of trying is given up on -- with its name, so it is known which.
			 */
			while (out_fd >= 0 && done < want) {
				ssize_t wrote = write(out_fd, piece + done, (size_t)(want - done));

				if (wrote > 0) {
					done += (uint64_t)wrote;
					continue;
				}
				if (retry_ms_left < 5) {
					printf("var_store: %s: %llu of %llu bytes, no more would go in: %s\n",
					    path, (unsigned long long)(in_file + done),
					    (unsigned long long)e.size, strerror(errno));
					short_files++;
					lost_bytes += e.size - in_file - done;
					close(out_fd);
					out_fd = -1;
					break;
				}
				usleep(5000);
				retry_ms_left -= 5;
			}
			in_file += done;
			left -= want;
		}
		if (make) {
			made_bytes += in_file;
			if (is_icon_cache_path(relative)) {
				if (out_fd >= 0 && in_file == e.size) {
					icon_files++;
					icon_bytes += in_file;
					log_icon_cache_file("restore", relative, in_file, e.uid, e.gid, e.mode);
				} else {
					icon_failures++;
				}
			}
		}
	} else if (e.kind == ENT_SYMLINK || e.kind == ENT_HARDLINK) {
		static char target[MAX_PATH];

		if (e.size >= MAX_PATH) {
			ok = in_skip(e.size);
		} else if (!in(target, e.size)) {
			ok = 0;
		} else {
			target[e.size] = 0;
			if (make && e.kind == ENT_SYMLINK) {
				/* a name the skeleton made too comes out as the store has it */
				unlink(path);
				if (symlink(target, path) == 0) {
					made_links++;
				}
			} else if (make) {
				static char from[MAX_PATH];
				char keep[MAX_PATH];

				strcpy(keep, path);
				if (whole_path(target, (uint32_t)e.size)) {
					strcpy(from, path);
					strcpy(path, keep);
					unlink(path);
					if (link(from, path) == 0) {
						made_links++;
					}
				} else {
					strcpy(path, keep);
				}
			}
		}
	}
	if (out_fd >= 0) {
		close(out_fd);
	}
	if (!ok || !in_pad()) {
		return 0;
	}
	if (!make) {
		return 1;
	}
	/*
	 * Owner, then permissions, then the times (writing moved them), and the flags last of all:
	 * one of them may be what keeps the file from being changed again.
	 */
	switch (e.kind) {
	case ENT_DIR:
		/* its flags wait for ENT_DIRTIME: one of them may be what stops anything being made in it */
		chown(path, (int)e.uid, (int)e.gid);
		chmod(path, (int)e.mode);
		break;
	case ENT_DIRTIME:
		set_times(&e);
		if ((e.flags & FLAGS_KEPT) != 0) {
			chflags(path, (int)(e.flags & FLAGS_KEPT));
		}
		break;
	case ENT_SYMLINK:
		lchown(path, (int)e.uid, (int)e.gid);
		break;
	case ENT_HARDLINK:
		break;                  /* the same inode: it has them already */
	default:
		chown(path, (int)e.uid, (int)e.gid);
		chmod(path, (int)e.mode);
		set_times(&e);
		if ((e.flags & FLAGS_KEPT) != 0) {
			chflags(path, (int)(e.flags & FLAGS_KEPT));
		}
		break;
	}
	return 1;
}

static int
pass(const struct head *h, int make)
{
	stream_start((int)h->slot, h->bytes);
	for (uint64_t i = 0; i < h->entries; i++) {
		if (!unpack_one(make)) {
			return 0;
		}
	}
	if (stream_left != 0) {
		printf("var_store: %llu bytes left over after %llu entries\n",
		    (unsigned long long)stream_left, (unsigned long long)h->entries);
		return 0;
	}
	if ((stream_crc ^ 0xffffffffu) != h->crc) {
		printf("var_store: slot %u: the contents are not the %08x the header says (%08x)\n", h->slot,
		    h->crc, stream_crc ^ 0xffffffffu);
		return 0;
	}
	return 1;
}

static int
buf_contains(const uint8_t *hay, size_t hay_len, const char *needle)
{
	size_t nlen = strlen(needle);

	if (nlen == 0 || hay_len < nlen) {
		return 0;
	}
	for (size_t i = 0; i + nlen <= hay_len; i++) {
		if (memcmp(hay + i, needle, nlen) == 0) {
			return 1;
		}
	}
	return 0;
}

static void
ensure_mobile_dir(const char *dir)
{
	(void)mkdir(dir, 0755);
	(void)chflags(dir, 0);
	(void)chown(dir, 501, 501);
	(void)chmod(dir, 0755);
}

/*
 * Prevent installcoordinationd (running as mobile, uid 501) from aborting with EACCES (Code=13)
 * and deadlocking SpringBoard's main thread on synchronous InstallCoordination XPC calls.
 */
static void
repair_installcoordination_dirs(void)
{
	static char dirbuf[4096];
	static uint8_t meta[8192];
	static char entry_path[MAX_PATH];
	static char sub_path[MAX_PATH];
	const char *sg_root = "/private/var/containers/Shared/SystemGroup";
	int fd;
	off_t pos = 0;
	ssize_t n;
	int repaired = 0;

	ensure_mobile_dir("/private/var/InstallCoordination");
	ensure_mobile_dir("/private/var/mobile/Library/InstallCoordination");

	fd = open(sg_root, O_RDONLY | O_DIRECTORY, 0);
	if (fd < 0) {
		return;
	}
	while ((n = getdirentries(fd, dirbuf, sizeof(dirbuf), &pos)) > 0) {
		for (ssize_t i = 0; i < n;) {
			struct dirent *d = (struct dirent *)(dirbuf + i);
			const char *name = d->d_name;
			size_t nlen = strlen(name);
			size_t base = strlen(sg_root);

			i += d->d_reclen;
			if (strcmp(name, ".") == 0 || strcmp(name, "..") == 0) {
				continue;
			}
			if (base + 1 + nlen + 64 >= sizeof(entry_path)) {
				continue;
			}
			memcpy(entry_path, sg_root, base);
			entry_path[base] = '/';
			memcpy(entry_path + base + 1, name, nlen + 1);

			int is_ic = (strcmp(name, "systemgroup.com.apple.installcoordinationd") == 0);
			if (!is_ic) {
				size_t elen = base + 1 + nlen;
				const char *mfile = "/.com.apple.mobile_container_manager.metadata.plist";
				memcpy(sub_path, entry_path, elen);
				strcpy(sub_path + elen, mfile);
				int mfd = open(sub_path, O_RDONLY, 0);
				if (mfd >= 0) {
					ssize_t got = read(mfd, meta, sizeof(meta));
					close(mfd);
					if (got > 0 && buf_contains(meta, (size_t)got,
					    "systemgroup.com.apple.installcoordinationd")) {
						is_ic = 1;
					}
				}
			}
			if (is_ic) {
				size_t elen = base + 1 + nlen;
				ensure_mobile_dir(entry_path);
				memcpy(sub_path, entry_path, elen);
				strcpy(sub_path + elen, "/Library");
				ensure_mobile_dir(sub_path);
				strcpy(sub_path + elen, "/Library/InstallCoordination");
				ensure_mobile_dir(sub_path);
				strcpy(sub_path + elen, "/Library/Caches");
				ensure_mobile_dir(sub_path);
				repaired++;
			}
		}
	}
	close(fd);
	if (repaired > 0) {
		printf("var_store: repaired %d InstallCoordination system-group container(s) for mobile(501)\n", repaired);
	}
}

static void
ensure_dir_owner_mode(const char *dir, int uid, int gid, int mode)
{
	(void)mkdir(dir, mode);
	(void)chflags(dir, 0);
	if (uid >= 0) {
		(void)chown(dir, uid, gid);
	}
	(void)chmod(dir, mode);
}

static int
repair_tree_perms(const char *target, int uid, int gid, int dmode, int fmode, int depth)
{
	struct stat st;
	int touched = 0;

	if (depth > 4 || lstat(target, &st) != 0) {
		return 0;
	}
	(void)chflags(target, 0);
	if ((st.st_mode & S_IFMT) == S_IFLNK) {
		return 0;
	}
	if ((st.st_mode & S_IFMT) != S_IFDIR) {
		if (uid >= 0) {
			(void)chown(target, uid, gid);
		}
		(void)chmod(target, fmode);
		return 1;
	}
	if (uid >= 0) {
		(void)chown(target, uid, gid);
	}
	(void)chmod(target, dmode);
	touched++;

	int fd = open(target, O_RDONLY | O_DIRECTORY, 0);
	if (fd < 0) {
		return touched;
	}
	char dirbuf[1024];
	char child[MAX_PATH];
	off_t pos = 0;
	ssize_t n;
	size_t tlen = strlen(target);

	while ((n = getdirentries(fd, dirbuf, sizeof(dirbuf), &pos)) > 0) {
		for (ssize_t i = 0; i < n;) {
			struct dirent *d = (struct dirent *)(dirbuf + i);
			const char *name = d->d_name;
			size_t nlen = strlen(name);

			i += d->d_reclen;
			if (strcmp(name, ".") == 0 || strcmp(name, "..") == 0) {
				continue;
			}
			if (tlen + 1 + nlen + 1 >= sizeof(child)) {
				continue;
			}
			memcpy(child, target, tlen);
			child[tlen] = '/';
			memcpy(child + tlen + 1, name, nlen + 1);
			touched += repair_tree_perms(child, uid, gid, dmode, fmode, depth + 1);
		}
	}
	close(fd);
	return touched;
}

static void
repair_iconservices_and_shader_cache_dirs(void)
{
	static char dirbuf[4096];
	static uint8_t meta[8192];
	static char entry_path[MAX_PATH];
	static char sub_path[MAX_PATH];
	const char *sg_root = "/private/var/containers/Shared/SystemGroup";
	int fd, repaired = 0, shader_touched = 0;
	off_t pos = 0;
	ssize_t n;

	/* Ensure _iconservices (uid=276, gid=-2 on iOS 26 23G90) can read/write its icon cache and SpringBoard (501) can read it. */
	const int icon_uid = 276;
	const int icon_gid = (int)4294967294u;
	fd = open(sg_root, O_RDONLY | O_DIRECTORY, 0);
	if (fd >= 0) {
		while ((n = getdirentries(fd, dirbuf, sizeof(dirbuf), &pos)) > 0) {
			for (ssize_t i = 0; i < n;) {
				struct dirent *d = (struct dirent *)(dirbuf + i);
				const char *name = d->d_name;
				size_t nlen = strlen(name);
				size_t base = strlen(sg_root);

				i += d->d_reclen;
				if (strcmp(name, ".") == 0 || strcmp(name, "..") == 0) {
					continue;
				}
				if (base + 1 + nlen + 64 >= sizeof(entry_path)) {
					continue;
				}
				memcpy(entry_path, sg_root, base);
				entry_path[base] = '/';
				memcpy(entry_path + base + 1, name, nlen + 1);

				int is_icon = (strcmp(name, "systemgroup.com.apple.lsd.iconscache") == 0);
				if (!is_icon) {
					size_t elen = base + 1 + nlen;
					const char *mfile = "/.com.apple.mobile_container_manager.metadata.plist";
					memcpy(sub_path, entry_path, elen);
					strcpy(sub_path + elen, mfile);
					int mfd = open(sub_path, O_RDONLY, 0);
					if (mfd >= 0) {
						ssize_t got = read(mfd, meta, sizeof(meta));
						close(mfd);
						if (got > 0 && buf_contains(meta, (size_t)got,
						    "systemgroup.com.apple.lsd.iconscache")) {
							is_icon = 1;
						}
					}
				}
				if (is_icon) {
					size_t elen = base + 1 + nlen;
					ensure_dir_owner_mode(entry_path, icon_uid, icon_gid, 0755);
					memcpy(sub_path, entry_path, elen);
					strcpy(sub_path + elen, "/Library");
					ensure_dir_owner_mode(sub_path, icon_uid, icon_gid, 0755);
					strcpy(sub_path + elen, "/Library/Caches");
					ensure_dir_owner_mode(sub_path, icon_uid, icon_gid, 0755);
					strcpy(sub_path + elen, "/Library/Caches/com.apple.IconsCache");
					ensure_dir_owner_mode(sub_path, icon_uid, icon_gid, 0755);
					(void)repair_tree_perms(sub_path, icon_uid, icon_gid, 0755, 0644, 0);
					repaired++;
				}
			}
		}
		close(fd);
	}
	if (repaired > 0) {
		printf("var_store: repaired %d IconServices system-group container(s) for _iconservices(276)\n", repaired);
	}

	/* Allow both mobile(501) and _iconservices(276) to traverse and share the M2V/Mesa shader disk cache. */
	ensure_dir_owner_mode("/private/var/mobile", 501, 501, 0755);
	ensure_dir_owner_mode("/private/var/mobile/Library", 501, 501, 0755);
	ensure_dir_owner_mode("/private/var/mobile/Library/Caches", 501, 501, 0755);
	ensure_dir_owner_mode("/private/var/mobile/Library/Caches/com.apple.iconservicesagent", icon_uid, icon_gid, 0755);
	ensure_dir_owner_mode("/private/var/mobile/Library/Caches/com.redwood.m2v-shared", -1, -1, 0777);
	shader_touched = repair_tree_perms("/private/var/mobile/Library/Caches/com.redwood.m2v-shared", -1, -1, 0777, 0666, 0);
	printf("var_store: shared shader cache ready (%d entries in com.redwood.m2v-shared)\n", shader_touched);
}

static int
str_has_prefix(const char *s, const char *prefix)
{
	size_t plen = strlen(prefix);
	return strncmp(s, prefix, plen) == 0;
}

static int
str_has_suffix(const char *s, const char *suffix)
{
	size_t slen = strlen(s), xlen = strlen(suffix);
	return slen >= xlen && memcmp(s + slen - xlen, suffix, xlen) == 0;
}

static int
remove_tree_bounded(const char *target, int depth)
{
	struct stat st;
	if (depth > 12 || lstat(target, &st) != 0) {
		return 0;
	}
	(void)chflags(target, 0);
	if ((st.st_mode & S_IFMT) != S_IFDIR) {
		return unlink(target) == 0;
	}
	/* Loop because deleting entries can shift directory cookies; stop when empty or unchanged. */
	for (int pass = 0; pass < 64; pass++) {
		char dirbuf[1024];
		char child[MAX_PATH];
		off_t pos = 0;
		ssize_t n;
		int fd = open(target, O_RDONLY | O_DIRECTORY, 0);
		int removed_any = 0;
		size_t tlen = strlen(target);

		if (fd < 0) {
			break;
		}
		while ((n = getdirentries(fd, dirbuf, sizeof(dirbuf), &pos)) > 0) {
			for (ssize_t i = 0; i < n;) {
				struct dirent *d = (struct dirent *)(dirbuf + i);
				const char *name = d->d_name;
				size_t nlen = strlen(name);

				if (d->d_reclen == 0) {
					break;
				}
				i += d->d_reclen;
				if (strcmp(name, ".") == 0 || strcmp(name, "..") == 0) {
					continue;
				}
				if (tlen + 1 + nlen >= sizeof(child)) {
					continue;
				}
				memcpy(child, target, tlen);
				child[tlen] = '/';
				memcpy(child + tlen + 1, name, nlen + 1);
				if (remove_tree_bounded(child, depth + 1)) {
					removed_any = 1;
				}
			}
		}
		close(fd);
		if (!removed_any) {
			break;
		}
	}
	return rmdir(target) == 0;
}

static int
unlink_ls_csstores_in_dir(const char *dir)
{
	char dirbuf[2048];
	char child[MAX_PATH];
	off_t pos = 0;
	ssize_t n;
	int fd = open(dir, O_RDONLY | O_DIRECTORY, 0);
	int cleared = 0;
	size_t dlen = strlen(dir);

	if (fd < 0) {
		return 0;
	}
	while ((n = getdirentries(fd, dirbuf, sizeof(dirbuf), &pos)) > 0) {
		for (ssize_t i = 0; i < n;) {
			struct dirent *d = (struct dirent *)(dirbuf + i);
			const char *name = d->d_name;
			size_t nlen = strlen(name);

			if (d->d_reclen == 0) {
				break;
			}
			i += d->d_reclen;
			const char *store = str_has_prefix(name, "SystemDataOnly-") ? name + 15 : name;
			int match = (str_has_prefix(store, "com.apple.LaunchServices-") && str_has_suffix(name, ".csstore")) ||
			    strcmp(name, "com.apple.mobile.installation.plist") == 0 ||
			    strcmp(name, "LastBuildInfo.plist") == 0 ||
			    strcmp(name, "UninstalledApplications.plist") == 0;
			if (!match) {
				continue;
			}
			if (dlen + 1 + nlen >= sizeof(child)) {
				continue;
			}
			memcpy(child, dir, dlen);
			child[dlen] = '/';
			memcpy(child + dlen + 1, name, nlen + 1);
			(void)chflags(child, 0);
			if (unlink(child) == 0) {
				printf("var_store: cleared stale app cache %s\n", child);
				cleared++;
			}
		}
	}
	close(fd);
	return cleared;
}

static int
unlink_ls_csstores_only(const char *dir)
{
	char fbuf[2048];
	char fpath[MAX_PATH];
	off_t fpos = 0;
	ssize_t fn;
	int cfd = open(dir, O_RDONLY | O_DIRECTORY, 0);
	int cleared = 0;
	size_t clen = strlen(dir);

	if (cfd < 0) {
		return 0;
	}
	while ((fn = getdirentries(cfd, fbuf, sizeof(fbuf), &fpos)) > 0) {
		for (ssize_t j = 0; j < fn;) {
			struct dirent *fdent = (struct dirent *)(fbuf + j);
			const char *fname = fdent->d_name;
			size_t fnlen = strlen(fname);

			if (fdent->d_reclen == 0) {
				break;
			}
			j += fdent->d_reclen;
			const char *store = str_has_prefix(fname, "SystemDataOnly-") ? fname + 15 : fname;
			if (!str_has_prefix(store, "com.apple.LaunchServices-") ||
			    !str_has_suffix(fname, ".csstore") ||
			    clen + 1 + fnlen >= sizeof(fpath)) {
				continue;
			}
			memcpy(fpath, dir, clen);
			fpath[clen] = '/';
			memcpy(fpath + clen + 1, fname, fnlen + 1);
			(void)chflags(fpath, 0);
			if (unlink(fpath) == 0) {
				printf("var_store: cleared LaunchServices store %s\n", fpath);
				cleared++;
			}
		}
	}
	close(cfd);
	return cleared;
}

static int
clear_container_app_caches(const char *container_root)
{
	int cleared = 0;
	int fd = open(container_root, O_RDONLY | O_DIRECTORY, 0);
	if (fd < 0) {
		return 0;
	}
	char dirbuf[2048];
	char cdir[MAX_PATH];
	off_t pos = 0;
	ssize_t n;
	size_t rlen = strlen(container_root);

	while ((n = getdirentries(fd, dirbuf, sizeof(dirbuf), &pos)) > 0) {
		for (ssize_t i = 0; i < n;) {
			struct dirent *d = (struct dirent *)(dirbuf + i);
			const char *name = d->d_name;
			size_t nlen = strlen(name);

			if (d->d_reclen == 0) {
				break;
			}
			i += d->d_reclen;
			if (strcmp(name, ".") == 0 || strcmp(name, "..") == 0) {
				continue;
			}
			if (rlen + 1 + nlen + 32 >= sizeof(cdir)) {
				continue;
			}
			memcpy(cdir, container_root, rlen);
			cdir[rlen] = '/';
			memcpy(cdir + rlen + 1, name, nlen);
			strcpy(cdir + rlen + 1 + nlen, "/Library/Caches");
			cleared += unlink_ls_csstores_in_dir(cdir);
			strcpy(cdir + rlen + 1 + nlen, "/Library/MobileInstallation");
			cleared += unlink_ls_csstores_in_dir(cdir);
		}
	}
	close(fd);
	return cleared;
}

/*
 * Remove empty .app directory shells under /private/var/staged_system_apps left behind by old var.skel,
 * and perform a one-time LaunchServices / MobileInstallation / SpringBoard IconState reset so all real
 * system apps in /Applications re-register cleanly without wiping /private/var user data.
 */
static void
repair_staged_system_apps_and_ls(void)
{
	const char *staged_root = "/private/var/staged_system_apps";
	const char *marker = "/private/var/mobile/Library/Caches/.dada_v13_apps_clean";
	int removed_shells = 0;
	int cleared_caches = 0;

	/* 1. Strip any *.app directory under /private/var/staged_system_apps lacking Info.plist. */
	for (int pass = 0; pass < 16; pass++) {
		char dirbuf[2048];
		char app_path[MAX_PATH];
		char plist_path[MAX_PATH];
		off_t pos = 0;
		ssize_t n;
		int fd = open(staged_root, O_RDONLY | O_DIRECTORY, 0);
		int removed_this_pass = 0;
		size_t slen = strlen(staged_root);

		if (fd < 0) {
			break;
		}
		while ((n = getdirentries(fd, dirbuf, sizeof(dirbuf), &pos)) > 0) {
			for (ssize_t i = 0; i < n;) {
				struct dirent *d = (struct dirent *)(dirbuf + i);
				const char *name = d->d_name;
				size_t nlen = strlen(name);
				struct stat st;

				if (d->d_reclen == 0) {
					break;
				}
				i += d->d_reclen;
				if (!str_has_suffix(name, ".app") || slen + 1 + nlen + 16 >= sizeof(plist_path)) {
					continue;
				}
				memcpy(app_path, staged_root, slen);
				app_path[slen] = '/';
				memcpy(app_path + slen + 1, name, nlen + 1);
				if (lstat(app_path, &st) != 0 || (st.st_mode & S_IFMT) != S_IFDIR) {
					continue;
				}
				size_t alen = slen + 1 + nlen;
				memcpy(plist_path, app_path, alen);
				strcpy(plist_path + alen, "/Info.plist");
				if (lstat(plist_path, &st) == 0) {
					continue;       /* real staged app bundle: keep untouched */
				}
				if (remove_tree_bounded(app_path, 0)) {
					removed_shells++;
					removed_this_pass = 1;
				}
			}
		}
		close(fd);
		if (!removed_this_pass) {
			break;
		}
	}

	/* 2. One-time reset of stale LaunchServices / MobileInstallation / SpringBoard IconState caches. */
	struct stat mst;
	if (removed_shells > 0 || lstat(marker, &mst) != 0) {
		const char *sb_files[] = {
			"/private/var/mobile/Library/SpringBoard/IconState.plist",
			"/private/var/mobile/Library/SpringBoard/DesiredIconState.plist",
			"/private/var/mobile/Library/SpringBoard/IconSupportState.plist",
		};
		cleared_caches += unlink_ls_csstores_in_dir("/private/var/mobile/Library/Caches");
		cleared_caches += unlink_ls_csstores_in_dir("/private/var/installd/Library/MobileInstallation");
		cleared_caches += unlink_ls_csstores_in_dir("/private/var/mobile/Library/MobileInstallation");
		cleared_caches += clear_container_app_caches("/private/var/containers/Data/System");
		cleared_caches += clear_container_app_caches("/private/var/containers/Shared/SystemGroup");

		for (size_t i = 0; i < sizeof(sb_files) / sizeof(sb_files[0]); i++) {
			(void)chflags(sb_files[i], 0);
			if (unlink(sb_files[i]) == 0) {
				printf("var_store: cleared stale layout %s\n", sb_files[i]);
				cleared_caches++;
			}
		}
		ensure_mobile_dir("/private/var/mobile/Library/Caches");
		int mfd = open(marker, O_WRONLY | O_CREAT | O_TRUNC, 0644);
		if (mfd >= 0) {
			const char msg[] = "v10\n";
			(void)write(mfd, msg, sizeof(msg) - 1);
			close(mfd);
			(void)chown(marker, 501, 501);
			(void)chmod(marker, 0644);
		}
		printf("var_store: v10 app repair removed %d empty staged app shell(s) and cleared %d stale app/LaunchServices file(s)\n",
		    removed_shells, cleared_caches);
	}

	/* 3. One-time LaunchServices csstore rebuild once persona hooks + FSIOC_GET_GRAFT_INFO are active so lsd registers WebKit/PosterBoard extensions. */
	const char *ls_marker = "/private/var/db/.dada_ls_persona_v32";
	if (lstat(ls_marker, &mst) != 0) {
		static const char *const ls_roots[] = {
			"/private/var/mobile/Containers/Data/InternalDaemon",
			"/private/var/containers/Data/System",
		};
		int ls_cleared = unlink_ls_csstores_only("/private/var/mobile/Library/Caches");

		for (size_t r = 0; r < sizeof(ls_roots) / sizeof(ls_roots[0]); r++) {
			int dfd = open(ls_roots[r], O_RDONLY | O_DIRECTORY, 0);
			if (dfd < 0) {
				continue;
			}
			char dbuf[2048];
			char cdir[MAX_PATH];
			off_t dpos = 0;
			ssize_t dn;
			size_t rlen = strlen(ls_roots[r]);

			while ((dn = getdirentries(dfd, dbuf, sizeof(dbuf), &dpos)) > 0) {
				for (ssize_t i = 0; i < dn;) {
					struct dirent *d = (struct dirent *)(dbuf + i);
					const char *cname = d->d_name;
					size_t cnlen = strlen(cname);

					if (d->d_reclen == 0) {
						break;
					}
					i += d->d_reclen;
					if (cname[0] == '.' || rlen + 1 + cnlen + 20 >= sizeof(cdir)) {
						continue;
					}
					memcpy(cdir, ls_roots[r], rlen);
					cdir[rlen] = '/';
					memcpy(cdir + rlen + 1, cname, cnlen);
					strcpy(cdir + rlen + 1 + cnlen, "/Library/Caches");
					ls_cleared += unlink_ls_csstores_only(cdir);
				}
			}
			close(dfd);
		}
		int lmfd = open(ls_marker, O_WRONLY | O_CREAT | O_TRUNC, 0644);
		if (lmfd >= 0) {
			const char lmsg[] = "v32\n";
			(void)write(lmfd, lmsg, sizeof(lmsg) - 1);
			close(lmfd);
		}
		printf("var_store: v32 persona LaunchServices rebuild cleared %d csstore file(s)\n", ls_cleared);
	}

	/* 4. Ensure SpringBoard/PosterBoard writable cache dirs are owned by mobile(501) and purge stale MappedImageCache. */
	{
		static const char *const mobile_dirs[] = {
			"/private/var/mobile/Library/Application Support",
			"/private/var/mobile/Library/Application Support/PRBPosterExtensionDataStore",
			"/private/var/mobile/Library/SpringBoard",
			"/private/var/mobile/Library/Caches/MappedImageCache",
		};
		for (size_t i = 0; i < sizeof(mobile_dirs) / sizeof(mobile_dirs[0]); i++) {
			ensure_dir_owner_mode(mobile_dirs[i], 501, 501, 0755);
		}
		static const char *const purge_dirs[] = {
			"/private/var/mobile/Library/Caches/MappedImageCache",
		};
		for (size_t i = 0; i < sizeof(purge_dirs) / sizeof(purge_dirs[0]); i++) {
			if (lstat(purge_dirs[i], &mst) == 0) {
				int ok = remove_tree_bounded(purge_dirs[i], 0);
				printf("var_store: purge %s -> %s (uid=%u mode=0x%x)\n", purge_dirs[i],
				    ok ? "ok" : "kept", mst.st_uid, mst.st_mode & 07777);
			}
		}
		ensure_dir_owner_mode("/private/var/mobile/Library/Caches/MappedImageCache", 501, 501, 0755);

		/* Repair System data containers holding com.apple.PaperBoardUI / MappedImageCache so SpringBoard (501) never hits EACCES (Cocoa 513). */
		const char *sys_root = "/private/var/containers/Data/System";
		int sfd = open(sys_root, O_RDONLY | O_DIRECTORY, 0);
		if (sfd >= 0) {
			char sbuf[2048];
			char pbuf[MAX_PATH];
			off_t spos = 0;
			ssize_t sn;
			int pb_repaired = 0;
			size_t rlen = strlen(sys_root);

			while ((sn = getdirentries(sfd, sbuf, sizeof(sbuf), &spos)) > 0) {
				for (ssize_t i = 0; i < sn;) {
					struct dirent *d = (struct dirent *)(sbuf + i);
					const char *cname = d->d_name;
					size_t cnlen = strlen(cname);
					if (d->d_reclen == 0) break;
					i += d->d_reclen;
					if (cname[0] == '.' || rlen + 1 + cnlen + 64 >= sizeof(pbuf)) continue;

					memcpy(pbuf, sys_root, rlen);
					pbuf[rlen] = '/';
					memcpy(pbuf + rlen + 1, cname, cnlen);
					size_t clen = rlen + 1 + cnlen;

					strcpy(pbuf + clen, "/Library/Caches/com.apple.PaperBoardUI");
					if (lstat(pbuf, &mst) == 0) {
						pbuf[clen] = '\0';
						ensure_dir_owner_mode(pbuf, 501, 501, 0755);
						strcpy(pbuf + clen, "/Library");
						ensure_dir_owner_mode(pbuf, 501, 501, 0755);
						strcpy(pbuf + clen, "/Library/Caches");
						ensure_dir_owner_mode(pbuf, 501, 501, 0755);
						strcpy(pbuf + clen, "/Library/Caches/com.apple.PaperBoardUI");
						ensure_dir_owner_mode(pbuf, 501, 501, 0755);
						(void)repair_tree_perms(pbuf, 501, 501, 0755, 0644, 0);
						pb_repaired++;
					}
					strcpy(pbuf + clen, "/Library/Caches/MappedImageCache");
					if (lstat(pbuf, &mst) == 0) {
						(void)repair_tree_perms(pbuf, 501, 501, 0755, 0644, 0);
					}
				}
			}
			close(sfd);
			if (pb_repaired > 0) {
				printf("var_store: repaired %d PaperBoardUI system container(s) for mobile(501)\n", pb_repaired);
			}
		}
	}
}

/*
 * Stage missing Cryptexes/App LaunchDaemons (browserkitd, Safari.History, SafariBookmarksSyncAgent,
 * AuthenticationServicesAgent, etc.) into /AppleInternal/Library/LaunchDaemons using kern.apfs_synthetic
 * plus a tiny ramfs mount so launchd.ios bootstraps them at boot without reflashing the DSU system volume.
 */
static void
stage_extra_launch_daemons(void)
{
	static const char *const src_dir = "/redwood/ExtraLaunchDaemons";
	static const char *const dst_dir = "/AppleInternal/Library/LaunchDaemons";
	static const char *const synth_dirs[] = {
		"/AppleInternal",
		"/AppleInternal/Library",
		"/AppleInternal/Library/LaunchDaemons",
	};
	int sdfd = open(src_dir, O_RDONLY | O_DIRECTORY, 0);
	if (sdfd < 0) {
		return;
	}
	for (size_t i = 0; i < sizeof(synth_dirs) / sizeof(synth_dirs[0]); i++) {
		if (sysctlbyname("kern.apfs_synthetic", NULL, NULL, synth_dirs[i], strlen(synth_dirs[i])) != 0 &&
		    errno != 17 /* EEXIST */) {
			printf("var_store: apfs_synthetic(%s) failed: %s\n", synth_dirs[i], strerror(errno));
			close(sdfd);
			return;
		}
	}
	if (mount("ramfs", dst_dir, 0, NULL) != 0) {
		printf("var_store: mount ramfs on %s failed: %s\n", dst_dir, strerror(errno));
		close(sdfd);
		return;
	}
	(void)chmod(dst_dir, 0755);
	(void)chown(dst_dir, 0, 0);

	char dbuf[2048];
	char spath[MAX_PATH], dpath[MAX_PATH];
	char fbuf[4096];
	off_t dpos = 0;
	ssize_t dn;
	int staged = 0;
	size_t slen = strlen(src_dir);
	size_t dlen = strlen(dst_dir);

	while ((dn = getdirentries(sdfd, dbuf, sizeof(dbuf), &dpos)) > 0) {
		for (ssize_t i = 0; i < dn;) {
			struct dirent *d = (struct dirent *)(dbuf + i);
			const char *name = d->d_name;
			size_t nlen = strlen(name);

			if (d->d_reclen == 0) {
				break;
			}
			i += d->d_reclen;
			if (name[0] == '.' || !str_has_suffix(name, ".plist")) {
				continue;
			}
			if (slen + 1 + nlen + 1 >= sizeof(spath) || dlen + 1 + nlen + 1 >= sizeof(dpath)) {
				continue;
			}
			memcpy(spath, src_dir, slen);
			spath[slen] = '/';
			memcpy(spath + slen + 1, name, nlen + 1);
			memcpy(dpath, dst_dir, dlen);
			dpath[dlen] = '/';
			memcpy(dpath + dlen + 1, name, nlen + 1);

			int in_fd = open(spath, O_RDONLY, 0);
			if (in_fd < 0) {
				continue;
			}
			int out_fd = open(dpath, O_WRONLY | O_CREAT | O_TRUNC, 0644);
			if (out_fd < 0) {
				close(in_fd);
				continue;
			}
			int ok = 1;
			for (;;) {
				ssize_t r = read(in_fd, fbuf, sizeof(fbuf));
				if (r < 0) {
					ok = 0;
					break;
				}
				if (r == 0) {
					break;
				}
				if (write(out_fd, fbuf, (size_t)r) != r) {
					ok = 0;
					break;
				}
			}
			close(in_fd);
			close(out_fd);
			if (ok) {
				(void)chown(dpath, 0, 0);
				(void)chmod(dpath, 0644);
				staged++;
			} else {
				(void)unlink(dpath);
			}
		}
	}
	close(sdfd);
	printf("var_store: staged %d extra LaunchDaemon(s) in %s\n", staged, dst_dir);
}

static void
post_load_setup(void)
{
	repair_installcoordination_dirs();
	repair_iconservices_and_shader_cache_dirs();
	repair_staged_system_apps_and_ls();
	stage_extra_launch_daemons();
}

static int
load(void)
{
	struct head h;
	int best;

	memset(&h, 0, sizeof(h));
	best = newest(&h);
	if (best < 0) {
		printf("var_store: no store yet: /private/var stays as init made it\n");
		post_load_setup();
		return 1;
	}
	printf("var_store: slot %d: generation %llu of %llu seconds, %llu entries, %llu bytes\n", best,
	    (unsigned long long)h.generation, (unsigned long long)h.seconds,
	    (unsigned long long)h.entries, (unsigned long long)h.bytes);
	/* read once to prove the checksum, and only then make anything */
	if (!pass(&h, 0)) {
		struct head other;
		int left = -1;

		/* the newest is torn: the one before it, which a save never touches, may still be whole */
		for (int slot = 0; slot < SLOTS; slot++) {
			if (slot != best && read_head(slot, &other) && pass(&other, 0)) {
				left = slot;
				break;
			}
		}
		if (left < 0) {
			printf("var_store: nothing good in the store: /private/var stays as init made it\n");
			post_load_setup();
			return 1;
		}
		h = other;
		printf("var_store: slot %d is good after all: generation %llu\n", left,
		    (unsigned long long)h.generation);
	}
	icon_files = icon_bytes = icon_failures = icon_logged = 0;
	if (!pass(&h, 1)) {
		printf("var_store: the archive read differently the second time: what was made stays\n");
		post_load_setup();
		return 0;
	}
	printf("var_store: %llu directories, %llu files (%llu bytes), %llu links back in /private/var\n",
	    (unsigned long long)made_dirs, (unsigned long long)made_files, (unsigned long long)made_bytes,
	    (unsigned long long)made_links);
	report_icon_cache("restored");
	if (short_files != 0) {
		printf("var_store: %llu files did not fit: %llu bytes of them are not there\n",
		    (unsigned long long)short_files, (unsigned long long)lost_bytes);
	}
	post_load_setup();
	return 1;
}

static void
show(void)
{
	for (int slot = 0; slot < SLOTS; slot++) {
		static uint8_t block[BLOCK];
		struct head *h = (struct head *)block;

		if (!device_read(slot_at(slot), block, BLOCK)) {
			continue;
		}
		if (memcmp(h->magic, HEAD_MAGIC, sizeof(h->magic)) != 0) {
			printf("var_store: slot %d: empty\n", slot);
			continue;
		}
		printf("var_store: slot %d: version %u, generation %llu, %llu entries, %llu bytes, crc %08x, "
		    "written at %llu, header %s\n", slot, h->version, (unsigned long long)h->generation,
		    (unsigned long long)h->entries, (unsigned long long)h->bytes, h->crc,
		    (unsigned long long)h->seconds, h->head_crc == head_checksum(h) ? "right" : "WRONG");
	}
}

static int
erase(void)
{
	static uint8_t block[BLOCK];

	memset(block, 0, sizeof(block));
	for (int slot = 0; slot < SLOTS; slot++) {
		if (!device_write(slot_at(slot), block, BLOCK)) {
			return 0;
		}
	}
	printf("var_store: both slots forgotten\n");
	return 1;
}

/*
 * Stay and save by itself. The kernel is told there is a saver, and then this waits: for the
 * kernel to ask (the run is ending, and it waits for the answer before it goes), and, if seconds
 * is given, for that long to pass between saves of its own accord. A save that fails is said so
 * and the waiting goes on -- the one at the end of the run still gets its chance.
 */
static int
save_once(void)
{
	int ok;

	/*
	 * The device is opened for the save and closed again, not held: while a write is in flight
	 * this kernel's own transfer list is out of the controller, and it goes back in when the
	 * device is closed (bsd/dev/redwood_ufs.c, ufs_cclose). A watcher that kept the device open
	 * would leave iOS reading the flash through the loader for the rest of the run.
	 */
	fd = open(DEVICE, O_RDWR, 0);
	if (fd < 0) {
		printf("var_store: %s: %s\n", DEVICE, strerror(errno));
		return 0;
	}
	ok = claim();
	if (ok) {
		ok = save();
		release();
	}
	close(fd);
	fd = -1;
	return ok;
}

/* The boot state's block, as the loader keeps it (the layout: common/flash/bundlefmt.py). */
struct boot_state {
	char magic[8];
	uint64_t trying, tries_flags;    /* tries_flags: u32 tries, u32 flags */
	uint64_t good, boots, bad, sum;
};

static uint64_t
fnv64(const void *data, uint64_t n)
{
	const uint8_t *p = data;
	uint64_t h = 0xcbf29ce484222325ULL;

	for (uint64_t i = 0; i < n; i++) {
		h ^= p[i];
		h *= 0x100000001b3ULL;
	}
	return h;
}

/* This start came up: the generation the loader is trying is a good one. */
static int
bootok(void)
{
	static uint8_t block[BLOCK] __attribute__((aligned(BLOCK)));
	struct boot_state st;
	int ok;

	fd = open(DEVICE, O_RDWR, 0);
	if (fd < 0) {
		printf("var_store: bootok: %s: %s\n", DEVICE, strerror(errno));
		return 0;
	}
	ok = device_read(STATE_AT, block, BLOCK);
	memcpy(&st, block, sizeof(st));
	if (!ok || memcmp(st.magic, "HKSTATE1", 8) != 0 || fnv64(&st, 48) != st.sum) {
		printf("var_store: bootok: no boot state (not started from darwin): nothing to say\n");
		close(fd);
		fd = -1;
		return 1;
	}
	if (st.good == st.trying && (uint32_t)st.tries_flags == 0) {
		printf("var_store: bootok: generation %llu is already known good\n", (unsigned long long)st.good);
		close(fd);
		fd = -1;
		return 1;
	}
	st.good = st.trying;
	st.tries_flags &= ~0xffffffffULL;        /* tries = 0, the flags kept */
	if (st.bad == st.trying) {
		st.bad = 0;
	}
	st.sum = fnv64(&st, 48);
	memcpy(block, &st, sizeof(st));
	ok = claim() && device_write(STATE_AT, block, BLOCK);
	release();
	close(fd);
	fd = -1;
	if (ok) {
		printf("var_store: bootok: generation %llu came up (start %llu)\n", (unsigned long long)st.good,
		    (unsigned long long)st.boots);
	}
	return ok;
}

static int
watch_uptime(uint64_t *ms)
{
	size_t bytes = sizeof(*ms);
	return sysctlbyname("kern.redwood.var_uptime_ms", ms, &bytes, NULL, 0) == 0 && bytes == sizeof(*ms);
}

static int
watch(int seconds)
{
	fd = open(DEVICE, O_RDWR, 0);
	if (fd < 0) {
		printf("var_store: %s cannot be written (%s): nothing would be saved\n", DEVICE,
		    strerror(errno));
		return 0;
	}
	close(fd);
	fd = -1;
	if (sysctl_set_int("kern.redwood.var_save", VAR_SAVE_IDLE) != 0) {
		printf("var_store: this kernel does not keep the data volume (%s)\n", strerror(errno));
		return 0;
	}
	uint64_t started = 0, now = 0;
	int kernel_clock = watch_uptime(&started);
	if (!kernel_clock) {
		started = 0;
	}
	uint64_t saved_at = started, fallback = 0;
	uint64_t interval_ms = (uint64_t)seconds * 1000;
	int said_ok = 0;
	printf("var_store: watching: %d s between saves (%s clock)\n", seconds, kernel_clock ? "kernel monotonic" : "poll");
	for (;;) {
		int state = VAR_SAVE_NONE;
		int have_time = !kernel_clock || watch_uptime(&now);
		if (!kernel_clock) {
			now = fallback;
		}

		if (!said_ok && have_time && now - started >= (uint64_t)BOOTOK_AFTER * 1000) {
			said_ok = 1;
			(void)bootok();
		}

		int asked = sysctl_int("kern.redwood.var_save", &state) == 0 && state == VAR_SAVE_WANTED;
		if (asked || (have_time && now - saved_at >= interval_ms)) {
			printf("var_store: starting %s save\n", asked ? "shutdown" : "periodic");
			int ok = save_once();

			if (!ok) {
				printf("var_store: this save came to nothing; the store keeps what it had\n");
			}
			if (asked) {
				/* answered either way: the kernel is waiting on this to go back to the loader */
				(void)sysctl_set_int("kern.redwood.var_save", VAR_SAVE_DONE);
				return ok;
			}
			saved_at = now;
			if (kernel_clock) {
				uint64_t finished;
				if (watch_uptime(&finished)) {
					saved_at = finished;
				}
			}
		}
		usleep(100000);
		fallback += 100;
	}
}

/* A line saying when, for a run to leave behind and the next one to find. */
static int
stamp(const char *where)
{
	struct timeval tv = { 0, 0 };
	char line[256];
	int out_fd = open(where, O_WRONLY | O_CREAT | O_APPEND, 0644);
	int n;

	if (out_fd < 0) {
		printf("var_store: %s: %s\n", where, strerror(errno));
		return 0;
	}
	gettimeofday(&tv, NULL);
	n = 0;
	{
		static const char head[] = "written by run of ";
		unsigned long long seconds = (unsigned long long)tv.tv_sec;
		char digits[24];
		int k = 0;

		memcpy(line, head, sizeof(head) - 1);
		n = (int)sizeof(head) - 1;
		do {
			digits[k++] = (char)('0' + seconds % 10);
			seconds /= 10;
		} while (seconds > 0);
		while (k-- > 0) {
			line[n++] = digits[k];
		}
		line[n++] = '\n';
	}
	if (write(out_fd, line, (size_t)n) != n) {
		printf("var_store: %s: %s\n", where, strerror(errno));
		close(out_fd);
		return 0;
	}
	close(out_fd);
	printf("var_store: %s: %d bytes added\n", where, n);
	return 1;
}

#define MINI_SYS_SYNC           36
#define MINI_SYS_SIGPROCMASK    48
#define MINI_SYS_STATFS64       345
#define MINI_SYS_KQUEUE         362
#define MINI_SYS_KEVENT         363
#define MINI_SIG_BLOCK          1
#define MINI_SIGINT             2
#define MINI_SIGTERM            15
#define MINI_EVFILT_SIGNAL      (-6)
#define MINI_EV_ADD             0x0001u
#define MINI_EV_ENABLE          0x0004u
#define MINI_EV_CLEAR           0x0020u
#define MINI_MFSTYPENAMELEN     16
#define MINI_MAXPATHLEN         1024

struct mini_kevent {
	uint64_t ident;
	int16_t  filter;
	uint16_t flags;
	uint32_t fflags;
	int64_t  data;
	void    *udata;
};

struct mini_statfs64 {
	uint32_t f_bsize;
	int32_t  f_iosize;
	uint64_t f_blocks;
	uint64_t f_bfree;
	uint64_t f_bavail;
	uint64_t f_files;
	uint64_t f_ffree;
	int32_t  f_fsid[2];
	uint32_t f_owner;
	uint32_t f_type;
	uint32_t f_flags;
	uint32_t f_fssubtype;
	char     f_fstypename[MINI_MFSTYPENAMELEN];
	char     f_mntonname[MINI_MAXPATHLEN];
	char     f_mntfromname[MINI_MAXPATHLEN];
	uint32_t f_flags_ext;
	uint32_t f_reserved[7];
};

_Static_assert(sizeof(struct mini_kevent) == 32, "kevent ABI mismatch");
_Static_assert(sizeof(struct mini_statfs64) == 2168, "statfs64 ABI mismatch");
_Static_assert(offsetof(struct mini_statfs64, f_fstypename) == 72, "statfs64 f_fstypename offset mismatch");

static int
var_detect_hfs(char fstype_out[MINI_MFSTYPENAMELEN])
{
	struct mini_statfs64 sf;
	long rc;

	memset(&sf, 0, sizeof(sf));
	rc = mini_syscall(MINI_SYS_STATFS64, (long)ROOT, (long)&sf, 0, 0, 0, 0);
	sf.f_fstypename[MINI_MFSTYPENAMELEN - 1] = '\0';
	if (fstype_out != NULL) {
		if (rc == 0) {
			memcpy(fstype_out, sf.f_fstypename, MINI_MFSTYPENAMELEN);
		} else {
			memcpy(fstype_out, "unknown", 8);
		}
	}
	return (rc == 0 && strcmp(sf.f_fstypename, "hfs") == 0);
}

static int
watch_hfs_standby(const char *fstype)
{
	uint32_t mask = (1u << (MINI_SIGTERM - 1)) | (1u << (MINI_SIGINT - 1));
	struct mini_kevent chg[2];
	int kq;

	printf("var_store[hfs-standby]: /private/var is native %s; legacy [0..18 GiB) archive untouched\n",
	    fstype != NULL ? fstype : "hfs");
	if (mini_syscall(MINI_SYS_SIGPROCMASK, MINI_SIG_BLOCK, (long)&mask, 0, 0, 0, 0) < 0) {
		return 1;
	}
	kq = (int)mini_syscall(MINI_SYS_KQUEUE, 0, 0, 0, 0, 0, 0);
	if (kq < 0) {
		return 1;
	}
	memset(chg, 0, sizeof(chg));
	chg[0].ident = MINI_SIGTERM;
	chg[0].filter = MINI_EVFILT_SIGNAL;
	chg[0].flags = MINI_EV_ADD | MINI_EV_ENABLE | MINI_EV_CLEAR;
	chg[1].ident = MINI_SIGINT;
	chg[1].filter = MINI_EVFILT_SIGNAL;
	chg[1].flags = MINI_EV_ADD | MINI_EV_ENABLE | MINI_EV_CLEAR;
	if (mini_syscall(MINI_SYS_KEVENT, kq, (long)chg, 2, 0, 0, 0) < 0) {
		close(kq);
		return 1;
	}
	for (;;) {
		struct mini_kevent ev;
		long n = mini_syscall(MINI_SYS_KEVENT, kq, 0, 0, (long)&ev, 1, 0);
		if (n > 0 && ev.filter == MINI_EVFILT_SIGNAL) {
			(void)mini_syscall(MINI_SYS_SYNC, 0, 0, 0, 0, 0, 0);
			printf("var_store[hfs-standby]: signal %llu -> sync complete, exiting\n",
			    (unsigned long long)ev.ident);
			close(kq);
			return 0;
		}
		if (n < 0 && errno != 4) {
			break;
		}
	}
	close(kq);
	return 0;
}

int
main(int argc, char **argv, char **envp)
{
	const char *what = argc > 1 ? argv[1] : "show";
	char fstype[MINI_MFSTYPENAMELEN];
	int is_hfs, ok;

	(void)envp;
	crc_init();
	if (strcmp(what, "bootok") == 0) {
		return bootok() ? 0 : 1;
	}
	if (strcmp(what, "stamp") == 0) {
		return stamp(argc > 2 ? argv[2] : "/private/var/redwood-stamp") ? 0 : 1;
	}
	is_hfs = var_detect_hfs(fstype);
	if (is_hfs) {
		if (strcmp(what, "watch") == 0) {
			return watch_hfs_standby(fstype);
		}
		if (strcmp(what, "save") == 0) {
			(void)mini_syscall(MINI_SYS_SYNC, 0, 0, 0, 0, 0, 0);
			printf("var_store[hfs]: /private/var is native %s; synced to flash\n", fstype);
			return 0;
		}
		if (strcmp(what, "erase") == 0) {
			printf("var_store[hfs]: refusing erase while /private/var is native %s\n", fstype);
			return 1;
		}
	}
	buffer = mmap(NULL, BUFFER, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANON, -1, 0);
	links = mmap(NULL, LINKS * sizeof(*links), PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANON, -1, 0);
	if (buffer == MAP_FAILED || links == MAP_FAILED) {
		printf("var_store: no memory for the buffers\n");
		return 1;
	}
	/* for comparing with what the slot holds before writing over it; doing without is only slower */
	already = mmap(NULL, BUFFER, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANON, -1, 0);
	if (already == MAP_FAILED) {
		already = NULL;
	}
	if (strcmp(what, "watch") == 0) {
		if (!boot_arg_is("var_store", "1")) {
			printf("var_store: not asked to keep the data volume (var_store=1): nothing to watch\n");
			return 0;
		}
		int secs = argc > 2 ? (int)parse_number(argv[2]) : 0;
		if (secs < WATCH_MIN) secs = WATCH_DEFAULT;
		return watch(secs) ? 0 : 1;
	}
	fd = open(DEVICE, strcmp(what, "load") == 0 || strcmp(what, "show") == 0 ? O_RDONLY : O_RDWR, 0);
	if (fd < 0) {
		printf("var_store: %s: %s (the kernel takes writes with ufs_write=1)\n", DEVICE,
		    strerror(errno));
		return 1;
	}
	if (strcmp(what, "save") == 0) {
		ok = claim() && save();
		release();
	} else if (strcmp(what, "load") == 0) {
		ok = load();
	} else if (strcmp(what, "erase") == 0) {
		ok = claim() && erase();        /* a write like any other: the claim first */
		release();
	} else {
		show();
		ok = 1;
	}
	close(fd);
	return ok ? 0 : 1;
}
