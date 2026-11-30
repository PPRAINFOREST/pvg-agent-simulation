"""离线大模型标定：让大模型扮演 6 类旅客，在边检排队情境里做选择题，
高随机多次采样，统计频率反推人格分布，写回 app/data/personas.json。

- 只标定「人的倾向」：App 使用、自助意愿、遵从度、紧迫度、耐心阈值、换队倾向。
- 客观量表（objective：服务时间、自助资格、人群占比、logit 权重）绝不被覆盖。
- 真机运行时不调用大模型；本脚本只在开发时跑一次，产出静态 personas.json。
- 任何网络 / 鉴权 / 采样失败都会保留经验版，不写坏配置。

用法（在 server 目录或项目根）：
    python scripts/calibrate_personas.py --samples 24
"""
import argparse
import json
import os
import re
import sys
import time
import urllib.request
import pathlib

HERE = pathlib.Path(__file__).resolve().parent
DATA = HERE.parent / "app" / "data" / "personas.json"
ENV_CANDIDATES = [HERE.parent.parent / ".env", HERE.parent / ".env", pathlib.Path.cwd() / ".env"]

T_GRID = [60, 120, 180, 240, 300, 420, 600]

PROFILES = {
    "business_frequent": "商务常旅客，一年飞行几十次，通常持电子护照，对机场流程非常熟悉，习惯用手机处理一切，可能还要赶下一个会议或航班。",
    "family_with_kids": "带一两个小孩出游的家庭，行李多、推车多，要照看孩子，节奏慢，容易被孩子打断，注意力分散。",
    "elderly_group": "60 岁以上、跟团或结伴的老人，不太会用手机和自助设备，看屏幕、操作机器都慢，更信任人工窗口的帮助。",
    "first_time_foreign": "第一次来中国的外国旅客，中文不通，对中国边检流程不了解，有点紧张，护照未必符合自助通关条件。",
    "transfer_rushed": "中转旅客，下一段航班时间很紧，怕误机，走得很快，心里着急，最在意能不能尽快通过。",
    "young_student": "20 岁左右的留学生或年轻散客，手机不离手，熟悉各种自助设备和小程序，愿意尝试新东西，时间一般不紧不松。",
}

SYS = (
    "你是旅客行为标定模拟器。我会给你一个旅客画像和一个机场边检排队情境，请你立刻成为这个人，"
    "凭第一反应、像真实的人一样做选择。不要理性优化、不要追求标准答案。"
    "只输出一个 JSON 对象，不要输出任何多余文字或解释。"
)


def user_prompt(arch):
    who = PROFILES[arch]
    qs = [
        'app：你刚下飞机走进边检大厅，手机里有一个机场小程序，能显示各通道排队时间并给出推荐。你会打开它看吗？（Y 会 / N 不会）',
        'ego：你持可以自助通关的电子护照。此刻自助闸机和人工柜台前排队的人看起来差不多多。你走哪个？（ego 自助 / manual 人工）',
        'follow：你本来打算走自助闸机，但机场小程序明确提示：此刻建议你走人工通道，因为你这类情况人工更快。你会按它的建议改走人工吗？（Y 会 / N 不会）',
        'urgency：你对接下来行程（转机、取行李、见人、赶车）的时间感觉是？（loose 很宽裕 / ok 正常 / rush 很赶）',
    ]
    for t in T_GRID:
        qs.append(f's{t}：你已经在一条边检通道里排了 {t} 秒，旁边有一条同类通道，预计能比你现在这条快约 1 分钟。你会换到旁边那条吗？（Y 会 / N 不会）')
    keys = ["app", "ego", "follow", "urgency"] + [f"s{t}" for t in T_GRID]
    body = "\n".join(f"- {q}" for q in qs)
    return (
        f"旅客画像：{who}\n\n"
        f"请就下面每一项凭第一反应作答，并输出 JSON，键固定为：{', '.join(keys)}。\n"
        f"取值：app/follow/各 s 项为 Y 或 N；ego 为 ego 或 manual；urgency 为 loose/ok/rush。\n\n{body}\n"
    )


def load_env():
    for p in ENV_CANDIDATES:
        if p.exists():
            for line in p.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))
            return


