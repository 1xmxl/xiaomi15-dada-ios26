#import <Foundation/Foundation.h>
#include <dlfcn.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/stat.h>

@interface NSObject (DadaLS)
+ (id)defaultWorkspace;
+ (id)applicationProxyForIdentifier:(NSString *)identifier;
- (NSArray *)allApplications;
- (NSURL *)bundleURL;
- (NSURL *)dataContainerURL;
- (BOOL)registerApplication:(NSURL *)url;
- (BOOL)registerApplicationDictionary:(NSDictionary *)application;
+ (id)containerWithIdentifier:(NSString *)identifier createIfNecessary:(BOOL)create existed:(BOOL *)existed error:(NSError **)error;
- (NSURL *)url;
@end

static uint32_t readBE32(const uint8_t *p)
{
    return ((uint32_t)p[0] << 24) | ((uint32_t)p[1] << 16) | ((uint32_t)p[2] << 8) | (uint32_t)p[3];
}

static uint32_t readLE32(const uint8_t *p)
{
    return (uint32_t)p[0] | ((uint32_t)p[1] << 8) | ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
}

/* Extract embedded XML entitlements (CSMAGIC_EMBEDDED_ENTITLEMENTS = 0xfade7171) from thin/fat Mach-O. */
static NSDictionary *extractEntitlements(NSString *exePath)
{
    NSData *data = [NSData dataWithContentsOfFile:exePath options:NSDataReadingMappedIfSafe error:nil];
    if (!data || data.length < 64) return nil;
    const uint8_t *b = (const uint8_t *)data.bytes;
    size_t len = data.length;
    size_t sliceOff = 0, sliceLen = len;

    uint32_t magic = readLE32(b);
    if (magic == 0xbebafeca) { /* FAT_CIGAM */
        uint32_t nfat = readBE32(b + 4);
        for (uint32_t i = 0; i < nfat && 8 + (i + 1) * 20 <= len; i++) {
            uint32_t cputype = readBE32(b + 8 + i * 20);
            if (cputype == 0x0100000c) { /* ARM64 */
                sliceOff = readBE32(b + 8 + i * 20 + 8);
                sliceLen = readBE32(b + 8 + i * 20 + 12);
                break;
            }
        }
    }
    if (sliceOff + 32 > len || sliceOff + sliceLen > len) return nil;
    const uint8_t *m = b + sliceOff;
    if (readLE32(m) != 0xfeedfacf) return nil; /* MH_MAGIC_64 */

    uint32_t ncmds = readLE32(m + 16);
    size_t pos = 32;
    for (uint32_t i = 0; i < ncmds && pos + 8 <= sliceLen; i++) {
        uint32_t cmd = readLE32(m + pos);
        uint32_t cmdsize = readLE32(m + pos + 4);
        if (cmdsize < 8 || pos + cmdsize > sliceLen) break;
        if (cmd == 0x1d && cmdsize >= 16) { /* LC_CODE_SIGNATURE */
            uint32_t csOff = readLE32(m + pos + 8);
            uint32_t csLen = readLE32(m + pos + 12);
            if ((size_t)csOff + 12 <= sliceLen && (size_t)csOff + csLen <= sliceLen) {
                const uint8_t *cs = m + csOff;
                if (readBE32(cs) == 0xfade0cc0) { /* CSMAGIC_EMBEDDED_SIGNATURE */
                    uint32_t count = readBE32(cs + 8);
                    for (uint32_t s = 0; s < count && 12 + (s + 1) * 8 <= csLen; s++) {
                        uint32_t slotType = readBE32(cs + 12 + s * 8);
                        uint32_t slotOff = readBE32(cs + 12 + s * 8 + 4);
                        if (slotType == 5 && (size_t)slotOff + 8 <= csLen) {
                            const uint8_t *eb = cs + slotOff;
                            uint32_t emagic = readBE32(eb);
                            uint32_t elen = readBE32(eb + 4);
                            if (emagic == 0xfade7171 && elen > 8 && (size_t)slotOff + elen <= csLen) {
                                NSData *xml = [NSData dataWithBytes:eb + 8 length:elen - 8];
                                id plist = [NSPropertyListSerialization propertyListWithData:xml options:0 format:NULL error:nil];
                                if ([plist isKindOfClass:[NSDictionary class]]) {
                                    return (NSDictionary *)plist;
                                }
                            }
                        }
                    }
                }
            }
            break;
        }
        pos += cmdsize;
    }
    return nil;
}

