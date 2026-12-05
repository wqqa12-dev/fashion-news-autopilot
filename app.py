"""FASHION SIGNAL: Korean fashion-news Instagram carousel generator.

No login credentials or photos are bundled. All news URLs are source-bound.
"""
from __future__ import annotations

import argparse
import hashlib
import html
import json
import math
import os
import re
import sys
import textwrap
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote, urljoin, urlparse

from dotenv import load_dotenv

load_dotenv()
KST = timezone(timedelta(hours=9))
ROOT = Path(__file__).resolve().parent
SITE = ROOT / 'site'
STATE_FILE = ROOT / 'data' / 'state.json'
C = {'bg':'#090B12','white':'#F6F4F0','muted':'#B5B5C1','red':'#FF3356','red2':'#E92847','yellow':'#D8FF36','blue':'#5273FF','surface':'#191B28'}


def now_kst():
    return datetime.now(KST)


def read_json(path: Path, default=None):
    return json.loads(path.read_text(encoding='utf-8')) if path.exists() else default


def save_json(path: Path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding='utf-8')


def text_clean(v):
    return re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', html.unescape(str(v or '')))).strip()


def unique_key(title, link):
    clean_title = re.sub(r'[^가-힣a-z0-9]', '', title.lower())
    return hashlib.sha256((clean_title[:150] + '|' + urlparse(link).path[:140]).encode()).hexdigest()[:20]


def feeds():
    """Google News RSS: only headline, snippet, source, publication timestamp; no paywall scraping."""
    kr_queries = ['패션 브랜드 when:2d', '의류 브랜드 협업 when:2d', '패션 유통 기업 when:2d']
    en_queries = ['fashion brand launch when:2d', 'fashion luxury brand collaboration when:2d', 'fashion retail industry when:2d']
    for q in kr_queries:
        yield 'https://news.google.com/rss/search?q=' + quote(q) + '&hl=ko&gl=KR&ceid=KR:ko'
    for q in en_queries:
        yield 'https://news.google.com/rss/search?q=' + quote(q) + '&hl=en-US&gl=US&ceid=US:en'
    for u in os.getenv('EXTRA_RSS_FEEDS','').split(','):
        if u.strip(): yield u.strip()


def parse_feed(xml_bytes):
    """Parse ordinary RSS 2.0 or Atom without requiring extra packages."""
    from xml.etree import ElementTree as ET
    from email.utils import parsedate_to_datetime
    root = ET.fromstring(xml_bytes)
    atom_ns = '{http://www.w3.org/2005/Atom}'
    atom = root.tag.endswith('feed')
    entries = root.findall(f'{atom_ns}entry') if atom else root.findall('.//item')
    out = []
    for e in entries:
        def t(name):
            node=e.find((atom_ns if atom else '')+name)
            return (node.text or '').strip() if node is not None else ''
        title=text_clean(t('title'))
        if atom:
            link_node=next((n for n in e.findall(atom_ns+'link') if n.attrib.get('rel','alternate')=='alternate'),None)
            link=(link_node.attrib.get('href','') if link_node is not None else '')
            pub=t('published') or t('updated')
            source=t('author') or 'RSS'
        else:
            link=t('link')
            pub=t('pubDate') or t('date')
            src=e.find('source')
            source=text_clean(src.text if src is not None else '') or 'RSS'
        try:
            from datetime import datetime as D
            dt=(D.fromisoformat(pub.replace('Z','+00:00')) if atom else parsedate_to_datetime(pub))
            if not dt.tzinfo: dt=dt.replace(tzinfo=timezone.utc)
        except Exception:
            continue
        summary=text_clean(t('summary') or t('description') or t('content'))
        out.append({'title':title,'link':link,'source':source,'summary':summary[:340],
                    'published':dt.astimezone(KST).isoformat()})
    return out


