"""仅用本地生成的 M2 项目与 DOCX。"""
import base64
import csv
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from docx import Document
from lxml import etree

SKILL = Path(__file__).resolve().parents[1] / ".agents/skills/technical-bid"
SCRIPT = SKILL / "scripts/draft.py"
SPEC = importlib.util.spec_from_file_location("draft", SCRIPT)
draft = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(draft)


class DraftTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent)
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "合成项目"
        self.root.mkdir()
        self.plan = json.loads((SKILL / "assets/draft.example.json").read_text(encoding="utf-8"))
        self.section = self.plan["sections"][0]
        self.blocks = self.section["blocks"]
        self.template = self.root / "模板.docx"
        doc = Document()
        doc.sections[0].header.paragraphs[0].text = "合成页眉"
        doc.sections[0].footer.paragraphs[0].text = "页脚"
        doc.add_paragraph("技术").add_run("响应")
        doc.add_paragraph("原文 C1 T1")
        doc.add_table(1, 1).cell(0, 0).text = "原表"
        doc.save(str(self.template))
        source = Document()
        source.add_paragraph("列明失败记录，5分")
        source.save(str(self.root / "需求.docx"))
        self.project = {"project_id": self.plan["project_id"], "scope": "M1_M2", "inputs": [],
                        "matrix": "m.csv", "scoring_map": "s.csv", "score_totals": {"technical": 5}}
        self.register()
        (self.root / "流程.png").write_bytes(base64.b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="))
        ref = ["S", "word/document.xml#p000001", "列明失败记录"]
        for name, fields, row in [
            ("m.csv", draft.m2.MATRIX_FIELDS, ["C1", *ref, "列明", "scored", "T1", "T1=5",
                                              "技术响应", "待提供", "pending_response", "", ""]),
            ("s.csv", draft.m2.SCORE_FIELDS, ["T1", "technical", *ref, "失败记录", 5, "C1", "技术响应", ""]),
        ]:
            with (self.root / name).open("w", encoding="utf-8-sig", newline="") as stream:
                csv.writer(stream).writerows([fields, row])

    def register(self):
        self.project["inputs"] = []
        for sid, path in [("S", self.root / "需求.docx"), ("TPL", self.template)]:
            extracted = draft.m2.EXTRACTOR.extract(path)
            (self.root / f"{sid}.json").write_text(json.dumps(extracted), encoding="utf-8")
            self.project["inputs"].append({"source_id": sid, "source": str(path),
                                           "role": "template" if sid == "TPL" else "tender", "effect": "effective",
                                           "sha256": extracted["sha256"], "extracted": f"{sid}.json"})
        self.plan["template"]["sha256"] = extracted["sha256"]

    def write(self):
        for name, value in [("project", self.project), ("draft", self.plan)]:
            (self.root / f"{name}.json").write_text(json.dumps(value), encoding="utf-8")

    def cli(self, expected):
        self.write()
        proc = subprocess.run([sys.executable, "-B", str(SCRIPT), str(self.root)], capture_output=True)
        self.assertEqual(proc.returncode, expected, proc.stderr)
        return json.loads((self.root / "m3/内部核对.json").read_text(encoding="utf-8"))

    def reject(self):
        self.write()
        with self.assertRaises((ValueError, KeyError, OSError)):
            draft.run(self.root)
        self.assertFalse((self.root / "m3").exists())

    def test_cli_roundtrip_and_no_overwrite(self):
        original = self.template.read_bytes()
        report = self.cli(0)
        self.assertTrue(report["passed"])
        self.assertTrue(report["template_check"]["original_xml_preserved"])
        self.assertEqual(self.template.read_bytes(), original)
        path = self.root / "m3/工作稿.docx"
        saved = path.read_bytes()
        self.assertEqual(report["docx_sha256"], hashlib.sha256(saved).hexdigest())
        doc = Document(str(path))
        self.assertEqual([p.text for p in doc.paragraphs], ["技术响应", self.section["title"],
                         self.blocks[0]["text"], "", "原文 C1 T1"])
        self.assertEqual(doc.paragraphs[1].style.name, "Heading 2")
        self.assertEqual(len(doc.inline_shapes), 1)
        self.assertEqual(doc.tables[1].cell(0, 0).text, "原表")
        self.assertEqual(doc.sections[0].header.paragraphs[0].text, "合成页眉")
        with ZipFile(path) as package:
            tree = etree.fromstring(package.read("word/document.xml"))
        for key, ident, expected in [("clause_id", "C1", self.blocks[0]["text"]),
                                     ("score_id", "T1", self.blocks[1]["rows"][1][1]["text"])]:
            hit, = report["coverage"][key][ident]
            for field, value, wanted in [("path", "quote", expected), ("heading", "section", self.section["title"])]:
                node, = tree.xpath(hit[field], namespaces={"w": tree.nsmap["w"]})
                self.assertEqual("".join(node.itertext()), wanted)
                self.assertEqual(hit[value], wanted)
        self.assertEqual(self.cli(2), report)
        self.assertEqual(path.read_bytes(), saved)

    def test_missing_ids_are_not_inferred(self):
        self.blocks[0].pop("clause_ids")
        self.blocks[1]["rows"][1][1].pop("score_ids")
        report = self.cli(1)
        self.assertFalse(report["passed"])
        self.assertEqual(report["missing"], {"clause_id": ["C1"], "score_id": ["T1"]})

    def test_multiple_anchors_follow_template_order_and_score_can_be_missing(self):
        self.blocks[1]["rows"][1][1].pop("score_ids")
        self.plan["sections"].insert(0, {
            "after": "原文 C1 T1", "title": "另一个章节", "basis": "合成补充说明",
            "blocks": [{"type": "paragraph", "text": "补充引文", "clause_ids": ["C1"]}],
        })
        report = self.cli(1)
        self.assertEqual(report["missing"], {"clause_id": [], "score_id": ["T1"]})
        hits = report["coverage"]["clause_id"]["C1"]
        self.assertEqual([h["section"] for h in hits], [self.section["title"], "另一个章节"])
        self.assertEqual(hits[1]["quote"], "补充引文")
        self.assertTrue(report["template_check"]["original_xml_preserved"])

    def test_reject_changed_serialized_text(self):
        self.write()
        save = draft.Document().__class__.save

        def altered_save(doc, stream):
            doc.paragraphs[2].text = "与编写内容不符"
            save(doc, stream)

        with patch.object(draft.Document().__class__, "save", altered_save):
            with self.assertRaisesRegex(ValueError, "回读正文不符"):
                draft.run(self.root)
        self.assertFalse((self.root / "m3").exists())

    def test_template_eligibility(self):
        item = self.project["inputs"][1]
        for state in ("superseded", "reference", "pending"):
            item["effect"] = state
            self.reject()
        item.update(role="tender", effect="effective")
        self.reject()

    def test_explicit_new(self):
        self.plan.pop("template")
        self.section.pop("after")
        self.reject()
        self.plan["no_template"] = True
        self.reject()
        self.project["inputs"][1]["effect"] = "reference"
        self.assertIsNone(self.cli(0)["template_check"])
        self.assertEqual(Document(str(self.root / "m3/工作稿.docx")).paragraphs[0].text, self.section["title"])

    def test_anchor_missing_reused_or_ambiguous(self):
        self.section["after"] = "技术"
        self.reject()
        self.section["after"] = "技术响应"
        self.plan["sections"].append(self.section)
        self.reject()
        self.plan["sections"].pop()
        doc = Document(str(self.template))
        doc.add_paragraph(" 技术响应 ")
        doc.save(str(self.template))
        self.register()
        self.reject()

    def test_mismatch_unknown_id_and_invalid_m2(self):
        for obj, key, value in [(self.plan, "project_id", "other"), (self.plan["template"], "sha256", "0"*64),
                                (self.blocks[0], "clause_ids", ["C9"]), (self.section, "basis", " ")]:
            with patch.dict(obj, {key: value}):
                self.reject()
        (self.root / "需求.docx").write_bytes(b"changed")
        self.reject()

    def test_paths(self):
        for path in ["../流程.png", str(self.root / "流程.png"), r"C:\x.png", "https://invalid/x.png"]:
            self.blocks[2]["path"] = path
            self.reject()
        self.blocks[2]["path"] = "流程.png"
        with patch.object(draft.m2, "validate", side_effect=AssertionError("不应调用 M2")):
            with patch.dict(self.project, matrix="../m.csv"):
                self.reject()
            with patch.dict(self.project["inputs"][0], source=str(self.root.parent / "其他.docx")):
                self.reject()

    def test_symlink(self):
        try:
            (self.root / "link.png").symlink_to(self.root / "流程.png")
        except OSError:
            self.skipTest("当前宿主不支持创建链接")
        self.blocks[2]["path"] = "link.png"
        self.reject()

    def test_lost_template_part_fails_check(self):
        with ZipFile(self.template, "a") as package:
            package.writestr("word/media/unreferenced.png", (self.root / "流程.png").read_bytes())
        self.register()
        report = self.cli(1)
        self.assertFalse(report["passed"])
        self.assertIn("word/media/unreferenced.png", report["template_check"]["lost_parts"])


if __name__ == "__main__":
    unittest.main()
