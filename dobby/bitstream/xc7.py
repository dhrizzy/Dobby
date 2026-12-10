"""7-series FASM <-> configuration frames using the open Project X-Ray database (ISC licensed).

Replaces X-Ray's fasm2frames/xc7frames2bit/bit2fasm steps with Dobby's own code; frames are turned
into a bitstream by dobby.bitstream.frames.Device (own frame map, ECC and CRC).

    db = XrayDB("<prjxray-db>/artix7", "xc7a50t")
    frames = db.fasm_to_frames(open("top.fasm").read())
    Device("xc7a35t").new_bitstream(frames).save("top.bit")
"""
import json
import re
from pathlib import Path

_FEAT = re.compile(r"^\s*([A-Za-z0-9_]+)\.([^\s\[=]+)(?:\[(\d+)(?::(\d+))?\])?\s*(?:=\s*(\S+))?\s*$")


def _value(text, width):
    """FASM value: 4'b1010, 64'hDEAD..., 12'd5, or plain decimal."""
    if text is None:
        return (1 << width) - 1 if width else 1
    m = re.match(r"(\d+)?'([bhdo])([0-9a-fA-F_xX]+)$", text)
    if not m:
        return int(text, 0)
    digits = m.group(3).replace("_", "")
    return int(digits, {"b": 2, "h": 16, "d": 10, "o": 8}[m.group(2)])


def _yaml_map(path):
    """Read prjxray-db mapping/*.yaml (two-level `name:` / `  key: value` maps) without a YAML dependency."""
    out, cur = {}, None
    for line in Path(path).read_text().splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if not line.startswith(" "):
            cur = out.setdefault(line.split(":")[0].strip().strip('"'), {})
        elif cur is not None and ":" in line:
            k, v = line.split(":", 1)
            cur[k.strip()] = v.strip().strip("'\"")
    return out


def find_part(xray_root, part):
    """Locate a vendor part name (e.g. xc7a35ticsg324-1L) in prjxray-db: family dir, device, fabric, part.json."""
    p = part.lower()
    m = re.match(r"(xc7[aksvz]\d+t?)i?([a-z]+\d+)-?(\w*)$", p)
    if not m:
        raise KeyError(f"{part}: not a 7-series part name")
    dev, pkg, speed = m.groups()
    for fam in sorted(Path(xray_root).iterdir()):
        parts_yaml = fam / "mapping" / "parts.yaml"
        if not parts_yaml.exists():
            continue
        parts = _yaml_map(parts_yaml)
        names = [f"{dev}{pkg}-{speed}", f"{dev}{pkg}-{speed.rstrip('l')}"] + \
                sorted(n for n, v in parts.items() if v.get("device") == dev and v.get("package") == pkg)
        hit = next((n for n in names if n in parts and (fam / n / "part.json").exists()), None)
        if hit:
            fabric = _yaml_map(fam / "mapping" / "devices.yaml")[parts[hit]["device"]]["fabric"]
            return {"family_dir": fam, "device": parts[hit]["device"], "fabric": fabric,
                    "part_json": fam / hit / "part.json"}
    raise KeyError(f"{part}: not in the Project X-Ray database")


