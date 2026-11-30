#!/usr/bin/env python3
"""把每款水果的睁眼/闭眼两帧对齐到统一 512 画布（union bbox、脚贴底部中心），并出总览图。"""
from PIL import Image
import numpy as np

D = "/Users/shiqile/Desktop/xiecheng/pvg-app/src/assets/fruits"
fruits = ["strawberry", "watermelon", "orange", "grape", "peach", "pineapple"]
SIZE = 512
final = {}
for f in fruits:
    o = Image.open(f"{D}/{f}_open.png").convert("RGBA")
    c = Image.open(f"{D}/{f}_closed.png").convert("RGBA")
    ao, ac = np.asarray(o)[..., 3], np.asarray(c)[..., 3]
    u = (ao > 20) | (ac > 20)
    ys, xs = np.where(u)
    pad = 24
    x0 = max(0, xs.min() - pad); x1 = min(o.width, xs.max() + pad)
    y0 = max(0, ys.min() - pad); y1 = min(o.height, ys.max() + pad)
    oc, cc = o.crop((x0, y0, x1, y1)), c.crop((x0, y0, x1, y1))
    w, h = x1 - x0, y1 - y0
    sc = min((SIZE * 0.96) / w, (SIZE * 0.99) / h)
    nw, nh = max(1, round(w * sc)), max(1, round(h * sc))
    oc = oc.resize((nw, nh), Image.LANCZOS); cc = cc.resize((nw, nh), Image.LANCZOS)
    co = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    cn = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    px, py = (SIZE - nw) // 2, SIZE - nh
    co.alpha_composite(oc, (px, py)); cn.alpha_composite(cc, (px, py))
    co.save(f"{D}/{f}_open.png"); cn.save(f"{D}/{f}_closed.png")
    final[f] = (co, cn)

cell = 300
sheet = Image.new("RGB", (cell * 6, cell * 2), (216, 226, 228))
for i, f in enumerate(fruits):
    o, c = final[f]
    or_, cr_ = o.resize((cell, cell)), c.resize((cell, cell))
    sheet.paste(or_, (i * cell, 0), or_)
    sheet.paste(cr_, (i * cell, cell), cr_)
sheet.save(f"{D}/_sheet.png")
print("ok; sheet saved")
