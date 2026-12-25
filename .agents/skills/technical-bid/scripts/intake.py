"""离线登记 DOCX、文本 PDF、XLSX，生成可复查的 M2 索引。"""
import argparse
import hashlib
import importlib.util
import json
import shutil
from pathlib import Path, PureWindowsPath
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as ET
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location("bid_extract_docx", HERE / "extract_docx.py")
EXTRACTOR = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(EXTRACTOR)


def digest(path):
    with path.open("rb") as stream:
        sha = hashlib.sha256()
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            sha.update(block)
        return sha.hexdigest()


def pdf_index(path):
    from pypdf import PdfReader

    records, ocr = [], []
    with path.open("rb") as stream:
        reader = PdfReader(stream)
        if reader.is_encrypted:
            raise ValueError("不支持加密 PDF")
        for number, page in enumerate(reader.pages, 1):
            text = page.extract_text() or ""
            images = len(page.images)
            flags = []
            if not text.strip():
                flags.append("no_text")
            if images and len("".join(text.split())) < 50:
                flags.append("suspected_scan")
            if flags:
                ocr.append(number)
            records.append({"locator": f"page:{number}", "page": number, "text": text,
                            "images": images, "flags": flags, "needs_ocr": bool(flags)})
    return {"records": records, "ocr_pages": ocr,
            "limitations": ["无文本页及疑似扫描页需人工核对并按需 OCR。阅读顺序、表格与图片需复核。"]}


def hidden_dimensions(package, sheet):
    # openpyxl 的只读工作表不提供 row_dimensions / column_dimensions。
    rows, columns = set(), []
    with package.open(sheet._worksheet_path) as stream:
        for _, node in ET.iterparse(stream):
            tag = node.tag.rsplit("}", 1)[-1]
            if node.get("hidden") in ("1", "true"):
                if tag == "row":
                    rows.add(int(node.attrib["r"]))
                elif tag == "col":
                    columns.append((int(node.attrib["min"]), int(node.attrib["max"])))
            node.clear()
    return rows, columns


def xlsx_index(path):
    from openpyxl import load_workbook

    records, sheets = [], []
    with ZipFile(path) as package:
        if sum(i.file_size for i in package.infolist()) > 100 * 1024 * 1024:
            raise ValueError("XLSX 解压大小超过 100 MiB")
        book = load_workbook(path, read_only=True, data_only=False, keep_links=False)
        try:
            for sheet in book.worksheets:
                rows, cols = hidden_dimensions(package, sheet)
                sheets.append({"name": sheet.title, "state": sheet.sheet_state,
                               "hidden_rows": sorted(rows), "hidden_columns": cols})
                # 分号是矩阵中的多定位分隔符。
                name = sheet.title.replace("%", "%25").replace(";", "%3B")
                sheet.reset_dimensions()
                for row in sheet.iter_rows():
                    for cell in row:
                        if cell.value is None:
                            continue
                        formula = cell.data_type == "f"
                        value = cell.value
                        if formula and not isinstance(value, str):
                            value = getattr(value, "text", None) or json.dumps(dict(value), sort_keys=True)
                        hidden = sheet.sheet_state != "visible" or cell.row in rows or any(
                            lo <= cell.column <= hi for lo, hi in cols)
                        records.append({"locator": f"{name}!{cell.coordinate}", "sheet": sheet.title,
                                        "cell": cell.coordinate, "text": str(value),
                                        "formula": formula, "hidden": hidden})
        finally:
            book.close()
    return {"records": records, "sheets": sheets,
            "limitations": ["仅提取有值单元格，保留公式，不计算、不更新外链。显示格式、图片和图表需人工核对。"]}


def extract(source):
    path = Path(source).resolve(strict=True)
    kind = path.suffix.lower()
    if kind == ".docx":
        result = EXTRACTOR.extract(path)
        if "word/document.xml" not in result["text_parts"]:
            raise ValueError("缺少 DOCX 正文")
        return result
    if kind not in (".pdf", ".xlsx"):
        raise ValueError(f"不支持的文件类型 {path.name}")
    sha = digest(path)
    result = pdf_index(path) if kind == ".pdf" else xlsx_index(path)
    return {"source": str(path), "sha256": sha, "bytes": path.stat().st_size,
            "format": kind[1:], **result}


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2)
        stream.write("\n")


def received(items):
    return [{**{k: item[k] for k in ("source_id", "role", "sha256", "extracted")},
             "filename": PureWindowsPath(item["source"]).name} for item in items]


def initialize(root, inputs):
    assets = HERE.parent / "assets"
    project = json.loads((assets / "project.example.json").read_text(encoding="utf-8"))
    project.update(project_id=root.resolve().name, score_totals={})
    root.mkdir(parents=True, exist_ok=True)
    if any(root.iterdir()):
        raise ValueError("项目目录必须为空")
    with TemporaryDirectory(dir=root) as tmp:
        stage = Path(tmp)
        for number, (role, path) in enumerate(inputs, 1):
            sid = f"S{number:03d}"
            source = f"sources/{sid}/{path.name}"
            index = f"analysis/{sid}.json"
            copy = stage / source
            copy.parent.mkdir(parents=True)
            before = digest(path)
            shutil.copyfile(path, copy)
            result = extract(copy)
            if before != result["sha256"] or digest(path) != before:
                raise ValueError(f"原件在登记期间发生变化 {path.name}")
            result["source"] = source
            write_json(stage / index, result)
            project["inputs"].append({"source_id": sid, "role": role, "effect": "pending",
                                      "source": source, "sha256": before, "bytes": result["bytes"],
                                      "extracted": index})
        for key, template in (("matrix", "response-matrix.csv"), ("scoring_map", "scoring-map.csv")):
            header = (assets / template).read_text(encoding="utf-8-sig")
            (stage / project[key]).write_text(header, encoding="utf-8-sig")
        # 独立保留初次收件清单，项目配置中修改效力不应改变收件范围。
        write_json(stage / "analysis/received.json", received(project["inputs"]))
        write_json(stage / "project.json", project)
        for name in ("sources", "analysis", "project.json"):
            (stage / name).rename(root / name)
    return {"project": str(root / "project.json"), "inputs": project["inputs"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    init = commands.add_parser("init", help="在新目录或空目录中登记多份输入并提取")
    init.add_argument("root", type=Path)
    init.add_argument("sources", type=Path, nargs="+", help="招标原件，可列多份")
    init.add_argument("--template", type=Path, action="append", default=[], help="模板，可重复")
    init.add_argument("--addendum", type=Path, action="append", default=[], help="补遗，可重复")
    single = commands.add_parser("extract", help="只读提取单份原件，拒绝覆盖")
    single.add_argument("source", type=Path)
    single.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.command == "init":
            inputs = [(role, path) for role, paths in (("tender", args.sources),
                      ("template", args.template), ("addendum", args.addendum)) for path in paths]
            summary = initialize(args.root, inputs)
        else:
            result = extract(args.source)
            if digest(args.source) != result["sha256"]:
                raise ValueError("原件在提取期间发生变化")
            write_json(args.out, result)
            summary = {"output": str(args.out), "sha256": result["sha256"], "records": len(result["records"])}
            if "ocr_pages" in result:
                summary["ocr_pages"] = result["ocr_pages"]
    except Exception as exc:
        parser.exit(1, f"提取失败 {exc}\n")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
