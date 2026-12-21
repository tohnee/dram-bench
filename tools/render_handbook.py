"""Render GitHub Markdown, a standalone source finder and a paginated PDF."""

import argparse
import hashlib
import html
import os
import re
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

import handbook as h
from markdown_it import MarkdownIt
from playwright.sync_api import sync_playwright

GROUPS = {
    1: "阅读指南",
    2: "范围与来源",
    5: "运行与提交",
    9: "专业评测",
    14: "实验与统计",
    19: "验收与维护",
    23: "v0.9 新增评测",
    29: "v0.10 失效与迁移",
    37: "v0.11 实测与判分",
    45: "v0.12 同预算盲测",
    53: "v0.13 主动补测与现场复验",
    61: "v0.14 跨产品留出与误放",
    69: "v0.15 工程工单与跨批次风险",
    77: "v0.16 独立性、重验与盲测",
    85: "v0.17 低发生率与实机证据",
    93: "v0.18 等成本复核与提前预警",
    101: "v0.19 独立校准与工程挑战",
    109: "v0.20 原版复跑与时序诊断",
    119: "v0.21 三模型同题复验",
    125: "v0.22 四层评测与 GDPx",
}
CSS = """
:root{--ink:#162e42;--mid:#476379;--green:#006a62;--warm:#ad521a;--rule:#d5e1e4;--paper:#fff;--bg:#eef3f5;--side:279px}
*{box-sizing:border-box}
html{scroll-padding-top:68px}
body{margin:0;background:var(--bg);font:16px/1.8 -apple-system,BlinkMacSystemFont,"PingFang SC","Microsoft YaHei","Noto Sans CJK SC",sans-serif;color:var(--ink)}
a{color:var(--green);text-decoration-line:underline;text-underline-offset:3px;text-decoration-color:#8fbfba;text-decoration-thickness:1px}
a:hover{color:var(--warm)} a:focus-visible,button:focus-visible,input:focus-visible,select:focus-visible{outline:3px solid #da813c;outline-offset:2px}
button,input,select,.tool{font:inherit;color:inherit;padding:6px 12px;line-height:1.5;border:1px solid #cbdbdd;border-radius:6px;background:white}
button,.tool{cursor:pointer;text-decoration:none}button:hover,.tool:hover{color:var(--green);border-color:var(--green)}
aside{position:fixed;left:0;top:0;bottom:0;overflow:auto;width:var(--side);background:#102e42;color:#d5e5ea;padding:24px 14px;z-index:4;scrollbar-width:thin}
.logo{display:flex;align-items:center;gap:12px;color:white;line-height:1.34;margin:0 10px 20px;letter-spacing:.4px}
.logo b{font-size:19px}.logo small{color:#9fc3ce;display:block}
.logo svg{width:36px;flex:none}
aside input{background:#204459;color:white;border-color:#486779;width:100%;font-size:14px;margin-bottom:8px}
aside input::placeholder{color:#b6cdd6}
nav a{display:flex;text-decoration:none;align-items:baseline;line-height:1.42;font-size:14px;color:#d6e4e8;border-radius:5px;padding:7px 10px;gap:9px}
nav a b{font:12px monospace;color:#7ad4c4}nav a:hover,nav a.active{background:#235569;color:white}
nav h4{margin:15px 10px 4px;color:#8bb1c3;letter-spacing:.12em;font-size:12px;font-weight:500}
#nohits{font-size:14px;padding:10px}
header{position:sticky;top:0;z-index:2;margin-left:var(--side);background:#fff;border-bottom:1px solid var(--rule);display:flex;align-items:center;gap:8px;padding:10px 3vw;font-size:14px}
header button.current{background:var(--green);color:white;border-color:var(--green)}
#toggle{display:none}.space{flex:1}main{margin-left:var(--side);padding:24px 3vw 44px}
article,#index{margin:0 auto 24px;background:white;max-width:1020px;padding:34px clamp(28px,4vw,66px);border:1px solid var(--rule);box-shadow:0 2px 5px #18374806}
article{scroll-margin-top:4px}article>div>p:first-child:empty{display:none}
.top,.bottom{display:flex;align-items:center;justify-content:space-between;gap:12px;font-size:12px;font-weight:600;color:var(--mid);line-height:1.4;letter-spacing:.06em}
.top{border-top:3px solid var(--green);padding-top:10px;margin-bottom:20px}
.top span:first-child{color:var(--green)}.bottom{padding-top:10px;border-top:1px solid var(--rule);margin-top:26px;font-size:11px;font-weight:500}
.bottom b{font:600 12px ui-monospace,monospace;letter-spacing:.08em;color:var(--green)}
h1,h2,h3,p,ul,ol,table,blockquote,pre{margin:0 0 .82em}
h1,h2,h3{font-weight:650;line-height:1.35;text-wrap:balance}
h1{font-size:2.03em;margin-bottom:.48em}h2{font-size:1.62em;margin-bottom:.65em}h3{margin-top:1.15em;font-size:1.15em;color:var(--green)}
.num{font-variant-numeric:tabular-nums;color:var(--warm);font-weight:500;margin-right:.5em}
strong{font-weight:650;color:#103d53}
p,li,td{overflow-wrap:anywhere}p{line-break:strict}
ul,ol{padding-left:1.55em}li{margin-bottom:.34em}li::marker{font-weight:600;color:var(--green)}
blockquote{background:#e8f5f1;border-left:4px solid #078678;padding:.8em 1em}
blockquote p:last-child,article .body>:last-child{margin-bottom:0}
code{font: .9em/1.42 ui-monospace,"SFMono-Regular",Consolas,monospace;color:#12574f;background:#eaf4f3;border-radius:3px;padding:1px 3px;overflow-wrap:anywhere}
pre{border:1px solid var(--rule);border-left:3px solid var(--green);padding:.7em .9em;background:#f4f8fa;white-space:pre-wrap;line-height:1.44;overflow-wrap:anywhere;tab-size:2}
pre code{font-size:.85em;line-height:inherit;color:#19384e;padding:0;background:none}
table{border-collapse:collapse;width:100%;font-size:.93em;line-height:1.58;font-variant-numeric:tabular-nums;text-align:left}
th,td{padding:.48em .68em;vertical-align:top;border-bottom:1px solid var(--rule)}
th,th[style]{vertical-align:middle;background:#183e56;font-size:.96em;color:white;font-weight:550;white-space:nowrap}
td:first-child{font-weight:500;color:#0c4f55}
tr:nth-child(even){background:#f4f8f9}
article td:first-child{min-width:5.5em}article table td:nth-child(2){min-width:5.5em}
#s03 td:nth-child(2),#s14 td:not(:first-child),#s17 td:not(:first-child){min-width:0}
#s03 td:first-child{white-space:nowrap}#s17 td{min-width:2em}
#s04 td:first-child,#s07 td:first-child,#s08 td:first-child,#s10 td:first-child,#s12 td:first-child,#s13 td:first-child,#s15 td:first-child,#s18 td:first-child,#s19 td:first-child{min-width:7.6em}
#s20 td:first-child,#s22 td:first-child{min-width:7em}
.table-wrap{overflow-x:auto;margin-bottom:1em}.table-wrap table{margin:0}
#index{max-width:1300px}#index p{color:var(--mid);font-size:15px}
.filters{display:flex;gap:8px;flex-wrap:wrap;align-items:center;font-size:14px;margin-bottom:18px}
.filters input{flex:1;min-width:190px}#count{font-variant-numeric:tabular-nums;color:var(--green);font-weight:600}
#index td:first-child{min-width:155px;width:22%}#index td:nth-child(2){min-width:108px;width:16%}#index small{display:block;color:var(--mid);font:13px/1.6 ui-monospace,monospace;margin:2px 0}
#index .limit{color:#744423;font-size:.94em;margin-top:4px}
#index td{font-size:14px;padding:.75em}#index td:last-child{width:90px;min-width:75px}
#index td:last-child a{display:block}#index tr[hidden], [hidden]{display:none!important}
@media screen and (max-width:1100px){:root{--side:246px}main{padding:18px}article,#index{padding:28px}body{font-size:15px}}
@media screen and (max-width:930px){
 aside{display:none;width:281px;top:55px}aside.open{display:block}
 header,main{margin-left:0}#toggle{display:block}header{padding:10px 16px}
}
@media screen and (max-width:640px){
 main{padding:0}article,#index{margin-bottom:12px;padding:22px 16px;border:0}h1{font-size:1.68em}h2{font-size:1.4em}
 header{padding:10px 8px;gap:5px;font-size:13px}header button,.tool{padding:6px 9px}#print{display:none}
 .top,.bottom{letter-spacing:0;font-size:10.5px}.top{margin-bottom:16px}.bottom b{font-size:11px}
 h1 span{display:block;color:var(--green);font-size:.8em}
 article table:not(.matrix) thead{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%)}
 article table:not(.matrix),article table:not(.matrix) tbody{display:block}
 article table:not(.matrix) tr{display:block;padding:8px 0 10px;border-top:1px solid var(--rule)}
 article table:not(.matrix) td{display:grid;grid-template-columns:5.8em 1fr;gap:10px;text-align:left!important;padding:.28em .48em;border:none;white-space:normal!important}
 article table:not(.matrix) td:before{content:attr(data-label);font-size:.9em;color:var(--mid);font-weight:500}
 article table:not(.matrix) td:first-child{font-weight:650;background:#e5f0f1;margin-bottom:4px}
 article table:not(.matrix) td>span{min-width:0;overflow-wrap:anywhere}
 article table.matrix td,article table.matrix th{padding:.44em}

 #index thead{display:none}#index tr,#index td{display:block;width:100%!important;padding:0;border:0}
 #index td:last-child a{display:inline-block;margin-right:16px}#index td:last-child{padding-top:6px}
 #index tr{padding:14px 10px;border-bottom:1px solid var(--rule)}#index td:nth-child(2){font-weight:600;margin:6px 0}
 .filters input{width:100%;flex:auto}
}
@page{size:A4;margin:0}
@media print{
  *{-webkit-print-color-adjust:exact;print-color-adjust:exact}
  html,body,main{margin:0;padding:0;background:white;font-size:15px}
  aside,header,#index{display:none!important}
  #book[hidden],#book{display:block!important}
  article{display:flex;flex-direction:column;width:210mm;height:296.5mm;max-width:none;margin:0;padding:13mm 16.5mm 11mm;box-shadow:none;border:none;break-after:page;font-size:var(--sz,14.4px);line-height:1.64}
  article:last-child{break-after:auto}
  .body{flex:0 0 auto}.top{margin-bottom:16px;padding-top:9px;font-size:11.5px}
  .bottom{margin-top:auto;padding-top:8px;flex:none;font-size:10.5px}
  h1{font-size:2.05em}h2{font-size:1.65em}h3{margin:1em 0 .58em}
  p,ul,ol,blockquote,pre,.table-wrap{margin-bottom:.78em}
  th,td{padding:.43em .6em}table{font-size:.94em;line-height:1.52}
  .table-wrap{overflow:visible}
  pre code{font-size:.85em}
  a{text-decoration:none}li{margin-bottom:.28em}
}
"""

