#!/usr/bin/env python3
"""Build a .docx in the shared SOP/Policy template format.

Usage:
  build_from_template.py --template <dotm> --meta meta.json --source <docx|md|txt> --out <docx>

meta.json keys (see SKILL.md). Every value may be empty; an empty value clears
the template's sample text (author, version, date ...) instead of keeping it.
  title, institutes (required key, list of GMI/IMBA/IMP, may be empty),
  version, date (YYYY-MM-DD, shown as "01. March 2025" like the template's
  date field; other text is shown as given), author, last_modified_by,
  version_history [[version, date, author], ...], review_history [[...]],
  valid_since, signature_labels [left, right]

Implements "Method" in SKILL.md. Steps are numbered like there.
"""
import argparse
import copy
import datetime
import json
import re
import sys
import zipfile

try:
    from lxml import etree
except ImportError:
    sys.exit("lxml is missing. Install it with: python3 -m pip install lxml (or in a venv)")

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PR = "http://schemas.openxmlformats.org/package/2006/relationships"
CT = "http://schemas.openxmlformats.org/package/2006/content-types"
NS = {
    "w": W, "r": R, "pr": PR, "ct": CT,
    "w14": "http://schemas.microsoft.com/office/word/2010/wordml",
    "wp": "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing",
    "cp": "http://schemas.openxmlformats.org/package/2006/metadata/core-properties",
    "dc": "http://purl.org/dc/elements/1.1/",
    "dcterms": "http://purl.org/dc/terms/",
    "ep": "http://schemas.openxmlformats.org/officeDocument/2006/extended-properties",
    "vt": "http://schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes",
}
INSTITUTES = ["GMI", "IMBA", "IMP"]
TEXT_WIDTH = 9072  # dxa, page width 11906 minus 2 x 1417 margin
REL_NUMBERING = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/numbering"
REL_FOOTER = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/footer"
REL_LINK = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink"
CT_NUMBERING = "application/vnd.openxmlformats-officedocument.wordprocessingml.numbering+xml"
CT_FOOTER = "application/vnd.openxmlformats-officedocument.wordprocessingml.footer+xml"
CT_DOCX_MAIN = "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"
# Footer line of the body section (step 3); the template values are checked before replacing.
FOOTER_TEMPLATE = ("8712835", "686.05pt")
FOOTER_BODY = ("8343900", "657.00pt")


def q(tag):
    p, t = tag.split(":")
    return "{%s}%s" % (NS[p], t)


def wval(el, attr="w:val"):
    return None if el is None else el.get(q(attr))


def parse(data):
    return etree.fromstring(data)


def dump(el):
    return etree.tostring(el, xml_declaration=True, encoding="UTF-8", standalone=True)


def fmt_date(s):
    if s and re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
        return datetime.date.fromisoformat(s).strftime("%d. %B %Y")  # template: dd. MMMM yyyy
    return s or ""


def para_text(p):
    return "".join(t.text or "" for t in p.iter(q("w:t")))


def run(text, rpr=None):
    r = etree.Element(q("w:r"))
    if rpr is not None:
        r.append(copy.deepcopy(rpr))
    t = etree.SubElement(r, q("w:t"))
    t.text = text
    t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
    return r


def set_sdt_text(sdt, text):
    """Content control: text in the first run, other runs deleted."""
    runs = list(sdt.find(q("w:sdtContent")).iter(q("w:r")))
    for r in runs[1:]:
        r.getparent().remove(r)
    for t in runs[0].findall(q("w:t")):
        runs[0].remove(t)
    t = etree.SubElement(runs[0], q("w:t"))
    t.text = text
    t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
    # placeholder flag would show the text greyed out
    ph = sdt.find("w:sdtPr/w:showingPlcHdr", NS)
    if ph is not None:
        ph.getparent().remove(ph)


def sdts(root, alias=None, tag=None):
    out = []
    for s in root.iter(q("w:sdt")):
        if alias is not None and wval(s.find("w:sdtPr/w:alias", NS)) != alias:
            continue
        if tag is not None and wval(s.find("w:sdtPr/w:tag", NS)) != tag:
            continue
        out.append(s)
    return out


def one(items, what):
    if len(items) != 1:
        sys.exit("Template changed: expected one %s, found %d. Run inspect_template.py." % (what, len(items)))
    return items[0]


# ---------------------------------------------------------------- package

class Package:
    def __init__(self, path):
        with zipfile.ZipFile(path) as z:
            self.parts = {n: z.read(n) for n in z.namelist() if not n.endswith("/")}

    def xml(self, name):
        return parse(self.parts[name])

    def put(self, name, root):
        self.parts[name] = dump(root)

    def save(self, path):
        names = ["[Content_Types].xml"] + sorted(n for n in self.parts if n != "[Content_Types].xml")
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:  # no folder entries
            for n in names:
                z.writestr(n, self.parts[n])


