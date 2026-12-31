/*
 * libdada-icon-flat.dylib (fix27h)
 * Injected into SpringBoard only.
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
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

static volatile int g_installed;
static volatile int g_log_count;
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

static NSString *dada_icon_bundle_id(id view) {
    if (view == nil) return nil;
    SEL s_icon = sel_registerName("icon");
    if (![view respondsToSelector:s_icon]) return nil;
    id icon = ((id (*)(id, SEL))objc_msgSend)(view, s_icon);
    if (icon == nil) return nil;
    SEL s_app = sel_registerName("applicationBundleID");
    if ([icon respondsToSelector:s_app]) {
        id bid = ((id (*)(id, SEL))objc_msgSend)(icon, s_app);
        if ([bid isKindOfClass:[NSString class]]) return (NSString *)bid;
    }
    SEL s_leaf = sel_registerName("leafIdentifier");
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

static BOOL dada_appearance_is_translucent_style(id view) {
    SEL s_eff = sel_registerName("effectiveIconImageAppearance");
    if (![view respondsToSelector:s_eff]) return NO;
    id app = ((id (*)(id, SEL))objc_msgSend)(view, s_eff);
    if (app == nil) return NO;
    NSString *desc = [app description];
    if (desc == nil) return NO;
    /* iOS 26 Clear (Liquid Glass) / Tinted / Monochrome styles are intentionally translucent. */
    return ([desc rangeOfString:@"clear" options:NSCaseInsensitiveSearch].location != NSNotFound ||
            [desc rangeOfString:@"tint" options:NSCaseInsensitiveSearch].location != NSNotFound ||
            [desc rangeOfString:@"monochrome" options:NSCaseInsensitiveSearch].location != NSNotFound);
}

static int g_kind_checked[3];

static id dada_make_opaque_if_transparent(id img, id view, int kind) {
    if (img == nil || ![img isKindOfClass:[UIImage class]]) return img;
    if (kind >= 1 && kind <= 2 && g_kind_checked[kind] >= 2) return img;
    if (dada_appearance_is_translucent_style(view)) return img;
    UIImage *ui = (UIImage *)img;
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
    uint32_t a4 = (px[(h / 2) * w + (w / 2)] >> 24) & 0xffu;
    int trans_cnt = (a0 < 200u) + (a1 < 200u) + (a2 < 200u) + (a3 < 200u);
    int do_fix = (trans_cnt >= 2);

    if (__sync_fetch_and_add(&g_log_count, 1) < 24) {
        char msg[200];
        snprintf(msg, sizeof(msg), "%s %zux%zu a=(%u,%u,%u,%u,%u) fix=%d",
                 kind == 1 ? "cal" : "sms", w, h, a0, a1, a2, a3, a4, do_fix);
        icon_say(msg);
    }
    if (!do_fix) {
        if (kind >= 1 && kind <= 2) g_kind_checked[kind]++;
        CGContextRelease(ctx);
        return img;
    }

    BOOL dark = NO;
    SEL s_tc = sel_registerName("traitCollection");
    if ([view respondsToSelector:s_tc]) {
        id tc = ((id (*)(id, SEL))objc_msgSend)(view, s_tc);
        if ([tc respondsToSelector:@selector(userInterfaceStyle)]) {
            dark = ([tc userInterfaceStyle] == UIUserInterfaceStyleDark);
        }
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

@interface NSObject (DadaSBIcon)
- (id)displayedImage;
- (void)setDisplayedImage:(id)img;
- (id)traitCollection;
@end

static BOOL ret_no(id self, SEL _cmd) { return NO; }
static BOOL ret_yes(id self, SEL _cmd) { return YES; }

static void my_set_displayed(id self, SEL _cmd, id img) {
    int kind = dada_icon_kind(self);
    if (kind != 0 && img != nil) {
        img = dada_make_opaque_if_transparent(img, self, kind);
    }
    if (orig_set_displayed != NULL) orig_set_displayed(self, _cmd, img);
}

static void my_update_c4(id self, SEL _cmd, id img, id app, BOOL anim, BOOL clr) {
    int kind = dada_icon_kind(self);
    if (kind != 0 && img != nil) {
        img = dada_make_opaque_if_transparent(img, self, kind);
    }
    if (orig_update_c4 != NULL) orig_update_c4(self, _cmd, img, app, anim, clr);
}

static void my_update_c3(id self, SEL _cmd, id img, id app, BOOL anim) {
    int kind = dada_icon_kind(self);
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

__attribute__((constructor))
static void icon_flat_init(void) {
    if (strcmp(getprogname(), "SpringBoard")) return;
    setenv("FORCE_SOFTWARE_RENDERER", "1", 1);
    try_install_hooks();
    dispatch_async(dispatch_get_main_queue(), ^{
        try_install_hooks();
        install_home_pages();
        dispatch_after(dispatch_time(DISPATCH_TIME_NOW, 2*NSEC_PER_SEC), dispatch_get_main_queue(), ^{
            try_install_hooks();
            install_home_pages();
        });
    });
}
