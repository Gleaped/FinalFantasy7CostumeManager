using System.Text.Json;
using CUE4Parse.UE4.Assets.Exports.SkeletalMesh;

namespace Wardrobe;

/// Dumps a skeletal mesh's LOD0 + reference skeleton to a neutral intermediate:
/// mesh.json (skeleton, materials, sections) and raw little-endian buffers.
public static class Export
{
    public const int MaxInf = 12;

    public static void Run(USkeletalMesh mesh, string outDir)
    {
        Directory.CreateDirectory(outDir);
        var rs = mesh.ReferenceSkeleton;
        var lod = mesh.LODModels![0];
        var gpu = lod.VertexBufferGPUSkin;
        FSkelMeshVertexBase[] verts = gpu.VertsHalf is { Length: > 0 } ? gpu.VertsHalf : gpu.VertsFloat;
        int n = verts.Length, nuv = lod.NumTexCoords;

        using (var pos = new BinaryWriter(File.Create(Path.Combine(outDir, "pos.f32"))))
        using (var nrm = new BinaryWriter(File.Create(Path.Combine(outDir, "tangent.u32"))))
        using (var uv = new BinaryWriter(File.Create(Path.Combine(outDir, "uv.f32"))))
        using (var bi = new BinaryWriter(File.Create(Path.Combine(outDir, "bone.u16"))))
        using (var bw = new BinaryWriter(File.Create(Path.Combine(outDir, "weight.u16"))))
        {
            var vSection = new int[n];
            for (int s = 0; s < lod.Sections.Length; s++)
            {
                var sec = lod.Sections[s];
                for (int v = (int)sec.BaseVertexIndex; v < sec.BaseVertexIndex + sec.NumVertices && v < n; v++) vSection[v] = s;
            }
            for (int v = 0; v < n; v++)
            {
                var vx = verts[v];
                pos.Write(vx.Pos.X); pos.Write(vx.Pos.Y); pos.Write(vx.Pos.Z);
                nrm.Write(vx.Normal[0].Data); nrm.Write(vx.Normal[2].Data);
                for (int t = 0; t < nuv; t++) { uv.Write(vx.UVs[t].U); uv.Write(vx.UVs[t].V); }
                var map = lod.Sections[vSection[v]].BoneMap;
                for (int k = 0; k < MaxInf; k++)
                {
                    ushort w = 0, b = 0;
                    if (vx.Infs != null && k < vx.Infs.BoneIndex.Length)
                    {
                        w = vx.Infs.BoneWeight[k];
                        var local = vx.Infs.BoneIndex[k];
                        b = local < map.Length ? map[local] : (ushort)0;
                    }
                    bi.Write(b); bw.Write(w);
                }
            }
        }
        var idx = lod.Indices!;
        using (var ib = new BinaryWriter(File.Create(Path.Combine(outDir, "index.u32"))))
            for (int i = 0; i < idx.Length; i++) ib.Write((uint)idx[i]);
        if (lod.ColorVertexBuffer?.Data is { Length: > 0 } col)
            using (var cb = new BinaryWriter(File.Create(Path.Combine(outDir, "color.u8"))))
                foreach (var c in col) { cb.Write(c.R); cb.Write(c.G); cb.Write(c.B); cb.Write(c.A); }

        var meta = new
        {
            name = mesh.Name,
            path = mesh.GetPathName(),
            vertices = n,
            uvSets = nuv,
            indices = idx.Length,
            weight16 = verts.Length > 0 && verts[0].Infs?.bUse16BitBoneWeight == true,
            influences = verts.Length > 0 ? verts[0].Infs?.BoneIndex.Length ?? 0 : 0,
            hasColor = lod.ColorVertexBuffer?.Data is { Length: > 0 },
            materials = mesh.SkeletalMaterials.Select(m => new { slot = m.MaterialSlotName.Text, imported = m.ImportedMaterialSlotName?.Text, material = m.MaterialInterface?.ToString() }).ToArray(),
            sections = lod.Sections.Select(s => new { material = (int)s.MaterialIndex, baseIndex = s.BaseIndex, triangles = s.NumTriangles, baseVertex = s.BaseVertexIndex, vertices = s.NumVertices, maxInfluences = s.MaxBoneInfluences, castShadow = s.bCastShadow, boneMap = s.BoneMap }).ToArray(),
            bones = Enumerable.Range(0, rs.FinalRefBoneInfo.Length).Select(i => new
            {
                name = rs.FinalRefBoneInfo[i].Name.Text,
                parent = rs.FinalRefBoneInfo[i].ParentIndex,
                t = new[] { rs.FinalRefBonePose[i].Translation.X, rs.FinalRefBonePose[i].Translation.Y, rs.FinalRefBonePose[i].Translation.Z },
                q = new[] { rs.FinalRefBonePose[i].Rotation.X, rs.FinalRefBonePose[i].Rotation.Y, rs.FinalRefBonePose[i].Rotation.Z, rs.FinalRefBonePose[i].Rotation.W },
                s = new[] { rs.FinalRefBonePose[i].Scale3D.X, rs.FinalRefBonePose[i].Scale3D.Y, rs.FinalRefBonePose[i].Scale3D.Z },
            }).ToArray(),
        };
        File.WriteAllText(Path.Combine(outDir, "mesh.json"), JsonSerializer.Serialize(meta, new JsonSerializerOptions { WriteIndented = true }));
        Console.WriteLine($"exported {n} verts, {idx.Length} indices, {rs.FinalRefBoneInfo.Length} bones -> {outDir}");
    }
}
