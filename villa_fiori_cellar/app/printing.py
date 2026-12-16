"""Print label sheets straight to the network printer (the Canon in Peter's office) over IPP.

No browser print dialog, no drivers: the add-on draws an A4 PDF itself (vector bars and Helvetica
text, a few kilobytes) and sends it with an IPP Print-Job. If the printer won't take PDF, each page
goes as a 300 dpi JPEG instead, which every AirPrint printer accepts.
"""
from __future__ import annotations

import io
import logging
import struct
from typing import Optional

import httpx

from . import barcode

log = logging.getLogger("cellar.print")

DEFAULT_PRINTER = "ipp://192.168.1.225:631/ipp/print"
MM = 72 / 25.4  # PDF points per millimetre

# Helvetica and Helvetica-Bold advance widths for ASCII 32..126 (1/1000 em), to centre text.
_W = {
    "F1": [278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278, 556, 556, 556, 556, 556,
           556, 556, 556, 556, 556, 278, 278, 584, 584, 584, 556, 1015, 667, 667, 722, 722, 667, 611, 778, 722, 278,
           500, 667, 556, 833, 722, 778, 667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 278, 278, 278, 469,
           556, 333, 556, 556, 500, 556, 556, 278, 556, 556, 222, 222, 500, 222, 833, 556, 556, 556, 556, 333, 500,
           278, 556, 500, 722, 500, 500, 500, 334, 260, 334, 584],
    "F2": [278, 333, 474, 556, 556, 889, 722, 238, 333, 333, 389, 584, 278, 333, 278, 278, 556, 556, 556, 556, 556,
           556, 556, 556, 556, 556, 333, 333, 584, 584, 584, 611, 975, 722, 722, 722, 722, 667, 611, 778, 722, 278,
           556, 722, 611, 833, 722, 778, 667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 333, 278, 333, 584,
           556, 333, 556, 611, 556, 611, 556, 333, 611, 611, 278, 278, 556, 278, 889, 611, 611, 611, 611, 389, 556,
           333, 611, 556, 778, 556, 556, 500, 389, 280, 389, 584],
}

# A4 sheet: three across, 60 x 32 mm, the same layout as the on-screen A4 sheet.
PAGE_W, PAGE_H = 210, 297
LAB_W, LAB_H = 60, 32
GAP_X, GAP_Y = 3, 4
COLS = 3
ROWS = 7
LEFT = (PAGE_W - (COLS * LAB_W + (COLS - 1) * GAP_X)) / 2
TOP = (PAGE_H - (ROWS * LAB_H + (ROWS - 1) * GAP_Y)) / 2
PER_PAGE = COLS * ROWS


def _width_char(c: str) -> str:
    import unicodedata
    base = unicodedata.normalize("NFKD", c)[0]
    return base if 32 <= ord(base) <= 126 else "n"


def _text_width(s: str, font: str, size: float) -> float:
    w = _W[font]
    return sum(w[ord(_width_char(c)) - 32] for c in s) * size / 1000


def _plain(s: str) -> str:
    """Keep what Helvetica's WinAnsi encoding can print (Rosé, ·, ’); fold anything else."""
    import unicodedata
    out = []
    for c in s or "":
        try:
            c.encode("cp1252")
            out.append(c if ord(c) >= 32 else " ")
            continue
        except UnicodeEncodeError:
            pass
        base = "".join(x for x in unicodedata.normalize("NFKD", c) if not unicodedata.combining(x))
        out.append(base if base and all(32 <= ord(x) <= 126 for x in base) else "?")
    return "".join(out)


def _fit(s: str, font: str, size: float, max_w: float) -> str:
    if _text_width(s, font, size) <= max_w:
        return s
    while s and _text_width(s + "...", font, size) > max_w:
        s = s[:-1]
    return s.rstrip() + "..."


def _esc(s: str) -> str:
    return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _label_ops(it: dict, x0: float, y0: float) -> list[str]:
    """PDF drawing operators for one label whose top-left corner is (x0, y0) in mm from the page top-left."""
    ops = []
    # PDF origin is bottom-left; convert.
    def X(mm): return mm * MM
    def Y(mm): return (PAGE_H - mm) * MM
    cx = x0 + LAB_W / 2
    inner = (LAB_W - 6) * MM
    # dashed cut line
    ops.append(f"q 0.73 G 0.5 w [2 2] 0 d {X(x0):.2f} {Y(y0 + LAB_H):.2f} {LAB_W * MM:.2f} {LAB_H * MM:.2f} re S Q")

    def text(s, font, size, y_mm):
        s = _fit(_plain(s), font, size, inner)
        w = _text_width(s, font, size)
        ops.append(f"BT /{font} {size} Tf {X(cx) - w / 2:.2f} {Y(y_mm):.2f} Td ({_esc(s)}) Tj ET")

    text(it["depot"], "F2", 11, y0 + 6.3)
    text(it["name"], "F1", 10, y0 + 10.6)
    # barcode, centred, at most 46 mm wide and 9 mm tall
    widths = [int(w) for w in barcode.code128b_widths(it["code"])]
    modules = sum(widths)
    module = min(0.33, 46 / modules)       # mm per module; 0.33 mm scans easily
    bw = modules * module
    bx = cx - bw / 2
    btop, bh = y0 + 12.4, 9.5
    x = bx
    rects = []
    for i, w in enumerate(widths):
        if i % 2 == 0:
            rects.append(f"{X(x):.3f} {Y(btop + bh):.3f} {w * module * MM:.3f} {bh * MM:.3f} re")
        x += w * module
    ops.append("0 g " + " ".join(rects) + " f")
    text(it["code"] + " \u00b7 " + it["kind_label"] + (" \u00b7 " + it["room"] if it.get("room") else ""), "F1", 7, y0 + 27)
    return ops


