#!/usr/bin/env python3
"""Check the claims in SKILL.md against the installed Zig compiler.

  VALID    code that must compile and pass: names SKILL.md recommends, and
           deprecated names it says still compile.
  REMOVED  code that must fail, with text the error must contain, so that a
           snippet failing for an unrelated reason is noticed.
  PROGRAMS complete solutions to the prompts in evals/evals.json.

Also checks that the skill's version is the installed Zig version, optionally
with a +N revision.

When SKILL.md's version notes change, change these lists to match.
"""
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

VALID = {
    "backingInt": """const E = enum(u8) { a = 1, b = 2 };
test { try t.expectEqual(1, @backingInt(E.a));
       try t.expectEqual(E.b, @as(E, @fromBackingInt(2))); }""",
    "splat": "test { const a: [4]u8 = @splat(0); try t.expectEqual(0, a[3]); }",
    "ArrayList.last": """test { var l: std.ArrayList(u8) = .empty; defer l.deinit(t.allocator);
       try l.append(t.allocator, 7); try t.expectEqual(7, l.last().?); }""",
    "Allocator.print": """test { const s = try t.allocator.print("{d}", .{5});
       defer t.allocator.free(s); try t.expectEqualStrings("5", s); }""",
    "dupeSentinel": """test { const s = try t.allocator.dupeSentinel(u8, "hi", 0);
       defer t.allocator.free(s); try t.expectEqual(0, s[2]); }""",
    "mem.printSentinel": """test { var b: [8]u8 = undefined;
       const s = try std.mem.printSentinel(&b, "{d}", .{5}, 0);
       try t.expectEqualStrings("5", s); try t.expectEqual(0, s[1]); }""",
    "containsAtLeastScalar order":
        "test { try t.expect(std.mem.containsAtLeastScalar(u8, \"aa\", 'a', 1)); }",
    "Type.Struct arrays": """const S = struct { x: u8, y: u16 };
test { const i = @typeInfo(S).@"struct"; try t.expectEqualStrings("y", i.field_names[1]);
       try t.expect(i.field_types[1] == u16); }""",
    "hasDecl pub only": """const S = struct { const a = 1; pub const b = 1; };
test { try t.expect(!@hasDecl(S, "a")); try t.expect(@hasDecl(S, "b")); }""",
    "BufferFirstAllocator": """test { var buf: [16]u8 = undefined;
       var b: std.heap.BufferFirstAllocator = .init(&buf, t.allocator);
       const m = try b.allocator().alloc(u8, 64); b.allocator().free(m); }""",
    "new names": """test { _ = std.heap.SafeAllocator; _ = std.spirv; _ = std.bit_set.Static(8);
       _ = std.bit_set.Dynamic; _ = std.Io.net.HostName.fromUri; _ = std.lang.Optimize.debug;
       _ = std.lang.Optimize.safe; _ = std.lang.Optimize.fast; _ = std.lang.Optimize.small;
       _ = std.zon.parse.fromSlice; _ = std.zon.parse.fromSliceNoAlloc; }""",
    "deprecated names": """const E = enum(u8) { a };
test { const e: E = @enumFromInt(0); _ = @intFromEnum(e); _ = std.builtin.Endian;
       const m: std.lang.OptimizeMode = .Debug; _ = m; _ = std.heap.DebugAllocator;
       const s = try std.fmt.allocPrint(t.allocator, "a", .{}); t.allocator.free(s);
       const l: std.ArrayList(u8) = .empty; _ = l.getLastOrNull();
       _ = std.StaticBitSet(4); _ = std.DynamicBitSetUnmanaged; }""",
}

REMOVED = {
    "array **": ("test { const a = [1]u8{0} ** 4; _ = a; }", "operator"),
    "errdefer capture": ("""fn f() !void { errdefer |e| std.log.err("{}", .{e}); return error.X; }
test { f() catch {}; }""", "found '|'"),
    "void{}": ("test { const v = void{}; _ = v; }", "type 'void'"),
    "@cImport": ("test { const c = @cImport({}); _ = c; }", "'@cImport'"),
    "@bitCast extern struct": ("""const S = extern struct { a: u8, b: u8 };
test { const s: S = .{ .a = 1, .b = 2 }; const i: u16 = @bitCast(s); _ = i; }""",
                               "cannot @bitCast"),
    ".fields": ("""const S = struct { x: u8 };
test { _ = @typeInfo(S).@"struct".fields; }""", "'fields'"),
    "stackFallback": ("test { _ = std.heap.stackFallback; }", "'stackFallback'"),
    "std.gpu": ("test { _ = std.gpu; }", "'gpu'"),
    "Uri.getHost": ("test { _ = std.Uri.getHost; }", "HostName.fromUri"),
    "dupeZ": ('test { _ = try t.allocator.dupeZ(u8, "a"); }', "'dupeZ'"),
    "bufPrintZ": ("test { _ = std.fmt.bufPrintZ; }", "'bufPrintZ'"),
    "std.json.stringify": ("test { _ = std.json.stringify; }", "'stringify'"),
    "std.fs.File": ("test { _ = std.fs.File; }", "'File'"),
    "std.fs.cwd": ("test { _ = std.fs.cwd; }", "'cwd'"),
}

