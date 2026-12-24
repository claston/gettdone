"""All destructive operations use isolated, disposable repositories."""
import hashlib
import importlib.util
import json
import os
import stat
import subprocess
import zipfile
from pathlib import Path

import pytest

SPEC = importlib.util.spec_from_file_location("maintenance", Path(__file__).resolve().parents[2] / "scripts/worktree_maintenance.py")
wt = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(wt)


def git(path, *args):
    return subprocess.check_output(["git", "-C", str(path), *args], text=True).strip()


@pytest.fixture
def repo(tmp_path, monkeypatch):
    for key in list(os.environ):
        if key.startswith("GIT_"):
            monkeypatch.delenv(key)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    root = tmp_path / "project"
    root.mkdir()
    git(root, "init", "-b", "main")
    git(root, "config", "user.name", "Fixture")
    git(root, "config", "user.email", "fixture@example.invalid")
    (root / ".gitignore").write_text(".worktrees/\ntmp/\nvenv/\n")
    git(root, "add", ".gitignore")
    git(root, "commit", "-m", "base")
    tree = root / ".worktrees" / "case"
    git(root, "worktree", "add", "-b", "topic", str(tree))
    (tree / "tracked").write_text("published")
    git(tree, "add", "tracked")
    git(tree, "commit", "-m", "published")
    head = git(tree, "rev-parse", "HEAD")
    git(root, "merge", "--squash", "topic")
    git(root, "commit", "-m", "squashed")
    merge = git(root, "rev-parse", "HEAD")
    git(root, "update-ref", "refs/remotes/origin/main", merge)
    git(root, "update-ref", "refs/remotes/origin/topic", head)
    pr = dict(number=1, state="MERGED", headRefOid=head, headRefName="topic", baseRefName="main",
              isCrossRepository=False, mergedAt="2020-01-01T00:00:00Z", mergeCommit={"oid": merge})
    monkeypatch.chdir(root)
    monkeypatch.setattr(wt, "pulls", lambda *_: [pr])
    monkeypatch.setattr(wt, "processes", lambda: "")
    monkeypatch.setattr(wt, "QUIET", 0)
    yield root, tree, pr
    # Loose Git objects are read-only on Windows. Let the project's runner remove its own temp root.
    if os.name == "nt":
        for obj in (root / ".git/objects").glob("*/*"):
            if obj.is_file():
                obj.chmod(stat.S_IWRITE)


def inspect(repo, review=None):
    return wt.inspect_tree(repo[0], repo[1], review or {})


def evidence(repo, name="tmp/.ensaio-ação.md"):
    _, tree, pr = repo
    file = tree / name
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_bytes(b"synthetic")
    return {tree.name: {"head": pr["headRefOid"], "archive": {name: hashlib.sha256(b"synthetic").hexdigest()}, "discard": {}}}


def test_squash_dry_run_and_repeat(repo):
    root, tree, pr = repo
    assert git(root, "rev-list", "--count", "main..topic") == "1"
    assert wt.main(["cleanup", "--dry-run"]) == 0
    assert tree.exists() and not wt.store(root).exists()
    assert inspect(repo)["class"] == "A"
    assert wt.main(["cleanup", "--apply"]) == 0
    assert not tree.exists()
    assert git(root, "rev-parse", "topic") == pr["headRefOid"]
    assert wt.main(["cleanup", "--apply"]) == 0


def test_fast_forward_and_empty_selector(repo):
    root, tree, pr = repo
    pr["mergeCommit"] = {"oid": pr["headRefOid"]}
    git(root, "update-ref", "refs/remotes/origin/main", pr["headRefOid"])
    assert inspect(repo)["class"] == "A"
    with pytest.raises(ValueError):
        wt.main(["cleanup", "--apply", "--worktree", ""])
    assert tree.exists()


