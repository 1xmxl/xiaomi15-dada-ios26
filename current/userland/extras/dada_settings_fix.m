#import <Foundation/Foundation.h>
#include <dirent.h>
#include <objc/message.h>
#include <objc/runtime.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mount.h>
#include <sys/stat.h>

/*
 * Lightweight Preferences-only companion library for Xiaomi 15 iOS 26 (23G90):
 *   1. Guards +[NSURL fileURLWithPath*] against nil/empty paths (prevents StorageSettingsUI SIGABRT).
 *   2. Provides real statfs("/") + statfs("/private/var") capacity to SASupport, SAVolumeSizer,
 *      STStorageDiskMonitor, and PSGAboutDataSource.
 *   3. Populates SAAppSizerResults via bounded POSIX opendir/lstat (per-app cap 800, depth 4,
 *      global budget 12000, no symlink following) with com.apple.fakeapp.System / SystemData
 *      and calls populateAppsData so "iPhone Storage" renders real usage bars and app list.
 *   4. Short-circuits hardware-less CRPairedVehicleManager so Notifications / CarPlay never stalls.
 */

static void dada_query_disk_stats(uint64_t *totalOut, uint64_t *usedOut, uint64_t *freeOut, uint64_t *rootUsedOut)
{
    struct statfs rfs, vfs;
    uint64_t rootTotal = 0, rootUsed = 0;
    uint64_t varTotal = 0, varFree = 0, varUsed = 0;

    if (statfs("/", &rfs) == 0 && rfs.f_bsize > 0) {
        rootTotal = (uint64_t)rfs.f_blocks * (uint64_t)rfs.f_bsize;
        uint64_t rfree = (uint64_t)rfs.f_bavail * (uint64_t)rfs.f_bsize;
        rootUsed = rootTotal > rfree ? (rootTotal - rfree) : 0;
    }
    if (statfs("/private/var", &vfs) == 0 && vfs.f_bsize > 0) {
        varTotal = (uint64_t)vfs.f_blocks * (uint64_t)vfs.f_bsize;
        varFree = (uint64_t)vfs.f_bavail * (uint64_t)vfs.f_bsize;
        varUsed = varTotal > varFree ? (varTotal - varFree) : 0;
    }
    uint64_t total = rootTotal + varTotal;
    uint64_t used = rootUsed + varUsed;
    uint64_t freeBytes = varFree;
    if (total < used + freeBytes) {
        total = used + freeBytes;
    }
    if (total == 0) {
        total = 64ULL << 30;
        used = 12ULL << 30;
        freeBytes = 52ULL << 30;
        rootUsed = 10ULL << 30;
    }
    if (totalOut) *totalOut = total;
    if (usedOut) *usedOut = used;
    if (freeOut) *freeOut = freeBytes;
    if (rootUsedOut) *rootUsedOut = rootUsed;
}

static uint64_t dada_dir_size(const char *path, int depth, int *appBudget, int *globalBudget)
{
    if (!path || !*path || depth > 4 || *appBudget <= 0 || *globalBudget <= 0) {
        return 0;
    }
    struct stat st;
    if (lstat(path, &st) != 0) {
        return 0;
    }
    if (S_ISLNK(st.st_mode)) {
        return 0;
    }
    if (!S_ISDIR(st.st_mode)) {
        return st.st_blocks > 0 ? (uint64_t)st.st_blocks * 512ULL : (uint64_t)st.st_size;
    }
    DIR *dir = opendir(path);
    if (!dir) {
        return 0;
    }
    uint64_t total = 0;
    struct dirent *de;
    char child[1024];
    while ((de = readdir(dir)) != NULL && *appBudget > 0 && *globalBudget > 0) {
        if (de->d_name[0] == '.' && (de->d_name[1] == '\0' || (de->d_name[1] == '.' && de->d_name[2] == '\0'))) {
            continue;
        }
        (*appBudget)--;
        (*globalBudget)--;
        int n = snprintf(child, sizeof(child), "%s/%s", path, de->d_name);
        if (n <= 0 || (size_t)n >= sizeof(child)) {
            continue;
        }
        struct stat cst;
        if (lstat(child, &cst) != 0 || S_ISLNK(cst.st_mode)) {
            continue;
        }
        if (S_ISDIR(cst.st_mode)) {
            total += dada_dir_size(child, depth + 1, appBudget, globalBudget);
        } else {
            total += cst.st_blocks > 0 ? (uint64_t)cst.st_blocks * 512ULL : (uint64_t)cst.st_size;
        }
    }
    closedir(dir);
    return total;
}

