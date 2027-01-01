/*
 * libdada-icon-flat.dylib (fix27h)
 * SpringBoard hooks. Preferences retains the flow notification and a guarded 23G90 barrier fix.
 * 1. Keeps flat-bitmap path on SBIconImageView (opaque Calendar/Messages/Dock in Light/Dark).
 *    Retains FORCE_SOFTWARE_RENDERER=1 for IconComposer compatibility.
 * 2. Skips opaque-backdrop fallback when the icon is legitimately Clear (Liquid Glass) or Tinted
 *    so iOS 26 appearance modes stay faithful.
 * 3. Includes home_pages.h (page27h: CGImageRef + layer.contents fast-skip, miss-reason counters,
 *    per-hit updateImageContentsWithImage: timing, scroll_why= attribution, Calendar + Clock dial
 *    cache, per-icon generation invalidation, countLimit=192, slow-icon log).
 */
#import <CoreGraphics/CoreGraphics.h>
#import <Foundation/Foundation.h>
#import <UIKit/UIKit.h>
#include <fcntl.h>
#import <objc/message.h>
#import <objc/runtime.h>
#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

static volatile int g_installed;
static void (*orig_set_displayed)(id, SEL, id);
static void (*orig_apply_layer)(id, SEL, id, BOOL, BOOL);
static void (*orig_update_img)(id, SEL, BOOL);
static void (*orig_update_c4)(id, SEL, id, id, BOOL, BOOL);
static void (*orig_update_c3)(id, SEL, id, id, BOOL);

static void icon_say(const char *msg) {
    char buf[384];
    int n = snprintf(buf, sizeof(buf), "iconflat[%s:%d]: %s\n", getprogname() ?: "?", (int)getpid(), msg);
    if (n <= 0) return;
    if (n > (int)sizeof(buf) - 1) n = (int)sizeof(buf) - 1;
    int fd = open("/dev/console", O_WRONLY | O_NOCTTY | O_NONBLOCK | O_CLOEXEC);
    if (fd >= 0) {
        (void)write(fd, buf, (size_t)n);
        close(fd);
    }
}

@protocol DadaBundleLookup
- (id)icon;
- (id)applicationBundleID;
- (id)leafIdentifier;
- (id)effectiveIconImageAppearance;
@end

static NSString *dada_icon_bundle_id(id view) {
    if (view == nil) return nil;
    SEL s_icon = @selector(icon);
    if (![view respondsToSelector:s_icon]) return nil;
    id icon = ((id (*)(id, SEL))objc_msgSend)(view, s_icon);
    if (icon == nil) return nil;
    SEL s_app = @selector(applicationBundleID);
    if ([icon respondsToSelector:s_app]) {
        id bid = ((id (*)(id, SEL))objc_msgSend)(icon, s_app);
        if ([bid isKindOfClass:[NSString class]]) return (NSString *)bid;
    }
    SEL s_leaf = @selector(leafIdentifier);
    if ([icon respondsToSelector:s_leaf]) {
        id bid = ((id (*)(id, SEL))objc_msgSend)(icon, s_leaf);
        if ([bid isKindOfClass:[NSString class]]) return (NSString *)bid;
    }
    return nil;
}

static int dada_icon_kind(id view) {
    NSString *bid = dada_icon_bundle_id(view);
    if (bid == nil) return 0;
    if ([bid isEqualToString:@"com.apple.mobilecal"]) return 1;
    if ([bid isEqualToString:@"com.apple.MobileSMS"]) return 2;
    return 0;
}

static BOOL dada_appearance_is_translucent_style(id app) {
    if (app == nil) return NO;
    NSString *desc = [app description];
    if (desc == nil) return NO;
    /* iOS 26 Clear (Liquid Glass) / Tinted / Monochrome styles are intentionally translucent. */
    return ([desc rangeOfString:@"clear" options:NSCaseInsensitiveSearch].location != NSNotFound ||
            [desc rangeOfString:@"tint" options:NSCaseInsensitiveSearch].location != NSNotFound ||
            [desc rangeOfString:@"monochrome" options:NSCaseInsensitiveSearch].location != NSNotFound);
}

