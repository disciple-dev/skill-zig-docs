# Using the zig-docs cache

This reference explains how the standard-library documentation cache is laid
out and the recommended way to search it. Read it if you are unsure how to
find an API, or want to know what the cache contains.

## Where the cache lives

The cache is written outside the skill, keyed by Zig version:

```
<cache-dir>/<version>/
├── INDEX.md               # all modules, one line each (start here)
├── <module>.md            # one file per public std.* module
└── version.txt            # the Zig version the cache was built for
```

`<cache-dir>` defaults to `~/.cache/zig-docs` but can be overridden with the
`ZIG_DOCS_CACHE` environment variable or `--cache-dir`.

## What each module file contains

Every `<module>.md` has up to four sections:

- **Module overview** — the module's `//!` header doc (what the module is for).
- **Sub-modules** — types/namespaces the module re-exports from deeper files
  (e.g. `std.json.Scanner` lives in `lib/std/json/Scanner.zig`). Each entry
  gives a source path to look at.
- **Declarations** — top-level items with `///` doc comments: name, the doc,
  and in many cases a signature.
- **Source** — the std file the module came from.

## Recommended lookup strategy

1. **Identify the module.** JSON -> `json`, files/formats -> `fs`, http ->
   `http`, general collections -> `hash_map`/`array_list`, I/O (networking,
   files, processes, async, concurrency) in modern Zig -> `Io`.

2. **Open the module file** (`~/.cache/zig-docs/<version>/<module>.md`), or
   `grep -il <keyword>` the whole cache dir when unsure which module matches:
   ```bash
   grep -ril "parseFromSlice" ~/.cache/zig-docs/*/
   ```

3. **If you need a full signature or a sub-module's contents**, remember the
   real std source is always available locally at the path `zig env` reports as
   `std_dir` (typically `/usr/lib/zig/std` or the compiler install's `lib/std`).
   Use it directly:
   ```bash
   STD=$(zig env 2>/dev/null | grep -oP '\.std_dir\s*=\s*"\K[^"]+')
   grep -n "pub fn parseFromSlice" "$STD/json/static.zig"
   ```
   The cache tells you *what exists and what it's for*; the source gives the
   exact signature. This keeps the cache small and the answers accurate.

## Versioning ("fresh until the next change")

The cache is keyed by `zig version`. The std lib API frequently changes
between releases, so a cache for a different version than the installed
compiler is not trustworthy. When the installed version changes, run
`fetch_docs.py` again to build the matching cache. `cache_status.py` reports
`fresh` (current version cached) or `stale`.
