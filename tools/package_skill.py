"""仅分发审核过的通用技能文件，拒绝覆盖既有归档。"""
import argparse
import hashlib
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / ".agents/skills/technical-bid"
ROOT_FILES = ("LICENSE", "requirements.txt")
FILES = ["SKILL.md", "agents/openai.yaml"]
FILES += [f"assets/{key}-register.csv" for key in ("acceptance", "decision", "evidence", "issue")]
FILES += ["assets/response-matrix.csv", "assets/scoring-map.csv"]
FILES += [f"assets/{key}.example.json" for key in ("delivery", "draft", "project", "release")]
FILES += [f"references/{key}.md" for key in (
    "acceptance", "authoring", "data-contracts", "decision", "delivery", "docx-workflow",
    "draft", "intake", "portable", "quickstart", "release", "review", "workflow")]
FILES += [f"scripts/{key}.py" for key in (
    "check_matrix", "check_release", "deliver", "draft", "extract_docx", "intake", "plan")]


def read_resource(path):
    if not path.is_relative_to(ROOT) or path.resolve(strict=True) != path or not path.is_file():
        raise ValueError(f"资源路径异常 {path}")
    content = path.read_bytes()
    text = content.decode("utf-8-sig")
    if not text.strip() or "\0" in text:
        raise ValueError(f"资源为空或非文本 {path}")
    return content


def resources():
    return {name: read_resource((ROOT if name in ROOT_FILES else SKILL) / name)
            for name in sorted([*FILES, *ROOT_FILES])}


def new_target(target, *, inside=True):
    path = target.absolute()
    if (any(p == ".." or "\\" in p or ":" in p for p in path.parts[1:])
            or (inside and not path.is_relative_to(ROOT))
            or path.parent.resolve(strict=True) != path.parent):
        raise ValueError(f"输出路径越界或含链接 {target}")
    if path.is_symlink() or path.exists():
        raise FileExistsError(f"拒绝覆盖 {target}")
    return path


def write_archive(target, files, *, flat=False):
    prefix = "" if flat else "technical-bid/"
    payload = {prefix + name: data for name, data in files.items()}
    with target.open("x+b") as stream:
        try:
            with ZipFile(stream, "w") as archive:
                for name, content in payload.items():
                    entry = ZipInfo(name)
                    entry.create_system = 3
                    entry.external_attr = 0o100644 << 16
                    archive.writestr(entry, content, compress_type=ZIP_DEFLATED)
            with ZipFile(stream) as archive:
                if archive.namelist() != list(payload) or any(
                        archive.read(key) != value for key, value in payload.items()):
                    raise ValueError("压缩包回读不一致")
        except BaseException:
            stream.close()
            target.unlink()
            raise


def package(target):
    target = new_target(target, inside=False)
    files = resources()
    write_archive(target, files)
    print(len(files), hashlib.sha256(target.read_bytes()).hexdigest())


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("target", type=Path)
    package(cli.parse_args().target)
