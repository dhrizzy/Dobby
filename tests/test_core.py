import json

import pytest

from dobby.core import devices, flow, power, project, reports, vendor


def test_project_roundtrip(tmp_path):
    p = project.create(tmp_path / "blink", "blink", "ECP5")
    q = project.Project.load(p.path)
    assert q.family == "ECP5" and q.part == "25k" and q.package == "CABGA381"
    assert q.sources == ["rtl/top.v"] and q.testbenches == ["sim/tb.v"]
    assert q.constraints == ["constraints/pins.lpf"]
    assert (tmp_path / "blink" / "constraints" / "pins.lpf").exists()
    (tmp_path / "blink" / "rtl" / "tb_extra.v").write_text("")
    assert q.add_file(tmp_path / "blink" / "rtl" / "tb_extra.v") is q.testbenches
    assert q.add_file(tmp_path / "blink" / "rtl" / "top.v") is None


@pytest.mark.parametrize("fam", list(devices.FAMILIES))
def test_every_family_plans_synthesis(tmp_path, fam):
    p = project.create(tmp_path / "p", "p", fam)
    (cmd,) = flow.plan(p, "synth")
    assert cmd[0] == "yosys"
    script = (p.build / "synth.ys").read_text()
    assert "stat -json" in script and "write_json" in script
    kind = devices.flow_kind(fam)
    if kind == "open" and devices.family(fam)["pnr"] == "xilinx" and not flow.tools.data_dir("prjxray-db"):
        with pytest.raises(flow.FlowError, match="X-Ray"):  # 7-series needs the X-Ray database installed
            flow.plan(p, "pnr")
    elif kind == "open":
        assert flow.plan(p, "pnr")[0][0].startswith("nextpnr")
        assert flow.plan(p, "bitstream")
    else:
        with pytest.raises(flow.FlowError):
            flow.plan(p, "pnr")


def test_vendor_scripts(tmp_path):
    for fam, needle in [("Artix-7", "synth_design -top top -part xc7a35ticsg324-1L"),
                        ("Cyclone V", "execute_flow -compile"), ("Certus/CertusPro-NX", "prj_run PAR"),
                        ("PolarFire", "-die MPF300T -package FCG1152"), ("Gowin", "set_device -name GW1N-9C")]:
        p = project.create(tmp_path / fam.replace("/", "_"), "t", fam)
        argv = vendor.command(p)
        tool = devices.family(fam)["vendor_tool"]
        assert needle in (p.build / tool / "run.tcl").read_text(), fam
        assert argv[0] in ("vivado", "quartus_sh", "radiantc", "gw_sh", "libero")


def test_reports_and_power(tmp_path):
    p = project.create(tmp_path / "p", "p", "iCE40")
    p.build.mkdir()
    stat = {"design": {"num_cells": 30, "num_cells_by_type": {"SB_LUT4": 20, "SB_DFF": 8, "SB_CARRY": 1, "SB_IO": 2,
                                                              "SB_RAM40_4K": 1, "SB_GB": 1}}}
    (p.build / "stat.json").write_text(json.dumps(stat))
    s = reports.summarize(reports.load_stat(p.build))
    assert s == {"lut": 20, "ff": 8, "carry": 1, "io": 2, "ram": 1, "gate": 1}
    est = power.estimate(p)
    assert est["alpha"] == power.DEFAULT_ALPHA and est["total_mw"] > est["static_mw"] > 0
    assert "TOTAL" in power.write_report(p, est)
    (p.build / "report.json").write_text(json.dumps({
        "utilization": {"ICESTORM_LC": {"used": 21, "available": 5280}},
        "fmax": {"clk": {"achieved": 80.5, "constraint": 12.0}},
        "critical_paths": [{"from": "a", "to": "b", "path": [{"delay": 1.5}, {"delay": 2.0}]}]}))
    r = reports.load_pnr(p.build)
    assert r["utilization"]["ICESTORM_LC"] == (21, 5280)
    assert r["paths"][0]["delay_ns"] == 3.5 and reports.worst_slack_ok(r) is True


def test_classify_asic_cells():
    assert reports.classify("sky130_fd_sc_hd__dfxtp_1") == "ff"
    assert reports.classify("sky130_fd_sc_hd__nand2_1") == "gate"
    assert reports.classify("FDRE") == "ff" and reports.classify("CARRY4") == "carry"
    assert reports.classify("RAMB36E1") == "ram" and reports.classify("DSP48E1") == "dsp"


def test_board_presets(tmp_path):
    for name, b in project.BOARDS.items():
        p = project.create(tmp_path / name, name, board=name)
        assert (p.family, p.part) == (b["family"], b["part"])
        assert p.constraints and p.abs(p.constraints[0]).read_text() == b["cons"][1]
    z = project.Project.load(tmp_path / "zcu102" / "zcu102.dobby")
    assert "IBUFDS" in z.abs("rtl/top.v").read_text() and z.freq_mhz == 125.0


def test_xray_part_lookup(tmp_path):
    from dobby.bitstream import xc7
    fam = tmp_path / "artix7"
    (fam / "mapping").mkdir(parents=True)
    (fam / "mapping" / "parts.yaml").write_text("xc7a35tcsg324-1:\n  device: xc7a35t\n  package: csg324\n"
                                                "  speedgrade: '1'\n")
    (fam / "mapping" / "devices.yaml").write_text('# device to fabric\n"xc7a35t":\n  fabric: "xc7a50t"\n')
    (fam / "xc7a35tcsg324-1").mkdir()
    (fam / "xc7a35tcsg324-1" / "part.json").write_text("{}")
    hit = xc7.find_part(tmp_path, "xc7a35ticsg324-1L")  # industrial grade + low-power speed name
    assert (hit["device"], hit["fabric"]) == ("xc7a35t", "xc7a50t")
    with pytest.raises(KeyError):
        xc7.find_part(tmp_path, "xc7k325tffg900-2")


