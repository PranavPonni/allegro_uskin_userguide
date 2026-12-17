"""Typeface of the GUI.

The GUI is designed for Neue Haas Grotesk.  That is a commercial typeface, so it is
NOT shipped in this folder.  The GUI uses it automatically when

* it is installed on this PC (any family whose name contains "Neue Haas"), or
* its font files (.otf / .ttf / .woff / .woff2) are copied into ``app/web/fonts/``.

Otherwise the text is set in Overused Grotesk, its closest free relative, which ships in
``app/web/fonts/bundled/`` (SIL Open Font License) together with Geist Mono for the numbers.
This module writes the small style sheet that tells the browser which case applies; the
page loads it as ``/static/fonts.css``.
"""
import os
import re
import struct
import subprocess
import zlib

FONT_TYPES = {
    ".woff2": ("woff2", "font/woff2"),
    ".woff": ("woff", "font/woff"),
    ".otf": ("opentype", "font/otf"),
    ".ttf": ("truetype", "font/ttf"),
}
NAME_RE = re.compile(r"^[A-Za-z0-9 _.()+-]+$")

LOCAL_TEXT = "NHG Text Local"
LOCAL_DISPLAY = "NHG Display Local"

# Names under which Neue Haas Grotesk is known when it is installed on a computer.
KNOWN_TEXT = ["Neue Haas Grotesk Text Pro", "Neue Haas Grotesk Text", "NeueHaasGroteskText Pro",
              "neue-haas-grotesk-text"]
KNOWN_DISPLAY = ["Neue Haas Grotesk Display Pro", "Neue Haas Grotesk Display", "NeueHaasGroteskDisp Pro",
                 "Neue Haas Display", "neue-haas-grotesk-display"]
KNOWN_ANY = ["Neue Haas Grotesk", "Neue Haas Unica", "Neue Haas Unica Pro"]
# Free relatives, best first.  Overused Grotesk ships with the GUI (app.css declares its file);
# the others are whatever Helvetica-type font the PC has.
BUNDLED = "Overused Grotesk"
BUNDLED_MONO = "Geist Mono"
STAND_INS = [BUNDLED, "Helvetica Neue", "Helvetica", "Nimbus Sans", "Nimbus Sans L", "TeX Gyre Heros",
             "Liberation Sans", "Arimo", "Arial"]

# weight words in file names, longest first (the widely used files are called e.g. "NeueHaasDisplayMediu.ttf")
WEIGHT_WORDS = [
    ("xxthin", 100), ("ultrathin", 100), ("ultth", 100), ("hairline", 100),
    ("xthin", 150), ("extrathin", 150),
    ("extralight", 250), ("ultralight", 250), ("xlight", 250), ("xlt", 250),
    ("thin", 200),
    ("semibold", 600), ("demibold", 600), ("demi", 600),
    ("extrabold", 800), ("ultrabold", 800), ("xbold", 800), ("heavy", 800),
    ("black", 900), ("blk", 900),
    ("light", 300),
    ("medium", 500), ("mediu", 500),
    ("bold", 700),
    ("roman", 400), ("regular", 400), ("book", 400), ("normal", 400),
]
# Linotype numbers: first digit = weight, second digit 5 = upright / 6 = italic (55 Roman, 56 Italic, 75 Bold ...)
LINOTYPE = {"1": 100, "2": 200, "3": 250, "4": 300, "5": 400, "6": 500, "7": 700, "8": 800, "9": 900}


def _from_name(stem):
    """(weight, italic) guessed from a file name."""
    low = stem.lower()
    italic = bool(re.search(r"italic|oblique", low)) or bool(re.search(r"(?:[-_ ]|\d)it(?:al)?$", low))
    m = re.search(r"(?<!\d)([1-9])([56])(?!\d)", low)
    if m:
        return LINOTYPE[m.group(1)], italic or m.group(2) == "6"
    for word, weight in WEIGHT_WORDS:
        if word in low:
            return weight, italic
    return 400, italic


def _sfnt_tables(data):
    """{tag: bytes} of an OpenType / TrueType file (also inside a .woff). Empty if it cannot be read."""
    out = {}
    try:
        sig = data[:4]
        if sig == b"wOFF":
            num = struct.unpack(">H", data[12:14])[0]
            for i in range(num):
                tag, off, clen, olen = struct.unpack(">4sIII", data[44 + 20 * i:44 + 20 * i + 16])
                if tag in (b"OS/2", b"name"):
                    raw = data[off:off + clen]
                    out[tag] = zlib.decompress(raw) if clen < olen else raw
        elif sig in (b"\x00\x01\x00\x00", b"OTTO", b"true"):
            num = struct.unpack(">H", data[4:6])[0]
            for i in range(num):
                tag, _, off, length = struct.unpack(">4sIII", data[12 + 16 * i:12 + 16 * i + 16])
                if tag in (b"OS/2", b"name"):
                    out[tag] = data[off:off + length]
    except (struct.error, zlib.error, IndexError):
        return {}
    return out


