from pathlib import Path
f=Path('kernel75.py')
s=f.read_text()
s=s.replace('		IOLockLock(gGPULock);\n		const uint32_t stamp', '''		/* A zero deadline may be a last-moment check under the presenter's
		 * lock. Never take a blocking GPU lock in that case. */
		if (budget == 0) {
			if (!IOLockTryLock(gGPULock)) break;
		} else {
			IOLockLock(gGPULock);
		}
		const uint32_t stamp''')
assert s.count('IOLockTryLock(gGPULock)')==1
f.write_text(s)
f=Path('test75.py')
s=f.read_text().replace('static void absolutetime_to_nanoseconds(uint64_t n,uint64_t *v)', '''static bool tryBusy=false;
static bool IOLockTryLock(int v){if(tryBusy)return false;IOLockLock(v);return true;}
static void absolutetime_to_nanoseconds(uint64_t n,uint64_t *v)''')
s=s.replace(' finished=screen.drawn;assert(MiniIOSurfaceDrawn(&screen,0));', ''' finished=screen.drawn;assert(MiniIOSurfaceDrawn(&screen,0));
 tryBusy=true;assert(!MiniIOSurfaceDrawn(&screen,0)&&!gGPULock);tryBusy=false;
 puts("display: contended zero-deadline check never takes a blocking GPU lock");''')
f.write_text(s)
f=Path('verify75.py')
s=f.read_text().replace("b'v75 spans us=',","b'v75 spans us=',b'v75 polls us=',b'v75 hold swap=',b'v75 bypid us=',b'dadascan_ack_probe_ms',")
s=s.replace("        patched=dict(files)","        assert h(files[tu][3])=='d2acc63b13ac34fce25ae96a5a9290beb6353b8792c67d0c6b62767bf97dde55'\n        patched=dict(files)")
f.write_text(s)
f=Path('dagtest.cpp')
s=f.read_text()
mm=Path('NativeBridgeMetalFrontend.mm').read_text()
start=mm.index('static uint64_t constantBytes(')
fun=mm[start:mm.index('\n}',start)+2]
s=s.replace('int main(int argc,char **argv){',fun+'\nint main(int argc,char **argv){').replace('assert(nm==c.name', 'assert(constantBytes(c.type)>0);\n      assert(nm==c.name')
s=s.replace('real libraries, metadata,','real libraries, all constant type sizes, metadata,')
f.write_text(s)
