#include <dirent.h>
#include <dispatch/dispatch.h>
#include <limits.h>
#include <notify.h>
#include <objc/message.h>
#include <objc/runtime.h>
#include <stdbool.h>
#include <stdio.h>
#include <execinfo.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>
#include "dada_display_geometry.h"

static Method
lookup(id object, SEL selector, unsigned arguments, char result_type)
{
	Method method = object ? class_getInstanceMethod(object_getClass(object), selector) : NULL;
	char result[16];
	if (!method || method_getNumberOfArguments(method) != arguments) {
		return NULL;
	}
	method_getReturnType(method, result, sizeof(result));
	return result[0] == result_type ? method : NULL;
}

static id
object_value(id object, const char *name)
{
	SEL selector = sel_registerName(name);
	return lookup(object, selector, 2, '@') ? ((id (*)(id, SEL))objc_msgSend)(object, selector) : nil;
}

static id
object_field(id object, const char *name)
{
	Ivar field = object ? class_getInstanceVariable(object_getClass(object), name) : NULL;
	const char *type = field ? ivar_getTypeEncoding(field) : NULL;
	return type && type[0] == '@' ? object_getIvar(object, field) : nil;
}

static bool
boolean_type(char code)
{
	return code == 'B' || code == 'c';
}

static int
boolean_value(id object, const char *name)
{
	SEL selector = sel_registerName(name);
	if (!lookup(object, selector, 2, 'B') && !lookup(object, selector, 2, 'c')) {
		return -1;
	}
	return ((BOOL (*)(id, SEL))objc_msgSend)(object, selector) != 0;
}

static bool
time_is_cloaked(id provider)
{
	Ivar field = provider ? class_getInstanceVariable(object_getClass(provider), "_timeCloaked") : NULL;
	const char *type = field ? ivar_getTypeEncoding(field) : NULL;
	return type && boolean_type(type[0]) && ((const unsigned char *)provider)[ivar_getOffset(field)] != 0;
}

/* The minimal build SDK omits CoreGraphics and QuartzCore. */
struct screen_rect { double x, y, width, height; };
struct view_transform { double a, b, c, d, tx, ty; };
struct layer_transform { double m[16]; };
static void (*foreground_layout)(id, SEL);
static void (*foreground_attached)(id, SEL);
static void (*bar_layout)(id, SEL);
static Class foreground_class;
static void (*aperture_layout)(id, SEL);

/* Offset the root controller's contents once. Leave the native model and
 * the relationship between compact, expanded and notification views intact. */
static void
layout_aperture(id controller, SEL selector)
{
	aperture_layout(controller, selector);
	id view = object_value(controller, "viewIfLoaded");
	id window = object_value(view, "window");
	id layer = object_value(view, "layer");
	if (!window || !layer) return;
	struct screen_rect screen = ((struct screen_rect (*)(id, SEL))objc_msgSend)(window, sel_registerName("bounds"));
	struct layer_transform matrix = ((struct layer_transform (*)(id, SEL))objc_msgSend)(layer, sel_registerName("sublayerTransform"));
	bool portrait = screen.width >= 401 && screen.width <= 403 && screen.height > screen.width;
	double offset = portrait ? -DADA_STATUS_LIFT_PT : 0;
	if (matrix.m[13] == offset || (matrix.m[13] != 0 && matrix.m[13] != -DADA_STATUS_LIFT_PT)) return;
	matrix.m[13] = offset;
	id transaction = (id)objc_getClass("CATransaction");
	((void (*)(id, SEL))objc_msgSend)(transaction, sel_registerName("begin"));
	((void (*)(id, SEL, BOOL))objc_msgSend)(transaction, sel_registerName("setDisableActions:"), YES);
	((void (*)(id, SEL, struct layer_transform))objc_msgSend)(layer, sel_registerName("setSublayerTransform:"), matrix);
	((void (*)(id, SEL))objc_msgSend)(transaction, sel_registerName("commit"));
	static unsigned logged;
	if (logged++ < 6) fprintf(stderr, "D134 aperture window=%.0fx%.0f y=%.0f pt\n", screen.width, screen.height, offset);
}

static void
springboard_exit(void)
{
	void *frames[24];
	int count = backtrace(frames, 24);
	fprintf(stderr, "D134 SpringBoard normal exit frames=%d\n", count);
	if (count > 0) backtrace_symbols_fd(frames, count, 2);
}

static unsigned long
item_count(id items)
{
	return ((unsigned long (*)(id, SEL))objc_msgSend)(items, sel_registerName("count"));
}

static id
item_at(id items, unsigned long index)
{
	return ((id (*)(id, SEL, unsigned long))objc_msgSend)(items, sel_registerName("objectAtIndex:"), index);
}

