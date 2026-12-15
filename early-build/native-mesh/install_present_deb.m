#import <Foundation/Foundation.h>
#include <CommonCrypto/CommonDigest.h>
#include <spawn.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mount.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <unistd.h>

// The SDK exports libarchive's C API but omits its headers.
struct archive;
struct archive_entry;
extern struct archive *archive_read_new(void);
extern int archive_read_support_format_ar(struct archive *);
extern int archive_read_support_format_tar(struct archive *);
extern int archive_read_support_filter_gzip(struct archive *);
extern int archive_read_open_memory(struct archive *, const void *, size_t);
extern int archive_read_next_header(struct archive *, struct archive_entry **);
extern ssize_t archive_read_data(struct archive *, void *, size_t);
extern int archive_read_free(struct archive *);
extern const char *archive_entry_pathname(struct archive_entry *);
extern int64_t archive_entry_size(struct archive_entry *);
extern unsigned int archive_entry_filetype(struct archive_entry *);
extern unsigned int archive_entry_perm(struct archive_entry *);

static NSString *const applications = @"/private/var/jb/Applications";
static NSString *const appName = @"MeshPresent.app";
static NSString *const packagePath = @"/redwood/share/mesh-present.deb";
static const char memberPrefix[] = "./var/jb/Applications/MeshPresent.app/";

static NSData *readEntry(struct archive *reader, struct archive_entry *entry)
{
    int64_t size = archive_entry_size(entry);
    if (size < 0 || size > 1024 * 1024 || archive_entry_filetype(entry) != 0100000)
        return nil;
    NSMutableData *result = [NSMutableData dataWithLength:(NSUInteger)size];
    for (NSUInteger done = 0; done < result.length;) {
        ssize_t count = archive_read_data(reader, (char *)result.mutableBytes + done, result.length - done);
        if (count <= 0)
            return nil;
        done += (NSUInteger)count;
    }
    return result;
}

static NSData *readPayload(NSData *deb)
{
    struct archive *reader = archive_read_new();
    if (!reader)
        return nil;
    NSData *result = nil;
    if (archive_read_support_format_ar(reader) == 0 &&
        archive_read_open_memory(reader, deb.bytes, deb.length) == 0) {
        const char *names[] = {"debian-binary", "control.tar.gz", "data.tar.gz"};
        struct archive_entry *entry;
        NSData *members[3] = {nil, nil, nil};
        for (unsigned index = 0; index < 3; index++) {
            if (archive_read_next_header(reader, &entry) != 0)
                break;
            const char *name = archive_entry_pathname(entry);
            if (!name || strcmp(name, names[index]) != 0)
                break;
            members[index] = readEntry(reader, entry);
            if (!members[index])
                break;
        }
        NSData *version = [@"2.0\n" dataUsingEncoding:NSASCIIStringEncoding];
        if ([members[0] isEqualToData:version] && members[1].length && members[2].length &&
            archive_read_next_header(reader, &entry) == 1)
            result = members[2];
    }
    archive_read_free(reader);
    return result;
}

static NSDictionary *appFiles(NSData *payload)
{
    struct archive *reader = archive_read_new();
    if (!reader)
        return nil;
    NSDictionary *permissions = @{
        @"Info.plist": @0644, @"MeshPresent": @0755, @"mesh.metallib": @0644,
        @"MeshIcon60@2x.png": @0644, @"MeshIcon60@3x.png": @0644,
        @"_CodeSignature/CodeResources": @0644,
    };
    NSMutableDictionary *files = [NSMutableDictionary dictionary];
    int status = -1;
    if (archive_read_support_filter_gzip(reader) == 0 && archive_read_support_format_tar(reader) == 0 &&
        archive_read_open_memory(reader, payload.bytes, payload.length) == 0) {
        struct archive_entry *entry;
        while ((status = archive_read_next_header(reader, &entry)) == 0) {
            const char *path = archive_entry_pathname(entry);
            if (!path || strncmp(path, memberPrefix, sizeof(memberPrefix) - 1) != 0)
                break;
            NSString *name = [NSString stringWithUTF8String:path + sizeof(memberPrefix) - 1];
            NSNumber *mode = name ? permissions[name] : nil;
            if (!mode || files[name] || archive_entry_perm(entry) != mode.unsignedIntValue)
                break;
            NSData *data = readEntry(reader, entry);
            if (!data.length)
                break;
            files[name] = data;
        }
    }
    archive_read_free(reader);
    return status == 1 && files.count == permissions.count ? files : nil;
}

static BOOL exactDigest(NSData *file, const char *expected)
{
    if (strlen(expected) != CC_SHA256_DIGEST_LENGTH * 2)
        return NO;
    unsigned char digest[CC_SHA256_DIGEST_LENGTH];
    char hex[CC_SHA256_DIGEST_LENGTH * 2 + 1];
    CC_SHA256(file.bytes, (CC_LONG)file.length, digest);
    for (unsigned index = 0; index < sizeof(digest); index++)
        snprintf(hex + index * 2, 3, "%02x", digest[index]);
    return strcmp(hex, expected) == 0;
}

