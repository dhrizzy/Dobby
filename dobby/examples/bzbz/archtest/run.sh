#!/bin/bash
# riscv-arch-test (RV32IM) through RISCOF, with the Sail model as the reference.
#   bash archtest/run.sh
# Needs on PATH: riscof, riscv32-unknown-elf-{gcc,objcopy,nm,objdump}, sail_riscv_sim, iverilog, vvp, make.
set -e
HERE=$(cd "$(dirname "$0")" && pwd)
AT=$HERE/riscv-arch-test
if [ ! -d "$AT" ]; then
  git clone -q --depth 1 --branch 3.9.1 https://github.com/riscv-non-isa/riscv-arch-test "$AT"
  # LA() pads with ".option rvc" in force, i.e. with compressed nops, which a core without the C
  # extension cannot execute. Pad with ordinary nops instead (the Sail reference runs the same
  # patched source, so the comparison is unchanged).
  sed -i '/define LA(reg,val)/,/endif/{/\.option rvc/d}' "$AT/riscv-test-suite/env/arch_test.h"
fi
cat > "$HERE/config.ini" <<CFG
[RISCOF]
ReferencePlugin=sail_cSim
ReferencePluginPath=$HERE/sail_cSim
DUTPlugin=bzbz
DUTPluginPath=$HERE/bzbz

[bzbz]
pluginpath=$HERE/bzbz
ispec=$HERE/bzbz/bzbz_isa.yaml
pspec=$HERE/bzbz/bzbz_platform.yaml
target_run=1
jobs=$(nproc)

[sail_cSim]
pluginpath=$HERE/sail_cSim
jobs=$(nproc)
CFG
cd "$HERE"
riscof run --config config.ini --suite "$AT/riscv-test-suite/" --env "$AT/riscv-test-suite/env" \
  --no-browser > riscof.log 2>&1 || true
python3 "$HERE/summary.py" "$HERE/riscof_work"