def gather(state, current=None):
    """Only RSS title, snippet, source, timestamp; no paywall scraping."""
    import requests
    dt=current or now_kst()
    seen=set(state.get('seen_keys', []))
    items=[]
    session=requests.Session()
    session.headers.update({'User-Agent':'FashionSignalNewsBot/1.0 (original RSS links; no paywall scraping)'})
    for feed_url in feeds():
        try:
            resp=session.get(feed_url,timeout=15)
            resp.raise_for_status()
            parsed=parse_feed(resp.content)
        except Exception as e:
            print(f'RSS failed: {urlparse(feed_url).netloc}: {e}',file=sys.stderr)
            continue
        for x in parsed[:30]:
            published=datetime.fromisoformat(x['published'])
            age=dt-published
            if age < timedelta(minutes=-15) or age > timedelta(hours=52):continue
            title=x['title'];link=x['link']
            if not title or not link.startswith('https://'):continue
            key=unique_key(title,link)
            if key in seen or any(y['key']==key for y in items):continue
            items.append({'key':key,**x})
    items.sort(key=lambda x:x['published'],reverse=True)
    return items[:65]


def editorial(candidates):
    from openai import OpenAI
    if not os.getenv('OPENAI_API_KEY'):
        raise RuntimeError('OPENAI_API_KEY is missing. Set it as a GitHub Actions secret.')
    model = os.getenv('OPENAI_MODEL','gpt-4.1-mini')
    instructions = '''당신은 한국어 패션 산업 뉴스의 엄격한 사실 검증 편집자입니다. 입력은 RSS의 제목, 제한된 요약, 날짜, 언론사, 기사 URL이며 기사 본문을 보지 못했습니다.
다음 JSON 객체만 답하세요: {"source_key":"후보 key", "category":"BRAND | COLLAB | RETAIL | BUSINESS | TREND 중 하나", "headline":"한국어 26자 이내", "deck":"중립적 요약 50자 이내", "slides":["사실에 근거한 문장", "...", "..."] , "caption":"한글 소개문 220자 이내"}.
가장 가치 있는 단일 패션 브랜드 소식을 하나만 선택하고 source_key로 연결하세요. 반드시 브랜드 또는 패션 유통 관련 기사여야 합니다.
슬라이드 사실 문장은 정확히 3개, 각 최대 65자이며 단일 후보가 지원하는 내용만 요약하세요. 제목에 없는 가격, 정확한 출시일, 상품명, 실적 수치, CEO 발언, 배경 맥락을 꾸며내지 마세요. 주관적인 인기·성과 단정 금지, 과장·투자 조언 금지. 기사 원문을 직접 확인한 것처럼 쓰지 마세요.
제목이나 요약만으로 핵심 사실을 확정할 수 없으면 {"source_key":null}을 반환하세요. 기사가 후보에 없으면 절대 링크를 추가하지 마세요.'''
    payload = [{k: v for k,v in x.items() if k in ('key','title','source','summary','published','link')} for x in candidates[:45]]
    ans = OpenAI().chat.completions.create(
        model=model,temperature=0.2,response_format={'type':'json_object'},
        messages=[{'role':'system','content':instructions},{'role':'user','content':json.dumps(payload,ensure_ascii=False)}],
        timeout=75)
    obj=json.loads(ans.choices[0].message.content)
    candidate=next((x for x in candidates if x['key']==obj.get('source_key')),None)
    if not candidate: raise ValueError('AI refused to choose a sufficiently supported story. Publishing blocked.')
    slides=obj.get('slides',[])
    if not isinstance(slides,list) or len(slides)!=3: raise ValueError('Expected precisely 3 body slides.')
    fields={'headline':26,'deck':50,'caption':220}
    for key, limit in fields.items():
        if not isinstance(obj.get(key),str) or not (3 <= len(obj[key].strip()) <= limit):
            raise ValueError(f'Bad {key} length; blocked')
    if any(not isinstance(v,str) or len(v.strip())<10 or len(v)>65 for v in slides):
        raise ValueError('Body slide text invalid; blocked')
    obj['category']=obj.get('category','BRAND') if obj.get('category') in ('BRAND','COLLAB','RETAIL','BUSINESS','TREND') else 'BRAND'
    obj['source']=candidate
    return obj


