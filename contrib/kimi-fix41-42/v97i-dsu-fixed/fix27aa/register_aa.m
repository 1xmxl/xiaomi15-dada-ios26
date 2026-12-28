#import <Foundation/Foundation.h>
#import <objc/message.h>
#import <objc/runtime.h>
#include <dlfcn.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

@interface NSObject (DadaAA)
+ (id)sharedInstance;
- (BOOL)deviceHasPersonas;
- (NSString *)enterprisePersonaUniqueString;
- (NSString *)personalPersonaUniqueString;
- (NSString *)systemPersonaUniqueString;
- (NSString *)primaryPersonaUniqueString;
- (NSSet *)multiPersonaSADAppBundleIDsWithError:(NSError **)e;
- (NSSet *)cryptexExtensionKitExtensionsDirectories;
- (id)initWithScanOptions:(unsigned long long)options personaUniqueString:(id)persona;
- (BOOL)_scanExtensionKitLocations:(id)urls withError:(NSError **)err;
- (id)dataContainerCreatingIfNeeded:(BOOL)create forPersona:(id)persona makeLive:(BOOL)makeLive created:(BOOL *)created error:(NSError **)error;
- (NSURL *)bundleURL;
- (NSURL *)executableURL;
- (NSString *)identifier;
- (id)initWithAppExtensionBundle:(id)b inBundleIdentifier:(NSString *)owner dataContainers:(NSArray *)c;
- (id)bundleRecordWithError:(NSError **)e;
- (NSDictionary *)legacyRecordDictionary;
+ (id)entryForBundle:(id)b inContainer:(id)c forPersona:(id)p withError:(NSError **)e;
@end

static void say(NSString *line) {
    int fd = open("/dev/console", O_WRONLY | O_NOCTTY | O_NONBLOCK | O_CLOEXEC);
    if (fd < 0) return;
    NSString *s = [NSString stringWithFormat:@"DADA_WK_AA %@\n", line];
    const char *c = s.UTF8String;
    if (c != NULL) (void)write(fd, c, strlen(c));
    close(fd);
}

static BOOL (*orig_hasPersonas)(id, SEL);
static BOOL g_force_no_personas = NO;
static BOOL my_hasPersonas(id self, SEL _cmd) {
    if (g_force_no_personas) return NO;
    return orig_hasPersonas ? orig_hasPersonas(self, _cmd) : NO;
}

static NSString *errStr(NSError *e) {
    if (!e) return @"err=nil";
    NSError *u = e.userInfo[NSUnderlyingErrorKey];
    return [NSString stringWithFormat:@"err=%@:%ld(%@)%@",
            e.domain ?: @"?", (long)e.code, e.localizedDescription ?: @"",
            u ? [NSString stringWithFormat:@" cause=%@:%ld(%@)", u.domain ?: @"?", (long)u.code, u.localizedDescription ?: @""] : @""];
}

@interface ObsAA : NSObject
@property (nonatomic, copy) NSString *personalPersona;
@end

