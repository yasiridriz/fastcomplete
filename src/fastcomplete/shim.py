"""Tiny completer invoked by Bash. Imports only stdlib, stays under ~20ms.

Invocation (from the Bash completion function):

    fastcomplete-shim <spec-path> <comp-line> <comp-point>

Writes newline-separated completions to stdout. Exits 0 on success, 10 when
the shim can't answer statically (dynamic completer), non-zero on error —
caller falls back to argcomplete in both non-zero cases.
"""

from __future__ import annotations

import json
import os
import shlex
import sys
from typing import Any

EXIT_FALLBACK = 10


def _split_line(comp_line: str, comp_point: int) -> tuple[list[str], str]:
    """Return (words-before-cursor, current-word). Cursor-aware, not posix-perfect."""
    truncated = comp_line[:comp_point]
    try:
        tokens = shlex.split(truncated, posix=True)
    except ValueError:
        tokens = truncated.split()
    if truncated and not truncated[-1].isspace():
        prev = tokens[:-1]
        current = tokens[-1] if tokens else ""
    else:
        prev = tokens
        current = ""
    return prev, current


def _walk_to_node(spec_root: dict[str, Any], words: list[str]) -> tuple[dict[str, Any], list[str]]:
    """Follow subcommand tokens into the spec. Returns (node, remaining-positional-words)."""
    node = spec_root
    remaining: list[str] = []
    i = 0
    while i < len(words):
        word = words[i]
        if word.startswith("-"):
            opt = _find_option(node, word)
            if opt and opt["takes_value"]:
                i += 2
                continue
            i += 1
            continue
        subs = node.get("subcommands") or {}
        if word in subs:
            node = subs[word]
            i += 1
            continue
        remaining = words[i:]
        break
    return node, remaining


def _find_option(node: dict[str, Any], name: str) -> dict[str, Any] | None:
    for opt in node.get("options", []):
        if name in opt["names"]:
            return opt
    return None


def _complete(spec: dict[str, Any], comp_line: str, comp_point: int) -> list[str]:
    prev, current = _split_line(comp_line, comp_point)
    prog_prev = prev[1:] if prev else []

    node, _ = _walk_to_node(spec["root"], prog_prev)

    if prog_prev:
        last = prog_prev[-1]
        if last.startswith("-"):
            opt = _find_option(node, last)
            if opt and opt["takes_value"]:
                kind = opt["completer"]
                if kind == "static" and opt["choices"]:
                    return [c for c in opt["choices"] if c.startswith(current)]
                if kind in ("file", "directory"):
                    return _file_completions(current, dirs_only=(kind == "directory"))
                if kind == "dynamic":
                    sys.exit(EXIT_FALLBACK)

    if current.startswith("-"):
        names: list[str] = []
        for opt in node.get("options", []):
            names.extend(n for n in opt["names"] if n.startswith(current))
        return sorted(set(names))

    subs = list((node.get("subcommands") or {}).keys())
    matches = [s for s in subs if s.startswith(current)]
    if matches:
        return sorted(set(matches))

    for pos in node.get("positionals", []):
        kind = pos["completer"]
        if kind == "static" and pos["choices"]:
            return [c for c in pos["choices"] if c.startswith(current)]
        if kind in ("file", "directory"):
            return _file_completions(current, dirs_only=(kind == "directory"))
        if kind == "dynamic":
            sys.exit(EXIT_FALLBACK)

    return _file_completions(current)


def _file_completions(prefix: str, dirs_only: bool = False) -> list[str]:
    directory = os.path.dirname(prefix) or "."
    base = os.path.basename(prefix)
    try:
        entries = os.listdir(directory)
    except OSError:
        return []
    out: list[str] = []
    for e in entries:
        if not e.startswith(base):
            continue
        full = os.path.join(directory, e) if prefix and directory != "." else e
        if os.path.isdir(os.path.join(directory, e)):
            out.append(full + "/")
        elif not dirs_only:
            out.append(full)
    return sorted(out)


def main() -> int:
    if len(sys.argv) != 4:
        print("usage: fastcomplete-shim <spec> <comp-line> <comp-point>", file=sys.stderr)
        return 2
    spec_path, comp_line, comp_point_s = sys.argv[1], sys.argv[2], sys.argv[3]
    try:
        comp_point = int(comp_point_s)
    except ValueError:
        return 2
    try:
        with open(spec_path, "rb") as f:
            spec = json.load(f)
    except (OSError, json.JSONDecodeError):
        return 1

    from fastcomplete import SPEC_VERSION
    if spec.get("fastcomplete_spec_version") != SPEC_VERSION:
        return 1

    completions = _complete(spec, comp_line, comp_point)
    ifs = os.environ.get("_ARGCOMPLETE_IFS", "\n")
    sys.stdout.write(ifs.join(completions))
    return 0


if __name__ == "__main__":
    sys.exit(main())
