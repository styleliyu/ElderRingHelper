"""Attach all reliably projected local map crops; Pillow is a build tool only.

Read textures from the user's original game through MapAssets.csproj. No game
files are changed. The resulting base64 WebP stays inside local-only sections.
Tile layout and centre-origin projection were cross-checked against
egormagurin/EldenRingMap commit 48f42e570ada1dd28717d7ce56aaeb92ee14521b.
"""
from __future__ import annotations

import argparse
import base64
import io
import json
from pathlib import Path
import re
import subprocess
import xml.etree.ElementTree as ET

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("geography", "assets", "library", "game", "output"):
        parser.add_argument("--" + key, type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise ValueError("choose a new output file")
    content = json.loads(args.geography.read_text(encoding="utf-8"))
    tiles = json.loads((args.assets / "tiles.json").read_text(encoding="utf-8"))
    index = {}
    for tile in tiles:
        filename = tile["name"].replace("\\", "/").rsplit("/", 1)[-1]
        match = re.fullmatch(r"MENU_MapTile_(M\d{2})_L0_(\d+)_(\d+)_([0-9a-fA-F]{8})\.tpf\.dcx", filename)
        if match:
            layer, x, y, mask = match.groups()
            index[(layer, int(x), int(y), int(mask, 16))] = filename
    masks = {}
    for path in args.assets.glob("*.mtmsk"):
        layer = re.search(r"M\d{2}", path.name)[0]
        masks[layer] = {int(node.attrib["id"]): int(node.attrib["mask"]) for node in ET.parse(path).getroot()
                        if node.get("exists") == "1"}
    plans, requests, gaps = [], set(), []
    for entry in content:
        data = entry["section"]["data"]
        points = [p for p in data["positions"] if p["role"] == "reference"]
        for point in points:
            area, gx, gz, _ = map(int, point["map_id"][1:].split("_"))
            layer = "M01" if point.get("map_layer") == "underground" else "M10" if area == 61 else "M00"
            px = gx * 256 + 128 + point["x"] - 7168
            py = 16640 - (gz * 256 + 128 + point["z"])
            left, top = round(px) - 384, round(py) - 384
            cells, unavailable = [], []
            for x in range(left // 256, (left + 767) // 256 + 1):
                for screen_y in range(top // 256, (top + 767) // 256 + 1):
                    y = 40 - screen_y
                    mask = masks[layer].get(x * 100 + y, 0)
                    filename = index.get((layer, x, y, mask))
                    if filename is None:
                        unavailable.append(f"{layer}/{x}/{y}/{mask}")
                    else:
                        cells.append((filename, x * 256 - left, screen_y * 256 - top))
            if unavailable:
                gaps.append({"entity_id": entry["entity_id"], "missing_tiles": unavailable})
                continue
            requests.update(filename for filename, _, _ in cells)
            plans.append((entry, cells, point, (layer, left, top)))
    missing = sorted(name for name in requests if not (args.assets / (name.removesuffix(".tpf.dcx") + ".dds")).exists())
    if missing:
        request_file = args.assets / "requested-tiles.txt"
        request_file.write_text("\n".join(missing), encoding="utf-8")
        subprocess.run(["dotnet", "run", "--project", str(ROOT / "scripts/map_asset_extractor/MapAssets.csproj"), "--",
                        str(args.library.resolve()), str(args.game.resolve()), str(args.assets.resolve()), "@" + str(request_file.resolve())], check=True)
    rendered = {}
    for entry, cells, point, key in plans:
        if key not in rendered:
            canvas = Image.new("RGBA", (768, 768))
            for filename, x, y in cells:
                texture = args.assets / (filename.removesuffix(".tpf.dcx") + ".dds")
                with Image.open(texture) as image:
                    if image.size != (256, 256):
                        raise ValueError("unexpected L0 tile dimensions")
                    canvas.paste(image.convert("RGBA"), (x, y))
            stream = io.BytesIO()
            canvas.convert("RGB").resize((512, 512), Image.Resampling.LANCZOS).save(stream, format="WEBP", quality=88)
            image_path = args.assets / ("-".join(map(str, key)) + ".webp")
            image_path.write_bytes(stream.getvalue())
            rendered[key] = "data:image/webp;base64," + base64.b64encode(stream.getvalue()).decode("ascii")
        entry["section"]["data"].setdefault("map_images", []).append({
            "data_uri": rendered[key],
            "alt": point["label"] + "附近的原版游戏地图，红圈标示大地图地标",
            "caption": point["label"] + " · 原版游戏地图。红圈为大地图地标；具体入口路线需结合地形。"})
    args.output.write_text(json.dumps(content, ensure_ascii=False, indent=2), encoding="utf-8")
    report = {"map_images": len(plans), "distinct_crops": len(rendered), "tiles": len(requests), "gaps": gaps, "output": str(args.output)}
    args.output.with_suffix(".coverage.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({key: value for key, value in report.items() if key != "gaps"} | {"gap_count": len(gaps)}))


if __name__ == "__main__":
    main()
