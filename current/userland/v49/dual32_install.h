/* Dual32 uses a mounted HFSX volume and never runs var_store's load-time
 * InstallCoordination repair. Run before launchd, with no other writers.
 * Leave container creation and metadata to MobileContainerManager. */
#define IX_GROUP "/private/var/containers/Shared/SystemGroup/systemgroup.com.apple.installcoordinationd"
#define IX_NOFOLLOW_ANY 0x20000000  /* XNU O_NOFOLLOW_ANY */
#define IX_NOBODY 4294967294u       /* (uint32_t)-2: containermanagerd default on SystemGroup Library/Caches */
#define IX_FCHOWN 123
#define IX_FCHMOD 124

/* Use a distinct reason for each preflight rejection. EINVAL here is local,
 * not a returned access error from installcoordinationd. */
static const char *
ix_rejection(const struct stat *st, int device)
{
	if (st->st_dev != device)
		return "device";
	if ((st->st_mode & S_IFMT) != S_IFDIR)
		return "type";
	if (st->st_uid != 0 && st->st_uid != 501 && st->st_uid != IX_NOBODY)
		return "owner";
	if (st->st_mode & 07000)
		return "special-bits";
	if (st->st_uid == 0 && st->st_gid != 0 && st->st_gid != 501 && st->st_gid != IX_NOBODY)
		return "root-group";
	if (st->st_uid == IX_NOBODY && st->st_gid != IX_NOBODY)
		return "nobody-group";
	return NULL;
}

static int
ix_directory(const char *path, int create, int device, int *changed)
{
	struct stat st;
	int fd = open(path, O_RDONLY | O_DIRECTORY | IX_NOFOLLOW_ANY, 0);
	if (fd < 0 && create && errno == ENOENT) {
		if (mkdir(path, 0755) != 0)
			return -1;
		fd = open(path, O_RDONLY | O_DIRECTORY | IX_NOFOLLOW_ANY, 0);
	}
	if (fd < 0)
		return -1;
	int result = -1;
	if (fstat(fd, &st) != 0)
		goto done;
	const char *reason = ix_rejection(&st, device);
	if (reason) {
		printf("bootdiag: IX rejected reason=%s dev=%d expected=%d uid=%u gid=%u mode=0x%x path=%s\n",
		    reason, (int)st.st_dev, device, (unsigned)st.st_uid, (unsigned)st.st_gid,
		    (unsigned)st.st_mode, path);
		errno = EINVAL;
		goto done;
	}
	if (!changed) {
		result = 0;
		goto done;
	}
	/* Repair root/nobody(4294967294) mode-0000 SystemGroup subdirs to mobile(501) rwxr-xr-x
	 * matching var_store_dada.c so installcoordinationd(501) and installd(33) can traverse them. */
	int want_mode = (st.st_mode & 0777) | 0755;
	if (st.st_uid != 501 || (st.st_mode & 0755) != 0755) {
		printf("bootdiag: IX owner=%u mode=%x %s\n", st.st_uid, (unsigned)st.st_mode, path);
		if (st.st_uid != 501 && mini_syscall(IX_FCHOWN, fd, 501, 501, 0, 0, 0) != 0)
			goto done;
		if ((st.st_mode & 0755) != 0755 &&
		    mini_syscall(IX_FCHMOD, fd, want_mode, 0, 0, 0, 0) != 0)
			goto done;
		if (fstat(fd, &st) != 0)
			goto done;
		if (st.st_uid != 501 || (st.st_mode & 0755) != 0755) {
			errno = EINVAL;
			goto done;
		}
		(*changed)++;
	}
	result = 0;
done:
	{
		int error = errno;
		close(fd);
		errno = error;
	}
	return result;
}

static void
ix_restore_directories(void)
{
	struct stat st;
	int changed = 0;
	if (lstat("/private/var", &st) != 0 || (st.st_mode & S_IFMT) != S_IFDIR)
		return;
	int device = st.st_dev;
	if (lstat(IX_GROUP, &st) != 0) {
		printf("bootdiag: IX named group unavailable errno=%d; defer to container manager\n", errno);
		return;
	}
	/* Validate the whole existing path before modifying the group. A missing
	 * child is only created beneath a verified, non-symlink parent. */
	static const char *const dirs[] = { IX_GROUP, IX_GROUP "/Library",
	    IX_GROUP "/Library/InstallCoordination", IX_GROUP "/Library/Caches" };
	for (unsigned i = 0; i < sizeof(dirs)/sizeof(dirs[0]); i++) {
		if (ix_directory(dirs[i], 0, device, NULL) != 0 && !(i && errno == ENOENT)) {
			printf("bootdiag: IX skipped at %s errno=%d\n", dirs[i], errno);
			return;
		}
	}
	for (unsigned i = 0; i < sizeof(dirs)/sizeof(dirs[0]); i++) {
		if (ix_directory(dirs[i], i != 0, device, &changed) != 0) {
			printf("bootdiag: IX repair incomplete at %s errno=%d changed=%d\n", dirs[i], errno, changed);
			return;
		}
	}
	if (changed)
		mini_sync();
	printf("bootdiag: IX verified=4 changed=%d\n", changed);
}