static void
position_status_groups(id view, bool portrait)
{
	/* 1200 columns on a 402 pt canvas. The measured ink starts at x=160
	 * and ends at x=1079. Move each group as a unit toward an 80 px inset. */
	const double left = -27.0, right = 13.0;
	id items = object_value(view, "subviews");
	unsigned long count = item_count(items);
	unsigned leading = 0, trailing = 0;
	for (unsigned long index = 0; index < count; ++index) {
		id item = item_at(items, index);
		struct view_transform tx = ((struct view_transform (*)(id, SEL))objc_msgSend)(item, sel_registerName("transform"));
		if (tx.a != 1 || tx.d != 1 || tx.b || tx.c || tx.ty ||
		    (tx.tx != 0 && tx.tx != left && tx.tx != right)) continue;
		struct screen_rect frame = ((struct screen_rect (*)(id, SEL))objc_msgSend)(item, sel_registerName("frame"));
		double x = frame.x - tx.tx;
		double shift = 0;
		if (portrait && (frame.width <= 0 || frame.height <= 0)) continue;
		if (portrait) {
			if (x >= 28 && x + frame.width <= 175) {
				shift = left;
				leading++;
			} else if (x >= 227 && x + frame.width <= 388) {
				shift = right;
				trailing++;
			}
		}
		if (tx.tx != shift) {
			tx.tx = shift;
			((void (*)(id, SEL, struct view_transform))objc_msgSend)(item, sel_registerName("setTransform:"), tx);
		}
	}
	static unsigned logged;
	if (portrait && count && logged < 6) {
		fprintf(stderr, "D126 status groups left=%u right=%u total=%lu\n", leading, trailing, count);
		logged++;
	}
}

static void
pin_status_items(id view)
{
	struct screen_rect bounds = ((struct screen_rect (*)(id, SEL))objc_msgSend)(view, sel_registerName("bounds"));
	if (bounds.width <= 0 || bounds.height <= 0) return;
	/* SpringBoard rewrites the foreground's view transform while switching
	 * between the lock screen and apps. Offset its contents independently. */
	const double lift = -DADA_STATUS_LIFT_PT;
	bool portrait = bounds.width >= 401 && bounds.width <= 403 && bounds.height >= 44 && bounds.height <= 66;
	id layer = object_value(view, "layer");
	if (!layer) return;
	struct layer_transform matrix = ((struct layer_transform (*)(id, SEL))objc_msgSend)(layer, sel_registerName("sublayerTransform"));
	id transaction = (id)objc_getClass("CATransaction");
	((void (*)(id, SEL))objc_msgSend)(transaction, sel_registerName("begin"));
	((void (*)(id, SEL, BOOL))objc_msgSend)(transaction, sel_registerName("setDisableActions:"), YES);
	position_status_groups(view, portrait);
	double offset = portrait ? lift : 0;
	if (matrix.m[13] != offset && (portrait || matrix.m[13] == lift)) {
		matrix.m[13] = offset; /* CATransform3D.m42, absolute translation in points */
		((void (*)(id, SEL, struct layer_transform))objc_msgSend)(layer, sel_registerName("setSublayerTransform:"), matrix);
	}
	((void (*)(id, SEL))objc_msgSend)(transaction, sel_registerName("commit"));
	static bool logged;
	if (portrait && !logged) {
		logged = true;
		fprintf(stderr, "D127 status fixed %.0fx%.0f y=%.0f pt\n", bounds.width, bounds.height, offset);
	}
}

static void
layout_status_items(id view, SEL selector)
{
	foreground_layout(view, selector);
	pin_status_items(view);
}

static void
attach_status_items(id view, SEL selector)
{
	foreground_attached(view, selector);
	if (object_value(view, "window")) pin_status_items(view);
}

static void
layout_status_bar(id bar, SEL selector)
{
	bar_layout(bar, selector);
	id items = object_value(bar, "subviews");
	unsigned long count = item_count(items);
	for (unsigned long i = 0; i < count; ++i) {
		id child = item_at(items, i);
		if (((BOOL (*)(id, SEL, Class))objc_msgSend)(child, sel_registerName("isKindOfClass:"), foreground_class)) {
			pin_status_items(child);
		}
	}
}

static void
override_layout(Class cls, const char *name, IMP implementation, void (**original)(id, SEL))
{
	SEL selector = sel_registerName(name);
	Method method = cls ? class_getInstanceMethod(cls, selector) : NULL;
	if (!method || *original || method_getNumberOfArguments(method) != 2) return;
	char result[16];
	method_getReturnType(method, result, sizeof(result));
	if (result[0] != 'v') return;
	*original = (void (*)(id, SEL))method_getImplementation(method);
	if (!class_addMethod(cls, selector, implementation, method_getTypeEncoding(method))) {
		*original = (void (*)(id, SEL))method_setImplementation(method, implementation);
	}
}

