"""三个合成项目共用条款编号和文件名，独立走完导入、编制、签出和交付。"""
import csv
import tempfile
import unittest
from datetime import date
from pathlib import Path
from shutil import copyfile
from zipfile import ZipFile

from docx import Document

import test_release
from test_release import SKILL, gate as release, pdf, sha, write
import deliver
import draft
import intake
import plan


def source(path, *lines):
    doc = Document()
    for line in lines:
        doc.add_paragraph(line)
    doc.save(path)
    return path


def initialize(root, feature, service, template):
    tender = source(root.with_suffix(".docx"), f"Show acceptance of {feature}.",
                    f"Provide {service}.")
    inputs = [("tender", tender)]
    if template:
        inputs.append(("template", source(root.with_suffix(".template.docx"), template)))
    intake.initialize(root, inputs)
    project = release.load(root / "project.json")
    project.update(company_id=f"bidder-{root.name}", bid_date=date.today().isoformat(),
                   score_totals={"technical": 2})
    for item in project["inputs"]:
        item["effect"] = "effective"
    write(root / "project.json", project)

    tender = project["inputs"][0]
    records = release.load(root / tender["extracted"])["records"]
    for key, fields in (("matrix", release.check_matrix.MATRIX_FIELDS),
                        ("scoring_map", release.check_matrix.SCORE_FIELDS)):
        with (root / project[key]).open("a", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fields, extrasaction="ignore")
            for i, row in enumerate(records, 1):
                writer.writerow(dict(source_id=tender["source_id"], source_locator=row["locator"],
                    source_quote=row["text"], requirement=row["text"], item=row["text"],
                    clause_id=f"C{i}", clause_ids=f"C{i}", evidence_refs=f"E{i}",
                    mandatory_level="substantive" if i == 1 else "scored", status="pending_response",
                    score_id=f"S{i}", score_points=f"S{i}=1", category="technical", points=1,
                    planned_section=root.name))
    return project