static id dada_make_app_size(Class szCls, uint64_t fixedBytes, uint64_t dataBytes)
{
    id sz = [[szCls alloc] init];
    if (!sz) return nil;
    SEL sFixed = sel_registerName("setFixedSize:");
    SEL sData = sel_registerName("setDataSize:");
    SEL sClone = sel_registerName("setCloneSize:");
    SEL sPurge = sel_registerName("setPurgeableSize:");
    if ([sz respondsToSelector:sFixed]) ((void (*)(id, SEL, uint64_t))objc_msgSend)(sz, sFixed, fixedBytes);
    if ([sz respondsToSelector:sData]) ((void (*)(id, SEL, uint64_t))objc_msgSend)(sz, sData, dataBytes);
    if ([sz respondsToSelector:sClone]) ((void (*)(id, SEL, uint64_t))objc_msgSend)(sz, sClone, 0ULL);
    if ([sz respondsToSelector:sPurge]) ((void (*)(id, SEL, uint64_t))objc_msgSend)(sz, sPurge, 0ULL);
    return sz;
}

static BOOL g_hooks_url = NO;
static BOOL g_hooks_spotlight = NO;
static BOOL g_hooks_sasupport = NO;
static BOOL g_hooks_savolume = NO;
static BOOL g_hooks_saappsizer = NO;
static BOOL g_hooks_diskmon = NO;
static BOOL g_hooks_about = NO;
static BOOL g_hooks_carkit = NO;
static BOOL g_is_preferences = NO;

static IMP g_orig_fileURLWithPath = NULL;
static id hook_fileURLWithPath(id self, SEL _cmd, NSString *path)
{
    if (!path || ![path isKindOfClass:[NSString class]] || path.length == 0) {
        return ((id (*)(id, SEL, NSString *))g_orig_fileURLWithPath)(self, _cmd, @"/private/var/mobile");
    }
    return ((id (*)(id, SEL, NSString *))g_orig_fileURLWithPath)(self, _cmd, path);
}

static IMP g_orig_fileURLWithPathIsDir = NULL;
static id hook_fileURLWithPathIsDir(id self, SEL _cmd, NSString *path, BOOL isDir)
{
    if (!path || ![path isKindOfClass:[NSString class]] || path.length == 0) {
        return ((id (*)(id, SEL, NSString *, BOOL))g_orig_fileURLWithPathIsDir)(self, _cmd, @"/private/var/mobile", isDir);
    }
    return ((id (*)(id, SEL, NSString *, BOOL))g_orig_fileURLWithPathIsDir)(self, _cmd, path, isDir);
}

static IMP g_orig_fileURLWithPathRel = NULL;
static id hook_fileURLWithPathRel(id self, SEL _cmd, NSString *path, NSURL *base)
{
    if (!path || ![path isKindOfClass:[NSString class]] || path.length == 0) {
        return ((id (*)(id, SEL, NSString *, NSURL *))g_orig_fileURLWithPathRel)(self, _cmd, @"/private/var/mobile", base);
    }
    return ((id (*)(id, SEL, NSString *, NSURL *))g_orig_fileURLWithPathRel)(self, _cmd, path, base);
}

