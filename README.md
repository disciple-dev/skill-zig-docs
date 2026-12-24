# zig-docs

A skill that helps AI coding agents look up the correct Zig standard library API
for the version of Zig you are using. It is a plain `SKILL.md` folder plus two
Python scripts, so it works with any agent that can read files and run commands.

It provides a **version-aware, searchable Markdown cache** of the std docs so
you can find what exists and its purpose without crawling the Zig library
source. Use it whenever you write, review, or debug Zig code and need to know
the real API (std.json parsing, std.http requests, std.Io file I/O,
allocators, hash maps / array lists, std.math, std.mem, formats, crypto, time,
or any `std.*` name).

## Why

The official Zig std docs are a JavaScript/WASM single-page app that parses the
std source in the browser — hostile to agents. This skill instead renders the
std source (which ships bundled with the compiler) into plain Markdown, with
every public declaration's doc comment and signature, keyed by Zig version, and
searches that cache.

## Requirements

- Python 3.8 or later (standard library only).
- A `zig` compiler installed and on `PATH` (this gives the bundled std library
  and its version). First use fetches docs; afterwards the cache is local and
  needs no network. If the compiler does not bundle the std lib, `fetch_docs.py`
  falls back to downloading the latest stable Zig source from ziglang.org.

The cache works with whichever Zig version is installed. The written guidance
in `SKILL.md` and the evals target one release, and the skill's version (in
`SKILL.md`) is the Zig version they were checked against: currently 0.17.1.

## Contents

```
SKILL.md                The skill definition (name, description, workflow, rules)
scripts/
  fetch_docs.py         Build the Markdown cache from the local (or downloaded) std source
  cache_status.py       Report whether the cache is present and fresh for the installed zig
references/
  MODULES.md            How the cache is laid out and how to search it
evals/
  evals.json            Benchmark prompts used to evaluate the skill
UPGRADING.md            How to update the skill for a new Zig release
maintenance/            Checks used when upgrading
```

## Install

With the [`skills`](https://github.com/vercel-labs/skills) installer (needs
Node.js), which knows where each agent keeps its skills:

```bash
npx -y skills add disciple-dev/skill-zig-docs -g -y -a claude-code
```

Change `-a` to your agent (`-a opencode`, for example), or repeat it for several.
`-g` installs for all your projects; leave it out to install only in the current
one. Update later with `npx -y skills update zig-docs -g -y`.

Or with git alone, cloning into your agent's skills directory as `zig-docs`:

```bash
git clone https://github.com/disciple-dev/skill-zig-docs.git ~/.claude/skills/zig-docs
```

For opencode, use `~/.config/opencode/skills/zig-docs`. Update later with
`git pull` in that folder.

If your agent has no skill support, clone the repository anywhere and add a line
to its instructions file (such as `AGENTS.md`): "For Zig standard library
questions, follow `<path>/zig-docs/SKILL.md`."

Then make sure a matching `zig` is on your PATH.

## Usage

The skill's own workflow (see `SKILL.md`) is: check cache status, build the
cache if needed, search the cache for names and signatures, and open the bundled
std source for implementation details.

```bash
# 1. Check the cache (fresh for the installed zig version?)
python3 <skill-dir>/scripts/cache_status.py

# 2. Build the cache if stale/missing (idempotent)
python3 <skill-dir>/scripts/fetch_docs.py

# 3. Search the cache
grep -rniE '^### .*<keyword>' ~/.cache/zig-docs/
```

## License

MIT
