import csv
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("check_matrix", ROOT / ".agents/skills/technical-bid/scripts/check_matrix.py")
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class MatrixTests(unittest.TestCase):
    def setUp(self):
        (ROOT / "tests/.tmp").mkdir(exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=ROOT / "tests/.tmp")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / "analysis").mkdir()
        self.source = self.root / "synthetic.docx"
        with ZipFile(self.source, "w") as z:
            z.writestr("word/document.xml", '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>合成评分5分</w:t></w:r></w:p></w:body></w:document>')
        digest = hashlib.sha256(self.source.read_bytes()).hexdigest()
        self.config = {"scope": "M1_M2", "inputs": [{"source_id": "S", "source": str(self.source), "sha256": digest, "extracted": "analysis/source.json"}], "score_totals": {"technical": 5}}
        (self.root / "analysis/source.json").write_text(json.dumps(MODULE.EXTRACTOR.extract(self.source)))
        self.matrix = [dict(zip(MODULE.MATRIX_FIELDS, ["C1", "S", "word/document.xml#p000001", "合成评分5分", "合成要求", "scored", "T1", "T1=5", "合成章节", "待提供", "pending_response", "", ""]))]
        self.scores = [dict(zip(MODULE.SCORE_FIELDS, ["T1", "technical", "S", "word/document.xml#p000001", "合成评分5分", "合成评分", "5", "C1", "合成章节", ""]))]

    def check(self):
        (self.root / "project.json").write_text(json.dumps(self.config))
        for filename, rows, fields in (("技术响应矩阵.csv", self.matrix, MODULE.MATRIX_FIELDS), ("评分项映射.csv", self.scores, MODULE.SCORE_FIELDS)):
            with (self.root / "analysis" / filename).open("w", encoding="utf-8-sig", newline="") as f:
                w = csv.DictWriter(f, fieldnames=fields)
                w.writeheader()
                w.writerows(rows)
        return MODULE.validate(self.root)

    def test_valid_minimal_fixture(self):
        self.assertTrue(self.check()["passed"])

    def test_source_change_rejected(self):
        self.source.write_text("已变化")
        self.assertIn("Source hash changed: S", self.check()["errors"])

    def test_forged_saved_extraction_rejected(self):
        file = self.root / "analysis/source.json"
        saved = json.loads(file.read_text())
        saved["records"][0]["text"] = "伪造原文"
        file.write_text(json.dumps(saved))
        self.matrix[0]["source_quote"] = "伪造原文"
        self.scores[0]["source_quote"] = "伪造原文"
        result = self.check()
        self.assertFalse(result["passed"])
        self.assertIn("Saved extraction differs from source (records): S", result["errors"])

    def test_unknown_locator_and_fabricated_quote_rejected(self):
        self.matrix[0]["source_locator"] = "word/document.xml#p999999"
        self.assertFalse(self.check()["passed"])
        self.matrix[0]["source_locator"] = "word/document.xml#p000001"
        self.matrix[0]["source_quote"] = "伪造原文"
        self.assertFalse(self.check()["passed"])

    def test_duplicate_and_approved_state_rejected(self):
        self.matrix.append(dict(self.matrix[0]))
        self.matrix[0]["status"] = "approved"
        result = self.check()
        self.assertFalse(result["passed"])
        self.assertTrue(any("duplicate" in e for e in result["errors"]))

    def test_missing_reverse_score_link_and_wrong_total_rejected(self):
        self.scores[0]["clause_ids"] = "UNKNOWN"
        self.config["score_totals"]["technical"] = 6
        result = self.check()
        self.assertFalse(result["passed"])
        self.assertIn("Score total mismatch: technical", result["errors"])

    def test_derived_path_escape_rejected(self):
        self.config["inputs"][0]["extracted"] = "../../outside.json"
        with self.assertRaises(ValueError):
            self.check()


if __name__ == "__main__":
    (ROOT / "tests/.tmp").mkdir(exist_ok=True)
    unittest.main()
