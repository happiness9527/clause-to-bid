"""在仓库内的新目录中一次发布两个技能包、教程、单文件版及 SHA-256 清单。"""
import argparse
import hashlib
import os
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory

from package_skill import ROOT, new_target, read_resource, resources, write_archive


def release_version(skill):
    version = read_resource(ROOT / "VERSION").decode("utf-8-sig").strip()
    if not re.fullmatch(r"(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}", version):
        raise ValueError("VERSION 应为三段数字版本号")
    text = skill.decode("utf-8-sig").replace("\r\n", "\n")
    header, end, _ = text.partition("\n---\n")
    blocks = re.findall(r"^metadata: *\n((?: +.*\n)+)", header + "\n", re.M)
    if (not end or not header.startswith("---\n") or len(blocks) != 1
            or re.findall(r"^ +version: *(.*?) *$", blocks[0], re.M) != [f'"{version}"']):
        raise ValueError("SKILL.md 的 metadata.version 与 VERSION 不一致")
    return version


def publish(stage, target):
    # POSIX 的普通 rename 会替换并发创建的空目录。
    if os.name == "nt":
        stage.rename(target)
        return
    import ctypes
    libc = ctypes.CDLL(None, use_errno=True)
    src, dst = os.fsencode(stage), os.fsencode(target)
    if sys.platform == "darwin":
        result = libc.renamex_np(src, dst, 4)  # RENAME_EXCL
    else:
        result = libc.renameat2(-100, src, -100, dst, 1)  # AT_FDCWD, RENAME_NOREPLACE
    if result:
        code = ctypes.get_errno()
        raise OSError(code, os.strerror(code), target)


def build(target):
    target = new_target(target)
    files = resources()
    version = release_version(files["SKILL.md"])
    documents = {"guide": read_resource(ROOT / "docs/guide.md"),
                 "portable": files["references/portable.md"]}
    release_version(documents["portable"])
    if not documents["guide"].decode("utf-8").splitlines()[0].endswith(f" v{version} 使用教程"):
        raise ValueError("教程与发行版本不一致")
    with TemporaryDirectory(dir=target.parent) as temp:
        stage = Path(temp) / "release"
        stage.mkdir()
        outputs = []
        for suffix in ("", "-root"):
            path = stage / f"technical-bid-v{version}{suffix}.zip"
            write_archive(path, files, flat=bool(suffix))
            outputs.append(path)
        for label, content in documents.items():
            path = stage / f"ClauseToBid-v{version}-{label}.md"
            path.write_bytes(content)
            outputs.append(path)
        if set(stage.iterdir()) != set(outputs):
            raise ValueError("发行目录包含意外文件")
        sums = "".join(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}\n"
                       for p in sorted(outputs, key=lambda p: p.name))
        (stage / "SHA256SUMS").write_bytes(sums.encode("ascii"))
        publish(stage, target)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("new_dir", type=Path)
    try:
        build(cli.parse_args().new_dir)
    except (OSError, ValueError) as exc:
        cli.error(str(exc))