static IMP g_orig_fileURLWithPathIsDirRel = NULL;
static id hook_fileURLWithPathIsDirRel(id self, SEL _cmd, NSString *path, BOOL isDir, NSURL *base)
{
    if (!path || ![path isKindOfClass:[NSString class]] || path.length == 0) {
        return ((id (*)(id, SEL, NSString *, BOOL, NSURL *))g_orig_fileURLWithPathIsDirRel)(self, _cmd, @"/private/var/mobile", isDir, base);
    }
    return ((id (*)(id, SEL, NSString *, BOOL, NSURL *))g_orig_fileURLWithPathIsDirRel)(self, _cmd, path, isDir, base);
}

static IMP g_orig_initFileURLWithPath = NULL;
static id hook_initFileURLWithPath(id self, SEL _cmd, NSString *path)
{
    if (!path || ![path isKindOfClass:[NSString class]] || path.length == 0) {
        return ((id (*)(id, SEL, NSString *))g_orig_initFileURLWithPath)(self, _cmd, @"/private/var/mobile");
    }
    return ((id (*)(id, SEL, NSString *))g_orig_initFileURLWithPath)(self, _cmd, path);
}

static IMP g_orig_initFileURLWithPathIsDir = NULL;
static id hook_initFileURLWithPathIsDir(id self, SEL _cmd, NSString *path, BOOL isDir)
{
    if (!path || ![path isKindOfClass:[NSString class]] || path.length == 0) {
        return ((id (*)(id, SEL, NSString *, BOOL))g_orig_initFileURLWithPathIsDir)(self, _cmd, @"/private/var/mobile", isDir);
    }
    return ((id (*)(id, SEL, NSString *, BOOL))g_orig_initFileURLWithPathIsDir)(self, _cmd, path, isDir);
}

static id hook_return_nil_obj_err(id self, SEL _cmd, id arg1, id *errOut)
{
    (void)self; (void)_cmd; (void)arg1;
    if (errOut) *errOut = nil;
    return nil;
}

static id hook_return_nil_u64_err(id self, SEL _cmd, uint64_t arg1, id *errOut)
{
    (void)self; (void)_cmd; (void)arg1;
    if (errOut) *errOut = nil;
    return nil;
}

static void hook_carkit_noop_reply(id self, SEL _cmd, id reply)
{
    (void)self; (void)_cmd;
    if (reply) {
        void (^blk)(id, id) = reply;
        blk(@[], nil);
    }
}

static id hook_carkit_empty_array(id self, SEL _cmd)
{
    (void)self; (void)_cmd;
    return @[];
}

static IMP g_orig_getDiskCapacity = NULL;
static uint64_t hook_getDiskCapacity(id self, SEL _cmd)
{
    uint64_t v = g_orig_getDiskCapacity ? ((uint64_t (*)(id, SEL))g_orig_getDiskCapacity)(self, _cmd) : 0;
    if (v == 0) {
        dada_query_disk_stats(&v, NULL, NULL, NULL);
    }
    return v;
}

static IMP g_orig_getDiskUsed = NULL;
static uint64_t hook_getDiskUsed(id self, SEL _cmd)
{
    uint64_t v = g_orig_getDiskUsed ? ((uint64_t (*)(id, SEL))g_orig_getDiskUsed)(self, _cmd) : 0;
    uint64_t total = 0, used = 0;
    dada_query_disk_stats(&total, &used, NULL, NULL);
    if (v == 0 || v > total) {
        return used;
    }
    return v;
}

