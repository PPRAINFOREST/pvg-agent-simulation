#!/usr/bin/env python3
"""触发两库中所有未 DONE 文档的解析并轮询到完成。纯标准库。"""
import time, json
import urllib.request, urllib.error

BASE = "http://localhost:9380/api/v1"
ROOT = "/Users/shiqile/Desktop/xiecheng"
ENV = f"{ROOT}/pvg-app/.env"
DSS = {"机场库": "8d319fb8bbc611f185231db87729015e",
       "景点库": "8d358a56bbc611f185231db87729015e"}
key = next(l.split("=", 1)[1].strip() for l in open(ENV) if l.startswith("RAGFLOW_API_KEY="))
H = {"Authorization": key}


def call(method, url, body=None):
    headers = dict(H)
    data = json.dumps(body).encode() if body is not None else None
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=90) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        return json.loads(e.read().decode())


def list_docs(ds):
    out = []
    page = 1
    while True:
        j = call("GET", f"{BASE}/datasets/{ds}/documents?page={page}&page_size=100")
        docs = j["data"]["docs"]
        out += docs
        if len(docs) < 100:
            break
        page += 1
    return out


for tag, ds in DSS.items():
    todo = [d for d in list_docs(ds) if d.get("run") != "DONE"]
    print(tag, "待解析", len(todo), [d["name"] for d in todo])
    if todo:
        j = call("POST", f"{BASE}/datasets/{ds}/chunks",
                 {"document_ids": [d["id"] for d in todo]})
        print("  触发返回 code", j.get("code"), j.get("message", ""), j.get("error", ""))

print("--- 等待解析 ---")
for _ in range(90):
    time.sleep(5)
    pending = 0
    for tag, ds in DSS.items():
        for d in list_docs(ds):
            run = d.get("run")
            if run in ("RUNNING", "UNSTART", "QUEUE", "CANCEL"):
                pending += 1
            if run == "FAIL":
                print("  FAIL", d["name"])
    if pending == 0:
        break
for tag, ds in DSS.items():
    docs = list_docs(ds)
    print(tag, "总文档", len(docs), "DONE",
          sum(1 for d in docs if d.get("run") == "DONE"))
