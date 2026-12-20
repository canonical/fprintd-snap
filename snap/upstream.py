#!/usr/bin/env python3
"""Read module pins from the resolved upstream lockfile.

The build-snap.sh --upstream-lock-dir path copies the resolved lockfile
and patches into <project>/upstream/ before snapcraft runs.  Recipes use
this helper so source URLs, commits, patches and versions come from the
lockfile instead of being duplicated in the snapcraft.yaml.

Usage:
  upstream.py field <module> <field>
  upstream.py version <module>
  upstream.py checkout <module> <destination>
"""

import json
import os
import subprocess
import sys


def lock_path():
    project = os.environ.get("CRAFT_PROJECT_DIR", os.getcwd())
    path = os.path.join(project, "upstream", "gnome-build-meta.lock.json")
    if not os.path.isfile(path):
        sys.exit(
            "missing upstream lockfile %s (build with build-snap.sh "
            "--source-branch desktop/upstream-stable --upstream-lock-dir ...)"
            % path
        )
    return path


def load_module(name):
    path = lock_path()
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    try:
        return data["modules"][name], os.path.dirname(path)
    except KeyError:
        sys.exit("module %r not found in %s" % (name, path))


def git(dest, *args):
    subprocess.run(["git", "-C", dest, *args], check=True)


def cmd_field(name, field):
    module, _ = load_module(name)
    value = module.get(field)
    if value is None:
        sys.exit("module %r has no %r in lockfile" % (name, field))
    if isinstance(value, list):
        print("\n".join(value))
    else:
        print(value)


def cmd_version(name):
    module, _ = load_module(name)
    version = module.get("version") or module.get("tag")
    if not version:
        commit = module.get("commit") or ""
        version = "git" + commit[:7]
    print(version)


def cmd_checkout(name, dest):
    module, lockdir = load_module(name)
    repo = module.get("repo_url")
    commit = module.get("commit")
    ref = module.get("tag") or module.get("ref")
    if not repo or not (commit or ref):
        sys.exit("module %r has no repo_url/commit/ref in lockfile" % name)

    os.makedirs(dest, exist_ok=True)
    if not os.path.isdir(os.path.join(dest, ".git")):
        git(dest, "init", "-q")
    remotes = subprocess.run(
        ["git", "-C", dest, "remote"], check=True, capture_output=True, text=True
    ).stdout.split()
    if "origin" in remotes:
        git(dest, "remote", "set-url", "origin", repo)
    else:
        git(dest, "remote", "add", "origin", repo)

    fetched = False
    if commit:
        result = subprocess.run(
            ["git", "-C", dest, "fetch", "--quiet", "--depth", "1", "origin", commit]
        )
        fetched = result.returncode == 0
    if not fetched:
        if not ref:
            sys.exit("could not fetch %s from %s" % (commit, repo))
        git(dest, "fetch", "--quiet", "--depth", "1", "origin", ref)
    target = commit or "FETCH_HEAD"
    git(dest, "-c", "advice.detachedHead=false", "checkout", "--quiet", "--detach", target)

    if commit:
        head = subprocess.run(
            ["git", "-C", dest, "rev-parse", "HEAD"],
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()
        if head != commit:
            sys.exit("checked out %s, expected %s" % (head, commit))

    for patch in module.get("patches", []):
        patch_path = os.path.join(lockdir, patch)
        if not os.path.isfile(patch_path):
            sys.exit("missing lockfile patch %s" % patch_path)
        with open(patch_path, "rb") as f:
            subprocess.run(["patch", "-p1", "-d", dest], stdin=f, check=True)

    print("%s: %s @ %s" % (name, repo, commit or ref))


def main():
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    command = sys.argv[1]
    if command == "field" and len(sys.argv) == 4:
        cmd_field(sys.argv[2], sys.argv[3])
    elif command == "version" and len(sys.argv) == 3:
        cmd_version(sys.argv[2])
    elif command == "checkout" and len(sys.argv) == 4:
        cmd_checkout(sys.argv[2], sys.argv[3])
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