static void hook_computeVolumeSize(id self, SEL _cmd, NSURL *url, id completion)
{
    (void)self; (void)_cmd; (void)url;
    if (!completion) return;
    typedef void (^VolBlock)(id info, NSError *err);
    VolBlock blk = [completion copy];
    dispatch_async(dispatch_get_global_queue(QOS_CLASS_USER_INITIATED, 0), ^{
        @autoreleasepool {
            uint64_t total = 0, used = 0;
            dada_query_disk_stats(&total, &used, NULL, NULL);
            Class infoCls = objc_getClass("SAVolumeSizeInfo");
            id info = infoCls ? [[infoCls alloc] init] : nil;
            if (info) {
                SEL sCap = sel_registerName("setCapacity:");
                SEL sUsed = sel_registerName("setUsed:");
                SEL sRaw = sel_registerName("setRawUsed:");
                if ([info respondsToSelector:sCap]) ((void (*)(id, SEL, uint64_t))objc_msgSend)(info, sCap, total);
                if ([info respondsToSelector:sUsed]) ((void (*)(id, SEL, uint64_t))objc_msgSend)(info, sUsed, used);
                if ([info respondsToSelector:sRaw]) ((void (*)(id, SEL, uint64_t))objc_msgSend)(info, sRaw, used);
            }
            blk(info, nil);
        }
    });
}

static IMP g_orig_deviceSize = NULL;
static int64_t hook_deviceSize(id self, SEL _cmd)
{
    int64_t v = g_orig_deviceSize ? ((int64_t (*)(id, SEL))g_orig_deviceSize)(self, _cmd) : 0;
    if (v <= 0) {
        uint64_t total = 0;
        dada_query_disk_stats(&total, NULL, NULL, NULL);
        return (int64_t)total;
    }
    return v;
}

static IMP g_orig_storageSpace = NULL;
static id hook_storageSpace(id self, SEL _cmd)
{
    id sp = g_orig_storageSpace ? ((id (*)(id, SEL))g_orig_storageSpace)(self, _cmd) : nil;
    SEL totalSel = sel_registerName("totalBytes");
    SEL usedSel = sel_registerName("usedBytes");
    if (sp && [sp respondsToSelector:totalSel] && [sp respondsToSelector:usedSel]) {
        int64_t tot = ((int64_t (*)(id, SEL))objc_msgSend)(sp, totalSel);
        int64_t used = ((int64_t (*)(id, SEL))objc_msgSend)(sp, usedSel);
        if (tot > 0 && used >= 0) {
            return sp;
        }
    }
    Class spCls = objc_getClass("STStorageSpace");
    SEL initSel = sel_registerName("initWithTotal:free:purgeable:");
    if (spCls && [spCls instancesRespondToSelector:initSel]) {
        uint64_t total = 0, freeB = 0;
        dada_query_disk_stats(&total, NULL, &freeB, NULL);
        id alloc = ((id (*)(id, SEL))objc_msgSend)((id)spCls, sel_registerName("alloc"));
        return ((id (*)(id, SEL, int64_t, int64_t, int64_t))objc_msgSend)(alloc, initSel, (int64_t)total, (int64_t)freeB, 0);
    }
    return sp;
}

