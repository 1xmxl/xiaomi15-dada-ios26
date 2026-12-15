from pathlib import Path
w=Path(__file__).resolve().parent
out=Path('F:/dada-v74-out')
out.mkdir(exist_ok=True)
s=(w/'v73/pack.py').read_text().replace("out=w.parents[1]/'outputs'","out=Path('F:/dada-v74-out')").replace("Path('F:/dada-v71-out/dada-v71-clean-usb.bin')","w/'v73/dada-v73-7core-usb.bin'").replace('188edd128da79ba1bc60362ab7321bf4f5130bfd5cfdeffcbd57abfdd913ebec','a1124d98f74dccb21ce8ab57606f938c97b9e2136fc28c34cf8102e70a9c764e').replace('dada-v73-kernel','dada-v74-kernel').replace("b'v73 cpu us='","b'v74 scan us=',b'v74 panel busy=',b'v74 submit us=',b'v74 retire retries=',b'v73 gemfail us=',b'v73 cpu us='").replace("[(False,'dada-v73-7core-usb.bin'),(True,'dada-v73-8core-usb.bin')]","[(False,'dada-v74-7core-usb.bin')]").replace('dada-v73-*.bin','dada-v74-*.bin').replace('V73_EPOCH','V74_EPOCH').replace('    k=kf.read_bytes()','''    k=kf.read_bytes()
    assert b'newLibraryWithDAG:functions:error:' in metal and b'v74 DAG invalid input' in metal
    assert b'mayHaveHostAlias' in metal and b'disable-resource-owner-cache' in metal''')
s=s[:s.index('            if eight:')]+s[s.index("            cmd2="):]
(w/'pack74.py').write_text(s)
s=(w/'v73/parse-v73-log.py').read_text().replace("'frame':'us frames", """'submit':'us lookups probes hits timed work_us take_us',
        'scan':'us flips repeat guards expired timeout panel_busy tracking',
        'frame':'us frames""").replace("prefix='v73 '+kind+' '","prefix=('v74 ' if kind in ('scan','submit') else 'v73 ')+kind+' '").replace("        else:\n            n=total('frames')","""        elif kind=='submit':
            n=total('lookups')
            summary.update(lookups=n,probes=total('probes'),hits=total('hits'),timed=total('timed'),
                           probes_per_lookup=round(total('probes')/n,3) if n else None,
                           gpu_work_us=total('work_us'),surface_import_us=total('take_us'))
        elif kind=='scan':
            # All scan counters are cumulative and sampled every 600 zero-copy flips.
            summary['latest_since_boot']={k:v for k,v in rows[-1].items() if k!='us'}
        else:
            n=total('frames')""").replace('No complete v73 windows','No complete v73/v74 windows')
(out/'parse-v74-log.py').write_text(s)
s=(w/'v73/capture-v73.py').read_text().replace('parse-v73-log','parse-v74-log').replace("folder=root/datetime.now().strftime('logs-v73-", "folder=Path('F:/dada-v74-work')/datetime.now().strftime('logs-v74-").replace('folder.mkdir()', 'folder.mkdir(parents=True)').replace('default=20','default=30')
(out/'capture-v74.py').write_text(s)
