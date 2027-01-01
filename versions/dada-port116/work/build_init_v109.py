"""Build the static Dual32 init, preserving the V103 cam5 migration marker."""
from pathlib import Path
from build_vm import build
import shutil,hashlib
WORK=Path(__file__).resolve().parent
CUR = Path(r'C:\Users\LOCAL_USER\Documents\Codex\2026-12-29\read-thread-01a2b75e-5ecc-73f1-80ce')
V102_SRC = CUR / 'work/v102/userland-src'

def r1(s: str, old: str, new: str, label: str) -> str:
    n = s.count(old)
    assert n == 1, f'Anchor mismatch [{label}]: expected 1, got {n}'
    return s.replace(old, new, 1)


def main() -> None:
    stage = WORK.parent / 'init-src'
    stage.mkdir(exist_ok=True)
    for fn in ('init.c', 'dual32_install.h', 'dual32_postload.h', 'mini.c', 'mini.h', 'start.S'):
        shutil.copyfile(V102_SRC / fn, stage / fn)

    pl_p = stage / 'dual32_postload.h'
    pl = pl_p.read_text(encoding='utf-8')
    # 1. Bump one-time MobileGestalt cache reset stamp so cam=5 (/arm-io/isp camera-rear=1) unhides Camera.app on V103 first boot
    pl = r1(
        pl,
        '\tstatic const char mg_marker[] = "/private/var/.dada_mg_bb1_v101";',
        '\tstatic const char mg_marker[] = "/private/var/.dada_mg_cam5_v103";',
        'postload:mg_marker_v103',
    )
    pl = r1(
        pl,
        '\t\tstatic const char stamp[] = "v101-bb1-mg-reset\\n";',
        '\t\tstatic const char stamp[] = "v103-cam5-mg-reset\\n";',
        'postload:mg_stamp_v103',
    )
    # 2. Pre-create ADSP sns_registry persist tree (apps_std mkdir returns ENOTSUP) + preserve 0777 shared shader cache + clear stale camera volatile plist
    pl = r1(
        pl,
        '\ttouched += pl_ensure_dir("/private/var/mobile/Library/Caches/com.redwood.m2v-shared", device, 501, 501, 0700);',
        '\t/* V103: keep shared shader cache 0777 (matching pl_repair_system_groups) so both mobile(501) and _iconservices(276) share it,\n'
        '\t * and repair /private/var/mobile/Library/Caches/RedwoodMetal/mesa ownership (501:501 0755/0644) so backboardd hits disk cache. */\n'
        '\ttouched += pl_ensure_dir("/private/var/mobile/Library/Caches/RedwoodMetal/mesa", device, 501, 501, 0755);\n'
        '\t{\n'
        '\t\tint mesa_fix = pl_repair_tree("/private/var/mobile/Library/Caches/RedwoodMetal/mesa", device, 501, 501, 0755, 0644, 0);\n'
        '\t\tint m2v_fix = pl_repair_tree("/private/var/mobile/Library/Caches/RedwoodMetal/m2v", device, 501, 501, 0755, 0644, 0);\n'
        '\t\tint db_fix = pl_repair_tree("/private/var/db/m2v", device, 501, 501, 0755, 0644, 0);\n'
        '\t\tprintf("bootdiag: postload mesa_fix=%d m2v_fix=%d db_fix=%d\\n", mesa_fix, m2v_fix, db_fix);\n'
        '\t}\n'
        '\ttouched += pl_ensure_dir("/private/var/mobile/Library/Caches/com.redwood.m2v-shared", device, -1, -1, 0777);',
        'postload:keep_m2v_shared_0777',
    )
    pl = r1(
        pl,
        '\ttouched += pl_ensure_dir("/private/var/dada/persist/sensors", device, 0, 0, 0755);',
        '\ttouched += pl_ensure_dir("/private/var/dada/persist/sensors", device, 0, 0, 0755);\n'
        '\ttouched += pl_ensure_dir("/private/var/dada/persist/sensors/registry", device, 0, 0, 0755);\n'
        '\ttouched += pl_ensure_dir("/private/var/dada/persist/sensors/registry/registry", device, 0, 0, 0755);',
        'postload:sensors_registry_dirs',
    )
    pl = r1(
        pl,
        '\tprintf("bootdiag: postload v102_dirs=%d\\n", touched);',
        '\t(void)unlink("/private/var/mobile/Library/Preferences/com.apple.cameracapture.volatile.plist");\n'
        '\t(void)unlink("/private/var/root/Library/Preferences/com.apple.cameracapture.volatile.plist");\n'
        '\t(void)unlink("/private/var/preferences/com.apple.cameracapture.volatile.plist");\n'
        '\tprintf("bootdiag: postload v102_dirs=%d\\n", touched);',
        'postload:clear_cam_volatile',
    )
    # 3. Bind-mount stripped V53 CMCapture resources (SmartStyle/ANE/10-bit x420 stripped via mkcameraresources)
    pl = r1(
        pl,
        '\tpl_stage_extra_launch_daemons();\n}',
        '\tpl_stage_extra_launch_daemons();\n'
        '\t{\n'
        '\t\tstruct stat cst;\n'
        '\t\tif (lstat("/redwood/lib/CMCaptureResources/V53", &cst) == 0 && (cst.st_mode & S_IFMT) == S_IFDIR) {\n'
        '\t\t\tint ok = (mount("bindfs", "/System/Library/PrivateFrameworks/CMCapture.framework/V53",\n'
        '\t\t\t    MNT_RDONLY, (void *)"/redwood/lib/CMCaptureResources/V53") == 0);\n'
        '\t\t\tprintf("bootdiag: postload cmcapture_v53_bind=%d err=%d\\n", ok, ok ? 0 : errno);\n'
        '\t\t}\n'
        '\t}\n}',
        'postload:bind_cmcapture_v53',
    )

    inputs = [stage/n for n in ('init.c','dual32_install.h','dual32_postload.h','mini.c','mini.h','start.S')]
    cmd = """LD=/home/BUILD_USER/.cache/codex-dada-ios26-20261202/linker/bin/arm64-apple-darwin20.0.0-ld
clang-21 --target=arm64e-apple-ios16.5 -Os -ffreestanding -fno-stack-protector -fno-builtin -I. -c mini.c -o mini.o
clang-21 --target=arm64e-apple-ios16.5 -Os -ffreestanding -fno-stack-protector -fno-builtin -I. -c start.S -o start.o
clang-21 --target=arm64e-apple-ios16.5 -Os -ffreestanding -fno-stack-protector -fno-builtin -DDADA_DUAL32_RECOVERY -DDADA_INSTALL_REPAIR -I. -c init.c -o init.o
"$LD" -arch arm64e -static -e _start -pagezero_size 0x100000000 -adhoc_codesign -o init-v103 mini.o start.o init.o"""
    pl_p.write_text(pl,encoding='utf8',newline='\n')
    baseline = build(inputs,cmd,['init-v103'])['init-v103']
    assert baseline == (WORK/'init-v103').read_bytes(), hashlib.sha256(baseline).hexdigest()
    print('PASS init-v103 baseline',hashlib.sha256(baseline).hexdigest())
    marker = '\tpl_stage_extra_launch_daemons();'
    timing = r"""
    {
        struct stat st109;
        const char *src109 = "/redwood/EventTimingProfiles";
        const char *dst109 = "/System/Library/EventTimingProfiles";
        int ready = lstat(src109, &st109) == 0 && (st109.st_mode & S_IFMT) == S_IFDIR &&
            lstat(dst109, &st109) == 0 && (st109.st_mode & S_IFMT) == S_IFDIR &&
            lstat("/redwood/EventTimingProfiles/V53.Touch.plist", &st109) == 0 &&
            (st109.st_mode & S_IFMT) == S_IFREG && st109.st_size > 0 &&
            lstat("/redwood/EventTimingProfiles/V53.Default.plist", &st109) == 0 &&
            (st109.st_mode & S_IFMT) == S_IFREG && st109.st_size > 0;
        int bound = ready && mount("bindfs", dst109, MNT_RDONLY, (void *)src109) == 0;
        printf("bootdiag: postload touch_v53_bind=%d ready=%d err=%d\n",
            bound, ready, ready && !bound ? errno : 0);
    }"""
    pl = r1(pl, marker, marker + timing, 'timing bind')
    pl_p.write_text(pl,encoding='utf8',newline='\n')
    data = build(inputs,cmd.replace("init-v103","init-v109"),['init-v109'])['init-v109']
    out = WORK/'init-v109'
    assert all(x in data for x in (b'cmcapture_v53_bind=',b'/redwood/EventTimingProfiles',
        b'/System/Library/EventTimingProfiles', b'V53.Touch.plist', b'V53.Default.plist', b'touch_v53_bind='))
    for needle in (
        b'Dual32 stopped before launchd',
        b'/private/var/.dada_mg_cam5_v103',
        b'/private/var/dada/persist/sensors/registry/registry',
        b'com.apple.cameracapture.volatile.plist',
        b'postload extra_daemons=',
        b'postload mg_cache_reset=',
        b'\xfa\xde\x0c\xc0',
    ):
        assert needle in data, f'Missing expected marker in init-v109: {needle!r}'
    out.write_bytes(data)
    print('PASS init-v109 Dual32 / MG / CMCapture / Touch',len(data),hashlib.sha256(data).hexdigest())
    assert data==Path('F:/15ios/V111/init-v109').read_bytes()
    from profiles113 import init_header
    header=stage/'profile113.h'
    header.write_text(init_header(),encoding='ascii',newline='\n')
    init=stage/'init.c'
    x=init.read_text('utf8')
    x=r1(x, 'static void\nconfigure_inject(void)', '#include "gate112.h"\n#include "profile113.h"\nstatic void\nconfigure_inject(void)', 'diagnostic gate')
    x=r1(x,'long n = (long)read_whole(in_image("/etc/inject.conf"), conf, sizeof(conf));',r"""
    char a112[1024];
    size_t l112=sizeof(a112)-1;
    int read112=sysctlbyname("kern.bootargs",a112,&l112,NULL,0);
    if(l112<sizeof(a112))a112[l112]=0;
    int diag112=!read112 && l112<sizeof(a112) && gate112(a112);
    long n=-1;
    if(diag112)n=(long)read_whole(in_image("/etc/inject.sample.conf"),conf,sizeof(conf));
    if(!diag_valid113(n)){
        n=(long)read_whole(in_image("/etc/inject.conf"),conf,sizeof(conf));
        if(!normal_valid113(n))return;
    }""",'bounded injection')
    init.write_text(x,encoding='utf8',newline='\n')
    c=cmd.replace('init-v103','init-v115')
    obj=build(inputs+[header,WORK/'gate112.h'],c+'\ncp init-v115 one\n'+c,['one','init-v115'])
    assert obj['one']==obj['init-v115'] and all(k in obj['one'] for k in
        [b'cmcapture_v53_bind=',b'touch_v53_bind=',b'mg_cache_reset=',b'/etc/inject.sample.conf',b'cputop=15'])
    (WORK/'init-v115').write_bytes(obj['one'])
    print('PASS init-v115 double build',len(obj['one']),hashlib.sha256(obj['one']).hexdigest())
if __name__=='__main__': main()
