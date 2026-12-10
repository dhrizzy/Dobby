"""Device frame model for Xilinx 7-series / UltraScale+, driven entirely by Dobby's own database.

A database (dobby/bitstream/db/<device>.json) is produced by fuzzers/frame_map.py and holds:
  frame_words, far.col_shift, rows (base FAR + minors per column, in stream order),
  layout (repeat_first, pad), ecc ("xc7" or null), sequence (the configuration command
  sequence around the frame data), idcode, part.
"""
import json
import time
from pathlib import Path

from .xilinx import REG, Bitstream, Packet

DB_DIR = Path(__file__).with_name("db")
CMD = {"NULL": 0, "WCFG": 1, "MFW": 2, "LFRM": 3, "RCFG": 4, "START": 5, "RCRC": 7, "SWITCH": 9,
       "GRESTORE": 10, "SHUTDOWN": 11, "DESYNC": 13, "IPROG": 15}


def xc7_ecc(frame):
    """7-series per-frame ECC (word 50, bits [12:0]): Hamming code over bit positions plus overall parity."""
    ecc = 0
    for idx, word in enumerate(frame):
        if idx == 50:
            word &= 0xFFFFE000
        if not word:
            continue
        val = idx * 32 + (0x1360 if idx > 0x25 else 0x1340 if idx > 6 else 0x1320)
        for i in range(32):
            if word >> i & 1:
                ecc ^= val + i
    return (ecc & 0xFFF) | ((bin(ecc & 0x1FFF).count("1") & 1) << 12)


def usplus_ecc(frame):
    """UltraScale+ per-frame ECC (word 45 + word 46[15:0]), learned by fuzzing: four interleaved 12-bit
    SECDED codes, one per bit lane (bit % 4). A data bit at (word, bit) contributes
    code = ((word*32+bit) >> 2) + 0x518 with bit 11 set when that value has even weight."""
    lanes = [0, 0, 0, 0]
    for w, x in enumerate(frame):
        if w == 45:
            continue
        if w == 46:
            x &= 0xFFFF0000
        while x:
            b = (x & -x).bit_length() - 1
            x &= x - 1
            lo = ((w * 32 + b) >> 2) + 0x518
            lanes[b & 3] ^= lo | ((bin(lo).count("1") & 1 ^ 1) << 11)
    e = 0
    for lane, v in enumerate(lanes):
        for n in range(12):
            if v >> n & 1:
                e |= 1 << (4 * n + lane)
    return e


def bit_header(part, design="dobby"):
    """.bit header written by Dobby. Carries no user, host, licence or tool-install information."""
    def field(key, text):
        b = text.encode() + b"\x00"
        return key.encode() + len(b).to_bytes(2, "big") + b

    t = time.gmtime()
    return (b"\x00\x09\x0f\xf0\x0f\xf0\x0f\xf0\x0f\xf0\x00\x00\x01" + field("a", f"{design};UserID=0XFFFFFFFF")
            + field("b", part) + field("c", time.strftime("%Y/%m/%d", t)) + field("d", time.strftime("%H:%M:%S", t))
            + b"e\x00\x00\x00\x00")


def xray_rows(part):
    """7-series frame map from a Project X-Ray part.json: rows in configuration order, FAR =
    [25:23] block type, [22] bottom half, [21:17] row, [16:7] column, [6:0] minor."""
    blocks = {"CLB_IO_CLK": 0, "BLOCK_RAM": 1, "CFG_CLB": 2}
    rows = []
    for name, bt in sorted(blocks.items(), key=lambda kv: kv[1]):
        for half, hv in (("top", 0), ("bottom", 1)):
            for r, row in sorted(part["global_clock_regions"][half]["rows"].items(), key=lambda kv: int(kv[0])):
                cols = row["configuration_buses"].get(name, {}).get("configuration_columns", {})
                if cols:
                    cm = [cols[str(c)]["frame_count"] for c in range(len(cols))]
                    rows.append({"base": (bt << 23) | (hv << 22) | (int(r) << 17), "column_minors": cm})
    return rows


