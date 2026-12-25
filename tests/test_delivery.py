"""只在本目录的临时项目中使用合成材料，不写入放行脚本。"""
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import quote
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent / ".agents/skills/technical-bid"
SCRIPT = SKILL / "scripts/deliver.py"
SPEC = importlib.util.spec_from_file_location("deliver", SCRIPT)
CLI = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(CLI)


class DeliveryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=HERE)
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.manifest = self.root / "delivery.json"
        self.archive = self.root / "归档.zip"
        self.data = json.loads((SKILL / "assets/delivery.example.json").read_text(encoding="utf-8"))
        self.items = self.data["items"]
        self.files = [m for item in self.items for m in item["materials"]]
        for m, text in zip(self.files, ("合成示例，见 data/样例 #1.csv\n", "编号,示例值\n1,42\n",
                                       "交权说明示例，请通过独立渠道办理。\n")):
            path = self.root / m["source"]
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(text.encode())
            self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), m["sha256"])

    def save(self):
        self.manifest.write_text(json.dumps(self.data, ensure_ascii=False), encoding="utf-8")

    def pack(self):
        self.save()
        return CLI.deliver(self.root, self.data["mode"], self.archive.name)

    def rejected(self):
        with self.assertRaises(ValueError):
            self.pack()
        self.assertFalse(self.archive.exists())

    def test_cli_round_trip(self):
        self.save()
        (self.root / "未登记.txt").write_bytes(b"outside selection")
        for action, extra in (("pack", []), ("verify", ["--extract", "展开"])):
            run = subprocess.run([sys.executable, "-IB", str(SCRIPT), action, str(self.root),
                                  "--mode", "acceptance", "--archive", self.archive.name, *extra],
                                 capture_output=True)
            self.assertEqual(run.returncode, 0, run.stderr)
        dest = self.root / "展开"
        index = (dest / "index.html").read_text(encoding="utf-8")
        self.assertLess(index.index("一、01"), index.index("附-02"))
        self.assertIn("合成（非实测）", index)
        self.assertIn("非投标", index)
        sums = (dest / "SHA256SUMS").read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(sums), len(self.files) + 1)
        with ZipFile(self.archive) as z:
            self.assertEqual(z.namelist(), [m["target"] for m in self.files] + ["index.html", "SHA256SUMS"])
        for m in self.files:
            self.assertIn('href="./' + quote(m["target"]) + '"', index)
            self.assertIn(m["source_id"], index)
            self.assertEqual((dest / m["target"]).read_bytes(), (self.root / m["source"]).read_bytes())
        for line in sums:
            sha, name = line.split("  ", 1)
            self.assertEqual(sha, hashlib.sha256((dest / name).read_bytes()).hexdigest())

    def test_escape_and_no_overwrite(self):
        self.items[0]["name"] = "<b>说明 & 数据</b>"
        self.pack()
        with ZipFile(self.archive) as z:
            self.assertIn("&lt;b&gt;说明 &amp; 数据&lt;/b&gt;", z.read("index.html").decode())
        before = self.archive.read_bytes()
        with self.assertRaises(ValueError):
            self.pack()
        self.assertEqual(before, self.archive.read_bytes())
        with self.assertRaises(ValueError):
            CLI.deliver(self.root, "acceptance", self.archive.name, verify=True, extract="资料")

    def test_schema_and_collisions(self):
        for obj, key, value in (
            (self.data, "items", []), (self.items[0], "materials", []), (self.items[0], "name", " "),
            (self.items[1], "number", self.items[0]["number"]), (self.files[2], "source_id", "demo-01"),
            (self.files[2], "target", "INDEX.HTML"), (self.files[2], "target", "01 演示"),
            (self.files[2], "target", self.files[0]["target"]), (self.files[2], "source", self.files[0]["source"]),
            (self.files[0], "depends_on", ["missing"]), (self.files[1], "target", "扁平.csv"),
            (self.files[2], "evidence", "document"), (self.files[2], "target", "账号.bin"),
            (self.files[0], "evidence", "measured"), (self.files[0], "evidence", "未提供"),
            (self.files[0], "sha256", "0" * 64), (self.files[0], "source_id", ""),
        ):
            with self.subTest(key=key, value=value), patch.dict(obj, {key: value}):
                self.rejected()

    def test_unsafe_paths(self):
        for value in ("../x", "/x", "C:/x", "x\\y", "a//b", "a/./b", "a/../b", "nul.txt",
                      "x:stream", ".env", "凭据.txt", "internal/a.txt", "内部稿.txt",
                      "private.key", "x.pem", "未提供.pdf", "文件. ", "analysis/记录.csv",
                      "project.json", "响应/技术响应矩阵.csv"):
            with self.subTest(value=value), patch.dict(self.files[0], target=value):
                self.rejected()
        self.save()
        for key in ("archive", "manifest", "extract"):
            args = {"archive": "ok.zip", key: "../x.zip"}
            with self.assertRaises(ValueError):
                CLI.deliver(self.root, "acceptance", **args)

    def test_duplicate_json_and_missing_source(self):
        self.manifest.write_text('{"mode":"bid","mode":"acceptance","items":[]}', encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "重复"):
            CLI.deliver(self.root, "acceptance", self.archive.name)
        (self.root / self.files[1]["source"]).unlink()
        self.rejected()

    def test_document_contents(self):
        m = self.files[2]
        m.update(source="移交.docx", target="交权.docx")
        file = self.root / m["source"]
        for name, text in (("word/document.xml", "<t>password=fake</t>"),
                           ("word/embeddings/server.pem", "fake"), ("word/document.xml", "<t>仅供内部</t>")):
            with ZipFile(file, "w") as z:
                z.writestr(name, text)
            m["sha256"] = hashlib.sha256(file.read_bytes()).hexdigest()
            self.rejected()

    def test_plan_and_receipt_labels(self):
        self.files[0]["evidence"] = "plan"
        self.files[2]["evidence"] = "receipt"
        self.pack()
        with ZipFile(self.archive) as z:
            index = z.read("index.html").decode()
        self.assertIn("计划（非实测）", index)
        self.assertIn("交权回执", index)

    def test_symlinks(self):
        source = self.root / self.files[0]["source"]
        try:
            (self.root / "链接").symlink_to(source.parent, target_is_directory=True)
        except OSError as exc:
            self.skipTest(str(exc))
        with patch.dict(self.files[0], source="链接/说明.txt"):
            self.rejected()
        self.save()
        with self.assertRaises(ValueError):
            CLI.deliver(self.root, "acceptance", "链接/out.zip")
        (self.root / "链接.txt").symlink_to(source)
        with patch.dict(self.files[0], source="链接.txt", depends_on=[]):
            self.rejected()

    def test_sensitive_content_and_evidence(self):
        m = self.files[2]
        for text in ("", "  ", "未提供", "仅供内部", "password=fake", "密钥：假数据",
                     "-----BEGIN OPENSSH PRIVATE KEY-----"):
            with self.subTest(text=text):
                (self.root / m["source"]).write_bytes(text.encode())
                m["sha256"] = hashlib.sha256(text.encode()).hexdigest()
                self.rejected()
        self.items[1].update(kind="material", name="报告")
        m.update(source="结果.txt", target="报告.txt", evidence="measured")
        for text in ("计划执行", "合成数据"):
            (self.root / m["source"]).write_bytes(text.encode())
            m["sha256"] = hashlib.sha256(text.encode()).hexdigest()
            self.rejected()

    def test_modified_archive_or_source(self):
        self.pack()
        original = self.archive.read_bytes()
        with ZipFile(self.archive, "a") as z:
            z.writestr("../越界", b"x")
        for content in (self.archive.read_bytes(), original[:-1], original + b"x",
                        original.replace("合成".encode(), "变动".encode())):
            self.archive.write_bytes(content)
            with self.assertRaises(ValueError):
                CLI.deliver(self.root, "acceptance", self.archive.name, verify=True, extract="解压")
            self.assertFalse((self.root / "解压").exists())
        self.archive.write_bytes(original)
        (self.root / self.files[0]["source"]).write_bytes(b"changed")
        with self.assertRaises(ValueError):
            CLI.deliver(self.root, "acceptance", self.archive.name, verify=True)

    def test_missing_gate_and_mode_mismatch(self):
        self.data["mode"] = "bid"
        with patch.object(CLI, "__file__", str(self.root / "deliver.py")):
            self.rejected()
        with self.assertRaises(ValueError):
            CLI.deliver(self.root, "acceptance", self.archive.name)

    def test_dynamic_gate_contract(self):
        self.data["mode"] = "bid"
        allowed = {m["source"]: m["sha256"] for m in self.files}
        # 在内存中模拟导入器，避免创建或执行审核脚本。
        with patch.object(Path, "is_file", return_value=True), \
             patch.object(CLI.importlib.util, "spec_from_file_location") as spec, \
             patch.object(CLI.importlib.util, "module_from_spec") as module:
            validate = module.return_value.validate
            for result in (None, {}, {"passed": False, "files": allowed}, {"passed": 1, "files": allowed},
                           {"passed": True}, {"passed": True, "files": []}, {"passed": True, "files": {}},
                           {"passed": True, "files": dict(list(allowed.items())[:1])},
                           {"passed": True, "files": {**allowed, self.files[0]["source"]: "0" * 64}},
                           {"passed": True, "files": {**allowed, "../x": "0" * 64}}):
                with self.subTest(result=result):
                    self.save()
                    if isinstance(result, dict):
                        result["delivery_sha256"] = hashlib.sha256(self.manifest.read_bytes()).hexdigest()
                    validate.return_value = result
                    self.rejected()
            validate.side_effect = RuntimeError()
            self.rejected()
            validate.side_effect = None
            validate.return_value = {"passed": True, "files": allowed, "delivery_sha256": "0" * 64}
            self.rejected()
            validate.return_value["delivery_sha256"] = hashlib.sha256(self.manifest.read_bytes()).hexdigest()
            self.assertEqual(self.pack(), 3)
            validate.assert_called_with(self.root)
            spec.assert_called_with("check_release", SCRIPT.with_name("check_release.py"))
            spec.return_value.loader.exec_module.assert_called_with(module.return_value)
            validate.return_value = {"passed": False, "files": allowed}
            with self.assertRaises(ValueError):
                CLI.deliver(self.root, "bid", self.archive.name, verify=True)


if __name__ == "__main__":
    unittest.main()