static BOOL isRegisteredWithContainer(Class proxyClass, NSString *bid, NSString *expectedPath, BOOL expectContainer)
{
    if (![proxyClass respondsToSelector:@selector(applicationProxyForIdentifier:)]) return NO;
    id proxy = [proxyClass applicationProxyForIdentifier:bid];
    if (!proxy || ![proxy respondsToSelector:@selector(bundleURL)]) return NO;
    NSURL *url = [proxy bundleURL];
    if (!url.fileURL || ![url.path.stringByStandardizingPath isEqualToString:expectedPath]) return NO;
    if (!expectContainer) return YES;
    if (![proxy respondsToSelector:@selector(dataContainerURL)]) return NO;
    NSURL *curl = [proxy dataContainerURL];
    return curl.fileURL && curl.path.length > 0;
}

static BOOL needsContainerForEntitlements(NSDictionary *entitlements, NSString **customIDOut)
{
    if (!entitlements) return YES;
    id noContainer = entitlements[@"com.apple.private.security.no-container"];
    if ([noContainer isKindOfClass:[NSNumber class]] && [noContainer boolValue]) return NO;
    id req = entitlements[@"com.apple.private.security.container-required"];
    if ([req isKindOfClass:[NSNumber class]] && ![req boolValue]) return NO;
    if ([req isKindOfClass:[NSString class]] && ((NSString *)req).length > 0 && customIDOut) {
        *customIDOut = (NSString *)req;
    }
    return YES;
}

static NSDictionary *buildGroupContainers(NSDictionary *entitlements, NSString *key, Class mcmClass)
{
    if (!entitlements || !mcmClass || ![mcmClass respondsToSelector:@selector(containerWithIdentifier:createIfNecessary:existed:error:)]) {
        return nil;
    }
    NSArray *ids = entitlements[key];
    if (![ids isKindOfClass:[NSArray class]] || ids.count == 0) return nil;
    NSMutableDictionary *out = [NSMutableDictionary dictionary];
    for (id gid in ids) {
        if (![gid isKindOfClass:[NSString class]] || !((NSString *)gid).length) continue;
        BOOL existed = NO;
        NSError *err = nil;
        id c = [mcmClass containerWithIdentifier:gid createIfNecessary:YES existed:&existed error:&err];
        NSURL *u = [c respondsToSelector:@selector(url)] ? [c url] : nil;
        if (u.path.length > 0) {
            out[gid] = u.path;
        }
    }
    return out.count ? out : nil;
}

