"""Build the final FYP report (Word .docx) from docs/report/final/src/*.md.

    yolo_env\\Scripts\\python.exe docs\\report\\tools\\build_report.py

The .docx is written directly as Office Open XML: real heading styles (so Word builds the table of contents),
SEQ caption fields (lists of figures and tables), roman page numbers for the preliminary pages and arabic from
Chapter 1, the project header on every page, and the per-requirement tables and diagrams generated from
fr_spec.py. Then finish_report.py (LibreOffice, any system) or update_and_export.ps1 (Word) fills in the table of contents, the
lists and the index, and saves the final .docx and .pdf.

Source markup (one block per blank-line-separated paragraph):
    # Title  /  > overview        chapter (separator page with the overview, then the chapter heading)
    ## Title / ### Title           section / subsection (numbered automatically)
    - item / 1. item               bulleted / numbered list
    Table: caption                 followed by | a | b | rows (first row is the header); {w=20,30,50} widths
    ![caption](path){w=150}        figure, width in mm (default fits the page); {land} = own landscape page
    !![caption](a.png|b.png)       two images side by side, one caption
    $$ formula $$ (n)              numbered equation
    @directive                     generated content (see DIRECTIVES)
    **bold**, *italic*, `code`     inline
"""
from __future__ import annotations

import re
import struct
import sys
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

TOOLS = Path(__file__).resolve().parent
REPORT = TOOLS.parent
REPO = REPORT.parents[1]
SRC = REPORT / "final" / "src"
OUT = REPORT / "final" / "IVVSP_Final_Report_raw.docx"
sys.path.insert(0, str(TOOLS))
from fr_spec import FRS  # noqa: E402

PROJECT = "Intelligent Vehicle Verification, Surveillance & Public Safety Platform using AI"
HEADER = f"{PROJECT}  |  Session 2023–2027"
LAND_W_MM = 237                      # landscape: 297 mm minus the same margins
TEXT_W_MM = 150                      # A4 210 mm minus 40 mm left and 20 mm right margins
EMU_MM = 36000
TW_MM = 56.6929                      # twips per mm
TEXT_W_TW = int(TEXT_W_MM * TW_MM)


def x(s: str) -> str:
    return escape(s, {'"': "&quot;"})


# ------------------------------------------------------------------------------------------------ inline runs
INLINE = re.compile(r"(\*\*.+?\*\*|`[^`]+`|(?<![\w*])\*(?!\s)[^*]+?\*(?!\w))")


def runs(text: str, size: int | None = None, bold=False, italic=False, color: str | None = None) -> str:
    out = []
    for part in INLINE.split(text):
        if not part:
            continue
        b, i, mono, t = bold, italic, False, part
        if part.startswith("**") and part.endswith("**") and len(part) > 4:
            b, t = True, part[2:-2]
        elif part.startswith("`") and part.endswith("`"):
            mono, t = True, part[1:-1]
        elif part.startswith("*") and part.endswith("*") and len(part) > 2:
            i, t = True, part[1:-1]
        out.append(run(t, size=(size or 24) - (2 if mono else 0) if (size or mono) else None, bold=b, italic=i,
                       mono=mono, color=color))
    return "".join(out)


def run(t: str, size=None, bold=False, italic=False, mono=False, color=None, underline=False, br_before=False) -> str:
    rpr = ""
    if mono:
        rpr += '<w:rFonts w:ascii="Courier New" w:hAnsi="Courier New" w:cs="Courier New"/>'
    if bold:
        rpr += "<w:b/><w:bCs/>"
    if italic:
        rpr += "<w:i/><w:iCs/>"
    if underline:
        rpr += '<w:u w:val="single"/>'
    if color:
        rpr += f'<w:color w:val="{color}"/>'
    if size:
        rpr += f'<w:sz w:val="{size}"/><w:szCs w:val="{size}"/>'
    br = "<w:br/>" if br_before else ""
    pieces = t.split("\n")
    body = "<w:br/>".join(f'<w:t xml:space="preserve">{x(p)}</w:t>' for p in pieces)
    return f"<w:r>{f'<w:rPr>{rpr}</w:rPr>' if rpr else ''}{br}{body}</w:r>"


def para(content: str, style: str | None = None, jc: str | None = None, extra_ppr: str = "") -> str:
    ppr = (f'<w:pStyle w:val="{style}"/>' if style else "") + extra_ppr + (f'<w:jc w:val="{jc}"/>' if jc else "")
    return f"<w:p>{f'<w:pPr>{ppr}</w:pPr>' if ppr else ''}{content}</w:p>"


def field(instr: str, result: str = "", rpr: str = "") -> str:
    rp = f"<w:rPr>{rpr}</w:rPr>" if rpr else ""
    return (f'<w:r>{rp}<w:fldChar w:fldCharType="begin"/></w:r><w:r>{rp}<w:instrText xml:space="preserve"> {x(instr)} </w:instrText></w:r>'
            f'<w:r>{rp}<w:fldChar w:fldCharType="separate"/></w:r><w:r>{rp}<w:t xml:space="preserve">{x(result)}</w:t></w:r>'
            f'<w:r>{rp}<w:fldChar w:fldCharType="end"/></w:r>')


def xe_field(entry: str) -> str:
    rp = ""                                      # not hidden: Word skips XE fields whose code is hidden
    return (f'<w:r>{rp}<w:fldChar w:fldCharType="begin"/></w:r>'
            f'<w:r>{rp}<w:instrText xml:space="preserve"> XE "{x(entry)}" </w:instrText></w:r>'
            f'<w:r>{rp}<w:fldChar w:fldCharType="end"/></w:r>')


PAGE_BREAK = '<w:p><w:r><w:br w:type="page"/></w:r></w:p>'


