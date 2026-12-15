#import <Foundation/Foundation.h>
#include <dlfcn.h>
#import <dispatch/dispatch.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>

@interface NSObject (MeshFrontBoard)
+ (id)serviceWithDefaultShellEndpoint;
+ (id)optionsWithDictionary:(NSDictionary *)dictionary;
- (void)openApplication:(NSString *)identifier withOptions:(id)options
            completion:(void (^)(id process, NSError *error))completion;
@end

@interface NSObject (MeshApplicationRecords)
+ (id)applicationProxyForIdentifier:(NSString *)identifier;
- (NSURL *)bundleURL;
- (NSURL *)containerURL;
- (NSString *)applicationType;
@end

static NSURL *audit_application(NSString *identifier)
{
    Class proxyClass = NSClassFromString(@"LSApplicationProxy");
    id proxy = [proxyClass respondsToSelector:@selector(applicationProxyForIdentifier:)]
        ? [proxyClass applicationProxyForIdentifier:identifier] : nil;
    NSURL *bundle = [proxy respondsToSelector:@selector(bundleURL)] ? [proxy bundleURL] : nil;
    NSURL *data = [proxy respondsToSelector:@selector(containerURL)] ? [proxy containerURL] : nil;
    NSString *type = [proxy respondsToSelector:@selector(applicationType)] ? [proxy applicationType] : nil;
    printf("APP_AUDIT id=%s bundle_registered=%d container_registered=%d type=%s path=%s\n",
        identifier.UTF8String, bundle != nil, data != nil, type.UTF8String ?: "-", bundle.path.UTF8String ?: "-");
    return bundle;
}

static void open_for_audit(NSString *identifier)
{
    Class serviceClass = NSClassFromString(@"FBSOpenApplicationService");
    Class optionsClass = NSClassFromString(@"FBSOpenApplicationOptions");
    id service = [serviceClass respondsToSelector:@selector(serviceWithDefaultShellEndpoint)]
        ? [serviceClass serviceWithDefaultShellEndpoint] : nil;
    if (![service respondsToSelector:@selector(openApplication:withOptions:completion:)] ||
        ![optionsClass respondsToSelector:@selector(optionsWithDictionary:)]) {
        printf("APP_AUDIT_OPEN id=%s unavailable\n", identifier.UTF8String);
        return;
    }
    id options = [optionsClass optionsWithDictionary:@{}];
    __block BOOL finished = NO;
    [service openApplication:identifier withOptions:options completion:^(id process, NSError *error) {
        dispatch_async(dispatch_get_main_queue(), ^{
            if (finished)
                return;
            NSError *cause = error.userInfo[NSUnderlyingErrorKey];
            printf("APP_AUDIT_OPEN id=%s process=%d domain=%s code=%ld cause=%s cause_code=%ld description=%s reason=%s\n",
                identifier.UTF8String, process != nil, error.domain.UTF8String ?: "-",
                (long)error.code, cause.domain.UTF8String ?: "-", (long)cause.code,
                error.localizedDescription.UTF8String ?: "-", cause.localizedFailureReason.UTF8String ?: "-");
            finished = YES;
        });
    }];
    NSDate *deadline = [NSDate dateWithTimeIntervalSinceNow:5];
    while (!finished && [deadline timeIntervalSinceNow] > 0)
        [NSRunLoop.mainRunLoop runUntilDate:[NSDate dateWithTimeIntervalSinceNow:0.05]];
    if (!finished) {
        finished = YES;
        printf("APP_AUDIT_OPEN id=%s timeout\n", identifier.UTF8String);
    }
}
@interface NSObject (MeshLaunchServices)
+ (id)defaultWorkspace;
- (BOOL)registerApplication:(NSURL *)url;
- (BOOL)registerApplicationDictionary:(NSDictionary *)application;
- (BOOL)openApplicationWithBundleID:(NSString *)identifier;
- (void)openURL:(NSURL *)url configuration:(id)configuration
    completionHandler:(void (^)(NSDictionary *result, NSError *error))completion;
- (NSArray *)allInstalledApplications;
- (NSString *)bundleIdentifier;
@end

