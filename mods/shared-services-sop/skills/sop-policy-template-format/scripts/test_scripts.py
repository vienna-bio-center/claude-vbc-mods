#!/usr/bin/env python3
"""Self-test: build from the bundled template and check the rules in SKILL.md.

Usage: python3 test_scripts.py   (exit code 0 = all checks passed)
"""
import json
import os
import subprocess
import sys
import tempfile
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
TEMPLATE = os.path.join(HERE, "..", "assets", "Template SOP_policy_shared.dotm")
MD = """# Visitor Rules

Visitors must register at the reception desk.
They receive a **badge**\u00a0that must be *visible*.

1. Registration
a) Sign in with the full name.
2. Leaving
- Return the badge.
"""


def build(tmp, meta):
    src, out, mj = (os.path.join(tmp, n) for n in ("src.md", "out.docx", "meta.json"))
    open(src, "w", encoding="utf-8").write(MD)
    json.dump(meta, open(mj, "w"))
    r = subprocess.run([sys.executable, os.path.join(HERE, "build_from_template.py"), "--template", TEMPLATE,
                        "--meta", mj, "--source", src, "--out", out], capture_output=True, text=True)
    return r, src, out


def main():
    with tempfile.TemporaryDirectory() as tmp:
        r, _, _ = build(tmp, {"title": "X"})
        assert r.returncode != 0 and "institutes" in r.stderr, "missing institutes must fail"

        r, src, out = build(tmp, {"title": "Visitor Rules", "institutes": ["GMI", "IMP"],
                                  "version": "V 1.0", "date": "2025-03-01", "author": "Doe, Jane"})
        assert r.returncode == 0, r.stderr
        check = subprocess.run([sys.executable, os.path.join(HERE, "check_text_identity.py"), src, out],
                               capture_output=True, text=True)
        assert check.returncode == 0, check.stdout

        z = zipfile.ZipFile(out)
        names = z.namelist()
        assert names[0] == "[Content_Types].xml"
        assert not any("vba" in n.lower() or n.endswith("/") for n in names), names
        doc = z.read("word/document.xml").decode()
        hdr = z.read("word/header2.xml").decode()
        assert doc.count('w14:checked w14:val="1"') == 2 and doc.count('w14:checked w14:val="0"') == 1
        assert "GMI / IMP" in hdr and "01. March 2025" in hdr and "CREATEDATE" not in hdr
        assert "8343900" in z.read("word/footer4.xml").decode()
        for part in ("word/document.xml", "word/header2.xml", "docProps/core.xml", "docProps/app.xml"):
            text = z.read(part).decode()
            for sample in ("Enter author here", "V 2.0", "Enter title here", "DD. Month", "10. August 2026"):
                assert sample not in text, "template sample %r left in %s" % (sample, part)
    print("all checks passed")


if __name__ == "__main__":
    main()
