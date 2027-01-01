/* Dada 23G90. Only keep the first two ordinary icon pages eligible
 * for full visibility. Leave hidden wrappers and the bidirectional
 * prefetch area to SpringBoard, especially at the App Library boundary.
 * View state and timings are confined to the main thread. */
#import <Foundation/Foundation.h>
#import <QuartzCore/QuartzCore.h>
#import <UIKit/UIKit.h>
#include <objc/runtime.h>
#include <pthread.h>
#include <time.h>
#include <string.h>

@protocol DadaRootPages
- (NSInteger)currentPageIndex;
- (NSInteger)firstIconPageIndex;
- (BOOL)isEditing;
- (BOOL)isRotating;
- (BOOL)isVertical;
- (BOOL)isPageManagementUIVisible;
- (BOOL)isLeadingCustomViewPageHidden;
- (NSArray *)leadingCustomViewControllers;
@end
@protocol DadaToday
- (id)listView;
- (BOOL)isEditing;
@end
@protocol DadaGrid
- (NSUInteger)contentVisibility;
- (BOOL)isEditing;
@end

static uint64_t page_time(void) { return clock_gettime_nsec_np(CLOCK_MONOTONIC_RAW); }
static BOOL signature(Class cls, SEL sel, const char *types) {
    Method m = class_getInstanceMethod(cls, sel);
    if (!m || method_getNumberOfArguments(m) != strlen(types) + 1) return NO;
    char code[64] = {0};
    method_getReturnType(m, code, sizeof code);
    if (code[0] != types[0]) return NO;
    for (unsigned i = 1; types[i]; ++i) {
        method_getArgumentType(m, i+1, code, sizeof code);
        if (code[0] != types[i]) return NO;
    }
    return YES;
}
static void install_one(Class cls, SEL sel, const char *types, IMP replacement, IMP *prior) {
    if (!*prior && signature(cls, sel, types)) swz(cls, sel_getName(sel), replacement, prior);
}

static __weak id<DadaRootPages> home;
static BOOL home_ready;
static BOOL pageTrace;
/* The background injector publishes the time of DOWN. Only the main thread
 * reads/writes the scroll counters. Keep render-server swaps separate. */
static uint64_t flowDown;
static unsigned flowPass;
static struct {
    unsigned pass, count;
    uint64_t down, first, previous, gap, work, visibility, begin, delegate, library, will;
} swipe;
/* Called by the flow worker, between gestures. Flush even if no
 * scroll callback arrived. Keep console I/O off the UI thread. */
static void swipe_finish(void) {
    unsigned pass = __atomic_exchange_n(&flowPass, 0, __ATOMIC_ACQ_REL);
    if (!pass) return;
    __block __typeof__(swipe) s;
    dispatch_sync(dispatch_get_main_queue(), ^{
        s = swipe;
        memset(&swipe, 0, sizeof swipe);
    });
    char buf[240];
    snprintf(buf, sizeof buf,
        "scroll105 pass=%u cb=%u first=%llu gap=%llu work=%llu visible=%llu begin=%llu delegate=%llu library=%llu will=%llu",
        pass, s.count, s.first/1000, s.gap/1000, s.work/1000, s.visibility/1000,
        s.begin/1000, s.delegate/1000, s.library/1000, s.will/1000);
    icon_say(buf);
}
static BOOL near_home(id<DadaRootPages> root, NSInteger extraPages) {
    if (!home_ready || !root || !pthread_main_np() || [root isEditing] || [root isRotating] ||
        [root isVertical] || [root isPageManagementUIVisible]) return NO;
    if (!extraPages && [root isLeadingCustomViewPageHidden]) return NO;
    NSInteger first = [root firstIconPageIndex];
    NSInteger current = [root currentPageIndex];
    if (first < -1000 || first > 1000) return NO;
    return current >= first-1 && current <= first+extraPages;
}
static BOOL near_today(id<DadaRootPages> root) {
    return near_home(root, 0);
}
static void (*original_library)(id, SEL, BOOL);
static NSUInteger (*original_keep_first)(id, SEL);
static void (*original_scroll)(id, SEL, id);
static void (*original_visibility)(id, SEL);
static void (*original_begin)(id, SEL, BOOL);
static void (*original_delegate)(id, SEL, id);
static void (*original_will)(id, SEL, id);
static void (*original_appear)(id, SEL, BOOL);
static void (*original_cleanup)(id, SEL);
static void (*original_hide_grid)(id, SEL);