def marked(kind: str, n: int, content: str) -> str:
    """A bookmark that finish_report.py links from the table of contents and the lists."""
    i = {"H": 10000, "Figure": 20000, "Table": 30000}[kind] + n
    return f'<w:bookmarkStart w:id="{i}" w:name="_Toc_{kind}_{n}"/>{content}<w:bookmarkEnd w:id="{i}"/>'


# ------------------------------------------------------------------------------------------------ document state
class Doc:
    def __init__(self):
        self.body: list[str] = []
        self.images: list[tuple[str, Path]] = []   # (rId, path)
        self.fig = 0
        self.tab = 0
        self.eq = 0
        self.heads = 0
        self.chapter = 0
        self.sec = 0
        self.sub = 0
        self.appendix = False
        self.num_ids = 2                            # 1 = bullets; numbered lists get fresh ids from 2
        self.numbered: list[int] = []
        self.docpr = 0
        self.index_terms: dict[str, str] = {}
        self.breaks = 0                             # section breaks inserted in the body (landscape pages)
        self.indexed: set[str] = set()

    def add(self, xml: str):
        self.body.append(xml)

    # ------------------------------------------------------------------ figures
    def image_xml(self, path: Path, width_mm: float | None = None, max_h_mm: float = 205,
                  max_w_mm: float = TEXT_W_MM) -> str:
        w, h = png_size(path)
        wmm = width_mm or max_w_mm
        wmm = min(wmm, max_w_mm)
        hmm = wmm * h / w
        if hmm > max_h_mm:
            hmm = max_h_mm
            wmm = hmm * w / h
        rid = f"rIdImg{len(self.images) + 1}"
        self.images.append((rid, path))
        self.docpr += 1
        cx, cy = int(wmm * EMU_MM), int(hmm * EMU_MM)
        n = self.docpr
        return (f'<w:r><w:drawing><wp:inline distT="0" distB="0" distL="0" distR="0"><wp:extent cx="{cx}" cy="{cy}"/>'
                f'<wp:docPr id="{n}" name="Picture {n}"/><wp:cNvGraphicFramePr><a:graphicFrameLocks noChangeAspect="1"/></wp:cNvGraphicFramePr>'
                f'<a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture"><pic:pic>'
                f'<pic:nvPicPr><pic:cNvPr id="{n}" name="{x(path.name)}"/><pic:cNvPicPr/></pic:nvPicPr>'
                f'<pic:blipFill><a:blip r:embed="{rid}"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill>'
                f'<pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr>'
                f'</pic:pic></a:graphicData></a:graphic></wp:inline></w:drawing></w:r>')

    def caption(self, kind: str, text: str):
        if kind == "Figure":
            self.fig += 1
            n = self.fig
        else:
            self.tab += 1
            n = self.tab
        keep = "<w:keepNext/>" if kind == "Table" else ""
        self.add(para(marked(kind, n, run(f"{kind} ", size=None) + field(f"SEQ {kind} \\* ARABIC", str(n)) + run(f": {text}")),
                      "Caption", extra_ppr=keep))
        return n

    def figure(self, path: Path, caption: str, width_mm: float | None = None, max_h_mm: float = 205):
        if not path.exists():
            raise FileNotFoundError(path)
        self.add(para(self.image_xml(path, width_mm, max_h_mm), "Figure", extra_ppr="<w:keepNext/>"))
        self.caption("Figure", caption)

    def figure_landscape(self, path: Path, caption: str):
        """The figure alone on a landscape page; page numbers continue across the section breaks."""
        if not path.exists():
            raise FileNotFoundError(path)
        self.add(sect(True, "decimal", 1 if self.breaks == 0 else None))
        self.breaks += 1
        self.add(para(self.image_xml(path, LAND_W_MM, 140, LAND_W_MM), "Figure", extra_ppr="<w:keepNext/>"))
        self.caption("Figure", caption)
        self.add(sect(True, "decimal", None, landscape=True))
        self.breaks += 1

    def figure_pair(self, paths: list[Path], caption: str, max_h_mm: float = 118):
        cw = TEXT_W_TW // len(paths)
        cells = "".join(
            f'<w:tc><w:tcPr><w:tcW w:w="{cw}" w:type="dxa"/></w:tcPr>'
            f'{para(self.image_xml(p, TEXT_W_MM / len(paths) - 6, max_h_mm), "Figure")}</w:tc>' for p in paths)
        self.add(f'<w:tbl><w:tblPr><w:tblW w:w="{TEXT_W_TW}" w:type="dxa"/><w:jc w:val="center"/>'
                 f'<w:tblBorders><w:top w:val="nil"/><w:left w:val="nil"/><w:bottom w:val="nil"/><w:right w:val="nil"/>'
                 f'<w:insideH w:val="nil"/><w:insideV w:val="nil"/></w:tblBorders><w:tblLayout w:type="fixed"/></w:tblPr>'
                 f'<w:tblGrid>{"".join(f"<w:gridCol w:w=\"{cw}\"/>" for _ in paths)}</w:tblGrid>'
                 f'<w:tr><w:trPr><w:cantSplit/></w:trPr>{cells}</w:tr></w:tbl>')
        self.caption("Figure", caption)

    # ------------------------------------------------------------------ tables
    def table(self, rows: list[list[str]], caption: str | None, widths: list[float] | None = None, size: int = 20,
              header=True, label_col=False):
        if caption:
            self.caption("Table", caption)
        ncol = max(len(r) for r in rows)
        widths = widths or [1] * ncol
        tot = sum(widths)
        cw = [int(TEXT_W_TW * w / tot) for w in widths]
        grid = "".join(f'<w:gridCol w:w="{c}"/>' for c in cw)
        trs = []
        for ri, r in enumerate(rows):
            head = header and ri == 0
            tcs = []
            for ci in range(ncol):
                cell = r[ci] if ci < len(r) else ""
                shade = '<w:shd w:val="clear" w:color="auto" w:fill="E7EAEE"/>' if head or (label_col and ci == 0) else ""
                cell = re.sub(r"\b\w{16,}\b", lambda m: m.group(0).replace("_", "_\u200b"), cell)   # wrap long ids at _
                lines = [ln for ln in re.split(r"<br>|\n", cell)] or [""]
                ps = "".join(para(runs(ln.strip(), size=size, bold=head or (label_col and ci == 0)), "TableText")
                             for ln in lines)
                tcs.append(f'<w:tc><w:tcPr><w:tcW w:w="{cw[ci]}" w:type="dxa"/>{shade}</w:tcPr>{ps}</w:tc>')
            trpr = "<w:trPr><w:tblHeader/></w:trPr>" if head else "<w:trPr><w:cantSplit/></w:trPr>"
            trs.append(f"<w:tr>{trpr}{''.join(tcs)}</w:tr>")
        self.add(f'<w:tbl><w:tblPr><w:tblStyle w:val="ReportTable"/><w:tblW w:w="{TEXT_W_TW}" w:type="dxa"/>'
                 f'<w:tblLayout w:type="fixed"/></w:tblPr><w:tblGrid>{grid}</w:tblGrid>{"".join(trs)}</w:tbl>')
        self.add(para("", "AfterTable"))

    # ------------------------------------------------------------------ text blocks
    def paragraph(self, text: str, style: str | None = None):
        text = re.sub(r"\{(fig|tab)([+-]\d+)\}", lambda m: str((self.fig if m.group(1) == "fig" else self.tab) + int(m.group(2))), text)
        self.add(para(self.with_index(runs(text), text), style))

    def with_index(self, xml: str, text: str) -> str:
        """Append an XE (index entry) field after the first paragraph that mentions each index term."""
        extra = ""
        for term, entry in self.index_terms.items():
            key = f"{self.chapter}|{self.appendix}|{entry}"   # first mention in each chapter
            if key in self.indexed:
                continue
            if re.search(rf"\b{re.escape(term)}\b", text):
                self.indexed.add(key)
                extra += xe_field(entry)
        return xml + extra

    def bullets(self, items: list[str], numbered=False):
        if numbered:
            nid = self.num_ids
            self.num_ids += 1
            self.numbered.append(nid)
        else:
            nid = 1
        for it in items:
            self.add(para(self.with_index(runs(it), it), "ListPara",
                          extra_ppr=f'<w:numPr><w:ilvl w:val="0"/><w:numId w:val="{nid}"/></w:numPr>'))

    def mark(self, content: str) -> str:
        self.heads += 1
        return marked("H", self.heads, content)

    def heading(self, level: int, text: str):
        if level == 2:
            self.sec += 1
            self.sub = 0
            num = f"{self.chapter}.{self.sec} " if not self.appendix else ""
            self.add(para(self.mark(run(num + text)), "Heading2"))
        else:
            self.sub += 1
            num = f"{self.chapter}.{self.sec}.{self.sub} " if not self.appendix else ""
            self.add(para(self.mark(run(num + text)), "Heading3"))

    def chapter_start(self, title: str, overview: str, appendix_letter: str | None = None):
        self.sec = self.sub = 0
        if appendix_letter:
            self.appendix = True
            label = f"Appendix {appendix_letter}"
        else:
            self.chapter += 1
            label = f"Chapter {self.chapter}"
        # separator page
        self.add(para("", "SepSpace", extra_ppr="<w:pageBreakBefore/>" if self.body else ""))
        self.add(para(run(label.upper()), "SepLabel"))
        self.add(para(run(title), "SepTitle"))
        if overview:
            self.add(para(runs(overview), "SepOverview"))
        self.add(para(self.mark(run(label, underline=True) + run(title, underline=True, br_before=True)), "Heading1",
                      extra_ppr="<w:pageBreakBefore/>"))

    def equation(self, formula: str):
        self.eq += 1
        self.add(para(f'<w:r><w:tab/></w:r>{runs(formula)}<w:r><w:tab/><w:t>({self.eq})</w:t></w:r>', "Equation"))


