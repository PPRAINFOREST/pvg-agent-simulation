#!/usr/bin/env python3
"""把增量文档同步进 RAGFlow 两库并触发解析。幂等：同名先删后传。纯标准库。"""
import os, time, sys, json
import urllib.request, urllib.error

BASE = "http://localhost:9380/api/v1"
ROOT = "/Users/shiqile/Desktop/xiecheng"
KB = f"{ROOT}/knowledge_base"
ENV = f"{ROOT}/pvg-app/.env"
AIR = "8d319fb8bbc611f185231db87729015e"
ATT = "8d358a56bbc611f185231db87729015e"

key = next(l.split("=", 1)[1].strip() for l in open(ENV) if l.startswith("RAGFLOW_API_KEY="))
H = {"Authorization": key}

PLAN = {
    AIR: [
        f"{KB}/airport/official_additions/02_过境免签_24小时与240小时.md",
        f"{KB}/airport/official_additions/03_外国人住宿登记.md",
        f"{KB}/airport/official_additions/05_离境退税_2026年电子化与验核.md",
        f"{KB}/airport/official_additions/10_境内航班_充电宝3C与召回限制.md",
        f"{KB}/airport/official_additions/11_外国护照_12306购票与身份核验.md",
        f"{KB}/airport/official_additions/12_上海_紧急求助与公共服务热线.md",
        f"{KB}/airport/09_T2自助退税与支付升级.md",
    ],
    ATT: [
        f"{KB}/attractions/上海博物馆东馆.md",
        f"{KB}/attractions/上海博物馆人民广场馆.md",
    ],
}


def call(method, url, json_body=None, files=None):
    headers = dict(H)
    if files is not None:
        boundary = "----kb%012d" % int(time.time() * 1000)
        chunks = []
        for field, fn, data, ct in files:
            chunks.append(f"--{boundary}\r\n".encode())
            chunks.append(
                f'Content-Disposition: form-data; name="{field}"; filename="{fn}"\r\n'.encode("utf-8"))
            chunks.append(f"Content-Type: {ct}\r\n\r\n".encode())
            chunks.append(data + b"\r\n")
        chunks.append(f"--{boundary}--\r\n".encode())
        body = b"".join(chunks)
        headers["Content-Type"] = f"multipart/form-data; boundary={boundary}"
    elif json_body is not None:
        body = json.dumps(json_body).encode()
        headers["Content-Type"] = "application/json"
    else:
        body = None
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=90) as resp:
            return resp.status, json.loads(resp.read().decode())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode())


def list_docs(ds):
    out = {}
    page = 1
    while True:
        _, j = call("GET", f"{BASE}/datasets/{ds}/documents?page={page}&page_size=100")
        docs = j["data"]["docs"]
        for d in docs:
            out[d["name"]] = (d["id"], d.get("run"))
        if len(docs) < 100:
            break
        page += 1
    return out


for ds, paths in PLAN.items():
    tag = "机场库" if ds == AIR else "景点库"
    existing = list_docs(ds)
    print(f"== {tag}（现有 {len(existing)} 文档）==")
    for p in paths:
        n = os.path.basename(p)
        if n in existing:
            sc, j = call("DELETE", f"{BASE}/datasets/{ds}/documents",
                         json_body={"ids": [existing[n][0]]})
            print(f"  替换 {n}（delete code {j.get('code')}）")
        else:
            print(f"  新增 {n}")
        data = open(p, "rb").read()
        sc, j = call("POST", f"{BASE}/datasets/{ds}/documents",
                     files=[("file", n, data, "text/markdown")])
        if j.get("code") != 0:
            print("    上传返回", j)

if "--parse" in sys.argv:
    for ds in PLAN:
        for n, (did, run) in list_docs(ds).items():
            if run != "DONE":
                sc, j = call("POST", f"{BASE}/datasets/{ds}/documents/{did}/parse", json_body={})
                print("parse", n, j.get("code"), j.get("message", ""))
    print("--- 等待解析 ---")
    for _ in range(72):
        time.sleep(5)
        for ds in PLAN:
            for n, (did, run) in list_docs(ds).items():
                if run == "FAIL":
                    print("  FAIL", n)
        pending = sum(1 for ds in PLAN for _,(i,r) in list_docs(ds).items()
                      if r in ("RUNNING", "UNSTART", "QUEUE"))
        if pending == 0:
            break
    for ds in PLAN:
        docs = list_docs(ds)
        print(("机场库" if ds == AIR else "景点库"), "总文档", len(docs),
              "DONE", sum(1 for _,(i,r) in docs.items() if r == "DONE"))
