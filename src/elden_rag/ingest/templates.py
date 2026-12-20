"""Keep the public P0 record templates in sync with their actual validators."""
import json
from pathlib import Path

from elden_rag.domain.p0 import Acquisition, Entity, NumericStat, SourceRef, WeaponSkillBinding

MODELS = {"source_ref": SourceRef, "entity": Entity, "numeric": NumericStat,
          "acquisition": Acquisition, "weapon_skill_binding": WeaponSkillBinding}


def templates() -> dict:
    definitions = {}
    for name, model in MODELS.items():
        schema = model.model_json_schema()
        nested = schema.pop("$defs", {})
        if set(nested) - {"SourceRef"}:
            raise ValueError("unregistered nested schema")
        definitions[name] = json.loads(json.dumps(schema).replace("#/$defs/SourceRef", "#/$defs/source_ref"))
    return definitions


if __name__ == "__main__":
    path = Path("schemas/p0.schema.json")
    text = path.read_text(encoding="utf8")
    start, end = text.index('    "source_ref":'), text.index('    "review":')
    generated = json.dumps(templates(), ensure_ascii=False, indent=2).splitlines()[1:-1]
    body = "\n".join("  " + line for line in generated)
    updated = text[:start] + body + ",\n" + text[end:]
    expected = json.loads(text)
    expected["$defs"].update(templates())
    if json.loads(updated) != expected:
        raise ValueError("unrelated schema change")
    path.write_text(updated, encoding="utf8")
