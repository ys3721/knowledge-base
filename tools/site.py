#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把知识库渲染成「一个可以双击打开的单文件网页」：离线可用、零第三方依赖。

用法:
    python site.py              # 生成 .kb/site.html
    python site.py --open       # 生成并立刻用浏览器打开
    python site.py --serve      # 起本地 http 服务（默认 8765），同网段的人也能看
    python site.py --serve --port 9000

特点:
    * 左边目录树、右边正文、顶部搜索，纯静态 HTML，双击就能看，不需要 Python/Node
    * 搜索用的是 kb.py 的同一套 BM25 索引（中文按二字切分），结果点一下直接跳到对应小节
    * 打包带进内网也能用：整个 .kb/site.html 一个文件发给别人就行
"""
import argparse
import datetime
import html as H
import json
import os
import re
import sys

for _s in (sys.stdin, sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding='utf-8', errors='replace')
    except Exception:      # noqa: BLE001
        pass

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import kb  # noqa: E402  复用同一套切块 / 分词 / BM25

OUT = os.path.join(ROOT, '.kb', 'site.html')
DOC_DIRS = ('notes', 'journal')

HEAD = re.compile(r'^(#{1,6})\s+(.*)$')
CHECK = re.compile(r'^(\s*)[-*+]\s+\[( |x|X)\]\s+(.*)$')
UL = re.compile(r'^(\s*)[-*+]\s+(.*)$')
OL = re.compile(r'^(\s*)\d+[.)]\s+(.*)$')
FENCE = re.compile(r'^\s*```')
TABLE_SEP = re.compile(r'^\s*\|?[\s:\-|]+\|?\s*$')


# ---------------------------------------------------------------- markdown
def inline(s):
    s = H.escape(s, quote=False)
    spans = []

    def keep(m):
        spans.append('<code>' + m.group(1) + '</code>')
        return '\x00%d\x00' % (len(spans) - 1)

    s = re.sub(r'`([^`]+)`', keep, s)
    s = re.sub(r'\*\*([^*]+)\*\*', r'<strong>\1</strong>', s)
    s = re.sub(r'(?<![\w*])\*([^*\n]+)\*(?![\w*])', r'<em>\1</em>', s)
    s = re.sub(r'\[([^\]]+)\]\(([^)\s]+)\)', r'<a href="\2">\1</a>', s)
    for i, sp in enumerate(spans):
        s = s.replace('\x00%d\x00' % i, sp)
    return s


def render_markdown(text):
    """返回 (html, headings[(level, text, anchor)])。"""
    lines = text.splitlines()
    out, heads = [], []
    i, n = 0, len(lines)
    para = []
    list_open = None

    def flush_para():
        nonlocal para
        if para:
            out.append('<p>' + inline(' '.join(para)) + '</p>')
            para = []

    def close_list():
        nonlocal list_open
        if list_open:
            out.append('</%s>' % list_open)
            list_open = None

    while i < n:
        ln = lines[i]

        if FENCE.match(ln):
            flush_para(); close_list()
            lang = ln.strip()[3:].strip()
            buf = []
            i += 1
            while i < n and not FENCE.match(lines[i]):
                buf.append(lines[i]); i += 1
            i += 1
            cls = ' class="lang-%s"' % H.escape(lang) if lang else ''
            out.append('<pre><code%s>%s</code></pre>' % (cls, H.escape('\n'.join(buf))))
            continue

        m = HEAD.match(ln)
        if m:
            flush_para(); close_list()
            level = len(m.group(1))
            txt = m.group(2).strip()
            anchor = 'h-%d-%d' % (len(heads), level)
            heads.append((level, txt, anchor))
            out.append('<h%d id="%s">%s</h%d>' % (level, anchor, inline(txt), level))
            i += 1
            continue

        if re.match(r'^\s*(---+|\*\*\*+|___+)\s*$', ln):
            flush_para(); close_list()
            out.append('<hr>')
            i += 1
            continue

        # 表格：当前行以 | 开头且下一行是分隔行
        if ln.strip().startswith('|') and i + 1 < n and TABLE_SEP.match(lines[i + 1]):
            flush_para(); close_list()

            def cells(row):
                row = row.strip()
                if row.startswith('|'):
                    row = row[1:]
                if row.endswith('|'):
                    row = row[:-1]
                return [c.strip() for c in row.split('|')]

            head = cells(ln)
            i += 2
            body = []
            while i < n and lines[i].strip().startswith('|'):
                body.append(cells(lines[i])); i += 1
            t = ['<table><thead><tr>']
            t += ['<th>%s</th>' % inline(c) for c in head]
            t.append('</tr></thead><tbody>')
            for row in body:
                t.append('<tr>' + ''.join('<td>%s</td>' % inline(c) for c in row) + '</tr>')
            t.append('</tbody></table>')
            out.append(''.join(t))
            continue

        if ln.strip().startswith('>'):
            flush_para(); close_list()
            buf = []
            while i < n and lines[i].strip().startswith('>'):
                buf.append(lines[i].strip()[1:].strip()); i += 1
            out.append('<blockquote>%s</blockquote>' % inline(' '.join(buf)))
            continue

        m = CHECK.match(ln)
        if m:
            flush_para()
            if list_open != 'ul':
                close_list(); out.append('<ul class="tasks">'); list_open = 'ul'
            done = m.group(2).lower() == 'x'
            out.append('<li class="%s">%s</li>' % ('done' if done else 'open', inline(m.group(3))))
            i += 1
            continue

        m = UL.match(ln)
        if m:
            flush_para()
            if list_open != 'ul':
                close_list(); out.append('<ul>'); list_open = 'ul'
            out.append('<li>' + inline(m.group(2)) + '</li>')
            i += 1
            continue

        m = OL.match(ln)
        if m:
            flush_para()
            if list_open != 'ol':
                close_list(); out.append('<ol>'); list_open = 'ol'
            out.append('<li>' + inline(m.group(2)) + '</li>')
            i += 1
            continue

        if not ln.strip():
            flush_para(); close_list()
            i += 1
            continue

        if ln.startswith('    ') or ln.startswith('\t'):
            flush_para(); close_list()
            out.append('<pre><code>%s</code></pre>' % H.escape(ln.strip()))
            i += 1
            continue

        para.append(ln.strip())
        i += 1

    flush_para(); close_list()
    return '\n'.join(out), heads


def split_front(text):
    meta = {}
    if text.startswith('---'):
        parts = text.split('\n---', 1)
        if len(parts) == 2:
            for line in parts[0].splitlines()[1:]:
                if ':' in line:
                    k, v = line.split(':', 1)
                    meta[k.strip()] = v.strip().strip('[]')
            return meta, parts[1].lstrip('\n').lstrip('-').lstrip('\n')
    return meta, text


# ---------------------------------------------------------------- pages
def collect():
    pages = []
    for d in DOC_DIRS:
        base = os.path.join(ROOT, d)
        if not os.path.isdir(base):
            continue
        for dirpath, dirnames, filenames in os.walk(base):
            dirnames[:] = [x for x in dirnames if x not in kb.SKIP_DIRS]
            for fn in sorted(filenames):
                if not fn.lower().endswith(kb.EXTS):
                    continue
                full = os.path.join(dirpath, fn)
                with open(full, encoding='utf-8', errors='replace') as f:
                    raw = f.read()
                meta, body = split_front(raw)
                body = body.lstrip('\n')
                h1 = None
                lines = body.split('\n')
                if lines and re.match(r'^#\s+\S', lines[0]):
                    h1 = lines[0].strip().lstrip('#').strip()
                    body = '\n'.join(lines[1:]).lstrip('\n')
                html, heads = render_markdown(body)
                rel = os.path.relpath(full, ROOT).replace('\\', '/')
                pages.append({
                    'path': rel,
                    'group': d,
                    'name': os.path.splitext(fn)[0],
                    'title': meta.get('title') or h1 or (heads[0][1] if heads else os.path.splitext(fn)[0]),
                    'tags': meta.get('tags', ''),
                    'updated': meta.get('updated', ''),
                    'status': meta.get('status', ''),
                    'html': html,
                    'heads': heads,
                    'mtime': os.path.getmtime(full),
                })
    pages.sort(key=lambda p: (p['group'] != 'notes', p['group'], p['path']))
    return pages


def plain(md):
    """把 markdown 片段压成一行纯文本，给搜索摘要用。"""
    t = re.sub(r'```.*?```', ' ', md, flags=re.S)
    t = re.sub(r'(?m)^\s*#{1,6}\s+', '', t)
    t = re.sub(r'(?m)^\s*\|?[\s:\-|]+\|?\s*$', ' ', t)
    t = t.replace('|', ' ')
    t = re.sub(r'\*\*|__|`', '', t)
    t = re.sub(r'(?m)^\s*[-*+]\s+\[[ xX]\]\s*', '', t)
    t = re.sub(r'(?m)^\s*[-*+]\s+', '', t)
    t = re.sub(r'\[([^\]]*)\]\([^)]*\)', r'\1', t)
    return re.sub(r'\s+', ' ', t).strip()


def build_search(pages):
    idx = kb.build_index([os.path.join(ROOT, d) for d in DOC_DIRS if os.path.isdir(os.path.join(ROOT, d))])
    base = idx['root']
    by_path = {p['path']: p for p in pages}
    chunks = []
    for ch in idx['chunks']:
        path = ch['path'].replace('\\', '/')
        doc = by_path.get(path)
        anchor = ''
        if doc:
            for level, txt, aid in doc['heads']:
                if txt.strip() == (ch['heading'] or '').strip():
                    anchor = aid
                    break
        chunks.append({
            'p': path,
            'h': ch['heading'],
            'a': anchor,
            't': plain(ch['text'])[:400],
            'l': ch['len'],
            'f': ch['tf'],
        })
    return {'n': idx['n'], 'avgdl': idx['avgdl'], 'df': idx['df'], 'chunks': chunks}


TEMPLATE = r"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>团队知识库</title>
<style>
:root{color-scheme:light dark;--bg:#fff;--fg:#1f2328;--dim:#6b7280;--line:#e5e7eb;--hi:#2563eb;--code:#f6f8fa}
@media (prefers-color-scheme:dark){:root{--bg:#0d1117;--fg:#e6edf3;--dim:#8b949e;--line:#30363d;--hi:#58a6ff;--code:#161b22}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.75 system-ui,"Microsoft YaHei",sans-serif;display:grid;grid-template-columns:290px 1fr;grid-template-rows:auto 1fr;height:100vh}
header{grid-column:1/-1;display:flex;gap:14px;align-items:center;padding:10px 18px;border-bottom:1px solid var(--line);position:sticky;top:0;background:var(--bg);z-index:5}
header h1{font-size:15px;margin:0;font-weight:600;white-space:nowrap}
#q{flex:1;max-width:520px;padding:7px 11px;border:1px solid var(--line);border-radius:7px;background:transparent;color:inherit;font-size:14px;outline:none}
#q:focus{border-color:var(--hi)}
.meta{color:var(--dim);font-size:12.5px;white-space:nowrap}
nav{overflow:auto;border-right:1px solid var(--line);padding:14px 10px 40px}
nav h2{font-size:11.5px;letter-spacing:.08em;text-transform:uppercase;color:var(--dim);margin:16px 8px 6px;font-weight:600}
nav a{display:block;padding:5px 9px;border-radius:6px;color:inherit;text-decoration:none;font-size:13.5px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
nav a:hover{background:var(--code)}
nav a.on{background:var(--code);color:var(--hi);font-weight:600}
main{overflow:auto;padding:26px 34px 90px;scroll-behavior:smooth}
article{display:none;max-width:860px;margin:0 auto}
article.on{display:block}
article h1{font-size:26px;margin:0 0 6px}
article h2{font-size:19px;margin:30px 0 10px;padding-bottom:6px;border-bottom:1px solid var(--line)}
article h3{font-size:16px;margin:20px 0 8px}
article p{margin:9px 0}
article ul,article ol{padding-left:22px}
li{margin:4px 0}
li.tasks{list-style:none;margin-left:-22px;padding-left:24px;position:relative}
li.tasks:before{content:"☐";position:absolute;left:0;color:var(--dim)}
li.tasks.done:before{content:"☑";color:#2f9e44}
li.done{color:var(--dim);text-decoration:line-through}
code{background:var(--code);padding:1.5px 5px;border-radius:4px;font:13px/1.5 ui-monospace,Consolas,monospace}
pre{background:var(--code);padding:12px 14px;border-radius:8px;overflow:auto}
pre code{background:none;padding:0;font-size:12.5px}
table{border-collapse:collapse;margin:12px 0;font-size:14px;display:block;overflow:auto}
th,td{border:1px solid var(--line);padding:6px 11px;text-align:left}
th{background:var(--code)}
blockquote{margin:12px 0;padding:2px 14px;border-left:3px solid var(--line);color:var(--dim)}
hr{border:0;border-top:1px solid var(--line);margin:22px 0}
.fm{color:var(--dim);font-size:12.5px;margin:0 0 18px}
.tag{display:inline-block;border:1px solid var(--line);border-radius:20px;padding:0 8px;margin-right:5px;font-size:12px}
#hits{max-width:860px;margin:0 auto}
#hits .hit{border:1px solid var(--line);border-radius:8px;padding:11px 14px;margin:10px 0;cursor:pointer}
#hits .hit:hover{border-color:var(--hi)}
#hits .hit b{color:var(--hi);font-weight:600}
#hits .sn{color:var(--dim);font-size:13px;margin-top:4px}
#hits .none{color:var(--dim);padding:24px 0}
a{color:var(--hi)}
@media (max-width:760px){body{grid-template-columns:1fr}nav{display:none}}
</style>
</head>
<body>
<header>
  <h1>团队知识库</h1>
  <input id="q" placeholder="搜索笔记…（中文直接搜，比如“codex 内网 打包”）" autocomplete="off">
  <span class="meta" id="stat"></span>
</header>
<nav id="nav"></nav>
<main id="main"><div id="hits"></div><div id="docs"></div></main>
<script>
const DATA = __DATA__;
const PAGES = __PAGES__;

/* ---------- BM25（与 kb.py 的切词保持一致） ---------- */
function tokenize(t){
  t = t.toLowerCase();
  const out = t.match(/[a-z0-9_]+/g) || [];
  const runs = t.match(/[\u4e00-\u9fff]+/g) || [];
  for(const r of runs){
    if(r.length === 1) out.push(r);
    else for(let i=0;i<r.length-1;i++) out.push(r.slice(i,i+2));
  }
  return out;
}
function search(query,k){
  const toks = [...new Set(tokenize(query))];
  if(!toks.length) return [];
  const {n,avgdl,df,chunks} = DATA;
  const k1=1.2,b=0.75, idf={};
  for(const t of toks){
    const d = df[t]||0;
    idf[t] = Math.log(1 + (n-d+0.5)/(d+0.5));
  }
  const scored=[];
  for(const c of chunks){
    let s=0;
    for(const t of toks){
      const f = c.f[t]||0;
      if(f) s += idf[t]*(f*(k1+1))/(f + k1*(1-b+b*c.l/avgdl));
    }
    if(s>0) scored.push([s,c]);
  }
  scored.sort((x,y)=>y[0]-x[0]);
  return scored.slice(0,k);
}

/* ---------- 渲染 ---------- */
const docs = document.getElementById('docs');
const nav = document.getElementById('nav');
const hits = document.getElementById('hits');
let current = null;

const groups = {};
for(const p of PAGES){
  const g = p.group === 'journal' ? 'journal（每日）' : p.path.split('/')[1] || 'notes';
  (groups[g] = groups[g] || []).push(p);
}
let html = '';
for(const g of Object.keys(groups)){
  html += '<h2>' + g + '</h2>';
  for(const p of groups[g]){
    html += '<a data-i="' + PAGES.indexOf(p) + '" href="#" title="' + p.path + '">' + p.title + '</a>';
  }
}
nav.innerHTML = html;

docs.innerHTML = PAGES.map((p,i)=>'<article id="doc-'+i+'">'+
  '<h1>'+p.title+'</h1>'+
  (p.tags||p.updated?'<p class="fm">'+(p.tags?('<span class="tag">'+(p.status||'note')+'</span>'+p.tags.split(',').map(t=>'<span class="tag">'+t.trim()+'</span>').join('')):'')+(p.updated?' · 更新 '+p.updated:'')+'</p>':'')+
  p.html+'</article>').join('');

function open(i, anchor){
  if(current!==null){ document.getElementById('doc-'+current).classList.remove('on'); }
  current = i;
  const el = document.getElementById('doc-'+i);
  el.classList.add('on');
  document.querySelectorAll('nav a').forEach(a=>a.classList.toggle('on', +a.dataset.i === i));
  hits.style.display='none';
  document.getElementById('docs').style.display='block';
  if(anchor){ const h=document.getElementById(anchor); if(h) h.scrollIntoView({block:'start'}); }
  else document.getElementById('main').scrollTop = 0;
  try{ history.replaceState(null,'','#'+PAGES[i].path); }catch(e){}
}
nav.addEventListener('click', e=>{
  const a = e.target.closest('a');
  if(!a) return;
  e.preventDefault();
  open(+a.dataset.i, null);
  document.getElementById('q').value='';
});

function snip(text, query){
  const toks = tokenize(query).sort((a,b)=>b.length-a.length);
  const low = text.toLowerCase();
  let pos = -1, tok='';
  for(const t of toks){ const p=low.indexOf(t); if(p>=0){ pos=p; tok=t; break; } }
  if(pos<0) pos=0;
  const a = Math.max(0,pos-70);
  let frag = text.slice(a, a+260).replace(/\s+/g,' ');
  if(tok){ frag = frag.replace(new RegExp(tok.replace(/[.*+?^${}()|[\]\\]/g,'\\$&'),'gi'), m=>'<b>'+m+'</b>'); }
  return (a>0?'…':'') + frag + '…';
}

document.getElementById('q').addEventListener('input', e=>{
  const q = e.target.value.trim();
  if(!q){
    hits.style.display='none'; docs.style.display='block';
    if(current!==null) open(current,null);
    return;
  }
  const res = search(q, 12);
  docs.style.display='none';
  hits.style.display='block';
  if(!res.length){ hits.innerHTML = '<div class="none">没有命中，换个说法试试。</div>'; return; }
  hits.innerHTML = res.map(([score,c],r)=>{
    const doc = PAGES.findIndex(p=>p.path===c.p);
    return '<div class="hit" data-doc="'+doc+'" data-a="'+(c.a||'')+'">'+
      '<div><b>'+c.p.replace('notes/','')+'</b>'+(c.h?(' › '+c.h):'')+'</div>'+
      '<div class="sn">'+snip(c.t,q)+'</div></div>';
  }).join('');
});
hits.addEventListener('click', e=>{
  const el = e.target.closest('.hit');
  if(!el) return;
  open(+el.dataset.doc, el.dataset.a || null);
  document.getElementById('q').value='';
  hits.innerHTML='';
});

document.getElementById('stat').textContent = PAGES.length + ' 篇 · ' + DATA.n + ' 块 · 索引 ' + DATA.built;
const rawHash = decodeURIComponent(location.hash.slice(1));
const hashQuery = rawHash.startsWith('q=') ? rawHash.slice(2) : '';
const fromHash = hashQuery ? '' : rawHash;
const start = PAGES.findIndex(p=>p.path===fromHash);
open(start>=0?start:0, null);
const qp = hashQuery || new URLSearchParams(location.search).get('q');
if(qp){ const el = document.getElementById('q'); el.value = qp; el.dispatchEvent(new Event('input')); }
if(new URLSearchParams(location.search).get('embedded') === '1'){
  document.querySelector('header').style.display = 'none';
  document.body.style.gridTemplateRows = '1fr';
}
</script>
</body>
</html>
"""


