#!/usr/bin/env python3
"""Instrument the existing v0.2 port without changing its rendering or clocks."""
from pathlib import Path
def change(path, old, new):
    p=Path(path); s=p.read_text()
    if s.count(old)!=1: raise SystemExit(f"{path}: expected 1 match for {old[:100]!r}, got {s.count(old)}")
    p.write_text(s.replace(old,new))

Path("h36s/bench.h").write_text("/* Buffered, opt-in telemetry. Each translation unit owns its file. */\n#ifndef H36S_BENCH_H\n#define H36S_BENCH_H\n#include <stdio.h>\n#include <stdlib.h>\n#include <stdint.h>\n#include <time.h>\nstatic inline uint64_t hb_us(clockid_t clock)\n{\n    struct timespec t;\n    if (clock_gettime(clock, &t)) return 0;\n    return (uint64_t)t.tv_sec*1000000u + (uint64_t)t.tv_nsec/1000u;\n}\nstatic inline FILE *hb_open(FILE **file, int *tried, const char *name, const char *columns)\n{\n    if (!*tried) {\n        const char *dir=getenv(\"H36S_BENCH_DIR\");\n        char path[1024];\n        *tried=1;\n        if (dir && *dir && snprintf(path,sizeof(path),\"%s/%s\",dir,name)<(int)sizeof(path)) {\n            *file=fopen(path,\"w\");\n            if (*file) { setvbuf(*file,NULL,_IOFBF,65536); fputs(columns,*file); }\n        }\n    }\n    return *file;\n}\nstatic inline void hb_flush(FILE *f,unsigned *n) { if (++*n>=60) { fflush(f); *n=0; } }\n#endif\n")
Path("h36s/bench_gpu.h").write_text("/* Opt-in GL_EXT_disjoint_timer_query, sampled asynchronously. No glFinish,\n * blocking query result, or standalone EGL context. Times replay only. */\nstatic struct {\n    GLuint id[8];\n    unsigned pending[8], frame[8], ticks;\n    uint64_t stamp[8];\n    int initialized, enabled, active;\n    void (*gen)(GLsizei,GLuint *);\n    void (*del)(GLsizei,const GLuint *);\n    void (*begin)(GLenum,GLuint);\n    void (*end)(GLenum);\n    void (*available)(GLuint,GLenum,GLuint *);\n    void (*result)(GLuint,GLenum,uint64_t *);\n} hbq;\nstatic FILE *hb_gpu_file;\nstatic int hb_gpu_tried;\nstatic unsigned hb_gpu_rows;\nstatic void hbq_reset(int remove)\n{\n    if (remove && hbq.enabled && hbq.del) hbq.del(8,hbq.id);\n    memset(&hbq,0,sizeof(hbq));\n}\nstatic void hbq_begin(void)\n{\n    unsigned i;\n    GLint disjoint=0;\n    FILE *f;\n    if (!hbq.initialized) {\n        const char *mode=getenv(\"H36S_GPU_TIMER\");\n        hbq.initialized=1;\n        if (!mode || strcmp(mode,\"1\")) return;\n        f=hb_open(&hb_gpu_file,&hb_gpu_tried,\"gpu.csv\",\"sample_us,frame,replay_gpu_ns,status\\n\");\n        if (!f) return;\n        if (!has_extension(\"GL_EXT_disjoint_timer_query\")) {\n            fprintf(f,\"0,0,0,extension_unavailable\\n\"); fflush(f); return;\n        }\n#define HBQ_LOAD(field,name) hbq.field=(__typeof__(hbq.field))SDL_GL_GetProcAddress(name)\n        HBQ_LOAD(gen,\"glGenQueriesEXT\"); HBQ_LOAD(del,\"glDeleteQueriesEXT\");\n        HBQ_LOAD(begin,\"glBeginQueryEXT\"); HBQ_LOAD(end,\"glEndQueryEXT\");\n        HBQ_LOAD(available,\"glGetQueryObjectuivEXT\"); HBQ_LOAD(result,\"glGetQueryObjectui64vEXT\");\n#undef HBQ_LOAD\n        if (!hbq.gen || !hbq.del || !hbq.begin || !hbq.end || !hbq.available || !hbq.result) {\n            fprintf(f,\"0,0,0,entrypoints_unavailable\\n\"); fflush(f); return;\n        }\n        hbq.gen(8,hbq.id);\n        for(i=0;i<8;i++) if(!hbq.id[i]) return;\n        hbq.enabled=1;\n        fprintf(f,\"0,0,0,enabled\\n\"); fflush(f);\n    }\n    if (!hbq.enabled || (++hbq.ticks%8)) return;\n    f=hb_gpu_file;\n    glGetIntegerv(0x8FBB,&disjoint); /* GL_GPU_DISJOINT_EXT */\n    for(i=0;i<8;i++) if(hbq.pending[i]) {\n        GLuint ready=0;\n        if(disjoint) {\n            fprintf(f,\"%llu,%u,0,disjoint\\n\",(unsigned long long)hbq.stamp[i],hbq.frame[i]);\n            hbq.pending[i]=0; hb_flush(f,&hb_gpu_rows); continue;\n        }\n        hbq.available(hbq.id[i],0x8867,&ready); /* GL_QUERY_RESULT_AVAILABLE */\n        if(ready) {\n            uint64_t ns=0;\n            hbq.result(hbq.id[i],0x8866,&ns);\n            fprintf(f,\"%llu,%u,%llu,ok\\n\",(unsigned long long)hbq.stamp[i],hbq.frame[i],(unsigned long long)ns);\n            hbq.pending[i]=0; hb_flush(f,&hb_gpu_rows);\n        }\n    }\n    if(disjoint) return;\n    for(i=0;i<8;i++) if(!hbq.pending[i]) {\n        hbq.frame[i]=Memories_PresentedFrames();\n        hbq.stamp[i]=hb_us(CLOCK_MONOTONIC);\n        hbq.begin(0x88BF,hbq.id[i]); /* GL_TIME_ELAPSED_EXT */\n        hbq.active=(int)i+1; return;\n    }\n}\nstatic void hbq_end(void)\n{\n    if(hbq.active) {\n        hbq.end(0x88BF);\n        hbq.pending[hbq.active-1]=1;\n        hbq.active=0;\n    }\n}\n")
Path("h36s/bench_sampler.c").write_text("#define _GNU_SOURCE\n#include <stdio.h>\n#include <stdlib.h>\n#include <stdint.h>\n#include <string.h>\n#include <unistd.h>\n#include <time.h>\n#include <glob.h>\n#include <dirent.h>\n#include <fcntl.h>\n#include <signal.h>\n#include <errno.h>\n#include <sys/types.h>\nstatic volatile sig_atomic_t stop;\nstatic void ending(int sig){(void)sig;stop=1;}\nstatic unsigned long long now_us(void){struct timespec t;clock_gettime(CLOCK_MONOTONIC,&t);return (unsigned long long)t.tv_sec*1000000+t.tv_nsec/1000;}\nstatic char buf[65536];\nstatic int get(const char *p){\n    int fd=open(p,O_RDONLY|O_CLOEXEC|O_NONBLOCK);\n    if(fd<0)return -1;\n    ssize_t n=read(fd,buf,sizeof(buf)-1);\n    close(fd);\n    if(n<0)return -1;\n    buf[n]=0; return (int)n;\n}\nstatic void record(FILE *f,unsigned long long t,const char *p){\n    if(get(p)<0)return;\n    char *save=NULL;\n    for(char *s=strtok_r(buf,\"\\n\",&save);s;s=strtok_r(NULL,\"\\n\",&save))\n        fprintf(f,\"%llu\\t%s\\t%s\\n\",t,p,s);\n}\nstatic void pattern(FILE*f,unsigned long long t,const char*p){\n    glob_t g={0}; if(!glob(p,0,NULL,&g))\n        for(size_t i=0;i<g.gl_pathc;i++)record(f,t,g.gl_pathv[i]);\n    globfree(&g);\n}\nstatic void processes(FILE*f,unsigned long long t,int group){\n    DIR *d=opendir(\"/proc\");if(!d)return;\n    struct dirent *e;\n    while((e=readdir(d))){\n        char *end;long pid=strtol(e->d_name,&end,10);\n        if(pid<=0||*end)continue;\n        char path[256]; snprintf(path,sizeof(path),\"/proc/%ld/stat\",pid);\n        if(get(path)<0)continue;\n        char *r=strrchr(buf,')'); char state;int parent,pgrp;\n        if(!r||sscanf(r+1,\" %c %d %d\",&state,&parent,&pgrp)!=3)continue;\n        if(pgrp!=group && pid!=group && parent!=group)continue;\n        fprintf(f,\"%llu\\t%s\\t%s\",t,path,buf);if(!strchr(buf,'\\n'))fputc('\\n',f);\n        const char *extra[]={\"status\",\"io\",\"schedstat\",\"wchan\"};\n        for(size_t j=0;j<sizeof(extra)/sizeof(extra[0]);j++){\n            snprintf(path,sizeof(path),\"/proc/%ld/%s\",pid,extra[j]);record(f,t,path);\n        }\n        snprintf(path,sizeof(path),\"/proc/%ld/task/*/stat\",pid);pattern(f,t,path);\n        snprintf(path,sizeof(path),\"/proc/%ld/task/*/schedstat\",pid);pattern(f,t,path);\n        snprintf(path,sizeof(path),\"/proc/%ld/task/*/wchan\",pid);pattern(f,t,path);\n    }\n    closedir(d);\n}\nint main(int argc,char **argv){\n    if(argc!=3)return 2;\n    int group=atoi(argv[1]);if(group<=1)return 2;\n    FILE*f=fopen(argv[2],\"w\");if(!f)return 3;\n    setvbuf(f,NULL,_IOFBF,65536);\n    signal(SIGTERM,ending);signal(SIGINT,ending);signal(SIGHUP,ending);\n    fprintf(f,\"monotonic_us\\tpath\\tvalue\\n\");\n    fprintf(f,\"%llu\\tmeta\\tclk_tck=%ld page_size=%ld group=%d\\n\",now_us(),sysconf(_SC_CLK_TCK),sysconf(_SC_PAGESIZE),group);\n    const char*base[]={\"/proc/stat\",\"/proc/meminfo\",\"/proc/vmstat\",\"/proc/diskstats\",\"/proc/loadavg\",\n      \"/proc/pressure/cpu\",\"/proc/pressure/memory\",\"/proc/pressure/io\"};\n    const char*patterns[]={\"/sys/devices/system/cpu/cpu[0-9]*/cpufreq/scaling_cur_freq\",\n      \"/sys/devices/system/cpu/cpufreq/policy*/scaling_cur_freq\",\n      \"/sys/devices/system/cpu/cpufreq/policy*/scaling_governor\",\n      \"/sys/class/thermal/thermal_zone*/type\",\"/sys/class/thermal/thermal_zone*/temp\",\n      \"/sys/class/thermal/cooling_device*/cur_state\",\n      \"/sys/class/devfreq/*/cur_freq\",\"/sys/class/devfreq/*/governor\",\"/sys/class/devfreq/*/load\",\n      \"/sys/class/devfreq/*/busy_time\",\"/sys/class/devfreq/*/total_time\",\n      \"/sys/class/devfreq/*/utilization\",\"/sys/class/devfreq/*/gpu_busy_percent\",\n      \"/sys/class/devfreq/*/device/gpu_busy_percent\",\n      \"/sys/class/devfreq/*/device/utilization\",\"/sys/class/devfreq/*/device/gpu_utilization\",\n      \"/sys/class/misc/pvrsrvkm/device/cur_freq\",\"/sys/class/misc/pvrsrvkm/device/gpu_busy_percent\",\n      \"/sys/class/power_supply/*/capacity\"};\n    unsigned long long next=now_us();\n    for(unsigned sample=0;!stop&&sample<1200;sample++){\n        unsigned long long t=now_us();\n        if(sample>3 && kill(group,0)<0 && kill(-group,0)<0 && errno==ESRCH)break;\n        for(size_t i=0;i<sizeof(base)/sizeof(base[0]);i++)record(f,t,base[i]);\n        for(size_t i=0;i<sizeof(patterns)/sizeof(patterns[0]);i++)pattern(f,t,patterns[i]);\n        processes(f,t,group);\n        if(sample%10==0){record(f,t,\"/proc/interrupts\");record(f,t,\"/proc/softirqs\");}\n        fflush(f);\n        next+=1000000;\n        unsigned long long n=now_us();\n        if(next<n)next=n+1000000;\n        unsigned long long wait=next-n;\n        struct timespec ts={(time_t)(wait/1000000),(long)(wait%1000000)*1000};\n        while(!stop && nanosleep(&ts,&ts)<0 && errno==EINTR){}\n    }\n    fprintf(f,\"%llu\\tmeta\\tend\\n\",now_us());fclose(f);return 0;\n}\n")

