"""按清单归档和逐字节核验。正式投标依赖同目录的 check_release.py。"""
import argparse
import hashlib
import html
import importlib.util
import io
import json
from pathlib import Path, PurePosixPath
import posixpath
import re
import shutil
import tempfile
import unicodedata
from urllib.parse import quote
from zipfile import BadZipFile, ZipFile, ZipInfo, is_zipfile

MODES = {"acceptance": "验收资料归档（非投标）", "bid": "正式投标归档"}
EVIDENCE = {"document": "文档", "plan": "计划（非实测）", "synthetic": "合成（非实测）",
            "measured": "实测（按原登记）", "instructions": "交权说明", "receipt": "交权回执"}
INDEX, SUMS = "index.html", "SHA256SUMS"
BLOCKED = re.compile(
    r"未提供|待提供|占位|内部|草稿|底稿|审核记录|评审记录|技术响应矩阵|评分项映射|私钥|密钥|秘钥|密码|口令|令牌|凭据|"
    r"(?:^|/)(?:analysis|reviews?|workpapers|project\.json|check_release\.py|release[-_]?report\.json)(?:/|$)|"
    r"(?<![a-z])(?:internal|private|draft|secrets?|credentials?|passwords?|tokens?|"
    r"(?:api[-_]?|access[-_]?)?keys?|id_rsa|id_ed25519|placeholder)(?![a-z])|"
    r"\.(?:pem|p12|pfx|jks|keystore|ppk|env|kdbx|bak|tmp)(?:[./]|$)", re.I)
SECRET = re.compile(
    r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----|(?:AKIA|ASIA)[A-Z0-9]{16}|"
    r"(?:password|passwd|pwd|token|secret|(?:api|access|private)[_-]?key|密码|口令|密钥|秘钥|令牌)"
    r"""["']?\s*[:=：]\s*\S|Bearer\s+\S+|sk-[a-z0-9_-]{20,}|gh[pousr]_[a-z0-9]{30,}""", re.I)
UNMEASURED = re.compile(r"合成|模拟|样例|示例|计划|拟测|非实测|synthetic|mock|sample|demo|plan", re.I)


def require(ok, message):
    if not ok:
        raise ValueError(message)


def unique_object(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), "JSON 字段重复")
    return obj


def fields(obj, required, optional=()):
    keys = set(required.split())
    require(isinstance(obj, dict) and keys <= obj.keys() <= keys.union(optional),
            f"请检查字段 {required}")


def norm(s):
    return unicodedata.normalize("NFKC", s).casefold()


def label(s):
    require(isinstance(s, str) and s and s == s.strip() and s.isprintable(), "空白或无效字段")
    require(not BLOCKED.search(norm(s)) and not SECRET.search(s), "含未提供、内部或敏感标记")
    return s


def relative(s, *, container=False):
    for part in label(s).split("/"):
        p = norm(part)
        if container and p == ".rels":  # Office 的 _rels/.rels
            continue
        require(p and p == p.strip() and not p.startswith((".", "~$")) and not p.endswith(".")
                and not re.search(r'[\\/:*?"<>|]', p)
                and not re.fullmatch(r"con|prn|aux|nul|com\d|lpt\d", p.split(".")[0].rstrip()),
                "路径必须是安全的相对路径")
    return s


def no_link(path):
    require(not path.is_symlink() and not getattr(path, "is_junction", lambda: False)(),
            "禁止符号链接或目录联接")


def local(root, name):
    path = root
    for part in relative(name).split("/"):
        path = path / part
        no_link(path)
    require(path.resolve().is_relative_to(root), "路径越界")
    return path


def check_digest(s):
    require(isinstance(s, str) and re.fullmatch("[a-f0-9]{64}", s), "散列无效")


def release(root, manifest_hash):
    script = Path(__file__).with_name("check_release.py")
    no_link(script)
    require(script.is_file(), "缺少 check_release.py，停止正式投标归档")
    try:
        spec = importlib.util.spec_from_file_location("check_release", script)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        result = module.validate(root)
    except (Exception, SystemExit) as exc:
        raise ValueError("check_release 调用失败") from exc
    require(isinstance(result, dict) and result.get("passed") is True, "投标未放行")
    require(result.get("delivery_sha256") == manifest_hash, "清单与正式签出版本不一致")
    files = result.get("files")
    require(isinstance(files, dict) and files, "缺少投标文件白名单")
    for name, sha in files.items():
        relative(name)
        check_digest(sha)
    require(len(set(map(norm, files))) == len(files), "白名单路径重名")
    return files


def register(seen, value):
    key = norm(label(value))
    require(key not in seen, "编号、材料 ID 或文件路径重名")
    seen.add(key)


