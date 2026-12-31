#!/usr/bin/env python3
"""List possible gaps in a Mac setup. Only explicit decisions write local state."""

import argparse
import fcntl
from functools import lru_cache
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tempfile


HOME = Path.home()
BREWFILE = Path(__file__).resolve().parents[1] / "Brewfile"
STATE = HOME / ".local/state/dotfiles-doctor/decisions.json"
ACTIONS = ("git", "backup", "ignore")
SUPPORT = Path("Library/Application Support")
# Login, open sessions, logs and updater state stay on the Mac. The curated
# model catalogue lives separately in .config/colab-llm and is covered by restic.
COLAB_LOCAL = {"colab.log", "history", "sessions.json", "sessions.json.lock",
               "settings.json", "settings.json.lock"}
SETTINGS = re.compile(r"(?:config|settings|settings_store|preferences|keybindings)\.(?:jsonc?|toml|ya?ml|ini|db|plist)$", re.I)


def lines(*args):
    env = dict(os.environ, HOMEBREW_NO_AUTO_UPDATE="1", HOMEBREW_NO_ANALYTICS="1")
    return subprocess.check_output(args, text=True, env=env).splitlines()


def app_key(name):
    return re.sub(r"[\W_]", "", name.removesuffix(".app").casefold())


def brew_packages(kind):
    flags = ["--installed-on-request"] if kind == "formula" else []
    installed = lines("brew", "list", f"--{kind}", *flags)
    declared = lines("brew", "bundle", "list", f"--{kind}", f"--file={BREWFILE}")
    return ({name.rsplit("/", 1)[-1] for name in installed},
            {name.rsplit("/", 1)[-1] for name in declared})


@lru_cache(maxsize=1)
def managed_paths():
    return {Path(p) for p in lines("chezmoi", "managed", "--include=files,symlinks,externals",
                                   "--path-style=relative")}


def applications(installed, declared):
    # Caskroom also lists bundles whose names differ from the cask token.
    known = {app_key(name) for name in installed | declared}
    if installed:
        room, = lines("brew", "--caskroom")
        known.update(app_key(p.name) for p in Path(room).glob("*/*/*.app"))
    for root in (Path("/Applications"), HOME / "Applications"):
        for bundle in root.glob("*.app"):
            if bundle.name == "Safari.app" or app_key(bundle.name) in known:
                continue
            # This bundle is built on the Mac from sources installed by chezmoi.
            if bundle == HOME / "Applications/T3Cursor.app" and {
                SUPPORT / "T3Cursor/T3Cursor.swift", SUPPORT / "T3Cursor/manage.sh", Path(".local/bin/t3cursor")
            } <= managed_paths():
                continue
            location = f"~/{bundle.relative_to(HOME)}" if bundle.is_relative_to(HOME) else str(bundle)
            yield f"app:{location}", "git"


def configs(saved, errors):
    # Compare one directory at a time. Never read or copy application settings.
    git_paths = managed_paths()
    backup_paths = {Path(p).relative_to(HOME) for p in lines(HOME / ".local/bin/backup-mac", "paths")}
    for folder in (Path(".config"), SUPPORT):
        try:
            children = list((HOME / folder).iterdir())
        except FileNotFoundError:
            continue
        except OSError as error:
            errors.append(error)
            continue
        for child in children:
            relative = folder / child.name
            key = f"config:{relative}"
            if relative in (Path(".config/chezmoi"), Path(".config/secrets")):
                continue
            try:
                if child.name.startswith(".") or child.is_symlink() or not child.is_dir():
                    continue
                # A decision stays pending if only the other destination covers this folder.
                if saved.get(key) != "backup":
                    if (child / ".git").exists() or any(p.is_relative_to(relative) for p in git_paths):
                        continue
                if saved.get(key) != "git":
                    if any(p.is_relative_to(relative) and (HOME / p).exists() for p in backup_paths):
                        continue
                if folder == SUPPORT:
                    if not any(SETTINGS.fullmatch(p.name) for p in child.iterdir()):
                        continue
                elif key not in saved:
                    names = {p.name for p in child.iterdir() if p.name != ".DS_Store"}
                    if not names or (child.name == "colab-cli" and names <= COLAB_LOCAL):
                        continue
            except OSError as error:
                errors.append(error)
                continue
            local = child.name in ("rclone", "configstore") or ".bak" in child.name
            yield key, "ignore" if local else "backup"


