"""Create a non-business DOCX for M1. Use the bundled document Python runtime."""
import argparse
import json
from pathlib import Path

from docx import Document
from docx.shared import Inches, Pt, Cm, RGBColor
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from PIL import Image, ImageDraw


def create(output):
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    if output.exists():
        raise FileExistsError(output)
    picture = output.with_suffix(".png")
    image = Image.new("RGB", (900, 170), "white")
    draw = ImageDraw.Draw(image)
    for x, label in [(20, "INPUT"), (330, "PROCESS"), (640, "OUTPUT")]:
        draw.rectangle((x, 25, x + 235, 145), outline="#334155", width=3)
        draw.text((x + 80, 75), label, fill="#111827")
    draw.line((255, 85, 330, 85), fill="#334155", width=3)
    draw.line((565, 85, 640, 85), fill="#334155", width=3)
    image.save(picture)
    doc = Document()
    section = doc.sections[0]
    section.page_width, section.page_height = Cm(21), Cm(29.7)
    section.top_margin = section.bottom_margin = Cm(2)
    for style in doc.styles:
        if style.type != 1:
            continue
        style.font.name = "Arial Unicode MS"
        fonts = style._element.get_or_add_rPr().rFonts
        for key in ("ascii", "hAnsi", "eastAsia", "cs"):
            fonts.set(qn("w:" + key), "Arial Unicode MS")
        for key in list(fonts.attrib):
            if key.endswith("Theme"):
                del fonts.attrib[key]
        style.font.color.rgb = RGBColor(0, 0, 0)
        for border in style._element.findall(".//" + qn("w:pBdr")):
            border.getparent().remove(border)
    for name in ("Normal", "Title", "Heading 1", "Heading 2"):
        doc.styles[name].font.size = Pt(11 if name == "Normal" else 16)
    section.header.paragraphs[0].text = "合成验证材料  不含真实业务资料"
    footer = section.footer.paragraphs[0]
    footer.add_run("第 ")
    field = OxmlElement("w:fldSimple")
    field.set(qn("w:instr"), "PAGE")
    footer._p.append(field)
    footer.add_run(" 页")
    doc.add_heading("技术标工具链合成验证", 0)
    doc.add_paragraph("本文件仅用于验证中文文字、原生表格、图片与分页。所有需求、条目和数值均为合成数据。")
    doc.add_heading("中文与图形", 1)
    doc.add_paragraph("验证内容包括可编辑段落、标题样式、跨页表格、图片、页眉页脚和页码字段。")
    doc.add_picture(str(picture), width=Inches(6.2))
    doc.add_heading("跨页表格", 1)
    table = doc.add_table(rows=1, cols=3)
    table.style = "Table Grid"
    table.autofit = False
    for cell, text in zip(table.rows[0].cells, ["编号", "合成要求", "待核对状态"]):
        cell.text = text
    repeat = OxmlElement("w:tblHeader")
    table.rows[0]._tr.get_or_add_trPr().append(repeat)
    for number in range(1, 49):
        for cell, text in zip(table.add_row().cells,
                              [str(number), f"合成条目{number}：保留可追溯定位和明确的处理结果。", "待人工核对"]):
            cell.text = text
    for row in table.rows:
        row._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))
        for cell, width in zip(row.cells, (0.65, 4.2, 1.35)):
            cell.width = Inches(width)
    doc.add_heading("验证结束", 1)
    doc.add_paragraph("本文件不是投标文件，不含企业事实、客户信息或技术承诺。")
    doc.save(output)
    reopened = Document(output)
    result = {"paragraphs": len(reopened.paragraphs), "tables": len(reopened.tables),
              "table_rows": len(reopened.tables[0].rows), "images": len(reopened.inline_shapes),
              "docx_reopened": True, "synthetic_only": True}
    output.with_suffix(".structure.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output")
    create(parser.parse_args().output)
