from pathlib import Path
import hashlib,zipfile,json,re,subprocess,sys,os
w=Path(__file__).resolve().parent
o=Path('F:/dada-v74-out')
p=o/'parse-v74-log.py'
s=p.read_text()
if 'def diagnostics(' not in s:
 s=s.replace("if __name__=='__main__':",r'''def diagnostics(texts):
    # Keep this separate from the time-filtered windows. Crash records may have no clock.
    seen=set()
    for t in texts:
        for line in t.splitlines():
            m=re.search(r'hakios: crash Geekbench [56]\[\d+\] signal \d+ pc [a-fA-F0-9]+.*? far [a-fA-F0-9]+|(?:v74 (?:panel busy=|sameframe count=|retire retries=|DAG )|v73 gemfail us=|missing NBFunction (?:libraryData|bitCodeOffset|bitCodeFileSize)|stitched library: |MiniIOMobileFramebuffer: swap \d+: the GPU is not done|ddpu: waiting for a scanout flip timed out|RedwoodGPU: pid \d+ gemNew rejected size)[^\r\n\x00]{0,135}',line)
            if m:seen.add(m[0])
    return sorted(seen)
if __name__=='__main__':''')
 p.write_text(s)
p=o/'capture-v74.py'
s=p.read_text()
s=s.replace("    parse=runpy.run_path(str(root/'parse-v74-log.py'))['parse']","    helpers=runpy.run_path(str(root/'parse-v74-log.py'))\n    parse=helpers['parse']")
s=s.replace("            summary=parse([p.read_bytes().decode('utf8','replace') for p in paths])","            texts=[p.read_bytes().decode('utf8','replace') for p in paths]\n            (folder/'events.json').write_text(json.dumps(helpers['diagnostics'](texts),indent=2))\n            summary=parse(texts)")
if 'import os' not in s:
 s=s.replace('import subprocess,','import os\nimport subprocess,').replace('    args=ap.parse_args()',"""    args=ap.parse_args()
    temp=Path('F:/dada-v74-work/tmp')
    temp.mkdir(parents=True,exist_ok=True)
    for key in ('TEMP','TMP','TMPDIR'):os.environ[key]=str(temp)
    os.environ['PYTHONDONTWRITEBYTECODE']='1'
    os.chdir(temp)
    args.fastboot=args.fastboot.resolve()""").replace('    os.chdir(temp)\n    args.fastboot=args.fastboot.resolve()','    args.fastboot=args.fastboot.resolve()\n    root=Path(__file__).resolve().parent\n    os.chdir(temp)').replace('    os.chdir(temp)\n    root=Path(__file__).resolve().parent','    os.chdir(temp)')
 p.write_text(s)
import runpy
r=runpy.run_path(str(o/'parse-v74-log.py'))
logs=[p.read_bytes().decode('utf-8','replace') for p in sorted((w/'logs').glob('*.log'))]
diags=r['diagnostics'](logs)
assert sum('signal 11 pc 19f2f1688' in d for d in diags)==1
assert len([d for d in diags if 'missing NBFunction' in d])>=3
print('Prior crash and missing selectors recognized across %d snapshots.'%len(logs))
test=subprocess.run([sys.executable,'-B',str(w/'checks74.py')],cwd=w,check=True,capture_output=True)
(w/'verification.log').write_bytes(test.stdout)
print(test.stdout.decode().splitlines()[-1])
meta=json.loads((w/'verified.json').read_text())
meta['build_archive']='F:/dada-v74-work/ios26-build-dada-v74-20261212.tar.gz'
meta['archive_sha256']=hashlib.sha256(Path(meta['build_archive']).read_bytes()).hexdigest()
meta['changed_objects']=['RedwoodGPU.cpo','MiniIOMobileFramebuffer.cpo','hakios_dada_dpu.o','hakios_cpu_idle.o']
meta['hardware_validated']=False
meta['checks']={p:(w/p).read_text(encoding='utf-16' if p=='plugin-check.log' and (w/p).read_bytes()[:2]==b'\xff\xfe' else 'utf8').splitlines() for p in ['test.log','cpu-test.log','plugin-check.log','verification.log']}
(o/'dada-v74-verified.json').write_text(json.dumps(meta,indent=2))
parts=[*sorted(w.glob('*.diff')),*[w/p for p in ['kernel74.py','metal74.py','link.ps1','pack74.py','checks74.py','test74.py','test_cpu74.py','cpu74.disasm','build.log','cpu-test.log','test.log','plugin-check.log','verification.log','finish74.py','prepare74.py','v73/fix-usblog.py','v73/symbols.py']]]
with zipfile.ZipFile(o/'dada-v74-source.zip','w',compression=zipfile.ZIP_DEFLATED) as z:
 for path in parts:z.write(path,path.relative_to(w).as_posix())
with zipfile.ZipFile(o/'dada-v74-source.zip') as z:
 assert z.testzip()==None and len([n for n in z.namelist() if n.endswith('.diff')])==5
print('verified archive',len(parts))
