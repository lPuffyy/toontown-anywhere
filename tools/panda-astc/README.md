# ASTC texture support for the browser build of Panda3D

Why: the game's textures are decoded to 4 bytes per texel before they reach the GPU (about 2.1 GB for the live set, an estimate). ASTC stays compressed on
the GPU: 4x4 blocks are 1 byte per texel, 6x6 about 0.44, 8x8 0.25. Phones on both iOS and Android expose it to WebGL (`WEBGL_compressed_texture_astc`);
the Panda3D that pygbag ships has no ASTC at all (it knows DXT, PVRTC, ETC and EAC).

## What the patch does (`panda-astc.patch`)

Against `pmp-p/panda3d`, branch `webgl-port`, commit `0f7ccc175adee2f5a1caec0de00b8ac776a3c234` (the patch applies cleanly there; nothing has been compiled yet).

- `gobj/texture.h`: 14 new `CompressionMode` values, `CM_astc_4x4` .. `CM_astc_12x12`, added at the END of the enum, so the numbers already stored in
  `.bam` and `.txo` files keep their meaning (the value is saved as one byte).
- `gobj/texture.cxx`: names for the new modes (`astc_6x6`, ...), and the `.ktx` reader maps the ASTC internal formats (`0x93B0`..`0x93BD` linear,
  `0x93D0`..`0x93DD` sRGB) to them. Textures are then loaded as `Texture.read("name.ktx")` with their mip chain stored in the file.
- `glstuff/glGraphicsStateGuardian_src.cxx`: the context lists its compressed formats at start-up (`GL_COMPRESSED_TEXTURE_FORMATS`), and the new modes are
  switched on for the ASTC entries; both format-mapping functions return `0x93B0 + n` (or `0x93D0 + n` for sRGB) for them.

Not covered: sRGB handling beyond the format enum, 3D ASTC, HDR ASTC (WebGL only has LDR), reading compressed textures back, and generating mipmaps for a
compressed texture (WebGL cannot; the `.ktx` must carry every mip level).

## What is still to do

1. **Build it.** The game uses the wheel `panda3d-1.11.0-cp312-cp312-wasm32_bi_emscripten.whl` from
   `https://pygame-web.github.io/archives/repo/cp312/` (12 MB, one 28 MB `panda3d/static.cpython-312-wasm32-emscripten.so`). It is made with makepanda
   (`--target emscripten --static`), inside the python-wasm-sdk build tree (emscripten about 3.1.61, CPython 3.12). The recipe lives in
   `pmp-p/pydk`, `sources.wasm/panda3d.wasm.sh`, and depends on that SDK's paths; it has not been reproduced here. A patched `static.so` has to match the
   emscripten and CPython of pygbag's runtime (`pygame-web.github.io/cdn/0.9.3/`) or it will not link. There is no Linux, WSL or Docker on the dev PC, so
   this has to run in GitHub Actions.
2. **Serve it.** Put the rebuilt wheel next to our own packs and make the page's pygbag config use it instead of the CDN's.
3. **Make `.ktx` files.** ARM's `astcenc` (LDR, 4x4 / 6x6 / 8x8) for each texture, mip chain included, RGBA with the `_a.rgb` mask folded into alpha;
   the game loads the `.ktx` instead of the `.jpg` + mask when `WEBGL_compressed_texture_astc` is available, and keeps the JPEG packs for everything else.
4. **Make sure the browser extension is on**: Emscripten should enable it with the context; if not, call `getExtension('WEBGL_compressed_texture_astc')` on
   the canvas before Panda starts.
5. **Test on a phone.** Nothing here has run on a device.
