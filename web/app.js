"use strict";
const $=s=>document.querySelector(s), $$=s=>[...document.querySelectorAll(s)];
const token=$('meta[name="dn-token"]').content;
let current=null, plan=null, dirty=false, subtitleDirty=false, latestStatus=null, toastTimer, loading=false;
async function api(path,body){
  const opts={headers:{"X-DN-Token":token}};
  if(body!==undefined){opts.method="POST";opts.headers["Content-Type"]="application/json";opts.body=JSON.stringify(body)}
  const res=await fetch(path,opts); const out=await res.json(); if(!res.ok)throw Error(out.error||"Request failed");return out;
}
function media(name,download=false,profile=current?.settings.OUTPUT_PROFILE,kind="draft"){return "/media/"+name+"?id="+encodeURIComponent(current.id)+"&token="+encodeURIComponent(token)+(download?"&download=1":"")+"&profile="+encodeURIComponent(profile||"custom")+"&kind="+encodeURIComponent(kind)+"&v="+Date.now()}
function contentControls(){
 if(!current)return;
 const cfg=current.settings,original=cfg.CONTENT_MODE==="original",custom=cfg.OUTPUT_PROFILE==="custom";
 $("#source-controls").hidden=original;$("#range-controls").hidden=original;
 $("#card-controls").hidden=cfg.CONTENT_MODE==="source";$("#card-interval").hidden=cfg.CONTENT_MODE!=="mixed";
 if(!custom){cfg.OUTPUT_FORMAT=cfg.OUTPUT_PROFILE==="youtube_long"?"16:9":"9:16"}
 if(original&&cfg.OUTPUT_FORMAT==="source")cfg.OUTPUT_FORMAT="9:16";
 setFormat(cfg.OUTPUT_FORMAT);
 $$("#format-options button").forEach(b=>b.disabled=!custom||!!latestStatus?.running||original&&b.dataset.format==="source");
 $('[data-setting="OUTPUT_FPS"]').disabled=!!latestStatus?.running;
 $('[data-setting="FIT_MODE"]').disabled=original||!!latestStatus?.running;
 $('[data-setting="OUTPUT_FPS"]').value=cfg.OUTPUT_FPS;
}
function styleControls(){
 if(!current)return;
 const cfg=current.settings,locked=!!latestStatus?.running&&latestStatus.project===current.id;
 $("#my-model").hidden=cfg.SUBTITLE_MODE!=="my_auto";$("#my-import").hidden=cfg.SUBTITLE_MODE!=="my_srt";
 $('[data-setting="LOGO_PATH"]').disabled=locked||cfg.USE_BRAND_LOGO;
 $('[data-target="LOGO_PATH"]').disabled=locked||cfg.USE_BRAND_LOGO;
 $("#subtitle-editor").disabled=locked||cfg.SUBTITLE_MODE==="en";
 $("#load-subtitles").disabled=locked;$("#save-subtitles").disabled=locked||cfg.SUBTITLE_MODE==="en";
}
async function loadSubtitles(){
 if(!current)return;const id=current.id;const d=await api("/api/subtitles?id="+id);if(current?.id!==id)return;
 subtitleDirty=false;$("#subtitle-editor").value=d.text||"";$("#subtitle-status").textContent=d.meta?"Current track · "+d.meta.source:"No current track. Analyze scenes first.";
}
$("#subtitle-editor").oninput=()=>{subtitleDirty=true;$("#subtitle-status").textContent="Unsaved caption edits — click Save caption edits."};
$("#load-subtitles").onclick=()=>perform(async()=>{if(subtitleDirty&&!confirm("Discard unsaved caption edits?"))return;if(dirty)await save(true);await loadSubtitles()});
$("#save-subtitles").onclick=()=>perform(async()=>{if(dirty)await save(true);const d=await api("/api/subtitles/save",{id:current.id,text:$("#subtitle-editor").value});subtitleDirty=false;$("#subtitle-editor").value=d.text;$("#subtitle-status").textContent="Saved · "+d.meta.source;toast("Caption edits saved; review Compliance again.");if(window.refreshCompliance)await window.refreshCompliance()});
function showCard(){autoFrame.cancel();const v=$("#output-video");v.pause();v.hidden=true;$("#preview-placeholder").hidden=true;const img=$("#preview-image");img.hidden=false;img.src=media("card")}