static void dada_deliver_real_sizer_results(id handler)
{
    if (!handler) return;
    typedef BOOL (^SAUpdateBlock)(id results, NSError *error);
    SAUpdateBlock blk = [handler copy];
    dispatch_async(dispatch_get_global_queue(QOS_CLASS_USER_INITIATED, 0), ^{
        @autoreleasepool {
            uint64_t total = 0, used = 0, freeB = 0, rootUsed = 0;
            dada_query_disk_stats(&total, &used, &freeB, &rootUsed);

            Class resCls = objc_getClass("SAAppSizerResults");
            Class szCls = objc_getClass("SAAppSize");
            id res = resCls ? [[resCls alloc] init] : nil;
            if (res && szCls) {
                SEL sCap = sel_registerName("setDiskCapacity:");
                SEL sUsed = sel_registerName("setDiskUsed:");
                SEL sTime = sel_registerName("setTime:");
                SEL sUpd = sel_registerName("updateBundleIDs:withAppSize:");
                SEL sPop = sel_registerName("populateAppsData");
                SEL sStatus = sel_registerName("setStatus:");

                if ([res respondsToSelector:sCap]) ((void (*)(id, SEL, uint64_t))objc_msgSend)(res, sCap, total);
                if ([res respondsToSelector:sUsed]) ((void (*)(id, SEL, uint64_t))objc_msgSend)(res, sUsed, used);
                if ([res respondsToSelector:sTime]) {
                    ((void (*)(id, SEL, int64_t))objc_msgSend)(res, sTime, (int64_t)[[NSDate date] timeIntervalSince1970]);
                }

                uint64_t sumApps = 0;
                int globalBudget = 12000;
                Class wsCls = objc_getClass("LSApplicationWorkspace");
                id ws = (wsCls && [wsCls respondsToSelector:sel_registerName("defaultWorkspace")])
                    ? ((id (*)(id, SEL))objc_msgSend)((id)wsCls, sel_registerName("defaultWorkspace"))
                    : nil;
                NSArray *apps = (ws && [ws respondsToSelector:sel_registerName("allApplications")])
                    ? ((NSArray *(*)(id, SEL))objc_msgSend)(ws, sel_registerName("allApplications"))
                    : nil;

                if ([res respondsToSelector:sUpd] && [apps isKindOfClass:[NSArray class]]) {
                    for (id proxy in apps) {
                        SEL sBid = sel_registerName("bundleIdentifier");
                        SEL sBurl = sel_registerName("bundleURL");
                        SEL sCurl = sel_registerName("dataContainerURL");
                        NSString *bid = [proxy respondsToSelector:sBid]
                            ? ((NSString *(*)(id, SEL))objc_msgSend)(proxy, sBid) : nil;
                        if (![bid isKindOfClass:[NSString class]] || bid.length == 0) continue;

                        int appBudget = 800;
                        uint64_t fixedB = 0, dataB = 0;
                        NSURL *burl = [proxy respondsToSelector:sBurl]
                            ? ((NSURL *(*)(id, SEL))objc_msgSend)(proxy, sBurl) : nil;
                        if ([burl isKindOfClass:[NSURL class]] && burl.fileURL && burl.path.length > 0) {
                            fixedB = dada_dir_size(burl.path.fileSystemRepresentation, 0, &appBudget, &globalBudget);
                        }
                        NSURL *curl = [proxy respondsToSelector:sCurl]
                            ? ((NSURL *(*)(id, SEL))objc_msgSend)(proxy, sCurl) : nil;
                        if ([curl isKindOfClass:[NSURL class]] && curl.fileURL && curl.path.length > 0) {
                            dataB = dada_dir_size(curl.path.fileSystemRepresentation, 0, &appBudget, &globalBudget);
                        }
                        if (fixedB == 0) fixedB = 4ULL << 20;
                        id appSz = dada_make_app_size(szCls, fixedB, dataB);
                        if (appSz) {
                            ((void (*)(id, SEL, NSString *, id))objc_msgSend)(res, sUpd, bid, appSz);
                            sumApps += fixedB + dataB;
                        }
                    }
                }
                if ([res respondsToSelector:sUpd]) {
                    uint64_t sysFixed = rootUsed > 0 ? rootUsed : (used / 2);
                    uint64_t sysData = used > (sysFixed + sumApps) ? (used - sysFixed - sumApps) : (512ULL << 20);
                    id sysSz = dada_make_app_size(szCls, sysFixed, 0);
                    if (sysSz) ((void (*)(id, SEL, NSString *, id))objc_msgSend)(res, sUpd, @"com.apple.fakeapp.System", sysSz);
                    id sdSz = dada_make_app_size(szCls, 0, sysData);
                    if (sdSz) ((void (*)(id, SEL, NSString *, id))objc_msgSend)(res, sUpd, @"com.apple.fakeapp.SystemData", sdSz);
                }
                if ([res respondsToSelector:sPop]) {
                    ((void (*)(id, SEL))objc_msgSend)(res, sPop);
                }
                if ([res respondsToSelector:sStatus]) {
                    ((void (*)(id, SEL, int64_t))objc_msgSend)(res, sStatus, 0);
                }
            }
            blk(res, nil);
        }
    });
}

