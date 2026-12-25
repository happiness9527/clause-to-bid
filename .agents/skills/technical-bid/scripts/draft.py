"""按已编写的项目数据组装 M3 内部工作稿。"""
import argparse
import csv
import hashlib
import importlib.util
import json
from io import BytesIO
from pathlib import Path, PureWindowsPath
from zipfile import ZipFile

from docx import Document
from docx.shared import Cm

spec = importlib.util.spec_from_file_location("check_matrix", Path(__file__).with_name("check_matrix.py"))
m2 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m2)


def require(ok, message):
    if not ok:
        raise ValueError(message)


def text(value):
    require(isinstance(value, str) and value.strip(), "需要非空文字")
    return value


def fields(obj, allowed):
    require(isinstance(obj, dict) and not obj.keys() - set(allowed.split()),
            f"仅允许字段 {allowed}")


def local(root, name, source=False):
    path = Path(text(name))
    if source and path.is_absolute():
        path = path.relative_to(root)
    require(not path.anchor and not PureWindowsPath(str(path)).anchor, f"拒绝绝对路径 {name}")
    target = root
    for part in path.parts:
        require(part != ".." and ":" not in part and "\\" not in part
                and part == part.rstrip(" ."), f"危险路径 {name}")
        target /= part
        require(not target.is_symlink() and not getattr(target, "is_junction", lambda: False)(),
                f"拒绝链接 {name}")
    require(target.resolve(strict=True).is_relative_to(root) and target.is_file(), f"非项目文件 {name}")
    return target


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load(root):
    plan = json.loads(local(root, "draft.json").read_text(encoding="utf-8-sig"))
    project = json.loads(local(root, "project.json").read_text(encoding="utf-8"))
    fields(plan, "project_id template no_template sections")
    require(text(plan["project_id"]) == project["project_id"], "project_id 不匹配")
    # M2 会自行打开所有登记原件，必须先约束它的全部读取路径。
    sources = {}
    for item in project["inputs"]:
        sources[text(item["source_id"])] = local(root, item["source"], source=True)
        local(root, item["extracted"])
    paths = {
        "clause_id": local(root, project.get("matrix", "analysis/技术响应矩阵.csv")),
        "score_id": local(root, project.get("scoring_map", "analysis/评分项映射.csv")),
    }
    result = m2.validate(root)
    require(result["passed"], "M2 校验失败 " + "；".join(result["errors"]))
    coverage = {}
    for key, path in paths.items():
        with path.open(encoding="utf-8-sig", newline="") as stream:
            coverage[key] = {row[key]: [] for row in csv.DictReader(stream)}

    templates = [x for x in project["inputs"] if x.get("role") == "template"]
    require(all(x.get("effect") in {"effective", "superseded", "reference"} for x in templates),
            "存在效力未核实的模板")
    template_ids = {x["source_id"] for x in templates if x["effect"] == "effective"}
    if template_ids:
        require(plan.get("template", {}).get("source_id") in template_ids, "必须使用本项目登记的模板")
    template = None
    if "template" in plan:
        require("no_template" not in plan, "模板模式冲突")
        ref = plan["template"]
        fields(ref, "source_id sha256")
        require(text(ref["source_id"]) in template_ids, "所选文件不是有效模板")
        template = sources[ref["source_id"]]
        require(template.suffix.lower() == ".docx" and digest(template) == ref["sha256"],
                "模板类型或 SHA-256 不匹配")
    else:
        require(plan.get("no_template") is True, "无规定模板须显式指定 no_template=true")
    return plan, template, coverage


def block(doc, root, item):
    kind = item["type"]
    if kind == "paragraph":
        fields(item, "type text clause_ids score_ids")
        return doc.add_paragraph(text(item["text"]))._p, [item]
    if kind == "table":
        fields(item, "type rows")
        rows = item["rows"]
        require(isinstance(rows, list) and rows and rows[0] and
                all(isinstance(r, list) and len(r) == len(rows[0]) for r in rows), "需要矩形表格")
        table = doc.add_table(rows=len(rows), cols=len(rows[0]))
        entries = []
        for row, values in zip(table.rows, rows):
            for cell, value in zip(row.cells, values):
                entry = {"text": value} if isinstance(value, str) else value
                fields(entry, "text clause_ids score_ids")
                cell.text = text(entry["text"])
                entries.append(entry)
        return table._tbl, entries
    require(kind == "image", f"未知块类型 {kind}")
    fields(item, "type path width_cm")
    path = local(root, item["path"])
    width = item.get("width_cm", 12)
    require(path.suffix.lower() in {".png", ".jpg", ".jpeg"} and 0 < width <= 50, "图片格式或宽度错误")
    p = doc.add_paragraph()
    p.add_run().add_picture(str(path), width=Cm(width))
    return p._p, []