static UIImage *dada_draw_backdrop(UIImage *ui, int kind, BOOL dark) {
    UIImage *img = ui;
    CGImageRef cg = ui.CGImage;
    if (cg == NULL) return img;
    size_t w = CGImageGetWidth(cg);
    size_t h = CGImageGetHeight(cg);
    if (w < 60 || h < 60 || w > 1024 || h > 1024) return img;

    CGColorSpaceRef cs = CGColorSpaceCreateDeviceRGB();
    if (cs == NULL) return img;
    CGContextRef ctx = CGBitmapContextCreate(
        NULL, w, h, 8, w * 4, cs,
        (uint32_t)kCGBitmapByteOrder32Host | (uint32_t)kCGImageAlphaPremultipliedFirst);
    CGColorSpaceRelease(cs);
    if (ctx == NULL) return img;

    CGRect rect = CGRectMake(0.0, 0.0, (CGFloat)w, (CGFloat)h);
    CGContextClearRect(ctx, rect);
    CGContextDrawImage(ctx, rect, cg);
    const uint32_t *px = (const uint32_t *)CGBitmapContextGetData(ctx);
    if (px == NULL) {
        CGContextRelease(ctx);
        return img;
    }

    uint32_t a0 = (px[(h / 8) * w + (w / 2)] >> 24) & 0xffu;
    uint32_t a1 = (px[(h / 2) * w + (w / 6)] >> 24) & 0xffu;
    uint32_t a2 = (px[(h / 2) * w + ((5 * w) / 6)] >> 24) & 0xffu;
    uint32_t a3 = (px[((7 * h) / 8) * w + (w / 2)] >> 24) & 0xffu;
    int transparent = (a0 < 200u) + (a1 < 200u) + (a2 < 200u) + (a3 < 200u);
    if (transparent < 2) {
        CGContextRelease(ctx);
        return img;
    }

    CGContextClearRect(ctx, rect);
    CGContextSaveGState(ctx);
    CGFloat r = (CGFloat)w * 0.2237;
    CGPathRef path = CGPathCreateWithRoundedRect(rect, r, r, NULL);
    if (path != NULL) {
        CGContextAddPath(ctx, path);
        CGContextClip(ctx);
        CGPathRelease(path);
    }
    if (kind == 2 && !dark) {
        CGContextSetRGBFillColor(ctx, 0.20, 0.78, 0.35, 1.0);
    } else if (dark) {
        CGContextSetRGBFillColor(ctx, 0.11, 0.11, 0.12, 1.0);
    } else {
        CGContextSetRGBFillColor(ctx, 0.985, 0.985, 0.992, 1.0);
    }
    CGContextFillRect(ctx, rect);
    CGContextDrawImage(ctx, rect, cg);
    CGContextRestoreGState(ctx);

    CGImageRef new_cg = CGBitmapContextCreateImage(ctx);
    CGContextRelease(ctx);
    if (new_cg == NULL) return img;
    UIImage *fixed = [UIImage imageWithCGImage:new_cg scale:ui.scale orientation:ui.imageOrientation];
    CGImageRelease(new_cg);
    return fixed ?: img;
}

/* A single UIKit update can pass the same image through several setters.
 * Neither its source nor its derived image should outlive the views' caches. */
