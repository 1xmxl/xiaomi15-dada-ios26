#import <Foundation/Foundation.h>
#include <dlfcn.h>
#include <errno.h>
#include <stdio.h>
#include <string.h>
#include <sys/mount.h>
#include <sys/stat.h>
#include <unistd.h>

#ifdef MESH_DEB_TRIAL
static NSString *const appPath = @"/private/var/jb/Applications/MeshPresent.app";
static NSString *const appID = @"com.dada.meshpresent.debtrial";
#else
static NSString *const appPath = @"/Applications/MeshPresent.app";
static NSString *const appID = @"com.dada.meshpresent";
#endif

@interface NSObject (MeshRegistration)
+ (id)defaultWorkspace;
+ (id)applicationProxyForIdentifier:(NSString *)identifier;
- (NSURL *)bundleURL;
- (instancetype)initWithBundleIdentifier:(NSString *)identifier allowPlaceholder:(BOOL)allowPlaceholder error:(NSError **)error;
- (BOOL)registerApplication:(NSURL *)url;
- (BOOL)registerApplicationDictionary:(NSDictionary *)application;
- (BOOL)openApplicationWithBundleID:(NSString *)identifier;
@end

// Foundation may return /var where the package installer used /private/var.
static BOOL samePath(NSString *observed, NSString *expected)
{
    if (!observed.length || !expected.length)
        return NO;
    if ([observed isEqualToString:expected])
        return YES;

    NSString *observedResolved = observed.stringByResolvingSymlinksInPath;
    NSString *expectedResolved = expected.stringByResolvingSymlinksInPath;
    if ([observedResolved isEqualToString:expectedResolved])
        return YES;

    struct stat observedStat, expectedStat;
    return stat(observed.fileSystemRepresentation, &observedStat) == 0 &&
        stat(expected.fileSystemRepresentation, &expectedStat) == 0 &&
        observedStat.st_ino != 0 && observedStat.st_ino == expectedStat.st_ino &&
        observedStat.st_dev == expectedStat.st_dev;
}

static NSString *registeredPath(Class proxyClass, NSString *identifier)
{
    id record = [proxyClass respondsToSelector:@selector(applicationProxyForIdentifier:)]
        ? [proxyClass applicationProxyForIdentifier:identifier] : nil;
    NSURL *url = [record respondsToSelector:@selector(bundleURL)] ? [record bundleURL] : nil;
    NSString *path = url.fileURL ? url.path.stringByStandardizingPath : nil;
#ifdef MESH_DEB_TRIAL
    path = path.stringByResolvingSymlinksInPath;
#endif
    printf("MESH_REGISTER_RECORD id=%s path=%s\n", identifier.UTF8String, path.UTF8String ?: "-");
    return path;
}

#ifdef MESH_DEB_TRIAL
static void readApplicationRecord(NSString *identifier)
{
    Class recordClass = NSClassFromString(@"LSApplicationRecord");
    if (![recordClass instancesRespondToSelector:@selector(initWithBundleIdentifier:allowPlaceholder:error:)]) {
        printf("MESH_REGISTER_LOOKUP_ERROR id=%s api=unavailable\n", identifier.UTF8String);
        return;
    }
    NSError *error = nil;
    id record = [[recordClass alloc] initWithBundleIdentifier:identifier allowPlaceholder:NO error:&error];
    NSError *underlying = error.userInfo[NSUnderlyingErrorKey];
    printf("MESH_REGISTER_LOOKUP_ERROR id=%s record=%d domain=%s code=%ld underlying=%s underlying_code=%ld\n",
           identifier.UTF8String, record != nil, error.domain.UTF8String ?: "-", (long)error.code,
           underlying.domain.UTF8String ?: "-", (long)underlying.code);
}
#endif

