/*
 * dada-import-photo: imports /redwood/share/dmzj-1732721723913.jpg into iOS Photos
 * via PHPhotoLibrary so it appears in the Photos app with proper thumbnails and Photos.sqlite entry.
 */
#import <Foundation/Foundation.h>
#import <Photos/Photos.h>
#include <fcntl.h>
#include <stdarg.h>
#include <stdio.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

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

int
main(void)
{
	@autoreleasepool {
		const char *marker = "/private/var/mobile/.dada_photo_dmzj_v1";
		const char *src = "/redwood/share/dmzj-1732721723913.jpg";
		const char *tmp = "/private/var/tmp/dmzj-1732721723913.jpg";
		struct stat st;

		if (stat(marker, &st) == 0) {
			say("DADA_PHOTO: already imported (%s)\n", marker);
			return 0;
		}
		if (stat(src, &st) != 0) {
			say("DADA_PHOTO: source missing: %s\n", src);
			return 1;
		}

		NSFileManager *fm = [NSFileManager defaultManager];
		NSString *srcPath = [NSString stringWithUTF8String:src];
		NSString *tmpPath = [NSString stringWithUTF8String:tmp];
		[fm removeItemAtPath:tmpPath error:nil];
		NSError *cpErr = nil;
		if (![fm copyItemAtPath:srcPath toPath:tmpPath error:&cpErr]) {
			say("DADA_PHOTO: copy to tmp failed: %s\n", [[cpErr localizedDescription] UTF8String]);
			return 1;
		}
		chown(tmp, 501, 501);
		chmod(tmp, 0644);

		/* Run as mobile (uid=501, gid=501) so PHPhotoLibrary talks to user/501 assetsd cleanly. */
		if (getuid() == 0) {
			(void)setgid(501);
			(void)setuid(501);
		}
		setenv("HOME", "/private/var/mobile", 1);

		NSURL *fileURL = [NSURL fileURLWithPath:tmpPath];
		PHPhotoLibrary *lib = [PHPhotoLibrary sharedPhotoLibrary];
		for (int attempt = 1; attempt <= 6; attempt++) {
			__block NSString *localId = nil;
			NSError *err = nil;
			BOOL ok = [lib performChangesAndWait:^{
				PHAssetChangeRequest *req = [PHAssetChangeRequest creationRequestForAssetFromImageAtFileURL:fileURL];
				localId = req.placeholderForCreatedAsset.localIdentifier;
			} error:&err];
			if (ok) {
				say("DADA_PHOTO: imported ok (attempt %d) id=%s\n",
				    attempt, localId ? [localId UTF8String] : "(none)");
				int mfd = open(marker, O_WRONLY | O_CREAT | O_TRUNC, 0644);
				if (mfd >= 0) {
					const char *idstr = localId ? [localId UTF8String] : "ok";
					(void)write(mfd, idstr, strlen(idstr));
					close(mfd);
				}
				int sfd = open("/private/var/tmp/.dada_need_var_save", O_WRONLY | O_CREAT | O_TRUNC, 0644);
				if (sfd >= 0) {
					close(sfd);
				}
				[fm removeItemAtPath:tmpPath error:nil];
				return 0;
			}
			say("DADA_PHOTO: attempt %d failed: %s (code %ld)\n",
			    attempt, err ? [[err localizedDescription] UTF8String] : "unknown",
			    err ? (long)err.code : -1L);
			sleep(5);
		}
		return 1;
	}
}
