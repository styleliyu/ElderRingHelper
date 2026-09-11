from __future__ import annotations

import hashlib
import json
from pathlib import Path

from build_phase1_dataset import CATEGORY_FILES, DATA, is_online_related


ROOT = Path(__file__).resolve().parents[1]
REQUIRED_FIELDS = {
    "schema_version",
    "id",
    "title",
    "category",
    "subcategory",
    "text",
    "language",
    "source",
    "metadata",
}
IMAGE_KEYS = {"image", "images", "imageurl", "image_url", "icon", "thumbnail"}
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".ico", ".svg"}


def has_image_key(value: object) -> bool:
    if isinstance(value, dict):
        return any(
            str(key).lower() in IMAGE_KEYS or has_image_key(child)
            for key, child in value.items()
        )
    if isinstance(value, list):
        return any(has_image_key(item) for item in value)
    return False


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def main() -> int:
    all_ids: set[str] = set()
    class_titles: set[str] = set()
    counts: dict[str, int] = {}
    combined_records: list[dict] = []
    dlc_records = 0

    for category, filename in CATEGORY_FILES.items():
        path = DATA / "classified" / filename
        count = 0
        with path.open("r", encoding="utf-8") as handle:
            for line_number, line in enumerate(handle, 1):
                record = json.loads(line)
                missing = REQUIRED_FIELDS - record.keys()
                assert not missing, f"{path}:{line_number} 缺少字段 {sorted(missing)}"
                assert record["category"] == category, f"{path}:{line_number} 分类不匹配"
                assert record["id"] not in all_ids, f"重复 ID: {record['id']}"
                assert record["title"].strip(), f"{path}:{line_number} 标题为空"
                assert record["text"].strip(), f"{path}:{line_number} 正文为空"
                assert record["title"] not in {"%null%", "dummy", "DLC dummy"}, (
                    f"{path}:{line_number} 标题是占位文本"
                )
                assert not has_image_key(record), f"{path}:{line_number} 存在图片字段"
                assert not is_online_related(record["text"]), f"{path}:{line_number} 存在联机文本"
                assert "DLC dummy" not in record["text"], f"{path}:{line_number} 存在 DLC 占位文本"
                if record["source"]["dataset"] == "eldenring-local-game":
                    assert record["metadata"].get("is_dlc") is True, (
                        f"{path}:{line_number} 本地游戏来源未标记为 DLC"
                    )
                    assert record["metadata"].get("text_layer") == "dlc01", (
                        f"{path}:{line_number} DLC 文本层不正确"
                    )
                    dlc_records += 1
                all_ids.add(record["id"])
                if category == "职业":
                    class_titles.add(record["title"])
                combined_records.append(record)
                count += 1
        counts[category] = count

    expected_classes = {
        "流浪骑士",
        "剑士",
        "勇者",
        "盗贼",
        "观星者",
        "预言家",
        "武士",
        "囚犯",
        "密使",
        "一贫如洗",
    }
    assert class_titles == expected_classes, "初始职业集合不正确"
    assert dlc_records > 0, "未发现本地游戏 DLC 记录"

    combined_path = DATA / "normalized" / "documents.jsonl"
    with combined_path.open("r", encoding="utf-8") as handle:
        combined = [json.loads(line) for line in handle]
    classified_by_id = {record["id"]: record for record in combined_records}
    combined_by_id = {record["id"]: record for record in combined}
    assert combined_by_id == classified_by_id, "合并文件与分类文件内容不一致"

    manifest = json.loads(
        (DATA / "manifests" / "source_manifest.json").read_text(encoding="utf-8")
    )
    for source in manifest["sources"]:
        root = DATA / "sources" / source["name"]
        for entry in source["files"]:
            path = root / entry["path"]
            assert path.stat().st_size == entry["bytes"], f"来源大小变化: {path}"
            assert file_sha256(path) == entry["sha256"], f"来源哈希变化: {path}"

    image_files = [
        path
        for path in DATA.rglob("*")
        if path.is_file() and ".git" not in path.parts and path.suffix.lower() in IMAGE_SUFFIXES
    ]
    assert not image_files, f"发现图片文件: {image_files}"

    report = {
        "valid": True,
        "documents_total": len(combined_records),
        "counts": counts,
        "unique_ids": len(all_ids),
        "starting_classes": sorted(class_titles),
        "source_files_verified": sum(len(source["files"]) for source in manifest["sources"]),
        "image_files": 0,
        "image_fields": 0,
        "online_matches": 0,
        "dlc_records": dlc_records,
        "dlc_dummy_matches": 0,
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
