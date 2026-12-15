/* Snapshot the render server's fixed-size GPU trace for the existing export job. */
#include <errno.h>
#include <fcntl.h>
#include <inttypes.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

enum { RECORD_BYTES = 72, MAX_TRACE_BYTES = 64 * 1024 * 1024 };

static const char *const sources[] = {
    "/private/var/mobile/Library/Caches/com.apple.backboardd/m2v/frames.trace",
    "/private/var/root/Library/Caches/com.apple.backboardd/m2v/frames.trace",
    "/private/var/tmp/NativeAdrenoMetal.trace/frames.trace",
};
static const char directory[] = "/private/var/tmp/dada-frame-export";
static const char filename[] = "frames.trace";
static const char temporary[] = "snapshot.tmp";

static int snapshot(int source, int target, off_t length)
{
    unsigned char data[4096];

    while (length > 0) {
        size_t count = (size_t)length < sizeof(data) ? (size_t)length : sizeof(data);
        ssize_t got = read(source, data, count);
        if (got < 0 && errno == EINTR)
            continue;
        if (got <= 0)
            return -1;
        for (ssize_t offset = 0; offset < got;) {
            ssize_t wrote = write(target, data + offset, (size_t)(got - offset));
            if (wrote < 0 && errno == EINTR)
                continue;
            if (wrote <= 0)
                return -1;
            offset += wrote;
        }
        length -= got;
    }
    return 0;
}

static int save_snapshot(int folder, const char *name, int source, off_t length)
{
    int target = openat(folder, temporary, O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW, 0600);
    if (target < 0)
        return -1;
    int result = lseek(source, 0, SEEK_SET) == 0 ? snapshot(source, target, length) : -1;
    if (close(target) != 0)
        result = -1;
    if (result == 0)
        result = renameat(folder, temporary, folder, name);
    if (result != 0)
        unlinkat(folder, temporary, 0);
    return result;
}

static int emit_pipeline_row(char *line, size_t length, uint32_t pid, unsigned index)
{
    if (strncmp(line, "R ", 2) != 0)
        return 0;
    unsigned long long ms, thread, usec;
    int main_thread, ok, descriptor = -1;
    if (sscanf(line, "R u=%llu tid=%llu main=%d us=%llu ok=%d%n",
               &ms, &thread, &main_thread, &usec, &ok, &descriptor) != 5 ||
        descriptor < 0 || line[descriptor] != ' ' || ms == 0 || thread == 0 ||
        (main_thread != 0 && main_thread != 1) || (ok != 0 && ok != 1))
        return -1;
    char *spec = line + descriptor + 1;
    char *label = strstr(spec, " label=");
    if (label == NULL)
        return -1;
    *label = '\0';
    char *cost = strstr(spec, " cpu=");
    char *cache = strstr(spec, " cache loaded=");
    unsigned long long cpu = 0, system = 0, loaded = 0, translated = 0, written = 0;
    long long faults = 0, pageins = 0, switches = 0;
    int has_cpu = cost != NULL &&
        sscanf(cost, " cpu=%llu sys=%llu flt=%lld pin=%lld csw=%lld",
               &cpu, &system, &faults, &pageins, &switches) == 5;
    int has_cache = cache != NULL &&
        sscanf(cache, " cache loaded=%llu translated=%llu written-bytes=%llu",
               &loaded, &translated, &written) == 3;
    const char *spec_end = cost != NULL ? cost : cache != NULL ? cache : label;
    uint64_t signature = UINT64_C(14695981039346656037);
    for (const char *at = spec; at < spec_end; at++) {
        signature ^= (unsigned char)*at;
        signature *= UINT64_C(1099511628211);
    }
    *label = ' ';
    const char *label_end = line + length - 1;
    for (const char *part = strstr(label, " | "); part != NULL; part = strstr(part + 3, " | ")) {
        label_end = part;
        if (strncmp(part, " | refused ", 11) == 0)
            break;
    }
    for (const char *at = label; at < label_end; at++) {
        signature ^= (unsigned char)*at;
        signature *= UINT64_C(1099511628211);
    }
    printf("PIPELINE_JOURNAL_ROW pid=%" PRIu32 " row=%u start_ms=%llu tid=%llu main=%d "
           "duration_us=%llu ok=%d descriptor=%016" PRIx64
           " cpu=%d/%llu/%llu/%lld/%lld/%lld cache=%d/%llu/%llu/%llu\n",
           pid, index, ms, thread, main_thread, usec, ok, signature,
           has_cpu, cpu, system, faults, pageins, switches, has_cache, loaded, translated, written);
    return 1;
}

static uint32_t frame_renderer_pid(int source, off_t length)
{
    enum { WORDS = RECORD_BYTES / sizeof(uint32_t) };
    uint32_t records[128 * WORDS];
    length -= length % RECORD_BYTES;
    /* Producer threads can enqueue stage events before the version record. */
    for (off_t offset = 0; offset < length;) {
        size_t size = length - offset < (off_t)sizeof(records)
            ? (size_t)(length - offset) : sizeof(records);
        ssize_t got = pread(source, records, size, offset);
        if (got < 0 && errno == EINTR)
            continue;
        if (got < RECORD_BYTES || got % RECORD_BYTES != 0)
            break;
        for (size_t at = 0; at < (size_t)got / sizeof(uint32_t); at += WORDS) {
            if (records[at] == 0 && records[at + 13] == 2 && records[at + 11] != 0)
                return records[at + 11];
        }
        offset += got;
    }
    return 0;
}