def scan(category, saved, errors):
    if category in ("all", "brew"):
        installed, declared = brew_packages("formula")
        for token in installed - declared:
            yield f"brew:{token}", "git"
    if category in ("all", "cask", "app"):
        installed, declared = brew_packages("cask")
        if category != "app":
            for token in installed - declared:
                yield f"cask:{token}", "git"
        if category != "cask":
            yield from applications(installed, declared)
    if category in ("all", "config"):
        yield from configs(saved, errors)


def decisions():
    if STATE.is_symlink() or STATE.parent.is_symlink():
        raise ValueError("refusing a linked decisions file or directory")
    if not STATE.exists():
        return {}
    saved = json.loads(STATE.read_text(encoding="utf-8"))
    if not isinstance(saved, dict) or any(v not in ACTIONS for v in saved.values()):
        raise ValueError(f"invalid decisions in {STATE}")
    return saved


def update_decisions(ids, action):
    # Other sessions may have saved choices while Homebrew was running.
    STATE.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    fd = os.open(STATE.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        saved = decisions()
        for key in ids:
            if action is None:
                saved.pop(key, None)
            else:
                saved[key] = action
        save(saved)
    finally:
        os.close(fd)


def save(saved):
    with tempfile.NamedTemporaryFile(mode="w", dir=STATE.parent, delete=False, encoding="utf-8") as f:
        try:
            json.dump(saved, f, sort_keys=True, indent=2, ensure_ascii=False)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
            os.replace(f.name, STATE)
        finally:
            Path(f.name).unlink(missing_ok=True)


def show(items):
    for key, action in sorted(items.items()):
        print(f"  {action:6}  {shlex.quote(key)}")


def main():
    parser = argparse.ArgumentParser(prog="dotfiles-doctor", description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--review", nargs="?", const="all", choices=("all", "brew", "cask", "app", "config"),
                       help="show suggestions and pending decisions, optionally by category")
    group.add_argument("--decisions", action="store_true", help="list saved decisions")
    group.add_argument("--remember", choices=ACTIONS, help="record a decision locally for the given IDs")
    group.add_argument("--forget", action="store_true", help="clear decisions for the given IDs")
    parser.add_argument("ids", nargs="*")
    args = parser.parse_args()
    if bool(args.ids) != bool(args.remember or args.forget):
        parser.error("only --remember and --forget take IDs, and require at least one")

    saved = decisions()
    if args.decisions:
        show(saved)
        return
    errors = []
    if args.ids:
        ids = set(args.ids)
        categories = {key.partition(":")[0] for key in ids}
        if args.remember == "backup" and categories != {"config"}:
            parser.error("backup applies to config: IDs only")
        known = saved if args.forget else {k for c in categories for k, _ in scan(c, saved, errors)}
        unknown = ids.difference(known)
        if unknown and errors:
            parser.error(f"cannot verify IDs: {errors[0]}")
        if unknown:
            parser.error(f"unknown IDs: {sorted(unknown)!r}")
        update_decisions(ids, args.remember)
        print(f"Updated {len(ids)} local decisions. No files added to Git or backups.")
        return

    items = dict(scan(args.review or "all", saved, errors))
    new = {k: v for k, v in items.items() if k not in saved}
    pending = {k: saved[k] for k in items if k in saved and saved[k] != "ignore"}
    hint = "" if args.review else " (dotfiles-doctor --review)"
    print(f"  Setup review: {len(new)} new, {len(pending)} pending{hint}")
    if args.review:
        if new:
            print("Suggested actions:")
            show(new)
        if pending:
            print("Already decided, still missing from the setup:")
            show(pending)
    if errors:
        if args.review:
            for error in errors:
                print(f"  Skipped: {error}", file=sys.stderr)
        sys.exit(f"dotfiles-doctor: incomplete review ({len(errors)} filesystem errors)")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        sys.exit(f"dotfiles-doctor: {error}")
