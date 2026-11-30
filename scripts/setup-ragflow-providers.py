#!/usr/bin/env python3
"""一键为 RAGFlow 配置模型供应商（SILICONFLOW + DeepSeek）。

密钥从环境变量读取，不写死在文件里：
  RAGFLOW_API_KEY      长期 API key（ragflow-...，由 /api/v1/system/tokens 创建）
  SILICONFLOW_API_KEY  硅基流动 key（提供 embedding + rerank）
  DEEPSEEK_API_KEY     DeepSeek key（提供 chat）
可选：
  RAGFLOW_BASE         默认 http://localhost:9380
"""
import json
import os
import sys
import urllib.error
import urllib.request

BASE = os.environ.get("RAGFLOW_BASE", "http://localhost:9380")
RK = os.environ.get("RAGFLOW_API_KEY")
SF_KEY = os.environ.get("SILICONFLOW_API_KEY")
DS_KEY = os.environ.get("DEEPSEEK_API_KEY")
for name, val in [("RAGFLOW_API_KEY", RK), ("SILICONFLOW_API_KEY", SF_KEY), ("DEEPSEEK_API_KEY", DS_KEY)]:
    if not val:
        sys.exit(f"missing env {name}")


def call(method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method)
    req.add_header("Authorization", RK)
    if data:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        try:
            payload = json.loads(e.read().decode())
        except Exception:
            payload = {}
        return e.code, payload


def ensure_provider(name):
    code, data = call("PUT", "/api/v1/providers", {"provider_name": name})
    if code == 200 and data.get("code") == 0:
        print(f"provider {name}: added")
        return True
    if "already exists" in str(data):
        print(f"provider {name}: already exists, continue")
        return True
    print(f"provider {name}: ERROR {code} {data.get('message')}")
    return False


def add_instance(provider, instance, api_key, base_url, model_info):
    body = {
        "instance_name": instance,
        "api_key": api_key,
        "base_url": base_url,
        "region": "",
        "model_info": model_info,
    }
    code, data = call("POST", f"/api/v1/providers/{provider}/instances", body)
    if code == 200 and data.get("code") == 0:
        print(f"instance {provider}/{instance}: ready ({len(model_info)} models)")
        return True
    print(f"instance {provider}/{instance}: ERROR code={code} msg={data.get('message')}")
    print(json.dumps(data, ensure_ascii=False)[:700])
    return False


sf_models = [
    {"model_type": ["embedding"], "model_name": "BAAI/bge-m3", "max_tokens": 8192, "extra": {}},
    {"model_type": ["rerank"], "model_name": "BAAI/bge-reranker-v2-m3", "max_tokens": 8192, "extra": {}},
]
ds_models = [
    {"model_type": ["chat"], "model_name": "deepseek-v4-flash", "max_tokens": 1000000,
     "extra": {"is_tools": True}},
]

ok = True
ok &= ensure_provider("SILICONFLOW")
ok &= add_instance("SILICONFLOW", "sf-default", SF_KEY, "https://api.siliconflow.cn/v1", sf_models)
ok &= ensure_provider("DeepSeek")
ok &= add_instance("DeepSeek", "ds-default", DS_KEY, "https://api.deepseek.com/v1", ds_models)

print("SETUP", "OK" if ok else "HAS_ERRORS")
sys.exit(0 if ok else 1)
