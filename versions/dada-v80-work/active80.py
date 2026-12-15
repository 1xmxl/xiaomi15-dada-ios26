from pathlib import Path
import difflib,subprocess,shutil
w=Path(__file__).resolve().parent
o=(w/'active70.h').read_text()
i=o.index('   case NativeAdrenoMethodWaitFence: {');j=o.index('\n   }',i)
start=o.index('static kern_return_t\nrw_call(')
# Split out the small and frequent wait case. Leave failure reporting shared.
body=o[o.index('\n',i)+1:j]
s=o[:i]+o[o.index('\n',j+1)+1:]
s=s[:start]+'''static inline kern_return_t
rw_wait80(const void *in)
{
'''+body+'''
}

'''+s[start:]
i=s.index('   uint64_t started = clock_gettime_nsec_np')
j=s.index('   if (method == NativeAdrenoMethodBoAlloc',i)
s=s[:i]+'''   kern_return_t kr;
   if (method == NativeAdrenoMethodWaitFence) {
      kr = rw_wait80(in);
   } else {
      uint64_t started = clock_gettime_nsec_np(CLOCK_UPTIME_RAW);
      kr = rw_call_inner(method, in, in_size, out, out_size);
      rw_time(method, clock_gettime_nsec_np(CLOCK_UPTIME_RAW) - started);
   }
'''+s[j:]
assert s.count('rw_call_inner(')==3
assert o[o.index('   case NativeAdrenoMethodSubmit: {'):o.index('   case NativeAdrenoMethodWaitFence: {')] in s
(w/'wait-candidate80.h').write_text(s)
(w/'wait-candidate80.diff').write_text(''.join(difflib.unified_diff(o.splitlines(True),s.splitlines(True),'a/src/freedreno/vulkan/tu_knl_darwin_redwood.h','b/src/freedreno/vulkan/tu_knl_darwin_redwood.h')))
