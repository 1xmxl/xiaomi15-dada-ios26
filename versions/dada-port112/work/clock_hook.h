#pragma once
#include <objc/runtime.h>

/* An inherited Method belongs to the parent. Replace only on the target class. */
static int
swz(Class cls, const char *name, IMP imp, IMP *orig_out)
{
    SEL sel = sel_registerName(name);
    Method m = class_getInstanceMethod(cls, sel);
    if (m == NULL) return 0;
    const char *types = method_getTypeEncoding(m);
    if (!types || method_getImplementation(m) == imp) return 0;
    if (orig_out) *orig_out = method_getImplementation(m);
    class_replaceMethod(cls, sel, imp, types);
    return 1;
}