E="src/pc/sdk/libetc.c"
change(E,'#include "pc/debug/log.h"','#include "pc/debug/log.h"\n#include "../../../h36s/bench.h"')
change(E,"        static unsigned intervals, interval_min = ~0u, interval_max;",
"""        static unsigned intervals, interval_min = ~0u, interval_max;
        static FILE *bench_file;
        static int bench_tried;
        static unsigned bench_rows;
        static uint64_t bench_last_cpu;
        unsigned bench_g=0,bench_p=0;
        FILE *bench=hb_open(&bench_file,&bench_tried,"frames.csv",
            "monotonic_us,frame,shown,vblank,interval_us,game_us,present_us,post_present_us,thread_cpu_us,draw_us,draw_words,clock_rate\\n");""")
change(E,"            if (g > 20000 || p > 20000) {",
"            bench_g=g; bench_p=p;\n            if (g > 20000 || p > 20000) {")
change(E,"                intervals++;\n                interval_sum += interval;",
"""                if(bench) {
                    uint64_t cpu=hb_us(CLOCK_THREAD_CPUTIME_ID);
                    uint64_t stamp=(uint64_t)left.tv_sec*1000000u+(uint64_t)left.tv_nsec/1000u;
                    uint64_t post=(uint64_t)(left.tv_sec-t1.tv_sec)*1000000u+(int64_t)(left.tv_nsec-t1.tv_nsec)/1000;
                    fprintf(bench,"%llu,%u,%u,%u,%u,%u,%u,%llu,%llu,%u,%u,%d\\n",
                        (unsigned long long)stamp,Memories_PresentedFrames(),Memories_ShownFrames(),Platform_VBlankCount(),
                        interval,bench_g,bench_p,(unsigned long long)post,
                        (unsigned long long)(bench_last_cpu && cpu>=bench_last_cpu ? cpu-bench_last_cpu : 0),
                        frame_stats.draw_us,frame_stats.draw_words,Platform_ClockRate());
                    bench_last_cpu=cpu; hb_flush(bench,&bench_rows);
                }
                intervals++;
                interval_sum += interval;""")
