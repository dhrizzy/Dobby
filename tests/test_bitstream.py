"""Dobby's own Xilinx bitstream code: packets, CRC, UltraScale+ frame model, from-scratch generation.
Uses synthetic data only; no vendor-generated files are needed or stored."""
import random

from dobby.bitstream import usplus
from dobby.bitstream.xilinx import REG, Bitstream, Packet, header_fields


def test_packet_roundtrip_and_crc():
    pk = [Packet(0, 0, []), Packet(2, REG["CMD"], [7]), Packet(2, REG["FAR"], [0]), Packet(2, REG["CMD"], [1]),
          Packet(2, REG["FDRI"], []), Packet(2, REG["FDRI"], [random.getrandbits(32) for _ in range(930)], True),
          Packet(2, REG["CRC"], [0]), Packet(2, REG["CMD"], [13])]
    bs = Bitstream(preamble=b"\xff" * 8 + bytes.fromhex("aa995566"), packets=pk)
    bs.fix_crc()
    back = Bitstream.parse(bs.to_bytes())
    assert back.to_bytes() == bs.to_bytes()
    (exp, got), = back.check_crc()
    assert exp == got != 0
    back.packets[5].words[3] ^= 1  # any flipped configuration bit must break the CRC
    (exp, got), = back.check_crc()
    assert exp != got


def test_zu9eg_frame_model():
    dev = usplus.Device("xczu9eg")
    assert dev.words == 93 and dev.stream_len() == 71260
    rows = dev.rows()
    assert len(rows) == 14 and sum(len(a) for _, _, a in rows) == 71232
    assert len({a for _, _, addrs in rows for a in addrs}) == 71232  # every address unique


def test_generate_from_scratch_roundtrip():
    dev = usplus.Device("xczu9eg")
    rng = random.Random(1)
    addrs = [a for _, _, aa in dev.rows() for a in aa]
    frames = {a: [rng.getrandbits(32) for _ in range(93)] for a in rng.sample(addrs, 50)}
    bs = dev.new_bitstream(frames)
    raw = bs.to_bytes()
    back = Bitstream.parse(raw)
    assert all(e == g for e, g in back.check_crc())
    assert {a: f for a, f in dev.read_frames(back).items() if any(f)} == frames
    h = header_fields(back.header)
    assert h["a"].startswith("dobby") and h["b"] == "xczu9eg-ffvb1156-2-e"
    assert int.from_bytes(back.header[-4:], "big") == len(raw) - len(back.header)


def test_database_has_no_personal_or_vendor_data():
    text = (usplus.DB_DIR / "xczu9eg.json").read_text().lower()
    for bad in ("license", "licence", "hostid", "mac", "user", "dhruv", "vivado", "c:\\", "d:\\", "xilinx.lic"):
        assert bad not in text, bad


def test_fast_crc_matches_reference():
    from dobby.bitstream.xilinx import crc_step, crc_step_bitwise
    rng = random.Random(7)
    a = b = 0
    for _ in range(2000):
        reg, word = rng.randrange(32), rng.getrandbits(32)
        a, b = crc_step(a, reg, word), crc_step_bitwise(b, reg, word)
        assert a == b
