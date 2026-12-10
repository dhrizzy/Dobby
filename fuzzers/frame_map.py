"""Fuzzer: derive a device's frame map + configuration sequence from two reference bitstreams.

    python fuzzers/frame_map.py DEVICE PART normal.bit perframecrc.bit

normal.bit:      an ordinary bitstream for the part
perframecrc.bit: the same design written with BITSTREAM.GENERAL.PERFRAMECRC (FAR before every frame)

Writes dobby/bitstream/db/DEVICE.json only after proving that Dobby regenerates normal.bit's
configuration payload byte-for-byte from what it learned. Nothing from the input files' headers
(design name, dates, tool info) is stored.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dobby.bitstream.frames import CMD, DB_DIR, Device, usplus_ecc, xc7_ecc  # noqa: E402
from dobby.bitstream.xilinx import REG, REGS, Bitstream  # noqa: E402

FAMILY = {93: ("ultrascaleplus", 8), 101: ("7series", 7), 123: ("ultrascale", 8)}


def learn(device, part, normal, pfcrc):
    nb, pf = Bitstream.load(normal), Bitstream.load(pfcrc)
    fdri = max((p for p in nb.packets if p.op == 2 and p.reg == REG["FDRI"]), key=lambda p: len(p.words))
    seq, far = [], None
    for p in pf.packets:
        if p.op == 2 and p.reg == REG["FAR"]:
            far = p.words[0]
        elif p.op == 2 and p.reg == REG["FDRI"] and p.words:
            seq.append((far, p.words))
    words = len(seq[0][1])
    family, col_shift = FAMILY[words]
    row_mask = ~((1 << (col_shift + 10)) - 1) & 0xFFFFFFFF
    rows, seen = [], set()
    for a, _ in seq:
        if a in seen:
            continue
        seen.add(a)
        base, col, minor = a & row_mask, (a >> col_shift) & 0x3FF, a & ((1 << col_shift) - 1)
        if not rows or rows[-1]["base"] != base:
            rows.append({"base": base, "column_minors": []})
        cm = rows[-1]["column_minors"]
        while len(cm) <= col:
            cm.append(0)
        cm[col] = max(cm[col], minor + 1)
    total = sum(sum(r["column_minors"]) for r in rows)
    n_stream = len(fdri.words) // words
    extra = (n_stream - total) / len(rows)
    sequence = []
    for p in nb.packets:
        if p.op == 0 and not p.words:
            if sequence and sequence[-1][0] == "nop":
                sequence[-1][1] += 1
            else:
                sequence.append(["nop", 1])
        elif p.op == 2 and p.reg == REG["FDRI"]:
            if p.words:
                sequence.append(["frames"])
        elif p.op == 2 and p.reg == REG["CRC"]:
            sequence.append(["crc"])
        elif p.op == 2:
            name = REGS[p.reg]
            inv = {v: k for k, v in CMD.items()}
            sequence.append(["w", name, inv.get(p.words[0], hex(p.words[0])) if name == "CMD" else hex(p.words[0])])
    ecc = {"7series": "xc7", "ultrascaleplus": "usplus"}.get(family)
    if extra != 2:
        sys.exit(f"expected 2 pad frames per row, stream has {extra}")
    path = DB_DIR / f"{device}.json"
    db = json.loads(path.read_text()) if path.exists() else {}  # keep other sections (e.g. "cle")
    db.update({"device": device, "part": part, "family": family, "idcode": hex(nb.idcode()), "frame_words": words,
               "far": {"col_shift": col_shift}, "layout": {"repeat_first": 0, "pad": 2},  # UG470/UG570 row layout
               "ecc": ecc, "preamble": nb.preamble.hex(), "rows": rows, "sequence": sequence,
               "source": "Learned by Dobby's frame_map fuzzer; contains bit-layout facts only."})
    dev = Device(device, db)
    frames = dev.read_frames(nb)
    # Frame data passes through a one-frame pipeline: in a per-frame-CRC stream the data written after
    # FAR=a configures the frame that follows a. (Pairing it with a itself shifts every address by one.)
    order = dev.addresses()
    nxt = dict(zip(order, order[1:]))
    bad = sum(frames.get(nxt[a]) != w for a, w in seq if a in nxt)
    if bad:
        sys.exit(f"{bad} frames disagree with the per-frame-CRC file")
    if ecc:
        stored = (lambda f: f[50] & 0x1FFF) if ecc == "xc7" else (lambda f: f[45] | ((f[46] & 0xFFFF) << 32))
        model = xc7_ecc if ecc == "xc7" else usplus_ecc
        wrong = sum(1 for f in frames.values() if any(f) and stored(f) != model(f))
        if wrong:
            sys.exit(f"ECC model disagrees on {wrong} frames")
    mine = dev.new_bitstream(frames).to_bytes()
    ref = nb.to_bytes()
    if mine[len(mine) - (len(ref) - len(nb.header)):] != ref[len(nb.header):]:
        sys.exit("regenerated configuration payload differs from the reference")
    path.write_text(json.dumps(db, indent=1))
    print(f"{device}: {family}, {len(rows)} rows, {total} frames, layout {db['layout']} -> regenerated exactly")


if __name__ == "__main__":
    learn(*sys.argv[1:5])