@implementation ObsAA
- (void)errorOccurred:(NSError *)e {
    say([NSString stringWithFormat:@"observer %@", errStr(e)]);
}
- (BOOL)scanExecutableBundle:(id)b inContainer:(id)c forPersona:(id)p withError:(NSError **)e {
    (void)e;
    @try {
        NSString *name = [[b executableURL] lastPathComponent] ?: [[b bundleURL] lastPathComponent] ?: @"?";
        Class gatherer = NSClassFromString(@"MILaunchServicesDatabaseGatherer");
        BOOL cr = NO;
        NSError *de = nil;
        id dc = [b dataContainerCreatingIfNeeded:NO forPersona:p makeLive:NO created:&cr error:&de];

        NSError *e1 = nil;
        id r1 = [gatherer entryForBundle:b inContainer:c forPersona:nil withError:&e1];
        say([NSString stringWithFormat:@"%@ p=nil entry=%@ %@", name, r1 ? NSStringFromClass([r1 class]) : @"NIL", errStr(e1)]);

        if (self.personalPersona.length > 0) {
            NSError *e2 = nil;
            id r2 = [gatherer entryForBundle:b inContainer:c forPersona:self.personalPersona withError:&e2];
            say([NSString stringWithFormat:@"%@ p=pers entry=%@ %@", name, r2 ? NSStringFromClass([r2 class]) : @"NIL", errStr(e2)]);
        }

        g_force_no_personas = YES;
        NSError *e3 = nil;
        id r3 = [gatherer entryForBundle:b inContainer:c forPersona:nil withError:&e3];
        g_force_no_personas = NO;
        say([NSString stringWithFormat:@"%@ noPers entry=%@ %@", name, r3 ? NSStringFromClass([r3 class]) : @"NIL", errStr(e3)]);

        if (dc != nil) {
            id ig = [[NSClassFromString(@"MIInstalledInfoGatherer") alloc]
                     initWithAppExtensionBundle:b inBundleIdentifier:nil dataContainers:@[dc]];
            NSError *e4 = nil;
            id rec = [ig bundleRecordWithError:&e4];
            NSUInteger keys = rec && [rec respondsToSelector:@selector(legacyRecordDictionary)] ? [[rec legacyRecordDictionary] count] : 0;
            say([NSString stringWithFormat:@"%@ ig_rec=%@ keys=%lu %@", name, rec ? NSStringFromClass([rec class]) : @"NIL", (unsigned long)keys, errStr(e4)]);
        }
    } @catch (NSException *ex) {
        g_force_no_personas = NO;
        say([NSString stringWithFormat:@"exc %@ %@", ex.name, ex.reason ?: @""]);
    }
    return YES;
}
@end

int main(void) {
    @autoreleasepool {
        alarm(110);
        sleep(45);
        dlopen("/System/Library/Frameworks/CoreServices.framework/CoreServices", RTLD_NOW);
        dlopen("/System/Library/PrivateFrameworks/InstalledContentLibrary.framework/InstalledContentLibrary", RTLD_NOW);

        Class cfgCls = NSClassFromString(@"MIDaemonConfiguration");
        Method m = class_getInstanceMethod(cfgCls, @selector(deviceHasPersonas));
        if (m) orig_hasPersonas = (typeof(orig_hasPersonas))method_setImplementation(m, (IMP)my_hasPersonas);

        id cfg = [cfgCls sharedInstance];
        id um = [NSClassFromString(@"MIUserManagement") sharedInstance];
        NSString *pers = [um respondsToSelector:@selector(personalPersonaUniqueString)] ? [um personalPersonaUniqueString] : nil;
        NSString *sys = [um respondsToSelector:@selector(systemPersonaUniqueString)] ? [um systemPersonaUniqueString] : nil;
        NSString *prim = [um respondsToSelector:@selector(primaryPersonaUniqueString)] ? [um primaryPersonaUniqueString] : nil;
        NSString *ent = [um respondsToSelector:@selector(enterprisePersonaUniqueString)] ? [um enterprisePersonaUniqueString] : nil;
        say([NSString stringWithFormat:@"hasP=%d pers=%@ sys=%@ prim=%@ ent=%@",
             [cfg deviceHasPersonas] ? 1 : 0, pers ?: @"nil", sys ?: @"nil", prim ?: @"nil", ent ?: @"nil"]);

        NSSet *dirs = [cfg cryptexExtensionKitExtensionsDirectories];
        id scanner = [[NSClassFromString(@"MIFilesystemScanner") alloc] initWithScanOptions:0x300 personaUniqueString:nil];
        ObsAA *obs = [ObsAA new];
        obs.personalPersona = pers;
        [scanner setDelegate:(id)obs];
        NSError *serr = nil;
        BOOL ok = [scanner _scanExtensionKitLocations:dirs withError:&serr];
        say([NSString stringWithFormat:@"scan ok=%d %@", ok ? 1 : 0, errStr(serr)]);
    }
    return 0;
}
