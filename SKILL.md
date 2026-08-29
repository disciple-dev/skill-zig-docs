---
name: zig-docs
description: >-
  Look up the correct Zig standard library API for the version of Zig you are
  using. Provides a version-aware, searchable Markdown cache of the std docs so
  you can find what exists and its purpose without crawling the Zig library
  source. Use whenever you write, review, or debug Zig code and need to know
  the real API — std.json parsing, std.http requests, std.Io / std.fs file I/O,
  allocators, hash maps / array lists, std.math, std.mem, formats, crypto, time,
  or any std.* name. Also use when uncertain whether an API changed between Zig
  versions, when an example you recall no longer compiles, or when the user
  asks what the current Zig standard library provides for a task. Fetch and
  cache the docs once per Zig version, then search the cache for the rest of
  the session.
license: MIT
compatibility: Requires the zig compiler installed and on PATH (gives the bundled standard library and version). First use fetches docs; afterwards the cache is local and needs no network.
metadata:
  author: aaron
  version: "0.1"
---

# zig-docs — version-aware Zig standard library lookups

## What this skill is for

When a Zig program must use part of the standard library (`std.*`), the exact
API depends heavily on the Zig version. The standard library changes a lot
between releases — e.g. 0.16 moved I/O to `std.Io`, rewrote the file and
networking model, and reassigned several names. Guessing from memory or from
older examples produces code that does not compile.

The official std docs are a JavaScript/WASM single-page app that is hostile to
agents, so this skill builds a **plain Markdown cache** from the bundled std
source, keyed by Zig version, and searches that cache. The cache tells you what
exists and roughly what it does; the bundled std source (always on disk with
the compiler) gives you the exact signatures.

## Workflow

### 1. Check the cache

Ask whether the cache is present and fresh for the *installed* Zig version:

```bash
python3 <skill-dir>/scripts/cache_status.py
```

You will get JSON like `{"status":"fresh","version":"0.16.0","cache_dir":"..."}`
or `{"status":"stale",...}` / `{"status":"no-zig",...}`.

Cache status is per Zig version. `fresh` means the cache matches the installed
compiler and is trustworthy. `stale` or `no-zig` means you must build (or
repair) the cache before relying on it.

### 2. Build the cache if needed

If the cache is stale, missing, or you were told to refresh, fetch and render
it. This downloads nothing if the standard library is bundled with the local
compiler (the common case — offline); it falls back to fetching the latest Zig
source release from GitHub only when the compiler does not bundle the std lib.

```bash
python3 <skill-dir>/scripts/fetch_docs.py
```

On success it prints the cache directory, e.g.
`~/.cache/zig-docs/0.16.0`. Building the cache is idempotent: if a complete
cache exists for the current version it is reused, even across sessions.

> Why "fresh until the next change": the cache is keyed by `zig version`. The
> next time the installed Zig version changes, `cache_status.py` reports stale
> and a re-fetch produces a cache for the new version. You should generally not
> hand-edit the generated Markdown; regenerate instead.

### 3. Search the cache

With a fresh cache, look up the API the task needs. Start with the module index
unless you already know the module:

```bash
grep -il "<keyword>" <cache-dir>/*.md     # find which module(s) match
```

Then open the relevant module file. Each `<module>.md` has (as applicable)
**Module overview**, **Sub-modules**, and **Declarations** sections. Read the
overview to pick the right entry point, then read the specific declaration you
need.

### 4. Get exact signatures from the source

The cache captures names and doc comments, but for the precise signature of a
function or the fields of a struct, look at the bundled std source, which the
cache indexes. Get its path from `zig env`:

```bash
STD=$(zig env 2>/dev/null | grep -oP '\.std_dir\s*=\s*"\K[^"]+')
grep -n "pub fn parseFromSlice" "$STD/json/static.zig"
```

The module file's **Source** line or its **Sub-modules** entries tell you which
file to open when the declaration is in a deeper file.

## Rules of thumb

- **Always verify against the installed version.** If the user is on 0.15 but
  you remember 0.16's API, that is a red flag — cache and source reflect the
  installed compiler.
- **Prefer cache + source over memory.** If you are pulled toward an older API
  name (e.g. `std.fs.File`, `std.io`), check the cache for the current module
  layout first (0.16 uses `std.Io`).
- **Re-exports are common.** Modules like `json` and `Io` re-export many names
  from sub-files. The **Sub-modules** section lists them with source paths —
  follow those pointers rather than assuming they are defined inline.

## Common tasks, quick pointers

- **Read/write files & directories** — `std.fs` (and in 0.16, `std.Io.File` /
  `std.Io.Dir`). Overview in `fs.md` / `Io.md`.
- **JSON** — `json.md`: `parseFromSlice`, `parseFromValue`, `stringify`,
  `Value`, `ObjectMap`.
- **HTTP** — `http.md`: `http.Client`, request building, error sets.
- **Hash maps / array lists** — `hash_map.md`, `array_list.md`:
  `HashMap`, `StringHashMap`, `ArrayList`, unmanaged/managed variants.
- **Helpful utilities** — `mem.md`, `meta.md`, `fmt.md`, `math.md`, `time.md`.

## Edge cases

- **Modules with few documented top-level decls** (e.g. `Io`, many `*-map`
  types) mostly re-export from sub-files. Read the **Sub-modules** section and
  open the referenced source for signatures.
- **Multiple Zig versions on one machine:** `zig env` reflects the active
  `zig`. If the project pins a version (e.g. via `build.zig.zon` or a version
  manager), match the cache to the compiler actually used to build it.
- **No `zig` on PATH:** the cache cannot be refreshed from the local compiler.
  Depending on the task, either install Zig matching the project, or fall back
  to fetching the latest release via `fetch_docs.py --std-dir` with downloaded
  source. Flag the version mismatch explicitly in your answer if you cannot
  confirm the exact compiler version.
