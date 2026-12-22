#!/bin/bash
# Formal verification of BZBZ with riscv-formal (SymbiYosys + solvers, all in OSS CAD Suite).
#   bash formal/run.sh [jobs] [bus]
# "bus" uses checks_bus.cfg: the load/store, register and causality checks with random bus waits.
# Fetches riscv-formal at a pinned commit into formal/riscv-formal, drops BZBZ in as a core,
# generates the checks and runs them. Prints one line per check and a pass count at the end.
set -e
HERE=$(cd "$(dirname "$0")" && pwd)
RF=$HERE/riscv-formal
COMMIT=c992aa61fdfe0846c5ed90324c596202a1c69b76
if [ ! -d "$RF" ]; then
  git clone -q https://github.com/YosysHQ/riscv-formal "$RF"
  git -C "$RF" checkout -q $COMMIT
fi
CORE=$RF/cores/bzbz
mkdir -p "$CORE"
cp "$HERE/wrapper.sv" "$CORE/"
if [ "$2" = bus ]; then cp "$HERE/checks_bus.cfg" "$CORE/checks.cfg"; else cp "$HERE/checks.cfg" "$CORE/"; fi
cp "$HERE"/../rtl/bzbz_core.v "$HERE"/../rtl/bzbz_decode.v "$HERE"/../rtl/bzbz_alu.v \
   "$HERE"/../rtl/bzbz_regfile.v "$HERE"/../rtl/bzbz_muldiv.v "$HERE"/../rtl/bzbz_defs.vh "$CORE/"
cd "$CORE"
rm -rf checks
python3 ../../checks/genchecks.py
make -C checks -k -j"${1:-$(nproc)}" > make.log 2>&1 || true
pass=0; fail=0
for d in checks/*/; do
  n=$(basename "$d")
  if [ -f "$d/PASS" ]; then pass=$((pass + 1)); else fail=$((fail + 1)); echo "FAIL $n"; fi
done
echo "riscv-formal: $pass passed, $fail failed"
[ $fail -eq 0 ]
