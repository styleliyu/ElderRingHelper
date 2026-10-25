// Read only the exact original-game icon binder; never write into the game.
using System.Collections;
using System.Numerics;
using System.Reflection;
using System.Runtime.Loader;
using System.Security.Cryptography;
using System.Text.Json;
using System.Text.RegularExpressions;

if (args.Length != 4) throw new ArgumentException("<library-root> <game-root> <output> <list|@icon-ids-file>");
string lib = Path.GetFullPath(args[0]), game = Path.GetFullPath(args[1]), output = Path.GetFullPath(args[2]);
if (output.Equals(game, StringComparison.OrdinalIgnoreCase) || output.StartsWith(game + Path.DirectorySeparatorChar, StringComparison.OrdinalIgnoreCase))
    throw new ArgumentException("output must be outside the game installation");
string request = args[3].StartsWith("@") ? Path.GetFullPath(args[3][1..]) : args[3];
AssemblyLoadContext.Default.Resolving += (_, name) => File.Exists(Path.Combine(lib, name.Name + ".dll"))
    ? AssemblyLoadContext.Default.LoadFromAssemblyPath(Path.Combine(lib, name.Name + ".dll")) : null;
var library = AssemblyLoadContext.Default.LoadFromAssemblyPath(Path.Combine(lib, "SoulsFormats.dll"));
Environment.CurrentDirectory = lib;
Directory.CreateDirectory(output);
var paths = new[] { "/menu/hi/00_solo.tpfbhd", "/menu/hi/00_solo.tpfbdt" };
var archiveInputs = new List<object>();
using (var header = new MemoryStream(Decrypt(File.ReadAllBytes(Path.Combine(game, "Data0.bhd")), File.ReadAllText(Path.Combine(lib, "Data0.pem"))))) {
    var bhd = library.GetType("SoulsFormats.BHD5")!.GetMethod("Read")!.Invoke(null,
        new object[] { header, Enum.Parse(library.GetType("SoulsFormats.BHD5+Game")!, "EldenRing") })!;
    using var archive = File.OpenRead(Path.Combine(game, "Data0.bdt"));
    var found = new HashSet<string>();
    foreach (var bucket in Items(Get(bhd, "Buckets"))) foreach (var entry in Items(bucket)) {
        string? name = paths.FirstOrDefault(path => HashPath(path) == Convert.ToUInt64(Get(entry, "FileNameHash")));
        if (name == null) continue;
        if (!found.Add(name)) throw new InvalidDataException("duplicate archive path: " + name);
        string destination = Path.Combine(output, Path.GetFileName(name));
        // Always re-read the source: do not silently reuse an old binder after a game update.
        byte[] data = (byte[])entry.GetType().GetMethod("ReadFile")!.Invoke(entry, new object[] { archive })!;
        if (File.Exists(destination)) {
            if (!File.ReadAllBytes(destination).AsSpan().SequenceEqual(data)) throw new InvalidDataException("existing binder differs: choose a fresh output");
        } else {
            using var target = new FileStream(destination, FileMode.CreateNew);
            target.Write(data);
        }
        archiveInputs.Add(new { archive = "Data0", path = name, bytes = data.Length });
    }
    if (found.Count != paths.Length) throw new InvalidDataException("required original-game binder not found");
}
var binder = library.GetType("SoulsFormats.BXF4")!.GetMethod("Read", BindingFlags.Public | BindingFlags.Static | BindingFlags.FlattenHierarchy,
    null, new[] { typeof(string), typeof(string) }, null)!.Invoke(null,
    new object[] { Path.Combine(output, "00_solo.tpfbhd"), Path.Combine(output, "00_solo.tpfbdt") })!;
