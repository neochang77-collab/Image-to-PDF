"""Conversion engine: Pillow decode + a small built-in PDF writer. Heavy imports are lazy so the UI opens instantly."""
import os, re, io, zlib, struct
from dataclasses import dataclass, field

UNITS = {"inches": 1.0, "cm": 1 / 2.54, "mm": 1 / 25.4}   # -> inches
EXTS = (".bmp", ".gif", ".jpg", ".jpeg", ".jfif", ".png", ".tif", ".tiff",
        ".webp", ".avif", ".heic", ".heif", ".dng")


@dataclass
class Options:
    match_size: bool = True          # "Match Image Size +" (page = image + margins)
    page_w: float = 8.5              # inches
    page_h: float = 11.0
    shrink: bool = True
    enlarge: bool = True
    margins: tuple = (0.0, 0.0, 0.0, 0.0)   # top, left, bottom, right (inches)
    out_folder: str = ""             # "" -> folder of first image
    single: bool = True
    single_name: str = "output"
    keep_ext: bool = True            # multiple mode: name.jpg.pdf
    centered: bool = True
    exif: bool = True
    convert: bool = False
    convert_mode: str = "CMYK"       # or "BW"
    limit_dpi: bool = False
    dpi: int = 300
    quality: int = 100


def natural_key(s):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", s)]


def layout(iw, ih, o):
    """iw/ih = image size in inches. Returns page_w, page_h, x, y_top, draw_w, draw_h (inches)."""
    t, l, b, r = o.margins
    if o.match_size:
        return iw + l + r, ih + t + b, l, t, iw, ih
    pw, ph = o.page_w, o.page_h
    aw, ah = max(pw - l - r, 0.01), max(ph - t - b, 0.01)
    s = 1.0
    if (iw > aw or ih > ah) and o.shrink:
        s = min(aw / iw, ah / ih)
    elif iw < aw and ih < ah and o.enlarge:
        s = min(aw / iw, ah / ih)
    dw, dh = iw * s, ih * s
    if o.centered:
        return pw, ph, l + (aw - dw) / 2, t + (ah - dh) / 2, dw, dh
    return pw, ph, l, t, dw, dh


def _dpi_of(im):
    d = im.info.get("dpi")
    if d and d[0] and d[1] and d[0] > 1:
        return float(d[0]), float(d[1])
    return 96.0, 96.0


LOSSLESS_FMT = {"PNG", "BMP", "TIFF", "GIF"}
ROT = {1: 0, 3: 180, 6: -90, 8: 90}        # EXIF orientations applied losslessly via the page matrix
LOSSY_REENCODE_Q = 90                       # WebP/HEIC/AVIF -> JPEG when no explicit quality is set


def _open(path, o):
    """Lazy open (no pixel decode). Returns (im, format, dpi_x, dpi_y, exif_orientation)."""
    from PIL import Image
    ext = os.path.splitext(path)[1].lower()
    if ext in (".heic", ".heif"):
        try:
            import pillow_heif; pillow_heif.register_heif_opener()
        except Exception:
            pass
    if ext == ".avif":
        try:
            import pillow_avif  # noqa
        except Exception:
            pass
    im = Image.open(path)
    dx, dy = _dpi_of(im)
    orient = 1
    if o.exif:
        try:
            orient = int(im.getexif().get(274, 1) or 1)
        except Exception:
            orient = 1
    return im, im.format, dx, dy, orient


# ------------------------------------------------------------------ minimal PDF writer
def _n(v):
    s = f"{v:.4f}".rstrip("0").rstrip(".")
    return s if s not in ("", "-0") else "0"


