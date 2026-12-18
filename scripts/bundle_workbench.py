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
# Official CPython 3.14.11 Windows x86-64 embed archive. See docs/workbench-maintenance.zh-CN.md.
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
    _unpack(dist / f"cryox_client-{CLIENT_VERSION}-py3-none-any.whl", packages)
    (folder / "python314._pth").write_bytes(b"python314.zip\r\n.\r\nLib\\site-packages\r\n")
    if not desktop:
        (folder / "CryoXplorer.cmd").write_bytes(
            b'@echo off\r\n"%~dp0python.exe" -m cryox_client.launcher %*\r\nif errorlevel 1 pause\r\n'
        )
    if not (packages / "pydantic_core/_pydantic_core.cp314-win_amd64.pyd").is_file():
        raise ValueError("Missing the Windows x64 validation extension")
    for file in ("python.exe", "python314.dll", "_sqlite3.pyd", "sqlite3.dll", "LICENSE.txt"):
        if not (folder / file).is_file():
            raise ValueError(f"Missing runtime component {file}")
    return packages / "cryox_client/static"


def _gui_launcher(wheel: Path, folder: Path):
    """Build a standard distlib windowed launcher with a relocatable interpreter path."""
    with ZipFile(wheel) as archive:
        binary = archive.read("distlib/w64.exe")
        license_name = next(name for name in archive.namelist() if name.endswith(".dist-info/LICENSE.txt"))
        (folder / "_runtime/distlib-LICENSE.txt").write_bytes(archive.read(license_name))
    entry = (ROOT / "desktop/windows_entry.py").read_bytes()
    compile(entry, "__main__.py", "exec")
    shutil.copyfile(ROOT / "desktop/_cryox_splash.py", folder / "_runtime/_cryox_splash.py")
    script = io.BytesIO()
    with ZipFile(script, "w") as archive:
        archive.writestr("__main__.py", entry)
    # The launcher finds its interpreter relative to the EXE even in paths with spaces.
    shebang = b"#!<launcher_dir>\\_runtime\\pythonw.exe -I -B\r\n"
    exe = folder / "CryoXplorer.exe"
    exe.write_bytes(binary + shebang + script.getvalue())
    with ZipFile(exe) as archive:
        if archive.read("__main__.py") != entry:
            raise ValueError("Desktop entry point was not embedded correctly")


def _precompile(runtime: Path):
    """Build relocatable bytecode for the embedded runtime, never for the build host's Python."""
    if sys.platform == "win32":
        compiler = str(runtime / "python.exe")
    else:
        compiler = os.environ.get("CRYOX_PYTHON314") or shutil.which("python3.14")
        if not compiler:
            print("Source-only desktop build. Set CRYOX_PYTHON314 to precompile the Windows package.", file=sys.stderr)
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
    if not (folder / "_runtime/pythonw.exe").is_file() or not (folder / "CryoXplorer.exe").is_file():
        raise ValueError("Missing Windows GUI executable")
    for mode, flag in (("Browser", ""), ("SSH", " --desktop")):
        script = (
            f'@echo off\r\n"%~dp0_runtime\\python.exe" -B -m cryox_client.launcher{flag}\r\nif errorlevel 1 pause\r\n'
        )
        (folder / f"CryoXplorer-{mode}.cmd").write_bytes(script.encode("ascii"))
    shutil.copyfile(ROOT / "desktop/NOTICE.txt", folder / "_runtime/NOTICE.txt")
    shutil.copyfile(ROOT / "scripts/verify_workbench.py", folder / "_runtime/verify_workbench.py")


def _linux(folder: Path, work: Path):
    """Freeze the installed client, keeping a terminal for the user's own OpenSSH program."""
    import PyInstaller.__main__

    if sys.platform != "linux" or platform.machine() != "x86_64" or sys.version_info[:2] != (3, 12):
        raise RuntimeError("The Linux lock requires CPython 3.12 on Linux x86-64")
    if metadata.version("cryox-client") != CLIENT_VERSION:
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
            "--name=CryoXplorer",
            "--collect-data=cryox_client",
            "--copy-metadata=cryox-client",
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
    shutil.copytree(work / "dist/CryoXplorer", folder, dirs_exist_ok=True, symlinks=True)
    return folder / "_internal/cryox_client/static"


