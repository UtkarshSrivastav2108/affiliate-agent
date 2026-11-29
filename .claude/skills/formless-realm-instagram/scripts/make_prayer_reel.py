"""Formless Realm prayer reel builder.

Folder layout (one folder per reel):
  reel-XX/images/*.png      8 images, used in sorted order unless --order is given
  reel-XX/lines.txt         8 Hindi lines (one per scene)
  reel-XX/audio/line_N.mp3  optional voiceover per line (N = 0..7)

Output: reel-XX/<name>.mp4, 1080x1920 30fps. Scene length follows each voice line; words turn gold
while the line is spoken; soft original tanpura-style drone under the voice.

usage: python3 make_prayer_reel.py <reel_dir> <out_name.mp4> [--order f1,f2,...] [--fit cover|pillar]
       [--tempo 1.06]
"""
import sys, os, math, glob, subprocess, argparse
from PIL import Image, ImageDraw, ImageFont, ImageFilter

ap = argparse.ArgumentParser()
ap.add_argument("reel_dir"); ap.add_argument("out_name")
ap.add_argument("--order", default=""); ap.add_argument("--fit", default="cover", choices=["cover", "pillar"])
ap.add_argument("--tempo", type=float, default=1.06)
a = ap.parse_args()

W, H, FPS = 1080, 1920, 30
XF, PAD, MIN_SCENE = 0.5, 0.75, 2.8
FONT = ImageFont.truetype("/System/Library/Fonts/Kohinoor.ttc", 70, index=2)
GOLD, WHITE = (255, 205, 110), (255, 255, 255)
D = a.reel_dir
imgs = [os.path.join(D, "images", f) for f in a.order.split(",")] if a.order else sorted(glob.glob(os.path.join(D, "images", "*.png")))
lines = [l.strip() for l in open(os.path.join(D, "lines.txt"), encoding="utf-8") if l.strip()]
N = len(lines); assert len(imgs) == N, f"{len(imgs)} images vs {N} lines"
audio = [os.path.join(D, "audio", f"line_{i}.mp3") for i in range(N)]
has_audio = all(os.path.exists(p) for p in audio)
tmp = os.path.join(D, ".build"); os.makedirs(tmp, exist_ok=True)

def dur(p):
    return float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", p]))

# ---------- timeline ----------
voice_len = [dur(p) / a.tempo for p in audio] if has_audio else [2.9] * N
scene_len = [max(MIN_SCENE, v + PAD) for v in voice_len]
starts = [0.0]
for L in scene_len[:-1]: starts.append(starts[-1] + L - XF)
TOTAL = starts[-1] + scene_len[-1] + 0.4
VOICE_OFF = [0.15 if i == 0 else XF * 0.6 for i in range(N)]

