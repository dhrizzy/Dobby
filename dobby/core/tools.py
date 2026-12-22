"""Locate EDA executables (OSS CAD Suite, vendor tools) and build the subprocess environment."""
import glob
import json
import os
import shutil
import subprocess
import sys
from functools import lru_cache
from pathlib import Path

CONFIG = Path(os.environ.get("DOBBY_CONFIG", Path.home() / ".dobby" / "config.json"))

OPEN_TOOLS = ["yosys", "iverilog", "vvp", "verilator_bin", "ghdl", "nextpnr-ice40", "nextpnr-ecp5",
              "nextpnr-nexus", "nextpnr-himbaechel", "nextpnr-xilinx", "icepack", "ecppack", "prjoxide", "gowin_pack",
              "openFPGALoader", "sta", "openroad", "gtkwave"]
VENDOR_TOOLS = {"vivado": "AMD Vivado", "quartus_sh": "Intel Quartus", "radiantc": "Lattice Radiant",
                "gw_sh": "Gowin EDA", "libero": "Microchip Libero"}

_VENDOR_GLOBS = [
    "C:/Xilinx/Vivado/*/bin", "C:/AMD/Vivado/*/bin", "C:/AMDDesignTools/*/Vivado/bin", "C:/Xilinx/*/Vivado/bin",
    "/tools/Xilinx/Vivado/*/bin", "/opt/Xilinx/Vivado/*/bin", "/tools/Xilinx/*/Vivado/bin", "/opt/Xilinx/*/Vivado/bin",
    "C:/intelFPGA*/*/quartus/bin64", "C:/altera*/*/quartus/bin64", "~/intelFPGA*/*/quartus/bin",
    "/opt/intelFPGA*/*/quartus/bin", "~/altera*/*/quartus/bin",
    "C:/lscc/radiant/*/bin/nt64", "/usr/local/lscc/radiant/*/bin/lin64", "~/lscc/radiant/*/bin/lin64",
    "C:/Gowin/*/IDE/bin", "~/Gowin/*/IDE/bin", "/opt/gowin/IDE/bin",
    "C:/Microchip/Libero_SoC_*/Designer/bin", "/usr/local/microchip/Libero_SoC_*/Libero/bin",
]


def load_config():
    try:
        return json.loads(CONFIG.read_text())
    except (OSError, ValueError):
        return {}


def save_config(cfg):
    CONFIG.parent.mkdir(parents=True, exist_ok=True)
    CONFIG.write_text(json.dumps(cfg, indent=2))
    search_dirs.cache_clear()


def _suite_dirs(root):
    """bin + lib of an OSS CAD Suite install (Windows needs lib on PATH for DLLs)."""
    return [d for d in (root / "bin", root / "lib") if d.is_dir()]


@lru_cache(maxsize=1)
def search_dirs():
    dirs = []
    extra = load_config().get("tool_dirs", []) + os.environ.get("DOBBY_TOOLS", "").split(os.pathsep)
    for d in filter(None, extra):
        p = Path(d).expanduser()
        dirs += _suite_dirs(p) if (p / "bin").is_dir() else [p]
    # oss-cad-suite unpacked next to the app, in ~/.dobby, or in common install places
    here = Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve()
    for base in [*here.parents[:4], Path.home() / ".dobby", Path.home(), Path("/opt"), Path("C:/")]:
        for name in ("oss-cad-suite", "tools/oss-cad-suite"):
            dirs += _suite_dirs(base / name)
    globs = list(_VENDOR_GLOBS)
    if os.name == "nt":  # optional vendor tools are often on a data drive, e.g. D:/Vivado/2026.1/Vivado/bin
        drives = [f"{c}:" for c in "CDEFGHIJ" if os.path.exists(f"{c}:/")]
        globs += [f"{d}/{g}" for d in drives for g in ("Vivado/*/Vivado/bin", "Xilinx/Vivado/*/bin",
                                                       "Xilinx/*/Vivado/bin", "AMDDesignTools/*/Vivado/bin")]
    for g in globs:
        dirs += [Path(p) for p in sorted(glob.glob(os.path.expanduser(g)), reverse=True)]  # newest version first
    seen, out = set(), []
    for d in dirs:
        if d.is_dir() and str(d) not in seen:
            seen.add(str(d))
            out.append(str(d))
    return tuple(out)


