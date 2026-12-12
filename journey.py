"""行西的线网、模拟导览与各页独立尾景。"""
from html import escape
from urllib.parse import parse_qs, urlencode, urlsplit
from http.cookies import SimpleCookie, CookieError


def icon(name, box='0 0 200 175'):
    return f'<svg viewBox="{box}" aria-hidden="true"><use href="/static/xian-city.svg#xx-{name}"/></svg>'


# 只绘制换乘点和端点。折线坐标用于排版，不代表实际地理距离。
POINTS = {
    '咸阳西站':(32,174),'上林路':(112,174),'开远门':(201,174),'北大街':(323,174),
    '五路口':(404,174),'通化门':(490,174),'万寿路':(566,174),'纺织城':(646,174),
    '草滩':(323,17),'西安北站':(323,59),'行政中心':(323,96),'青少年中心':(323,130),
    '钟楼':(323,220),'南稍门':(323,263),'小寨':(323,303),'电视塔':(323,355),
    '航天城':(323,400),'常宁宫':(323,442),'鱼化寨':(65,303),'延平门':(201,303),
    '科技路':(259,303),'大雁塔':(404,303),'青龙寺':(466,280),'咸宁路':(490,220),
    '广泰门':(545,130),'双寨':(570,59),'保税区':(616,15),'余家寨':(404,130),
    '大差市':(404,220),'建筑科技大学·李家村':(404,263),'曲江池西':(404,355),
    '东长安街':(404,400),'航天新城':(404,442),'创新港':(32,263),'欢乐谷':(112,263),
    '阿房宫南':(156,263),'金光门':(201,263),'西北工业大学':(259,263),'马腾空':(524,337),
    '西安东站':(638,337),'万寿南路':(566,220),'省体育馆':(244,355),'郭杜西':(210,400),
    '西安南站':(159,442),'井上村':(464,130),'秦陵西':(740,103),'西安工大·武德路':(464,59),
    '昭慧广场':(464,17),'机场西(T1、T2、T3)':(80,59),'贺韶':(723,59),'细柳':(48,400),
    '东兆余':(612,400),'秦创原中心':(112,106),'诗经里':(112,341),'户县':(54,353)
}
TICKETS = {
 '1号线':('tower','古道向东','万寿路'),'2号线':('bell','钟楼南北','钟楼'),
 '3号线':('tower','雁塔春光','大雁塔'),'4号线':('bell','宫阙拾光','含元殿'),
 '5号线':('scroll','丰镐旧事','镐京'),'6号线':('fan','西市繁华','大唐西市'),
 '8号线':('mirror','环城一周','曲江池西'),'9号线':('sun','骊山朝霞','华清池'),
 '10号线':('birds','泾渭相逢','泾渭半岛'),'14号线':('goose','云上旅途','西安北站'),
 '15号线':('branch','樱花来信','樱花广场'),'16号线':('scroll','诗经入画','诗经里'),
 '西户线':('train','田野慢车','户县')
}
NOTES = {
 '半坡':'从人面鱼纹彩陶出发，读浐河岸边的史前聚落。','镐京':'沣河两岸，一边丰京，一边镐京。',
 '秦陵西':'从陶俑衣袖上的颜色，读秦代工匠的手艺。','含元殿':'从龙首原的高差看大明宫朝仪。',
 '大唐西市':'找找唐代市场留下的十字街与水沟。','钟楼':'今天四街交汇的钟楼，曾在明代向东迁移。',
 '安定门':'从西门的城砖与水槽读出古城修缮的痕迹。','西安站':'铁路抵达关中，城门外有了新的时间表。',
 '交通大学·兴庆宫':'一个间隔号连接了唐代宫苑与西迁校园。','东仪路':'这里曾在地铁博物馆活动中展出半坡文化内容。',
 '大雁塔':'从玄奘带回的经卷，读懂塔与寺的关系。','曲江池西':'跟着杜甫的诗句去寻找花间的蝴蝶、水面的蜻蜓。',
 '永宁门':'从南门走向碑林，看看刻在石上的书。','洒金桥':'在街巷里听一听泡馍的不同点法。',
 '大差市':'留意站内《丝路遗韵》文化墙上的马与骆驼。','电视塔':'老放映机曾在这座站厅讲述电影的故事。'
}
CHAPTERS = dict(zip(NOTES, ['timeline?chapter='+str(i) for i in (1,2,3,7,8,12,13,14,15,16)] +
                    ['themes?chapter='+str(i) for i in (3,6,7,8,4,4)]))