def add_rel(rels, rtype, target, external=False):
    ids = {r.get("Id") for r in rels}
    n = 1
    while "rId%d" % n in ids:
        n += 1
    el = etree.SubElement(rels, q("pr:Relationship"), Id="rId%d" % n, Type=rtype, Target=target)
    if external:
        el.set("TargetMode", "External")
    return el.get("Id")


def add_override(ct, part, ctype):
    etree.SubElement(ct, q("ct:Override"), PartName=part, ContentType=ctype)


# ---------------------------------------------------------------- step 1

def dotm_to_docx(pkg, ct, rels):
    for n in ("word/vbaProject.bin", "word/vbaData.xml", "word/_rels/vbaProject.bin.rels"):
        pkg.parts.pop(n, None)
    for r in list(rels):
        if r.get("Type").endswith("/vbaProject"):
            rels.remove(r)
    for el in list(ct):
        if el.get("Extension") == "bin" or el.get("PartName") == "/word/vbaData.xml":
            ct.remove(el)
        elif el.get("PartName") == "/word/document.xml":
            el.set("ContentType", CT_DOCX_MAIN)


# ---------------------------------------------------------------- step 2

def fill_table(tbl, rows):
    trs = tbl.findall("w:tr", NS)
    while len(trs) - 1 < len(rows):  # more rows than the template has
        new = copy.deepcopy(trs[-1])
        for el in new.iter():  # ids must stay unique
            for a in (q("w14:paraId"), q("w14:textId")):
                el.attrib.pop(a, None)
        trs[-1].addnext(new)
        trs.append(new)
    for tr, values in zip(trs[1:], rows):
        for tc, value in zip(tr.findall("w:tc", NS), values):
            p = tc.find("w:p", NS)
            for r in p.findall("w:r", NS):
                p.remove(r)
            p.append(run(fmt_date(str(value)), p.find("w:pPr/w:rPr", NS)))


def fill_cover(body, meta):
    one(sdts(body, alias="Title"), "Title control")
    set_sdt_text(sdts(body, alias="Title")[0], meta.get("title", ""))
    set_sdt_text(one(sdts(body, alias="Author"), "Author control"), meta.get("author", ""))
    set_sdt_text(one(sdts(body, alias="Version number"), "Version control"), meta.get("version", ""))

    for inst in INSTITUTES:
        box = one(sdts(body, tag=inst), inst + " checkbox")
        if inst in meta["institutes"]:
            box.find("w:sdtPr/w14:checkbox/w14:checked", NS).set(q("w14:val"), "1")
            r = box.find("w:sdtContent/w:r", NS)
            fonts = r.find("w:rPr/w:rFonts", NS)
            for a in list(fonts.attrib):
                del fonts.attrib[a]
            fonts.set(q("w:ascii"), "Wingdings 2")
            fonts.set(q("w:hAnsi"), "Wingdings 2")
            r.find("w:t", NS).text = "R"  # checkedState 0052

    tables = body.findall("w:tbl", NS)
    if len(tables) != 2:
        sys.exit("Template changed: expected 2 cover tables, found %d" % len(tables))
    fill_table(tables[0], meta.get("version_history", []))
    fill_table(tables[1], meta.get("review_history", []))

    for p in body.findall("w:p", NS):
        text = para_text(p)
        ts = list(p.iter(q("w:t")))
        if text.startswith("Date:"):
            one([t for t in ts if t.text == "DD. Month YYYY"], "cover date").text = fmt_date(meta.get("date"))
        elif "valid since:" in text and meta.get("valid_since"):
            one([t for t in ts if t.text.startswith("____")], "valid-since line").text = fmt_date(meta["valid_since"])
        elif text.startswith("Signature Author") and meta.get("signature_labels"):
            left, right = meta["signature_labels"]
            # template: "Signature Author", tabs, "Signature " + "Supervisor" in two runs
            ts[0].text = left
            ts[1].text = right
            for t in ts[2:]:
                t.getparent().remove(t)


def fill_header(hdr, meta):
    set_sdt_text(one(sdts(hdr, alias="Title"), "header Title"), meta.get("title", ""))
    set_sdt_text(one(sdts(hdr, alias="Comments"), "header Version"), meta.get("version", ""))
    set_sdt_text(one(sdts(hdr, alias="Author"), "header Author"), meta.get("author", ""))
    chosen = [i for i in INSTITUTES if i in meta["institutes"]]
    if chosen:
        set_sdt_text(one(sdts(hdr, tag="ApplicableForHeader"), "ApplicableForHeader"), " / ".join(chosen))
    # CREATEDATE field -> plain text date
    for p in hdr.iter(q("w:p")):
        if "CREATEDATE" not in "".join(i.text or "" for i in p.iter(q("w:instrText"))):
            continue
        runs = p.findall("w:r", NS)
        begin = next(i for i, r in enumerate(runs) if r.find("w:fldChar", NS) is not None)
        for r in runs[begin:]:
            p.remove(r)
        p.append(run(fmt_date(meta.get("date")), runs[0].find("w:rPr", NS)))


