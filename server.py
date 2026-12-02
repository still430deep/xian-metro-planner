"""Python standard-library web server for Xi'an metro route planning."""
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from html import escape
from datetime import datetime
from threading import Lock
import json, heapq, os

ROOT = Path(__file__).resolve().parent
DATA = json.loads((ROOT / "data" / "network.json").read_text(encoding="utf-8"))
LINES = DATA["lines"]
EDGES = []
for line, info in LINES.items():
    names = info["stations"]
    n = len(names) if info.get("loop") else len(names) - 1
    pairs = list(zip(names, names[1:]))
    if info.get("loop"): pairs.append((names[-1], names[0]))
    for a, b in pairs:
        EDGES.append({"from": a, "to": b, "line": line, "distance_km": info["km"] / n,
                      "minutes": info["minutes"] / n, "estimated": True})
STATIONS = sorted({s for x in LINES.values() for s in x["stations"]})
GUESTBOOK_PATH = Path(os.environ.get("GUESTBOOK_PATH", ROOT / "data" / "guestbook.json"))
GUESTBOOK_LOCK = Lock()
GRAPH = {}
for e in EDGES:
    GRAPH.setdefault(e["from"], []).append((e["to"], e))
    GRAPH.setdefault(e["to"], []).append((e["from"], e))

