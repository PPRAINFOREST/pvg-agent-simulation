"""轻量加入网页（自包含移动 HTML）：昵称 + 选语言 + 点平面图位置 → WS 上线 presence。"""
from app.venues.venue_store import load_venue

ZONE_NAME = {
    "corridor": ("连廊", "Corridor"),
    "imm": ("边检", "Immigration"),
    "baggage": ("行李提取", "Baggage"),
    "customs": ("海关", "Customs"),
    "meet": ("迎客集合", "Meet"),
    "retail": ("商业服务", "Retail"),
}

TEMPLATE = r"""<!doctype html>
<html lang="zh">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1, user-scalable=no">
<title>加入 · PVG</title>
<style>
 :root{--bg:#0b1220;--card:#121c2e;--line:#22324d;--txt:#e8eef7;--mut:#8fa0b8;--acc:#0ea5e9}
 *{box-sizing:border-box;-webkit-tap-highlight-color:transparent}
 body{margin:0;font:15px -apple-system,"PingFang SC",system-ui,sans-serif;background:var(--bg);color:var(--txt);padding:14px}
 h1{font-size:17px;margin:0 0 4px}
 .sub{color:var(--mut);font-size:13px;margin-bottom:12px}
 .card{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:14px;margin-bottom:12px}
 label{display:block;font-size:13px;color:var(--mut);margin:10px 0 6px}
 input,select{width:100%;padding:11px;border-radius:10px;border:1px solid var(--line);background:#0d1626;color:var(--txt);font-size:16px}
 svg{width:100%;height:auto;background:#0d1626;border-radius:10px;display:block;touch-action:manipulation}
 .zone{fill:#1b2942;stroke:#2c3f5e;stroke-width:1}
 .zone-lbl{fill:#7e90ab;font-size:11px;text-anchor:middle;pointer-events:none}
 .poi-dot{fill:#f97316}
 .poi-lbl{fill:#c9d6ea;font-size:10px;pointer-events:none}
 .pin{fill:#ef4444;stroke:#fff;stroke-width:1.5;pointer-events:none}
 button{width:100%;padding:13px;border:0;border-radius:11px;background:var(--acc);color:#fff;font-size:16px;font-weight:600;margin-top:8px}
 .status{font-size:14px;line-height:1.6}
 .ok{color:#22c55e}
 .qr{width:168px;height:168px;background:#fff;border-radius:10px;display:block;margin:4px auto 8px}
 .hide{display:none}
 .bin{display:flex;gap:8px;margin-top:12px}
 .bin input{flex:1}
 .bin button{width:auto;padding:10px 16px;margin:0}
</style>
</head>
<body>
 <h1>加入「在场」地图</h1>
 <div class="sub">填昵称 → 在平面图点一下你的位置 → 上线，你就会出现在现场地图上。</div>

 <div class="card">
   <img class="qr" src="/join/qr.png" alt="qr">
   <div class="sub" style="text-align:center;margin:0">其他人扫这个二维码即可加入</div>
 </div>

 <div class="card">
   <label>昵称</label>
   <input id="name" maxlength="20" placeholder="怎么称呼你">
   <label>语言</label>
   <select id="shard"><option value="zh-CN">中文</option><option value="en-US">English</option></select>
   <label>在平面图上点一下你的位置</label>
   <svg id="map" viewBox="__VIEWBOX__">
__ZONE_SVG__
     <circle id="pin" class="pin" r="8" cx="-9999" cy="-9999"/>
   </svg>
   <button id="go">上线</button>
 </div>

 <div class="card hide" id="live">
   <div class="status"><span class="ok">● 已在线</span><br><span id="liveinfo"></span></div>
   <div class="bin">
     <input id="bubble" maxlength="60" placeholder="对附近的人说一句…">
     <button id="say">说</button>
   </div>
 </div>

<script>
let picked=null, ws=null;
const svg=document.getElementById('map');
svg.addEventListener('click', e=>{
  const p=new DOMPoint(e.clientX,e.clientY).matrixTransform(svg.getScreenCTM().inverse());
  picked=[p.x,p.y];
  const pin=document.getElementById('pin');
  pin.setAttribute('cx',p.x); pin.setAttribute('cy',p.y);
});
function http(u,o){return fetch(u,Object.assign({headers:{'Content-Type':'application/json'}},o)).then(r=>r.json());}
document.getElementById('go').onclick=async()=>{
  const name=document.getElementById('name').value.trim();
  const shard=document.getElementById('shard').value;
  if(!name){alert('先填昵称');return;}
  if(!picked){alert('在地图上点一下位置');return;}
  const r=await http('/auth/register',{method:'POST',body:JSON.stringify({name,shard})});
  const proto=location.protocol==='https:'?'wss':'ws';
  ws=new WebSocket(`${proto}://${location.host}/ws?token=${r.token}`);
  ws.onopen=()=>{
    ws.send(JSON.stringify({type:'location.update',payload:{x:picked[0],y:picked[1]}}));
    document.getElementById('live').classList.remove('hide');
    document.getElementById('liveinfo').textContent=`你是 ${r.user.name}，位置 (${Math.round(picked[0])}, ${Math.round(picked[1])})。保持本页打开即在线。`;
  };
  ws.onclose=e=>{const el=document.querySelector('#live .ok');if(el)el.textContent='已离线 ('+e.code+')';};
};
document.getElementById('say').onclick=()=>{
  const b=document.getElementById('bubble');
  if(ws&&b.value.trim()){ws.send(JSON.stringify({type:'bubble.send',payload:{body:b.value}}));b.value='';}
};
setInterval(()=>{if(ws&&ws.readyState===1&&picked)ws.send(JSON.stringify({type:'location.update',payload:{x:picked[0],y:picked[1]}}));},10000);
</script>
</body></html>
"""


def build_html() -> str:
    v = load_venue()
    f = v["terminals"]["T2"]["floors"]["L2"]
    xs, ys, els = [], [], []
    for z in f["zones"]:
        x0, x1 = z["x"] - z["w"] / 2, z["x"] + z["w"] / 2
        y0, y1 = z["y"] - z["h"] / 2, z["y"] + z["h"] / 2
        xs += [x0, x1]
        ys += [y0, y1]
        nm = ZONE_NAME.get(z["id"], (z["id"], ""))
        els.append(f'    <rect class="zone" x="{x0}" y="{y0}" width="{z["w"]}" height="{z["h"]}" rx="7"/>')
        els.append(f'    <text class="zone-lbl" x="{z["x"]}" y="{z["y"]}">{nm[0]} · {nm[1]}</text>')
    poi_by = {p["id"]: p for p in f["pois"]}
    for pid in ("sim-kiosk", "tax-refund", "info-meet"):
        p = poi_by.get(pid)
        if p:
            els.append(f'    <circle class="poi-dot" cx="{p["x"]}" cy="{p["y"]}" r="5"/>')
            els.append(f'    <text class="poi-lbl" x="{p["x"]+7}" y="{p["y"]+4}">{p["name"]["zh"][:8]}</text>')
    minx, maxx = min(xs) - 30, max(xs) + 30
    miny, maxy = min(ys) - 30, max(ys) + 30
    viewbox = f"{minx} {miny} {maxx - minx} {maxy - miny}"
    return TEMPLATE.replace("__VIEWBOX__", viewbox).replace("__ZONE_SVG__", "\n".join(els))
