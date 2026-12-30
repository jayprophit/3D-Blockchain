#!/usr/bin/env python3
"""Generate app/index.html — the Genesis control panel — from a node snapshot.

Usage:
    python3 tools/genesis_cli.py demo --state node-state.json
    python3 tools/genesis_cli.py build-app --state node-state.json --out app/index.html

The page is fully self-contained (no network); the embedded snapshot is the
backend state exported by `GenesisNode.explorer_snapshot()`. Write operations
are executed through the CLI (`tools/genesis_cli.py`) — the panel shows the
exact commands.
"""
from __future__ import annotations

import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

TEMPLATE = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>GENESIS 3D — Control Panel</title>
<style>
:root{--bg:#0b1020;--card:#121a30;--ink:#e6edff;--mut:#93a4c8;--line:#233053;--acc:#5b9bff;--chip:#1b2748;--ok:#4ade80;--warn:#fbbf24;--bad:#f87171}
@media (prefers-color-scheme:light){:root{--bg:#f4f7fc;--card:#fff;--ink:#16213a;--mut:#5b6b8c;--line:#dde5f2;--acc:#2563eb;--chip:#eef3ff;--ok:#12835b;--warn:#b45309;--bad:#b91c1c}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:13px/1.45 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif}
header{position:sticky;top:0;z-index:5;background:var(--bg);border-bottom:1px solid var(--line);padding:10px 12px 6px}
h1{font-size:15px;margin:0 0 4px;letter-spacing:.03em}
h1 span{color:var(--acc)}
.chips{display:flex;flex-wrap:wrap;gap:5px;margin:4px 0}
.chip{background:var(--chip);border-radius:999px;padding:2px 8px;font-size:11px;white-space:nowrap}
.chip b{color:var(--acc)}
.tabs{display:flex;gap:5px;flex-wrap:wrap;margin-top:6px}
.tab{border:1px solid var(--line);background:var(--card);color:var(--ink);padding:5px 10px;border-radius:999px;font-size:12px;cursor:pointer}
.tab.on{background:var(--acc);border-color:var(--acc);color:#fff}
main{padding:10px 12px 30px}
.card{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:10px 12px;margin-bottom:8px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(120px,1fr));gap:7px}
.stat{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:8px 10px}
.stat .v{font-size:19px;font-weight:700;color:var(--acc)}.stat .k{font-size:11px;color:var(--mut)}
table{width:100%;border-collapse:collapse;font-size:12px}th,td{border-bottom:1px solid var(--line);padding:5px 4px;text-align:left;vertical-align:top}
th{color:var(--mut);font-weight:600;font-size:11px;position:sticky;top:0;background:var(--card)}
tr.row{cursor:pointer}tr.row:hover td{background:var(--chip)}
input,select{background:var(--card);color:var(--ink);border:1px solid var(--line);border-radius:8px;padding:5px 8px;font-size:12px}
pre{background:var(--chip);border-radius:10px;padding:8px;overflow:auto;font-size:11px;white-space:pre-wrap;word-break:break-all;max-height:320px}
code{background:var(--chip);border-radius:6px;padding:1px 5px;font-size:11.5px}
.mut{color:var(--mut)}.ok{color:var(--ok)}.bad{color:var(--bad)}.warn{color:var(--warn)}
#mapwrap{position:relative;height:340px;border-radius:14px;overflow:hidden;border:1px solid var(--line);background:var(--card)}
canvas{display:block;width:100%;height:100%;touch-action:none}
.legend{display:flex;flex-wrap:wrap;gap:4px;margin-top:6px}
.legend span{font-size:11px;padding:1px 7px;border-radius:999px;background:var(--chip)}
.hide{display:none}
#detail{position:fixed;left:0;right:0;bottom:0;max-height:45vh;overflow:auto;background:var(--card);border-top:2px solid var(--acc);padding:10px 12px;display:none;z-index:9;box-shadow:0 -8px 30px rgba(0,0,0,.35)}
#detail button{float:right}
.hint{font-size:11px;color:var(--mut);margin:4px 0 8px}
</style></head><body>
<header>
  <h1>GENESIS <span>3D</span> · Control Panel <span class="mut" style="font-size:11px;font-weight:400">prototype · test assets only · snapshot export</span></h1>
  <div class="chips" id="chips"></div>
  <div class="tabs" id="tabs"></div>
</header>
<main id="main"></main>
<div id="detail"><button onclick="document.getElementById('detail').style.display='none'">close ✕</button><div id="detail-body"></div></div>

<script>
const SNAP = /*__SNAPSHOT__*/{};
const TABS = ["Overview","Ledger","3D Map","Sites","Identity","Storage & Channels","Services","Tokens","Tools"];
let current = "Overview";

const $ = (s, el=document) => el.querySelector(s);
const esc = s => String(s).replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const short = s => (s.length>18 ? s.slice(0,10)+"…"+s.slice(-6) : s);

const NS_COLORS = {};
const PALETTE = ["#5b9bff","#ff6b9a","#63e6be","#ffd43b","#b197fc","#ff922b","#66d9e8","#f06595","#94d82d","#ffa94d"];
function nsColor(y){ if(!(y in NS_COLORS)){ NS_COLORS[y]=PALETTE[Object.keys(NS_COLORS).length%PALETTE.length]; } return NS_COLORS[y]; }

function chips(){
  const s=SNAP.status;
  $("#chips").innerHTML = [
    ["did", short(s.did)], ["nodes", s.nodes], ["tips", s.tips], ["sites", s.sites], ["pages", s.pages],
    ["tokens", s.tokens], ["services", s.services], ["batches", s.anchored_batches],
    ["pending receipts", s.pending_receipts], ["blobs", s.content_blobs],
    ["integrity", s.integrity ? "OK" : "FAIL"]
  ].map(([k,v])=>`<span class="chip ${k==='integrity' ? (s.integrity?'ok':'bad'):''}">${esc(k)}: <b>${esc(v)}</b></span>`).join("");
}

function tabs(){
  $("#tabs").innerHTML = TABS.map(t=>`<button class="tab ${t===current?'on':''}" data-t="${t}">${esc(t)}</button>`).join("");
  document.querySelectorAll(".tab").forEach(b=>b.addEventListener("click",()=>{current=b.dataset.t; render(); }));
}

function showJSON(title, obj){
  $("#detail-body").innerHTML = `<b>${esc(title)}</b><pre>${esc(JSON.stringify(obj,null,1))}</pre>`;
  $("#detail").style.display = "block";
}

function overview(){
  const s=SNAP.status;
  const stats = [["Ledger nodes",s.nodes],["Graph tips",s.tips],["Namespaces",s.namespaces.length],["Sites",s.sites],
    ["Pages",s.pages],["Page revisions",s.revisions],["Tokens",s.tokens],["Balances",s.balances],
    ["Services",s.services],["Anchored batches",s.anchored_batches],["Pending receipts",s.pending_receipts],["Content blobs",s.content_blobs]];
  const nsCounts = {};
  SNAP.nodes.forEach(n => nsCounts[n.y] = (nsCounts[n.y]||0)+1);
  const nsRows = Object.entries(nsCounts).map(([y,c])=>`<tr><td><span style="color:${nsColor(y)}">●</span> ${esc(short(y))}</td><td>${c}</td></tr>`).join("");
  return `<div class="grid">${stats.map(([k,v])=>`<div class="stat"><div class="v">${esc(v)}</div><div class="k">${esc(k)}</div></div>`).join("")}</div>
  <div class="card"><b>Ledger integrity</b>: <span class="${s.integrity?'ok':'bad'}">${s.integrity?'verified (all signatures, edges, reachability)':'FAILED'}</span>
  <div class="hint">The web page is a read-only snapshot. Mutating operations run through the CLI:</div>
  <pre>python3 tools/genesis_cli.py demo --state node-state.json
python3 tools/genesis_cli.py status --state node-state.json
python3 tools/genesis_cli.py verify --state node-state.json
python3 tools/genesis_cli.py build-app --state node-state.json</pre></div>
  <div class="card"><b>Namespaces on the Y axis</b><table><tr><th>namespace</th><th>nodes</th></tr>${nsRows}</table></div>`;
}

function ledger(){
  return `<div class="card">
   <input id="q" placeholder="filter id / kind / namespace / payload" style="width:60%"> <select id="kf"><option value="">all kinds</option>${[...new Set(SNAP.nodes.map(n=>n.kind))].map(k=>`<option>${esc(k)}</option>`).join("")}</select>
   <div class="hint" id="cnt"></div>
   <div style="max-height:60vh;overflow:auto"><table><thead><tr><th>x</th><th>y (namespace)</th><th>z (relation)</th><th>kind</th><th>id</th></tr></thead><tbody id="rows"></tbody></table></div></div>`;
}
function ledgerRows(){
  const q = ($("#q")?.value||"").toLowerCase(), kf = $("#kf")?.value||"";
  const rows = SNAP.nodes.filter(n => (!kf || n.kind===kf) && (!q || (n.id+n.y+n.z+n.kind+JSON.stringify(n.payload)).toLowerCase().includes(q)));
  $("#cnt").textContent = `${rows.length} of ${SNAP.nodes.length} nodes`;
  $("#rows").innerHTML = rows.map(n=>`<tr class="row" data-id="${n.id}"><td>${n.x}</td><td><span style="color:${nsColor(n.y)}">●</span> ${esc(short(n.y))}</td><td>${esc(n.z)}</td><td>${esc(n.kind)}</td><td><code>${esc(n.id.slice(0,12))}</code></td></tr>`).join("");
  document.querySelectorAll("tr.row").forEach(tr=>tr.addEventListener("click",()=>{ const n=SNAP.nodes.find(x=>x.id===tr.dataset.id); showJSON(`${n.kind} @ (${n.x}, ${short(n.y)}, ${n.z})`, n); }));
}

let rotY = -0.6, rotX = 0.35, drag = null, pts = [];
function drawMap(){
  const cv = $("#cv"); if(!cv) return;
  const dpr = Math.min(devicePixelRatio||1, 2);
  cv.width = cv.clientWidth*dpr; cv.height = cv.clientHeight*dpr;
  const ctx = cv.getContext("2d"); ctx.scale(dpr,dpr);
  const W = cv.clientWidth, H = cv.clientHeight;
  const xs = SNAP.nodes.map(n=>n.x), ys = SNAP.nodes.map(n=>n.y), zs = SNAP.nodes.map(n=>n.z);
  const uniqY = [...new Set(ys)];
  const maxX = Math.max(1, ...xs);
  const pos = {};
  pts = [];
  SNAP.nodes.forEach((n,i)=>{
    let X = (n.x/maxX - 0.5)*6;
    let Y = (uniqY.indexOf(n.y) - (uniqY.length-1)/2) * 1.1;
    let Z = (i%7)/7*0.8 - 0.4 + (n.kind==="interaction-batch"?0.6:0);
    // rotate Y then X
    let x1 = X*Math.cos(rotY) - Z*Math.sin(rotY), z1 = X*Math.sin(rotY) + Z*Math.cos(rotY);
    let y1 = Y*Math.cos(rotX) - z1*Math.sin(rotX), z2 = Y*Math.sin(rotX) + z1*Math.cos(rotX);
    const persp = 4.2 / (4.2 + z2);
    const px = W/2 + x1*persp*W/9, py = H/2 + y1*persp*H/6;
    pos[n.id] = [px,py,z2]; pts.push({x:px,y:py,z:z2,n});
  });
  ctx.clearRect(0,0,W,H);
  ctx.lineWidth = 1;
  const byShort = {}; SNAP.nodes.forEach(n=>{ byShort[n.id.slice(0,12)] = n.id; });
  SNAP.graph.links.forEach(l=>{ const a=pos[byShort[l.source]], b=pos[byShort[l.target]]; if(!a||!b) return;
    ctx.strokeStyle = l.type==="parent" ? "rgba(91,155,255,.45)" : "rgba(255,159,67,.35)";
    ctx.beginPath(); ctx.moveTo(a[0],a[1]); ctx.lineTo(b[0],b[1]); ctx.stroke(); });
  pts.sort((a,b)=>b.z-a.z).forEach(p=>{
    const c = nsColor(p.n.y); ctx.fillStyle = c; ctx.globalAlpha = 0.9;
    ctx.beginPath(); ctx.arc(p.x, p.y, 4.2*p_scale(p.z), 0, 7); ctx.fill(); ctx.globalAlpha = 1; p.r = 6;
  });
  const leg = $("#legend"); if(leg) leg.innerHTML = uniqY.map(y=>`<span><span style="color:${nsColor(y)}">●</span> ${esc(short(y))}</span>`).join("");
}
function p_scale(z){ return Math.max(0.5, 4.2/(4.2+z)); }
function mapTab(){
  return `<div class="card"><b>3D graph (projected view)</b> <span class="mut">drag to rotate · tap a node</span>
   <div id="mapwrap"><canvas id="cv"></canvas></div><div class="legend" id="legend"></div>
   <div class="hint">X = sequence · Y = namespace · Z = relation/odd-node spread. Rendered from the same graph as explorer/index.html.</div></div>`;
}

function sitesTab(){
  if(!SNAP.sites.length) return `<div class="card">No sites yet. <pre>python3 tools/genesis_cli.py demo</pre></div>`;
  return SNAP.sites.map(s=>`<div class="card"><b>${esc(s.name)}</b> <code>${esc(short(s.site_id))}</code> ${s.domain?`· <span class="mut">${esc(s.domain)}</span>`:""}
   <div class="hint">owner <code>${esc(s.owner)}</code></div>
   <table><tr><th>route</th><th>title</th><th>rev</th><th>content cid</th></tr>${s.pages.map(p=>`<tr><td>${esc(p.route)}</td><td>${esc(p.title)}</td><td>${p.revision}</td><td><code>${esc(p.content_cid)}</code></td></tr>`).join("")}</table>
   <div class="hint">manifest</div><pre>${esc(JSON.stringify(s.manifest,null,1))}</pre></div>`).join("");
}

function identityTab(){
  const d=SNAP.identity;
  return `<div class="card"><b>DID document</b> <code>${esc(d.did)}</code>
   <table><tr><th>field</th><th>value</th></tr>
   <tr><td>ed25519 (ledger key)</td><td><code>${esc(d.ed25519)}</code></td></tr>
   <tr><td>nostr pubkey (secp256k1 x-only)</td><td><code>${esc(d.nostr_pubkey||"—")}</code></td></tr>
   <tr><td>sequence</td><td>${d.sequence}</td></tr>
   <tr><td>previous doc</td><td><code>${esc(d.previous||"—")}</code></td></tr>
   <tr><td>updated</td><td>${d.updated_at}</td></tr></table>
   <div class="hint">service endpoints</div>
   <table><tr><th>type</th><th>endpoint</th></tr>${(d.services||[]).map(s=>`<tr><td>${esc(s.type)}</td><td><code>${esc(s.endpoint)}</code></td></tr>`).join("")||'<tr><td colspan=2 class="mut">none</td></tr>'}</table></div>`;
}

function storageTab(){
  const b = SNAP.batches;
  return `<div class="card"><b>Content-addressed storage</b><div class="chips"><span class="chip">blobs: <b>${SNAP.storage.blobs}</b></span><span class="chip">pinned: <b>${SNAP.storage.pinned}</b></span></div>
  <div class="hint">Bytes are served by CID; the ledger holds only content roots. Backup: <code>GenesisNode.save(path)</code> → JSON snapshot; restore: <code>GenesisNode.load(path)</code>.</div></div>
  <div class="card"><b>Interaction channels (rollup batches)</b>${b.length?`<table><tr><th>#</th><th>root</th><th>receipts</th><th>actions</th><th>rewards (atomic)</th></tr>${b.map((x,i)=>`<tr><td>${i+1}</td><td><code>${esc(short(x.root))}</code></td><td>${x.count}</td><td>${esc(JSON.stringify(x.actions))}</td><td><code>${esc(Object.values(x.rewards||{}).reduce((a,c)=>a+c,0))}</code></td></tr>`).join("")}</table>`:'<div class="mut">no anchored batches</div>'}
  <div class="hint">Signed-receipt batching + anchoring (Merkle root per batch) — not a qualified optimistic/validity rollup.</div></div>`;
}

function servicesTab(){
  if(!SNAP.services.length) return `<div class="card">No services published. <pre>node.publish_service("agent-bridge","1.0.0",["execute"],{"bridge":"genesis://services/agent-bridge"})</pre></div>`;
  return SNAP.services.map(s=>`<div class="card"><b>${esc(s.name)}</b> <code>v${esc(s.version)}</code>
   <div class="hint">provider <code>${esc(short(s.provider))}</code> · id <code>${esc(short(s.id))}</code></div>
   <div class="chips">${(s.capabilities||[]).map(c=>`<span class="chip">${esc(c)}</span>`).join("")}</div>
   <table><tr><th>endpoint</th><th>uri</th></tr>${Object.entries(s.endpoints||{}).map(([k,v])=>`<tr><td>${esc(k)}</td><td><code>${esc(v)}</code></td></tr>`).join("")}</table>
   ${(s.contracts||[]).length?`<div class="hint">contracts</div><pre>${esc(JSON.stringify(s.contracts,null,1))}</pre>`:""}</div>`).join("");
}

function tokensTab(){
  return `<div class="card"><table><tr><th>symbol</th><th>name</th><th>supply</th><th>owner</th><th>native</th></tr>
   ${SNAP.tokens.map(t=>`<tr><td><b>${esc(t.symbol)}</b></td><td>${esc(t.name)}</td><td>${esc(t.supply)}</td><td><code>${esc(t.owner)}</code></td><td>${t.native?"yes":"no"}</td></tr>`).join("")}</table>
   <div class="hint warn">TEST ASSETS ONLY — no live financial issuance or transfers.</div></div>`;
}

function toolsTab(){
  const keys = Object.keys(SNAP);
  return `<div class="card"><b>Snapshot inspector</b> <select id="tk">${keys.map(k=>`<option>${esc(k)}</option>`).join("")}</select>
    <pre id="tj"></pre></div>
    <div class="card"><b>CLI (backend)</b>
    <pre>python3 tools/genesis_cli.py init       # create node-state.json (bootstraps genesis)
python3 tools/genesis_cli.py demo       # populate demo: site, pages, token, nostr anchor, service, batch
python3 tools/genesis_cli.py status     # node status JSON
python3 tools/genesis_cli.py verify     # ledger integrity check
python3 tools/genesis_cli.py snapshot --out app/snapshot.json
python3 tools/genesis_cli.py build-app  # regenerate this panel
python3 tools/ci_report.py              # full qualification + evidence manifest</pre></div>`;
}

function render(){
  chips(); tabs();
  const m = $("#main");
  if(current==="Overview") m.innerHTML = overview();
  else if(current==="Ledger"){ m.innerHTML = ledger(); ledgerRows();
    let t=null; $("#q").addEventListener("input", ()=>{ clearTimeout(t); t=setTimeout(ledgerRows,120); }); $("#kf").addEventListener("change", ledgerRows); }
  else if(current==="3D Map"){ m.innerHTML = mapTab(); requestAnimationFrame(drawMap);
    const cv=$("#cv"); pts=[];
    cv.addEventListener("pointerdown", e=>{ drag={x:e.clientX,y:e.clientY,moved:0}; cv.setPointerCapture(e.pointerId); });
    cv.addEventListener("pointermove", e=>{ if(!drag) return; const dx=e.clientX-drag.x, dy=e.clientY-drag.y; drag.moved+=Math.abs(dx)+Math.abs(dy);
      rotY+=dx*0.008; rotX=Math.max(-1.4,Math.min(1.4,rotX+dy*0.006)); drag={x:e.clientX,y:e.clientY,moved:drag.moved}; drawMap(); });
    cv.addEventListener("pointerup", e=>{ if(drag && drag.moved<6){ const r=cv.getBoundingClientRect(); const mx=e.clientX-r.left, my=e.clientY-r.top;
        let best=null,bd=1e9; pts.forEach(p=>{ const d=(p.x-mx)**2+(p.y-my)**2; if(d<bd){bd=d;best=p;} });
        if(best && bd<400) showJSON(`${best.n.kind} @ (${best.n.x}, ${short(best.n.y)}, ${best.n.z})`, best.n); } drag=null; });
  }
  else if(current==="Sites") m.innerHTML = sitesTab();
  else if(current==="Identity") m.innerHTML = identityTab();
  else if(current==="Storage & Channels") m.innerHTML = storageTab();
  else if(current==="Services") m.innerHTML = servicesTab();
  else if(current==="Tokens") m.innerHTML = tokensTab();
  else if(current==="Tools"){ m.innerHTML = toolsTab(); const upd=()=>{ $("#tj").textContent = JSON.stringify(SNAP[$("#tk").value], null, 1); };
    $("#tk").addEventListener("change", upd); upd(); }
}

window.addEventListener("resize", ()=>{ if(current==="3D Map") drawMap(); });
render();
</script></body></html>
"""


def write_app(snapshot: dict, out_path: str) -> None:
    html = TEMPLATE.replace("/*__SNAPSHOT__*/{}", json.dumps(snapshot, separators=(",", ":"), ensure_ascii=False))
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(html)


if __name__ == "__main__":
    from genesis3d.node import GenesisNode
    cli = os.path.join(ROOT, "tools", "genesis_cli.py")
    sys.argv = [cli, "build-app"] + sys.argv[1:]
    import genesis_cli  # type: ignore
    sys.exit(genesis_cli.main())