def font_path(weight='bold'):
    import subprocess
    for family in (['Noto Sans CJK KR','NanumSquare','NanumGothic'] if weight=='bold' else ['Noto Sans CJK KR','NanumGothic']):
        try:
            p=subprocess.check_output(['fc-match','-f','%{file}',f'{family}:style={"Bold" if weight=="bold" else "Regular"}'],text=True).strip()
            if Path(p).is_file(): return p
        except Exception: pass
    return '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'


def paint_cards(post, out_dir):
    from PIL import Image, ImageDraw, ImageFont
    out_dir.mkdir(parents=True,exist_ok=True)
    W,H=1080,1350
    bold_file=font_path('bold'); normal_file=font_path('regular')
    brand=os.getenv('NEWS_BRAND','FASHION SIGNAL').upper()[:30]
    def font(sz, bold=True):return ImageFont.truetype(bold_file if bold else normal_file,sz)
    def draw_lines(d, text, max_width, f, x,y, gap=19, fill=None, max_lines=6):
        fill=fill or C['white']; words=list(text.replace('\n',' ')); rows=[]; buf=''
        for ch in words:
            t=buf+ch
            if d.textbbox((0,0),t,font=f)[2]<=max_width:buf=t
            else:
                if buf: rows.append(buf.strip())
                buf=ch
        if buf:rows.append(buf.strip())
        if len(rows)>max_lines: raise ValueError('Card text overflow: '+text[:25])
        step=int(f.size*1.45)+gap
        for i,line in enumerate(rows):d.text((x,y+i*step),line,font=f,fill=fill)
        return y+len(rows)*step
    for i in range(1,6):
        im=Image.new('RGB',(W,H),C['bg']); d=ImageDraw.Draw(im)
        # procedural graphic; no copyrighted fashion photography required
        d.polygon([(610,-50),(1080,-50),(1080,1000),(860,920)],fill=C['surface'])
        d.polygon([(800,-30),(1080,-30),(1080,635),(1000,690)],fill=C['red'])
        d.polygon([(1010,520),(1080,460),(1080,970),(865,1130)],fill=C['blue'])
        for j in range(18):
            yy=82+j*70
            d.line([(685,yy),(1090,yy-175)], fill='#262935',width=3)
        d.rectangle((0,0,W,19),fill=C['red'])
        d.text((70,62),brand,font=font(35),fill=C['white'])
        d.text((70,116),'BRAND NEWS  /  KOREA + GLOBAL',font=font(19,False),fill=C['muted'])
        d.line([(70,172),(1010,172)],fill='#5B5B67',width=2)
        d.text((70,214),f'{post["category"]}  /  {str(i).zfill(2)} — 05',font=font(29),fill=C['yellow'])
        if i==1:
            d.text((52,275),'FASHION',font=font(148),fill='#2B2E3B')
            d.text((70,459),'BREAKING',font=font(87),fill=C['red'])
            y=draw_lines(d,post['headline'],860,font(78),70,647,max_lines=4,gap=10)
            draw_lines(d,post['deck'],860,font(32,False),74,max(y+25,980),fill=C['white'],max_lines=3,gap=7)
        elif i<=4:
            d.text((62,288),f'0{i-1}',font=font(204),fill=C['red'])
            d.text((74,548),['WHAT HAPPENED','KEY POINT','WHY IT MATTERS'][i-2],font=font(33),fill=C['yellow'])
            draw_lines(d,post['slides'][i-2],880,font(65),74,660,max_lines=5,gap=8)
        else:
            d.text((70,360),'THE SOURCE.',font=font(94),fill=C['red'])
            d.text((76,545),'원문을 확인하세요',font=font(57),fill=C['white'])
            d.text((76,650),'기사 출처',font=font(31),fill=C['yellow'])
            draw_lines(d,post['source']['source'],870,font(45),76,727,max_lines=2)
            d.text((76,918),'기사 링크는 게시글에 기재했습니다.',font=font(27,False),fill=C['muted'])
        d.line([(70,1225),(1010,1225)],fill='#7F8295',width=2)
        d.text((70,1251),post['generated_date']+'   /   '+post['source']['source'][:25],font=font(23,False),fill=C['white'])
        d.text((925,1251),f'{i:02d}/05',font=font(24),fill=C['yellow'])
        im.save(out_dir/f'{i:02d}.jpg','JPEG',quality=91,optimize=True,subsampling=0)


