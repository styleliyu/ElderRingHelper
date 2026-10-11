// Read-only, exact-name extraction of map textures from the user's game.
using System.Collections;
using System.Numerics;
using System.Reflection;
using System.Runtime.Loader;
using System.Security.Cryptography;
using System.Text.Json;

if (args.Length != 4) throw new ArgumentException("<library-root> <game-root> <output> <tile-name-or-list>");
string lib = Path.GetFullPath(args[0]), game = Path.GetFullPath(args[1]), output = Path.GetFullPath(args[2]);
AssemblyLoadContext.Default.Resolving += (_, name) => File.Exists(Path.Combine(lib, name.Name + ".dll"))
    ? AssemblyLoadContext.Default.LoadFromAssemblyPath(Path.Combine(lib, name.Name + ".dll")) : null;
var library = AssemblyLoadContext.Default.LoadFromAssemblyPath(Path.Combine(lib, "SoulsFormats.dll"));
Environment.CurrentDirectory = lib;
Directory.CreateDirectory(output);
var type = library.GetType("SoulsFormats.BHD5")!;
using var header = new MemoryStream(Decrypt(File.ReadAllBytes(Path.Combine(game,"Data0.bhd")), File.ReadAllText(Path.Combine(lib,"Data0.pem"))));
var bhd = type.GetMethod("Read")!.Invoke(null, new object[] { header, Enum.Parse(library.GetType("SoulsFormats.BHD5+Game")!, "EldenRing") })!;
using var archive = File.OpenRead(Path.Combine(game,"Data0.bdt"));
var wanted = new[] { "/menu/71_maptile.tpfbhd", "/menu/71_maptile.tpfbdt", "/menu/71_maptile.mtmskbnd.dcx" };
foreach (var bucket in Items(Get(bhd,"Buckets"))) foreach (var entry in Items(bucket)) {
    ulong hash = Convert.ToUInt64(Get(entry,"FileNameHash"));
    string? name = wanted.FirstOrDefault(path => HashPath(path) == hash);
    if (name == null) continue;
    string destination = Path.Combine(output,Path.GetFileName(name));
    if (!File.Exists(destination)) {
        byte[] data = (byte[])entry.GetType().GetMethod("ReadFile")!.Invoke(entry,new object[]{archive})!;
        using var target = new FileStream(destination,FileMode.CreateNew);
        target.Write(data);
    }
}
var maskType = library.GetType("SoulsFormats.BND4")!;
var maskBinder = maskType.GetMethod("Read",BindingFlags.Public|BindingFlags.Static|BindingFlags.FlattenHierarchy,null,new[]{typeof(string)},null)!.Invoke(null,new object[]{Path.Combine(output,"71_maptile.mtmskbnd.dcx")})!;
foreach (var file in Items(Get(maskBinder,"Files"))) {
    string name = Path.GetFileName((string)Get(file,"Name"));
    if (!name.EndsWith(".mtmsk",StringComparison.OrdinalIgnoreCase)) continue;
    string destination = Path.Combine(output,name);
    if (!File.Exists(destination)) File.WriteAllBytes(destination,(byte[])Get(file,"Bytes"));
}
var bxfType = library.GetType("SoulsFormats.BXF4")!;
var read = bxfType.GetMethod("Read", BindingFlags.Public|BindingFlags.Static|BindingFlags.FlattenHierarchy, null, new[]{typeof(string),typeof(string)},null)!;
var binder = read.Invoke(null,new object[]{Path.Combine(output,"71_maptile.tpfbhd"),Path.Combine(output,"71_maptile.tpfbdt")})!;
var files = Items(Get(binder,"Files")).ToArray();
File.WriteAllText(Path.Combine(output,"tiles.json"),JsonSerializer.Serialize(files.Select(file => new { name=Get(file,"Name"), size=((byte[])Get(file,"Bytes")).Length })));
if (args[3] == "list") { Console.WriteLine($"{files.Length} tile files; see tiles.json"); return; }
var requests = args[3].StartsWith("@") ? File.ReadAllLines(args[3][1..]).Where(line => !string.IsNullOrWhiteSpace(line)).ToHashSet(StringComparer.OrdinalIgnoreCase) : new HashSet<string>(StringComparer.OrdinalIgnoreCase){args[3]};
var selected = files.Where(file => requests.Contains(Path.GetFileName((string)Get(file,"Name")))).ToArray();
if (selected.Length != requests.Count) throw new InvalidDataException($"Expected {requests.Count} exact tiles, matched {selected.Length}");
var tpfType = library.GetType("SoulsFormats.TPF")!;
foreach (var selectedFile in selected) {
var tpf = tpfType.GetMethod("Read",BindingFlags.Public|BindingFlags.Static|BindingFlags.FlattenHierarchy,null,new[]{typeof(byte[])},null)!.Invoke(null,new[]{Get(selectedFile,"Bytes")})!;
foreach (var texture in Items(Get(tpf,"Textures"))) {
    string name = Path.GetFileName((string)Get(texture,"Name"));
    if (string.IsNullOrEmpty(name)) throw new InvalidDataException("missing texture name");
    string destination = Path.Combine(output,name+".dds");
    using var target = new FileStream(destination,FileMode.CreateNew);
    target.Write((byte[])Get(texture,"Bytes"));
}
}
Console.WriteLine($"Extracted {selected.Length} requested map textures");

static object Get(object value,string name) => value.GetType().GetProperty(name)?.GetValue(value) ?? value.GetType().GetField(name)?.GetValue(value) ?? throw new InvalidDataException(name);
static IEnumerable<object> Items(object value) => ((IEnumerable)value).Cast<object>();
static ulong HashPath(string path) { ulong hash=0; foreach(char c in path.ToLowerInvariant()) hash=unchecked(hash*0x85+c); return hash; }
static byte[] Decrypt(byte[] input,string pem) {
    using var rsa=RSA.Create(); rsa.ImportFromPem(pem); var key=rsa.ExportParameters(false);
    int size=key.Modulus!.Length; var result=new byte[input.Length/size*(size-1)];
    var modulus=new BigInteger(key.Modulus,true,true);var exponent=new BigInteger(key.Exponent!,true,true);
    for(int i=0;i<input.Length;i+=size) {
        var decoded=BigInteger.ModPow(new BigInteger(input.AsSpan(i,size),true,true),exponent,modulus).ToByteArray(true,true);
        decoded.CopyTo(result,i/size*(size-1)+size-1-decoded.Length);
    }
    return result;
}
