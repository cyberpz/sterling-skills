#!/usr/bin/env python3
"""
edifact_split.py — scompatta un envelope EDIFACT (UNB...UNZ) contenente piu'
messaggi UNH...UNT in un file per messaggio.

Ogni file di output contiene:
    UNA (se presente nell'input)
    UNB (identico all'originale)
    UNH...UNT (il singolo messaggio)
    UNZ+1+<interchange ref>

Uso:
    python3 edifact_split.py FILE_EDI [--outdir DIR] [--inline] [--prefix PFX]

- Default: un segmento per riga (leggibile, accettato da Sterling/partner).
- --inline: mantiene il formato originale a riga singola con terminatore '
- Naming output: <prefix><NNNN>_<BGM0001>.edi  (NNNN = progressivo UNH)
"""

import argparse
import re
import sys
from pathlib import Path


def split_segments(data: str, term: str, esc: str, specials: str) -> list[str]:
    """Spezza il payload in segmenti sul terminatore. Il release char (esc)
    ha effetto solo se seguito da un carattere di servizio."""
    segs, buf, i = [], [], 0
    while i < len(data):
        ch = data[i]
        if ch == esc and i + 1 < len(data) and data[i + 1] in specials:
            buf.append(ch)
            buf.append(data[i + 1])
            i += 2
            continue
        if ch == term:
            s = "".join(buf)
            if s.strip():
                segs.append(s)
            buf = []
            i += 1
            continue
        buf.append(ch)
        i += 1
    tail = "".join(buf)
    if tail.strip():
        segs.append(tail)
    return segs


def main() -> int:
    ap = argparse.ArgumentParser(description="Split EDIFACT envelope -> 1 file per messaggio UNH/UNT")
    ap.add_argument("file", help="file EDIFACT con UNB...UNZ e N messaggi UNH...UNT")
    ap.add_argument("--outdir", default=None, help="cartella output (default: <file>_split/)")
    ap.add_argument("--inline", action="store_true", help="output a riga singola (segmenti terminati dal terminatore originale)")
    ap.add_argument("--prefix", default=None, help="prefisso nomi file output (default: nome del file di input)")
    ap.add_argument("--with-bgm", action="store_true", help="appendi anche il numero BGM al nome file")
    args = ap.parse_args()

    src = Path(args.file)
    if args.prefix is None:
        args.prefix = src.stem + "_"  # default: <nome file input>_<N>.edi
    raw = src.read_text(encoding="utf-8", errors="replace")

    # UNA: se presente, primo segmento (9 caratteri), definisce i delimitatori.
    # Mappatura canonica per "UNA:+.? '": [0]=componente [:] [1]=elemento [+]
    # [2]=decimale [.] [3]=release [?] [4]=riservato [ ] [5]=terminatore [']
    una = None
    body = raw.strip()
    m = re.match(r"^UNA(.{6})", body)
    if m:
        una = "UNA" + m.group(1)
        svc = m.group(1)
        comp, term, esc = svc[1], svc[5], svc[3]
        # fallback: se il terminatore dichiarato non compare nel body,
        # deducilo dal carattere che precede UNB
        if term not in body[m.end():m.end() + 200]:
            m2 = re.search(r"(.)UNB\+", body)
            if m2:
                term = m2.group(1)
        specials = svc + term
        body = body[m.end():]
    else:
        comp, term, esc, specials = "+", "'", "?", "+.:'? "

    segments = split_segments(body, term, esc, specials)
    if not segments:
        print("ERRORE: file vuoto", file=sys.stderr)
        return 1

    unb = next((s for s in segments if s.strip().startswith("UNB" + comp)), None)
    unz = next((s for s in reversed(segments) if s.strip().startswith("UNZ" + comp)), None)
    if not unb:
        print("ERRORE: nessun segmento UNB trovato", file=sys.stderr)
        return 1

    # UNZ+<count>+<ref>  -> ref dell'interchange
    unz_ref = ""
    if unz:
        parts = unz[len("UNZ") + 1:].split(comp)
        if len(parts) >= 2:
            unz_ref = parts[1]
    new_unz = f"UNZ{comp}1{comp}{unz_ref}" if unz_ref else f"UNZ{comp}1"

    # raggruppa messaggi UNH...UNT
    messages, cur, depth = [], [], 0
    for s in segments:
        t = s.strip()
        if t.startswith("UNH" + comp):
            depth += 1
        if depth:
            cur.append(s)
        if t.startswith("UNT" + comp):
            depth -= 1
            if depth == 0:
                messages.append(cur)
                cur = []
    if depth != 0 or cur:
        print("ERRORE: UNH/UNT non bilanciati — file probabilmente troncato", file=sys.stderr)
        return 1
    if not messages:
        print("ERRORE: nessun messaggio UNH...UNT trovato", file=sys.stderr)
        return 1

    outdir = Path(args.outdir) if args.outdir else src.parent / (src.stem + "_split")
    outdir.mkdir(parents=True, exist_ok=True)

    written = []
    for idx, msg in enumerate(messages, 1):
        # BGM0001 = numero messaggio PO per il naming
        bgm = next((s for s in msg if s.strip().startswith("BGM" + comp)), "")
        bgm_num = ""
        if bgm:
            f = bgm.strip()[len("BGM") + 1:].split(comp)
            if len(f) >= 2:
                bgm_num = re.sub(r"[^A-Za-z0-9._-]", "_", f[1])
        name = f"{args.prefix}{idx}" + (f"_{bgm_num}" if args.with_bgm and bgm_num else "")
        path = outdir / name

        header = ([una] if una else []) + [unb]
        if args.inline:
            # l'UNA finisce gia' col terminatore: non raddoppiarlo
            head = [h[:-1] if i == 0 and una and una.endswith(term) else h for i, h in enumerate(header)]
            path.write_text(term.join(head + msg + [new_unz]) + term, encoding="utf-8")
        else:
            # multilinea: OGNI segmento deve comunque terminare col terminatore
            # (il newline e' solo whitespace: senza ' i parser tipo EDIDeenvelope falliscono)
            lines = []
            for i, h in enumerate(header + msg + [new_unz]):
                h = h.rstrip()
                if i == 0 and una and h.endswith(term):
                    lines.append(h)      # UNA: termina gia' col terminatore
                else:
                    lines.append(h + term)
            path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        written.append(path)

    print(f"{len(written)} messaggi scritti in {outdir}/")
    # riepilogo compatto
    for p in written[:5]:
        print("  ", p.name)
    if len(written) > 5:
        print(f"   ... ({len(written) - 5} altri)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