def query(path):
    return {k:v[0][:80].strip() for k,v in parse_qs(urlsplit(path).query).items()}


def guide_url(line, station, reverse=False, anchor='cab'):
    return '/station-guide?' + urlencode(dict(line=line, stop=station, rev=int(reverse))) + '#' + anchor


def stamps(headers, names):
    jar = SimpleCookie()
    try:
        jar.load(headers.get('Cookie',''))
        saved = jar['xingxi_book1'].value.split('.')
    except (KeyError, CookieError):
        return set()
    return set(saved) & {code(n) for n in names}


def code(name):
    from hashlib import sha256
    return sha256(name.encode()).hexdigest()[:8]


def collect(handler, form, lines):
    line, stop = (form.get(k,[''])[0] for k in ('line','stop'))
    if line not in lines or stop not in lines[line]['stations']:
        handler.send_error(400)
        return
    saved = stamps(handler.headers, {s for v in lines.values() for s in v['stations']})
    if form.get('mark') == ['add']:
        saved.add(code(stop))
    else:
        saved.discard(code(stop))
    handler.send_response(303)
    handler.send_header('Set-Cookie','xingxi_book1='+'.'.join(sorted(saved))+'; Path=/station-guide; Max-Age=31536000; SameSite=Lax; HttpOnly')
    handler.send_header('Location', guide_url(line,stop,form.get('rev')==['1'],'book'))
    handler.end_headers()


def overview(lines, colors, hubs, active):
    paths, nodes = [], {}
    for line,v in lines.items():
        seq = [(s,POINTS[s]) for s in v['stations'] if s in POINTS]
        if not seq:
            continue
        coords = []
        for s,(x,y) in seq:
            if line=='4号线' and s=='行政中心':
                coords.extend(['343,79','343,96'])
            if line=='8号线' and s=='青少年中心':
                coords.append('323,130')
                coords.append('245,130')
                nodes[s]=(x,y)
                continue
            if line=='8号线' and s=='曲江池西':
                coords.extend(['404,355','506,355'])
                nodes[s]=(x,y)
                continue
            coords.append(f'{x},{y}')
            nodes[s]=(x,y)
        if v.get('loop'):
            coords.append(coords[0])
        points=' '.join(coords)
        opacity = '.17' if active and line != active else '1'
        paths.append(f'<a href="/lines?{urlencode(dict(line=line))}#atlas" aria-label="{line}" opacity="{opacity}"><title>{line}</title><polyline points="{points}" stroke="transparent" stroke-width="18"/><polyline points="{points}" stroke="{colors[line]}" stroke-width="7"/></a>')
    labels = {'机场西(T1、T2、T3)':'机场西','西安北站':'西安北站','咸阳西站':'咸阳西站','开远门':'开远门','北大街':'北大街','纺织城':'纺织城','秦陵西':'秦陵西','钟楼':'钟楼','大雁塔':'大雁塔','曲江池西':'曲江池西','西安东站':'西安东站','欢乐谷':'欢乐谷','双寨':'双寨','西安南站':'西安南站','郭杜西':'郭杜西','航天城':'航天城','昭慧广场':'昭慧广场','保税区':'保税区','东兆余':'东兆余','户县':'户县','创新港':'创新港','秦创原中心':'秦创原中心'}
    dots = []
    for s,(x,y) in nodes.items():
        dim = active and active not in hubs[s]
        dots.append(f'<a href="/lines?{urlencode(dict(q=s))}#routes" aria-label="查找{s}" opacity="{".3" if dim else "1"}"><title>{s}</title><circle cx="{x}" cy="{y}" r="{6 if len(hubs[s])>1 else 4}" fill="white" stroke="#3f5169" stroke-width="2"/>')
        if s in labels:
            dots.append(f'<text x="{x+9 if x<680 else x-62}" y="{y+20 if y<25 else y-10}">{labels[s]}</text>')
        dots.append('</a>')
    return f'<div class="fx-map"><svg viewBox="0 -4 770 463" aria-label="西安地铁换乘关系示意图"><g fill="none" stroke-linejoin="round" stroke-linecap="round">{"".join(paths)}</g>{"".join(dots)}</svg></div>'


