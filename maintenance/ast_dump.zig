//! Prints every declaration that Zig's own parser finds in the given files.
//! Used by check_extractor.py as the reference to compare fetch_docs.py against.
//!
//! Output is tab-separated: path, visibility, kind, signature (functions only,
//! whitespace removed), plus a "fields" line with a count for each container.
const std = @import("std");
const Ast = std.zig.Ast;

fn walk(out: *std.Io.Writer, t: *const Ast, members: []const Ast.Node.Index, prefix: []const u8, a: std.mem.Allocator) anyerror!void {
    var n_fields: usize = 0;
    for (members) |n| {
        if (t.fullContainerField(n)) |_| {
            n_fields += 1;
            continue;
        }
        if (t.fullVarDecl(n)) |v| {
            const path = try a.print("{s}/{s}", .{ prefix, t.tokenSlice(v.ast.mut_token + 1) });
            const vis = if (v.visib_token != null) "pub" else "priv";
            try out.print("{s}\t{s}\t{s}\n", .{ path, vis, t.tokenSlice(v.ast.mut_token) });
            if (v.ast.init_node.unwrap()) |init_node| {
                var buf: [2]Ast.Node.Index = undefined;
                if (t.fullContainerDecl(&buf, init_node)) |c| try walk(out, t, c.ast.members, path, a);
            }
            continue;
        }
        var buf: [1]Ast.Node.Index = undefined;
        if (t.fullFnProto(&buf, n)) |f| {
            const vis = if (f.visib_token != null) "pub" else "priv";
            try out.print("{s}/{s}\t{s}\tfn\t", .{ prefix, t.tokenSlice(f.name_token.?), vis });
            const proto = if (t.nodeTag(n) == .fn_decl) t.nodeData(n).node_and_node[0] else n;
            for (t.getNodeSource(proto)) |c| {
                if (!std.ascii.isWhitespace(c)) try out.writeByte(c);
            }
            try out.writeByte('\n');
        }
    }
    try out.print("{s}\tfields\t{d}\n", .{ prefix, n_fields });
}

pub fn main(init: std.process.Init) !void {
    const a = init.arena.allocator();
    var buf: [65536]u8 = undefined;
    var fw = std.Io.File.stdout().writer(init.io, &buf);
    const args = try init.minimal.args.toSlice(a);
    for (args[1..]) |path| {
        const text = try std.Io.Dir.cwd().readFileAlloc(init.io, path, a, .unlimited);
        const tree = try Ast.parse(a, try a.dupeSentinel(u8, text, 0), .{});
        if (tree.errors.len != 0) {
            std.debug.print("unparsed\t{s}\n", .{path});
            continue;
        }
        try walk(&fw.interface, &tree, tree.rootDecls(), path, a);
    }
    try fw.interface.flush();
}