def _check_assets(static):
    entry = static / "index.html"
    if (
        not entry.is_file()
        or not (static / "crystal.svg").is_file()
        or not (static / "crystal.ico").is_file()
        or not (static / "THIRD_PARTY_NOTICES.txt").is_file()
    ):
        raise ValueError("Missing frontend assets. Build the UI and client wheel first.")
    expected = ROOT / "client/src/cryox_client/static"
    sources = {file.relative_to(expected) for file in expected.rglob("*") if file.is_file()}
    bundled = {file.relative_to(static) for file in static.rglob("*") if file.is_file()}
    if sources != bundled:
        raise ValueError("Unexpected or missing frontend assets. Rebuild the client wheel in a clean directory.")
    for file in sources:
        if sha256(expected / file) != sha256(static / file):
            raise ValueError(f"Stale client wheel for {file.name}")


def _documentation(folder: Path):
    for name in ("workbench.md", "automatic-computing.md", "automatic-computing.zh-CN.md", "agent.example.json"):
        shutil.copyfile(ROOT / "docs" / name, folder / name)
    zh = (ROOT / "docs/workbench.zh-CN.md").read_text(encoding="utf-8")
    (folder / "workbench.zh-CN.md").write_text(zh.replace("../CHANGELOG.md", "CHANGELOG.md"), encoding="utf-8")
    (folder / "images").mkdir()
    for image in (
        "workbench-zh.png",
        "workbench-dark-zh.png",
        "workbench-en.png",
        "workbench-resources-zh.png",
        "workbench-resources-en.png",
        "workbench-generation-zh.png",
        "workbench-symmetry-en.png",
        "workbench-templates-zh.png",
        "workbench-narrow-dark.png",
    ):
        shutil.copyfile(ROOT / "docs/images" / image, folder / "images" / image)
    shutil.copyfile(ROOT / "CHANGELOG.md", folder / "CHANGELOG.md")
    (folder / "README.txt").write_text(
        f"CryoXplorer {CLIENT_VERSION}  |  API v1\n\n"
        "Windows: CryoXplorer.cmd\nLinux: ./CryoXplorer\n\n"
        "Keep this terminal open. Do not share the private launch URL.\n"
        "First steps and offline upgrades: workbench.md\n"
        "首次使用和离线升级请阅读 workbench.zh-CN.md。请保留启动终端，不要分享私密启动链接。\n",
        encoding="utf-8-sig",
    )


def _checksums(dist: Path):
    files = sorted(p for p in dist.iterdir() if p.is_file() and p.name.endswith((".whl", ".zip", ".tar.gz")))
    (dist / "SHA256SUMS").write_text("".join(f"{sha256(file)}  {file.name}\n" for file in files), encoding="utf-8")


def main():
    """Build into a temporary directory, then publish a complete archive and checksum list."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target", choices=["linux", "windows", "windows-desktop"])
    parser.add_argument("--dist", type=Path, default=ROOT / "dist")
    parser.add_argument("--runtime", type=Path)
    parser.add_argument("--wheelhouse", type=Path)
    parser.add_argument("--desktop-packages", type=Path)
    args = parser.parse_args()
    dist = args.dist.resolve()
    dist.mkdir(parents=True, exist_ok=True)
    windows = args.target.startswith("windows")
    desktop = args.target == "windows-desktop"
    if windows and not (args.runtime and args.wheelhouse):
        parser.error("The Windows build needs --runtime and --wheelhouse")
    if desktop and not args.desktop_packages:
        parser.error("The desktop build needs --desktop-packages")
    with tempfile.TemporaryDirectory(prefix="bundle-", dir=dist) as temp:
        work = Path(temp)
        folder = work / f"CryoXplorer-{CLIENT_VERSION}-{args.target}-x86_64"
        if windows:
            runtime = folder / "_runtime" if desktop else folder
            static = _windows(runtime, dist, args.runtime, args.wheelhouse, desktop=desktop)
            if desktop:
                _desktop(folder, args.desktop_packages)
                _precompile(runtime)
        else:
            static = _linux(folder, work)
        _check_assets(static)
        if sha256(static.parent / "remote_node.txt") != sha256(ROOT / "src/cryoxplorer/agent/node.py"):
            raise ValueError("Rebuild the client assets and wheel with the current SSH probe")
        _documentation(folder)
        if desktop:
            shutil.copyfile(ROOT / "desktop/README-Windows.txt", folder / "README.txt")
        if windows:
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
                tar.add(folder, arcname=folder.name)
        final = output.replace(dist / output.name)
    _checksums(dist)
    print(json.dumps({"file": str(final), "size": final.stat().st_size, "sha256": sha256(final)}))


if __name__ == "__main__":
    main()
