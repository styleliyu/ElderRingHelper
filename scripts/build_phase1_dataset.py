from __future__ import annotations

import hashlib
import json
import re
import subprocess
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable


ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
SOURCES = DATA / "sources"
CLASSIFIED = DATA / "classified"
NORMALIZED = DATA / "normalized"
MANIFESTS = DATA / "manifests"
REPORTS = DATA / "reports"

MSG_DIR = SOURCES / "elden-ring-msg"
API_DIR = SOURCES / "eldenring-api"
MSG_ITEM = MSG_DIR / "zhocn" / "item.msgbnd.dcx.json"
MSG_MENU = MSG_DIR / "zhocn" / "menu.msgbnd.dcx.json"
API_DATA = API_DIR / "api" / "public" / "data"
LOCAL_GAME_DIR = SOURCES / "eldenring-local-game"
LOCAL_DLC_ITEM_DIR = LOCAL_GAME_DIR / "zhocn" / "item_dlc02-msgbnd-dcx"
LOCAL_DLC_MENU_DIR = LOCAL_GAME_DIR / "zhocn" / "menu_dlc02-msgbnd-dcx"
LOCAL_PARAM_DIR = SOURCES / "eldenring-local-params" / "extracted"

REPOSITORIES = {
    "elden-ring-msg": {
        "path": MSG_DIR,
        "url": "https://github.com/elden-ring-data/msg",
        "license": "未声明",
        "license_note": "仓库中未发现许可证；仅用于个人学习，不应重新分发整理后的游戏文本。",
    },
    "eldenring-api": {
        "path": API_DIR,
        "url": "https://github.com/deliton/eldenring-api",
        "license": "MIT",
        "license_note": "代码仓库声明 MIT；游戏名称、文本和其他底层内容仍归其权利人所有。",
    },
    "eldenring-local-game": {
        "path": LOCAL_GAME_DIR,
        "url": None,
        "license": "游戏专有内容",
        "license_note": "从用户本地游戏安装只读提取，仅用于个人学习；不要重新分发游戏文本。",
        "kind": "local",
    },
}

CATEGORY_FILES = {
    "世界": "世界.jsonl",
    "生物": "生物.jsonl",
    "物品": "物品.jsonl",
    "数据": "数据.jsonl",
    "攻略": "攻略.jsonl",
    "职业": "职业.jsonl",
}

API_CATEGORIES = {
    "ammos": ("物品", "弹药"),
    "armors": ("物品", "防具"),
    "ashes": ("物品", "战灰"),
    "bosses": ("生物", "BOSS"),
    "classes": ("职业", "初始职业"),
    "creatures": ("生物", "普通生物"),
    "incantations": ("物品", "祷告"),
    "items": ("物品", "普通物品"),
    "locations": ("世界", "地点"),
    "npcs": ("生物", "NPC"),
    "shields": ("物品", "盾牌"),
    "sorceries": ("物品", "魔法"),
    "spirits": ("物品", "骨灰"),
    "talismans": ("物品", "护符"),
    "weapons": ("物品", "武器"),
}

STARTING_CLASSES = {
    "Vagabond": "流浪骑士",
    "Warrior": "剑士",
    "Hero": "勇者",
    "Bandit": "盗贼",
    "Astrologer": "观星者",
    "Prophet": "预言家",
    "Samurai": "武士",
    "Prisoner": "囚犯",
    "Confessor": "密使",
    "Wretch": "一贫如洗",
}

ONLINE_RE = re.compile(
    r"联机游玩|多人联机|协力多人|敌对多人|受崩指入侵|其他玩家的世界|"
    r"入侵其他世界|召唤记号|配对暗号|联网模式"
)
FMG_TAG_RE = re.compile(r"<\?[^>]+\?>")
SPACE_RE = re.compile(r"[ \t\u3000]+")
EMPTY_VALUES = {
    "",
    " ",
    "<?null?>",
    "%null%",
    "dummy",
    "(dummyText)",
    "DLC dummy",
    "*****",
}
IMAGE_KEYS = {"image", "images", "imageurl", "image_url", "icon", "thumbnail"}


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def load_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def clean_text(value: Any) -> str:
    if value is None:
        return ""
    text = str(value).replace("\r\n", "\n").replace("\r", "\n")
    text = FMG_TAG_RE.sub("", text)
    lines = [SPACE_RE.sub(" ", line).strip() for line in text.split("\n")]
    return "\n".join(line for line in lines if line).strip()


