"""M3/M4 只读核对。通过仅表示登记材料一致，不构成投标审批。"""
import argparse
import csv
import hashlib
import importlib.util
import json
import re
from datetime import date
from pathlib import Path, PureWindowsPath

spec = importlib.util.spec_from_file_location("check_matrix", Path(__file__).with_name("check_matrix.py"))
check_matrix = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check_matrix)

ROLES = {"technical", "business", "compliance", "delivery", "editorial"}
PLACEHOLDER = re.compile(
    r"\b(?:todo|tbd|tbc|fixme|placeholder)\b|待(?:定|补|填|确认|提供|完善|核实)|"
    r"占位|未填写|某某|<[^<>\s]+>|\{\{.*?\}\}|\$\{.*?\}|_{3,}|[xX]{3,}", re.I)


def require(ok, label):
    if not ok:
        raise ValueError(label)


def text(value, label):
    require(isinstance(value, str) and value == value.strip() and any(c.isalnum() for c in value)
            and value.lower() not in {"0", "1", "true", "false", "null", "none", "n/a", "na",
                                      "yes", "no", "ok", "pass", "无", "是", "否", "通过", "未知", "待办", "不详", "未提供", "空", "nan", "undefined"}
            and not PLACEHOLDER.search(value), f"{label} 为空、伪值或含占位")
    return value


def exact(obj, keys, label):
    require(isinstance(obj, dict) and obj.keys() == set(keys), f"{label} 字段或覆盖范围不符")


def ids(items, label):
    require(isinstance(items, list), f"{label} 应为数组")
    result = {text(x, label) for x in items}
    require(len(result) == len(items), f"{label} 重复")
    return result


def load(path):
    def unique(pairs):
        obj = dict(pairs)
        require(len(obj) == len(pairs), f"{path.name} 存在重复键")
        return obj
    return json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=unique)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def fingerprint(obj):
    return digest(json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                             allow_nan=False).encode())


def day(value):
    parsed = date.fromisoformat(value)
    require(parsed.isoformat() == value, "日期应为 YYYY-MM-DD")
    return parsed


def pdf_pages(path):
    from pypdf import PdfReader
    require(path.suffix.lower() == ".pdf", f"须提供 PDF 渲染件 {path.name}")
    pdf = PdfReader(path, strict=True)
    require(not pdf.is_encrypted and len(pdf.pages), f"空或加密 PDF {path.name}")
    return [page.extract_text() for page in pdf.pages]


def check_sources(project, indexes, rows):
    sources = {s["source_id"]: s for s in project["inputs"]}
    live, cited, retired = set(), set(), {}
    locations = {sid: {r["locator"]: r["text"] for r in idx["records"]} for sid, idx in indexes.items()}
    for sid, src in sources.items():
        require(src.get("role") in {"tender", "template", "addendum"} and
                src.get("effect") in {"effective", "superseded", "reference"}, f"未核实输入效力 {sid}")
        if src["effect"] == "superseded":
            new = sources.get(src.get("superseded_by"), {})
            require(new.get("effect") == "effective" and
                    (new["role"] == "template") == (src["role"] == "template"), f"{sid} 缺有效替代来源")
        elif src["effect"] == "reference":
            text(src.get("reason"), f"{sid} 参考件排除依据")
        else:
            if src["role"] != "template":
                live.add(sid)
            idx = indexes[sid]
            flags = {f"page:{p}" for p in idx.get("ocr_pages", [])}
            flags.update(r["locator"] for r in idx["records"] if r.get("formula") or r.get("hidden"))
            notes = src.get("manual_review", {})
            exact(notes, flags, f"{sid} 扫描页或特殊单元格人工核对")
            for loc, detail in notes.items():
                text(detail, f"{sid} {loc} 人工核对")
        for old in src.get("replaces", []):
            exact(old, ("source_id", "locator", "quote") if "quote" in old else ("source_id", "locator"),
                  f"{sid} 局部替代")
            target, loc = old["source_id"], old["locator"]
            require(src["role"] == "addendum" and src["effect"] == "effective" and
                    target != sid and loc in locations.get(target, set()) and
                    sources[target]["effect"] == "effective" and sources[target]["role"] != "template",
                    f"{sid} 局部替代来源或定位无效")
            value = locations[target][loc]
            fragment = old.get("quote", value)
            require(isinstance(fragment, str) and fragment.strip() and value.count(fragment) == 1,
                    f"{target} {loc} 补遗替代片段不唯一或不存在")
            start = value.index(fragment)
            end = start + len(fragment)
            spans = retired.setdefault((target, loc), [])
            require(all(end <= a or start >= b for a, b in spans), f"{target} {loc} 存在冲突补遗")
            spans.append((start, end))
    for row in rows:
        sid = row["source_id"]
        require(sid in live, f"{sid} 引用了非有效要求来源")
        cited.add(sid)
        locs = check_matrix.split(row["source_locator"])
        if any((sid, loc) in retired for loc in locs):
            combined = "\n".join(locations[sid][loc] for loc in locs)
            quote = row["source_quote"]
            require(combined.count(quote) == 1, f"{sid} 引文与局部更正无法唯一区分")
            start = combined.index(quote)
            end, offset = start + len(quote), 0
            for loc in locs:
                for a, b in retired.get((sid, loc), []):
                    require(end <= offset + a or start >= offset + b, f"{sid} {loc} 引用已替代条款")
                offset += len(locations[sid][loc]) + 1
    require(live and live == cited, "有效招标文件或补遗未覆盖 " + ", ".join(sorted(live - cited)))
    return sources