static int openAquarium(NSString *fish)
{
    Class workspaceClass = NSClassFromString(@"LSApplicationWorkspace");
    id workspace = [workspaceClass respondsToSelector:@selector(defaultWorkspace)]
        ? [workspaceClass defaultWorkspace] : nil;
    if (![workspace respondsToSelector:@selector(openURL:configuration:completionHandler:)]) {
        puts("AQUARIUM_OPEN unavailable");
        return 4;
    }
    NSURL *url = [NSURL URLWithString:[@"http://127.0.0.1:8080/aquarium/aquarium.html?numFish=" stringByAppendingString:fish]];
    __block BOOL finished = NO;
    __block BOOL opened = NO;
    [workspace openURL:url configuration:nil completionHandler:^(NSDictionary *result, NSError *error) {
        dispatch_async(dispatch_get_main_queue(), ^{
            opened = result != nil && error == nil;
            NSError *cause = error.userInfo[NSUnderlyingErrorKey];
            printf("AQUARIUM_OPEN fish=%s result=%d domain=%s code=%ld cause=%s cause_code=%ld\n",
                fish.UTF8String, opened, error.domain.UTF8String ?: "-", (long)error.code,
                cause.domain.UTF8String ?: "-", (long)cause.code);
            finished = YES;
        });
    }];
    NSDate *deadline = [NSDate dateWithTimeIntervalSinceNow:8];
    while (!finished && [deadline timeIntervalSinceNow] > 0)
        [NSRunLoop.mainRunLoop runUntilDate:[NSDate dateWithTimeIntervalSinceNow:0.05]];
    if (!finished)
        printf("AQUARIUM_OPEN fish=%s timeout\n", fish.UTF8String);
    return opened ? 0 : 5;
}

