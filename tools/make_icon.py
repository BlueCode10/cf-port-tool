"""Build icon.ico: a skewed blue 'CF' tile (same style as the other cyberface tools)."""
import os
from PIL import Image, ImageDraw, ImageFont
here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
S = 256
im = Image.new('RGBA', (S, S), (0, 0, 0, 0))
g = Image.new('RGBA', (S, S))
for y in range(S):
    for x in range(S):
        t = (x + y) / (2 * S)
        g.putpixel((x, y), (int(25 + (29 - 25) * t), int(194 + (79 - 194) * t), int(255 + (216 - 255) * t), 255))
mask = Image.new('L', (S, S), 0); ImageDraw.Draw(mask).rounded_rectangle((22, 18, S - 22, S - 18), 46, fill=255)
im.paste(g, (0, 0), mask)
im = im.transform((S, S), Image.AFFINE, (1, 0.12, -15, 0, 1, 0), Image.BICUBIC)
d = ImageDraw.Draw(im)
try:
    f = ImageFont.truetype('segoeuib.ttf', 118)
except OSError:
    f = ImageFont.load_default()
d.text((S / 2 + 4, S / 2 + 2), 'CF', font=f, fill=(255, 255, 255, 255), anchor='mm')
im.save(os.path.join(here, 'icon.ico'), sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
print('icon.ico')
