"""Build an isolated diagnostic DSU that enables the render-server frame trace."""
from hashlib import sha256
import plistlib
import struct

from prepare_dsu_no_uwb import build_candidate


JOB = '/System/Library/LaunchDaemons/com.apple.backboardd.plist'
JOB_SHA256 = '61f84fc9507bd02223c0ce59ef8eada5846463b7058879e91f73914d6aec4050'


def enable_trace(original):
    if sha256(original).hexdigest() != JOB_SHA256:
        raise ValueError('Unexpected backboardd launchd service configuration')
    job = plistlib.loads(original)
    if (job.get('Label') != 'com.apple.backboardd' or job['HighPriorityIO'] is not True or
            'SHENG_DIAG' in job['EnvironmentVariables']):
        raise ValueError('Unexpected backboardd environment')
    # This launchd build explicitly reports HighPriorityIO as an unknown key.
    # Omitting it makes room in the pinned APFS record for the new environment key.
    del job['HighPriorityIO']
    job['EnvironmentVariables']['SHENG_DIAG'] = '1'
    packed = plistlib.dumps(job, fmt=plistlib.FMT_BINARY)
    pad = len(original) - len(packed)
    if pad < 0:
        raise ValueError('The updated binary plist does not fit the original record')
    table, = struct.unpack_from('>Q', packed, len(packed) - 8)
    updated = bytearray(packed[:table] + b'\x0f' * pad + packed[table:])
    struct.pack_into('>Q', updated, len(updated) - 8, table + pad)
    if plistlib.loads(updated) != job:
        raise ValueError('The diagnostic binary plist did not round-trip')
    return bytes(updated)


if __name__ == '__main__':
    build_candidate(__doc__, JOB, enable_trace, levels=range(1, 10))
