# -*- coding: utf-8 -*-
"""
配置驱动版视频生产脚本
用法:
    python make_v2.py 脚本\第02条.json
    python make_v2.py 脚本\第02条.json --zoom     # 加缓慢推近镜头(降低静态图跳出率)

换一条视频 = 换一个 json 文件。不需要改代码。
"""
import asyncio, os, subprocess, glob, json, sys
from PIL import Image, ImageDraw, ImageFont, ImageEnhance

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
GAP = 0.22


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


def pick_size(text, big, draw):
    f = 84 if big else 74
    while f > 58:
        font = ImageFont.truetype(FONT_B, f)
        rows = wrap(text, font, W - 150, draw)
        if all(draw.textlength(r, font=font) <= W - 140 for r in rows):
            return f
        f -= 4
    return 58


def render(text, frame_path, big, watermark):
    im = fit(Image.open(frame_path).convert("RGB"))
    im = ImageEnhance.Brightness(im).enhance(0.80)
    grad = Image.new("L", (1, H), 0)
    for y in range(H):
        if y < H * 0.55:
            v = 0
        else:
            v = int(min(0.72, (y - H * 0.55) / (H * 0.45) * 0.72) * 255)
        grad.putpixel((0, y), v)
    black = Image.new("RGB", (W, H), (0, 0, 0))
    im = Image.composite(black, im, grad.resize((W, H)))

    d = ImageDraw.Draw(im)
    size = pick_size(text, big, d)
    font = ImageFont.truetype(FONT_B, size)
    small = ImageFont.truetype(FONT_R, 34)

    tag = "虚构演绎 · 含AI生成内容"
    tw = d.textlength(tag, font=small)
    d.text(((W - tw) / 2, 96), tag, font=small, fill=(235, 235, 235))

    bw, bh = 420, 320
    m = Image.new("L", (bw, bh), 0)
    mp = m.load()
    for y in range(bh):
        for x in range(bw):
            a = (x / bw) ** 1.4 * 0.55 + (y / bh) ** 1.4 * 0.55
            mp[x, y] = int(min(1.0, a) * 215)
    corner = Image.new("RGB", (bw, bh), (0, 0, 0))
    im.paste(corner, (W - bw, H - bh), m)

    wm = ImageFont.truetype(FONT_R, 32)
    wtw = d.textlength(watermark, font=wm)
    d.text((W - wtw - 40, H - 118), watermark, font=wm, fill=(228, 228, 228),
           stroke_width=3, stroke_fill=(0, 0, 0))

    rows = wrap(text, font, W - 150, d)
    lh = size + 22
    total = len(rows) * lh
    y0 = int(H * 0.70) - total // 2
    for i, r in enumerate(rows):
        tw = d.textlength(r, font=font)
        d.text(((W - tw) / 2, y0 + i * lh), r, font=font, fill=(255, 255, 255),
               stroke_width=8, stroke_fill=(0, 0, 0))
    return im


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
        img = render(text, fp, big, watermark)
        ip = os.path.join(WORK, f"{vid}_f{i:03d}.png")
        img.save(ip)
        infos.append((ip, ap, max(d, 0.9) + GAP, text))
        print(f"  {i+1}/{len(lines)} {d:.2f}s  {text}")

    print("合成片段...")
    segs = []
    for i, (ip, ap, d, text) in enumerate(infos):
        seg = os.path.join(WORK, f"{vid}_s{i:03d}.mp4")
        if use_zoom:
            nf = max(2, int(d * FPS))
            vf = (f"scale=1620:2880,zoompan=z='min(1+0.0009*on,1.14)':"
                  f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
                  f"d={nf}:s={W}x{H}:fps={FPS}")
            cmd = [FFMPEG, "-y", "-loop", "1", "-i", ip, "-i", ap,
                   "-vf", vf,
                   "-c:v", "libx264", "-preset", "medium", "-crf", "20",
                   "-pix_fmt", "yuv420p", "-r", str(FPS),
                   "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-ac", "2",
                   "-t", f"{d:.3f}", "-shortest", seg]
        else:
            cmd = [FFMPEG, "-y", "-loop", "1", "-i", ip, "-i", ap,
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
    total = sum(x[2] for x in infos)
    print(f"完成: {final}  时长约 {total:.1f}s")

    if cfg.get("cover"):
        cover = render(cfg["cover"], frames[0], True, watermark)
        cover.save(os.path.join(OUT, f"{vid}_封面.jpg"), quality=92)
        print("封面已出")


asyncio.run(main())
