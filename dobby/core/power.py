"""Activity-based power estimate.

P_dyn = f[MHz] * sum(count_k * c_k[uW/MHz]) * alpha  (+ clock tree on every FF, alpha=1)
P_static = family table value.

This is an early-design estimate (think +/-50%), not signoff: the coefficients
are per-family averages, not characterised silicon data. alpha comes from the
simulation VCD when one exists, else the industry-default 12.5% toggle rate.
"""
import json
from pathlib import Path

from . import devices, reports, vcd as vcdmod

DEFAULT_ALPHA = 0.125


def activity(vcd):
    """Average toggle rate of non-clock bits per clock cycle, from a parsed VCD."""
    scalars = [v for v in vcd.vars if v.width == 1]
    if not scalars:
        return None
    counts = {v.code: vcd.toggles(v) for v in vcd.vars}
    clk = max(scalars, key=lambda v: counts[v.code])
    cycles = counts[clk.code] / 2
    if cycles < 2:
        return None
    seen, rates = {clk.code}, []
    for v in vcd.vars:
        if v.code in seen:
            continue
        seen.add(v.code)
        rates.append(counts[v.code] / (v.width * cycles))
    if not rates:
        return None
    return max(0.0, min(1.0, sum(rates) / len(rates)))


def estimate(proj):
    fam = devices.family(proj.family)
    cells = reports.load_stat(proj.build)
    if not cells:
        raise RuntimeError("run synthesis first: power needs the cell counts")
    summary = reports.summarize(cells)
    if proj.family == "ASIC":  # standard cells: only flops vs. everything else matters
        ff = summary.get("ff", 0)
        summary = {"ff": ff, "gate": sum(summary.values()) - ff}
    alpha, source = DEFAULT_ALPHA, "default 12.5% toggle rate"
    vcd_path = proj.build / "sim.vcd"
    if vcd_path.exists():
        a = activity(vcdmod.parse(vcd_path))
        if a is not None:
            alpha, source = a, f"simulation activity ({vcd_path.name})"
    coef = fam["uw_per_mhz"]
    f = float(proj.freq_mhz)
    rows = []
    for k, n in sorted(summary.items()):
        uw = n * coef.get(k, coef.get("gate", 0.05)) * f * alpha
        rows.append((k, n, uw / 1000.0))
    clock_mw = summary.get("ff", 0) * coef["ff"] * 0.5 * f / 1000.0
    dyn = sum(r[2] for r in rows) + clock_mw
    static = fam["static_mw"]
    return dict(family=proj.family, part=proj.part, freq_mhz=f, alpha=alpha, alpha_source=source,
                rows=rows, clock_mw=clock_mw, dynamic_mw=dyn, static_mw=static, total_mw=dyn + static)


def write_report(proj, est):
    lines = [f"Dobby power estimate  -  {est['family']} {est['part']} @ {est['freq_mhz']:g} MHz",
             "NOTE: early estimate (+/-50%), not signoff. Use vendor power tools for final numbers.",
             f"Toggle rate: {est['alpha'] * 100:.1f}%  ({est['alpha_source']})", "",
             f"{'Resource':<10}{'Count':>10}{'Power (mW)':>14}"]
    for k, n, mw in est["rows"]:
        lines.append(f"{k:<10}{n:>10}{mw:>14.3f}")
    lines += [f"{'clocks':<10}{'':>10}{est['clock_mw']:>14.3f}", "-" * 34,
              f"{'Dynamic':<20}{est['dynamic_mw']:>14.3f}", f"{'Static':<20}{est['static_mw']:>14.3f}",
              f"{'TOTAL':<20}{est['total_mw']:>14.3f} mW"]
    text = "\n".join(lines) + "\n"
    proj.build.mkdir(exist_ok=True)
    (proj.build / "power.rpt").write_text(text)
    (proj.build / "power.json").write_text(json.dumps(est, indent=2))
    return text


def load(build):
    p = Path(build) / "power.json"
    return json.loads(p.read_text()) if p.exists() else {}