class XrayDB:
    def __init__(self, family_dir, fabric, words=101):
        self.root = Path(family_dir)
        self.tiles = json.loads((self.root / fabric / "tilegrid.json").read_text())
        self.words = words
        self._seg, self._pp = {}, {}

    def segbits(self, tile_type, block):
        """{feature: [(frame offset, bit offset, value)]} for one tile type and bit block."""
        key = (tile_type, block)
        if key not in self._seg:
            name = tile_type.lower() + ("" if block == "CLB_IO_CLK" else "." + block.lower())
            feats = {}
            for fname in (f"segbits_{name}.db", f"segbits_{name}.origin_info.db"):
                p = self.root / fname
                if not p.exists():
                    continue
                for line in p.read_text().splitlines():
                    parts = line.split()
                    if len(parts) < 2 or parts[0] in feats:
                        continue
                    bits = []
                    for b in parts[1:]:
                        if not re.match(r"!?\d+_\d+$", b):
                            continue  # origin_info annotations
                        val = 0 if b.startswith("!") else 1
                        fr, bit = b.lstrip("!").split("_")
                        bits.append((int(fr), int(bit), val))
                    feats[parts[0]] = bits
                break
            self._seg[key] = feats
        return self._seg[key]

    def _blocks(self, tile):
        info = self.tiles[tile]
        for block, b in info.get("bits", {}).items():
            alias = b.get("alias")
            yield (block, int(b["baseaddr"], 16), b["offset"], alias["type"] if alias else info["type"],
                   alias["start_offset"] if alias else 0)

    def fasm_to_frames(self, fasm, frames=None):
        """Apply FASM features to `frames` ({FAR: [words]}); returns (frames, unknown features)."""
        frames = {} if frames is None else frames
        unknown = []
        for line in fasm.splitlines():
            line = line.split("#", 1)[0].strip()
            if not line:
                continue
            m = _FEAT.match(line)
            if not m or m.group(1) not in self.tiles:
                unknown.append(line)
                continue
            tile, feat, hi, lo, val = m.groups()
            if hi is None:
                names = [(feat, 1)]
            else:
                hi, lo = int(hi), int(lo if lo is not None else hi)
                v = _value(val, hi - lo + 1)
                names = [(f"{feat}[{i}]", v >> (i - lo) & 1) for i in range(lo, hi + 1)]
            for name, on in names:
                if not on:
                    continue
                if not self._apply(frames, tile, name):
                    unknown.append(f"{tile}.{name}")
        return frames, unknown

    def ppips(self, tile_type):
        """Pseudo-PIPs: connections that exist without configuration bits (FASM may still list them)."""
        if tile_type not in self._pp:
            p = self.root / f"ppips_{tile_type.lower()}.db"
            self._pp[tile_type] = {l.split()[0] for l in p.read_text().splitlines() if l.strip()} if p.exists() else set()
        return self._pp[tile_type]

    def _apply(self, frames, tile, feature):
        hit = f"{self.tiles[tile]['type']}.{feature}" in self.ppips(self.tiles[tile]["type"])
        for block, base, offset, ttype, start in self._blocks(tile):
            bits = self.segbits(ttype, block).get(f"{ttype}.{feature}")
            if bits is None and "[" in feature:  # db stores single-digit indices zero-padded: INIT[00]
                f2 = re.sub(r"\[(\d+)\]", lambda m: f"[{int(m.group(1)):02d}]", feature)
                bits = self.segbits(ttype, block).get(f"{ttype}.{f2}")
            if bits is None:
                continue
            hit = True
            for fr, bit, val in bits:
                a = base + fr
                f = frames.setdefault(a, [0] * self.words)
                w, b = offset + (bit + start) // 32, (bit + start) % 32
                f[w] = (f[w] | (1 << b)) if val else (f[w] & ~(1 << b))
        return hit

    def frames_to_fasm(self, frames, tile_filter=None):
        """Decode set features of every tile (or those matching tile_filter) from frames."""
        out = []
        for tile, info in self.tiles.items():
            if tile_filter and not re.search(tile_filter, tile):
                continue
            for block, base, offset, ttype, start in self._blocks(tile):
                for feat, bits in self.segbits(ttype, block).items():
                    if not bits or not any(v for _, _, v in bits):
                        continue
                    ok = True
                    for fr, bit, val in bits:
                        f = frames.get(base + fr)
                        w, b = offset + (bit + start) // 32, (bit + start) % 32
                        if (((f[w] >> b) & 1) if f and w < len(f) else 0) != val:
                            ok = False
                            break
                    if ok:
                        out.append(tile + feat[len(ttype):])
        return out