def assemble(root, doc, plan):
    anchors = {}
    for p in doc.paragraphs:
        anchors.setdefault(m2.EXTRACTOR.paragraph_text(p._p).strip(), []).append(p._p)
    inserted = {}
    require(isinstance(plan["sections"], list) and plan["sections"], "缺少章节")
    for section in plan["sections"]:
        fields(section, "after title level basis blocks")
        text(section["basis"])
        cursor = None
        if "template" in plan:
            key = text(section["after"]).strip()
            matches = anchors.pop(key, [])
            require(len(matches) == 1, f"锚点缺失、重复或已使用 {key}")
            cursor = matches[0]
        else:
            require("after" not in section, "新建模式没有模板锚点")
        level = section.get("level", 1)
        require(type(level) is int and 1 <= level <= 9, "标题级别错误")
        require(isinstance(section["blocks"], list) and section["blocks"], "缺少正文块")
        heading = doc.add_heading(text(section["title"]), level)._p
        nodes = [(heading, None)] + [block(doc, root, b) for b in section["blocks"]]
        for node, entries in nodes:
            if cursor is not None:
                cursor.addnext(node)
            cursor = node
            inserted[node] = (section, entries)
    positions = {i: inserted[node] for i, node in enumerate(doc._element.body) if node in inserted}
    require(len(positions) == len(inserted), "新增节点未全部进入正文")
    return positions


def audit(data, inserted, coverage, original_xml, template):
    # 按序列化后的正文位置取证。仅在回读的内存副本中移除新增节点以比较原模板。
    doc = Document(BytesIO(data))
    body = doc._element.body
    nodes = list(body)
    locators = {p: f"word/document.xml#p{i:06d}"
                for i, p in enumerate(doc._element.xpath(".//w:p"), 1)}
    for index, (section, entries) in inserted.items():
        node = nodes[index]
        if entries is None:
            title = m2.EXTRACTOR.paragraph_text(node)
            require(title == section["title"], "回读标题不符")
            heading = node.getroottree().getpath(node)
        elif entries:
            paragraphs = [node] if node.tag.endswith("}p") else node.xpath(".//w:p")
            require(len(paragraphs) == len(entries), "回读正文结构不符")
            for p, entry in zip(paragraphs, entries):
                quote = m2.EXTRACTOR.paragraph_text(p)
                require(quote == entry["text"], "回读正文不符")
                hit = {"locator": locators[p], "section": title, "heading": heading, "quote": quote,
                       "path": p.getroottree().getpath(p), "basis": section["basis"]}
                for key, rows in coverage.items():
                    ids = entry.get(key + "s", [])
                    require(isinstance(ids, list), f"{key}s 应为数组")
                    for identifier in ids:
                        require(identifier in rows, f"未知 {key} {identifier}")
                        rows[identifier].append(hit)
        else:
            require(node.xpath(".//w:drawing"), "配图未写入")
    for index in inserted:
        body.remove(nodes[index])
    if template is None:
        return None
    with ZipFile(template) as old, ZipFile(BytesIO(data)) as new:
        names = set(new.namelist())
        lost = [n for n in old.namelist() if not n.endswith("/") and n not in names]
        changed = [n for n in old.namelist() if n.startswith(("word/header", "word/footer", "word/media/"))
                   and n in names and old.read(n) != new.read(n)]
    return {"original_xml_preserved": doc._element.xml == original_xml,
            "lost_parts": lost, "changed_headers_footers_media": changed,
            "source_sha256": digest(template)}


def run(root):
    root = Path(root).resolve(strict=True)
    plan, template, coverage = load(root)
    doc = Document(str(template) if template else None)
    original_xml = doc._element.xml
    inserted = assemble(root, doc, plan)
    stream = BytesIO()
    doc.save(stream)
    data = stream.getvalue()
    check = audit(data, inserted, coverage, original_xml, template)
    if check is not None:
        check["passed"] = (check["original_xml_preserved"] and not check["lost_parts"]
                           and not check["changed_headers_footers_media"]
                           and check["source_sha256"] == plan["template"]["sha256"])
    missing = {key: [k for k, hits in rows.items() if not hits] for key, rows in coverage.items()}
    report = {"project_id": plan["project_id"], "docx_sha256": hashlib.sha256(data).hexdigest(),
              "template": plan.get("template"), "template_check": check, "coverage": coverage,
              "missing": missing, "passed": (check is None or check["passed"]) and not any(missing.values()),
              "limit": "仅内部工作稿结构与登记项定位检查，未核实事实、审批、版式或投标符合性。"}
    out = root / "m3"
    out.mkdir()
    target = out / "工作稿.docx"
    with target.open("xb") as stream:
        stream.write(data)
    require(digest(target) == report["docx_sha256"], "落盘文件与核对版本不一致")
    with (out / "内部核对.json").open("x", encoding="utf-8") as stream:
        json.dump(report, stream, ensure_ascii=False, indent=2)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, metavar="ROOT")
    args = parser.parse_args()
    try:
        report = run(args.root)
    except Exception as exc:
        parser.error(f"{type(exc).__name__} {exc}")
    print(json.dumps({k: v for k, v in report.items() if k != "coverage"}, ensure_ascii=False))
    raise SystemExit(0 if report["passed"] else 1)
