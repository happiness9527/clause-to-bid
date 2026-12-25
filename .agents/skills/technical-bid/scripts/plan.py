"""Prepare an internal M2.5 workbook in JSON. No approvals or compliance decisions."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_matrix


def prepare(root, out):
    root = Path(root).resolve(strict=True)
    target = check_matrix.within(root, out)
    if target.exists() or not target.is_relative_to(root):
        raise ValueError("分析底稿必须写入新的项目子目录")
    validation = check_matrix.validate(root)
    if not validation["passed"]:
        raise ValueError("M2 未通过：" + "; ".join(validation["errors"]))
    cfg = json.loads((root / "project.json").read_text(encoding="utf-8"))
    hashes = {}

    def rows(key, default):
        path = check_matrix.within(root, cfg.get(key, default))
        hashes[key] = hashlib.sha256(path.read_bytes()).hexdigest()
        with path.open(encoding="utf-8-sig", newline="") as f:
            return list(csv.DictReader(f))

    clauses = rows("matrix", "analysis/技术响应矩阵.csv")
    scores = rows("scoring_map", "analysis/评分项映射.csv")
    tasks, risks, gaps = [], [], []
    for item in cfg["inputs"]:
        index = json.loads(check_matrix.within(root, item["extracted"]).read_text(encoding="utf-8"))
        for page in index.get("ocr_pages", []):
            gaps.append({"source_id": item["source_id"], "page": page, "review": "核对图像与原文"})
        flagged = [r["locator"] for r in index["records"] if r.get("formula") or r.get("hidden")]
        if flagged:
            gaps.append({"source_id": item["source_id"], "cells": flagged, "review": "核对公式与隐藏内容"})
        flags = {k: len(index.get(k, [])) for k in ("media", "embedded", "external_relationships") if index.get(k)}
        if flags or index.get("features"):
            gaps.append({"source_id": item["source_id"], "objects": flags,
                         "features": index.get("features", {}), "review": "核对非正文元素及修订"})
    for row in clauses:
        task = {k: row[k] for k in ("clause_id", "mandatory_level", "requirement",
                                   "planned_section", "source_id", "source_locator", "status")}
        task.update(score_ids=check_matrix.split(row["score_id"]), strategy=None,
                    basis=[], verification=None, owner=None)
        tasks.append(task)
        if (row["status"] == "needs_confirmation" or row["risk"].strip() or
                (row["mandatory_level"] == "scored" and not task["score_ids"]) or
                row["mandatory_level"] in {"substantive", "uncertain"}):
            risks.append({"clause_id": row["clause_id"], "reason": row["risk"],
                          "question": row["confirmation_needed"], "owner": None,
                          "options": [], "impact": None, "closure_evidence": [], "state": "open"})
    report = {
        "project_id": cfg["project_id"], "matrix_hashes": hashes,
        "sources": [{k: s.get(k) for k in ("source_id", "role", "sha256", "effect")} for s in cfg["inputs"]],
        "input_review": gaps, "risk_queue": risks, "clause_plan": tasks,
        "score_strategy": [{k: r[k] for k in ("score_id", "category", "points", "clause_ids",
                                              "item", "planned_section")} for r in scores],
        "score_totals": validation["score_totals"], "gate": "internal_only",
    }
    target.mkdir(parents=True, exist_ok=False)
    (target / "决策与编制底稿.json").write_text(json.dumps(report, ensure_ascii=False, indent=2),
                                             encoding="utf-8")
    return {"clauses": len(tasks), "scores": len(scores), "risks": len(risks),
            "source_review_groups": len(gaps), "output": str(target)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    try:
        print(json.dumps(prepare(args.root, args.out), ensure_ascii=False))
    except (ValueError, OSError, KeyError, TypeError) as exc:
        parser.error(str(exc))