def png_size(p: Path) -> tuple[int, int]:
    with open(p, "rb") as f:
        head = f.read(24)
    if head[:8] == b"\x89PNG\r\n\x1a\n":
        return struct.unpack(">II", head[16:24])
    raise ValueError(f"only PNG images are supported: {p}")


# ------------------------------------------------------------------------------------------------ generated content
def fr_tables(d: Doc, _arg):
    for fr in FRS:
        wf = "<br>".join(f"{i}. {s}" for i, s in enumerate(fr["workflow"], 1))
        d.table([["ID", "Name", "Description", "Input", "Output", "Basic Workflow"],
                 [f"FR-{fr['id']}", fr["name"], fr["description"], fr["inputs"], fr["outputs"], wf]],
                f"FR-{fr['id']}: {fr['name']}", widths=[8, 13, 27, 15, 15, 30], size=17)


def uc_sections(d: Doc, _arg):
    for fr in FRS:
        d.heading(3, f"UC-{fr['id']}: {fr['name']}")
        actors = ", ".join(fr["actors"])
        d.paragraph(f"Use case UC-{fr['id']} realises requirement FR-{fr['id']}. Its actors are {actors}; "
                    f"Figure {d.fig + 1} shows the use cases involved and Table {d.tab + 1} describes the "
                    f"interaction step by step.")
        d.figure(REPORT / "diagrams" / "fr" / f"uc_{fr['id']}.png", f"Use case diagram UC-{fr['id']}: {fr['name']}",
                 width_mm=135, max_h_mm=105)
        num = lambda xs: "<br>".join(f"{i}. {s}" for i, s in enumerate(xs, 1))  # noqa: E731
        rows = [["Field", "Description"],
                ["Use Case ID", f"UC-{fr['id']}"], ["Related Requirement", f"FR-{fr['id']}"],
                ["Use Case Name", fr["name"]], ["Actors", actors], ["Description", fr["description"]],
                ["Preconditions", fr["pre"]], ["Main Flow", num(fr["main"])],
                ["Alternative Flows", num(fr["alt"])], ["Exceptions", num(fr["exc"])],
                ["Postconditions", fr["post"]]]
        d.table(rows, f"Use case description UC-{fr['id']}: {fr['name']}", widths=[24, 76], size=19, label_col=True)