def valid_text(value: Any) -> bool:
    return str(value) not in EMPTY_VALUES and bool(clean_text(value))


def is_online_related(text: str) -> bool:
    return bool(ONLINE_RE.search(text))


def drop_image_fields(value: Any, stats: Counter[str]) -> Any:
    if isinstance(value, dict):
        result = {}
        for key, child in value.items():
            if str(key).lower() in IMAGE_KEYS:
                stats["image_fields_removed"] += 1
                continue
            result[key] = drop_image_fields(child, stats)
        return result
    if isinstance(value, list):
        return [drop_image_fields(item, stats) for item in value]
    return value


def table_name(path: str) -> str:
    return path.replace("\\", "/").rsplit("/", 1)[-1]


def load_fmg_tables(path: Path) -> dict[str, dict[str, Any]]:
    raw = load_json(path)
    return {table_name(name): value for name, value in raw.items()}


def load_fmg_xml_tables(
    directory: Path,
    layer: str = "dlc01",
    stats: Counter[str] | None = None,
) -> dict[str, dict[str, Any]]:
    """Load one DLC text layer and normalize table names to the base FMG names."""
    tables: dict[str, dict[str, Any]] = {}
    suffix = f"_{layer}.fmg.xml"
    for path in sorted(directory.glob(f"*{suffix}")):
        canonical_name = path.name[: -len(suffix)] + ".fmg"
        base_path = directory / f"{canonical_name}.xml"
        base_ids: set[str] = set()
        if base_path.exists():
            base_root = ET.parse(base_path).getroot()
            base_ids = {
                element.get("id", "")
                for element in base_root.findall("./entries/text")
            }
        root = ET.parse(path).getroot()
        entries: dict[str, Any] = {}
        for element in root.findall("./entries/text"):
            record_id = element.get("id")
            if record_id in base_ids:
                if stats is not None:
                    stats["dlc_base_id_overlaps_skipped"] += 1
                continue
            if record_id is not None:
                entries[record_id] = element.text
        tables[canonical_name] = entries
    return tables


def source_link(repo: str, commit: str, relative_path: str) -> str:
    normalized = relative_path.replace("\\", "/")
    base_url = REPOSITORIES[repo]["url"]
    return f"{base_url}/blob/{commit}/{normalized}" if base_url else ""


def make_document(
    *,
    doc_id: str,
    title: str,
    category: str,
    subcategory: str,
    text: str,
    language: str,
    repo: str,
    commit: str,
    relative_path: str,
    source_table: str,
    source_ids: list[str],
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "id": doc_id,
        "title": title,
        "category": category,
        "subcategory": subcategory,
        "text": text,
        "language": language,
        "source": {
            "dataset": repo,
            "repository_url": REPOSITORIES[repo]["url"],
            "revision": commit,
            "file": relative_path.replace("\\", "/"),
            "table": source_table,
            "record_ids": source_ids,
            "url": source_link(repo, commit, relative_path),
            "license": REPOSITORIES[repo]["license"],
        },
        "metadata": metadata or {},
    }


def join_text(parts: Iterable[Any]) -> str:
    result: list[str] = []
    for part in parts:
        text = clean_text(part)
        if text and text not in result:
            result.append(text)
    return "\n\n".join(result)