JS = """
const $ = s => document.querySelector(s), all = s => [...document.querySelectorAll(s)];
let articles=all('article'), links=all('nav a'), sources=all('#index tbody tr');
all('article table').forEach(t=>{
  const labels=[...t.tHead.rows[0].cells].map(c=>c.textContent);
  if(labels.length>4&&!t.closest('#s27,#s41,#s58,#s61,#s62,#s63,#s64,#s65,#s66,#s67,#s68,#s69,#s70,#s71,#s72,#s73,#s74,#s75,#s76,#s77,#s78,#s79,#s80,#s81,#s82,#s83,#s84,#s85,#s86,#s87,#s88,#s89,#s90,#s91,#s92,#s93,#s94,#s95,#s96,#s97,#s98,#s99,#s100,#s107')){ t.classList.add('matrix'); return; }
  for(const row of t.tBodies[0].rows) for(const c of row.cells){
    c.dataset.label=labels[c.cellIndex];
    let value=document.createElement('span'); value.append(...c.childNodes); c.append(value);
  }
});
function showIndex(on) {
  $('#index').hidden=!on; $('#book').hidden=on;
  $('#toIndex').classList.toggle('current',on);
  $('#toBook').classList.toggle('current',!on);
  if (on) { window.scrollTo(0,0); $('#q').focus(); }
  $('aside').classList.remove('open');
}
function gotoHash(){
  const on = location.hash==='#sources'; showIndex(on);
  if (!on) (document.getElementById(location.hash.slice(1))||articles[0]).scrollIntoView();
}
$('#toIndex').onclick=()=>{ location.hash='sources'; gotoHash() };
$('#toBook').onclick=()=>{ location.hash=$('nav .active')?.hash||'#s01'; gotoHash() };
$('#toggle').onclick=()=>$('aside').classList.toggle('open');
$('#print').onclick=()=>window.print();
document.addEventListener('keydown',e=>{if(e.key==='Escape')$('aside').classList.remove('open')});
window.addEventListener('hashchange',gotoHash);
links.forEach(link=>link.addEventListener('click',()=>showIndex(false)));
function current(){
  if($('#book').hidden)return;
  const active=articles.filter(a=>a.getBoundingClientRect().top<150).pop()||articles[0];
  links.forEach(link=>link.classList.toggle('active',link.hash==='#'+active.id));
}
window.addEventListener('scroll',current,{passive:true});
$('#find').oninput=()=>{
  const query=$('#find').value.trim().toLowerCase();
  links.forEach((a,i)=>a.hidden=!articles[i].textContent.toLowerCase().includes(query));
  all('nav h4').forEach(el=>el.hidden=!!query);
  $('#nohits').hidden=links.some(a=>!a.hidden);
};
function filter(){
  const query=$('#q').value.trim().toLowerCase(), mode=$('#mode').value, pool=$('#pool').value;
  let n=0;
  sources.forEach(r=>{
    const matches=/^(b[0-9]{3}|x[0-9]{2})$/.test(query) ? r.dataset.code===query : r.textContent.toLowerCase().includes(query);
    r.hidden=!matches||($('#layer').value&&r.dataset.layer!==$('#layer').value)||($('#current').value&&r.dataset.current!==$('#current').value)||($('#ready').value&&r.dataset.ready!==$('#ready').value)||(mode&&r.dataset.mode!==mode)||(pool&&r.dataset.pool!==pool)||($('#priority').value&&r.dataset.priority!==$('#priority').value)||($('#role').value&&r.dataset.role!==$('#role').value);
    if (!r.hidden)n++;
  });
  $('#count').textContent=n+' / '+sources.length+' 条';
}
['#q','#mode','#pool','#priority','#role','#ready','#current','#layer'].forEach(k=>$(k).oninput=filter);
$('#clear').onclick=()=>{['#q','#mode','#pool','#priority','#role','#ready','#current','#layer'].forEach(k=>$(k).value='');filter()};
filter(); if(location.hash)gotoHash(); current();
function fitPaper(){
  return articles.map(a=>{
    const body=a.querySelector('.body'), foot=a.querySelector('.bottom');
    const space=()=>foot.getBoundingClientRect().top-body.getBoundingClientRect().bottom;
    let size=16.8;
    for(;size>12;size-=.1){
      a.style.setProperty('--sz',size.toFixed(1)+'px');
      if(space()>=15 && body.scrollWidth<=body.clientWidth+1)break;
    }
    return [a.id,+size.toFixed(1),Math.round(space()),body.scrollWidth-body.clientWidth];
  });
}
window.addEventListener('beforeprint',fitPaper);
"""


