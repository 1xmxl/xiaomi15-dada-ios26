"""Read only the stock Dada flattened device tree, without dtc."""
from pathlib import Path
from struct import unpack_from

BASE = Path(__file__).resolve().parents[2] / 'v97i-dsu-fixed'
def nodes(blob):
    magic, size, tree, names, _, _, _, _, ns, ts = unpack_from('>10I', blob)
    if magic != 0xd00dfeed or size > len(blob) or tree+ts > size or names+ns > size:
        raise ValueError('bad FDT header')
    data = blob[tree:tree+ts]
    strings = blob[names:names+ns]
    stack, result, off = [], {}, 0
    while off < len(data):
        token, = unpack_from('>I', data, off)
        off += 4
        if token == 1:
            end = data.index(0, off)
            stack.append(data[off:end].decode())
            path = '/'.join(stack)
            if path in result:
                raise ValueError('duplicate node')
            result[path] = {}
            off = (end+4)&~3
        elif token == 2:
            stack.pop()
        elif token == 3:
            length, idx = unpack_from('>II', data, off)
            off += 8
            name = strings[idx:strings.index(0,idx)].decode()
            props = result['/'.join(stack)]
            if off+length > len(data) or name in props:
                raise ValueError('bad property')
            props[name] = data[off:off+length]
            off = (off+length+3)&~3
        elif token == 9 and not stack:
            return result
        elif token != 4:
            raise ValueError('bad FDT token')
    raise ValueError('missing FDT_END')

def require(condition, label):
    if not condition:
        raise ValueError(label)

def validate(tree):
    fp = tree['/soc/xiaomi_fingerprint']
    require(fp['compatible'] == b'xiaomi,xiaomi-fp\0' and fp['status'] == b'ok\0', 'board')
    def resolve(key):
        ref = fp[key]
        paths = [k for k,v in tree.items() if v.get('phandle') == ref]
        require(len(ref)==4 and len(paths)==1, key)
        return paths[0]
    tlmm = '/soc/pinctrl@f000000'
    require(fp['pinctrl-names']==b'reset_high\0reset_low\0irq_default\0','pinctrl names')
    for i,(name,pin,func,config) in enumerate([
        ('reset_high',111,b'gpi111\0','output-high'),
        ('reset_low',111,b'gpio\0','output-low'),
        ('irq_default',85,b'gpio\0','bias-pull-down')]):
        p = resolve('pinctrl-'+str(i))
        require(p==tlmm+'/fingerprint_'+name, name)
        mux,cfg = tree[p+'/mux'], tree[p+'/config']
        require(mux['pins']==cfg['pins']==f'gpio{pin}\0'.encode(),name+' pin')
        require(mux['function']==func and config in cfg,name+' mux')
        require(not ('output-low' in cfg and 'output-high' in cfg), 'conflicting output')
    def gpio(data,n):
        require(len(data)==12 and data[:4]==tree[tlmm]['phandle'] and unpack_from('>II',data,4)==(n,0),'gpio')
    gpio(fp['xiaomi,gpio_intr2'],111)
    gpio(fp['xiaomi,gpio_irq'],85)
    gpio(fp['xiaomi,gpio_ipc'],85)
    v18 = tree[resolve('fp_1v8_vreg-supply')]
    gpio(v18['gpio'],76)
    require('enable-active-high' in v18, '1.8V polarity')
    v33 = resolve('fp_3v3_vreg-supply')
    require(tree[v33.rsplit('/',1)[0]]['qcom,resource-name']==b'ldob9\0','rail')
    for key in ['regulator-min-microvolt','regulator-max-microvolt','qcom,init-voltage']:
        require(tree[v33][key]==(3300000).to_bytes(4,'big'),key)
    return sorted(k for k,v in tree.items() if k.endswith('/mux') and b'gpio111' in v.get('pins',b'').split(b'\0'))

if __name__ == '__main__':
    data = (BASE/'dada-camera-stock/dada.dtb').read_bytes()
    tree = nodes(data)
    print('GPIO111 mux definitions:', *validate(tree), sep='\n')
    key='/soc/pinctrl@f000000/fingerprint_reset_high/mux'
    tree[key]['pins']=b'gpio110\0'
    try:
        validate(tree)
    except ValueError as e:
        require(str(e)=='reset_high pin','wrong failure')
    else:
        raise AssertionError('pin conflict missed')
    print('DT checks passed. Hardware writes disabled.')
