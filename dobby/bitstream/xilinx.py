"""Xilinx configuration bitstream reader/writer (7-series, UltraScale, UltraScale+).

Written from the publicly documented packet format (UG470 / UG570 configuration user guides):
sync word, type-1/type-2 packets, configuration registers, frame data and the configuration CRC.
No vendor code or data is used.
"""
import struct
from dataclasses import dataclass, field

SYNC = 0xAA995566
REGS = {0: "CRC", 1: "FAR", 2: "FDRI", 3: "FDRO", 4: "CMD", 5: "CTL0", 6: "MASK", 7: "STAT", 8: "LOUT",
        9: "COR0", 10: "MFWR", 11: "CBC", 12: "IDCODE", 13: "AXSS", 14: "COR1", 16: "WBSTAR", 17: "TIMER",
        19: "RBCRCSW", 22: "BOOTSTS", 24: "CTL1", 31: "BSPI"}
REG = {v: k for k, v in REGS.items()}
CMDS = {0: "NULL", 1: "WCFG", 2: "MFW", 3: "LFRM", 4: "RCFG", 5: "START", 6: "RCAP", 7: "RCRC", 8: "AGHIGH",
        9: "SWITCH", 10: "GRESTORE", 11: "SHUTDOWN", 12: "GCAPTURE", 13: "DESYNC", 15: "IPROG", 16: "CRCC",
        17: "LTIMER", 18: "BSPI_READ", 19: "FALL_EDGE"}
FRAME_WORDS = {"7series": 101, "ultrascale": 123, "ultrascaleplus": 93}
_CRC_POLY = 0x82F63B78  # CRC-32C (Castagnoli), reflected


def _table():
    t = []
    for i in range(256):
        c = i
        for _ in range(8):
            c = (c >> 1) ^ _CRC_POLY if c & 1 else c >> 1
        t.append(c)
    return t


_T = _table()


def crc_step_bitwise(crc, reg, word):
    """Reference definition: fold (5-bit register address << 32 | data), LSB first, into the CRC."""
    val = (reg << 32) | word
    for _ in range(37):
        crc = (crc >> 1) ^ _CRC_POLY if (val ^ crc) & 1 else crc >> 1
        val >>= 1
    return crc


def crc_step(crc, reg, word):
    """Table-driven equivalent of crc_step_bitwise: 4 data bytes, then the 5 address bits."""
    crc ^= word
    crc = _T[crc & 0xFF] ^ (crc >> 8)
    crc = _T[crc & 0xFF] ^ (crc >> 8)
    crc = _T[crc & 0xFF] ^ (crc >> 8)
    crc = _T[crc & 0xFF] ^ (crc >> 8)
    for _ in range(5):
        crc = (crc >> 1) ^ _CRC_POLY if (reg ^ crc) & 1 else crc >> 1
        reg >>= 1
    return crc


@dataclass
class Packet:
    op: int            # 0 NOP, 1 read, 2 write
    reg: int
    words: list
    type2: bool = False

    @property
    def name(self):
        return REGS.get(self.reg, f"R{self.reg}")


