---
name: edifact-envelope-split
description: "Use when splitting an EDIFACT envelope per UNH message."
version: 1.0.0
author: Giuseppe Vitale
license: MIT
metadata:
  hermes:
    tags: [edi, edifact, envelope, tools]
    related_skills: [sterling-edi-ops]
---

# EDIFACT envelope split

Tool: `scripts/edifact_split.py` (Python 3, stdlib only).

```bash
python3 scripts/edifact_split.py FILE.edi [--outdir DIR] [--inline] [--prefix PFX] [--with-bgm]
```

- Output default: one segment per line; `--inline` keeps single-line format with original terminator.
- Each output file = UNA (if present) + original UNB + one UNH...UNT + `UNZ+1+<ref>` (ref from original UNZ).
- Naming default: `<input-file-stem>_<N>` — no padding, no extension; `--with-bgm` appends the BGM0001 number (sanitized for the filesystem).
- Errors out on unbalanced UNH/UNT (truncated file).

## Pitfalls

- UNA string `UNA:+.? '`: the 6 service chars map [0]=component `:` [1]=element `+` [2]=decimal `.` [3]=release `?` [4]=reserved ` ` [5]=segment terminator `'`. The terminator is the LAST char, not the 4th — a common misparse.
- The UNA segment already ends with the terminator: in inline output do not append another one (avoids `''`).
- Do not strip segments when rebuilding/validating: trailing spaces inside segments (e.g. `CTA+PD+122 M-Contemp TL `) are part of the data; a lossless round-trip check fails otherwise.
- Release char `?` only escapes when followed by a service character — data can contain bare `?`.
- CRITICAL: every segment must end with the segment terminator, also in multi-line output (newline is just whitespace). Files with segments split on newlines WITHOUT the `'` fail silently in some parsers (e.g. Sterling EDIDeenvelope: whole batch rejected with no error detail).
- If the declared UNA terminator never appears in the body, deduce it from the character preceding `UNB+` (the tool does this).
- Verify a split by re-concatenating UNH..UNT blocks and diffing against the original body (byte-exact).