def esc(s):
    return html.escape(s, quote=True)


def source_finder():
    data = h.inventory()
    options = "".join(
        f"<option>{esc(k)}</option>"
        for k in sorted({r.get("mode15", r["mode"]) for r in data})
    )
    current = "".join(f"<option>{esc(v)}</option>" for v in sorted({r["use19"] for r in data}))
    ready = "".join(f"<option>{esc(v)}</option>" for v in sorted({r["ready19"] for r in data}))
    lines = []
    for r in data:
        ref, url = r["id"][0], r.get("url", "")
        review = (
            f'<a href="{esc(url)}" target="_blank" rel="noopener">来源</a>'
            if urlsplit(url).scheme == "https"
            else ""
        )
        proof = r.get("evidence15") or (
            "data/v9/review.csv" if r.get("priority") else r["evidence"]
        )
        mode = r.get("mode15", r["mode"])
        level = r.get("priority", "")
        detail = level + " " + r["area"] if level else r["unit"] + " " + r["version"]
        pointer = f'<a href="../{esc(proof)}">证据</a>'
        if proof == "data/v7/catalog.csv":
            pointer = '<a href="../data/v7/catalog.csv">原表</a>'
        if r["evidence16"]:
            pointer += f'<a href="../{esc(r["evidence16"])}">v16</a>'
        if r.get("evidence17"):
            pointer += f'<a href="../{esc(r["evidence17"])}">v17</a>'
        changed = f'<b>v17 · {esc(r["update17"])}</b>' if r.get("update17") else ""
        if r.get("evidence18"):
            pointer += f'<a href="../{esc(r["evidence18"])}">v18</a>'
            changed = f'<b>v18 · {esc(r["update18"])}</b>' + changed
        pointer += f'<a href="../{esc(r["evidence19"])}">核查</a>'
        changed = f'<b>{esc(r["use19"])}</b>{esc(r["update19"])}<small>产品实测前需补　{esc(r["boundary19"])}</small>' + changed
        layer = r.get("layer22", "")
        if layer:
            pointer = f'<a href="../{esc(r["evidence22"])}">v22</a>' + pointer
            changed = (f'<b>{esc(layer)} · {esc(r["mode22"])}</b>{esc(r["update22"])}'
                       '<small>下列为历史记录</small>' + changed)
        label = (
            r["id"] + (" · p." + r["page"] if ref == "B" else "") + " · " + r["type"]
        )
        lines.append(
            f"""<tr data-layer="{esc(layer)}" data-code="{r['id'].lower()}" data-role="{esc(r['role16'])}" data-current="{esc(r['use19'])}" data-ready="{esc(r['ready19'])}" data-pool="{ref}" data-mode="{esc(mode)}" data-priority="{level}">
        <td><small>{esc(label)}</small><b>{esc(r["name"])}</b></td>
        <td><b>{esc((layer + " · " + r["mode22"]) if layer else r["ready19"])}</b><small>v16 · {esc(r["role16"])}</small>{esc(mode)}<small>{esc(detail)}</small></td>
        <td>{changed}{esc(r.get("value15", r["execution"]))}<div class="limit">{esc(r.get("limit15", r["boundary"]))}</div><small>按{esc(r["group16"])}审查 · {esc(r["note16"])}</small></td>
        <td>{pointer}{review}</td></tr>"""
        )
    return f"""<section id="index" hidden>
    <div class="top"><span>DRAM BENCH　/　来源检索</span><span>v0.22.0</span></div>
    <h2>按来源和复用方式查找</h2>
    <p><a href="#s125">v0.22 四层评测</a>可按层筛选本轮选用的来源，未分层条目保留历史用途。<a href="../docs/review-v22.zh.md">GDPx 研究</a> · <a href="../results/v22/summary.json" download>四层证据</a>。v0.21 的<a href="../results/v21/first.csv" download>发令逐题表</a>和<a href="../results/v21/summary.json" download>三模型复算结果</a>可单独下载。v0.20 的<a href="../data/v20/catalog.json" download>原题目录</a>与<a href="../results/v20/summary.json" download>复核结果</a>单列。原报告 B001–B129 与补充索引 X01–X62 分开编号。<a href="../data/v19/review.csv" download>v0.19 用途与可用范围</a>按原任务标注，新版对照另列。<a href="../data/v18/review.csv" download>v18 复核条目</a> · <a href="../data/v17/review.csv" download>v17 复核条目</a> · <a href="../data/v18/device-sources.json" download>v18 器件证据表</a>。<a href="../data/v9/review.csv" download>下载 v0.9 原表</a>。浏览内容已内嵌，打开证据文件需要完整仓库。<a href="../docs/handbook-sources.csv" download>导出完整 CSV</a></p>
    <div class="filters">
      <input id="q" type="search" placeholder="搜索名称、编号、版本或能力" aria-label="搜索来源">
      <select id="layer" aria-label="四层评测"><option value="">v22 全部来源</option><option value="L1">L1 通用芯片工程</option><option value="L2">L2 存储系统与控制器</option><option value="L3">L3 器件与测试</option><option value="L4">L4 现场验收</option></select>
      <select id="current" aria-label="当前用途"><option value="">v19 全部用途</option>{current}</select>
      <select id="ready" aria-label="候选就绪状态"><option value="">候选就绪状态</option>{ready}</select>
      <select id="role" aria-label="历史用途"><option value="">v16 历史用途</option><option>优先重验</option><option>专项诊断</option><option>基础准入</option><option>暂停计分</option><option>证据与资源</option><option>原版未接入</option></select>
      <select id="pool" aria-label="范围"><option value="">全部范围</option><option value="B">原报告</option><option value="X">补充索引</option></select>
      <select id="mode" aria-label="复用方式"><option value="">v15 复用方式</option>{options}</select>
      <select id="priority" aria-label="本次复审优先级"><option value="">全部优先级</option><option>P0</option><option>P1</option><option>P2</option><option>P3</option></select>
      <button id="clear">清空</button><span id="count" aria-live="polite"></span>
    </div><div class="table-wrap"><table><thead><tr><th>来源</th><th>复用方式</th><th>执行记录与边界</th><th>链接</th></tr></thead>
    <tbody>{"".join(lines)}</tbody></table></div></section>"""


