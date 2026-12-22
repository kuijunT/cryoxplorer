#!/usr/bin/env bash
# Build with the active project's Python. Private temporary build packages never change that environment.
set -euo pipefail
cd "$(dirname "$0")/.."
: "${VIRTUAL_ENV:?Activate the project environment before building}"
if [[ $# -ne 0 && $# -ne 2 && $# -ne 3 ]]; then
    printf 'Usage: bash scripts/build_workbench.sh [WINDOWS_EMBED_ZIP WINDOWS_WHEELHOUSE [DESKTOP_PACKAGES]]\n' >&2
    exit 2
fi
python scripts/sync_version.py --check
mkdir -p .local-build dist
stage="$(mktemp -d "$PWD/.local-build/packaging-XXXXXXXX")"
trap 'rm -rf -- "$stage"' EXIT
if [[ ! -d frontend/node_modules ]]; then
    npm --prefix frontend ci --ignore-scripts
fi
npm --prefix frontend run build
python -m pip install --no-deps --require-hashes --only-binary=:all: \
    --target "$stage/build-deps" -r client/locks/linux-cp312-x86_64.txt
python -m venv --without-pip "$stage/env"
mkdir -p "$stage/core/src" "$stage/core/external/generators" "$stage/client/src"
cp pyproject.toml README.md "$stage/core/"
cp -R src/cryoxplorer "$stage/core/src/"
cp external/generators/cryox_{cells,crystalflow,mattergen}.py "$stage/core/external/generators/"
cp external/generators/pyproject.toml "$stage/core/external/generators/"
cp client/pyproject.toml "$stage/client/"
cp -R client/src/cryox_client "$stage/client/src/"
PYTHONPATH="$stage/build-deps" python -m pip wheel --no-deps --no-build-isolation \
    --wheel-dir "$stage/wheels" "$stage/core" "$stage/client" "$stage/core/external/generators"
python -m pip install --no-index --no-deps --target "$stage/check-core" "$stage"/wheels/cryoxplorer-*.whl
python -m pip install --no-index --no-deps --target "$stage/check-adapters" "$stage"/wheels/cryoxplorer_generators-*.whl
for file in cryox_cells.py cryox_mattergen.py cryox_crystalflow.py; do
    cmp "external/generators/$file" "$stage/check-core/share/cryoxplorer/generators/$file"
    cmp "external/generators/$file" "$stage/check-adapters/$file"
done
# Resolve by name so pip does not embed the builder's local wheel path in direct_url.json.
python -m pip install --no-index --no-deps --no-compile --find-links "$stage/wheels" --target "$stage/runtime" cryox-client
release="$stage/wheels"
export PYINSTALLER_CONFIG_DIR="$stage/cache"
export PYTHONPATH="$stage/runtime:$stage/build-deps"
"$stage/env/bin/python" scripts/bundle_workbench.py linux --dist "$release"
if [[ $# -ge 2 ]]; then
    "$stage/env/bin/python" scripts/bundle_workbench.py windows --dist "$release" --runtime "$1" --wheelhouse "$2"
fi
if [[ $# -eq 3 ]]; then
    "$stage/env/bin/python" scripts/bundle_workbench.py windows-desktop --dist "$release" \
        --runtime "$1" --wheelhouse "$2" --desktop-packages "$3"
    "$stage/env/bin/python" scripts/bundle_workbench.py complete --dist "$release"
fi
(cd "$release" && sha256sum --check SHA256SUMS)
version="$(python -c 'import tomllib; print(tomllib.load(open("pyproject.toml", "rb"))["project"]["version"])')"
output="$(mktemp -d "$PWD/dist/CryoXplorer-$version-XXXXXXXX")"
mv "$release"/* "$output/"
printf 'Release directory: %s\n' "$output"
