// Export original ESD state graphs without modifying or running game scripts.
using System.Collections;
using System.Numerics;
using System.Reflection;
using System.Runtime.Loader;
using System.Security.Cryptography;
using System.Text.Json;

if (args.Length != 3) throw new ArgumentException("<library-root> <game-root> <output-directory>");
string lib = Path.GetFullPath(args[0]), game = Path.GetFullPath(args[1]), output = Path.GetFullPath(args[2]);
if (Directory.Exists(output)) throw new IOException("Output already exists");
AssemblyLoadContext.Default.Resolving += (_, name) => File.Exists(Path.Combine(lib,name.Name+".dll")) ? AssemblyLoadContext.Default.LoadFromAssemblyPath(Path.Combine(lib,name.Name+".dll")) : null;
var library = AssemblyLoadContext.Default.LoadFromAssemblyPath(Path.Combine(lib,"SoulsFormats.dll"));
Environment.CurrentDirectory = lib;
Directory.CreateDirectory(output);
var type = library.GetType("SoulsFormats.BHD5")!;
var wanted = new Dictionary<ulong,string>();
var entries = new Dictionary<ulong,(string archive,object entry)>();
var manifest = new List<object>();
foreach (string archive in new[]{"Data0","Data1","Data2","Data3","DLC"}) {
    byte[] encrypted = File.ReadAllBytes(Path.Combine(game,archive+".bhd"));
    using var header = new MemoryStream(Decrypt(encrypted,File.ReadAllText(Path.Combine(lib,archive+".pem"))));
    var bhd = type.GetMethod("Read")!.Invoke(null,new object[]{header,Enum.Parse(library.GetType("SoulsFormats.BHD5+Game")!,"EldenRing")})!;
    foreach(var bucket in Items(Get(bhd,"Buckets"))) foreach(var entry in Items(bucket)) entries[Convert.ToUInt64(Get(entry,"FileNameHash"))]=(archive,entry);
    foreach(string line in File.ReadLines(Path.Combine(lib,archive+".txt"))) {
        string path=line.Trim();
        if(path.StartsWith("/script/talk/") && path.EndsWith(".talkesdbnd.dcx")) wanted[HashPath(path)]=path;
    }
    manifest.Add(new{archive,header_sha256=Hash(encrypted),data_size=new FileInfo(Path.Combine(game,archive+".bdt")).Length});
}
using var graphs = new StreamWriter(Path.Combine(output,"state-graphs.jsonl"),false,new System.Text.UTF8Encoding(false));
var sources = new List<object>();
int count=0;
foreach(var pair in wanted.OrderBy(item=>item.Value)) {
    if(!entries.TryGetValue(pair.Key,out var record)) continue;
    using var archive=File.OpenRead(Path.Combine(game,record.archive+".bdt"));
    byte[] data=(byte[])record.entry.GetType().GetMethod("ReadFile")!.Invoke(record.entry,new object[]{archive})!;
    string hash=Hash(data);
    sources.Add(new{path=pair.Value,sha256=hash,archive=record.archive});
    var binder=Read("SoulsFormats.BND4",data);
    foreach(var file in Items(Get(binder,"Files"))) {
        string name=Path.GetFileName((string)Get(file,"Name"));
        if(!name.EndsWith(".esd")) continue;
        byte[] bytes=(byte[])Get(file,"Bytes");
        var esd=Read("SoulsFormats.ESD",bytes);
        var groups=new List<object>();
        foreach(var group in Items(Get(esd,"StateGroups"))) {
            var states=new List<object>();
            foreach(var statePair in Items(Get(group,"Value"))) {
                var state=Get(statePair,"Value");
                states.Add(new{id=Get(statePair,"Key"),entry=Commands(Get(state,"EntryCommands")),exit=Commands(Get(state,"ExitCommands")),
                    tick=Commands(Get(state,"WhileCommands")),conditions=Items(Get(state,"Conditions")).Select(Condition).ToArray()});
            }
            groups.Add(new{id=Get(group,"Key"),states});
        }
        graphs.WriteLine(JsonSerializer.Serialize(new{map_id=Path.GetFileName(pair.Value).Split('.')[0],talk_name=name,asset_path=pair.Value,asset_sha256=hash,esd_sha256=Hash(bytes),groups}));
        count++;
    }
}
File.WriteAllText(Path.Combine(output,"manifest.json"),JsonSerializer.Serialize(new{schema_version=1,game,archives=manifest,sources,esd_count=count,visibility="local_only"}));
Console.WriteLine($"Exported {count} ESD graphs from {sources.Count} original archives");

object Read(string typeName,byte[] bytes)=>library.GetType(typeName)!.GetMethod("Read",BindingFlags.Public|BindingFlags.Static|BindingFlags.FlattenHierarchy,null,new[]{typeof(byte[])},null)!.Invoke(null,new object[]{bytes})!;
static object[] Commands(object value)=>Items(value).Select(c=>(object)new{bank=Get(c,"CommandBank"),id=Get(c,"CommandID"),args=Items(Get(c,"Arguments")).Select(a=>Convert.ToBase64String((byte[])a)).ToArray()}).ToArray();
static object Condition(object c)=>new{target=c.GetType().GetField("TargetState")?.GetValue(c) ?? c.GetType().GetProperty("TargetState")?.GetValue(c),expression=Convert.ToBase64String((byte[])Get(c,"Evaluator")),commands=Commands(Get(c,"PassCommands")),children=Items(Get(c,"Subconditions")).Select(Condition).ToArray()};
static object Get(object value,string name)=>value.GetType().GetProperty(name)?.GetValue(value) ?? value.GetType().GetField(name)?.GetValue(value) ?? throw new InvalidDataException(name);
static IEnumerable<object> Items(object value)=>((IEnumerable)value).Cast<object>();
static string Hash(byte[] value)=>Convert.ToHexString(SHA256.HashData(value)).ToLowerInvariant();
static ulong HashPath(string path){ulong hash=0;foreach(char c in path.ToLowerInvariant())hash=unchecked(hash*0x85+c);return hash;}
static byte[] Decrypt(byte[] input,string pem){
    using var rsa=RSA.Create();rsa.ImportFromPem(pem);var key=rsa.ExportParameters(false);int size=key.Modulus!.Length;
    if(input.Length%size!=0)throw new InvalidDataException("Invalid RSA blocks");
    var result=new byte[input.Length/size*(size-1)];var modulus=new BigInteger(key.Modulus,true,true);var exponent=new BigInteger(key.Exponent!,true,true);
    for(int i=0;i<input.Length;i+=size){var decoded=BigInteger.ModPow(new BigInteger(input.AsSpan(i,size),true,true),exponent,modulus).ToByteArray(true,true);decoded.CopyTo(result,i/size*(size-1)+size-1-decoded.Length);}return result;
}
