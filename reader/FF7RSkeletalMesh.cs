using CUE4Parse.UE4.Assets.Exports.SkeletalMesh;
using CUE4Parse.UE4.Assets.Readers;
using CUE4Parse.UE4.Readers;

namespace Wardrobe;

/// FF7 Remake cooks with unversioned properties but no public .usmap exists.
/// Skip the tagged block (we only need the native mesh data) by locating the
/// strip flags + import bounds that start the native part, then hand CUE4Parse
/// an archive whose property header is empty.
public class FF7RSkeletalMesh : USkeletalMesh
{
    public static long LastNativeStart; public static int LastPrefix;
    public static bool ForceColors = Environment.GetEnvironmentVariable("WARDROBE_COLORS") == "1";

    public override void Deserialize(FAssetArchive Ar, long validPos)
    {
        if (!Ar.HasUnversionedProperties) { base.Deserialize(Ar, validPos); return; }
        var start = Ar.Position;
        Console.Error.WriteLine($"[ff7r] deserialize start {start} valid {validPos}");
        var data = Ar.ReadBytes((int)(validPos - start));
        Exception? last = null;
        foreach (var cand in FindBoundsCandidates(data))
        foreach (var pre in ForceColors ? new[] { 7 } : new[] { 6, 2 })
        {
            var buf = new byte[pre + data.Length - cand];
            buf[0] = 0x00; buf[1] = 0x01;            // one empty, final fragment; then bSerializeGuid = false
            if (ForceColors) { buf[1] = 0x03; buf[2] = 1; } // one value (bHasVertexColors = true)
            Buffer.BlockCopy(data, cand, buf, pre, data.Length - cand);
            var inner = new FAssetArchive(new FByteArchive("ff7r", buf, Ar.Versions), Ar.Owner, (int)(Ar.AbsoluteOffset + start + cand - pre));
            try
            {
                base.Deserialize(inner, buf.Length);
                if (LODModels is { Length: > 0 } && LODModels[0].NumVertices > 0) { LastNativeStart = start + cand; LastPrefix = pre; return; }
            }
            catch (Exception e) { last = e; if (Environment.GetEnvironmentVariable("WARDROBE_DEBUG") != null) Console.Error.WriteLine($"[ff7r] cand {cand}/{pre}: {e}"); }
        }
        throw new InvalidDataException("No native mesh block found", last);
    }

    static IEnumerable<int> FindBoundsCandidates(byte[] d)
    {
        for (int i = 0; i + 2 + 28 + 4 <= d.Length; i++)
        {
            float ex = BitConverter.ToSingle(d, i + 14), ey = BitConverter.ToSingle(d, i + 18), ez = BitConverter.ToSingle(d, i + 22), r = BitConverter.ToSingle(d, i + 26);
            if (!(ex > 1 && ey > 1 && ez > 1 && ex < 1e5 && ey < 1e5 && ez < 1e5)) continue;
            var n = MathF.Sqrt(ex * ex + ey * ey + ez * ez);
            if (MathF.Abs(n - r) > 0.02f * r) continue;
            int mats = BitConverter.ToInt32(d, i + 30);
            if (mats < 1 || mats > 256) continue;
            yield return i;
        }
    }
}