class Workflow(unittest.TestCase):
    def compile_bid(self, root, feature, service, template):
        project = initialize(root, feature, service, template)
        summary = plan.prepare(root, "planning")
        self.assertEqual((summary["clauses"], summary["scores"]), (2, 2))
        workbook = release.load(root / "planning/决策与编制底稿.json")
        tasks = workbook["clause_plan"]
        answers = [f"{feature} passed acceptance.", f"We will provide {service}."]
        section = dict(title=tasks[0]["planned_section"], basis=project["project_id"], blocks=[
            dict(type="paragraph", text=answer, clause_ids=[task["clause_id"]], score_ids=task["score_ids"])
            for task, answer in zip(tasks, answers)])
        spec = dict(project_id=workbook["project_id"], sections=[section])
        if template:
            ref = project["inputs"][1]
            spec["template"] = dict(source_id=ref["source_id"], sha256=ref["sha256"])
            section["after"] = template
        else:
            spec["no_template"] = True
        write(root / "draft.json", spec)
        report = draft.run(root)
        self.assertTrue(report["passed"], report)
        self.assertEqual(report["template_check"] is not None, bool(template))

        for folder in ("final", "review", "proof"):
            (root / folder).mkdir()
        bid = root / "final/bid.docx"
        copyfile(root / "m3/工作稿.docx", bid)
        self.assertEqual(sha(bid), report["docx_sha256"])
        paragraphs = [p.text for p in Document(bid).paragraphs]
        self.assertEqual(paragraphs, ([template] if template else []) + [root.name, *answers])
        fact, promise = paragraphs[-2:]
        # pypdf 英文文字测试桩，按复核记录构造两页及单页附件，非真实版式渲染。
        pdf(root / "review/bid.pdf", fact, promise)
        pdf(root / "final/service.pdf", promise)
        return project, fact, promise

    def assert_blocked(self, root, reason):
        result = release.validate(root)
        self.assertEqual((result["passed"], result["files"]), (False, {}))
        self.assertIn(reason, str(result["errors"]))
        with self.assertRaisesRegex(ValueError, "投标未放行"):
            deliver.deliver(root, "bid", "blocked.zip")
        self.assertFalse((root / "blocked.zip").exists())

    def save(self, ref, data):
        # prepare_records 已核验前序记录，在签出文件落盘前检查真实门禁。
        if data["stage"] == "signoff":
            self.assert_blocked(self.root, "signoff.json")
        test_release.Release.save(self, ref, data)

    def sign_and_pack(self, root, project, fact, promise):
        self.root, self.manifest = root, root / "release.json"
        self.r = r = release.load(SKILL / "assets/release.example.json")
        identity = {key: project[key] for key in ("project_id", "company_id")}
        r.update(identity)
        r["issues"]["I1"]["fix"] = promise
        records = release.check_matrix.EXTRACTOR.extract(root / "final/bid.docx")["records"]
        locator, = [row["locator"] for row in records if row["text"] == fact]
        audit = release.load(root / "m3/内部核对.json")
        self.assertEqual(audit["coverage"]["clause_id"]["C1"][0]["locator"], locator)
        for i, (quote, loc) in enumerate(((fact, locator), (promise, "page:1")), 1):
            response = r["responses"][f"C{i}"]
            response["strategy"] = quote
            response["anchor"].update(quote=quote, locator=loc)
            response["scores"][f"S{i}"] = response["anchor"]
            self.assertEqual(response["evidence"], [f"E{i}"])
            proof = r["evidence"][f"E{i}"]
            path = root / proof["path"]
            path.write_text(f"{root.name} {proof['kind']}: {quote}", encoding="utf-8")
            proof.update(identity, sha256=sha(path), valid_from=project["bid_date"],
                         valid_until=project["bid_date"])
        write(self.manifest, r)
        files = {d["path"]: sha(root / d["path"]) for d in r["deliverables"]}
        materials = [dict(source_id=Path(name).stem, source=name, target=Path(name).name,
                          sha256=digest, evidence="synthetic") for name, digest in files.items()]
        item = dict(number="01", name=root.name, kind="material", materials=materials)
        write(root / "delivery.json", dict(mode="bid", items=[item]))
        test_release.Release.prepare_records(self)
        self.assertEqual(release.validate(root), dict(passed=True, files=files, errors=[],
                                                    delivery_sha256=sha(root / "delivery.json")))
        self.assertEqual(deliver.deliver(root, "bid", "bid.zip"), 2)
        self.assertEqual(deliver.deliver(root, "bid", "bid.zip", verify=True, extract="out"), 2)
        with ZipFile(root / "bid.zip") as archive:
            self.assertCountEqual(archive.namelist(), ["bid.docx", "service.pdf"])
        for m in materials:
            self.assertEqual((root / "out" / m["target"]).read_bytes(), (root / m["source"]).read_bytes())

    def test_project_isolation(self):
        projects = [
            ("Transit", "Fleet tracking", "route planning", "Transit response"),
            ("Library", "Book indexing", "catalog migration", None),
            ("Energy", "Meter monitoring", "load forecasting", "Energy response"),
        ]
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as tmp:
            archives = {}
            for name, feature, service, template in projects:
                with self.subTest(project=name):
                    root = Path(tmp) / name
                    self.sign_and_pack(root, *self.compile_bid(root, feature, service, template))
                    archives[root] = sha(root / "bid.zip")
            self.assertEqual(len(set(archives.values())), len(projects))
            for root in archives:
                with self.subTest(rename=root.name):
                    manifest = release.load(root / "delivery.json")
                    manifest["items"][0]["materials"][0]["target"] = "renamed.docx"
                    write(root / "delivery.json", manifest)
                    self.assert_blocked(root, "基线")
                    for other, digest in archives.items():
                        self.assertEqual(sha(other / "bid.zip"), digest)
                        if other != root:
                            self.assertTrue(release.validate(other)["passed"])
                    manifest["items"][0]["materials"][0]["target"] = "bid.docx"
                    write(root / "delivery.json", manifest)