def design_per_fr(d: Doc, kind: str):
    meta = {"ad": ("AD", "Activity diagram", 150, 200), "sd": ("SD", "Sequence diagram", 150, 170),
            "cd": ("CD", "Collaboration diagram", 145, 120)}
    code, title, w, h = meta[kind]
    for fr in FRS:
        d.heading(3, f"{code}-{fr['id']}: {fr['name']}")
        if kind == "ad":
            steps = [s for s in fr["ad"] if isinstance(s, str)]
            checks = [s[1].rstrip("?").lower() for s in fr["ad"] if not isinstance(s, str)]
            txt = (f"The flow starts with “{steps[0].lower()}” and ends with “{steps[-1].lower()}”.")
            if checks:
                txt += " The decision points check " + "; ".join(f"“{c}”" for c in checks) + \
                       ", and each “no” branch ends the flow with the outcome shown on the right."
        elif kind == "sd":
            parts = ", ".join(fr["sd_parts"])
            txt = (f"The participants are {parts}. Solid arrows are calls and dashed arrows are replies, "
                   f"numbered in the order they happen ({len(fr['sd'])} messages).")
        else:
            txt = ("The same messages as the sequence diagram, drawn on the links between the objects. "
                   "Each label keeps its sequence number, and the arrow shows its direction.")
        d.paragraph(txt)
        d.figure(REPORT / "diagrams" / "fr" / f"{kind}_{fr['id']}.png", f"{title} {code}-{fr['id']}: {fr['name']}",
                 width_mm=w, max_h_mm=h)


def id_sync(d: Doc, _arg):
    rows = [["FR", "Use case", "Activity", "Sequence", "Collab.", "Requirement name"]]
    for fr in FRS:
        i = fr["id"]
        rows.append([f"FR-{i}", f"UC-{i}", f"AD-{i}", f"SD-{i}", f"CD-{i}", fr["name"]])
    d.table(rows, "ID synchronisation across requirements and design diagrams", widths=[9, 11, 11, 11, 14, 44], size=19)


DD_TABLES = ["users", "societies", "zones", "gates", "cameras", "device_keys", "detections", "visits", "gate_events",
             "visitor_passes", "society_memberships", "alerts", "watchlist", "cases", "case_links", "case_notes",
             "evidence", "reports", "complaints", "incidents", "sos_calls", "citizen_vehicles", "registry_vehicles", "audit_logs",
             "edge_sync_batches", "notifications", "system_settings"]


def data_dictionary(d: Doc, _arg):
    sys.path.insert(0, str(REPO / "services" / "api"))
    from ivvsp import models  # noqa: F401
    from ivvsp.db import Base
    tables = {t.name: t for t in Base.metadata.sorted_tables}
    for name in DD_TABLES:
        t = tables[name]
        rows = [["Column", "Data type", "Key", "Null", "Constraints / notes"]]
        for c in t.columns:
            typ = c.type
            tn = type(typ).__name__
            if tn == "String" and getattr(typ, "length", None):
                tn = f"VARCHAR({typ.length})"
            elif tn == "Enum":
                tn = f"ENUM ({getattr(typ, 'name', '')})"
            tn = tn.replace("Uuid", "UUID").replace("DateTime", "TIMESTAMPTZ").replace("Text", "TEXT") \
                .replace("Boolean", "BOOLEAN").replace("Integer", "INTEGER").replace("Float", "DOUBLE") \
                .replace("BigInteger", "BIGINT").replace("Date", "DATE")
            key = "PK" if c.primary_key else ("FK" if c.foreign_keys else "")
            notes = []
            for fk in c.foreign_keys:
                notes.append(f"→ {fk.column.table.name}.{fk.column.name}")
            if c.unique:
                notes.append("unique")
            if c.index:
                notes.append("indexed")
            if c.name.endswith("_enc"):
                notes.append("AES-256-GCM encrypted")
            if c.name.endswith("_index") and "cnic" in c.name or c.name == "phone_index":
                notes.append("keyed blind index (HMAC)")
            rows.append([c.name, tn, key, "Yes" if c.nullable and not c.primary_key else "No", ", ".join(notes)])
        d.heading(3, f"Table {name}")
        d.table(rows, f"Data dictionary: {name}", widths=[24, 22, 7, 7, 40], size=17)


def index(d: Doc, _arg):
    d.add(f'<w:p>{field("INDEX \\e \"\t\" \\c \"2\" \\z \"2057\"", "Right-click to update the index.")}</w:p>')


DIRECTIVES = {"index": index, "fr_tables": fr_tables, "uc_sections": uc_sections, "design": design_per_fr, "id_sync": id_sync,
              "data_dictionary": data_dictionary}


