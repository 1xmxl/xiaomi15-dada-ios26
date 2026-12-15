"""Read the verified 23G90 IPSW and extract its v53ap restore volumes."""

import argparse
from pathlib import Path
import json
import plistlib
import shutil
from zipfile import ZipFile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('ipsw', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    with ZipFile(args.ipsw) as bundle:
        manifest = plistlib.loads(bundle.read('BuildManifest.plist'))
        assert manifest['ProductBuildVersion'] == '23G90'
        assert manifest['SupportedProductTypes'] == ['iPhone18,1']
        manifest_path = args.output / 'BuildManifest.plist'
        manifest_path.write_bytes(bundle.read('BuildManifest.plist'))
        identity, = [item for item in manifest['BuildIdentities']
                     if item['Info']['DeviceClass'] == 'v53ap'
                     and item['Info']['Variant'] == 'Customer Erase Install (IPSW)']
        paths = {kind: identity['Manifest'][kind]['Info']['Path']
                 for kind in ('Cryptex1,SystemOS', 'OS', 'Cryptex1,AppOS', 'Ap,ExclaveOS')}
        assert Path(paths['OS']).name == '094-95416-090.dmg.aea'
        print(json.dumps(paths), flush=True)
        (args.output / 'members.json').write_text(json.dumps(paths, indent=2) + '\n')
        for kind, path in paths.items():
            entry = bundle.getinfo(path)
            target = args.output / Path(entry.filename).name
            if target.is_file() and target.stat().st_size == entry.file_size:
                print(f'Existing {kind}: {target.name} {target.stat().st_size} bytes', flush=True)
                continue
            partial = target.with_suffix(target.suffix + '.partial')
            with bundle.open(entry) as source, partial.open('wb') as out:
                shutil.copyfileobj(source, out, 8 * 1024 * 1024)
            assert partial.stat().st_size == entry.file_size
            partial.replace(target)
            print(f'Extracted {kind}: {target.name} {entry.file_size} bytes', flush=True)


if __name__ == '__main__':
    main()
