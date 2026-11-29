# Scripts

Requirements: Python 3 with Pillow (raqm feature for Devanagari: `python3 -c "from PIL import features; print(features.check('raqm'))"` → True), ffmpeg/ffprobe. Fonts: macOS `/System/Library/Fonts/Kohinoor.ttc` (Kohinoor Devanagari). On Linux, edit the font path in both scripts to Noto Sans Devanagari (`fonts-noto-core`) and adjust `index=`.

## make_prayer_reel.py
One folder per reel:
```
reel-XX/images/*.png        N images, used in sorted order unless --order is given
reel-XX/lines.txt           N Hindi lines, one per scene
reel-XX/audio/line_N.mp3    optional voiceover per line (N = 0..N-1)
```
```bash
python3 make_prayer_reel.py <reel_dir> <out_name.mp4> [--order f1,f2,...] [--fit cover|pillar] [--tempo 1.1]
```
- `--fit cover` for full-size images (Flow/ChatGPT single images); `--fit pillar` for narrow images (blurred side fill, no drift).
- Scene length follows each voice line (+0.75 s pad, 0.5 s crossfades); words turn gold while spoken; first frame blurs into focus; original Sa-Pa drone under the voice; loudnorm −14 LUFS; silent-track fallback if no audio.
- 5 lines at tempo 1.1 ≈ 20–22 s (target). 8 lines ≈ 32 s (too long for now).
- Writes `<reel_dir>/<out_name>`; temp files in `<reel_dir>/.build` (safe to delete).
- To reuse some recorded lines for a shorter cut, copy the chosen `line_K.mp3` to `line_0..`, matching lines.txt order.

## make_story.py
```bash
python3 make_story.py <background.png> <out.png> "<title>" "<hindi line>" "<detail>"
```
1080×1920 product story: brand tag, `#ad · Affiliate link`, gold title, Hindi line, detail, "नीचे Link पर tap करें" + arrow; prints where the empty link-sticker zone starts.