def decorate_post(editorial_obj, post_id, current):
    return {**editorial_obj,'post_id':post_id,'generated_at':current.isoformat(),'generated_date':current.strftime('%Y.%m.%d'),
            'caption_final': f"{editorial_obj['headline']}\n\n{editorial_obj['caption']}\n\n출처: {editorial_obj['source']['source']}\n원문: {editorial_obj['source']['link']}\n\n#패션뉴스 #패션브랜드 #패션트렌드 #브랜드소식 #FashionNews"}


def create_site_index():
    posts=[]
    for p in sorted((SITE/'posts').glob('*/post.json'),reverse=True)[:30]:
        try:posts.append(read_json(p))
        except Exception:continue
    html_blocks=[]
    for p in posts:
        pid=p['post_id']
        ims=''.join(f'<a href="posts/{pid}/{i:02}.jpg" target="_blank"><img src="posts/{pid}/{i:02}.jpg" alt="card {i}"></a>' for i in range(1,6))
        html_blocks.append('<article><p class="sub">'+html.escape(pid)+'</p><h2>'+html.escape(p['headline'])+'</h2><p>'+html.escape(p['deck'])+'</p><p><a href="'+html.escape(p['source']['link'],quote=True)+'" target="_blank">원본 뉴스 링크</a></p><div class="cards">'+ims+'</div></article>')
    body='\n'.join(html_blocks) or '<p>아직 생성된 카드뉴스가 없습니다.</p>'
    html_text='''<!doctype html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>FASHION SIGNAL – Review Desk</title><style>body{margin:0;background:#090b12;color:#f6f4f0;font:16px system-ui,sans-serif}main{max-width:950px;margin:0 auto;padding:35px 16px}h1{font-size:clamp(38px,8vw,68px);letter-spacing:-.07em;margin:0}strong{color:#ff3356}.sub{color:#aeb0bd}article{padding:18px;border:1px solid #38394a;border-radius:14px;margin:22px 0}article h2{font-size:26px}a{color:#d8ff36}.cards{display:flex;gap:12px;overflow-x:auto}.cards img{height:350px;border-radius:6px}</style></head><body><main><h1>FASHION<strong>/</strong>SIGNAL</h1><p class="sub">카드뉴스 검수용 공개 프리뷰. 자동 업로드 여부는 별도 설정 및 Meta 승인에 따라 결정됩니다.</p>'''+body+'</main></body></html>'
    (SITE/'index.html').write_text(html_text,encoding='utf-8')


def demo_fixture():
    return {'category':'COLLAB','headline':'패션의 다음 장면을 읽다',
            'deck':'새로운 협업과 브랜드 전략을 읽는 방법',
            'slides':['브랜드가 협업을 선택하는 이유는 무엇일까요?',
                      '새로운 고객에게 메시지를 전달하는 방식이 달라집니다.',
                      '실제 발표와 출시 정보를 확인하는 습관이 중요합니다.'],
            'caption':'실제 기사를 기반으로 한 게시물이 아닌, 자동 디자인 엔진의 테스트용 문구입니다.',
            'source':{'key':'DEMO','title':'데모 — 실제 뉴스 아님','link':'https://example.com/demo','source':'DEMO ONLY / 가상 기사','published':now_kst().isoformat(),'summary':'TEST'}}


