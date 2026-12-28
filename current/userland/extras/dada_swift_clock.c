#include <dirent.h>
#include <dlfcn.h>
#include <fcntl.h>
#include <mach-o/dyld.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/stat.h>
#include <unistd.h>

struct redwood_swift_clock_patch {
    uint64_t slot_a_address;
    uint64_t slot_b_address;
    uint64_t hz_applied;
    uint32_t status;
    uint32_t reserved;
};
#define REDWOOD_AUDIO_PATCH_SWIFT_CLOCK _IOWR('r', 3, struct redwood_swift_clock_patch)

/* Exact 23G90 libswift_Concurrency.dylib 24 MHz (ns * 3 / 125) unslid addresses. */
#define SWIFT_SLOT_A_UNSLID 0x18160c9c8ULL
#define SWIFT_SLOT_B_UNSLID 0x18160ca98ULL

static void rm_tree(const char *path, int depth)
{
    struct stat st;
    if (depth > 6 || lstat(path, &st) != 0) return;
    if (S_ISDIR(st.st_mode)) {
        DIR *d = opendir(path);
        if (d) {
            struct dirent *de;
            char child[512];
            while ((de = readdir(d)) != NULL) {
                if (de->d_name[0] == '.' && (de->d_name[1] == '\0' || (de->d_name[1] == '.' && de->d_name[2] == '\0')))
                    continue;
                int n = snprintf(child, sizeof(child), "%s/%s", path, de->d_name);
                if (n > 0 && (size_t)n < sizeof(child)) rm_tree(child, depth + 1);
            }
            closedir(d);
        }
        rmdir(path);
    } else {
        unlink(path);
    }
}

static void clean_stale_icon_cache_once(void)
{
    static const char *stamp = "/private/var/db/.dada_iconcache_v19";
    struct stat st;
    if (stat(stamp, &st) == 0) return;
    rm_tree("/private/var/Caches/com.apple.iconservices.store", 0);
    rm_tree("/private/var/containers/Shared/SystemGroup/systemgroup.com.apple.iconservices/Library/Caches/com.apple.iconservices.store", 0);
    mkdir("/private/var/db", 0755);
    int fd = open(stamp, O_WRONLY | O_CREAT | O_TRUNC, 0644);
    if (fd >= 0) {
        (void)write(fd, "v19\n", 4);
        close(fd);
    }
    printf("dada-swift-clock: cleared stale iconservices cache before launchd (v19)\n");
}

int main(int argc, const char *argv[])
{
    if (argc > 1 && strcmp(argv[1], "--clean-icons-only") == 0) {
        clean_stale_icon_cache_once();
        return 0;
    }

    void *h = dlopen("/usr/lib/swift/libswift_Concurrency.dylib", RTLD_LAZY | RTLD_NOLOAD);
    if (!h) {
        h = dlopen("/usr/lib/swift/libswift_Concurrency.dylib", RTLD_LAZY);
    }
    intptr_t slide = 0;
    int found = 0;
    uint32_t n = _dyld_image_count();
    for (uint32_t i = 0; i < n; i++) {
        const char *name = _dyld_get_image_name(i);
        if (name && strstr(name, "libswift_Concurrency.dylib")) {
            slide = _dyld_get_image_vmaddr_slide(i);
            found = 1;
            break;
        }
    }
    if (!found) {
        printf("dada-swift-clock: libswift_Concurrency.dylib not found\n");
        return 0;
    }
    int fd = open("/dev/redwood-audio", O_RDWR);
    if (fd < 0) {
        printf("dada-swift-clock: /dev/redwood-audio unavailable\n");
        return 0;
    }
    struct redwood_swift_clock_patch req;
    memset(&req, 0, sizeof(req));
    req.slot_a_address = SWIFT_SLOT_A_UNSLID + (uint64_t)slide;
    req.slot_b_address = SWIFT_SLOT_B_UNSLID + (uint64_t)slide;
    int rc = ioctl(fd, REDWOOD_AUDIO_PATCH_SWIFT_CLOCK, &req);
    close(fd);
    printf("dada-swift-clock: rc=%d status=%u hz=%llu slide=%#llx\n",
           rc, req.status, (unsigned long long)req.hz_applied, (unsigned long long)slide);
    (void)h;
    return 0;
}