function toast(message,error=false){let t=$("#toast");t.textContent=message;t.classList.toggle("error",error);t.hidden=false;clearTimeout(toastTimer);toastTimer=setTimeout(()=>t.hidden=true,6500)}
async function perform(fn){try{await fn()}catch(e){toast(e.message,true)}}
function markDirty(){if(loading||!current)return;dirty=true;$("#save-state").textContent="Unsaved changes";$("#save-state").classList.add("dirty")}
function setFormat(format){
 current.settings.OUTPUT_FORMAT=format;
 $$("#format-options button").forEach(b=>b.classList.toggle("selected",b.dataset.format===format));
 if(!$("#output-video").hidden)return;
 if(!$("#preview-image").hidden&&$("#preview-image").src.startsWith("blob:"))return;
 $("#preview-frame").style.aspectRatio="";
 $("#preview-format").textContent=format;
 $("#preview-frame").className="preview-frame"+({"16:9":" wide","1:1":" square-format","source":" original"}[format]||"");
}
function getBody(){return {id:current.id,name:$("#project-name").value,settings:{...current.settings},script:$("#script").value}}
function wordCount(){const words=$("#script").value.replace(/\[\d+:\d+(?::\d+)?\]/g,"").trim().split(/\s+/).filter(Boolean).length;$("#wordcount").textContent=words+" words";let seconds=Math.round(words/(2.3*(current?.settings.VOICE_SPEED||1)));$("#estimate").textContent="Estimated "+Math.floor(seconds/60)+":"+String(seconds%60).padStart(2,"0")}
function framing(reset=false){
 const c=current.settings;
 if(reset){delete c.PORTRAIT_WIDTH;delete c.PORTRAIT_LAYOUT}
 if(["tiktok","youtube_shorts"].includes(c.OUTPUT_PROFILE)&&c.CONTENT_MODE!=="original"){
   if(!c.PORTRAIT_LAYOUT||c.PORTRAIT_LAYOUT==="caption"){
     c.PORTRAIT_LAYOUT="speaker_9x16";c.PORTRAIT_WIDTH=c.PORTRAIT_WIDTH||1080;c.FIT_MODE="cover";
   }
   $('[data-setting="FIT_MODE"]').value=c.FIT_MODE;
 }
}
function applyFields(){
 framing();
 loading=true;$("#project-name").value=current.name;$("#project-name").title=current.name;$("#script").value=current.script;
 $$("[data-setting]").forEach(el=>{const x=current.settings[el.dataset.setting];if(el.type==="checkbox")el.checked=!!x;else el.value=x});
 contentControls();styleControls();$("#bgm-value").textContent=Math.round(current.settings.BGM_VOLUME*100)+"%";wordCount();loading=false;dirty=false;$("#save-state").textContent="Saved";$("#save-state").classList.remove("dirty");
}
function selectedExport(){
 const list=current?.exports||[];return list.find(x=>x.profile===$("#export-select").value)||list[0]
}
function exportLinks(){
 const exp=selectedExport();if(!exp)return;
 $("#download-output").href=media("video",true,exp.profile);
 $("#download-srt").href=media("srt",true,exp.profile);$("#download-srt").hidden=!exp.srt;
 $("#download-export-report").href=media("report",true,exp.profile,"export");$("#download-export-report").hidden=!exp.report;
}
function showMedia(data){
 if(!current||data.id!==current.id)return;
 current.preview=data.preview;current.output=data.output;current.plan=data.plan;current.srt=data.srt;current.exports=data.exports||[];
 $("#output-video").pause();$("#output-video").hidden=true;autoFrame.queue(0);
 const select=$("#export-select");select.replaceChildren();for(const exp of current.exports){const op=document.createElement("option");op.value=exp.profile;op.textContent=exp.label;select.append(op)}
 if(current.exports.some(e=>e.profile===current.settings.OUTPUT_PROFILE))select.value=current.settings.OUTPUT_PROFILE;
 $("#output-actions").hidden=!current.exports.length;exportLinks();
 $("#download-log").href=media("log",true);
}
$("#export-select").onchange=()=>{exportLinks();$("#output-video").pause();$("#output-video").hidden=true;autoFrame.queue(0)};
function filterProjects(){
 const term=$("#dn-find").value.trim().toLowerCase();
 let count=0;
 for(const row of $("#projects").children){
   row.hidden=!row.title.toLowerCase().includes(term);
   if(!row.hidden)count++;
 }
 $("#dn-none").hidden=!term||count>0;
}
async function projects(){const data=await api("/api/projects");const root=$("#projects");root.replaceChildren();for(const p of data){const b=document.createElement("button");b.className="project-button"+(current?.id===p.id?" active":"");const i=document.createElement("span");i.className="project-icon";i.innerHTML='<svg class="dn-icon" aria-hidden="true" viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M3 4h18v16H3z M7 4v16 M17 4v16 M3 9h4 M3 15h4 M17 9h4 M17 15h4"/></svg>';b.title=p.name;const label=document.createElement("span");label.className="project-label";label.textContent=p.name;label.dataset.date=new Date(p.modified*1000).toLocaleDateString("en-GB",{day:"numeric",month:"short",year:"numeric"});b.append(i,label);b.onclick=()=>perform(async()=>{await openProject(p.id);$("#recent-projects").hidePopover()});root.append(b)}filterProjects();return data}
async function openProject(id,force=false){
 if(!force&&(dirty||subtitleDirty||window.seriesUnsaved?.())&&!confirm("Discard unsaved changes to this project?"))return;
 autoFrame.cancel();autoFrame.setParts(current?.id,[]);current=await api("/api/project?id="+encodeURIComponent(id));$("#part-board").hidden=true;$("#empty").hidden=true;$("#editor").hidden=false;applyFields();autoFrame.source();showMedia(current);plan=null;renderPlan();await projects();if(current.plan)await loadPlan();await probe();await loadSubtitles();applyStatus(latestStatus);if(window.refreshCompliance)await window.refreshCompliance();if(window.refreshSeries)await window.refreshSeries(true);window.flowReset?.();
}
function mediaFacts(info){
 const s=Math.round(info.duration),tracks=info.audio_tracks.map((a,i)=>(i+1)+". "+a.language+" / "+a.codec);
 return [info.width+" × "+info.height,info.codec,Math.floor(s/60)+"m "+s%60+"s",tracks.length?tracks.length+" audio · "+tracks.join(", "):"No audio · enable Visual AI"].join(" · ");
}
async function probe(){if(current?.settings.CONTENT_MODE==="original"){$("#source-info").textContent="Original graphics mode.";return}const src=current?.settings.MOVIE_PATH;if(!src){$("#source-info").textContent="MP4, MKV, MOV and other FFmpeg-supported video files.";return}try{const info=await api("/api/probe?id="+current.id);if(current.settings.MOVIE_PATH!==src)return;$("#source-info").textContent=mediaFacts(info);$("#raw-info").textContent=mediaFacts(info)}catch{$("#source-info").textContent="Save project to inspect source media."}}
async function save(silent=false){if(!current)return;if(latestStatus?.running&&latestStatus.project===current.id)throw Error("Stop the active job before saving.");current=await api("/api/save",getBody());contentControls();styleControls();dirty=false;$("#save-state").textContent="Saved";$("#save-state").classList.remove("dirty");await projects();await probe();if(!silent)toast("Project saved")}
async function start(mode,previewTime){
 if(!current)throw Error("Create a project first.");
 if(latestStatus?.running)throw Error("Another job is already running.");
 if(subtitleDirty&&mode!=="preview")throw Error("Save or reload your subtitle edits before analyzing or exporting.");
 const body={...getBody(),mode,preview_time:previewTime||$("#preview-time").value,force:$("#force").checked};
 try{await api("/api/start",body)}catch(e){if(e.message.includes("Preflight blocked")){openRights();}throw e}
 latestStatus={running:true,project:current.id,stage:"starting",percent:0,message:"Starting "+mode,mode,logs:[]};
 dirty=false;$("#save-state").textContent="Saved";$("#save-state").classList.remove("dirty");$("#force").checked=false;
 toast(mode==="preview"?"Rendering preview…":mode==="plan"?"Analyzing narration and scenes…":"Export started");
 await poll();
}
function updateControls(){
 const running=!!latestStatus?.running; const locked=running&&latestStatus.project===current?.id;
 ["#save","#render","#preview","#plan","#render-reviewed","#save-plan","#import-script","#ai-draft"].forEach(s=>{$(s).disabled=!current||(["#save","#save-plan","#import-script","#ai-draft"].includes(s)?locked:running)});
 $("#stop").disabled=!running;$("#project-name").disabled=locked;$("#script").disabled=locked;$$("[data-setting],[data-pick],[data-format],#force").forEach(el=>el.disabled=locked);contentControls();styleControls();$("#preview-card").disabled=locked;if(window.seriesButtons)window.seriesButtons();
}
function applyStatus(st){
 if(!st){updateControls();return}document.querySelector(".activity").hidden=st.stage==="idle"&&!st.running&&!st.logs?.length;
 $("#percent").textContent=Math.round(st.percent)+"%";$("#progress-bar").style.width=Math.max(0,Math.min(100,st.percent))+"%";
 const other=st.project&&current?.id!==st.project;$("#activity-message").textContent=(other?"Another project: ":"")+st.message;
 const stages=["voice","match","render","compose"];const at=stages.indexOf(st.stage);
 $$(".stages span").forEach((el,i)=>{el.classList.toggle("active",i===at);el.classList.toggle("done",(at>=0&&i<at)||(st.stage==="complete"&&["render","reviewed"].includes(st.mode)))});
 let log=$("#log");const near=log.scrollTop+log.clientHeight>=log.scrollHeight-40;log.textContent=st.logs.join("\n");if(near)log.scrollTop=log.scrollHeight;
 if(st.stage==="error")$("#log-details").open=true;
 updateControls()
}
async function poll(){
 try{const st=await api("/api/status");const was=latestStatus;latestStatus=st;applyStatus(st);window.checkParts?.(st,was);
 if(was?.running&&!st.running&&current&&st.project===current.id){
   
   const result=await api("/api/project?id="+current.id);
   if(result.id===current?.id){if(st.mode==="portrait"){await window.refreshCopy();toast(st.message,st.stage==="error");return}if(st.mode.startsWith("series_")&&window.refreshSeries){await window.refreshSeries(true);toast(st.message,st.stage==="error");return}showMedia(result);if(result.plan&&st.mode!=="preview"){await loadPlan();await loadSubtitles();}if(window.refreshCompliance&&st.mode!=="preview")await window.refreshCompliance();if(st.stage==="complete")toast(st.message);else if(st.stage==="error")toast(st.message,true)}
 }
 }catch(e){console.warn(e)}
}
async function setup(show=true){
 const c=await api("/api/capabilities");$("#system-status").textContent=c.ffmpeg&&c.ai?"System ready":(!c.ffmpeg?"FFmpeg setup required":"AI setup required");$("#status-dot").classList.toggle("good",c.ffmpeg&&c.ai);
 const root=$("#setup-content");root.replaceChildren();for(const [name,ok] of Object.entries({FFmpeg:c.ffmpeg,"AI engine":c.ai,"Edge TTS client":c.edge_installed,"Whisper automatic transcription":c.modules.faster_whisper})){const row=document.createElement("div");row.className="setup-row";const l=document.createElement("span");l.textContent=name;const r=document.createElement("strong");r.className=ok?"setup-ok":"setup-miss";r.textContent=ok?"Installed":"Not installed";row.append(l,r);root.append(row)}
 const p=document.createElement("p");p.className="hint";p.textContent="Python "+c.python+". Run Setup_Windows.bat to install missing dependencies. Close and reopen the dashboard after installing FFmpeg or Python packages.";root.append(p);if(show&&!$("#setup-dialog").open)$("#setup-dialog").showModal()
}
async function loadPlan(){if(!current)return;try{const data=await api("/api/plan?id="+current.id);plan=data;renderPlan()}catch{plan=null;renderPlan()}}
function renderPlan(){
 const root=$("#review-body");root.replaceChildren();$("#review-actions").hidden=!plan;$("#plan-count").textContent=plan?"("+plan.scenes.length+")":"";
 if(!plan){const box=document.createElement("div");box.className="mini-empty";box.textContent="No scene plan yet.";root.append(box);return}
 const list=document.createElement("div");list.className="scene-list";
 plan.scenes.forEach((scene,i)=>{
  const card=document.createElement("article");card.className="scene";
  const head=document.createElement("div");head.className="scene-head";const name=document.createElement("strong");name.textContent="Scene "+(i+1)+" · "+scene.duration.toFixed(2)+"s";
  const score=document.createElement("span");score.textContent=scene.visual==="card"?"Original visual":"Similarity "+Number(scene.clip_score).toFixed(2)+(scene.needs_review?" · Review":"");if(scene.needs_review&&scene.visual!=="card")score.className="flag";
  head.append(name,score);const p=document.createElement("p");p.textContent=scene.text;const time=document.createElement("div");time.className="scene-time";
  const mode=document.createElement("select");mode.dataset.visual=i;
  const modes=current.settings.CONTENT_MODE==="mixed"?["source","card"]:current.settings.CONTENT_MODE==="original"?["card"]:["source"];
  for(const type of modes){const opt=document.createElement("option");opt.value=type;opt.textContent=type==="card"?"Original graphic":"Source footage";mode.append(opt)}
  mode.value=scene.visual||modes[0];if(!mode.value)mode.value=modes[0];
  const label=document.createElement("label");label.textContent="Source (s)";const input=document.createElement("input");input.type="number";input.min="0";input.step=".1";input.value=scene.movie_start;input.dataset.scene=i;
  const update=()=>{input.hidden=mode.value==="card";label.hidden=input.hidden;};mode.onchange=update;update();
  const b=document.createElement("button");b.className="btn outline";b.textContent="Preview";b.onclick=()=>perform(async()=>{
    await savePlan(true);
    if(mode.value==="card"){if(dirty)await save(true);await api("/api/visual",{id:current.id,text:scene.text});showCard()}
    else {$("#preview-time").value=input.value;autoFrame.queue(0)}
  });time.append(mode,label,input,b);card.append(head,p,time);list.append(card)
 });root.append(list)
}
async function savePlan(silent=false){if(!plan)throw Error("No scene plan.");const starts=$$("input[data-scene]").map(el=>{if(el.value.trim()==="")throw Error("Enter every scene start time.");return Number(el.value)});const visuals=$$("select[data-visual]").map(el=>el.value);await api("/api/edit-plan",{id:current.id,signature:plan.signature,starts,visuals});if(!silent){toast("Scene choices saved; review compliance again");await loadPlan();if(window.refreshCompliance)await window.refreshCompliance()}}