def _family(name_table):
    """Family name stored in the font (typographic family first), or ''."""
    try:
        _, count, string_off = struct.unpack(">HHH", name_table[:6])
        best = {}
        for i in range(count):
            pid, eid, lid, nid, length, off = struct.unpack(">HHHHHH", name_table[6 + 12 * i:18 + 12 * i])
            if nid not in (1, 16):
                continue
            raw = name_table[string_off + off:string_off + off + length]
            text = raw.decode("utf-16-be" if pid in (0, 3) else "latin-1", "replace").strip()
            if text and (nid not in best or pid == 3):
                best[nid] = text
        return best.get(16) or best.get(1) or ""
    except (struct.error, IndexError):
        return ""


def describe(path):
    """What one font file is: {"file", "format", "weight", "italic", "family", "display"} or None."""
    name = os.path.basename(path)
    stem, ext = os.path.splitext(name)
    ext = ext.lower()
    if ext not in FONT_TYPES or not NAME_RE.match(name):
        return None
    weight, italic = _from_name(stem)
    family = ""
    try:
        if os.path.getsize(path) <= 32 * 1024 * 1024 and ext != ".woff2":       # .woff2 is Brotli-packed: name only
            with open(path, "rb") as f:
                tables = _sfnt_tables(f.read())
            os2 = tables.get(b"OS/2")
            if os2 and len(os2) >= 64:
                w = struct.unpack(">H", os2[4:6])[0]
                if 1 <= w <= 1000:
                    weight = w
                italic = bool(struct.unpack(">H", os2[62:64])[0] & 0x01) or italic
            if tables.get(b"name"):
                family = _family(tables[b"name"])
    except OSError:
        return None
    low = (family + " " + stem).lower()
    display = bool(re.search(r"disp|dsp", low))
    return {"file": name, "format": FONT_TYPES[ext][0], "weight": int(weight), "italic": italic,
            "family": family, "display": display}


def local_files(fonts_dir):
    """The usable font files of app/web/fonts, sorted."""
    out = []
    try:
        names = sorted(os.listdir(fonts_dir))
    except OSError:
        return out
    for n in names:
        p = os.path.join(fonts_dir, n)
        if os.path.isfile(p) and not os.path.islink(p):
            d = describe(p)
            if d:
                out.append(d)
    return out


_installed = None


def installed_families():
    """Families installed on this PC whose name contains "Neue Haas" (asked once from fontconfig)."""
    global _installed
    if _installed is None:
        fams = []
        try:
            r = subprocess.run(["fc-list", ":", "family"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                               timeout=8, universal_newlines=True)
            for line in r.stdout.splitlines():
                for fam in line.split(","):
                    fam = fam.strip()
                    if fam and re.search(r"neue\s*haas", fam, re.I) and fam not in fams and '"' not in fam \
                            and "\\" not in fam:
                        fams.append(fam)
        except (OSError, subprocess.SubprocessError):
            fams = []
        _installed = sorted(fams)
    return list(_installed)


def _stack(names):
    seen, out = set(), []
    for n in names:
        if n and n not in seen:
            seen.add(n)
            out.append('"%s"' % n)
    return ", ".join(out) + ", sans-serif"


def stylesheet(fonts_dir):
    """The text of /static/fonts.css."""
    files = local_files(fonts_dir)
    inst = installed_families()
    lines = ["/* Written by the GUI backend (app/uskin/fonts.py) each time the page is opened. */"]
    for d in files:
        fam = LOCAL_DISPLAY if d["display"] else LOCAL_TEXT
        lines.append('@font-face { font-family: "%s"; src: url("/static/fonts/%s") format("%s"); font-weight: %d; '
                     'font-style: %s; font-display: swap; }'
                     % (fam, d["file"], d["format"], d["weight"], "italic" if d["italic"] else "normal"))
    inst_disp = [f for f in inst if re.search(r"disp", f, re.I)]
    inst_text = [f for f in inst if re.search(r"te?xt", f, re.I)]
    inst_other = [f for f in inst if f not in inst_disp and f not in inst_text]
    text = [LOCAL_TEXT, LOCAL_DISPLAY] + inst_text + KNOWN_TEXT + inst_other + inst_disp + KNOWN_DISPLAY + KNOWN_ANY
    disp = [LOCAL_DISPLAY, LOCAL_TEXT] + inst_disp + KNOWN_DISPLAY + inst_other + inst_text + KNOWN_TEXT + KNOWN_ANY
    lines.append(":root {")
    lines.append("  --sans: %s;" % _stack(text + STAND_INS))
    lines.append("  --display: %s;" % _stack(disp + STAND_INS))
    lines.append("}")
    return "\n".join(lines) + "\n"


def report(fonts_dir):
    """For the Settings page: what the browser has been offered."""
    files = local_files(fonts_dir)
    inst = installed_families()
    return {
        "folder": fonts_dir,
        "files": files,
        "installed": inst,
        "candidates": ([LOCAL_TEXT, LOCAL_DISPLAY] if files else []) + inst + KNOWN_TEXT + KNOWN_DISPLAY + KNOWN_ANY,
        "stand_ins": STAND_INS,
        "bundled": BUNDLED, "bundled_mono": BUNDLED_MONO,
    }