static void
install_status_layout(void *context)
{
	override_layout(objc_getClass("SBSystemApertureViewController"), "viewDidLayoutSubviews",
	    (IMP)layout_aperture, &aperture_layout);
	foreground_class = objc_getClass("STUIStatusBarForegroundView");
	if (!foreground_class || !aperture_layout) {
		unsigned long attempt = (unsigned long)context;
		if (attempt < 15) {
			dispatch_after_f(dispatch_time(DISPATCH_TIME_NOW, NSEC_PER_SEC), dispatch_get_main_queue(),
			    (void *)(attempt + 1), install_status_layout);
		}
		if (!foreground_class) return;
	}
	override_layout(foreground_class, "layoutSubviews", (IMP)layout_status_items, &foreground_layout);
	override_layout(foreground_class, "didMoveToWindow", (IMP)attach_status_items, &foreground_attached);
	override_layout(objc_getClass("STUIStatusBar"), "layoutSubviews", (IMP)layout_status_bar, &bar_layout);
}

static void
restore_clock(void *context)
{
	(void)context;
	id lock = object_value((id)objc_getClass("SBLockScreenManager"), "sharedInstance");
	if (boolean_value(lock, "isUILocked") != 0 || boolean_value(lock, "isLockScreenActive") != 0) {
		return;
	}
	id provider = object_value((id)objc_getClass("SBMainStatusBarStateProvider"), "sharedInstance");
	id aggregator = object_value(provider, "stateAggregator");
	id time = object_field(aggregator, "_timeItemTimeString");
	if (!time || !time_is_cloaked(provider) || boolean_value(provider, "isTimeEnabled") != 1) {
		return;
	}
	SEL selector = sel_registerName("setTimeCloaked:");
	Method method = lookup(provider, selector, 3, 'v');
	if (!method) {
		return;
	}
	char argument[16];
	method_getArgumentType(method, 2, argument, sizeof(argument));
	if (boolean_type(argument[0])) {
		((void (*)(id, SEL, BOOL))objc_msgSend)(provider, selector, NO);
		fputs("dada clock: published native status bar time after unlock\n", stderr);
	}
}

static void
clear_tree_bounded(const char *path, unsigned depth)
{
	if (!path || depth > 8) {
		return;
	}
	DIR *dir = opendir(path);
	if (!dir) {
		return;
	}
	struct dirent *entry;
	while ((entry = readdir(dir)) != NULL) {
		if (!strcmp(entry->d_name, ".") || !strcmp(entry->d_name, "..")) {
			continue;
		}
		char child[PATH_MAX];
		int len = snprintf(child, sizeof(child), "%s/%s", path, entry->d_name);
		if (len <= 0 || (size_t)len >= sizeof(child)) {
			continue;
		}
		struct stat info;
		if (lstat(child, &info) != 0) {
			continue;
		}
		if (S_ISDIR(info.st_mode)) {
			clear_tree_bounded(child, depth + 1);
			(void)rmdir(child);
		} else {
			(void)unlink(child);
		}
	}
	closedir(dir);
}

__attribute__((constructor)) static void
start(void)
{
	static int unlocked_token, lock_state_token;
	clear_tree_bounded("/private/var/mobile/Library/Caches/MappedImageCache", 0);
	atexit(springboard_exit);
	dispatch_queue_t main = dispatch_get_main_queue();
	dispatch_async_f(main, NULL, install_status_layout);
	uint32_t unlocked = notify_register_dispatch("com.apple.springboard.homescreenunlocked", &unlocked_token, main,
	    ^(int token) {
		(void)token;
		dispatch_after_f(dispatch_time(DISPATCH_TIME_NOW, NSEC_PER_SEC), main, NULL, restore_clock);
	});
	uint32_t lock_state = notify_register_dispatch("com.apple.springboard.lockstate", &lock_state_token, main,
	    ^(int token) {
		(void)token;
		dispatch_after_f(dispatch_time(DISPATCH_TIME_NOW, NSEC_PER_SEC), main, NULL, restore_clock);
	});
	fprintf(stderr, "dada clock: observers home=%u lock=%u\n", unlocked, lock_state);
	dispatch_after_f(dispatch_time(DISPATCH_TIME_NOW, 30 * NSEC_PER_SEC), main, NULL, restore_clock);
	dispatch_after_f(dispatch_time(DISPATCH_TIME_NOW, 60 * NSEC_PER_SEC), main, NULL, restore_clock);
}
