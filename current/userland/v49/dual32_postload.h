/*
 * Dual32 pre-launchd post-load repairs ported from var_store_dada.c::post_load_setup().
 *
 * Dual32 mounts /private/var natively as persistent HFSX+Journal and skips var_store load,
 * which previously skipped:
 *   1. InstallCoordination UUID SystemGroup + mobile/root directory permissions
 *   2. IconServices SystemGroup (uid=276, gid=-2) + shared M2V/Mesa shader cache (0777)
 *   3. SpringBoard / PosterBoard / PaperBoardUI data container permissions
 *   4. Staging /redwood/ExtraLaunchDaemons plists into /AppleInternal/Library/LaunchDaemons
 */

#define PL_MAX_PATH 1024
#define PL_NOBODY   ((uint32_t)-2)

static int
pl_buf_contains(const uint8_t *hay, size_t hay_len, const char *needle)
{
	size_t nlen = strlen(needle);
	if (nlen == 0 || hay_len < nlen)
		return 0;
	for (size_t i = 0; i + nlen <= hay_len; i++) {
		if (memcmp(hay + i, needle, nlen) == 0)
			return 1;
	}
	return 0;
}

static int
pl_str_has_suffix(const char *s, const char *suffix)
{
	size_t slen = strlen(s), xlen = strlen(suffix);
	return slen >= xlen && memcmp(s + slen - xlen, suffix, xlen) == 0;
}

/* Safely ensure a directory on the target /private/var device has desired owner & mode. */
static int
pl_ensure_dir(const char *path, int device, int uid, int gid, int mode)
{
	struct stat st;
	int fd = open(path, O_RDONLY | O_DIRECTORY | IX_NOFOLLOW_ANY, 0);
	if (fd < 0 && errno == ENOENT) {
		if (mkdir(path, mode) != 0 && errno != EEXIST)
			return 0;
		fd = open(path, O_RDONLY | O_DIRECTORY | IX_NOFOLLOW_ANY, 0);
	}
	if (fd < 0)
		return 0;
	int touched = 0;
	if (fstat(fd, &st) == 0 && st.st_dev == device && (st.st_mode & S_IFMT) == S_IFDIR &&
	    (st.st_mode & 07000) == 0) {
		int need_chown = (uid >= 0 && (st.st_uid != (uint32_t)uid || st.st_gid != (uint32_t)gid));
		int need_chmod = ((st.st_mode & 0777) != (mode & 0777));
		if (need_chown || need_chmod) {
			(void)chflags(path, 0);
			if (need_chown)
				(void)mini_syscall(IX_FCHOWN, fd, (long)(uint32_t)uid, (long)(uint32_t)gid, 0, 0, 0);
			if (need_chmod)
				(void)mini_syscall(IX_FCHMOD, fd, mode & 0777, 0, 0, 0, 0);
			touched = 1;
		}
	}
	close(fd);
	return touched;
}

static int
pl_repair_tree(const char *target, int device, int uid, int gid, int dmode, int fmode, int depth)
{
	struct stat st;
	if (depth > 4 || lstat(target, &st) != 0 || st.st_dev != device)
		return 0;
	if ((st.st_mode & S_IFMT) == S_IFLNK)
		return 0;
	if ((st.st_mode & S_IFMT) != S_IFDIR) {
		int changed = 0;
		if ((uid >= 0 && (st.st_uid != (uint32_t)uid || st.st_gid != (uint32_t)gid)) ||
		    (st.st_mode & 0777) != (fmode & 0777)) {
			(void)chflags(target, 0);
			if (uid >= 0)
				(void)chown(target, uid, gid);
			(void)chmod(target, fmode);
			changed = 1;
		}
		return changed;
	}
	int touched = pl_ensure_dir(target, device, uid, gid, dmode);
	int fd = open(target, O_RDONLY | O_DIRECTORY | IX_NOFOLLOW_ANY, 0);
	if (fd < 0)
		return touched;
	char dirbuf[1024];
	char child[PL_MAX_PATH];
	off_t pos = 0;
	ssize_t n;
	size_t tlen = strlen(target);
	while ((n = getdirentries(fd, dirbuf, sizeof(dirbuf), &pos)) > 0) {
		for (ssize_t i = 0; i < n;) {
			struct dirent *d = (struct dirent *)(dirbuf + i);
			if (d->d_reclen == 0)
				break;
			i += d->d_reclen;
			const char *name = d->d_name;
			size_t nlen = strlen(name);
			if (strcmp(name, ".") == 0 || strcmp(name, "..") == 0)
				continue;
			if (tlen + 1 + nlen + 1 >= sizeof(child))
				continue;
			memcpy(child, target, tlen);
			child[tlen] = '/';
			memcpy(child + tlen + 1, name, nlen + 1);
			touched += pl_repair_tree(child, device, uid, gid, dmode, fmode, depth + 1);
		}
	}
	close(fd);
	return touched;
}