S="src/pc/platform/sdl.c"
change(S,'enum { PHASE_EVENTS, PHASE_COPY, PHASE_COMPOSE, PHASE_SWAP, PHASES };',
'''#include "../../../h36s/bench.h"
enum { PHASE_EVENTS, PHASE_COPY, PHASE_COMPOSE, PHASE_SWAP, PHASES };
static uint64_t hb_phase[PHASES];
static FILE *hb_present_file;
static int hb_present_tried;
static unsigned hb_present_rows;''')
change(S,"    phases.total[phase] += us;","    phases.total[phase] += us;\n    hb_phase[phase] += us;")
change(S,"    unsigned images, image_us, image_max;\n    if (!Log_Enabled(LOG_FRAMES)) {",
'''    unsigned images, image_us, image_max;
    FILE *bench=hb_open(&hb_present_file,&hb_present_tried,"present.csv",
        "monotonic_us,frame,events_us,copy_us,compose_us,swap_us\\n");
    if(bench) {
        fprintf(bench,"%llu,%u,%llu,%llu,%llu,%llu\\n",(unsigned long long)real_now_us(),current_frame,
            (unsigned long long)hb_phase[PHASE_EVENTS],(unsigned long long)hb_phase[PHASE_COPY],
            (unsigned long long)hb_phase[PHASE_COMPOSE],(unsigned long long)hb_phase[PHASE_SWAP]);
        hb_flush(bench,&hb_present_rows);
    }
    memset(hb_phase,0,sizeof(hb_phase));
    if (!Log_Enabled(LOG_FRAMES)) {''')
