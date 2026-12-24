---
name: zig-docs
description: >-
  Look up the correct Zig standard library API for the version of Zig you are
  using. Provides a version-aware, searchable Markdown cache of the std docs so
  you can find what exists and its purpose without crawling the Zig library
  source. Use whenever you write, review, or debug Zig code and need to know
  the real API — std.json parsing, std.http requests, std.Io file I/O,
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
  version: "0.17.1"
---

# zig-docs — version-aware Zig standard library lookups

## What this skill is for

When a Zig program must use part of the standard library (`std.*`), the exact
API depends heavily on the Zig version. The standard library changes a lot
between releases — e.g. 0.16 moved file and network I/O to `std.Io`, and 0.17
reworked type reflection, ZON parsing, and several allocators. Guessing from memory or from
older examples produces code that does not compile.

The official std docs are a JavaScript/WASM single-page app that is hostile to
agents, so this skill builds a **plain Markdown cache** from the bundled std
source, keyed by Zig version, and searches that cache. The cache gives you every
public declaration with its doc comment and exact signature; the bundled std
source (always on disk with the compiler) shows how it is implemented.

## Workflow

### 1. Check the cache

Ask whether the cache is present and fresh for the *installed* Zig version:

```bash
python3 <skill-dir>/scripts/cache_status.py
```

You will get JSON like `{"status":"fresh","version":"0.17.1","cache_dir":"..."}`
or `{"status":"stale",...}` / `{"status":"no-zig",...}`.

Cache status is per Zig version. `fresh` means the cache matches the installed
compiler and is trustworthy. `stale` or `no-zig` means you must build (or
repair) the cache before relying on it.

### 2. Build the cache if needed

If the cache is stale, missing, or you were told to refresh, fetch and render
it. This downloads nothing if the standard library is bundled with the local
compiler (the common case — offline); it falls back to fetching the latest
stable Zig source from ziglang.org only when the compiler does not bundle the std lib.

```bash
python3 <skill-dir>/scripts/fetch_docs.py
```

On success it prints the cache directory, e.g.
`~/.cache/zig-docs/0.17.1`. Building the cache is idempotent: if a complete
cache exists for the current version it is reused, even across sessions.

> Why "fresh until the next change": the cache is keyed by `zig version`. The
> next time the installed Zig version changes, `cache_status.py` reports stale
> and a re-fetch produces a cache for the new version. You should generally not
> hand-edit the generated Markdown; regenerate instead.

### 3. Search the cache

Every public declaration has a heading with its full name, followed by its doc
comment and signature. Types also list their fields. If you know the name:

```bash
grep -rnF -A 20 '### `std.http.Client.fetch`' <cache-dir>
```

If you do not, search headings by keyword, then read the page that matches:

```bash
grep -rniE '^### .*readFile' <cache-dir>
```

There is one page per source file: `std.http` is `http.md`, and
`std.http.Client` is `http.Client.md`. Names declared directly on `std`, such as
`std.ArrayList`, are in `std.md`. `INDEX.md` lists every page. Some pages are
thousands of lines long, so grep before opening one whole.

### 4. Read the source when you need more

The cache leaves out function bodies. To see how something behaves, or to find
usage in the `test` blocks, open the file named on the page's **Source** or
**Defined in** line, under the std directory:

```bash
STD=$(zig env | sed -n 's/^ *\.std_dir = "\(.*\)",$/\1/p')
grep -n "pub fn parseFromSlice" "$STD/json/static.zig"
```

## Rules of thumb

- **Always verify against the installed version.** If the user is on 0.16 but
  you remember 0.17's API, that is a red flag — cache and source reflect the
  installed compiler.
- **Prefer the cache over memory.** If you are pulled toward an older API
  name (e.g. `std.fs.File`, `std.io`), check the cache for the current module
  layout first (0.16 and later use `std.Io`).
- **Follow aliases.** Many names are aliases, such as
  `pub const StringHashMap = hash_map.StringHashMap;`. The cache names the
  defining file; search for the target name to get its members.

## What changed in 0.17

The cache lists what exists now; it cannot show language changes or names that
were removed. Coming from 0.16 or earlier, watch for these. Full list:
<https://ziglang.org/download/0.17.0/release-notes.html>.