$$("[data-setting]").forEach(el=>el.addEventListener("input",()=>{if(!current)return;const key=el.dataset.setting;current.settings[key]=el.type==="checkbox"?el.checked:typeof current.settings[key]==="number"?Number(el.value):el.value;markDirty();
 if(key==="OUTPUT_PROFILE"){framing(true);window.resetFrame?.()}
 if(key==="FIT_MODE"&&["tiktok","youtube_shorts"].includes(current.settings.OUTPUT_PROFILE)){
   current.settings.PORTRAIT_LAYOUT=el.value==="cover"?"speaker_9x16":"contain";
   current.settings.PORTRAIT_WIDTH=current.settings.PORTRAIT_WIDTH||1080;window.resetFrame?.()
 }
 if(key==="MOVIE_PATH"){$("#auto-raw").value=el.value;$("#raw-info").textContent="Save to inspect the selected video."}if(key==="BGM_VOLUME")$("#bgm-value").textContent=Math.round(el.value*100)+"%";if(key==="VOICE_SPEED")wordCount();if(["OUTPUT_PROFILE","CONTENT_MODE"].includes(key))contentControls();if(["SUBTITLE_MODE","USE_BRAND_LOGO"].includes(key)){if(key==="USE_BRAND_LOGO"&&!el.checked){current.settings.LOGO_PATH="";$('[data-setting="LOGO_PATH"]').value=""}styleControls()}}));