static void hook_startObservingWithOptions(id self, SEL _cmd, uint64_t opts, id handler)
{
    (void)self; (void)_cmd; (void)opts;
    dada_deliver_real_sizer_results(handler);
}

static void hook_startObserving(id self, SEL _cmd, id handler)
{
    (void)self; (void)_cmd;
    dada_deliver_real_sizer_results(handler);
}

static IMP g_orig_setValueForSpec = NULL;
static void hook_setValueForSpec(id self, SEL _cmd, id val, NSString *key)
{
    if ([key isKindOfClass:[NSString class]]) {
        if ([key isEqualToString:@"User Data Capacity"] || [key isEqualToString:@"User Data Available"]) {
            NSString *s = [val isKindOfClass:[NSString class]] ? (NSString *)val : @"";
            if (s.length == 0 || [s hasPrefix:@"0 "] || [s hasPrefix:@"零"] || [s isEqualToString:@"--"] || [s hasPrefix:@"-"]) {
                uint64_t total = 0, freeB = 0;
                dada_query_disk_stats(&total, NULL, &freeB, NULL);
                uint64_t target = [key isEqualToString:@"User Data Capacity"] ? total : freeB;
                val = [NSByteCountFormatter stringFromByteCount:(long long)target countStyle:NSByteCountFormatterCountStyleDecimal];
            }
        }
    }
    ((void (*)(id, SEL, id, NSString *))g_orig_setValueForSpec)(self, _cmd, val, key);
}

