# Using the zig-docs cache

This reference explains how the standard-library documentation cache is laid
out and the recommended way to search it. Read it if you are unsure how to
find an API, or want to know what the cache contains.

## Where the cache lives

The cache is written outside the skill, keyed by Zig version:

```
<cache-dir>/<version>/
├── INDEX.md               # list of every page
├── std.md                 # names declared directly on std (std.ArrayList, ...)
├── <module>.md            # one page per public std.* module
├── <module>.<name>.md     # one page per public file inside it (http.Client.md)
├── version.txt            # the Zig version the cache was built for
└── format.txt             # cache layout version, used to detect old caches
```

`<cache-dir>` defaults to `~/.cache/zig-docs` but can be overridden with the
`ZIG_DOCS_CACHE` environment variable or `--cache-dir`.

## What each page contains

- **Source** — the std file the page came from.
- **Overview** — the file's `//!` header doc, if it has one.
- **Declarations** — every public declaration, documented or not. Each has a
  `### ` heading with its full name, its doc comment, and its signature. Types,
  and functions that return a type, are followed by their fields and public
  members (`std.array_list.Aligned.append`).

A re-exported declaration shows the alias and then the real definition, with a
**Defined in** line. A re-export of a whole file links to that file's page. A
page reachable by several names is written once, under the first name found.

Left out: function bodies, private declarations, tests, and the modules
`std.c`, `std.zig`, `std.builtin` and `std.start`. Very long field lists and
constants are truncated with a comment saying so.

## Recommended lookup strategy

1. **Know the name?** Search for its heading:
   ```bash
   grep -rnF -A 20 '### `std.json.parseFromSlice`' ~/.cache/zig-docs/<version>/
   ```

2. **Know only a keyword?** Search headings, then doc text:
   ```bash
   grep -rniE '^### .*readFile' ~/.cache/zig-docs/<version>/
   grep -rli "arena" ~/.cache/zig-docs/<version>/
   ```

3. **Know only the topic?** JSON -> `json`, path strings -> `fs.path`, http ->
   `http`, general collections -> `hash_map`/`array_list`, I/O (networking,
   files, processes, async, concurrency) in modern Zig -> `Io`.

4. **Need the implementation or a usage example?** Open the source file under
   the `std_dir` that `zig env` reports:
   ```bash
   STD=$(zig env | sed -n 's/^ *\.std_dir = "\(.*\)",$/\1/p')
   grep -n "pub fn parseFromSlice" "$STD/json/static.zig"
   ```

## Versioning ("fresh until the next change")

The cache is keyed by `zig version`. The std lib API frequently changes
between releases, so a cache for a different version than the installed
compiler is not trustworthy. When the installed version changes, run
`fetch_docs.py` again to build the matching cache. `cache_status.py` reports
`fresh` (current version cached) or `stale` (missing, or written by an older
version of this skill).