def render():
    md = MarkdownIt("commonmark", {"html": False}).enable("table")
    chapters = h.GUIDE.read_text(encoding="utf-8").split("<!-- page -->")
    nav, content = [], []
    for n, data in enumerate(chapters, 1):
        key = f"s{n:02d}"
        data = data.strip().removeprefix(f'<a id="{key}"></a>').strip()
        title = re.sub(r"^#+ (?:\d+　)?", "", data.splitlines()[0])
        if n == 1:
            title = "如何使用本手册"
        if n in GROUPS:
            group = GROUPS[n]
            nav.append(f"<h4>{group}</h4>")
        nav.append(f'<a href="#{key}"><b>{n:02d}</b>{esc(title)}</a>')
        body = re.sub(r'href="(?![.#/]|https:)', 'href="../docs/', md.render(data))
        body = re.sub(r"<h2>(\d+)　", r'<h2><span class="num">\1</span>', body)
        body = body.replace("<h1>DRAM Bench ", "<h1><span>DRAM Bench</span> ")
        body = body.replace("<table>", '<div class="table-wrap"><table>').replace(
            "</table>", "</table></div>"
        )
        content.append(f"""<article id="{key}">
        <div class="top"><span>DRAM BENCH　/　{group}</span><span>评测手册　·　v0.22.0</span></div>
        <div class="body">{body}</div>
        <div class="bottom"><span>2026-12-21　 · 　历史基线 68a19b6</span><b>{n:02d} / {len(chapters)}</b></div>
        </article>""")
    return f"""<!DOCTYPE html><html lang="zh-CN"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="handbook-input" content="{h.fingerprint()}"><title>DRAM Bench v0.22.0 · 评测操作与判读手册</title>
<style>{CSS}</style></head><body>
<aside><div class="logo"><svg viewBox="0 0 40 40" fill="none" stroke="#72d3c3" stroke-width="2" aria-hidden="true">
<rect x="6" y="6" width="28" height="28" rx="3"/><path d="M1 12h5M1 20h5M1 28h5M34 12h5M34 20h5M34 28h5M12 1v5M20 1v5M28 1v5M12 34v5M20 34v5M28 34v5M12 14h16M12 20h16M12 26h10"/></svg>
<div><b>DRAM Bench</b><small>评测操作与判读手册</small></div></div>
<input type="search" id="find" placeholder="搜索章节全文" aria-label="搜索章节全文">
<nav>{"".join(nav)}</nav><p id="nohits" hidden>没有匹配的章节</p></aside>
<header><button id="toggle">目录</button><button id="toBook" class="current">手册</button>
<button id="toIndex">来源检索</button><span class="space"></span>
<button id="print">打印</button><a class="tool" href="../docs/{h.PDF.name}">PDF</a><a class="tool" href="https://github.com/tohnee/dram-bench">GitHub</a></header>
<main><section id="book">{"".join(content)}</section>{source_finder()}</main>
<script>{JS}</script></body></html>
"""


