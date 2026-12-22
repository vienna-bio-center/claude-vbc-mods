# shared-services-sop

A Claude Code skill plugin for shared services: it brings a policy or SOP into the shared GMI / IMBA / IMP Word template **"Template SOP_policy_shared.dotm"**. The template is bundled with the plugin.

- **Input:** a `.docx`, `.md` or `.txt` file, or text pasted in the chat.
- **Output:** `<original name>_Template-Format.docx` with the template's cover page (title, "Applicable for" checkboxes, version and review tables, author / date / version, valid since, signature lines), its header (title, version, date, author, applicable for) and footer (page X of Y with the cyan line). The text itself is not changed; the skill checks that source and result contain the same text.
- **Asks instead of guessing:** missing metadata (version, date, author ...) and which institutes the document applies to, unless the source states them explicitly.

## Install

```
/plugin install shared-services-sop --marketplace vienna-bio-center/claude-vbc-mods
```

The helper scripts need Python 3 with `lxml` (`python3 -m pip install lxml`). Claude asks before installing it.

## Use

Attach or paste the document and ask, for example:

> Bring this policy into our SOP template.
>
> Bitte diese Policy ins SOP-Template bringen.

or call the skill directly: `/shared-services-sop:sop-policy-template-format`.

Claude reports what you should confirm: checked institutes, version and date taken from the source, signature labels that differ from the template, layout choices the template does not prescribe, and anything odd in the source.

## What is inside

```
skills/sop-policy-template-format/
  SKILL.md                               the method
  assets/Template SOP_policy_shared.dotm the template (sample author is a placeholder)
  scripts/inspect_template.py            prints the template's structure
  scripts/build_from_template.py         builds the .docx
  scripts/check_text_identity.py         compares source and result text
  scripts/test_scripts.py                self-test against the bundled template
```

## Updating the template

1. Replace `skills/sop-policy-template-format/assets/Template SOP_policy_shared.dotm` with the new file (same file name, copied as is, not re-saved).
2. Run `python3 skills/sop-policy-template-format/scripts/inspect_template.py "skills/sop-policy-template-format/assets/Template SOP_policy_shared.dotm"` and compare with "What the template defines" in `SKILL.md`. Then run `scripts/test_scripts.py`. If the footer line position or the cover changed, adapt `SKILL.md` and the scripts.
3. Bump `version` in `.claude-plugin/plugin.json`.
