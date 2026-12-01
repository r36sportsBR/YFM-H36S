#!/usr/bin/env python3
"""v0.4: exact VRAM shadow and safe benchmark, based on v0.3."""
from pathlib import Path
def change(path, old, new):
    p=Path(path); s=p.read_text()
    if s.count(old)!=1: raise SystemExit(f"{path}: expected one match for {old[:100]!r}, got {s.count(old)}")
    p.write_text(s.replace(old,new))
G="src/pc/render/gl_picture.c"
# The shadow represents the actual texture, not merely the previous CPU upload.
# Rows invalid at texture creation stay invalid until a full CPU upload.
change(G,'''    memset(h36s_vram_dirty + y, 1, (size_t)h);
}''','''    memset(h36s_vram_dirty + y, 1, (size_t)h);
}
/* Apply the same exact writes as the integer GPU texture. Unknown rows
 * remain unknown until upload_vram refreshes them from the CPU. */
static void h36s_shadow_load(int x, int y, int w, int h, int stride, const uint16_t *pixels)
{
    int j;
    for (j=0; j<h; j++)
        memcpy(h36s_vram_shadow[y+j]+x, pixels+(size_t)j*stride, (size_t)w*sizeof(uint16_t));
}
static void h36s_shadow_fill(int x, int y, int w, int h, uint16_t word)
{
    int i,j;
    for(j=y;j<y+h;j++)
        for(i=x;i<x+w;i++) h36s_vram_shadow[j][i]=word;
}
static void h36s_shadow_move(int sx,int sy,int dx,int dy,int w,int h)
{
    int i, j, direction=dy>sy ? -1 : 1;
    for(i=0;i<h;i++){
        j=direction<0 ? h-1-i : i;
        memmove(h36s_vram_shadow[dy+j]+dx,h36s_vram_shadow[sy+j]+sx,(size_t)w*sizeof(uint16_t));
        if(h36s_vram_dirty[sy+j]) h36s_vram_dirty[dy+j]=1;
    }
}''')
change(G,"    h36s_dirty_rows(y, ch);\n    glBindTexture(GL_TEXTURE_2D, vram_texture);",
'''    h36s_shadow_load(x,y,cw,ch,w,pixels);
    glBindTexture(GL_TEXTURE_2D, vram_texture);''')
change(G,"    h36s_dirty_rows(y, h);\n    gl_BindFramebuffer(GL_FRAMEBUFFER, vram_fbo);",
'''    h36s_shadow_fill(x,y,w,h,word);
    gl_BindFramebuffer(GL_FRAMEBUFFER, vram_fbo);''')
change(G,"    h36s_dirty_rows(dy, h);\n    gl_BindFramebuffer(GL_READ_FRAMEBUFFER, vram_fbo);",
'''    h36s_shadow_move(sx,sy,dx,dy,w,h);
    gl_BindFramebuffer(GL_READ_FRAMEBUFFER, vram_fbo);''')
change(G,"    h36s_dirty_rows(y, h);\n    gl_ActiveTexture(GL_TEXTURE0);",
'''    if(x>=0 && y>=0 && w>0 && h>0 && x<=SOFT_GPU_WIDTH-w && y<=SOFT_GPU_HEIGHT-h)
        h36s_shadow_load(x,y,w,h,w,words);
    else h36s_dirty_rows(0,SOFT_GPU_HEIGHT);
    gl_ActiveTexture(GL_TEXTURE0);''')
# Resync can happen even without a new context. Keep the upstream full upload
# on explicit resync, and make the comparison override restore v0.2 behavior.
change(G,"    gp0(words, 6);\n    upload_vram();",
"    gp0(words, 6);\n    h36s_dirty_rows(0, SOFT_GPU_HEIGHT);\n    upload_vram();")
# No GL timer queries on this driver, even if old launchers pass GPU_TIMER=1.
change(G,"    if(bench) hbq_begin();","    /* H36S proprietary driver froze in EXT timer query; disabled. */")
change(G,"            hbq_end();","            /* No GL timer query in safe benchmark. */")
# Correct CPU profile: use a symbol table specifically for the benchmark,
# not the save-state symbol database. Include the image base in the profile.
P="src/pc/debug/profile.c"
change(P,'''    if (file) {
        for (i = 0; i < used; i++) {''','''    if (file) {
#ifdef MEMORIES_H36S
        fprintf(file,"# image_base %llx\\n",(unsigned long long)ranges[0].first);
#endif
        for (i = 0; i < used; i++) {''')
# Always collect per-frame data, but profile sampling is optional on the
# benchmark so the regular comparison need not include sampling overhead.
L="h36s/launcher.sh"
change(L,'    export MEMORIES_PROFILE="$H36S_BENCH_DIR/cpu-profile.txt"',
'''    export H36S_GPU_TIMER=0
    if [ "\${H36S_PROFILE:-0}" = 1 ]; then
        export MEMORIES_PROFILE="$H36S_BENCH_DIR/cpu-profile.txt"
    else
        unset MEMORIES_PROFILE
    fi'''.replace(r'\$','$'))
change(L,"printf '[H36S] v0.2 vsync=%s full_vram=%s\\n'",
"printf '[H36S] v0.4 vsync=%s full_vram=%s\\n'")
P="h36s/package.sh"
change(P,'''export H36S_BENCH=1 H36S_GPU_TIMER=1
exec "$(dirname "$0")/Yu-Gi-Oh Forbidden Memories.sh"''','''# Retire the GPU timer. This legacy entry launches the safe no-vsync test.
export H36S_BENCH=1 H36S_GPU_TIMER=0 H36S_VSYNC=0
exec "$(dirname "$0")/Yu-Gi-Oh Forbidden Memories.sh"''')
change(P,'''chmod +x "$OUT/Yu-Gi-Oh Benchmark.sh" "$OUT/Yu-Gi-Oh Benchmark GPU.sh"''',
'''# Retain old launcher name as a safe alias for users updating in place.
cp "$OUT/Yu-Gi-Oh Benchmark GPU.sh" "$OUT/Yu-Gi-Oh Benchmark NoVSync.sh"
cat > "$OUT/Yu-Gi-Oh Benchmark CPU Profile.sh" <<'SH'
#!/bin/sh
export H36S_BENCH=1 H36S_GPU_TIMER=0 H36S_PROFILE=1
exec "$(dirname "$0")/Yu-Gi-Oh Forbidden Memories.sh"
SH
chmod +x "$OUT"/Yu-Gi-Oh*Benchmark*.sh
# Exact function addresses from the same ELF; used with profile image_base.
"$MEMORIES_GUEST_LLVM/bin/llvm-nm" --defined-only --print-size --numeric-sort "$BIN" > "$OUT/yfm-h36s/benchmark-symbols.txt"''')
p=Path(P)
p.write_text(p.read_text().replace("YFM-H36S-benchmark-v0.3.zip","YFM-H36S-performance-v0.4.zip"))
Path("h36s/BENCHMARK.txt").write_text("""H36S v0.4 - exact VRAM shadow experiment, no GPU timer queries.
Keep a copy of v0.3, back up the user folder, extract into roms/ports.
The GPU benchmark alias no longer runs GPU queries; it is equivalent to NoVSync.
Test Benchmark and Benchmark NoVSync in the same duel/scene for 2-3 minutes each.
Optional CPU Profile run writes cpu-profile.txt with image base.
Send benchmark run folders; for CPU Profile also send benchmark-symbols.txt.
All profiles keep 2x resolution, PowerVR hardware, filters and gameplay features.
""")
print("H36S v0.4 applied")
