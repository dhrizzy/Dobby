"""Print one line per arch test (pass/fail) from a RISCOF work directory, and a total."""
import sys
from pathlib import Path

work = Path(sys.argv[1])
results = []
for ref in sorted(work.rglob("Reference-*.signature")):
    dut = ref.parent.parent / "dut" / "DUT-bzbz.signature"
    name = ref.parent.parent.name
    ok = dut.exists() and dut.read_text().split() == ref.read_text().split() and ref.read_text().strip() != ""
    results.append((name, ok))
for name, ok in results:
    print(f"{'pass' if ok else 'FAIL'}  {name}")
passed = sum(ok for _, ok in results)
print(f"riscv-arch-test: {passed}/{len(results)} passed")
sys.exit(0 if results and passed == len(results) else 1)