def fill_props(pkg, meta):
    core = pkg.xml("docProps/core.xml")
    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    created = meta["date"] + "T00:00:00Z" if re.fullmatch(r"\d{4}-\d{2}-\d{2}", meta.get("date") or "") else now
    values = {
        "dc:title": meta.get("title", ""), "dc:creator": meta.get("author", ""),
        "dc:description": meta.get("version", ""),
        "cp:lastModifiedBy": meta.get("last_modified_by", meta.get("author", "")),
        "cp:revision": "1", "dcterms:created": created, "dcterms:modified": now,
    }
    for tag, value in values.items():
        el = core.find(tag, NS)
        if el is None:
            el = etree.SubElement(core, q(tag))
        el.text = value
    pkg.put("docProps/core.xml", core)

    app = pkg.xml("docProps/app.xml")
    for el in app.iterfind("ep:TitlesOfParts//vt:lpstr", NS):
        el.text = meta.get("title", "")
    pkg.put("docProps/app.xml", app)


# ---------------------------------------------------------------- step 3

def body_section(pkg, doc, rels, ct):
    body = doc.find("w:body", NS)
    final = body.find("w:sectPr", NS)
    last = body.findall("w:p", NS)[-1]
    if last.find(".//w:br[@w:type='page']", NS) is None:
        sys.exit("Template changed: last paragraph is not the page break")
    brk = etree.Element(q("w:p"))
    etree.SubElement(brk, q("w:pPr")).append(copy.deepcopy(final))
    last.addprevious(brk)
    body.remove(last)

    mar = final.find("w:pgMar", NS)
    mar.set(q("w:top"), "2500")
    mar.set(q("w:bottom"), "1400")

    xml = pkg.parts["word/footer2.xml"].decode("utf-8")
    for old in FOOTER_TEMPLATE:
        if old not in xml:
            sys.exit("Template changed: footer2.xml lacks %s; re-check the footer numbers in SKILL.md step 3" % old)
    xml = xml.replace(">%s<" % FOOTER_TEMPLATE[0], ">%s<" % FOOTER_BODY[0]).replace(FOOTER_TEMPLATE[1], FOOTER_BODY[1])
    footer = parse(xml.encode("utf-8"))
    used = {int(v) for v in re.findall(rb'w:id w:val="(-?\d+)"', b"".join(pkg.parts.values()))}
    fresh = max(used | {0}) + 1
    for el in footer.iter(q("w:id")):
        el.set(q("w:val"), str(fresh))
        fresh += 1
    for el in footer.iter(q("wp:docPr")):
        el.set("id", str(fresh))
        fresh += 1
    for el in footer.iter():
        for a in (q("w14:paraId"), q("w14:textId")):
            el.attrib.pop(a, None)
    pkg.put("word/footer4.xml", footer)
    rid = add_rel(rels, REL_FOOTER, "footer4.xml")
    add_override(ct, "/word/footer4.xml", CT_FOOTER)
    for ref in final.findall("w:footerReference", NS):
        if ref.get(q("w:type")) == "default":
            ref.set(q("r:id"), rid)


# ---------------------------------------------------------------- step 4/5 helpers

KEEP_RPR = {q("w:b"), q("w:bCs"), q("w:i"), q("w:iCs"), q("w:u"), q("w:vertAlign")}
DROP_PPR = {q("w:jc"), q("w:spacing"), q("w:autoSpaceDE"), q("w:autoSpaceDN"), q("w:widowControl"),
            q("w:rPr"), q("w:sectPr")}


def clean_rpr(r, hyperlink=False):
    rpr = r.find("w:rPr", NS)
    if rpr is not None:
        for c in list(rpr):
            if c.tag not in KEEP_RPR or (c.tag == q("w:vertAlign") and wval(c) != "superscript"):
                rpr.remove(c)
    if hyperlink:
        if rpr is None:
            rpr = etree.Element(q("w:rPr"))
            r.insert(0, rpr)
        rpr.insert(0, etree.Element(q("w:rStyle"), {q("w:val"): "Hyperlink"}))
    if rpr is not None and len(rpr) == 0:
        r.remove(rpr)


def split_runs(p):
    """One run per child (w:t, w:br, w:tab ...), so breaks can be split safely."""
    for r in list(p.iter(q("w:r"))):
        rpr = r.find("w:rPr", NS)
        kids = [c for c in r if c.tag != q("w:rPr")]
        for c in kids[1:]:
            new = etree.Element(q("w:r"))
            if rpr is not None:
                new.append(copy.deepcopy(rpr))
            new.append(c)
            r.addnext(new)
            r = new


