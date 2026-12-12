"""Python standard-library web server for Xi'an metro route planning."""
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from html import escape
from datetime import datetime
from threading import Lock
import json, heapq, os, zipfile, base64, io

ROOT = Path(__file__).resolve().parent
DATA = json.loads((ROOT / "data" / "network.json").read_text(encoding="utf-8"))
STATION_LOGO_ARCHIVES = (
    ROOT / "data" / "station-logos.zip.b64",
    ROOT / "data" / "station-logos-extra.zip.b64",
)
for logo_archive_path in STATION_LOGO_ARCHIVES:
    if logo_archive_path.is_file():
        packed_icons = base64.b64decode(logo_archive_path.read_bytes())
        with zipfile.ZipFile(io.BytesIO(packed_icons)) as archive:
            archive.extractall(ROOT / "static" / "station-logos")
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
TIMETABLES = json.loads((ROOT / "data" / "timetables.json").read_text(encoding="utf-8"))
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

STATION_LOGO_INDEX = {}
for _line in ("1号线", "2号线", "3号线", "4号线", "5号线", "6号线", "8号线",
              "9号线", "10号线", "14号线", "15号线", "16号线", "西户线"):
    _logo_order = list(LINES[_line]["stations"])
    if _line == "3号线":
        _logo_order.reverse()
    STATION_LOGO_INDEX.update({(_line, name): i + 1 for i, name in enumerate(_logo_order)})

def render_station_logo(line, station):
    icon_index = STATION_LOGO_INDEX.get((line, station))
    if icon_index is None:
        return ""
    folder = line[:-2] if line.endswith("号线") else "xihu"
    src = f"/static/station-logos/{folder}/{icon_index:02d}.png"
    return f'<span class="station-logo-stamp" aria-hidden="true"><img src="{src}" alt=""></span>'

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
        station_line = lines[min(index, len(lines)-1)] if lines else ""
        color = LINE_COLORS.get(station_line, "#a23d69")
        logo = render_station_logo(station_line, station)
        nodes.append(f'<li class="route-stop {node_class}{" has-station-logo" if logo else ""}" style="--stop-color:{color}"><span class="route-dot"></span>{logo}<b>{escape(station)}</b><small>{role}</small></li>')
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
        stops="".join(f'<span class="line-stop">{render_station_logo(line, s)}<small>{escape(s)}</small></span>' for s in info["stations"])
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