def env():
    e = dict(os.environ)
    e["PATH"] = os.pathsep.join([*search_dirs(), e.get("PATH", "")])
    return e


def find(name):
    return shutil.which(name, path=env()["PATH"])


@lru_cache(maxsize=None)
def cocotb_python():
    """A Python that can import cocotb's runner, or None. OSS CAD Suite's own Python comes first:
    its cocotb is built against the same libraries as its simulators."""
    cands = []
    y = find("yosys")
    if y:
        root = Path(y).resolve().parent.parent
        cands += [root / "py3bin" / "python3", root / "lib" / "python3.exe"]
    if not getattr(sys, "frozen", False):
        cands.append(Path(sys.executable))
    cands += [Path(p) for p in (find("python3"), find("python")) if p]
    for py in cands:
        if py.is_file():
            try:
                r = subprocess.run([str(py), "-c", "import cocotb_tools.runner"], capture_output=True, timeout=60,
                                   env=env(), creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            except (OSError, subprocess.TimeoutExpired):
                continue
            if r.returncode == 0:
                return str(py)
    return None


XC7_DATA = "https://github.com/dhrizzy/Dobby/releases/download/xc7-data-1/"
XC7_FILES = {  # name: sha256
    "chipdb-xc7a35t.bin.xz": "e9b8fbac639cf9af387000ca036bf6943f0114ba63003cc01600765a421934d8",
    "prjxray-db-artix7.tar.xz": "b406bdfd431f8f3904bb3ef3eee932e0f7ca694d3b204cb3c9962895f0c5e13a",
}


def install_xilinx_data(log=print, dest=Path.home() / ".dobby", base=XC7_DATA):
    """Download the xc7a35t chip database and the Artix-7 Project X-Ray database into ~/.dobby.
    nextpnr-xilinx itself still has to be installed (openXC7)."""
    import hashlib
    import lzma
    import tarfile
    import urllib.request
    dest.mkdir(parents=True, exist_ok=True)
    blobs = {}
    for name, sha in XC7_FILES.items():
        log(f"Downloading {name} …")
        with urllib.request.urlopen(base + name, timeout=60) as r:
            data = r.read()
        if hashlib.sha256(data).hexdigest() != sha:
            raise RuntimeError(f"{name}: checksum mismatch, not installing it")
        blobs[name] = data
    (dest / "chipdb").mkdir(exist_ok=True)
    tmp = dest / "chipdb" / "xc7a35t.bin.partial"
    tmp.write_bytes(lzma.decompress(blobs["chipdb-xc7a35t.bin.xz"]))
    tmp.replace(dest / "chipdb" / "xc7a35t.bin")
    partial = dest / "prjxray-db.partial"
    shutil.rmtree(partial, ignore_errors=True)
    import io
    try:
        with tarfile.open(fileobj=io.BytesIO(blobs["prjxray-db-artix7.tar.xz"]), mode="r:xz") as t:
            if hasattr(tarfile, "data_filter"):
                t.extractall(partial, filter="data")
            else:
                t.extractall(partial)
        shutil.rmtree(dest / "prjxray-db", ignore_errors=True)
        (partial / "prjxray-db").rename(dest / "prjxray-db")
    finally:
        shutil.rmtree(partial, ignore_errors=True)
    log(f"Installed chipdb/xc7a35t.bin and prjxray-db (Artix-7) into {dest}")
    if not find("nextpnr-xilinx"):
        log("nextpnr-xilinx is still needed for place & route: see https://github.com/openXC7 (Linux or WSL)")


def yosys_plugin(name):
    """Path of a Yosys plugin shipped next to the yosys binary (OSS CAD Suite layout), or None."""
    y = find("yosys")
    if not y:
        return None
    p = Path(y).resolve().parent.parent / "share" / "yosys" / "plugins" / f"{name}.so"
    return p if p.is_file() else None


def data_dir(name):
    """Tool data directory (e.g. "prjxray-db", "chipdb"): configured data_dirs, ~/.dobby, the openXC7 layout,
    or next to the nextpnr-xilinx source tree."""
    cands = [Path(d).expanduser() / name for d in load_config().get("data_dirs", [])]
    cands += [Path.home() / ".dobby" / name, Path("/opt/openxc7") / name]
    npx = find("nextpnr-xilinx")
    if npx:
        cands += [p / name for p in Path(npx).resolve().parents[:3]]
    return next((p for p in cands if p.is_dir()), None)


def report():
    """[(tool, path or None)] for the toolchain check dialog / `dobby tools`."""
    return ([(t, find(t)) for t in OPEN_TOOLS] + [(f"{d} (data)", str(data_dir(d) or "") or None)
                                                   for d in ("prjxray-db", "chipdb")]
            + [(f"{t} ({label})", find(t)) for t, label in VENDOR_TOOLS.items()])


SUITE_API = "https://api.github.com/repos/YosysHQ/oss-cad-suite-build/releases/latest"
SUITE_HOME = Path.home() / ".dobby"


def suite_asset_name():
    import platform
    m = platform.machine().lower()
    arch = "arm64" if m in ("arm64", "aarch64") else "x64"
    osname = {"win32": "windows", "darwin": "darwin"}.get(sys.platform, "linux")
    return f"oss-cad-suite-{osname}-{arch}"


def install_oss_cad_suite(log=print, dest=SUITE_HOME):
    """Download + unpack the latest OSS CAD Suite into ~/.dobby/oss-cad-suite (auto-detected afterwards)."""
    import tarfile
    import urllib.request
    req = urllib.request.Request(SUITE_API, headers={"User-Agent": "dobby-eda", "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        rel = json.load(r)
    want = suite_asset_name()
    asset = next((a for a in rel["assets"] if a["name"].startswith(want) and a["name"].endswith(".tgz")), None)
    if not asset:
        raise RuntimeError(f"no OSS CAD Suite build named {want}* in release {rel.get('tag_name')}")
    dest.mkdir(parents=True, exist_ok=True)
    tgz = dest / asset["name"]
    log(f"Downloading {asset['name']} ({asset['size'] // 2**20} MB) …")
    with urllib.request.urlopen(asset["browser_download_url"], timeout=60) as r, open(tgz, "wb") as f:
        done, step = 0, max(1, asset["size"] // 20)
        while chunk := r.read(1 << 20):
            f.write(chunk)
            if (done + len(chunk)) // step != done // step:
                log(f"  {100 * (done + len(chunk)) // asset['size']}%")
            done += len(chunk)
    log("Unpacking …")
    # unpack beside the old copy and swap at the end, so an interrupted install never leaves a half toolchain
    partial = dest / "oss-cad-suite.partial"
    final = dest / "oss-cad-suite"
    shutil.rmtree(partial, ignore_errors=True)
    try:
        with tarfile.open(tgz) as t:
            if hasattr(tarfile, "data_filter"):
                t.extractall(partial, filter="data")  # refuses absolute paths / escapes outside dest
            else:
                t.extractall(partial)
        shutil.rmtree(final, ignore_errors=True)
        (partial / "oss-cad-suite").rename(final)
    finally:
        shutil.rmtree(partial, ignore_errors=True)
        tgz.unlink(missing_ok=True)
    search_dirs.cache_clear()
    log(f"Installed to {dest / 'oss-cad-suite'}  (yosys: {find('yosys')})")
    return dest / "oss-cad-suite"
