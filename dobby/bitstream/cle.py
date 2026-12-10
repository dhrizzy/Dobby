"""UltraScale+ CLE (logic slice) configuration from Dobby's learned database: LUT contents on any slice."""
import re

from .frames import Device


def anchor(model, column_minors, x, y):
    """(FAR column of the slice's CLE, bit position of its tile base) for SLICE_X{x}Y{y}."""
    geo = model["geometry"]
    per = geo["rows_per_cr"]
    off = (per - 1 - y % per) + (1 if y % per < geo["hclk_offset"] else 0)
    base = geo["top"] - geo["step"] * off - (geo["step"] if off > geo["hclk_offset"] else 0)
    grid_col = model["slice_x"][str(x)][0]
    return model["far_col"][str(grid_col)], base


def lut_bits(db, site, bel):
    """[(FAR, word, bit, polarity)] for the 64 INIT bits of LUT `bel` (A..H) in `site` (SLICE_X#Y#)."""
    model = db["cle"]
    cm = db["rows"][0]["column_minors"]
    x, y = map(int, re.match(r"SLICE_X(\d+)Y(\d+)$", site).groups())
    if str(x) not in model["slice_x"]:
        raise KeyError(f"{site}: not a logic slice of {db['device']}")
    tt = model["slice_x"][str(x)][1]
    fc, base = anchor(model, cm, x, y)
    row_base = next(r["base"] for r in db["rows"] if r["base"] >> 24 == 0 and (r["base"] >> 18) & 0x3F == y // 60)
    out = []
    for dcol, minor, rel, pol in model["luts"][tt][bel.upper()]:
        col = fc + dcol
        if minor < 0:
            minor += cm[col]
        pos = base + rel
        out.append((row_base | (col << 8) | minor, pos // 32, pos % 32, pol))
    return out


def _place(db, site, rel):
    model, cm = db["cle"], db["rows"][0]["column_minors"]
    x, y = map(int, re.match(r"SLICE_X(\d+)Y(\d+)$", site).groups())
    fc, base = anchor(model, cm, x, y)
    row_base = next(r["base"] for r in db["rows"] if r["base"] >> 24 == 0 and (r["base"] >> 18) & 0x3F == y // 60)
    dcol, minor, off, pol = rel
    col = fc + dcol
    if minor < 0:
        minor += cm[col]
    return row_base | (col << 8) | minor, (base + off) // 32, (base + off) % 32, pol


def ff_bit(db, site, bel):
    """(FAR, word, bit, polarity) of the INIT bit of flip-flop `bel` (AFF, AFF2 ... HFF2) in `site`."""
    x = re.match(r"SLICE_X(\d+)Y", site).group(1)
    tt = db["cle"]["slice_x"][x][1]
    return _place(db, site, db["cle"]["ffs"][tt][bel.upper()])


def set_ff_init(dev: Device, frames, site, bel, value):
    a, wd, bit, pol = ff_bit(dev.db, site, bel)
    dev.set_bit(frames, a, wd, bit, (value & 1) ^ pol)


def get_ff_init(dev: Device, frames, site, bel):
    a, wd, bit, pol = ff_bit(dev.db, site, bel)
    return Device.get_bit(frames, a, wd, bit) ^ pol


def set_lut(dev: Device, frames, site, bel, init):
    """Write a 64-bit LUT INIT value into `frames` (as produced by Device.read_frames)."""
    for b, (a, wd, bit, pol) in enumerate(lut_bits(dev.db, site, bel)):
        dev.set_bit(frames, a, wd, bit, ((init >> b) & 1) ^ pol)


def get_lut(dev: Device, frames, site, bel):
    return sum((Device.get_bit(frames, a, wd, bit) ^ pol) << b
               for b, (a, wd, bit, pol) in enumerate(lut_bits(dev.db, site, bel)))
