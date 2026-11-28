namespace Wardrobe;
/// Minimal .usmap. With colors=true it declares SkeletalMesh.bHasVertexColors (index 0),
/// so a synthetic unversioned header can switch on the vertex color buffer read.
static class EmptyUsmap
{
    public static string Write(string path, bool colors = false)
    {
        var ms = new MemoryStream(); var b = new BinaryWriter(ms);
        if (!colors) { b.Write(0); b.Write(0); b.Write(0); }
        else
        {
            string[] names = { "SkeletalMesh", "bHasVertexColors" };
            b.Write(names.Length); foreach (var n in names) { b.Write((byte)n.Length); b.Write(System.Text.Encoding.ASCII.GetBytes(n)); }
            b.Write(0);                                   // enums
            b.Write(1);                                   // structs
            b.Write(0); b.Write(-1); b.Write((ushort)1); b.Write((ushort)1);
            b.Write((ushort)0); b.Write((byte)1); b.Write(1); b.Write((byte)1); // idx0, dim1, name, BoolProperty
        }
        b.Flush(); var body = ms.ToArray();
        using var w = new BinaryWriter(File.Create(path));
        w.Write((ushort)0x30C4); w.Write((byte)0); w.Write((byte)0);
        w.Write((uint)body.Length); w.Write((uint)body.Length);
        w.Write(body);
        return path;
    }
}
