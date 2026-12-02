#!/usr/bin/env python3
"""v0.5 stability build: restore v0.2 conservative VRAM tracking,
retain v0.4 safe telemetry, no GPU queries, no CPU signal profiler,
and no no-vsync test. Applied after v0.4."""
from pathlib import Path

def change(path, old, new):
    p=Path(path); s=p.read_text()
    if s.count(old)!=1:
        raise SystemExit(f"{path}: expected one match for {old[:100]!r}, got {s.count(old)}")
    p.write_text(s.replace(old,new))

G="src/pc/render/gl_picture.c"
change(G,'''    h36s_shadow_load(x,y,cw,ch,w,pixels);
    glBindTexture(GL_TEXTURE_2D, vram_texture);''','''    h36s_dirty_rows(y, ch);
    glBindTexture(GL_TEXTURE_2D, vram_texture);''')
change(G,'''    h36s_shadow_fill(x,y,w,h,word);
    gl_BindFramebuffer(GL_FRAMEBUFFER, vram_fbo);''','''    h36s_dirty_rows(y, h);
    gl_BindFramebuffer(GL_FRAMEBUFFER, vram_fbo);''')
change(G,'''    h36s_shadow_move(sx,sy,dx,dy,w,h);
    gl_BindFramebuffer(GL_READ_FRAMEBUFFER, vram_fbo);''','''    h36s_dirty_rows(dy, h);
    gl_BindFramebuffer(GL_READ_FRAMEBUFFER, vram_fbo);''')
change(G,'''    if(x>=0 && y>=0 && w>0 && h>0 && x<=SOFT_GPU_WIDTH-w && y<=SOFT_GPU_HEIGHT-h)
        h36s_shadow_load(x,y,w,h,w,words);
    else h36s_dirty_rows(0,SOFT_GPU_HEIGHT);
    gl_ActiveTexture(GL_TEXTURE0);''','''    h36s_dirty_rows(y, h);
    gl_ActiveTexture(GL_TEXTURE0);''')
# Retain the v0.4 full refresh on resync. Remove the unsafe timer machinery
# entirely, including its context-reset hooks (there is no way to enable it).
change(G,'#include "../../../h36s/bench_gpu.h"\n','')
change(G,'    hbq_reset(1);\n','')
change(G,'    hbq_reset(0);\n','')
# In the safe benchmark, add a low-overhead marker for long runs of
# zero draw calls. No recovery, redraw, GPU readback, or gameplay intervention.
change(G,'''    static unsigned bench_rows;
    FILE *bench=hb_open''','''    static unsigned bench_rows;
    static unsigned empty_replays;
    FILE *bench=hb_open''')
change(G,'''            hb_flush(bench,&bench_rows);
        }
        total_us += replay_us;''','''            hb_flush(bench,&bench_rows);
            if(stats.draws==draws_before && stats.quads==quads_before &&
                stats.copies==copies_before && stats.blits==blits_before && count==28) {
                if (++empty_replays == 120)
                    fprintf(stderr,"[H36S] 120 consecutive state-only replays, no new draws; frame=%u\\n",Memories_PresentedFrames());
            } else if(empty_replays) {
                if(empty_replays>=120)
                    fprintf(stderr,"[H36S] draw stream resumed after %u state-only replays; frame=%u\\n",empty_replays,Memories_PresentedFrames());
                empty_replays=0;
            }
        }
        total_us += replay_us;''')
L="h36s/launcher.sh"
change(L,'export MEMORIES_VSYNC="\${H36S_VSYNC:-1}"'.replace(r'\$','$'),
'''# Only the known working synchronization configuration is exposed.
export MEMORIES_VSYNC=1
export H36S_GPU_TIMER=0
unset MEMORIES_PROFILE H36S_PROFILE''')
change(L,'''    export H36S_GPU_TIMER=0
    if [ "\${H36S_PROFILE:-0}" = 1 ]; then
        export MEMORIES_PROFILE="$H36S_BENCH_DIR/cpu-profile.txt"
    else
        unset MEMORIES_PROFILE
    fi'''.replace(r'\$','$'),
'''    export H36S_GPU_TIMER=0
    unset MEMORIES_PROFILE''')
change(L,"printf '[H36S] v0.4 vsync=%s full_vram=%s\\n'",
"printf '[H36S] v0.5 vsync=%s full_vram=%s\\n'")
P="h36s/package.sh"
change(P,'''# Retire the GPU timer. This legacy entry launches the safe no-vsync test.
export H36S_BENCH=1 H36S_GPU_TIMER=0 H36S_VSYNC=0
exec "$(dirname "$0")/Yu-Gi-Oh Forbidden Memories.sh"''','''# Safe alias for old launcher files on existing SD cards.
export H36S_BENCH=1 H36S_GPU_TIMER=0 H36S_VSYNC=1
unset H36S_PROFILE
exec "$(dirname "$0")/Yu-Gi-Oh Forbidden Memories.sh"''')
change(P,'''export H36S_BENCH=1 H36S_GPU_TIMER=0 H36S_PROFILE=1
exec "$(dirname "$0")/Yu-Gi-Oh Forbidden Memories.sh"''','''# Safe alias; signal-driven CPU profiling is disabled.
export H36S_BENCH=1 H36S_GPU_TIMER=0 H36S_VSYNC=1
unset H36S_PROFILE
exec "$(dirname "$0")/Yu-Gi-Oh Forbidden Memories.sh"''')
change(P,'''chmod +x "$OUT"/Yu-Gi-Oh*Benchmark*.sh''','''cat > "$OUT/Yu-Gi-Oh Benchmark VRAM Original.sh" <<'SH'
#!/bin/sh
export H36S_BENCH=1 H36S_GPU_TIMER=0 H36S_VSYNC=1 H36S_FULL_VRAM=1
unset H36S_PROFILE
exec "$(dirname "$0")/Yu-Gi-Oh Forbidden Memories.sh"
SH
chmod +x "$OUT"/Yu-Gi-Oh*Benchmark*.sh''')
p=Path(P)
p.write_text(p.read_text().replace("YFM-H36S-performance-v0.4.zip","YFM-H36S-stability-v0.5.zip"))
Path("h36s/BENCHMARK.txt").write_text("""H36S v0.5 - Stability comparison.
Back up the user directory and keep v0.2/v0.4 copies. Extract into roms/ports.
Start with Yu-Gi-Oh Benchmark, reproduce the same map transition, then exit normally.
The conservative v0.2 dirty-row VRAM policy is restored; full refresh on explicit resync.
If the same map still goes black, optionally try Benchmark VRAM Original:
it uses the original full VRAM upload with the same GPU, resolution, VSync and gameplay.
Do not repeat the old NoVSync, CPU Profile or GPU timer tests. Their updated launchers
are safe aliases of the regular benchmark and do not enable those functions.
All modes retain 2x resolution, hardware acceleration, filters and gameplay features.
No firmware or game BIN changes. Send the complete new run directory.
""")
print("H36S v0.5 stability comparison applied")
