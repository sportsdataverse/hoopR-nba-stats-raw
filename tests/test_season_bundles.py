"""Season bundles: what gets published has to be what git holds.

The checker compares a bundle with git's index, and the bundle script has to
report a failed upload: it used to print one and exit 0.
"""

from __future__ import annotations

import os
import subprocess
import tarfile
from pathlib import Path

import check_season_bundle as csb
import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "ops" / "publish_season_bundles.sh"
CAPTURES = {
    "leaguegamelog/2024/regular-season.json": b'{"a": 1}',
    "playbyplayv3/2024/0022300001.json": b'{"b": 2}\n',
    "drafthistory/2024.json": b'{"c": 3}',
    "drafthistory/2023.json": b'{"d": 4}',
    "leaguegamelog/2023/regular-season.json": b'{"e": 5}',
}


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    for name, content in CAPTURES.items():
        path = root / "nba_stats" / "json" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
    (root / "ops").mkdir()
    (root / "ops" / SCRIPT.name).write_bytes(SCRIPT.read_bytes())
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    subprocess.run(["git", "-c", "core.autocrlf=false", "add", "nba_stats"], cwd=root, check=True)
    return root


def build(
    repo: Path, tmp_path: Path, *, gh_exit: int = 0, dry_run: bool = True
) -> subprocess.CompletedProcess:
    """Run the bundle script for 2024 with a stand-in ``gh``."""
    stub = tmp_path / "bin" / "gh"
    stub.parent.mkdir(exist_ok=True)
    stub.write_text(f'#!/bin/sh\n[ "$2" = view ] && exit 0\nexit {gh_exit}\n')
    stub.chmod(0o755)
    env = os.environ | {
        "PATH": f"{stub.parent}{os.pathsep}{os.environ['PATH']}",
        "BUNDLE_OUT_DIR": str(tmp_path / "out"),
        "DRY_RUN": "1" if dry_run else "0",
    }
    return subprocess.run(
        ["bash", str(repo / "ops" / SCRIPT.name), "2024:2024"], env=env, capture_output=True, text=True
    )


def check(repo: Path, tmp_path: Path) -> int:
    bundle = tmp_path / "out" / "nba_stats_json_2024.tar.gz"
    return csb.main([str(bundle), str(repo / "nba_stats" / "json"), "2024"])


def test_a_built_bundle_equals_git(repo: Path, tmp_path: Path) -> None:
    assert build(repo, tmp_path).returncode == 0
    with tarfile.open(tmp_path / "out" / "nba_stats_json_2024.tar.gz") as archive:
        names = {m.name for m in archive if m.isfile()}
    assert names == {name for name in CAPTURES if "2024" in name.split("/", 1)[1][:4]}
    assert check(repo, tmp_path) == 0


@pytest.mark.parametrize(
    ("change", "reported"),
    [
        (lambda s: (s / "drafthistory/2024.json").unlink(), "missing: drafthistory/2024.json"),
        (lambda s: (s / "leaguegamelog/2024/x.json").write_text("{}"), "extra: leaguegamelog/2024/x.json"),
        (lambda s: (s / "drafthistory/2024.json").write_text("{}"), "different: drafthistory/2024.json"),
    ],
)
def test_a_bundle_that_differs_from_git_fails(repo, tmp_path, capsys, change, reported) -> None:
    change(repo / "nba_stats" / "json")
    assert build(repo, tmp_path).returncode == 0
    assert check(repo, tmp_path) == 1
    assert reported in capsys.readouterr().err


def test_a_season_git_does_not_have_fails(repo: Path, tmp_path: Path) -> None:
    build(repo, tmp_path)
    bundle = tmp_path / "out" / "nba_stats_json_2024.tar.gz"
    assert csb.main([str(bundle), str(repo / "nba_stats" / "json"), "1950"]) == 1


def test_a_failed_upload_fails_the_script(repo: Path, tmp_path: Path) -> None:
    assert build(repo, tmp_path, dry_run=False).returncode == 0
    failed = build(repo, tmp_path, dry_run=False, gh_exit=1)
    assert failed.returncode == 5
    assert "UPLOAD FAILED" in failed.stderr