static struct {
    unsigned frames, longGaps, kept, deferred, cancelled, expired;
    unsigned calHits, calStores;
    unsigned hits, sameSkip, cgSkip, layerSkip, misses, invals;
    unsigned missReal, missImg, missId, missApp;
    uint64_t maxScroll, maxGap, maxAppear, maxLoad, maxUpd;
    uint64_t worstScrollLoad, worstScrollUpd;
    const char *scrollWhy;
} sample;
static uint64_t lastScroll, lastReport;
static unsigned reportCount, slowIconLogs;
static unsigned scrollDepth;
static uint64_t scrollLoadNs, scrollUpdNs, scrollAppearNs, scrollHideNs;
static void visibility_timed(id self, SEL cmd) {
    if (!pthread_main_np() || !scrollDepth || !swipe.pass) { original_visibility(self,cmd); return; }
    uint64_t t = page_time();
    original_visibility(self,cmd);
    uint64_t elapsed = page_time()-t;
    swipe.visibility = MAX(swipe.visibility,elapsed);
}
static void begin_timed(id self, SEL cmd, BOOL scrolling) {
    if (!pthread_main_np() || !scrollDepth || !swipe.pass || !scrolling) { original_begin(self,cmd,scrolling); return; }
    uint64_t t = page_time();
    original_begin(self,cmd,scrolling);
    uint64_t elapsed = page_time()-t;
    swipe.begin = MAX(swipe.begin,elapsed);
}
static void delegate_timed(id self, SEL cmd, id view) {
    if (!pthread_main_np() || !scrollDepth || !swipe.pass) { original_delegate(self,cmd,view); return; }
    uint64_t t = page_time();
    original_delegate(self,cmd,view);
    uint64_t elapsed = page_time()-t;
    swipe.delegate = MAX(swipe.delegate,elapsed);
}

static void will_timed(id self, SEL cmd, id view) {
    if (!pthread_main_np() || !scrollDepth || !swipe.pass) { original_will(self,cmd,view); return; }
    uint64_t t = page_time();
    original_will(self,cmd,view);
    uint64_t elapsed = page_time()-t;
    swipe.will = MAX(swipe.will,elapsed);
}

static const char *classify_scroll_why(uint64_t elapsed, uint64_t loadNs, uint64_t updNs,
                                       uint64_t appearNs, uint64_t hideNs) {
    if (elapsed < 16ULL * NSEC_PER_MSEC) return "ok";
    if (updNs >= elapsed / 2) return "hits";
    uint64_t missLoadNs = loadNs > updNs ? (loadNs - updNs) : 0;
    if (missLoadNs >= elapsed / 2) return "load";
    if (appearNs >= elapsed / 2) return "appear";
    if (hideNs >= elapsed / 2) return "hide";
    if (loadNs >= elapsed / 4) return "mix_load";
    return "orig_scroll";
}

