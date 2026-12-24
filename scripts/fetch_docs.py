#!/usr/bin/env python3
"""
zig-docs fetch_docs.py

Builds a version-aware, searchable Markdown cache of the Zig standard library.

Why this exists:
  The official Zig std lib docs are a JS/WASM single-page app that parses the
  std source *in the browser*. Agents cannot crawl it. But the documentation
  itself lives in the std lib Zig source: `//!` module headers, `///` item doc
  comments, and top-level `pub` declarations. That source ships with the
  compiler, so we can render it locally into plain per-module Markdown.

How it works:
  1. Locate the std lib source. Default is the local compiler's bundled copy
     (`zig env` -> std_dir), which always matches the installed `zig` version
     and works offline. Falls back to downloading the latest stable source
     tarball listed in ziglang.org's release index.
  2. Read std.zig to discover the public modules, then follow their public
     `@import` re-exports to every other public file.
  3. For each file, write a Markdown page with its `//!` overview and every
     public declaration: full name, doc comment, signature, and for types the
     fields and public members. Bodies are left out.
  4. Write the cache to <cache_root>/<version>/ plus an INDEX.md. The cache is
     keyed by Zig version, so a different version produces a fresh cache
     automatically ("fresh until the next change").

Usage:
  python3 fetch_docs.py [--cache-dir PATH] [--std-dir PATH [--version VERSION]]
                        [--zig-exe PATH] [--force]
"""

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

DEFAULT_CACHE_ROOT = Path(os.environ.get("ZIG_DOCS_CACHE", "~/.cache/zig-docs")).expanduser()

RELEASE_INDEX = "https://ziglang.org/download/index.json"


def run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, check=False, **kw)


def locate_zig_env(zig_exe):
    """Parse `zig env` (Zig struct-literal format, not JSON) via regex."""
    res = run([zig_exe, "env"])
    if res.returncode != 0:
        raise RuntimeError(f"`zig env` failed: {res.stderr.strip()}")
    text = res.stdout
    env = {}
    m = re.search(r'\.std_dir\s*=\s*"([^"]+)"', text)
    if m:
        env["std_dir"] = m.group(1)
    m = re.search(r'\.version\s*=\s*"([^"]+)"', text)
    if m:
        env["version"] = m.group(1)
    return env


def locate_local_std(zig_exe="zig"):
    """Return (std_dir, version) from the installed compiler, or None."""
    try:
        env = locate_zig_env(zig_exe)
    except Exception:
        return None
    std_dir = Path(env.get("std_dir", "")).expanduser()
    ver = env.get("version")
    if not std_dir or not std_dir.joinpath("std.zig").exists():
        return None
    return std_dir, ver