**Removed (compile errors):**

| Old | 0.17 |
| --- | --- |
| `[1]u8{0} ** n` | `@splat(0)` with a typed array result |
| `errdefer \|err\| ...` | wrap the function and `catch \|err\|` in the caller |
| `void{}` | `{}` |
| `@cImport` | the `translate-c` package, from `build.zig` |
| `@bitCast` of an `extern struct` / `extern union` | `@ptrCast`, or an `extern union` |
| `@typeInfo(S).@"struct".fields` | parallel arrays: `.field_names`, `.field_types` |
| `std.heap.stackFallback` | `std.heap.BufferFirstAllocator` |
| `std.gpu` | `std.spirv` |
| `gpa.dupeZ(u8, s)` | `gpa.dupeSentinel(u8, s, 0)` |
| `std.fmt.bufPrintZ(buf, ...)` | `std.mem.printSentinel(buf, ..., 0)` |
| `std.Uri.getHost` | `std.Io.net.HostName.fromUri` |

**Deprecated (still compile; prefer the new name):**

| Old | 0.17 |
| --- | --- |
| `@intFromEnum` / `@enumFromInt` | `@backingInt` / `@fromBackingInt` |
| `std.builtin` | `std.lang` |
| `OptimizeMode.Debug`, `.ReleaseSafe`, ... | `std.lang.Optimize`: `.debug`, `.safe`, `.fast`, `.small` |
| `std.heap.DebugAllocator` | `std.heap.SafeAllocator` |
| `std.fmt.allocPrint(gpa, ...)` | `gpa.print(...)` |
| `list.getLastOrNull()` / `list.getLast()` | `list.last()` / `list.last().?` |
| `StaticBitSet`, `DynamicBitSetUnmanaged` | `std.bit_set.Static`, `std.bit_set.Dynamic` |

**Same name, different meaning (may compile and be wrong):**

- `std.mem.containsAtLeastScalar` swapped its last two parameters; it is now
  `(T, haystack, element, minimum)`.
- `std.zon.parse.fromSlice` is the old `fromSliceAlloc` and takes a struct of
  options; the old `fromSlice` is now `fromSliceNoAlloc`.
- `@bitCast` on arrays and vectors no longer depends on target endianness.
- `@hasDecl` returns true only for `pub` declarations, even in the same file.
- Comparing an optimize mode with `==` / `!=` does not work with the old names.

## Common tasks, quick pointers

- **Program entry** — `pub fn main(init: std.process.Init) !void` supplies
  `init.io`, `init.gpa`, and `init.arena`. See `process.md`.
- **Read/write files & directories** — `Io.Dir.md` and `Io.File.md`, starting
  from `std.Io.Dir.cwd()`; calls take an `io` argument. `std.fs` now holds
  little beyond `std.fs.path`.
- **JSON** — `json.md`: `parseFromSlice`, `parseFromValue`, `Value`,
  `ObjectMap`. Write with `value` / `valueAlloc` in `json.Stringify.md` (there
  is no `std.json.stringify`).
- **HTTP** — `http.Client.md`: a `Client` needs both `.allocator` and `.io`;
  `fetch` covers simple requests.
- **Hash maps / array lists** — `hash_map.md`, `array_list.md`:
  `HashMap`, `StringHashMap`, `Aligned` (which `std.ArrayList` returns).
- **Helpful utilities** — `mem.md`, `meta.md`, `fmt.md`, `math.md`, `time.md`.

## Edge cases

- **Platform-dependent declarations** — when a value is chosen by an `if` or
  `switch` on the target, the cache shows that expression as written. Open the
  source to follow the branch you need.
- **Multiple Zig versions on one machine:** `zig env` reflects the active
  `zig`. If the project pins a version (e.g. via `build.zig.zon` or a version
  manager), match the cache to the compiler actually used to build it.
- **No `zig` on PATH:** the cache cannot be refreshed from the local compiler.
  Depending on the task, either install Zig matching the project, or run
  `fetch_docs.py` anyway: it downloads the latest stable source and caches that. Flag the version mismatch explicitly in your answer if you cannot
  confirm the exact compiler version.
