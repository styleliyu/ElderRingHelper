"""Generate the physical dictionary from the offline DDL, with no access to private data."""
from contextlib import closing
from pathlib import Path
import sqlite3

DDL = Path("src/elden_rag/storage/knowledge.sql")
DOC = Path("docs/archive/releases/v0.3.0/STANDARD-SCHEMA.md")


def describe() -> str:
    lines = ["# v0.3.0 标准库物理字段字典", "",
             "从 [knowledge.sql](../../../../src/elden_rag/storage/knowledge.sql) 在内存中建库后读取。"
             "字段后的 ! 表示非空。按顺序列出复合键，外键的目标列省略时对应目标主键。"
             "表达式索引和触发器单列，业务含义见[接入说明](../../../plans/STANDARD-STORE.md)。", "",
             "| 表 | 列 | 主键 | 外键 |", "|---|---|---|---|"]
    with closing(sqlite3.connect(":memory:")) as db:
        db.executescript(DDL.read_text(encoding="utf8"))
        for (table,) in db.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"):
            fields = db.execute("SELECT * FROM pragma_table_info(?)", (table,)).fetchall()
            pk = ", ".join(f[1] for f in sorted(fields, key=lambda f: f[5]) if f[5])
            cols = ", ".join(f"{f[1]} {f[2]}{'!' if f[3] else ''}" for f in fields)
            groups = {}
            for i, _, other, key, *_ in db.execute("SELECT * FROM pragma_foreign_key_list(?) ORDER BY id,seq", (table,)):
                groups.setdefault((i, other), []).append(key)
            refs = "<br>".join(f"({', '.join(keys)}) → {other}" for (_, other), keys in groups.items())
            lines.append(f"| {table} | {cols} | {pk} | {refs or '—'} |")
        lines += ["", "## 视图、显式索引和写入检查", ""]
        for name, sql in db.execute("SELECT name,sql FROM sqlite_master WHERE type IN ('view','index','trigger') "
                                    "AND sql IS NOT NULL ORDER BY type,name"):
            lines += [f"### {name}", "", "```sql", sql, "```", ""]
    return "\n".join(lines)


if __name__ == "__main__":
    DOC.write_text(describe(), encoding="utf8")
