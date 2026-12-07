"""Rebuild the fonts in src/lastro/brand/fonts/ from the official variable files.

Download these from github.com/google/fonts into one folder, under the short names shown:

    ofl/atkinsonhyperlegiblenext/AtkinsonHyperlegibleNext[wght].ttf   -> next.ttf   (+ OFL.txt -> next-OFL.txt)
    ofl/atkinsonhyperlegiblemono/AtkinsonHyperlegibleMono[wght].ttf   -> mono.ttf   (+ OFL.txt -> mono-OFL.txt)
    ofl/literata/Literata[opsz,wght].ttf                              -> lit.ttf    (+ OFL.txt -> lit-OFL.txt)
    ofl/literata/Literata-Italic[opsz,wght].ttf                       -> lit-i.ttf

then run (needs fonttools and brotli, not project dependencies):

    python tools/brand_fonts.py <download-dir> src/lastro/brand/fonts

Each font keeps its weight axis, Literata is fixed at the text optical size, and every file is cut
to Latin with all Portuguese accents and typographic punctuation, as woff2.
"""
import shutil
import sys
from pathlib import Path

from fontTools import subset
from fontTools.ttLib import TTFont
from fontTools.varLib import instancer

src, out = Path(sys.argv[1]), Path(sys.argv[2])
out.mkdir(parents=True, exist_ok=True)

# Basic Latin, Latin-1 (all Portuguese accents), Latin Extended-A, typographic punctuation, arrows used in text.
UNICODES = "U+0020-007E,U+00A0-00FF,U+0100-017F,U+0131,U+0152-0153,U+02BB-02BC,U+02C6,U+02DA,U+02DC,U+2000-206F,U+20AC,U+2122,U+2190-2193,U+2212,U+2215"

JOBS = [
    # (source, output, axis limits)
    ("next.ttf", "atkinson-hyperlegible-next.woff2", {"wght": (300, 800)}),
    ("mono.ttf", "atkinson-hyperlegible-mono.woff2", {"wght": (400, 700)}),
    ("lit.ttf", "literata.woff2", {"opsz": 12, "wght": (400, 700)}),
    ("lit-i.ttf", "literata-italic.woff2", {"opsz": 12, "wght": (400, 700)}),
]

for name, target, limits in JOBS:
    font = TTFont(src / name)
    font = instancer.instantiateVariableFont(font, limits)
    tmp = out / (target + ".tmp.ttf")
    font.save(tmp)
    options = subset.Options()
    options.flavor = "woff2"
    options.layout_features = ["*"]
    options.name_IDs = ["*"]
    options.notdef_outline = True
    options.unicodes = subset.parse_unicodes(UNICODES)
    sub = subset.Subsetter(options)
    f = subset.load_font(str(tmp), options)
    sub.populate(unicodes=options.unicodes)
    sub.subset(f)
    subset.save_font(f, str(out / target), options)
    f.close()
    tmp.unlink()
    print(target, (out / target).stat().st_size)

for lic, target in [("next-OFL.txt", "OFL-atkinson-hyperlegible-next.txt"),
                    ("mono-OFL.txt", "OFL-atkinson-hyperlegible-mono.txt"),
                    ("lit-OFL.txt", "OFL-literata.txt")]:
    shutil.copyfile(src / lic, out / target)
