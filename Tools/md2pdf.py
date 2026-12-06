#!/usr/bin/env python3
"""Convierte la chuleta en Markdown a PDF A4 (reportlab).

Uso: python3 md2pdf.py entrada.md salida.pdf
Soporta: # ## ###, listas (con anidado de cualquier nivel), tablas, citas (>),
enlaces [texto](url) anclas internas [texto](#seccion) y omite lineas que enlazan a un .pdf local, negrita (**), codigo (`), reglas (---) y saltos de pagina con <!-- pagebreak -->.
"""
import datetime
import re
import sys

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (BaseDocTemplate, Frame, PageBreak,
                                PageTemplate, Paragraph, Spacer, Table,
                                TableStyle)

NAVY = colors.HexColor("#1F3A5F")
LIGHT = colors.HexColor("#EAF0F7")
GRID = colors.HexColor("#B8C4D4")
NOTE_BG = colors.HexColor("#FFF6DD")
NOTE_BORDER = colors.HexColor("#E0B84C")

BODY = ParagraphStyle("body", fontName="Helvetica", fontSize=9.5, leading=12.8, alignment=TA_LEFT)
CELL = ParagraphStyle("cell", parent=BODY, fontSize=8.6, leading=11)
CELL_H = ParagraphStyle("cellh", parent=CELL, fontName="Helvetica-Bold", textColor=colors.white)
H0 = ParagraphStyle("h0", parent=BODY, fontName="Helvetica-Bold", fontSize=19, leading=23,
                    textColor=NAVY, spaceAfter=3)
H1 = ParagraphStyle("h1", parent=BODY, fontName="Helvetica-Bold", fontSize=13.5, leading=17,
                    textColor=NAVY, spaceBefore=12, spaceAfter=5, keepWithNext=1)
H2 = ParagraphStyle("h2", parent=BODY, fontName="Helvetica-Bold", fontSize=10.8, leading=14,
                    textColor=NAVY, spaceBefore=8, spaceAfter=3, keepWithNext=1)
NOTE = ParagraphStyle("note", parent=BODY, fontSize=9, leading=12, leftIndent=0)
NOTE_BUL = ParagraphStyle("notebul", parent=NOTE, leftIndent=11, bulletIndent=1, spaceAfter=2)


def inline(text):
    text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    text = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text)
    text = re.sub(r"`(.+?)`", r"<font face='Courier'>\1</font>", text)
    text = re.sub(r"\[([^\]]+)\]\(((?:https?://|#)[^)\s]+)\)",
                  r"<a href='\2' color='#1F5FAF'><u>\1</u></a>", text)
    # enlaces relativos (otros archivos del repo): en el PDF solo se deja el texto
    text = re.sub(r"\[([^\]]+)\]\((?!https?://|#)[^)\s]+\)", r"\1", text)
    return text


def slugify(heading, used):
    """Ancla como la genera GitHub: minusculas, sin signos, espacios a guiones."""
    t = re.sub(r"[*`]", "", heading).lower().strip()
    t = re.sub(r"[^\w\s-]", "", t, flags=re.UNICODE).replace(" ", "-")
    n = used.get(t, 0)
    used[t] = n + 1
    return t if n == 0 else f"{t}-{n}"


def heading(text, style, used):
    return Paragraph(f'<a name="{slugify(text, used)}"/>' + inline(text), style)


def split_row(line):
    return [c.strip() for c in line.strip().strip("|").split("|")]


def build_table(rows, width):
    header, body = rows[0], rows[1:]
    ncol = len(header)
    # anchos proporcionales al largo del texto (con minimo y maximo razonables)
    lens = []
    for j in range(ncol):
        col = [len(header[j])] + [len(r[j]) if j < len(r) else 0 for r in body]
        lens.append(max(15, min(70, sum(col) / len(col) * 0.7 + max(col) * 0.3)))
    total = sum(lens)
    widths = [width * l / total for l in lens]
    data = [[Paragraph(inline(c), CELL_H) for c in header]]
    for r in body:
        r = r + [""] * (ncol - len(r))
        data.append([Paragraph(inline(c), CELL) for c in r])
    t = Table(data, colWidths=widths, repeatRows=1)
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), NAVY),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, LIGHT]),
        ("GRID", (0, 0), (-1, -1), 0.4, GRID),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 2.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
    ]))
    return t


def build_note(lines, width):
    items = []
    for ln in lines:
        ln = ln.strip()
        if not ln:
            items.append(Spacer(1, 3))
        elif ln.startswith("- "):
            items.append(Paragraph(inline(ln[2:]), NOTE_BUL, bulletText="\u2022"))
        else:
            items.append(Paragraph(inline(ln), NOTE))
    t = Table([[items]], colWidths=[width])
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), NOTE_BG),
        ("LINEBEFORE", (0, 0), (0, -1), 3, NOTE_BORDER),
        ("LEFTPADDING", (0, 0), (-1, -1), 9),
        ("RIGHTPADDING", (0, 0), (-1, -1), 7),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]))
    return t


