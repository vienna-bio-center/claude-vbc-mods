#!/usr/bin/env python3
"""Print the structure of the SOP/Policy template (.dotm/.dotx/.docx).

Usage: inspect_template.py <template>

Shows the cover page (paragraphs, tables, content controls, section breaks),
the header and footer parts with their fields, drawings and controls, the
styles and the package parts. Compare the output with "What the template
defines" in SKILL.md before building a document.
"""
import sys
import zipfile

try:
    from lxml import etree
except ImportError:
    sys.exit("lxml is missing. Install it with: python3 -m pip install lxml (or in a venv)")

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
NS = {
    "w": W,
    "w14": "http://schemas.microsoft.com/office/word/2010/wordml",
    "wp": "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing",
    "v": "urn:schemas-microsoft-com:vml",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
}


def q(tag):
    p, t = tag.split(":")
    return "{%s}%s" % (NS[p], t)


def text(el):
    """Visible text with markers for tabs, breaks, fields and checkboxes."""
    out = []
    for e in el.iter():
        if e.tag == q("w:t"):
            out.append(e.text or "")
        elif e.tag == q("w:tab"):
            out.append("\\t")
        elif e.tag == q("w:br"):
            out.append("[page-break]" if e.get(q("w:type")) == "page" else "\\n")
        elif e.tag == q("w:instrText"):
            out.append("{FIELD:%s}" % (e.text or "").strip())
        elif e.tag == q("w:fldSimple"):
            out.append("{FIELD:%s}" % e.get(q("w:instr")).strip())
    return "".join(out)


def sdt_info(sdt):
    pr = sdt.find(q("w:sdtPr"))
    get = lambda path, attr="w:val": (pr.find(path, NS).get(q(attr)) if pr.find(path, NS) is not None else None)
    kind = "text"
    if pr.find("w14:checkbox", NS) is not None:
        kind = "checkbox checked=%s checkedState=%s" % (
            get("w14:checkbox/w14:checked", "w14:val"),
            get("w14:checkbox/w14:checkedState", "w14:val"),
        )
    elif pr.find("w:date", NS) is not None:
        kind = "date"
    binding = get("w:dataBinding", "w:xpath")
    return "<sdt %s alias=%r tag=%r%s> %r" % (
        kind, get("w:alias"), get("w:tag"),
        " bound=" + binding if binding else "",
        text(sdt.find(q("w:sdtContent"))),
    )


def dump_block(parent, indent=""):
    for child in parent:
        if child.tag == q("w:p"):
            sect = " [SECTION BREAK]" if child.find("w:pPr/w:sectPr", NS) is not None else ""
            style = child.find("w:pPr/w:pStyle", NS)
            st = " (style %s)" % style.get(q("w:val")) if style is not None else ""
            print("%sP%s: %r%s" % (indent, st, text(child), sect))
            for sdt in child.iter(q("w:sdt")):
                print(indent + "    " + sdt_info(sdt))
        elif child.tag == q("w:tbl"):
            style = child.find("w:tblPr/w:tblStyle", NS)
            print("%sTABLE (style %s)" % (indent, style.get(q("w:val")) if style is not None else "-"))
            for i, tr in enumerate(child.findall("w:tr", NS)):
                cells = [text(tc) for tc in tr.findall(".//w:tc", NS)]
                print("%s    row %d: %r" % (indent, i, cells))
                for sdt in tr.iter(q("w:sdt")):
                    print(indent + "        " + sdt_info(sdt))
        elif child.tag == q("w:sdt"):
            print(indent + sdt_info(child))
            dump_block(child.find(q("w:sdtContent")), indent + "    ")
        elif child.tag == q("w:sectPr"):
            print(indent + "FINAL sectPr: " + sect_info(child))


def sect_info(s):
    mar = s.find(q("w:pgMar"))
    refs = ["%s %s=%s" % (r.tag.split("}")[1], r.get(q("w:type")), r.get(q("r:id"))) for r in s
            if r.tag in (q("w:headerReference"), q("w:footerReference"))]
    tp = s.find(q("w:titlePg")) is not None
    return "pgMar=%s titlePg=%s refs=%s" % (
        dict((k.split("}")[1], v) for k, v in mar.attrib.items()) if mar is not None else None, tp, refs)


def main(path):
    z = zipfile.ZipFile(path)
    names = z.namelist()
    rels = etree.fromstring(z.read("word/_rels/document.xml.rels"))
    target = {r.get("Id"): r.get("Target") for r in rels}

    print("== Parts")
    for n in names:
        print("   ", n)

    print("\n== Body (document.xml)")
    doc = etree.fromstring(z.read("word/document.xml"))
    body = doc.find("w:body", NS)
    dump_block(body)
    for s in body.iter(q("w:sectPr")):
        print("sectPr: " + sect_info(s))
    print("rels:", {k: v for k, v in target.items() if "header" in v or "footer" in v})

    for n in sorted(x for x in names if x.startswith("word/header") or x.startswith("word/footer")):
        part = etree.fromstring(z.read(n))
        print("\n== %s" % n)
        dump_block(part, "    ")
        for off in part.iter(q("wp:positionV")):
            o = off.find(q("wp:posOffset"))
            print("    drawing positionV relativeFrom=%s posOffset=%s" % (
                off.get("relativeFrom"), o.text if o is not None else None))
        for line in part.iter(q("v:line")):
            print("    VML line from=%s to=%s" % (line.get("from"), line.get("to")))

    print("\n== Styles")
    styles = etree.fromstring(z.read("word/styles.xml"))
    for st in styles.findall("w:style", NS):
        name = st.find(q("w:name"))
        print("    %-10s %-30s %s" % (st.get(q("w:type")), st.get(q("w:styleId")),
                                      name.get(q("w:val")) if name is not None else ""))
    dd = styles.find("w:docDefaults", NS)
    if dd is not None:
        print("    docDefaults:", etree.tostring(dd).decode()[:600])
    print("    numbering part:", "word/numbering.xml" in names)

    print("\n== core.xml")
    print(z.read("docProps/core.xml").decode())


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