static int springboard_open(NSString *identifier)
{
    void *services = dlopen("/System/Library/PrivateFrameworks/SpringBoardServices.framework/SpringBoardServices", RTLD_NOW);
    uint32_t (*open_id)(CFStringRef) = services ? dlsym(services, "SBSLaunchApplicationWithIdentifier") : NULL;
    int status = open_id ? (int)open_id((__bridge CFStringRef)identifier) : -1;
    printf("MESH_SBS_OPEN id=%s status=%d\n", identifier.UTF8String, status);
    return status == 0 ? 0 : 4;
}
int main(int argc, char **argv)
{
    @autoreleasepool {
        setvbuf(stdout, NULL, _IOLBF, 0);
        puts("MESH_LAUNCH_BEGIN");
        if (argc == 2 && strcmp(argv[1], "--system-mesh") == 0) {
            NSBundle *app = [NSBundle bundleWithPath:@"/Applications/MeshPresent.app"];
            printf("MESH_SYSTEM_BUNDLE id=%s executable=%d\n",
                app.bundleIdentifier.UTF8String ?: "-", app.executableURL != nil);
            return springboard_open(@"com.dada.meshpresent");
        }
        if (argc == 2 && strcmp(argv[1], "--system-settings") == 0)
            return springboard_open(@"com.apple.Preferences");

        dlopen("/System/Library/Frameworks/MobileCoreServices.framework/MobileCoreServices", RTLD_NOW);
        dlopen("/System/Library/Frameworks/CoreServices.framework/CoreServices", RTLD_NOW);
        if (argc == 2 && (!strcmp(argv[1], "--aquarium-100") || !strcmp(argv[1], "--aquarium-500"))) {
            alarm(12);
            audit_application(@"com.apple.mobilesafari");
            return openAquarium(!strcmp(argv[1], "--aquarium-100") ? @"100" : @"500");
        }
        if (argc == 2 && strcmp(argv[1], "--deb-audit") == 0) {
            alarm(15);
            NSString *identifier = @"com.dada.meshpresent.debtrial";
            NSString *expected = @"/private/var/jb/Applications/MeshPresent.app";
            audit_application(@"com.apple.Preferences");
            NSURL *target = audit_application(identifier);
            if (!target.fileURL || ![target.path.stringByResolvingSymlinksInPath
                                    isEqualToString:expected.stringByResolvingSymlinksInPath]) {
                puts("APP_AUDIT_OPEN skipped: bundle path unverified");
                return 6;
            }
            dlopen("/System/Library/PrivateFrameworks/FrontBoardServices.framework/FrontBoardServices", RTLD_NOW);
            open_for_audit(identifier);
            return 0;
        }
        if (argc == 2 && strcmp(argv[1], "--audit") == 0) {
            dlopen("/System/Library/PrivateFrameworks/FrontBoardServices.framework/FrontBoardServices", RTLD_NOW);
            NSArray<NSString *> *apps = @[@"com.apple.Preferences", @"com.redwood.triangle"];
            for (NSString *identifier in apps)
                audit_application(identifier);
            for (NSString *identifier in apps)
                open_for_audit(identifier);
            return 0;
        }
        Class workspaceClass = NSClassFromString(@"LSApplicationWorkspace");
        if (![workspaceClass respondsToSelector:@selector(defaultWorkspace)]) {
            puts("MESH_LAUNCH_FAIL workspace class");
            return 2;
        }

        id workspace = [workspaceClass defaultWorkspace];
        if (argc == 2 && strcmp(argv[1], "--inventory") == 0) {
            if (setgid(501) != 0 || setuid(501) != 0) {
                perror("MESH_INVENTORY mobile identity");
                return 5;
            }
            workspace = [workspaceClass defaultWorkspace];
            NSArray *apps = [workspace respondsToSelector:@selector(allInstalledApplications)]
                ? [workspace allInstalledApplications] : nil;
            BOOL settings = NO, test = NO;
            for (id app in apps) {
                if (![app respondsToSelector:@selector(bundleIdentifier)])
                    continue;
                NSString *identifier = [app bundleIdentifier];
                settings |= [identifier isEqualToString:@"com.apple.Preferences"];
                test |= [identifier isEqualToString:@"com.dada.meshpresent"];
            }
            printf("MESH_INVENTORY uid=%u count=%lu settings=%d mesh=%d\n",
                getuid(), (unsigned long)apps.count, settings, test);
            audit_application(@"com.apple.Preferences");
            audit_application(@"com.dada.meshpresent");
            return 0;
        }

        if (argc == 2 && strcmp(argv[1], "--triangle") == 0) {
            if (![workspace respondsToSelector:@selector(openApplicationWithBundleID:)]) {
                puts("TRIANGLE_BUNDLE_OPEN unavailable");
                return 4;
            }
            BOOL opened = [workspace openApplicationWithBundleID:@"com.redwood.triangle"];
            printf("TRIANGLE_BUNDLE_OPEN %d\n", opened);
            if (!opened) {
                BOOL control = [workspace openApplicationWithBundleID:@"com.apple.Preferences"];
                printf("TRIANGLE_CONTROL_SETTINGS_OPEN %d\n", control);
            }
            return opened ? 0 : 4;
        }

        NSURL *url = [NSURL fileURLWithPath:@"/redwood/Applications/MeshPresent.app" isDirectory:YES];
        NSBundle *bundle = [NSBundle bundleWithURL:url];
        NSString *identifier = bundle.bundleIdentifier;
        if (![identifier isEqualToString:@"com.dada.meshpresent"] || !bundle.executableURL) {
            puts("MESH_LAUNCH_FAIL bundle");
            return 2;
        }

        BOOL registered = NO;
        if ([workspace respondsToSelector:@selector(registerApplication:)])
            registered = [workspace registerApplication:url];
        if (!registered && [workspace respondsToSelector:@selector(registerApplicationDictionary:)]) {
            NSDictionary *application = @{
                @"CFBundleIdentifier": identifier,
                @"CodeInfoIdentifier": identifier,
                @"ApplicationType": @"System",
                @"Path": url.path,
                @"IsAdHocSigned": @YES,
                @"IsContainerized": @NO,
                @"LSInstallType": @1,
            };
            registered = [workspace registerApplicationDictionary:application];
        }
        printf("MESH_LAUNCH_REGISTERED %d\n", registered);
        if (!registered || ![workspace respondsToSelector:@selector(openApplicationWithBundleID:)])
            return 3;

        BOOL opened = [workspace openApplicationWithBundleID:identifier];
        printf("MESH_LAUNCH_OPEN %d\n", opened);
        return opened ? 0 : 4;
    }
}