$$("[data-format]").forEach(b=>b.onclick=()=>{setFormat(b.dataset.format);markDirty()});
$$("[data-pick]").forEach(b=>b.onclick=()=>perform(async()=>{b.disabled=true;try{const data=await api("/api/pick",{kind:b.dataset.pick});if(data.path){const input=$('[data-setting="'+b.dataset.target+'"]');input.value=data.path;input.dispatchEvent(new Event("input"));if(b.dataset.target==="MOVIE_PATH")await save(true)}}finally{b.disabled=false}}));
$("#project-name").oninput=markDirty;$("#script").oninput=()=>{markDirty();wordCount()};
const newProject=()=>{$("#new-name").value="";$("#project-dialog").showModal();$("#new-name").focus()};$("#new").onclick=newProject;$("#empty-new").onclick=newProject;
$("#project-form").onsubmit=e=>{e.preventDefault();perform(async()=>{if((dirty||subtitleDirty||window.seriesUnsaved?.())&&!confirm("Discard unsaved changes to the current project?"))return;const p=await api("/api/create",{name:$("#new-name").value});// Also initialize projects created by an already-running older server.
if(p.settings.PORTRAIT_LAYOUT!=="speaker_9x16"){
 Object.assign(p.settings,{OUTPUT_PROFILE:"tiktok",OUTPUT_FORMAT:"9:16",FIT_MODE:"cover",OUTPUT_FPS:30,PORTRAIT_WIDTH:1080,PORTRAIT_LAYOUT:"speaker_9x16",ENCODER_MODE:"auto",BURN_SUBTITLES:true,COVER_SOURCE_CAPTIONS:true});
 await api("/api/save",{id:p.id,name:p.name,settings:p.settings,script:p.script})
}
$("#project-dialog").close();await openProject(p.id,true)})};
$$("[data-close]").forEach(b=>b.onclick=()=>$("#"+b.dataset.close).close());
$("#save").onclick=()=>perform(()=>save());$("#render").onclick=()=>perform(()=>start("render"));$("#plan").onclick=()=>perform(()=>start("plan"));
$("#save-plan").onclick=()=>perform(()=>savePlan());$("#render-reviewed").onclick=()=>perform(async()=>{await savePlan(true);await start("reviewed")});
$("#stop").onclick=()=>perform(async()=>{await api("/api/stop",{});toast("Stopping render…");await poll()});
$("#open-folder").onclick=()=>perform(()=>api("/api/open-folder",{id:current.id}));$("#diagnostics").onclick=()=>perform(()=>setup());$("#refresh-setup").onclick=()=>perform(()=>setup(false));
$("#import-script").onclick=()=>perform(async()=>{const v=await api("/api/pick",{kind:"script"});if(v.path){if($("#script").value&&!confirm("Replace the current narration?"))return;const d=await api("/api/read-script",{path:v.path});$("#script").value=d.script;markDirty();wordCount()}});
$("#ai-draft").onclick=()=>$("#ai-dialog").showModal();
$("#ai-form").onsubmit=e=>{e.preventDefault();perform(async()=>{const btn=$("#generate");btn.disabled=true;btn.textContent="Generating…";try{const d=await api("/api/generate",{notes:$("#ai-notes").value,model:$("#ai-model").value,seconds:Number($("#ai-seconds").value),viewpoint:$("#ai-viewpoint").value,mode:$("#ai-mode").value});if($("#script").value&&!confirm("Replace the current narration with this draft?"))return;$("#script").value=d.script;wordCount();markDirty();$("#ai-dialog").close();toast("Draft generated. Review before rendering.")}finally{btn.disabled=false;btn.textContent="Generate draft"}})};
$("#play-output").onclick=()=>{autoFrame.cancel();const v=$("#output-video");$("#preview-image").hidden=true;$("#preview-placeholder").hidden=true;v.hidden=false;v.src=media("video",false,selectedExport()?.profile);v.play().catch(()=>{})};
$("#preview-card").onclick=()=>perform(async()=>{if(!current)return;if(dirty)await save(true);await api("/api/visual",{id:current.id,text:$("#script").value});showCard();toast("Original graphic generated")});
window.addEventListener("beforeunload",e=>{if(dirty||subtitleDirty||window.seriesUnsaved?.()){e.preventDefault();e.returnValue=""}});
// Preview is a read-only request, independent of saving, exports and polling.
const autoFrame=(()=>{
 const stage=$("#preview-stage"),image=$("#preview-image"),blank=$("#preview-placeholder");
 const note=$("#preview-note"),time=$("#preview-time"),video=$("#output-video");
 let revision=0,timer,url,waiting=null,busy=false,layout=null;
 function cancel(){
   stopClip();revision++;clearTimeout(timer);waiting=null;stage.removeAttribute("aria-busy");note.textContent="";
 }
 function clear(){
   image.hidden=true;blank.hidden=false;image.removeAttribute("src");
   if(url)URL.revokeObjectURL(url);url=null;
 }
 async function draw(){
   if(busy||!waiting)return;
   busy=true;
   const {key,body}=waiting;waiting=null;
   try{
     const response=await fetch("/api/frame",{method:"POST",headers:{"Content-Type":"application/json","X-DN-Token":token},body:JSON.stringify(body)});
     if(!response.ok)throw Error((await response.json()).error);
     const blob=await response.blob();
     if(key!==revision||current?.id!==body.id)return;
     const next=URL.createObjectURL(blob),probe=new Image();
     try{probe.src=next;await probe.decode()}catch(e){URL.revokeObjectURL(next);throw e}
     if(key!==revision||!video.hidden){URL.revokeObjectURL(next);return}
     if(url)URL.revokeObjectURL(url);
     url=next;image.src=url;image.hidden=false;blank.hidden=true;
     const w=probe.naturalWidth,h=probe.naturalHeight;
     $("#preview-frame").className="preview-frame"+(w>h?" wide":w===h?" square-format":"");
     $("#preview-frame").style.aspectRatio=w+" / "+h;
     $("#preview-format").textContent=({"0.5625":"9:16","1":"1:1","0.8":"4:5"})[w/h]||(w*9===h*16?"16:9":w+" × "+h);
     note.textContent="";
   }catch(error){
     if(key===revision){clear();note.textContent="နမူနာ မရပါ။ ဗီဒီယိုဖိုင်နဲ့ အချိန်ကို စစ်ပါ။";note.title=error.message}
   }finally{
     if(key===revision)stage.removeAttribute("aria-busy");
     busy=false;if(waiting)draw()
   }
 }
 function queue(delay=300,reset=false){
   cancel();note.title="";
   if(!current)return;
   if(reset){layout=null;time.value="00:00";clear()}
   syncPart();
   const settings={...current.settings,...layout};
   if(!settings.MOVIE_PATH?.trim()&&settings.CONTENT_MODE!=="original"){clear();return}
   video.pause();video.hidden=true;
   const value=time.value.trim()||"00:00";
   if(!/^\d+(?::\d+){0,2}(?:\.\d+)?$/.test(value)){note.textContent="အချိန်ကို 00:00 ပုံစံနဲ့ ထည့်ပါ။";return}
   const body={id:current.id,settings,preview_time:value};
   if(settings.CONTENT_MODE==="original")body.script=$("#script").value;
   const key=revision;
   stage.setAttribute("aria-busy","true");note.textContent="နမူနာ ပြင်ဆင်နေသည်…";
   timer=setTimeout(()=>{waiting={key,body};draw()},delay);
 }
 time.addEventListener("input",()=>queue(350));
 time.addEventListener("keydown",event=>{if(event.key==="Enter"){event.preventDefault();queue(0)}});
 $("#preview").onclick=()=>queue(0);
 document.addEventListener("input",event=>{
   const field=event.target.dataset.setting;
   if(field==="MOVIE_PATH"){queue(350,true);return}
   if(["OUTPUT_PROFILE","FIT_MODE","CONTENT_MODE"].includes(field))layout=null;
   if((field&&/^(OUTPUT_|FIT_MODE|CONTENT_MODE|CARD_|FLIP_VIDEO|ENABLE_|ZOOM_|LOGO_|USE_BRAND_LOGO|BANNER_PATH|BURN_SUBTITLES|COVER_SOURCE|SOURCE_CAPTION|SUBTITLE_)/.test(field))
      ||(event.target.id==="script"&&current?.settings.CONTENT_MODE==="original"))queue();
 });
 for(const button of $$("[data-format]"))button.addEventListener("click",()=>{layout=null;queue(120)});
 const play=$("#sync-play"),partSelect=$("#sync-part"),next=$("#sync-next"),speed=$("#sync-speed");
 let clipUrl=null,request=null,parts=[],nextTime=0;
 function stopClip(){
   request?.abort();request=null;
   if(clipUrl){
     video.pause();video.hidden=true;video.removeAttribute("src");video.load();
     URL.revokeObjectURL(clipUrl);clipUrl=null;
     if(image.getAttribute("src"))image.hidden=false;else blank.hidden=false;
   }
   play.disabled=false;play.textContent="▶ Play";next.hidden=true;
 }
 const stamp=s=>Math.floor(s/60).toString().padStart(2,"0")+":"+String(Math.floor(s%60)).padStart(2,"0")+(s%1?(s%1).toFixed(3).slice(1):"");
 function position(){
   const value=time.value.trim()||"00:00";
   return /^\d+(?::\d+){0,2}(?:\.\d+)?$/.test(value)?value.split(":").reduce((a,b)=>a*60+Number(b),0):NaN;
 }
 function syncPart(){
   const t=position(),p=parts.find(x=>x.start<=t&&x.end>t);
   partSelect.value=p?.number||"";
   return p;
 }
 function setParts(id,items){
   if(current?.id!==id)return;
   parts=items;
   const names=items.map(p=>"Part "+String(p.number).padStart(2,"0"));
   if(partSelect.dataset.list!==id+names.join()){
     partSelect.replaceChildren(new Option("Part",""),...items.map((p,i)=>new Option(names[i],p.number)));
     partSelect.dataset.list=id+names.join();
     partSelect.hidden=!items.length;
   }
   syncPart();
 }
 function seek(t){time.value=stamp(t);queue(0)}
 partSelect.onchange=()=>{const p=parts.find(x=>x.number===+partSelect.value);if(p)seek(p.start)};
 speed.onchange=()=>{video.playbackRate=Number(speed.value)};
 next.onclick=()=>{time.value=stamp(nextTime);play.click()};
 play.onclick=async()=>{
   if(!current)return;
   const start=position(),part=syncPart(),id=current.id;
   if(request)return;
   cancel();
   if(!Number.isFinite(start)){note.textContent="အချိန်ကို 00:00 ပုံစံနဲ့ ထည့်ပါ။";return}
   const controller=new AbortController();request=controller;
   const key=revision;
   video.pause();$$("audio,video").forEach(v=>v.pause());play.disabled=true;play.textContent="…";
   note.textContent="မြန်မာအသံနဲ့ စာတန်း တွဲဖက်ပြင်ဆင်နေပါတယ်…";
   stage.setAttribute("aria-busy","true");
   try{
     const body={id,settings:{...current.settings,...layout},preview_time:time.value,...window.syncEdits?.(part?.number)};
     const result=await fetch("/api/play-preview",{method:"POST",headers:{"Content-Type":"application/json","X-DN-Token":token},body:JSON.stringify(body),signal:controller.signal});
     if(!result.ok)throw Error((await result.json()).error);
     const blob=await result.blob();
     if(key!==revision||id!==current?.id)return;
     const n=result.headers.get("X-Part");
     nextTime=Math.round((start+Number(result.headers.get("X-Seconds")))*1000)/1000;
     clipUrl=URL.createObjectURL(blob);

     image.hidden=true;blank.hidden=true;video.hidden=false;
     video.src=clipUrl;video.playbackRate=Number(speed.value);
     video.onloadedmetadata=()=>{
       if(key!==revision)return;
       const w=video.videoWidth,h=video.videoHeight;
       $("#preview-format").textContent=({"0.5625":"9:16","1":"1:1","0.8":"4:5"})[w/h]||(w*9===h*16?"16:9":w+" × "+h);
       $("#preview-frame").style.aspectRatio=w+" / "+h;
       $("#preview-frame").className="preview-frame"+(w>h?" wide":w===h?" square-format":"");
       video.playbackRate=Number(speed.value);
     };
     next.hidden=!parts.some(p=>p.end>nextTime+.01);
     note.textContent="Part "+n.padStart(2,"0")+" · "+stamp(start)+" – "+stamp(nextTime)+(body.captions!=null?" · မသိမ်းရသေးတဲ့စာတန်း":"");
     try{await video.play()}catch(e){if(key===revision)note.textContent=e.name==="NotAllowedError"?"ဗီဒီယိုပေါ်က ▶ ကို နှိပ်ပါ။":"ဗီဒီယို ဖွင့်မရပါ။"}
   }catch(e){if(key===revision)note.textContent=e.message}
   finally{if(key===revision){request=null;stage.removeAttribute("aria-busy");play.disabled=false;play.textContent="▶ Play"}}
 };
 for(const id of ["series-script","series-captions"])$("#"+id).addEventListener("input",()=>{if(clipUrl||request)queue(300)});


 return {queue,cancel,seek,setParts,layout(value){layout=value;queue(180)},source(){queue(100,true)}}
})();
window.autoFrame=autoFrame;


