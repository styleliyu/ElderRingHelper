using System.Reflection;
using System.Runtime.Loader;
using System.Collections;
using System.Numerics;
using System.Security.Cryptography;
using System.Text.Json;
using System.Xml.Linq;

if (args.Length < 2) throw new ArgumentException("probe <library-root> | extract <library-root> <game-root> <destination>");
string libraryRoot = Path.GetFullPath(args[1]);
AssemblyLoadContext.Default.Resolving += (_, name) => {
    string path = Path.Combine(libraryRoot, name.Name + ".dll");
    return File.Exists(path) ? AssemblyLoadContext.Default.LoadFromAssemblyPath(path) : null;
};
var library = AssemblyLoadContext.Default.LoadFromAssemblyPath(Path.Combine(libraryRoot, "SoulsFormats.dll"));
Environment.CurrentDirectory = libraryRoot;
if (args[0] == "extract") {
    if (args.Length != 5) throw new ArgumentException("extract <library-root> <game-root> <destination> <warp-parameter>");
    Extract(library, libraryRoot, Path.GetFullPath(args[2]), Path.GetFullPath(args[3]), Path.GetFullPath(args[4]));
    return;
}
if (args[0] == "inspect") {
    if (args.Length != 6) throw new ArgumentException("inspect <library-root> <game-root> <destination> <warp-parameter> <comma-separated-maps>");
    Extract(library, libraryRoot, Path.GetFullPath(args[2]), Path.GetFullPath(args[3]), Path.GetFullPath(args[4]), args[5].Split(',').ToHashSet());
    return;
}
if (args[0] == "param") {
    if (args.Length != 5) throw new ArgumentException("param <library-root> <parameter> <definition> <destination>");
    if (File.Exists(args[4])) throw new IOException("destination exists");
    object param = Read(library, "SoulsFormats.PARAM", File.ReadAllBytes(args[2]));
    object definition = library.GetType("SoulsFormats.PARAMDEF")!.GetMethod("XmlDeserialize")!.Invoke(null, new object[] { args[3], false })!;
    param.GetType().GetMethod("ApplyParamdef")!.Invoke(param, new[] { definition });
    using var output = new StreamWriter(args[4]);
    foreach (object row in Items(Get(param, "Rows"))) {
        var values = Items(Get(row, "Cells")).ToDictionary(cell => (string)Get(Get(cell, "Def"), "InternalName"), cell => Get(cell, "Value"));
        values["id"] = Get(row, "ID");
        Emit(output, values);
    }
    return;
}
if (args[0] != "probe") throw new ArgumentException("unknown operation");
foreach (var type in library.GetTypes().Where(t => t.FullName!.Contains("BHD5") ||
    t.FullName!.Contains("MSBE+Part+Enemy") || t.FullName == "SoulsFormats.MSBE+Part+Asset" || t.FullName!.Contains("MSBE+Event+Treasure") ||
    t.FullName == "SoulsFormats.PARAM" || t.FullName == "SoulsFormats.PARAMDEF" ||
    t.FullName == "SoulsFormats.EMEVD" || t.FullName == "SoulsFormats.EMEVD+Instruction" || t.FullName == "SoulsFormats.EMEVD+Parameter" ||
    t.FullName == "SoulsFormats.ESD+State" || t.FullName == "SoulsFormats.ESD+CommandCall" || t.FullName == "SoulsFormats.ESD+Condition")) {
    Console.WriteLine(type.FullName);
    Console.WriteLine(string.Join(" ", type.GetProperties().Select(p => p.Name)));
    Console.WriteLine(string.Join(" ", type.GetFields().Select(p => p.Name)));
    Console.WriteLine(string.Join(" | ", type.GetMethods().Where(m => m.Name.StartsWith("Read") || m.Name.Contains("Paramdef") || m.Name == "XmlDeserialize").Select(m => m.ToString())));
}

static object Get(object value, string name) => value.GetType().GetProperty(name)?.GetValue(value)
    ?? value.GetType().GetField(name)?.GetValue(value) ?? throw new InvalidDataException("missing field " + name);