def render_home():
    return f'''
    <section class="hero-wordmark-stage" aria-label="行西标志">
      <div class="wordmark-cloud cloud-left"></div><div class="wordmark-cloud cloud-right"></div>
      <div class="hero-wordmark"><span class="hero-xing">行</span><span class="hero-xi">西</span><i class="brush-sweep"></i></div>
      <span class="wordmark-caption">XI'AN METRO · ROUTE GUIDE</span>
    </section>
    <section class="home-hero">
      <div class="home-copy"><p class="eyebrow">A LITTLE MORE THAN A ROUTE</p><p class="home-index">XI'AN · METRO GUIDE</p>
        <h1>下一站，<br><em>是长安的日常。</em></h1><p class="home-lead">从一张线路图开始，让每一次穿行古城的路，都变得清楚、轻松，也更有温度。</p>
        <a class="home-cta" href="/planner">开始规划旅程 <span>↗</span></a><p class="home-scroll"><i></i>向下滚动，认识西安地铁</p></div>
      <div class="home-art" aria-label="西安地铁线路的装饰示意图"><div class="art-caption"><span>XI'AN METRO</span><span>TRAVEL, WITH EASE</span></div>
        <div class="art-orbit orbit-one"></div><div class="art-orbit orbit-two"></div><div class="art-station station-one">钟楼</div><div class="art-station station-two">小寨</div><div class="art-station station-three">西安北站</div><div class="art-station station-four">纺织城</div>
        <div class="art-line art-line-a"></div><div class="art-line art-line-b"></div><div class="art-line art-line-c"></div><span class="art-number">长安<br><b>{len(LINES)}</b><small>LINES</small></span><span class="art-stamp">把方向交给行西<br>把风景留给自己</span></div>
      <div class="home-metric"><span>{len(LINES)}</span><small>条线路 · 含西户线</small><i></i><span>{len(STATIONS)}</span><small>座车站</small></div>
    </section>
    <section class="story-intro"><p class="eyebrow">WHY 行西</p><h2>出发之前，<em>心里有数。</em></h2><p>不止告诉你从哪站到哪站。行西把线路、站序和行程方案清楚地放在一起，让陌生的城市交通也能一眼看懂。</p></section>
    <section class="story-feature feature-route"><div class="feature-visual route-visual"><span class="visual-kicker">01 · PLAN</span><div class="visual-route"><span>出发</span><i></i><b>钟楼</b><i></i><b>小寨</b><i></i><span>抵达</span></div><div class="visual-choice"><b>少换乘</b><span>时间较快</span><span>距离较短</span></div><div class="visual-glow"></div></div><div class="feature-copy"><p class="eyebrow">FIND YOUR WAY</p><h2>每种偏好，<br><em>都有合适的路线。</em></h2><p>输入起点与终点，同时比较少换乘、时间较快、距离较短等方案。路线怎么选，由你决定。</p><a href="/planner" class="text-link">探索路线查询 <span>→</span></a></div></section>
    <section class="story-feature feature-stations"><div class="feature-copy"><p class="eyebrow">ONE STOP AT A TIME</p><h2>把站序摊开，<br><em>旅程就有了方向。</em></h2><p>沿着线路逐站前行，换乘位置、起点终点都清晰呈现。像车厢里的导乘屏一样，一站一站陪你走。</p><a href="/station-guide" class="text-link">查看逐站导览 <span>→</span></a></div><div class="feature-visual station-visual"><div class="mini-screen"><header><b>站序导览</b><span>LINE 4</span></header><div class="mini-stops"><span>西安北站</span><i></i><span>行政中心</span><i></i><strong>钟楼</strong><i></i><span>大雁塔</span><i></i><span>航天新城</span></div><footer><span>本次行程</span><b>途经 · 大雁塔</b></footer></div><span class="station-sticker">每站都有<br>小小惊喜</span></div></section>
    <section class="story-feature feature-network"><div class="feature-visual network-visual"><p>THE CITY, CONNECTED</p><div class="network-orb orb-a"></div><div class="network-orb orb-b"></div><div class="network-orb orb-c"></div><div class="network-web web-a"></div><div class="network-web web-b"></div><div class="network-web web-c"></div><span class="network-label">西安 · 地铁线网</span></div><div class="feature-copy"><p class="eyebrow">A CITY IN LAYERS</p><h2>一座城的脉络，<br><em>慢慢展开。</em></h2><p>浏览西安地铁线路与沿线车站，换乘关系清晰可见。出行信息不再藏在复杂的图里。</p><a href="/lines" class="text-link">浏览线路网络 <span>→</span></a></div></section>
    <section class="story-values"><div><span>01</span><b>清晰易读</b><p>少一点拥挤，多一点明白。</p></div><div><span>02</span><b>选择自由</b><p>适合你的，才是好路线。</p></div><div><span>03</span><b>一起完善</b><p>每一条建议，都让网站更好。</p></div></section>
    <section class="home-ending"><p class="eyebrow">YOUR NEXT STOP</p><h2>准备好出发了吗？</h2><p>从你熟悉的站点开始，认识一座更从容的西安。</p><a class="home-cta" href="/planner">开始规划旅程 <span>↗</span></a><a class="ending-note" href="/guestbook">也可以先来留言墙坐坐　↗</a></section>
    '''

