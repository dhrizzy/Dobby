"""Streaming VCD parser. Values are kept as strings ('0','1','x', 'b0101', 'r1.5')."""
from dataclasses import dataclass, field


@dataclass
class Var:
    name: str
    scope: str
    width: int
    code: str
    kind: str = "wire"

    @property
    def full(self):
        return f"{self.scope}.{self.name}" if self.scope else self.name


@dataclass
class VCD:
    timescale: str = "1ns"
    end: int = 0
    vars: list = field(default_factory=list)
    data: dict = field(default_factory=dict)   # code -> (times[], values[])

    def changes(self, var):
        return self.data.get(var.code, ([], []))

    def scopes(self):
        out = {}
        for v in self.vars:
            out.setdefault(v.scope, []).append(v)
        return out

    def toggles(self, var):
        """Bit-level transitions (x/z ignored) — used for activity-based power."""
        _, vals = self.changes(var)
        n, prev = 0, None
        for v in vals:
            bits = v[1:] if v[0] in "bB" else v
            if v[0] in "rR" or any(c not in "01" for c in bits):
                prev = None
                continue
            cur = int(bits, 2)
            if prev is not None:
                n += bin(prev ^ cur).count("1")
            prev = cur
        return n


def parse(path):
    vcd = VCD()
    scope = []
    by_code = vcd.data
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        # ---- header ----
        toks = []
        for line in f:
            toks += line.split()
            if "$enddefinitions" in line:
                break
        i = 0
        try:  # a truncated/corrupt header keeps whatever was declared before the damage
            while i < len(toks):
                t = toks[i]
                if t == "$scope":
                    scope.append(toks[i + 2])
                    i += 3
                elif t == "$upscope":
                    if scope:
                        scope.pop()
                    i += 1
                elif t == "$var":
                    j = toks.index("$end", i)  # ValueError if the declaration was cut off
                    kind, width, code, name = toks[i + 1], int(toks[i + 2]), toks[i + 3], toks[i + 4]
                    if i + 5 < j and toks[i + 5].startswith("["):  # "data [7:0]" written as two tokens
                        name += toks[i + 5]
                    vcd.vars.append(Var(name, ".".join(scope), width, code, kind))
                    by_code.setdefault(code, ([], []))
                    i = j
                elif t == "$timescale":
                    j = toks.index("$end", i)
                    vcd.timescale = "".join(toks[i + 1:j])
                    i = j
                i += 1
        except (IndexError, ValueError):
            pass
        # ---- value changes ----
        now, pending, in_comment = 0, None, False
        for line in f:
            for t in line.split():
                if in_comment:
                    in_comment = t != "$end"
                    continue
                c = t[0]
                if pending is not None:
                    _add(by_code, t, now, pending)
                    pending = None
                elif c == "#":
                    try:
                        now = int(t[1:])
                    except ValueError:  # corrupt timestamp: keep the previous time
                        pass
                elif c in "01xXzZ":
                    _add(by_code, t[1:], now, c.lower())
                elif c in "bBrR":
                    pending = c.lower() + t[1:].lower()
                elif t == "$comment":
                    in_comment = True
    vcd.end = now
    return vcd


def _add(by_code, code, now, val):
    d = by_code.get(code)
    if d is None:
        return
    times, vals = d
    if vals and vals[-1] == val:
        return
    if times and times[-1] == now:  # same-timestep update replaces
        vals[-1] = val
        return
    times.append(now)
    vals.append(val)


def fmt(val, width, radix="hex"):
    """Human-readable value for display."""
    if val[0] == "r":
        return val[1:]
    bits = val[1:] if val[0] == "b" else val
    if any(c not in "01" for c in bits):
        return bits if width == 1 else ("X" if "x" in bits else "Z")
    n = int(bits, 2)
    if radix == "bin":
        return bits.zfill(width)
    if radix == "dec":
        return str(n)
    if radix == "sdec" and width > 1 and n >> (width - 1):
        return str(n - (1 << width))
    if radix == "sdec":
        return str(n)
    return format(n, "x")
