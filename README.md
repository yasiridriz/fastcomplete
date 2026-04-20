# NICE-2583 — fastcomplete

**Responsive Bash autocomplete for argparse/argcomplete Python CLIs.**

A working prototype lives at [github.com/yasiridriz/fastcomplete](https://github.com/yasiridriz/fastcomplete). 

Clone, `pip install -e .`, run `activate-global-python-fastcomplete --user`, and every argcomplete-enabled CLI on `$PATH` picks up the fast path automatically on next shell start.

> **Shell support.** This design and the prototype target **Bash (≥ 4.0)** only. Zsh support would reuse the same spec + shim but needs a different dispatcher (`compdef` / `_arguments` conventions). Fish, Nushell, etc. are out of scope for v1.

---

## The ask

- A Python package CLI maintainers can adopt to make `<TAB>` completion responsive for argparse + argcomplete CLIs.
- Assume end users install via `pip install mycli`. One extra command on first-time setup is acceptable. Updates after `pip install -U mycli` must be automatic — no manual re-run.
- Completion must not break after the CLI is upgraded.
- Low integration cost for maintainers.
- Target audience: CLI developers.

## Why argcomplete is slow

On every `<TAB>`, Bash spawns the CLI binary. Python starts, runs `import …` at the top of the script, builds the `ArgumentParser`, *then* calls `argcomplete.autocomplete(parser)` which detects `_ARGCOMPLETE=1` and short-circuits. The import cost has already been paid.

A realistic SDK-backed CLI (boto3, google-cloud, k8s client, numpy/pandas) sits in the **350–500 ms range per keystroke** on a modern laptop. 100 ms is the human perception threshold for interactive latency; anything above that feels broken.

## Idea

Answer completions from a cached static spec instead of importing the CLI. The spec is a small JSON file capturing the parser's grammar (subcommands, options, choices, completer kinds). A stdlib-only shim reads it and emits completions. The CLI is only imported when the cache is stale (upgrade) or when the current argument has a *dynamic* completer the shim can't evaluate statically.

## Architecture

```
User presses TAB
       │
       ▼
Global Bash dispatcher (installed once, covers every PYTHON_ARGCOMPLETE_OK CLI)
       │
       ▼
mtime(cli binary) == stamp?  ──NO──▶  background spec rebuild + argcomplete fallback
       │                              (slow once per upgrade)
      YES
       │
       ▼
fastcomplete-shim <spec.json> <COMP_LINE> <COMP_POINT>
       │
       ├── subcommand / --flag / static choice  ──▶  answer from spec        (fast)
       ├── file / directory arg                 ──▶  os.listdir              (fast)
       └── dynamic completer                    ──▶  exit 10 → argcomplete   (slow, rare)
       │
       ▼
COMPREPLY populated
```

Three cooperating pieces:

- **`fastcomplete.autocomplete(parser)`** — drop-in replacement for `argcomplete.autocomplete`. On a normal CLI run it's a no-op. Under `_FASTCOMPLETE_DUMP=1` it serializes the parser to JSON and exits. Otherwise it delegates to argcomplete (safety net).
- **`fastcomplete-shim`** — stdlib-only script. Reads the spec JSON, walks it by the words already on the command line, and prints completions. Exit 10 means "I can't answer this statically — fall back to argcomplete."
- **`activate-global-python-fastcomplete`** — installs a single Bash/zsh completion dispatcher that fires for *any* `PYTHON_ARGCOMPLETE_OK` script on `$PATH`. Modeled on argcomplete's own `activate-global-python-argcomplete`.

## How upgrades stay correct

The Bash dispatcher stats the CLI binary's mtime and compares it against a stamp file written when the spec was last built. `pip install -U mycli` changes the script's mtime; the next `<TAB>` sees the mismatch, kicks off a background rebuild, and falls back to argcomplete for that single keystroke. Every subsequent keystroke reads the new spec.

No `--version` probe, no `importlib.metadata` call, no Python startup on the freshness check — just one `stat`.

## Maintainer adoption cost

```python
# before
import argcomplete
argcomplete.autocomplete(parser)

# after
import fastcomplete
fastcomplete.autocomplete(parser)
```

One import, one function-call rename. The `# PYTHON_ARGCOMPLETE_OK` marker stays. Existing argcomplete tests keep passing — the slow path still goes through argcomplete unchanged. Runtime overhead on real CLI invocations is one `os.environ.get` call.

## End-user experience

Once per machine:

```bash
activate-global-python-fastcomplete --user
```

After that, `pip install mycli` and `pip install -U mycli` are the only commands needed. The first `<TAB>` after an upgrade is slow (one-time background rebuild). Every other keystroke is fast.

## Failure modes — all degrade to vanilla argcomplete

- Spec missing → background rebuild + slow path for this keystroke.
- Spec corrupted or schema-version mismatch → rebuild + slow path.
- Shim crashes → dispatcher catches non-zero exit, falls back.
- Dynamic completer on the current argument → shim exits 10, falls back.
- CLI isn't fastcomplete-enabled (just argcomplete) → spec build produces no JSON, stays on argcomplete path forever.

The user can never end up *worse* than today.

## Benchmarks

Measured end-to-end through the global Bash dispatcher on a demo CLI (`heavycli.py`) that imports `numpy`, `pandas`, `boto3`, `google-cloud-storage`, `kubernetes`, `requests` at module top — a realistic stack for an internal production CLI. 20 runs per scenario, warm disk cache, Apple Silicon laptop.

| Scenario                        | Before (argcomplete) p50 / p95 | After (fastcomplete) p50 / p95 | Speedup |
| ------------------------------- | -----------------------------: | -----------------------------: | ------: |
| `heavycli --<TAB>`              |          360.3 ms / 394.1 ms   |            42.2 ms / 43.3 ms   |   8.5×  |
| `heavycli deploy --<TAB>`       |          359.2 ms / 372.6 ms   |            42.1 ms / 43.3 ms   |   8.5×  |
| `heavycli deploy --env <TAB>`   |          378.1 ms / 406.8 ms   |            42.1 ms / 45.1 ms   |   9.0×  |

The `after` path is **under the 100 ms perception threshold** in every scenario.

Roughly 30 ms of the `after` number is Python interpreter startup for the shim itself. The remaining overhead (~10 ms) is the mtime check + head+grep magic-string detection + JSON parse. Rewriting the shim in a compiled language would trim this further but isn't necessary to clear the perception threshold.

## Prior art

- **argcomplete** — this package's foundation. We layer on top and fall back to it.
- **shtab** — closest existing solution. Generates static shell-completion scripts from an argparse tree. Requires the maintainer to run a codegen step in their release pipeline. fastcomplete differs by building the spec lazily and keying on the installed binary's mtime, so upgrade-correctness is automatic without wiring anything into CI.
- **click-complete**, **fish/zsh native completion** — same mental model (static spec), different ecosystems.

## Out of scope

- Automated install of the Bash hook itself (ticket allows one manual setup command; we use it).
- Shells other than Bash. Zsh/Fish/Nushell would reuse the spec + shim but need their own dispatcher; deferred to a later version.
- Publishing/distribution process of the `fastcomplete` package itself.

## Open decisions (for v1.0)

- **Cache location.** Currently `$XDG_CACHE_HOME/fastcomplete/` (or `~/.cache/fastcomplete/`). Alternative: the installed package's `dist-info` dir so `pip uninstall` cleans up. Current choice is simpler, cross-platform, and avoids writing into site-packages.
- **Dynamic-completer surface.** The spec records three completer kinds (`static`, `file`, `dynamic`). Extending the static-resolvable set (e.g. hostnames from a config, remote URLs from a known env var) would reduce fallback frequency but widens the spec schema. Starting minimal.

## Repo layout

```
fastcomplete/
├── pyproject.toml
└── src/fastcomplete/
    ├── __init__.py
    ├── autocomplete.py              # drop-in autocomplete() wrapper
    ├── extract.py                   # parser → JSON spec
    ├── shim.py                      # stdlib-only completer (fastcomplete-shim)
    ├── cli.py                       # deprecated per-CLI install, kept for reference
    ├── scripts/
    │   └── activate_global.py       # activate-global-python-fastcomplete
    └── bash_completion.d/
        └── _python-fastcomplete     # global Bash dispatcher
```

Prototype: [github.com/yasiridriz/fastcomplete](https://github.com/yasiridriz/fastcomplete) — Bash-only, working end to end on the `heavycli` demo in the repo.
