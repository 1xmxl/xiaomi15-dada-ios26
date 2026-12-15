from pathlib import Path as P
p=P('pack86.py').read_text()
p=p.replace("cfg['ProgramArguments']+=['--max-restarts=1']", """lst='/lib/NativeAdrenoMetal.primelist'
  entries=(z/Path(lst).name).read_bytes()
  assert len(set(entries.splitlines()))==272 and b'/QuartzCore.framework/default.metallib' in entries
  assert all(i.startswith(b'/') and i.endswith(b'.metallib') and len(i)<1024 for i in entries.splitlines())
  cfg['ProgramArguments']+=['--max-restarts=1','--list=/redwood'+lst]""").replace("    assert pb not in files", "    assert lst not in files\n    patched[lst]=(0o100644,0,0,entries)\n    assert pb not in files")
assert 'patched[lst]' in p
P('pack86.py').write_text(p)
p=p.replace("  epoch=str(int(time.time()))","  report=json.loads((z/'verified86.json').read_bytes())\n  epoch=report['images']['port86-gpu-internal-unreleased.bin']['cmd'].split('epoch=')[1].split()[0]").replace("['perf','gpu','prime','cell','display']","['prime']")
P('repackprime86.py').write_text(p)
s=P('adapt86.py').read_text().replace("P('link86.ps1').write_text(s)", """P('link86.ps1').write_text(s.replace('-I "$sdk/usr/include/pthread"','-idirafter "$sdk/usr/include/pthread"'))""")
P('adapt86.py').write_text(s)

