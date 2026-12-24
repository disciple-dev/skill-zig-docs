#!/usr/bin/env python3
"""
zig-docs cache_status.py

Report whether the Zig std lib doc cache is present and fresh.

Fresh means a cache exists for the *currently installed* Zig version. Because
Zig's std lib changes dramatically between releases, a cache built for a
different version is considered stale and a rebuild via fetch_docs.py is due.
So is one written by an older version of this skill in a different format.

Usage:
  python3 cache_status.py [--cache-dir PATH] [--zig-exe PATH]
"""

import argparse
import os
import sys
from pathlib import Path

import fetch_docs as fd

DEFAULT_CACHE_ROOT = Path(os.environ.get("ZIG_DOCS_CACHE", "~/.cache/zig-docs")).expanduser()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE_ROOT)
    ap.add_argument("--zig-exe", default="zig")
    args = ap.parse_args()

    local = fd.locate_local_std(args.zig_exe)
    if not local:
        print('{"status":"no-zig"}')
        return 0
    std_dir, version = local
    cache_dir = args.cache_dir / str(version)

    if fd.cache_is_fresh(cache_dir):
        print(f'{{"status":"fresh","version":"{version}","cache_dir":"{cache_dir}"}}')
    else:
        print(f'{{"status":"stale","version":"{version}","cache_dir":"{cache_dir}"}}')
    return 0


if __name__ == "__main__":
    sys.exit(main())
