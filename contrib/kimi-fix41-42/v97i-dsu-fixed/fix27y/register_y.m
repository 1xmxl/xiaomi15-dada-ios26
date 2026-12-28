#import <Foundation/Foundation.h>
#import <objc/message.h>
#import <objc/runtime.h>
#include <dlfcn.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

@interface NSObject (Dada23G90Y)
- (id)initWithBundleIdentifier:(NSString *)bid error:(NSError **)e;
- (id)initWithURL:(NSURL *)url error:(NSError **)e;
- (NSString *)bundleIdentifier;
- (NSString *)identifier;
- (NSURL *)bundleURL;
- (NSURL *)executableURL;
- (BOOL)needsDataContainer;
+ (id)sharedInstance;
+ (id)defaultManager;
+ (id)defaultWorkspace;
- (BOOL)deviceHasPersonas;
- (NSString *)enterprisePersonaUniqueString;
- (NSSet *)multiPersonaSADAppBundleIDsWithError:(NSError **)e;
- (NSURL *)realPathForURL:(NSURL *)url ifChildOfURL:(NSURL *)parentURL;
- (id)dataContainerCreatingIfNeeded:(BOOL)create forPersona:(id)persona makeLive:(BOOL)makeLive created:(BOOL *)created error:(NSError **)error;
- (NSSet *)cryptexExtensionKitExtensionsDirectories;
- (id)initWithScanOptions:(unsigned long long)options personaUniqueString:(id)persona;
- (BOOL)_scanExtensionKitLocations:(id)urls withError:(NSError **)err;
- (id)initWithOptions:(unsigned long long)options enumerator:(void (^)(id, NSError *))handler;
- (BOOL)performGatherWithError:(NSError **)e;
+ (id)entryForBundle:(id)b inContainer:(id)c forPersona:(id)p withError:(NSError **)e;
- (BOOL)enumerateCryptexContentWithBlock:(void (^)(id))handler error:(NSError **)error;
@end

static void report(NSString *tag, NSString *step, NSError *e) {
    int fd = open("/dev/console", O_WRONLY | O_NOCTTY | O_NONBLOCK | O_CLOEXEC);
    if (fd < 0) return;
    NSString *s;
    if (e != nil) {
        NSString *u = @"";
        NSError *cause = e.userInfo[NSUnderlyingErrorKey];
        if (cause != nil) {
            u = [NSString stringWithFormat:@" cause=%@:%ld(%@)",
                 cause.domain ?: @"?", (long)cause.code, cause.localizedDescription ?: @""];
        }
        s = [NSString stringWithFormat:@"DADA_WK_Y %@ %@ %@ %ld %@%@\n",
             tag ?: @"?", step ?: @"?", e.domain ?: @"-", (long)e.code,
             e.localizedDescription ?: @"", u];
    } else {
        s = [NSString stringWithFormat:@"DADA_WK_Y %@ %@\n", tag ?: @"?", step ?: @"?"];
    }
    const char *c = s.UTF8String;
    if (c != NULL) (void)write(fd, c, strlen(c));
    close(fd);
}

@interface ScanObserverY : NSObject
@property (atomic) NSUInteger seen;
@end

@implementation ScanObserverY
- (void)errorOccurred:(NSError *)e {
    report(@"observer", @"errorOccurred", e);
}

- (BOOL)scanExecutableBundle:(id)b inContainer:(id)c forPersona:(id)p withError:(NSError **)e {
    (void)e;
    self.seen++;
    NSString *name = nil;
    @try {
        NSURL *burl = [b bundleURL];
        NSURL *eurl = [b executableURL];
        name = [eurl lastPathComponent] ?: [burl lastPathComponent] ?: @"?";

        /* 1. Compare MIFileManager realPathForURL:ifChildOfURL: for both prefixes. */
        id fm = [NSClassFromString(@"MIFileManager") defaultManager];
        NSURL *rp1 = (fm && eurl && burl) ? [fm realPathForURL:eurl ifChildOfURL:burl] : nil;
        NSURL *prebootB = burl ? [NSURL fileURLWithPath:[burl.path stringByReplacingOccurrencesOfString:@"/System/Cryptexes/OS/" withString:@"/private/preboot/Cryptexes/OS/"] isDirectory:YES] : nil;
        NSURL *prebootE = eurl ? [NSURL fileURLWithPath:[eurl.path stringByReplacingOccurrencesOfString:@"/System/Cryptexes/OS/" withString:@"/private/preboot/Cryptexes/OS/"] isDirectory:NO] : nil;
        NSURL *rp2 = (fm && prebootE && prebootB) ? [fm realPathForURL:prebootE ifChildOfURL:prebootB] : nil;
        report(name, [NSString stringWithFormat:@"rp_sys=%@ rp_pre=%@",
                      rp1 ? @"OK" : @"NIL", rp2 ? @"OK" : @"NIL"], nil);

        /* 2. Read-only container lookup (create=NO, makeLive=NO). */
        BOOL needs = [b needsDataContainer];
        BOOL created = NO;
        NSError *cerr = nil;
        id dc = nil;
        if ([b respondsToSelector:@selector(dataContainerCreatingIfNeeded:forPersona:makeLive:created:error:)]) {
            dc = [b dataContainerCreatingIfNeeded:NO forPersona:p makeLive:NO created:&created error:&cerr];
        }
        report(name, [NSString stringWithFormat:@"needs=%d dc_ro=%@ created=%d",
                      needs ? 1 : 0, dc ? NSStringFromClass([dc class]) : @"nil", created ? 1 : 0], cerr);

        /* 3. Actually invoke entryForBundle: (fix27x skipped this!). */
        NSError *eerr = nil;
        id entry = [NSClassFromString(@"MILaunchServicesDatabaseGatherer")
                    entryForBundle:b inContainer:c forPersona:p withError:&eerr];
        report(name, entry ? [NSString stringWithFormat:@"entry=%@", NSStringFromClass([entry class])]
                           : @"entry=NIL", eerr);
    } @catch (NSException *ex) {
        report(name ?: @"?", [NSString stringWithFormat:@"exception=%@ reason=%@", ex.name, ex.reason ?: @""], nil);
    }
    return YES;
}
@end