static int registerApp(NSString *existingPath, BOOL useBundleMetadata)
{
    if (samePath(existingPath, appPath)) {
        puts("MESH_REGISTER_ALREADY_PRESENT");
        return 0;
    }
    if (existingPath) {
        puts("MESH_REGISTER_FAIL conflicting bundle path");
        return 3;
    }

    NSBundle *bundle = [NSBundle bundleWithPath:appPath];
    NSString *executable = [appPath stringByAppendingPathComponent:@"MeshPresent"];
    NSString *bundleIdentifier = bundle.bundleIdentifier;
    NSString *bundleExecutable = bundle.executablePath;
#ifdef MESH_DEB_TRIAL
    NSURL *infoURL = [NSURL fileURLWithPath:[appPath stringByAppendingPathComponent:@"Info.plist"]];
    NSError *plistError = nil;
    NSDictionary *info = [NSDictionary dictionaryWithContentsOfURL:infoURL error:&plistError];
    NSString *plistIdentifier = info[@"CFBundleIdentifier"];
    NSString *plistExecutable = info[@"CFBundleExecutable"];
    printf("MESH_REGISTER_PREFLIGHT_PLIST id=%s executable=%s domain=%s code=%ld\n",
           [plistIdentifier isKindOfClass:NSString.class] ? plistIdentifier.UTF8String : "-",
           [plistExecutable isKindOfClass:NSString.class] ? plistExecutable.UTF8String : "-",
           plistError.domain.UTF8String ?: "-", (long)plistError.code);
#endif
    BOOL idMatches = [bundleIdentifier isEqualToString:appID];
    BOOL pathMatches = samePath(bundleExecutable, executable);
    const char *executablePath = executable.fileSystemRepresentation;
    struct stat st;
    int statError = stat(executablePath, &st) == 0 ? 0 : errno;
    int accessError = access(executablePath, X_OK) == 0 ? 0 : errno;
    struct statfs filesystem;
    int mountError = statfs(appPath.fileSystemRepresentation, &filesystem) == 0 ? 0 : errno;
    BOOL regular = !statError && S_ISREG(st.st_mode);
    BOOL hasExecuteBits = !statError && (st.st_mode & (S_IXUSR | S_IXGRP | S_IXOTH));
    BOOL noexec = !mountError && (filesystem.f_flags & MNT_NOEXEC);
    printf("MESH_REGISTER_PREFLIGHT_ID expected=%s actual=%s match=%d\n",
           appID.UTF8String, bundleIdentifier.UTF8String ?: "-", idMatches);
    printf("MESH_REGISTER_PREFLIGHT_PATH expected=%s actual=%s match=%d\n",
           executable.UTF8String, bundleExecutable.UTF8String ?: "-", pathMatches);
    printf("MESH_REGISTER_PREFLIGHT_EXEC stat_errno=%d mode=%04o access_errno=%d mount_errno=%d fs=%s noexec=%d\n",
           statError, statError ? 0u : (unsigned)(st.st_mode & 07777), accessError, mountError,
           mountError ? "-" : filesystem.f_fstypename, noexec);
    if (!idMatches || !pathMatches || !regular || !hasExecuteBits || accessError || noexec) {
        puts("MESH_REGISTER_FAIL preflight (see ID, PATH and EXEC above)");
        return 3;
    }

    Class workspaceClass = NSClassFromString(@"LSApplicationWorkspace");
    id workspace = [workspaceClass respondsToSelector:@selector(defaultWorkspace)]
        ? [workspaceClass defaultWorkspace] : nil;
    BOOL submitted;
#ifdef MESH_DEB_TRIAL
    if (useBundleMetadata && [workspace respondsToSelector:@selector(registerApplicationDictionary:)]) {
        NSString *path = appPath.stringByResolvingSymlinksInPath;
        NSDictionary *application = @{
            @"ApplicationType": @"System",
            @"CFBundleIdentifier": appID,
            @"CodeInfoIdentifier": appID,
            @"IsAdHocSigned": @YES,
            @"IsDeletable": @NO,
            @"LSInstallType": @1,
            @"Path": path,
        };
        puts("MESH_REGISTER_REQUEST bundle-metadata");
        submitted = [workspace registerApplicationDictionary:application];
    } else if (!useBundleMetadata && [workspace respondsToSelector:@selector(registerApplication:)]) {
        puts("MESH_REGISTER_REQUEST bundle-url");
        submitted = [workspace registerApplication:bundle.bundleURL];
    } else {
        puts("MESH_REGISTER_FAIL workspace unavailable");
        return 4;
    }
#else
    (void)useBundleMetadata;
    if ([workspace respondsToSelector:@selector(registerApplicationDictionary:)]) {
        NSDictionary *application = @{
            @"ApplicationType": @"System",
            @"CFBundleIdentifier": appID,
            @"CodeInfoIdentifier": appID,
            @"IsAdHocSigned": @YES,
            @"IsDeletable": @NO,
            @"LSInstallType": @1,
            @"Path": appPath,
        };
        puts("MESH_REGISTER_REQUEST dictionary");
        submitted = [workspace registerApplicationDictionary:application];
    } else if ([workspace respondsToSelector:@selector(registerApplication:)]) {
        puts("MESH_REGISTER_REQUEST bundle-url");
        submitted = [workspace registerApplication:bundle.bundleURL];
    } else {
        puts("MESH_REGISTER_FAIL workspace unavailable");
        return 4;
    }
#endif
    printf("MESH_REGISTER_RESPONSE accepted=%d\n", submitted);
    return submitted ? 0 : 5;
}