def build_chinese_entities(
    item_tables: dict[str, dict[str, Any]],
    commit: str,
    stats: Counter[str],
    *,
    repo: str = "elden-ring-msg",
    relative_path: str = "zhocn/item.msgbnd.dcx.json",
    doc_prefix: str = "zhocn",
    metadata_extra: dict[str, Any] | None = None,
    include_magic: bool = False,
    goods_subcategories: dict[str, str] | None = None,
) -> list[dict[str, Any]]:
    specs = [
        ("Goods", "物品", "普通物品", ["Info", "Caption", "Info2"]),
        ("Weapon", "物品", "武器", ["Info", "Caption", "Effect"]),
        ("Protector", "物品", "防具", ["Info", "Caption"]),
        ("Accessory", "物品", "护符", ["Info", "Caption"]),
        ("Gem", "物品", "战灰", ["Info", "Caption", "Effect"]),
        ("Arts", "数据", "战技", ["Caption"]),
        ("Npc", "生物", "NPC名称", []),
        ("Place", "世界", "地点名称", []),
    ]
    if include_magic:
        specs.insert(5, ("Magic", "物品", "魔法与祷告", ["Info", "Caption"]))
    docs: list[dict[str, Any]] = []
    for prefix, category, subcategory, suffixes in specs:
        name_table = f"{prefix}Name.fmg"
        names = item_tables.get(name_table, {})
        for record_id, raw_title in names.items():
            title = clean_text(raw_title)
            if not valid_text(raw_title):
                stats["empty_records_skipped"] += 1
                continue
            values = [title]
            used_tables = [name_table]
            for suffix in suffixes:
                candidate = f"{prefix}{suffix}.fmg"
                value = item_tables.get(candidate, {}).get(str(record_id))
                if valid_text(value):
                    values.append(value)
                    used_tables.append(candidate)
            text = join_text(values)
            if is_online_related(text):
                stats["online_records_skipped"] += 1
                continue
            resolved_subcategory = (
                goods_subcategories.get(str(record_id), subcategory)
                if prefix == "Goods" and goods_subcategories
                else subcategory
            )
            metadata = {"game_text_id": str(record_id), **(metadata_extra or {})}
            if resolved_subcategory != subcategory:
                metadata["classification_basis"] = "local_regulation_param"
            docs.append(
                make_document(
                    doc_id=f"{doc_prefix}:{prefix.lower()}:{record_id}",
                    title=title,
                    category=category,
                    subcategory=resolved_subcategory,
                    text=text,
                    language="zh-CN",
                    repo=repo,
                    commit=commit,
                    relative_path=relative_path,
                    source_table="+".join(used_tables),
                    source_ids=[str(record_id)],
                    metadata=metadata,
                )
            )
    return docs


def load_goods_subcategories(param_dir: Path = LOCAL_PARAM_DIR) -> dict[str, str]:
    """Resolve Goods records from local Param IDs instead of guessing from names."""
    result: dict[str, str] = {}
    magic_path = param_dir / "Magic.param.xml"
    goods_path = param_dir / "EquipParamGoods.param.xml"
    if not magic_path.exists() or not goods_path.exists():
        return result
    magic_root = ET.parse(magic_path).getroot()
    magic_defaults = {
        field.get("name", ""): field.get("defaultValue", "")
        for field in magic_root.findall("./fields/field")
    }
    for row in magic_root.findall("./rows/row"):
        record_id = row.get("id")
        behavior_type = row.get(
            "ezStateBehaviorType", magic_defaults.get("ezStateBehaviorType")
        )
        if record_id and behavior_type in {"0", "1"}:
            result[record_id] = "魔法" if behavior_type == "0" else "祷告"
    goods_root = ET.parse(goods_path).getroot()
    goods_defaults = {
        field.get("name", ""): field.get("defaultValue", "")
        for field in goods_root.findall("./fields/field")
    }
    for row in goods_root.findall("./rows/row"):
        record_id = row.get("id")
        if not record_id or record_id in result:
            continue
        goods_type = row.get("goodsType", goods_defaults.get("goodsType"))
        is_consume = row.get("isConsume", goods_defaults.get("isConsume"))
        if goods_type == "7":
            result[record_id] = "骨灰"
        elif goods_type in {"2", "14"}:
            result[record_id] = "材料"
        elif is_consume == "1":
            result[record_id] = "消耗品"
    return result