# ------------------------------------------------------------------------------------------------ markdown-ish parser
def parse(d: Doc, text: str, base: Path):
    blocks = re.split(r"\n\s*\n", text.strip())
    i = 0
    while i < len(blocks):
        b = blocks[i].strip("\n")
        i += 1
        if not b.strip() or b.startswith("<!--"):
            continue
        first = b.splitlines()[0]
        if first.startswith("# "):
            title = first[2:].strip()
            lines = b.splitlines()[1:]
            overview = " ".join(ln[1:].strip() for ln in lines if ln.startswith(">"))
            m = re.match(r"\[Appendix ([A-Z])\]\s*(.*)", title)
            d.chapter_start(m.group(2) if m else title, overview, m.group(1) if m else None)
            continue
        if first.startswith("### "):
            d.heading(3, first[4:].strip())
            rest = "\n".join(b.splitlines()[1:]).strip()
            if rest:
                blocks.insert(i, rest)
            continue
        if first.startswith("## "):
            d.heading(2, first[3:].strip())
            rest = "\n".join(b.splitlines()[1:]).strip()
            if rest:
                blocks.insert(i, rest)
            continue
        if first.startswith("@"):
            name, _, arg = first[1:].partition(" ")
            DIRECTIVES[name](d, arg.strip())
            continue
        if first.startswith("^ "):
            for ln in b.splitlines():
                d.add(para(runs(ln[2:].strip()), "RefEntry"))
            continue
        if first == "\\pagebreak":
            d.add(PAGE_BREAK)
            continue
        if first.startswith("Table:"):
            m = re.match(r"Table:\s*(.*?)\s*(\{w=([\d,.\s]+)\})?\s*$", first)
            cap, ws = m.group(1), m.group(3)
            rows = [[c.strip() for c in ln.strip().strip("|").split("|")] for ln in b.splitlines()[1:]
                    if ln.strip().startswith("|")]
            rows = [r for r in rows if not all(set(c) <= set("-: ") for c in r)]
            d.table(rows, cap, [float(v) for v in ws.split(",")] if ws else None)
            continue
        if first.startswith("!!["):
            m = re.match(r"!!\[(.*?)\]\((.*?)\)(\{h=(\d+)\})?", first)
            paths = [(base / p.strip()).resolve() for p in m.group(2).split("|")]
            d.figure_pair(paths, m.group(1), float(m.group(4)) if m.group(4) else 118)
            continue
        if first.startswith("!["):
            if first.rstrip().endswith("{land}"):
                m = re.match(r"!\[(.*?)\]\((.*?)\)", first)
                d.figure_landscape((base / m.group(2)).resolve(), m.group(1))
                continue
            m = re.match(r"!\[(.*?)\]\((.*?)\)(\{w=(\d+)(?:,h=(\d+))?\})?", first)
            d.figure((base / m.group(2)).resolve(), m.group(1), float(m.group(4)) if m.group(4) else None,
                     float(m.group(5)) if m.group(5) else 205)
            continue
        if first.startswith("$$"):
            d.equation(first.strip("$ ").strip())
            continue
        lines = b.splitlines()
        if all(re.match(r"^\s*[-*] ", ln) for ln in lines):
            d.bullets([re.sub(r"^\s*[-*] ", "", ln) for ln in lines])
            continue
        if all(re.match(r"^\s*\d+[.)] ", ln) for ln in lines):
            d.bullets([re.sub(r"^\s*\d+[.)] ", "", ln) for ln in lines], numbered=True)
            continue
        d.paragraph(" ".join(ln.strip() for ln in lines))


# ------------------------------------------------------------------------------------------------ package parts
NS = ('xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
      'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
      'xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing" '
      'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
      'xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture"')

TNR = '<w:rFonts w:ascii="Times New Roman" w:hAnsi="Times New Roman" w:eastAsia="Times New Roman" w:cs="Times New Roman"/>'