def render_planner(start, end, selected):
    return f'''<section class="tool-page page-planner"><div class="page-intro"><p class="eyebrow">PLAN A JOURNEY · 01</p><h1>规划一段<em>从容旅程。</em></h1><p>选择起点和终点，按你的偏好比较路线。</p></div><section class="search-card"><div class="section-heading"><div><span class="step-no">01</span><div><p class="eyebrow">YOUR JOURNEY</p><h2>从哪里出发？</h2></div></div><span class="badge">西安线网</span></div><form method="post" action="/planner"><div class="station-stack"><label class="station-field"><span class="field-dot start-dot"></span><span class="field-label">出发</span><input name="start" list="stationList" placeholder="输入出发车站" autocomplete="off" required value="{escape(start, quote=True)}"></label><div class="route-connector"><span></span></div><label class="station-field"><span class="field-dot end-dot"></span><span class="field-label">到达</span><input name="end" list="stationList" placeholder="输入到达车站" autocomplete="off" required value="{escape(end, quote=True)}"></label></div><datalist id="stationList">{''.join(f'<option value="{escape(s, quote=True)}"></option>' for s in STATIONS)}</datalist><fieldset class="preference"><legend>按你的偏好推荐</legend><label><input type="checkbox" name="preferences" value="fewest_transfers" {'checked' if not selected or 'fewest_transfers' in selected else ''}><span><b>⇄</b> 少换乘</span></label><label><input type="checkbox" name="preferences" value="fastest_time" {'checked' if not selected or 'fastest_time' in selected else ''}><span><b>◷</b> 时间较快</span></label><label><input type="checkbox" name="preferences" value="shortest_distance" {'checked' if not selected or 'shortest_distance' in selected else ''}><span><b>⌁</b> 距离较短</span></label></fieldset><button class="primary-button">搜索路线 <span>→</span></button></form><div class="search-foot"><span>{len(LINES)}条线路可查</span><span>含西户线</span><span>多方案比较</span></div></section>{render_results(start, end, selected)}</section>'''

def render_network_page():
    return f'''<section class="tool-page page-network"><div class="page-intro"><p class="eyebrow">XI'AN NETWORK · 02</p><h1>认识西安<em>地铁线网。</em></h1><p>打开任意线路，看看它经过哪些站点。</p></div><section class="network-card feature-panel"><div class="section-heading"><div><span class="step-no">02</span><div><p class="eyebrow">{len(LINES)} LINES · INCLUDING XI-HU</p><h2>线路网络</h2></div></div><span class="badge">{len(LINES)}条线路</span></div><p class="network-copy">换乘站会出现在多条线路中；线路和站点顺序仅作出行参考。</p><div class="line-grid">{render_lines()}</div></section></section>'''

def render_station_page():
    return f'''<section class="tool-page page-stations"><div class="page-intro"><p class="eyebrow">STATION BY STATION · 03</p><h1>每一站，<em>都看得清。</em></h1><p>像车厢导乘屏一样，沿着线路查看站序。</p></div><section class="station-guides-card feature-panel"><div class="section-heading"><div><span class="step-no">03</span><div><p class="eyebrow">STATION SEQUENCE</p><h2>逐站导览</h2></div></div><span class="badge">含换乘站提示</span></div><p class="network-copy">展开线路卡片，按顺序预览从首站到末站的每一站。</p><div class="guide-lines">{render_line_guides()}</div></section></section>'''

def render_guestbook_page(query, status):
    feedback = ('<p class="form-status success visible-status" role="status">感谢建议，留言已发布。</p>' if status == 'success' else '<p class="form-status error visible-status" role="status">请填写建议内容后再提交。</p>' if status == 'invalid' else '')
    return f'''<section class="tool-page page-guestbook"><div class="page-intro"><p class="eyebrow">PASSENGER VOICES · 04</p><h1>把建议，<em>贴在这里。</em></h1><p>每一张便签，都是让这份出行指南继续变好的小小灵感。</p></div><section class="guestbook-card feature-panel"><div class="wall-header"><div class="section-heading"><div><span class="step-no">04</span><div><p class="eyebrow">A WALL OF IDEAS</p><h2>乘客留言墙</h2></div></div><span class="badge">{len(load_messages())} 张便签</span></div><p class="network-copy">留言会公开展示，请不要填写个人隐私。</p>{feedback}</div><div class="message-wall"><div class="wall-toolbar"><form class="wall-search" method="get" action="/guestbook"><span>⌕</span><input type="search" name="q" value="{escape(query, quote=True)}" placeholder="搜索留言…"><button type="submit">搜索</button></form><a class="wall-tool" href="#latest-note" aria-label="定位到最新留言">◎<small>最新</small></a><details class="compose-details" id="compose"><summary aria-label="添加便签">＋</summary><form class="guestbook-form" method="post" action="/message"><h3>贴一张新便签</h3><label>怎么称呼你<input name="name" maxlength="24" placeholder="昵称（选填）" autocomplete="nickname"></label><label>你的建议<textarea name="message" maxlength="500" rows="4" required placeholder="写下你想改进的地方…"></textarea></label><label class="guestbook-trap" aria-hidden="true">Website<input name="website" tabindex="-1" autocomplete="off"></label><div class="guestbook-actions"><span>最多500字 · 留言会公开显示，请勿填写隐私信息</span><button class="primary-button" type="submit">贴上留言 <span>→</span></button></div></form></details><span class="wall-count">{len(load_messages())}</span></div><input class="zoom-choice" type="radio" name="wall-zoom" id="zoom-75"><input class="zoom-choice" type="radio" name="wall-zoom" id="zoom-100" checked><input class="zoom-choice" type="radio" name="wall-zoom" id="zoom-125"><div class="wall-canvas"><div class="message-list" id="latest-note">{render_guestbook(query)}</div></div><div class="zoom-control" aria-label="便签墙缩放"><label for="zoom-75" title="缩小">−</label><label for="zoom-100" title="恢复默认大小">100%</label><label for="zoom-125" title="放大">＋</label></div><div class="wall-status"><span>留言都会公开显示</span><span>点按 ＋ 添加便签</span><span>共 {len(load_messages())} 条</span></div></div></section></section>'''