def build_paired_texts(
    tables: dict[str, dict[str, Any]],
    commit: str,
    stats: Counter[str],
    title_table: str,
    body_table: str,
    category: str,
    subcategory: str,
    *,
    repo: str = "elden-ring-msg",
    relative_path: str = "zhocn/menu.msgbnd.dcx.json",
    doc_prefix: str = "zhocn",
    metadata_extra: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    docs = []
    for record_id, raw_title in tables.get(title_table, {}).items():
        title = clean_text(raw_title)
        body = clean_text(tables.get(body_table, {}).get(str(record_id)))
        text = join_text([title, body])
        if not valid_text(raw_title) or not text:
            stats["empty_records_skipped"] += 1
            continue
        if is_online_related(text):
            stats["online_records_skipped"] += 1
            continue
        docs.append(
            make_document(
                doc_id=f"{doc_prefix}:{subcategory}:{record_id}",
                title=title,
                category=category,
                subcategory=subcategory,
                text=text,
                language="zh-CN",
                repo=repo,
                commit=commit,
                relative_path=relative_path,
                source_table=f"{title_table}+{body_table}",
                source_ids=[str(record_id)],
                metadata={"game_text_id": str(record_id), **(metadata_extra or {})},
            )
        )
    return docs


def build_single_texts(
    tables: dict[str, dict[str, Any]],
    commit: str,
    stats: Counter[str],
    source_table: str,
    category: str,
    subcategory: str,
    deduplicate: bool = False,
    *,
    repo: str = "elden-ring-msg",
    relative_path: str = "zhocn/menu.msgbnd.dcx.json",
    doc_prefix: str = "zhocn",
    metadata_extra: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    docs = []
    seen: set[str] = set()
    for record_id, raw_text in tables.get(source_table, {}).items():
        text = clean_text(raw_text)
        if not valid_text(raw_text):
            stats["empty_records_skipped"] += 1
            continue
        if is_online_related(text):
            stats["online_records_skipped"] += 1
            continue
        if deduplicate and text in seen:
            stats["duplicate_texts_collapsed"] += 1
            continue
        seen.add(text)
        title = text.split("\n", 1)[0][:60]
        docs.append(
            make_document(
                doc_id=f"{doc_prefix}:{subcategory}:{record_id}",
                title=title,
                category=category,
                subcategory=subcategory,
                text=text,
                language="zh-CN",
                repo=repo,
                commit=commit,
                relative_path=relative_path,
                source_table=source_table,
                source_ids=[str(record_id)],
                metadata={"game_text_id": str(record_id), **(metadata_extra or {})},
            )
        )
    return docs


def build_api_documents(commit: str, stats: Counter[str]) -> list[dict[str, Any]]:
    docs = []
    seen_starting_classes: set[str] = set()
    for path in sorted(API_DATA.glob("*.json")):
        stem = path.stem
        if stem not in API_CATEGORIES:
            stats["unmapped_files_skipped"] += 1
            continue
        category, subcategory = API_CATEGORIES[stem]
        for index, original in enumerate(load_json(path)):
            record = drop_image_fields(original, stats)
            english_name = clean_text(record.get("name"))
            if stem == "classes":
                if english_name not in STARTING_CLASSES:
                    stats["non_starting_classes_skipped"] += 1
                    continue
                if english_name in seen_starting_classes:
                    stats["duplicate_starting_classes_skipped"] += 1
                    continue
                seen_starting_classes.add(english_name)
                title = STARTING_CLASSES[english_name]
            else:
                title = english_name
            if not title:
                stats["empty_records_skipped"] += 1
                continue
            record_id = str(record.get("id") or index)
            text = join_text(
                [
                    title,
                    english_name if title != english_name else "",
                    record.get("description"),
                    record.get("quote"),
                    record.get("effect"),
                    record.get("location"),
                    record.get("region"),
                    record.get("role"),
                    record.get("type"),
                ]
            )
            if is_online_related(text):
                stats["online_records_skipped"] += 1
                continue
            metadata = {
                key: value
                for key, value in record.items()
                if key not in {"name", "description", "quote"}
            }
            docs.append(
                make_document(
                    doc_id=f"eldenring-api:{stem}:{record_id}",
                    title=title,
                    category=category,
                    subcategory=subcategory,
                    text=text,
                    language="zh-CN+en" if stem == "classes" else "en",
                    repo="eldenring-api",
                    commit=commit,
                    relative_path=f"api/public/data/{path.name}",
                    source_table=stem,
                    source_ids=[record_id],
                    metadata=metadata,
                )
            )
    return docs


def git_value(repo: Path, *args: str) -> str:
    return subprocess.check_output(
        ["git", "-C", str(repo), *args], text=True, encoding="utf-8"
    ).strip()


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def source_manifest() -> dict[str, Any]:
    result: dict[str, Any] = {"schema_version": 1, "generated_at": utc_now(), "sources": []}
    for name, config in REPOSITORIES.items():
        repo = Path(config["path"])
        files = []
        for path in sorted(repo.rglob("*")):
            if not path.is_file() or ".git" in path.parts:
                continue
            files.append(
                {
                    "path": path.relative_to(repo).as_posix(),
                    "bytes": path.stat().st_size,
                    "sha256": sha256(path),
                }
            )
        if config.get("kind") == "local":
            source_files = [
                entry for entry in files if entry["path"].endswith(".msgbnd.dcx")
            ]
            revision_material = "".join(
                f"{entry['path']}:{entry['sha256']}" for entry in source_files
            )
            revision = hashlib.sha256(revision_material.encode("utf-8")).hexdigest()
            revision_time = None
        else:
            revision = git_value(repo, "rev-parse", "HEAD")
            revision_time = git_value(repo, "log", "-1", "--format=%cI")
        result["sources"].append(
            {
                "name": name,
                "repository_url": config["url"],
                "revision": revision,
                "revision_time": revision_time,
                "license": config["license"],
                "license_note": config["license_note"],
                "files": files,
                "total_bytes": sum(item["bytes"] for item in files),
            }
        )
    return result


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")


def write_jsonl(path: Path, records: Iterable[dict[str, Any]]) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        for record in records:
            handle.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")
            count += 1
    return count


def main() -> int:
    required = [MSG_ITEM, MSG_MENU, API_DATA, LOCAL_DLC_ITEM_DIR, LOCAL_DLC_MENU_DIR]
    missing = [str(path) for path in required if not path.exists()]
    if missing:
        raise SystemExit(f"缺少输入数据：{missing}")

    manifest = source_manifest()
    commits = {item["name"]: item["revision"] for item in manifest["sources"]}
    stats: Counter[str] = Counter()
    item_tables = load_fmg_tables(MSG_ITEM)
    menu_tables = load_fmg_tables(MSG_MENU)
    dlc_item_tables = load_fmg_xml_tables(LOCAL_DLC_ITEM_DIR, stats=stats)
    dlc_menu_tables = load_fmg_xml_tables(LOCAL_DLC_MENU_DIR, stats=stats)
    goods_subcategories = load_goods_subcategories()
    stats["goods_records_classified_by_local_param"] = len(goods_subcategories)

    documents = build_chinese_entities(
        item_tables,
        commits["elden-ring-msg"],
        stats,
        goods_subcategories=goods_subcategories,
    )
    documents += build_paired_texts(menu_tables, commits["elden-ring-msg"], stats, "LoadingTitle.fmg", "LoadingText.fmg", "攻略", "加载提示")
    documents += build_paired_texts(menu_tables, commits["elden-ring-msg"], stats, "TutorialTitle.fmg", "TutorialBody.fmg", "攻略", "教程")
    documents += build_single_texts(menu_tables, commits["elden-ring-msg"], stats, "TalkMsg.fmg", "生物", "NPC对话", deduplicate=True)
    documents += build_single_texts(menu_tables, commits["elden-ring-msg"], stats, "EventTextForTalk.fmg", "世界", "世界交互", deduplicate=True)
    documents += build_single_texts(menu_tables, commits["elden-ring-msg"], stats, "EventTextForMap.fmg", "世界", "地图交互", deduplicate=True)
    documents += build_single_texts(menu_tables, commits["elden-ring-msg"], stats, "MovieSubtitle.fmg", "世界", "过场字幕")
    documents += build_api_documents(commits["eldenring-api"], stats)

    dlc_revision = commits["eldenring-local-game"]
    dlc_metadata = {
        "is_dlc": True,
        "dlc_name": "黄金树幽影",
        "text_layer": "dlc01",
    }
    documents += build_chinese_entities(
        dlc_item_tables,
        dlc_revision,
        stats,
        repo="eldenring-local-game",
        relative_path="zhocn/item_dlc02.msgbnd.dcx",
        doc_prefix="zhocn-dlc",
        metadata_extra=dlc_metadata,
        include_magic=True,
        goods_subcategories=goods_subcategories,
    )
    dlc_menu_args = {
        "repo": "eldenring-local-game",
        "relative_path": "zhocn/menu_dlc02.msgbnd.dcx",
        "doc_prefix": "zhocn-dlc",
        "metadata_extra": dlc_metadata,
    }
    documents += build_paired_texts(dlc_menu_tables, dlc_revision, stats, "LoadingTitle.fmg", "LoadingText.fmg", "攻略", "DLC加载提示", **dlc_menu_args)
    documents += build_paired_texts(dlc_menu_tables, dlc_revision, stats, "TutorialTitle.fmg", "TutorialBody.fmg", "攻略", "DLC教程", **dlc_menu_args)
    documents += build_single_texts(dlc_menu_tables, dlc_revision, stats, "TalkMsg.fmg", "生物", "DLC NPC对话", deduplicate=True, **dlc_menu_args)
    documents += build_single_texts(dlc_menu_tables, dlc_revision, stats, "EventTextForTalk.fmg", "世界", "DLC世界交互", deduplicate=True, **dlc_menu_args)
    documents += build_single_texts(dlc_menu_tables, dlc_revision, stats, "EventTextForMap.fmg", "世界", "DLC地图交互", deduplicate=True, **dlc_menu_args)
    documents += build_single_texts(dlc_menu_tables, dlc_revision, stats, "MovieSubtitle.fmg", "世界", "DLC过场字幕", **dlc_menu_args)

    documents.sort(key=lambda item: (item["category"], item["subcategory"], item["id"]))
    ids = [item["id"] for item in documents]
    duplicate_ids = len(ids) - len(set(ids))
    if duplicate_ids:
        raise SystemExit(f"检测到 {duplicate_ids} 个重复文档 ID")

    by_category: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for document in documents:
        by_category[document["category"]].append(document)

    for category, filename in CATEGORY_FILES.items():
        write_jsonl(CLASSIFIED / filename, by_category.get(category, []))
    write_jsonl(NORMALIZED / "documents.jsonl", documents)
    write_json(MANIFESTS / "source_manifest.json", manifest)

    category_counts = {key: len(by_category.get(key, [])) for key in CATEGORY_FILES}
    subcategory_counts = Counter(item["subcategory"] for item in documents)
    source_counts = Counter(item["source"]["dataset"] for item in documents)
    language_counts = Counter(item["language"] for item in documents)
    output_image_files = [
        str(path.relative_to(DATA))
        for path in DATA.rglob("*")
        if path.is_file()
        and ".git" not in path.parts
        and path.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp", ".gif", ".ico", ".svg"}
    ]
    serialized = "\n".join(json.dumps(item, ensure_ascii=False) for item in documents)
    quality = {
        "schema_version": 1,
        "generated_at": utc_now(),
        "scope": {
            "included": list(CATEGORY_FILES),
            "excluded": ["图片", "视频", "历史版本", "联机专用内容", "系统菜单噪声"],
            "dlc_status": "已从用户本地游戏文件提取简体中文《黄金树幽影》dlc01 文本层；dlc02 占位层未纳入。",
        },
        "counts": {
            "documents_total": len(documents),
            "by_category": category_counts,
            "by_subcategory": dict(sorted(subcategory_counts.items())),
            "by_source": dict(sorted(source_counts.items())),
            "by_language": dict(sorted(language_counts.items())),
        },
        "filters": dict(sorted(stats.items())),
        "excluded_tables": {
            "联机和用户内容": ["NetworkMessage.fmg", "BloodMsg.fmg", "GR_NGWord.fmg"],
            "系统与界面噪声": ["GR_MenuText.fmg", "GR_LineHelp.fmg", "GR_KeyGuide.fmg", "GR_System_Message_win64.fmg", "GR_Dialogues.fmg", "ActionButtonText.fmg", "TextEmbedImageName_win64.fmg", "ToS_win64.fmg"],
            "重复或备用文本": ["TalkMsg_FemalePC_Alt.fmg"],
        },
        "validation": {
            "duplicate_document_ids": duplicate_ids,
            "image_files_outside_git_metadata": output_image_files,
            "image_field_names_in_normalized_output": serialized.lower().count('"image"'),
            "categories_written": list(CATEGORY_FILES),
            "dlc_documents": sum(bool(item["metadata"].get("is_dlc")) for item in documents),
            "non_dlc_records_from_local_source": sum(
                item["source"]["dataset"] == "eldenring-local-game"
                and not item["metadata"].get("is_dlc")
                for item in documents
            ),
        },
        "warnings": [
            "elden-ring-data/msg 未声明许可证，仅建议用于个人学习。",
            "结构化英文数据和中文游戏文本无法仅凭名称安全地自动一一对应，第一阶段保留独立来源记录。",
            "对话来自游戏文本 ID，尚未可靠映射到具体 NPC。",
            "攻略仅包含游戏内教程和加载提示，不包含玩家撰写的流程攻略。",
            "DLC 文本来自用户本地游戏安装，属于游戏专有内容，仅用于个人学习。",
            "物品子分类优先使用本地 regulation Param；缺少对应参数行时保留普通物品。",
        ],
    }
    write_json(REPORTS / "quality_report.json", quality)
    write_json(
        REPORTS / "catalog.json",
        {
            "schema_version": 1,
            "generated_at": utc_now(),
            "documents_total": len(documents),
            "categories": {
                category: {"file": f"classified/{filename}", "records": category_counts[category]}
                for category, filename in CATEGORY_FILES.items()
            },
            "combined_file": "normalized/documents.jsonl",
            "source_manifest": "manifests/source_manifest.json",
            "quality_report": "reports/quality_report.json",
        },
    )
    print(json.dumps(quality, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
