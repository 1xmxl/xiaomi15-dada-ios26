from pathlib import Path
files=[f for f in Path('gpu-rt/crates/metal2vulkan-validation/fixtures').rglob('*') if f.suffix in ['.ll','.spvasm','.metal'] and b'\r\n' in f.read_bytes()]
for f in files:f.write_bytes(f.read_bytes().replace(b'\r\n',b'\n'))
print(len(files),'text fixtures normalized to source LF in the v76 working copy only')