def split_at_breaks(p):
    """Paragraph with line breaks -> one paragraph per line (same pPr)."""
    parts, current = [], []
    for c in list(p):
        if c.tag == q("w:pPr"):
            continue
        br = c.find("w:br", NS) if c.tag == q("w:r") else None
        if br is not None and br.get(q("w:type")) in (None, "textWrapping"):
            parts.append(current)
            current = []
        else:
            current.append(c)
    parts.append(current)
    if len(parts) == 1:
        return [p]
    ppr = p.find("w:pPr", NS)
    out = []
    for kids in parts:
        np_ = etree.Element(q("w:p"))
        if ppr is not None:
            np_.append(copy.deepcopy(ppr))
        np_.extend(kids)
        out.append(np_)
    return out


def strip_bullet_char(p):
    """Remove a leading literal bullet (and the blanks after it). True if one was there."""
    if not para_text(p).lstrip().startswith("•"):
        return False
    found = False
    for el in list(p.iter(q("w:t"), q("w:tab"))):  # leading blanks/tabs, the bullet, blanks/tabs after it
        if el.tag == q("w:tab"):
            el.getparent().remove(el)
            continue
        text = (el.text or "").lstrip(" \t\u00a0")
        if not found and text.startswith("•"):
            found, text = True, text[1:].lstrip(" \t\u00a0")
        el.text = text
        if text:
            break
    return True


PPR_ORDER = [q("w:" + t) for t in (
    "pStyle keepNext keepLines pageBreakBefore framePr widowControl numPr suppressLineNumbers pBdr shd "
    "tabs suppressAutoHyphens kinsoku wordWrap overflowPunct topLinePunct autoSpaceDE autoSpaceDN bidi "
    "adjustRightInd snapToGrid spacing ind contextualSpacing mirrorIndents suppressOverlap jc textDirection "
    "textAlignment textboxTightWrap outlineLvl divId cnfStyle rPr sectPr pPrChange").split()]


def put_ppr(ppr, el):
    """Replace/insert a pPr child at its schema position (Word rejects a wrong order)."""
    old = ppr.find(el.tag)
    if old is not None:
        ppr.remove(old)
    rank = PPR_ORDER.index(el.tag)
    pos = sum(1 for c in ppr if c.tag in PPR_ORDER and PPR_ORDER.index(c.tag) < rank)
    ppr.insert(pos, el)


def set_ppr(p, *, num=None, ind=None, after=None, before=None, keep_next=False):
    ppr = p.find("w:pPr", NS)
    if ppr is None:
        ppr = etree.Element(q("w:pPr"))
        p.insert(0, ppr)
    if keep_next:
        put_ppr(ppr, etree.Element(q("w:keepNext")))
    if num is not None:
        el = etree.Element(q("w:numPr"))
        etree.SubElement(el, q("w:ilvl"), {q("w:val"): str(num[1])})
        etree.SubElement(el, q("w:numId"), {q("w:val"): str(num[0])})
        put_ppr(ppr, el)
    if after is not None or before is not None:
        el = etree.Element(q("w:spacing"))
        if before:
            el.set(q("w:before"), str(before))
        el.set(q("w:after"), str(after or 0))
        put_ppr(ppr, el)
    if ind is not None:
        put_ppr(ppr, etree.Element(q("w:ind"), {q("w:" + k): str(v) for k, v in ind.items()}))
    return ppr


def is_bold_only(p):
    runs = [r for r in p.iter(q("w:r")) if "".join(t.text or "" for t in r.iter(q("w:t"))).strip()]
    return bool(runs) and all(r.find("w:rPr/w:b", NS) is not None and wval(r.find("w:rPr/w:b", NS)) not in ("0", "false")
                              for r in runs)


def make_bold(p):
    for r in p.iter(q("w:r")):
        rpr = r.find("w:rPr", NS)
        if rpr is None:
            rpr = etree.Element(q("w:rPr"))
            r.insert(0, rpr)
        if rpr.find("w:b", NS) is None:
            pos = 1 if rpr.find("w:rStyle", NS) is not None else 0
            rpr.insert(pos, etree.Element(q("w:b")))


