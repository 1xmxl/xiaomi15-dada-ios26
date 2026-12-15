from concurrent.futures import ThreadPoolExecutor
from hashlib import sha1
import json
from pathlib import Path
import subprocess
import sys
from time import sleep
from zipfile import ZIP_DEFLATED, ZipFile

root = Path(sys.argv[1])
repo = 'gregkh/linux'
tag = 'b38d6c0b6e7f406a7feb7d46f184ec3edaac8c3b'
api = f'https://api.github.com/repos/{repo}'
destination = root / 'sources' / 'linux-7.0.14-ath12k-inputs.zip'

def download(url):
    return subprocess.check_output(
        ['curl.exe', '--ssl-revoke-best-effort', '--fail', '--silent', '--show-error',
         '--location', '--connect-timeout', '9', '--max-time', '30', '--retry', '2', url],
    )

def query(path):
    return json.loads(download(f'{api}/{path}'))

commit = query(f'git/tags/{tag}')['object']['sha']
top = query(f'git/commits/{commit}')['tree']['sha']
tree_cache = {}
files = {}

def children(path):
    if path in tree_cache:
        return tree_cache[path]
    if path:
        parent, _, leaf = path.rpartition('/')
        identifier = children(parent)[leaf]['sha']
    else:
        identifier = top
    body = query(f'git/trees/{identifier}')
    assert not body['truncated']
    result = {item['path']: item for item in body['tree']}
    tree_cache[path] = result
    return result

def keep(path):
    parent, _, leaf = path.rpartition('/')
    item = children(parent)[leaf]
    assert item['type'] == 'blob', item
    files[path] = item['sha']

for directory in ('drivers/net/wireless/ath/ath12k',
                  'drivers/net/wireless/ath/ath12k/wifi7', 'drivers/bus/mhi/host'):
    for name, item in children(directory).items():
        if item['type'] == 'blob' and name.endswith(('.h', '.c')):
            files[f'{directory}/{name}'] = item['sha']

for name, item in children('include/linux').items():
    if name.startswith('ieee80211-') and name.endswith('.h'):
        files[f'include/linux/{name}'] = item['sha']

for path in ('drivers/bus/mhi/common.h', 'drivers/soc/qcom/qmi_interface.c',
             'drivers/soc/qcom/qmi_encdec.c', 'include/linux/mhi.h', 'include/linux/ieee80211.h',
             'include/linux/soc/qcom/qmi.h', 'include/net/cfg80211.h', 'include/net/regulatory.h',
             'include/net/codel.h', 'include/net/ieee80211_radiotap.h', 'include/net/mac80211.h',
             'include/uapi/linux/nl80211.h', 'include/uapi/linux/rfkill.h'):
    keep(path)

print(f'{commit}: {len(files)} blobs', flush=True)

def fetch(entry):
    path, expected = entry
    url = f'https://raw.githubusercontent.com/{repo}/{commit}/{path}'
    data = download(url)
    actual = sha1(b'blob ' + str(len(data)).encode() + b'\0' + data).hexdigest()
    assert expected == actual, path
    return path, data

temp = destination.with_suffix('.zip.part')
with ThreadPoolExecutor(max_workers=12) as pool, ZipFile(temp, 'w', ZIP_DEFLATED) as zip:
    zip.writestr('PINNED-LINUX-SOURCE.json', json.dumps({'tag': tag, 'commit': commit, 'blobs': files}, indent=2))
    for count, (path, data) in enumerate(pool.map(fetch, files.items()), 1):
        zip.writestr(path, data)
        if count % 20 == 0:
            print(count, flush=True)
temp.replace(destination)
print(destination, flush=True)

