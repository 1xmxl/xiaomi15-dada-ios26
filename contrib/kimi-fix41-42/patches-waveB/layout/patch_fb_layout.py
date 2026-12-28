"""Surgical MiniIOMobileFramebuffer.cpp patch (Option A: keep 1200x2670 + 460 ppi).

Changes (pure source transform helper + standalone CLI for a staging copy):
1. Logs DeviceTree display properties once at start() (/chosen/display-scale,
   /product/artwork-scale-factor, /product/artwork-device-subtype) so boot logs
   confirm exact values exposed to MobileGestalt / UIKit.
2. Implements kFBMethodGetDisplayArea (selector 29) instead of falling into the
   zero-returning default case, computing physical width/height in 16.16 mm from
   fWidth/fHeight and the reported 460 ppi (Dada) or kFBDotsPerInch formula.

Does NOT touch active kernel builds or xnup images.
"""
import argparse
from pathlib import Path


def replace_once(src: str, before: str, after: str) -> str:
    n = src.count(before)
    if n != 1:
        raise ValueError(f'Expected 1 occurrence (found {n}) of:\n{before}')
    return src.replace(before, after, 1)


def patch_framebuffer_layout(src: str) -> str:
    # 1. Log DeviceTree display/artwork properties once in start()
    dt_anchor = '\tIOLog("MiniIOMobileFramebuffer: display %ux%u on a panel of %ux%u (%u bytes per row)\\n", fWidth, fHeight,'
    dt_log = r'''	{
		auto logDTU32 = [](const char * path, const char * prop) {
			IORegistryEntry * n = IORegistryEntry::fromPath(path, gIODTPlane);
			OSData * d = n ? OSDynamicCast(OSData, n->getProperty(prop)) : NULL;
			if (d != NULL && d->getLength() >= 4) {
				uint32_t v = 0;
				memcpy(&v, d->getBytesNoCopy(), sizeof(v));
				IOLog("MiniIOMobileFramebuffer: DT %s/%s = %u (len=%u)\n", path, prop, v, d->getLength());
			} else {
				IOLog("MiniIOMobileFramebuffer: DT %s/%s = (missing)\n", path, prop);
			}
			OSSafeReleaseNULL(n);
		};
		logDTU32("/chosen", "display-scale");
		logDTU32("/product", "artwork-scale-factor");
		logDTU32("/product", "artwork-device-subtype");
	}
''' + dt_anchor
    src = replace_once(src, dt_anchor, dt_log)

    # 2. Implement kFBMethodGetDisplayArea (selector 29): 16.16 mm width, height
    pitch_anchor = '\tcase kFBMethodGetLayerDefaultSurface:'
    area_case = r'''	case kFBMethodGetDisplayArea: {                 /* out: width, height (mm in 16.16 fixed point) */
		if (args->scalarOutputCount < 2) {
			return kIOReturnBadArgument;
		}
		uint64_t ppi = (fOwner->fPanelWidth == 1200 && fOwner->fPanelHeight == 2670)
		    ? 460ULL : (uint64_t) kFBDotsPerInch * fOwner->fWidth / kFBDefaultWidth;
		if (ppi == 0) {
			ppi = 460ULL;
		}
		/* 1 inch = 25.4 mm = 254 / 10 mm; result in 16.16 fixed point */
		out[0] = ((uint64_t) fOwner->fWidth * 254ULL * 65536ULL) / (ppi * 10ULL);
		out[1] = ((uint64_t) fOwner->fHeight * 254ULL * 65536ULL) / (ppi * 10ULL);
		args->scalarOutputCount = 2;
		return kIOReturnSuccess;
	}

''' + pitch_anchor
    src = replace_once(src, pitch_anchor, area_case)
    return src


def main():
    p = argparse.ArgumentParser(description='Patch a staging copy of MiniIOMobileFramebuffer.cpp')
    p.add_argument('input', type=Path)
    p.add_argument('output', type=Path)
    args = p.parse_args()
    if args.input.resolve() == args.output.resolve():
        raise ValueError('Refusing to overwrite input in place; write to a staging copy.')
    patched = patch_framebuffer_layout(args.input.read_text(encoding='utf-8'))
    args.output.write_text(patched, encoding='utf-8')
    print(f'WROTE {args.output} ({len(patched)} bytes)')


if __name__ == '__main__':
    main()