static BOOL installFiles(NSDictionary<NSString *, NSData *> *files, NSError **error)
{
    NSFileManager *manager = NSFileManager.defaultManager;
    for (NSString *path in @[@"/private/var/jb", applications]) {
        NSDictionary *attributes = [manager attributesOfItemAtPath:path error:nil];
        if (attributes && ![attributes[NSFileType] isEqualToString:NSFileTypeDirectory])
            return NO;
        if (!attributes && ![manager createDirectoryAtPath:path withIntermediateDirectories:NO attributes:nil error:error])
            return NO;
    }

    NSString *destination = [applications stringByAppendingPathComponent:appName];
    NSString *staging = [applications stringByAppendingPathComponent:NSUUID.UUID.UUIDString];
    NSString *signature = [staging stringByAppendingPathComponent:@"_CodeSignature"];
    if (![manager createDirectoryAtPath:signature withIntermediateDirectories:YES attributes:nil error:error])
        return NO;
    BOOL done = YES;
    for (NSString *name in files) {
        NSString *path = [staging stringByAppendingPathComponent:name];
        NSNumber *mode = [name isEqualToString:@"MeshPresent"] ? @0755 : @0644;
        if (![files[name] writeToFile:path options:NSDataWritingWithoutOverwriting error:error] ||
            ![manager setAttributes:@{NSFilePosixPermissions: mode} ofItemAtPath:path error:error]) {
            done = NO;
            break;
        }
        struct stat file;
        if (lstat(path.fileSystemRepresentation, &file) != 0 || !S_ISREG(file.st_mode) ||
            (file.st_mode & 07777) != mode.unsignedIntValue ||
            ![[NSData dataWithContentsOfFile:path] isEqualToData:files[name]]) {
            printf("MESH_DEB_FAIL readback component=%s\n", name.UTF8String);
            done = NO;
            break;
        }
    }
    if (done)
        done = [manager moveItemAtPath:staging toPath:destination error:error];
    if (!done)
        [manager removeItemAtPath:staging error:nil];
    return done;
}

static BOOL temporaryDataVolume(void)
{
    struct statfs filesystem;
    return statfs("/private/var", &filesystem) == 0 &&
        strcmp(filesystem.f_fstypename, "ramfs") == 0 &&
        strcmp(filesystem.f_mntonname, "/private/var") == 0 &&
        !(filesystem.f_flags & MNT_RDONLY);
}

static int probeExecution(void)
{
    if (!temporaryDataVolume()) {
        puts("MESH_DEB_RAM_EXEC_FAIL writable ramfs not found");
        return 5;
    }

    char directory[] = "/private/var/.mesh-exec.XXXXXX";
    if (!mkdtemp(directory)) {
        perror("MESH_DEB_RAM_EXEC_FAIL mkdtemp");
        return 7;
    }
    NSFileManager *manager = NSFileManager.defaultManager;
    NSString *folder = [manager stringWithFileSystemRepresentation:directory length:strlen(directory)];
    NSString *path = [folder stringByAppendingPathComponent:@"mesh-deb-install"];
    NSError *error = nil;
    int result = 7;
    if ([manager copyItemAtPath:@"/redwood/bin/mesh-deb-install" toPath:path error:&error] &&
        chmod(path.fileSystemRepresentation, 0755) == 0) {
        char *childArgv[] = {(char *)path.fileSystemRepresentation, "--exec-child", NULL};
        char *childEnvironment[] = {NULL};
        pid_t child;
        int spawnError = posix_spawn(&child, path.fileSystemRepresentation, NULL, NULL, childArgv, childEnvironment);
        int status = -1;
        if (!spawnError && waitpid(child, &status, 0) == child && WIFEXITED(status) && WEXITSTATUS(status) == 0) {
            puts("MESH_DEB_RAM_EXEC_OK");
            result = 0;
        } else {
            printf("MESH_DEB_RAM_EXEC_FAIL spawn_errno=%d child_status=%d\n", spawnError, status);
        }
    } else {
        printf("MESH_DEB_RAM_EXEC_FAIL copy domain=%s code=%ld\n", error.domain.UTF8String ?: "-", (long)error.code);
    }
    [manager removeItemAtPath:folder error:nil];
    return result;
}

int main(int argc, char **argv)
{
    @autoreleasepool {
        setvbuf(stdout, NULL, _IOLBF, 0);
        if (argc != 2)
            return 2;
        if (strcmp(argv[1], "--exec-child") == 0) {
            puts("MESH_DEB_RAM_EXEC_CHILD");
            return 0;
        }
        if (strcmp(argv[1], "--probe-ramfs") == 0)
            return probeExecution();
        puts("MESH_DEB_START");
        NSError *error = nil;
        NSData *deb = [NSData dataWithContentsOfFile:packagePath options:0 error:&error];
        if (!deb.length || deb.length > 1024 * 1024 || !exactDigest(deb, argv[1])) {
            puts("MESH_DEB_FAIL package checksum");
            return 3;
        }
        NSData *payload = readPayload(deb);
        NSDictionary *files = payload ? appFiles(payload) : nil;
        if (!files) {
            puts("MESH_DEB_FAIL archive content");
            return 4;
        }
        printf("MESH_DEB_ARCHIVE_OK files=%lu\n", (unsigned long)files.count);
        if (!temporaryDataVolume()) {
            puts("MESH_DEB_FAIL writable ramfs not found");
            return 5;
        }
        if (!installFiles(files, &error)) {
            printf("MESH_DEB_FAIL file install domain=%s code=%ld\n",
                   error.domain.UTF8String ?: "-", (long)error.code);
            return 6;
        }
        puts("MESH_DEB_FILES_INSTALLED");
        return 0;
    }
}