PAGEBREAK = "<!-- pagebreak -->"
LIST_RE = re.compile(r"^(\s*)(?:[-*+]|(\d+)[.)])\s+(.*)$")
BULLETS = ["\u2022", "\u2013", "\u00b7"]


def list_style(level):
    base = 12 + 14 * level
    return ParagraphStyle(f"li{level}", parent=BODY, leftIndent=base,
                          bulletIndent=base - 10, spaceAfter=1.5)


def starts_block(s):
    """True si la linea (sin sangria) inicia un bloque distinto de parrafo."""
    return (not s or s == "---" or s == PAGEBREAK or s.startswith(("#", ">", "|"))
            or LIST_RE.match(s) is not None)


def parse(md, width):
    """Convierte markdown simple en flowables.

    Soporta: encabezados, parrafos (lineas consecutivas se unen), listas con
    o sin numeracion y cualquier nivel de anidado, continuacion de items,
    tablas, citas y saltos de pagina con <!-- pagebreak -->.
    """
    # una linea con enlace relativo a un .pdf (p. ej. "Descargar en PDF") sirve
    # en GitHub pero no dentro del propio PDF: se omite
    lines = [l for l in md.splitlines()
             if not re.search(r"\]\((?!https?://|#)[^)\s]*\.pdf\)", l)]
    story, i = [], 0
    stack = []  # sangrias de la lista actual, para calcular el nivel
    used = {}   # anclas ya usadas, para encabezados repetidos
    while i < len(lines):
        ln = lines[i]
        s = ln.strip()
        m = LIST_RE.match(ln)
        if not m:
            stack = []
        if not s or s == "---":
            i += 1
        elif s == PAGEBREAK:
            story.append(PageBreak())
            i += 1
        elif s.startswith("# "):
            story.append(heading(s[2:], H0, used))
            i += 1
        elif s.startswith("## "):
            story.append(heading(s[3:], H1, used))
            i += 1
        elif s.startswith("### "):
            story.append(heading(s[4:], H2, used))
            i += 1
        elif s.startswith(">"):
            block = []
            while i < len(lines) and lines[i].strip().startswith(">"):
                block.append(lines[i].strip()[1:].strip())
                i += 1
            story.append(build_note(block, width))
            story.append(Spacer(1, 6))
        elif s.startswith("|"):
            rows = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                cells = split_row(lines[i])
                if not all(re.fullmatch(r":?-{3,}:?", c) for c in cells):
                    rows.append(cells)
                i += 1
            story.append(build_table(rows, width))
            story.append(Spacer(1, 6))
        elif m:
            indent = len(m.group(1).expandtabs(4))
            while stack and indent < stack[-1]:
                stack.pop()
            if not stack or indent > stack[-1]:
                stack.append(indent)
            level = len(stack) - 1
            bullet = f"{m.group(2)}." if m.group(2) else BULLETS[level % len(BULLETS)]
            text = m.group(3)
            i += 1
            # lineas siguientes con mas sangria que no inician otro bloque
            # continuan el mismo item
            while i < len(lines):
                nxt = lines[i]
                ns = nxt.strip()
                if starts_block(ns) or len(nxt) - len(nxt.lstrip()) <= indent:
                    break
                text += " " + ns
                i += 1
            story.append(Paragraph(inline(text), list_style(level), bulletText=bullet))
        else:
            parts = [s]
            i += 1
            while i < len(lines) and not starts_block(lines[i].strip()):
                parts.append(lines[i].strip())
                i += 1
            story.append(Paragraph(inline(" ".join(parts)), BODY))
            story.append(Spacer(1, 3))
    return story


MESES = ["ene", "feb", "mar", "abr", "may", "jun",
         "jul", "ago", "sep", "oct", "nov", "dic"]


def fecha_hoy():
    """Fecha actual del sistema, formato 28-nov-2026 (se calcula al generar)."""
    hoy = datetime.date.today()
    return f"{hoy.day}-{MESES[hoy.month - 1]}-{hoy.year}"


def footer(canvas, doc):
    canvas.saveState()
    canvas.setFont("Helvetica", 7.5)
    canvas.setFillColor(colors.HexColor("#5A6678"))
    canvas.drawString(18 * mm, 10 * mm,
                      f"Chuleta del reglamento de radioaficionados (Chile) - PDF generado el {fecha_hoy()}")
    canvas.drawRightString(A4[0] - 18 * mm, 10 * mm, f"Página {doc.page}")
    canvas.restoreState()


def main(src, dst):
    md = open(src, encoding="utf-8").read()
    margin = 18 * mm
    width = A4[0] - 2 * margin
    doc = BaseDocTemplate(dst, pagesize=A4, leftMargin=margin, rightMargin=margin,
                          topMargin=16 * mm, bottomMargin=18 * mm,
                          title="Reglamento del Servicio de Aficionados (Chile) - chuleta",
                          author="")
    frame = Frame(margin, 18 * mm, width, A4[1] - 34 * mm, id="f",
                  leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)
    doc.addPageTemplates([PageTemplate(id="p", frames=[frame], onPage=footer)])
    doc.build(parse(md, width))


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2])
