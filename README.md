# vbc-mods

Claude Code plugins for the VBC: mods (displays and extensions for the terminal and the desktop app) and skills for shared services.

## Mods

| Mod | What it does |
|---|---|
| [context-meter](mods/context-meter/) | Context window and usage limits, always visible above the prompt |
| [delete-guard](mods/delete-guard/) | Stops Claude before it deletes files: a side panel lists what would go, with Cancel and Allow buttons |
| [slurm-watch](mods/slurm-watch/) | Follows the Slurm jobs Claude submits: state in the status line, a jobs panel, and a note to you and Claude when a job ends, with what it used and what to ask for next time |

## Skills for shared services

| Plugin | What it does |
|---|---|
| [shared-services-sop](mods/shared-services-sop/) | Brings a policy or SOP (docx, md, pasted text) into the shared GMI / IMBA / IMP SOP/Policy Word template |

## Install

In a Claude Code terminal session, install any plugin (mod or skill) from this repository with:

```
/plugin install <plugin> --marketplace vienna-bio-center/claude-vbc-mods
```

for example:

```
/plugin install context-meter --marketplace vienna-bio-center/claude-vbc-mods
```

Answer `y` to add the marketplace (only asked the first time), then pick the **user** scope. The plugin is active right away and in every session you start afterwards — including the desktop app's Code tab. The install command itself only works in the terminal.

## Adding a plugin

1. Put the mod in its own folder under `mods/<name>/` (with `.claude-plugin/plugin.json`, `hooks/`, a `README.md`). A skill plugin has `skills/<skill>/SKILL.md` instead of `hooks/`; helper scripts go in `skills/<skill>/scripts/`, never in a top-level `bin/`.
2. Add it to `.claude-plugin/marketplace.json`:
   ```json
   { "name": "<name>", "source": "./mods/<name>" }
   ```
3. Add a row to the matching table above (mods or skills).
4. Check everything:
   ```
   claude plugin validate .
   claude plugin validate mods/<name>
   claude plugin test mods/<name>      # mods with hooks only
   ```

Bump `version` in the plugin's `plugin.json` with every change you publish.

## License

[MIT](LICENSE) © 2026 Vienna BioCenter