def render(view, path, headers, lines, colors, logo):
    hubs = {}
    for line,v in lines.items():
        for s in v['stations']:
            hubs.setdefault(s,[]).append(line)
    args = query(path)
    line = args.get('line','')
    if line not in lines:
        line = ''
    def links(s, current):
        return ''.join(f'<a class="fx-change" style="--rail:{colors[k]}" href="{guide_url(k,s)}" aria-label="{s}换乘{k}">{k}</a>' for k in hubs[s] if k!=current)
    def options(current):
        return ''.join(f'<option {"selected" if current==k else ""}>{k}</option>' for k in lines)
    if view == 'lines':
        q = args.get('q','')
        matches = [s for s in hubs if q.casefold() in s.casefold()]
        if q in hubs:
            matches = [q]
        filtered=set(matches)
        tickets=[]
        for k,v in lines.items():
            stops=v['stations']
            if (line and k!=line) or not filtered.intersection(stops):
                continue
            drawing,caption,landmark=TICKETS.get(k,('map','一路风景',stops[0]))
            route = '环线 · 双向循环' if v.get('loop') else stops[0]+' ↔ '+stops[-1]
            count = sum(len(hubs[s])>1 for s in stops)
            nodes = ''.join(f'<li class="{"hit" if q and s in filtered else ""}"><a href="{guide_url(k,s)}">{logo(k,s)}{s}</a>{links(s,k)}</li>' for s in stops)
            tickets.append(f"""<details class="fx-ticket" style="--rail:{colors[k]}" {'open' if line or q else ''}><summary>
            <span><b>{k}</b>　{caption}<strong>{route}</strong><small>{len(stops)} 站　·　{count} 座换乘站</small></span>
            <span class="fx-stub">{icon(drawing,'0 0 136 124' if drawing=='branch' else '0 0 200 175')}<small>{landmark}</small></span></summary>
            <div class="fx-fold"><a href="{guide_url(k,stops[0])}">进入逐站导览 →</a><ol>{nodes}</ol></div></details>""")
        found = ''.join(tickets) or '<p>这条线路里没有找到该站。换个站名，或选择全部线路。</p>'
        choices=''.join(f'<option value="{s}"></option>' for s in hubs)
        return f"""<section class="tool-page page-network fx"><div class="page-intro"><p class="eyebrow">行西　／　线网图鉴</p><h1>一张图，<em>读懂西安。</em></h1><p>选一条彩线，或点换乘圆点看经过这里的列车。</p></div>
        <section class="fx-paper" id="atlas"><div class="fx-metrics"><b>{len(lines)} <small>条线路</small></b><b>{len(hubs)} <small>座车站</small></b><b>{sum(len(x)>1 for x in hubs.values())} <small>座换乘站</small></b></div>
        {overview(lines,colors,hubs,line)}<p class="fx-fine">换乘关系示意 · 仅标示部分站名，不按地理比例绘制。统计含西户线。</p>
        <form action="/lines#atlas" class="fx-search"><select name="line" aria-label="选择线路"><option value="">全部线路</option>{options(line)}</select><input name="q" list="fx-names" aria-label="搜索车站" placeholder="站名，例如大雁塔" value="{escape(q,quote=True)}"><datalist id="fx-names">{choices}</datalist><button>查找</button><a href="/lines#atlas">重置</a></form></section>
        <div id="routes"><h2>{escape(q) if q else '线路纪念票'} <small>· {len(tickets)} 条线路</small></h2><p>展开车票看全线站序，点站名进入导览，彩色标签可直接换乘。</p></div><div class="fx-tickets">{found}</div></section>"""

    line = line or ('2号线' if '2号线' in lines else next(iter(lines)))
    v = lines[line]
    rev = args.get('rev')=='1'
    loop = v.get('loop')
    seq = v['stations'][::-1] if rev else v['stations']
    stop = args.get('stop')
    if stop not in seq:
        stop = '钟楼' if '钟楼' in seq and not args.get('line') else seq[0]
    index = seq.index(stop)
    total = len(seq)
    saved = stamps(headers,hubs)
    got = code(stop) in saved
    count = sum(code(s) in saved for s in seq)
    def near(offset,title):
        pos=index+offset
        if not loop and not 0<=pos<total:
            return f'<span><small>{title}</small>{"始发站" if offset<0 else "终点站"}</span>'
        name=seq[pos%total]
        return f'<a href="{guide_url(line,name,rev)}"><small>{title}</small>{name}</a>'
    direction = '环行 · 经'+seq[(index+1)%total] if loop else '开往 '+seq[-1]
    strip=[]
    for i,s in enumerate(seq):
        state = 'current' if s==stop else 'past' if i<index and not loop else ''
        strip.append(f'<a class="{state}" href="{guide_url(line,s,rev)}" aria-current="{str(s==stop).lower()}"><i></i>{logo(line,s)}{s}{" ⇄" if len(hubs[s])>1 else ""}</a>')
    preview = [seq[(index+d)%total] for d in range(-2,3)] if loop else seq[max(0,min(index-2,total-5)):][:5]
    cards = ''.join(f'<a href="{guide_url(line,s,rev,"book")}" aria-current="{str(s==stop).lower()}">{logo(line,s)}<b>{s}</b><small>{"已集章" if code(s) in saved else "待探索"}</small></a>' for s in preview)
    short = line.removesuffix('号线')
    time_link = f'<a href="/timetable?{urlencode(dict(line=short,q=stop))}">首末班车 ↗</a>' if short.isdigit() else ''
    passage = f'<a href="/culture/{CHAPTERS[stop]}">读本站故事 ↗</a>' if stop in CHAPTERS else '<a href="/culture/themes">逛文化馆 ↗</a>'
    hint = NOTES.get(stop, '本站可换乘'+'、'.join(k for k in hubs[stop] if k!=line)+'。' if len(hubs[stop])>1 else f'{stop}在{line}本次导览中排第 {index+1} 站。')
    return f"""<section class="tool-page page-stations fx" style="--rail:{colors[line]}">
    <div class="page-intro"><p class="eyebrow">行西　／　旅行护照</p><h1>下一站，<em>去哪里？</em></h1><p>选一条线路模拟乘车，沿途收集喜欢的站章。</p></div>
    <section class="fx-paper" id="cab"><form class="fx-search" action="/station-guide#cab"><select aria-label="选择导览线路" name="line">{options(line)}</select><button>上车</button><a href="{guide_url(line,stop,not rev)}">⇄ 切换方向</a></form>
    <div class="fx-window">{icon('skyline','0 0 1320 180')}<div><b>{line}　{direction}</b><small>模拟导览　{index+1:02d} / {total}</small></div></div>
    <div class="fx-screen">{near(-1,'← 上一站')}<strong><small>当前站</small>{stop}</strong>{near(1,'下一站 →')}</div>
    <div class="fx-rail" aria-hidden="true"><span></span><b>{icon('train')}</b><span></span></div>
    <div class="fx-inter">{links(stop,line) or '本站无其他线路换乘'}　{time_link}</div>
    <details class="fx-sequence" open><summary>全线站序　·　点击任意站跳转</summary><div>{''.join(strip)}</div></details></section>
    <section class="fx-paper fx-book" id="book"><div class="fx-bookhead"><h2>我的旅行护照</h2><b>全网 {len(saved)} / {len(hubs)}</b></div>
    <progress aria-label="本线集章进度" value="{count}" max="{total}"></progress><p class="fx-fine">{line} 已收集 {count} / {total}　·　换乘站共用一枚章，保存在当前浏览器</p>
    <div class="fx-memory"><div class="fx-print {'inked' if got else ''}">{logo(line,stop)}<strong>{stop}</strong><small>{line} · {"已收藏" if got else "行西纪念"}</small></div>
    <div><p>{hint}</p><form action="/station-guide/stamp" method="post"><input type="hidden" name="line" value="{line}"><input type="hidden" name="stop" value="{stop}"><input type="hidden" name="rev" value="{int(rev)}"><button name="mark" value="{'remove' if got else 'add'}">{'撤下本站印章' if got else '盖上本站印章'}</button>　{passage}</form></div></div>
    <div class="fx-cards">{cards}</div><details class="fx-album"><summary>打开全网集章册 · {len(saved)} 枚</summary><div class="fx-cards">{''.join(f'<a href="{guide_url(hubs[s][0],s,False,"book")}">{logo(hubs[s][0],s)}{s}</a>' for s in hubs if code(s) in saved) or '<p>从喜欢的车站开始，盖下第一枚章。</p>'}</div></details></section></section>"""

