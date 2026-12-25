"""Read-only M2 provenance and cross-reference checks; not a compliance gate."""
import argparse
import csv
import importlib.util
import json
import os
from collections import Counter
from decimal import Decimal, InvalidOperation
from pathlib import Path, PureWindowsPath

SPEC = importlib.util.spec_from_file_location("bid_intake", Path(__file__).with_name("intake.py"))
INTAKE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(INTAKE)
EXTRACTOR = INTAKE.EXTRACTOR

MATRIX_FIELDS = "clause_id source_id source_locator source_quote requirement mandatory_level score_id score_points planned_section evidence_refs status risk confirmation_needed".split()
SCORE_FIELDS = "score_id category source_id source_locator source_quote item points clause_ids planned_section notes".split()
LEVELS = {"substantive", "scored", "required", "reference", "uncertain"}
STATES = {"pending_response", "needs_confirmation", "out_of_scope_link", "not_applicable"}


def split(value):
    return [v.strip() for v in value.split(";") if v.strip()]


def within(root, relative):
    parts = PureWindowsPath(relative)
    if parts.anchor or ".." in parts.parts:
        raise ValueError("Expected a project-relative path without traversal")
    path = root.joinpath(*parts.parts).resolve()
    if not path.is_relative_to(root):
        raise ValueError("Derived path leaves the registered project root")
    return path


def find_sources(directory, names):
    """Only look inside the explicit directory, without following directory links."""
    base = Path(directory).resolve(strict=True)
    if not base.is_dir() or base == base.parent:
        raise ValueError("Expected a specific source directory")

    def fail(error):
        raise error

    matches = {}
    for folder, dirs, files in os.walk(base, onerror=fail):
        parent = Path(folder)
        dirs[:] = [d for d in dirs if not (parent / d).is_symlink()
                   and (parent / d).resolve().is_relative_to(base)]
        for name in names.intersection(files):
            path = parent / name
            if not path.is_symlink() and path.resolve().is_relative_to(base) and path.is_file():
                matches.setdefault((name, INTAKE.digest(path)), []).append(path)
    return matches


def absolute_source(name):
    return Path(name).is_absolute() or PureWindowsPath(name).is_absolute()


def source_path(root, item, matches):
    registered = item["source"]
    windows = PureWindowsPath(registered)
    path = Path(registered) if absolute_source(registered) else within(root, registered)
    if matches is None:
        if not path.is_absolute():
            raise ValueError("Foreign absolute source path requires --source-dir")
        return path
    candidates = matches.get((windows.name, item["sha256"]), [])
    if len(candidates) != 1:
        reason = "Ambiguous" if candidates else "No matching"
        raise FileNotFoundError(f"{reason} source (filename + SHA256): {item['source_id']} {windows.name}")
    return candidates[0]


