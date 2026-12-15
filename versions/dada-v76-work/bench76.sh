set -euo pipefail
export MESA_SHADER_CACHE_DISABLE=true
mkdir -p results
cc -std=c11 -O2 -Imesa/include measure76.c -ldl -o measure76
for shape in 8x4 16x8 8x8; do
 export TGX=${shape%x*} TGY=${shape#*x}
 ./measure76 iosbase/*.spv candidate/*.spv direct/*.spv > "results/$shape.tsv" 2>"results/$shape.log"
 for s in candidate/*.spv; do
   base=direct
   case $s in *conv5*) base=iosbase; cmp "$base/${s##*/}" "$s";; esac
   cmp <(grep -v '^; CL prog ' "$base/${s##*/}.asm") <(grep -v '^; CL prog ' "$s.asm")
 done
done
for ((i=1;i<=12;i++)); do
 dirs=(iosbase candidate)
 if ((i % 2 == 0)); then dirs=(candidate iosbase);fi
 for d in "${dirs[@]}"; do
   TIMING=1 ./measure76 "$d"/conv[13]*.spv >"results/compile-$i-$d.tsv" 2>>results/timing.log
 done
done
echo COMPLETE