def label_pdf(items: list[dict]) -> bytes:
    """An A4 PDF of the labels, 21 to a page."""
    pages = [items[i:i + PER_PAGE] for i in range(0, len(items), PER_PAGE)] or [[]]
    objs: list[bytes] = []          # objects 1..n, filled in order

    def add(b: bytes) -> int:
        objs.append(b)
        return len(objs)

    add(b"")  # 1: catalog, filled later
    add(b"")  # 2: pages, filled later
    f1 = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
    f2 = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>")
    kids = []
    for page in pages:
        ops = []
        for n, it in enumerate(page):
            r, c = divmod(n, COLS)
            ops += _label_ops(it, LEFT + c * (LAB_W + GAP_X), TOP + r * (LAB_H + GAP_Y))
        stream = "\n".join(ops).encode("cp1252")
        content = add(b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream")
        kids.append(add(
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %.2f %.2f] /Contents %d 0 R "
            b"/Resources << /Font << /F1 %d 0 R /F2 %d 0 R >> >> >>"
            % (PAGE_W * MM, PAGE_H * MM, content, f1, f2)))
    objs[0] = b"<< /Type /Catalog /Pages 2 0 R >>"
    objs[1] = b"<< /Type /Pages /Kids [%s] /Count %d >>" % (b" ".join(b"%d 0 R" % k for k in kids), len(kids))
    out = io.BytesIO()
    out.write(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = []
    for i, body in enumerate(objs, 1):
        offsets.append(out.tell())
        out.write(b"%d 0 obj\n" % i + body + b"\nendobj\n")
    xref = out.tell()
    out.write(b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1))
    for o in offsets:
        out.write(b"%010d 00000 n \n" % o)
    out.write(b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref))
    return out.getvalue()


def label_jpegs(items: list[dict], dpi: int = 300) -> list[bytes]:
    """The same pages as JPEGs, for a printer that won't take PDF."""
    from PIL import Image, ImageDraw, ImageFont
    px = dpi / 25.4
    pages = [items[i:i + PER_PAGE] for i in range(0, len(items), PER_PAGE)] or [[]]

    def font(size_pt, bold=False):
        size = round(size_pt / 72 * dpi)
        for name in (["DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf"] if bold else ["DejaVuSans.ttf", "LiberationSans-Regular.ttf"]):
            try:
                return ImageFont.truetype(name, size)
            except OSError:
                pass
        return ImageFont.load_default(size=size)

    fb, fr, fs = font(11, True), font(10), font(7)
    out = []
    for page in pages:
        im = Image.new("L", (round(PAGE_W * px), round(PAGE_H * px)), 255)
        d = ImageDraw.Draw(im)
        for n, it in enumerate(page):
            r, c = divmod(n, COLS)
            x0, y0 = LEFT + c * (LAB_W + GAP_X), TOP + r * (LAB_H + GAP_Y)
            cx = (x0 + LAB_W / 2) * px
            d.rectangle([x0 * px, y0 * px, (x0 + LAB_W) * px, (y0 + LAB_H) * px], outline=190, width=2)
            for s, f, y in ((it["depot"], fb, 6.3), (it["name"], fr, 10.6),
                            (it["code"] + " \u00b7 " + it["kind_label"] + (" \u00b7 " + it["room"] if it.get("room") else ""), fs, 27)):
                d.text((cx, (y0 + y) * px), _plain(s), font=f, fill=0, anchor="ms")
            widths = [int(w) for w in barcode.code128b_widths(it["code"])]
            module = min(0.33, 46 / sum(widths))
            x = (x0 + LAB_W / 2 - sum(widths) * module / 2) * px
            for i, w in enumerate(widths):
                if i % 2 == 0:
                    d.rectangle([round(x), round((y0 + 12.4) * px), round(x + w * module * px) - 1, round((y0 + 21.9) * px)], fill=0)
                x += w * module * px
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=90, dpi=(dpi, dpi))
        out.append(buf.getvalue())
    return out


# --------------------------------------------------------------------------- IPP

def _attr(tag: int, name: str, value: bytes | str | int) -> bytes:
    if isinstance(value, int):
        v = struct.pack(">i", value)
    elif isinstance(value, str):
        v = value.encode()
    else:
        v = value
    n = name.encode()
    return struct.pack(">BH", tag, len(n)) + n + struct.pack(">H", len(v)) + v