def rebuild_table(tbl):
    grid = [int(wval(g, "w:w") or 0) for g in tbl.findall("w:tblGrid/w:gridCol", NS)]
    scale = TEXT_WIDTH / (sum(grid) or TEXT_WIDTH)
    old = tbl.find("w:tblPr", NS)
    if old is not None:
        tbl.remove(old)
    pr = etree.Element(q("w:tblPr"))
    etree.SubElement(pr, q("w:tblStyle"), {q("w:val"): "ListTable4-Accent1"})
    etree.SubElement(pr, q("w:tblW"), {q("w:w"): str(TEXT_WIDTH), q("w:type"): "dxa"})
    etree.SubElement(pr, q("w:tblLook"), {q("w:val"): "04A0", q("w:firstRow"): "1", q("w:lastRow"): "0",
                                          q("w:firstColumn"): "1", q("w:lastColumn"): "0",
                                          q("w:noHBand"): "0", q("w:noVBand"): "1"})
    tbl.insert(0, pr)
    for g in tbl.findall("w:tblGrid/w:gridCol", NS):
        g.set(q("w:w"), str(round(int(wval(g, "w:w") or 0) * scale)))
    for i, tr in enumerate(tbl.findall("w:tr", NS)):
        for old in tr.findall("w:trPr", NS) + tr.findall("w:tblPrEx", NS):
            tr.remove(old)
        trpr = etree.Element(q("w:trPr"))
        etree.SubElement(trpr, q("w:cantSplit"))
        if i == 0:
            etree.SubElement(trpr, q("w:tblHeader"))
        tr.insert(0, trpr)
        for tc in tr.findall("w:tc", NS):
            tcpr = tc.find("w:tcPr", NS)
            if tcpr is None:
                continue
            for c in list(tcpr):
                if c.tag == q("w:tcW"):
                    c.set(q("w:w"), str(round(int(wval(c, "w:w") or 0) * scale)))
                    c.set(q("w:type"), "dxa")
                elif c.tag not in (q("w:gridSpan"), q("w:vMerge"), q("w:vAlign")):
                    tcpr.remove(c)


# ---------------------------------------------------------------- numbering / styles

BULLET_LEVELS = ["•", "o", "▪"]


def bullet_abstract(aid):
    a = etree.Element(q("w:abstractNum"), {q("w:abstractNumId"): str(aid)})
    etree.SubElement(a, q("w:multiLevelType"), {q("w:val"): "hybridMultilevel"})
    for lvl, ch in enumerate(BULLET_LEVELS):
        l = etree.SubElement(a, q("w:lvl"), {q("w:ilvl"): str(lvl)})
        etree.SubElement(l, q("w:start"), {q("w:val"): "1"})
        etree.SubElement(l, q("w:numFmt"), {q("w:val"): "bullet"})
        etree.SubElement(l, q("w:lvlText"), {q("w:val"): ch})
        etree.SubElement(l, q("w:lvlJc"), {q("w:val"): "left"})
        ppr = etree.SubElement(l, q("w:pPr"))
        etree.SubElement(ppr, q("w:ind"), {q("w:left"): str(720 + 360 * lvl), q("w:hanging"): "360"})
        if ch == "•":
            rpr = etree.SubElement(l, q("w:rPr"))
            etree.SubElement(rpr, q("w:rFonts"), {q("w:ascii"): "Symbol", q("w:hAnsi"): "Symbol", q("w:hint"): "default"})
            l.find("w:lvlText", NS).set(q("w:val"), "")
    return a


def add_num(numbering, abstract):
    """Add an abstractNum (before the first w:num) and a w:num (after the last one), as the schema wants; returns numId."""
    aid = max([int(wval(a, "w:abstractNumId")) for a in numbering.findall("w:abstractNum", NS)] + [-1]) + 1
    abstract.set(q("w:abstractNumId"), str(aid))
    nums = numbering.findall("w:num", NS)
    if nums:
        nums[0].addprevious(abstract)
    else:
        numbering.append(abstract)
    nid = max([int(wval(n, "w:numId")) for n in nums] + [0]) + 1
    n = etree.Element(q("w:num"), {q("w:numId"): str(nid)})
    if nums:
        nums[-1].addnext(n)  # before a trailing w:numIdMacAtCleanup
    else:
        numbering.append(n)
    etree.SubElement(n, q("w:abstractNumId"), {q("w:val"): str(aid)})
    return nid


def add_body_styles(styles):
    have = {s.get(q("w:styleId")) for s in styles.findall("w:style", NS)}
    if "ListParagraph" not in have:
        styles.append(parse(
            ('<w:style xmlns:w="%s" w:type="paragraph" w:styleId="ListParagraph"><w:name w:val="List Paragraph"/>'
             '<w:basedOn w:val="Normal"/><w:uiPriority w:val="34"/><w:qFormat/>'
             '<w:pPr><w:ind w:left="720"/></w:pPr></w:style>' % W).encode()))
    if "Hyperlink" not in have:
        styles.append(parse(
            ('<w:style xmlns:w="%s" w:type="character" w:styleId="Hyperlink"><w:name w:val="Hyperlink"/>'
             '<w:basedOn w:val="DefaultParagraphFont"/><w:uiPriority w:val="99"/><w:unhideWhenUsed/>'
             '<w:rPr><w:color w:val="0563C1" w:themeColor="hyperlink"/><w:u w:val="single"/></w:rPr></w:style>' % W).encode()))
    return have | {"ListParagraph", "Hyperlink"}