G="src/pc/render/gl_picture.c"
change(G,"int GlPicture_Replay(void)\n{",
'''#include "../../../h36s/bench.h"
#include "../../../h36s/bench_gpu.h"
int GlPicture_Replay(void)
{''')
change(G,"    struct timespec t0;\n    if (!on) return 0;",
'''    struct timespec t0;
    static FILE *bench_file;
    static int bench_tried;
    static unsigned bench_rows;
    FILE *bench=hb_open(&bench_file,&bench_tried,"replay.csv",
        "monotonic_us,frame,replay_cpu_wall_us,command_words,scale,vram_bytes,draws,copies,blits,quads,patches,resync\\n");
    size_t bytes_before=stats.vram_bytes;
    unsigned draws_before=stats.draws,copies_before=stats.copies,blits_before=stats.blits,
        quads_before=stats.quads,patches_before=stats.patches;
    if (!on) return 0;''')
change(G,"    if (vertex_array) glBindVertexArray_(vertex_array);\n    gl_ActiveTexture(GL_TEXTURE0);",
"    if(bench) hbq_begin();\n    if (vertex_array) glBindVertexArray_(vertex_array);\n    gl_ActiveTexture(GL_TEXTURE0);")
change(G,"        total_us += (unsigned)((t1.tv_sec - t0.tv_sec) * 1000000 + (t1.tv_nsec - t0.tv_nsec) / 1000);",
'''        unsigned replay_us=(unsigned)((t1.tv_sec-t0.tv_sec)*1000000+(t1.tv_nsec-t0.tv_nsec)/1000);
        if(bench) {
            hbq_end();
            fprintf(bench,"%llu,%u,%u,%zu,%d,%zu,%u,%u,%u,%u,%u,%d\\n",
                (unsigned long long)hb_us(CLOCK_MONOTONIC),Memories_PresentedFrames(),replay_us,count,scale,
                stats.vram_bytes-bytes_before,stats.draws-draws_before,stats.copies-copies_before,
                stats.blits-blits_before,stats.quads-quads_before,stats.patches-patches_before,overflow||wanted_resync);
            hb_flush(bench,&bench_rows);
        }
        total_us += replay_us;''')