def styles_xml() -> str:
    def st(sid, name, ppr="", rpr="", based="Normal", typ="paragraph", extra=""):
        return (f'<w:style w:type="{typ}" w:styleId="{sid}"><w:name w:val="{name}"/>'
                f'{f"<w:basedOn w:val=\"{based}\"/>" if based else ""}<w:qFormat/>{extra}'
                f'<w:pPr>{ppr}</w:pPr><w:rPr>{rpr}</w:rPr></w:style>')
    single = '<w:spacing w:before="0" w:after="0" w:line="240" w:lineRule="auto"/>'
    return (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:styles {NS}>'
            f'<w:docDefaults><w:rPrDefault><w:rPr>{TNR}<w:sz w:val="24"/><w:szCs w:val="24"/><w:lang w:val="en-GB"/></w:rPr></w:rPrDefault>'
            f'<w:pPrDefault><w:pPr><w:spacing w:after="120" w:line="360" w:lineRule="auto"/></w:pPr></w:pPrDefault></w:docDefaults>'
            + st("Normal", "Normal", '<w:jc w:val="both"/>', "", based=None, extra="")
            + st("Heading1", "heading 1", '<w:keepNext/><w:spacing w:before="0" w:after="360" w:line="360" w:lineRule="auto"/><w:jc w:val="center"/><w:outlineLvl w:val="0"/>',
                 '<w:b/><w:bCs/><w:sz w:val="28"/><w:szCs w:val="28"/>', extra='<w:next w:val="Normal"/>')
            + st("Heading2", "heading 2", '<w:keepNext/><w:keepLines/><w:spacing w:before="240" w:after="120"/><w:jc w:val="left"/><w:outlineLvl w:val="1"/>',
                 '<w:b/><w:bCs/><w:sz w:val="24"/>', extra='<w:next w:val="Normal"/>')
            + st("Heading3", "heading 3", '<w:keepNext/><w:keepLines/><w:spacing w:before="200" w:after="100"/><w:jc w:val="left"/><w:outlineLvl w:val="2"/>',
                 '<w:b/><w:bCs/><w:i/><w:iCs/><w:sz w:val="24"/>', extra='<w:next w:val="Normal"/>')
            + st("Caption", "caption", '<w:spacing w:before="60" w:after="200" w:line="240" w:lineRule="auto"/><w:jc w:val="center"/>',
                 '<w:i/><w:iCs/><w:sz w:val="18"/><w:szCs w:val="18"/>')
            + st("Figure", "Figure", '<w:spacing w:before="120" w:after="0" w:line="240" w:lineRule="auto"/><w:jc w:val="center"/>')
            + st("TableText", "Table Text", single + '<w:jc w:val="left"/>', '<w:sz w:val="20"/>')
            + st("AfterTable", "After Table", '<w:spacing w:before="0" w:after="60" w:line="240" w:lineRule="auto"/>', '<w:sz w:val="12"/>')
            + st("ListPara", "List Paragraph", '<w:spacing w:after="60"/><w:ind w:left="567" w:hanging="283"/>')
            + st("Prelim", "Prelim Text", '<w:spacing w:after="160" w:line="276" w:lineRule="auto"/><w:jc w:val="both"/>')
            + st("PrelimHeading", "Prelim Heading", '<w:spacing w:before="0" w:after="240"/><w:jc w:val="center"/>',
                 '<w:b/><w:bCs/><w:sz w:val="28"/><w:u w:val="single"/>')
            + st("TitleMain", "Title Main", '<w:spacing w:before="1200" w:after="600" w:line="276" w:lineRule="auto"/><w:jc w:val="center"/>', '<w:b/><w:bCs/><w:sz w:val="32"/>')
            + st("TitleInfo", "Title Info", '<w:spacing w:before="0" w:after="200" w:line="276" w:lineRule="auto"/><w:jc w:val="center"/>', '<w:b/><w:bCs/><w:sz w:val="28"/>')
            + st("TitleDept", "Title Dept", '<w:spacing w:before="0" w:after="60" w:line="276" w:lineRule="auto"/><w:jc w:val="center"/>', '<w:b/><w:bCs/><w:sz w:val="36"/>')
            + st("SepSpace", "Separator Space", '<w:spacing w:before="3600" w:after="0"/>')
            + st("SepLabel", "Separator Label", '<w:spacing w:after="240"/><w:jc w:val="center"/>', '<w:b/><w:sz w:val="40"/><w:spacing w:val="40"/>')
            + st("SepTitle", "Separator Title", '<w:spacing w:after="480"/><w:jc w:val="center"/>', '<w:b/><w:sz w:val="32"/>')
            + st("SepOverview", "Separator Overview", '<w:pBdr><w:top w:val="single" w:sz="4" w:space="8" w:color="808080"/></w:pBdr><w:spacing w:after="120" w:line="300" w:lineRule="auto"/><w:ind w:left="567" w:right="567"/><w:jc w:val="both"/>', '<w:i/><w:iCs/>')
            + st("Equation", "Equation", '<w:tabs><w:tab w:val="center" w:pos="4252"/><w:tab w:val="right" w:pos="8504"/></w:tabs><w:spacing w:before="120" w:after="120"/><w:jc w:val="left"/>')
            + st("Header", "header", single + '<w:pBdr><w:bottom w:val="single" w:sz="4" w:space="3" w:color="808080"/></w:pBdr><w:jc w:val="center"/>', '<w:sz w:val="17"/><w:color w:val="404040"/>')
            + st("Footer", "footer", single + '<w:jc w:val="center"/>', '<w:sz w:val="20"/>')
            + st("TOCHeading", "TOC Heading", '<w:spacing w:before="0" w:after="240"/><w:jc w:val="center"/>', '<w:b/><w:bCs/><w:sz w:val="28"/><w:u w:val="single"/>')
            + st("TOC1", "toc 1", '<w:tabs><w:tab w:val="right" w:leader="dot" w:pos="8494"/></w:tabs><w:spacing w:before="80" w:after="0" w:line="240" w:lineRule="auto"/><w:jc w:val="left"/>', '<w:b/><w:sz w:val="22"/>')
            + st("TOC2", "toc 2", '<w:tabs><w:tab w:val="right" w:leader="dot" w:pos="8494"/></w:tabs><w:spacing w:before="0" w:after="0" w:line="240" w:lineRule="auto"/><w:ind w:left="240"/><w:jc w:val="left"/>', '<w:sz w:val="22"/>')
            + st("TOC3", "toc 3", '<w:tabs><w:tab w:val="right" w:leader="dot" w:pos="8494"/></w:tabs><w:spacing w:before="0" w:after="0" w:line="240" w:lineRule="auto"/><w:ind w:left="480"/><w:jc w:val="left"/>', '<w:sz w:val="22"/>')
            + st("TableofFigures", "table of figures", '<w:tabs><w:tab w:val="right" w:leader="dot" w:pos="8494"/></w:tabs><w:spacing w:before="0" w:after="0" w:line="240" w:lineRule="auto"/><w:jc w:val="left"/>', '<w:sz w:val="24"/>')
            + st("Index1", "index 1", single + '<w:ind w:left="240" w:hanging="240"/><w:jc w:val="left"/>', '<w:sz w:val="22"/>')
            + st("Index2", "index 2", single + '<w:ind w:left="600" w:hanging="240"/><w:jc w:val="left"/>', '<w:sz w:val="22"/>')
            + st("RefEntry", "Reference", '<w:spacing w:after="120" w:line="276" w:lineRule="auto"/><w:ind w:left="567" w:hanging="567"/><w:jc w:val="left"/>')
            + '<w:style w:type="table" w:styleId="ReportTable"><w:name w:val="Report Table"/><w:tblPr>'
              '<w:tblBorders><w:top w:val="single" w:sz="4" w:color="7F7F7F"/><w:left w:val="single" w:sz="4" w:color="7F7F7F"/>'
              '<w:bottom w:val="single" w:sz="4" w:color="7F7F7F"/><w:right w:val="single" w:sz="4" w:color="7F7F7F"/>'
              '<w:insideH w:val="single" w:sz="4" w:color="7F7F7F"/><w:insideV w:val="single" w:sz="4" w:color="7F7F7F"/></w:tblBorders>'
              '<w:tblCellMar><w:top w:w="40" w:type="dxa"/><w:left w:w="80" w:type="dxa"/><w:bottom w:w="40" w:type="dxa"/><w:right w:w="80" w:type="dxa"/></w:tblCellMar>'
              '</w:tblPr></w:style>'
            + '</w:styles>')


