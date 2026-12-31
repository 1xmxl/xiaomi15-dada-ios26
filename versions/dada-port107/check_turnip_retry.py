"""Usage: python3 check_turnip_retry.py /path/to/original/tu_shader.cc"""
from pathlib import Path
import sys, subprocess, tempfile

here = Path(__file__).resolve().parent
with tempfile.TemporaryDirectory() as folder:
    root = Path(folder)
    shader = root / 'src/freedreno/vulkan/tu_shader.cc'
    shader.parent.mkdir(parents=True)
    shader.write_text(Path(sys.argv[1]).read_text(encoding='utf8'), encoding='utf8', newline='\n')
    subprocess.run(['git', 'apply', str(here/'turnip-pvtmem-retry.patch')], cwd=root, check=True)
    source = shader.read_text(encoding='utf8')
    start = source.index('static VkResult\ntu_setup_pvtmem(')
    func = source[start:source.index('\n}', start)+2]
    assert 'pvtmem_bo->bo = NULL;' in func
    (root/'setup.inc').write_text(func, encoding='utf8')
    subprocess.run(['g++','-std=c++17','-O1','-g','-fsanitize=address,undefined','-no-pie',
                    '-I',folder,str(here/'test_turnip_retry.cpp'),'-o',str(root/'test')],check=True)
    subprocess.run([str(root/'test')],check=True)