change(G,"static void delete_names(void)\n{\n    int i;","static void delete_names(void)\n{\n    int i;\n    hbq_reset(1);")
change(G,"static void forget_names(void)\n{\n    int bank;","static void forget_names(void)\n{\n    int bank;\n    hbq_reset(0);")
L="h36s/launcher.sh"
change(L,'printf \'[H36S] disc=%s\\n\' "$DISC"',
'''printf '[H36S] disc=%s\\n' "$DISC"
# Benchmark is opt-in; preserve the regular launch path.
if [ "\${H36S_BENCH:-0}" = 1 ]; then
    export H36S_BENCH_DIR="$BASE/benchmark/run-$(date +%Y%m%d-%H%M%S)-$$"
    mkdir -p "$H36S_BENCH_DIR" || exit 1
    export MEMORIES_PROFILE="$H36S_BENCH_DIR/cpu-profile.txt"
    printf 'benchmark_dir=%s\\nvsync=%s\\nfull_vram=%s\\ngpu_timer=%s\\n' "$H36S_BENCH_DIR" "$MEMORIES_VSYNC" "\${H36S_FULL_VRAM:-0}" "\${H36S_GPU_TIMER:-0}" > "$H36S_BENCH_DIR/config.txt"
    printf '[H36S] benchmark=%s\\n' "$H36S_BENCH_DIR"
else
    unset H36S_BENCH_DIR
fi
sampler=""
bench_start() {
    if [ -n "\${H36S_BENCH_DIR:-}" ] && [ -x "$BASE/bench-sampler" ]; then
        "$BASE/bench-sampler" "$1" "$H36S_BENCH_DIR/system.tsv" &
        sampler=$!
    fi
}
bench_stop() {
    if [ -n "$sampler" ]; then
        kill -TERM "$sampler" 2>/dev/null || true
        # Do not wait indefinitely on a vendor sysfs read.
        sampler=""
    fi
}'''.replace(r'\$','$'))
change(L,"    game=$!\n    (","    game=$!\n    bench_start \"$game\"\n    (")
change(L,'    wait "$game"\n    RC=$?', '    wait "$game"\n    RC=$?\n    bench_stop')
change(L,"else\n    ./memories-h36s\n    RC=$?\nfi",
'''else
    ./memories-h36s &
    game=$!
    bench_start "$game"
    wait "$game"
    RC=$?
    bench_stop
fi
if [ -n "\${H36S_BENCH_DIR:-}" ]; then
    cp "$LOG" "$H36S_BENCH_DIR/engine.log" 2>/dev/null || true
    printf 'exit=%s\\n' "$RC" >> "$H36S_BENCH_DIR/config.txt"
fi'''.replace(r'\$','$'))
P="h36s/package.sh"
change(P,'cp h36s/launcher.sh "$OUT/Yu-Gi-Oh Forbidden Memories.sh"',
'''cp h36s/launcher.sh "$OUT/Yu-Gi-Oh Forbidden Memories.sh"
aarch64-linux-gnu-gcc -std=gnu11 -O2 -Wall -Wextra -mcpu=cortex-a53 h36s/bench_sampler.c -o "$OUT/yfm-h36s/bench-sampler"
readelf -h "$OUT/yfm-h36s/bench-sampler" | grep -q AArch64
cat > "$OUT/Yu-Gi-Oh Benchmark.sh" <<'SH'
#!/bin/sh
export H36S_BENCH=1 H36S_GPU_TIMER=0
exec "$(dirname "$0")/Yu-Gi-Oh Forbidden Memories.sh"
SH
cat > "$OUT/Yu-Gi-Oh Benchmark GPU.sh" <<'SH'
#!/bin/sh
export H36S_BENCH=1 H36S_GPU_TIMER=1
exec "$(dirname "$0")/Yu-Gi-Oh Forbidden Memories.sh"
SH
chmod +x "$OUT/Yu-Gi-Oh Benchmark.sh" "$OUT/Yu-Gi-Oh Benchmark GPU.sh"
cp h36s/BENCHMARK.txt "$OUT/BENCHMARK.txt"''')
p=Path(P)
p.write_text(p.read_text().replace("YFM-H36S-port-v0.2.zip","YFM-H36S-benchmark-v0.3.zip"))
Path("h36s/BENCHMARK.txt").write_text("""H36S BENCHMARK v0.3 (base v0.2, no rendering changes)
Back up your user directory. Extract into roms/ports keeping game/rpg-yfm.bin and user.
Run Yu-Gi-Oh Benchmark for 5-10 minutes: intro, menus, Library, duel, fusions, enemy turns.
Exit with Select+Start held for one second. Copy the complete yfm-h36s/benchmark/run-* folder.
Optional SECOND test: Yu-Gi-Oh Benchmark GPU (asynchronous GL timer, only if extension is supported).
If it hangs, use the normal benchmark only. No firmware settings are changed.
frames.csv: per-frame wall and main-thread CPU time, draw list stats, vblank and shown counts.
present.csv: events, copy, overlay compose, swap time for shown frames.
replay.csv: CPU wall time submitting OpenGL, VRAM bytes and operation counts.
gpu.csv: sampled GPU replay elapsed time in ns (not total GPU utilization), if supported.
system.tsv: raw monotonic timestamped procfs/sysfs counters every second, per core/thread.
cpu-profile.txt: existing engine instruction-address samples, written on normal exit; not driver-wide.
engine.log: existing engine diagnostics; config.txt: run parameters.
Missing GPU busy counters are unknown, not zero. No glFinish or blocking result reads are added.
System sampling stops after 20 minutes; exit normally to flush CSV buffers.
""")
print("H36S benchmark instrumentation applied")