def launch(pw):
    chrome = os.getenv("HANDBOOK_CHROME")
    if not chrome and not Path(pw.chromium.executable_path).exists():
        mac = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
        if mac.is_file():
            chrome = str(mac)
    return pw.chromium.launch(executable_path=chrome, headless=True)


def test_web(page):
    page.locator("#find").fill("tFAW")
    assert page.locator("nav a:visible").count() >= 1
    page.locator("#find").fill("")
    page.locator("#toIndex").click()
    for layer in ("L1", "L2", "L3", "L4"):
        page.locator("#layer").select_option(layer)
        count = sum(r.get("layer22") == layer for r in h.inventory())
        assert page.locator("#index tbody tr:visible").count() == count > 0
    page.locator("#layer").select_option("L1")
    page.locator("#q").fill("B001")
    assert "外部参照" in page.locator("#index tbody tr:visible").inner_text()
    page.locator("#layer").select_option("L2")
    assert page.locator("#index tbody tr:visible").count() == 0
    page.locator("#clear").click()
    page.locator("#ready").select_option("原分隔离")
    assert page.locator("#index tbody tr:visible").count() == 12
    page.locator("#clear").click()
    page.locator("#current").select_option("A 封闭题可直接校准")
    assert page.locator("#index tbody tr:visible").count() == 7
    page.locator("#clear").click()
    page.locator("#q").fill("B060")
    assert "作者包部分接入" in page.locator("#index tbody tr:visible").inner_text()
    assert "5/22 编译" in page.locator("#index tbody tr:visible").inner_text()
    page.locator("#q").fill("B070")
    assert page.locator("#index tbody tr:visible").count() == 1
    page.locator("#clear").click()
    page.locator("#role").select_option("优先重验")
    assert page.locator("#index tbody tr:visible").count() == 11
    page.locator("#clear").click()
    page.locator("#priority").select_option("P0")
    assert page.locator("#index tbody tr:visible").count() == 6
    page.locator("#q").fill("MCXplore")
    assert page.locator("#index tbody tr:visible").count() == 1
    page.locator("#clear").click()
    page.locator("#priority").select_option("P1")
    page.locator("#mode").select_option("待接入")
    assert page.locator("#index tbody tr:visible").count() == 4
    page.locator("#clear").click()
    page.locator("#mode").select_option("待接入")
    assert page.locator("#index tbody tr:visible").count() == 71
    page.locator("#clear").click()
    page.locator("#pool").select_option("B")
    page.locator("#mode").select_option("原题子集")
    assert page.locator("#index tbody tr:visible").count() == 5
    page.locator("#clear").click()
    assert page.locator("#index tbody tr:visible").count() == len(h.inventory())
    page.locator("#toBook").click()
    page.locator('#s01 a[href="#s06"]').click()
    page.wait_for_url("**#s06")
    assert page.locator("#s06").bounding_box()["y"] < 100
    for width in [390, 768, 1024, 1440]:
        page.set_viewport_size({"width": width, "height": 940})
        assert page.evaluate("document.body.scrollWidth <= innerWidth"), width
        if width == 390:
            assert page.evaluate(
                "all('article .table-wrap').every(el=>el.scrollWidth<=el.clientWidth+1)"
            )
    page.evaluate("window.scrollTo(0,0)")


