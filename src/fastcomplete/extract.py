"""Walk an argparse.ArgumentParser and emit a static completion spec."""

from __future__ import annotations

import argparse
from typing import Any


def _action_completer_kind(action: argparse.Action) -> str:
    """Classify the completer attached to an action.

    Returns one of: "static" (choices or flag-only), "file", "directory",
    "dynamic" (custom callable — must fall back to argcomplete).
    """
    completer = getattr(action, "completer", None)
    if completer is None:
        if action.choices:
            return "static"
        if action.nargs == 0 or isinstance(
            action, (argparse._StoreTrueAction, argparse._StoreFalseAction, argparse._CountAction, argparse._HelpAction, argparse._VersionAction)
        ):
            return "static"
        return "file"
    name = getattr(completer, "__name__", "") or completer.__class__.__name__
    lowered = name.lower()
    if "file" in lowered:
        return "file"
    if "dir" in lowered:
        return "directory"
    return "dynamic"


def _takes_value(action: argparse.Action) -> bool:
    if isinstance(
        action,
        (
            argparse._StoreTrueAction,
            argparse._StoreFalseAction,
            argparse._CountAction,
            argparse._HelpAction,
            argparse._VersionAction,
        ),
    ):
        return False
    return action.nargs != 0


def _extract_parser(parser: argparse.ArgumentParser) -> dict[str, Any]:
    options: list[dict[str, Any]] = []
    positionals: list[dict[str, Any]] = []
    subcommands: dict[str, dict[str, Any]] = {}

    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            for name, subparser in action.choices.items():
                subcommands[name] = _extract_parser(subparser)
                for alias, target in action.choices.items():
                    if target is subparser and alias != name:
                        subcommands[alias] = subcommands[name]
            continue

        if action.option_strings:
            options.append(
                {
                    "names": list(action.option_strings),
                    "takes_value": _takes_value(action),
                    "choices": list(action.choices) if action.choices else None,
                    "completer": _action_completer_kind(action),
                    "help": action.help or "",
                }
            )
        else:
            positionals.append(
                {
                    "name": action.dest,
                    "choices": list(action.choices) if action.choices else None,
                    "completer": _action_completer_kind(action),
                    "nargs": action.nargs,
                }
            )

    return {
        "options": options,
        "positionals": positionals,
        "subcommands": subcommands,
    }


def extract_spec(parser: argparse.ArgumentParser, cli_version: str = "") -> dict[str, Any]:
    """Build a JSON-serializable completion spec from an argparse parser."""
    from fastcomplete import SPEC_VERSION

    root = _extract_parser(parser)
    return {
        "fastcomplete_spec_version": SPEC_VERSION,
        "cli_version": cli_version,
        "prog": parser.prog,
        "root": root,
    }