def render_timetable_page(line_query='1', station_query=''):
    selected = next((item for item in TIMETABLES if str(item['line']) == str(line_query)), TIMETABLES[0])
    station_query = station_query.strip()[:40]
    matching = [row for row in selected['stations'] if station_query.casefold() in row['station'].casefold()] if station_query else selected['stations']
    line_choices = ''.join(f'<option value="{item["line"]}" {"selected" if item is selected else ""}>{item["line"]}号线{"（环线）" if item["line"] == 8 else ""}</option>' for item in TIMETABLES)
    direction_a, direction_b = selected['directions']
    headings = ['内环 · 首班', '内环 · 末班', '外环 · 首班', '外环 · 末班'] if selected['line'] == 8 else [f'首班 · 往{direction_a}', f'首班 · 往{direction_b}', f'末班 · 往{direction_a}', f'末班 · 往{direction_b}']
    if selected['line'] == 5:
        headings.append('末班 · 往阿房宫南')
    if matching:
        header_html = ''.join(f'<th scope="col">{escape(heading)}</th>' for heading in headings)
        rows_html = ''.join('<tr><th scope="row">' + escape(row['station']) + '</th>' + ''.join(f'<td>{escape(value)}</td>' for value in row['times']) + ('<td class="time-empty">—</td>' if selected['line'] == 5 and len(row['times']) == 4 else '') + '</tr>' for row in matching)
        result = f'<div class="timetable-table-wrap"><table class="timetable-table"><thead><tr><th scope="col">车站</th>{header_html}</tr></thead><tbody>{rows_html}</tbody></table></div>'
    else:
        result = '<div class="timetable-empty">没有找到这个站名，请检查输入或换个关键词再试。</div>'
    count_label = f'找到 {len(matching)} 个站点' if station_query else f'全线 {len(matching)} 个站点'
    chips = ''.join(f'<a class="{"selected" if item is selected else ""}" style="--line-accent:{item["color"]}" href="/timetable?line={item["line"]}">{item["line"]}</a>' for item in TIMETABLES)
    return f'''<section class="tool-page page-timetable"><div class="page-intro"><p class="eyebrow">首末班车 · 出行时刻</p><h1>掌握首末班，<em>从容出发。</em></h1><p>按线路与站名查询各站首班车、末班车方向和时间。</p></div><section class="feature-panel timetable-panel"><div class="section-heading"><div><span class="step-no">05</span><div><p class="eyebrow">时刻查询</p><h2>首末班车查询</h2></div></div><span class="badge" style="--line-accent:{selected["color"]}">{selected["line"]}号线 · {len(selected["stations"])}站</span></div><form class="timetable-search" method="get" action="/timetable"><label><span>选择线路</span><select name="line">{line_choices}</select></label><label class="timetable-station-search"><span>搜索站名</span><input name="q" value="{escape(station_query, quote=True)}" placeholder="输入车站名称，例如：钟楼" autocomplete="off"></label><button class="primary-button" type="submit">查询时间 <span>→</span></button></form><div class="timetable-line-chips" aria-label="线路快捷选择">{chips}</div><div class="timetable-result-heading"><div><p class="eyebrow">各站发车时刻</p><h3>{escape(count_label)}</h3></div><span>时刻表生效日期：{escape(selected["date"])}</span></div>{result}<p class="timetable-note">时刻依据你提供的首末班车时刻表整理，生效日期以表内标注为准；运营如有调整，请以车站现场公告为准。</p></section></section>'''



