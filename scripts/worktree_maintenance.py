"""Conservative local worktree maintenance. See docs/worktree-maintenance.md."""
import argparse
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import time
import zipfile
from collections import Counter
from contextlib import contextmanager, nullcontext
from datetime import datetime, timezone
from pathlib import Path, PureWindowsPath

QUIET = 24 * 3600
FIELDS = "number,state,mergedAt,baseRefName,headRefName,headRefOid,mergeCommit,isCrossRepository"
ERRORS = (OSError, ValueError, subprocess.SubprocessError, zipfile.BadZipFile, RuntimeError, KeyError, TypeError, AttributeError)


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def run(path, *args):
    result = subprocess.run(args, cwd=path, capture_output=True, encoding="utf8", check=True, timeout=90)
    require(not result.stderr.strip(), "command warning")
    return result.stdout.rstrip("\n")


def git(path, *args):
    return run(path, "git", "--no-optional-locks", "-c", "core.fsmonitor=false", *args)


def registered(root):
    items = {}
    for block in git(root, "worktree", "list", "--porcelain", "-z").strip("\0").split("\0\0"):
        row = dict(line.partition(" ")[::2] for line in block.split("\0"))
        items[Path(row["worktree"])] = row
    return items


def pulls(root, branch):
    url = git(root, "remote", "get-url", "origin")
    match = re.fullmatch(r"(?:https://github\.com/|git@github\.com:)([\w.-]+/[\w.-]+)", url)
    require(match, "unknown GitHub origin")
    repo = match[1].removesuffix(".git")
    return json.loads(run(root, "gh", "pr", "list", "--repo", repo, "--state", "all", "--head", branch, "--limit", "100", "--json", FIELDS))


def processes():
    if os.name == "nt":
        script = ("$ErrorActionPreference='Stop'; [Console]::OutputEncoding=[Text.Encoding]::UTF8; "
                  "Get-CimInstance Win32_Process | ForEach-Object { $_.ExecutablePath; $_.CommandLine }")
        result = run(None, "powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script)
        require(result.strip(), "process list unavailable")
        return result
    paths = []
    require(Path("/proc/self").exists(), "process inspection unavailable")
    for pid in Path("/proc").glob("[0-9]*"):
        try:
            if pid.stat().st_uid == os.getuid():
                paths.extend([os.readlink(pid / "cwd"), (pid / "cmdline").read_bytes().decode(errors="replace")])
        except (FileNotFoundError, ProcessLookupError):
            continue
    return "\n".join(paths)


def store(root):
    return root.with_name(root.name + "-archives") / "worktrees"


@contextmanager
def lock(root):
    path = root / ".git" / "worktree-maintenance.lock"
    with path.open("x") as handle:
        handle.write(str(os.getpid()))
    try:
        yield
    finally:
        path.unlink()


def digest(file):
    with file.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def safe_name(name):
    parts = name.split("/")
    require(not any(c in name for c in '\\:*?"<>|') and not any(ord(c) < 32 for c in name), "unsafe path")
    for part in parts:
        require(part and part == part.rstrip(" .") and part.lower() != ".git" and not PureWindowsPath(part).is_reserved(),
                "unsafe component")
    return name


def plain(path):
    info = path.lstat()
    require(not stat.S_ISLNK(info.st_mode) and not getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT,
            "link or reparse point")
    return info


def direct(path):
    require(path.is_absolute() and path.resolve() == path, "indirect path")
    for parent in reversed(path.parents):
        plain(parent)
    if os.path.lexists(path):
        plain(path)


def snapshot(tree, tracked):
    sizes = {}
    latest = tree.stat().st_mtime
    stamp = hashlib.sha256()

    def visit(directory):
        nonlocal latest
        for file in sorted(directory.iterdir()):
            info = plain(file)
            name = file.relative_to(tree).as_posix()
            require(file.name.lower() != ".git" or name == ".git", "nested checkout")
            latest = max(latest, info.st_mtime)
            stamp.update(repr((name, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)).encode())
            if stat.S_ISDIR(info.st_mode):
                visit(file)
            else:
                require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, "shared or special file")
                if name != ".git":
                    sizes[name] = info.st_size
    visit(tree)
    require(tracked <= sizes.keys(), "missing tracked file")
    return sizes, latest, stamp.hexdigest()


