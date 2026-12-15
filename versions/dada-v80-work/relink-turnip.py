from pathlib import Path
import shlex
import subprocess

target = 'src/freedreno/vulkan/libvulkan_freedreno.dylib'
lines = subprocess.check_output(['/home/BUILD_USER/.local/bin/ninja', '-t', 'commands', target], text=True).splitlines()
args = shlex.split(lines[-1])
assert args[args.index('-o') + 1] == target
args[args.index('-o') + 1] = '../libvulkan_freedreno.dylib'
old = '-Wl,-install_name,@rpath/libvulkan_freedreno.dylib'
assert args.count(old) == 1, [arg for arg in args if 'install_name' in arg]
args[args.index(old)] = '-Wl,-install_name,/usr/lib/libvulkan_freedreno.dylib'
args.extend(['-Wl,-no_fixup_chains','-Wl,-adhoc_codesign','-Wl,-not_for_dyld_shared_cache'])
subprocess.run(args, check=True)