class Device:
    @classmethod
    def from_xray(cls, part_json, part, template="xc7a35t"):
        """Any 7-series part from X-Ray data; command sequence/preamble come from Dobby's learned template."""
        p = json.loads(Path(part_json).read_text())
        db = json.loads((DB_DIR / f"{template}.json").read_text())
        db.pop("cle", None)
        db.update(device=part, part=part, idcode=hex(p["idcode"]), rows=xray_rows(p))
        db["sequence"] = [["w", "IDCODE", db["idcode"]] if op[:2] == ["w", "IDCODE"] else op for op in db["sequence"]]
        return cls(part, db)

    def __init__(self, name, db=None):
        self.db = db or json.loads((DB_DIR / f"{name}.json").read_text())
        self.name = name
        self.words = self.db["frame_words"]
        self.col_shift = self.db["far"]["col_shift"]
        self.repeat_first = self.db["layout"]["repeat_first"]
        self.pad = self.db["layout"]["pad"]
        self._rows = [(r["base"], [r["base"] | (c << self.col_shift) | m
                                   for c, n in enumerate(r["column_minors"]) for m in range(n)])
                      for r in self.db["rows"]]

    def rows(self):
        return self._rows

    def addresses(self):
        return [a for _, addrs in self._rows for a in addrs]

    def stream_len(self):
        return sum(len(a) + self.repeat_first + self.pad for _, a in self._rows)

    def read_frames(self, bs):
        data = bs.frame_data()
        w = self.words
        if len(data) != self.stream_len() * w:
            raise ValueError(f"FDRI has {len(data) // w} frames, {self.name} needs {self.stream_len()}")
        frames, i = {}, 0
        for _, addrs in self._rows:
            i += self.repeat_first
            for a in addrs:
                frames[a] = data[i * w:(i + 1) * w]
                i += 1
            i += self.pad
        return frames

    def stream(self, frames):
        zero = [0] * self.words
        out = []
        for _, addrs in self._rows:
            if self.repeat_first:
                out += self._final(frames.get(addrs[0], zero))
            for a in addrs:
                out += self._final(frames.get(a, zero))
            out += zero * self.pad
        return out

    def _final(self, f):
        ecc = self.db.get("ecc")
        if ecc and any(f):
            f = list(f)
            if ecc == "xc7":
                f[50] = (f[50] & 0xFFFFE000) | xc7_ecc(f)
            elif ecc == "usplus":
                e = usplus_ecc(f)
                f[45], f[46] = e & 0xFFFFFFFF, (f[46] & 0xFFFF0000) | (e >> 32)
        return f

    def new_bitstream(self, frames, design="dobby"):
        """Complete bitstream generated by Dobby alone: header, command sequence, frames, CRCs."""
        pk = []
        for op in self.db["sequence"]:
            kind = op[0]
            if kind == "nop":
                pk += [Packet(0, 0, []) for _ in range(op[1])]
            elif kind == "frames":
                pk += [Packet(2, REG["FDRI"], []), Packet(2, REG["FDRI"], self.stream(frames), type2=True)]
            elif kind == "crc":
                pk.append(Packet(2, REG["CRC"], [0]))
            else:  # ["w", REG, value-or-CMD-name]
                v = op[2]
                v = CMD[v] if isinstance(v, str) and v in CMD else int(v, 16) if isinstance(v, str) else v
                pk.append(Packet(2, REG[op[1]], [v]))
        bs = Bitstream(header=bit_header(self.db["part"], design),
                       preamble=bytes.fromhex(self.db["preamble"]), packets=pk)
        bs.fix_crc()
        n = len(bs.to_bytes()) - len(bs.header)
        bs.header = bs.header[:-4] + n.to_bytes(4, "big")
        return bs

    @staticmethod
    def get_bit(frames, addr, word, bit):
        f = frames.get(addr)
        return (f[word] >> bit) & 1 if f else 0

    def set_bit(self, frames, addr, word, bit, value):
        f = list(frames.get(addr, [0] * self.words))
        f[word] = (f[word] | (1 << bit)) if value else (f[word] & ~(1 << bit))
        frames[addr] = f
