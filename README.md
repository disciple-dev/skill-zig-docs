# zig-docs

An [opencode](https://opencode.ai) skill for looking up the correct Zig standard
library API for the version of Zig you are using.

It provides a **version-aware, searchable Markdown cache** of the std docs so
you can find what exists and its purpose without crawling the Zig library
source. Use it whenever you write, review, or debug Zig code and need to know
the real API (std.json parsing, std.http requests, std.Io / std.fs file I/O,
allocators, hash maps / array lists, std.math, std.mem, formats, crypto, time,
or any `std.*` name).

## Why

The official Zig std docs are a JavaScript/WASM single-page app that parses the
std source in the browser — hostile to agents. This skill instead renders the
std source (which ships bundled with the compiler) into plain per-module
Markdown, keyed by Zig version, and searches that cache.

## Requirements

- A `zig` compiler installed and on `PATH` (this gives the bundled std library
  and its version). First use fetches docs; afterwards the cache is local and
  needs no network. If the compiler does not bundle the std lib, `fetch_docs.py`
  falls back to downloading the latest Zig source release from GitHub.

## Contents

```
SKILL.md                The skill definition (name, description, workflow, rules)
scripts/
  fetch_docs.py         Build the Markdown cache from the local (or GitHub) std source
  cache_status.py       Report whether the cache is present and fresh for the installed zig
references/
  MODULES.md            How the cache is laid out and how to search it
evals/
  evals.json            Benchmark prompts used to evaluate the skill
```

## Install

Copy this skill into your opencode skills directory, e.g.:

```
~/.config/opencode/skills/zig-docs/
```

Then install a matching `zig` on your PATH.

## Usage

The skill's own workflow (see `SKILL.md`) is: check cache status, build the
cache if needed, search the cache, and pull exact signatures from the bundled
std source.

```bash
# 1. Check the cache (fresh for the installed zig version?)
python3 <skill-dir>/scripts/cache_status.py

# 2. Build the cache if stale/missing (idempotent)
python3 <skill-dir>/scripts/fetch_docs.py

# 3. Search the cache
grep -il "<keyword>" ~/.cache/zig-docs/*/*.md
```

## License

MIT
