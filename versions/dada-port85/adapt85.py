from pathlib import Path as P
p=P('gpu-rt/crates/metal2vulkan/src/lower/access/psb.rs')
s=p.read_text()
parts=P(str(p)+'.rej').read_text().split('@@ -')[1:]
for q in parts[::-1]:
 block='\n'.join(i[1:] for i in q.splitlines() if i.startswith('+'))+'\n'
 k=s.rfind('            Reach::Direct => {') if 'pointee' in q else s.index('            Reach::Direct => {')
 s=s[:k]+block+s[k:]
p.write_text(s)
p=P('gpu-bridge/frontend/NativeMetalPipelines.rs')
s=p.read_text()
u=P(str(p)+'.rej').read_text()
func='\n'.join(i[1:] for i in u[u.index('+fn parse_native'):u.index(' #[derive(Clone)]')].splitlines() if i.startswith('+'))
test='\n'.join(i[1:] for i in u[u.index('+    #[test]'):].splitlines() if i.startswith('+'))
s=s.replace('    Ok(ComputePipelineState {','    let reported_execution_width = compute_reported_execution_width(device, &raw, raw.max_total_threads_per_threadgroup());\n    Ok(ComputePipelineState {\n        reported_execution_width,').replace('    raw: rt::ComputePipelineState,','    raw: rt::ComputePipelineState,\n    reported_execution_width: u32,')
p.write_text(s+'\n'+func+'\nimpl ComputePipelineState {pub fn reported_execution_width(&self)->u32{self.reported_execution_width}}\n#[cfg(test)] mod g39_tests {use super::*;\n'+test+'\n }\n}\n')
for name in ['env-rust.ps1','rust76.ps1']:
 P(name.replace('76','85')).write_text((P('F:/dada-v76-work')/name).read_text().replace('dada-v76-work','dada-port85'))