def reviewed(tree, head, extras, review):
    entry = review.get(tree.name, {})
    if not extras and not entry:
        return [], []
    require(entry.get("head") == head, "unreviewed local files")
    keep, drop = entry["archive"], entry["discard"]
    require(not keep.keys() & drop.keys() and keep.keys() | drop.keys() == extras.keys(), "review does not cover exact file set")
    files = []
    for name, expected in sorted((keep | drop).items()):
        file = tree / safe_name(name)
        lower = name.lower().split("/")
        require(not any(x.startswith((".env", ".aws", ".ssh", "credentials")) or x in {"venv", ".venv", "node_modules"}
                        for x in lower), "restricted material")
        if name in drop:
            require((file.suffix == ".pyc" and file.parent.name == "__pycache__") or file.suffix == ".tsbuildinfo",
                    "unrecognized build output")
        else:
            require(file.suffix.lower() in {".json", ".md", ".txt", ".csv", ".py", ".ps1", ".patch"}, "unsupported evidence")
            files.append(dict(path=name, size=extras[name], sha256=expected))
        require(digest(file) == expected, "local hash changed")
    return files, sorted(drop)


def check_refs(tree, admin):
    # Do not include other worktrees' private HEAD logs in this decision.
    commits = set(git(tree, "reflog", "show", "--format=%H", "HEAD").splitlines())
    if (admin / "ORIG_HEAD").exists():
        commits.add(git(tree, "rev-parse", "--verify", "ORIG_HEAD"))
    require(commits and not git(tree, "for-each-ref", "refs/worktree", "refs/bisect", "refs/rewritten")
            and not git(tree, "rev-list", "--max-count=1", *sorted(commits), "--not", "--branches", "--remotes", "--tags"),
            "local refs or unpublished reflog")


def inspect_tree(root, tree, review):
    plan = {"path": str(tree), "class": "C"}

    def protect(reason):
        plan.update({"class": "D", "reason": reason})
        return plan

    try:
        row = registered(root)[tree]
        branch = row.get("branch", "").removeprefix("refs/heads/")
        head = row["HEAD"]
        plan.update(branch=branch, head=head)
        if tree == root or any(Path(p).resolve().is_relative_to(tree) for p in (Path.cwd(), __file__, sys.executable, sys.prefix)):
            return protect("primary or executing checkout")
        if "locked" in row:
            return protect("locked")
        require(tree.parent == root / ".worktrees" and "prunable" not in row, "outside managed area or stale")
        direct(tree)
        plain(tree / ".git")
        admin = Path(git(tree, "rev-parse", "--absolute-git-dir"))
        direct(admin)
        require(admin.parent == root / ".git/worktrees" and Path((admin / "gitdir").read_text(encoding="utf8").strip()) == tree / ".git"
                and Path(git(tree, "rev-parse", "--show-toplevel")) == tree
                and Path(git(tree, "rev-parse", "--path-format=absolute", "--git-common-dir")) == root / ".git",
                "inconsistent registration")
        if any(admin.glob("*.lock")) or any((admin / name).exists() for name in (
                "MERGE_HEAD", "CHERRY_PICK_HEAD", "rebase-merge", "rebase-apply", "sequencer", "BISECT_LOG", "REVERT_HEAD")):
            return protect("Git operation")
        require(branch and git(tree, "symbolic-ref", "HEAD") == row["branch"], "detached or inconsistent branch")
        prs = pulls(root, branch)
        plan["prs"] = [[p["number"], p["state"]] for p in prs]
        if any(p["state"] == "OPEN" for p in prs):
            return protect("open PR")
        require(len(prs) == 1, "missing or ambiguous PR")
        pr = prs[0]
        require(pr["state"] == "MERGED" and pr["mergedAt"] and not pr["isCrossRepository"] and pr["baseRefName"] == "main"
                and pr["headRefName"] == branch and pr["headRefOid"] == head, "no exact merged PR")
        merge = pr["mergeCommit"]["oid"]
        git(root, "merge-base", "--is-ancestor", merge, "refs/remotes/origin/main")
        require(git(tree, "rev-parse", "HEAD") == head == git(root, "rev-parse", "refs/remotes/origin/" + branch)
                and git(root, "rev-parse", head + "^{tree}") == git(root, "rev-parse", merge + "^{tree}"),
                "publication or merge tree mismatch")
        check_refs(tree, admin)
        require(not git(tree, "status", "--porcelain=v1", "--untracked-files=no", "--ignore-submodules=none"), "tracked changes")
        index = git(tree, "ls-files", "-v", "-z").split("\0")[:-1]
        require(all(line.startswith("H ") for line in index), "hidden index state")
        tracked = {line[2:] for line in index}
        sizes, latest, stamp = snapshot(tree, tracked)
        latest = max(latest, *((admin / f).stat().st_mtime for f in ("HEAD", "logs/HEAD", "index")),
                     datetime.fromisoformat(pr["mergedAt"].replace("Z", "+00:00")).timestamp())
        extras = {k: v for k, v in sizes.items() if k not in tracked}
        plan.update(bytes=sum(sizes.values()), latest=latest, stamp=stamp, local=extras, merge=merge, pr=pr["number"])
        if time.time() - latest < QUIET:
            return protect("recent activity")
        files, discarded = reviewed(tree, head, extras, review)
        active = processes().replace("\\", "/").casefold()
        if tree.as_posix().casefold() in active or tree.relative_to(root).as_posix().casefold() in active:
            return protect("process uses checkout")
        plan.update(files=files, discard=discarded, temporary=sum(f["size"] for f in files) * 2 + (1048576 if files else 0))
        plan.update({"class": "B" if files else "A", "reason": "integrated and reviewed" if extras else "integrated and clean"})
    except ERRORS as exc:
        plan["reason"] = str(exc) if type(exc) is ValueError else type(exc).__name__
    return plan