# ---------- images ----------
def prep(p):
    im = Image.open(p).convert("RGB")
    if a.fit == "pillar" and im.width / im.height < 0.5:
        bg = im.resize((W, round(im.height * W / im.width)), Image.LANCZOS)
        top = (bg.height - H) // 2; bg = bg.crop((0, top, W, top + H)).filter(ImageFilter.GaussianBlur(40))
        bg = Image.eval(bg, lambda v: int(v * 0.55))
        fg = im.resize((round(im.width * H / im.height), H), Image.LANCZOS).filter(ImageFilter.UnsharpMask(2, 80, 2))
        m = Image.new("L", fg.size, 255); dm = ImageDraw.Draw(m); fe = max(8, fg.width // 9)
        for x in range(fe):
            v = int(255 * (x / fe) ** 1.6); dm.line([(x, 0), (x, fg.height)], fill=v); dm.line([(fg.width - 1 - x, 0), (fg.width - 1 - x, fg.height)], fill=v)
        bg.paste(fg, ((W - fg.width) // 2, 0), m); im = bg
    s = max(W / im.width, H / im.height) * 1.10
    return im.resize((round(im.width * s), round(im.height * s)), Image.LANCZOS)
bases = [prep(p) for p in imgs]

def kenburns(i, t):
    im = bases[i]; p = min(1, t / scene_len[i])
    z = 1.0 + 0.08 * (0.5 - 0.5 * math.cos(math.pi * p))
    cw, ch = W / z, H / z
    drift = 0 if a.fit == "pillar" else (0.15 if i % 2 else -0.15)
    dx = (im.width - cw) * (0.5 + drift * (p - 0.5))
    dy = (im.height - ch) * 0.45
    return im.resize((W, H), Image.BICUBIC, box=(dx, dy, dx + cw, dy + ch))

# ---------- karaoke text ----------
def layout(text):
    d = ImageDraw.Draw(Image.new("L", (1, 1))); sp = d.textlength(" ", font=FONT); maxw = 920
    rows, cur, curw = [], [], 0
    for w_ in text.split():
        wl = d.textlength(w_, font=FONT)
        if cur and curw + sp + wl > maxw: rows.append((cur, curw)); cur, curw = [], 0
        cur.append((w_, wl)); curw += (sp if len(cur) > 1 else 0) + wl
    rows.append((cur, curw))
    out = []; y0 = 1290 - (len(rows) - 1) * 48
    for r, (ws, rw) in enumerate(rows):
        x = (W - rw) / 2
        for w_, wl in ws: out.append((w_, x, y0 + r * 96)); x += wl + sp
    return out
cache = {}
def text_layer(i, k):
    if (i, k) in cache: return cache[(i, k)]
    placed = layout(lines[i])
    mask = Image.new("L", (W, H)); col = Image.new("RGBA", (W, H), (0, 0, 0, 0)); glow = Image.new("L", (W, H))
    dm, dc, dg = ImageDraw.Draw(mask), ImageDraw.Draw(col), ImageDraw.Draw(glow)
    for j, (w_, x, y) in enumerate(placed):
        dm.text((x, y), w_, font=FONT, fill=255, anchor="ls")
        dc.text((x, y), w_, font=FONT, fill=(GOLD if j < k else WHITE) + (255,), anchor="ls")
        if j < k: dg.text((x, y), w_, font=FONT, fill=255, anchor="ls")
    lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    lay.paste((0, 0, 0, 255), (0, 0), mask.filter(ImageFilter.GaussianBlur(9)).point(lambda v: min(255, int(v * 2.2))))
    gl = Image.new("RGBA", (W, H), GOLD + (0,)); gl.putalpha(glow.filter(ImageFilter.GaussianBlur(14)).point(lambda v: int(v * 0.8)))
    lay = Image.alpha_composite(Image.alpha_composite(lay, gl), col)
    cache[(i, k)] = lay; return lay

def scene_at(t):
    i = 0
    for j in range(N):
        if t >= starts[j]: i = j
    return i

def frame_at(t):
    i = scene_at(t); lt = t - starts[i]
    img = kenburns(i, lt)
    if i > 0 and lt < XF:  # crossfade from previous scene
        img = Image.blend(kenburns(i - 1, t - starts[i - 1]), img, lt / XF)
    if i == 0 and lt < 0.8:
        img = img.filter(ImageFilter.GaussianBlur(18 * (1 - lt / 0.8) ** 1.5))
    if t > TOTAL - 0.7:
        img = Image.blend(img, Image.new("RGB", (W, H)), min(1, (t - (TOTAL - 0.7)) / 0.7))
    nw = len(lines[i].split()); vs = VOICE_OFF[i]
    prog = (lt - vs) / max(0.5, voice_len[i] * 0.92)
    k = max(0, min(nw, int(prog * nw + 1))) if lt >= vs else 0
    lay = text_layer(i, k)
    fade_in = 1 if i == 0 else min(1, max(0, (lt - XF * 0.3) / 0.3))
    end = scene_len[i] - (XF if i < N - 1 else 0.7)
    alpha = fade_in * min(1, max(0, (end - lt) / 0.25 + (0 if i < N - 1 else 1)))
    if alpha > 0:
        la = lay.copy(); la.putalpha(lay.getchannel("A").point(lambda v: int(v * alpha)))
        img = Image.alpha_composite(img.convert("RGBA"), la).convert("RGB")
    return img

# ---------- video (silent) ----------
vid = os.path.join(tmp, "video.mp4")
nframes = int(round(TOTAL * FPS))
p = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS),
                      "-i", "-", "-c:v", "libx264", "-preset", "slow", "-crf", "17", "-pix_fmt", "yuv420p", vid], stdin=subprocess.PIPE)
for f in range(nframes): p.stdin.write(frame_at(f / FPS).tobytes())
p.stdin.close(); p.wait()

# ---------- audio: voice lines + original drone ----------
out = os.path.join(D, a.out_name)
inputs, filt, labels = [], [], []
T = f"{TOTAL:.3f}"
# drone: Sa-Pa-Sa' tanpura-like stack (C), slow swell, chorus + echo for space
drone = ("sine=f=130.81:d={T},volume=0.30[s1];sine=f=196.00:d={T},volume=0.20[s2];sine=f=261.63:d={T},volume=0.16[s3];"
         "sine=f=65.41:d={T},volume=0.26[s4];sine=f=392.00:d={T},volume=0.05[s5];"
         "[s1][s2][s3][s4][s5]amix=inputs=5:normalize=0,tremolo=f=0.18:d=0.35,"
         "chorus=0.6:0.9:55|70:0.4|0.32:0.25|0.4:2|1.3,aecho=0.8:0.8:700|1300:0.35|0.25,lowpass=f=1600,"
         "afade=t=in:d=1.5,afade=t=out:st={fo}:d=1.5,volume=0.22[pad]").format(T=T, fo=f"{TOTAL-1.6:.3f}")
filt.append(drone)
if has_audio:
    for i, pth in enumerate(audio):
        inputs += ["-i", pth]
        ms = int((starts[i] + VOICE_OFF[i]) * 1000)
        filt.append(f"[{i}:a]atempo={a.tempo},aresample=48000,adelay={ms}|{ms},apad=whole_dur={T}[v{i}]")
        labels.append(f"[v{i}]")
    filt.append("".join(labels) + f"amix=inputs={N}:normalize=0,acompressor=threshold=0.2:ratio=3,volume=1.0[voice]")
    filt.append("[voice][pad]amix=inputs=2:normalize=0,loudnorm=I=-14:TP=-1.5:LRA=11,atrim=0:" + T + "[aout]")
else:
    filt.append("[pad]loudnorm=I=-18:TP=-1.5,atrim=0:" + T + "[aout]")
wav = os.path.join(tmp, "audio.wav")
subprocess.check_call(["ffmpeg", "-y", "-loglevel", "error", *inputs, "-filter_complex", ";".join(filt), "-map", "[aout]", "-ar", "48000", "-ac", "2", wav])
subprocess.check_call(["ffmpeg", "-y", "-loglevel", "error", "-i", vid, "-i", wav, "-map", "0:v", "-map", "1:a", "-c:v", "copy",
                       "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart", out])
print(out, f"{TOTAL:.1f}s", "voice" if has_audio else "no-voice")
