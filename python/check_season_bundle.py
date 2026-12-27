"""Check that a season bundle holds exactly the season's committed captures.

``ops/publish_season_bundles.sh`` tars one season of the store into
``{league}_stats_json_{season}.tar.gz``. This compares that archive with git's
index: the same files, byte for byte (git blob ids), nothing missing, nothing
extra. The publish workflow runs it between the build and the upload, so a
partial sparse checkout or a stray local file can never replace a published bundle.

    python python/check_season_bundle.py <bundle.tar.gz> <store dir> <season>

Exit 0 when they are equal, 1 when they differ.
"""

from __future__ import annotations

import hashlib
import subprocess
import sys
import tarfile
from pathlib import Path


def committed_files(store: Path, season: str) -> dict[str, str]:
    """Store-relative path -> git blob id of every file git tracks for a season."""
    listing = subprocess.run(
        ["git", "ls-files", "-s", "-z", "--", f":(glob)*/{season}/**", f":(glob)*/{season}.json"],
        cwd=store,
        check=True,
        capture_output=True,
    ).stdout.decode("utf-8")
    files = {}
    for line in filter(None, listing.split("\0")):
        meta, path = line.split("\t", 1)
        files[path] = meta.split()[1]
    return files


def bundled_files(bundle: Path) -> dict[str, str]:
    """Archive path -> git blob id of every entry that is not a directory."""
    files = {}
    with tarfile.open(bundle, "r|gz") as archive:
        for member in archive:
            if member.isdir():
                continue
            if not member.isfile():
                files[member.name] = "not a regular file"
                continue
            content = archive.extractfile(member).read()
            files[member.name] = hashlib.sha1(b"blob %d\0" % len(content) + content).hexdigest()
    return files


def differences(bundled: dict[str, str], committed: dict[str, str]) -> list[str]:
    """One line per file that is missing from the bundle, extra in it, or different."""
    lines = [f"missing: {path}" for path in sorted(committed.keys() - bundled.keys())]
    lines += [f"extra: {path}" for path in sorted(bundled.keys() - committed.keys())]
    shared = sorted(bundled.keys() & committed.keys())
    lines += [f"different: {path}" for path in shared if bundled[path] != committed[path]]
    return lines


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print(__doc__, file=sys.stderr)
        return 2
    bundle, store, season = Path(argv[0]), Path(argv[1]), argv[2]
    committed = committed_files(store, season)
    if not committed:
        print(f"season {season}: git tracks nothing under {store}", file=sys.stderr)
        return 1
    found = differences(bundled_files(bundle), committed)
    if found:
        print(f"season {season}: {len(found)} file(s) differ from git", file=sys.stderr)
        print("\n".join(found[:20]), file=sys.stderr)
        return 1
    print(f"season {season}: {len(committed)} files, all equal to git")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
