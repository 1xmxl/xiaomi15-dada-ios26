"""Keep foreground phases readable when display tracing interleaves console writes."""

import re

DPU_WRITE = re.compile(rb"(?:tl: w \d+ 0x[0-9a-f]{8} [01] at \d+\r?\n)+")
FOREGROUND = re.compile(
    rb"MESH_STRESS_(?:PHASE phase=[1-4] mode=(?:sync|async)|END) at_us=[1-9]\d{0,15}"
)


def restore_foreground_markers(log):
    # Match one foreground marker split by contiguous display-write lines.
    # Retain those lines as records with their original timestamps.
    def maybe_restore(match):
        left, writes, right, end = match.groups()
        together = left + right
        if FOREGROUND.fullmatch(together):
            return writes + together + end
        return match[0]

    pattern = rb"(?m)^(M(?:E(?:S(?:H[^\r\n]{0,90})?)?)?)(" + DPU_WRITE.pattern
    pattern += rb")([^\r\n]{1,96})(\r?\n)"
    return re.sub(pattern, maybe_restore, log)
