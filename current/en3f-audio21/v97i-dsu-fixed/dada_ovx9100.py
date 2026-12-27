import argparse
from hashlib import sha256
from pathlib import Path
from struct import Struct, unpack_from


STOCK = Path(__file__).resolve().parent / 'dada-camera-stock'
MODULES = {
    'ofilm': ('dada_ofilm_ovx9100_wide_i', '1c888fd7095781d5ccab29fc6234dd6005c41d1397bd9ba47bae344fead2dfae'),
    'sunny': ('dada_sunny_ovx9100_wide_ii', '219bd44b49c10339862b89ab5a3d33e513b2e6ce6e4a34a48d453342ea9fa37f'),
}
INDEX = Struct('<4I')
REGISTERS = Struct('<14I')
MODE = 24
POWER_UP = ((14, 3296000, 2), (4, 1, 1), (1, 1, 0), (3, 1, 1), (2, 1, 1), (0, 19200000, 1), (8, 1, 5))
POWER_DOWN = ((0, 0, 1), (8, 0, 1), (2, 0, 0), (3, 0, 0), (1, 0, 0), (4, 0, 0), (14, 0, 2))


class Chromatix:
    def __init__(self, blob):
        if (len(blob) < 0xd8 or not blob.startswith(b'QTI Chromatix Header\0') or
                b'Parameter Parser V5.2.1' not in blob[:0x58] or
                unpack_from('<II', blob, 0xa0) != (0xa8, 4)):
            raise ValueError('Expected an OVX9100 QTI V5.2.1 module')
        sections = {}
        end = 0xd8
        for index in range(4):
            kind, offset, size = unpack_from('<III', blob, 0xa8 + index * 12)
            if kind in sections or offset != end or not size or offset + size > len(blob):
                raise ValueError('Invalid QTI module section')
            sections[kind] = memoryview(blob)[offset:offset + size]
            end = offset + size
        if set(sections) != {0, 1, 2, 3} or end + 4 != len(blob) or unpack_from('<I', blob, 0x1c)[0] != end:
            raise ValueError('Unexpected QTI module section directory')
        self.pool = sections[1]
        self.index = {}
        for tag, offset, size, alias in INDEX.iter_unpack(sections[3]):
            if tag != len(self.index) + 1 or offset + size > len(self.pool) or not 0 < alias <= tag:
                raise ValueError(f'Invalid QTI data reference {tag:#x}')
            if tag != alias and self.index[alias] != (offset, size):
                raise ValueError(f'Invalid QTI alias {tag:#x}')
            self.index[tag] = offset, size
        headers = bytes(sections[0])
        if headers[0x40:0x50] != b'sensorDriverData':
            raise ValueError('Missing sensorDriverData header')
        offset, size = unpack_from('<II', headers, 0x6c)
        if size != 752 or offset + size > len(self.pool):
            raise ValueError('Unexpected sensorDriverData layout')
        self.driver = unpack_from('<188I', self.pool, offset)

    def data(self, tag):
        if tag not in self.index:
            raise ValueError(f'Unknown QTI data reference {tag:#x}')
        offset, size = self.index[tag]
        return self.pool[offset:offset + size]

    def word(self, tag):
        value = self.data(tag)
        if len(value) != 4:
            raise ValueError(f'Expected one word at QTI data reference {tag:#x}')
        return unpack_from('<I', value)[0]

    def writes(self, tag, count):
        table = self.data(tag)
        if not 0 < count <= 1500 or len(table) != count * REGISTERS.size:
            raise ValueError(f'Bad QTI register table length at {tag:#x}')
        writes = []
        for entry in REGISTERS.iter_unpack(table):
            address, values, data_tag, address_bytes, data_bytes, operation, delay_present, delay_tag = entry[6:]
            if (entry[0] or entry[2] or entry[4] or not 0x100 <= address <= 0xffff or
                    (values, address_bytes, data_bytes, operation) != (1, 2, 1, 0) or delay_present not in (0, 1)):
                raise ValueError(f'Unsupported QTI operation {operation} at register {address:#06x}')
            value = self.word(data_tag)
            delay = self.word(delay_tag) if delay_present else 0
            if value > 255 or delay > 20_000:
                raise ValueError(f'Invalid QTI value or delay at register {address:#06x}')
            writes.append((address, value, delay))
        return writes