static IEnumerable<object> Items(object value) => ((IEnumerable)value).Cast<object>();
static string Hash(byte[] value) => Convert.ToHexString(SHA256.HashData(value)).ToLowerInvariant();
static ulong PathHash(string path) {
    ulong hash = 0;
    foreach (char character in path.Replace('\\', '/').ToLowerInvariant()) hash = unchecked(hash * 0x85 + character);
    return hash;
}
static byte[] Header(byte[] encrypted, string pem) {
    using var rsa = RSA.Create();
    rsa.ImportFromPem(pem);
    var key = rsa.ExportParameters(false);
    int block = key.Modulus!.Length;
    if (encrypted.Length % block != 0) throw new InvalidDataException("invalid RSA block length");
    var modulus = new BigInteger(key.Modulus, true, true);
    var exponent = new BigInteger(key.Exponent!, true, true);
    var output = new byte[encrypted.Length / block * (block - 1)];
    for (int start = 0; start < encrypted.Length; start += block) {
        var input = new BigInteger(encrypted.AsSpan(start, block), true, true);
        var decoded = BigInteger.ModPow(input, exponent, modulus).ToByteArray(true, true);
        if (decoded.Length > block - 1) throw new InvalidDataException("invalid decoded block");
        decoded.CopyTo(output, start / block * (block - 1) + block - 1 - decoded.Length);
    }
    return output;
}
static object Read(Assembly library, string type, byte[] data) {
    return library.GetType(type)!.GetMethod("Read", BindingFlags.Public | BindingFlags.Static | BindingFlags.FlattenHierarchy,
        null, new[] { typeof(byte[]) }, null)!.Invoke(null, new object[] { data })!;
}
static object Position(object part) {
    var value = Get(part, "Position");
    return new { x = Convert.ToSingle(Get(value, "X")), y = Convert.ToSingle(Get(value, "Y")), z = Convert.ToSingle(Get(value, "Z")) };
}
static void Emit(StreamWriter stream, object value) => stream.WriteLine(JsonSerializer.Serialize(value));
static void Extract(Assembly library, string libraryRoot, string gameRoot, string destination, string warpParameter, HashSet<string>? inspectMaps = null) {
    if (Directory.Exists(destination)) throw new IOException("destination exists");
    Directory.CreateDirectory(destination);
    // The separate sd archives contain sound; these archives carry maps/scripts.
    string[] archives = { "Data0", "Data1", "Data2", "Data3", "DLC" };
    string ArchivePath(string name, string suffix) => Path.Combine(gameRoot, name + suffix);
    var files = new Dictionary<ulong, (string archive, object entry)>();
    var names = new Dictionary<ulong, string>();
    var inputs = new List<object>();
    var graceEntities = XDocument.Load(warpParameter).Root!.Element("rows")!.Elements("row")
        .Where(row => row.Attribute("bonfireEntityId") != null).Select(row => uint.Parse(row.Attribute("bonfireEntityId")!.Value)).ToHashSet();
    var bhdType = library.GetType("SoulsFormats.BHD5")!;
    var gameType = library.GetType("SoulsFormats.BHD5+Game")!;
    foreach (string archive in archives) {
        byte[] encrypted = File.ReadAllBytes(ArchivePath(archive, ".bhd"));
        string keyPath = Path.Combine(libraryRoot, archive + ".pem");
        byte[] header = Header(encrypted, File.ReadAllText(keyPath));
        using var stream = new MemoryStream(header);
        object bhd = bhdType.GetMethod("Read")!.Invoke(null, new[] { stream, Enum.Parse(gameType, "EldenRing") })!;
        foreach (object bucket in Items(Get(bhd, "Buckets"))) foreach (object entry in Items(bucket))
            files[Convert.ToUInt64(Get(entry, "FileNameHash"))] = (archive, entry);
        foreach (string line in File.ReadLines(Path.Combine(libraryRoot, archive + ".txt"))) {
            string path = line.Trim();
            if ((path.StartsWith("/map/mapstudio/") && path.EndsWith(".msb.dcx")) ||
                (path.StartsWith("/event/") && path.EndsWith(".emevd.dcx")) ||
                (path.StartsWith("/script/talk/") && path.EndsWith(".talkesdbnd.dcx"))) {
                ulong hash = PathHash(path);
                if (names.TryGetValue(hash, out string? previous) && previous != path) throw new InvalidDataException("path hash collision");
                names[hash] = path;
            }
        }
        var dataInfo = new FileInfo(ArchivePath(archive, ".bdt"));
        inputs.Add(new { archive, header_sha256 = Hash(encrypted), data_size = dataInfo.Length,
                         data_last_write_utc = dataInfo.LastWriteTimeUtc });
        Console.WriteLine("indexed " + archive);
    }
    using var enemies = new StreamWriter(Path.Combine(destination, "npc-instances.jsonl"), false, new System.Text.UTF8Encoding(false));
    using var treasures = new StreamWriter(Path.Combine(destination, "treasures.jsonl"), false, new System.Text.UTF8Encoding(false));
    using var awards = new StreamWriter(Path.Combine(destination, "event-awards.jsonl"), false, new System.Text.UTF8Encoding(false));
    using var commands = new StreamWriter(Path.Combine(destination, "dialogue-commands.jsonl"), false, new System.Text.UTF8Encoding(false));
    using var graces = new StreamWriter(Path.Combine(destination, "grace-instances.jsonl"), false, new System.Text.UTF8Encoding(false));
    using var directItems = new StreamWriter(Path.Combine(destination, "direct-items.jsonl"), false, new System.Text.UTF8Encoding(false));
    using var dialogueCalls = new StreamWriter(Path.Combine(destination, "dialogue-calls.jsonl"), false, new System.Text.UTF8Encoding(false));
    using var eventLinks = new StreamWriter(Path.Combine(destination, "event-links.jsonl"), false, new System.Text.UTF8Encoding(false));
    using var initializers = new StreamWriter(Path.Combine(destination, "event-initializers.jsonl"), false, new System.Text.UTF8Encoding(false));
    using var assets = new StreamWriter(Path.Combine(destination, "asset-manifest.jsonl"), false, new System.Text.UTF8Encoding(false));
    using var errors = new StreamWriter(Path.Combine(destination, "parse-errors.jsonl"), false, new System.Text.UTF8Encoding(false));
    using var healthbars = new StreamWriter(Path.Combine(destination, "boss-healthbars.jsonl"), false, new System.Text.UTF8Encoding(false));
    using var inspection = inspectMaps == null ? null : new StreamWriter(Path.Combine(destination, "raw-instructions.jsonl"), false, new System.Text.UTF8Encoding(false));
    var streams = archives.ToDictionary(name => name, name => new FileStream(ArchivePath(name, ".bdt"), FileMode.Open, FileAccess.Read, FileShare.Read));
    var eventSources = new Dictionary<string, (object emevd, string path, string hash)>();
    string[] LinkedMaps(object emevd) {
        byte[] strings = (byte[])Get(emevd, "StringData");
        var maps = new List<string>();
        foreach (object offset in Items(Get(emevd, "LinkedFileOffsets"))) {
            int start = checked(Convert.ToInt32(offset));
            if (start < 0 || start >= strings.Length || start % 2 != 0) throw new InvalidDataException("invalid linked script offset");
            int end = start;
            while (end + 1 < strings.Length && (strings[end] != 0 || strings[end + 1] != 0)) end += 2;
            if (end + 1 >= strings.Length) throw new InvalidDataException("unterminated linked script name");
            string path = System.Text.Encoding.Unicode.GetString(strings, start, end - start);
            maps.Add(Path.GetFileName(path).Split('.')[0]);
        }
        return maps.Distinct().ToArray();
    }
    (string map, object ev)[] Targets(string map, long eventId, bool common) {
        // InitializeCommonEvent can reference a map-local event as well as a
        // linked common function. Require one exact native event ID match.
        var candidates = new[] { map }.Concat(LinkedMaps(eventSources[map].emevd));
        if (common) candidates = candidates.Append("common_func");
        return candidates.Distinct().Where(eventSources.ContainsKey)
            .SelectMany(name => Items(Get(eventSources[name].emevd, "Events"))
                .Where(ev => Convert.ToInt64(Get(ev, "ID")) == eventId).Select(ev => (name, ev))).ToArray();
    }
    try {
        int count = 0;
        foreach (var item in names.OrderBy(p => p.Value)) {
            if (inspectMaps != null && !inspectMaps.Contains(Path.GetFileName(item.Value).Split('.')[0])) continue;
            if (!files.TryGetValue(item.Key, out var value)) continue;
            byte[] data = (byte[])value.entry.GetType().GetMethod("ReadFile")!.Invoke(value.entry, new object[] { streams[value.archive] })!;
            string assetHash = Hash(data);
            Emit(assets, new { path = item.Value, archive = value.archive, sha256 = assetHash, bytes = data.Length,
                offset = Get(value.entry, "FileOffset"), padded_size = Get(value.entry, "PaddedFileSize") });
            string mapId = Path.GetFileName(item.Value).Split('.')[0];
            try {
                if (item.Value.EndsWith(".msb.dcx")) {
                    object msb = Read(library, "SoulsFormats.MSBE", data);
                    object parts = Get(msb, "Parts");
                    foreach (object asset in Items(Get(parts, "Assets"))) {
                        uint entityId = Convert.ToUInt32(Get(asset, "EntityID"));
                        if (entityId != 0 && graceEntities.Contains(entityId)) Emit(graces, new {
                            map_id = mapId, entity_id = entityId, part = Get(asset, "Name"), position = Position(asset),
                            asset_path = item.Value, asset_sha256 = assetHash });
                    }
                    foreach (object enemy in Items(Get(parts, "Enemies"))) Emit(enemies, new {
                        map_id = mapId, part = Get(enemy, "Name"), npc_param_id = Get(enemy, "NPCParamID"),
                        entity_id = Get(enemy, "EntityID"), talk_id = Get(enemy, "TalkID"),
                        entity_groups = enemy.GetType().GetProperty("EntityGroupIDs")?.GetValue(enemy),
                        chara_init_id = enemy.GetType().GetProperty("CharaInitID")?.GetValue(enemy),
                        position = Position(enemy), asset_path = item.Value, asset_sha256 = assetHash
                    });
                    var partPositions = Items(Get(parts, "Assets")).Concat(Items(Get(parts, "Enemies")))
                        .GroupBy(p => (string)Get(p, "Name")).ToDictionary(g => g.Key, g => g.ToArray());
                    foreach (object treasure in Items(Get(Get(msb, "Events"), "Treasures"))) {
                        string? partName = (string?)treasure.GetType().GetProperty("TreasurePartName")!.GetValue(treasure);
                        object? position = partName != null && partPositions.TryGetValue(partName, out object[]? found) && found.Length == 1 ? Position(found[0]) : null;
                        Emit(treasures, new { map_id = mapId, part = partName, lot = Get(treasure, "ItemLotID"),
                            in_chest = Get(treasure, "InChest"), start_disabled = Get(treasure, "StartDisabled"),
                            position, asset_path = item.Value, asset_sha256 = assetHash });
                    }
                } else if (item.Value.EndsWith(".talkesdbnd.dcx")) {
                    object binder = Read(library, "SoulsFormats.BND4", data);
                    foreach (object file in Items(Get(binder, "Files"))) {
                        string name = (string)Get(file, "Name");
                        if (!name.EndsWith(".esd")) continue;
                        object esd = Read(library, "SoulsFormats.ESD", (byte[])Get(file, "Bytes"));
                        foreach (object group in Items(Get(esd, "StateGroups"))) {
                            foreach (object statePair in Items(Get(group, "Value"))) {
                                object state = Get(statePair, "Value");
                                var calls = Items(Get(state, "EntryCommands")).Concat(Items(Get(state, "ExitCommands"))).Concat(Items(Get(state, "WhileCommands"))).ToList();
                                var conditions = new Queue<object>(Items(Get(state, "Conditions")));
                                while (conditions.Count > 0) {
                                    object condition = conditions.Dequeue();
                                    calls.AddRange(Items(Get(condition, "PassCommands")));
                                    foreach (object child in Items(Get(condition, "Subconditions"))) conditions.Enqueue(child);
                                }
                                foreach (object call in calls) {
                                    int bank = Convert.ToInt32(Get(call, "CommandBank")), id = Convert.ToInt32(Get(call, "CommandID"));
                                    if (!((bank == 1 && id == 104) || bank == 6)) continue;
                                    Emit(bank == 6 ? dialogueCalls : commands, new { map_id = mapId, talk_name = Path.GetFileName(name),
                                        group_id = Get(group, "Key"), state_id = Get(statePair, "Key"), bank, command_id = id,
                                        arguments = Items(Get(call, "Arguments")).Select(a => Convert.ToBase64String((byte[])a)).ToArray(),
                                        asset_path = item.Value, asset_sha256 = assetHash, conditions_status = "unreviewed" });
                                }
                            }
                        }
                    }
                } else {
                    object emevd = Read(library, "SoulsFormats.EMEVD", data);
                    eventSources.Add(mapId, (emevd, item.Value, assetHash));
                    Emit(eventLinks, new { map_id = mapId, linked_maps = LinkedMaps(emevd), asset_path = item.Value, asset_sha256 = assetHash });
                    foreach (object ev in Items(Get(emevd, "Events"))) {
                        var instructions = Items(Get(ev, "Instructions")).ToArray();
                        for (int index = 0; index < instructions.Length; index++) {
                            object instruction = instructions[index];
                            int bank = Convert.ToInt32(Get(instruction, "Bank")), id = Convert.ToInt32(Get(instruction, "ID"));
                            if (inspection != null) Emit(inspection, new {
                                map_id = mapId, event_id = Get(ev, "ID"), instruction_index = index, bank, instruction_id = id,
                                arguments = Convert.ToBase64String((byte[])Get(instruction, "ArgData")),
                                parameters = Items(Get(ev, "Parameters")).Where(p => Convert.ToInt32(Get(p, "InstructionIndex")) == index)
                                    .Select(p => new { target = Get(p, "TargetStartByte"), source = Get(p, "SourceStartByte"), length = Get(p, "ByteCount") }).ToArray(),
                                asset_path = item.Value, asset_sha256 = assetHash });
                            if (bank == 2000 && (id == 0 || id == 6)) Emit(initializers, new {
                                map_id = mapId, event_id = Get(ev, "ID"), instruction_index = index, bank, instruction_id = id,
                                arguments = Convert.ToBase64String((byte[])Get(instruction, "ArgData")),
                                parameters = Items(Get(ev, "Parameters")).Where(p => Convert.ToInt32(Get(p, "InstructionIndex")) == index)
                                    .Select(p => new { target = Get(p, "TargetStartByte"), source = Get(p, "SourceStartByte"), length = Get(p, "ByteCount") }).ToArray(),
                                asset_path = item.Value, asset_sha256 = assetHash });
                            if (bank != 2003 || (id != 4 && id != 36)) continue;
                            byte[] argument = (byte[])Get(instruction, "ArgData");
                            bool parameterized = Items(Get(ev, "Parameters")).Any(p =>
                                Convert.ToInt32(Get(p, "InstructionIndex")) == index && Convert.ToInt32(Get(p, "TargetStartByte")) < 4);
                            if (!parameterized && argument.Length >= 4 && BitConverter.ToInt32(argument, 0) > 0)
                                Emit(awards, new { map_id = mapId, event_id = Get(ev, "ID"), instruction_index = index,
                                    lot = BitConverter.ToInt32(argument, 0), bank, instruction_id = id,
                                    asset_path = item.Value, asset_sha256 = assetHash, conditions_status = "unreviewed" });
                        }
                    }
                }
            } catch (Exception error) {
                Emit(errors, new { path = item.Value, error = error.GetBaseException().Message });
            }
            if (++count % 100 == 0) Console.WriteLine("parsed " + count);
        }
        foreach (var source in eventSources) {
            foreach (object ev in Items(Get(source.Value.emevd, "Events"))) {
                var instructions = Items(Get(ev, "Instructions")).ToArray();
                for (int index = 0; index < instructions.Length; index++) {
                    object instruction = instructions[index];
                    int bank = Convert.ToInt32(Get(instruction, "Bank")), id = Convert.ToInt32(Get(instruction, "ID"));
                    if (bank != 2000 || (id != 0 && id != 6)) continue;
                    byte[] argument = (byte[])Get(instruction, "ArgData");
                    var callerParameters = Items(Get(ev, "Parameters")).Where(p => Convert.ToInt32(Get(p, "InstructionIndex")) == index).ToArray();
                    bool Overlaps(object parameter, int start, int length) =>
                        Convert.ToInt32(Get(parameter, "TargetStartByte")) < start + length &&
                        Convert.ToInt32(Get(parameter, "TargetStartByte")) + Convert.ToInt32(Get(parameter, "ByteCount")) > start;
                    if (argument.Length < 8 || callerParameters.Any(p => Overlaps(p, 4, 4))) continue;
                    long targetId = BitConverter.ToUInt32(argument, 4);
                    var targetEvents = Targets(source.Key, targetId, id == 6);
                    if (targetEvents.Length != 1) continue;
                    var targetSource = eventSources[targetEvents[0].map];
                    object target = targetEvents[0].ev;
                    var targetInstructions = Items(Get(target, "Instructions")).ToArray();
                    foreach (object parameter in Items(Get(target, "Parameters"))) {
                        int targetIndex = Convert.ToInt32(Get(parameter, "InstructionIndex"));
                        int offset = Convert.ToInt32(Get(parameter, "SourceStartByte"));
                        if (Convert.ToInt32(Get(parameter, "TargetStartByte")) != 0 || Convert.ToInt32(Get(parameter, "ByteCount")) != 4 ||
                            targetIndex < 0 || targetIndex >= targetInstructions.Length || offset < 0 || offset + 12 > argument.Length) continue;
                        object targetInstruction = targetInstructions[targetIndex];
                        int targetBank = Convert.ToInt32(Get(targetInstruction, "Bank")), targetCommand = Convert.ToInt32(Get(targetInstruction, "ID"));
                        if (targetBank != 2003 || (targetCommand != 4 && targetCommand != 36)) continue;
                        if (callerParameters.Any(p => Overlaps(p, offset + 8, 4))) continue;
                        int lot = BitConverter.ToInt32(argument, offset + 8);
                        if (lot <= 0) continue;
                        Emit(awards, new { map_id = source.Key, event_id = Get(ev, "ID"), instruction_index = index,
                            lot, bank = targetBank, instruction_id = targetCommand, target_event_id = targetId,
                            target_instruction_index = targetIndex, argument_offset = offset,
                            target_asset_path = targetSource.path, target_asset_sha256 = targetSource.hash,
                            asset_path = source.Value.path, asset_sha256 = source.Value.hash, conditions_status = "unreviewed" });
                    }
                }
            }
        }
        // Propagate only exact byte arguments through nested event initializers.
        // Unknown inputs stay null; conditions are neither evaluated nor waived.
        var queue = new Queue<(string map, object ev, byte?[] input, int depth, string origin, object[] chain)>();
        foreach (var source in eventSources) foreach (object ev in Items(Get(source.Value.emevd, "Events")))
            queue.Enqueue((source.Key, ev, Array.Empty<byte?>(), 0, source.Key, Array.Empty<object>()));
        var visited = new HashSet<string>();
        while (queue.Count > 0) {
            var context = queue.Dequeue();
            string signature = context.map + ":" + Get(context.ev, "ID") + ":" + context.origin + ":" +
                string.Join(",", context.input.Select(b => b.HasValue ? b.Value.ToString() : "?"));
            if (!visited.Add(signature)) continue;
            if (visited.Count > 100000) throw new InvalidDataException("event argument traversal budget exceeded");
            var instructions = Items(Get(context.ev, "Instructions")).ToArray();
            for (int index = 0; index < instructions.Length; index++) {
                object instruction = instructions[index];
                int bank = Convert.ToInt32(Get(instruction, "Bank")), id = Convert.ToInt32(Get(instruction, "ID"));
                if (!((bank == 2000 && (id == 0 || id == 6)) || (bank == 2003 && (id == 4 || id == 11 || id == 36 || id == 43 || id == 71)) || (bank == 2007 && id == 15))) continue;
                var raw = (byte[])Get(instruction, "ArgData");
                var argument = raw.Select(b => (byte?)b).ToArray();
                var parameters = Items(Get(context.ev, "Parameters")).Where(p => Convert.ToInt32(Get(p, "InstructionIndex")) == index).ToArray();
                foreach (object parameter in parameters) {
                    int start = Convert.ToInt32(Get(parameter, "TargetStartByte")), source = Convert.ToInt32(Get(parameter, "SourceStartByte"));
                    int length = Convert.ToInt32(Get(parameter, "ByteCount"));
                    if (start < 0 || source < 0 || length < 0 || start + length > argument.Length) throw new InvalidDataException("event parameter range invalid");
                    for (int offset = 0; offset < length; offset++) argument[start + offset] =
                        source + offset < context.input.Length ? context.input[source + offset] : null;
                }
                int? IntegerAt(int start) => start + 4 <= argument.Length && argument.Skip(start).Take(4).All(b => b.HasValue)
                    ? BitConverter.ToInt32(argument.Skip(start).Take(4).Select(b => b!.Value).ToArray()) : null;
                // DisplayBossHealthBar: s8 enabled, aligned u32 entity, s16 slot,
                // aligned s32 NpcName text ID. Keep exact byte substitution and
                // the call chain; do not evaluate script conditions.
                if (bank == 2003 && id == 11) {
                    int? entity = IntegerAt(4), name = IntegerAt(12);
                    if (argument.Length >= 16 && argument[0] == 1 && entity > 0 && name > 0) {
                        var source = eventSources[context.map];
                        Emit(healthbars, new { map_id = context.origin, event_id = Get(context.ev, "ID"), instruction_index = index,
                            entity_id = entity.Value, name_id = name.Value, argument_call_chain = context.chain,
                            asset_path = source.path, asset_sha256 = source.hash, conditions_status = "unreviewed" });
                    }
                    continue;
                }
                if ((bank == 2003 && (id == 43 || id == 71)) || bank == 2007) {
                    int? value = IntegerAt(id == 43 ? 4 : 0);
                    if (value.HasValue && value.Value >= 0) {
                        var source = eventSources[context.map];
                        Emit(directItems, new { map_id = context.origin, event_id = Get(context.ev, "ID"), instruction_index = index,
                            bank, instruction_id = id, value = value.Value,
                            item_type = id == 43 && argument.Length > 0 ? argument[0] : null,
                            quantity_flag = id == 43 ? IntegerAt(8) : null, quantity_flag_bits = id == 43 ? IntegerAt(12) : null,
                            argument_call_chain = context.chain, asset_path = source.path, asset_sha256 = source.hash,
                            conditions_status = "unreviewed" });
                    }
                    continue;
                }
                if (bank == 2003) {
                    int? lot = IntegerAt(0);
                    if (lot > 0 && context.depth > 0 && parameters.Any(p => Convert.ToInt32(Get(p, "TargetStartByte")) < 4)) {
                        var source = eventSources[context.map];
                        Emit(awards, new { map_id = context.origin, event_id = Get(context.ev, "ID"), instruction_index = index,
                            lot = lot.Value, bank, instruction_id = id, argument_call_chain = context.chain,
                            asset_path = source.path, asset_sha256 = source.hash, conditions_status = "unreviewed" });
                    }
                    continue;
                }
                int? targetId = IntegerAt(4);
                if (!targetId.HasValue || context.depth >= 16) continue;
                var targets = Targets(context.map, targetId.Value, id == 6);
                if (targets.Length != 1) continue;
                var caller = eventSources[context.map];
                var chain = context.chain.Concat(new object[] { new { asset_path = caller.path, asset_sha256 = caller.hash,
                    event_id = Get(context.ev, "ID"), instruction_index = index } }).ToArray();
                queue.Enqueue((targets[0].map, targets[0].ev, argument.Skip(8).ToArray(), context.depth + 1, context.origin, chain));
            }
        }
        File.WriteAllText(Path.Combine(destination, "archive-inputs.json"), JsonSerializer.Serialize(inputs));
        Console.WriteLine("complete " + count);
    } finally { foreach (var stream in streams.Values) stream.Dispose(); }
}
