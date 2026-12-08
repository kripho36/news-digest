"""실행 시각의 KST 판을 미리 작성한다. 07:00 이전 노출은 웹 서버에서 차단한다."""
import argparse
import json
import os
import re
import tempfile
from datetime import datetime
from pathlib import Path

from collect_news import KST, SECTIONS, collect

CATALOG=Path(__file__).with_name("catalog.json")


def translate_copy(rows):
    import torch
    from transformers import MarianMTModel, MarianTokenizer

    model_id="Helsinki-NLP/opus-mt-tc-big-en-ko"
    revision="ae8606b7b29a495f31ce679cee2007f536a3a5ce"
    torch.set_num_threads(2)
    tokenizer=MarianTokenizer.from_pretrained(model_id,revision=revision)
    model=MarianMTModel.from_pretrained(model_id,revision=revision,use_safetensors=True).eval()
    texts=[]
    for row in rows:
        desc=re.split(r"(?<=[.!?])\s+(?=[A-Z가-힣])",row["excerpt"],maxsplit=1)[0]
        texts.extend([row["originalTitle"],desc if len(desc)<=230 else ""])
    positions=[i for i,t in enumerate(texts) if t and not re.search("[가-힣]",t)]
    with torch.inference_mode():
        for start in range(0,len(positions),6):
            ix=positions[start:start+6]
            batch=tokenizer([texts[i] for i in ix],return_tensors="pt",padding=True,truncation=True,max_length=200)
            out=model.generate(**batch,num_beams=4,max_new_tokens=120)
            for i,t in zip(ix,tokenizer.batch_decode(out,skip_special_tokens=True)):
                texts[i]=t.strip()
    # 고유명사만 있는 제목은 원문임을 밝힌다. 번역이 무너지면 전체 판을 보류한다.
    usable=sum(bool(re.search("[가-힣]",t)) for t in texts[::2])
    if usable < len(rows)*0.8: raise ValueError("한국어 제목 품질 기준 미달")
    return [(title if re.search("[가-힣]",title) else "원문 제목 · "+a["originalTitle"],
             lead if re.search("[가-힣]",lead) else "") for a,title,lead in zip(rows,texts[::2],texts[1::2])]


def prepare(path, now):
    catalog=json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"schemaVersion":1,"articles":[],"editions":[]}
    day=now.date().isoformat()
    if any(e["date"]==day for e in catalog["editions"]):
        print(day,"이미 준비됨");return
    seen={a["id"] for a in catalog["articles"]}
    seen.update(re.sub(r"\W+","",a["originalTitle"].casefold()) for a in catalog["articles"])
    rows=collect(now,seen)
    copy=translate_copy(rows)
    mode="RSS 기사 소개 번역"
    groups={s:[] for s in SECTIONS}
    for row,(title,lead) in zip(rows,copy,strict=True):
        groups[row.pop("group")].append(row["id"])
        row.pop("excerpt")
        row.update(title=title,lead=lead,format="brief",importance=None)
    scheduled=now.replace(hour=7,minute=0,second=0,microsecond=0)
    ready=max(scheduled,datetime.now(KST))
    lead_rows=[next(a for a in rows if a["id"]==groups[g][0]) for g in ("korea","world","finance")]
    summary=" ".join(f"{a['lead'] or a['title']}".rstrip(".!?。") + "." for a in lead_rows)
    edition=dict(date=day,releaseAt=ready.isoformat(timespec="seconds"),preparedAt=now.isoformat(timespec="seconds"),
                 generated=ready.strftime("%Y년 %m월 %d일 %H:%M KST"),summary=summary,summaryLabel=mode,
                 keywords=[],sourceOnly=False,groups=groups,
                 internationalCount=sum(a.get("koreaCoverage")=="international" for a in rows))
    catalog["editions"].insert(0,edition)
    catalog["articles"].extend(rows)
    with tempfile.NamedTemporaryFile("w",encoding="utf-8",dir=path.parent,delete=False) as f:
        json.dump(catalog,f,ensure_ascii=False,indent=2);f.write("\n")
    os.replace(f.name,path)
    print(f"{day} 준비 완료 · {len(rows)}건 · 외신이 본 한국 {edition['internationalCount']}건 · {mode}")


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--needed",action="store_true")
    args=parser.parse_args()
    now=datetime.now(KST)
    if args.needed:
        data=json.loads(CATALOG.read_text(encoding="utf-8")) if CATALOG.exists() else {"editions":[]}
        print("false" if any(e["date"]==now.date().isoformat() for e in data["editions"]) else "true")
    else:prepare(CATALOG,now)
