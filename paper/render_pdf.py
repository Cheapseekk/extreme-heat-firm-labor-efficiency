#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 main.tex（含自动生成的表格）与 docs/ERROR_ANALYSIS.md 渲染为可读 PDF。

说明：本环境未预装 TeX 发行版；main.tex 为符合 ctex/xelatex 规范的可编译源文件，
本脚本用 ReportLab + 系统中文字体生成内容一致的 PDF 预览版，供提交与阅读。
若在有 TeX 的环境执行 `xelatex main.tex`，可得到正式 LaTeX 排版 PDF。
"""
import re
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (BaseDocTemplate, Frame, PageTemplate, Paragraph,
                                Spacer, Table, TableStyle, KeepTogether)

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
pdfmetrics.registerFont(TTFont("CJK", "/System/Library/Fonts/STHeiti Light.ttc", subfontIndex=0))
pdfmetrics.registerFont(TTFont("CJKU", "/Library/Fonts/Arial Unicode.ttf"))
FONT = "CJK"

BODY = ParagraphStyle("body", fontName=FONT, fontSize=10.5, leading=19,
                      alignment=TA_JUSTIFY, firstLineIndent=21, spaceAfter=4)
H1 = ParagraphStyle("h1", fontName=FONT, fontSize=14, leading=24, spaceBefore=14, spaceAfter=8)
H2 = ParagraphStyle("h2", fontName=FONT, fontSize=11.5, leading=20, spaceBefore=10, spaceAfter=5)
TITLE = ParagraphStyle("title", fontName=FONT, fontSize=17, leading=26,
                       alignment=TA_CENTER, spaceAfter=6)
SUB = ParagraphStyle("sub", fontName=FONT, fontSize=11, leading=19,
                     alignment=TA_CENTER, spaceAfter=12)
META = ParagraphStyle("meta", fontName=FONT, fontSize=9.5, leading=16, spaceAfter=3)
NOTE = ParagraphStyle("note", fontName=FONT, fontSize=8, leading=12, spaceBefore=4)
EQ = ParagraphStyle("eq", fontName=FONT, fontSize=10, leading=18, alignment=TA_CENTER, spaceAfter=6)

REFS = {"tab:desc": "1", "tab:baseline": "2", "tab:outcomes": "3", "tab:intensity": "4",
        "tab:hetero": "5", "tab:iv": "6", "tab:robust": "7",
        "eq:baseline": "(1)", "eq:vcov": "(2)"}


def clean(s):
    # 先保护转义百分号，再去掉 LaTeX 注释，否则 \% 之后的正文会被误删
    s = s.replace("\\%", "@@PCT@@")
    s = re.sub(r"%.*$", "", s, flags=re.M)
    s = s.replace("@@PCT@@", "%")
    s = s.replace("---", "—").replace("--", "–")
    s = s.replace("\\,", "").replace("\\/", "").replace("\\%", "%").replace("\\&", "&")
    s = s.replace("\\times", "×").replace("\\geq", "≥").replace("\\leq", "≤")
    s = s.replace("^{\\circ}", "°").replace("^{\\circ}C", "°C")
    s = s.replace("\\ln", "ln").replace("\\sum", "Σ").replace("\\max", "max")
    s = s.replace("\\alpha", "α").replace("\\beta", "β").replace("\\gamma", "γ")
    s = s.replace("\\delta", "δ").replace("\\varepsilon", "ε").replace("\\pi", "π")
    s = s.replace("\\hat", "").replace("\\textit", "").replace("\\textbf", "")
    s = s.replace("\\texttt", "").replace("\\emph", "").replace("\\footnotesize", "")
    s = s.replace("\\large", "").replace("\\noindent", "").replace("$", "")
    # \ref
    for k, v in REFS.items():
        s = s.replace(f"\\ref{{{k}}}", v)
    # 去掉剩余命令名与花括号
    s = re.sub(r"\\[a-zA-Z]+\*?", "", s)
    s = s.replace("{", "").replace("}", "")
    s = re.sub(r"\s+", " ", s)
    return s.strip()


def parse_table(path):
    t = path.read_text(encoding="utf-8")
    cap = re.search(r"\\caption\{(.*?)\}", t, re.S)
    tm = re.search(r"\\begin\{tabular\}\{[^}]*\}(.*?)\\end\{tabular\}", t, re.S)
    nm = re.search(r"\\parbox\{\\textwidth\}\{\\footnotesize (.*?)\}\s*\\end\{table\}", t, re.S)
    rows = []
    for raw in tm.group(1).split("\\\\"):
        raw = raw.replace("\\toprule", "").replace("\\midrule", "").replace("\\bottomrule", "")
        raw = raw.replace("\\hline", "").strip()
        if not raw or raw.startswith("\\"):
            continue
        cells = [clean(c) for c in raw.split("&")]
        rows.append(cells)
    return clean(cap.group(1)) if cap else "", rows, clean(nm.group(1)) if nm else ""


def table_flow(path, idx):
    cap, rows, note = parse_table(path)
    ncol = max(len(r) for r in rows)
    data = [r + [""] * (ncol - len(r)) for r in rows]
    avail = A4[0] - 52 * mm
    widths = [avail * (0.29 if ncol > 3 else 0.6)] + [avail * (0.71 / (ncol - 1) if ncol > 3 else 0.4)] * (ncol - 1)
    tb = Table(data, colWidths=widths, repeatRows=1, hAlign="CENTER")
    tb.setStyle(TableStyle([
        ("FONTNAME", (0, 0), (-1, -1), FONT), ("FONTSIZE", (0, 0), (-1, -1), 7.6),
        ("LEADING", (0, 0), (-1, -1), 11), ("ALIGN", (1, 0), (-1, -1), "CENTER"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LINEABOVE", (0, 0), (-1, 0), 0.8, colors.black),
        ("LINEBELOW", (0, 0), (-1, 0), 0.5, colors.black),
        ("LINEBELOW", (0, -1), (-1, -1), 0.8, colors.black),
        ("TOPPADDING", (0, 0), (-1, -1), 2.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
    ]))
    return KeepTogether([Paragraph(f"表 {idx} {cap}", ParagraphStyle(
        "cap", fontName=FONT, fontSize=9.5, leading=15, spaceBefore=8, spaceAfter=4)),
        tb, Paragraph(note, NOTE)])


def render_paper():
    tex = (HERE / "main.tex").read_text(encoding="utf-8")
    # 标题与摘要
    title = clean(re.search(r"\\title\{(.*?)\}\n\\author", tex, re.S).group(1))
    title = title.replace("\\[4pt]", " ").replace("\\", "").strip()
    abst = re.search(r"\\textbf\{摘要：\}(.*?)\}", tex, re.S)  # 仅用于定位
    a0 = tex.index("\\textbf{摘要：}") + len("\\textbf{摘要：}")
    a1 = tex.index("\\end{center}")
    abstract = clean(tex[a0:a1])
    story = [Paragraph(title, TITLE), Paragraph(abstract, META),
             Paragraph("关键词：极端高温；劳动效率；企业注册地；双向固定效应；Shift-Share 工具变量", META),
             Paragraph("JEL 分类号：Q54, J24, D24, G30", META), Spacer(1, 8)]
    lines = tex[a1:].splitlines()
    buf = []
    in_eq = False
    in_bib = False
    table_no = 0
    for ln in lines:
        s = ln.strip()
        if not s or s.startswith("%"):
            continue
        if s.startswith("\\begin{equation}"):
            in_eq = True
            continue
        if s.startswith("\\end{equation}"):
            if buf:
                story.append(Paragraph(clean(" ".join(buf)), EQ))
                buf = []
            in_eq = False
            continue
        if in_eq:
            if not s.startswith("\\label"):
                buf.append(s)
            continue
        if s.startswith("\\begin{thebibliography}"):
            in_bib = True
            continue
        if s.startswith("\\end{thebibliography}"):
            in_bib = False
            continue
        if s.startswith("\\input{"):
            m = re.search(r"\\input\{tables/(.*?)(?:\.tex)?\}", s)
            if m:
                table_no += 1
                if buf:
                    story.append(Paragraph(clean(" ".join(buf)), BODY)); buf = []
                story.append(table_flow(HERE / "tables" / f"{m.group(1)}.tex", table_no))
            continue
        if s.startswith("\\noindent\\textbf{关键词") or s.startswith("\\noindent\\textbf{JEL"):
            continue
        if any(s.startswith(x) for x in ("\\documentclass", "\\usepackage", "\\set", "\\renewcommand",
                                         "\\hypersetup", "\\begin{document}", "\\end{document}",
                                         "\\maketitle", "\\newpage", "\\vspace", "\\begin{center}",
                                         "\\end{center}", "\\label", "\\begin{tabular}", "\\end{tabular}",
                                         "\\begin{table}", "\\end{table}", "\\caption", "\\parbox")):
            continue
        m = re.match(r"\\section\*?\{(.*?)\}", s)
        if m:
            if buf:
                story.append(Paragraph(clean(" ".join(buf)), BODY)); buf = []
            story.append(Paragraph(clean(m.group(1)), H1))
            continue
        m = re.match(r"\\subsection\*?\{(.*?)\}", s)
        if m:
            if buf:
                story.append(Paragraph(clean(" ".join(buf)), BODY)); buf = []
            story.append(Paragraph(clean(m.group(1)), H2))
            continue
        if s.startswith("\\bibitem"):
            if buf:
                story.append(Paragraph(clean(" ".join(buf)), BODY)); buf = []
            buf.append(re.sub(r"^\\bibitem\{[^}]*\}\s*", "", s))
            story.append(Paragraph(clean(" ".join(buf)), META))
            buf = []
            continue
        buf.append(s)
        if len(" ".join(buf)) > 400:
            story.append(Paragraph(clean(" ".join(buf)), BODY)); buf = []
    if buf:
        story.append(Paragraph(clean(" ".join(buf)), BODY))

    out = HERE / "main.pdf"
    doc = BaseDocTemplate(str(out), pagesize=A4,
                          leftMargin=26 * mm, rightMargin=26 * mm,
                          topMargin=22 * mm, bottomMargin=20 * mm,
                          title="极端高温冲击与企业劳动效率", author="Empirical Paper")
    frame = Frame(doc.leftMargin, doc.bottomMargin, doc.width, doc.height, id="n")
    def footer(canvas, d):
        canvas.saveState()
        canvas.setFont(FONT, 8)
        canvas.drawCentredString(A4[0] / 2, 11 * mm, str(d.page))
        canvas.restoreState()
    doc.addPageTemplates([PageTemplate(id="all", frames=[frame], onPage=footer)])
    doc.build(story)
    print("wrote", out, out.stat().st_size)


def render_error_analysis():
    md = (ROOT / "docs" / "ERROR_ANALYSIS.md").read_text(encoding="utf-8")
    # 紧凑排版，控制在 2 页 A4 内
    eb = ParagraphStyle("eb", fontName=FONT, fontSize=9.5, leading=15.5,
                        alignment=TA_JUSTIFY, firstLineIndent=19, spaceAfter=2)
    eh1 = ParagraphStyle("eh1", fontName=FONT, fontSize=13, leading=19,
                         spaceBefore=8, spaceAfter=5)
    eh2 = ParagraphStyle("eh2", fontName=FONT, fontSize=10.5, leading=16,
                         spaceBefore=6, spaceAfter=3)
    emeta = ParagraphStyle("em", fontName=FONT, fontSize=8.5, leading=13, spaceAfter=2)
    story = []
    for ln in md.splitlines():
        s = ln.strip().replace("**", "").replace("`", "")
        if not s:
            story.append(Spacer(1, 5))
            continue
        if s.startswith("# "):
            story.append(Paragraph(clean(s[2:]), eh1))
        elif s.startswith("## "):
            story.append(Paragraph(clean(s[3:]), eh2))
        elif s.startswith("> "):
            story.append(Paragraph(clean(s[2:]), emeta))
        else:
            story.append(Paragraph(clean(s), eb))
    out = ROOT / "docs" / "ERROR_ANALYSIS.pdf"
    doc = BaseDocTemplate(str(out), pagesize=A4,
                          leftMargin=25 * mm, rightMargin=25 * mm,
                          topMargin=20 * mm, bottomMargin=18 * mm,
                          title="实证结果不一致的原因", author="Empirical Paper")
    frame = Frame(doc.leftMargin, doc.bottomMargin, doc.width, doc.height, id="n")
    def footer(canvas, d):
        canvas.saveState(); canvas.setFont(FONT, 8)
        canvas.drawCentredString(A4[0] / 2, 10 * mm, str(d.page)); canvas.restoreState()
    doc.addPageTemplates([PageTemplate(id="all", frames=[frame], onPage=footer)])
    doc.build(story)
    print("wrote", out, out.stat().st_size)


if __name__ == "__main__":
    render_paper()
    render_error_analysis()
