from pathlib import Path
import hashlib
from build_vm import build
src=Path(r'C:\Users\LOCAL_USER\Documents\Codex\2026-12-29\read-thread-01a2b75e-5ecc-73f1-80ce\work\v102\userland-src')
files=[src/f for f in ('inject26.c','redwood_input.h','migration_activity.h','install_activity.h','IOMobileFramebuffer.tbd')]
target=Path('F:/15ios/V110/activity-v103.dylib').read_bytes()
print('baseline',len(target),hashlib.sha256(target).hexdigest())
cmd="""clang-21 --ld-path=/home/BUILD_USER/.cache/codex-dada-ios26-20261202/linker/bin/arm64-apple-darwin20.0.0-ld -target arm64e-apple-ios16.5 -isysroot /home/BUILD_USER/dada/local-dependencies/iPhoneOS16.5.sdk -O1 -fblocks -dynamiclib -DDADA_DUAL32_RECOVERY -DDADA_MIGRATION_ACTIVITY -DDADA_DOUBLE_TAP_WAKE -install_name /redwood/lib/libredwood26.dylib -Wl,-adhoc_codesign -o libredwood26.dylib inject26.c -framework CoreFoundation -framework IOKit -framework IOSurface -lobjc IOMobileFramebuffer.tbd"""
if __name__=='__main__':
 data=build(files,cmd,['libredwood26.dylib'])['libredwood26.dylib']
 assert data==target and hashlib.sha256(data).hexdigest()=='0791f9cfac3a4cb0f7fb670fe63c64c732f5abcd9f36f7c47e52ff27aa6cc290'
 print('PASS activity baseline identical',len(data))
 stage=Path(__file__).resolve().parent
 out=stage.parent/'activity'
 out.mkdir(exist_ok=True)
 (out/'control.dylib').write_bytes(data)
 source=files[0].read_text('utf8')
 anchor='if (thread_suspend(threads[t]) != KERN_SUCCESS) {'
 msg='say("redwood: sample %s t%u \'%s\'\\n", tag, t, tname);'
 assert source.count(anchor)==source.count(msg)==1
 source=source.replace(anchor,'''thread_identifier_info_data_t ident = {0};
        mach_msg_type_number_t ni = THREAD_IDENTIFIER_INFO_COUNT;
        if (thread_info(threads[t], THREAD_IDENTIFIER_INFO, (thread_info_t)&ident, &ni) != KERN_SUCCESS ||
            ni != THREAD_IDENTIFIER_INFO_COUNT) ident.thread_id = 0;
        '''+anchor).replace(msg,'say("redwood: sample %s t%u tid=%llu \'%s\'\\n", tag, t, (unsigned long long)ident.thread_id, tname);')
 path=out/'inject26.c'
 path.write_text(source,encoding='utf8',newline='\n')
 code=build([path]+files[1:],cmd+'\ncp libredwood26.dylib one\n'+cmd,['libredwood26.dylib','one'])
 new=code['one']
 from gpu106 import inspect
 assert new==code['libredwood26.dylib'] and new!=target
 assert inspect(new,require_exports=False)[:2]==inspect(target,require_exports=False)[:2]
 assert all(k in new for k in (b'_thread_info',b'tid=%llu',b'_thread_resume',b'D123 double tap',b'sample=0'))
 (stage/'activity-v103.dylib').write_bytes(new)
 print('PASS TID double build, ID/dependencies/exports',len(new),hashlib.sha256(new).hexdigest())
