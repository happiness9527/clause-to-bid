import csv
import importlib.util
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

from openpyxl import Workbook
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject, NumberObject

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / ".agents/skills/technical-bid/scripts"
SPEC = importlib.util.spec_from_file_location("check_matrix", SCRIPTS / "check_matrix.py")
CHECK = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(CHECK)


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def save(path, data):
    path.write_text(json.dumps(data), encoding="utf-8")


def make_pdf(path):
    writer = PdfWriter()
    page = writer.add_blank_page(200, 200)
    font = DictionaryObject({NameObject(k): NameObject(v) for k, v in
                             [("/Type", "/Font"), ("/Subtype", "/Type1"), ("/BaseFont", "/Helvetica")]})
    page["/Resources"][NameObject("/Font")] = DictionaryObject({NameObject("/F1"): font})
    text = DecodedStreamObject()
    text.set_data(b"BT /F1 12 Tf 20 100 Td (Score 5) Tj ET")
    page[NameObject("/Contents")] = writer._add_object(text)
    writer.add_blank_page(200, 200)
    page = writer.add_blank_page(200, 200)
    image = DecodedStreamObject()
    image.set_data(b"\x80")
    image[NameObject("/Subtype")] = NameObject("/Image")
    image[NameObject("/ColorSpace")] = NameObject("/DeviceGray")
    for key, value in [("/Width", 1), ("/Height", 1), ("/BitsPerComponent", 8)]:
        image[NameObject(key)] = NumberObject(value)
    page["/Resources"][NameObject("/XObject")] = DictionaryObject({NameObject("/Im"): writer._add_object(image)})
    content = DecodedStreamObject()
    content.set_data(b"q 200 0 0 200 0 0 cm /Im Do Q")
    page[NameObject("/Contents")] = writer._add_object(content)
    writer.write(path)


class IntakeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=ROOT / "tests")
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.project = self.base / "project"
        self.files = self.base / "files"
        self.files.mkdir()
        self.doc = self.files / "原件.docx"
        with ZipFile(self.doc, "w") as z:
            z.writestr("word/document.xml", f'<w:document xmlns:w="{CHECK.EXTRACTOR.W[1:-1]}">'
                       '<w:body><w:p><w:r><w:t>合成评分5分</w:t></w:r></w:p></w:body></w:document>')

    def cli(self, *args, script="intake.py", ok=True):
        run = subprocess.run([sys.executable, "-B", SCRIPTS / script, *args], cwd=self.base,
                             capture_output=True, text=True)
        self.assertEqual(run.returncode == 0, ok, run.stderr + run.stdout)
        return json.loads(run.stdout) if run.stdout else None

    def fill(self, config, source="S001", loc="word/document.xml#p000001", quote="合成评分5分"):
        config["score_totals"] = {"technical": 5}
        save(self.project / "project.json", config)
        rows = {"matrix": ["C", source, loc, quote, "要求", "scored", "T", "T=5", "章节",
                           "待提供", "pending_response", "", ""],
                "scoring_map": ["T", "technical", source, loc, quote, "评分", "5", "C", "章节", ""]}
        for key, row in rows.items():
            with (self.project / config[key]).open("a", encoding="utf-8", newline="") as f:
                csv.writer(f).writerow(row)

    def test_deleted_intake_source(self):
        self.cli("init", self.project, self.doc, "--addendum", self.doc)
        config = read(self.project / "project.json")
        config["inputs"].pop()
        self.fill(config)
        self.assertIn("收件清单", str(CHECK.validate(self.project)["errors"]))
        (self.project / "analysis/received.json").unlink()
        self.assertIn("收件清单", str(CHECK.validate(self.project)["errors"]))

    def test_multi_input_portable_and_forged_indexes(self):
        pdf, xlsx = self.files / "评分.pdf", self.files / "补遗.xlsx"
        make_pdf(pdf)
        book = Workbook()
        sheet = book.active
        sheet.title = "表;一"
        sheet["B2"], sheet["C3"], sheet["A1"] = "=1/0", "隐藏列", "明文"
        sheet.row_dimensions[2].hidden = True
        sheet.column_dimensions["C"].hidden = True
        other = book.create_sheet("补遗")
        other.sheet_state = "veryHidden"
        other["A1"] = "更正"
        book.save(xlsx)
        before = {p: p.read_bytes() for p in self.files.iterdir()}
        self.cli("init", self.project, self.doc, pdf, "--addendum", xlsx)
        self.assertEqual(before, {p: p.read_bytes() for p in self.files.iterdir()})
        self.project = self.project.rename(self.base / "moved")
        self.files.rename(self.base / "unavailable")
        config = read(self.project / "project.json")
        self.assertEqual([i["role"] for i in config["inputs"]], ["tender", "tender", "addendum"])
        for item in config["inputs"]:
            self.assertFalse(Path(item["source"]).is_absolute())
            self.assertEqual(read(self.project / item["extracted"])["source"], item["source"])
        pages, cells = [self.project / i["extracted"] for i in config["inputs"][1:]]
        pdf_index = read(pages)
        self.assertEqual(pdf_index["ocr_pages"], [2, 3])
        self.assertIn("no_text", pdf_index["records"][1]["flags"])
        self.assertIn("suspected_scan", pdf_index["records"][2]["flags"])
        records = read(cells)["records"]
        self.assertEqual([r["hidden"] for r in records], [False, True, True, True])
        self.assertEqual(records[1]["locator"], "表%3B一!B2")
        self.assertTrue(records[1]["formula"])
        self.assertEqual(records[1]["text"], "=1/0")
        self.assertFalse(CHECK.validate(self.project)["passed"])
        self.fill(config, "S002", "page:1", "Score 5")
        with (self.project / config["matrix"]).open("a", encoding="utf-8", newline="") as stream:
            csv.writer(stream).writerow(["C2", "S003", "补遗!A1", "更正", "补遗", "required",
                                         "", "", "章节", "待提供", "pending_response", "", ""])
        self.assertTrue(self.cli(self.project, script="check_matrix.py")["passed"])
        for path, key, value in [(pages, "text", "伪造"), (pages, "needs_ocr", True),
                                 (cells, "hidden", True), (cells, "formula", True)]:
            index = read(path)
            fake = read(path)
            fake["records"][0][key] = value
            save(path, fake)
            self.assertIn("Saved extraction differs", str(CHECK.validate(self.project)["errors"]))
            save(path, index)

    def test_legacy_override_exact_unique_and_read_only(self):
        self.cli("init", self.project, self.doc)
        config = read(self.project / "project.json")
        item = config["inputs"][0]
        item.update(source=r"C:\old\原件.docx", mtime_ns=1)
        saved = CHECK.EXTRACTOR.extract(self.doc)
        saved["source"] = item["source"]
        save(self.project / item["extracted"], saved)
        self.fill(config)
        snapshot = {p: (p.read_bytes(), p.stat().st_mtime_ns)
                    for p in self.project.rglob("*") if p.is_file()}
        result = self.cli(self.project, "--source-dir", self.files, script="check_matrix.py")
        self.assertTrue(result["passed"])
        self.assertEqual(snapshot, {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in snapshot})
        nested = self.files / "sub"
        nested.mkdir()
        shutil.copyfile(self.doc, nested / self.doc.name)
        self.assertIn("Ambiguous", str(CHECK.validate(self.project, self.files)["errors"]))
        (nested / self.doc.name).rename(nested / "新名字.docx")
        self.doc.write_bytes(b"changed")
        self.assertFalse(CHECK.validate(self.project, self.files)["passed"])
        self.assertFalse(CHECK.validate(self.project, nested)["passed"])

    def test_relative_escape_and_symlink(self):
        self.cli("init", self.project, self.doc)
        config = read(self.project / "project.json")
        for source in ("../files/原件.docx", r"..\files\原件.docx"):
            config["inputs"][0]["source"] = source
            save(self.project / "project.json", config)
            for directory in (None, self.files):
                with self.assertRaises(ValueError):
                    CHECK.validate(self.project, directory)
        try:
            (self.project / "link").symlink_to(self.files, target_is_directory=True)
        except OSError:
            self.skipTest("当前系统不允许创建目录链接")
        with self.assertRaises(ValueError):
            CHECK.within(self.project, "link/原件.docx")

    def test_extract_no_overwrite_and_failed_init(self):
        out = self.base / "index.json"
        self.cli("extract", self.doc, "--out", out)
        self.assertEqual(read(out), CHECK.EXTRACTOR.extract(self.doc))
        self.cli("extract", self.doc, "--out", out, ok=False)
        self.cli("init", self.project, self.doc, out, ok=False)
        self.assertEqual(list(self.project.iterdir()), [])
        self.cli("init", self.project, self.doc)
        self.cli("init", self.project, self.doc, ok=False)


if __name__ == "__main__":
    unittest.main()
