import asyncio, os, subprocess, glob, json
from PIL import Image, ImageDraw, ImageFont, ImageEnhance

BASE = r"D:\2026-11-27-08-22-04\video"
FRAMES = os.path.join(BASE, "frames")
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
VOICE = "zh-CN-YunjianNeural"
RATE = "-10%"
GAP = 0.22

fs = sorted(glob.glob(os.path.join(FRAMES, "*.png")))
F1, F2, F3 = fs[0], fs[1], fs[2]

# (句子, 画面, 是否重点句-加粗放大)
LINES = [
    ("我不教你怎么活", F1, True),
    ("我讲几个人给你听", F1, True),
    ("我五十三了", F1, False),
    ("这半辈子，见过不少人", F1, False),
    ("有个人失业半年", F2, False),
    ("每天早上七点照样出门", F2, False),
    ("在公园长椅上坐到下午五点", F2, False),
    ("回家跟老婆说，今天开会", F2, False),
    ("他不敢让她知道自己没班上", F2, True),
    ("还有个老太太", F3, False),
    ("儿子一年回来一次", F3, False),
    ("她提前十天开始买菜", F3, False),
    ("冰箱塞不下，就往阳台上放", F3, False),
    ("儿子走了以后", F3, False),
    ("那些菜她一个人吃了二十天", F3, True),
    ("我不评价他们过得对不对", F1, False),
    ("我就是觉得", F1, False),
    ("这些人的日子，值得有人讲一讲", F1, True),
    ("我是老许", F1, False),
    ("每天晚上八点，我讲一个给你听", F1, False),
    ("你身边有这样的人吗", F2, True),
    ("评论区说一句", F2, False),
    ("我下回讲给你听", F2, False),
]

FULL_TEXT = "，".join(l[0] for l in LINES)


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
    # 1) 找合适标点
    for p in "，。、！？：；":
        idx = [i for i, c in enumerate(text) if c == p and 4 <= i <= n - 4]
        if idx:
            i = min(idx, key=lambda x: abs(x - n / 2)) + 1
            return [text[:i], text[i:]]
    # 2) 按 9 字断，剩余过短则均分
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


def render(text, frame_path, big):
    im = fit(Image.open(frame_path).convert("RGB"))
    im = ImageEnhance.Brightness(im).enhance(0.80)
    # 底部渐变压暗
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

    # 顶部合规标注
    tag = "虚构演绎 · 含AI生成内容"
    tw = d.textlength(tag, font=small)
    d.text(((W - tw) / 2, 96), tag, font=small, fill=(235, 235, 235))

    # 右下角渐变压暗，盖住底图残留的工具水印
    bw, bh = 420, 320
    m = Image.new("L", (bw, bh), 0)
    mp = m.load()
    for y in range(bh):
        for x in range(bw):
            a = (x / bw) ** 1.4 * 0.55 + (y / bh) ** 1.4 * 0.55
            mp[x, y] = int(min(1.0, a) * 215)
    corner = Image.new("RGB", (bw, bh), (0, 0, 0))
    im.paste(corner, (W - bw, H - bh), m)

    # 右下角账号水印
    wm = ImageFont.truetype(FONT_R, 32)
    wtxt = "@老许讲人生"
    wtw = d.textlength(wtxt, font=wm)
    d.text((W - wtw - 40, H - 118), wtxt, font=wm, fill=(228, 228, 228),
           stroke_width=3, stroke_fill=(0, 0, 0))

    rows = wrap(text, font, W - 150, d)
    lh = size + 22
    total = len(rows) * lh
    y0 = int(H * 0.70) - total // 2
    for i, r in enumerate(rows):
        tw = d.textlength(r, font=font)
        x = (W - tw) / 2
        y = y0 + i * lh
        d.text((x, y), r, font=font, fill=(255, 255, 255),
               stroke_width=8, stroke_fill=(0, 0, 0))
    return im


async def tts(text, path):
    import edge_tts
    c = edge_tts.Communicate(text, VOICE, rate=RATE)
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
    print("TTS 生成中...")
    infos = []
    for i, (text, frame, big) in enumerate(LINES):
        ap = os.path.join(WORK, f"a{i:03d}.mp3")
        await tts(text, ap)
        d = dur(ap)
        img = render(text, frame, big)
        ip = os.path.join(WORK, f"f{i:03d}.png")
        img.save(ip)
        infos.append((ip, ap, max(d, 0.9) + GAP, text))
        print(f"  {i+1}/{len(LINES)} {d:.2f}s  {text}")

    print("合成片段...")
    segs = []
    for i, (ip, ap, d, text) in enumerate(infos):
        seg = os.path.join(WORK, f"s{i:03d}.mp4")
        cmd = [FFMPEG, "-y", "-loop", "1", "-i", ip, "-i", ap,
               "-c:v", "libx264", "-preset", "medium", "-crf", "20",
               "-pix_fmt", "yuv420p", "-r", str(FPS),
               "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-ac", "2",
               "-t", f"{d:.3f}", "-shortest", seg]
        subprocess.run(cmd, capture_output=True)
        segs.append(seg)

    lst = os.path.join(WORK, "list.txt")
    with open(lst, "w", encoding="utf-8") as f:
        for s in segs:
            f.write(f"file '{s.replace(chr(92), '/')}'\n")
    final = os.path.join(OUT, "shipin_v1.mp4")
    subprocess.run([FFMPEG, "-y", "-f", "concat", "-safe", "0", "-i", lst,
                    "-c", "copy", final], capture_output=True)
    total = sum(x[2] for x in infos)
    print(f"完成: {final}  时长约 {total:.1f}s")

    # 封面
    cover = render("53岁，我讲几个人的日子", F1, True)
    cover.save(os.path.join(OUT, "cover_v1.jpg"), quality=92)
    print("封面已出")


asyncio.run(main())
