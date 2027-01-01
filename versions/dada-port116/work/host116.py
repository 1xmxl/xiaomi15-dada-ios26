"""Test the shipped gate and installer with the mapped 23G90 load commands."""
from pathlib import Path
from build_vm import build
from pack_v103 import SYS_23G90_APFS, inode, volume, unpack_xnup
import struct,hashlib
w=Path(__file__).resolve().parent
b=w.parent
assert b==Path('F:/15ios/v116-build')
t=b/'host116'
t.mkdir(exist_ok=True)
src=(w/'cb_barrier116.inc').read_text('utf8')
callback=src[src.index('static void cb116_added'):src.index('static void cb116_start')]
assert not any(tok in callback for tok in ('objc_', 'method_', 'sel_', 'dispatch_sync','[NS','dlopen','malloc','cb116_try('))
assert 'dispatch_async_f(dispatch_get_main_queue(),NULL,cb116_try)' in callback
assert src.index('if (!cb116_policy(')<src.index('_dyld_register_func_for_add_image(')
assert 'NSBundleDidLoadNotification' in src and 'UIApplicationWillResignActiveNotification' in src
assert 'sendSyncMsg' not in src and 'UIApplicationDidEnterBackgroundNotification' not in src
# Extract the production method / image glue as C. Mock only platform functions.
(t/'shim116.inc').write_text(src[src.index('static void cb116_skip'):src.index('static void cb116_start')],encoding='utf8',newline='\n')
def fixture():
    folder='/System/Cryptexes/OS/System/Library/Caches/com.apple.dyld/dyld_shared_cache_arm64e'
    with volume(SYS_23G90_APFS) as v:
        main=inode(v,folder).contents()
        pos,count=struct.unpack_from('<II',main,0x1c0)
        targets=[]
        for at in range(pos,pos+count*32,32):
            va,_,_,p,_=struct.unpack_from('<QQQII',main,at)
            if main.startswith(b'/System/Library/Frameworks/CoreBluetooth.framework/CoreBluetooth\0',p):
                targets.append(va)
        assert targets==[0x1c37aa000]
        base=targets[0]
        off,n=struct.unpack_from('<II',main,0x188)
        for suffix in [b'']+[main[i+24:i+56].split(b'\0')[0] for i in range(off,off+56*n,56)]:
            node=inode(v,folder+suffix.decode())
            h=v.read_stream(node.private_id,4096)
            start,cnt=struct.unpack_from('<II',h,16)
            for j in range(cnt):
                va,length,file_off=struct.unpack_from('<QQQ',h,start+32*j)
                if va<=base<va+length:
                    m=file_off+base-va
                    data=v.read_stream(node.private_id,m+8192)[m:]
                    size=32+struct.unpack_from('<I',data,20)[0]
                    assert size==4776 and len(data)>=size
                    return data[:size]
    raise AssertionError('23G90 CoreBluetooth absent')
mh=fixture()
(t/'cb116.mh').write_bytes(mh)
print('PASS 23G90 CoreBluetooth MH',len(mh),hashlib.sha256(mh).hexdigest())
parts=unpack_xnup((b/'v103-dual32-cell-7core.bin').read_bytes())
(t/'usb.args').write_bytes(parts['cmdline'])
files=[t/'cb116.mh',t/'usb.args',t/'shim116.inc',w/'test116.c',w/'cb_barrier116.h']
result=build(files,r'''
set -eu
for cc in gcc clang-14; do
  echo "$cc ASan+UBSan"
  $cc -std=gnu11 -O1 -g -Wall -Wextra -Werror -no-pie -pthread -fsanitize=address,undefined -fno-sanitize-recover=all test116.c -o cb
  ASAN_OPTIONS=detect_leaks=1:halt_on_error=1 UBSAN_OPTIONS=halt_on_error=1 ./cb
done
gcc -std=gnu11 -O1 -g -Wall -Wextra -Werror -no-pie -pthread -fsanitize=thread test116.c -o ts
echo "gcc TSan"
n=0
while :; do
  if TSAN_OPTIONS=halt_on_error=1 ./ts > ts.log 2>&1; then cat ts.log;break;else rc=$?;fi
  n=$((n+1))
  if [ "$n" -ge 12 ] || ! grep -q 'unexpected memory mapping' ts.log;then cat ts.log;exit "$rc";fi
done
echo 'PASS V116 GCC/Clang ASan UBSan + GCC TSan' > ok
''',['ok'])
print(result['ok'].decode())
