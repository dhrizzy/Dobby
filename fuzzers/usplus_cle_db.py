"""Build the generalized CLE LUT database from usplus_lut.py results.

    python fuzzers/usplus_cle_db.py DEVICE WORKDIR [WORKDIR ...]

Learns, and stores in dobby/bitstream/db/DEVICE.json under "cle":
  slice_x:  SLICE X coordinate -> [grid column, tile type]
  far_col:  grid column -> configuration (FAR) column of the CLE
  luts:     tile type -> LUT letter -> 64 x [dcol, minor, bit offset from tile base, polarity]
            (dcol -1 with minor -1 means "last minor of the preceding column")
  geometry: rows per clock region, tile base rule
Every fuzzed LUT bit must be reproduced by the generalized model, or nothing is written.
"""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dobby.bitstream import cle  # noqa: E402
from dobby.bitstream.frames import DB_DIR  # noqa: E402


def main(device, *works):
    db_path = DB_DIR / f"{device}.json"
    db = json.loads(db_path.read_text())
    cm = db["rows"][0]["column_minors"]
    sites = [l.split() for l in (Path(works[0]) / "sites.txt").read_text().splitlines()]
    gridcols = sorted({int(s[5]) for s in sites})
    clecols = [i for i, m in enumerate(cm) if m == 16]
    if len(gridcols) != len(clecols):
        sys.exit(f"{len(gridcols)} CLE grid columns vs {len(clecols)} 16-minor frame columns")
    slice_x = {}
    for name, _, _, tt, _, col, _ in sites:
        slice_x[int(re.match(r"SLICE_X(\d+)", name).group(1))] = [int(col), tt]
    geo = {"rows_per_cr": 60, "top": 2928, "step": 48, "hclk_offset": 30}
    model = {"slice_x": {str(k): v for k, v in sorted(slice_x.items())},
             "far_col": {str(g): f for g, f in zip(gridcols, clecols)}, "geometry": geo, "luts": {}}
    luts = model["luts"]
    samples, ff_samples = [], []
    for w in works:
        if (Path(w) / "ff_result.json").exists():
            res = json.loads((Path(w) / "ff_result.json").read_text())
            found = {int(k): v for k, v in res["found"].items()}
            for j, nm in enumerate(res["names"]):
                i_s, bel = nm[1:].split("_")
                ff_samples.append((res["sample"][int(i_s)]["site"], bel, found.get(j)))
            continue
        res = json.loads((Path(w) / "lut_result.json").read_text())
        found = {int(k): v for k, v in res["found"].items()}
        for j, nm in enumerate(res["names"]):
            i_s, bel = nm[1:].split("_")
            site = res["sample"][int(i_s)]["site"]
            samples.append((site, bel, [found.get(j * 64 + b) for b in range(64)]))
    for site, bel, locs in samples:
        if not all(locs):
            continue
        x, y = map(int, re.match(r"SLICE_X(\d+)Y(\d+)", site).groups())
        tt = slice_x[x][1]
        fc, base = cle.anchor(model, cm, x, y)
        pat = []
        for a, wd, bit, pol in locs:
            dcol = ((a >> 8) & 0x3FF) - fc
            minor = a & 0xFF
            if dcol == -1:
                minor -= cm[fc - 1]  # store as negative: counted back from the end of the previous column
            pat.append([dcol, minor, wd * 32 + bit - base, pol])
        luts.setdefault(tt, {}).setdefault(bel, pat)
    model["ffs"] = ffs = {}
    for site, bel, loc in ff_samples:
        if not loc:
            continue
        x, y = map(int, re.match(r"SLICE_X(\d+)Y(\d+)", site).groups())
        fc, base = cle.anchor(model, cm, x, y)
        a, wd, bit, pol = loc
        dcol, minor = ((a >> 8) & 0x3FF) - fc, a & 0xFF
        if dcol == -1:
            minor -= cm[fc - 1]
        ffs.setdefault(slice_x[x][1], {}).setdefault(bel, [dcol, minor, wd * 32 + bit - base, pol])
    db["cle"] = model
    # every learned bit must be predicted exactly by the generalized model
    bad = 0
    for site, bel, locs in samples:
        if all(locs):
            pred = cle.lut_bits(db, site, bel)
            bad += sum(tuple(p) != tuple(l) for p, l in zip(pred, locs))
    for site, bel, loc in ff_samples:
        if loc:
            bad += tuple(cle.ff_bit(db, site, bel)) != tuple(loc)
    if bad:
        sys.exit(f"generalized model mispredicts {bad} learned bits; database not written")
    db_path.write_text(json.dumps(db, indent=1))
    print(f"{device}: CLE model from {len(samples)} LUTs ({sum(len(v) for v in luts.values())} tile/LUT patterns) "
          f"reproduces every learned bit")


if __name__ == "__main__":
    main(*sys.argv[1:])