class SourceStyles:
    """Indent and numbering a paragraph gets from its (source) style chain."""

    def __init__(self, styles):
        self.by_id = {s.get(q("w:styleId")): s for s in styles.findall("w:style", NS)} if styles is not None else {}
        self.default = next((s.get(q("w:styleId")) for s in self.by_id.values()
                             if s.get(q("w:type")) == "paragraph" and s.get(q("w:default")) == "1"), "Normal")

    def lookup(self, style_id, path):
        seen = set()
        while style_id and style_id not in seen and style_id in self.by_id:
            seen.add(style_id)
            el = self.by_id[style_id].find(path, NS)
            if el is not None:
                return el
            style_id = wval(self.by_id[style_id].find("w:basedOn", NS))
        return None


# ---------------------------------------------------------------- step 4: docx source

def body_from_docx(src_path, pkg, rels, ct, template_styles):
    with zipfile.ZipFile(src_path) as z:
        sp = {n: z.read(n) for n in z.namelist()}
    sdoc = parse(sp["word/document.xml"])
    srels = {r.get("Id"): r for r in parse(sp["word/_rels/document.xml.rels"])} if "word/_rels/document.xml.rels" in sp else {}
    sstyles = SourceStyles(parse(sp["word/styles.xml"]) if "word/styles.xml" in sp else None)

    if "word/numbering.xml" in sp:
        numbering = parse(sp["word/numbering.xml"])  # as-is: list numbers / cross references stay identical
    else:
        numbering = parse(('<w:numbering xmlns:w="%s"/>' % W).encode())
    bullet_id = add_num(numbering, bullet_abstract(0))

    def num_format(num_id, ilvl):
        for n in numbering.findall("w:num", NS):
            if wval(n, "w:numId") == str(num_id):
                aid = wval(n.find("w:abstractNumId", NS))
                for a in numbering.findall("w:abstractNum", NS):
                    if wval(a, "w:abstractNumId") == aid:
                        lvl = a.find("w:lvl[@w:ilvl='%s']" % ilvl, NS)
                        return wval(lvl.find("w:numFmt", NS)) if lvl is not None else None
        return None

    blocks = []
    for c in sdoc.find("w:body", NS):
        if c.tag == q("w:sdt"):  # content control around body text: keep the content
            c = c.find("w:sdtContent", NS)
        blocks.extend(x for x in ([c] if c.tag != q("w:sdtContent") else c) if x.tag in (q("w:p"), q("w:tbl")))
    for el in blocks:
        for tag in ("w:footnoteReference", "w:endnoteReference", "w:commentReference", "w:object", "w:pict"):
            if el.find(".//" + tag, NS) is not None:
                # shortcut: footnotes, comments and embedded objects are not copied; add them when a source needs it
                sys.exit("Source contains %s; not supported yet. Tell the user." % tag)
        for bad in ("w:proofErr", "w:lastRenderedPageBreak", "w:sectPr"):
            for x in list(el.iter(q(bad))):
                x.getparent().remove(x)
        for r in list(el.iter(q("w:r"))):  # hard page breaks
            for br in r.findall("w:br[@w:type='page']", NS):
                r.remove(br)
        for t in el.iter(q("w:t")):
            if t.text:
                t.text = t.text.replace("\u00a0", " ")
        for ref in el.iter():
            for a in (q("r:embed"), q("r:link"), q("r:id")):
                if ref.get(a) and ref.tag != q("w:hyperlink"):
                    # shortcut: images/embedded objects are not copied; add them when a source needs it
                    sys.exit("Source contains an image or embedded object (%s); not supported yet." % ref.tag)
        for h in el.iter(q("w:hyperlink")):
            rid = h.get(q("r:id"))
            if rid:
                h.set(q("r:id"), add_rel(rels, REL_LINK, srels[rid].get("Target"), external=True))
            for r in h.iter(q("w:r")):
                r.set("hyperlink", "1")  # marker, removed below

    out = []
    for el in blocks:
        if el.tag == q("w:tbl"):
            rebuild_table(el)
            for p in el.iter(q("w:p")):
                clean_paragraph(p, sstyles, template_styles)
            out.append(el)
            continue
        # resolve style indent / numbering / heading before the style goes away
        style = wval(el.find("w:pPr/w:pStyle", NS)) or sstyles.default
        heading = re.fullmatch(r"[Hh]eading\d", style or "") or sstyles.lookup(style, "w:pPr/w:outlineLvl") is not None
        has_num = el.find("w:pPr/w:numPr", NS) is not None
        style_num = sstyles.lookup(style, "w:pPr/w:numPr")
        style_ind = sstyles.lookup(style, "w:pPr/w:ind")
        direct_ind = el.find("w:pPr/w:ind", NS)
        if not has_num and style_num is not None and wval(style_num.find("w:numId", NS)) not in (None, "0"):
            set_ppr(el, num=(wval(style_num.find("w:numId", NS)), wval(style_num.find("w:ilvl", NS)) or 0))
            has_num = True
        elif not has_num and direct_ind is None and style_ind is not None:
            set_ppr(el, ind={k.split("}")[1]: v for k, v in style_ind.attrib.items()})
        clean_paragraph(el, sstyles, template_styles)
        split_runs(el)
        for p in split_at_breaks(el):
            if not para_text(p).strip() and p.find(".//w:drawing", NS) is None:
                continue  # empty spacer
            numpr = p.find("w:pPr/w:numPr", NS)
            if heading and numpr is None:
                make_bold(p)  # source heading style -> bold heading, like a section title
                set_ppr(p, keep_next=True, before=240, after=120)
            elif strip_bullet_char(p):
                ind = p.find("w:pPr/w:ind", NS)
                left = int(wval(ind, "w:left") or wval(ind, "w:start") or 0) if ind is not None else 0
                set_ppr(p, num=(bullet_id, 0), after=60,
                        ind={"left": left + 360, "hanging": 360} if left else None)
                if left == 0 and ind is not None:
                    ind.getparent().remove(ind)
            elif numpr is not None and num_format(wval(numpr.find("w:numId", NS)), wval(numpr.find("w:ilvl", NS)) or "0") == "decimal" \
                    and (wval(numpr.find("w:ilvl", NS)) or "0") == "0":
                make_bold(p)  # numbered section title
                set_ppr(p, keep_next=True, before=240, after=120)
            elif numpr is not None and num_format(wval(numpr.find("w:numId", NS)), wval(numpr.find("w:ilvl", NS)) or "0") == "bullet":
                set_ppr(p, after=60)
            else:
                set_ppr(p, after=120, keep_next=is_bold_only(p))
            out.append(p)
    for el in out:
        for r in el.iter(q("w:r")):
            if r.attrib.pop("hyperlink", None):
                clean_rpr(r, hyperlink=True)
    return out, numbering


