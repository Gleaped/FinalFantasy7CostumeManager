using CUE4Parse.FileProvider;
using CUE4Parse.UE4.Versions;
using CUE4Parse.Encryption.Aes;
using CUE4Parse.UE4.Objects.Core.Misc;
using CUE4Parse.UE4.Assets;
using CUE4Parse.UE4.Assets.Exports.SkeletalMesh;
using CUE4Parse.MappingsProvider.Usmap;
using Wardrobe;

var dir = args[0];
var game = args[1] == "rebirth" ? EGame.GAME_FinalFantasy7Rebirth : EGame.GAME_FinalFantasy7Remake;
ObjectTypeRegistry.RegisterClass("SkeletalMesh", typeof(FF7RSkeletalMesh));
var provider = new DefaultFileProvider(dir, SearchOption.AllDirectories, new VersionContainer(game));
provider.Initialize();
// WARDROBE_AES: the user's own key for their installed game (hex); never stored or shipped here
var aes = Environment.GetEnvironmentVariable("WARDROBE_AES");
provider.SubmitKey(new FGuid(), string.IsNullOrWhiteSpace(aes) ? new FAesKey(new byte[32]) : new FAesKey(aes.Trim()));
if (args.Length > 2 && args[2] == "keycheck") { Console.WriteLine($"files: {provider.Files.Count}"); return; }
provider.MappingsContainer = new FileUsmapTypeMappingsProvider(EmptyUsmap.Write(Path.Combine(Path.GetTempPath(), "wardrobe_empty.usmap"), FF7RSkeletalMesh.ForceColors));
Console.WriteLine($"files: {provider.Files.Count}");
if (args.Length == 2) foreach (var k in provider.Files.Keys.Where(k => k.Contains(args.Length > 1 && Environment.GetEnvironmentVariable("WARDROBE_FILTER") is string f ? f : "PC0005_00_Yuffie_Standard/Model"))) Console.WriteLine("  " + k);
if (args.Length > 2 && args[2] == "extract") {
  // extract <filter> <outdir>: raw package files, for the Python side
  // optional args[5]: a regex the path must also match (e.g. only textures and materials)
  var only = args.Length > 5 ? new System.Text.RegularExpressions.Regex(args[5], System.Text.RegularExpressions.RegexOptions.IgnoreCase) : null;
  foreach (var (k, f) in provider.Files.Where(kv => kv.Key.Contains(args[3], StringComparison.OrdinalIgnoreCase) && (only == null || only.IsMatch(kv.Key)))) {
    var o = Path.Combine(args[4], k.Replace('/', Path.DirectorySeparatorChar));
    Directory.CreateDirectory(Path.GetDirectoryName(o)!); File.WriteAllBytes(o, f.Read()); Console.WriteLine("  " + k);
  }
  return;
}
if (args.Length > 2 && args[2] == "json") {
  // json <packagePath> <outfile>: every export as JSON (tagged-property assets such as Bonamik)
  var pkg = provider.LoadPackage(args[3]);
  File.WriteAllText(args[4], Newtonsoft.Json.JsonConvert.SerializeObject(pkg.GetExports(), Newtonsoft.Json.Formatting.Indented));
  Console.WriteLine("  wrote " + args[4]);
  return;
}
if (args.Length > 2) {
  var mesh = provider.LoadPackageObject<USkeletalMesh>(args[2]);
  Console.WriteLine($"type {mesh.GetType().Name} native@{FF7RSkeletalMesh.LastNativeStart} rs {mesh.ReferenceSkeleton != null} mats {mesh.SkeletalMaterials?.Length} lods {mesh.LODModels?.Length}");
  var rs = mesh.ReferenceSkeleton;
  Console.WriteLine($"native@{FF7RSkeletalMesh.LastNativeStart} bones {rs.FinalRefBoneInfo.Length} mats {mesh.Materials.Length} lods {mesh.LODModels?.Length}");
  foreach (var m in mesh.SkeletalMaterials) Console.WriteLine($"  mat {m.MaterialSlotName} -> {m.MaterialInterface}");
  foreach (var lod in mesh.LODModels!) {
    Console.WriteLine($"LOD verts {lod.NumVertices} uv {lod.NumTexCoords} sections {lod.Sections.Length} idx {lod.Indices?.Length ?? 0} gpuskin {(lod.VertexBufferGPUSkin?.VertsHalf?.Length ?? 0)}+{(lod.VertexBufferGPUSkin?.VertsFloat?.Length ?? 0)} color {lod.ColorVertexBuffer?.Data?.Length ?? 0}");
    foreach (var s in lod.Sections) Console.WriteLine($"   mat {s.MaterialIndex} base {s.BaseIndex} tris {s.NumTriangles} bonemap {s.BoneMap.Length} verts {s.NumVertices}");
  }
  if (args.Length > 3) Export.Run(mesh, args[3]);
  for (int i = 0; i < Math.Min(8, rs.FinalRefBoneInfo.Length); i++) Console.WriteLine($"  bone {rs.FinalRefBoneInfo[i].Name} p{rs.FinalRefBoneInfo[i].ParentIndex} {rs.FinalRefBonePose[i].Translation} {rs.FinalRefBonePose[i].Rotation}");
}
