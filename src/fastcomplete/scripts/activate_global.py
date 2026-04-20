"""Install the fastcomplete global Bash/zsh completion hook.

Writes the hook file into a known location (brew/system or user home) and
appends a source line to ~/.bash_completion / ~/.zshenv so it's picked up
on shell start.

Usage:
    activate-global-python-fastcomplete [--user] [--dest PATH] [--yes]
    activate-global-python-fastcomplete --dest -   # print hook to stdout
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

import fastcomplete

__package__ = "fastcomplete.scripts"

BASH_SHELLCODE = """
# Begin added by fastcomplete
source "{activator}"
# End added by fastcomplete
"""

ZSH_SHELLCODE = """
# Begin added by fastcomplete
fpath=( {zsh_fpath} "${{fpath[@]}}" )
# End added by fastcomplete
"""


def _activator_dir() -> Path:
    return Path(fastcomplete.__file__).resolve().parent / "bash_completion.d"


def _activator_path() -> Path:
    return _activator_dir() / "_python-fastcomplete"


def _local_dir() -> str:
    try:
        return subprocess.check_output(["brew", "--prefix"]).decode().strip()
    except (FileNotFoundError, subprocess.CalledProcessError):
        return "/usr/local"


def _bash_system_dir() -> str:
    if "BASH_COMPLETION_COMPAT_DIR" in os.environ:
        return os.environ["BASH_COMPLETION_COMPAT_DIR"]
    if sys.platform == "darwin":
        return f"{_local_dir()}/etc/bash_completion.d"
    return "/etc/bash_completion.d"


def _zsh_system_dir() -> str:
    return f"{_local_dir()}/share/zsh/site-functions"


def _install_to(dest: str) -> None:
    activator = _activator_path()
    if dest == "-":
        sys.stdout.write(activator.read_text())
        return
    destdir = os.path.dirname(dest)
    if destdir and not os.path.exists(destdir):
        try:
            os.makedirs(destdir, exist_ok=True)
        except OSError as e:
            sys.exit(f"cannot create {destdir}: {e} (try sudo, or --user)")
    print(f"installing {activator} -> {dest}", file=sys.stderr)
    shutil.copy(activator, dest)


def _append(path: Path, shellcode: str, yes: bool) -> None:
    if path.exists() and shellcode in path.read_text():
        print(f"already present in {path}", file=sys.stderr)
        return
    if path.exists() and not yes:
        print(f"appending to {path}:", file=sys.stderr)
        for line in shellcode.splitlines():
            print(f"> {line}", file=sys.stderr)
        resp = input("OK to proceed? [y/N] ").strip().lower()
        if resp not in ("y", "yes"):
            print("skipped.", file=sys.stderr)
            return
    with path.open("a") as fh:
        fh.write(shellcode)
    print(f"appended to {path}", file=sys.stderr)


def _link_user_rcfiles(yes: bool) -> None:
    bash_user = Path(os.path.expanduser("~/.bash_completion"))
    _append(bash_user, BASH_SHELLCODE.format(activator=_activator_path()), yes)

    zdotdir = os.environ.get("ZDOTDIR", "~")
    zsh_rc = Path(os.path.expanduser(zdotdir)) / ".zshenv"
    _append(zsh_rc, ZSH_SHELLCODE.format(zsh_fpath=_activator_dir()), yes)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("-y", "--yes", action="store_true", help="skip confirmation prompts")
    p.add_argument("--dest", help='install destination, or "-" for stdout')
    p.add_argument("--user", action="store_true", help="install into user rcfiles")
    args = p.parse_args(argv)

    if args.dest:
        if args.dest != "-" and not os.path.exists(os.path.dirname(args.dest) or "."):
            p.error(f"destination dir does not exist: {args.dest}")
        _install_to(args.dest)
    elif sys.prefix != sys.base_prefix:
        print("fastcomplete is installed in a virtual environment — defaulting to user install.", file=sys.stderr)
        _link_user_rcfiles(args.yes)
    elif args.user:
        _link_user_rcfiles(args.yes)
    else:
        print("defaulting to system-wide installation.", file=sys.stderr)
        _install_to(f"{_bash_system_dir()}/python-fastcomplete")
        _install_to(f"{_zsh_system_dir()}/_python-fastcomplete")

    if args.dest is None:
        print("restart your shell (or `exec bash`) to activate.", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