@dataclass
class Bitstream:
    header: bytes = b""          # .bit file header (kept verbatim for round-trips)
    preamble: bytes = b""        # bytes between header and the sync word (dummy/bus-width words)
    packets: list = field(default_factory=list)
    trailer: bytes = b""

    # ------------------------------------------------------------- reading
    @classmethod
    def parse(cls, data):
        bs = cls()
        start = data.find(struct.pack(">I", SYNC))
        if start < 0:
            raise ValueError("no sync word: not a Xilinx bitstream")
        # .bit header: everything up to the 'e' field's payload; keep raw bytes before the payload
        bs.header, payload = _split_header(data, start)
        sync = payload.find(struct.pack(">I", SYNC))
        bs.preamble = payload[:sync + 4]
        words = struct.unpack(f">{(len(payload) - sync - 4) // 4}I", payload[sync + 4:sync + 4 + (len(payload) - sync - 4) // 4 * 4])
        bs.trailer = payload[sync + 4 + len(words) * 4:]
        i, reg = 0, None
        while i < len(words):
            h = words[i]
            kind = h >> 29
            if kind == 1:
                op, reg, n = (h >> 27) & 3, (h >> 13) & 0x3FFF, h & 0x7FF
                bs.packets.append(Packet(op, reg, list(words[i + 1:i + 1 + n])))
                i += 1 + n
            elif kind == 2:
                op, n = (h >> 27) & 3, h & 0x7FFFFFF
                bs.packets.append(Packet(op, reg, list(words[i + 1:i + 1 + n]), type2=True))
                i += 1 + n
            else:  # after DESYNC the stream ends with padding; keep it verbatim
                bs.trailer = struct.pack(f">{len(words) - i}I", *words[i:]) + bs.trailer
                break
        return bs

    @classmethod
    def load(cls, path):
        with open(path, "rb") as f:
            return cls.parse(f.read())

    def writes(self, name):
        return [p for p in self.packets if p.op == 2 and p.reg == REG[name]]

    def idcode(self):
        w = self.writes("IDCODE")
        return w[0].words[0] if w and w[0].words else None

    def frame_data(self):
        """Concatenated FDRI payload (all frames, in write order)."""
        out = []
        for p in self.writes("FDRI"):
            out += p.words
        return out

    # ------------------------------------------------------------- CRC
    def check_crc(self):
        """Recompute the configuration CRC; returns [(expected, computed)] for every CRC check write."""
        crc, out = 0, []
        for p in self.packets:
            if p.op != 2:
                continue
            for w in p.words:
                if p.reg == REG["CRC"]:
                    out.append((w, crc))
                    crc = 0
                    continue
                if p.reg == REG["CMD"] and w == 7:  # RCRC
                    crc = 0
                    continue
                crc = crc_step(crc, p.reg, w)
        return out

    def fix_crc(self):
        """Rewrite every CRC check value to match the (possibly modified) payload."""
        crc = 0
        for p in self.packets:
            if p.op != 2:
                continue
            for k, w in enumerate(p.words):
                if p.reg == REG["CRC"]:
                    p.words[k] = crc
                    crc = 0
                elif p.reg == REG["CMD"] and w == 7:
                    crc = 0
                else:
                    crc = crc_step(crc, p.reg, w)

    # ------------------------------------------------------------- writing
    def to_bytes(self):
        out = [self.header, self.preamble]
        words = []
        for p in self.packets:
            if p.type2:
                words.append((2 << 29) | (p.op << 27) | len(p.words))
            else:
                words.append((1 << 29) | (p.op << 27) | (p.reg << 13) | len(p.words))
            words += p.words
        out.append(struct.pack(f">{len(words)}I", *words))
        out.append(self.trailer)
        return b"".join(out)

    def save(self, path):
        with open(path, "wb") as f:
            f.write(self.to_bytes())


def _split_header(data, sync_pos):
    """Split a .bit file into (header bytes incl. the 'e' length field, raw configuration payload)."""
    if data[:2] == b"\x00\x09":
        i = data.find(b"e", 13)
        while i >= 0 and i < sync_pos:
            # the 'e' field is followed by a 4-byte big-endian length, then the payload
            if i + 5 <= sync_pos and data.find(struct.pack(">I", SYNC), i + 5) > i:
                n = struct.unpack(">I", data[i + 1:i + 5])[0]
                if i + 5 + n == len(data):
                    return data[:i + 5], data[i + 5:]
            i = data.find(b"e", i + 1)
    return b"", data  # raw .bin: no header


def header_fields(header):
    """Readable .bit header fields (design, part, date, time) — never copied into Dobby's database."""
    out, i = {}, 13
    while i < len(header) - 5:
        key = chr(header[i])
        if key == "e":
            break
        n = struct.unpack(">H", header[i + 1:i + 3])[0]
        out[key] = header[i + 3:i + 3 + n].rstrip(b"\x00").decode(errors="replace")
        i += 3 + n
    return out
