/* Linux host regression for Dual32's pre-launchd install directory repair.
 * Run as a regular user in a disposable directory. Emulate ownership only. */
#define _GNU_SOURCE
#include <sys/stat.h>
#include <unistd.h>
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <assert.h>
static int owners, modes, redirected, baddev, fail_chown, fake_zero_mode;
static uid_t owner;
static const char *local(const char *p) {
    assert(!strncmp(p, "/private/var", 12) && !strstr(p, ".."));
    return p + 1;
}
static int test_open(const char *p, int flags, int mode) {
    assert(flags & 0x20000000);
    if (redirected) { errno=ELOOP; return -1; }
    return open(local(p),(flags & ~0x20000000)|O_NOFOLLOW,mode);
}
static int test_fstat(int fd, struct stat *st) {
    int rc=fstat(fd,st);
    if (!rc) {
        st->st_uid=owner; st->st_gid=owner; st->st_dev+=baddev;
        if (fake_zero_mode) st->st_mode &= ~0777;
    }
    return rc;
}
static int mini_syscall(int n,int fd,int arg,int group,int a,int b,int c) {
    if(n==123) {
        assert(arg==501 && group==501);
        if(fail_chown) { errno=EPERM; return -1; }
        owners++; owner=501; return 0;
    }
    assert(n==124); modes++; fake_zero_mode=0; return fchmod(fd,arg);
}
static void mini_sync(void) {}
#define open test_open
#define lstat(p,s) lstat(local(p),s)
#define fstat test_fstat
#define mkdir(p,m) mkdir(local(p),m)
#include "dual32_install.h"
#undef mkdir
#undef open
#undef fstat
#undef lstat
int main(void) {
    char tmp[]="ix-test-XXXXXX"; assert(mkdtemp(tmp) && !chdir(tmp));
    assert(!system("mkdir -p private/var/containers/Shared/SystemGroup"));
    const char *g=local(IX_GROUP), *child=local(IX_GROUP "/Library/InstallCoordination");
    struct stat st;
    ix_restore_directories(); assert(access(g,F_OK)<0);
    assert(!mkdir(g,0500));
    owner=33; ix_restore_directories(); assert(!owners && !modes && access(child,F_OK)<0);
    owner=0; baddev=1; ix_restore_directories(); assert(!owners && !modes);
    baddev=0; redirected=1; ix_restore_directories(); assert(!owners && !modes);
    redirected=0; fail_chown=1; ix_restore_directories(); assert(!owners && !modes);
    fail_chown=0; ix_restore_directories();
    assert(owners==1 && modes==1 && !stat(g,&st) && (st.st_mode & 0777)==0755);
    assert(!stat(child,&st) && S_ISDIR(st.st_mode));
    /* Simulate containermanagerd nobody(-2) mode-0000 Library directory */
    const char *lib=local(IX_GROUP "/Library");
    fake_zero_mode=1;
    owner=(uid_t)-2; ix_restore_directories();
    assert(owners==2 && modes==2 && !stat(lib,&st) && (st.st_mode & 0777)==0755);
    fake_zero_mode=0; owner=501;
    const char *item=local(IX_GROUP "/Library/InstallCoordination/PendingWork.plist");
    FILE *f=fopen(item,"w"); assert(f); fputs("state",f); fclose(f);
    ix_restore_directories(); assert(owners==2 && modes==2 && !stat(item,&st) && st.st_size==5);
    const char *cache=local(IX_GROUP "/Library/Caches");
    owner=0;
    assert(!rmdir(cache) && !symlink("/tmp",cache));
    ix_restore_directories(); assert(!lstat(cache,&st) && S_ISLNK(st.st_mode) && owners==2 && modes==2);
    puts("Dual32 InstallCoordination host checks passed");
}
