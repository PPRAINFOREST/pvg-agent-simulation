#!/usr/bin/env python3
"""GrabCut 前景抠图，对浅色/黄色主体鲁棒，且不误伤封闭在脸内的眼白。
用法: cut_grabcut.py 输入 输出 [预览]"""
import sys
import numpy as np
import cv2
from PIL import Image

src, dst = sys.argv[1], sys.argv[2]
bgr = cv2.imread(src, cv2.IMREAD_COLOR)
h, w = bgr.shape[:2]

lab = cv2.cvtColor(bgr, cv2.COLOR_BGR2LAB)
Lc, ac, bc = cv2.split(lab)
chroma = np.sqrt((ac.astype('float') - 128) ** 2 + (bc.astype('float') - 128) ** 2)

# 1) 矩形初始化的 GrabCut
mask = np.zeros((h, w), np.uint8)
rect = (int(w * .12), int(h * .12), int(w * .76), int(h * .78))
bgd = np.zeros((1, 65), np.float64); fgd = np.zeros((1, 65), np.float64)
cv2.grabCut(bgr, mask, rect, bgd, fgd, 6, cv2.GC_INIT_WITH_RECT)

# 2) 与画面边缘连通的低色度高亮区域 = 白块/投影，标为背景；
#    封闭在脸内的眼白不与边缘连通，不会被标。
elig = ((chroma < 14) & (Lc > 145)).astype('uint8')
n, cc = cv2.connectedComponents(elig, 8)
bl = np.unique(np.concatenate([cc[0, :], cc[-1, :], cc[:, 0], cc[:, -1]]))
bl = bl[bl != 0]
edge_bg = np.isin(cc, bl)
mask[edge_bg] = cv2.GC_BGD
# 身体核心为可能前景
cv2.ellipse(mask, (w // 2, int(h * .50)), (int(w * .20), int(h * .25)), 0, 0, 360, cv2.GC_PR_FGD, -1)
cv2.grabCut(bgr, mask, None, bgd, fgd, 5, cv2.GC_INIT_WITH_MASK)

# 3) 生成 alpha，只保留最大连通域
fg = np.where((mask == cv2.GC_FGD) | (mask == cv2.GC_PR_FGD), 255, 0).astype('uint8')
n, lab2, stats, _ = cv2.connectedComponentsWithStats((fg > 20).astype('uint8'), 8)
if n > 1:
    keep = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
    fg = np.where(lab2 == keep, 255, 0).astype('uint8')
fg = cv2.morphologyEx(fg, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
fg = cv2.GaussianBlur(fg, (0, 0), 1.6)

rgba = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGBA)
rgba[..., 3] = fg
Image.fromarray(rgba).save(dst)
print('saved', dst, 'opaque', int((fg > 20).sum()))
if len(sys.argv) > 3:
    bg = Image.new('RGB', (w, h), (216, 226, 228))
    bg.paste(Image.fromarray(rgba), (0, 0), Image.fromarray(rgba))
    bg.save(sys.argv[3]); print('preview', sys.argv[3])
