"""Wave 32 (en1t): synthesize NAS GetImsPref (0x0073) success for ANY modem error.

The bridge already answers 0x0073 with a synthetic Voice|Sms IMS preference when the
modem returns err 0x0003.  Audio16 trace showed CommCenter queries 0x0073 twice: the
first (err 0x0003) was synthesized, the second (err 0x004a) was forwarded as an error,
so iOS saw IMS preference unavailable and never started AP IMS registration.
"""
from hashlib import sha256


def apply_qmux(source, replace_once):
    old = (
        '\t\t\t\t} else if (err == 0x0003U &&\n'
        '\t\t\t\t\t\t    (pool->last_sys_mode == QMUX_NAS_SYS_MODE_LTE ||\n'
    )
    new = (
        '\t\t\t\t} else if (\n'
        '\t\t\t\t\t\t    (pool->last_sys_mode == QMUX_NAS_SYS_MODE_LTE ||\n'
    )
    source = replace_once(source, old, new)
    return source