int main(int argc, const char *argv[])
{
    (void)argc;
    (void)argv;
    @autoreleasepool {
        setvbuf(stdout, NULL, _IONBF, 0);
        dlopen("/System/Library/Frameworks/CoreServices.framework/CoreServices", RTLD_NOW);
        dlopen("/System/Library/Frameworks/MobileCoreServices.framework/MobileCoreServices", RTLD_NOW);
        dlopen("/System/Library/PrivateFrameworks/MobileContainerManager.framework/MobileContainerManager", RTLD_NOW);

        Class wsClass = NSClassFromString(@"LSApplicationWorkspace");
        Class proxyClass = NSClassFromString(@"LSApplicationProxy");
        Class mcmClass = NSClassFromString(@"MCMAppDataContainer");
        Class mcmSharedClass = NSClassFromString(@"MCMSharedDataContainer");
        Class mcmSysGroupClass = NSClassFromString(@"MCMSystemDataContainer");
        id workspace = [wsClass respondsToSelector:@selector(defaultWorkspace)] ? [wsClass defaultWorkspace] : nil;
        if (!workspace) {
            printf("DADA_APPS: LSApplicationWorkspace unavailable\n");
            return 1;
        }

        /* One-time clear of stale v15 software-rendered dark icon cache. */
        NSFileManager *fm = [NSFileManager defaultManager];
        NSString *iconStamp = @"/private/var/db/.dada_iconcache_v16";
        if (![fm fileExistsAtPath:iconStamp]) {
            NSArray<NSString *> *caches = @[
                @"/private/var/Caches/com.apple.iconservices.store",
                @"/private/var/containers/Shared/SystemGroup/systemgroup.com.apple.iconservices/Library/Caches/com.apple.iconservices.store",
            ];
            for (NSString *cpath in caches) {
                if ([fm fileExistsAtPath:cpath]) {
                    [fm removeItemAtPath:cpath error:nil];
                }
            }
            [fm createDirectoryAtPath:@"/private/var/db" withIntermediateDirectories:YES attributes:nil error:nil];
            [@"v15\n" writeToFile:iconStamp atomically:YES encoding:NSUTF8StringEncoding error:nil];
            printf("DADA_APPS: cleared stale iconservices cache (v15)\n");
        }

        NSArray *before = [workspace respondsToSelector:@selector(allApplications)] ? [workspace allApplications] : @[];
        printf("DADA_APPS: before=%lu\n", (unsigned long)before.count);

        /* Curated user-facing iOS system apps only (excludes internal Posters/Proxies/Stickers/FTMInternal). */
        NSArray<NSString *> *curated = @[
            @"MobileSafari.app",
            @"Photos.app",
            @"Camera.app",
            @"Calculator.app",
            @"MobileNotes.app",
            @"Files.app",
            @"MobileTimer.app",
            @"AppStore.app",
            @"Weather.app",
            @"Maps.app",
            @"Compass.app",
            @"Contacts.app",
            @"MobileCal.app",
            @"Reminders.app",
            @"VoiceMemos.app",
            @"Measure.app",
            @"Books.app",
            @"Podcasts.app",
            @"Stocks.app",
            @"Passwords.app",
            @"Freeform.app",
            @"MobileSMS.app",
            @"Tips.app",
        ];

        /* One-time full re-registration stamp so every app gets Container + GroupContainers + env vars. */
        NSString *regStamp = @"/private/var/db/.dada_apps_v15_containers";
        BOOL forceAll = ![fm fileExistsAtPath:regStamp];

        int okCount = 0, failCount = 0, skipCount = 0, missingCount = 0;
        for (NSString *name in curated) {
            NSString *appPath = [@"/Applications" stringByAppendingPathComponent:name];
            NSDictionary *info = [NSDictionary dictionaryWithContentsOfFile:[appPath stringByAppendingPathComponent:@"Info.plist"]];
            NSString *bid = [info isKindOfClass:[NSDictionary class]] ? info[@"CFBundleIdentifier"] : nil;
            NSString *exe = [info isKindOfClass:[NSDictionary class]] ? info[@"CFBundleExecutable"] : nil;
            if (![bid isKindOfClass:[NSString class]] || !bid.length || ![exe isKindOfClass:[NSString class]] || !exe.length) {
                missingCount++;
                continue;
            }
            NSString *exePath = [appPath stringByAppendingPathComponent:exe];
            struct stat st;
            if (stat(exePath.fileSystemRepresentation, &st) != 0) {
                missingCount++;
                continue;
            }

            NSDictionary *ent = extractEntitlements(exePath);
            NSString *containerID = bid;
            BOOL containerized = needsContainerForEntitlements(ent, &containerID);

            if (!forceAll && isRegisteredWithContainer(proxyClass, bid, appPath, containerized)) {
                skipCount++;
                continue;
            }

            BOOL reg = NO;
            if ([workspace respondsToSelector:@selector(registerApplicationDictionary:)]) {
                NSMutableDictionary *dict = [NSMutableDictionary dictionary];
                dict[@"ApplicationType"] = @"System";
                dict[@"BundleNameIsLocalized"] = @1;
                dict[@"CFBundleIdentifier"] = bid;
                dict[@"CodeInfoIdentifier"] = bid;
                dict[@"CompatibilityState"] = @0;
                dict[@"Path"] = appPath;
                dict[@"LSInstallType"] = @1;
                dict[@"SignerOrganization"] = @"Apple Inc.";
                dict[@"SignatureVersion"] = @132352;
                dict[@"SignerIdentity"] = @"Apple iPhone OS Application Signing";
                dict[@"IsAdHocSigned"] = @YES;
                dict[@"HasMIDBasedSINF"] = @0;
                dict[@"MissingSINF"] = @0;
                dict[@"FamilyID"] = @0;
                dict[@"IsOnDemandInstallCapable"] = @0;
                dict[@"IsContainerized"] = @(containerized);
                if (ent) {
                    dict[@"Entitlements"] = ent;
                }
                NSString *cpath = nil;
                if (containerized && mcmClass && [mcmClass respondsToSelector:@selector(containerWithIdentifier:createIfNecessary:existed:error:)]) {
                    BOOL existed = NO;
                    NSError *cerr = nil;
                    id container = [mcmClass containerWithIdentifier:containerID createIfNecessary:YES existed:&existed error:&cerr];
                    NSURL *curl = [container respondsToSelector:@selector(url)] ? [container url] : nil;
                    if (curl.path.length > 0) {
                        cpath = curl.path;
                        dict[@"Container"] = cpath;
                    } else {
                        printf("DADA_APPS: container nil for id=%s cid=%s err=%s\n",
                               bid.UTF8String, containerID.UTF8String,
                               cerr ? cerr.localizedDescription.UTF8String : "none");
                    }
                }
                NSString *homeDir = (containerized && cpath.length > 0) ? cpath : @"/var/mobile";
                NSString *tmpDir = (containerized && cpath.length > 0) ? [cpath stringByAppendingPathComponent:@"tmp"] : @"/var/tmp";
                dict[@"EnvironmentVariables"] = @{
                    @"CFFIXED_USER_HOME": homeDir,
                    @"HOME": homeDir,
                    @"TMPDIR": tmpDir,
                };
                NSDictionary *appGroups = buildGroupContainers(ent, @"com.apple.security.application-groups", mcmSharedClass);
                NSDictionary *sysGroups = buildGroupContainers(ent, @"com.apple.security.system-groups", mcmSysGroupClass);
                NSMutableDictionary *allGroups = [NSMutableDictionary dictionary];
                if (appGroups.count) {
                    dict[@"HasAppGroupContainers"] = @YES;
                    [allGroups addEntriesFromDictionary:appGroups];
                }
                if (sysGroups.count) {
                    dict[@"HasSystemGroupContainers"] = @YES;
                    [allGroups addEntriesFromDictionary:sysGroups];
                }
                if (allGroups.count) {
                    dict[@"GroupContainers"] = allGroups;
                }
                reg = [workspace registerApplicationDictionary:dict];
                if (reg && cpath.length > 0) {
                    printf("DADA_APPS: registered id=%s container=%s groups=%lu\n",
                           bid.UTF8String, cpath.UTF8String, (unsigned long)allGroups.count);
                }
            }
            if (!reg && [workspace respondsToSelector:@selector(registerApplication:)]) {
                reg = [workspace registerApplication:[NSURL fileURLWithPath:appPath]];
            }
            if (reg) {
                okCount++;
            } else {
                failCount++;
                printf("DADA_APPS: failed id=%s path=%s\n", bid.UTF8String, appPath.UTF8String);
            }
        }

        if (forceAll && failCount == 0 && okCount > 0) {
            [fm createDirectoryAtPath:@"/private/var/db" withIntermediateDirectories:YES attributes:nil error:nil];
            [@"v15\n" writeToFile:regStamp atomically:YES encoding:NSUTF8StringEncoding error:nil];
        }

        NSArray *after = [workspace respondsToSelector:@selector(allApplications)] ? [workspace allApplications] : @[];
        printf("DADA_APPS: done ok=%d fail=%d skipped=%d missing=%d after=%lu\n",
               okCount, failCount, skipCount, missingCount, (unsigned long)after.count);
    }
    return 0;
}
