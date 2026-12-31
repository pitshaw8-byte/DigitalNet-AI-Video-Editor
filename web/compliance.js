"use strict";
let complianceData=null;
const el=(tag,cls,text)=>{const n=document.createElement(tag);if(cls)n.className=cls;if(text!==undefined)n.textContent=text;return n};
function option(value,text){const n=el("option","",text);n.value=value;return n}
function labeled(container,label,control){const l=el("label","",label);container.append(l,control);return control}
function check(label,checked,attr,value){const l=el("label","check-row");const i=el("input");i.type="checkbox";i.checked=!!checked;i.dataset[attr]=value;l.append(i,el("span","",label));return l}
function field(tag,key,value,placeholder){const n=el(tag);n.dataset.right=key;if(tag==="textarea")n.rows=2;n.value=value||"";if(placeholder)n.placeholder=placeholder;return n}
function renderCompliance(data){
 complianceData=data;const state=data.state,summary=$("#compliance-summary");
 summary.classList.toggle("ready",data.ready);summary.replaceChildren(el("strong","",data.ready?"Self-check complete":"Review required · "+data.blockers.length+" outstanding"));
 summary.append(el("p","",data.platforms.map(x=>x==="youtube"?"YouTube":"TikTok").join(" + ")+" · "+(state.scope==="commercial"?"Commercial / monetization":"Non-commercial")));
 if(data.blockers.length){const list=el("ul");for(const b of data.blockers)list.append(el("li","",b));summary.append(list)}
 $("#compliance-count").textContent=data.ready?"✓":"("+data.blockers.length+")";$("#compliance-count").style.color=data.ready?"var(--accent)":"";
 $("#compliance-scope").value=state.scope;$("#disclosure").value=state.disclosure;$("#ai-note").value=state.ai_note;
 const rights=$("#rights-list");rights.replaceChildren();
 for(const a of data.assets){
  const r=a.record||{},card=el("article","asset-card");card.dataset.asset=a.id;
  const head=el("div","asset-head"),name=el("div");name.append(el("div","asset-kind",a.kind),el("strong","",a.name));
  head.append(name,el("span",a.ready?"asset-ready":"asset-pending",a.ready?"Ready":"Needs review"));card.append(head,el("div","asset-path",a.path||"Not selected"));
  const status=el("select");status.dataset.right="status";
  for(const [v,l] of [["unknown","Not established"],["owned","Created / owned by me"],["licensed","Permission or license"],["public_domain","Verified public domain"],["reviewed_exception","Reviewed legal exception"]])status.append(option(v,l));
  status.value=r.status||"unknown";labeled(card,"Rights basis",status);
  labeled(card,"License evidence / ownership notes",field("textarea","evidence",r.evidence,"License URL, agreement, original project record, or reviewed legal basis"));
  labeled(card,"Required credit / attribution",field("textarea","credit",r.credit,"Creator, track/title, link, license and required wording"));
  const cs=el("div","asset-checks");
  cs.append(check("YouTube",(r.platforms||[]).includes("youtube"),"right","youtube"),check("TikTok",(r.platforms||[]).includes("tiktok"),"right","tiktok"),check("Commercial use",r.commercial,"right","commercial"),check("Attribution required",r.attribution_required,"right","attribution_required"));
  card.append(cs,check("I verified this rights basis and its scope.",r.verified,"right","verified"));
  if(a.issues.length)card.append(el("p","hint",a.issues.join(" · ")));
  rights.append(card)
 }
 const flags=$("#sensitive-list");flags.replaceChildren();
 if(!data.flags.length)flags.append(el("p","hint","No narration keyword flags found. Review all footage and audio manually."));
 for(const f of data.flags){
  const card=el("article","flag-card");card.append(el("strong","",f.categories.join(" · ")+" — Scene/section "+f.scene),el("p","",f.text));
  if(f.source_time!==null&&f.visual!=="card"){const button=el("button","btn outline","Preview source at "+Number(f.source_time).toFixed(1)+"s");button.onclick=()=>perform(()=>start("preview",String(f.source_time)));card.append(button)}
  card.append(check("Reviewed this flagged content under applicable platform rules.",f.reviewed,"flag",f.id));flags.append(card)
 }
 const list=$("#checklist");list.replaceChildren();
 for(const [k,v] of Object.entries(data.check_labels))list.append(check(v,data.fresh&&state.checks[k],"check",k));
 $("#publication-notes").value=data.publication_notes;
 const links=$("#policy-list");links.replaceChildren();for(const [name,url] of Object.entries(data.policy_links)){const a=el("a","small",name);a.href=url;a.target="_blank";a.rel="noopener noreferrer";links.append(a)}
}
window.refreshCompliance=async function(){
 if(!current)return;
 const projectId=current.id;const d=await api("/api/compliance?id="+encodeURIComponent(projectId));
 if(current?.id===projectId){renderCompliance(d);$("#report-links").hidden=true}
};
function gather(signoff){
 const rights={};for(const card of $$(".asset-card")){
  const read=k=>card.querySelector('[data-right="'+k+'"]');
  rights[card.dataset.asset]={status:read("status").value,evidence:read("evidence").value,credit:read("credit").value,platforms:["youtube","tiktok"].filter(k=>read(k).checked),commercial:read("commercial").checked,attribution_required:read("attribution_required").checked,verified:read("verified").checked}
 }
 const checks={};$$("[data-check]").forEach(n=>checks[n.dataset.check]=n.checked);
 return {id:current.id,rights,scope:$("#compliance-scope").value,disclosure:$("#disclosure").value,ai_note:$("#ai-note").value,checks,reviewed:$$("[data-flag]:checked").map(n=>n.dataset.flag),signoff}
}
async function persistCompliance(signoff){
 if(!current)return;
 if(dirty){await save(true);await window.refreshCompliance();throw Error("Project changed. Review refreshed media and checklist before confirming.")}
 const data=await api("/api/compliance/save",gather(signoff));renderCompliance(data);$("#report-links").hidden=true;
 toast(signoff?(data.ready?"Current self-check saved. Ready to export.":"Review saved; outstanding items remain."):"Rights register saved. Complete the review checklist.")
}
$("#refresh-compliance").onclick=()=>perform(async()=>{if(dirty)await save(true);await window.refreshCompliance();toast("Asset register refreshed")});
$("#save-rights").onclick=()=>perform(()=>persistCompliance(false));
$("#confirm-compliance").onclick=()=>perform(()=>persistCompliance(true));
$("#copy-notes").onclick=()=>perform(async()=>{if(!$("#publication-notes").value){toast("Save attribution or AI disclosure first.",true);return}if(navigator.clipboard)await navigator.clipboard.writeText($("#publication-notes").value);else{$("#publication-notes").select();document.execCommand("copy")}toast("Publication notes copied")});
$("#make-report").onclick=()=>perform(async()=>{if(dirty)await save(true);const d=await api("/api/compliance/report",{id:current.id});$("#report-html").href=media("report",true,d.profile,"draft");$("#report-json").href=media("report-json",true,d.profile,"draft");$("#report-links").hidden=false;toast("Report generated: "+d.result)});