class Pdf:
    """Streaming PDF 1.5 writer: binary streams (no ASCII85), no per-page overhead, shared ICC profiles."""
    def __init__(self, path, creator="Image to PDF"):
        self.f = open(path, "wb"); self.f.write(b"%PDF-1.5\n%\xe2\xe3\xcf\xd3\n")
        self.off, self.next, self.kids, self.icc = {}, 4, [], {}
        self.creator = creator

    def _alloc(self):
        i = self.next; self.next += 1; return i

    def obj(self, body, stream=None, oid=None):
        oid = oid or self._alloc(); self.off[oid] = self.f.tell()
        if stream is None:
            self.f.write(b"%d 0 obj\n%s\nendobj\n" % (oid, body))
        else:
            self.f.write(b"%d 0 obj\n<<%s/Length %d>>\nstream\n" % (oid, body, len(stream)))
            self.f.write(stream); self.f.write(b"\nendstream\nendobj\n")
        return oid

    def icc_profile(self, data, n):
        key = (hash(data), n)
        if key not in self.icc:
            self.icc[key] = self.obj(b"/N %d/Filter/FlateDecode" % n, zlib.compress(data, 9))
        return self.icc[key]

    def page(self, w_pt, h_pt, xobj_id, matrix):
        content = ("q %s cm /I Do Q" % " ".join(_n(v) for v in matrix)).encode()
        cid = self.obj(b"", content)
        pid = self.obj(b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 %s %s]/Contents %d 0 R"
                       b"/Resources<</XObject<</I %d 0 R>>>>>>" % (_n(w_pt).encode(), _n(h_pt).encode(), cid, xobj_id))
        self.kids.append(pid)

    def close(self):
        self.obj(b"<</Type/Pages/Count %d/Kids[%s]>>" % (len(self.kids), b" ".join(b"%d 0 R" % k for k in self.kids)), oid=2)
        self.obj(b"<</Type/Catalog/Pages 2 0 R>>", oid=1)
        self.obj(b"<</Creator(%s)/Producer(%s)>>" % (self.creator.encode(), self.creator.encode()), oid=3)
        x = self.f.tell(); size = self.next
        self.f.write(b"xref\n0 %d\n0000000000 65535 f \n" % size)
        for i in range(1, size):
            self.f.write(b"%010d 00000 n \n" % self.off[i])
        self.f.write(b"trailer\n<</Size %d/Root 1 0 R/Info 3 0 R>>\nstartxref\n%d\n%%%%EOF\n" % (size, x))
        self.f.close()

    def abort(self):
        try: self.f.close()
        except Exception: pass


def _image_obj(pdf, w, h, cs, bpc, flt, data, parms=b"", extra=b""):
    d = b"/Type/XObject/Subtype/Image/Width %d/Height %d/ColorSpace%s/BitsPerComponent %d/Filter%s%s%s" % (
        w, h, cs, bpc, flt, (b"/DecodeParms" + parms) if parms else b"", extra)
    return pdf.obj(d, data)


# ------------------------------------------------------------------ JPEG: copy bytes, drop metadata
_SOS_END = re.compile(rb"\xff[\x01-\xcf\xd8-\xfe]")
_SRGB_MARK = (b"sRGB IEC61966", b"sRGB built-in")