@pytest.mark.parametrize("case", [
    "open", "closed", "later", "modified", "staged", "untracked", "ignored", "venv", "shared", "detached",
    "locked", "github", "active", "recent", "wrong-base", "index", "unpublished", "ref", "self", "secret", "pr-open-again",
])
def test_preserve(repo, monkeypatch, case):
    root, tree, pr = repo
    review = {}
    if case in ("open", "closed"):
        pr["state"] = case.upper()
    elif case in ("later", "detached"):
        if case == "detached":
            git(tree, "switch", "--detach")
        git(tree, "commit", "--allow-empty", "-m", "unpublished")
    elif case in ("modified", "staged", "index"):
        (tree / "tracked").write_text("private change")
        if case == "staged":
            git(tree, "add", "tracked")
        if case == "index":
            git(tree, "update-index", "--assume-unchanged", "tracked")
    elif case == "untracked":
        (tree / "unknown").touch()
    elif case == "ignored":
        evidence(repo)
    elif case == "venv":
        evidence(repo, "venv/pyvenv.cfg")
    elif case == "shared":
        os.link(tree / "tracked", root / "shared")
    elif case == "locked":
        git(root, "worktree", "lock", str(tree))
    elif case == "github":
        def unavailable(*_):
            raise OSError
        monkeypatch.setattr(wt, "pulls", unavailable)
    elif case == "active":
        monkeypatch.setattr(wt, "processes", lambda: str(tree / "server"))
    elif case == "recent":
        monkeypatch.setattr(wt, "QUIET", 86400)
    elif case == "wrong-base":
        pr["baseRefName"] = "other"
    elif case == "unpublished":
        git(root, "update-ref", "refs/remotes/origin/topic", git(root, "rev-parse", "main"))
    elif case == "ref":
        git(tree, "update-ref", "refs/worktree/private", "HEAD")
    elif case == "self":
        monkeypatch.chdir(tree)
    elif case == "secret":
        review = evidence(repo, "tmp/.env")
    elif case == "pr-open-again":
        monkeypatch.setattr(wt, "pulls", lambda *_: [pr, dict(pr, state="OPEN")])
    assert inspect(repo, review)["class"] in ("C", "D")
    assert wt.inspect_tree(root, root, {})["class"] == "D"
    assert tree.exists()


def test_archive_restore_and_interruption(repo, tmp_path):
    root, tree, _ = repo
    review = evidence(repo)
    plan = inspect(repo, review)
    assert plan["class"] == "B"
    archive = wt.archive_tree(root, plan)
    assert archive == wt.archive_tree(root, plan)
    assert tree.is_dir()
    dest = tmp_path / "restore"
    wt.verify(archive, dest)
    assert (dest / "tmp/.ensaio-ação.md").read_bytes() == b"synthetic"
    with pytest.raises((ValueError, OSError)):
        wt.verify(archive, dest)
    wt.remove(root, plan, review)
    assert not tree.exists()
    assert len(list(wt.store(root).rglob("*.zip"))) == 1


@pytest.mark.parametrize("change", ["file", "new", "head", "locked", "open", "process"])
def test_recheck_before_remove(repo, monkeypatch, change):
    root, tree, pr = repo
    review = evidence(repo)
    plan = inspect(repo, review)
    wt.archive_tree(root, plan)
    if change == "file":
        (tree / "tmp/.ensaio-ação.md").write_bytes(b"altered!!")
    elif change == "new":
        (tree / "tmp/new").touch()
    elif change == "head":
        git(tree, "commit", "--allow-empty", "-m", "new")
    elif change == "locked":
        git(root, "worktree", "lock", str(tree))
    elif change == "open":
        pr["state"] = "OPEN"
    else:
        monkeypatch.setattr(wt, "processes", lambda: str(tree))
    with pytest.raises((ValueError, OSError)):
        wt.remove(root, plan, review)
    assert tree.exists()


@pytest.mark.parametrize("name", ["../x", "a/../../x", "NUL.txt", "a\\x", "/x", "a:b", "x.", ".git/config", "C:/x"])
def test_unsafe_archive(tmp_path, name):
    path = tmp_path / "evidencias.zip"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr(name, "bad")
    (tmp_path / "manifest.json").write_text(json.dumps({"files": [{"path": name}]}))
    (tmp_path / "SHA256SUMS").write_text(wt.checksums(path))
    with pytest.raises(ValueError):
        wt.safe_name(name)
    with pytest.raises((ValueError, OSError)):
        wt.verify(path, tmp_path / "out")
    assert not (tmp_path / "out").exists()


