from pathlib import Path
p=Path("finishlog.py")
s=p.read_text()
s=s.replace(r'hardware samples\).*? at_us=(\d+)(?=\s|\x00|$)',r'hardware samples\)').replace("if freq and int(freq[8])==row['us']:","if freq:\n                # The log ring may truncate the end of governor's line, including its timestamp.\n                stamp=re.search(r' at_us=(\\d+)(?=\\s|\\x00|$)',text[freq.end():].split('\\n',1)[0])\n                if stamp and int(stamp[1])!=row['us']:continue")
p.write_text(s)