def call_deepseek(api_key, base, model, arch, timeout=60):
    payload = {
        "model": model,
        "messages": [{"role": "system", "content": SYS},
                     {"role": "user", "content": user_prompt(arch)}],
        "temperature": 1.0,
        "max_tokens": 300,
    }
    req = urllib.request.Request(
        base.rstrip("/") + "/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return data["choices"][0]["message"]["content"]


def parse_answer(text):
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        return None
    try:
        obj = json.loads(m.group(0))
    except Exception:
        return None
    norm = {k: str(v).strip().lower() for k, v in obj.items()}
    return norm


def yn(x):
    return 1.0 if str(x).upper().startswith("Y") else 0.0


def calibrate_arch(arch, samples, api_key, base, model):
    n = {"app": [], "ego": [], "follow": [], "urg": [], **{f"s{t}": [] for t in T_GRID}}
    ok = 0
    for i in range(samples):
        try:
            raw = call_deepseek(api_key, base, model, arch)
            a = parse_answer(raw)
            if not a:
                continue
            n["app"].append(yn(a.get("app", "n")))
            n["ego"].append(1.0 if a.get("ego", "").startswith("ego") else 0.0)
            n["follow"].append(yn(a.get("follow", "n")))
            n["urg"].append({"loose": 0.2, "ok": 0.5, "rush": 0.9}.get(a.get("urgency", "ok"), 0.5))
            for t in T_GRID:
                n[f"s{t}"].append(yn(a.get(f"s{t}", "n")))
            ok += 1
            print(f"  [{arch}] sample {i + 1}/{samples} ok", flush=True)
        except Exception as e:
            print(f"  [{arch}] sample {i + 1} failed: {e}", flush=True)
        time.sleep(0.15)
    if ok < 8:
        raise RuntimeError(f"{arch} 有效采样仅 {ok} 条，不足，放弃标定")

    def mean(k):
        return round(sum(n[k]) / len(n[k]), 3) if n[k] else None

    # 换队曲线：等越久越想换，单调化后插值求 50% 耐心点
    curve = [mean(f"s{t}") for t in T_GRID]
    mono = []
    top = 0.0
    for p in curve:
        top = max(top, p)
        mono.append(top)
    patience = interp_threshold(T_GRID, mono, 0.5)
    p20 = interp_threshold(T_GRID, mono, 0.2)
    p80 = interp_threshold(T_GRID, mono, 0.8)
    sd = max(30.0, (p80 - p20) / 2) if p80 > p20 else patience * 0.3
    jockey = max(0.05, min(0.9, mono[-1]))
    return {
        "appUse": mean("app"),
        "egoPreference": mean("ego"),
        "compliance": mean("follow"),
        "urgency": mean("urg"),
        "patienceSec": round(patience),
        "patienceSdSec": round(sd),
        "jockeyProb": round(jockey, 2),
        "_curve": {str(t): p for t, p in zip(T_GRID, mono)},
        "_samples": ok,
    }


def interp_threshold(ts, ps, q):
    if ps[0] >= q:
        return float(ts[0])
    if ps[-1] <= q:
        return float(ts[-1])
    for i in range(len(ts) - 1):
        if ps[i] <= q <= ps[i + 1]:
            den = ps[i + 1] - ps[i] or 1e-9
            return ts[i] + (q - ps[i]) / den * (ts[i + 1] - ts[i])
    return float(ts[-1])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--samples", type=int, default=20)
    ap.add_argument("--only", type=str, default="", help="只标定某个原型（调试用）")
    args = ap.parse_args()
    load_env()

    api_key = os.environ.get("DEEPSEEK_API_KEY", "")
    base = os.environ.get("DEEPSEEK_BASE", "https://api.deepseek.com/v1")
    model = os.environ.get("DEEPSEEK_MODEL", "deepseek-chat")
    if not api_key:
        print("未找到 DEEPSEEK_API_KEY（检查 .env 或环境变量），保留经验版 personas.json。")
        sys.exit(2)

    profile = json.loads(DATA.read_text(encoding="utf-8"))
    archs = list(profile["archetypes"].keys())
    if args.only:
        archs = [a for a in archs if a == args.only]
        if not archs:
            print(f"原型 {args.only} 不存在"); sys.exit(2)

    new_archetypes = {}
    for a in archs:
        print(f"=== 标定 {a} ===", flush=True)
        res = calibrate_arch(a, args.samples, api_key, base, model)
        curve = res.pop("_curve")
        cnt = res.pop("_samples")
        name = profile["archetypes"][a].get("name", {"zh": a, "en": a})
        new_archetypes[a] = {"name": name, **res}
        print(f"  -> 有效 {cnt} 条, 换队曲线 {curve}\n  -> {res}", flush=True)

    # 保留 objective 与未标定原型；备份经验版；写回 calibrated
    bak = DATA.with_name("personas.empirical.bak.json")
    if profile.get("meta", {}).get("source") == "empirical" and not bak.exists():
        bak.write_text(json.dumps(profile, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"经验版已备份到 {bak.name}")
    merged = dict(profile["archetypes"])
    merged.update(new_archetypes)
    profile["archetypes"] = merged
    profile["meta"] = {
        **profile.get("meta", {}),
        "source": "calibrated",
        "calibratedAt": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "model": model,
        "samplesPerCell": args.samples,
    }
    DATA.write_text(json.dumps(profile, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"已写回 {DATA}（objective 未改动，source=calibrated）")


if __name__ == "__main__":
    main()
