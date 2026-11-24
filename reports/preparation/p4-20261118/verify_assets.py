"""Validate downloaded official assets before making them available to inference."""
import hashlib
import json
import subprocess
from pathlib import Path
from zipfile import ZipFile

report = Path(__file__).resolve().parent
root = Path("/home/taokuijun/packages")
rows = []


def digest(path):
    result = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(8 * 1024 * 1024), b""):
            result.update(chunk)
    return result.hexdigest()


for name in ("mattergen_base", "chemical_system"):
    source = root / "mattergen"
    relative = f"checkpoints/{name}/checkpoints/last.ckpt"
    pointer = subprocess.check_output(["git", "-C", str(source), "show", f"HEAD:{relative}"], text=True)
    fields = dict(line.split(" ", 1) for line in pointer.strip().splitlines())
    expected_hash = fields["oid"].removeprefix("sha256:")
    target = source / relative
    temporary = target.with_suffix(".ckpt.download")
    path = temporary if temporary.exists() else target
    assert path.stat().st_size == int(fields["size"]), f"Incomplete asset: {path}"
    actual_hash = digest(path)
    assert actual_hash == expected_hash, f"Checksum mismatch: {path}"
    if path == temporary:
        assert target.read_text() == pointer, f"Refusing to overwrite existing non-pointer: {target}"
        temporary.replace(target)
    rows.append(dict(project="mattergen", name=name, path=str(target), size=target.stat().st_size,
                     sha256=actual_hash, source="Git LFS pointer at pinned HEAD", verified=True))
    (report / "mattergen-assets.json").write_text(json.dumps(rows, indent=2))

release = json.loads((report / "crystalflow-release.json").read_text())
asset = next(item for item in release["assets"] if item["name"] == "ckpt-v1.0.0.zip")
target = root / "crystalflow" / asset["name"]
temporary = target.with_suffix(".zip.download")
path = temporary if temporary.exists() else target
assert path.stat().st_size == asset["size"], f"Incomplete ZIP: {path}"
actual_hash = digest(path)
assert f"sha256:{actual_hash}" == asset["digest"]
if path == temporary:
    assert not target.exists(), f"Refusing to overwrite {target}"
    temporary.rename(target)
with ZipFile(target) as archive:
    assert archive.testzip() is None, "ZIP CRC error"
    members = [item for item in archive.infolist()
               if any(part in {"CSP-mp-20", "DNG-mp-20"} for part in Path(item.filename).parts)]
    assert members, "Expected model directories absent"
    for item in members:
        destination = target.parent / item.filename
        assert destination.resolve().is_relative_to(target.parent.resolve())
        assert not (item.external_attr >> 16) & 0o170000 == 0o120000, "ZIP contains a symlink"
        if item.is_dir():
            destination.mkdir(parents=True, exist_ok=True)
        elif destination.exists():
            assert destination.read_bytes() == archive.read(item), f"Refusing to overwrite {destination}"
        else:
            destination.parent.mkdir(parents=True, exist_ok=True)
            with destination.open("xb") as stream:
                stream.write(archive.read(item))
rows.append(dict(project="crystalflow", name=asset["name"], path=str(target),
                 size=target.stat().st_size, sha256=actual_hash,
                 source=asset["browser_download_url"], verified=True))
for model in ("CSP-mp-20", "DNG-mp-20"):
    model_path = target.parent / "ckpt-v1.0.0" / model
    assert (model_path / "hparams.yaml").is_file(), model_path
    assert len(list(model_path.glob("*.ckpt"))) == 1, model_path
    for path in sorted(model_path.rglob("*")):
        if path.is_file():
            rows.append(dict(project="crystalflow", name=model, path=str(path),
                             size=path.stat().st_size, sha256=digest(path), verified=True))
(report / "assets.json").write_text(json.dumps(rows, indent=2))
print(json.dumps(rows, indent=2))
