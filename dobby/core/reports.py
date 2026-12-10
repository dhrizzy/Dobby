"""Parse Yosys `stat -json` and nextpnr `--report` output into plain dicts."""
import json
import re
from pathlib import Path

# Order matters: first match wins (e.g. SB_RAM40_4K is RAM, not a LUT).
_CLASSES = [
    ("ram", re.compile(r"RAM|BRAM|DP16K|DPR16|PDP|SP16K|SPRAM|EBR|LRAM|MEM|SDP|DPB", re.I)),
    ("dsp", re.compile(r"DSP|MULT|MAC|ALU54|PREADD", re.I)),
    ("io", re.compile(r"IO|IBUF|OBUF|IOBUF|^\$?_?TBUF|IB$|OB$|BB$|SEIO|DIFFIO|PAD", re.I)),
    ("carry", re.compile(r"CARRY|CCU2|CCU|ALU\b|^ALU$|SB_CARRY|MUXCY|XORCY|ADDER", re.I)),
    ("ff", re.compile(r"DFF|FF|LATCH|^DL|^FD[RSCPE]*|^S?E?DF|TRELLIS_FF|SDFF|ADFF", re.I)),
    ("lut", re.compile(r"LUT|COMB|SLICE|LC\b|MUX", re.I)),
]


def classify(cell_type):
    cell_type = cell_type.split("__")[-1]  # strip standard-cell library prefix (sky130_fd_sc_hd__dfxtp_1)
    for name, rx in _CLASSES:
        if rx.search(cell_type):
            return name
    return "gate"


def load_stat(build):
    """Cell counts by type from build/stat.json, or {} if synthesis hasn't run."""
    p = Path(build) / "stat.json"
    if not p.exists():
        return {}
    data = json.loads(p.read_text())
    if "design" in data and "num_cells_by_type" in data["design"]:
        return dict(data["design"]["num_cells_by_type"])
    total = {}
    for m in data.get("modules", {}).values():
        for k, v in m.get("num_cells_by_type", {}).items():
            total[k] = total.get(k, 0) + v
    return total


def stat_extra(build):
    """Area / transistor count where yosys reported one (ASIC flows)."""
    p = Path(build) / "stat.json"
    if not p.exists():
        return {}
    d = json.loads(p.read_text()).get("design", {})
    return {k: d[k] for k in ("area", "estimated_num_transistors", "num_cells") if k in d}


def summarize(cells):
    out = {}
    for t, n in cells.items():
        c = classify(t)
        out[c] = out.get(c, 0) + n
    return out


def load_pnr(build):
    """{'utilization': {bel: (used, avail)}, 'fmax': {clock: (achieved, target)}, 'paths': [...]}"""
    p = Path(build) / "report.json"
    if not p.exists():
        return {}
    d = json.loads(p.read_text())
    util = {k: (v.get("used", 0), v.get("available", 0)) for k, v in d.get("utilization", {}).items()}
    fmax = {k: (v.get("achieved", 0.0), v.get("constraint", 0.0)) for k, v in d.get("fmax", {}).items()}
    paths = []
    for cp in d.get("critical_paths", []):
        delay = sum(seg.get("delay", 0.0) for seg in cp.get("path", []))
        paths.append(dict(src=cp.get("from", "?"), dst=cp.get("to", "?"), delay_ns=delay,
                          hops=len(cp.get("path", []))))
    return dict(utilization=util, fmax=fmax, paths=paths)


def worst_slack_ok(pnr):
    """True if every clock met its target, None if there is no timing data."""
    if not pnr.get("fmax"):
        return None
    return all(a >= t for a, t in pnr["fmax"].values())
