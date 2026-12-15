from pathlib import Path as P
p=P('audit97.py')
s=p.read_text().replace(" and 'bounded run complete (60 s' in s","")
s=s.replace(' return dict(rounds=rows,',""" ms=[int(v) for v in re.findall(r'boot #0 MPSS READY in (\\d+) ms',s)]
 timeout='boot #0 MPSS READY timeout' in s
 full='bounded run complete (60 s' in s
 return dict(ready_ms=ms,ready_timeout=timeout,completed_window=full,registration_tested=bool(rows),rounds=rows,""")
s=s.replace("   assert not r['registered_rounds']", "   assert r['completed_window'] and r['ready_ms'] and not r['ready_timeout']\n   assert not r['registered_rounds']")
p.write_text(s)
