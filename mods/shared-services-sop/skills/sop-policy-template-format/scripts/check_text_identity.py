#!/usr/bin/env python3
"""Compare the text of a source document with the body of the built document.

Usage: check_text_identity.py <source .docx|.md|.txt> <result .docx>

Reads raw w:t text in document order (tables included). For the result only
the body section counts: everything after the cover page's section break.
Whitespace, NBSP and "•" are ignored; for .md/.txt sources the markdown
markers (#, list markers, **, __, *, _) are ignored too.
Exit code 0: identical. 1: differences (printed as a word diff).

Deliberately independent of build_from_template.py: it must not share the
builder's text handling, or text lost there would be lost here as well.
"""
import difflib
import re
import sys
import zipfile

try:
    from lxml import etree
except ImportError:
    sys.exit("lxml is missing. Install it with: python3 -m pip install lxml (or in a venv)")

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def words(text):
    return text.replace("\u00a0", " ").replace("•", " ").split()


def docx_body(path, after_cover):
    with zipfile.ZipFile(path) as z:
        body = etree.fromstring(z.read("word/document.xml")).find(W + "body")
    blocks = list(body)
    if after_cover:
        # first paragraph that carries a sectPr ends the cover section
        cut = next(i for i, b in enumerate(blocks) if b.find(W + "pPr/" + W + "sectPr") is not None)
        blocks = blocks[cut + 1:]
    out = []
    for b in blocks:
        for el in b.iter(W + "t", W + "tab", W + "br", W + "p"):
            out.append(el.text or "" if el.tag == W + "t" else " ")
    return "".join(out)


def text_source(path):
    lines = []
    for line in open(path, encoding="utf-8"):
        line = re.sub(r"^\s*(#{1,6}|[-*+•]|\d+[.)]|[a-z][.)])\s+", "", line)
        line = re.sub(r"\*\*|__", "", line)
        line = re.sub(r"(?<!\w)[*_](?=\S)|(?<=\S)[*_](?!\w)", "", line)
        lines.append(line)
    return " ".join(lines)


def main(source, result):
    src = docx_body(source, after_cover=False) if source.lower().endswith(".docx") else text_source(source)
    a, b = words(src), words(docx_body(result, after_cover=True))
    if a == b:
        print("identical: %d words" % len(a))
        return 0
    print("DIFFERENT (source %d words, result %d words)" % (len(a), len(b)))
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op != "equal":
            print("  %-7s source: %r\n          result: %r" % (op, " ".join(a[i1:i2]), " ".join(b[j1:j2])))
    return 1


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    sys.exit(main(*sys.argv[1:]))