def numbering_xml(d: Doc) -> str:
    bullet = ('<w:abstractNum w:abstractNumId="0"><w:multiLevelType w:val="singleLevel"/><w:lvl w:ilvl="0"><w:start w:val="1"/>'
              '<w:numFmt w:val="bullet"/><w:lvlText w:val="•"/><w:lvlJc w:val="left"/><w:pPr><w:ind w:left="567" w:hanging="283"/></w:pPr>'
              '<w:rPr><w:rFonts w:ascii="Times New Roman" w:hAnsi="Times New Roman"/></w:rPr></w:lvl></w:abstractNum>')
    dec = ('<w:abstractNum w:abstractNumId="1"><w:multiLevelType w:val="singleLevel"/><w:lvl w:ilvl="0"><w:start w:val="1"/>'
           '<w:numFmt w:val="decimal"/><w:lvlText w:val="%1."/><w:lvlJc w:val="left"/><w:pPr><w:ind w:left="567" w:hanging="340"/></w:pPr></w:lvl></w:abstractNum>')
    nums = '<w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num>'
    for nid in d.numbered:
        nums += (f'<w:num w:numId="{nid}"><w:abstractNumId w:val="1"/>'
                 f'<w:lvlOverride w:ilvl="0"><w:startOverride w:val="1"/></w:lvlOverride></w:num>')
    return f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:numbering {NS}>{bullet}{dec}{nums}</w:numbering>'


def sect(header: bool, fmt: str, start: int | None, last=False, landscape=False) -> str:
    hdr = '<w:headerReference w:type="default" r:id="rIdHdr"/>' if header else '<w:headerReference w:type="default" r:id="rIdHdrBlank"/>'
    ftr = '<w:footerReference w:type="default" r:id="rIdFtr"/>' if header else '<w:footerReference w:type="default" r:id="rIdFtrBlank"/>'
    st = f' w:start="{start}"' if start else ""
    size = '<w:pgSz w:w="16838" w:h="11906" w:orient="landscape"/>' if landscape else '<w:pgSz w:w="11906" w:h="16838"/>'
    s = (f'<w:sectPr>{hdr}{ftr}<w:type w:val="nextPage"/>{size}'
         f'<w:pgMar w:top="1134" w:right="1134" w:bottom="1134" w:left="2268" w:header="567" w:footer="567" w:gutter="0"/>'
         f'<w:pgNumType w:fmt="{fmt}"{st}/></w:sectPr>')
    return s if last else f"<w:p><w:pPr>{s}</w:pPr></w:p>"


