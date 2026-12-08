"""공개 RSS에서 분야별 브리핑 후보를 고른다. 시간은 모두 한국 기준이다."""
import hashlib
import html
import re
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from urllib.request import Request, urlopen
from xml.etree import ElementTree as ET

KST = timezone(timedelta(hours=9))
SECTIONS = {"korea":"한국", "us_politics":"미국 정치", "world":"세계", "finance":"금융 / 경제", "tech":"테크 / IT"}
# 보도 주체와 피드의 주제를 각각 기록한다. 국내 영자지는 국내 보도다.
FEEDS = {
    "external": [
        ("The Guardian","https://www.theguardian.com/world/south-korea/rss"),
        ("BBC Asia","https://feeds.bbci.co.uk/news/world/asia/rss.xml"),
        ("SCMP","https://www.scmp.com/rss/4/feed"),
        ("CNA","https://www.channelnewsasia.com/rssfeeds/8395986"),
        ("Al Jazeera","https://www.aljazeera.com/xml/rss/all.xml")],
    "domestic":[("연합뉴스","https://en.yna.co.kr/RSS/news.xml"),("Korea Times","https://www.koreatimes.co.kr/www/rss/rss.xml")],
    "us_politics":[("NPR Politics","https://feeds.npr.org/1014/rss.xml"),("The Guardian","https://www.theguardian.com/us-news/us-politics/rss")],
    "world":[("BBC World","https://feeds.bbci.co.uk/news/world/rss.xml"),("DW","https://rss.dw.com/xml/rss-en-world")],
    "finance":[("BBC Business","https://feeds.bbci.co.uk/news/business/rss.xml"),("The Guardian","https://www.theguardian.com/business/rss")],
    "tech":[("BBC Tech","https://feeds.bbci.co.uk/news/technology/rss.xml"),("The Guardian","https://www.theguardian.com/technology/rss")],
}
HOSTS = {"bbc.co.uk","bbc.com","theguardian.com","yonhapnews.co.kr","yna.co.kr","koreatimes.co.kr","aljazeera.com","npr.org","dw.com","scmp.com","channelnewsasia.com"}
SOUTH = re.compile(r"\b(?:south korea(?:n|ns)?|s\.\s*korea(?:n)?|seoul|busan|jeju|incheon|lee jae[- ]myung|samsung|sk hynix|hyundai|k[- ]pop|newjeans|bts)\b|대한민국|한국|서울|부산|제주|이재명|뉴진스|삼성전자", re.I)
NORTH = re.compile(r"\bnorth korea|\bpyongyang|\bkim jong|\bdprk|평양|북한|김정은", re.I)
KOREA = re.compile(r"\bkorea(?:n|ns)?\b", re.I)


def clean(value):
    return " ".join(html.unescape(re.sub(r"<[^>]*>", " ", value or "")).split()).removesuffix("Continue reading...").strip()


def canonical(url):
    parts = urlsplit(url.strip())
    host = (parts.hostname or "").lower()
    if parts.scheme not in ("http","https") or parts.username or parts.password or not any(host==h or host.endswith("."+h) for h in HOSTS):
        return ""
    if host in ("www.bbc.co.uk","bbc.co.uk") and parts.path.startswith("/news/articles/"):
        host="www.bbc.com"
    args=[(k,v) for k,v in parse_qsl(parts.query) if not k.lower().startswith(("utm_","at_","ocid","cmp","fbclid"))]
    return urlunsplit(("https",host,parts.path,urlencode(args),""))


def korean_subject(title, description, url, group):
    if SOUTH.search(title):
        return True
    if NORTH.search(title):
        return False
    if KOREA.search(title):
        return True
    # 서울발이라는 통신사 머리말만으로 국제 뉴스를 한국 뉴스에 넣지 않는다.
    lead=re.sub(r"^\s*(?:\([^)]*\)\s*)?SEOUL,\s*(?:[A-Z][a-z]+\.?\s+\d+\s*)?\([^)]*\)\s*[-–]*\s*", "",description,flags=re.I)
    if group=="domestic":
        return "/southkorea/" in url or bool(SOUTH.search(lead[:150]))
    # 외신의 세계·아시아 종합 피드에는 한국을 단순 비교 대상으로 언급한 기사도 있다.
    # 제목에 한국 단서가 없으면 소개 첫머리에 한국 주체가 직접 등장해야 한다.
    return bool(re.match(r"^(?:(?:in|across|from|as|for|the|on)\s+){0,2}(?:south korea|seoul|samsung|hyundai|newjeans)\b",lead,re.I))


def load_feed(spec, now):
    group,name,url=spec
    try:
        request=Request(url,headers={"User-Agent":"NewsEnglishNotes/1.0 (https://kripho36.github.io/news-digest/)", "Accept":"application/rss+xml,application/xml,*/*"})
        with urlopen(request,timeout=18) as response:
            xml=response.read(4_000_001)
        if len(xml)>4_000_000: raise ValueError("피드 크기 초과")
        items=ET.fromstring(xml).findall(".//item")
        if not items: raise ValueError("RSS 항목 없음")
        rows=[]
        for item in items:
            title=clean(item.findtext("title"))
            desc=clean(item.findtext("description"))
            link=canonical(item.findtext("link") or "")
            try: dt=parsedate_to_datetime(item.findtext("pubDate") or "").astimezone(KST)
            except (ValueError,TypeError,OverflowError): continue
            age=now-dt
            if not title or not link or not timedelta(0)<=age<=timedelta(hours=168 if group=="external" else 48): continue
            if group in ("external","domestic") and not korean_subject(title,desc,link,group): continue
            rows.append(dict(id="news-"+hashlib.sha256(link.encode()).hexdigest()[:24],source=name,url=link,
                             originalTitle=title[:300],excerpt=desc[:330],published=dt.strftime("%Y-%m-%d %H:%M KST"),date=dt.date().isoformat()))
        return group,rows,True
    except (OSError,ValueError,ET.ParseError) as exc:
        print(f"{name} RSS 확인 실패 · {type(exc).__name__}", file=sys.stderr)
        return group,[],False


def collect(now, seen):
    specs=[(group,name,url) for group,feeds in FEEDS.items() for name,url in feeds]
    pools={group:[] for group in FEEDS}
    health=Counter()
    with ThreadPoolExecutor(max_workers=8) as workers:
        for group,rows,ok in workers.map(lambda spec:load_feed(spec,now),specs):
            pools[group].extend(rows)
            health[group]+=int(ok)
    if any(health[g]==0 for g in FEEDS):
        raise RuntimeError("분야의 모든 피드가 실패했습니다. 이번 판을 발행하지 않습니다.")
    chosen=[]
    for group,rows in pools.items():
        fresh=sorted(rows,key=lambda a:a["published"],reverse=True)
        supplied=Counter()
        for row in fresh:
            key=row["id"]; titlekey=re.sub(r"\W+","",row["originalTitle"].casefold())
            if key in seen or titlekey in seen or supplied[row["source"]]>=(1 if group=="external" else 2): continue
            section="korea" if group in ("external","domestic") else group
            row.update(section=SECTIONS[section],group=section)
            if group in ("external","domestic"): row["koreaCoverage"]="international" if group=="external" else "domestic"
            chosen.append(row);seen.update((key,titlekey));supplied[row["source"]]+=1
            if sum(supplied.values())>=3: break
    if not any(a["group"]=="korea" for a in chosen) or len({a["group"] for a in chosen}) < 2:
        raise RuntimeError("새 판을 구성할 기사 부족. 이전 판을 보존합니다.")
    return chosen