@pytest.mark.parametrize("kind", ["hash", "corrupt", "no-space", "long"])
def test_integrity(repo, kind, monkeypatch):
    root, tree, _ = repo
    name = "tmp/" + ("a/" * 110 if kind == "long" else "") + "report.md"
    try:
        review = evidence(repo, name)
    except OSError:
        if kind == "long":
            pytest.skip("long paths unavailable")
        raise
    plan = inspect(repo, review)
    if kind == "no-space":
        monkeypatch.setattr(wt.shutil, "disk_usage", lambda *_: type("Usage", (), {"free": 0}))
        with pytest.raises((ValueError, OSError)):
            wt.archive_tree(root, plan)
    else:
        archive = wt.archive_tree(root, plan)
        if kind == "long":
            wt.verify(archive)
            return
        if kind == "hash":
            manifest = archive.with_name("manifest.json")
            data = json.loads(manifest.read_text(encoding="utf8"))
            data["files"][0]["sha256"] = "0" * 64
            manifest.write_text(json.dumps(data), encoding="utf8")
            archive.with_name("SHA256SUMS").write_text(wt.checksums(archive))
        else:
            archive.write_bytes(b"broken")
        with pytest.raises((ValueError, OSError, zipfile.BadZipFile)):
            wt.remove(root, plan, review)
    assert tree.exists()


def test_serialized(repo):
    with wt.lock(repo[0]), pytest.raises(FileExistsError), wt.lock(repo[0]):
        pytest.fail("concurrent run")


def test_duplicate_archive_paths(tmp_path):
    path = tmp_path / "evidencias.zip"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("A.txt", "first")
        z.writestr("a.txt", "second")
    (tmp_path / "manifest.json").write_text(json.dumps({"files": [{"path": "A.txt"}, {"path": "a.txt"}]}))
    (tmp_path / "SHA256SUMS").write_text(wt.checksums(path))
    with pytest.raises(ValueError, match="duplicate"):
        wt.verify(path, tmp_path / "out")
    assert not (tmp_path / "out").exists()


def test_git_refusal_preserves_archived_untracked(repo):
    root, tree, _ = repo
    review = evidence(repo, "notes.md")
    plan = inspect(repo, review)
    with pytest.raises(subprocess.CalledProcessError):
        wt.remove(root, plan, review)
    assert (tree / "notes.md").read_bytes() == b"synthetic"
    wt.verify(wt.archive_tree(root, plan))


def test_outside_managed_directory(repo):
    root, tree, _ = repo
    other = root.parent / "other"
    git(root, "worktree", "move", str(tree), str(other))
    assert wt.inspect_tree(root, other, {})["class"] == "C"


def test_reflog_only_commit(repo):
    root, tree, _ = repo
    git(tree, "switch", "--detach")
    git(tree, "commit", "--allow-empty", "-m", "local only")
    git(tree, "switch", "topic")
    assert inspect(repo)["class"] == "C"


def test_unreviewed_content_in_cache(repo):
    review = evidence(repo, "tmp/__pycache__/module.pyc")
    item = review["case"]
    item["discard"] = item.pop("archive")
    item["archive"] = {}
    assert inspect(repo, review)["class"] == "A"
    (repo[1] / "tmp/__pycache__/notes.txt").touch()
    assert inspect(repo, review)["class"] == "C"


def test_unsafe_link(repo, tmp_path):
    tree = repo[1]
    target = tmp_path / "shared"
    target.mkdir()
    if os.name == "nt":
        # No administrator privileges needed to create a directory junction.
        subprocess.run(["cmd.exe", "/d", "/c", "mklink", "/J", str(tree / "link"), str(target)], check=True)
    else:
        (tree / "link").symlink_to(target, target_is_directory=True)
    try:
        assert inspect(repo)["class"] == "C"
    finally:
        if os.name == "nt":
            (tree / "link").rmdir()
        else:
            (tree / "link").unlink()