int main(int argc, char **argv)
{
    @autoreleasepool {
        setvbuf(stdout, NULL, _IOLBF, 0);
        printf("MESH_REGISTER_START pid=%d uid=%u\n", getpid(), getuid());
        if (argc != 2) {
            fputs("Usage: mesh-register --self-test | --check | --register\n", stderr);
            return 2;
        }
        if (strcmp(argv[1], "--self-test") == 0) {
            puts("MESH_REGISTER_SELFTEST_OK");
            return 0;
        }
#ifdef MESH_DEB_TRIAL
        if (strcmp(argv[1], "--lookup-error") == 0) {
            dlopen("/System/Library/Frameworks/CoreServices.framework/CoreServices", RTLD_NOW);
            alarm(12);
            readApplicationRecord(@"com.apple.Preferences");
            readApplicationRecord(@"com.dada.meshpresent");
            readApplicationRecord(appID);
            return 0;
        }
#endif

        BOOL check = strcmp(argv[1], "--check") == 0;
        BOOL useBundleMetadata = NO;
        BOOL openVerified = NO;
        BOOL waitForSession = NO;
#ifdef MESH_DEB_TRIAL
        waitForSession = strcmp(argv[1], "--register-when-ready") == 0;
        useBundleMetadata = waitForSession || strcmp(argv[1], "--register-metadata") == 0;
        openVerified = strcmp(argv[1], "--open-verified") == 0;
#endif
        if (!check && !useBundleMetadata && !openVerified && strcmp(argv[1], "--register") != 0)
            return 2;
        alarm(waitForSession ? 35 : 12);
        dlopen("/System/Library/Frameworks/MobileCoreServices.framework/MobileCoreServices", RTLD_NOW);
        dlopen("/System/Library/Frameworks/CoreServices.framework/CoreServices", RTLD_NOW);
        Class proxyClass = NSClassFromString(@"LSApplicationProxy");
        if (![proxyClass respondsToSelector:@selector(applicationProxyForIdentifier:)]) {
            puts("MESH_REGISTER_FAIL application proxy unavailable");
            return 4;
        }
        if (waitForSession) {
            for (unsigned attempt = 1; attempt <= 12; attempt++) {
                if (registeredPath(proxyClass, @"com.apple.Preferences")) {
                    printf("MESH_REGISTER_SESSION_READY attempt=%u\n", attempt);
                    int status = registerApp(registeredPath(proxyClass, appID), YES);
                    if (status)
                        return status;
                    for (unsigned check = 0; check < 5; check++) {
                        if (samePath(registeredPath(proxyClass, appID), appPath)) {
                            puts("MESH_REGISTER_PATH_VERIFIED 1");
                            return 0;
                        }
                        sleep(1);
                    }
                    puts("MESH_REGISTER_PATH_VERIFIED 0");
                    return 6;
                }
                sleep(2);
            }
            puts("MESH_REGISTER_SESSION_TIMEOUT");
            return 7;
        }
        if (check)
            registeredPath(proxyClass, @"com.apple.Preferences");
        NSString *existingPath = registeredPath(proxyClass, appID);
        if (openVerified) {
            if (!samePath(existingPath, appPath)) {
                puts("MESH_REGISTER_OPEN skipped: bundle path unverified");
                return 6;
            }
            Class workspaceClass = NSClassFromString(@"LSApplicationWorkspace");
            id workspace = [workspaceClass respondsToSelector:@selector(defaultWorkspace)]
                ? [workspaceClass defaultWorkspace] : nil;
            if (![workspace respondsToSelector:@selector(openApplicationWithBundleID:)]) {
                puts("MESH_REGISTER_OPEN unavailable");
                return 4;
            }
            BOOL opened = [workspace openApplicationWithBundleID:appID];
            printf("MESH_REGISTER_OPEN id=%s accepted=%d\n", appID.UTF8String, opened);
            return opened ? 0 : 5;
        }
        if (!check)
            return registerApp(existingPath, useBundleMetadata);
        BOOL verified = samePath(existingPath, appPath);
        printf("MESH_REGISTER_PATH_VERIFIED %d\n", verified);
        return verified ? 0 : 6;
    }
}
