#!/usr/bin/env python3
"""用 rembg isnet-general-use 批量去背（保留主体内部细节如眼白、去投影）。
用法: cut_rembg.py"""
from rembg import remove, new_session
from PIL import Image

D = "/Users/shiqile/Desktop/xiecheng/pvg-app/src/assets/fruits"
fruits = ["strawberry", "watermelon", "orange", "grape", "peach", "pineapple"]
s = new_session("isnet-general-use")
for f in fruits:
    for k in ("open", "closed"):
        out = remove(Image.open(f"{D}/{f}_{k}_raw.png"), session=s)
        out.save(f"{D}/{f}_{k}.png")
        print("cut", f, k)
print("REMBG_ALL_DONE")
