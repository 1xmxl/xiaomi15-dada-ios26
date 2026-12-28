/*
 * Read-only UIKit / MobileGestalt / OnBoardingKit layout probe for Xiaomi 15 (dada).
 * Logs once to /dev/console (prefix "dada-layout:") with zero behavior changes.
 *
 * Suggested /etc/inject.conf entry (temporary diagnostic boot):
 *   /redwood/lib/libdada-layout-probe.dylib MobileNotes MobilePhone TrollStore
 */
#import <CoreFoundation/CoreFoundation.h>
#import <Foundation/Foundation.h>
#import <UIKit/UIKit.h>
#import <objc/message.h>
#import <objc/runtime.h>
#include <fcntl.h>
#include <stdarg.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>

extern CFTypeRef MGCopyAnswer(CFStringRef key);

static void
say(const char *fmt, ...)
{
	char line[512];
	int n = snprintf(line, sizeof(line), "dada-layout[%s]: ", getprogname() ?: "?");
	va_list ap;

	va_start(ap, fmt);
	n += vsnprintf(line + n, sizeof(line) - (size_t)n, fmt, ap);
	va_end(ap);
	if (n > (int)sizeof(line) - 2) {
		n = (int)sizeof(line) - 2;
	}
	line[n++] = '\n';
	write(2, line, (size_t)n);
	int fd = open("/dev/console", O_WRONLY | O_NOCTTY | O_NONBLOCK);
	if (fd >= 0) {
		(void)write(fd, line, (size_t)n);
		close(fd);
	}
}

static void
dump_mg_key(const char *name)
{
	CFStringRef key = CFStringCreateWithCString(NULL, name, kCFStringEncodingUTF8);
	CFTypeRef val = key ? MGCopyAnswer(key) : NULL;
	CFStringRef desc = val ? CFCopyDescription(val) : NULL;
	char buf[256] = "(nil)";

	if (desc != NULL) {
		CFStringGetCString(desc, buf, sizeof(buf), kCFStringEncodingUTF8);
		for (char *p = buf; *p; p++) {
			if (*p == '\n' || *p == '\r') *p = ' ';
		}
		CFRelease(desc);
	}
	say("MG %s = %s", name, buf);
	if (val) CFRelease(val);
	if (key) CFRelease(key);
}

static void
dump_onboarding_tree(UIView *v, int depth, int *budget)
{
	if (!v || depth > 14 || *budget <= 0) return;
	const char *cls = object_getClassName(v);
	CGRect f = v.frame;
	if ([v isKindOfClass:[UILabel class]]) {
		UILabel *lbl = (UILabel *)v;
		NSString *t = lbl.text ?: @"";
		if (t.length > 24) t = [t substringToIndex:24];
		UIFont *font = lbl.font;
		say("  %*sLabel(%s) f=%.1f,%.1f %.1fx%.1f font=%.1f/%s text='%s'",
		    depth * 2, "", cls, f.origin.x, f.origin.y, f.size.width, f.size.height,
		    font ? font.pointSize : 0.0,
		    font && font.fontName ? font.fontName.UTF8String : "?",
		    t.UTF8String ?: "");
		(*budget)--;
	} else if (strstr(cls, "OB") != NULL || strstr(cls, "Tray") != NULL ||
	           strstr(cls, "Stack") != NULL || [v isKindOfClass:[UIButton class]]) {
		CGFloat spacing = 0;
		if ([v isKindOfClass:[UIStackView class]]) {
			spacing = ((UIStackView *)v).spacing;
		}
		say("  %*s%s f=%.1f,%.1f %.1fx%.1f sa=%.0f,%.0f,%.0f,%.0f sp=%.1f",
		    depth * 2, "", cls, f.origin.x, f.origin.y, f.size.width, f.size.height,
		    v.safeAreaInsets.top, v.safeAreaInsets.left,
		    v.safeAreaInsets.bottom, v.safeAreaInsets.right, spacing);
		(*budget)--;
	}
	for (UIView *sub in v.subviews) {
		dump_onboarding_tree(sub, depth + 1, budget);
	}
}

static void
dump_metrics(const char *tag)
{
	@autoreleasepool {
		static const char *const keys[] = {
			"ProductType", "HWModelStr", "main-screen-width", "main-screen-height",
			"main-screen-scale", "main-screen-pitch", "main-screen-class",
			"ArtworkDeviceSubType", "DeviceSupportsDynamicIsland", "ArtworkTraits",
		};
		say("=== snapshot %s ===", tag);
		for (size_t i = 0; i < sizeof(keys) / sizeof(keys[0]); i++) {
			dump_mg_key(keys[i]);
		}

		UIScreen *scr = [UIScreen mainScreen];
		CGRect b = scr.bounds, nb = scr.nativeBounds;
		say("UIScreen bounds=%.1fx%.1f native=%.0fx%.0f scale=%.2f nativeScale=%.2f",
		    b.size.width, b.size.height, nb.size.width, nb.size.height,
		    scr.scale, scr.nativeScale);

		UIApplication *app = [UIApplication sharedApplication];
		NSString *cat = app.preferredContentSizeCategory ?: @"(nil)";
		say("preferredContentSizeCategory=%s", cat.UTF8String);

		int widx = 0;
		for (UIScene *s in app.connectedScenes) {
			if (![s isKindOfClass:[UIWindowScene class]]) continue;
			UIWindowScene *ws = (UIWindowScene *)s;
			for (UIWindow *w in ws.windows) {
				if (w.hidden) continue;
				UIEdgeInsets sa = w.safeAreaInsets;
				say("win[%d] %s f=%.1f,%.1f %.1fx%.1f sa=t%.1f l%.1f b%.1f r%.1f",
				    widx++, object_getClassName(w),
				    w.frame.origin.x, w.frame.origin.y,
				    w.frame.size.width, w.frame.size.height,
				    sa.top, sa.left, sa.bottom, sa.right);
				if (strcmp(getprogname() ?: "", "MobileNotes") == 0) {
					int budget = 40;
					dump_onboarding_tree(w, 1, &budget);
				}
			}
		}
	}
}

__attribute__((constructor))
static void
dada_layout_probe_init(void)
{
	say("loaded (read-only)");
	dispatch_after(dispatch_time(DISPATCH_TIME_NOW, 3 * NSEC_PER_SEC),
	               dispatch_get_main_queue(), ^{ dump_metrics("t+3s"); });
	dispatch_after(dispatch_time(DISPATCH_TIME_NOW, 8 * NSEC_PER_SEC),
	               dispatch_get_main_queue(), ^{ dump_metrics("t+8s"); });
}