def checksums(path):
    return "".join(f"{digest(p)}  {p.name}\n" for p in (path, path.with_name("manifest.json")))


def verify(path, destination=None):
    direct(path)
    require(path.name == "evidencias.zip", "unexpected archive name")
    meta = path.with_name("manifest.json")
    sums = path.with_name("SHA256SUMS")
    plain(meta)
    plain(sums)
    require(checksums(path) == sums.read_text(encoding="ascii"), "invalid checksums")
    manifest = json.loads(meta.read_text(encoding="utf8"))
    files = manifest["files"]
    names = [safe_name(f["path"]) for f in files]
    require(names and len({n.casefold() for n in names}) == len(names), "duplicate path")
    with zipfile.ZipFile(path) as z:
        require(z.namelist() == names, "unexpected entry list")
        for f, info in zip(files, z.infolist(), strict=True):
            require(info.file_size == f["size"] and info.orig_filename == info.filename
                    and stat.S_IFMT(info.external_attr >> 16) in (0, stat.S_IFREG), "invalid entry")
            with z.open(info) as stream:
                require(hashlib.file_digest(stream, "sha256").hexdigest() == f["sha256"], "content mismatch")
        if destination is not None:
            direct(destination)
            require(not any((p / ".git").exists() for p in destination.parents), "destination inside checkout")
            destination.mkdir()
            for f in files:
                target = destination / f["path"]
                target.parent.mkdir(parents=True, exist_ok=True)
                direct(target)
                require(target.resolve().is_relative_to(destination), "escaped destination")
                with z.open(f["path"]) as src, target.open("xb") as dst:
                    shutil.copyfileobj(src, dst)
                require(digest(target) == f["sha256"], "restore mismatch")
    return manifest