static void install_pending_hooks(void)
{
    if (!g_hooks_url) {
        Class cls = objc_getClass("NSURL");
        if (cls) {
            Method m1 = class_getClassMethod(cls, sel_registerName("fileURLWithPath:"));
            if (m1) g_orig_fileURLWithPath = method_setImplementation(m1, (IMP)hook_fileURLWithPath);
            Method m2 = class_getClassMethod(cls, sel_registerName("fileURLWithPath:isDirectory:"));
            if (m2) g_orig_fileURLWithPathIsDir = method_setImplementation(m2, (IMP)hook_fileURLWithPathIsDir);
            Method m3 = class_getClassMethod(cls, sel_registerName("fileURLWithPath:relativeToURL:"));
            if (m3) g_orig_fileURLWithPathRel = method_setImplementation(m3, (IMP)hook_fileURLWithPathRel);
            Method m4 = class_getClassMethod(cls, sel_registerName("fileURLWithPath:isDirectory:relativeToURL:"));
            if (m4) g_orig_fileURLWithPathIsDirRel = method_setImplementation(m4, (IMP)hook_fileURLWithPathIsDirRel);
            Method m5 = class_getInstanceMethod(cls, sel_registerName("initFileURLWithPath:"));
            if (m5) g_orig_initFileURLWithPath = method_setImplementation(m5, (IMP)hook_initFileURLWithPath);
            Method m6 = class_getInstanceMethod(cls, sel_registerName("initFileURLWithPath:isDirectory:"));
            if (m6) g_orig_initFileURLWithPathIsDir = method_setImplementation(m6, (IMP)hook_initFileURLWithPathIsDir);
            g_hooks_url = YES;
        }
    }
    if (!g_hooks_spotlight) {
        Class prs = objc_getClass("PRSModelManager");
        Class ssm = objc_getClass("SSCoreMLInterface");
        if (prs) {
            Method m = class_getInstanceMethod(prs, sel_registerName("loadCannedModelWithType:error:"));
            if (m) method_setImplementation(m, (IMP)hook_return_nil_u64_err);
        }
        if (ssm) {
            Method m = class_getInstanceMethod(ssm, sel_registerName("initSpecificModel:error:"));
            if (m) method_setImplementation(m, (IMP)hook_return_nil_obj_err);
        }
        if (prs && ssm) {
            g_hooks_spotlight = YES;
        }
    }
    if (!g_is_preferences) {
        return;
    }
    if (!g_hooks_carkit) {
        Class pv = objc_getClass("CRPairedVehicleManager");
        if (pv) {
            Method m1 = class_getInstanceMethod(pv, sel_registerName("allVehicles"));
            if (m1) method_setImplementation(m1, (IMP)hook_carkit_empty_array);
            Method m2 = class_getInstanceMethod(pv, sel_registerName("fetchAllVehiclesWithCompletion:"));
            if (m2) method_setImplementation(m2, (IMP)hook_carkit_noop_reply);
            g_hooks_carkit = YES;
        }
    }
    if (!g_hooks_sasupport) {
        Class cls = objc_getClass("SASupport");
        if (cls) {
            Method m1 = class_getClassMethod(cls, sel_registerName("getDiskCapacity"));
            if (m1) g_orig_getDiskCapacity = method_setImplementation(m1, (IMP)hook_getDiskCapacity);
            Method m2 = class_getClassMethod(cls, sel_registerName("getDiskUsed"));
            if (m2) g_orig_getDiskUsed = method_setImplementation(m2, (IMP)hook_getDiskUsed);
            g_hooks_sasupport = YES;
        }
    }
    if (!g_hooks_savolume) {
        Class cls = objc_getClass("SAVolumeSizer");
        if (cls) {
            Method m = class_getClassMethod(cls, sel_registerName("computeSizeOfVolumeAtURL:completionHandler:"));
            if (m) method_setImplementation(m, (IMP)hook_computeVolumeSize);
            g_hooks_savolume = YES;
        }
    }
    if (!g_hooks_saappsizer) {
        Class cls = objc_getClass("SAAppSizer");
        if (cls) {
            Method m1 = class_getInstanceMethod(cls, sel_registerName("startObservingWithScanOptions:updateHandler:"));
            if (m1) method_setImplementation(m1, (IMP)hook_startObservingWithOptions);
            Method m2 = class_getInstanceMethod(cls, sel_registerName("startObservingWithUpdateHandler:"));
            if (m2) method_setImplementation(m2, (IMP)hook_startObserving);
            g_hooks_saappsizer = YES;
        }
    }
    if (!g_hooks_diskmon) {
        Class cls = objc_getClass("STStorageDiskMonitor");
        if (cls) {
            Method m1 = class_getInstanceMethod(cls, sel_registerName("deviceSize"));
            if (m1) g_orig_deviceSize = method_setImplementation(m1, (IMP)hook_deviceSize);
            Method m2 = class_getInstanceMethod(cls, sel_registerName("storageSpace"));
            if (m2) g_orig_storageSpace = method_setImplementation(m2, (IMP)hook_storageSpace);
            g_hooks_diskmon = YES;
        }
    }
    if (!g_hooks_about) {
        Class cls = objc_getClass("PSGAboutDataSource");
        if (cls) {
            Method m = class_getInstanceMethod(cls, sel_registerName("_setValue:forSpecifierWithKey:"));
            if (m) {
                g_orig_setValueForSpec = method_setImplementation(m, (IMP)hook_setValueForSpec);
                g_hooks_about = YES;
            }
        }
    }
}

__attribute__((constructor))
static void dada_settings_fix_init(void)
{
    const char *prog = getprogname();
    if (!prog) {
        return;
    }
    if (strcmp(prog, "Preferences") == 0) {
        g_is_preferences = YES;
    } else if (strcmp(prog, "SpringBoard") != 0 && strcmp(prog, "Spotlight") != 0) {
        return;
    }
    install_pending_hooks();
    [[NSNotificationCenter defaultCenter]
        addObserverForName:NSBundleDidLoadNotification
                    object:nil
                     queue:nil
                usingBlock:^(__unused NSNotification *note) {
                    install_pending_hooks();
                }];
}
