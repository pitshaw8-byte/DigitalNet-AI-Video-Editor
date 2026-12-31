"""Project-level rights register and preflight. Not a legal or platform approval engine."""
from pathlib import Path
from datetime import datetime, timezone
import hashlib, html, json, re
import subtitles
from common import write_json, PROFILES, plan_basis, ffprobe

POLICY_LINKS = {
    "YouTube monetization": "https://support.google.com/youtube/answer/1311392",
    "YouTube copyright": "https://support.google.com/youtube/answer/2797449",
    "YouTube AI disclosure": "https://support.google.com/youtube/answer/14328491",
    "TikTok intellectual property": "https://t.tiktok.com/legal/page/global/copyright-policy/en",
    "TikTok AI-generated content": "https://support.tiktok.com/en/using-tiktok/creating-videos/ai-generated-content",
    "TikTok music": "https://support.tiktok.com/en/business-and-creator/creator-and-business-accounts/commercial-use-of-music-on-tiktok"
}
CHECKS = {
    "original":"I reviewed the script and added my own meaningful commentary or original value.",
    "visual":"I reviewed source visuals, individual scenes, and sensitive content in the planned edit.",
    "subtitles":"I reviewed caption wording, timing and layout, and will not obscure ownership marks.",
    "audio":"I reviewed audio rights, narration voice/model terms and any background audio.",
    "credits":"I verified required attribution and license terms.",
    "platform":"I reviewed the target platform's current posting and monetization rules.",
    "metadata":"I prepared accurate title/description, age/audience settings and any AI disclosure."
}
CATEGORIES = {
    "Violence / injury":r"\b(kill(?:ed|ing)?|murder|blood|gore|shoot(?:ing|s)?|gun|stab(?:bed|bing)?|weapon|death|corpse|suicide|self.harm|injur\w*|tortur\w*)\b",
    "Sexual / nudity":r"\b(nudity|nude|sexual|sex|porn\w*|explicit|rape|assault)\b",
    "Substances":r"\b(drug\w*|cocaine|heroin|meth|alcohol|overdose|intoxicat\w*)\b",
    "Hate / harassment":r"\b(hate|racis\w*|bully\w*|harass\w*|slur)\b",
    "Danger / child safety":r"\b(child\w*|minor\w*|danger\w*|stunt|abuse|explo\w*)\b"
}
def now(): return datetime.now(timezone.utc).isoformat(timespec="seconds")
def digest(value): return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
def get_state(p):
    f=p/"compliance.json"
    if not f.is_file(): return {"rights":{},"reviewed":[],"checks":{},"disclosure":"undecided","ai_note":"","scope":"commercial","review_signature":""}
    data=json.loads(f.read_text(encoding="utf-8")); default=get_state_missing();default.update(data);return default
def get_state_missing(): return {"rights":{},"reviewed":[],"checks":{},"disclosure":"undecided","ai_note":"","scope":"commercial","review_signature":""}
def file_asset(path,kind):
    p=Path(path).expanduser().resolve()
    try:
        st=p.stat();fingerprint={"size":st.st_size,"mtime_ns":st.st_mtime_ns}
        exists=p.is_file()
    except OSError: fingerprint={};exists=False
    key=digest([kind,str(p),fingerprint])[:24]
    return {"id":key,"kind":kind,"name":p.name,"path":str(p),"exists":exists,"fingerprint":fingerprint}
