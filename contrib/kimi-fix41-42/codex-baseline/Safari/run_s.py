from pathlib import Path
import subprocess,time,hashlib
from capture_s import capture
here=Path(__file__).resolve().parent
root=here.parents[1]
serial='DADA_DEVICE_SERIAL'
def run(*a,timeout=15):
    print(*a,flush=True)
    return subprocess.run(a,check=True,timeout=timeout,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True).stdout
def fb(*a):return run('fastboot','-s',serial,*a)
def loader(*a):print(run('fastboot','-s','xnuloader',*a,timeout=35),flush=True)
def boot(image,expected):
    kernel=root/'dada-wave76-baseband/out/statusbar-firmware-wave76/kernel-stage-cell-en3f-fix40.xnup'
    uefi=root/'dada-uefi-release/dada-usb-no-wdt.img'
    for path,digest in [(kernel,'bc7767fab0263deaf765ecd99f631ce64e4ff21666a0c78b220d57be3fa5f099'),(uefi,'40b2821798e8aea2ddbcd7cbe5b106e158c48de7aa970e0e5d1e17272fc65e5d'),(image,expected)]:
        if hashlib.sha256(path.read_bytes()).hexdigest()!=digest:raise ValueError(path)
    rebooted=False
    for _ in range(65):
        if subprocess.check_output(['fastboot','devices']).split()==[serial.encode(),b'fastboot']:break
        if not rebooted and serial+'\tdevice' in subprocess.check_output(['adb','devices'],text=True):
            run('adb','-s',serial,'reboot','bootloader')
            rebooted=True
        time.sleep(2)
    else:raise TimeoutError('stock fastboot')
    if 'product: dada' not in fb('getvar','product') or 'current-slot: a' not in fb('getvar','current-slot'):raise ValueError('target')
    print(fb('boot',uefi))
    for _ in range(35):
        if subprocess.check_output(['fastboot','devices']).split()==[b'xnuloader',b'fastboot']:break
        time.sleep(1)
    else:raise TimeoutError('xnuloader')
    loader('oem','ramdisk')
    loader('stage',image)
    loader('stage',kernel)
    loader('oem','run')
    print(time.ctime(),flush=True)
    return time.monotonic()
if __name__=='__main__':capture(boot(here/'audio21-fix27s-safari.apfs','8f53b54138024f760a1654492eb126dcb951374ceabf96c814637cc6f40047b9'))