static int
pl_matches_sg_id(const char *entry_path, const char *name, const char *wanted_id)
{
	if (strcmp(name, wanted_id) == 0)
		return 1;
	static uint8_t meta[8192];
	static char mpath[PL_MAX_PATH];
	size_t elen = strlen(entry_path);
	static const char mfile[] = "/.com.apple.mobile_container_manager.metadata.plist";
	if (elen + sizeof(mfile) >= sizeof(mpath))
		return 0;
	memcpy(mpath, entry_path, elen);
	memcpy(mpath + elen, mfile, sizeof(mfile));
	int mfd = open(mpath, O_RDONLY | IX_NOFOLLOW_ANY, 0);
	if (mfd < 0)
		return 0;
	ssize_t got = read(mfd, meta, sizeof(meta));
	close(mfd);
	return got > 0 && pl_buf_contains(meta, (size_t)got, wanted_id);
}

static void
pl_repair_system_groups(int device)
{
	static char dirbuf[4096];
	static char entry_path[PL_MAX_PATH];
	static char sub_path[PL_MAX_PATH];
	static const char sg_root[] = "/private/var/containers/Shared/SystemGroup";
	const int icon_uid = 276;
	const int icon_gid = (int)PL_NOBODY;
	int ix_extra = 0, icon_repaired = 0;

	(void)pl_ensure_dir("/private/var/InstallCoordination", device, 501, 501, 0755);
	(void)pl_ensure_dir("/private/var/mobile/Library/InstallCoordination", device, 501, 501, 0755);

	int fd = open(sg_root, O_RDONLY | O_DIRECTORY | IX_NOFOLLOW_ANY, 0);
	if (fd >= 0) {
		off_t pos = 0;
		ssize_t n;
		size_t base = strlen(sg_root);
		while ((n = getdirentries(fd, dirbuf, sizeof(dirbuf), &pos)) > 0) {
			for (ssize_t i = 0; i < n;) {
				struct dirent *d = (struct dirent *)(dirbuf + i);
				if (d->d_reclen == 0)
					break;
				i += d->d_reclen;
				const char *name = d->d_name;
				size_t nlen = strlen(name);
				if (name[0] == '.' || base + 1 + nlen + 64 >= sizeof(entry_path))
					continue;
				memcpy(entry_path, sg_root, base);
				entry_path[base] = '/';
				memcpy(entry_path + base + 1, name, nlen + 1);
				size_t elen = base + 1 + nlen;

				/* UUID InstallCoordination containers (named one is handled by ix_restore_directories). */
				if (strcmp(name, "systemgroup.com.apple.installcoordinationd") != 0 &&
				    pl_matches_sg_id(entry_path, name, "systemgroup.com.apple.installcoordinationd")) {
					pl_ensure_dir(entry_path, device, 501, 501, 0755);
					memcpy(sub_path, entry_path, elen);
					strcpy(sub_path + elen, "/Library");
					pl_ensure_dir(sub_path, device, 501, 501, 0755);
					strcpy(sub_path + elen, "/Library/InstallCoordination");
					pl_ensure_dir(sub_path, device, 501, 501, 0755);
					strcpy(sub_path + elen, "/Library/Caches");
					pl_ensure_dir(sub_path, device, 501, 501, 0755);
					ix_extra++;
				}

				if (pl_matches_sg_id(entry_path, name, "systemgroup.com.apple.lsd.iconscache")) {
					pl_ensure_dir(entry_path, device, icon_uid, icon_gid, 0755);
					memcpy(sub_path, entry_path, elen);
					strcpy(sub_path + elen, "/Library");
					pl_ensure_dir(sub_path, device, icon_uid, icon_gid, 0755);
					strcpy(sub_path + elen, "/Library/Caches");
					pl_ensure_dir(sub_path, device, icon_uid, icon_gid, 0755);
					strcpy(sub_path + elen, "/Library/Caches/com.apple.IconsCache");
					pl_ensure_dir(sub_path, device, icon_uid, icon_gid, 0755);
					(void)pl_repair_tree(sub_path, device, icon_uid, icon_gid, 0755, 0644, 0);
					icon_repaired++;
				}
			}
		}
		close(fd);
	}

	/* Allow both mobile(501) and _iconservices(276) to traverse /private/var/mobile/Library/Caches
	 * and share the M2V/Mesa shader disk cache, matching var_store_dada.c. */
	(void)pl_ensure_dir("/private/var/mobile", device, 501, 501, 0755);
	(void)pl_ensure_dir("/private/var/mobile/Library", device, 501, 501, 0755);
	(void)pl_ensure_dir("/private/var/mobile/Library/Caches", device, 501, 501, 0755);
	(void)pl_ensure_dir("/private/var/mobile/Library/Caches/com.apple.iconservicesagent", device, icon_uid, icon_gid, 0755);
	(void)pl_ensure_dir("/private/var/mobile/Library/Caches/com.redwood.m2v-shared", device, -1, -1, 0777);
	int shader_touched = pl_repair_tree("/private/var/mobile/Library/Caches/com.redwood.m2v-shared",
	    device, -1, -1, 0777, 0666, 0);
	printf("bootdiag: postload ix_uuid=%d iconservices=%d shader=%d\n", ix_extra, icon_repaired, shader_touched);
}

