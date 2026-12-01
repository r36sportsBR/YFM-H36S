#!/usr/bin/env python3
"""Apply v0.2 on top of the tested v0.1 patch, in the pinned upstream checkout."""
from pathlib import Path

def change(path, old, new):
    p=Path(path)
    text=p.read_text()
    if text.count(old)!=1:
        raise SystemExit(f"{path}: expected one occurrence of {old[:100]!r}, got {text.count(old)}")
    p.write_text(text.replace(old,new))

L="h36s/launcher.sh"
change(L,'export MEMORIES_NO_UPDATE_CHECK=1 MEMORIES_MODS=0 MEMORIES_GLES=1 MEMORIES_GL_PICTURE=1',
'''export MEMORIES_CHECK_FOR_UPDATES=0 MEMORIES_NO_UPDATE_CHECK=1 MEMORIES_GLES=1 MEMORIES_GL_PICTURE=1
export MEMORIES_MODS=1 MEMORIES_MODS_DIR="$BASE/mods"
export MEMORIES_FUSION_HELPER=1 MEMORIES_FREE_DUEL_PROGRESS=1 MEMORIES_OPPONENT_NAME=1
export MEMORIES_LIBRARY_ALL_CARDS=1 MEMORIES_RANK_METER=2 MEMORIES_CARD_PASSWORDS=1
export MEMORIES_CARD_BROWSE=1 MEMORIES_DECK_SLOTS=1 MEMORIES_CARD_DROPS=1
export MEMORIES_CHEAT_SHOW_HAND=0 MEMORIES_CHEAT_FREE_SPENDING=0 MEMORIES_CHEAT_LIFE_POINTS=8000
export MEMORIES_VSYNC="\${H36S_VSYNC:-1}"
export MEMORIES_XBR=0 MEMORIES_MSAA=0 MEMORIES_PGXP=0'''.replace(r'\$','$'))
change(L,'export MEMORIES_TRACE=frames,window,input MEMORIES_LOG="$BASE/YFM-H36S-frames.log"',
'''# One trace sink, instead of duplicate writes to the SD card.
export MEMORIES_TRACE=frames,window,input,mods
unset MEMORIES_LOG
printf '[H36S] v0.2 vsync=%s full_vram=%s\\n' "$MEMORIES_VSYNC" "\${H36S_FULL_VRAM:-0}"'''.replace(r'\$','$'))
# Mod objects: reuse the ELF AArch64 translated ABI, with the Linux triple.
change("tools/pc/build_arm64.py",'''    if ANDROID_BIN:
        write_mod_translation(build, address_tables)''','''    if ANDROID_BIN or H36S:
        write_mod_translation(build, address_tables)''')
change("tools/pc/build_mod.py",'''    TRANSLATED: ["--target=aarch64-linux-android24", "-fPIC", "-fsigned-char", "-mno-outline-atomics"],''',
'''    TRANSLATED: ["--target=aarch64-linux-gnu" if os.environ.get("H36S_BUILD_MODS") else "--target=aarch64-linux-android24", "-fPIC", "-fsigned-char", "-mno-outline-atomics"],''')
change("h36s/build.sh",'export H36S_SDL_SOURCE="$SDL_SOURCE"','''export H36S_SDL_SOURCE="$SDL_SOURCE"
export MEMORIES_MOD_CC="$MEMORIES_GUEST_LLVM/bin/clang"
export H36S_BUILD_MODS=1
for mod in hand-camera yamyi-mods ai-hard-mode; do
  python3 tools/pc/build_mod.py "mods/$mod" --target aarch64-translated --game tmp/pc/h36s
done''')
change("h36s/package.sh",'cp -r languages "$OUT/yfm-h36s/"','''cp -r languages "$OUT/yfm-h36s/"
mkdir -p "$OUT/yfm-h36s/mods"
for mod in hand-camera yamyi-mods drop-missing-cards ai-hard-mode; do
  cp -r "mods/$mod" "$OUT/yfm-h36s/mods/"
done
python3 - "$OUT/yfm-h36s/mods" <<'PY'
import json, pathlib, sys
for folder in pathlib.Path(sys.argv[1]).iterdir():
    manifest=folder/"mod.json"
    data=json.loads(manifest.read_text(encoding="utf-8"))
    data["enabled"]=folder.name != "ai-hard-mode"
    if data.get("library"):
        obj=folder/(data["library"].removesuffix(".o")+".aarch64-translated.o")
        if not obj.is_file(): raise SystemExit(f"Missing translated mod: {obj}")
        # Explicit ABI-specific path, avoids ambiguous default selection.
        data.setdefault("libraries", {})["aarch64-translated"]=obj.name
    manifest.write_text(json.dumps(data,indent=2,ensure_ascii=False)+"\\n",encoding="utf-8")
PY''')
p=Path("h36s/package.sh")
p.write_text(p.read_text().replace("YFM-H36S-port-v0.1.zip","YFM-H36S-port-v0.2.zip"))
p=Path("h36s/INSTALL.txt")
p.write_text("""YFM H36S v0.2 - Performance & Gameplay (experimental).
Preserve your v0.1 copy and back up yfm-h36s/user before updating.
Extract the compiled ZIP into roms/ports, retain your game BIN and user folder.
Hardware GLES 3.x only, original visual quality, internal scale 2x.
Send yfm-h36s/YFM-H36S.log after testing.
Optional comparison: H36S_VSYNC=0 or H36S_FULL_VRAM=1 in launcher.
Hard Mode is packaged but disabled by default; enable in the Mods menu.
""")
G="src/pc/render/gl_picture.c"
change(G,"    unsigned resolves, blits, copies, quads, draws, vram_uploads, map_uploads, patches;",
"""    unsigned resolves, blits, copies, quads, draws, vram_uploads, map_uploads, patches;
    size_t vram_bytes;""")