def test_examples_install_and_load(tmp_path):
    for key in project.EXAMPLES:
        first = project.install_example(key, tmp_path)
        again = project.install_example(key, tmp_path)   # never overwrites an existing copy
        assert first.parent != again.parent and again.parent.name.endswith("-2")
        p = project.Project.load(first)
        assert p.sources and all(p.abs(s).exists() for s in p.sources + p.testbenches + p.constraints)


@pytest.mark.parametrize("key", ["bzbz", "hedwig", "clanker"])
def test_examples_simulate(tmp_path, key):
    if not flow.tools.find("iverilog"):
        pytest.skip("iverilog missing")
    p = project.Project.load(project.install_example(key, tmp_path))
    log = []
    assert flow.Runner(p, log.append).run(["sim"]), "\n".join(log[-20:])
    assert flow.vcd_path(p).exists()
    text = "\n".join(log)
    assert {"bzbz": "Hello from BZBZ", "hedwig": "all 64 results match", "clanker": "PASS"}[key] in text


def test_toolchain_install_swaps_in_atomically(tmp_path, monkeypatch):
    import io
    import json as _json
    import tarfile
    import urllib.request
    from dobby.core import tools
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as t:
        data = b"#!/bin/sh\n"
        info = tarfile.TarInfo("oss-cad-suite/bin/yosys")
        info.size = len(data)
        t.addfile(info, io.BytesIO(data))
    tgz = buf.getvalue()
    name = tools.suite_asset_name() + "-test.tgz"
    rel = {"tag_name": "t", "assets": [{"name": name, "size": len(tgz), "browser_download_url": "x"}]}

    class Resp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            self.close()

    monkeypatch.setattr(urllib.request, "urlopen",
                        lambda req, timeout=0: Resp(tgz if req == "x" else _json.dumps(rel).encode()))
    old = tmp_path / "oss-cad-suite"
    (old / "stale").mkdir(parents=True)
    out = tools.install_oss_cad_suite(log=lambda m: None, dest=tmp_path)
    assert (out / "bin" / "yosys").exists() and not (out / "stale").exists()
    assert sorted(p.name for p in tmp_path.iterdir()) == ["oss-cad-suite"]  # no .partial, no .tgz left behind


def test_xilinx_data_install_checks_and_unpacks(tmp_path, monkeypatch):
    import hashlib
    import io
    import lzma
    import tarfile
    import urllib.request
    from dobby.core import tools
    chip = lzma.compress(b"CHIPDB")
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:xz") as t:
        info = tarfile.TarInfo("prjxray-db/artix7/tilegrid.json")
        info.size = 2
        t.addfile(info, io.BytesIO(b"{}"))
    files = {"chipdb-xc7a35t.bin.xz": chip, "prjxray-db-artix7.tar.xz": buf.getvalue()}
    monkeypatch.setattr(tools, "XC7_FILES", {k: hashlib.sha256(v).hexdigest() for k, v in files.items()})

    class Resp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            self.close()

    monkeypatch.setattr(urllib.request, "urlopen", lambda url, timeout=0: Resp(files[url.rsplit("/", 1)[1]]))
    tools.install_xilinx_data(log=lambda m: None, dest=tmp_path)
    assert (tmp_path / "chipdb" / "xc7a35t.bin").read_bytes() == b"CHIPDB"
    assert (tmp_path / "prjxray-db" / "artix7" / "tilegrid.json").exists()
    assert sorted(p.name for p in tmp_path.iterdir()) == ["chipdb", "prjxray-db"]
    monkeypatch.setattr(tools, "XC7_FILES", {k: "0" * 64 for k in files})
    import pytest
    with pytest.raises(RuntimeError, match="checksum"):
        tools.install_xilinx_data(log=lambda m: None, dest=tmp_path / "x")


def test_asic_pnr_plan_uses_librelane(tmp_path, monkeypatch):
    from dobby.core import flow, tools
    p = project.create(tmp_path / "a", "a", "ASIC", "sky130_fd_sc_hd")
    monkeypatch.setattr(tools, "find", lambda n: f"/usr/bin/{n}" if n == "docker" else None)
    argv, report = flow.plan(p, "pnr")
    assert argv[:3] == ["/usr/bin/docker", "run", "--rm"] and flow.LIBRELANE_IMAGE in argv
    assert argv[argv.index("--pdk") + 1] == "sky130A" and "--scl" in argv
    monkeypatch.setattr(tools, "find", lambda n: f"/usr/bin/{n}" if n in ("librelane", "openroad") else None)
    argv, _ = flow.plan(p, "pnr")
    assert argv[:3] == ["/usr/bin/librelane", "--pdk", "sky130A"]
    cfg = (p.build / "asic" / "config.json").read_text()
    assert '"DESIGN_NAME": "top"' in cfg and '"CLOCK_PORT": "clk"' in cfg
    p.part = "generic-cmos"
    import pytest
    with pytest.raises(flow.FlowError):
        flow.plan(p, "pnr")
