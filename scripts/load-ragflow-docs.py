#!/usr/bin/env python3
"""把 ragflow/docs 下的 Markdown 上传到数据集、触发解析并等待完成（幂等）。

环境变量：
  RAGFLOW_API_KEY   长期 API key
  DATASET_ID        数据集 id（省略则用第一个数据集）
  DOCS_DIR          默认 ragflow/docs
  RAGFLOW_BASE      默认 http://localhost:9380
"""
import glob
import json
import os
import sys
import time
import urllib.error
import urllib.request
import uuid

BASE = os.environ.get("RAGFLOW_BASE", "http://localhost:9380")
RK = os.environ["RAGFLOW_API_KEY"]
DOCS_DIR = os.environ.get("DOCS_DIR", "ragflow/docs")
DONE = {"3", "DONE"}
FAIL = {"4", "5", "6", "FAIL", "ERROR", "CANCEL"}


def call(method, path, body=None, raw=None, ctype=None):
    headers = {"Authorization": RK}
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    if raw is not None:
        data = raw
        headers["Content-Type"] = ctype
    req = urllib.request.Request(BASE + path, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=180) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        try:
            payload = json.loads(e.read().decode())
        except Exception:
            payload = {}
        return e.code, payload


def multipart(files):
    boundary = "----pvg" + uuid.uuid4().hex
    out = b""
    for field, path in files:
        fn = os.path.basename(path)
        out += (f"--{boundary}\r\nContent-Disposition: form-data; "
                f"name=\"{field}\"; filename=\"{fn}\"\r\n"
                f"Content-Type: text/markdown\r\n\r\n").encode()
        out += open(path, "rb").read() + b"\r\n"
    out += f"--{boundary}--\r\n".encode()
    return out, f"multipart/form-data; boundary={boundary}"


def resolve_dataset():
    ds = os.environ.get("DATASET_ID")
    if ds:
        return ds
    code, data = call("GET", "/api/v1/datasets")
    items = data.get("data", [])
    if not items:
        sys.exit("no dataset; set DATASET_ID or create one")
    return items[0]["id"]


DS = resolve_dataset()

# 现有文档（按名复用，保证幂等）
code, data = call("GET", f"/api/v1/datasets/{DS}/documents")
existing = {d["name"]: d for d in data.get("data", {}).get("docs", [])}

mds = sorted(glob.glob(os.path.join(DOCS_DIR, "*.md")))
doc_ids = []
for path in mds:
    name = os.path.basename(path)
    if name in existing:
        doc_ids.append(existing[name]["id"])
        print(f"exists   {name} -> {existing[name]['id']}")
        continue
    raw, ct = multipart([("file", path)])
    code, data = call("POST", f"/api/v1/datasets/{DS}/documents", raw=raw, ctype=ct)
    arr = data.get("data")
    if isinstance(arr, dict):
        arr = arr.get("docs", [])
    if code == 200 and data.get("code") == 0 and arr:
        d = arr[0]
        doc_ids.append(d["id"])
        print(f"uploaded {name} -> {d['id']}")
    else:
        sys.exit(f"UPLOAD FAIL {name}: {code} {json.dumps(data, ensure_ascii=False)[:300]}")

# 触发解析
code, data = call("POST", f"/api/v1/datasets/{DS}/documents/parse", {"document_ids": doc_ids})
print("parse:", code, data.get("message") or data.get("data"))
if code != 200 or data.get("code") != 0:
    sys.exit("parse trigger failed")

id_name = {existing[os.path.basename(p)]["id"]: os.path.basename(p) for p in mds if os.path.basename(p) in existing}
for p in mds:
    n = os.path.basename(p)

# 轮询
deadline = time.time() + 900
last = None
while time.time() < deadline:
    code, data = call("GET", f"/api/v1/datasets/{DS}/documents")
    docs = {d["id"]: d for d in data.get("data", {}).get("docs", [])}
    snap = []
    for did in doc_ids:
        d = docs.get(did, {})
        snap.append((d.get("name", did), str(d.get("run")), d.get("progress"), d.get("chunk_count")))
    sig = tuple((s[1], s[2], s[3]) for s in snap)
    if sig != last:
        for name, run, prog, chunks in snap:
            print(f"  {name:20} run={run} progress={prog} chunks={chunks}")
        last = sig
    runs = [s[1] for s in snap]
    if all(r in DONE for r in runs):
        print("ALL DOCUMENTS PARSED")
        break
    if any(r in FAIL for r in runs):
        sys.exit("SOME DOCUMENTS FAILED")
    time.sleep(5)
else:
    sys.exit("PARSE TIMEOUT")