def read_manifest(root, manifest, mode):
    require(mode != "bid" or manifest == "delivery.json", "正式签出只接受固定交付清单")
    path = local(root, manifest)
    require(path.is_file(), "缺少交付清单")
    raw = path.read_bytes()
    data = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique_object)
    allowed = release(root, hashlib.sha256(raw).hexdigest()) if mode == "bid" else None
    return check_listing(data, manifest, mode, allowed)


def check_listing(data, manifest, mode, allowed):
    """在冻结版本前和取出签出白名单后复用同一套清单检查。"""
    require(mode != "bid" or allowed, "缺少投标文件白名单")
    fields(data, "mode items")
    require(data["mode"] == mode and mode in MODES, "交付模式不一致")
    require(isinstance(data["items"], list) and data["items"], "甲方清单为空")
    numbers, ids, sources, targets = set(), set(), {norm(manifest)}, {norm(INDEX), norm(SUMS)}
    rows = {}
    for item in data["items"]:
        fields(item, "number name kind materials")
        register(numbers, item["number"])
        # 甲方原清单可以要求“账号、密钥交接”；仅准说明或回执，绝不放宽实际文件名检查。
        title = item["name"]
        if item["kind"] == "handover" and isinstance(title, str):
            require(not SECRET.search(title), "清单标题含敏感内容")
            title = re.sub(r"密钥|秘钥|密码|口令|令牌|凭据", "管理权限", title)
        label(title)
        require(item["kind"] in ("material", "handover"), "条目类别无效")
        require(isinstance(item["materials"], list) and item["materials"], "条目缺少材料")
        for m in item["materials"]:
            fields(m, "source_id source target sha256 evidence", ("depends_on",))
            register(ids, m["source_id"])
            register(sources, relative(m["source"]))
            register(targets, relative(m["target"]))
            check_digest(m["sha256"])
            if allowed is not None:
                require(allowed.get(m["source"]) == m["sha256"], "材料路径或散列未获放行")
            evidence = label(m["evidence"])
            require(evidence in EVIDENCE, "证据类型无效")
            context = " ".join((item["number"], item["name"], m["source_id"], m["source"], m["target"]))
            if item["kind"] == "handover" or re.search("交权|权限交接|账号移交|handover", context, re.I):
                require(evidence in ("instructions", "receipt"), "交权仅可交说明或回执")
            if evidence in ("instructions", "receipt"):
                for key in ("source", "target"):
                    require(Path(m[key]).suffix.lower() in (".txt", ".md", ".pdf", ".docx"),
                            "交权仅接受说明或回执文档")
            require(evidence != "measured" or not UNMEASURED.search(context), "非实测材料")
            rows[m["source_id"]] = (item, m)
    if allowed is not None:
        require({m["source"] for _, m in rows.values()} == set(allowed), "交付件与正式签出清单不完整对应")
    for name in targets:
        require(not any(str(p) in targets for p in PurePosixPath(name).parents), "文件与目录重名")
    for sid, (_, m) in rows.items():
        deps = m.get("depends_on", [])
        require(isinstance(deps, list) and all(isinstance(d, str) for d in deps)
                and len(deps) == len(set(deps)), "依赖格式无效")
        for dep in deps:
            require(dep != sid and dep in rows, "缺少依赖或依赖自身")
            before, after = (posixpath.relpath(rows[dep][1][k], posixpath.dirname(m[k]))
                             for k in ("source", "target"))
            require(before == after, "依赖相对路径改变")
    return rows


def metadata(mode, rows):
    title = MODES[mode]
    lines = ['<!doctype html><html lang="zh-CN"><meta charset="utf-8">',
             f"<title>{title}</title><h1>{title}</h1>",
             f'<p>类型来自清单，归档不代表验收或审核结论。<a href="{SUMS}">SHA-256 清单</a></p>',
             "<table border='1'><tr><th>甲方编号<th>原名<th>原 ID<th>原文件<th>交付文件<th>证据类型<th>依赖 ID<th>SHA-256"]
    sums = []
    for sid, (item, m) in rows.items():
        target = m["target"]
        link = f'<a href="./{quote(target)}">{html.escape(target)}</a>'
        cells = (item["number"], item["name"], sid, m["source"])
        lines.append("<tr>" + "".join("<td>" + html.escape(c) for c in cells)
                     + f"<td>{link}<td>{EVIDENCE[m['evidence']]}<td>"
                     + html.escape("、".join(m.get("depends_on", []))) + "<td>" + m["sha256"])
        sums.append(f"{m['sha256']}  {target}\n")
    index = "\n".join(lines + ["</table></html>"]).encode()
    sums.append(f"{hashlib.sha256(index).hexdigest()}  {INDEX}\n")
    return {INDEX: index, SUMS: "".join(sums).encode()}


