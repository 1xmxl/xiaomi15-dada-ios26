"""Extract complete pass shaders and compare their instruction mix with direct Vulkan."""
import argparse
from collections import Counter
from hashlib import sha256
from pathlib import Path
import re
import struct

HEADER = re.compile(r"MESH_SHADER_AUDIT id=(\d+) stage=(\d+) entry=(\w+) words=(\d+)\b")
DATA = re.compile(r"MESH_SHADER_WORDS id=(\d+) offset=(\d+) ([0-9a-f]+)\b")

def summary(words):
    if len(words) < 5 or words[0] != 0x07230203:
        raise ValueError("Invalid SPIR-V header")
    counts = Counter()
    modes = set()
    sections = 0
    position = 5
    in_function = False
    while position < len(words):
        size, opcode = divmod(words[position], 1 << 16)
        if not size or position + size > len(words):
            raise ValueError(f"Invalid instruction at word {position}")
        if opcode == 16 and size >= 3:
            modes.add(words[position + 2])
        if opcode == 54:
            in_function = True
            sections += 1
        if in_function:
            counts[opcode] += 1
        if opcode == 56:
            in_function = False
        position += size
    if in_function or not sections:
        raise ValueError("Incomplete function")
    return sum(counts.values()), sections, sorted(modes), counts

def parse(source):
    log = source.read_bytes().decode("utf-8", errors="replace").replace("\0", "\n")
    parts = {}
    for id_, offset, chunk in DATA.findall(log):
        if len(chunk) % 8:
            raise ValueError(f"Shader {id_} has an incomplete word")
        fragment = tuple(int(chunk[i:i+8], 16) for i in range(0, len(chunk), 8))
        ranges = parts.setdefault(id_, {})
        if ranges.setdefault(int(offset), fragment) != fragment:
            raise ValueError(f"Shader {id_} has conflicting chunks")
    metadata = {}
    for id_, stage, entry, size in HEADER.findall(log):
        record = (stage, entry, int(size))
        if metadata.setdefault(id_, record) != record:
            raise ValueError(f"Shader {id_} has conflicting headers")
    if parts.keys() != metadata.keys() or not parts:
        raise ValueError("Missing shader headers or words")
    seen = set()
    for id_, (stage, entry, size) in sorted(metadata.items(), key=lambda item: int(item[0])):
        words = []
        for start, fragment in sorted(parts[id_].items()):
            if start != len(words):
                raise ValueError(f"Shader {id_} is missing words")
            words.extend(fragment)
        if len(words) != size:
            raise ValueError(f"Shader {id_} has the wrong number of words")
        key = (stage, tuple(words))
        if key not in seen:
            seen.add(key)
            yield f"metal-{stage}-{entry}-{id_}", words
    if {stage for stage, _ in seen} != {"1", "16"}:
        raise ValueError("Expected both vertex and fragment shaders")

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("log", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("direct_shader", type=Path, nargs=2)
    args = p.parse_args()
    try:
        converted = list(parse(args.log))
        direct = []
        for path in args.direct_shader:
            blob = path.read_bytes()
            direct.append((f"direct-{path.stem}", struct.unpack(f"<{len(blob)//4}I", blob)))
        verified = [(name, words, summary(words)) for name, words in converted + direct]
        args.output.mkdir(parents=True, exist_ok=True)
        print("module\twords\tfunctions\tfunction_instructions\tmodes\timage_fetch\timage_sample\tbranches\tloads\tsha256")
        for name, words, (count, functions, modes, opcodes) in verified:
            blob = struct.pack(f"<{len(words)}I", *words)
            (args.output / f"{name}.spv").write_bytes(blob)
            print(name, len(words), functions, count, ",".join(map(str, modes)), opcodes[95],
                  sum(opcodes[op] for op in range(87, 95)), opcodes[249] + opcodes[250], opcodes[61],
                  sha256(blob).hexdigest(), sep="\t")
    except (OSError, ValueError, struct.error) as error:
        p.exit(2, f"{error}\n")

if __name__ == "__main__":
    main()