def finish(theme):
    def draw(name,x,y,w):
        box={'cloud':'0 0 120 42','birds':'0 -2 72 36','branch':'0 -8 136 124','hills':'0 0 480 180'}.get(name,'0 0 200 175')
        return f'<svg x="{x}" y="{y}" width="{w}" height="{w*0.875}" viewBox="{box}" preserveAspectRatio="xMidYMin meet"><use href="/static/xian-city.svg#xx-{name}"/></svg>'
    def arches():
        return ''.join(f'<path d="M{x} 154v-22a13 13 0 0 1 26 0v22Z" fill="#516181"/>' for x in range(90,920,56))
    tracks=''.join(f'<path d="M0 {142+i*8}H{170+i*40}l54-54h110l92 92h{150+i*42}l56-56H1000" stroke="{c}" stroke-width="6" fill="none"/><circle cx="{224+i*40}" cy="{88+i*8}" r="7" fill="white" stroke="{c}" stroke-width="3"/>' for i,c in enumerate(['#4887bc','#d87297','#7e70b5','#4eaaa9']))
    scenes={
    'planner':('向下一程出发','远山渐近，沿途有光。','/lines','看线路网络',draw('hills',0,4,500)+draw('hills',500,4,500)+'<path d="M498 98L193 200H807L502 98" fill="#e6eff9"/><path d="M498 98L285 200M502 98L715 200" stroke="#577498" stroke-width="7"/>'+draw('train',481,31,185)),
    'lines':('纵横长安','一座城，在换乘处相遇。','/station-guide','去逐站导览',draw('tower',740,4,170)+draw('bell',49,27,150)+tracks),
    'stations':('列车到站','下一次，翻开你的旅行护照。','#book','我的护照','<path d="M0 31H1000M85 31V155M890 31V155M0 158H1000" stroke="#567292" stroke-width="10"/><path d="M0 178H1000" stroke="#db906d" stroke-width="5" stroke-dasharray="22 9"/><path d="M151 147v-23h155v23M151 108h155" stroke-width="12" stroke="#a96276" fill="none"/>'+draw('train',550,-4,206)),
    'timetable':('晨昏之间','从第一缕晨光，到最后一班车。','/planner','安排出发','<rect width="1000" height="200" fill="url(#fx-dusk)"/>'+draw('sun',38,10,190)+draw('moon',802,2,172)+draw('bell',389,19,212)),
    'guestbook':('见字如面','一纸心意，寄给长安。','/culture','读长安故事','<path d="M104 138Q269 6 460 125T869 63" fill="none" stroke="#a45c81" stroke-width="3" stroke-dasharray="8 9"/>'+draw('letter',48,8,190)+draw('goose',726,0,198)+draw('branch',0,60,145)),
    'culture':('宫阙入云','从城门深处，再入一段旧时光。','/culture/timeline','展开时间卷轴','<rect x="45" y="115" width="910" height="44" fill="#a75874"/>'+arches()+''.join(draw('bell',x,y,w) for x,y,w in [(56,37,137),(227,8,184),(390,-3,222),(590,8,184),(808,37,137)])+draw('cloud',42,33,124)),
    'timeline':('长卷未尽','从半坡的陶纹，读到车窗外的今天。','/culture/themes','走进体验馆','<rect x="43" y="24" width="914" height="152" rx="16" fill="#fff6e8" stroke="#be8191" stroke-width="4"/><path d="M63 15V186M937 15V186" stroke="#955771" stroke-width="25"/>'+draw('mirror',92,35,134)+draw('tower',306,28,153)+draw('bell',505,30,159)+draw('train',716,41,155)),
    'themes':('灯火上新','市集散场了，长安还有下一幕。','/culture/themes?chapter=draw','再逛一馆','<rect width="1000" height="200" fill="#414d7b"/><path d="M0 0Q500 109 1000 0" fill="none" stroke="#f4be9b" stroke-width="3"/>'+''.join(draw('lantern',i*100+14,5+int(45*(1-((i-4.5)/4.5)**2)),70) for i in range(10))+''.join(draw('bell',i*149,77,143) for i in range(7)))
    }
    title,caption,url,action,art=scenes[theme]
    return f"""<section class="fx-tail fx-{theme}"><div><strong>{title}</strong><span>{caption}</span><a href="{url}">{action} ↗</a></div>
    <svg viewBox="0 0 1000 200" aria-hidden="true"><defs><linearGradient id="fx-dusk"><stop stop-color="#ffdfda"/><stop offset="1" stop-color="#505d94"/></linearGradient></defs>{art}</svg></section>"""
