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
     and works offline. Falls back to downloading the ziglang/zig source
     tarball at the latest release tag from GitHub.
  2. Read std.zig to discover the authoritative list of public modules.
  3. For each module, extract its header block and every top-level documented
     declaration (pub const/var/fn, plus `@import`-re-exported submodule
     pointers) into a per-module Markdown file.
  4. Write the cache to <cache_root>/<version>/<module>.md plus an INDEX.md.
     The cache is keyed by Zig version, so a different version produces a
     fresh cache automatically ("fresh until the next change").

Usage:
  python3 fetch_docs.py [--cache-dir PATH] [--std-dir PATH] [--zig-exe PATH]
"""

import argparse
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

# Public module registry lives in std.zig: `pub const name = @import("file.zig")`.
MODULE_IMPORT_RE = re.compile(r'^pub\s+const\s+([A-Za-z_][A-Za-z0-9_]*)\s*=\s*@import\("([^"]+)"\)')
REEXPORT_RE = re.compile(r'^pub\s+const\s+([A-Za-z_][A-Za-z0-9_]*)\s*=\s*@import\("([^"]+)"\)')
# Multi-line pub const/var/fn declarations may span many lines.
PUB_RE = re.compile(r"^pub\s+(?:const|var|fn|class)\s+([A-Za-z_][A-Za-z0-9_]*)")
HEADER_SPLIT = "ZIG_DOCS_HEADER_SPLIT"

GITHUB_API = "https://api.github.com/repos/ziglang/zig/releases/latest"
GITHUB_TARBALL = "https://github.com/ziglang/zig/archive/refs/tags/{tag}.tar.gz"


class Module:
    def __init__(self, name, path, rel_path):
        self.name = name
        self.path = path
        self.rel_path = rel_path
        self.header = ""
        self.decls = []  # list of dicts
        self.submodule_refs = []  # list of (name, import_path)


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


def fetch_github_latest():
    """Download the latest ziglang/zig source tarball into a temp dir.

    Returns (std_dir, version). Raises on any failure.
    """
    req = urllib.request.Request(GITHUB_API, headers={"User-Agent": "zig-docs-skill"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        tag = json.loads(resp.read())["tag_name"]
    url = GITHUB_TARBALL.format(tag=tag)
    print(f"[zig-docs] fetching {url}")
    tmp = Path(tempfile.mkdtemp(prefix="zig-docs-"))
    tgz = tmp / "zig.tar.gz"
    urllib.request.urlretrieve(url, tgz)
    shutil.unpack_archive(str(tgz), str(tmp))
    # Archive unpacks to <name>/<repo>-<tag>/ with lib/std inside.
    candidates = list(tmp.glob("*/lib/std/std.zig"))
    if not candidates:
        raise RuntimeError("could not find std.zig in downloaded tarball")
    return candidates[0].parent, tag.lstrip("v")


def find_std_source(zig_exe):
    """Locate std source. Prefer local compiler; fallback to GitHub latest."""
    local = locate_local_std(zig_exe)
    if local:
        print(f"[zig-docs] using local compiler std: {local[0]} (version {local[1]})")
        return local
    print("[zig-docs] no local std found, fetching latest from GitHub")
    std_dir, ver = fetch_github_latest()
    print(f"[zig-docs] using GitHub std: {std_dir} (version {ver})")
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
    return line.lstrip(" ")


def format_doc_block(lines, prefix):
    """Join consecutive doc-comment lines into clean text."""
    out = []
    for ln in lines:
        t = strip_doc_prefix(ln)
        out.append(t)
    return "\n".join(out).strip()


def render_signature(name, kind, body_lines, start):
    """Capture a multi-line pub declaration signature starting at `start`."""
    depth = 0
    sig = []
    for i in range(start, len(body_lines)):
        ln = body_lines[i]
        sig.append(ln)
        depth += ln.count("(") + ln.count(" struct ") + ln.count(" union ") + ln.count(" enum ")
        depth -= ln.count(")")
        # A decl usually terminates at a brace that opens a struct/enum/union body,
        # or a trailing `;` at depth 0.
        stripped = ln.rstrip()
        if depth <= 0 and (stripped.endswith(";") or stripped.endswith("{")):
            return ("\n".join(sig)).strip()
    return ("\n".join(sig)).strip()


def extract_decls(body):
    """Walk a module body, collecting documented pub declarations.

    Returns (decls, reexports): decls are dicts with name/kind/doc/signature;
    reexports are (name, import_path) pairs for submodules.
    """
    lines = body.splitlines()
    decls = []
    reexports = []
    doc_buf = []
    i = 0
    n = len(lines)
    while i < n:
        ln = lines[i]
        if ln.startswith("///"):
            doc_buf.append(ln)
            i += 1
            continue
        if ln.startswith("//!"):  # stray module doc in body; skip
            i += 1
            continue
        if ln.startswith("//") or ln.startswith("test"):
            i += 1
            continue
        m = PUB_RE.match(ln)
        if m:
            name = m.group(1)
            kind = m.group(0).split()[1]
            sig_start = i
            # Skip non-decl lines (e.g. `pub const X: type = @import(...).X;`)
            is_reexport = False
            if "= @import(" in ln or "=@" in ln:
                r = REEXPORT_RE.match(ln)
                if r and r.group(2).endswith(".zig"):
                    is_reexport = True
            if is_reexport:
                r = REEXPORT_RE.match(ln)
                reexports.append((r.group(1), r.group(2)))
                doc_buf = []
                i += 1
                continue
            # We only want declarations that carry doc comments (the actual docs).
            # Capture signature size so we can skip past multi-line signatures.
            sig = render_signature(name, kind, lines, sig_start)
            consumed = lines[sig_start:sig_start + len(sig.splitlines())]
            # Skip forward past the consumed signature lines.
            i = sig_start + len(sig.splitlines())
            if doc_buf:
                decls.append({
                    "name": name,
                    "kind": kind,
                    "doc": format_doc_block(doc_buf, "///"),
                    "signature": sig,
                })
            doc_buf = []
            continue
        # If an identifier line didn't match pub, it's not a decl we track.
        doc_buf = []
        i += 1
    return decls, reexports


def build_module_doc(module, std_dir):
    try:
        text = module.path.read_text(errors="replace")
    except FileNotFoundError:
        module.header = "(module file not found)"
        return None
    header, body = split_header(text)
    module.header = format_doc_block([l for l in header.splitlines() if l.startswith("//!")], "//!")
    module.decls, module.submodule_refs = extract_decls(body)
    return module


def discover_modules(std_dir):
    """Return ordered list of public std modules from std.zig."""
    std_zig = std_dir / "std.zig"
    modules = []
    if std_zig.exists():
        for ln in std_zig.read_text(errors="replace").splitlines():
            m = MODULE_IMPORT_RE.match(ln)
            if not m:
                continue
            name, imp = m.group(1), m.group(2)
            if name in ("builtin", "start", "c", "zig"):
                continue
            p = std_dir / imp
            rel = str(p.relative_to(std_dir)) if p.exists() else imp
            modules.append(Module(name, p, rel))
    # Fallback: alphabetize all *.zig at top level if std.zig missing.
    if not modules:
        for p in sorted(std_dir.glob("*.zig")):
            if p.name in ("std.zig", "c.zig"):
                continue
            modules.append(Module(p.stem, p, p.name))
    return modules


def markdown_escape(text):
    return text


def render_module_md(module):
    parts = []
    parts.append(f"# std.{module.name}")
    parts.append("")
    parts.append(f"Source: `{module.rel_path}`")
    parts.append("")
    if module.header:
        parts.append("## Module overview")
        parts.append("")
        parts.append(markdown_escape(module.header))
        parts.append("")
    if module.submodule_refs:
        parts.append("## Sub-modules")
        parts.append("")
        parts.append("These are types/namespaces re-exported from other files within "
                     "the module's directory (source in `std`).")
        parts.append("")
        for ref_name, ref_path in module.submodule_refs:
            parts.append(f"- `{ref_name}` — see `lib/std/{ref_path}`")
        parts.append("")
    if module.decls:
        parts.append("## Declarations")
        parts.append("")
        for d in module.decls:
            parts.append(f"### `pub {d['kind']} {d['name']}`")
            parts.append("")
            if d["doc"]:
                parts.append(markdown_escape(d["doc"]))
                parts.append("")
            if d["signature"] and not d["signature"].startswith(("pub const", "pub fn")):
                parts.append("```zig")
                parts.append(d["signature"])
                parts.append("```")
                parts.append("")
    return "\n".join(parts).rstrip() + "\n"


def render_index(md_files, version):
    parts = []
    parts.append(f"# Zig standard library — v{version}")
    parts.append("")
    parts.append("Per-module Markdown cache of the Zig standard library. Each file "
                 "documents one public `std.*` module: its overview, sub-modules, "
                 "and documented declarations with signatures.")
    parts.append("")
    parts.append("## Modules")
    parts.append("")
    for name in sorted(md_files):
        parts.append(f"- [`std.{name}`]({name}.md)")
    parts.append("")
    parts.append("## Using this cache")
    parts.append("")
    parts.append("To find an API, `grep` for a module name or a function/type name, "
                 "then open the matching `<module>.md` and read the relevant section.")
    parts.append("")
    return "\n".join(parts) + "\n"


def main():
    ap = argparse.ArgumentParser(description="Build Zig std lib doc cache")
    ap.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE_ROOT)
    ap.add_argument("--std-dir", type=Path, default=None,
                    help="path to zig std lib source (overrides zig env)")
    ap.add_argument("--zig-exe", default="zig")
    ap.add_argument("--force", action="store_true", help="rebuild even if cache is fresh")
    args = ap.parse_args()

    if args.std_dir and args.std_dir.joinpath("std.zig").exists():
        std_dir = args.std_dir
        ver = "(unknown)"
        try:
            env = locate_zig_env(args.zig_exe)
            ver = env.get("version", "(unknown)")
        except Exception:
            pass
    else:
        std_dir, ver = find_std_source(args.zig_exe)

    std_dir = Path(std_dir)
    version_dir = args.cache_dir / str(ver)
    index_file = version_dir / "INDEX.md"

    if not args.force and index_file.exists():
        print(f"[zig-docs] cache up to date for v{ver} at {version_dir}")
        print(version_dir)
        return 0

    modules = discover_modules(std_dir)
    version_dir.mkdir(parents=True, exist_ok=True)
    md_files = {}
    rendered = {}
    for mod in modules:
        build_module_doc(mod, std_dir)
        md = render_module_md(mod)
        rendered[mod.name] = md
        md_files[mod.name] = mod

    for name, md in rendered.items():
        (version_dir / f"{name}.md").write_text(md)

    (version_dir / "INDEX.md").write_text(render_index(md_files, ver))
    (version_dir / "version.txt").write_text(str(ver))

    n_decls = sum(len(m.decls) for m in modules)
    n_doc = sum(1 for m in modules if m.header)
    print(f"[zig-docs] rendered {len(modules)} modules ({n_doc} with headers), "
          f"{n_decls} documented declarations")
    print(f"[zig-docs] cache written to {version_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
