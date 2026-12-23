"""Fill in the table of contents, the lists of figures and tables and the index, then save the final .docx and .pdf.

    python3 docs/report/tools/finish_report.py          (after build_report.py; needs LibreOffice and its Python "uno" module)

LibreOffice opens the raw report once to find the page of every entry. The entries are written into the .docx as the current
results of its Word fields, so the document is complete when it opens and Word can still refresh it. The PDF is made from that
same .docx. On Windows with Word, update_and_export.ps1 does the same job.
"""
from __future__ import annotations

import os
import re
import shutil
import signal
import subprocess
import tempfile
import time
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

import uno
from com.sun.star.beans import PropertyValue

FINAL = Path(__file__).resolve().parent.parent / "final"
RAW, DOCX, PDF = (FINAL / f"IVVSP_Final_Report{e}" for e in ("_raw.docx", ".docx", ".pdf"))
PORT = 2002


def props(**kw) -> tuple:
    out = []
    for k, v in kw.items():
        p = PropertyValue()
        p.Name, p.Value = k, v
        out.append(p)
    return tuple(out)


def connect():
    ctx = uno.getComponentContext()
    resolver = ctx.ServiceManager.createInstanceWithContext("com.sun.star.bridge.UnoUrlResolver", ctx)
    for _ in range(60):
        try:
            far = resolver.resolve(f"uno:socket,host=127.0.0.1,port={PORT};urp;StarOffice.ComponentContext")
            return far.ServiceManager.createInstanceWithContext("com.sun.star.frame.Desktop", far)
        except Exception:  # noqa: BLE001 - LibreOffice is still starting
            time.sleep(1)
    raise SystemExit("LibreOffice did not start")


def read_lists(desktop) -> list[str]:
    doc = desktop.loadComponentFromURL(RAW.as_uri(), "_blank", 0, props(Hidden=True))
    lists = doc.getDocumentIndexes()
    for _ in range(2):                                  # the lists themselves take pages, so the second round is the true one
        doc.getTextFields().refresh()
        for i in range(lists.getCount()):
            lists.getByIndex(i).update()
    out = [lists.getByIndex(i).getAnchor().getString() for i in range(lists.getCount())]
    doc.close(True)
    return out


def text(t: str) -> str:
    return "<w:r><w:tab/></w:r>".join(f'<w:r><w:t xml:space="preserve">{escape(p)}</w:t></w:r>' for p in t.split("\t"))


def line(style: str, content: str) -> str:
    return f'<w:p><w:pPr><w:pStyle w:val="{style}"/></w:pPr>{content}</w:p>'


def linked(entries: str, mark: str, style) -> list[str]:
    rows = [r for r in entries.replace("\r", "").split("\n") if r.strip()]
    return [line(style(r), f'<w:hyperlink w:anchor="_Toc_{mark}_{n}" w:history="1">{text(r)}</w:hyperlink>')
            for n, r in enumerate(rows, 1)]


def toc_style(row: str) -> str:
    number = row.split(" ", 1)[0]
    return "TOC3" if re.fullmatch(r"\w+\.\d+\.\d+", number) else "TOC2" if re.fullmatch(r"\w+\.\d+", number) else "TOC1"


def index_lines(entries: str) -> list[str]:
    """LibreOffice gives the page on a line of its own, and "Alert:closing" for an entry under "Alert"."""
    pages: dict[str, list[str]] = {}
    for name, page in re.findall(r"([^\n\t]+)\t\s*\t?\s*([\d, ]+)", entries.replace("\r", "")):
        pages.setdefault(name.strip(), []).extend(p.strip() for p in page.split(",") if p.strip())
    out, group = [], None
    for name in sorted(pages, key=lambda n: [p.lower() for p in n.split(":")]):
        main, _, sub = name.partition(":")
        if sub and main != group and main not in pages:
            out.append(line("Index1", text(main)))
        group = main
        out.append(line("Index2" if sub else "Index1", text(f"{sub or main}, " + ", ".join(dict.fromkeys(pages[name])))))
    return out


def fill(xml: str, instr: str, rows: list[str]) -> str:
    """Put the rows between the field's separator and its end."""
    m = re.search(r'<w:p>((?:(?!</w:p>).)*?<w:instrText xml:space="preserve"> ' + re.escape(escape(instr, {'"': '&quot;'}))
                  + r'(?:(?!</w:p>).)*?<w:fldChar w:fldCharType="separate"/></w:r>)(?:(?!</w:p>).)*?'
                  r'(<w:r>(?:<w:rPr>.*?</w:rPr>)?<w:fldChar w:fldCharType="end"/></w:r>)</w:p>', xml, re.S)
    if not m:
        raise SystemExit(f"The field {instr} is not in the report")
    first = rows[0].replace("</w:pPr>", "</w:pPr>" + m.group(1), 1)
    last = rows[-1] if len(rows) > 1 else first
    body = [first, *rows[1:-1], last.replace("</w:p>", m.group(2) + "</w:p>")]
    return xml[:m.start()] + "".join(body) + xml[m.end():]


def main() -> None:
    profile = tempfile.mkdtemp()
    office = subprocess.Popen(["soffice", "--headless", "--norestore", f"-env:UserInstallation=file://{profile}",
                               f"--accept=socket,host=127.0.0.1,port={PORT};urp;"], stderr=subprocess.DEVNULL, start_new_session=True)
    try:
        desktop = connect()
        toc, figures, tables, index = read_lists(desktop)
        with zipfile.ZipFile(RAW) as src, zipfile.ZipFile(DOCX, "w", zipfile.ZIP_DEFLATED) as dst:
            for item in src.infolist():
                data = src.read(item)
                if item.filename == "word/document.xml":
                    xml = data.decode("utf-8")
                    xml = fill(xml, 'TOC \\o', linked(toc, "H", toc_style))
                    xml = fill(xml, 'TOC \\h \\z \\c "Figure"', linked(figures, "Figure", lambda _: "TableofFigures"))
                    xml = fill(xml, 'TOC \\h \\z \\c "Table"', linked(tables, "Table", lambda _: "TableofFigures"))
                    xml = fill(xml, 'INDEX', index_lines(index))
                    data = xml.encode("utf-8")
                dst.writestr(item, data)
        doc = desktop.loadComponentFromURL(DOCX.as_uri(), "_blank", 0, props(Hidden=True))
        options = uno.Any("[]com.sun.star.beans.PropertyValue",
                          props(ReduceImageResolution=True, MaxImageResolution=300, Quality=92, ExportBookmarks=True))
        doc.storeToURL(PDF.as_uri(), props(FilterName="writer_pdf_Export", FilterData=options))
        print("pages", doc.getCurrentController().PageCount)
        doc.close(True)
    finally:
        os.killpg(office.pid, signal.SIGTERM)          # soffice is a script that starts the real program
        shutil.rmtree(profile, ignore_errors=True)


if __name__ == "__main__":
    main()
