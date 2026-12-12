"""Make the ASTC variants of the browser download packs.
   python make_astc_packs.py <folder with packs.json + the pack zips> <output folder>
Every X.jpg (plus its X_a.rgb alpha companion, if it has one) becomes X.ktx: an ASTC texture with its full mipmap chain, which the browser's
graphics chip reads directly instead of an expanded RGBA copy (about a quarter of the memory).  The jpg/rgb it replaces is left out of the
variant, and the game (texture-prefer-ktx) finds the .ktx when it asks for the .jpg.
Writes <name>.astc.zip for each pack that has textures, and packs-astc.json (the list an ASTC-capable browser downloads instead of packs.json)."""
import io
import json
import os
import struct
import sys
import zipfile
from concurrent.futures import ProcessPoolExecutor

from PIL import Image

import astc_encoder as A

GL_ASTC = {(4, 4): 0x93B0, (5, 4): 0x93B1, (5, 5): 0x93B2, (6, 5): 0x93B3, (6, 6): 0x93B4, (8, 5): 0x93B5, (8, 6): 0x93B6, (8, 8): 0x93B7}
_ctx = {}


def context(bx, by):
    if (bx, by) not in _ctx:
        cfg = A.ASTCConfig(A.ASTCProfile.LDR, bx, by, 1, A.ASTCQualityPreset.MEDIUM, A.ASTCConfigFlags.USE_APLHA_WEIGHT)
        _ctx[(bx, by)] = A.ASTCContext(cfg)
    return _ctx[(bx, by)]


def block_for(name, w, h):
    lname = name.lower()
    if min(w, h) <= 64 or "gui" in lname or "font" in lname or "icon" in lname:
        return (4, 4)
    return (6, 6)


def encode(args):
    """(arc, jpg bytes, alpha rgb bytes or None) -> (arc of the .ktx, ktx bytes)"""
    arc, jpg, alpha = args
    im = Image.open(io.BytesIO(jpg)).convert("RGB")
    w, h = im.size
    if alpha is not None:
        a = Image.open(io.BytesIO(alpha)).convert("L")
        if a.size != im.size:
            a = a.resize(im.size, Image.BILINEAR)
        im.putalpha(a)
    else:
        im = im.convert("RGBA")
    bx, by = block_for(arc, w, h)
    ctx = context(bx, by)
    sw = A.ASTCSwizzle.from_str("RGBA")
    levels = []
    cur = im
    while True:
        cw, ch = cur.size
        data = ctx.compress(A.ASTCImage(A.ASTCType.U8, cw, ch, 1, cur.tobytes()), sw)
        levels.append(data)
        if cw == 1 and ch == 1:
            break
        cur = cur.resize((max(1, cw // 2), max(1, ch // 2)), Image.BOX if min(cw, ch) > 2 else Image.BILINEAR)
    hdr = b"\xabKTX 11\xbb\r\n\x1a\n" + struct.pack("<I", 0x04030201)
    hdr += struct.pack("<12I", 0, 1, 0, GL_ASTC[(bx, by)], 0x1908, w, h, 0, 0, 1, len(levels), 0)
    out = bytearray(hdr)
    for lv in levels:
        out += struct.pack("<I", len(lv)) + lv
    return arc.rsplit(".", 1)[0] + ".ktx", bytes(out)


def main(src, dst):
    os.makedirs(dst, exist_ok=True)
    packs = json.load(open(os.path.join(src, "packs.json")))
    new = []
    with ProcessPoolExecutor() as pool:
        for name, size in packs:
            zin = zipfile.ZipFile(os.path.join(src, name + ".zip"))
            names = {i.filename for i in zin.infolist()}
            jobs, consumed = [], set()
            for n in sorted(names):
                if n.lower().endswith(".jpg"):
                    a = n[:-4] + "_a.rgb"
                    jobs.append((n, zin.read(n), zin.read(a) if a in names else None))
                    consumed.add(n)
                    if a in names:
                        consumed.add(a)
            if not jobs:
                new.append([name, size])
                continue
            zp = os.path.join(dst, name + ".astc.zip")
            before = after = 0
            with zipfile.ZipFile(zp, "w", zipfile.ZIP_STORED) as zout:
                for i in zin.infolist():
                    if i.filename not in consumed:
                        zout.writestr(i.filename, zin.read(i.filename))
                for (n, jpg, alpha), (kn, kd) in zip(jobs, pool.map(encode, jobs, chunksize=4)):
                    zout.writestr(kn, kd)
                    # keep an empty stand-in under the old name: the engine checks that the .jpg exists (it resolves a model's texture
                    # path against the model's folder) before texture-prefer-ktx swaps in the .ktx; the stand-in is never read
                    zout.writestr(n, bytes([255, 216, 255, 217]))
                    if alpha:
                        zout.writestr(n[:-4] + "_a.rgb", b"x")
                    before += len(jpg) + (len(alpha) if alpha else 0)
                    after += len(kd)
            print("%-10s %4d textures  jpg+alpha %6.1f MB -> ktx %6.1f MB   zip %6.1f -> %6.1f MB" % (
                name, len(jobs), before / 1e6, after / 1e6, size / 1e6, os.path.getsize(zp) / 1e6), flush=True)
            new.append([name + ".astc", os.path.getsize(zp)])
    json.dump(new, open(os.path.join(dst, "packs-astc.json"), "w"))
    print("packs-astc.json:", len(new), "packs")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
