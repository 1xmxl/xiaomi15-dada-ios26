import argparse
from pathlib import Path
from struct import pack_into, unpack_from


VECTORS = (b'__TEXT', b'__copyio_vectors')
CODE = (b'__TEXT_EXEC', b'__text')
START = b'_copyio_recover_table'
END = b'_copyio_recover_table_end'


def read_macho(data):
    if data[:8] != bytes.fromhex('cffaedfe0c000001'):
        raise ValueError('Expected an ARM64 Mach-O file')
    sections = {}
    symtab = None
    offset = 32
    for _ in range(unpack_from('<I', data, 16)[0]):
        command, size = unpack_from('<II', data, offset)
        if size < 8 or offset + size > len(data):
            raise ValueError('Invalid Mach-O load command')
        if command == 0x19:
            for index in range(unpack_from('<I', data, offset + 64)[0]):
                start = offset + 72 + 80 * index
                name, segment, address, length, file_at, _, relocs_at, relocs_count = unpack_from(
                    '<16s16sQQ4I', data, start,
                )
                sections[segment.rstrip(b'\0'), name.rstrip(b'\0')] = (address, length, file_at, relocs_at, relocs_count)
        elif command == 2:
            symtab = unpack_from('<4I', data, offset + 8)
        offset += size
    if symtab is None:
        raise ValueError('Mach-O has no symbols')
    symbols_at, count, strings_at, strings_size = symtab
    symbols = []
    for index in range(count):
        name_at, flags, section, _, address = unpack_from('<IBBHQ', data, symbols_at + 16 * index)
        start = strings_at + name_at
        end = data.find(b'\0', start, strings_at + strings_size)
        if end < 0:
            raise ValueError('Invalid Mach-O string index')
        symbols.append((data[start:end], flags, section, address))
    return sections, symbols


def repair_vectors(linked, assembly):
    input_sections, input_symbols = read_macho(assembly)
    output_sections, output_symbols = read_macho(linked)
    _, input_size, input_at, reloc_at, reloc_count = input_sections[VECTORS]
    table_address, table_size, table_at, _, output_reloc_count = output_sections[VECTORS]
    code_at, code_size, _, _, _ = output_sections[CODE]
    addresses = {}
    for name, flags, _, address in output_symbols:
        if flags & 0xee == 0x0e:
            addresses.setdefault(name, set()).add(address)

    if (input_size != table_size or table_size % 24 or output_reloc_count != 0 or reloc_count != table_size // 4
            or addresses.get(START) != {table_address} or addresses.get(END) != {table_address + table_size}):
        raise ValueError('Unexpected copyio recovery table layout')

    expected = {}
    for index in range(0, reloc_count, 2):
        site, subtract, target_site, target = unpack_from('<4I', assembly, reloc_at + 8 * index)
        if (site != target_site or site % 8 or site >= table_size or site in expected
                or subtract >> 24 != 0x1e or target >> 24 != 0x0e
                or input_symbols[subtract & 0xffffff][0] != START):
            raise ValueError('Unexpected ARM64 subtractor relocation')
        target_name = input_symbols[target & 0xffffff][0]
        address, = addresses[target_name]
        addend, = unpack_from('<q', assembly, input_at + site)
        pointer = address + addend
        if pointer % 4 or not code_at <= pointer < code_at + code_size:
            raise ValueError(f'Invalid copyio target {target_name!r}')
        expected[site] = pointer - table_address

    output = bytearray(linked)
    last_end = 0
    for site in range(0, table_size, 24):
        start, end, recovery = (expected[site + entry] for entry in (0, 8, 16))
        if not last_end <= start < end or start <= recovery < end:
            raise ValueError(f'Invalid copyio recovery range at {site:#x}')
        pack_into('<3q', output, table_at + site, start, end, recovery)
        last_end = end
    return bytes(output)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('kernel', type=Path)
    parser.add_argument('assembly', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    repaired = repair_vectors(args.kernel.read_bytes(), args.assembly.read_bytes())
    with args.output.open('xb') as stream:
        stream.write(repaired)