def check_text(content, evidence):
    text = content.decode("utf-16" if content.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig",
                          errors="ignore").replace("\0", "").strip()
    require(not SECRET.search(text) and not re.search("仅供内部|内部件|内部使用|内部草稿|内部资料|内部专用|internal only", text, re.I),
            "材料含敏感或内部标记")
    require(evidence != "measured" or not UNMEASURED.search(text), "合成、计划不能登记为实测")
    require(not re.fullmatch(r"(未提供|待提供|占位|N/A)[。.!！]?", text, re.I), "未提供材料")


def material(root, m):
    path = local(root, m["source"])
    require(path.is_file(), "未提供普通文件")
    content = path.read_bytes()
    require(hashlib.sha256(content).hexdigest() == m["sha256"], "原件散列不符")
    require(content.strip(b" \t\n\r\v\f\0"), "空文件")
    stream = io.BytesIO(content)
    if is_zipfile(stream):
        # 只检查一层，不把容器中的路径写入文件系统。
        with ZipFile(stream) as package:
            require(0 < sum(i.file_size for i in package.infolist()) <= 128 * 1024 ** 2, "容器为空或展开超限")
            seen = set()
            for info in package.infolist():
                register(seen, relative(info.filename.removesuffix("/"), container=True))
                require((info.external_attr >> 16) & 0o170000 != 0o120000, "容器含软链接")
                part = package.read(info)
                require(not part.startswith(b"PK\x03\x04"), "请将嵌套包拆成独立材料")
                check_text(part, m["evidence"])
    else:
        if path.suffix.lower() == ".pdf":
            from pypdf import PdfReader
            reader = PdfReader(stream)
            require(not reader.is_encrypted and len(reader.pages), "禁止加密或空 PDF")
            for page in reader.pages:
                check_text(page.extract_text().encode(), m["evidence"])
        else:
            check_text(content, m["evidence"])
    return content


def write_member(z, name, content):
    info = ZipInfo(name)
    info.create_system = 3
    z.writestr(info, content)


def compare(a, b):
    a.seek(0)
    b.seek(0)
    while True:
        chunk = a.read(1024 * 1024)
        require(chunk == b.read(1024 * 1024), "归档与清单重建结果不一致")
        if not chunk:
            return


def deliver(root, mode, archive, *, manifest="delivery.json", verify=False, extract=None):
    root = Path(root)
    no_link(root)
    root = root.resolve(strict=True)
    output = local(root, archive)
    require(output.suffix.lower() == ".zip", "归档必须使用 .zip")
    require(output.is_file() if verify else not output.exists(), "归档不存在或输出已存在")
    dest = local(root, extract) if extract is not None else None
    require(dest is None or (verify and not dest.exists()), "仅核验时可解压至新目录")
    rows = read_manifest(root, manifest, mode)
    extra = metadata(mode, rows) if mode == "acceptance" else {}
    # 固定 ZIP 元数据，先比对整个包，避免解析外来路径和压缩流。
    with tempfile.TemporaryFile(dir=root) as expected:
        with ZipFile(expected, "w") as z:
            for _, m in rows.values():
                write_member(z, m["target"], material(root, m))
            for name, value in extra.items():
                write_member(z, name, value)
        if verify:
            with output.open("rb") as existing:
                compare(expected, existing)
        if dest:
            dest.mkdir()
        try:
            with ZipFile(expected) as z:
                for _, m in rows.values():
                    require(z.read(m["target"]) == material(root, m), "解压材料与原件不一致")
                for name, value in extra.items():
                    require(z.read(name) == value, "索引或散列清单不一致")
                if dest:
                    for name in z.namelist():
                        file = local(dest, name)
                        file.parent.mkdir(parents=True, exist_ok=True)
                        content = z.read(name)
                        with file.open("xb") as f:
                            f.write(content)
                        require(file.read_bytes() == content, "解压落盘字节不一致")
        except BaseException:
            if dest:
                shutil.rmtree(dest)
            raise
        if not verify:
            expected.seek(0)
            with output.open("x+b") as f:
                try:
                    shutil.copyfileobj(expected, f)
                    compare(expected, f)
                except BaseException:
                    f.close()
                    output.unlink()
                    raise
    return len(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("pack", "verify"))
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", choices=MODES, required=True)
    parser.add_argument("--manifest", default="delivery.json")
    parser.add_argument("--archive", required=True)
    parser.add_argument("--extract")
    args = parser.parse_args()
    try:
        count = deliver(args.root, args.mode, args.archive, manifest=args.manifest,
                        verify=args.action == "verify", extract=args.extract)
    except (OSError, ValueError, RuntimeError, BadZipFile) as exc:
        parser.error(str(exc))
    print(f"{MODES[args.mode]}，已逐字节核验 {count} 份材料。")


if __name__ == "__main__":
    main()