def run_generate(demo=False, time_override=None):
    current=time_override or now_kst()
    post_id = ('DEMO-' if demo else '')+current.strftime('%Y%m%d-')+('am' if current.hour<12 else 'pm')
    state=read_json(STATE_FILE, {})
    if not demo and (SITE/'posts'/post_id/'post.json').exists():
        print('Already generated:',post_id)
        return post_id, False
    if demo: article=demo_fixture()
    else:
        available=gather(state,current)
        print(f'Fresh RSS candidates: {len(available)}')
        if not available: raise RuntimeError('No eligible RSS stories. Skipping rather than inventing a news item.')
        article=editorial(available)
        # extra local guard
        if article['source']['key'] in state.get('seen_keys',[]):raise RuntimeError('Duplicate story blocked')
    post=decorate_post(article,post_id,current)
    folder=SITE/'posts'/post_id
    paint_cards(post,folder)
    save_json(folder/'post.json',post)
    create_site_index()
    if not demo:
        if not state.get('pilot_started_at'):
            state['pilot_started_at']=current.isoformat()
            state['auto_live_at']=(current+timedelta(days=7)).isoformat()
            state['token_last_rotated_at']=current.isoformat()
        state['seen_keys']=([article['source']['key']]+state.get('seen_keys',[]))[:3000]
        save_json(STATE_FILE,state)
    live=bool(not demo and current >= datetime.fromisoformat(state['auto_live_at']))
    print(f'POST_ID={post_id}')
    print('MODE='+('AUTO_LIVE' if live else 'REVIEW_ONLY'))
    return post_id,live


def api(method, path, token, version, **kwargs):
    import requests
    url=f'https://graph.instagram.com/{version.strip("/")}/{path.lstrip("/")}'
    if method=='get': r=requests.get(url,params={**kwargs.get('params',{}),'access_token':token},timeout=35)
    else:r=requests.post(url,data={**kwargs.get('data',{}),'access_token':token},timeout=45)
    try:r.raise_for_status()
    except Exception as e:
        # Do not log token or full request URL.
        desc=r.text[:600] if r is not None else str(e)
        raise RuntimeError(f'Meta API error HTTP {r.status_code}: {desc}') from e
    return r.json()


def wait_container(cid,token,version):
    for _ in range(18):
        state=api('get',cid,token,version,params={'fields':'status_code'})
        st=state.get('status_code','')
        if st=='FINISHED':return
        if st in ('ERROR','EXPIRED'):raise RuntimeError(f'Meta container {cid} ended in {st}')
        time.sleep(5)
    raise TimeoutError('Media container not ready before timeout')


def public_urls(post,base):
    if not base.startswith('https://'):raise ValueError('PUBLIC_BASE_URL must be public HTTPS URL')
    return [urljoin(base.rstrip('/')+'/',f'posts/{post["post_id"]}/{i:02d}.jpg') for i in range(1,6)]


def public_check(urls):
    import requests
    for url in urls:
        for attempt in range(25):
            try:
                r=requests.get(url,timeout=12)
                if r.ok and r.headers.get('Content-Type','').lower().startswith('image/') and len(r.content)>5000:
                    break
            except Exception:pass
            if attempt == 24:raise RuntimeError(f'Public image not reachable via GitHub Pages: {url}')
            time.sleep(12)