static void report_page(uint64_t now, NSInteger page) {
    if (reportCount >= 200 || (lastReport && now-lastReport < 1500*NSEC_PER_MSEC)) return;
    ++reportCount;
    lastReport = now;
    const __typeof__(sample) done = sample;
    const char *why = done.scrollWhy ? done.scrollWhy : "none";
    memset(&sample, 0, sizeof sample);
    dispatch_async(dispatch_get_global_queue(QOS_CLASS_UTILITY, 0), ^{
        char buf[340];
        snprintf(buf, sizeof buf,
                 "page104b t=%llu page=%ld cb=%u gap16=%u maxgap=%llu scroll=%llu why=%s sload=%llu supd=%llu appear=%llu load=%llu upd=%llu kept=%u cal=%u/%u dly=%u reuse=%u exp=%u hit=%u skip=%u(cg=%u,lc=%u) miss=%u inv=%u mr=%u mi=%u md=%u ma=%u",
                 now/1000000, (long)page, done.frames, done.longGaps, done.maxGap/1000,
                 done.maxScroll/1000, why, done.worstScrollLoad/1000, done.worstScrollUpd/1000,
                 done.maxAppear/1000, done.maxLoad/1000, done.maxUpd/1000, done.kept, done.calHits, done.calStores,
                 done.deferred, done.cancelled, done.expired, done.hits, done.sameSkip,
                 done.cgSkip, done.layerSkip, done.misses, done.invals,
                 done.missReal, done.missImg, done.missId, done.missApp);
        icon_say(buf);
    });
}
static void root_scroll(id<DadaRootPages> view, SEL cmd, id scroller) {
    if (!pthread_main_np()) { original_scroll(view, cmd, scroller); return; }
    if (home != view) home = view;
    if (!pageTrace) {
        ++scrollDepth;
        @try { original_scroll(view, cmd, scroller); }
        @finally { --scrollDepth; }
        return;
    }
    BOOL outer = (scrollDepth == 0);
    if (outer) {
        scrollLoadNs = 0;
        scrollUpdNs = 0;
        scrollAppearNs = 0;
        scrollHideNs = 0;
    }
    scrollDepth++;
    uint64_t start = page_time();
    if (outer) {
        unsigned pass = __atomic_load_n(&flowPass, __ATOMIC_ACQUIRE);
        uint64_t down = __atomic_load_n(&flowDown, __ATOMIC_RELAXED);
        if (!swipe.pass && pass && down && start >= down) {
            swipe.pass = pass;
            swipe.down = down;
            swipe.first = start-down;
        }
    }
    @try {
        original_scroll(view, cmd, scroller);
    } @finally {
        uint64_t elapsed = page_time() - start;
        scrollDepth--;
        if (outer) {
            if (swipe.pass && start >= swipe.down) {
                if (swipe.count) swipe.gap = MAX(swipe.gap, start-swipe.previous);
                swipe.previous = start;
                swipe.work = MAX(swipe.work, elapsed);
                ++swipe.count;
            }
            if (elapsed >= sample.maxScroll) {
                sample.maxScroll = elapsed;
                sample.worstScrollLoad = scrollLoadNs;
                sample.worstScrollUpd = scrollUpdNs;
                sample.scrollWhy = classify_scroll_why(elapsed, scrollLoadNs, scrollUpdNs,
                                                       scrollAppearNs, scrollHideNs);
            }
            sample.frames++;
            uint64_t gap = start - lastScroll;
            if (gap < 90*NSEC_PER_MSEC) {
                if (gap >= 16*NSEC_PER_MSEC) sample.longGaps++;
                sample.maxGap = MAX(sample.maxGap, gap);
            }
            lastScroll = start;
            NSInteger page = [view currentPageIndex], first = [view firstIconPageIndex];
            if (page > -1000 && page < 1000 && first > -1000 && first < 1000) report_page(start, page-first);
        }
    }
}
static NSUInteger root_keep_first(id<DadaRootPages> view, SEL cmd) {
    NSUInteger count = original_keep_first(view, cmd);
    if (count >= 2 || !near_home(view, 1)) return count;
    if (pageTrace) sample.kept++;
    return 2;
}
/* Requesting the library's optional prefetch from scrollViewDidScroll:
 * can build its view tree on the input thread. Coalesce only that hint.
 * Actual appearances, cancellations and independent requests run immediately. */