def check_final_text(fields, sources, indexes, bodies, pages):
    # 只扣除登记的原模板签署行。相同的下划线出现在其他行仍然报错。
    require(isinstance(fields, list), "签署栏登记应为数组")
    lines = {name: [page.splitlines() for page in content] for name, content in pages.items()}
    seen, allowed = set(), set()
    for field in fields:
        exact(field, ("source_id", "source_locator", "path", "locator", "page"), "签署栏")
        sid, src_loc = field["source_id"], field["source_locator"]
        source = sources[sid]
        require(source["role"] == "template" and source["effect"] == "effective", "签署栏模板无效")
        original = next((r["text"] for r in indexes[sid]["records"] if r["locator"] == src_loc), "")
        cleaned, count = re.subn(
            r"(?:签字|签名|签章|盖章|签署|签印|\bsignature\b|\bseal\b)[）)]?\s*[:：]?\s*_{3,}",
            "", original, flags=re.I)
        require(count and not PLACEHOLDER.search(cleaned), "原模板非签署栏或另含占位")
        name, loc, number = field["path"], field["locator"], field["page"]
        require((name, sid, src_loc) not in seen, "签署栏来源重复")
        seen.add((name, sid, src_loc))
        require(type(number) is int and 1 <= number <= len(lines[name]), "签署栏页码无效")
        if name.lower().endswith(".docx"):
            require(bodies[name].get(loc) == original and (name, loc) not in allowed, "签署栏与模板不符")
            allowed.add((name, loc))
        else:
            require(loc == f"page:{number}", "签署栏页码不符")
        page = lines[name][number - 1]
        compact = "".join(original.split())
        hits = [i for i, line in enumerate(page) if "".join(line.split()) == compact]
        require(len(hits) == 1, "签署栏未在指定页唯一匹配")
        page[hits[0]] = ""
    for name, content in bodies.items():
        if name.lower().endswith(".docx"):
            for loc, value in content.items():
                require((name, loc) in allowed or not PLACEHOLDER.search(value), f"成稿含占位 {name} {loc}")
        for number, page in enumerate(lines[name], 1):
            require(not PLACEHOLDER.search("\n".join(page)), f"成稿含占位 {name} 第{number}页")