static id dada_make_opaque_if_transparent(id img, UIView *view, int kind) {
    if (!pthread_main_np() || kind < 1 || kind > 2 || ![img isKindOfClass:UIImage.class]) return img;
    static __weak UIImage *sources[3], *results[3];
    static __weak id appearances[3];
    static UIUserInterfaceStyle styles[3];
    SEL sel = @selector(effectiveIconImageAppearance);
    id app = [view respondsToSelector:sel] ? ((id (*)(id,SEL))objc_msgSend)(view,sel) : nil;
    UIUserInterfaceStyle style = view.traitCollection.userInterfaceStyle;
    UIImage *last = results[kind];
    if (last && app && appearances[kind] == app && styles[kind] == style &&
        (img == last || img == sources[kind])) return last;
    UIImage *out = dada_appearance_is_translucent_style(app) ? img :
        dada_draw_backdrop(img, kind, style == UIUserInterfaceStyleDark);
    sources[kind] = img;
    results[kind] = out;
    appearances[kind] = app;
    styles[kind] = style;
    return out;
}

@interface NSObject (DadaSBIcon)
- (id)displayedImage;
- (void)setDisplayedImage:(id)img;
- (id)traitCollection;
@end

static BOOL ret_no(id self, SEL _cmd) { return NO; }
static BOOL ret_yes(id self, SEL _cmd) { return YES; }

static void my_set_displayed(id self, SEL _cmd, id img) {
    int kind = img ? dada_icon_kind(self) : 0;
    if (kind != 0 && img != nil) {
        img = dada_make_opaque_if_transparent(img, self, kind);
    }
    if (orig_set_displayed != NULL) orig_set_displayed(self, _cmd, img);
}

static void my_update_c4(id self, SEL _cmd, id img, id app, BOOL anim, BOOL clr) {
    int kind = img ? dada_icon_kind(self) : 0;
    if (kind != 0 && img != nil) {
        img = dada_make_opaque_if_transparent(img, self, kind);
    }
    if (orig_update_c4 != NULL) orig_update_c4(self, _cmd, img, app, anim, clr);
}

static void my_update_c3(id self, SEL _cmd, id img, id app, BOOL anim) {
    int kind = img ? dada_icon_kind(self) : 0;
    if (kind != 0 && img != nil) {
        img = dada_make_opaque_if_transparent(img, self, kind);
    }
    if (orig_update_c3 != NULL) orig_update_c3(self, _cmd, img, app, anim);
}

static void my_apply_layer(id self, SEL _cmd, id lv, BOOL anim, BOOL clr) {
    int kind = dada_icon_kind(self);
    if (kind != 0) clr = NO;
    if (orig_apply_layer != NULL) orig_apply_layer(self, _cmd, lv, anim, clr);
    if (kind != 0 && orig_set_displayed != NULL && [self respondsToSelector:@selector(displayedImage)]) {
        id cur = ((id (*)(id, SEL))objc_msgSend)(self, @selector(displayedImage));
        if (cur != nil) {
            id fixed = dada_make_opaque_if_transparent(cur, self, kind);
            if (fixed != cur) orig_set_displayed(self, @selector(setDisplayedImage:), fixed);
        }
    }
}

static void my_update_img(id self, SEL _cmd, BOOL anim) {
    if (orig_update_img != NULL) orig_update_img(self, _cmd, anim);
    int kind = dada_icon_kind(self);
    if (kind != 0 && orig_set_displayed != NULL && [self respondsToSelector:@selector(displayedImage)]) {
        id cur = ((id (*)(id, SEL))objc_msgSend)(self, @selector(displayedImage));
        if (cur != nil) {
            id fixed = dada_make_opaque_if_transparent(cur, self, kind);
            if (fixed != cur) orig_set_displayed(self, @selector(setDisplayedImage:), fixed);
        }
    }
}

#import "clock_hook.h"
#import "home_pages.h"
#import "ui_flow.h"
#include "cb_barrier116.inc"