static char pendingLibrary;
static void library_hint(id self, SEL cmd, BOOL prewarm) {
    if (!pthread_main_np()) { original_library(self, cmd, prewarm); return; }
    id pending = objc_getAssociatedObject(self, &pendingLibrary);
    if (prewarm && scrollDepth && near_home(home, 1) &&
        !([self isKindOfClass:[UIViewController class]] && [(UIViewController *)self viewIfLoaded].window)) {
        if (pending) return;
        NSObject *ticket = [NSObject new];
        objc_setAssociatedObject(self, &pendingLibrary, ticket, OBJC_ASSOCIATION_RETAIN_NONATOMIC);
        __weak id weakController = self;
        CFRunLoopPerformBlock(CFRunLoopGetMain(), kCFRunLoopDefaultMode, ^{
            id controller = weakController;
            if (!controller || objc_getAssociatedObject(controller, &pendingLibrary) != ticket) return;
            objc_setAssociatedObject(controller, &pendingLibrary, nil, OBJC_ASSOCIATION_RETAIN_NONATOMIC);
            original_library(controller, cmd, YES);
        });
        return;
    }
    if (pending) objc_setAssociatedObject(self, &pendingLibrary, nil, OBJC_ASSOCIATION_RETAIN_NONATOMIC);
    uint64_t t = pageTrace && scrollDepth && swipe.pass ? page_time() : 0;
    original_library(self,cmd,prewarm);
    if (t) swipe.library = MAX(swipe.library,page_time()-t);
}

static __weak id cleaningList;
static __weak id<DadaToday> cleaningController;
static char pendingHide;
static void today_appear(id<DadaToday> controller, SEL cmd, BOOL animated) {
    if (!pthread_main_np()) { original_appear(controller, cmd, animated); return; }
    id list = [controller listView];
    if (list && objc_getAssociatedObject(list, &pendingHide)) {
        objc_setAssociatedObject(list, &pendingHide, nil, OBJC_ASSOCIATION_RETAIN_NONATOMIC);
        if (pageTrace) sample.cancelled++;
    }
    if (!pageTrace) { original_appear(controller, cmd, animated); return; }
    uint64_t start = page_time();
    original_appear(controller, cmd, animated);
    uint64_t elapsed = page_time() - start;
    sample.maxAppear = MAX(sample.maxAppear, elapsed);
    if (scrollDepth > 0) scrollAppearNs += elapsed;
}
static void today_cleanup(id<DadaToday> controller, SEL cmd) {
    if (!pthread_main_np()) { original_cleanup(controller, cmd); return; }
    id<DadaRootPages> root = home;
    if (!near_today(root) || [controller isEditing] ||
        ![[root leadingCustomViewControllers] containsObject:controller]) {
        uint64_t t0 = scrollDepth > 0 ? page_time() : 0;
        original_cleanup(controller, cmd);
        if (t0) scrollHideNs += page_time() - t0;
        return;
    }
    id previousList = cleaningList, previousController = cleaningController;
    cleaningList = [controller listView];
    cleaningController = controller;
    uint64_t t0 = scrollDepth > 0 ? page_time() : 0;
    @try { original_cleanup(controller, cmd); }
    @finally {
        if (t0) scrollHideNs += page_time() - t0;
        cleaningList = previousList;
        cleaningController = previousController;
    }
}
static void hide_grid(id<DadaGrid> list, SEL cmd) {
    if (!pthread_main_np()) { original_hide_grid(list, cmd); return; }
    if (list != cleaningList || [list isEditing] || [list contentVisibility] != 2) {
        if (objc_getAssociatedObject(list, &pendingHide))
            objc_setAssociatedObject(list, &pendingHide, nil, OBJC_ASSOCIATION_RETAIN_NONATOMIC);
        uint64_t t0 = scrollDepth > 0 ? page_time() : 0;
        original_hide_grid(list, cmd);
        if (t0) scrollHideNs += page_time() - t0;
        return;
    }
    if (objc_getAssociatedObject(list, &pendingHide)) return;
    if (pageTrace) sample.deferred++;
    NSObject *token = [NSObject new];
    objc_setAssociatedObject(list, &pendingHide, token, OBJC_ASSOCIATION_RETAIN_NONATOMIC);
    __weak id<DadaToday> owner = cleaningController;
    __weak id<DadaGrid> grid = list;
    dispatch_after(dispatch_time(DISPATCH_TIME_NOW, 1800*NSEC_PER_MSEC), dispatch_get_main_queue(), ^{
        id<DadaGrid> current = grid;
        if (!current || objc_getAssociatedObject(current, &pendingHide) != token) return;
        objc_setAssociatedObject(current, &pendingHide, nil, OBJC_ASSOCIATION_RETAIN_NONATOMIC);
        if ([owner listView] == current && [current contentVisibility] == 2 && ![current isEditing]) {
            if (pageTrace) sample.expired++;
            original_hide_grid(current, cmd);
        }
    });
}

