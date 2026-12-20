"""Audit locked candidate databases without exporting individual records."""
from contextlib import closing
from pathlib import Path
import sqlite3

from elden_rag.evaluation.baseline.inputs import DATASETS, current, root
from elden_rag.evaluation.baseline.performance import verify_inputs


def audit() -> str:
    verify_inputs()
    tables = {}
    columns = []
    for name in DATASETS:
        for kind in ("rag", "detail"):
            columns.append(f"{name} {kind}")
            path = root(name, kind) / current(name, kind)["database_path"]
            with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
                if db.execute("PRAGMA foreign_key_check").fetchone():
                    raise ValueError(f"foreign key violation in {name}/{kind}")
                for (table,) in db.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"):
                    if table.startswith("chunks_fts_"):
                        continue
                    fields = []
                    refs = {r[3]: f"{r[2]}.{r[4]}" for r in db.execute(
                        "SELECT * FROM pragma_foreign_key_list(?)", (table,))}
                    for _, key, datatype, required, _, pk in db.execute(
                            "SELECT * FROM pragma_table_info(?)", (table,)):
                        tag = f" PK{pk}" if pk else ""
                        fields.append(f"{key} {datatype or 'FTS'}{'!' if required else ''}{tag}"
                                      + (f" → {refs[key]}" if key in refs else ""))
                    sql = 'SELECT count(*) FROM "' + table.replace('"', '""') + '"'
                    tables.setdefault((table, ", ".join(fields)), {})[columns[-1]] = db.execute(sql).fetchone()[0]
    lines = ["# v0.3.0 运行库字段字典", "",
             "按表和列签名分行。数字为行数，— 表示该签名不存在。! 为显式 NOT NULL，PK 后为主键顺序，箭头指向外键。"
             "略去 FTS 内部表。仅对声明外键执行 foreign_key_check，JSON 引用另审。", "",
             "| 表 | " + " | ".join(columns) + " | 列 |", "|---|---:|---:|---:|---:|---|"]
    for (name, fields), counts in sorted(tables.items()):
        lines.append(f"| {name} | " + " | ".join(str(counts.get(c, "—")) for c in columns) + f" | {fields} |")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    Path("docs/archive/releases/v0.3.0/SCHEMA.md").write_text(audit(), encoding="utf8")