def archive_tree(root, plan):
    require(plan["class"] == "B", "not eligible for archival")
    tree = Path(plan["path"])
    key = hashlib.sha256(json.dumps([str(tree), plan["branch"], plan["head"], plan["files"]], sort_keys=True).encode()).hexdigest()
    folder = store(root) / key
    path = folder / "evidencias.zip"
    for parent in (folder.parent.parent, folder.parent):
        direct(parent)
        parent.mkdir(exist_ok=True)
    direct(folder)
    if not folder.exists():
        require(shutil.disk_usage(folder.parent).free >= plan["temporary"], "insufficient space")
        folder.mkdir()
        with zipfile.ZipFile(path, "x", compression=zipfile.ZIP_DEFLATED, allowZip64=True) as z:
            for f in plan["files"]:
                src = tree / safe_name(f["path"])
                direct(src)
                require(digest(src) == f["sha256"], "source changed")
                z.write(src, f["path"])
        meta = {k: plan[k] for k in ("path", "branch", "head", "pr", "merge", "reason", "files")}
        meta.update(created=datetime.now(timezone.utc).isoformat(),
                    restore="python scripts/worktree_maintenance.py restore --archive <zip> --destination <new-directory>")
        with (folder / "manifest.json").open("x", encoding="utf8") as handle:
            json.dump(meta, handle, ensure_ascii=False, indent=2)
        with (folder / "SHA256SUMS").open("x", encoding="ascii") as handle:
            handle.write(checksums(path))
    saved = verify(path)
    require(all(saved[k] == plan[k] for k in ("path", "branch", "head", "pr", "merge", "files")), "archive identity changed")
    for f in plan["files"]:
        src = tree / f["path"]
        direct(src)
        require(digest(src) == f["sha256"], "source changed")
    return path


def remove(root, plan, review):
    require(plan["class"] in ("A", "B"), "protected")
    tree = Path(plan["path"])
    if plan["class"] == "B":
        archive_tree(root, plan)
    require(inspect_tree(root, tree, review) == plan, "state changed")
    require(snapshot(tree, set())[2] == plan["stamp"], "last-minute file change")
    git(root, "worktree", "remove", str(tree))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command")
    for name in ("inventory", "cleanup", "archive"):
        cmd = commands.add_parser(name)
        cmd.add_argument("--worktree", required=name == "archive", help="exact directory name")
        cmd.add_argument("--review", type=Path, help="external JSON of reviewed paths and hashes")
        if name == "cleanup":
            modes = cmd.add_mutually_exclusive_group()
            modes.add_argument("--dry-run", action="store_true")
            modes.add_argument("--apply", action="store_true")
    for name in ("verify", "restore"):
        cmd = commands.add_parser(name)
        cmd.add_argument("--archive", type=Path, required=True)
        if name == "restore":
            cmd.add_argument("--destination", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.command in ("verify", "restore"):
        dest = Path(os.path.abspath(args.destination)) if args.command == "restore" else None
        verify(Path(os.path.abspath(args.archive)), dest)
        print("OK")
        return 0
    require(not any(os.getenv(k) for k in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR")), "Git override")
    root = Path(git(Path.cwd(), "rev-parse", "--path-format=absolute", "--git-common-dir")).parent
    direct(root)
    direct(root / ".git")
    require(next(iter(registered(root))) == root, "unknown primary checkout")
    review = {}
    if getattr(args, "review", None):
        source = Path(os.path.abspath(args.review))
        direct(source)
        require(not source.is_relative_to(root), "review must be independent")
        review = json.loads(source.read_text(encoding="utf-8-sig"))
        require(isinstance(review, dict), "invalid review")
    apply = args.command == "cleanup" and args.apply
    archive = args.command == "archive"
    failed = False
    with lock(root) if apply or archive else nullcontext():
        selector = getattr(args, "worktree", None)
        trees = [t for t in registered(root) if selector is None or t.name == selector]
        require(trees and (selector is None or len(trees) == 1), "missing or ambiguous worktree")
        plans = [inspect_tree(root, t, review) for t in trees]
        print(json.dumps({"counts": Counter(p["class"] for p in plans),
                          "eligible_bytes": sum(p["bytes"] for p in plans if p["class"] in ("A", "B")),
                          "peak_estimate": max(p.get("temporary", 0) for p in plans)}))
        for plan in sorted(plans, key=lambda p: p["class"]):
            print(json.dumps(plan), flush=True)
            try:
                if archive:
                    print(archive_tree(root, plan))
                elif apply and plan["class"] in ("A", "B"):
                    remove(root, plan, review)
                    print(json.dumps({"removed": plan["path"]}), flush=True)
                elif apply and selector:
                    failed = True
            except ERRORS as exc:
                print("Stopped for this worktree:", type(exc).__name__, file=sys.stderr)
                failed = True
    return int(failed)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except ERRORS as error:
        reason = str(error) if type(error) is ValueError else type(error).__name__
        sys.exit(f"Maintenance stopped ({reason})")
