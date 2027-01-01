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
 (out/'control110.dylib').write_bytes(data)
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
 baseline111=build([path]+files[1:],cmd,['libredwood26.dylib'])['libredwood26.dylib']
 assert baseline111==Path('F:/15ios/V111/activity-v103.dylib').read_bytes()
 assert hashlib.sha256(baseline111).hexdigest()=='7e8c9fe54a6187ba583865236eb2da5441a1ae28dcc00e102b6400f9b0f74453'
 (out/'control.dylib').write_bytes(baseline111)
 print('PASS V111 activity baseline',len(baseline111))
 def change(a,z):
    global source
    assert source.count(a)==1,a
    source=source.replace(a,z)
 change('__attribute__((constructor))\nstatic void\nredwood26_init', '#include "burst112.inc"\n__attribute__((constructor))\nstatic void\nredwood26_init')
 change('say("redwood: loaded into %s',"""char path112[1024];uint32_t cap112=sizeof(path112);
    if(_NSGetExecutablePath(path112,&cap112)==0 && strrchr(path112,'/'))name=strrchr(path112,'/')+1;
    if(name && !strcmp(name,"EmojiPosterExtension")){
        if(second112())arm112(2,"EmojiPosterExtension");
        return;
    }
    say("redwood: loaded into %s""")
 change('rw_schedule_samples("SpringBoard");','if(second112())arm112(1,"SpringBoard");else rw_schedule_samples("SpringBoard");')
 change('rw_schedule_samples("backboardd");','if(second112())arm112(4,"backboardd");else rw_schedule_samples("backboardd");')
 change('posterboard_fixes();','posterboard_fixes();\n        if(second112())arm112(3,"PosterBoard");')
 for name in ('migrationpluginwrapper','datamigrator'):
    f='rw_schedule_samples("'+name+'");'
    change(f,'if(!second112())'+f)
 path.write_text(source,encoding='utf8',newline='\n')
 headers=[stage/n for n in ('stats113.h','gate112.h','burst112.inc','sample112.h','capture112.inc','hooks112.inc')]
 code=build([path]+files[1:]+headers,cmd+'\ncp libredwood26.dylib one\n'+cmd,['libredwood26.dylib','one'])
 baseline113=code['one']
 assert baseline113==code['libredwood26.dylib']==Path('F:/15ios/V113/activity-v103.dylib').read_bytes()
 assert hashlib.sha256(baseline113).hexdigest()=='30382bdcddaff4c8e16da80721c5c244fe700ddac3dc063d7d03162cea105fc1'
 print('PASS V113 activity control')
 (out/'control113.dylib').write_bytes(baseline113)
 anchor='if(name && !strcmp(name,"EmojiPosterExtension"))'
 change(anchor,'if(name && !strcmp(name,"SpringBoard")){ extern void begin114(void);begin114(); }\n    '+anchor)
 path.write_text(source,encoding='utf8',newline='\n')
 headers += [stage/'scene114.m',stage/'scene114.h']
 arc='clang-21 -target arm64e-apple-ios16.5 -isysroot /home/BUILD_USER/dada/local-dependencies/iPhoneOS16.5.sdk -O1 -fblocks -fno-autolink -fvisibility=hidden -fobjc-arc -fobjc-arc-exceptions -Wall -Werror -c scene114.m -o scene114.o'
 full=arc+'\n'+cmd.replace(' inject26.c ',' inject26.c scene114.o ')
 code=build([path]+files[1:]+headers,full+'\ncp libredwood26.dylib one\n'+full,['libredwood26.dylib','one'])
 assert code['one']==code['libredwood26.dylib']==Path('F:/15ios/V114/activity-v103.dylib').read_bytes()
 (out/'control114.dylib').write_bytes(code['one'])
 change('#include "burst112.inc"','#include "burst112.inc"\n#include "pref115.inc"')
 change('if(name && !strcmp(name,"SpringBoard")){ extern void begin114', 'if(name && !strcmp(name,"Preferences")){ if(second112())preferences115();return; }\n    if(name && !strcmp(name,"SpringBoard")){ extern void begin114')
 path.write_text(source,encoding='utf8',newline='\n')
 headers += [stage/'pref115.inc',stage/'pref115.h']
 code=build([path]+files[1:]+headers,full+'\ncp libredwood26.dylib one\n'+full,['libredwood26.dylib','one'])
 new=code['one']
 assert b'proc=Preferences phase=' in new and b'dada.preferences115' in new
 assert new!=baseline113
 (out/'pass1.dylib').write_bytes(new)
 (out/'pass2.dylib').write_bytes(code['libredwood26.dylib'])
 from gpu106 import inspect
 assert new==code['libredwood26.dylib'] and new!=target and new!=baseline111
 assert inspect(new,require_exports=False)[:2]==inspect(target,require_exports=False)[:2]
 deps,exports,_=inspect(new,require_exports=False)
 assert not exports and deps==inspect(baseline113,require_exports=False)[0]
 print('PASS scene ARC x2 signed pages, zero exports, unchanged deps',sorted(deps))
 assert all(k in new for k in (b'_thread_info',b'tid=%llu',b'_thread_resume',b'D123 double tap',b'sample=0',b'D112 S p=',b'setTransform3D:',b'EmojiPosterExtension'))
 (stage/'activity-v103.dylib').write_bytes(new)
 print('PASS TID double build, ID/dependencies/exports',len(new),hashlib.sha256(new).hexdigest())