/* The version record and journal belong to the same live renderer. */
static void export_pipeline_journal(int source, off_t length, int destination)
{
    enum { MAX_JOURNAL = 4 * 1024 * 1024, MAX_RECORDS = 2048 };
    static const char folder[] = "/private/var/tmp/NativeAdrenoMetal.trace";
    uint32_t pid = frame_renderer_pid(source, length);
    if (pid == 0) {
        puts("PIPELINE_JOURNAL_FAILURE frame_header");
        return;
    }
    char name[32];
    snprintf(name, sizeof(name), "pipelines-%" PRIu32 ".log", pid);
    int dir = open(folder, O_RDONLY | O_DIRECTORY | O_NOFOLLOW);
    if (dir < 0) {
        printf("PIPELINE_JOURNAL_FAILURE directory errno=%d\n", errno);
        return;
    }
    int fd = openat(dir, name, O_RDONLY | O_NOFOLLOW | O_NONBLOCK);
    int open_error = errno;
    close(dir);
    if (fd < 0) {
        printf("PIPELINE_JOURNAL_FAILURE file pid=%" PRIu32 " errno=%d\n", pid, open_error);
        return;
    }
    struct stat info;
    if (fstat(fd, &info) != 0 || !S_ISREG(info.st_mode) ||
        info.st_size <= 0 || info.st_size > MAX_JOURNAL) {
        puts("PIPELINE_JOURNAL_FAILURE file_size");
        close(fd);
        return;
    }
    if (destination >= 0) {
        static const char raw_name[] = "pipelines.log";
        if (save_snapshot(destination, raw_name, fd, info.st_size) != 0) {
            puts("PIPELINE_JOURNAL_FAILURE snapshot");
            close(fd);
            return;
        }
        close(fd);
        fd = openat(destination, raw_name, O_RDONLY | O_NOFOLLOW);
        if (fd < 0) {
            puts("PIPELINE_JOURNAL_FAILURE reopen");
            return;
        }
    }
    FILE *journal = fdopen(fd, "r");
    if (journal == NULL) {
        puts("PIPELINE_JOURNAL_FAILURE stream");
        close(fd);
        return;
    }
    printf("PIPELINE_JOURNAL_BEGIN pid=%" PRIu32 " clock=uptime_ms bytes=%lld\n",
           pid, (long long)info.st_size);
    char line[16384];
    unsigned records = 0, malformed = 0;
    off_t remaining = info.st_size;
    while (remaining > 0 && records < MAX_RECORDS) {
        int limit = remaining < (off_t)sizeof(line) ? (int)remaining + 1 : (int)sizeof(line);
        if (fgets(line, limit, journal) == NULL)
            break;
        size_t length = strlen(line);
        if (length == 0 || line[length - 1] != '\n') {
            /* A partial or oversized row cannot be identified reliably. */
            malformed++;
            break;
        }
        remaining -= (off_t)length;
        int result = emit_pipeline_row(line, length, pid, records + 1);
        if (result < 0)
            malformed++;
        else
            records += (unsigned)result;
    }
    printf("PIPELINE_JOURNAL_END pid=%" PRIu32 " rows=%u malformed=%u complete=%d\n",
           pid, records, malformed, remaining == 0 && !ferror(journal));
    fclose(journal);
}

int main(int argc, char **argv)
{
    int raw_journal = argc == 2 && strcmp(argv[1], "--pipeline-journal-full") == 0;
    int journal = raw_journal || (argc == 2 && strcmp(argv[1], "--pipeline-journal") == 0);
    if (argc != 1 && !journal)
        return 2;
    if (journal)
        setvbuf(stdout, NULL, _IOLBF, 0);
    struct stat metadata;
    int source = -1;
    for (unsigned i = 0; i < sizeof(sources) / sizeof(sources[0]); i++) {
        source = open(sources[i], O_RDONLY | O_NOFOLLOW | O_NONBLOCK);
        if (source >= 0 && fstat(source, &metadata) == 0 && S_ISREG(metadata.st_mode) &&
            metadata.st_size >= RECORD_BYTES && metadata.st_size <= MAX_TRACE_BYTES)
            break;
        if (source < 0)
            fprintf(stderr, "FRAME_TRACE_SOURCE index=%u open_errno=%d\n", i, errno);
        else
            fprintf(stderr, "FRAME_TRACE_SOURCE index=%u unusable trace file\n", i);
        if (source >= 0)
            close(source);
        source = -1;
    }
    if (source < 0) {
        fputs("FRAME_TRACE_FAIL no bounded renderer trace\n", stderr);
        return 2;
    }

    if (mkdir(directory, 0700) != 0 && errno != EEXIST) {
        perror("FRAME_TRACE_FAIL mkdir");
        close(source);
        return 2;
    }
    int folder = open(directory, O_RDONLY | O_DIRECTORY | O_NOFOLLOW);
    if (folder < 0 || fstat(folder, &metadata) != 0 ||
        metadata.st_uid != geteuid() || (metadata.st_mode & 077) != 0) {
        fputs("FRAME_TRACE_FAIL invalid export directory\n", stderr);
        if (folder >= 0)
            close(folder);
        close(source);
        return 2;
    }

    off_t bytes = lseek(source, 0, SEEK_END);
    if (bytes > 0)
        bytes -= bytes % RECORD_BYTES;
    int result = bytes >= RECORD_BYTES && bytes <= MAX_TRACE_BYTES
        ? save_snapshot(folder, filename, source, bytes) : -1;
    if (result == 0 && journal)
        export_pipeline_journal(source, bytes, raw_journal ? folder : -1);
    close(folder);
    close(source);
    if (result != 0) {
        fputs("FRAME_TRACE_FAIL snapshot\n", stderr);
        return 2;
    }
    printf("FRAME_TRACE_READY bytes=%lld records=%lld\n",
        (long long)bytes, (long long)bytes / RECORD_BYTES);
    return 0;
}
