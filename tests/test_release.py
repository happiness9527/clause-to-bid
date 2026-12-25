"""合成 M2 原件、成稿、证据和复核记录，无外部项目依赖。"""
import csv
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from zipfile import ZipFile

from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject as N

SKILL = Path(__file__).resolve().parents[1] / ".agents/skills/technical-bid"
sys.path.insert(0, str(SKILL / "scripts"))
import check_release as gate


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")


def docx(path, *lines):
    body = "".join(f"<w:p><w:r><w:t>{line}</w:t></w:r></w:p>" for line in lines)
    with ZipFile(path, "w") as archive:
        archive.writestr("word/document.xml", f'<w:document xmlns:w="{gate.check_matrix.EXTRACTOR.W[1:-1]}">'
                         f"<w:body>{body}</w:body></w:document>")


def pdf(path, *lines):
    writer = PdfWriter()
    for line in lines:
        page = writer.add_blank_page(width=500, height=500)
        font = DictionaryObject({N("/Type"): N("/Font"), N("/Subtype"): N("/Type1"),
                                 N("/BaseFont"): N("/Helvetica")})
        page[N("/Resources")] = DictionaryObject({N("/Font"): DictionaryObject({N("/F1"): font})})
        stream = DecodedStreamObject()
        stream.set_data(f"BT /F1 12 Tf 20 400 Td ({line}) Tj ET".encode())
        page[N("/Contents")] = writer._add_object(stream)
    writer.write(str(path))