static void
pl_repair_ui_containers(int device)
{
	static const char *const mobile_dirs[] = {
		"/private/var/mobile/Library/Application Support",
		"/private/var/mobile/Library/Application Support/PRBPosterExtensionDataStore",
		"/private/var/mobile/Library/SpringBoard",
		"/private/var/mobile/Library/Caches/MappedImageCache",
	};
	for (size_t i = 0; i < sizeof(mobile_dirs) / sizeof(mobile_dirs[0]); i++)
		(void)pl_ensure_dir(mobile_dirs[i], device, 501, 501, 0755);

	/* One-time reset of the stale Boot-#1 black-fallback PRBPosterExtensionDataStore
	 * so PosterBoard rebuilds the real iOS 26 default Hero wallpaper with healthy hooks. */
	{
		static const char pmarker[] = "/private/var/db/.dada_poster_reset_v99b";
		static const char pstore[] = "/private/var/mobile/Library/Application Support/PRBPosterExtensionDataStore";
		static const char pback[] = "/private/var/mobile/Library/Application Support/PRBPosterExtensionDataStore.v98-black-backup";
		struct stat pmst, pst;
		if (lstat(pmarker, &pmst) != 0 && lstat(pstore, &pst) == 0 && pst.st_dev == device) {
			int moved = (rename(pstore, pback) == 0);
			if (moved) {
				(void)pl_ensure_dir(pstore, device, 501, 501, 0755);
				(void)rename("/private/var/mobile/Library/Preferences/com.apple.PosterBoard.plist",
				    "/private/var/mobile/Library/Preferences/com.apple.PosterBoard.plist.v98-black-backup");
				(void)rename("/private/var/mobile/Library/Preferences/com.apple.PosterBoard.unprotectedUserDefaults.plist",
				    "/private/var/mobile/Library/Preferences/com.apple.PosterBoard.unprotectedUserDefaults.plist.v98-black-backup");
			}
			int mfd = open(pmarker, O_WRONLY | O_CREAT | O_TRUNC, 0644);
			if (mfd >= 0) {
				static const char tag[] = "v99b\n";
				(void)write(mfd, tag, sizeof(tag) - 1);
				(void)fsync(mfd);
				close(mfd);
			}
			printf("bootdiag: postload poster_reset=%d\n", moved);
		}
	}

	static const char sys_root[] = "/private/var/containers/Data/System";
	int sfd = open(sys_root, O_RDONLY | O_DIRECTORY | IX_NOFOLLOW_ANY, 0);
	if (sfd < 0)
		return;
	char sbuf[2048];
	char pbuf[PL_MAX_PATH];
	off_t spos = 0;
	ssize_t sn;
	int pb_repaired = 0;
	size_t rlen = strlen(sys_root);
	struct stat mst;

	while ((sn = getdirentries(sfd, sbuf, sizeof(sbuf), &spos)) > 0) {
		for (ssize_t i = 0; i < sn;) {
			struct dirent *d = (struct dirent *)(sbuf + i);
			if (d->d_reclen == 0)
				break;
			i += d->d_reclen;
			const char *cname = d->d_name;
			size_t cnlen = strlen(cname);
			if (cname[0] == '.' || rlen + 1 + cnlen + 64 >= sizeof(pbuf))
				continue;
			memcpy(pbuf, sys_root, rlen);
			pbuf[rlen] = '/';
			memcpy(pbuf + rlen + 1, cname, cnlen);
			size_t clen = rlen + 1 + cnlen;

			strcpy(pbuf + clen, "/Library/Caches/com.apple.PaperBoardUI");
			if (lstat(pbuf, &mst) == 0) {
				pbuf[clen] = '\0';
				pl_ensure_dir(pbuf, device, 501, 501, 0755);
				strcpy(pbuf + clen, "/Library");
				pl_ensure_dir(pbuf, device, 501, 501, 0755);
				strcpy(pbuf + clen, "/Library/Caches");
				pl_ensure_dir(pbuf, device, 501, 501, 0755);
				strcpy(pbuf + clen, "/Library/Caches/com.apple.PaperBoardUI");
				(void)pl_repair_tree(pbuf, device, 501, 501, 0755, 0644, 0);
				pb_repaired++;
			}
			strcpy(pbuf + clen, "/Library/Caches/MappedImageCache");
			if (lstat(pbuf, &mst) == 0)
				(void)pl_repair_tree(pbuf, device, 501, 501, 0755, 0644, 0);
		}
	}
	close(sfd);
	if (pb_repaired > 0)
		printf("bootdiag: postload paperboard=%d\n", pb_repaired);
}