def publish_links(page):
    # Replace every repository-relative link before printing. Keep chapter jumps.
    urls = {}
    for target in page.locator("a[href]").evaluate_all(
        "as=>as.map(a=>a.getAttribute('href'))"
    ):
        if target.startswith(("#", "https://")):
            continue
        path = (h.WEB.parent / target).resolve().relative_to(Path.cwd())
        if path not in (h.PDF, h.WEB) and not path.exists():
            raise ValueError(path)
        version = (
            "main"
            if "v9" in path.as_posix()
            or "v10" in path.as_posix()
            or "v11" in path.as_posix()
            or "v12" in path.as_posix()
            or "v13" in path.as_posix()
            or "v14" in path.as_posix()
            or "v15" in path.as_posix()
            or "v16" in path.as_posix()
            or "v17" in path.as_posix()
            or "v18" in path.as_posix()
            or "v19" in path.as_posix()
            or "v20" in path.as_posix()
            or "v21" in path.as_posix()
            or "v22" in path.as_posix()
            or path
            in (
                h.WEB,
                h.PDF,
                h.STATS,
                h.CSV,
                h.GUIDE,
                Path("README.md"),
                Path("NOTICE.md"),
                Path("tools/handbook.py"),
            )
            else h.BASE
        )
        kind = "tree" if path.is_dir() else "blob"
        urls[target] = (
            f"https://github.com/tohnee/dram-bench/{kind}/{version}/{path.as_posix()}"
        )
    page.evaluate(
        """urls=>{for(const a of document.links){
        const k=a.getAttribute('href'); if(Object.hasOwn(urls,k))a.href=urls[k]}}""",
        urls,
    )


