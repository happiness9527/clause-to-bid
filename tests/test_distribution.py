"""在临时仓库中实际运行分发命令，逐字节核对发行物。"""
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile

from tools.package_skill import FILES, ROOT, SKILL


class DistributionTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=ROOT / "tests")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "repo"
        self.skill = self.root / SKILL.relative_to(ROOT)
        self.sources = {name: SKILL / name for name in FILES}
        self.sources.update({name: ROOT / name for name in ("LICENSE", "requirements.txt")})
        for source in [*self.sources.values(), ROOT / "VERSION", ROOT / "docs/guide.md",
                       ROOT / "tools/build_release.py", ROOT / "tools/package_skill.py"]:
            dest = self.root / source.relative_to(ROOT)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, dest)

    def cli(self, target, script="build_release", *, ok=True):
        run = subprocess.run([sys.executable, "-B", f"tools/{script}.py", target],
                             cwd=self.root, capture_output=True)
        self.assertEqual(run.returncode == 0, ok, run.stderr)
        return run.stdout.decode().split()

    def test_reproducible_release(self):
        self.assertEqual((self.root / "VERSION").read_bytes().strip(), b"1.0.0")
        self.assertEqual(len(self.sources), 34)
        self.cli("first")
        (self.skill / "references/private.md").write_bytes(b"private")
        os.utime(self.skill / "SKILL.md", (1000000000, 1000000000))
        self.cli("second")
        self.cli("first", ok=False)
        first, second = (self.root / name for name in ("first", "second"))
        archive = "technical-bid-v1.0.0.zip"
        flat = "technical-bid-v1.0.0-root.zip"
        guide = "ClauseToBid-v1.0.0-guide.md"
        portable = "ClauseToBid-v1.0.0-portable.md"
        names = sorted([archive, flat, guide, portable])
        for folder in (first, second):
            self.assertCountEqual([p.name for p in folder.iterdir()], [*names, "SHA256SUMS"])
        for path in first.iterdir():
            self.assertEqual(path.read_bytes(), (second / path.name).read_bytes(), path.name)
        sums = "".join(f"{hashlib.sha256((first / n).read_bytes()).hexdigest()}  {n}\n" for n in names)
        self.assertEqual((first / "SHA256SUMS").read_bytes(), sums.encode())
        self.assertEqual((first / guide).read_bytes(), (ROOT / "docs/guide.md").read_bytes())
        self.assertEqual((first / portable).read_bytes(), (SKILL / "references/portable.md").read_bytes())
        with ZipFile(first / archive) as nested, ZipFile(first / flat) as direct:
            self.assertEqual(direct.namelist(), sorted(self.sources))
            self.assertEqual(nested.namelist(), ["technical-bid/" + n for n in direct.namelist()])
            for name, path in self.sources.items():
                self.assertEqual(direct.read(name), path.read_bytes(), name)
                self.assertEqual(nested.read("technical-bid/" + name), direct.read(name), name)
        data = (first / archive).read_bytes()
        self.assertEqual(self.cli("single.zip", "package_skill"),
                         [str(len(self.sources)), hashlib.sha256(data).hexdigest()])
        self.cli("single.zip", "package_skill", ok=False)
        self.assertEqual((self.root / "single.zip").read_bytes(), data)

    def test_version(self):
        for bad in (b"1.0.1", b"../1.0.0", b"1.0.0\n1.0.0"):
            (self.root / "VERSION").write_bytes(bad)
            self.cli("bad", ok=False)
            self.assertFalse((self.root / "bad").exists())
        (self.root / "VERSION").write_bytes(b"1.0.1")
        skill = self.skill / "SKILL.md"
        skill.write_bytes(skill.read_bytes().replace(b'"1.0.0"', b'"1.0.1"'))
        for path in (self.skill / "references/portable.md", self.root / "docs/guide.md"):
            path.write_bytes(path.read_bytes().replace(b"1.0.0", b"1.0.1"))
        self.cli("next")
        self.assertTrue((self.root / "next/technical-bid-v1.0.1.zip").is_file())

    def test_output_boundaries(self):
        existing = self.root / "existing"
        existing.mkdir()
        self.cli("existing", ok=False)
        self.assertEqual(list(existing.iterdir()), [])
        self.cli("existing/../bad", ok=False)
        self.cli(self.root.parent / "outside", ok=False)
        self.assertFalse((self.root.parent / "outside").exists())
        self.assertFalse((self.root / "bad").exists())

    def test_portable_and_guide_versions(self):
        for output, path in (("text", self.skill / "references/portable.md"),
                             ("guide", self.root / "docs/guide.md")):
            before = path.read_bytes()
            path.write_bytes(before.replace(b"1.0.0", b"1.0.1"))
            self.cli(output, ok=False)
            self.assertFalse((self.root / output).exists())
            path.write_bytes(before)

    def test_reject_linked_resources_and_output(self):
        docs = self.root / "docs"
        moved = self.root.parent / "moved"
        docs.rename(moved)
        try:
            docs.symlink_to(moved, target_is_directory=True)
        except OSError as exc:
            self.skipTest(str(exc))
        self.cli("bad", ok=False)
        self.assertFalse((self.root / "bad").exists())
        self.cli("docs/out.zip", "package_skill", ok=False)
        self.assertFalse((moved / "out.zip").exists())