@protocol DadaAppIcon
- (BOOL)isApplicationIcon;
- (BOOL)isPlaceholder;
@end
@protocol DadaIconView
- (id<DadaAppIcon>)iconForImage;
- (id)desiredImageIdentity;
- (id)displayedImageIdentity;
- (id)effectiveIconImageAppearance;
- (id)displayedImageAppearance;
- (id)displayedImage;
- (NSUInteger)iconImageOptions;
- (BOOL)isDisplayingRealImageContents;
- (BOOL)isJittering;
- (void)updateImageContentsWithImage:(id)image imageAppearance:(id)appearance animated:(BOOL)animated;
@end

static NSCache *bitmaps;
static BOOL (*original_lookup)(id, SEL, BOOL);
static void (*original_load)(id, SEL, BOOL);
static void (*original_icon_update)(id, SEL, id);
static Class appIconClass, calendarClass, clockViewClass;
static BOOL loading;
static char iconGenKey;
static uint64_t nextGen = 1;
/* NX789J t96 uses rendering parameters instead of a temporary image identity.
 * Keep just one Calendar bitmap. Regular icons still use the bounded NSCache. */
typedef struct { CGSize size; CGFloat scale, radius; } CalendarImageInfo;
static NSArray *calendarKey;
static UIImage *calendarBitmap;
static unsigned calendarEpoch;
static BOOL calendarInfoOK;
static void (*original_provider_update)(id, SEL, id);
static void provider_changed(id self, SEL cmd, id provider) {
    __atomic_add_fetch(&calendarEpoch, 1, __ATOMIC_RELAXED);
    original_provider_update(self, cmd, provider);
}
static NSInteger current_day_key(void) {
    time_t now = time(NULL);
    struct tm day;
    return localtime_r(&now, &day) ? (day.tm_year + 1900) * 1000 + day.tm_yday : 0;
}
static NSArray *calendar_key(id view, id appearance, NSInteger day) {
    if (!calendarInfoOK || !day || !appearance || ![view isKindOfClass:UIView.class]) return nil;
    CalendarImageInfo info = ((CalendarImageInfo (*)(id, SEL))objc_msgSend)(view, sel_registerName("iconImageInfo"));
    if (!(info.size.width > 0 && info.size.height > 0 && info.scale > 0)) return nil;
    UITraitCollection *traits = [(UIView *)view traitCollection];
    return @[@(day), @(info.size.width), @(info.size.height), @(info.scale), @(info.radius),
             @([(id<DadaIconView>)view iconImageOptions]), @(traits.userInterfaceStyle),
             appearance ?: NSNull.null, @( __atomic_load_n(&calendarEpoch, __ATOMIC_RELAXED) )];
}

static unsigned long long icon_generation(id icon) {
    if (!icon) return 0;
    NSNumber *g = objc_getAssociatedObject(icon, &iconGenKey);
    return g ? [g unsignedLongLongValue] : 0ULL;
}

static void bump_icon_generation(id icon) {
    if (!icon) return;
    unsigned long long g = __atomic_fetch_add(&nextGen, 1, __ATOMIC_RELAXED);
    objc_setAssociatedObject(icon, &iconGenKey, @(g), OBJC_ASSOCIATION_RETAIN);
}

static void icon_changed(id view, SEL sel, id icon) {
    id target = icon;
    if (pthread_main_np()) {
        if (pageTrace) sample.invals++;
        if (!target && [view respondsToSelector:@selector(iconForImage)])
            target = [(id<DadaIconView>)view iconForImage];
    }
    if (calendarClass && [target isKindOfClass:calendarClass])
        __atomic_add_fetch(&calendarEpoch, 1, __ATOMIC_RELAXED);
    bump_icon_generation(target);
    original_icon_update(view, sel, icon);
}

