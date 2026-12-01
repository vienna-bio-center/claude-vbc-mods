---
name: sop-policy-template-format
description: Brings any text or document (docx, md, pasted text) into the shared SOP/Policy template format (cover page, version tables, header/footer). Use when a policy or SOP must follow the shared template.
---

# SOP / Policy template format

Turns a policy, SOP or plain text into a Word document that follows the shared template "Template SOP_policy_shared.dotm" (GMI / IMBA / IMP). The users write mostly in German, the documents are usually English. Reply in the language the user uses, keep explanations simple, and never guess: if something is not in the source or the template, ask.

The template is bundled at `${CLAUDE_PLUGIN_ROOT}/skills/sop-policy-template-format/assets/Template SOP_policy_shared.dotm`. Only if that file is missing, ask the user to attach the template.

## Helper scripts

The method below is implemented in `${CLAUDE_PLUGIN_ROOT}/skills/sop-policy-template-format/scripts/` (Python 3 + lxml). Use them instead of rewriting the method. They need `lxml`; if it is missing, install it (`python3 -m pip install lxml`, or in a venv) after asking the user. Pasted text: save it as a .txt or .md file first.

- `inspect_template.py <template>`: prints cover page, header/footer, content controls and styles. Run it first and compare with "What the template defines" below. If the template changed, adapt before building (the build script stops with "Template changed: ..." when an element it needs is missing).
- `build_from_template.py --template <dotm> --meta meta.json --source <docx|md|txt> --out <docx>`: builds the document (steps 1 to 5).
- `check_text_identity.py <source> <result>`: compares the text of the source with the body of the result; exit code 0 means identical, otherwise it prints a word diff.
- `test_scripts.py`: self-test against the bundled template.

meta.json. Leave a value empty or omit it when it is unknown, never invent it. An empty value clears the template's sample text (for example "Lindenberger,Josefine", "V 2.0"); only the valid-since line and the signature labels keep the template's blank line / labels when omitted.

```json
{
  "title": "IT Password Policy",
  "institutes": ["IMBA"],
  "version": "V 1.0",
  "date": "2025-03-01",
  "author": "Doe, Jane",
  "last_modified_by": "Doe, Jane",
  "version_history": [["V 1.0", "2025-03-01", "Doe, Jane"]],
  "review_history": [],
  "valid_since": "2025-03-15",
  "signature_labels": ["Signature Author", "Signature Managing Director"]
}
```

- `institutes` must be present (the script stops otherwise) and is only filled after the rule under Inputs ("Applicable for") is met. An empty list checks no box and leaves "Not specified" in the header. Unknown names are refused.
- Dates written as YYYY-MM-DD are shown like the template's date field ("01. March 2025") and set `created` in core.xml; any other text is shown as given. `modified` is the build time.
- `signature_labels` replaces the whole label under each line (left, right).
- `last_modified_by` defaults to `author`.
- The source is taken as a whole: a title line at the top of the source stays in the body (it is also the cover title). Images and embedded objects in a .docx source are not supported; the script stops with a message, tell the user.

## Inputs
1. Content: an attached .docx, .md, .txt or text pasted in chat.
2. The template, bundled with this plugin (see path above).
3. Metadata. Take it from the source where it exists (title, version, date, author, version history, valid-since date, signatory). Ask for anything missing, in one short question. Never invent dates, versions or names. Leave a field empty and say so if the user does not know it.
   Special rule for "Applicable for": the institutes (GMI, IMBA, IMP; any combination, including all three) are only taken from the source if it states them explicitly, for example in the metadata, in the title or in an "applicable for" statement. If it is unclear, ask which institutes the document applies to: use the AskUserQuestion tool as a multi-select question with the options GMI, IMBA, IMP (if that tool is not available, ask in plain text). If there are only indirect clues (for example the text mentions only one institute), name the likely institute in the question as a suggestion, but still ask. Never check a box without a clear statement in the source or an answer from the user.

## What the template defines (verify in the current copy, it may have changed)
- Cover page: heading "Standard Operating Procedure / Policy", "Title:" plus a title content control, "Applicable for: GMI / IMBA / IMP" with three checkbox content controls, two tables (version history: Version number / Date of implementation / Author(s); review history: Version number / Date of review / Reviewed by), an Author / Date / Version block, "valid since", two signature lines.
- Default header (header2.xml): Title, Version, Date, Author, Applicable for. Title, Version and Author are content controls bound to the core properties (dc:title, dc:description = version, dc:creator). Date is a CREATEDATE field. "Applicable for" is a plain content control that a VBA macro fills from the checkboxes.
- Footer (footer2.xml): "Page X of Y" and a drawn cyan line, positioned relative to the top margin (wp:posOffset, plus a VML fallback from/to in pt).
- Styles: Normal is Calibri 12 pt, spacing 0. Tables use ListTable4-Accent1. The template has NO body styles, no numbering part and no list styles, so the body layout is not prescribed.

