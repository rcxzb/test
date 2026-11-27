# -*- coding: utf-8 -*-
"""
配置驱动版视频生产脚本
用法:
    python make_v2.py 脚本\第02条.json
    python make_v2.py 脚本\第02条.json --zoom     # 加缓慢推近镜头(降低静态图跳出率)

换一条视频 = 换一个 json 文件。不需要改代码。
"""
import asyncio, os, subprocess, glob, json, sys
from PIL import Image, ImageDraw, ImageFont, ImageEnhance, ImageFilter

BASE = os.path.dirname(os.path.abspath(__file__))
WORK = os.path.join(BASE, "work")
OUT = os.path.join(BASE, "out")
for d in (WORK, OUT):
    os.makedirs(d, exist_ok=True)

FFMPEG = None
try:
    import imageio_ffmpeg
    FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()
except Exception:
    FFMPEG = "ffmpeg"

W, H, FPS = 1080, 1920, 25
FONT_B = r"C:\Windows\Fonts\msyhbd.ttc"
FONT_R = r"C:\Windows\Fonts\msyh.ttc"
GAP = 0.14


def fit(img, size=(W, H)):
    w, h = img.size
    tr = W / H
    if w / h > tr:
        nw = int(h * tr)
        left = (w - nw) // 2
        img = img.crop((left, 0, left + nw, h))
    else:
        nh = int(w / tr)
        top = (h - nh) // 2
        img = img.crop((0, top, w, top + nh))
    return img.resize(size, Image.LANCZOS)


def wrap(text, font, maxw, draw):
    """中文断行：优先标点，其次按 9 字，避免把词拆碎。"""
    n = len(text)
    if n <= 11:
        return [text]
    for p in "，。、！？：；":
        idx = [i for i, c in enumerate(text) if c == p and 4 <= i <= n - 4]
        if idx:
            i = min(idx, key=lambda x: abs(x - n / 2)) + 1
            return [text[:i], text[i:]]
    cut = 9
    if n - cut < 3:
        cut = n // 2
    return [text[:cut], text[cut:]]


def pick_size(text, big, draw, scale=1.0):
    f = int((84 if big else 74) * scale)
    lo = int(58 * scale)
    while f > lo:
        font = ImageFont.truetype(FONT_B, f)
        rows = wrap(text, font, W - 150, draw)
        if all(draw.textlength(r, font=font) <= W - 140 for r in rows):
            return f
        f -= 4
    return lo


def render_bg(frame_path):
    """背景层：只裁切 + 提亮 + 盖掉工具水印，不烧字幕（字幕另叠，避免被运镜裁掉）。"""
    im = fit(Image.open(frame_path).convert("RGB"))
    im = ImageEnhance.Brightness(im).enhance(0.92)
    bw, bh = 300, 120
    box = (W - bw, H - bh, W, H)
    patch = im.crop(box).filter(ImageFilter.GaussianBlur(14))
    patch = ImageEnhance.Brightness(patch).enhance(0.86)
    im.paste(patch, box)
    return im


def render_overlay(text, big, watermark, tag_text="AI 生成画面", scale=1.0, text_y=0.74):
    """字幕层：透明底，叠在运镜画面之上，不随画面缩放移动。"""
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    grad = Image.new("L", (1, H), 0)
    for y in range(H):
        if y < H * 0.58:
            v = 0
        else:
            v = int(min(0.62, (y - H * 0.58) / (H * 0.42) * 0.62) * 255)
        grad.putpixel((0, y), v)
    shade = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    shade.putalpha(grad.resize((W, H)))
    im = Image.alpha_composite(im, shade)

    d = ImageDraw.Draw(im)
    size = pick_size(text, big, d, scale)
    font = ImageFont.truetype(FONT_B, size)
    small = ImageFont.truetype(FONT_R, 34)

    tw = d.textlength(tag_text, font=small)
    d.text(((W - tw) / 2, 96), tag_text, font=small, fill=(235, 235, 235))

    wm = ImageFont.truetype(FONT_R, 32)
    wtw = d.textlength(watermark, font=wm)
    d.text((W - wtw - 40, H - 118), watermark, font=wm, fill=(228, 228, 228),
           stroke_width=3, stroke_fill=(0, 0, 0))

    rows = wrap(text, font, W - 150, d)
    lh = size + 22
    total = len(rows) * lh
    y0 = int(H * text_y) - total // 2
    for i, r in enumerate(rows):
        tw = d.textlength(r, font=font)
        d.text(((W - tw) / 2, y0 + i * lh), r, font=font, fill=(255, 255, 255),
               stroke_width=8, stroke_fill=(0, 0, 0))
    return im


def render_flat(frame_path, text, big, watermark, tag_text="AI 生成画面",
                scale=1.0, text_y=0.74):
    """封面用：背景与字幕合成一张不透明图。"""
    bg = render_bg(frame_path).convert("RGBA")
    ov = render_overlay(text, big, watermark, tag_text, scale, text_y)
    return Image.alpha_composite(bg, ov).convert("RGB")


async def tts(text, path, voice, rate):
    import edge_tts
    c = edge_tts.Communicate(text, voice, rate=rate)
    await c.save(path)


def dur(path):
    out = subprocess.run([FFMPEG, "-i", path], capture_output=True, text=True,
                         encoding="utf-8", errors="ignore").stderr
    for line in out.splitlines():
        if "Duration:" in line:
            t = line.split("Duration:")[1].split(",")[0].strip()
            h, m, s = t.split(":")
            return int(h) * 3600 + int(m) * 60 + float(s)
    return 0.0