# name: (source, input files, expected output or None to compile without running)
PROGRAMS = {
    "eval 0: JSON": ("""pub fn main(init: std.process.Init) !void {
    const io = init.io;
    const arena = init.arena.allocator();
    const cwd: std.Io.Dir = .cwd();
    const text = try cwd.readFileAlloc(io, "config.json", arena, .limited(1 << 20));
    var parsed = try std.json.parseFromSlice(std.json.Value, arena, text, .{});
    defer parsed.deinit();
    std.debug.print("{s}\\n", .{parsed.value.object.get("name").?.string});
    try parsed.value.object.put(parsed.arena.allocator(), "name", .{ .string = "new" });
    const out = try std.json.Stringify.valueAlloc(arena, parsed.value, .{});
    try cwd.writeFile(io, .{ .sub_path = "config.json", .data = out });
    std.debug.print("{s}\\n", .{try cwd.readFileAlloc(io, "config.json", arena, .unlimited)});
}""", {"config.json": '{"name":"old","n":1}'}, 'old\n{"name":"new","n":1}\n'),
    "eval 1: lines": ("""pub fn main(init: std.process.Init) !void {
    const io = init.io;
    const file = try std.Io.Dir.cwd().openFile(io, "lines.txt", .{});
    defer file.close(io);
    var rb: [4096]u8 = undefined;
    var fr = file.reader(io, &rb);
    var wb: [4096]u8 = undefined;
    var fw = std.Io.File.stdout().writer(io, &wb);
    while (try fr.interface.takeDelimiter('\\n')) |line| try fw.interface.print("{s}\\n", .{line});
    try fw.interface.flush();
}""", {"lines.txt": "a\nb\nc"}, "a\nb\nc\n"),
    "eval 2: HTTP (compile only)": ("""pub fn main(init: std.process.Init) !void {
    var client: std.http.Client = .{ .allocator = init.gpa, .io = init.io };
    defer client.deinit();
    var body: std.Io.Writer.Allocating = .init(init.gpa);
    defer body.deinit();
    const res = try client.fetch(.{
        .location = .{ .url = "https://example.com" },
        .response_writer = &body.writer,
    });
    std.debug.print("{d}\\n{s}\\n", .{ @backingInt(res.status), body.written() });
}""", {}, None),
}


def zig(source, cmd, files=None):
    with tempfile.TemporaryDirectory() as tmp:
        for name, text in (files or {}).items():
            Path(tmp, name).write_text(text)
        Path(tmp, "x.zig").write_text(
            'const std = @import("std");\n' + source + "\n")
        res = subprocess.run(["zig"] + cmd, cwd=tmp, text=True,
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        return res.returncode, res.stdout


def check_valid(source):
    code, out = zig("const t = std.testing;\n" + source, ["test", "x.zig"])
    return code == 0, out


def check_removed(item):
    code, out = zig("const t = std.testing;\n" + item[0], ["test", "x.zig"])
    errors = "\n".join(l for l in out.splitlines() if "error:" in l)
    return code != 0 and item[1] in errors, out or "compiled successfully"


def check_program(item):
    source, files, expected = item
    if expected is None:
        code, out = zig(source, ["build-exe", "x.zig"])
        return code == 0, out
    code, out = zig(source, ["run", "x.zig"], files)
    return code == 0 and out == expected, out


def check_version(_):
    text = (Path(__file__).resolve().parent.parent / "SKILL.md").read_text()
    m = re.search(r'^  version: "([^"]+)"$', text, re.M)
    skill = m.group(1) if m else "(none)"
    installed = subprocess.run(["zig", "version"], capture_output=True,
                               text=True, check=True).stdout.strip()
    ok = re.fullmatch(re.escape(installed) + r"(\+\d+)?", skill) is not None
    return ok, f"SKILL.md has {skill}, installed Zig is {installed}"


def main():
    jobs = [("version", "SKILL.md matches Zig", check_version, None)]
    jobs += [("valid", n, check_valid, v) for n, v in VALID.items()]
    jobs += [("removed", n, check_removed, v) for n, v in REMOVED.items()]
    jobs += [("program", n, check_program, v) for n, v in PROGRAMS.items()]
    failed = 0
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = pool.map(lambda j: j[2](j[3]), jobs)
        for (kind, name, _, _), (ok, out) in zip(jobs, results):
            print(f"{'ok  ' if ok else 'FAIL'} {kind}: {name}")
            if not ok:
                failed += 1
                print("     " + "\n     ".join(out.splitlines()[:8]))
    print(f"{len(jobs) - failed} of {len(jobs)} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
