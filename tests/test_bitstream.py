"""Dobby's own Xilinx bitstream code: packets, CRC, UltraScale+ frame model, from-scratch generation.
Uses synthetic data only; no vendor-generated files are needed or stored."""
import random

from dobby.bitstream import frames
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
    dev = frames.Device("xczu9eg")
    assert dev.words == 93 and dev.stream_len() == 71260
    rows = dev.rows()
    assert len(rows) == 14 and sum(len(a) for _, a in rows) == 71232
    assert len(set(dev.addresses())) == 71232  # every address unique


def test_generate_from_scratch_roundtrip():
    dev = frames.Device("xczu9eg")
    rng = random.Random(1)
    addrs = dev.addresses()
    fr = {a: [rng.getrandbits(32) for _ in range(93)] for a in rng.sample(addrs, 50)}
    bs = dev.new_bitstream(fr)
    raw = bs.to_bytes()
    back = Bitstream.parse(raw)
    assert all(e == g for e, g in back.check_crc())
    got = {a: f for a, f in dev.read_frames(back).items() if any(f)}
    assert got.keys() == fr.keys()
    for a, f in fr.items():  # data identical; word 45 + word 46[15:0] carry the recomputed ECC
        g = got[a]
        assert g[:45] == f[:45] and g[47:] == f[47:] and g[46] >> 16 == f[46] >> 16
        assert (g[45] | (g[46] & 0xFFFF) << 32) == frames.usplus_ecc(g)
    h = header_fields(back.header)
    assert h["a"].startswith("dobby") and h["b"] == "xczu9eg-ffvb1156-2-e"
    assert int.from_bytes(back.header[-4:], "big") == len(raw) - len(back.header)


def test_database_has_no_personal_or_vendor_data():
    text = " ".join(p.read_text().lower() for p in frames.DB_DIR.glob("*.json"))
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


def test_xc7_frame_model_and_ecc():
    from dobby.bitstream.frames import Device, xc7_ecc
    dev = Device("xc7a35t")
    assert dev.words == 101 and len(dev.rows()) == 6 and len(dev.addresses()) == 5408
    rng = random.Random(3)
    frames = {a: [rng.getrandbits(32) for _ in range(101)] for a in rng.sample(dev.addresses(), 20)}
    back = dev.read_frames(Bitstream.parse(dev.new_bitstream(frames).to_bytes()))
    for a, f in frames.items():
        g = back[a]
        assert g[:50] == f[:50] and g[51:] == f[51:]  # word 50's low 13 bits carry the ECC
        assert g[50] & 0x1FFF == xc7_ecc(g)


def test_cle_lut_model():
    from dobby.bitstream import cle
    dev = frames.Device("xczu9eg")
    rng = random.Random(5)
    xs = sorted(map(int, dev.db["cle"]["slice_x"]))
    for _ in range(25):
        site = f"SLICE_X{rng.choice(xs)}Y{rng.randrange(420)}"
        fr = {}
        inits = {bel: rng.getrandbits(64) for bel in "ABCDEFGH"}
        positions = set()
        for bel, v in inits.items():
            bits = cle.lut_bits(dev.db, site, bel)
            assert len(bits) == 64
            positions |= {(a, w, b) for a, w, b, _ in bits}
            for a, w, b, _ in bits:
                assert 0 <= w < 93 and w not in (45,) and not (w == 46 and b < 16)  # never the ECC field
            cle.set_lut(dev, fr, site, bel, v)
        assert len(positions) == 512  # 8 LUTs x 64 bits, all distinct
        assert all(cle.get_lut(dev, fr, site, bel) == v for bel, v in inits.items())


def test_cle_ff_model():
    from dobby.bitstream import cle
    dev = frames.Device("xczu9eg")
    rng = random.Random(9)
    xs = sorted(map(int, dev.db["cle"]["slice_x"]))
    for _ in range(20):
        site = f"SLICE_X{rng.choice(xs)}Y{rng.randrange(420)}"
        fr, vals = {}, {}
        lut_pos = {(a, w, b) for bel in "ABCDEFGH" for a, w, b, _ in cle.lut_bits(dev.db, site, bel)}
        ff_pos = set()
        for l in "ABCDEFGH":
            for s in ("", "2"):
                bel = f"{l}FF{s}"
                vals[bel] = rng.getrandbits(1)
                cle.set_ff_init(dev, fr, site, bel, vals[bel])
                ff_pos.add(cle.ff_bit(dev.db, site, bel)[:3])
        assert len(ff_pos) == 16 and not ff_pos & lut_pos  # 16 distinct bits, none shared with LUT contents
        assert all(cle.get_ff_init(dev, fr, site, b) == v for b, v in vals.items())
