import json
from pathlib import Path

from jsonschema import Draft202012Validator

from elden_rag.ingest.templates import templates


def test_p0_templates_match_import_contract():
    schema = json.loads(Path("schemas/p0.schema.json").read_bytes())
    Draft202012Validator.check_schema(schema)
    for name, definition in templates().items():
        assert schema["$defs"][name] == definition