def _request(op: int, uri: str, extra_op: bytes = b"", job: bytes = b"", req_id: int = 1) -> bytes:
    b = struct.pack(">BBHI", 2, 0, op, req_id) + b"\x01"
    b += _attr(0x47, "attributes-charset", "utf-8")
    b += _attr(0x48, "attributes-natural-language", "en")
    b += _attr(0x45, "printer-uri", uri)
    b += _attr(0x42, "requesting-user-name", "Cellar")
    b += extra_op
    if job:
        b += b"\x02" + job
    return b + b"\x03"


def _parse(resp: bytes) -> tuple[int, dict[str, list]]:
    status = struct.unpack(">H", resp[2:4])[0]
    attrs: dict[str, list] = {}
    i, last = 8, None
    while i < len(resp):
        tag = resp[i]; i += 1
        if tag == 0x03:
            break
        if tag < 0x10:
            continue                       # a new group
        nlen = struct.unpack(">H", resp[i:i + 2])[0]; i += 2
        name = resp[i:i + nlen].decode(errors="replace"); i += nlen
        vlen = struct.unpack(">H", resp[i:i + 2])[0]; i += 2
        val = resp[i:i + vlen]; i += vlen
        if name:
            last = name
        if last is None:
            continue
        if tag in (0x21, 0x23) and vlen == 4:
            v = struct.unpack(">i", val)[0]
        elif tag >= 0x40:
            v = val.decode(errors="replace")
        else:
            v = val
        attrs.setdefault(last, []).append(v)
    return status, attrs


def _http_url(uri: str) -> str:
    if uri.startswith("ipps://"):
        return "https://" + uri[7:]
    if uri.startswith("ipp://"):
        rest = uri[6:]
        host = rest.split("/", 1)[0]
        if ":" not in host:
            rest = host + ":631" + rest[len(host):]
        return "http://" + rest
    return uri


async def _post(uri: str, body: bytes) -> tuple[int, dict]:
    url = _http_url(uri)
    host = url.split("//", 1)[1].split("/", 1)[0].split(":")[0]
    try:
        async with httpx.AsyncClient(timeout=60, verify=False) as c:
            r = await c.post(url, content=body, headers={"Content-Type": "application/ipp"})
    except (httpx.ConnectError, httpx.ConnectTimeout):
        raise RuntimeError(f"can't reach the printer at {host}. Is it switched on?") from None
    except httpx.TimeoutException:
        raise RuntimeError(f"the printer at {host} stopped answering") from None
    if r.status_code >= 400:
        raise RuntimeError(f"the printer at {host} answered HTTP {r.status_code}")
    return _parse(r.content)


async def printer_info(uri: str) -> dict:
    req = _request(0x000B, uri, _attr(0x44, "requested-attributes", "printer-make-and-model")
                   + _attr(0x44, "", "document-format-supported") + _attr(0x44, "", "printer-state")
                   + _attr(0x44, "", "printer-state-message") + _attr(0x44, "", "printer-name"))
    status, a = await _post(uri, req)
    if status >= 0x0400:
        raise RuntimeError(f"printer said 0x{status:04x}")
    return {
        "model": (a.get("printer-make-and-model") or [""])[0],
        "name": (a.get("printer-name") or [""])[0],
        "formats": a.get("document-format-supported", []),
        "state": {3: "idle", 4: "printing", 5: "stopped"}.get((a.get("printer-state") or [0])[0], "unknown"),
        "message": (a.get("printer-state-message") or [""])[0],
    }


async def print_labels(uri: str, items: list[dict], job_name: str = "Cellar labels") -> dict:
    info = await printer_info(uri)
    if info["state"] == "stopped":
        raise RuntimeError("the printer is stopped" + (f": {info['message']}" if info["message"] else ""))
    job_attrs = _attr(0x44, "media", "iso_a4_210x297mm") + _attr(0x44, "sides", "one-sided")
    if "application/pdf" in info["formats"]:
        docs = [("application/pdf", label_pdf(items))]
    elif "image/jpeg" in info["formats"]:
        docs = [("image/jpeg", j) for j in label_jpegs(items)]
    else:
        raise RuntimeError("the printer takes neither PDF nor JPEG (" + ", ".join(info["formats"]) + ")")
    jobs = []
    for n, (fmt, data) in enumerate(docs, 1):
        name = job_name if len(docs) == 1 else f"{job_name} ({n} of {len(docs)})"
        req = _request(0x0002, uri, _attr(0x42, "job-name", name) + _attr(0x49, "document-format", fmt),
                       job_attrs, req_id=n + 1)
        status, a = await _post(uri, req + data)
        if status >= 0x0400:
            raise RuntimeError(f"the printer refused the job (0x{status:04x})")
        jobs.append((a.get("job-id") or [None])[0])
        log.info("Printed %s to %s as %s (%d bytes), job %s", name, uri, fmt, len(data), jobs[-1])
    pages = -(-len(items) // PER_PAGE)
    return {"ok": True, "printer": info["model"] or info["name"], "format": docs[0][0], "pages": pages,
            "labels": len(items), "jobs": jobs}