def fare(km, only_eight):
    if only_eight: return 6
    for bound, price in ((6,2),(10,3),(14,4),(20,5),(26,6)):
        if km <= bound: return price
    return 6 + int((km - 26 + 7.999) // 8)

def find_plan(start, end, mode, label):
    serial = 0
    todo = [(0, serial, start, None, [])]
    best = {(start, None): 0}
    while todo:
        score, _, node, prev_line, path = heapq.heappop(todo)
        if node == end:
            kms = sum(e["distance_km"] for e in path)
            lines = [e["line"] for e in path]
            transfers = sum(a != b for a,b in zip(lines,lines[1:]))
            mins = sum(e["minutes"] for e in path) + 4 * transfers
            seq = [start]
            for e in path: seq.append(e["to"] if e["from"] == seq[-1] else e["from"])
            return {"label":label,"stations":seq,"lines":lines,"km":round(kms,1),"minutes":round(mins),"transfers":transfers,"fare":fare(kms, bool(lines) and all(x=="8号线" for x in lines))}
        for other,e in GRAPH.get(node,[]):
            cost = (int(prev_line is not None and prev_line != e["line"]) if mode=="transfers" else e[mode])
            new = score + cost
            state=(other,e["line"])
            if new < best.get(state,float("inf")):
                best[state]=new; serial+=1
                heapq.heappush(todo,(new,serial,other,e["line"],path+[e]))
    return None

def render_results(start,end,selected):
    if not start or not end: return ""
    labels={"fewest_transfers":("transfers","少换乘"),"fastest_time":("minutes","时间较快"),"shortest_distance":("distance_km","距离较短")}
    plans=[]
    for key,(mode,label) in labels.items():
        if selected and key not in selected: continue
        p=find_plan(start,end,mode,label)
        if p and all(tuple(p["stations"])!=tuple(x["stations"]) for x in plans): plans.append(p)
    cards=[]
    for i,p in enumerate(plans):
        lines="".join(f'<span class="line-tag">{escape(x)}</span>' for x in dict.fromkeys(p["lines"]))
        cards.append(f'<article class="plan {"plan-featured" if i==0 else ""}"><div class="plan-head"><div><span class="plan-kicker">{"推荐方案" if i==0 else "备选方案"}</span><strong>{p["label"]}</strong></div><span class="duration">{p["minutes"]}<small>分钟</small></span></div><div class="plan-stats"><span><b>{p["km"]}</b> 公里</span><span><b>{p["transfers"]}</b> 次换乘</span><span class="fare"><b>约 {p["fare"]}</b> 元</span></div><div class="line-tags">{lines}</div>{render_route_display(p)}<div class="itinerary"><details><summary>查看文字站序</summary><div class="station-list">{"<i>›</i>".join(escape(x) for x in p["stations"])}</div></details></div></article>')
    body="".join(cards) if cards else '<div class="empty-state"><span>⌕</span><strong>未找到可用路线</strong><p>请检查站名后重试。</p></div>'
    return f'<section class="results-section" id="results"><div class="results-heading"><div><p class="eyebrow">ROUTE OPTIONS</p><h2>为你找到的方案</h2></div><span>{len(plans)} 个方案</span></div><p class="query-summary">{escape(start)} → {escape(end)}</p><div class="plans">{body}</div><p class="estimate-note">用时、区间里程为估算值；票价按当前票制计算，乘车信息请以现场为准。</p></section>'

LINE_COLORS = {"1号线":"#1873a8","2号线":"#d84a4e","3号线":"#c04488","4号线":"#139d8a","5号线":"#93ad29","6号线":"#665a98","7号线":"#dbb629","8号线":"#ddb31e","9号线":"#ee9825","10号线":"#188e59","14号线":"#05a4bf","15号线":"#ca678a","16号线":"#e47751","西户线":"#89507d"}

def render_route_display(plan, full_line=False):
    stations, lines = plan["stations"], plan["lines"]
    if not stations:
        return ""
    next_station = stations[1] if len(stations) > 1 else stations[0]
    first_line = lines[0] if lines else ""
    nodes = []
    for index, station in enumerate(stations):
        if index == 0:
            role, node_class = "起点", "route-stop-origin"
        elif index == len(stations) - 1:
            role, node_class = "终点", "route-stop-terminal"
        elif index < len(lines) and lines[index - 1] != lines[index]:
            role, node_class = "换乘", "route-stop-transfer"
        else:
            role, node_class = "途经", ""
        color = LINE_COLORS.get(lines[min(index, len(lines)-1)], "#a23d69") if lines else "#a23d69"
        nodes.append(f'<li class="route-stop {node_class}" style="--stop-color:{color}"><span class="route-dot"></span><b>{escape(station)}</b><small>{role}</small></li>')
    track = "".join(nodes)
    line_names = " · ".join(dict.fromkeys(lines))
    heading = "全线站点导览" if full_line else "行程导乘预览"
    next_label = "后续站点" if full_line else "下一站（规划）"
    note = "线路站序示意；实际行车方向请以车站指引为准" if full_line else "站点顺序与换乘提示 · 这是路线预览，不代表列车实时位置"
    return (f'<section class="route-display {"full-line-display" if full_line else ""}" aria-label="站点导览"><div class="display-heading"><span>{heading} <small>ROUTE DISPLAY</small></span><span>{len(stations)}站 · {escape(line_names)}</span></div>'
            f'<div class="display-callouts"><div><small>起点站</small><b>{escape(stations[0])}</b></div><div class="display-next"><small>{next_label}</small><b>{escape(next_station)}</b><span>{escape(first_line)}</span></div><div><small>终点站</small><b>{escape(stations[-1])}</b></div></div>'
            f'<div class="route-track-scroll"><ol class="route-track">{track}</ol></div><p class="display-note">{note}</p></section>')

def render_lines():
    out=[]
    for i,(line,info) in enumerate(LINES.items(),1):
        sym="户" if line=="西户线" else line.replace("号线","")
        stops="".join(f'<span>{escape(s)}</span>' for s in info["stations"])
        out.append(f'<details class="line-item"><summary><span class="line-symbol line-{i}">{sym}</span><b>{line}</b><small>{len(info["stations"])} 站</small><i>＋</i></summary><div class="line-stops">{stops}</div></details>')
    return "".join(out)

def render_line_guides():
    out = []
    for index, (line, info) in enumerate(LINES.items(), 1):
        stations = info["stations"]
        line_path = [line] * max(0, len(stations) - 1)
        symbol = "户" if line == "西户线" else line.replace("号线", "")
        loop = " · 环线" if info.get("loop") else ""
        out.append(f'<details class="guide-line"><summary><span class="line-symbol line-{index}">{escape(symbol)}</span><b>{escape(line)}</b><small>{len(stations)}站{loop}</small><i>展开站序＋</i></summary>{render_route_display({"stations": stations, "lines": line_path}, full_line=True)}</details>')
    return "".join(out)

def load_messages():
    try:
        with GUESTBOOK_LOCK:
            rows = json.loads(GUESTBOOK_PATH.read_text(encoding="utf-8"))
        return rows if isinstance(rows, list) else []
    except (OSError, json.JSONDecodeError):
        return []

def save_message(name, message):
    GUESTBOOK_PATH.parent.mkdir(parents=True, exist_ok=True)
    with GUESTBOOK_LOCK:
        try:
            rows = json.loads(GUESTBOOK_PATH.read_text(encoding="utf-8"))
            if not isinstance(rows, list): rows = []
        except (OSError, json.JSONDecodeError):
            rows = []
        rows.insert(0, {"name": name, "message": message,
                        "created_at": datetime.now().strftime("%Y-%m-%d %H:%M")})
        GUESTBOOK_PATH.write_text(json.dumps(rows[:100], ensure_ascii=False, indent=2), encoding="utf-8")

def render_guestbook(query=""):
    rows = load_messages()
    if query:
        needle = query.casefold()
        rows = [row for row in rows if needle in str(row.get("name", "")).casefold() or needle in str(row.get("message", "")).casefold()]
    if rows:
        cards = "".join(
            f'<article class="message-card note-paper note-{("yellow", "pink", "blue", "green", "lilac")[i % 5]}"><span class="note-pin"></span><div class="message-meta"><b>{escape(str(row.get("name", "乘客")))}</b><time>{escape(str(row.get("created_at", "")))}</time></div><p>{escape(str(row.get("message", "")))}</p></article>'
            for i, row in enumerate(rows)
        )
    else:
        cards = '<div class="message-empty"><span>✳</span><p>暂时没有匹配的留言，来贴上第一张便签吧。</p></div>'
    return cards

class Handler(SimpleHTTPRequestHandler):
    def __init__(self,*args,**kwargs): super().__init__(*args,directory=str(ROOT),**kwargs)
    def do_GET(self):
        if self.path.startswith('/static/'):
            return super().do_GET()
        query = parse_qs(urlsplit(self.path).query).get('q', [''])[0].strip()[:80]
        self.page("", "", [], query=query)
    def do_POST(self):
        n = min(int(self.headers.get('Content-Length', '0')), 20000)
        form = parse_qs(self.rfile.read(n).decode('utf-8', errors='replace'))
        if urlsplit(self.path).path == '/message':
            name = form.get('name', [''])[0].strip()[:24] or '西安乘客'
            message = form.get('message', [''])[0].strip()[:500]
            honeypot = form.get('website', [''])[0].strip()
            if message and not honeypot:
                save_message(name, message)
                status = 'success'
            else:
                status = 'invalid'
            self.page('', '', [], status)
            return
        self.page(form.get('start',[''])[0].strip(),form.get('end',[''])[0].strip(),form.get('preferences',[]))
    def page(self,start,end,selected,status='',query=''):
        html=(ROOT/'index.html').read_text(encoding='utf-8')
        html=html.replace('{{START}}',escape(start,quote=True)).replace('{{END}}',escape(end,quote=True))
        html=html.replace('{{STATIONS}}',''.join(f'<option value="{escape(s,quote=True)}"></option>' for s in STATIONS))
        html=html.replace('{{CHECK_TRANSFERS}}','checked' if not selected or 'fewest_transfers' in selected else '')
        html=html.replace('{{CHECK_TIME}}','checked' if not selected or 'fastest_time' in selected else '')
        html=html.replace('{{CHECK_DISTANCE}}','checked' if not selected or 'shortest_distance' in selected else '')
        message_status = ('<p class="form-status success" role="status">感谢建议，留言已发布。</p>' if status == 'success' else '<p class="form-status error" role="status">请填写建议内容后再提交。</p>' if status == 'invalid' else '')
        html=html.replace('{{RESULTS}}',render_results(start,end,selected)).replace('{{LINES}}',render_lines())
        html=html.replace('{{GUESTBOOK}}',render_guestbook(query)).replace('{{MESSAGE_STATUS}}',message_status)
        html=html.replace('{{GUESTBOOK_QUERY}}',escape(query,quote=True)).replace('{{MESSAGE_COUNT}}',str(len(load_messages())))
        html=html.replace('{{LINE_GUIDES}}',render_line_guides())
        body=html.encode('utf-8');self.send_response(200);self.send_header('Content-Type','text/html; charset=utf-8');self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body)
    def log_message(self,format,*args): pass

if __name__=='__main__':
    port = int(os.environ.get('PORT', '8000'))
    print(f'Listening on port {port}', flush=True)
    ThreadingHTTPServer(('0.0.0.0',port),Handler).serve_forever()