def clean_paragraph(p, sstyles, template_styles):
    ppr = p.find("w:pPr", NS)
    if ppr is not None:
        for c in list(ppr):
            if c.tag in DROP_PPR:
                ppr.remove(c)
            elif c.tag == q("w:pStyle") and wval(c) not in template_styles:
                ppr.remove(c)
    for r in p.iter(q("w:r")):
        if not r.get("hyperlink"):
            clean_rpr(r)


# ---------------------------------------------------------------- step 5: markdown / text source

MD_BULLET = re.compile(r"^(\s*)([-*+•])\s+(.*)$")
MD_DECIMAL = re.compile(r"^\s*(\d+)[.)]\s+(.*)$")
MD_LETTER = re.compile(r"^\s*([a-z])[.)]\s+(.*)$")
MD_HEADING = re.compile(r"^#{1,6}\s+(.*)$")


def md_runs(text):
    """**bold**, __bold__, *italic*, _italic_ -> runs; everything else literal."""
    out = []
    for part in re.split(r"(\*\*[^*]+\*\*|__[^_]+__|\*[^*\s][^*]*\*|_[^_\s][^_]*_)", text):
        if not part:
            continue
        rpr = None
        if re.fullmatch(r"\*\*.+\*\*|__.+__", part):
            rpr, part = etree.Element(q("w:rPr")), part[2:-2]
            etree.SubElement(rpr, q("w:b"))
        elif re.fullmatch(r"\*.+\*|_.+_", part):
            rpr, part = etree.Element(q("w:rPr")), part[1:-1]
            etree.SubElement(rpr, q("w:i"))
        out.append(run(part, rpr))
    return out


def md_numbering(delims):
    numbering = parse(('<w:numbering xmlns:w="%s"/>' % W).encode())
    a = etree.Element(q("w:abstractNum"))
    etree.SubElement(a, q("w:multiLevelType"), {q("w:val"): "multilevel"})
    for lvl, (fmt, text, left) in enumerate([("decimal", "%1" + delims[0], 360), ("lowerLetter", "%2" + delims[1], 720)]):
        l = etree.SubElement(a, q("w:lvl"), {q("w:ilvl"): str(lvl)})
        etree.SubElement(l, q("w:start"), {q("w:val"): "1"})
        etree.SubElement(l, q("w:numFmt"), {q("w:val"): fmt})
        etree.SubElement(l, q("w:lvlText"), {q("w:val"): text})
        etree.SubElement(l, q("w:lvlJc"), {q("w:val"): "left"})
        ppr = etree.SubElement(l, q("w:pPr"))
        etree.SubElement(ppr, q("w:ind"), {q("w:left"): str(left), q("w:hanging"): "360"})
    sections = add_num(numbering, a)
    bullets = add_num(numbering, bullet_abstract(0))
    return numbering, sections, bullets


