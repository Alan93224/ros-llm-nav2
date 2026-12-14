# 產生每個地點的牆上圖卡（在 Windows 跑，需要 Segoe UI Emoji + 微軟正黑體）
from PIL import Image, ImageDraw, ImageFont
import os, sys
out = sys.argv[1]
ROOMS = [  # file, 中文, English, emoji, color
    ('dock',    '充電座', 'Charging Dock', '🔋⚡🔌', (46,160,67)),
    ('kitchen', '廚房',   'Kitchen',       '🍳🍽️🥛', (230,120,20)),
    ('bedroom', '臥室',   'Bedroom',       '🛏️😴🧸', (130,80,200)),
    ('living',  '客廳',   'Living Room',   '🛋️📺🪴', (40,110,220)),
    ('door',    '門口',   'Entrance',      '🚪📦🔔', (150,95,50)),
    ('study',   '書房',   'Study',         '📚✏️💻', (20,150,150)),
]
W, H = 1024, 768
emo = ImageFont.truetype('C:/Windows/Fonts/seguiemj.ttf', 109)
zh = ImageFont.truetype('C:/Windows/Fonts/msjhbd.ttc', 190)
en = ImageFont.truetype('C:/Windows/Fonts/segoeuib.ttf', 80)
for key, name, eng, icons, col in ROOMS:
    im = Image.new('RGB', (W, H), col); d = ImageDraw.Draw(im)
    d.rounded_rectangle((30, 30, W-30, H-30), 40, fill=(255,255,255))
    # emoji: 109px 原生大小畫一張再放大
    e = Image.new('RGBA', (600, 160), (0,0,0,0)); ImageDraw.Draw(e).text((0,10), icons.replace('\ufe0f',''), font=emo, embedded_color=True)
    e = e.crop(e.getbbox()); e = e.resize((int(e.width*1.6), int(e.height*1.6)), Image.LANCZOS)
    im.paste(e, ((W-e.width)//2, 70), e)
    for txt, f, y in ((name, zh, 330), (eng, en, 590)):
        bb = d.textbbox((0,0), txt, font=f); d.text(((W-(bb[2]-bb[0]))//2 - bb[0], y), txt, font=f, fill=col if f is en else (30,30,30))
    im.save(os.path.join(out, key + '.png'))
print('ok')