def _jpeg_clean(data):
    """Rebuild a JPEG keeping only what decoding needs (tables, frame, scans, Adobe marker).
    Drops EXIF/XMP/thumbnails/comments and any trailing data (e.g. HDR gain maps, MPF extra images).
    Returns (bytes, width, height, ncomp, icc_bytes_or_None) or None if not a plain DCT JPEG."""
    if data[:2] != b"\xff\xd8":
        return None
    out, pos, n = [b"\xff\xd8"], 2, len(data)
    sof = None; icc = {}
    while pos + 4 <= n:
        if data[pos] != 0xFF:
            return None
        m = data[pos + 1]
        if m == 0xFF: pos += 1; continue
        if m == 0xD9: break
        if m == 0x01 or 0xD0 <= m <= 0xD7: pos += 2; continue
        ln = (data[pos + 2] << 8) | data[pos + 3]; seg = data[pos:pos + 2 + ln]
        if m in (0xC0, 0xC1, 0xC2):
            if seg[4] != 8: return None                        # 12-bit not supported by PDF viewers
            sof = ((seg[7] << 8) | seg[8], (seg[5] << 8) | seg[6], seg[9]); out.append(seg)
        elif m in (0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
            return None                                        # lossless / arithmetic / hierarchical
        elif m == 0xE2 and seg[4:16] == b"ICC_PROFILE\x00":
            icc[seg[16]] = seg[18:]
        elif m == 0xEE:                                        # Adobe APP14: needed for CMYK/YCCK/RGB flags
            if seg[4:9] == b"Adobe": out.append(seg)
        elif 0xE0 <= m <= 0xEF or m == 0xFE:
            pass                                               # EXIF, XMP, JFIF, MPF, comments ...
        elif m == 0xDA:
            out.append(seg); st = pos + 2 + ln
            e = _SOS_END.search(data, st); e = e.start() if e else n
            out.append(data[st:e]); pos = e; continue
        else:
            out.append(seg)
        pos += 2 + ln
    if sof is None:
        return None
    out.append(b"\xff\xd9")
    prof = b"".join(icc[k] for k in sorted(icc)) if icc else None
    return b"".join(out), sof[0], sof[1], sof[2], prof


def _icc_for(pdf, prof, ncomp):
    if not prof or len(prof) < 128 or any(mk in prof[:400] for mk in _SRGB_MARK):
        return None
    sig = {1: b"GRAY", 3: b"RGB ", 4: b"CMYK"}.get(ncomp)
    if prof[16:20] != sig:
        return None
    return b"[/ICCBased %d 0 R]" % pdf.icc_profile(prof, ncomp)


def _jpeg_xobject(pdf, raw):
    r = _jpeg_clean(raw)
    if r is None:
        return None
    data, w, h, nc, prof = r
    if nc not in (1, 3, 4):
        return None
    cs = _icc_for(pdf, prof, nc) or {1: b"/DeviceGray", 3: b"/DeviceRGB", 4: b"/DeviceCMYK"}[nc]
    extra = b"/Decode[1 0 1 0 1 0 1 0]" if nc == 4 else b""       # Adobe CMYK JPEGs are stored inverted
    z = zlib.compress(data, 9)
    if len(z) < len(data) * 0.99:                                  # deflate over DCT, only when it really helps
        return _image_obj(pdf, w, h, cs, 8, b"[/FlateDecode/DCTDecode]", z, extra=extra)
    return _image_obj(pdf, w, h, cs, 8, b"/DCTDecode", data, extra=extra)


# ------------------------------------------------------------------ raster: smallest faithful encoding
def _png_idat(im):
    """Let Pillow's optimising PNG encoder produce adaptive-filtered Flate data; reuse it as PDF /Predictor 15."""
    buf = io.BytesIO(); im.save(buf, "PNG", optimize=True, compress_level=9)
    b = buf.getvalue(); pos, idat, bd = 8, [], 8
    while pos < len(b):
        ln = struct.unpack(">I", b[pos:pos + 4])[0]; typ = b[pos + 4:pos + 8]
        if typ == b"IHDR": bd = b[pos + 16]
        elif typ == b"IDAT": idat.append(b[pos + 8:pos + 8 + ln])
        pos += 12 + ln
    return b"".join(idat), bd


def _g4(im1):
    """CCITT Group 4 data for a 1-bit image (via libtiff), or None."""
    from PIL import Image
    try:
        buf = io.BytesIO(); im1.save(buf, "TIFF", compression="group4"); raw = buf.getvalue()
        t = Image.open(io.BytesIO(raw)); offs, cnts = t.tag_v2[273], t.tag_v2[279]
        if not isinstance(offs, tuple): offs, cnts = (offs,), (cnts,)
        return b"".join(raw[o:o + c] for o, c in zip(offs, cnts)), t.tag_v2.get(262, 1)
    except Exception:
        return None


def _jpeg_from_pil(im, q):
    buf = io.BytesIO(); im.save(buf, "JPEG", quality=q, optimize=True); return buf.getvalue()


def _raster_xobject(pdf, im, o, fmt, orient, dw_in, dh_in):
    from PIL import Image, ImageOps, ImageChops
    if o.exif and orient != 1:
        im = ImageOps.exif_transpose(im)
    icc = im.info.get("icc_profile")
    if im.mode in ("RGBA", "LA") or "transparency" in im.info:      # flatten on white
        rgba = im.convert("RGBA"); bg = Image.new("RGB", rgba.size, "white"); bg.paste(rgba, mask=rgba.split()[-1]); im = bg
    if o.convert:
        im = im.convert("L" if o.convert_mode == "BW" else "CMYK"); icc = None
    elif im.mode not in ("1", "L", "P", "RGB", "CMYK"):
        im = im.convert("RGB")
    if o.limit_dpi and dw_in > 0 and im.size[0] / dw_in > o.dpi:
        if im.mode in ("1", "P"): im = im.convert("L" if im.mode == "1" else "RGB")
        im = im.resize((max(1, int(dw_in * o.dpi)), max(1, int(dh_in * o.dpi))), Image.LANCZOS)
    w, h = im.size

    # --- lossless size reductions (pixel-exact): RGB->gray, gray->1-bit, <=256 colours -> palette
    if im.mode == "RGB":
        r, g, b = im.split()
        if not ImageChops.difference(r, g).getbbox() and not ImageChops.difference(g, b).getbbox():
            im = r
            if icc and icc[16:20] != b"GRAY": icc = None
    if im.mode == "L":
        c = im.getcolors(2)
        if c is not None and all(v in (0, 255) for _, v in c):
            im = im.convert("1", dither=Image.Dither.NONE); icc = None
    if im.mode == "RGB":
        c = im.getcolors(256)
        if c is not None:
            pal = Image.new("P", (1, 1)); flat = []
            for _, rgb in c: flat += list(rgb)
            pal.putpalette(flat + [0] * (768 - len(flat)))
            im = im.quantize(colors=len(c), palette=pal, dither=Image.Dither.NONE); icc = None

    # --- continuous-tone images: JPEG when asked for, CMYK, or when the source was already lossy
    if im.mode in ("L", "RGB", "CMYK") and (o.quality < 100 or im.mode == "CMYK" or fmt not in LOSSLESS_FMT):
        q = o.quality if o.quality < 100 else LOSSY_REENCODE_Q
        r = _jpeg_clean(_jpeg_from_pil(im, q))
        data, _, _, nc, _ = r
        cs = (_icc_for(pdf, icc, nc) if icc and not o.convert else None) or {1: b"/DeviceGray", 3: b"/DeviceRGB", 4: b"/DeviceCMYK"}[nc]
        return _image_obj(pdf, w, h, cs, 8, b"/DCTDecode", data, extra=b"/Decode[1 0 1 0 1 0 1 0]" if nc == 4 else b"")

    # --- lossless
    if im.mode == "1":
        flate, bd = _png_idat(im)
        g = _g4(im)                                  # CCITT G4 wins on real scans, Flate on tiny/synthetic ones
        if g and g[0] and len(g[0]) < len(flate):
            blk = b"false" if g[1] == 0 else b"true"
            parms = b"<</K -1/Columns %d/Rows %d/BlackIs1 %s>>" % (w, h, blk)
            return _image_obj(pdf, w, h, b"/DeviceGray", 1, b"/CCITTFaxDecode", g[0], parms=parms)
        return _image_obj(pdf, w, h, b"/DeviceGray", 1, b"/FlateDecode", flate,
                          parms=b"<</Predictor 15/Colors 1/BitsPerComponent 1/Columns %d>>" % w)
    cs = b"/DeviceGray"
    if im.mode == "P":
        n = max(im.getextrema()[1] + 1, 2); p = (im.getpalette() or [])[:3 * n]; p += [0] * (3 * n - len(p))
        im = im.copy(); im.putpalette(p)
        cs = b"[/Indexed/DeviceRGB %d<%s>]" % (n - 1, bytes(p).hex().encode())
        colors = 1
    elif im.mode == "RGB":
        cs = _icc_for(pdf, icc, 3) or b"/DeviceRGB"; colors = 3
    else:
        cs = (_icc_for(pdf, icc, 1) if im.mode == "L" and icc else None) or b"/DeviceGray"; colors = 1
    data, bd = _png_idat(im)
    parms = b"<</Predictor 15/Colors %d/BitsPerComponent %d/Columns %d>>" % (colors, bd, w)
    return _image_obj(pdf, w, h, cs, bd, b"/FlateDecode", data, parms=parms)


def build(files, o, progress=None, cancel=lambda: False):
    if not files:
        raise ValueError("No image files selected.")
    folder = o.out_folder or os.path.dirname(files[0])
    os.makedirs(folder, exist_ok=True)
    outputs, pdf = [], None
    try:
        for n, path in enumerate(files, 1):
            if cancel():
                break
            im, fmt, dx, dy, orient = _open(path, o)
            w, h = im.size
            swap = orient in (5, 6, 7, 8)
            iw_px, ih_px = (h, w) if swap else (w, h)
            pw, ph, x, yt, dw, dh = layout(iw_px / (dy if swap else dx), ih_px / (dx if swap else dy), o)

            if o.single:
                if pdf is None:
                    cur = os.path.join(folder, (o.single_name or "output") + ".pdf")
                    pdf = Pdf(cur); outputs.append(cur)
            else:
                base = os.path.basename(path)
                if not o.keep_ext:
                    base = os.path.splitext(base)[0]
                cur = os.path.join(folder, base + ".pdf")
                pdf = Pdf(cur); outputs.append(cur)

            rot, xo = 0, None
            # plain JPEG: embed original bytes (metadata stripped); EXIF rotation done by the page matrix
            if (fmt == "JPEG" and im.mode in ("L", "RGB", "CMYK") and not o.convert and not o.limit_dpi
                    and o.quality >= 100 and orient in ROT):
                with open(path, "rb") as fh:
                    xo = _jpeg_xobject(pdf, fh.read())
                if xo: rot = ROT[orient]
            if xo is None:
                xo = _raster_xobject(pdf, im, o, fmt, orient, dw, dh)

            X, Y, DW, DH = x * 72, (ph - yt - dh) * 72, dw * 72, dh * 72
            m = {0: (DW, 0, 0, DH, X, Y), -90: (0, -DH, DW, 0, X, Y + DH),
                 90: (0, DH, -DW, 0, X + DW, Y), 180: (-DW, 0, 0, -DH, X + DW, Y + DH)}[rot]
            pdf.page(pw * 72, ph * 72, xo, m)
            if not o.single:
                pdf.close(); pdf = None
            if progress:
                progress(n, len(files))
        if pdf is not None:
            pdf.close(); pdf = None
    except BaseException:
        if pdf is not None: pdf.abort()
        raise
    return outputs