def assets(cfg,script):
    a=[]
    if cfg["CONTENT_MODE"]!="original":
        if cfg["MOVIE_PATH"]: a.append(file_asset(cfg["MOVIE_PATH"],"Source video"))
        else: a.append({"id":"missing-video","kind":"Source video","name":"Choose a video","path":"","exists":False,"fingerprint":{}})
    for k,kind in (("LOGO_PATH","Logo"),("BANNER_PATH","Banner")):
        if cfg[k]:a.append(file_asset(cfg[k],kind))
    if cfg["SUBTITLE_MODE"]=="my_srt" and cfg["MYANMAR_SRT_PATH"]:
        a.append(file_asset(cfg["MYANMAR_SRT_PATH"],"Imported subtitle text"))
    if cfg["BGM_DIR"]:
        p=Path(cfg["BGM_DIR"])
        if p.is_dir():
            # Engine reads the same extensions. Account for every candidate, even if mood selection uses only some.
            tracks=sorted(set(p.glob("*.wav"))|set(p.glob("*.mp3")))
            if not tracks:a.append({"id":"empty-bgm","kind":"Background audio","name":"No WAV / MP3 found","path":str(p),"exists":False,"fingerprint":{}})
            else:a.extend(file_asset(x,"Background audio") for x in tracks)
        else:a.append({"id":"missing-bgm","kind":"Background audio","name":"Folder unavailable","path":str(p),"exists":False,"fingerprint":{}})
    a.append({"id":digest(["script",script])[:24],"kind":"Narration script","name":"Narration text","path":"narration.txt","exists":bool(script.strip()),"fingerprint":{"sha256":hashlib.sha256(script.encode()).hexdigest()}})
    if cfg["CONTENT_MODE"]!="source":
        a.append({"id":digest(["cards",script,cfg["CARD_TITLE"],cfg["CARD_STYLE"]])[:24],"kind":"Original graphics","name":"Locally generated review cards","path":"generated cards","exists":True,"fingerprint":{"generator":"digitalnet-card-v2"}})
    return a
def flags(script,plan=None):
    # Text-only triage, not image/audio classification. Full visual review is mandatory separately.
    if plan and isinstance(plan.get("scenes"),list):
        rows=[(i+1,s.get("text",""),s.get("movie_start"),s.get("visual","source")) for i,s in enumerate(plan["scenes"])]
    else:
        rows=[(i+1,s.strip(),None,None) for i,s in enumerate(re.split(r"(?<=[.!?])\s+|\n+",script)) if s.strip()]
    out=[]
    for i,text,t,visual in rows:
        found=[category for category,pattern in CATEGORIES.items() if re.search(pattern,text,re.I)]
        if found:out.append({"id":digest([i,text,t,visual,found])[:24],"scene":i,"text":text[:300],"source_time":t,"visual":visual,"categories":found})
    return out
def plan_data(p):
    f=p/"scene_plan.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.is_file() else None
def preflight(p,cfg,script,state=None):
    state=state or get_state(p)
    items=assets(cfg,script)
    plan=plan_data(p)
    fs=flags(script,plan)
    platforms=PROFILES[cfg["OUTPUT_PROFILE"]]["platforms"]
    # All relevant settings/current file fingerprints and reviewed scene choices invalidate manual signoff.
    cap=subtitles.existing(p,cfg,script) if cfg["SUBTITLE_MODE"]!="en" else None
    capmeta=cap["meta"] if cap else None
    sig=digest([capmeta,cfg,script,[i["id"] for i in items],plan,state.get("scope"),state.get("disclosure"),state.get("ai_note"),state.get("rights")])
    fresh=state.get("review_signature")==sig
    blockers=[]; credits=[]; audio_ok=True
    if cfg["SUBTITLE_MODE"]!="en" and not cap: blockers.append("Analyze scenes to generate current Myanmar subtitles, then review them in Style & audio.")
    for a in items:
        record=state["rights"].get(a["id"],{})
        problems=[]
        if not a["exists"]: problems.append("Missing media or narration")
        if record.get("status") not in ("owned","licensed","public_domain","reviewed_exception"):problems.append("Rights basis not recorded")
        if not record.get("evidence","").strip():problems.append("Evidence / rights notes missing")
        if not record.get("verified"):problems.append("User verification required")
        if not set(platforms).issubset(set(record.get("platforms",[]))):problems.append("Selected platform not covered")
        if state.get("scope")=="commercial" and not record.get("commercial"):problems.append("Commercial use not confirmed")
        if record.get("attribution_required") and not record.get("credit","").strip():problems.append("Required credit missing")
        a["record"]=record; a["issues"]=problems; a["ready"]=not problems
        if problems:blockers.append(a["name"]+": "+"; ".join(problems))
        if a["kind"]=="Background audio" and problems:audio_ok=False
        if record.get("credit","").strip():credits.append(record["credit"].strip())
    # Approval must follow actual plan generation. A new plan or edit invalidates signoff.
    if not plan:blockers.append("Analyze scenes and review the generated plan before export.")
    elif plan.get("basis")!=plan_basis(cfg,script):blockers.append("Scene plan is stale. Analyze scenes again for current source and narration.")
    if not fresh: blockers.append("Review signoff is missing or out of date. Save the checklist again after changes.")
    reviewed=set(state.get("reviewed",[]))
    for f in fs:
        f["reviewed"]=fresh and f["id"] in reviewed
        if not f["reviewed"]:blockers.append(f"Review sensitive text flag: scene/section {f['scene']}.")
    for k,label in CHECKS.items():
        if not fresh or not state.get("checks",{}).get(k):blockers.append(label)
    if state.get("disclosure") not in ("required","not_required"):blockers.append("Decide whether an AI label is required.")
    if not state.get("ai_note","").strip():blockers.append("Record AI disclosure reason or planned label.")
    caption=("AI-assisted / AI-generated content. "+state["ai_note"].strip() if state.get("disclosure")=="required" else "")
    credit_text="\n".join(dict.fromkeys(credits))
    return {"ready":not blockers,"blockers":blockers,"assets":items,"flags":fs,"audio_ready":audio_ok,"state":state,
            "fresh":fresh,"signature":sig,"platforms":platforms,"check_labels":CHECKS,"caption":caption,
            "attribution":credit_text,"publication_notes":"\n\n".join(x for x in (caption,credit_text) if x),
            "subtitle_metadata":capmeta,"plan_ready":bool(plan),"policy_links":POLICY_LINKS,
            "notice":"Human self-check only. Text flags do not inspect video/audio. No copyright clearance, Content ID match, platform approval or earnings guarantee."}
