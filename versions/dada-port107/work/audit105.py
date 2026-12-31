"""Keep the final source inputs for local review, before starting any compilers."""
from pathlib import Path
import sys
p=Path(__file__).with_name('build_v103.py')
text=p.read_text(encoding='utf8')
hook='        resource = subprocess.check_output([CLANG,'
assert text.count(hook)==1
text=text.replace(hook,'''        dst = WORK / sys.argv[1]
        assert dst.parent == WORK and dst.name.startswith("audit105")
        for rel, *_ in transforms:
            out = dst / Path(rel).name
            dst.mkdir(exist_ok=True)
            out.write_bytes((ov / rel).read_bytes())
        for path in ("osfmk/kern/sched_prim.c","osfmk/kern/sched_clutch.c","bsd/dev/hakios_dada_dpu.c","bsd/dev/redwood_input.h"):
            if (ov/path).is_file(): (dst/Path(path).name).write_bytes((ov/path).read_bytes())
        for path in cam_work.glob("annibale_camera*"):
            if path.is_file(): (dst / path.name).write_bytes(path.read_bytes())
        print("Saved", len(list(dst.iterdir())), dst)
        return
''' + hook)
exec(compile(text,str(p),'exec'),dict(__file__=str(p),__name__='__main__'))

