"""Run the V97i host-side regressions without a phone, firmware or build tree."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

versions = Path(__file__).resolve().parents[1] / "versions"
for compiler in ("gcc", "g++", "clang-21", "clang++-21"):
    if not shutil.which(compiler):
        sys.exit(f"Missing {compiler}")

with tempfile.TemporaryDirectory(prefix="dada-check-") as tmp:
    for version in ("96f/newinc", "97d", "97i"):
        rel = "dada-port" + version
        shutil.copytree(versions / rel, Path(tmp) / rel)
    work = Path(tmp) / "dada-port97i"

    def run(*args):
        print("+", *args, flush=True)
        subprocess.run(args, cwd=work, check=True)

    for test in ("test_control", "test_qmux", "test97h", "test_map"):
        run("gcc", "-O1", "-g", "-fsanitize=address,undefined", "-no-pie",
            "-fno-sanitize-recover=all", "-I../dada-port96f/newinc", test + ".c", "-o", test)
        run("./" + test)
    for script in ("test_reopen", "test97e", "test97f", "test97g", "test97i"):
        run(sys.executable, script + ".py")
print("PASS V97i offline checks (9 suites)")