static void try_install_hooks(void) {
    Class cls = objc_getClass("SBIconImageView");
    if (cls == Nil) return;
    if (__sync_lock_test_and_set(&g_installed, 1) != 0) return;

    int cnt = 0;
    cnt += swz(object_getClass(cls), "allowsImageLayer", (IMP)ret_no, NULL);
    cnt += swz(cls, "shouldDisplayImageLayer", (IMP)ret_no, NULL);
    cnt += swz(cls, "prefersFlatImageLayers", (IMP)ret_yes, NULL);
    cnt += swz(cls, "shouldForceBitmapImages", (IMP)ret_yes, NULL);
    cnt += swz(cls, "setDisplayedImage:", (IMP)my_set_displayed, (IMP *)&orig_set_displayed);
    cnt += swz(cls, "applyImageLayerView:animated:shouldClearDisplayedImage:", (IMP)my_apply_layer, (IMP *)&orig_apply_layer);
    cnt += swz(cls, "updateImageAnimated:", (IMP)my_update_img, (IMP *)&orig_update_img);
    cnt += swz(cls, "updateImageContentsWithImage:imageAppearance:animated:shouldClearDisplayedLayer:", (IMP)my_update_c4, (IMP *)&orig_update_c4);
    cnt += swz(cls, "updateImageContentsWithImage:imageAppearance:animated:", (IMP)my_update_c3, (IMP *)&orig_update_c3);

    char msg[96];
    snprintf(msg, sizeof(msg), "installed SBIconImageView flat+cal+sms hooks: %d/9", cnt);
    icon_say(msg);
}

/* Spotlight loads the icon classes lazily. Retry missing methods on main only. */
static unsigned spotlight_flat(unsigned done) {
    Class c = objc_getClass("SBIconImageView");
    if (!c || done == 15) return done;
    const char *names[] = {"allowsImageLayer","shouldDisplayImageLayer",
        "prefersFlatImageLayers","shouldForceBitmapImages"};
    for (unsigned i = 0; i < 4; ++i) {
        if (done & (1u << i)) continue;
        Class target = i ? c : object_getClass(c);
        Method m = class_getInstanceMethod(target, sel_registerName(names[i]));
        if (!m || method_getNumberOfArguments(m) != 2) continue;
        const char *t = method_getTypeEncoding(m);
        if (t && (*t == 'B' || *t == 'c') &&
            swz(target,names[i],i < 2 ? (IMP)ret_no : (IMP)ret_yes,NULL)) done |= 1u << i;
    }
    return done;
}

static int spotlight_enabled(const char *value) {
    return !value || strcmp(value, "0") != 0;
}

__attribute__((constructor))
static void icon_flat_init(void) {
    if (!strcmp(getprogname(),"Spotlight")) {
        if (!spotlight_enabled(getenv("RW_SPOTLIGHT_ICON_FIX"))) return;
        setenv("FORCE_SOFTWARE_RENDERER", "1", 1);
        dispatch_async(dispatch_get_main_queue(), ^{
            unsigned done = spotlight_flat(0);
            if (done != 15) dispatch_after(dispatch_time(DISPATCH_TIME_NOW, 2*NSEC_PER_SEC),
                dispatch_get_main_queue(), ^{ (void)spotlight_flat(done); });
        });
        return;
    }
    if (!strcmp(getprogname(),"Preferences")) {
        cb116_start();
        if (!(flow_state()&1)) return;
        [[NSNotificationCenter defaultCenter] addObserverForName:UIApplicationDidBecomeActiveNotification
          object:nil queue:nil usingBlock:^(NSNotification *note){ notify_post(FLOW_SETTINGS); }];
        return;
    }
    if (strcmp(getprogname(), "SpringBoard")) return;
    setenv("FORCE_SOFTWARE_RENDERER", "1", 1);
    try_install_hooks();
    dispatch_async(dispatch_get_main_queue(), ^{
        try_install_hooks();
        pageTrace = flow_can_start();
        if (pageTrace) flowViews=[NSHashTable weakObjectsHashTable];
        install_home_pages();
        dispatch_after(dispatch_time(DISPATCH_TIME_NOW, 2*NSEC_PER_SEC), dispatch_get_main_queue(), ^{
            try_install_hooks();
            if (!pageTrace && flow_can_start()) {
                pageTrace = YES;
                flowViews = [NSHashTable weakObjectsHashTable];
            }
            install_home_pages();
            start_ui_flow();
        });
    });
}
