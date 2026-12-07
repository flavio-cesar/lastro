"""The brand kit: the token contract the pages rely on, the fonts and licences in the package, AA contrast."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from fnmatch import fnmatch
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
BRAND = REPO / "src" / "lastro" / "brand"

CONTRACT = (
    ["--lt-bg", "--lt-surface", "--lt-surface-2", "--lt-surface-3", "--lt-text", "--lt-text-2", "--lt-muted",
     "--lt-line", "--lt-accent", "--lt-accent-text", "--lt-danger", "--lt-warn", "--lt-ok", "--lt-focus"]
    + [f"--lt-fam-{i}" for i in range(1, 9)]
    + ["--lt-font-ui", "--lt-font-read", "--lt-font-mono"]
    + [f"--lt-fs-{i}" for i in range(1, 7)]
    + ["--lt-radius-s", "--lt-radius-m", "--lt-radius-l", "--lt-shadow-1", "--lt-shadow-2", "--lt-ease", "--lt-dur"]
)
# Colours that change with the theme: both blocks must set them.
THEMED = [name for name in CONTRACT if not name.startswith(("--lt-font", "--lt-fs", "--lt-radius", "--lt-ease", "--lt-dur"))]

FONTS = ["atkinson-hyperlegible-next.woff2", "literata.woff2", "literata-italic.woff2", "atkinson-hyperlegible-mono.woff2"]
LICENCES = ["OFL-atkinson-hyperlegible-next.txt", "OFL-literata.txt", "OFL-atkinson-hyperlegible-mono.txt"]


def blocks() -> dict[str, dict[str, str]]:
    css = re.sub(r"/\*.*?\*/", "", (BRAND / "tokens.css").read_text(encoding="utf-8"), flags=re.S)
    found = {}
    for selector, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
        found[selector.strip()] = dict(re.findall(r"(--[\w-]+)\s*:\s*([^;]+);", body))
    return found


def luminance(hex_colour: str) -> float:
    h = hex_colour.strip().lstrip("#")
    channels = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    lin = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def contrast(a: str, b: str) -> float:
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def test_tokens_define_the_whole_contract_in_both_themes():
    found = blocks()
    light, dark = found[":root"], found['[data-theme="dark"]']
    assert not [name for name in CONTRACT if name not in light]
    assert not [name for name in THEMED if name not in dark]


def test_fonts_and_licences_are_in_the_package():
    fonts = BRAND / "fonts"
    for name in FONTS:
        data = (fonts / name).read_bytes()
        assert data[:4] == b"wOF2", name
    for name in LICENCES:
        assert "SIL Open Font License" in (fonts / name).read_text(encoding="utf-8")
    face = (fonts / "fonts.css").read_text(encoding="utf-8")
    assert sorted(re.findall(r'url\("([^"]+)"\)', face)) == sorted(FONTS)
    assert "Lucide" in (BRAND / "LICENSE-lucide.txt").read_text(encoding="utf-8")

    # Python 3.10 has no tomllib: read the one line of package-data by hand.
    line = re.search(r'^"lastro\.brand"\s*=\s*\[(.*)\]', (REPO / "pyproject.toml").read_text(encoding="utf-8"), re.M)
    patterns = re.findall(r'"([^"]+)"', line.group(1))
    shipped = [p.relative_to(BRAND).as_posix() for p in BRAND.rglob("*") if p.is_file() and p.suffix != ".py"]
    assert not [p for p in shipped if not any(fnmatch(p, pattern) for pattern in patterns)]


def test_logo_and_icon_sprite_parse():
    for svg in (BRAND / "logo").glob("*.svg"):
        ET.parse(svg)
    ids = {s.get("id") for s in ET.parse(BRAND / "icons.svg").getroot()}
    for wanted in ["i-decisions", "i-reader", "i-map", "i-law", "i-decision", "i-state", "i-memory", "i-file",
                   "i-agent", "i-conflict", "i-superseded", "i-duplicate", "i-blocking", "i-important",
                   "i-open-reader", "i-show-map", "i-edit", "i-save", "i-back", "i-search", "i-filter",
                   "i-theme-light", "i-theme-dark", "i-ok", "i-option-a", "i-option-b", "i-lastro"]:
        assert wanted in ids, wanted


@pytest.mark.parametrize("theme", [":root", '[data-theme="dark"]'])
def test_text_pairs_meet_aa(theme):
    t = {**blocks()[":root"], **blocks()[theme]}
    weak = []
    for surface in ["--lt-bg", "--lt-surface", "--lt-surface-2", "--lt-surface-3"]:
        for ink in ["--lt-text", "--lt-text-2", "--lt-muted", "--lt-danger", "--lt-warn", "--lt-ok", "--lt-accent"]:
            if contrast(t[ink], t[surface]) < 4.5:
                weak.append((ink, surface, round(contrast(t[ink], t[surface]), 2)))
        for mark in ["--lt-focus"] + [f"--lt-fam-{i}" for i in range(1, 9)]:
            if contrast(t[mark], t[surface]) < 3:
                weak.append((mark, surface, round(contrast(t[mark], t[surface]), 2)))
    if contrast(t["--lt-accent-text"], t["--lt-accent"]) < 4.5:
        weak.append(("--lt-accent-text", "--lt-accent", round(contrast(t["--lt-accent-text"], t["--lt-accent"]), 2)))
    assert not weak