from culture import render_culture_page
import journey

class Handler(SimpleHTTPRequestHandler):
    def __init__(self,*args,**kwargs): super().__init__(*args,directory=str(ROOT),**kwargs)
    def do_GET(self):
        if self.path.startswith('/static/'):
            return super().do_GET()
        path = urlsplit(self.path).path.rstrip('/') or '/'
        query = parse_qs(urlsplit(self.path).query).get('q', [''])[0].strip()[:80]
        line_query = parse_qs(urlsplit(self.path).query).get('line', ['1'])[0].strip()[:8]
        culture_chapter = parse_qs(urlsplit(self.path).query).get('chapter', [''])[0].strip()[:16]
        views = {'/': 'home', '/planner': 'planner', '/route': 'planner',
                 '/lines': 'lines', '/station-guide': 'stations', '/guestbook': 'guestbook', '/timetable': 'timetable', '/culture': 'culture'}
        if path in ('/culture/timeline', '/culture/themes'):
            views[path] = 'culture'
        self.page(view=views.get(path, 'home'), query=query, line_query=line_query, culture_chapter=culture_chapter)
    def do_POST(self):
        n = min(int(self.headers.get('Content-Length', '0')), 20000)
        form = parse_qs(self.rfile.read(n).decode('utf-8', errors='replace'))
        if urlsplit(self.path).path == '/station-guide/stamp':
            journey.collect(self, form, LINES)
            return
        if urlsplit(self.path).path == '/message':
            name = form.get('name', [''])[0].strip()[:24] or '西安乘客'
            message = form.get('message', [''])[0].strip()[:500]
            honeypot = form.get('website', [''])[0].strip()
            if message and not honeypot:
                save_message(name, message)
                status = 'success'
            else:
                status = 'invalid'
            self.page(view='guestbook', status=status)
            return
        self.page(view='planner', start=form.get('start',[''])[0].strip(),
                  end=form.get('end',[''])[0].strip(), selected=form.get('preferences',[]))
    def page(self, view='home', start='', end='', selected=None, status='', query='', line_query='1', culture_chapter='city'):
        html=(ROOT/'index.html').read_text(encoding='utf-8')
        selected = selected or []
        culture_kind = {'/culture/timeline':'timeline', '/culture/themes':'themes'}.get(urlsplit(self.path).path.rstrip('/'), 'home')
        if view == 'culture':
            html = html.replace('</head>', '<link rel="stylesheet" href="/static/culture.css?v=16-10"></head>')
        content = {'home': lambda: render_home(),
                   'planner': lambda: render_planner(start, end, selected),
                   'lines': lambda: journey.render(view, self.path, self.headers, LINES, LINE_COLORS, render_station_logo),
                   'stations': lambda: journey.render(view, self.path, self.headers, LINES, LINE_COLORS, render_station_logo),
                   'guestbook': lambda: render_guestbook_page(query, status),
                   'timetable': lambda: render_timetable_page(line_query, query),
                   'culture': lambda: render_culture_page(culture_kind, culture_chapter, LINES)}.get(view, lambda: render_home())()
        nav = [('/', '首页', 'home'), ('/planner', '路线查询', 'planner'),
               ('/lines', '线路网络', 'lines'), ('/station-guide', '逐站导览', 'stations'),
               ('/guestbook', '留言墙', 'guestbook'), ('/timetable', '首末班车', 'timetable'), ('/culture', '文化漫游', 'culture')]
        nav_html = ''.join(
            f'<a class="{("active" if key == view else "")}" href="{href}"{(" aria-current=page" if key == view else "")}>{label}</a>'
            for href, label, key in nav
        )
        titles = {'home': "行西 · 西安地铁出行指南", 'planner': "路线查询 · 行西",
                  'lines': "线路网络 · 行西", 'stations': "逐站导览 · 行西", 'guestbook': "留言墙 · 行西", 'timetable': "首末班车查询 · 行西", 'culture': "地下长安 · 文化漫游 · 行西"}
        if view == 'culture':
            titles[view] = {'timeline':'长安时间卷轴','themes':'长安主题探索','home':'文化漫游'}[culture_kind] + ' · 行西'
        if view != 'home':
            theme = culture_kind if view == 'culture' and culture_kind != 'home' else view
            left, right, caption = {
                'planner': ('compass', 'ticket', '驿路长安'),
                'lines': ('map', 'bell', '盛唐城图'),
                'stations': ('tower', 'fan', '长安漫步'),
                'timetable': ('sun', 'moon', '晨钟暮鼓'),
                'guestbook': ('letter', 'goose', '雁传尺素'),
                'culture': ('bell', 'mirror', '千年长安'),
                'timeline': ('scroll', 'tower', '岁月长河'),
                'themes': ('bowl', 'lantern', '长安市井'),
            }[theme]

            def art(name, box='0 0 200 175', cls=''):
                return f'<svg class="xian-art {cls}" viewBox="{box}" aria-hidden="true" focusable="false"><use href="/static/xian-city.svg#xx-{name}"/></svg>'

            edge_left = art('branch', '0 -8 136 124', 'sprig') + art(left, cls='keepsake') + art('cloud', '0 0 120 42', 'mist')
            edge_right = art('birds', '0 -2 72 36', 'flight') + art(right, cls='keepsake') + art('branch', '0 -8 136 124', 'sprig')
            petals = '<i class="petal"></i>' * 3
            frame = f'<div class="city-frame" aria-hidden="true"><div>{edge_left}{petals}</div><div>{edge_right}{petals}</div></div>'
            scene = art(theme+'-scene','0 0 427 206','intro-art')
            seal = f'<span class="city-seal" aria-hidden="true"><i>{caption[2:]}</i><i>{caption[:2]}</i></span>'
            if view == 'culture':
                content = content.replace('<nav aria-label="文化漫游">', '<div class="cx-ribbon">'+art(left)+'<nav aria-label="文化漫游">', 1)
                content = content.replace('</nav>', '</nav>'+art(right)+'</div>', 1)
                content = content.replace('<article>', '<article><div class="reading-plate">'+seal+scene+'</div>', 1)
                content = content.replace('<header><div>', '<header><div>'+seal, 1)
            else:
                content = content.replace('<div class="page-intro">', '<div class="page-intro">'+scene+seal, 1)
            html = html.replace('</head>', '<link rel="stylesheet" href="/static/city.css?v=1"></head>')
            html = html.replace('<body>', f'<body class="city-page city-{theme}">'+frame, 1)
            html = html.replace('</head>', '<link rel="stylesheet" href="/static/journey.css?v=1"></head>')
            before, _, after = html.rpartition('<footer>')
            if before and '</footer>' in after:
                body_footer, _, end = after.partition('</footer>')
                author = body_footer[body_footer.find('<div class="author-credit">'):] if '<div class="author-credit">' in body_footer else ''
                credit = '<div class="fx-credit"><span>行西　／　' + caption + '</span>' + author + '</div>'
                html = before + credit + journey.finish(theme) + end
        html=html.replace('{{TITLE}}', titles.get(view, titles['home']))
        html=html.replace('{{NAV_ITEMS}}', nav_html).replace('{{PAGE_CONTENT}}', content)
        body=html.encode('utf-8');self.send_response(200);self.send_header('Content-Type','text/html; charset=utf-8');self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body)
    def log_message(self,format,*args): pass

if __name__=='__main__':
    port = int(os.environ.get('PORT', '8000'))
    print(f'Listening on port {port}', flush=True)
    ThreadingHTTPServer(('0.0.0.0',port),Handler).serve_forever()