class Release(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=SKILL.parents[2])
        self.addCleanup(tmp.cleanup)
        root = self.root = Path(tmp.name).resolve()
        for folder in ("proof", "review", "final"):
            (root / folder).mkdir()
        self.r = r = gate.load(SKILL / "assets/release.example.json")
        self.manifest = root / "release.json"
        original = root / "source.docx"
        docx(original, "要求告警", "建设服务台")
        index = gate.check_matrix.EXTRACTOR.extract(original)
        write(root / "index.json", index)
        write(root / "project.json", dict(scope="M1_M2", project_id=r["project_id"], company_id=r["company_id"],
              bid_date=date.today().isoformat(), matrix="custom.csv", scoring_map="scores.csv", score_totals={"technical": 2},
              inputs=[dict(source_id="T1", role="tender", effect="effective", source=str(original), sha256=sha(original), extracted="index.json")]))
        for name, fields in [("custom.csv", gate.check_matrix.MATRIX_FIELDS),
                             ("scores.csv", gate.check_matrix.SCORE_FIELDS)]:
            with (root / name).open("w", encoding="utf-8-sig", newline="") as stream:
                writer = csv.DictWriter(stream, fields, extrasaction="ignore")
                writer.writeheader()
                for i, p in enumerate(index["records"], 1):
                    writer.writerow(dict(clause_id=f"C{i}", clause_ids=f"C{i}", score_id=f"S{i}", source_id="T1",
                        source_locator=p["locator"], source_quote=p["text"], requirement=p["text"], item=p["text"],
                        mandatory_level="substantive" if i == 1 else "scored", score_points=f"S{i}=1",
                        category="technical", points=1, planned_section="功能", evidence_refs=f"E{i}",
                        status="pending_response"))
        for entry in [r["responses"]["C1"]["anchor"], r["responses"]["C1"]["scores"]["S1"]]:
            entry["quote"] = "Alarm accepted"
        docx(root / "final/bid.docx", "Alarm accepted")
        pdf(root / "review/bid.pdf", "Alarm accepted", "Appendix")
        pdf(root / "final/service.pdf", "We will build a service desk")
        for key, ref in r["evidence"].items():
            path = root / ref["path"]
            path.write_text("验收记录" if key == "E1" else "服务台建设承诺授权", encoding="utf-8")
            ref["sha256"] = sha(path)
            ref["valid_from"] = ref["valid_until"] = date.today().isoformat()
        write(self.manifest, r)
        self.prepare_records()

    def prepare_records(self):
        root, r = self.root, self.r
        self.base = gate.check(root, "baseline")["baseline"]
        records = self.records = r["records"]

        def record(ref, stage, result, **extra):
            self.save(ref, dict(stage=stage, result=result, baseline=self.base, actor="合成核验人",
                                date=date.today().isoformat(), detail="已对照验收依据及服务范围", **extra))

        record(records["g1"], "g1", "approved")
        for role, ref in records["reviews"].items():
            record(ref, "review", "reviewed", role=role, issue_ids=["I1"] if role == "technical" else [])
        record(records["closures"]["I1"], "recheck", "closed", issue_id="I1")
        for name, ref in records["pages"].items():
            notes = {"1": "标题与正文清晰"}
            if name.endswith(".docx"):
                notes["2"] = "附录无截断"
            record(ref, "pages", "verified", path=name, observations=notes)
        write(self.manifest, r)
        bundle = gate.check(root, "bundle")["bundle"]
        record(records["signoff"], "signoff", "signed", bundle=bundle)
        write(self.manifest, r)

    def save(self, ref, data):
        path = self.root / ref["path"]
        write(path, data)
        ref["sha256"] = sha(path)

    def reject(self, reason):
        write(self.manifest, self.r)
        result = gate.validate(self.root)
        self.assertEqual((result["passed"], result["files"]), (False, {}))
        self.assertIn(reason, str(result["errors"]))

    def test_cli_and_read_only(self):
        def snapshot():
            return {p: (sha(p), p.stat().st_mtime_ns) for p in self.root.rglob("*") if p.is_file()}
        before = snapshot()
        for option in ("--baseline", "--bundle", ""):
            cmd = [sys.executable, "-B", str(SKILL / "scripts/check_release.py"), str(self.root)]
            result = json.loads(subprocess.check_output(cmd + ([option] if option else [])))
            if option:
                self.assertEqual(result["baseline"], self.base)
        files = {d["path"]: sha(self.root / d["path"]) for d in self.r["deliverables"]}
        self.assertEqual(result, {"passed": True, "files": files, "errors": []})
        self.assertEqual(result, gate.validate(self.root))
        self.assertEqual(snapshot(), before)

    def test_material_rejections(self):
        cases = [
            ("responses", {}, "M2 条款"), ("responses.C1.scores", {}, "评分"),
            ("responses.C1.scores.S1.quote", "Appendix", "正文锚点"),
            ("responses.C2.anchor.locator", "page:2", "正文锚点"),
            ("responses.C1.anchor.quote", "要求告警", "正文锚点"),
            ("responses.C1.kind", "not_applicable", "不可排除"),
            ("responses.C1.evidence", [], "遗漏 M2"),
            ("responses.C2.strategy", True, "伪值"), ("responses.C1.strategy", "待补充", "占位"),
            ("evidence.E1.kind", "authorization", "缺事实证据"),
            ("evidence.E2.kind", "fact", "缺承诺授权"), ("evidence.E1.sha256", None, "摘要不符"),
            ("evidence.E1.path", "../escape", "非法相对路径"),
            ("evidence.E1.company_id", "other", "企业不符"), ("evidence.E2.project_id", "other", "项目"),
            ("evidence.E2.valid_until", "2000-01-01", "有效期"), ("evidence.E1.clause_ids", ["C2"], "条款不符"),
            ("issues.I1.severity", "low", "分级"), ("records.reviews", {}, "五角色"),
            ("records.closures", {}, "问题复核"), ("records.g1", True, "g1"),
            ("records.signoff.sha256", "0"*64, "摘要不符")]
        for field, value, reason in cases:
            with self.subTest(field=field):
                obj = self.r
                *keys, last = field.split(".")
                for key in keys:
                    obj = obj[key]
                old, obj[last] = obj[last], value
                self.reject(reason)
                obj[last] = old

    def test_records_rehashed(self):
        r = self.records
        for ref, patch, reason in [
            (r["g1"], {"baseline": "0"*64}, "基线"),
            (r["reviews"]["technical"], {"issue_ids": []}, "问题清单"),
            (r["closures"]["I1"], {"result": "open"}, "结论"),
            (r["closures"]["I1"], {"issue_id": "I2"}, "复核不符"),
            (r["pages"]["final/bid.docx"], {"observations": {"1": "表格无跨页"}}, "页码"),
            (r["signoff"], {"actor": False}, "伪值"),
            (r["reviews"]["business"], {"detail": "补查服务承诺范围"}, "签出未覆盖")]:
            with self.subTest(patch=patch):
                original = gate.load(self.root / ref["path"])
                self.save(ref, {**original, **patch})
                self.reject(reason)
                self.save(ref, original)

    def test_non_body_and_revision_leaks(self):
        path = self.root / "final/bid.docx"
        with ZipFile(path, "a") as z:
            z.writestr("word/header1.xml", f'<w:hdr xmlns:w="{gate.check_matrix.EXTRACTOR.W[1:-1]}">'
                       '<w:p><w:r><w:t>TODO</w:t></w:r></w:p></w:hdr>')
        self.reject("成稿含占位")
        docx(path, "Alarm accepted")
        with ZipFile(path, "a") as z:
            z.writestr("word/comments.xml", f'<w:comments xmlns:w="{gate.check_matrix.EXTRACTOR.W[1:-1]}"/>')
        self.reject("成稿含批注")
        docx(path, "Alarm accepted")
        with ZipFile(path, "a") as z:
            z.writestr("word/embeddings/example.bin", "fixture")
        self.reject("嵌入对象")

    def test_stale_and_placeholder(self):
        docx(self.root / "final/bid.docx", "Alarm accepted", "已追加内容")
        self.reject("基线")
        docx(self.root / "final/bid.docx", "Alarm accepted", "TODO")
        self.reject("成稿含占位")

    def test_multi_score_and_exclusion(self):
        path = self.root / "custom.csv"
        with path.open(encoding="utf-8-sig", newline="") as stream:
            rows = list(csv.DictReader(stream))
        rows[0].update(score_id="S1;S2", score_points="S1=1;S2=1")
        rows.append(dict(rows[1], clause_id="C3", score_id="", score_points="",
                         mandatory_level="reference", evidence_refs="不涉及"))
        with path.open("w", encoding="utf-8-sig", newline="") as stream:
            writer = csv.DictWriter(stream, gate.check_matrix.MATRIX_FIELDS)
            writer.writeheader()
            writer.writerows(rows)
        path = self.root / "scores.csv"
        path.write_bytes(path.read_bytes().replace(b",C2,", b",C1;C2,"))
        responses = self.r["responses"]
        responses["C3"] = dict(kind="not_applicable", strategy="仅为背景说明，未要求另设服务台",
                               scores={}, anchor=responses["C2"]["anchor"], evidence=[])
        self.reject("C1 评分")
        responses["C1"]["scores"]["S2"] = responses["C2"]["anchor"]
        self.r["evidence"]["E2"]["kind"] = "decision"
        write(self.manifest, self.r)
        self.prepare_records()
        self.assertTrue(gate.validate(self.root)["passed"])

    def test_link_and_duplicate_key(self):
        self.manifest.write_text('{"records": {}, "records": true}', encoding="utf-8")
        self.assertIn("重复键", str(gate.validate(self.root)["errors"]))
        link = self.root / "proof/link.txt"
        try:
            link.symlink_to("acceptance.txt")
        except OSError as exc:
            self.skipTest(str(exc))
        self.r["evidence"]["E1"]["path"] = "proof/link.txt"
        self.reject("禁止链接")

    def register_input(self, role, *lines):
        project = gate.load(self.root / "project.json")
        path = self.root / "second.docx"
        docx(path, *lines)
        write(self.root / "second.json", gate.check_matrix.EXTRACTOR.extract(path))
        project["inputs"].append(dict(source_id="T2", role=role, effect="effective",
                                      source=str(path), sha256=sha(path), extracted="second.json"))
        write(self.root / "project.json", project)
        return project

    def test_addendum_coverage_and_partial_replacement(self):
        project = self.register_input("addendum", "要求告警")
        self.reject("补遗未覆盖")
        change = project["inputs"][-1]
        change["replaces"] = [{"source_id": "T1", "locator": "word/document.xml#p000001"}]
        write(self.root / "project.json", project)
        self.reject("引用已替代条款")
        for filename in ("custom.csv", "scores.csv"):
            path = self.root / filename
            path.write_bytes(path.read_bytes().replace(b",T1,", b",T2,", 1))
        self.prepare_records()
        self.assertTrue(gate.validate(self.root)["passed"])
        project["inputs"][0].update(effect="superseded", superseded_by="T2")
        change.pop("replaces")
        write(self.root / "project.json", project)
        self.reject("非有效要求来源")
        project["inputs"][0].pop("superseded_by")
        write(self.root / "project.json", project)
        self.reject("缺有效替代来源")

    def test_missing_evidence_id(self):
        path = self.root / "custom.csv"
        path.write_bytes(path.read_bytes().replace(b",E1,", b",E1;proof-other,"))
        self.reject("遗漏 M2")

    def test_evidence_too_late_or_too_early(self):
        from datetime import timedelta
        path = self.root / "project.json"
        for days in (-1, 1):
            project = gate.load(path)
            project["bid_date"] = (date.today() + timedelta(days=days)).isoformat()
            write(path, project)
            self.reject("不在有效期")

    def test_unresolved_status(self):
        path = self.root / "custom.csv"
        path.write_bytes(path.read_bytes().replace(b"pending_response,,", b"needs_confirmation,risk,owner", 1))
        self.reject("尚未确认")

    def test_partial_page_replacement(self):
        old = dict(source_id="A", locator="page:1", quote="交期十天")
        cfg = {"inputs": [dict(source_id="A", role="tender", effect="effective"),
                          dict(source_id="B", role="addendum", effect="effective", replaces=[old])]}
        indexes = {k: dict(records=[dict(locator="page:1", text=v)])
                   for k, v in [("A", "交期十天，质保两年"), ("B", "交期八天")]}
        rows = [dict(source_id=sid, source_locator="page:1", source_quote=q)
                for sid, q in [("A", "质保两年"), ("B", "交期八天")]]
        self.assertEqual(len(gate.check_sources(cfg, indexes, rows)), 2)
        for phrase in ("十天", "交期十天，质保两年"):
            rows[0]["source_quote"] = phrase
            with self.assertRaisesRegex(ValueError, "引用已替代"):
                gate.check_sources(cfg, indexes, rows)
        old["quote"] = "无法定位"
        with self.assertRaisesRegex(ValueError, "片段"):
            gate.check_sources(cfg, indexes, rows)

    def test_signature_cannot_exempt_price(self):
        label = "投标报价：_____元 法定代表人签字：_____"
        field = dict(source_id="T", source_locator="L", path="bid.pdf", locator="page:1", page=1)
        sources = {"T": dict(role="template", effect="effective")}
        indexes = {"T": dict(records=[dict(locator="L", text=label)])}
        with self.assertRaisesRegex(ValueError, "另含占位"):
            gate.check_final_text([field], sources, indexes, {"bid.pdf": {"page:1": label}}, {"bid.pdf": [label]})

    def test_signature_only_at_original_location(self):
        label = "Signature: ______"
        project = self.register_input("template", label)
        file = self.root / "final/bid.docx"
        docx(file, "Alarm accepted", label)
        pdf(self.root / "review/bid.pdf", "Alarm accepted", label)
        self.reject("成稿含占位")
        field = dict(source_id="T2", source_locator="word/document.xml#p000001",
                     path="final/bid.docx", locator="word/document.xml#p000002", page=1)
        project["signature_fields"] = [field]
        write(self.root / "project.json", project)
        self.reject("指定页")
        field["page"] = 2
        write(self.root / "project.json", project)
        self.prepare_records()
        self.assertTrue(gate.validate(self.root)["passed"])
        docx(file, "Alarm accepted", label, "Price: ______")
        self.reject("成稿含占位")
        docx(file, "Alarm accepted", "Signature: ___")
        self.reject("与模板不符")

    def test_special_cells_require_exact_notes(self):
        cfg = {"inputs": [dict(source_id="X", role="tender", effect="effective")]}
        rows = [dict(source_id="X", source_locator="page:1")]
        idx = {"X": dict(records=[dict(locator="A!C2", formula=True, text="=2*2"), dict(locator="page:1", text="原文")], ocr_pages=[1])}
        for notes in ({}, {"page:1": "扫描页已逐字核实"}):
            cfg["inputs"][0]["manual_review"] = notes
            with self.assertRaisesRegex(ValueError, "人工核对"):
                gate.check_sources(cfg, idx, rows)
        cfg["inputs"][0]["manual_review"]["A!C2"] = "已用原始单价和数量独立复核"
        self.assertIn("X", gate.check_sources(cfg, idx, rows))

    def test_missing_material_rejected_before_baseline(self):
        item = self.r["deliverables"][0]["path"]
        material = dict(source_id="FileA", source=item, target="A.docx",
                        sha256=sha(self.root/item), evidence="document")
        listing = dict(mode="bid", items=[dict(number="01", name="成稿", kind="material", materials=[material])])
        write(self.root/"delivery.json", listing)
        with self.assertRaisesRegex(ValueError, "不完整对应"):
            gate.check(self.root, "baseline")
        material["sha256"] = "0" * 64
        write(self.root/"delivery.json", listing)
        with self.assertRaisesRegex(ValueError, "路径或散列"):
            gate.check(self.root, "baseline")

    def test_manifest_swapped_during_gate(self):
        from unittest.mock import patch
        import deliver
        materials = [dict(source_id=str(i), source=d["path"], target=d["path"],
                          sha256=sha(self.root/d["path"]), evidence="document")
                     for i, d in enumerate(self.r["deliverables"])]
        listing = dict(mode="bid", items=[dict(number="01", name="成稿", kind="material", materials=materials)])
        manifest = self.root / "delivery.json"
        write(manifest, listing)
        self.prepare_records()
        signed = manifest.read_bytes()
        materials[0]["target"] = "外部.docx"
        write(manifest, listing)
        real = deliver.release

        def restore(root, raw_hash):
            manifest.write_bytes(signed)
            return real(root, raw_hash)

        with patch.object(deliver, "release", restore), self.assertRaisesRegex(ValueError, "清单与正式签出"):
            deliver.deliver(self.root, "bid", "out.zip")
        self.assertFalse((self.root / "out.zip").exists())
        self.assertEqual(deliver.deliver(self.root, "bid", "out.zip"), 2)
        self.assertEqual(deliver.deliver(self.root, "bid", "out.zip", verify=True, extract="展开"), 2)

    def test_m2(self):
        path = self.root / "custom.csv"
        path.write_bytes(path.read_bytes().replace(b"S1=1", b"S1=2"))
        self.reject("M2 Score points")
        project = gate.load(self.root / "project.json")
        project["matrix"] = "../foreign.csv"
        write(self.root / "project.json", project)
        self.reject("非法相对路径")


if __name__ == "__main__":
    unittest.main()
