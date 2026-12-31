from pathlib import Path
import sys,difflib,zipfile,hashlib
old=Path(sys.argv[1])
tag=sys.argv[2]
output=Path('outputs')
target=(Path('F:/dada106/outputs') if tag in ('V106b','V106c','V107') else output)/tag
w=Path('work')
files='build_cam_dylib_v103.py build_v103.py camera_preload.c dada_rotate.h test_rotate.c v103_patches.py v103_sensors_stage.py pack_v103.py launch_v103_7core.py Start-USB.cmd'.split()
files += ['dada_motion.h','dada_ak7316.inc','test_dada.c','test_launcher.py','rebuild.ps1','release.py','desktop_frames.py']
files += ['build_icon.py','dada_icon_flat.m','home_pages.h','clock_hook.h','swipe_compare.py','ui_flow.h','flow_report.py','flow_watch.ps1']
files += ['test_flow.py','test_touch.c','emit_tests.py','audit105.py','README.md']
files += ['test_sched.c','emit_sched.py']
files += ['gpu_surfaces.inc','test_surfaces.cpp','emit_surfaces.py']
files += ['dpu_poll.inc','test_display.c','emit_display.py']
files += ['compare_display.py','emit_sync.py','test_sync.cpp']
files += ['surface_refs.inc','emit_refs.py','test_refs.cpp']
files += ['emit_floor.py','test_floor.c']
files += ['emit_io.py','test_io.c']
if tag in ('V106b','V106c','V107'):
    files += ['gpu106.py','build_window.py','test_window.c','dada_window.h','test_gpu106.py']
if tag=='V107':
    files += ['gpu42_import.S','verify_gpu42_import.py','build_vm.py','test_ring.cpp']
lines=[]
for f in files:
    src=old/f
    if not src.exists():
        lines += ['diff --git a/'+f+' b/'+f+'\n','new file mode 100644\n']
    lines+=list(difflib.unified_diff(src.read_text(encoding='utf8').splitlines(True) if src.exists() else [],(w/f).read_text(encoding='utf8').splitlines(True),fromfile='a/'+f if src.exists() else '/dev/null',tofile='b/'+f))
patch=output/(tag+'.patch')
patch_tmp=patch.with_suffix('.patch.tmp')
patch_tmp.write_text(''.join(lines),encoding='utf8',newline='\n')
source=output/(tag+'-source.zip')
source_tmp=source.with_suffix('.zip.tmp')
with zipfile.ZipFile(source_tmp,'w',zipfile.ZIP_DEFLATED) as z:
    for f in files+['boot-collect.ps1','ui_results.py','test_preview.py']:
        z.write(w/f,'rebuild.ps1' if f=='rebuild.ps1' else 'work/'+f)
    for f in sorted((w/'host-tests').glob('*')):
        if f.is_file(): z.write(f)
    for name in ['test_display.c','poll.inc','retire.inc']:
        z.write(w/'display-tests'/name)
    for name in ['test_sched.c','old_picker.inc','picker.inc']:
        z.write(w/'sched-tests'/name)
    if tag=='V107':
        z.write(w/'sched-tests/reference.inc')
        z.write(w/'display-tests/nx_poll.inc')
        for name in ('V107-cache.log','V107-ring.log','V107-pace.log','V107-audit.csv'):
            if (output/name).exists(): z.write(output/name,name)
    for name in ['test_surfaces.cpp','types.inc','methods.inc','submit.inc','finished.inc','wait.inc','trim.inc']:
        z.write(w/'surface-tests'/name)
    for name in ['test_sync.cpp','info.inc','retry.inc','callback.inc']:
        z.write(w/'sync-tests'/name)
    for name in ['test_refs.cpp','refs.inc','methods.inc']:
        z.write(w/'refs-tests'/name)
    for name in ['test_floor.c','account.inc','gov.inc']:
        z.write(w/'floor-tests'/name)
    if tag=='V107':
        for name in ('vote.inc','pace.inc','frame.inc','rm_thermal.inc'):
            z.write(w/'floor-tests'/name)
    for name in ['test_io.c','driver.inc']:
        z.write(w/'io-tests'/name)
    for f in sorted((w/'frame-test').glob('*')):z.write(f)
    for f in sorted((w/'staged').glob('*')):z.write(f,'staged-camera/'+f.name)
    z.write(target/'README.md','README.md')
    for record in (output/(tag+'-离线记录.md'),output/'V105m-manual.csv',output/'V105m-memory.csv'):
        if record.is_file(): z.write(record,record.name)
    if tag in ('V106a','V106b','V106c','V107'):
        for name in ('turnip-pvtmem-retry.patch','check_turnip_retry.py','test_turnip_retry.cpp'):
            z.write(output/name, name)
    if tag=='V106c':
        z.write(output/'turnip-lazy-import.patch','turnip-lazy-import.patch')
    z.write(output/'desktop-frames.csv','V104-desktop-frames.csv')
    z.write(output/'V104ab.csv','V104ab.csv')
    z.write(output/'V104c-flow.csv','V104c-flow.csv')
    z.write(output/'V104d-flow.csv','V104d-flow.csv')
    z.write(output/'display-waits.csv','display-waits.csv')
    z.write(patch_tmp,patch.name)
for line in (target/'SHA256SUMS.txt').read_text().splitlines():
    digest,name=line.split(maxsplit=1)
    assert hashlib.sha256((target/name).read_bytes()).hexdigest()==digest,name
with zipfile.ZipFile(source_tmp) as z:assert z.testzip() is None
usb=target.parent/(tag+'-USB.zip')
usb_tmp=usb.with_suffix('.zip.tmp')
with zipfile.ZipFile(usb_tmp,'w',zipfile.ZIP_DEFLATED,compresslevel=3) as z:
    names=['Start-USB.cmd','launch_v103_7core.py','build_autoboot_rom.py','dada92-usb.img',
           'v103-dual32-cell-7core.bin','flow_report.py','README.md']
    if tag in ('V106b','V106c','V107'):names.append('dada106-extra.img')
    for name in names:z.write(target/name,tag+'/'+name)
    z.writestr(tag+'/SHA256SUMS.txt',''.join(hashlib.sha256((target/name).read_bytes()).hexdigest()+'  '+name+'\n' for name in names))
with zipfile.ZipFile(usb_tmp) as z:assert z.testzip() is None
for src,dst in [(patch_tmp,patch),(source_tmp,source),(usb_tmp,usb)]:
    src.replace(dst)
    print(hashlib.sha256(dst.read_bytes()).hexdigest(),dst.name)
print(tag,'verified')