def profile(vendor, directory=STOCK):
    name, digest = MODULES[vendor]
    source = directory / f'com.qti.sensormodule.{name}.bin'
    blob = source.read_bytes()
    if sha256(blob).hexdigest() != digest:
        raise ValueError(f'Unexpected SHA-256 for {source.name}')
    module = Chromatix(blob)
    driver = module.driver
    if bytes(module.data(driver[4])).rstrip(b'\0') != name.encode('ascii') or driver[16:22] != (0x20, 2, 2, 0x300a, 0x5650, 0xffff):
        raise ValueError('Sensor module does not match the OVX9100 wide camera')
    for count, tag, expected in ((driver[27], driver[28], POWER_UP), (driver[29], driver[30], POWER_DOWN)):
        if count != len(expected) or tuple(Struct('<III').iter_unpack(module.data(tag))) != expected:
            raise ValueError('Unexpected OVX9100 camera power sequence')
    if len(module.data(0x5f)) != 32 * 400:
        raise ValueError('Unexpected resolution table')
    mode = unpack_from('<100I', module.data(0x5f), MODE * 400)
    stream = module.data(mode[8])
    if len(stream) % 84:
        raise ValueError('Unexpected mode stream table')
    vc, _, data_type, _, _, width, height, bits, _ = unpack_from('<9I', stream)
    if (vc, data_type, width, height, bits) != (1, 0x2b, 2560, 1920, 10):
        raise ValueError('Mode 24 does not describe the OVX9100 RAW10 preview')
    _, _, _, init_count, init_tag = unpack_from('<5I', module.data(driver[142]))
    tables = {
        'init': module.writes(init_tag, init_count),
        'mode': module.writes(mode[36], mode[35]),
        'on': module.writes(driver[124], len(module.data(driver[124])) // REGISTERS.size),
        'off': module.writes(driver[126], len(module.data(driver[126])) // REGISTERS.size),
    }
    timing = {address: value for address, value, _ in tables['mode']}
    if ([timing.get(reg) for reg in range(0x3808, 0x380c)] != [width >> 8, width & 255, height >> 8, height & 255] or
            tables['init'][0][:2] != (0x0103, 1) or
            any(reg == 0x0100 and value for label in ('init', 'mode') for reg, value, _ in tables[label]) or
            [value for reg, value, _ in tables['on'] if reg == 0x0100] != [1] or
            [value for reg, value, _ in tables['off'] if reg == 0x0100] != [0]):
        raise ValueError('Unexpected OVX9100 output window or stream control')
    return tables


def camera_header():
    profiles = {vendor: profile(vendor) for vendor in MODULES}
    if any(profiles['ofilm'][table] != profiles['sunny'][table] for table in ('mode', 'on', 'off')):
        raise ValueError('The OVX9100 mode and stream control tables must match across vendors')
    tables = {'ofilm_init': profiles['ofilm']['init'], 'sunny_init': profiles['sunny']['init'],
              'mode24': profiles['ofilm']['mode'], 'start': profiles['ofilm']['on'], 'stop': profiles['ofilm']['off']}
    lines = ['struct ovx9100_write { uint16_t address; uint8_t value; uint16_t delay_us; };']
    for name, entries in tables.items():
        lines.append(f'static const struct ovx9100_write ovx9100_{name}[] = {{')
        lines.extend(f'\t{{ 0x{reg:04x}, 0x{value:02x}, {delay} }},' for reg, value, delay in entries)
        lines.append('};')
    return '\n'.join(lines) + '\n'


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.parse_args()
    for vendor in MODULES:
        counts = ', '.join(f'{name}={len(entries)}' for name, entries in profile(vendor).items())
        print(f'{vendor}: OVX9100 0x5650, mode {MODE} 2560x1920 RAW10, {counts}')
