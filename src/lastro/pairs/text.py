"""Words and quotes, compared the same way by every step of the pair work.

Content words are the words of a text, lowercased, without accents, without
the short list of empty words below (articles, prepositions, and on purpose
the polarity words "sempre/nunca/always/never", so that "always X" and
"never X" look alike), a final "s" taken off words longer than four letters.
"""

from __future__ import annotations

import re
import unicodedata

from lastro.schema.contracts import normalize_text, strip_markdown

# Accents are taken off before this list is used.
STOPWORDS = frozenset("""
a o as os um uma uns umas de da do das dos em na no nas nos num numa por pelo pela pelos pelas para pra pro
com sem e ou que se ser sao foi era esta este isso isto essa esse aquele aquela ao aos como mais mas muito ja
so tambem quando onde seu sua seus suas ele ela eles elas lhe nao sim sempre nunca todo toda todos todas cada
ate apos antes depois entre sobre ter tem vai vao fica ficam deve devem pode podem agente agentes regra
the an of to in on at for with without and or is are be been was were it its this that these those by from as
not no never always do does did only also any each every all their there than then into before after must
should can may will agent agents rule
""".split())

_WORD = re.compile(r"[a-z0-9]+")
_LEAD = re.compile(r"^\W+")
_TRAIL = re.compile(r"\W+$")


def plain(text: str) -> str:
    """Lowercase, no accents, no emphasis markers."""
    decomposed = unicodedata.normalize("NFKD", strip_markdown(text).casefold())
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def stem(word: str) -> str:
    return word[:-1] if len(word) > 4 and word.endswith("s") else word


def content_words(text: str) -> frozenset[str]:
    words = set()
    for word in _WORD.findall(plain(text)):
        if word in STOPWORDS or (len(word) < 3 and not word.isdigit()):
            continue
        words.add(stem(word))
    return frozenset(words)


def quote_key(quote: str) -> str:
    """What two quotes share when they are the same text: words in order, case, list marks and end punctuation aside."""
    text = normalize_text(strip_markdown(quote)).casefold()
    return _TRAIL.sub("", _LEAD.sub("", text))


def jaccard(a: frozenset[str], b: frozenset[str]) -> float:
    if not a or not b:
        return 0.0
    shared = len(a & b)
    return shared / (len(a) + len(b) - shared)


def overlap(a: frozenset[str], b: frozenset[str]) -> float:
    """How much of the smaller set is in the other one (1.0: one holds the other)."""
    if not a or not b:
        return 0.0
    return len(a & b) / min(len(a), len(b))
