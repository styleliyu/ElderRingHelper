"""Compare a pytest JUnit XML report against the locked v0.3.0 baseline XML."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import xml.etree.ElementTree as ET


def _load_cases(xml_path: Path) -> dict[str, str]:
    root = ET.parse(xml_path).getroot()
    cases: dict[str, str] = {}
    for tc in root.iter("testcase"):
        key = f"{tc.attrib.get('classname', '')}::{tc.attrib.get('name', '')}"
        if tc.find("failure") is not None:
            status = "failed"
        elif tc.find("error") is not None:
            status = "error"
        elif tc.find("skipped") is not None:
            status = "skipped"
        else:
            status = "passed"
        cases[key] = status
    return cases


def compare(baseline_xml: Path, current_xml: Path) -> dict:
    base = _load_cases(baseline_xml)
    curr = _load_cases(current_xml)

    def _counts(mapping: dict[str, str]) -> dict[str, int]:
        return {
            "total": len(mapping),
            "passed": sum(1 for v in mapping.values() if v == "passed"),
            "failed": sum(1 for v in mapping.values() if v == "failed"),
            "error": sum(1 for v in mapping.values() if v == "error"),
            "skipped": sum(1 for v in mapping.values() if v == "skipped"),
        }

    regressions: list[dict[str, str]] = []
    new_failures: list[dict[str, str]] = []
    new_passed: list[str] = []
    fixed: list[dict[str, str]] = []
    missing_from_current: list[str] = []

    for key, b_status in sorted(base.items()):
        c_status = curr.get(key)
        if c_status is None:
            missing_from_current.append(key)
        elif b_status == "passed" and c_status in ("failed", "error"):
            regressions.append({"case": key, "baseline": b_status, "current": c_status})
        elif b_status in ("failed", "error") and c_status == "passed":
            fixed.append({"case": key, "baseline": b_status, "current": c_status})

    for key, c_status in sorted(curr.items()):
        if key not in base:
            if c_status == "passed":
                new_passed.append(key)
            elif c_status in ("failed", "error"):
                new_failures.append({"case": key, "status": c_status})

    same_failures = sorted(
        k for k, v in curr.items()
        if v in ("failed", "error") and base.get(k) == v
    )

    return {
        "baseline": _counts(base),
        "current": _counts(curr),
        "regressions_count": len(regressions),
        "new_failures_count": len(new_failures),
        "new_passed_count": len(new_passed),
        "fixed_count": len(fixed),
        "missing_from_current_count": len(missing_from_current),
        "unchanged_known_failures_and_errors_count": len(same_failures),
        "regressions": regressions,
        "new_failures": new_failures,
        "new_passed": new_passed,
        "fixed": fixed,
        "missing_from_current": missing_from_current,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, default=Path("artifacts/rag/v030-standard/acceptance.xml"))
    parser.add_argument("--current", type=Path, required=True)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()

    result = compare(args.baseline, args.current)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in result.items() if k != "new_passed"}, ensure_ascii=False, indent=2))
    if result["regressions_count"] or result["new_failures_count"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
