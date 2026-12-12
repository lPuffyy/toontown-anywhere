"""Drop the debug sections from a wasm file but keep dylink.0 first (wasm-strip removes it, which breaks side modules)."""
import sys
def leb(b, i):
    r = s = 0
    while True:
        x = b[i]; i += 1; r |= (x & 0x7f) << s; s += 7
        if not x & 0x80: return r, i
src, dst = sys.argv[1], sys.argv[2]
b = open(src, "rb").read()
out = [b[:8]]; i = 8; dropped = 0
while i < len(b):
    st = i; sid = b[i]; i += 1; size, i = leb(b, i); end = i + size
    if sid == 0:
        n, j = leb(b, i); name = b[j:j+n].decode()
        if name.startswith(".debug") or name in ("name", "sourceMappingURL", "external_debug_info"):
            dropped += end - st; i = end; continue
    out.append(b[st:end]); i = end
open(dst, "wb").write(b"".join(out))
print("dropped", dropped, "bytes")