def build_site():
    pages = collect()
    if not pages:
        raise SystemExit('notes/ 和 journal/ 里没有找到笔记')
    data = build_search(pages)
    data['built'] = datetime.datetime.now().strftime('%Y-%m-%d %H:%M')

    lite = [{'path': p['path'], 'group': p['group'], 'title': p['title'],
             'tags': p['tags'], 'updated': p['updated'], 'status': p['status'],
             'html': p['html']} for p in pages]

    page = (TEMPLATE
            .replace('__DATA__', json.dumps(data, ensure_ascii=False).replace('</', '<\\/'))
            .replace('__PAGES__', json.dumps(lite, ensure_ascii=False).replace('</', '<\\/')))

    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, 'w', encoding='utf-8', newline='\n') as f:
        f.write(page)
    return OUT, pages, len(data['chunks'])


def serve(port, open_browser):
    import http.server
    import socket
    import functools
    import threading
    import webbrowser

    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=ROOT)
    handler.log_message = lambda *a, **k: None
    httpd = http.server.ThreadingHTTPServer(('0.0.0.0', port), handler)
    ip = '127.0.0.1'
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(('8.8.8.8', 80))
        ip = s.getsockname()[0]
        s.close()
    except OSError:
        pass
    url = 'http://%s:%d/.kb/site.html' % (ip, port)
    print('本地:   http://127.0.0.1:%d/.kb/site.html' % port)
    print('局域网: %s' % url)
    print('Ctrl-C 停止')
    if open_browser:
        threading.Timer(0.6, lambda: webbrowser.open('http://127.0.0.1:%d/.kb/site.html' % port)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print('\n已停止')


def main():
    ap = argparse.ArgumentParser(description='把知识库渲染成单文件网页')
    ap.add_argument('--open', action='store_true', help='生成后用浏览器打开')
    ap.add_argument('--serve', action='store_true', help='生成后起本地 http 服务（可给同网段的人看）')
    ap.add_argument('--no-open', action='store_true', help='配合 --serve：只起服务，不自动开浏览器')
    ap.add_argument('--port', type=int, default=8765)
    a = ap.parse_args()

    out, pages, nchunks = build_site()
    size = os.path.getsize(out) / 1024
    print('已生成: %s' % out)
    print('%d 篇 / %d 个检索块 / %.0f KB' % (len(pages), nchunks, size))
    for p in pages:
        print('  - %s' % p['path'])

    if a.serve:
        serve(a.port, True)
    elif a.open:
        try:
            os.startfile(out)      # noqa: S606
        except Exception:          # noqa: BLE001
            pass


if __name__ == '__main__':
    main()
