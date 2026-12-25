import hashlib
import importlib.util
from pathlib import Path
import tempfile
import unittest
from zipfile import ZipFile
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("extract_docx", ROOT / ".agents/skills/technical-bid/scripts/extract_docx.py")
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)
NS = MODULE.W[1:-1]


class ExtractTests(unittest.TestCase):
    def setUp(self):
        temp_root = ROOT / "tests/.tmp"
        temp_root.mkdir(exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=temp_root)
        self.addCleanup(self.temp.cleanup)

    def package(self, body, extras=None):
        path = Path(self.temp.name) / "input.docx"
        with ZipFile(path, "w") as package:
            package.writestr("word/document.xml", f'<w:document xmlns:w="{NS}"><w:body>{body}</w:body></w:document>')
            for name, content in (extras or {}).items():
                package.writestr(name, content)
        return path

    def test_order_table_locator_and_read_only_hash(self):
        path = self.package('<w:p><w:r><w:t>正文</w:t></w:r></w:p><w:tbl><w:tr><w:tc><w:p><w:r><w:t>★必需表格条款</w:t></w:r></w:p></w:tc></w:tr></w:tbl>')
        original = path.read_bytes()
        result = MODULE.extract(path)
        self.assertEqual([r["text"] for r in result["records"]], ["正文", "★必需表格条款"])
        self.assertTrue(result["records"][1]["table_path"])
        self.assertEqual(result["sha256"], hashlib.sha256(original).hexdigest())
        self.assertEqual(path.read_bytes(), original)

    def test_textbox_not_duplicated_and_deleted_text_flagged(self):
        result = MODULE.extract(self.package('<w:p><w:r><w:t>外层</w:t><w:drawing><w:txbxContent><w:p><w:r><w:t>框内</w:t></w:r></w:p></w:txbxContent></w:drawing></w:r><w:del><w:r><w:delText>废弃</w:delText></w:r></w:del></w:p>'))
        self.assertEqual([r["text"] for r in result["records"]], ["外层", "框内"])
        self.assertEqual(result["features"]["del"], 1)

    def test_header_notes_and_external_link_inventory(self):
        result = MODULE.extract(self.package('<w:p><w:r><w:t>正文</w:t></w:r></w:p>', {
            "word/header1.xml": f'<w:hdr xmlns:w="{NS}"><w:p><w:r><w:t>页眉</w:t></w:r></w:p></w:hdr>',
            "word/footnotes.xml": f'<w:footnotes xmlns:w="{NS}"><w:footnote><w:p><w:r><w:t>脚注</w:t></w:r></w:p></w:footnote></w:footnotes>',
            "word/_rels/document.xml.rels": '<Relationships><Relationship Id="r1" TargetMode="External" Type="hyperlink" Target="https://example.invalid/"/></Relationships>',
            "word/media/image1.png": b"not parsed",
            "word/embeddings/data.bin": b"not executed"}))
        self.assertIn("页眉", [r["text"] for r in result["records"]])
        self.assertIn("脚注", [r["text"] for r in result["records"]])
        self.assertEqual(len(result["external_relationships"]), 1)
        self.assertEqual(len(result["media"]), 1)
        self.assertEqual(len(result["embedded"]), 1)

    def test_invalid_input_rejected(self):
        path = self.package("<broken>")
        with self.assertRaises(ET.ParseError):
            MODULE.extract(path)

    def test_simple_fields_moves_and_alternative_content_flagged(self):
        result = MODULE.extract(self.package('<w:p><w:fldSimple w:instr="PAGE"><w:r><w:t>1</w:t></w:r></w:fldSimple></w:p><w:moveFrom><w:p><w:r><w:t>移出旧文</w:t></w:r></w:p></w:moveFrom><w:moveTo><w:p><w:r><w:t>移入新文</w:t></w:r></w:p></w:moveTo><mc:AlternateContent xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006"><mc:Choice Requires="w"><w:p><w:r><w:t>兼容分支</w:t></w:r></w:p></mc:Choice></mc:AlternateContent>'))
        self.assertTrue(all(result["features"][name] == 1 for name in ("fldSimple", "moveFrom", "moveTo", "AlternateContent")))
        self.assertNotIn("移出旧文", [r["text"] for r in result["records"]])
        self.assertIn("移入新文", [r["text"] for r in result["records"]])


if __name__ == "__main__":
    unittest.main()