static BOOL same_image_ptr_or_cg(id cur, id cached, BOOL *viaCG) {
    if (viaCG) *viaCG = NO;
    if (cur == cached) return YES;
    if (!cur || !cached) return NO;
    if (![cur isKindOfClass:[UIImage class]] || ![cached isKindOfClass:[UIImage class]]) return NO;
    CGImageRef curCG = ((UIImage *)cur).CGImage;
    CGImageRef cachedCG = ((UIImage *)cached).CGImage;
    if (curCG != NULL && curCG == cachedCG) {
        if (viaCG) *viaCG = YES;
        return YES;
    }
    return NO;
}

static BOOL layer_contents_matches_image(id<DadaIconView> view, id cached) {
    if (![cached isKindOfClass:[UIImage class]]) return NO;
    CGImageRef cachedCG = ((UIImage *)cached).CGImage;
    if (cachedCG == NULL) return NO;
    if (![(id)view respondsToSelector:@selector(layer)]) return NO;
    CALayer *layer = [(id)view layer];
    return layer != nil && layer.contents == (__bridge id)cachedCG;
}

static NSHashTable *flowViews;
static BOOL load_icon(id<DadaIconView> view, SEL sel, BOOL animated, BOOL lookup) {
    if (!pthread_main_np() || loading) {
        if (lookup) return original_lookup(view, sel, animated);
        original_load(view, sel, animated);
        return YES;
    }
    loading = YES;
    uint64_t start = pageTrace ? page_time() : 0;
    BOOL wasHit = NO;
    id icon = nil;
    @try {
        icon = [view iconForImage];
        if (flowViews) [flowViews addObject:view];
        BOOL isCal = calendarClass && [icon isKindOfClass:calendarClass];
        BOOL isClk = clockViewClass && [(id)view isKindOfClass:clockViewClass];
        /* Cache regular app icons, native Calendar (keyed by day), AND native Clock dial background. */
        BOOL cacheable = [icon isKindOfClass:appIconClass] && [icon isApplicationIcon] &&
                         ![icon isPlaceholder] && ![view isJittering];
        id identity = cacheable ? [view desiredImageIdentity] : nil;
        id appearance = (identity || (isCal && cacheable)) ? [view effectiveIconImageAppearance] : nil;
        unsigned long long gen = cacheable ? icon_generation(icon) : 0ULL;
        NSInteger day = isCal ? current_day_key() : 0;
        NSArray *calKey = isCal && cacheable ? calendar_key((id)view, appearance, day) : nil;
        NSArray *key = identity && appearance && !calKey ? @[identity, appearance, @([view iconImageOptions]), @(gen), @(day), @(isClk ? 1 : 0)] : nil;
        id cached = calKey ? ([calKey isEqual:calendarKey] ? calendarBitmap : nil)
                           : (key ? [bitmaps objectForKey:key] : nil);
        if (cached && (gen != icon_generation(icon) || [view iconForImage] != icon)) cached = nil;
        if (pageTrace && cached && calKey) sample.calHits++;
        if (cached) {
            wasHit = YES;
            BOOL isReal = [view isDisplayingRealImageContents];
            BOOL idMatch = [identity isEqual:[view displayedImageIdentity]];
            BOOL appMatch = [appearance isEqual:[view displayedImageAppearance]];
            BOOL viaCG = NO;
            BOOL viaLayer = NO;
            /* Only diagnostics need an image comparison after an identity miss. */
            BOOL canSkip = isReal && idMatch && appMatch;
            BOOL imgMatch = (canSkip || pageTrace) &&
                same_image_ptr_or_cg([view displayedImage], cached, &viaCG);
            if (!imgMatch && isReal && idMatch && appMatch) {
                viaLayer = layer_contents_matches_image(view, cached);
                if (viaLayer) imgMatch = YES;
            }
            /* Fast-path: skip updateImageContentsWithImage: when already displaying exact same image/CGImage/layer.contents + identity + appearance. */
            if (canSkip && imgMatch) {
                if (pageTrace) {
                    sample.sameSkip++;
                    if (viaCG) sample.cgSkip++;
                    if (viaLayer) sample.layerSkip++;
                }
                return YES;
            }
            if (!pageTrace) {
                [view updateImageContentsWithImage:cached imageAppearance:appearance animated:NO];
                return YES;
            }
            if (!isReal) sample.missReal++;
            if (!imgMatch) sample.missImg++;
            if (!idMatch) sample.missId++;
            if (!appMatch) sample.missApp++;
            sample.hits++;
            uint64_t u0 = page_time();
            [view updateImageContentsWithImage:cached imageAppearance:appearance animated:NO];
            uint64_t ud = page_time() - u0;
            sample.maxUpd = MAX(sample.maxUpd, ud);
            if (scrollDepth > 0) scrollUpdNs += ud;
            return YES;
        }
        BOOL ok = YES;
        if (lookup) ok = original_lookup(view, sel, animated);
        else original_load(view, sel, animated);
        if (calKey) {
            if (pageTrace) sample.misses++;
            UIImage *image = [view displayedImage];
            if (ok && [view iconForImage] == icon && [image isKindOfClass:UIImage.class] &&
                image.CGImage && [view isDisplayingRealImageContents] && gen == icon_generation(icon) &&
                [appearance isEqual:[view displayedImageAppearance]] &&
                [calKey isEqual:calendar_key((id)view, [view effectiveIconImageAppearance], current_day_key())]) {
                calendarKey = calKey;
                calendarBitmap = image;
                if (pageTrace) sample.calStores++;
            }
        } else if (key) {
            if (pageTrace) sample.misses++;
            if (ok && [view iconForImage] == icon && gen == icon_generation(icon) && [view isDisplayingRealImageContents] &&
                [identity isEqual:[view displayedImageIdentity]] && [appearance isEqual:[view displayedImageAppearance]]) {
                id image = [view displayedImage];
                if (image) [bitmaps setObject:image forKey:key];
            }
        }
        return ok;
    } @finally {
        uint64_t duration = start ? page_time() - start : 0;
        if (start) {
            sample.maxLoad = MAX(sample.maxLoad, duration);
            if (scrollDepth > 0) scrollLoadNs += duration;
        }
        if (pageTrace && duration >= 8ULL * NSEC_PER_MSEC && slowIconLogs < 32) {
            slowIconLogs++;
            NSString *bid = dada_icon_bundle_id((id)view);
            const char *bcs = bid ? bid.UTF8String : "?";
            const char *ics = icon ? class_getName([icon class]) : "?";
            char msg[240];
            snprintf(msg, sizeof(msg), "slowicon %s (%s) %s %s %llums",
                     bcs, ics, lookup ? "lookup" : "load", wasHit ? "HIT" : "MISS",
                     duration / NSEC_PER_MSEC);
            NSData *line = [NSData dataWithBytes:msg length:strlen(msg)+1];
            dispatch_async(dispatch_get_global_queue(QOS_CLASS_UTILITY,0), ^{ icon_say(line.bytes); });
        }
        loading = NO;
    }
}
static BOOL lookup_icon(id self, SEL sel, BOOL animated) { return load_icon(self, sel, animated, YES); }
static void render_icon(id self, SEL sel, BOOL animated) { (void)load_icon(self, sel, animated, NO); }