var files = Items(Get(binder, "Files")).ToArray();
Save("binder-inventory.json", new { archive_inputs = archiveInputs, entries = files.Select(file => new { name = Get(file, "Name"), bytes = ((byte[])Get(file, "Bytes")).Length }) });
if (args[3] == "list") { Console.WriteLine($"{files.Length} binder entries; see binder-inventory.json"); return; }
if (!args[3].StartsWith("@")) throw new ArgumentException("expected list or @icon-ids-file");
var wanted = File.ReadAllLines(request).Where(line => !string.IsNullOrWhiteSpace(line)).Select(int.Parse).ToHashSet();
var records = new List<object>();
var matched = new HashSet<int>();
var pattern = new Regex(@"^MENU_Knowledge_(\d+)\.tpf(?:\.dcx)?$", RegexOptions.IgnoreCase);
Directory.CreateDirectory(Path.Combine(output, "dds"));
foreach (var file in files) {
    string entryName = (string)Get(file, "Name");
    var match = pattern.Match(Path.GetFileName(entryName.Replace('\\', '/')));
    if (!match.Success || !wanted.Contains(int.Parse(match.Groups[1].Value))) continue;
    int iconId = int.Parse(match.Groups[1].Value);
    if (!matched.Add(iconId)) throw new InvalidDataException("ambiguous icon entry: " + iconId);
    var tpf = library.GetType("SoulsFormats.TPF")!.GetMethod("Read", BindingFlags.Public | BindingFlags.Static | BindingFlags.FlattenHierarchy,
        null, new[] { typeof(byte[]) }, null)!.Invoke(null, new[] { Get(file, "Bytes") })!;
    var textures = Items(Get(tpf, "Textures")).ToArray();
    if (textures.Length != 1) throw new InvalidDataException("expected one texture per icon: " + entryName);
    var texture = textures[0];
    string relative = $"dds/{iconId:D5}.dds";
    byte[] bytes = (byte[])Get(texture, "Bytes");
    string destination = Path.Combine(output, relative);
    if (File.Exists(destination)) {
        if (!File.ReadAllBytes(destination).AsSpan().SequenceEqual(bytes)) throw new InvalidDataException("existing DDS differs: " + relative);
    } else {
        using var target = new FileStream(destination, FileMode.CreateNew);
        target.Write(bytes);
    }
    records.Add(new { icon_id = iconId, archive = "Data0", binder = paths, entry = entryName,
        texture = Get(texture, "Name"), dds_path = relative, bytes = bytes.Length });
}
Save("extracted.json", new { requested = wanted.Count, extracted = records.Count,
    missing_icon_ids = wanted.Except(matched).OrderBy(id => id), textures = records,
    source_files = new[] { "Data0.bhd", "Data0.bdt", "regulation.bin" }.Select(name => {
        var info = new FileInfo(Path.Combine(game, name));
        return new { name, bytes = info.Length, modified_utc = info.LastWriteTimeUtc };
    }) });
Console.WriteLine($"{records.Count}/{wanted.Count} exact icon textures extracted");

void Save(string name, object value) => File.WriteAllText(Path.Combine(output, name), JsonSerializer.Serialize(value, new JsonSerializerOptions { WriteIndented = true }));
static object Get(object value, string name) => value.GetType().GetProperty(name)?.GetValue(value) ?? value.GetType().GetField(name)?.GetValue(value) ?? throw new InvalidDataException(name);
static IEnumerable<object> Items(object value) => ((IEnumerable)value).Cast<object>();
static ulong HashPath(string path) { ulong hash = 0; foreach (char c in path.ToLowerInvariant()) hash = unchecked(hash * 0x85 + c); return hash; }
static byte[] Decrypt(byte[] input, string pem) {
    using var rsa = RSA.Create(); rsa.ImportFromPem(pem); var key = rsa.ExportParameters(false);
    int size = key.Modulus!.Length;
    if (input.Length % size != 0) throw new InvalidDataException("invalid RSA header length");
    var result = new byte[input.Length / size * (size - 1)];
    var modulus = new BigInteger(key.Modulus, true, true); var exponent = new BigInteger(key.Exponent!, true, true);
    for (int i = 0; i < input.Length; i += size) {
        var decoded = BigInteger.ModPow(new BigInteger(input.AsSpan(i, size), true, true), exponent, modulus).ToByteArray(true, true);
        decoded.CopyTo(result, i / size * (size - 1) + size - 1 - decoded.Length);
    }
    return result;
}