def body_from_text(src_path):
    lines = open(src_path, encoding="utf-8").read().replace("\u00a0", " ").splitlines()
    dec = next((m.group(0).strip()[len(m.group(1))] for m in map(MD_DECIMAL.match, lines) if m), ".")
    let = next((m.group(0).strip()[1] for m in map(MD_LETTER.match, lines) if m), ")")
    numbering, sections, bullets = md_numbering((dec, let))

    out, para = [], []
    join_lines = src_path.lower().endswith(".md")  # markdown: lines of a paragraph are joined; .txt: one paragraph per line
    count = {"dec": 0, "let": 0}

    def check_number(kind, literal, expected):
        # Word numbers the list itself; a source that skips or restarts numbers would silently change
        if literal != expected:
            print("WARNING: source numbers %r where Word will show %r (line: %s). Report this to the user."
                  % (literal, expected, line.strip()), file=sys.stderr)

    def flush():
        if para:
            p = etree.Element(q("w:p"))
            set_ppr(p, after=120)
            for r in md_runs(" ".join(para)):
                p.append(r)
            set_ppr(p, keep_next=is_bold_only(p))
            out.append(p)
            para.clear()

    for line in lines:
        if not line.strip():
            flush()
            continue
        m_b, m_d, m_l, m_h = MD_BULLET.match(line), MD_DECIMAL.match(line), MD_LETTER.match(line), MD_HEADING.match(line)
        if not (m_b or m_d or m_l or m_h):
            para.append(line.strip())
            if not join_lines:
                flush()
            continue
        flush()
        p = etree.Element(q("w:p"))
        if m_h:
            text = m_h.group(1)
            for r in md_runs(text):
                p.append(r)
            make_bold(p)
            set_ppr(p, keep_next=True, before=240, after=120)
        elif m_b:
            level = min(len(m_b.group(1).expandtabs(4)) // 2, len(BULLET_LEVELS) - 1)
            p.extend(md_runs(m_b.group(3)))
            set_ppr(p, num=(bullets, level), after=60)
        elif m_d:
            count["dec"], count["let"] = count["dec"] + 1, 0
            check_number("dec", m_d.group(1), str(count["dec"]))
            p.extend(md_runs(m_d.group(2)))
            make_bold(p)  # numbered section title
            set_ppr(p, num=(sections, 0), keep_next=True, before=240, after=120)
        else:
            count["let"] += 1
            check_number("let", m_l.group(1), "abcdefghijklmnopqrstuvwxyz"[count["let"] - 1])
            p.extend(md_runs(m_l.group(2)))
            set_ppr(p, num=(sections, 1), after=120)
        out.append(p)
    flush()
    return out, numbering


# ---------------------------------------------------------------- main

def build(template, meta, source, out_path):
    if "institutes" not in meta:
        sys.exit('meta.json needs "institutes" (a list, may be empty): ask the user, see SKILL.md Inputs')
    unknown = set(meta["institutes"]) - set(INSTITUTES)
    if unknown:
        sys.exit("Unknown institutes: %s (allowed: %s)" % (sorted(unknown), INSTITUTES))

    pkg = Package(template)
    ct = pkg.xml("[Content_Types].xml")
    rels = pkg.xml("word/_rels/document.xml.rels")
    doc = pkg.xml("word/document.xml")
    styles = pkg.xml("word/styles.xml")

    dotm_to_docx(pkg, ct, rels)                                  # 1
    body = doc.find("w:body", NS)
    fill_cover(body, meta)                                       # 2
    hdr_target = next(r.get("Target") for r in rels if r.get("Target") == "header2.xml")
    hdr = pkg.xml("word/" + hdr_target)
    fill_header(hdr, meta)
    pkg.put("word/" + hdr_target, hdr)
    fill_props(pkg, meta)
    body_section(pkg, doc, rels, ct)                             # 3

    add_body_styles(styles)
    template_styles = {"ListParagraph"}  # source paragraph styles are dropped; the template has no body styles
    if source.lower().endswith(".docx"):
        content, numbering = body_from_docx(source, pkg, rels, ct, template_styles)   # 4
    else:
        content, numbering = body_from_text(source)                                   # 5
    final = body.find("w:sectPr", NS)
    for el in content:
        final.addprevious(el)

    pkg.put("word/numbering.xml", numbering)
    add_rel(rels, REL_NUMBERING, "numbering.xml")
    add_override(ct, "/word/numbering.xml", CT_NUMBERING)

    pkg.put("word/document.xml", doc)
    pkg.put("word/styles.xml", styles)
    pkg.put("word/_rels/document.xml.rels", rels)
    pkg.put("[Content_Types].xml", ct)
    pkg.save(out_path)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--template", required=True)
    ap.add_argument("--meta", required=True)
    ap.add_argument("--source", required=True, help=".docx, .md or .txt")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    with open(a.meta, encoding="utf-8") as f:
        meta = json.load(f)
    build(a.template, meta, a.source, a.out)
    print("written:", a.out)


if __name__ == "__main__":
    main()
