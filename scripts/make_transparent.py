#!/usr/bin/env python3
"""把纯白/浅灰背景（含脚下投影）去为透明底。用法: make_transparent.py 输入 输出 [预览]"""
import sys
from collections import deque
import numpy as np
from PIL import Image, ImageFilter

src, dst = sys.argv[1], sys.argv[2]
im = Image.open(src).convert("RGB")
a = np.asarray(im).astype(np.int16)
mx, mn = a.max(2), a.min(2)
# 近白/浅灰、且接近中性（彩色高光不满足）
eligible = ((mn >= 150) & ((mx - mn) < 75))
H, W = mn.shape
vis = np.zeros((H, W), bool)
dq = deque()
for x in range(W):
    for y in (0, H - 1):
        if eligible[y, x] and not vis[y, x]:
            vis[y, x] = 1; dq.append((y, x))
for y in range(H):
    for x in (0, W - 1):
        if eligible[y, x] and not vis[y, x]:
            vis[y, x] = 1; dq.append((y, x))
while dq:
    y, x = dq.popleft()
    for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        ny, nx = y + dy, x + dx
        if 0 <= ny < H and 0 <= nx < W and eligible[ny, nx] and not vis[ny, nx]:
            vis[ny, nx] = 1; dq.append((ny, nx))
am = Image.fromarray(np.where(vis, 0, 255).astype("uint8")).filter(ImageFilter.GaussianBlur(1.5))
out = im.convert("RGBA")
out.putalpha(am)
out.save(dst)
print("saved", dst, "opaque px", int((np.asarray(am) > 20).sum()))
if len(sys.argv) > 3:
    bg = Image.new("RGB", im.size, (216, 226, 228))
    bg.paste(out, (0, 0), out)
    bg.save(sys.argv[3])
    print("preview", sys.argv[3])
