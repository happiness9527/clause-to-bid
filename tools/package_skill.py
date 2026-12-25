"""仅分发审核过的通用技能文件，拒绝覆盖既有归档。"""
import argparse
import hashlib
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

SKILL = Path(__file__).resolve().parents[1] / ".agents/skills/technical-bid"
FILES = ["SKILL.md", "agents/openai.yaml"]
FILES += [f"assets/{key}-register.csv" for key in ("acceptance", "decision", "evidence", "issue")]
FILES += ["assets/response-matrix.csv", "assets/scoring-map.csv"]
FILES += [f"assets/{key}.example.json" for key in ("delivery", "draft", "project", "release")]
FILES += [f"references/{key}.md" for key in (
    "acceptance", "authoring", "data-contracts", "decision", "delivery", "docx-workflow",
    "draft", "intake", "quickstart", "release", "review", "workflow")]
FILES += [f"scripts/{key}.py" for key in (
    "check_matrix", "check_release", "deliver", "draft", "extract_docx", "intake", "plan")]


def package(target):
    payload = {}
    for name in sorted(FILES):
        path = SKILL / name
        if path.is_symlink() or path.resolve(strict=True) != path or not path.is_file():
            raise ValueError(f"技能资源路径异常 {name}")
        content = path.read_bytes()
        if not content.strip() or "\0" in content.decode("utf-8-sig"):
            raise ValueError(f"资源为空或非文本 {name}")
        payload["technical-bid/" + name] = content
    with target.open("xb") as stream:
        try:
            with ZipFile(stream, "w") as archive:
                for name, content in payload.items():
                    entry = ZipInfo(name)
                    entry.create_system = 3
                    entry.external_attr = 0o100644 << 16
                    archive.writestr(entry, content, compress_type=ZIP_DEFLATED)
            stream.flush()
            with ZipFile(target) as archive:
                if archive.namelist() != list(payload) or any(
                        archive.read(key) != value for key, value in payload.items()):
                    raise ValueError("压缩包回读不一致")
        except BaseException:
            stream.close()
            target.unlink()
            raise
    print(len(payload), hashlib.sha256(target.read_bytes()).hexdigest())


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("target", type=Path)
    package(cli.parse_args().target)
