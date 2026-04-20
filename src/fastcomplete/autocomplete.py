"""Drop-in replacement for argcomplete.autocomplete.

Three invocation modes:

1. Normal CLI run  — no-op (nanoseconds).
2. _FASTCOMPLETE_DUMP=1 — serialize the parser to a spec JSON and exit.
3. _ARGCOMPLETE=1 — delegate to argcomplete.autocomplete unchanged.
   (The fast path is handled by the Bash function + fastcomplete-shim
   *before* the CLI binary is ever invoked. If Bash does invoke us with
   _ARGCOMPLETE, something upstream bypassed the shim — fall back safely.)
"""

from __future__ import annotations

import argparse
import json
import os
import sys


def _cli_version(parser: argparse.ArgumentParser) -> str:
    prog = (parser.prog or "").split()[0]
    if not prog:
        return ""
    try:
        from importlib.metadata import PackageNotFoundError, version
        try:
            return version(prog)
        except PackageNotFoundError:
            return ""
    except ImportError:
        return ""


def autocomplete(parser: argparse.ArgumentParser, **argcomplete_kwargs) -> None:
    if os.environ.get("_FASTCOMPLETE_DUMP") == "1":
        from fastcomplete.extract import extract_spec
        spec = extract_spec(parser, cli_version=_cli_version(parser))
        out_path = os.environ.get("_FASTCOMPLETE_DUMP_OUT")
        if out_path:
            with open(out_path, "w") as f:
                json.dump(spec, f, separators=(",", ":"))
        else:
            json.dump(spec, sys.stdout, separators=(",", ":"))
        sys.exit(0)

    import argcomplete
    argcomplete.autocomplete(parser, **argcomplete_kwargs)