const canonical=new URL(location.href);
const dnQuery=canonical.searchParams;
if(dnQuery.has('simple')||dnQuery.has('advanced')){
 dnQuery.delete('simple');dnQuery.delete('advanced');
 history.replaceState(history.state,'',canonical.href);
}
{
 document.body.classList.add("dn-editor");
// Move the existing controls, preserving listeners and project bindings.
 const fold=(title,...nodes)=>{
   const d=document.createElement('details'),s=document.createElement('summary');
   d.className='optional';s.textContent=title;d.append(s,...nodes);return d
 };
 const add=(i,...nodes)=>$('#flow'+i+' .flow-next').before(...nodes);
 const goStep=(i,scroll=true)=>{
   const d=$('#flow'+i);d.open=true;
   if(scroll)d.scrollIntoView({block:'start'});
 };
 for(const step of $$('.flow-step'))step.addEventListener('toggle',()=>{
   if(!step.open&&step.id==='flow3'){$('#series-draft-player').pause();$('#series-player').pause()}
 });
 for(const b of $$('[data-next]'))b.onclick=()=>goStep(b.dataset.next);
 $('#dn-find').oninput=filterProjects;
 $('#recent-projects').addEventListener('beforetoggle',e=>{
   if(e.newState==='open'){$('#dn-find').value='';filterProjects()}
 });
 $('#new').addEventListener('click',()=>$('#recent-projects').hidePopover(),true);
 $('#diagnostics').addEventListener('click',()=>$('#preferences').hidePopover(),true);
 $('#quick-export').onclick=()=>{if(current)goStep(3);else $('#new').click()};
 const changeNotice=document.createElement('p');
 changeNotice.className='hint';changeNotice.hidden=true;
 changeNotice.textContent='ရှိပြီးသား အပိုင်းတွေရဲ့ မူရင်းဖိုင်နဲ့ အရွယ်အစား ပြောင်းဖို့ ပရောဂျက်အသစ် လုပ်ပါ။';
 $('#flow1 .flow-next').before(changeNotice);
 $('#panel-media').addEventListener('input',()=>{changeNotice.hidden=$('#series-work').hidden});
 $('#dn-parts').onclick=()=>goStep(3);
 for(const p of $$('.tab-panel'))p.hidden=false;
 $('#preferences').append($('#diagnostics'),$('#panel-advanced'));
 const media=$('#panel-media'),quality=$('[data-setting="VIDEO_QUALITY"]'),grid=$('#format-options').nextElementSibling;
 const extra=fold('ဗီဒီယိုနှင့် အချိန် သတ်မှတ်ချက်များ',$('#content-mode').previousElementSibling,$('#content-mode'),quality.previousElementSibling,quality,grid,$('#range-controls'));
 const profile=$('#profile');
 media.prepend($('#source-controls'),$('#card-controls'),profile.previousElementSibling,profile,$('#format-options'));
 const fitControl=grid.querySelector('[data-setting="FIT_MODE"]').parentElement;
 fitControl.querySelector('label').textContent="ဗီဒီယိုဘောင်";
 media.append(fitControl,extra);add(1,media);
 function shape(){
   $('#format-options').hidden=profile.value!=='custom';
   if($('#content-mode').value==='original')extra.open=true
 }
 profile.addEventListener('input',()=>{shape();$('#auto-profile').value='current'});
 $('#content-mode').addEventListener('input',shape);
 const series=$('#panel-series'),script=$('#panel-narration'),route=$('#route');
 const styleFold=fold('စာတန်း၊ လိုဂိုနှင့် နောက်ခံအသံ',$('#panel-style'));
 add(2,series,script,styleFold);
 const advancedFields=['auto-asr','auto-device','auto-track','auto-model','auto-visual-model','auto-visual-quality'].map(id=>$('#'+id).parentElement);
 const fields=document.createElement('div');fields.className='form-grid';fields.append(...advancedFields);
 const splitFields=()=>{
   $('#auto-minutes').parentElement.hidden=$('#auto-mode').value==='fixed';
   $('#auto-count').parentElement.hidden=$('#auto-mode').value!=='fixed';
 };
 $('#auto-mode').addEventListener('change',splitFields);splitFields();
 $('#auto-setup>.form-grid').after(fold('AI နှင့် အသံဖိုင် သတ်မှတ်ချက်များ',fields));
 const raw=$('#auto-raw').parentElement;
 const rawFold=fold('မူရင်းဖိုင်နှင့် ရုပ်ထွက်',raw.previousElementSibling,raw,$('#raw-info'),$('#auto-profile').parentElement);
 $('#auto-setup').prepend(rawFold);
 const manual=$('#manual-voice-panel'),manualSetup=$('#series-setup');
 const manualBox=fold('MP3 ဖိုင်များ သုံးရန်'),setupBox=fold('ကိုယ်ပိုင်စာသားဖြင့် စတင်ရန်');
 manual.before(manualBox);manualBox.append(manual);
 manualSetup.before(setupBox);setupBox.append(manualSetup);
 const files=fold('မူရင်းစာသားနှင့် ရုပ်ပုံမှတ်တမ်း',$('#auto-summary'),$('#auto-transcripts'),$('#auto-visual-files'));
 manualBox.before(files);
 const batch=$('#batch-end'),video=$('#video-end'),work=$('#series-work'),editor=$('#series-editor');
 batch.prepend(work);batch.append($('#auto-bulk'));
 const rights=fold('အသုံးပြုခွင့် စစ်ဆေးရန်',$('#panel-compliance'));
 const scenes=fold('အခန်းများ စစ်ဆေးရန်',$('#panel-review'));
 video.append(scenes,rights);
 rights.ontoggle=()=>{if(rights.open&&current&&window.refreshCompliance)perform(async()=>{if(dirty)await save(true);await window.refreshCompliance()})};
 scenes.ontoggle=()=>{if(scenes.open&&!plan&&current?.plan)perform(loadPlan)};
 window.openRights=()=>{route.value='single';route.onchange();goStep(3);rights.open=true};
 const edit=fold('ဇာတ်ကြောင်း၊ အသံနှင့် စာတန်း ပြင်ရန်');
 $('#series-status').after(edit);
 const area=$('#series-draft-area');
 while(edit.nextElementSibling&&edit.nextElementSibling!==area)edit.append(edit.nextElementSibling);
 const partRender=edit.lastElementChild;
 if(partRender.contains($('#series-render-one'))) {
   const header=partRender.previousElementSibling.previousElementSibling;
   if(header.tagName==='H2')header.remove();
   editor.append(partRender)
 }
 const other=fold('အပိုင်းလိုက် ထုတ်ရန်',$('#series-render-one').parentElement);
 editor.append(other);
 const syncRoute=()=>{
   const single=route.value==='single';
   series.hidden=single;script.hidden=!single;video.hidden=!single;batch.hidden=single;$('#render').hidden=!single;
   if(single){$('#series-draft-player').pause();$('#series-player').pause()}
 };
 route.onchange=syncRoute;
 window.flowUpdate=()=>{
   manualBox.hidden=manual.hidden;setupBox.hidden=manualSetup.hidden;
   $('#dn-parts').hidden=work.hidden;$('#no-parts').hidden=!work.hidden;
   if(!manual.hidden&&$('#auto-voice-mode').value==='manual'&&!$('#manual-panel-heading').textContent.includes('fallback'))manualBox.open=true;
   if(!work.hidden&&($('#series-draft-area').hidden||$('#series-status').textContent.includes(' · error')))edit.open=true;
 };
 window.flowReset=()=>{
   changeNotice.hidden=true;for(const box of document.querySelectorAll('.optional'))box.open=false;
   route.value=(!work.hidden||!$('#auto-work').hidden||(!current.script&&current.settings.CONTENT_MODE!=='original'))?'series':'single';
   $('#auto-profile').value='current';shape();syncRoute();window.flowUpdate();goStep(1,false);
   $('#recent-projects').hidePopover();
 };
 $('#profile').addEventListener('change',shape);
 $('#flow1').addEventListener('toggle',()=>{if($('#flow1').open)shape()});
 $('#flow2').addEventListener('toggle',()=>{if($('#flow2').open&&!$('#auto-raw').value)rawFold.open=true});
 const parts=$('#series-parts');
 parts.addEventListener('click',e=>{if(e.target.closest('button')){edit.open=false;other.open=false}});
 new MutationObserver(()=>{if(area.hidden&&!editor.hidden)edit.open=true}).observe(area,{attributes:true,attributeFilter:['hidden']});
 for(const p of $$('.settings p.hint:not([id]),.preview>p.hint,.settings .toggle-row small')){
   if(p.closest('#auto-edge-info')||p.closest('#panel-compliance')||p.closest('#series-setup')||p.closest('#manual-part-panel')||p.closest('#panel-advanced'))continue;
   if(/Azure|ownership|Approval confirms|First ASR/.test(p.textContent))continue;
   p.hidden=true;
 }
 $('#auto-edge-info p[lang]').hidden=true;
 const tools=fold('အပိုင်းအချက်အလက်နှင့် ဇာတ်ကြောင်းထုတ်ရန်',$('#series-summary'),$('#series-refresh').parentElement);
 work.append(tools);

 edit.querySelector('summary').after($('#series-status'));

 $('#dn-parts').className='btn outline';
 
 $('#series-play-draft').className='btn primary';
 $('#series-play-draft').textContent='▶ ကြည့်မယ်';
 $('#series-download-draft').textContent='မူကြမ်း MP4';
 $('#series-download-script').textContent='စာသား TXT';
 $('#series-download-mp3').textContent='အသံ MP3';
 $('#series-download-srt').textContent='စာတန်း SRT';
 
 $('#manual-panel-heading').hidden=true;
 $('#auto-edge-info p:not([id]):not([lang])').textContent='Edge TTS · Online voice. Availability and commercial rights are not guaranteed.';
 $('#panel-advanced p.hint:not([id])')?.setAttribute('hidden','');
 
 const relevant=()=>{for(const p of parts.children){p.title=[...p.children].map(el=>el.textContent).join(' · ');p.setAttribute('aria-label',p.title);p.setAttribute('aria-pressed',String(p.classList.contains('selected')))}};
 new MutationObserver(relevant).observe(parts,{childList:true});
 const setReview=()=>{$('#go-review').textContent=route.value==='series'&&!work.hidden?'အပိုင်းကြည့်မယ် →':'စစ်ဆေးမယ် →'};
 route.addEventListener('change',setReview);
 $('#flow2').addEventListener('toggle',setReview);
 $('#series-status').setAttribute('role','status');
 $('#flow3').addEventListener('toggle',()=>{if($('#flow3').open&&$('#series-status').textContent.includes(' · error'))edit.open=true});
 $('#preview-placeholder strong').textContent='နမူနာ';
 $('#series-title').after(area,$('#series-downloads'));
 $('#flow2 .flow-next [data-next="3"]').id='go-review';
 $('#quick-export').title='Review and export';


 (async()=>{try{
   await setup(false);const p=await projects();
   if(p.length)await openProject((p.find(x=>x.id===dnQuery.get("id"))||p[0]).id,true);else updateControls();
   if(dnQuery.has("id")&&current)goStep($("#series-work").hidden?2:3,false);
   await poll();setInterval(poll,1000);
 }catch(e){toast(e.message,true)}})();
}
