"""Code 128 (set B) barcodes drawn as SVG, for shelf labels.

No external library: the shelf codes are short ASCII strings (VFC-S0001),
which set B covers, and the Zebra scanner reads Code 128 by default.
"""
from __future__ import annotations

PATTERNS = (
    "212222 222122 222221 121223 121322 131222 122213 122312 132212 221213 "
    "221312 231212 112232 122132 122231 113222 123122 123221 223211 221132 "
    "221231 213212 223112 312131 311222 321122 321221 312212 322112 322211 "
    "212123 212321 232121 111323 131123 131321 112313 132113 132311 211313 "
    "231113 231311 112133 112331 132131 113123 113321 133121 313121 211331 "
    "231131 213113 213311 213131 311123 311321 331121 312113 312311 332111 "
    "314111 221411 431111 111224 111422 121124 121421 141122 141221 112214 "
    "112412 122114 122411 142112 142211 241211 221114 413111 241112 134111 "
    "111242 121142 121241 114212 124112 124211 411212 421112 421211 212141 "
    "214121 412121 111143 111341 131141 114113 114311 411113 411311 113141 "
    "114131 311141 411131 211412 211214 211232"
).split()
STOP = "2331112"
START_B = 104


def code128b_widths(text: str) -> str:
    """Bar/space widths (in modules) for `text`, start to stop, quiet zones excluded."""
    values = []
    for ch in text:
        v = ord(ch) - 32
        if not 0 <= v <= 95:
            raise ValueError(f"Character {ch!r} cannot be encoded in Code 128 set B")
        values.append(v)
    checksum = (START_B + sum((i + 1) * v for i, v in enumerate(values))) % 103
    return PATTERNS[START_B] + "".join(PATTERNS[v] for v in values) + PATTERNS[checksum] + STOP


def svg(text: str, module: float = 2.0, height: float = 60.0, quiet: int = 10) -> str:
    """An SVG of the barcode. `module` is the narrowest bar width in SVG units."""
    widths = code128b_widths(text)
    total = sum(int(w) for w in widths) + 2 * quiet
    x = quiet * module
    bars = []
    for i, w in enumerate(widths):
        width = int(w) * module
        if i % 2 == 0:  # even positions are bars, odd are spaces
            bars.append(f'<rect x="{x:g}" y="0" width="{width:g}" height="{height:g}"/>')
        x += width
    w_total = total * module
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w_total:g} {height:g}" '
        f'width="{w_total:g}" height="{height:g}" shape-rendering="crispEdges" '
        f'role="img" aria-label="Barcode {text}"><rect width="100%" height="100%" fill="#fff"/>'
        f'<g fill="#000">{"".join(bars)}</g></svg>'
    )
