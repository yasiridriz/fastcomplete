"""DEPRECATED — kept for reference only.

Superseded by the global dispatcher installed via
    activate-global-python-fastcomplete

This module used to handle per-CLI setup:
    fastcomplete install <cli> [--write]    # build spec, write Bash hook
    fastcomplete cache-path <cli>           # print spec path

The global dispatcher (see bash_completion.d/_python-fastcomplete) replaces
all of this: one activation covers every argcomplete-enabled CLI on PATH,
no per-CLI bookkeeping. The code below still works if invoked directly
(`python -m fastcomplete.cli ...`), but it is no longer wired as a console
script and will be removed in a future version.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import warnings
from pathlib import Path


def _cache_dir() -> Path:
    base = os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache")
    d = Path(base) / "fastcomplete"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _spec_path(cli: str) -> Path:
    return _cache_dir() / f"{cli}.json"


def _stamp_path(cli: str) -> Path:
    return _cache_dir() / f"{cli}.stamp"


def _resolve_cli(cli: str) -> Path | None:
    found = shutil.which(cli)
    if not found:
        return None
    return Path(os.path.realpath(found))


def _build_spec(cli: str) -> int:
    real = _resolve_cli(cli)
    if real is None:
        print(f"error: '{cli}' not on PATH", file=sys.stderr)
        return 1

    spec = _spec_path(cli)
    stamp = _stamp_path(cli)
    tmp = spec.with_suffix(".json.tmp")

    env = {**os.environ, "_FASTCOMPLETE_DUMP": "1", "_FASTCOMPLETE_DUMP_OUT": str(tmp)}
    result = subprocess.run([cli], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    if result.returncode != 0:
        print(f"error: '{cli}' failed to dump spec (exit {result.returncode})", file=sys.stderr)
        if result.stderr:
            sys.stderr.write(result.stderr.decode(errors="replace"))
        return result.returncode

    os.replace(tmp, spec)
    stamp.write_text(str(int(real.stat().st_mtime)))
    print(f"built spec: {spec}", file=sys.stderr)
    return 0


def _bash_snippet(cli: str) -> str:
    spec = _spec_path(cli)
    stamp = _stamp_path(cli)
    shim_path = shutil.which("fastcomplete-shim")
    shim = os.path.abspath(shim_path) if shim_path else "fastcomplete-shim"
    return f"""
# fastcomplete hook for {cli}
_fastcomplete_{cli}() {{
    local spec="{spec}"
    local stamp="{stamp}"
    local cli_bin="{cli}"
    local shim="{shim}"

    local real cur_mtime cached_mtime=""
    real=$(command -v "$cli_bin" 2>/dev/null)
    [[ -n "$real" && -L "$real" ]] && real=$(readlink "$real")
    cur_mtime=$(stat -f %m "$real" 2>/dev/null || stat -c %Y "$real" 2>/dev/null)
    [[ -f "$stamp" ]] && cached_mtime=$(<"$stamp")

    if [[ ! -f "$spec" || "$cur_mtime" != "$cached_mtime" ]]; then
        ( _FASTCOMPLETE_DUMP=1 _FASTCOMPLETE_DUMP_OUT="$spec.tmp" "$cli_bin" \\
            && mv "$spec.tmp" "$spec" \\
            && printf "%s" "$cur_mtime" > "$stamp" ) 2>/dev/null &
        _fastcomplete_slow_path_{cli}
        return
    fi

    local out
    out=$("$shim" "$spec" "$COMP_LINE" "$COMP_POINT" 2>/dev/null)
    local rc=$?
    if [[ $rc -eq 0 ]]; then
        local IFS=$'\\n'
        COMPREPLY=( $out )
        return
    fi
    _fastcomplete_slow_path_{cli}
}}

_fastcomplete_slow_path_{cli}() {{
    local IFS=$'\\013'
    local out
    out=$(_ARGCOMPLETE=1 \\
        _ARGCOMPLETE_IFS="$IFS" \\
        COMP_LINE="$COMP_LINE" \\
        COMP_POINT="$COMP_POINT" \\
        COMP_TYPE="$COMP_TYPE" \\
        "{cli}" 8>&1 9>&2 1>/dev/null 2>/dev/null)
    local old_ifs="$IFS"
    IFS=$'\\013'
    COMPREPLY=( $out )
    IFS="$old_ifs"
}}

complete -o default -o bashdefault -F _fastcomplete_{cli} {cli}
# end fastcomplete hook for {cli}
""".lstrip()


def _install(cli: str, write: bool) -> int:
    warnings.warn(
        "`fastcomplete install` is deprecated. Use "
        "`activate-global-python-fastcomplete --user` instead — one command "
        "covers every argcomplete-enabled CLI on PATH.",
        DeprecationWarning,
        stacklevel=2,
    )

    if not shutil.which(cli):
        print(f"error: '{cli}' not on PATH — symlink it first", file=sys.stderr)
        return 1

    rc = _build_spec(cli)
    if rc != 0:
        return rc

    snippet = _bash_snippet(cli)

    if not write:
        sys.stdout.write(snippet)
        return 0

    bashrc = Path(os.path.expanduser("~/.bashrc"))
    marker_start = f"# fastcomplete hook for {cli}"
    existing = bashrc.read_text() if bashrc.exists() else ""
    if marker_start in existing:
        print(f"hook already present in {bashrc}", file=sys.stderr)
        return 0
    with bashrc.open("a") as f:
        f.write("\n" + snippet + "\n")
    print(f"appended hook to {bashrc}", file=sys.stderr)
    print(f"reload with:  exec bash", file=sys.stderr)
    return 0


def main(argv: list[str] | None = None) -> int:
    print(
        "warning: `fastcomplete` CLI is deprecated; prefer "
        "`activate-global-python-fastcomplete`.",
        file=sys.stderr,
    )

    p = argparse.ArgumentParser(prog="fastcomplete")
    sub = p.add_subparsers(dest="command", required=True)

    p_install = sub.add_parser("install", help="[DEPRECATED] Build spec cache + install per-CLI Bash hook")
    p_install.add_argument("cli")
    p_install.add_argument("--write", action="store_true", help="Append hook to ~/.bashrc")

    p_path = sub.add_parser("cache-path", help="Print spec cache path for a CLI")
    p_path.add_argument("cli")

    p_build = sub.add_parser("build", help="Force-rebuild the spec cache for a CLI")
    p_build.add_argument("cli")

    args = p.parse_args(argv)
    if args.command == "install":
        return _install(args.cli, args.write)
    if args.command == "cache-path":
        print(_spec_path(args.cli))
        return 0
    if args.command == "build":
        return _build_spec(args.cli)
    return 2


if __name__ == "__main__":
    sys.exit(main())