## Method: build from the template package, not from scratch
Unpack with zipfile into a fresh directory, edit with lxml, re-zip. python-docx and docx-js cannot open a .dotm.
1. .dotm to .docx (default, unless the user explicitly wants a template or macros): delete word/vbaProject.bin, word/vbaData.xml, word/_rels/vbaProject.bin.rels; remove the vbaProject relationship from word/_rels/document.xml.rels; in [Content_Types].xml drop the bin Default and the vbaData Override, and change the main part type "...macroEnabledTemplate.main+xml" to "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml". Without the macro, "Applicable for" in the header must be typed in by hand.
2. Cover page:
   - Title content control: put the text in the first run and delete the other runs.
   - Institute checkboxes: for every institute that applies (confirmed as described under Inputs), set w14:checked w14:val="1" and make the shown run font "Wingdings 2", text "R" (checkedState 0052 of the template). All other boxes stay unchecked.
   - Header "Applicable for": write the checked institutes separated by " / " in the order GMI, IMBA, IMP (for example "GMI / IMBA", or "GMI / IMBA / IMP" for all three). This is how existing policies show it in their header.
   - Fill version-history rows, the Author / Date / Version block, the valid-since date and the signature labels. Keep the label from the source if it differs from the template and tell the user (for example "Managing Director" vs "Supervisor").
   - Header: set the cached text of the bound controls, replace the CREATEDATE field with the document date as plain text.
   - docProps/core.xml: title, creator, description (= version), lastModifiedBy, created, modified.
3. Section break instead of page break: replace the template's trailing page-break paragraph with a paragraph whose pPr holds a deep copy of the final sectPr (cover layout stays exactly as in the template). The body section (the final sectPr) gets pgMar top=2500 bottom=1400, because the 5-line header block would otherwise touch the text. Give it its own footer: copy footer2.xml to footer4.xml, set posOffset to 8343900 and replace "686.05pt" by "657.00pt" (keeps the line just above the page number; the line is positioned from the top margin, so it moves when that margin changes), give every w:id in the copy a new unique value, strip w14:paraId/textId, add a relationship and a content-type Override, and point the default footerReference of the body section to it. Re-check these numbers if the template changed.
4. Body content from a .docx source:
   - Insert the paragraphs before the final sectPr.
   - Copy the source numbering.xml as-is (list numbers and cross references such as "see 4.b" must stay identical) and add a numbering relationship and content-type Override. Add a ListParagraph style and a Hyperlink character style to styles.xml. Hyperlinks need their external relationship re-created with a new Id.
   - Strip direct formatting: fonts, colours, sizes, justification, spacing, autoSpace and widowControl, plus proofErr and lastRenderedPageBreak. Keep only bold, italic, underline, superscript and the hyperlink style. The body then takes the template's Calibri.
   - The source's Normal or List style may carry an indent that is lost with the style. Read the source styles.xml and write that indent (for example w:ind left=708) onto paragraphs that have neither a direct indent nor numbering. Otherwise the hierarchy flattens.
   - Split mixed runs first. One run can hold w:t, w:br and w:t together. Split every run into one run per child (copy the rPr) before splitting paragraphs at line breaks, otherwise text is silently lost.
   - Literal "•" characters become real bullets (a bullet level of the numbering). Paragraphs that join several bullets with w:br are split into one item each.
   - Remove empty spacer paragraphs and hard page breaks. Use spacing after=120 (60 for bullets). Numbered section titles are bold, with keepNext and spacing before=240. Bold-only heading paragraphs get keepNext.
   - Tables are rebuilt with ListTable4-Accent1, width 9072 dxa (text width of the template), a repeating header row, cantSplit rows and tblLook 04A0. Replace NBSP by normal spaces.
5. Source is plain text or markdown: there is no source numbering. Create a numbering.xml (decimal level 0 for sections, lowerLetter level 1, bullet levels) and apply the same body rules. Do not invent headings or reword the text.

## Verification (always, before delivering)
- Validate the .docx (the docx skill's validate.py if available).
- Compare the text of source and result (whitespace, NBSP and "•" ignored). They must be identical.
- Render with LibreOffice to PDF, convert to images and look at every page: cover page, header on page 2, footer line versus page number and text, bullets, table, page endings.
- Package: no vba parts, no ZIP folder entries, [Content_Types].xml first (build_from_template.py writes it that way; if you re-zip by hand, use zip -X -r -D).
- Known false alarm: LibreOffice shows the checked box as the letter "R" because it lacks Wingdings 2. Word shows a checked box.
- Without Calibri (or its metric twin Carlito) installed, LibreOffice uses a wider font: line wraps and page endings in the render are then not reliable. Check with `fc-list | grep -i -E "calibri|carlito"` and say so in the report.
- Pass every "WARNING:" line of build_from_template.py on to the user (for example source numbers that Word would renumber).

## Delivery and report
Deliver the .docx as a file. Name it "<original name>_Template-Format.docx". Keep the report short and name every decision the user should confirm: which institutes were checked and the version/date taken from the source; signature label differences between template and source; layout changes the template does not prescribe (margins, bullets, removed page breaks); anything suspicious in the source, for example a text that ends mid-sentence, a missing version history, or cross references that no longer match. Report it, never fix or complete it yourself.