static void
pl_stage_extra_launch_daemons(void)
{
	const char *src_dir = in_image("/ExtraLaunchDaemons");
	static const char dst_dir[] = "/AppleInternal/Library/LaunchDaemons";
	static const char *const synth_dirs[] = {
		"/AppleInternal",
		"/AppleInternal/Library",
		"/AppleInternal/Library/LaunchDaemons",
	};
	int sdfd = open(src_dir, O_RDONLY | O_DIRECTORY, 0);
	if (sdfd < 0)
		return;
	for (size_t i = 0; i < sizeof(synth_dirs) / sizeof(synth_dirs[0]); i++) {
		if (sysctlbyname("kern.apfs_synthetic", NULL, NULL, (void *)synth_dirs[i], strlen(synth_dirs[i])) != 0 &&
		    errno != 17 /* EEXIST */) {
			printf("bootdiag: postload apfs_synthetic(%s) errno=%d\n", synth_dirs[i], errno);
			close(sdfd);
			return;
		}
	}
	if (mount("ramfs", dst_dir, 0, NULL) != 0) {
		printf("bootdiag: postload mount %s errno=%d\n", dst_dir, errno);
		close(sdfd);
		return;
	}
	(void)chmod(dst_dir, 0755);
	(void)chown(dst_dir, 0, 0);

	char dbuf[2048], spath[PL_MAX_PATH], dpath[PL_MAX_PATH], fbuf[4096];
	off_t dpos = 0;
	ssize_t dn;
	int staged = 0;
	size_t slen = strlen(src_dir), dlen = strlen(dst_dir);

	while ((dn = getdirentries(sdfd, dbuf, sizeof(dbuf), &dpos)) > 0) {
		for (ssize_t i = 0; i < dn;) {
			struct dirent *d = (struct dirent *)(dbuf + i);
			if (d->d_reclen == 0)
				break;
			i += d->d_reclen;
			const char *name = d->d_name;
			size_t nlen = strlen(name);
			if (name[0] == '.' || !pl_str_has_suffix(name, ".plist"))
				continue;
			if (slen + 1 + nlen + 1 >= sizeof(spath) || dlen + 1 + nlen + 1 >= sizeof(dpath))
				continue;
			memcpy(spath, src_dir, slen);
			spath[slen] = '/';
			memcpy(spath + slen + 1, name, nlen + 1);
			memcpy(dpath, dst_dir, dlen);
			dpath[dlen] = '/';
			memcpy(dpath + dlen + 1, name, nlen + 1);

			int in_fd = open(spath, O_RDONLY, 0);
			if (in_fd < 0)
				continue;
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
				if (r == 0)
					break;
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
	printf("bootdiag: postload extra_daemons=%d\n", staged);
}

static void
dual32_post_load_setup(void)
{
	struct stat st;
	if (lstat("/private/var", &st) != 0 || (st.st_mode & S_IFMT) != S_IFDIR)
		return;
	int device = st.st_dev;
	pl_repair_system_groups(device);
	pl_repair_ui_containers(device);
	mini_sync();
	pl_stage_extra_launch_daemons();
}