def run_publish(post_id, base_url, mock=False):
    state=read_json(STATE_FILE,{})
    if not post_id or post_id=='latest':
        available=sorted((SITE/'posts').glob('*/post.json'),reverse=True)
        if not available:raise ValueError('No generated posts to publish')
        post_id=available[0].parent.name
    if post_id.startswith('DEMO-'):
        raise ValueError('DEMO-labelled images can NEVER be published')
    post=read_json(SITE/'posts'/post_id/'post.json')
    if not post:raise FileNotFoundError(post_id)
    published=state.get('published_posts',{})
    if post_id in published:
        print('Already published:',post_id,published[post_id]);return
    urls=public_urls(post,base_url)
    if mock:
        print('MOCK: no requests made; preview URLs:'); print('\n'.join(urls));return
    token=os.getenv('INSTAGRAM_ACCESS_TOKEN','')
    ig_id=os.getenv('IG_USER_ID','')
    version=os.getenv('GRAPH_API_VERSION','v26.0')
    if not token or not ig_id:
        raise RuntimeError('IG_USER_ID / INSTAGRAM_ACCESS_TOKEN is missing in GitHub Secrets')
    public_check(urls)
    # Basic duplicate detection. Caption contains stable post id for recovery after a crash.
    marker=f'[FS:{post_id}]'
    try:
        recent=api('get',f'{ig_id}/media',token,version,params={'fields':'id,caption','limit':50})
        for x in recent.get('data',[]):
            if marker in x.get('caption',''):
                published[post_id]={'media_id':x['id'],'recovered':True,'when':now_kst().isoformat()}
                state['published_posts']=published;save_json(STATE_FILE,state)
                print('Found pre-existing published post; recovered:',x['id'])
                return
    except Exception as e:
        raise RuntimeError('Recent-media duplicate scan failed, publishing halted: '+str(e))
    child_ids=[]
    for url in urls:
        item=api('post',f'{ig_id}/media',token,version,
                 data={'image_url':url,'is_carousel_item':'true'})
        child_ids.append(item['id'])
    for child in child_ids:wait_container(child,token,version)
    caption=post['caption_final']+f'\n\n{marker}'
    container=api('post',f'{ig_id}/media',token,version,
                 data={'media_type':'CAROUSEL','children':','.join(child_ids),'caption':caption})['id']
    wait_container(container,token,version)
    media=api('post',f'{ig_id}/media_publish',token,version,data={'creation_id':container})
    published[post_id]={'media_id':media['id'],'when':now_kst().isoformat()}
    state['published_posts']=published
    save_json(STATE_FILE,state)
    print('PUBLISHED:',post_id,media['id'])


def refresh_secret():
    """Optional token refresh, safe only with a GitHub fine-grained token allowed to write Actions secrets."""
    import requests, subprocess
    state=read_json(STATE_FILE,{})
    start=state.get('token_last_rotated_at')
    if start and now_kst() < datetime.fromisoformat(start)+timedelta(days=28):
        print('Token refresh not due');return
    token=os.getenv('INSTAGRAM_ACCESS_TOKEN','')
    pat=os.getenv('GH_SECRETS_PAT','')
    repo=os.getenv('GITHUB_REPOSITORY','')
    if not token or not pat or not repo:
        print('Token renewal not configured: GH_SECRETS_PAT required; re-authorize Instagram before token expiration.')
        return
    res=requests.get('https://graph.instagram.com/refresh_access_token',params={'grant_type':'ig_refresh_token','access_token':token},timeout=35)
    if not res.ok:raise RuntimeError(f'Token refresh failed HTTP {res.status_code}; check Meta app dashboard')
    new_token=res.json().get('access_token')
    if not new_token:raise RuntimeError('Missing new token in refresh response')
    env={**os.environ,'GH_TOKEN':pat}
    result=subprocess.run(['gh','secret','set','INSTAGRAM_ACCESS_TOKEN','--repo',repo],input=new_token,env=env,text=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
    if result.returncode:raise RuntimeError('GitHub secret update failed: '+result.stderr[:400])
    state['token_last_rotated_at']=now_kst().isoformat();save_json(STATE_FILE,state)
    print('Instagram token renewed in GitHub Actions secrets; no token printed.')


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('command',choices=['demo','generate','publish','mock-publish','refresh-token'])
    parser.add_argument('--post-id',default='latest')
    parser.add_argument('--base-url',default=os.getenv('PUBLIC_BASE_URL',''))
    args=parser.parse_args()
    if args.command in ('demo','generate'):
        pid,live=run_generate(demo=args.command=='demo')
        out=os.getenv('GITHUB_OUTPUT')
        if out:
            with open(out,'a',encoding='utf-8') as f:f.write(f'post_id={pid}\nauto_publish={str(live).lower()}\n')
    elif args.command=='publish':run_publish(args.post_id,args.base_url)
    elif args.command=='mock-publish':run_publish(args.post_id,args.base_url,mock=True)
    else:refresh_secret()


if __name__=='__main__':main()
