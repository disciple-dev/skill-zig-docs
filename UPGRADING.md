# Upgrading for a new Zig release

The cache builds itself for whichever Zig is installed. A new release needs work
on the parts that do not: the written guidance in `SKILL.md`, the evals, and
sometimes the scanner in `scripts/fetch_docs.py`.

Patch releases (0.17.1 to 0.17.2) usually need only steps 1, 2 and 6, plus the
version numbers in step 4.

## Versioning

The skill's version, `metadata.version` in `SKILL.md`, is the Zig release its
guidance was checked against. For a change to the skill between Zig releases, add
a revision: `0.17.1+1`, then `0.17.1+2`. The next Zig release drops the suffix.
`check_guidance.py` fails if the version does not match the installed Zig.

## 1. Find and install the release

```bash
curl -sS https://ziglang.org/download/index.json | jq -r 'to_entries[] | "\(.key) \(.value.date) \(.value.notes // "")"' | head
zig version
```

Use this index, not GitHub's "latest release": Zig moved to Codeberg and GitHub
stopped at 0.15.1. Ignore `master`, which is the nightly build. Install the new
version before going on; every check below runs against the installed compiler.

## 2. Run the checks before changing anything

```bash
python3 maintenance/check_extractor.py   # scanner vs. Zig's own parser
python3 maintenance/check_guidance.py    # claims in SKILL.md vs. the compiler
```

The failures are your to-do list.

- **`check_extractor.py` reports missing or extra entries:** Zig syntax changed.
  Fix the scanner in `fetch_docs.py`. The target is 0 missing and 0 extra.
- **`ast_dump.zig` does not compile:** `std.zig.Ast` or another std API changed.
  Fix that file first; it says nothing about the scanner.
- **`check_guidance.py` fails:** a name was removed, renamed, or restored.
  Correct `SKILL.md` in step 4 and the lists in the script together.

If you change what the generated Markdown looks like, bump `CACHE_FORMAT` in
`fetch_docs.py`. Otherwise existing caches still count as fresh and keep the old
layout.

## 3. Read the release notes

They are at `https://ziglang.org/download/<version>/release-notes.html`. Read
"Language Changes" and "Standard Library" in full. Collect:

- syntax and builtins that were removed or renamed
- std names that were removed, renamed, or deprecated
- names that kept their spelling but changed meaning or parameter order; these
  matter most, because old code may still compile

The notes are not complete: 0.17 also removed `Allocator.dupeZ` and
`std.fmt.bufPrintZ`, which we found only by other means. To list public names
that disappeared, build a cache for both versions and compare the headings. Expect
several hundred (638 from 0.16.0 to 0.17.1); skim for the ones agents commonly use:

```bash
# The old source tarball is `.src.tarball` for that version in the index above.
python3 scripts/fetch_docs.py --std-dir <old-source>/lib/std --version <old>
python3 scripts/fetch_docs.py
cd ~/.cache/zig-docs
names() { grep -rhoE '^### `[^`]+`' "$1" | sort -u; }
comm -23 <(names <old>) <(names <new>) | grep -vE 'std\.(os|Target|elf|macho)\.'
```

## 4. Update the guidance

In `SKILL.md`:

- Replace the "What changed in" section with the new release. Keep it short:
  things an agent is likely to write from memory, not everything in the notes.
  Keep an older entry if agents still commonly get it wrong.
- Check "Common tasks, quick pointers" and "Rules of thumb".
- Update the example versions, and set `metadata.version` to the Zig version.

Add every new claim to `VALID` or `REMOVED` in `check_guidance.py`. Do not copy
a claim from the release notes without testing it, and look up each replacement
in the new cache to make sure it is not itself deprecated.

Also update the Zig version in `README.md` and in `evals/evals.json`, and the
sample solutions in `PROGRAMS`. Then look for leftovers:

```bash
grep -rnE '0\.[0-9]+(\.[0-9]+)?' --include='*.md' --include='*.json' .
```

## 5. Check again

```bash
python3 maintenance/check_extractor.py
python3 maintenance/check_guidance.py
# The download used when no compiler is installed must match the local build:
python3 scripts/fetch_docs.py --cache-dir /tmp/zd-local
python3 scripts/fetch_docs.py --cache-dir /tmp/zd-download --zig-exe /nonexistent
diff -r /tmp/zd-local /tmp/zd-download && echo identical
```

If you can, also run the prompts in `evals/evals.json` with an agent that has
the skill. The scripts prove the guidance is correct, not that agents follow it.

## 6. Reinstall

Installed copies do not follow this repository. For Claude Code:

```bash
cp -R SKILL.md README.md LICENSE scripts references evals ~/.claude/skills/zig-docs/
python3 ~/.claude/skills/zig-docs/scripts/fetch_docs.py
```
