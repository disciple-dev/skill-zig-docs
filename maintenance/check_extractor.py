#!/usr/bin/env python3
"""Compare fetch_docs.py's scanner with Zig's own parser on every std file.

Run with the new Zig release installed. Exits 1 on any difference. If
ast_dump.zig does not compile, std.zig.Ast changed: fix ast_dump.zig first.
"""
import re
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE.parent / "scripts"))
import fetch_docs as fd  # noqa: E402


def walk(container, path, out):
    out.add(f"{path}\tfields\t{len(container.fields)}")
    for d in container.decls:
        line = f"{path}/{d.name}\t{'pub' if d.is_pub else 'priv'}\t{d.kind}"
        if d.kind == "fn":
            out.add(line + "\t" + re.sub(r"\s", "", d.signature))
        else:
            out.add(line)
            if d.body:
                walk(d.body, f"{path}/{d.name}", out)


def main():
    local = fd.locate_local_std()
    if not local:
        sys.exit("zig not found")
    std_dir, version = local
    files = [str(p) for p in sorted(std_dir.rglob("*.zig"))]
    with tempfile.TemporaryDirectory() as tmp:
        exe = str(Path(tmp) / "ast_dump")
        subprocess.run(["zig", "build-exe", str(HERE / "ast_dump.zig"),
                        f"-femit-bin={exe}"], check=True, cwd=tmp)
        res = subprocess.run([exe] + files, capture_output=True, text=True, check=True)
    want, got = set(res.stdout.splitlines()), set()
    for f in files:
        walk(fd.SourceFile(Path(f), f).root, f, got)
    missing, extra = sorted(want - got), sorted(got - want)
    print(f"Zig {version}: {len(files)} files, {len(want)} entries, "
          f"{len(missing)} missing, {len(extra)} extra")
    for label, items in (("missing", missing), ("extra", extra)):
        for item in items[:15]:
            print(f"  {label}: {item}")
    if res.stderr:
        print(res.stderr)
    return 1 if missing or extra or res.stderr or not want else 0


if __name__ == "__main__":
    sys.exit(main())