def save_state(p,cfg,script,body):
    old=get_state(p); current_ids={a["id"] for a in assets(cfg,script)}
    submitted=body.get("rights",{})
    if not isinstance(submitted,dict):raise ValueError("Invalid rights register.")
    rights={k:v for k,v in old.get("rights",{}).items() if k in current_ids}
    for k,rec in submitted.items():
        if k not in current_ids or not isinstance(rec,dict):continue
        status=rec.get("status","unknown")
        if status not in ("unknown","owned","licensed","public_domain","reviewed_exception"):raise ValueError("Invalid rights basis.")
        platforms=rec.get("platforms",[])
        if not isinstance(platforms,list) or any(x not in ("tiktok","youtube") for x in platforms):raise ValueError("Invalid platform scope.")
        rights[k]={"status":status,"evidence":str(rec.get("evidence",""))[:1500],"credit":str(rec.get("credit",""))[:1500],
                  "platforms":sorted(set(platforms)),"commercial":rec.get("commercial") is True,
                  "attribution_required":rec.get("attribution_required") is True,"verified":rec.get("verified") is True}
    scope=body.get("scope","commercial")
    disclosure=body.get("disclosure","undecided")
    if scope not in ("commercial","noncommercial") or disclosure not in ("undecided","required","not_required"):raise ValueError("Invalid readiness settings.")
    valid_flags={x["id"] for x in flags(script,plan_data(p))}
    state={"rights":rights,"scope":scope,"disclosure":disclosure,"ai_note":str(body.get("ai_note",""))[:1500],
           "checks":{k:body.get("checks",{}).get(k) is True for k in CHECKS},
           "reviewed":[x for x in body.get("reviewed",[]) if x in valid_flags],"review_signature":"","saved_at":now()}
    # Only explicit review confirmation stamps the current content. Rights-only saves never approve checks.
    if body.get("signoff") is True: state["review_signature"]=preflight(p,cfg,script,state)["signature"]
    write_json(p/"compliance.json",state);return preflight(p,cfg,script,state)

