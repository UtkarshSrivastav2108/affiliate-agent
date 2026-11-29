#!/usr/bin/env python3
"""Owner product media for videos: exact product photos/clips -> data/media/owner/<ASIN>/ (auto-READY).

  python3 scripts/video_assets.py add B0XXXXXXX ~/Downloads/kettle1.jpg ~/Downloads/kettle.mp4
  python3 scripts/video_assets.py list

Every file is validated first (decodable photo at least 600x900 px and not blank, or a readable clip of 1 s+
at 480p+). Use only media you shot yourself or have the right to use — never Amazon or seller photos.
"""
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gs_common as gs  # noqa: E402
import video_render as vr  # noqa: E402


def add(key, files, owner_dir=None):
    owner_dir = Path(owner_dir or vr.OWNER) / key
    products = {gs.product_key(p) for p in gs.load_json(gs.DATA / "products.json", [])}
    if key not in products:
        return 1, [f"{key}: not in data/products.json"]
    out, added = [], 0
    for f in map(Path, files):
        ext = f.suffix.lower()
        if ext in vr.IMAGE_EXT:
            why = vr.validate_image(f)
        elif ext in vr.CLIP_EXT:
            why = vr.validate_clip(f)
        else:
            why = f"unsupported file type {ext or '?'} (use jpg/png/webp or mp4/mov)"
        if why:
            out.append(f"rejected {f.name}: {why}")
            continue
        owner_dir.mkdir(parents=True, exist_ok=True)
        dest = owner_dir / f.name.replace(" ", "-")
        shutil.copy2(f, dest)
        added += 1
        out.append(f"added {dest.relative_to(gs.ROOT) if dest.is_relative_to(gs.ROOT) else dest}")
    if added:
        vr.record_visual(key, {"source": "owner", "exact": True, "files": sorted(p.name for p in owner_dir.iterdir())}, "READY")
    return (0 if added else 1), out


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["add"] and len(argv) >= 3:
        code, lines = add(argv[1], argv[2:])
        print("\n".join(lines))
        return code
    if argv[:1] == ["list"]:
        for d in sorted(vr.OWNER.glob("*")) if vr.OWNER.exists() else []:
            print(f"{d.name}: {', '.join(sorted(p.name for p in d.iterdir()))}")
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