def fetch_latest_release():
    """Download the latest stable Zig source tarball into a temp dir.

    Uses ziglang.org's release index, verifying the published SHA-256.
    (GitHub's "latest release" is stuck at 0.15.1; Zig moved to Codeberg.)

    Returns (std_dir, version). Raises on any failure.
    """
    req = urllib.request.Request(RELEASE_INDEX, headers={"User-Agent": "zig-docs-skill"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        index = json.loads(resp.read())
    # Keys are release versions plus "master" (the nightly build), which we skip.
    stable = [v for v in index if re.fullmatch(r"\d+\.\d+\.\d+", v)]
    if not stable:
        raise RuntimeError(f"no stable release found in {RELEASE_INDEX}")
    version = max(stable, key=lambda v: tuple(map(int, v.split("."))))
    src = index[version]["src"]
    print(f"[zig-docs] fetching {src['tarball']}")
    req = urllib.request.Request(src["tarball"], headers={"User-Agent": "zig-docs-skill"})
    with urllib.request.urlopen(req, timeout=120) as resp:
        data = resp.read()
    if hashlib.sha256(data).hexdigest() != src["shasum"]:
        raise RuntimeError(f"checksum mismatch for {src['tarball']}")
    tmp = Path(tempfile.mkdtemp(prefix="zig-docs-"))
    archive = tmp / "zig.tar.xz"
    archive.write_bytes(data)
    shutil.unpack_archive(str(archive), str(tmp))
    # Archive unpacks to zig-<version>/ with lib/std inside.
    candidates = list(tmp.glob("*/lib/std/std.zig"))
    if not candidates:
        raise RuntimeError("could not find std.zig in downloaded tarball")
    return candidates[0].parent, version


def find_std_source(zig_exe):
    """Locate std source. Prefer local compiler; fallback to the latest release."""
    local = locate_local_std(zig_exe)
    if local:
        print(f"[zig-docs] using local compiler std: {local[0]} (version {local[1]})")
        return local
    print("[zig-docs] no local std found, fetching latest release from ziglang.org")
    std_dir, ver = fetch_latest_release()
    print(f"[zig-docs] using downloaded std: {std_dir} (version {ver})")
    return std_dir, ver


def split_header(text):
    """Return (header_block, body) splitting module-level //! docs from the rest."""
    lines = text.splitlines()
    in_header = True
    header = []
    body = []
    for ln in lines:
        if in_header:
            if ln.startswith("//!") or ln.strip() == "":
                header.append(ln)
                continue
            else:
                in_header = False
        body.append(ln)
    return "\n".join(header), "\n".join(body)


def strip_doc_prefix(line):
    """Strip leading //! or /// plus one space."""
    line = line.strip()
    if line.startswith("//!"):
        line = line[3:]
    elif line.startswith("///"):
        line = line[3:]
    # Drop one space only: deeper indentation is Markdown (lists, code).
    return line[1:] if line.startswith(" ") else line


def format_doc_block(lines):
    """Join consecutive doc-comment lines into clean text."""
    return "\n".join(strip_doc_prefix(ln) for ln in lines).strip()


# Files whose contents are the compiler's own machinery or raw libc bindings.
EXCLUDED_MODULES = {"builtin", "start", "c", "zig"}
EXCLUDED_FILES = {"std.zig", "start.zig", "c.zig", "zig.zig"}

# Bump whenever the generated Markdown changes shape, so that caches written by
# an older copy of this script are reported stale and rebuilt.
CACHE_FORMAT = 2

# Longest field list / constant value reproduced in full.
MAX_FIELD_LINES = 200
MAX_VALUE_LINES = 12

IDENT = r'(?:[A-Za-z_]\w*|@"(?:[^"\\]|\\.)*")'
DECL_RE = re.compile(
    r'(pub\s+)?((?:(?:export|inline|noinline|threadlocal|extern(?:\s*"[^"]*")?)\s+)*)'
    r'(const|var|fn)\s+(' + IDENT + r')')
CONTAINER_RE = re.compile(r'(?:(?:extern|packed)\s+)?(?:struct|enum|union|opaque)\b\s*')
RETURN_CONTAINER_RE = re.compile(
    r'\breturn\s+((?:(?:extern|packed)\s+)?(?:struct|enum|union|opaque)\b\s*)')
IMPORT_RE = re.compile(r'@import\("([^"]+\.zig)"\)((?:\.' + IDENT + r')*)$')
PATH_RE = re.compile(r'(' + IDENT + r')((?:\.' + IDENT + r')*)$')
TOKEN_RE = re.compile(
    r'//[^\n]*|\\\\[^\n]*|"(?:[^"\\\n]|\\.)*"|\'(?:[^\'\\\n]|\\.)*\'')
OPEN, CLOSE = "([{", ")]}"


def mask(src):
    """Blank out comments and string/char literals, preserving every offset.

    Braces and semicolons in the result are therefore always real syntax.
    """
    return TOKEN_RE.sub(lambda m: re.sub(r"[^\n]", " ", m.group(0)), src)


def match_bracket(code, i):
    """Offset just past the bracket that closes the one at `i`."""
    depth = 0
    for m in re.compile(r"[()\[\]{}]").finditer(code, i):
        depth += 1 if m.group(0) in OPEN else -1
        if depth == 0:
            return m.end()
    return len(code)


def scan_to(code, i, end, stops):
    """Offset of the first top-level char in `stops` at or after `i`, else `end`."""
    pat = re.compile("[" + re.escape("([{" + stops) + "]")
    while i < end:
        m = pat.search(code, i, end)
        if not m:
            return end
        if m.group(0) in stops:
            return m.start()
        i = match_bracket(code, m.start())
    return end


# What may precede a `{` that belongs to a return type and not to the body.
TYPE_BRACE_RE = re.compile(
    r"(?:\berror|\.|\bstruct|\benum|\bunion|\bopaque|\b\w+\s*:)\s*$")
TYPE_BRACE_PAREN_RE = re.compile(r"\b(?:struct|enum|union|switch)\s*$")


def fn_signature_end(code, i, end):
    """Offset of the `{` opening a function's body, or of the `;` ending a prototype."""
    start = i
    last_paren = None  # (open, close) of the most recent top-level parens
    while i < end:
        i = scan_to_any(code, i, end)
        if i >= end or code[i] == ";":
            return i
        close = match_bracket(code, i)
        if code[i] == "{":
            before = code[start:i]
            typed = TYPE_BRACE_RE.search(before)
            if not typed and last_paren and not code[last_paren[1]:i].strip():
                typed = TYPE_BRACE_PAREN_RE.search(code[start:last_paren[0]])
            if not typed:
                return i
        elif code[i] == "(":
            last_paren = (i, close)
        i = close
    return end


def scan_to_any(code, i, end):
    m = re.compile(r"[(\[{;]").search(code, i, end)
    return m.start() if m else end


class Decl:
    def __init__(self, name, kind, is_pub, doc, signature, value="", body=None):
        self.name = name
        self.kind = kind
        self.is_pub = is_pub
        self.doc = doc
        self.signature = signature  # source text, without any body
        self.value = value          # right-hand side of a const/var
        self.body = body            # Container for types and type functions


class Container:
    """The fields and declarations of a struct/enum/union/opaque, or of a file."""

    def __init__(self, fields, decls):
        self.fields = fields
        self.decls = decls
        self.by_name = {d.name: d for d in decls}


def dedent(text, src, start):
    """Remove the indentation that the line containing `start` has in `src`."""
    line = src[src.rfind("\n", 0, start) + 1:start]
    pad = len(line) - len(line.lstrip(" "))
    return re.sub(r"(?m)^ {1,%d}" % pad, "", text) if pad else text


def doc_before(src, start):
    """The `///` block immediately above the declaration at `start`."""
    out = []
    line_start = src.rfind("\n", 0, start) + 1
    while line_start > 0:
        prev = src.rfind("\n", 0, line_start - 1) + 1
        line = src[prev:line_start - 1].strip()
        if not line.startswith("///"):
            break
        out.append(line)
        line_start = prev
    return format_doc_block(reversed(out))


def find_container(code, i, end):
    """If a container type literal starts at `i`, return its `{` offset."""
    m = CONTAINER_RE.match(code, i, end)
    if not m:
        return None
    j = m.end()
    if j < end and code[j] == "(":
        j = match_bracket(code, j)
        while j < end and code[j].isspace():
            j += 1
    return j if j < end and code[j] == "{" else None


def parse_container(src, code, i, end):
    fields, decls = [], []
    while True:
        while i < end and (code[i].isspace() or code[i] in ",;"):
            i += 1
        if i >= end:
            return Container(fields, decls)
        start = i
        block = re.compile(r"(test|comptime)\b[^{};,:=]*\{").match(code, i, end)
        if block:
            i = match_bracket(code, block.end() - 1)
            continue
        # Match against `src`: masking blanks out @"quoted" names.
        m = DECL_RE.match(src, i, end)
        if not m:
            i = scan_to(code, i, end, ",;")
            field = dedent(src[start:i], src, start).rstrip()
            doc = doc_before(src, start)
            text = "".join(f"/// {l}".rstrip() + "\n" for l in doc.splitlines())
            fields.append(text + field + ",")
            continue

        is_pub, kind, name = bool(m.group(1)), m.group(3), m.group(4)
        doc = doc_before(src, start)
        body, value = None, ""
        if kind == "fn":
            sig_end = fn_signature_end(code, m.end(), end)
            signature = src[start:sig_end]
            i = sig_end
            if sig_end < end and code[sig_end] == "{":
                i = match_bracket(code, sig_end)
                if re.search(r"\btype\s*$", code[start:sig_end]):
                    r = RETURN_CONTAINER_RE.search(code, sig_end, i)
                    brace = r and find_container(code, r.start(1), i)
                    if brace:
                        body = parse_container(src, code, brace + 1,
                                               match_bracket(code, brace) - 1)
        else:
            i = scan_to(code, m.end(), end, ";")
            signature = src[start:i] + ";"
            eq = scan_to(code, m.end(), i, "=")
            if eq < i:
                v = eq + 1
                while v < i and code[v].isspace() and src[v].isspace():
                    v += 1
                value = src[v:i].strip()
                brace = find_container(code, v, i)
                if brace is not None and not code[match_bracket(code, brace):i].strip():
                    signature = src[start:brace].rstrip()
                    body = parse_container(src, code, brace + 1,
                                           match_bracket(code, brace) - 1)
        signature = dedent(signature, src, start).strip()
        lines = signature.splitlines()
        if kind != "fn" and len(lines) > MAX_VALUE_LINES:
            signature = "\n".join(lines[:MAX_VALUE_LINES] + ["// ... truncated, see source"])
        decls.append(Decl(name, kind, is_pub, doc, signature, value, body))


class SourceFile:
    def __init__(self, path, rel):
        src = path.read_text(errors="replace").replace("\r\n", "\n")
        self.rel = rel
        self.header = format_doc_block(
            l for l in split_header(src)[0].splitlines() if l.startswith("//!"))
        self.root = parse_container(src, mask(src), 0, len(src))


class Page:
    def __init__(self, name, rel, decl_path):
        self.name = name            # e.g. "http.Client"
        self.rel = rel              # source file, relative to std_dir
        self.decl_path = decl_path  # e.g. ["Treap"] when only one decl is exported


class Builder:
    """Walks public re-exports from std.zig, rendering one page per file."""

    def __init__(self, std_dir):
        self.std_dir = Path(std_dir).resolve()
        self.files = {}
        self.pages = {}      # (rel, decl_path) -> Page
        self.queue = []
        self.used_names = set()
        self.n_decls = 0

    def load(self, rel):
        if rel not in self.files:
            path = self.std_dir / rel
            self.files[rel] = SourceFile(path, rel) if path.is_file() else None
        return self.files[rel]

    def add_page(self, name, rel, decl_path=()):
        key = (rel, tuple(decl_path))
        if key not in self.pages:
            # `std.Foo` and `std.foo` would overwrite each other on
            # case-insensitive filesystems (macOS, Windows).
            filename = name
            while filename.lower() in self.used_names:
                filename += "_"
            self.used_names.add(filename.lower())
            page = Page(name, rel, list(decl_path))
            page.filename = filename + ".md"
            self.pages[key] = page
            self.queue.append(page)
        return self.pages[key]

    def resolve(self, value, rel, scopes, hops=0):
        """Resolve a const's value to (rel, [decl names]) in another file.

        Follows `@import("x.zig").A.B` directly and `x.A.B` where `x` is itself
        an import. Returns None for anything else.
        """
        m = IMPORT_RE.match(value)
        if m:
            target = os.path.normpath(os.path.join(os.path.dirname(rel), m.group(1)))
            target = target.replace(os.sep, "/")
            if target in EXCLUDED_FILES or not self.load(target):
                return None
            return target, re.findall(r"\.(" + IDENT + ")", m.group(2))
        m = PATH_RE.match(value)
        if m and hops < 5:
            for scope in reversed(scopes):
                d = scope.by_name.get(m.group(1))
                if d:
                    hit = self.resolve(d.value, rel, scopes, hops + 1)
                    if hit:
                        return hit[0], hit[1] + re.findall(r"\.(" + IDENT + ")", m.group(2))
                    return None
        return None

    def lookup(self, rel, names):
        """Find a declaration by path. Returns (rel, decl, scopes) or None.

        Follows further re-exports, so the result is the real definition.
        """
        for _ in range(8):
            source = self.load(rel)
            if not source:
                return None
            scopes, decl = [source.root], None
            for idx, name in enumerate(names):
                decl = scopes[-1].by_name.get(name) if scopes[-1] else None
                if not decl:
                    return None
                hit = None
                if decl.body is None and decl.kind != "fn":
                    hit = self.resolve(decl.value, rel, scopes)
                if hit:
                    rel, names = hit[0], hit[1] + names[idx + 1:]
                    break
                scopes.append(decl.body)
            else:
                return (rel, decl, scopes[:-1]) if decl else None
            if not names:
                return None  # re-export of a whole file
        return None

    # -- rendering ---------------------------------------------------------

    def code(self, text):
        return ["```zig", text, "```", ""]

    def render_fields(self, fields):
        if not fields:
            return []
        lines = "\n".join(fields).splitlines()
        if len(lines) > MAX_FIELD_LINES:
            lines = lines[:MAX_FIELD_LINES] + ["// ... truncated, see source"]
        return ["Fields:", ""] + self.code("\n".join(lines))

    def render_decl(self, decl, qual, rel, scopes, inline=True):
        """Render one public declaration and, for types, its public members."""
        self.n_decls += 1
        out = [f"### `{qual}`", ""]
        if decl.doc:
            out += [decl.doc, ""]
        out += self.code(decl.signature)
        if decl.body:
            out += self.render_body(decl.body, qual, rel, scopes + [decl.body], inline)
            return out
        hit = None if decl.kind == "fn" else self.resolve(decl.value, rel, scopes)
        if not hit:
            return out
        target, names = hit
        if not names:
            page = self.add_page(qual[len("std."):], target)
            out += [f"See [`std.{page.name}`]({page.filename}) (`lib/std/{target}`).", ""]
            return out
        found = self.lookup(target, names)
        if not found:
            out += [f"Defined in `lib/std/{target}`.", ""]
            return out
        target, real, real_scopes = found
        if not inline or (target, real.name) in self.inlined:
            out += [f"Defined in `lib/std/{target}`.", ""]
            return out
        out += [f"Defined in `lib/std/{target}`:", ""]
        self.inlined.add((target, real.name))
        if real.doc:
            out += [real.doc, ""]
        out += self.code(real.signature)
        if real.body:
            out += self.render_body(real.body, qual, target, real_scopes + [real.body], False)
        return out

    def render_body(self, body, qual, rel, scopes, inline):
        out = self.render_fields(body.fields)
        for d in body.decls:
            if d.is_pub:
                out += self.render_decl(d, f"{qual}.{d.name}", rel, scopes, inline)
        return out

    def render_page(self, page):
        # Declarations already written out in full on this page.
        self.inlined = set()
        source = self.load(page.rel)
        qual = f"std.{page.name}"
        out = [f"# {qual}", "", f"Source: `lib/std/{page.rel}`", ""]
        if source.header:
            out += ["## Overview", "", source.header, ""]
        out += ["## Declarations", ""]
        if page.decl_path:
            found = self.lookup(page.rel, page.decl_path)
            if found:
                rel, decl, scopes = found
                out += self.render_decl(decl, qual, rel, scopes)
        else:
            out += self.render_body(source.root, qual, page.rel, [source.root], True)
        return "\n".join(out).rstrip() + "\n"

    def build(self):
        """Return {filename: markdown} for every page reachable from std.zig."""
        std = self.load("std.zig")
        if not std:
            raise RuntimeError(f"no std.zig in {self.std_dir}")
        self.used_names.update({"std", "index"})
        for d in std.root.decls:
            if d.is_pub and d.name not in EXCLUDED_MODULES:
                hit = self.resolve(d.value, "std.zig", [])
                if hit:
                    self.add_page(d.name, *hit)
        out = {"std.md": self.render_std(std)}
        while self.queue:
            page = self.queue.pop(0)
            out[page.filename] = self.render_page(page)
        return out

    def render_std(self, std):
        """std.zig itself: aliases such as std.ArrayList and std.StringHashMap."""
        out = ["# std", "", "Source: `lib/std/std.zig`", "",
               "Names declared directly on `std`. Modules have their own pages; "
               "see `INDEX.md`.", "", "## Declarations", ""]
        self.inlined = set()
        for d in std.root.decls:
            if d.is_pub and not IMPORT_RE.match(d.value):
                out += self.render_decl(d, f"std.{d.name}", "std.zig", [std.root], False)
        return "\n".join(out).rstrip() + "\n"


def render_index(pages, version):
    out = [f"# Zig standard library — v{version}", "",
           "One page per public `std` source file. Every public declaration has a "
           "heading with its full name, its doc comment, and its signature.", "",
           "Find a declaration by its full name:", "",
           "```bash", 'grep -rnF "std.http.Client.fetch" .', "```", "",
           "## Pages", "", "- [`std`](std.md) — names declared directly on `std`"]
    for page in sorted(pages, key=lambda p: p.name.lower()):
        out.append(f"- [`std.{page.name}`]({page.filename})")
    return "\n".join(out) + "\n"


def cache_is_fresh(version_dir):
    """True if `version_dir` holds a complete cache in the current format."""
    try:
        fmt = (version_dir / "format.txt").read_text().strip()
    except OSError:
        return False
    return fmt == str(CACHE_FORMAT) and (version_dir / "INDEX.md").exists()


def main():
    ap = argparse.ArgumentParser(description="Build Zig std lib doc cache")
    ap.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE_ROOT)
    ap.add_argument("--std-dir", type=Path, default=None,
                    help="path to zig std lib source (overrides zig env)")
    ap.add_argument("--version", help="Zig version of the source given by --std-dir")
    ap.add_argument("--zig-exe", default="zig")
    ap.add_argument("--force", action="store_true", help="rebuild even if cache is fresh")
    args = ap.parse_args()

    if args.std_dir:
        std_dir = args.std_dir
        if not (std_dir / "std.zig").exists():
            ap.error(f"no std.zig in {std_dir}")
        ver = args.version
        if not ver:
            # Only the installed compiler's own std can be labelled safely.
            local = locate_local_std(args.zig_exe)
            if not local or local[0].resolve() != std_dir.resolve():
                ap.error("--std-dir is not the installed compiler's std; "
                         "pass its Zig version with --version")
            ver = local[1]
    else:
        std_dir, ver = find_std_source(args.zig_exe)

    std_dir = Path(std_dir)
    version_dir = args.cache_dir / str(ver)

    if not args.force and cache_is_fresh(version_dir):
        print(f"[zig-docs] cache up to date for v{ver} at {version_dir}")
        print(version_dir)
        return 0

    builder = Builder(std_dir)
    rendered = builder.build()

    version_dir.mkdir(parents=True, exist_ok=True)
    # format.txt marks the cache complete, so it goes first and returns last.
    (version_dir / "format.txt").unlink(missing_ok=True)
    for old in version_dir.glob("*.md"):
        old.unlink()
    for name, md in rendered.items():
        (version_dir / name).write_text(md, encoding="utf-8")
    (version_dir / "INDEX.md").write_text(
        render_index(builder.pages.values(), ver), encoding="utf-8")
    (version_dir / "version.txt").write_text(str(ver))
    (version_dir / "format.txt").write_text(str(CACHE_FORMAT))

    print(f"[zig-docs] rendered {len(rendered)} pages, {builder.n_decls} declarations")
    print(f"[zig-docs] cache written to {version_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
