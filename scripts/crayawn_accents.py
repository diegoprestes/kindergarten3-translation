"""Local glyph preparation; only operated on user-owned installed fonts."""
import hashlib
import io
from unicodedata import normalize
from fontTools.ttLib import TTFont
from fontTools.pens.ttGlyphPen import TTGlyphPen

PT = "áàâãéêíóôõúüçÁÀÂÃÉÊÍÓÔÕÚÜÇ"
KNOWN_GOOD = set("áéíóúüÁ")
SOURCE_HASH = "1b7ee6178922006671a5d45c624b144fd3588140138b7327ebd85b44124801ab"
MARKS = {
    "\u0301": "acute", "\u0300": "grave", "\u0302": "circumflex",
    "\u0303": "tilde", "\u0308": "dieresis", "\u0327": "cedilla",
}

# Original small accent shapes, expressed in normalized 2048-UPM coordinates.
# The handwriting base letters come from the user's installed source font.
# Draw separate shapes to avoid relying on wrongly encoded source glyphs.
SHAPES = {
    "acute": [[(-75, 5),(-45, -8),(80, 128),(61, 158),(31, 141),(-58, 30)]],
    "grave": [[(-79, 133),(-56, 157),(76, 22),(62, -3),(32, 12),(-70, 110)]],
    "circumflex": [[(-144, 8),(-113, -10),(0, 104),(113, -7),(143, 14),
                   (10, 163),(-17, 156)]],
    "tilde": [[(-152, 20),(-116, 75),(-64, 92),(-10, 70),(55, 28),(92, 30),
               (125, 84),(156, 68),(133, 11),(85, -15),(34, -12),(-20, 26),
               (-65, 52),(-100, 46),(-124, -2)]],
    "dieresis": [[(-111, 1),(-132, 20),(-128, 47),(-110, 63),(-81, 58),
                    (-66, 34),(-81, 8)],
                   [(54, 8),(39, 27),(50, 53),(71, 66),(99, 57),(110, 29),(87, 4)]],
    "cedilla": [[(-19, 8),(27, 8),(12, -54),(54, -69),(64, -107),(42, -151),
                  (-8, -161),(-58, -132),(-44, -105),(-6, -120),(22, -108),
                  (13, -91),(-25, -83),(-42, -60)]],
}

def make_mark(name, upm):
    pen = TTGlyphPen(None)
    factor = upm / 2048
    for contour in SHAPES[name]:
        pts = [(round(x*factor), round(y*factor)) for x,y in contour]
        # Use the same winding convention for each independent filled mark.
        signed = sum(x1*y2-x2*y1 for (x1,y1),(x2,y2)
                     in zip(pts, pts[1:]+pts[:1]))
        if signed > 0:
            pts.reverse()
        pen.moveTo(pts[0])
        for pt in pts[1:]:
            pen.lineTo(pt)
        pen.closePath()
    return pen.glyph()

def extend_crayawn(data):
    if hashlib.sha256(data).hexdigest() != SOURCE_HASH:
        raise ValueError("Crayawn_RU source font differs from the inspected game version.")
    font = TTFont(io.BytesIO(data))
    if "glyf" not in font:
        raise ValueError("Source is not a TrueType outline font.")
    cmap = dict(font.getBestCmap())
    old_order = list(font.getGlyphOrder())
    glyf = font["glyf"]
    hmtx = font["hmtx"].metrics
    upm = font["head"].unitsPerEm
    factor = upm / 2048

    for mark in sorted(set(MARKS.values())):
        name = "PTBR.mark." + mark
        glyf[name] = make_mark(mark, upm)
        glyf[name].recalcBounds(glyf)
        hmtx[name] = (0, glyf[name].xMin)
    font.setGlyphOrder(list(glyf.glyphOrder))

    added = {}
    for char in PT:
        if char in KNOWN_GOOD and ord(char) in cmap:
            continue
        nfd = normalize("NFD", char)
        if len(nfd) != 2 or nfd[1] not in MARKS:
            raise ValueError(f"No composition rule for {char!r}")
        base = cmap[ord(nfd[0])]
        glyph = glyf[base]
        glyph.recalcBounds(glyf)
        mark_type = MARKS[nfd[1]]
        mark = "PTBR.mark." + mark_type
        mark_glyph = glyf[mark]
        # Position accents using the actual handwritten base-letter bounds.
        center = (glyph.xMin + glyph.xMax) * .5
        mark_center = (mark_glyph.xMin + mark_glyph.xMax) * .5
        dx = round(center - mark_center)
        if mark_type == "cedilla":
            dy = round(glyph.yMin + 8 * factor - mark_glyph.yMax)
        else:
            dy = round(glyph.yMax + 45 * factor - mark_glyph.yMin)
        name = f"PTBR.uni{ord(char):04X}"
        pen = TTGlyphPen(font.getGlyphSet())
        pen.addComponent(base, (1, 0, 0, 1, 0, 0))
        pen.addComponent(mark, (1, 0, 0, 1, dx, dy))
        glyf[name] = pen.glyph()
        glyf[name].recalcBounds(glyf)
        advance, lsb = hmtx[base]
        hmtx[name] = (advance, glyf[name].xMin)
        font.setGlyphOrder(list(glyf.glyphOrder))
        added[ord(char)] = name
    for table in font["cmap"].tables:
        if table.isUnicode():
            table.cmap.update(added)
    out = io.BytesIO()
    font.save(out)
    result = out.getvalue()
    with TTFont(io.BytesIO(result)) as check:
        if check.getGlyphOrder()[:len(old_order)] != old_order:
            raise ValueError("Original glyph indices changed.")
        if not all(ord(c) in check.getBestCmap() for c in PT):
            raise ValueError("Incomplete Portuguese source cmap.")
        if any(check.getBestCmap().get(cp) != name for cp,name in cmap.items()
               if cp not in added):
            raise ValueError("Unrelated cmap entries changed.")
    return result, added