static void install_home_pages(void) {
    Class root = objc_getClass("SBRootFolderView");
    Class today = objc_getClass("SBHTodayViewController");
    Class grid = objc_getClass("SBIconListView");
    Class view = objc_getClass("SBIconImageView");
    home_ready = signature(root, @selector(currentPageIndex), "q") && signature(root, @selector(firstIconPageIndex), "q") &&
        signature(root, @selector(isEditing), "B") && signature(root, @selector(isRotating), "B") &&
        signature(root, @selector(isVertical), "B") && signature(root, @selector(isPageManagementUIVisible), "B") &&
        signature(root, @selector(isLeadingCustomViewPageHidden), "B");
    if (home_ready) {
        install_one(root, sel_registerName("scrollViewDidScroll:"), "v@", (IMP)root_scroll, (IMP *)&original_scroll);
        if (original_scroll) {
            install_one(objc_getClass("SBHLibraryViewController"), sel_registerName("setShouldPrewarmContent:"), "vB", (IMP)library_hint, (IMP *)&original_library);
        }
        if (pageTrace && original_scroll) {
            install_one(root, sel_registerName("updateVisibleColumnRange"), "v", (IMP)visibility_timed, (IMP *)&original_visibility);
            install_one(root, sel_registerName("_updateScrollingState:"), "vB", (IMP)begin_timed, (IMP *)&original_begin);
            install_one(objc_getClass("SBRootFolderController"), sel_registerName("folderViewDidScroll:"), "v@", (IMP)delegate_timed, (IMP *)&original_delegate);
            install_one(objc_getClass("SBRootFolderController"), sel_registerName("folderViewWillUpdatePageDuringScrolling:"), "v@", (IMP)will_timed, (IMP *)&original_will);
        }
        install_one(root, sel_registerName("numberOfInitialPagesToPreferVisible"), "Q", (IMP)root_keep_first, (IMP *)&original_keep_first);
    }
    if (original_scroll && signature(root, @selector(leadingCustomViewControllers), "@") &&
        signature(today, @selector(listView), "@") && signature(today, @selector(isEditing), "B") &&
        signature(grid, @selector(contentVisibility), "Q") && signature(grid, @selector(isEditing), "B")) {
        install_one(today, sel_registerName("viewWillAppear:"), "vB", (IMP)today_appear, (IMP *)&original_appear);
        if (original_appear) {
            install_one(today, sel_registerName("cleanupViews"), "v", (IMP)today_cleanup, (IMP *)&original_cleanup);
            install_one(grid, sel_registerName("hideAllIcons"), "v", (IMP)hide_grid, (IMP *)&original_hide_grid);
        }
    }
    appIconClass = objc_getClass("SBHApplicationIcon");
    calendarClass = objc_getClass("SBHCalendarApplicationIcon");
    clockViewClass = objc_getClass("SBHClockApplicationIconImageView");
    if (signature(appIconClass, @selector(isApplicationIcon), "B") &&
        signature(appIconClass, @selector(isPlaceholder), "B") && signature(view, @selector(isJittering), "B") &&
        signature(view, @selector(iconForImage), "@") && signature(view, @selector(displayedImage), "@") &&
        signature(view, @selector(desiredImageIdentity), "@") && signature(view, @selector(displayedImageIdentity), "@") &&
        signature(view, @selector(effectiveIconImageAppearance), "@") && signature(view, @selector(displayedImageAppearance), "@") &&
        signature(view, @selector(isDisplayingRealImageContents), "B") && signature(view, @selector(iconImageOptions), "Q") &&
        signature(view, @selector(updateImageContentsWithImage:imageAppearance:animated:), "v@@B")) {
        if (!bitmaps) {
            bitmaps = [NSCache new];
            bitmaps.countLimit = 192;
        }
        install_one(view, sel_registerName("iconImageDidUpdate:"), "v@", (IMP)icon_changed, (IMP *)&original_icon_update);
        if (original_icon_update) {
            install_one(view, sel_registerName("updateImageContentsFromCacheAnimated:"), "BB", (IMP)lookup_icon, (IMP *)&original_lookup);
            install_one(view, sel_registerName("loadContentsImageFromIconAnimated:"), "vB", (IMP)render_icon, (IMP *)&original_load);
        }
    }
    Method info = class_getInstanceMethod(view, sel_registerName("iconImageInfo"));
    if (calendarClass && info && original_icon_update && method_getNumberOfArguments(info) == 2) {
        char encoding[256] = {0};
        method_getReturnType(info, encoding, sizeof encoding);
        const char *fields = strchr(encoding, '=');
        if (fields && !strcmp(fields, "={CGSize=dd}dd}")) {
            install_one(calendarClass, sel_registerName("calendarIconImageProviderHasChanged:"),
                        "v@", (IMP)provider_changed, (IMP *)&original_provider_update);
            calendarInfoOK = original_provider_update != NULL;
        }
    }
    char status[180];
    snprintf(status, sizeof status, "page104b installed rmcal=%d scroll=%d first=%d libraryHint=%d today=%d icons=%d/%d cal=%d clk=%d",
             calendarInfoOK, !!original_scroll, !!original_keep_first, !!original_library,
             original_appear && original_cleanup && original_hide_grid, !!original_lookup, !!original_load,
             !!calendarClass, !!clockViewClass);
    icon_say(status);
}
