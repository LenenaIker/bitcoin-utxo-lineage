#!/usr/bin/env bash
# Reproducible wheel and sdist.
#
#   scripts/dist.sh build   build HEAD into dist/ and write dist/SHA256SUMS
#   scripts/dist.sh check   build HEAD twice in two different checkouts and
#                           compare the bytes, check what each archive holds,
#                           install the wheel with the locked dependencies
#                           and run it, and run the tests from the sdist
#
# Both build from `git archive HEAD`, never from the working tree, so nothing
# that is not committed can end up inside. After the first run, the build
# backend and the dependencies come from uv's cache.
set -euo pipefail

ROOT=$(git rev-parse --show-toplevel)
cd "$ROOT"

if [ -n "$(git status --porcelain --untracked-files=no)" ]; then
    echo "dist: the working tree has changes; commit them first" >&2
    exit 2
fi

export SOURCE_DATE_EPOCH
SOURCE_DATE_EPOCH=$(git log -1 --pretty=%ct)

WORK=$(mktemp -d "${TMPDIR:-/tmp}/tgc-dist.XXXXXX")
trap 'rm -rf "$WORK"' EXIT

# checkout DEST [UMASK]: HEAD into DEST, with every file's time set to now.
checkout() {
    local dest=$1 mask=${2:-022}
    mkdir -p "$dest"
    (umask "$mask" && git archive HEAD | tar -x -m -C "$dest")
}

# build SRC OUT: sdist from SRC, then the wheel from that sdist.
build() {
    (cd "$1" && uv build --quiet --no-config \
        --build-constraint build-constraints.txt --require-hashes \
        --out-dir "$2")
}

sums() {
    (cd "$1" && sha256sum -- *.whl *.tar.gz)
}

case "${1:-}" in
build)
    checkout "$WORK/src"
    build "$WORK/src" "$WORK/out"
    rm -rf dist
    mkdir dist
    cp "$WORK"/out/*.whl "$WORK"/out/*.tar.gz dist/
    sums dist > dist/SHA256SUMS
    cat dist/SHA256SUMS
    ;;
check)
    checkout "$WORK/a"
    checkout "$WORK/b" 077
    build "$WORK/a" "$WORK/out-a"
    build "$WORK/b" "$WORK/out-b"
    if ! diff <(sums "$WORK/out-a") <(sums "$WORK/out-b"); then
        echo "dist-check: two builds of the same commit differ" >&2
        exit 1
    fi
    sums "$WORK/out-a"

    # The wheel built straight from the checkout is the one from the sdist.
    (cd "$WORK/a" && uv build --quiet --no-config --wheel \
        --build-constraint build-constraints.txt --require-hashes \
        --out-dir "$WORK/direct")
    if ! cmp -s "$WORK"/direct/*.whl "$WORK"/out-a/*.whl; then
        echo "dist-check: the wheel from the sdist differs" >&2
        exit 1
    fi

    python3 -I "$ROOT/scripts/dist_contents.py" "$WORK"/out-a/*.whl "$WORK"/out-a/*.tar.gz

    # The wheel with exactly the locked dependencies, in an empty venv.
    (cd "$WORK/a" && uv export --quiet --frozen --no-dev --no-emit-project \
        --extra gui -o "$WORK/requirements.txt")
    uv venv --quiet --python 3.12 "$WORK/venv"
    uv pip install --quiet --python "$WORK/venv" --require-hashes \
        -r "$WORK/requirements.txt"
    uv pip install --quiet --python "$WORK/venv" --no-deps "$WORK"/out-a/*.whl
    # A bundled example through the CLI, the encrypted store and the app's
    # modules (tgc demo opens a window, so it is only imported).
    example=$("$WORK/venv/bin/python" -I -c \
        "from importlib.resources import files; print(files('thegreycow') / 'examples' / 'E01.yaml')")
    "$WORK/venv/bin/tgc" pockets --lang en "$example" > /dev/null
    "$WORK/venv/bin/python" -I -c "
import tempfile
from pathlib import Path
from thegreycow.store import Store
with tempfile.TemporaryDirectory() as d, Store.open_dir(Path(d) / 'w', 'x') as s:
    assert s.encrypted
"
    QT_QPA_PLATFORM=offscreen "$WORK/venv/bin/python" -I -c \
        "import thegreycow.gui.app, thegreycow.gui.wallet"
    echo "dist-check: the installed wheel runs"

    # The tests that need no regtest stack, from the unpacked sdist.
    mkdir "$WORK/sdist"
    tar -xzf "$WORK"/out-a/*.tar.gz -C "$WORK/sdist" --strip-components 1
    (cd "$WORK/sdist" && UV_PROJECT_ENVIRONMENT="$WORK/sdist-venv" \
        uv run --quiet --frozen --no-config pytest -q -p no:cacheprovider)
    echo "dist-check: reproducible, contents as expected, tests pass"
    ;;
*)
    echo "usage: scripts/dist.sh build|check" >&2
    exit 2
    ;;
esac
