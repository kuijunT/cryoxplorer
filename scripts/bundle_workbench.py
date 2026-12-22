"""Bundle offline workbench clients. Supply a prepared build environment or pinned Windows wheels."""

import argparse
import hashlib
import io
import json
import os
import platform
import shutil
import stat
import subprocess
import sys
import sysconfig
import tarfile
import tempfile
import tomllib
from importlib import metadata
from pathlib import Path, PurePosixPath
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
LOCKS = ROOT / "client/locks"
CLIENT_VERSION = tomllib.loads((ROOT / "client/pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
# Official CPython 3.14.11 Windows x86-64 embed archive. See docs/maintenance/workbench.zh-CN.md.
RUNTIME_SHA256 = "52b9775fe08eb7344068fb2ea161482cd78fdccbbe921603271cd60aaaec5964"


def sha256(file: Path) -> str:
    """Return the file digest used by the offline verification instructions."""
    with file.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def _unpack(archive: Path, folder: Path, *, skip_script: str | None = None):
    """Copy only plain files from checksum-pinned wheels and the CPython runtime."""
    with ZipFile(archive) as src:
        for entry in src.infolist():
            name = entry.filename
            path = PurePosixPath(name)
            if (
                not path.parts
                or path.is_absolute()
                or ".." in path.parts
                or "\\" in name
                or ":" in name
                or stat.S_ISLNK(entry.external_attr >> 16)
            ):
                raise ValueError(f"Unsafe package path {name}")
            if skip_script and name == skip_script:
                continue
            if any(part.endswith(".data") for part in path.parts):
                raise ValueError("Only flat site-packages wheels can be embedded")
            if entry.is_dir():
                continue
            target = folder.joinpath(*path.parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            with src.open(entry) as source, target.open("xb") as destination:
                shutil.copyfileobj(source, destination)


def _windows(folder: Path, dist: Path, runtime: Path, wheelhouse: Path, *, desktop=False):
    """Assemble the isolated embedded client without executing Windows code on the build host."""
    if sha256(runtime) != RUNTIME_SHA256:
        raise ValueError("Windows embedded runtime checksum mismatch")
    _unpack(runtime, folder)
    packages = folder / "Lib/site-packages"
    wheels = {sha256(file): file for file in wheelhouse.glob("*.whl")}
    lock = LOCKS / "windows-cp314-amd64.txt"
    for line in lock.read_text(encoding="utf-8").splitlines():
        name, checksum = line.split(" --hash=sha256:")
        if checksum not in wheels:
            raise ValueError(f"Missing or changed locked Windows wheel {name}")
        _unpack(wheels[checksum], packages)
    _unpack(dist / f"matcsg_client-{CLIENT_VERSION}-py3-none-any.whl", packages)
    (folder / "python314._pth").write_bytes(b"python314.zip\r\n.\r\nLib\\site-packages\r\n")
    if not desktop:
        (folder / "MATCSG.cmd").write_bytes(
            b'@echo off\r\n"%~dp0python.exe" -m matcsg_client.launcher %*\r\nif errorlevel 1 pause\r\n'
        )
    if not (packages / "pydantic_core/_pydantic_core.cp314-win_amd64.pyd").is_file():
        raise ValueError("Missing the Windows x64 validation extension")
    for file in ("python.exe", "python314.dll", "_sqlite3.pyd", "sqlite3.dll", "LICENSE.txt"):
        if not (folder / file).is_file():
            raise ValueError(f"Missing runtime component {file}")
    return packages / "matcsg_client/static"


def _gui_launcher(wheel: Path, folder: Path):
    """Build a standard distlib windowed launcher with a relocatable interpreter path."""
    with ZipFile(wheel) as archive:
        binary = archive.read("distlib/w64.exe")
        license_name = next(name for name in archive.namelist() if name.endswith(".dist-info/LICENSE.txt"))
        (folder / "_runtime/distlib-LICENSE.txt").write_bytes(archive.read(license_name))
    shutil.copyfile(ROOT / "desktop/_matcsg_splash.py", folder / "_runtime/_matcsg_splash.py")
    # Both windowed executables resolve pythonw relative to their own directory.
    for filename, name, interpreter in (
        ("MATCSG.exe", "windows_entry.py", "_runtime\\pythonw.exe"),
        ("_runtime/MATCSG-Askpass.exe", "windows_askpass.py", "pythonw.exe"),
    ):
        entry = (ROOT / "desktop" / name).read_bytes()
        compile(entry, "__main__.py", "exec")
        script = io.BytesIO()
        with ZipFile(script, "w") as archive:
            archive.writestr("__main__.py", entry)
        shebang = f"#!<launcher_dir>\\{interpreter} -I -B\r\n".encode("ascii")
        exe = folder / filename
        exe.write_bytes(binary + shebang + script.getvalue())
        with ZipFile(exe) as archive:
            if archive.read("__main__.py") != entry:
                raise ValueError(f"Failed to embed {name}")


def _precompile(runtime: Path):
    """Build relocatable bytecode for the embedded runtime, never for the build host's Python."""
    if sys.platform == "win32":
        compiler = str(runtime / "python.exe")
    else:
        compiler = os.environ.get("MATCSG_PYTHON314") or shutil.which("python3.14")
        if not compiler:
            print("Source-only desktop build. Set MATCSG_PYTHON314 to precompile the Windows package.", file=sys.stderr)
            return

    # ZIP extraction changes source timestamps. The verified, immutable distribution
    # owns both files, so CPython need not open every source again to check its hash.
    subprocess.run(
        [
            compiler,
            "-I",
            "-B",
            "-m",
            "compileall",
            "-q",
            "-f",
            "--invalidation-mode",
            "unchecked-hash",
            "-s",
            str(runtime),
            str(runtime),
        ],
        check=True,
        timeout=180,
    )
    with ZipFile(runtime / "python314.zip") as stdlib:
        magic = stdlib.read("os.pyc")[:4]
    for source in runtime.rglob("*.py"):
        cache = source.parent / "__pycache__" / f"{source.stem}.cpython-314.pyc"
        if not cache.is_file() or cache.read_bytes()[:8] != magic + (1).to_bytes(4, "little"):
            raise ValueError(f"Expected matching CPython 3.14 bytecode for {source.name}")


def _proxy_tools(source: Path, packages: Path):
    """Copy the only module from the pinned source distribution without executing setup.py."""
    name = "proxy_tools-0.1.0"
    with tarfile.open(source, "r:gz") as archive:
        for path, target in (
            ("proxy_tools/__init__.py", "proxy_tools/__init__.py"),
            ("PKG-INFO", f"{name}.dist-info/METADATA"),
        ):
            member = archive.getmember(f"{name}/{path}")
            if not member.isfile():
                raise ValueError(f"Invalid proxy_tools file: {path}")
            stream = archive.extractfile(member)
            if stream is None:
                raise ValueError(f"Unreadable proxy_tools file: {path}")
            destination = packages / target
            destination.parent.mkdir(parents=True, exist_ok=True)
            with stream, destination.open("xb") as handle:
                shutil.copyfileobj(stream, handle)


def _desktop(folder: Path, source: Path):
    """Add the offline Windows GUI dependency closure to the private CPython runtime."""
    packages = folder / "_runtime/Lib/site-packages"
    artifacts = {
        sha256(path): path for path in source.iterdir() if path.is_file() and path.name.endswith((".whl", ".tar.gz"))
    }
    for line in (LOCKS / "windows-desktop-cp314-amd64.txt").read_text(encoding="utf-8").splitlines():
        requirement, checksum = line.split(" --hash=sha256:")
        if checksum not in artifacts:
            raise ValueError(f"Missing or changed desktop dependency: {requirement}")
        path = artifacts[checksum]
        name, version = requirement.split("==")
        if name == "distlib":
            _gui_launcher(path, folder)
        elif name == "proxy_tools":
            _proxy_tools(path, packages)
        else:
            skip = f"bottle-{version}.data/scripts/bottle.py" if name == "bottle" else None
            _unpack(path, packages, skip_script=skip)
    for name in (
        "webview/lib/runtimes/win-x64/native/WebView2Loader.dll",
        "webview/lib/Microsoft.Web.WebView2.Core.dll",
        "webview/lib/Microsoft.Web.WebView2.WinForms.dll",
        "webview/js/api.js",
        "pythonnet/runtime/Python.Runtime.dll",
        "clr_loader/ffi/dlls/amd64/ClrLoader.dll",
        "bottle.py",
        "_cffi_backend.cp314-win_amd64.pyd",
    ):
        if not (packages / name).is_file():
            raise ValueError(f"Missing Windows desktop resource: {name}")
    if not (folder / "_runtime/pythonw.exe").is_file() or not (folder / "MATCSG.exe").is_file():
        raise ValueError("Missing Windows GUI executable")
    for mode, flag in (("Browser", ""), ("SSH", " --desktop")):
        script = (
            f'@echo off\r\n"%~dp0_runtime\\python.exe" -B -m matcsg_client.launcher{flag}\r\nif errorlevel 1 pause\r\n'
        )
        (folder / f"MATCSG-{mode}.cmd").write_bytes(script.encode("ascii"))
    shutil.copyfile(ROOT / "desktop/NOTICE.txt", folder / "_runtime/NOTICE.txt")
    shutil.copyfile(ROOT / "scripts/verify_workbench.py", folder / "_runtime/verify_workbench.py")


def _linux(folder: Path, work: Path):
    """Freeze the installed client, keeping a terminal for the user's own OpenSSH program."""
    import PyInstaller.__main__

    if sys.platform != "linux" or platform.machine() != "x86_64" or sys.version_info[:2] != (3, 12):
        raise RuntimeError("The Linux lock requires CPython 3.12 on Linux x86-64")
    if metadata.version("matcsg-client") != CLIENT_VERSION:
        raise RuntimeError("Install the current client wheel into the isolated build directory")
    licenses = folder / "licenses"
    licenses.mkdir(parents=True)
    shutil.copyfile(Path(sysconfig.get_path("stdlib")) / "LICENSE.txt", licenses / "Python.txt")
    for line in (LOCKS / "linux-cp312-x86_64.txt").read_text(encoding="utf-8").splitlines():
        name, version = line.split(" ", 1)[0].split("==")
        dist = metadata.distribution(name)
        if version != dist.version:
            raise ValueError(f"Unexpected {name} version, expected {version}, found {dist.version}")
        for file in dist.files or ():
            if ".dist-info/" in str(file) and file.name.upper().startswith(("LICENSE", "COPYING", "NOTICE")):
                shutil.copyfile(str(dist.locate_file(file)), licenses / f"{name}-{file.name}")
    gcc = Path("/usr/share/licenses/libgcc")
    if gcc.is_dir():
        shutil.copytree(gcc, licenses / "libgcc")
    PyInstaller.__main__.run(
        [
            "--onedir",
            "--noupx",
            "--name=MATCSG",
            "--collect-data=matcsg_client",
            "--copy-metadata=matcsg-client",
            "--hidden-import=uvicorn.lifespan.on",
            "--hidden-import=uvicorn.protocols.http.h11_impl",
            "--hidden-import=uvicorn.loops.asyncio",
            "--specpath",
            str(work),
            "--workpath",
            str(work / "build"),
            "--distpath",
            str(work / "dist"),
            str(ROOT / "scripts/client_entry.py"),
        ]
    )
    shutil.copytree(work / "dist/MATCSG", folder, dirs_exist_ok=True, symlinks=True)
    return folder / "_internal/matcsg_client/static"


def _check_assets(static):
    entry = static / "index.html"
    if (
        not entry.is_file()
        or not (static / "crystal.svg").is_file()
        or not (static / "crystal.ico").is_file()
        or not (static / "THIRD_PARTY_NOTICES.txt").is_file()
    ):
        raise ValueError("Missing frontend assets. Build the UI and client wheel first.")
    expected = ROOT / "client/src/matcsg_client/static"
    sources = {file.relative_to(expected) for file in expected.rglob("*") if file.is_file()}
    bundled = {file.relative_to(static) for file in static.rglob("*") if file.is_file()}
    if sources != bundled:
        raise ValueError("Unexpected or missing frontend assets. Rebuild the client wheel in a clean directory.")
    for file in sources:
        if sha256(expected / file) != sha256(static / file):
            raise ValueError(f"Stale client wheel for {file.name}")


def _check_client(static: Path) -> None:
    """Require a fresh frontend and SSH probe, even when reusing previously built archives."""
    _check_assets(static)
    if sha256(static.parent / "remote_node.txt") != sha256(ROOT / "src/matcsg/agent/node.py"):
        raise ValueError("Rebuild the client assets and wheel with the current SSH probe")


def _documentation(folder: Path):
    """Place the guides beside the changelog and keep links usable after extraction."""
    changes = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    examples = ROOT / "examples/generators"
    for source in sorted(examples.rglob("*")):
        if source.suffix in {".yaml", ".csv"} and source.is_file() and not source.is_symlink():
            target = folder / "examples/generators" / source.relative_to(examples)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
    guides = ("workbench", "automatic-computing", "generation-controls", "generator-installation")
    for name in (f"{guide}{lang}.md" for guide in guides for lang in ("", ".zh-CN")):
        guide = (ROOT / "docs" / name).read_text(encoding="utf-8")
        guide = guide.replace("](../examples/generators/", "](examples/generators/")
        (folder / name).write_text(guide.replace("](../CHANGELOG.md", "](CHANGELOG.md"), encoding="utf-8")
        changes = changes.replace(f"](docs/{name}", f"]({name}")
    (folder / "CHANGELOG.md").write_text(changes, encoding="utf-8")
    shutil.copyfile(ROOT / "docs/agent.example.json", folder / "agent.example.json")
    (folder / "images").mkdir()
    for image in (
        "workbench-zh.png",
        "workbench-dark-zh.png",
        "workbench-en.png",
        "workbench-resources-zh.png",
        "workbench-resources-en.png",
        "workbench-slurm-check-zh.png",
        "workbench-slurm-defaults-zh.png",
        "workbench-slurm-experiment-zh.png",
        "workbench-slurm-mobile-en.png",
        "workbench-parameters-zh.png",
        "workbench-parameters-en.png",
        "workbench-generation-zh.png",
        "workbench-symmetry-en.png",
        "workbench-band-gaps-zh.png",
        "workbench-band-gaps-en.png",
        "workbench-pressure-zh.png",
        "workbench-pressure-en.png",
        "workbench-rocksalt-zh.png",
        "workbench-rocksalt-en.png",
        "workbench-templates-zh.png",
        "workbench-narrow-dark.png",
        "workbench-detail-zh.png",
        "workbench-compositions-zh.png",
        "workbench-compositions-en.png",
        "workbench-tcsp-files-zh.png",
        "workbench-tcsp-overrides-zh.png",
        "workbench-project-partial-zh.png",
        "workbench-project-install-zh.png",
        "workbench-project-advanced-zh.png",
        "workbench-project-repairs-zh.png",
        "workbench-project-inventory-zh.png",
        "workbench-project-crystalflow-en.png",
        "workbench-project-supplement-en.png",
        "workbench-shared-profiles-zh.png",
        "workbench-shared-profiles-en.png",
        "workbench-shared-pressure-zh.png",
    ):
        shutil.copyfile(ROOT / "docs/images" / image, folder / "images" / image)
    (folder / "README.txt").write_text(
        f"MATCSG {CLIENT_VERSION}  |  API v1\n\n"
        "Windows: MATCSG.cmd\nLinux: ./MATCSG\n\n"
        "Keep this terminal open. Do not share the private launch URL.\n"
        "First steps and offline upgrades: workbench.md\n"
        "首次使用和离线升级请阅读 workbench.zh-CN.md。请保留启动终端，不要分享私密启动链接。\n",
        encoding="utf-8-sig",
    )


def _portable_member(member: tarfile.TarInfo) -> tarfile.TarInfo:
    """Keep the local build account out of distributed Linux archive metadata."""
    member.uid = member.gid = 0
    member.uname = member.gname = ""
    return member


def _checksums(dist: Path, *, release: bool = False) -> None:
    """Limit the top-level manifest to this release, even in a manually supplied output directory."""
    if release:
        files = [_wheel(dist, project) for project in (ROOT, ROOT / "client", ROOT / "external/generators")]
        for target in ("linux", "windows", "windows-desktop", "complete"):
            suffix = "tar.gz" if target == "linux" else "zip"
            files.append(dist / f"MATCSG-{CLIENT_VERSION}-{target}-x86_64.{suffix}")
    else:
        files = [p for p in dist.iterdir() if p.name.endswith((".whl", ".zip", ".tar.gz"))]
    files = sorted(p for p in files if p.is_file() and not p.is_symlink())
    (dist / "SHA256SUMS").write_text("".join(f"{sha256(file)}  {file.name}\n" for file in files), encoding="utf-8")


def _wheel(dist: Path, project: Path) -> Path:
    """Select the declared release, even when earlier builds share the output directory."""
    info = tomllib.loads((project / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    name = info["name"].replace("-", "_")
    return dist / f"{name}-{info['version']}-py3-none-any.whl"


def _companion_wheels(folder: Path, dist: Path) -> None:
    """Include the matching Linux files when building a full desktop release."""
    files = [_wheel(dist, project) for project in (ROOT, ROOT / "external/generators")]
    if all(file.is_file() for file in files):
        target = folder / "Linux-Core"
        target.mkdir()
        for file in files:
            shutil.copyfile(file, target / file.name)
        _checksums(target)


def _verify_connectors(core: Path, connectors: Path) -> None:
    """Enforce the same byte-for-byte agreement as the compute agent before packaging."""
    prefix = core.name.removesuffix("-py3-none-any.whl") + ".data/data/share/matcsg/generators/"
    with ZipFile(core) as agent, ZipFile(connectors) as adapters:
        for name in ("matcsg_cells.py", "matcsg_mattergen.py", "matcsg_crystalflow.py"):
            expected = (ROOT / "external/generators" / name).read_bytes()
            if agent.read(prefix + name) != expected or adapters.read(name) != expected:
                raise ValueError(f"Rebuild the Core and generator wheels together. Different file: {name}")


def _check_linux_client(archive: Path, packages: Path) -> None:
    """Check that the Linux client carries the same UI, probe and version as the desktop."""
    root = archive.name.removesuffix(".tar.gz") + "/"
    internal = root + "_internal/"
    metadata_dir = f"matcsg_client-{CLIENT_VERSION}.dist-info/"
    static = "matcsg_client/static/"
    expected = {p.relative_to(packages).as_posix() for p in (packages / static).rglob("*") if p.is_file()}
    expected.update({metadata_dir + "METADATA", "matcsg_client/remote_node.txt"})
    executable = False
    with tarfile.open(archive, "r:gz") as tar:
        for member in tar:
            if member.name == root + "MATCSG":
                executable = member.isfile() and bool(member.mode & 0o100)
            if not member.isfile() or not member.name.startswith(internal):
                continue
            name = member.name.removeprefix(internal)
            if name == metadata_dir + "direct_url.json":
                raise ValueError("Rebuild the Linux client without a local installation path")
            if name.startswith(static) and name not in expected:
                raise ValueError(f"Unexpected Linux client asset: {name}")
            if name not in expected:
                continue
            expected.remove(name)
            handle = tar.extractfile(member)
            if handle is None or handle.read() != (packages / name).read_bytes():
                raise ValueError(f"Linux and Windows client files differ: {name}")
    if not executable:
        raise ValueError("Missing executable Linux client")
    if expected:
        raise ValueError(f"Missing Linux client files: {sorted(expected)}")


def _samples(folder: Path, samples: Path) -> None:
    """Include only archived structures and trajectories recorded in the validated sample list."""
    evidence = ROOT / "docs/validation/samples"
    records = (evidence / "samples.json").read_bytes()
    expected = {"samples.json": hashlib.sha256(records).hexdigest()}
    for run in json.loads(records)["runs"]:
        prefix = "/".join((run["suite"], run["case"], run["task_id"]))
        for cell in run["cells"]:
            expected[f"{prefix}/{cell['sample']:03d}.cell"] = cell["cell_sha256"]
        for item in run.get("trajectories", []):
            expected[f"{prefix}/{item['file']}"] = item["sha256"]
    with ZipFile(samples) as archive:
        if sorted(archive.namelist()) != sorted(expected):
            raise ValueError("Unexpected or incomplete structure samples")
        for name, checksum in expected.items():
            if hashlib.sha256(archive.read(name)).hexdigest() != checksum:
                raise ValueError(f"Changed structure sample: {name}")
    shutil.copyfile(samples, folder / "structure-samples.zip")
    # Keep the offline layout used by START-HERE.html and existing release links.
    guide = (evidence.parent / "generator.zh-CN.md").read_text(encoding="utf-8")
    guide = guide.replace("](../", "](").replace("](samples/", "](generator-validation/")
    (folder / "generator-validation.zh-CN.md").write_text(guide, encoding="utf-8")
    destination = folder / "generator-validation"
    destination.mkdir()
    for file in (evidence / "samples.json", *evidence.glob("*.cell")):
        shutil.copyfile(file, destination / file.name)


def _check_desktop_client(folder: Path, client: Path) -> Path:
    """Validate the extracted desktop and return its packages for the Linux comparison."""
    for name in (
        "MATCSG.exe",
        "MATCSG-Browser.cmd",
        "MATCSG-SSH.cmd",
        "_runtime/MATCSG-Askpass.exe",
    ):
        if not (folder / name).is_file():
            raise ValueError(f"Missing Windows entry point: {name}")
    packages = folder / "_runtime/Lib/site-packages"
    _check_client(packages / "matcsg_client/static")
    with ZipFile(client) as wheel:
        installed = {
            p.relative_to(packages).as_posix()
            for p in (packages / "matcsg_client").rglob("*")
            if p.is_file() and p.suffix != ".pyc"
        }
        if installed != {name for name in wheel.namelist() if name.startswith("matcsg_client/")}:
            raise ValueError("Desktop client and wheel have different file lists")
        for name in installed:
            if (packages / name).read_bytes() != wheel.read(name):
                raise ValueError(f"Desktop client differs from its wheel: {name}")
    return packages


def _complete(folder: Path, dist: Path, samples: Path | None) -> None:
    """Assemble a single portable release, preserving Linux permissions inside its tarball."""
    desktop = f"MATCSG-{CLIENT_VERSION}-windows-desktop-x86_64"
    linux = dist / f"MATCSG-{CLIENT_VERSION}-linux-x86_64.tar.gz"
    core = _wheel(dist, ROOT)
    connectors = _wheel(dist, ROOT / "external/generators")
    client = _wheel(dist, ROOT / "client")
    _verify_connectors(core, connectors)
    _unpack(dist / f"{desktop}.zip", folder.parent)
    (folder.parent / desktop).rename(folder)
    packages = _check_desktop_client(folder, client)
    _check_linux_client(linux, packages)
    for wheel_path in (core, connectors):
        if sha256(folder / "Linux-Core" / wheel_path.name) != sha256(wheel_path):
            raise ValueError(f"Stale desktop companion wheel: {wheel_path.name}")
    _checksums(folder / "Linux-Core")
    linux_dir = folder / "Linux-Client"
    linux_dir.mkdir()
    for file in (linux, client):
        shutil.copyfile(file, linux_dir / file.name)
    _checksums(linux_dir)
    if samples:
        _samples(folder, samples)
    guide = (ROOT / "desktop/START-HERE.html").read_text(encoding="utf-8")
    if not samples:
        guide = "\n".join(line for line in guide.splitlines() if "data-samples" not in line)
    for key, value in (
        ("client", CLIENT_VERSION),
        ("linux", linux.name),
        ("core", core.name),
        ("connector", connectors.name),
    ):
        guide = guide.replace("{{" + key + "}}", value)
    (folder / "START-HERE.html").write_text(guide, encoding="utf-8")
    files = sorted(p for p in folder.rglob("*") if p.is_file())
    for file in files:
        if file.suffix in {".md", ".txt", ".html", ".yaml", ".json", ".csv"} and not file.is_relative_to(
            folder / "_runtime"
        ):
            if b"/home/" in file.read_bytes():
                raise ValueError(f"Use ~/ for home directory examples in {file.relative_to(folder)}")
    (folder / "SHA256SUMS").write_text(
        "".join(f"{sha256(p)}  {p.relative_to(folder).as_posix()}\n" for p in files), encoding="utf-8"
    )


def main():
    """Build into a temporary directory, then publish a complete archive and checksum list."""
    subprocess.run([sys.executable, str(Path(__file__).with_name("sync_version.py")), "--check"], check=True)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target", choices=["linux", "windows", "windows-desktop", "complete"])
    parser.add_argument(
        "--samples", type=Path, help="Optional validated structure-samples.zip for the complete release"
    )
    parser.add_argument("--dist", type=Path, default=ROOT / "dist")
    parser.add_argument("--runtime", type=Path)
    parser.add_argument("--wheelhouse", type=Path)
    parser.add_argument("--desktop-packages", type=Path)
    args = parser.parse_args()
    dist = args.dist.resolve()
    dist.mkdir(parents=True, exist_ok=True)
    windows = args.target.startswith("windows")
    desktop = args.target == "windows-desktop"
    complete = args.target == "complete"
    if args.samples and not complete:
        parser.error("--samples requires the complete target")
    if windows and not (args.runtime and args.wheelhouse):
        parser.error("The Windows build needs --runtime and --wheelhouse")
    if desktop and not args.desktop_packages:
        parser.error("The desktop build needs --desktop-packages")
    with tempfile.TemporaryDirectory(prefix="bundle-", dir=dist) as temp:
        work = Path(temp)
        folder = work / f"MATCSG-{CLIENT_VERSION}-{args.target}-x86_64"
        if complete:
            _complete(folder, dist, args.samples)
        else:
            if windows:
                runtime = folder / "_runtime" if desktop else folder
                static = _windows(runtime, dist, args.runtime, args.wheelhouse, desktop=desktop)
                if desktop:
                    _desktop(folder, args.desktop_packages)
                    _precompile(runtime)
            else:
                static = _linux(folder, work)
            _check_client(static)
            _documentation(folder)
        if desktop:
            _companion_wheels(folder, dist)
            shutil.copyfile(ROOT / "desktop/README-Windows.txt", folder / "README.txt")
        if windows or complete:
            output = work / f"{folder.name}.zip"
            with ZipFile(output, "w", ZIP_DEFLATED) as archive:
                for file in sorted(folder.rglob("*")):
                    if file.is_file():
                        archive.write(file, file.relative_to(work))
            with ZipFile(output) as archive:
                if bad := archive.testzip():
                    raise ValueError(f"Failed archive CRC for {bad}")
        else:
            output = work / f"{folder.name}.tar.gz"
            with tarfile.open(output, "w:gz") as tar:
                tar.add(folder, arcname=folder.name, filter=_portable_member)
        final = output.replace(dist / output.name)
    _checksums(dist, release=True)
    print(json.dumps({"file": str(final), "size": final.stat().st_size, "sha256": sha256(final)}))


if __name__ == "__main__":
    main()