static void check_id_and_url(NSString *shortName) {
    NSString *bid = [@"com.apple.WebKit." stringByAppendingString:shortName];
    @try {
        Class ls = NSClassFromString(@"LSApplicationExtensionRecord");
        NSError *e = nil;
        id rec = [[ls alloc] initWithBundleIdentifier:bid error:&e];
        report(bid, rec ? @"id=OK" : @"id=FAIL", e);
    } @catch (NSException *ex) {
        report(bid, ex.name ?: @"exc", nil);
    }
}

static void inspect_all(void) {
    @try {
        dlopen("/System/Library/PrivateFrameworks/InstalledContentLibrary.framework/InstalledContentLibrary", RTLD_NOW);
        id cfg = [NSClassFromString(@"MIDaemonConfiguration") sharedInstance];
        BOOL hasP = [cfg respondsToSelector:@selector(deviceHasPersonas)] ? [cfg deviceHasPersonas] : NO;
        report(@"cfg", [NSString stringWithFormat:@"deviceHasPersonas=%d", hasP ? 1 : 0], nil);

        if (hasP) {
            id um = [NSClassFromString(@"MIUserManagement") sharedInstance];
            if (um != nil) {
                NSString *ep = [um enterprisePersonaUniqueString];
                NSError *perr = nil;
                NSSet *sad = [um multiPersonaSADAppBundleIDsWithError:&perr];
                report(@"um", [NSString stringWithFormat:@"enterprise=%@ sad_count=%lu",
                               ep ?: @"nil", (unsigned long)sad.count], perr);
            } else {
                report(@"um", @"MIUserManagement=nil", nil);
            }
        }

        NSSet *dirs = [cfg cryptexExtensionKitExtensionsDirectories];
        report(@"dirs", [NSString stringWithFormat:@"count=%lu", (unsigned long)dirs.count], nil);
        if (dirs.count == 0) return;

        id scanner = [[NSClassFromString(@"MIFilesystemScanner") alloc]
                      initWithScanOptions:0x300 personaUniqueString:nil];
        ScanObserverY *obs = [ScanObserverY new];
        [scanner setDelegate:(id)obs];
        NSError *serr = nil;
        BOOL ok = [scanner _scanExtensionKitLocations:dirs withError:&serr];
        report(@"observer", [NSString stringWithFormat:@"ok=%d callbacks=%lu", ok ? 1 : 0, (unsigned long)obs.seen], serr);

        __block NSUInteger gcount = 0;
        id gather = [[NSClassFromString(@"MILaunchServicesDatabaseGatherer") alloc]
                     initWithOptions:8 enumerator:^(id item, NSError *gerr) {
            gcount++;
            if (gcount <= 8) {
                report(@"gather-item", item ? NSStringFromClass([item class]) : @"nil", gerr);
            }
        }];
        if (gather != nil) {
            NSError *gerr = nil;
            BOOL gok = [gather performGatherWithError:&gerr];
            report(@"gather", [NSString stringWithFormat:@"ok=%d items=%lu", gok ? 1 : 0, (unsigned long)gcount], gerr);
        }
    } @catch (NSException *ex) {
        report(@"inspect", [NSString stringWithFormat:@"exception=%@ reason=%@", ex.name, ex.reason ?: @""], nil);
    }
}

int main(void) {
    @autoreleasepool {
        alarm(120);
        sleep(45);
        dlopen("/System/Library/Frameworks/CoreServices.framework/CoreServices", RTLD_NOW);
        inspect_all();
        for (NSString *n in @[@"Networking", @"WebContent", @"GPU"]) check_id_and_url(n);
        sleep(15);
        for (NSString *n in @[@"Networking", @"WebContent", @"GPU"]) check_id_and_url(n);
    }
    return 0;
}