def report(p,name,cfg,script,output=None,snapshot=None):
    x=snapshot or preflight(p,cfg,script)
    profile=cfg["OUTPUT_PROFILE"]
    data={"schema":"digitalnet-compliance-v2","created_at":now(),"project":name,"profile":profile,
          "result":"Self-check complete" if x["ready"] else "Review required","output":output,
          "notice":x["notice"],"platforms":x["platforms"],"scope":x["state"]["scope"],"assets":x["assets"],
          "flags":x["flags"],"checks":x["state"]["checks"],"signoff_current":x["fresh"],"blockers":x["blockers"],
          "disclosure":x["state"]["disclosure"],"ai_note":x["state"]["ai_note"],"publication_notes":x["publication_notes"],
          "subtitle_mode":cfg["SUBTITLE_MODE"],"subtitle_metadata":x.get("subtitle_metadata"),"sources":POLICY_LINKS}
    if output:
        f=p/output
        data["export_metadata"]={"file":output,"bytes":f.stat().st_size,**ffprobe(f)}
    basename="compliance_"+profile+("_export" if output else "_draft")
    write_json(p/(basename+".json"),data)
    esc=lambda s:html.escape(str(s))
    rows="".join("<tr>"+"".join("<td>"+esc(v)+"</td>" for v in (a["kind"],a["name"],a["record"].get("status","unknown"),", ".join(a["record"].get("platforms",[])),a["record"].get("evidence",""),a["record"].get("credit",""),"Ready" if a["ready"] else "; ".join(a["issues"])))+"</tr>" for a in x["assets"])
    flagrows="".join(f'<li>Scene/section {esc(f["scene"])} — {esc(", ".join(f["categories"]))}: {esc(f["text"])} — {"Reviewed" if f["reviewed"] else "Pending"}</li>' for f in x["flags"])
    blockers="".join("<li>"+esc(b)+"</li>" for b in x["blockers"]) or "<li>No unresolved items in this local self-check.</li>"
    links="".join(f'<li><a href="{esc(url)}">{esc(label)}</a></li>' for label,url in POLICY_LINKS.items())
    checkrows="".join(f'<li>{"Confirmed" if x["fresh"] and x["state"]["checks"].get(k) else "Pending"} — {esc(v)}</li>' for k,v in CHECKS.items())
    technical=data.get("export_metadata",{})
    technical_text=(f"{technical['width']} × {technical['height']} · {technical['duration']:.2f}s · {technical['bytes']/1024/1024:.2f} MB" if technical else "Draft: no export media attached")
    page=f"""<!doctype html><html lang="en"><meta charset="utf-8"><title>DigitalNet compliance report</title><style>body{{font:15px system-ui;margin:40px auto;max-width:1150px;padding:0 20px;color:#172739}}h1{{font-size:32px}}h2{{margin-top:30px}}.note{{background:#fff2d7;padding:15px;border-radius:8px}}table{{border-collapse:collapse;width:100%;font-size:12px;table-layout:fixed;overflow-wrap:anywhere}}th,td{{border:1px solid #ccd5df;padding:8px;text-align:left;vertical-align:top}}th{{background:#e9f2f1}}pre{{white-space:pre-wrap;overflow-wrap:anywhere;background:#f2f5f7;padding:14px}}@media print{{body{{margin:0}}table{{font-size:10px}}}}</style><h1>DigitalNet · Compliance report</h1><p>{esc(name)} · {esc(profile)} · {esc(data['created_at'])}</p><p class="note"><strong>{esc(data['result'])}</strong><br>{esc(data['notice'])}</p><p>Platforms: {esc(", ".join(x["platforms"]))} · Use: {esc(data['scope'])} · Video: {esc(output or "Not rendered / draft report")}</p><p>{esc(technical_text)}</p><h2>Asset rights</h2><table><thead><tr><th>Kind</th><th>Asset</th><th>Basis</th><th>Platforms</th><th>Evidence</th><th>Credit</th><th>Review</th></tr></thead><tbody>{rows}</tbody></table><h2>Sensitive text review</h2><ul>{flagrows or "<li>No keyword flags; manual visual/audio review still required.</li>"}</ul><h2>Checklist</h2><ul>{checkrows}</ul><h2>Outstanding items</h2><ul>{blockers}</ul><h2>AI disclosure & publication notes</h2><p>Decision: {esc(data['disclosure'])} · {esc(data['ai_note'])}</p><pre>{esc(data['publication_notes'])}</pre><h2>Official policy references</h2><ul>{links}</ul><p>Review the current policies at upload. This report is a private workflow record, not a legal opinion or platform authorization.</p></html>"""
    (p/(basename+".html")).write_text(page,encoding="utf-8")
    return data