async def main():
    if len(sys.argv) < 2:
        print("用法: python make_v2.py 脚本\\第02条.json [--zoom]")
        return
    cfg_path = sys.argv[1]
    if not os.path.isabs(cfg_path):
        cfg_path = os.path.join(BASE, cfg_path)
    use_zoom = "--zoom" in sys.argv

    with open(cfg_path, "r", encoding="utf-8") as f:
        cfg = json.load(f)

    vid = cfg.get("id", "output")
    voice = cfg.get("voice", "zh-CN-YunjianNeural")
    rate = cfg.get("rate", "-8%")
    watermark = cfg.get("watermark", "")
    tag_text = cfg.get("tag", "AI 生成画面")
    scale = cfg.get("font_scale", 1.0)
    text_y = cfg.get("text_y", 0.74)
    frames = [os.path.join(BASE, p) if not os.path.isabs(p) else p
              for p in cfg["frames"]]
    lines = cfg["lines"]

    print(f"=== {vid} | {len(lines)} 句 | {len(frames)} 张图 | zoom={use_zoom} ===")
    infos = []
    for i, ln in enumerate(lines):
        text = ln["text"]
        fp = frames[ln.get("frame", 0)]
        big = ln.get("big", False)
        ap = os.path.join(WORK, f"{vid}_a{i:03d}.mp3")
        await tts(text, ap, voice, rate)
        d = dur(ap)
        bp = os.path.join(WORK, f"{vid}_b{i:03d}.png")
        render_bg(fp).save(bp)
        op = os.path.join(WORK, f"{vid}_o{i:03d}.png")
        render_overlay(text, big, watermark, tag_text, scale, text_y).save(op)
        infos.append((bp, op, ap, max(d, 0.9) + GAP, text, ln.get("motion")))
        print(f"  {i+1}/{len(lines)} {d:.2f}s  {text}")

    print("合成片段...")
    segs = []
    MOTIONS = ["in", "out", "left", "right", "in", "right", "out", "left"]
    Z = 1.18
    for i, (bp, op, ap, d, text, mo) in enumerate(infos):
        seg = os.path.join(WORK, f"{vid}_s{i:03d}.mp4")
        if use_zoom:
            nf = max(2, int(d * FPS))
            m = mo or MOTIONS[i % len(MOTIONS)]
            step = 0.18 / nf
            if m == "in":
                zv = f"min(1+{step:.6f}*on,{Z})"
                xv = "iw/2-(iw/zoom/2)"
                yv = "ih/2-(ih/zoom/2)"
            elif m == "out":
                zv = f"max({Z}-{step:.6f}*on,1)"
                xv = "iw/2-(iw/zoom/2)"
                yv = "ih/2-(ih/zoom/2)"
            elif m == "left":
                zv = f"{Z}"
                xv = f"(iw-iw/zoom)*(1-on/{nf})"
                yv = "ih/2-(ih/zoom/2)"
            else:
                zv = f"{Z}"
                xv = f"(iw-iw/zoom)*(on/{nf})"
                yv = "ih/2-(ih/zoom/2)"
            vf = (f"scale=1620:2880,zoompan=z='{zv}':x='{xv}':y='{yv}':"
                  f"d={nf}:s={W}x{H}:fps={FPS}")
            fc = f"[0:v]{vf}[bg];[bg][2:v]overlay=0:0[v]"
            cmd = [FFMPEG, "-y", "-loop", "1", "-i", bp, "-i", ap,
                   "-loop", "1", "-i", op,
                   "-filter_complex", fc, "-map", "[v]", "-map", "1:a",
                   "-c:v", "libx264", "-preset", "medium", "-crf", "20",
                   "-pix_fmt", "yuv420p", "-r", str(FPS),
                   "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-ac", "2",
                   "-t", f"{d:.3f}", "-shortest", seg]
        else:
            fc = "[0:v][1:v]overlay=0:0[v]"
            cmd = [FFMPEG, "-y", "-loop", "1", "-i", bp, "-loop", "1", "-i", op,
                   "-i", ap,
                   "-filter_complex", fc, "-map", "[v]", "-map", "2:a",
                   "-c:v", "libx264", "-preset", "medium", "-crf", "20",
                   "-pix_fmt", "yuv420p", "-r", str(FPS),
                   "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-ac", "2",
                   "-t", f"{d:.3f}", "-shortest", seg]
        r = subprocess.run(cmd, capture_output=True, text=True,
                           encoding="utf-8", errors="ignore")
        if not os.path.exists(seg):
            print(f"  [段{i} 失败] {r.stderr[-400:]}")
        segs.append(seg)

    lst = os.path.join(WORK, f"{vid}_list.txt")
    with open(lst, "w", encoding="utf-8") as f:
        for s in segs:
            f.write(f"file '{s.replace(chr(92), '/')}'\n")
    final = os.path.join(OUT, f"{vid}.mp4")
    subprocess.run([FFMPEG, "-y", "-f", "concat", "-safe", "0", "-i", lst,
                    "-c", "copy", final], capture_output=True)
    total = sum(x[3] for x in infos)
    print(f"完成: {final}  时长约 {total:.1f}s")

    if cfg.get("cover"):
        cover = render_flat(frames[0], cfg["cover"], True, watermark, tag_text, scale, text_y)
        cover.save(os.path.join(OUT, f"{vid}_封面.jpg"), quality=92)
        print("封面已出")


asyncio.run(main())