def write_docx(d: Doc, prelim: list[str], title_page: list[str]):
    body = ("".join(title_page) + sect(False, "lowerRoman", 1)
            + "".join(prelim) + sect(True, "lowerRoman", None)
            + "".join(d.body) + sect(True, "decimal", None if d.breaks else 1, last=True))
    document = f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document {NS}><w:body>{body}</w:body></w:document>'
    hdr = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:hdr {NS}>'
           f'{para(run(HEADER), "Header")}</w:hdr>')
    hdr_blank = f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:hdr {NS}><w:p/></w:hdr>'
    ftr = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:ftr {NS}>'
           f'{para(field("PAGE", "1"), "Footer")}</w:ftr>')
    ftr_blank = f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:ftr {NS}><w:p/></w:ftr>'
    rels = ['<Relationship Id="rIdStyles" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>',
            '<Relationship Id="rIdNum" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/numbering" Target="numbering.xml"/>',
            '<Relationship Id="rIdSettings" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/settings" Target="settings.xml"/>',
            '<Relationship Id="rIdHdr" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/header" Target="header1.xml"/>',
            '<Relationship Id="rIdHdrBlank" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/header" Target="header2.xml"/>',
            '<Relationship Id="rIdFtr" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/footer" Target="footer1.xml"/>',
            '<Relationship Id="rIdFtrBlank" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/footer" Target="footer2.xml"/>']
    for rid, p in d.images:
        rels.append(f'<Relationship Id="{rid}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="media/{rid}.png"/>')
    ct = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
          '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>'
          '<Default Extension="png" ContentType="image/png"/>'
          '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
          '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>'
          '<Override PartName="/word/numbering.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.numbering+xml"/>'
          '<Override PartName="/word/settings.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.settings+xml"/>'
          '<Override PartName="/word/header1.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.header+xml"/>'
          '<Override PartName="/word/header2.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.header+xml"/>'
          '<Override PartName="/word/footer1.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.footer+xml"/>'
          '<Override PartName="/word/footer2.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.footer+xml"/>'
          '<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>'
          '</Types>')
    settings = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:settings {NS}>'
                '<w:defaultTabStop w:val="720"/><w:characterSpacingControl w:val="doNotCompress"/>'
                '<w:compat><w:compatSetting w:name="compatibilityMode" w:uri="http://schemas.microsoft.com/office/word" w:val="15"/></w:compat>'
                '</w:settings>')
    core = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
            'xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">'
            f'<dc:title>{x(PROJECT)}</dc:title><dc:creator>Abdullah Saleem, Areebah Mushtaq, Muhammad Faizan</dc:creator></cp:coreProperties>')
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", ct)
        z.writestr("_rels/.rels", '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
                   '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/></Relationships>')
        z.writestr("word/_rels/document.xml.rels", '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   + "".join(rels) + "</Relationships>")
        z.writestr("word/document.xml", document)
        z.writestr("word/styles.xml", styles_xml())
        z.writestr("word/numbering.xml", numbering_xml(d))
        z.writestr("word/settings.xml", settings)
        z.writestr("word/header1.xml", hdr)
        z.writestr("word/header2.xml", hdr_blank)
        z.writestr("word/footer1.xml", ftr)
        z.writestr("word/footer2.xml", ftr_blank)
        z.writestr("docProps/core.xml", core)
        for rid, p in d.images:
            z.write(p, f"word/media/{rid}.png")


# ------------------------------------------------------------------------------------------------ preliminary pages
def prelim_pages(d: Doc, src: str, base: Path) -> tuple[list[str], list[str]]:
    """front.md: '=== Name' starts a page. Pages named Title, TOC, LOF, LOT are special."""
    pages = re.split(r"^=== ", src.strip(), flags=re.M)[1:]
    title, prelim = [], []
    for pg in pages:
        name, _, body = pg.partition("\n")
        name = name.strip()
        body = body.strip()
        if name == "Title":
            lines = [ln for ln in body.splitlines()]
            out = []
            for ln in lines:
                if not ln.strip():
                    continue
                kind, _, txt = ln.partition(":")
                txt = txt.strip()
                if kind == "logo":
                    out.append(para(d.image_xml((base / txt).resolve(), 75), "Figure", extra_ppr='<w:spacing w:after="600"/>'))
                else:
                    first_dept = kind == "dept" and not any("TitleDept" in o for o in out)
                    out.append(para(run(txt), {"title": "TitleMain", "info": "TitleInfo", "dept": "TitleDept"}[kind],
                                    extra_ppr='<w:spacing w:before="1400"/>' if first_dept else ""))
            title = out
            continue
        if prelim:
            prelim.append(PAGE_BREAK)
        if name == "TOC":
            prelim.append(para(run("Table of Contents"), "TOCHeading"))
            prelim.append(f'<w:p>{field("TOC \\o \"1-3\" \\h \\z \\u", "Right-click to update the table of contents.")}</w:p>')
            continue
        if name in ("LOF", "LOT"):
            cap = "Figure" if name == "LOF" else "Table"
            prelim.append(para(run("List of Figures" if name == "LOF" else "List of Tables"), "TOCHeading"))
            prelim.append(f'<w:p>{field(f"TOC \\h \\z \\c \"{cap}\"", "Right-click to update.")}</w:p>')
            continue
        prelim.append(para(run(name), "PrelimHeading"))
        for blk in re.split(r"\n\s*\n", body):
            lines = blk.splitlines()
            if blk.startswith("Table:"):
                sub = Doc()
                sub.tab = 0
                rows = [[c.strip() for c in ln.strip().strip("|").split("|")] for ln in lines[1:] if ln.strip().startswith("|")]
                rows = [r for r in rows if not all(set(c) <= set("-: ") for c in r)]
                sub.table(rows, None, [30, 70])
                prelim.extend(sub.body)
            elif all(ln.startswith("- ") for ln in lines):
                for ln in lines:
                    prelim.append(para(runs(ln[2:]), "Prelim", extra_ppr='<w:numPr><w:ilvl w:val="0"/><w:numId w:val="1"/></w:numPr><w:ind w:left="567" w:hanging="283"/>'))
            else:
                for ln in lines:
                    jc = "right" if ln.startswith(">>") else None
                    prelim.append(para(runs(ln.lstrip("> ")), "Prelim", jc))
    return title, prelim


def result_vars() -> dict:
    """Numbers taken from docs/report/results at build time (coverage and the JUnit runs)."""
    import json
    import xml.etree.ElementTree as ET
    res = REPORT / "results"
    cov = json.loads((res / "coverage_api.json").read_text())
    t = cov["totals"]
    v = {"STMT": f"{100 * t['covered_lines'] / t['num_statements']:.1f}",
         "BRANCH": f"{100 * t['covered_branches'] / t['num_branches']:.1f}", "NBRANCH": f"{t['num_branches']:,}"}
    rows = ["| Module | Statements | Covered | Branches | Combined |"]
    for name, f in sorted(cov["files"].items()):
        s_ = f["summary"]
        short = name.replace("\\", "/").replace("ivvsp/", "")
        if s_["num_statements"] < 40:
            continue
        rows.append(f"| {short} | {s_['num_statements']} | {100 * s_['covered_lines'] / s_['num_statements']:.0f}% | "
                    f"{s_['num_branches']} | {s_['percent_covered']:.0f}% |")
    rows.append(f"| **Total (all modules)** | **{t['num_statements']:,}** | **{v['STMT']}%** | **{t['num_branches']}** | "
                f"**{t['percent_covered']:.0f}%** |")
    v["COVTABLE"] = "\n".join(rows)
    suites = [("junit_api.xml", "API integration and black-box design", "Back end: all routers, rules, gates, security, retention"),
              ("junit_vision.xml", "Vision units", "Plate reading, vehicle details, lanes, edge queue, camera programs"),
              ("junit_model2.xml", "Behaviour model (Model 2)", "Wrong-way, stopping, braking and collision rules, geometry")]
    total = 0
    rr = []
    for f, name, scope in suites:
        root = ET.parse(res / f).getroot()
        ts = root if root.tag == "testsuite" else root.find("testsuite")
        n, fail = int(ts.get("tests")), int(ts.get("failures")) + int(ts.get("errors"))
        total += n
        rr.append(f"| {name} | {scope} | {n} | {fail} | {float(ts.get('time')):.1f} |")
    v["REGROWS"] = "\n".join(rr)
    v["TOTAL"] = str(total)
    return v


def main():
    d = Doc()
    terms = (REPORT / "final" / "src" / "index_terms.txt")
    if terms.exists():
        for ln in terms.read_text(encoding="utf-8").splitlines():
            if ln.strip() and not ln.startswith("#"):
                term, _, entry = ln.partition("=")
                d.index_terms[term.strip()] = (entry or term).strip()
    rv = result_vars()
    fill = lambda t: re.sub(r"<<(\w+)>>", lambda m: rv[m.group(1)], t)  # noqa: E731
    title, prelim = prelim_pages(d, fill((SRC / "front.md").read_text(encoding="utf-8")), SRC)
    for f in sorted(SRC.glob("ch*.md")) + sorted(SRC.glob("app*.md")):
        parse(d, fill(f.read_text(encoding="utf-8")), SRC)
    write_docx(d, prelim, title)
    print(f"wrote {OUT}  figures={d.fig} tables={d.tab} images={len(d.images)}")


if __name__ == "__main__":
    main()
