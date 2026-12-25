"""Read-only OOXML text/provenance extraction; no macros or external requests."""
import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path
from zipfile import ZipFile
import xml.etree.ElementTree as ET

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
PREFIXES = {
    W[1:-1]: "w",
    "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing": "wp",
    "http://schemas.openxmlformats.org/drawingml/2006/main": "a",
    "http://schemas.openxmlformats.org/markup-compatibility/2006": "mc",
}


def tag_name(tag):
    if tag.startswith("{"):
        namespace, local = tag[1:].split("}", 1)
        return PREFIXES.get(namespace, "ns") + ":" + local
    return tag


def walk_paths(root):
    def walk(element, path, table_path):
        if element.tag == W + "tc":
            table_path = path
        yield element, path, table_path
        counts = Counter()
        for child in element:
            counts[child.tag] += 1
            yield from walk(child, path + "/" + tag_name(child.tag) + f"[{counts[child.tag]}]", table_path)
    yield from walk(root, "/" + tag_name(root.tag) + "[1]", None)


def paragraph_text(paragraph):
    chunks = []
    def visit(element):
        for child in element:
            if child.tag == W + "p":
                continue
            if child.tag == W + "t":
                chunks.append(child.text or "")
            elif child.tag == W + "tab":
                chunks.append("\t")
            elif child.tag in (W + "br", W + "cr"):
                chunks.append("\n")
            elif child.tag not in (W + "del", W + "moveFrom"):
                visit(child)
    visit(paragraph)
    return "".join(chunks)


def extract(source):
    source = Path(source).resolve(strict=True)
    raw = source.read_bytes()
    records, relationships = [], []
    with ZipFile(source) as package:
        infos = package.infolist()
        if sum(item.file_size for item in infos) > 100 * 1024 * 1024:
            raise ValueError("OOXML expanded size exceeds the 100 MiB extraction limit")
        names = package.namelist()
        text_parts = [name for name in names if name.startswith("word/") and name.endswith(".xml")
                      and (name == "word/document.xml" or Path(name).name.startswith(
                          ("header", "footer", "footnotes", "endnotes", "comments")))]
        flags = Counter()
        for part in sorted(text_parts, key=lambda value: (value != "word/document.xml", value)):
            root = ET.fromstring(package.read(part))
            number = 0
            for element, path, table_path in walk_paths(root):
                local = element.tag.rsplit("}", 1)[-1]
                if local in ("drawing", "pict", "object", "altChunk", "del", "ins", "instrText",
                             "fldSimple", "moveFrom", "moveTo", "AlternateContent"):
                    flags[local] += 1
                if element.tag != W + "p":
                    continue
                number += 1
                style = element.find("./" + W + "pPr/" + W + "pStyle")
                records.append({"part": part, "paragraph_id": f"p{number:06d}",
                    "locator": f"{part}#p{number:06d}", "xml_path": path,
                    "text": "" if "/w:del[" in path or "/w:moveFrom[" in path else paragraph_text(element),
                    "style": style.get(W + "val") if style is not None else None,
                    "table_path": table_path})
        for part in names:
            if not part.endswith(".rels"):
                continue
            for relationship in ET.fromstring(package.read(part)):
                if relationship.get("TargetMode") == "External":
                    relationships.append({"part": part, "id": relationship.get("Id"),
                        "type": relationship.get("Type"), "target": relationship.get("Target")})
        media = [name for name in names if name.startswith("word/media/") and not name.endswith("/")]
        embedded = [name for name in names if not name.endswith("/") and
                    (name.startswith("word/embeddings/") or "vbaProject" in name)]
        return {"source": str(source), "sha256": hashlib.sha256(raw).hexdigest(),
            "bytes": len(raw), "text_parts": text_parts, "part_inventory": names,
            "records": records, "features": dict(flags), "media": media,
            "embedded": embedded, "external_relationships": relationships,
            "limitations": ["No OCR, embedded-file parsing, macro execution or field evaluation",
                "Paragraph locators require the matching input SHA-256; they are not page numbers",
                "Deleted text excluded; tracked changes and alternative layout branches need review"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    if args.out.resolve() == args.source.resolve():
        parser.error("Output must not be the source document")
    result = extract(args.source)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, ensure_ascii=False, indent=2)
    print(json.dumps({"records": len(result["records"]), "sha256": result["sha256"],
                      "output": str(args.out.resolve())}, ensure_ascii=False))


if __name__ == "__main__":
    main()