def pdf():
    from pypdf import PdfReader

    with sync_playwright() as pw, tempfile.TemporaryDirectory() as d:
        browser = launch(pw)
        page = browser.new_page(viewport={"width": 1440, "height": 950})
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(h.WEB.resolve().as_uri())
        test_web(page)
        page.goto(Path("web/review-v18.html").resolve().as_uri())
        for width in (390, 1440):
            page.set_viewport_size({"width": width, "height": 940})
            assert page.evaluate("document.body.scrollWidth <= innerWidth"), width
        for panel, info in h.load("v18/field")["panels"].items():
            page.locator("#cohort").select_option(panel)
            assert page.locator("#body tr").count() == len(info["methods"])
            for cost in ("1", "5", "10"):
                page.locator("#cost").select_option(cost)
                for lead in ("1", "7", "30"):
                    page.locator("#lead").select_option(lead)
                    expected = info["methods"]["count"]["costs"][cost]["warning_counts"][lead]
                    assert page.locator("#body tr:first-child td:nth-child(3)").inner_text() == f"{expected} / {info['positive']}"
        page.set_viewport_size({"width": 1440, "height": 950})
        if errors:
            raise ValueError(errors)
        page.goto(h.WEB.resolve().as_uri())
        page.emulate_media(media="print")
        page.evaluate("document.fonts.ready")
        publish_links(page)
        fit = page.evaluate("fitPaper()")
        print(
            "Chapter, size (CSS px), remaining space (px), overflow (px):",
            fit,
            flush=True,
        )
        if any(size < 12.1 or gap < 12 or ov > 1 for _, size, gap, ov in fit):
            raise ValueError("chapter needs editing to fit")
        out = Path(d) / "guide.pdf"
        page.pdf(
            path=str(out),
            prefer_css_page_size=True,
            print_background=True,
            outline=True,
            tagged=True,
        )
        browser.close()
        saved = PdfReader(out)
        assert len(saved.pages) == len(fit)
        for i, sheet in enumerate(saved.pages, 1):
            text = sheet.extract_text()
            assert "DRAM" in text and str(i).zfill(2) in text, (i, text[:60])
            for ref in sheet.get("/Annots", []):
                action = ref.get_object().get("/A")
                if action:
                    url = action.get_object().get("/URI", "")
                    if url and not url.startswith("https://"):
                        raise ValueError(f"nonportable PDF link on page {i}: {url}")
        h.PDF.write_bytes(out.read_bytes())
        digest = hashlib.sha256(out.read_bytes()).hexdigest()
        h.WEB.write_text(
            h.WEB.read_text(encoding="utf-8").replace(
                "</head>",
                f'<meta name="companion-pdf-sha256" content="{digest}"></head>',
            ),
            encoding="utf-8",
        )


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--html-only", action="store_true")
    args = cli.parse_args()
    h.WEB.write_text(render(), encoding="utf-8")
    if not args.html_only:
        pdf()