def validate(root, source_dir=None):
    root = Path(root).resolve(strict=True)
    errors = []
    config = json.loads(within(root, "project.json").read_text(encoding="utf-8"))
    if config.get("scope") != "M1_M2":
        errors.append("Project scope must be M1_M2")
    inventory = within(root, "analysis/received.json")
    imported = any(str(s.get("source", "")).startswith("sources/S") for s in config["inputs"])
    if inventory.exists() or imported:
        if (not inventory.is_file() or
                json.loads(inventory.read_text(encoding="utf-8")) != INTAKE.received(config["inputs"])):
            errors.append("收件清单不一致，检查增减原件、补遗、顺序及角色")
    sources = {}
    matches = None
    if source_dir is not None:
        names = {PureWindowsPath(item["source"]).name for item in config["inputs"]}
        matches = find_sources(source_dir, names)
    for item in config["inputs"]:
        sid = item["source_id"]
        if sid in sources:
            errors.append(f"Duplicate source ID: {sid}")
        try:
            path = source_path(root, item, matches)
        except FileNotFoundError as exc:
            errors.append(str(exc))
            continue
        actual = INTAKE.digest(path)
        if actual != item["sha256"]:
            errors.append(f"Source hash changed: {sid}")
            sources[sid] = {}
            continue
        if source_dir is None and item.get("mtime_ns") is not None and path.stat().st_mtime_ns != item["mtime_ns"]:
            errors.append(f"Source mtime changed: {sid}")
        extracted = json.loads(within(root, item["extracted"]).read_text(encoding="utf-8"))
        if extracted.get("sha256") != item["sha256"]:
            errors.append(f"Extract hash mismatch: {sid}")
        original = INTAKE.extract(path)
        if original["sha256"] != actual or item.get("bytes", original["bytes"]) != original["bytes"]:
            errors.append(f"Source digest/size mismatch: {sid}")
        # Legacy indexes can record the registered path or the actual extraction path.
        if not absolute_source(item["source"]) or extracted.get("source") != original["source"]:
            original["source"] = item["source"]
        for key in sorted(original.keys() | extracted.keys()):
            if (key not in original or key not in extracted or
                    json.dumps(extracted[key], sort_keys=True) != json.dumps(original[key], sort_keys=True)):
                errors.append(f"Saved extraction differs from source ({key}): {sid}")
        records = original["records"]
        locs = [r["locator"] for r in records]
        if len(set(locs)) != len(locs):
            errors.append(f"Duplicate extracted locator: {sid}")
        sources[sid] = {r["locator"]: r["text"] for r in records}

    def read_csv(key, default, fields):
        with within(root, config.get(key, default)).open(encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            names = reader.fieldnames or []
            if len(names) != len(set(names)) or not set(fields).issubset(names):
                errors.append(f"Missing columns: {key}")
                return []
            data = list(reader)
            if any(None in row or None in row.values() for row in data):
                errors.append(f"Malformed columns: {key}")
                return []
            return data

    matrix = read_csv("matrix", "analysis/技术响应矩阵.csv", MATRIX_FIELDS)
    scores = read_csv("scoring_map", "analysis/评分项映射.csv", SCORE_FIELDS)
    for rows, key in ((matrix, "clause_id"), (scores, "score_id")):
        counts = Counter(r[key] for r in rows)
        for identifier, count in counts.items():
            if not identifier or count != 1:
                errors.append(f"Empty/duplicate {key}: {identifier}")

    def provenance(row, key):
        label = row[key]
        source = sources.get(row["source_id"])
        locators = split(row["source_locator"])
        if source is None or not locators or any(loc not in source for loc in locators):
            errors.append(f"Invalid source/locator: {label}")
            return
        text = "\n".join(source[loc] for loc in locators)
        if not row["source_quote"].strip() or row["source_quote"] not in text:
            errors.append(f"Quote not found at registered locators: {label}")

    clause_ids = {r["clause_id"] for r in matrix}
    score_by_id = {r["score_id"]: r for r in scores}
    links = {}
    for row in matrix:
        cid = row["clause_id"]
        provenance(row, "clause_id")
        if row["mandatory_level"] not in LEVELS or row["status"] not in STATES:
            errors.append(f"Invalid level/state: {cid}")
        for key in ("requirement", "planned_section", "evidence_refs"):
            if not row[key].strip():
                errors.append(f"Empty {key}: {cid}")
        if row["status"] in {"needs_confirmation", "not_applicable"} and not (row["risk"].strip() and row["confirmation_needed"].strip()):
            errors.append(f"Missing reason/confirmation: {cid}")
        links[cid] = split(row["score_id"])
        if len(links[cid]) != len(set(links[cid])):
            errors.append(f"Duplicate scoring link: {cid}")
        for sid in links[cid]:
            if sid not in score_by_id:
                errors.append(f"Unknown score {sid}: {cid}")
            elif cid not in split(score_by_id[sid]["clause_ids"]):
                errors.append(f"Score reverse link missing {sid}: {cid}")
        expected = ";".join(f"{sid}={score_by_id[sid]['points']}" for sid in links[cid] if sid in score_by_id)
        if row["score_points"] != expected:
            errors.append(f"Score points/reference mismatch: {cid}")

    totals = Counter()
    for row in scores:
        sid = row["score_id"]
        provenance(row, "score_id")
        try:
            points = Decimal(row["points"])
            if not points.is_finite() or points < 0:
                raise InvalidOperation
            totals[row["category"]] += points
        except InvalidOperation:
            errors.append(f"Invalid score points: {sid}")
        ids = split(row["clause_ids"])
        if not ids or not row["planned_section"].strip():
            errors.append(f"Unmapped scoring item: {sid}")
        for cid in ids:
            if cid not in clause_ids or sid not in links.get(cid, []):
                errors.append(f"Invalid clause/reverse link {cid}: {sid}")
    expected_totals = config.get("score_totals", {})
    if not expected_totals:
        errors.append("No registered expected score totals")
    if set(totals) != set(expected_totals):
        errors.append("Score categories differ from registered totals")
    for category, total in expected_totals.items():
        if totals[category] != Decimal(str(total)):
            errors.append(f"Score total mismatch: {category}")
    if not matrix or not scores:
        errors.append("Matrix/scoring map must not be empty")
    return {"passed": not errors, "source_count": len(sources), "clause_count": len(matrix),
            "scoring_items": len(scores), "score_totals": {k: str(v) for k, v in totals.items()},
            "errors": errors, "limit": "Internal consistency only; does not prove completeness, evidence validity or bid compliance"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project_root", type=Path)
    parser.add_argument("--source-dir", type=Path, help="仅在指定目录树中按原文件名和 SHA256 唯一匹配原件")
    args = parser.parse_args()
    try:
        result = validate(args.project_root, args.source_dir)
    except Exception as exc:
        result = {"passed": False, "errors": [str(exc)]}
    print(json.dumps(result, ensure_ascii=False, indent=2))
    raise SystemExit(0 if result["passed"] else 1)


if __name__ == "__main__":
    main()