change(G,"static GLuint vram_texture, vram_scratch, vram_fbo, vram_scratch_fbo;",
"""static GLuint vram_texture, vram_scratch, vram_fbo, vram_scratch_fbo;
/* Exact CPU VRAM shadow; GPU-side writes invalidate their rows. */
static uint16_t h36s_vram_shadow[SOFT_GPU_HEIGHT][SOFT_GPU_WIDTH];
static unsigned char h36s_vram_dirty[SOFT_GPU_HEIGHT];
static void h36s_dirty_rows(int y, int h)
{
    if (y < 0) { h += y; y = 0; }
    if (y >= SOFT_GPU_HEIGHT || h <= 0) return;
    if (h > SOFT_GPU_HEIGHT - y) h = SOFT_GPU_HEIGHT - y;
    memset(h36s_vram_dirty + y, 1, (size_t)h);
}""")
change(G,"    vram_texture = make_texture(GL_R16UI, SOFT_GPU_WIDTH, SOFT_GPU_HEIGHT, GL_RED_INTEGER, GL_UNSIGNED_SHORT);",
"""    h36s_dirty_rows(0, SOFT_GPU_HEIGHT);
    vram_texture = make_texture(GL_R16UI, SOFT_GPU_WIDTH, SOFT_GPU_HEIGHT, GL_RED_INTEGER, GL_UNSIGNED_SHORT);""")
change(G,"    capture_touch(x, y, cw, ch);\n    glBindTexture(GL_TEXTURE_2D, vram_texture);",
"    capture_touch(x, y, cw, ch);\n    h36s_dirty_rows(y, ch);\n    glBindTexture(GL_TEXTURE_2D, vram_texture);")
change(G,"    capture_touch(x, y, w, h);\n    gl_BindFramebuffer(GL_FRAMEBUFFER, vram_fbo);",
"    capture_touch(x, y, w, h);\n    h36s_dirty_rows(y, h);\n    gl_BindFramebuffer(GL_FRAMEBUFFER, vram_fbo);")
change(G,"    capture_touch(dx, dy, w, h);\n    gl_BindFramebuffer(GL_READ_FRAMEBUFFER, vram_fbo);",
"    capture_touch(dx, dy, w, h);\n    h36s_dirty_rows(dy, h);\n    gl_BindFramebuffer(GL_READ_FRAMEBUFFER, vram_fbo);")
change(G,"""    glTexSubImage2D(GL_TEXTURE_2D, 0, 0, 0, SOFT_GPU_WIDTH, SOFT_GPU_HEIGHT, GL_RED_INTEGER, GL_UNSIGNED_SHORT,
                    SoftGpu_VramRaw());""",
"""    {
        const uint16_t *raw = SoftGpu_VramRaw();
        const size_t row_bytes = SOFT_GPU_WIDTH * sizeof(uint16_t);
        static int force_full = -1;
        int y, count = 0, runs = 0, first = -1;
        if (force_full < 0) {
            const char *v = getenv("H36S_FULL_VRAM");
            force_full = v && !strcmp(v, "1");
        }
        for (y = 0; y < SOFT_GPU_HEIGHT; y++) {
            if (!h36s_vram_dirty[y] &&
                memcmp(h36s_vram_shadow[y], raw + (size_t)y * SOFT_GPU_WIDTH, row_bytes))
                h36s_vram_dirty[y] = 1;
            if (h36s_vram_dirty[y]) {
                count++;
                if (!y || !h36s_vram_dirty[y-1]) runs++;
            }
        }
        /* Keep the original whole upload when partial updates would fragment. */
        if (force_full || count >= SOFT_GPU_HEIGHT * 3 / 4 || runs > 12) {
            glTexSubImage2D(GL_TEXTURE_2D, 0, 0, 0, SOFT_GPU_WIDTH, SOFT_GPU_HEIGHT,
                            GL_RED_INTEGER, GL_UNSIGNED_SHORT, raw);
            memcpy(h36s_vram_shadow, raw, sizeof(h36s_vram_shadow));
            stats.vram_bytes += sizeof(h36s_vram_shadow);
        } else {
            for (y = 0; y <= SOFT_GPU_HEIGHT; y++) {
                if (y < SOFT_GPU_HEIGHT && h36s_vram_dirty[y]) {
                    if (first < 0) first = y;
                } else if (first >= 0) {
                    size_t bytes = (size_t)(y-first)*row_bytes;
                    glTexSubImage2D(GL_TEXTURE_2D, 0, 0, first, SOFT_GPU_WIDTH, y-first,
                                    GL_RED_INTEGER, GL_UNSIGNED_SHORT, raw + (size_t)first*SOFT_GPU_WIDTH);
                    memcpy(h36s_vram_shadow[first], raw + (size_t)first*SOFT_GPU_WIDTH, bytes);
                    stats.vram_bytes += bytes;
                    first = -1;
                }
            }
        }
        memset(h36s_vram_dirty, 0, sizeof(h36s_vram_dirty));
    }""")
change(G,"    if (scale < 2 || !vram_texture) return;\n    gl_ActiveTexture(GL_TEXTURE0);",
"    if (scale < 2 || !vram_texture) return;\n    h36s_dirty_rows(y, h);\n    gl_ActiveTexture(GL_TEXTURE0);")
change(G,"                stats.vram_uploads * (SOFT_GPU_WIDTH * SOFT_GPU_HEIGHT * 2.0) / 120e6,",
"                stats.vram_bytes / 120e6,")
print("H36S v0.2 applied: exact VRAM updates, vsync pacing, QoL, mod build and single log")