def check(root, mode):
    root = Path(root).resolve(strict=True)
    hashes, seen = {}, set()

    def register(name, expected=...):
        text(name, "文件路径")
        require(not PureWindowsPath(name).drive and "\\" not in name and ":" not in name
                and all(p not in {"", ".", ".."} and p == p.rstrip(" .") for p in name.split("/")),
                f"非法相对路径 {name}")
        path = root
        for part in name.split("/"):
            path /= part
            require(not path.is_symlink() and not getattr(path, "is_junction", lambda: False)(),
                    f"禁止链接 {name}")
        require(path.resolve(strict=True).is_relative_to(root) and path.is_file(), f"路径越界或非文件 {name}")
        stat = path.stat()
        identity = stat.st_dev, stat.st_ino
        require(identity not in seen and stat.st_size, f"重复或空文件 {name}")
        seen.add(identity)
        hashes[name] = digest(path.read_bytes())
        if expected is not ...:
            require(expected == hashes[name], f"文件摘要不符 {name}")
        return path

    project = load(register("project.json"))
    # M2 会直接打开原件，先核对包括原件在内的所有路径。
    inventory = root / "analysis/received.json"
    if inventory.is_symlink() or inventory.exists():
        register("analysis/received.json")
    indexes = {}
    for source in project["inputs"]:
        original = Path(source["source"])
        register(original.relative_to(root).as_posix() if original.is_absolute() else source["source"])
        indexes[source["source_id"]] = load(register(source["extracted"]))
    matrix = register(project.get("matrix", "analysis/技术响应矩阵.csv"))
    scoring = register(project.get("scoring_map", "analysis/评分项映射.csv"))
    result = check_matrix.validate(root)
    require(result["passed"] is True, "M2 " + " / ".join(result["errors"]))

    def rows(path):
        with path.open(encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream)
            require(len(reader.fieldnames) == len(set(reader.fieldnames)), f"{path.name} 重复列")
            return list(reader)

    clauses = {text(r["clause_id"], "条款ID"): r for r in rows(matrix)}
    score_rows = rows(scoring)
    scores = {text(r["score_id"], "评分ID") for r in score_rows}
    sources = check_sources(project, indexes, list(clauses.values()) + score_rows)
    deadline = day(project["bid_date"])
    release = load(register("release.json"))
    exact(release, ("project_id", "company_id", "deliverables", "responses", "evidence", "issues", "records"), "release")
    pid = text(release["project_id"], "项目")
    company = text(release["company_id"], "企业")
    require(pid == project["project_id"] and company == project.get("company_id"), "项目或企业不符")
    # 授权时一并冻结外发清单；技术审核可以先于打包，不自动授权改名、删减或新增。
    registered = None
    if (root / "delivery.json").exists():
        registered = load(register("delivery.json"))
        require(registered.get("mode") == "bid", "正式签出只绑定 bid 清单")
    files, bodies, pages = {}, {}, {}
    require(isinstance(release["deliverables"], list), "交付清单应为数组")
    for entry in release["deliverables"]:
        name = entry["path"]
        path = register(name)
        files[name] = hashes[name]
        if path.suffix.lower() == ".docx":
            exact(entry, ("path", "render"), name)
            doc = check_matrix.EXTRACTOR.extract(path)
            require(not doc["embedded"] and not any(doc["features"].get(k) for k in
                    ("ins", "del", "moveFrom", "moveTo", "altChunk")), f"成稿含修订或嵌入对象 {name}")
            require(not any("comments" in part for part in doc["text_parts"]), f"成稿含批注 {name}")
            for row in doc["records"]:
                if row["part"] != "word/document.xml":
                    require(not PLACEHOLDER.search(row["text"]), f"成稿含占位 {name} {row['locator']}")
            bodies[name] = {r["locator"]: r["text"] for r in doc["records"]
                            if r["part"] == "word/document.xml" and "/w:body[" in r["xml_path"]}
            pages[name] = pdf_pages(register(entry["render"]))
        else:
            exact(entry, ("path",), name)
            pages[name] = pdf_pages(path)
            bodies[name] = {f"page:{i}": s for i, s in enumerate(pages[name], 1)}
    check_final_text(project.get("signature_fields", []), sources, indexes, bodies, pages)
    require(files, "无交付文件")
    if registered is not None:
        module = Path(__file__).with_name("deliver.py")
        require(not module.is_symlink(), "交付校验模块应为本地文件")
        delivery_spec = importlib.util.spec_from_file_location("bid_delivery", module)
        delivery = importlib.util.module_from_spec(delivery_spec)
        delivery_spec.loader.exec_module(delivery)
        listing = delivery.check_listing(registered, "delivery.json", "bid", files)
        for _, material in listing.values():
            delivery.material(root, material)

    def anchor(item, label):
        exact(item, ("path", "locator", "quote"), label)
        name, loc = item["path"], item["locator"]
        quote = text(item["quote"], label)
        require(quote in bodies.get(name, {}).get(loc, ""), f"{label} 正文锚点不符 {name} {loc}")
        if name.lower().endswith(".docx"):
            require("".join(quote.split()) in "".join("".join(pages[name]).split()),
                    f"{label} 引文未出现在渲染件")

    responses = release["responses"]
    exact(responses, clauses, "M2 条款")
    evidence = release["evidence"]
    uses, covered, anchored = {}, set(), set()
    for cid, row in clauses.items():
        response = responses[cid]
        exact(response, ("kind", "strategy", "anchor", "scores", "evidence"), cid)
        text(response["strategy"], cid)
        anchor(response["anchor"], cid)
        anchored.add(response["anchor"]["path"])
        linked = ids(check_matrix.split(row["score_id"]), cid)
        exact(response["scores"], linked, f"{cid} 评分")
        for sid, item in response["scores"].items():
            anchor(item, f"{cid}/{sid}")
            anchored.add(item["path"])
            covered.add(sid)
        kind = response["kind"]
        refs = ids(response["evidence"], cid)
        require(kind in ("fact", "planned", "not_applicable"), f"{cid} 未知承接类别")
        require(row["status"] != "needs_confirmation" and row["mandatory_level"] != "uncertain",
                f"{cid} 条款效力或响应尚未确认")
        require(row["status"] != "not_applicable" or kind == "not_applicable", f"{cid} 适用性不一致")
        indexed = set(check_matrix.split(row["evidence_refs"]))
        if kind == "not_applicable" and indexed == {"不涉及"}:
            indexed.clear()
        require((indexed or kind == "not_applicable") and indexed <= refs and refs <= evidence.keys(),
                f"{cid} 遗漏 M2 已登记证据或证据索引不全")
        if kind == "not_applicable":
            require(row["mandatory_level"] == "reference" and not linked and not refs, f"{cid} 不可排除")
            continue
        for eid in refs:
            uses.setdefault(eid, set()).add(cid)
        kinds = {evidence[eid]["kind"] for eid in refs}
        if kind == "fact" or row["mandatory_level"] == "substantive":
            require("fact" in kinds, f"{cid} 缺事实证据")
        if kind == "planned":
            require(kinds & {"authorization", "decision"}, f"{cid} 缺承诺授权或决策依据")
    require(covered == scores and anchored == files.keys(), "存在未覆盖评分或无锚点成稿")
    exact(evidence, uses, "证据索引")
    for eid, item in evidence.items():
        exact(item, ("kind", "clause_ids", "project_id", "company_id", "valid_from", "valid_until",
                     "path", "sha256"), eid)
        require(item["kind"] in ("fact", "authorization", "decision")
                and ids(item["clause_ids"], eid) == uses[eid], f"{eid} 证据类型或条款不符")
        require(item["project_id"] == pid and item["company_id"] == company, f"{eid} 项目或企业不符")
        require(day(item["valid_from"]) <= min(deadline, date.today()) and max(deadline, date.today()) <= day(item["valid_until"]),
                f"{eid} 不在有效期")
        path = register(item["path"], item["sha256"])
        require(path.read_bytes().strip(b" \r\n\t\x00"), f"{eid} 空证据")
        if path.suffix.lower() in {".txt", ".md", ".csv", ".json"}:
            text(path.read_text(encoding="utf-8-sig").strip(), eid)

    issues = release["issues"]
    by_role = {role: set() for role in ROLES}
    for key, issue in issues.items():
        exact(issue, ("role", "severity", "description", "fix"), key)
        by_role[issue["role"]].add(text(key, "问题ID"))
        require(issue["severity"] in ("blocker", "major", "minor"), f"{key} 分级无效")
        text(issue["description"], key)
        text(issue["fix"], key)

    # 先冻结材料，再由签出记录绑定全部前序记录，避免摘要自引用。
    base = fingerprint({"manifest": {k: v for k, v in release.items() if k != "records"},
                        "files": {k: v for k, v in hashes.items() if k != "release.json"}})
    if mode == "baseline":
        return {"baseline": base}
    records = release["records"]
    exact(records, ("g1", "reviews", "closures", "pages", "signoff"), "记录")
    exact(records["reviews"], ROLES, "五角色")
    exact(records["closures"], issues, "问题复核")
    exact(records["pages"], files, "逐页核验")

    def record(ref, stage, outcome, *extra):
        exact(ref, ("path", "sha256"), stage)
        data = load(register(ref["path"], ref["sha256"]))
        exact(data, ("stage", "baseline", "actor", "date", "result", "detail", *extra), stage)
        require(data["stage"] == stage and data["result"] == outcome and data["baseline"] == base,
                f"{stage} 记录类型、结论或基线不符")
        text(data["actor"], stage)
        detail = text(data["detail"], stage)
        require(detail not in {stage, outcome, "已关闭", "已通过", "同意", "已核验"}, f"{stage} 缺具体核验说明")
        require(day(data["date"]) <= date.today(), f"{stage} 日期在未来")
        return data

    start = record(records["g1"], "g1", "approved")["date"]
    reviews, dates = {}, []
    for role, ref in records["reviews"].items():
        review = record(ref, "review", "reviewed", "role", "issue_ids")
        require(review["role"] == role and ids(review["issue_ids"], role) == by_role[role],
                f"{role} 角色或问题清单不符")
        reviews[role] = review
        dates.append(review["date"])
    for key, ref in records["closures"].items():
        closure = record(ref, "recheck", "closed", "issue_id")
        review = reviews[issues[key]["role"]]
        require(closure["issue_id"] == key and closure["date"] >= review["date"], f"{key} 复核不符")
        dates.append(closure["date"])
    for name, ref in records["pages"].items():
        report = record(ref, "pages", "verified", "path", "observations")
        require(report["path"] == name, f"{name} 核验对象不符")
        notes = report["observations"]
        exact(notes, (str(i) for i in range(1, len(pages[name]) + 1)), f"{name} 页码")
        for number, note in notes.items():
            text(note, f"{name} 第{number}页")
        dates.append(report["date"])
    require(min(dates) >= start, "审查或核验早于 G1")
    bundle = fingerprint({k: v for k, v in records.items() if k != "signoff"})
    if mode == "bundle":
        return {"baseline": base, "bundle": bundle}
    sign = record(records["signoff"], "signoff", "signed", "bundle")
    require(sign["bundle"] == bundle and sign["date"] >= max(dates), "签出未覆盖当前记录或早于复核")
    for name, sha in hashes.items():
        require(digest((root / name).read_bytes()) == sha, f"校验期间文件已变更 {name}")
    result = {"passed": True, "files": files, "errors": []}
    if "delivery.json" in hashes:
        result["delivery_sha256"] = hashes["delivery.json"]
    return result


def run(root, mode):
    try:
        return check(root, mode)
    except Exception as exc:
        return {"passed": False, "files": {}, "errors": [f"{type(exc).__name__} {exc}"]}


def validate(root):
    return run(root, "validate")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    options = parser.add_mutually_exclusive_group()
    options.add_argument("--baseline", action="store_true", help="计算材料基线")
    options.add_argument("--bundle", action="store_true", help="核对前序记录并计算签出所需摘要")
    args = parser.parse_args()
    result = run(args.root, "baseline" if args.baseline else "bundle" if args.bundle else "validate")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    raise SystemExit(1 if result.get("errors") else 0)
