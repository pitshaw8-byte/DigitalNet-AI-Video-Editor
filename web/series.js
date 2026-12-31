"use strict";
(()=>{
let manifest=null, number=0, projectId="", edited=false, detail=null, refreshing=false,autoState=null,captionEdited=false,manualLoadedPart=0;
const el=id=>document.getElementById(id);
const duration=s=>{let n=Math.round(s);return Math.floor(n/60)+":"+String(n%60).padStart(2,"0")};
function link(kind,download=true,n=number){return "/media/series?id="+encodeURIComponent(current.id)+"&part="+n+"&kind="+kind+"&token="+encodeURIComponent(token)+(download?"&download=1":"")+"&v="+Date.now()}
function manualMode(){return autoState?.job?.voice_mode==="manual"}
function edgeMode(){return autoState?.job?.voice_mode==="edge"}
function mp3Mode(){return manualMode()||edgeMode()}
function askDiscard(){return !(edited||captionEdited)||confirm("Discard unsaved narration or caption edits?")}
function voiceModeFields(){
 const mode=el("auto-voice-mode").value,azure=mode==="azure",edge=mode==="edge";
 ["auto-azure-voice","auto-azure-rate"].forEach(id=>el(id).hidden=!(azure||edge));
 ["auto-cloud-row","auto-azure-state"].forEach(id=>el(id).hidden=!azure);
 el("auto-edge-info").hidden=!edge;
 el("prepare-row").hidden=!azure&&!edge;
 el("auto-start").textContent=azure?"▶ One-Click Generate (Azure)":edge?"▶ One-Click Generate (Edge TTS)":"▶ One-Click Generate · Myanmar scripts";
}
el("auto-voice-mode").onchange=voiceModeFields;voiceModeFields();
function buttons(){
 const locked=!!latestStatus?.running;
 ["series-create","series-generate-all","series-generate-one","series-save","series-approve","series-import","series-tts-one","series-tts-all","series-review","series-render-one","series-render-all"].forEach(id=>el(id).disabled=locked);
 el("series-script").disabled=locked;el("series-captions").disabled=locked;el("series-mode").disabled=locked;
 ["make-copy","auto-start","auto-resume","auto-pick-raw","auto-bulk-export","manual-batch","manual-resume","manual-pick-folder","manual-pick-part","manual-import-part","manual-render-part","manual-save-captions"].forEach(id=>el(id).disabled=locked);
 if(autoState?.exists&&latestStatus?.project===current?.id&&["series_auto","series_manual_voice"].includes(latestStatus?.mode)){
   if(latestStatus.running||autoState.status?.stage!=="visual_checked")showProgress(latestStatus.stage,latestStatus.percent,latestStatus.message);
 }

}
function list(){
 let root=el("series-parts");root.replaceChildren();
 manifest.parts.forEach(p=>{
  let b=document.createElement("button");b.className="series-part"+(number===p.number?" selected":"");
  let title=document.createElement("strong");title.textContent="Part "+String(p.number).padStart(2,"0");
  let time=document.createElement("small");time.textContent=duration(p.start)+" – "+duration(p.end);
  let status=document.createElement("small");status.textContent=p.state.replaceAll("_"," ")+(p.manual_voice_assigned?" · MP3 assigned":"")+" · "+p.chunks_done+"/"+p.chunks_total;
  b.append(title,time,status);b.onclick=()=>perform(async()=>{if(!askDiscard())return;number=p.number;edited=false;captionEdited=false;await loadPart();list();window.autoFrame.seek(p.start)});root.append(b);
 });
}
async function loadPart(){
 if(!manifest?.parts.length||!number)return;
 const id=current.id,n=number;copySeq++;el("copy-actions").hidden=true;
 let d=await api("/api/series/part?id="+encodeURIComponent(id)+"&part="+n);
 if(current?.id!==id||number!==n)return;
 detail=d;const p=d.part;
 el("series-editor").hidden=false;el("series-title").textContent="Part "+String(n).padStart(2,"0")+" / "+manifest.parts.length;
 el("series-status").textContent="Source "+duration(p.start)+"–"+duration(p.end)+" · "+p.state+" · Burmese clusters "+p.word_count+" / target "+p.target_min+"–"+p.target_max+(p.word_count&&(p.word_count<p.target_min||p.word_count>p.target_max)?" (outside target; preserve facts and review)": "")+(p.voice_duration?" · voice "+duration(p.voice_duration):"")+(p.output_duration?" · export "+duration(p.output_duration)+(p.duration_warning?" (differs from source interval)":""):"")+(p.draft_duration?" · draft "+duration(p.draft_duration):"")+(p.warning?" · "+p.warning:"")+(p.error?" · "+p.error:"");
 if(!edited){el("series-script").value=d.script;el("series-source").value=d.source;}
 el("series-visual-detail").hidden=!d.visual;el("series-visual").value=d.visual||"";
 if(p.visual_windows!==undefined)el("series-status").textContent+=" · Visual "+p.visual_usable_windows+"/"+p.visual_windows+" usable windows"+(p.visual_only?" · Visual-only narration":"");
 el("series-review-media").hidden=!d.voice_ready&&!d.pending_captions;el("series-confirm-review").checked=!!p.media_review;el("series-duration-warning").hidden=!p.voice_duration_warning;el("series-duration-accept").checked=!!p.duration_override;
 const isManual=mp3Mode();
 el("manual-part-panel").hidden=!isManual;el("legacy-voice-panel").hidden=isManual;
 el("manual-caption-edit").hidden=!isManual||(!d.voice_ready&&!d.pending_captions)||p.auto_no_speech;
 el("series-captions").readOnly=!isManual||p.auto_no_speech;
 if(manualLoadedPart!==n){el("manual-part-audio").value="";manualLoadedPart=n}
 el("manual-part-state").textContent=d.manual_voice_assigned?"Assigned: "+(p.manual_voice_name||"local audio"):d.edge_mp3_ready?"Edge MP3 generated. You may replace it with your own recording.":"No current MP3 assigned. Use a recording of this part's reviewed script.";
 if(p.caption_warning)el("series-status").textContent+=" · "+p.caption_warning;
 if(d.voice_ready){el("series-player").src=link("audio",false);if(!captionEdited)el("series-captions").value=d.captions}
 else{el("series-player").removeAttribute("src");if(!captionEdited)el("series-captions").value=d.pending_captions||"";if(d.pending_captions)el("series-status").textContent+=" · Correct Whisper text in Myanmar, save captions and resume."}
 const draftPlayer=el("series-draft-player");draftPlayer.pause();draftPlayer.removeAttribute("src");draftPlayer.hidden=true;
 el("series-draft-area").hidden=!p.draft_output||!d.voice_ready;el("series-download-draft").href=link("draft");
 el("series-downloads").hidden=!d.script;el("series-download-mp3").hidden=!(d.edge_mp3_ready||(d.manual_voice_assigned&&/\.mp3$/i.test(p.manual_voice_name||"")));el("series-download-mp3").href=link("mp3");el("series-download-script").href=link("script");el("series-download-srt").hidden=!d.voice_ready;el("series-download-srt").href=link("srt");el("series-download-video").hidden=!p.output;el("series-download-video").href=link("video");
 const finalReady=!!((manifest.large_font_batch||manifest.clean_parts)&&p.output);
 el("series-download-draft").hidden=finalReady;
 el("series-download-video").textContent=finalReady?"Download":"Final MP4";
 el("series-play-draft").textContent=finalReady?"▶ Final ကြည့်မယ်":"▶ ကြည့်မယ်";
 buttons();refreshCopy();
}
async function refresh(force=false){
 if(!current){return}
 if(refreshing)return;refreshing=true;
 try{
  const id=current.id, changed=id!==projectId;
  if(changed){inspectId++;el("raw-info").textContent=current.settings.MOVIE_PATH?el("source-info").textContent:"MP4 · MKV · MOV · AVI";el("edge-result").textContent="";el("auto-track").value=1;projectId=id;number=0;edited=false;captionEdited=false;manualLoadedPart=0;detail=null;el("manual-folder").value="";el("manual-part-audio").value="";el("manual-authorized").checked=false;el("auto-voice-mode").value="edge";el("auto-rate").value=8;el("series-rate").value=8;el("auto-voice").value="my-MM-ThihaNeural";el("series-voice").value="my-MM-ThihaNeural";el("auto-visual-quality").value="smart";el("auto-vision").checked=true;el("auto-edge-consent").checked=false;el("auto-edge-rights").checked=false;voiceModeFields();el("series-transcript").value="";el("series-transcript-path").value="";el("series-rights").value="";el("series-authorized").checked=false;el("series-audio-path").value="";el("series-srt-path").value="";el("auto-raw").value=current.settings.MOVIE_PATH||"";el("auto-rights").value="";el("auto-authorized").checked=false;el("auto-consent").checked=false;el("auto-profile").value=current.settings.OUTPUT_PROFILE==="custom"?"tiktok":current.settings.OUTPUT_PROFILE;el("auto-cover").checked=!!current.settings.COVER_SOURCE_CAPTIONS;el("auto-bulk-confirm").checked=false;el("auto-bulk-duration").checked=false;el("auto-bulk-silent").checked=false;autoState=null}
  const [data,a]=await Promise.all([api("/api/series?id="+encodeURIComponent(id)),api("/api/series/auto?id="+encodeURIComponent(id))]);
  if(current?.id!==id)return;
  if(JSON.stringify(manifest?.parts?.map(p=>[p.script_hash,p.audio_hash,p.draft_fingerprint]))!==JSON.stringify(data.parts.map(p=>[p.script_hash,p.audio_hash,p.draft_fingerprint]))){
    for(const key of ["auto-bulk-confirm","auto-bulk-duration","auto-bulk-silent"])el(key).checked=false;
  }
  manifest=data;autoState=a;const exists=!!data.parts.length;
  if(changed)resetFrame();
  drawBoard(data,a);
  if(exists && frames.previousElementSibling!==el("series-downloads"))el("series-downloads").after(frames);
  if(!exists && frames.parentElement!==el("auto-setup"))el("auto-setup").prepend(frames);
  if(!exists)refreshCopy();
  if(!a.exists)el("auto-bulk").hidden=true;el("series-setup").hidden=exists||a.exists;el("series-work").hidden=!exists;
  el("auto-panel").hidden=exists&&!a.exists;el("auto-setup").hidden=a.exists;el("auto-work").hidden=!a.exists;
  if(!el("auto-raw").value&&current.settings.MOVIE_PATH)el("auto-raw").value=current.settings.MOVIE_PATH;
  el("auto-edge-state").textContent=a.edge_installed?"Optional edge-tts Python client installed. Online service connection unverified.":"Run Install_Edge_Voice.bat, then relaunch Dashboard.";
  el("auto-azure-state").textContent=a.azure_configured?"Azure credentials configured in this CMD session.":"Azure credentials missing. Set SPEECH_KEY and SPEECH_REGION, then relaunch Dashboard.";
  if(a.exists){
    const j=a.job;
    if(changed){el("auto-voice-mode").value=j.voice_mode||"manual";el("auto-rate").value=j.rate??0;el("auto-voice").value=j.voice||"my-MM-ThihaNeural";voiceModeFields()}
    el("auto-resume").textContent=a.status?.stage==="preview_ready"?"MP4 ဆက်ထုတ်ရန်":j.voice_mode==="manual"?"Resume script generation":"Resume One-Click";el("auto-summary").textContent=(j.audio_available===false?"No selected audio":j.asr_model+" · "+j.language)+(j.visual_enabled?" · Visual "+j.visual_model+" / "+((data.stream?.mode||j.stream_parts)==="smart"?"Smart":j.visual_quality):" · Audio only")+" · "+j.model+" · "+(j.voice_mode==="manual"?"Manual MP3":j.voice_mode==="edge"?"Edge TTS · "+j.voice:j.voice)+" · "+(j.mode==="duration"?j.minutes+" min source windows":j.count+" fixed parts")+(a.summary?" · "+a.summary.drafts+"/"+a.summary.parts+(data.clean_parts?" MP4 ready":" drafts ready"):"");
    showProgress(a.status?.stage||"queued",a.status?.percent||0,a.status?.message||"Ready");
    const manual=["manual","edge"].includes(j.voice_mode);el("manual-panel-heading").textContent=j.voice_mode==="edge"?"Manual MP3 fallback / rebuild corrected drafts":"Manual MP3 Batch Generate";
    el("manual-voice-panel").hidden=!manual||!exists||data.parts.length!==data.count||!data.parts.every(p=>!!p.script_hash);
    el("manual-scripts-download").href="/media/manual-scripts?id="+encodeURIComponent(id)+"&token="+encodeURIComponent(token);
    if(manual)el("manual-voice-status").textContent=data.parts.filter(p=>p.manual_voice_assigned).length+" manual MP3s assigned"+(j.voice_mode==="edge"?" · "+data.parts.filter(p=>p.edge_mp3_ready).length+" Edge MP3s generated":"")+" · "+data.parts.filter(p=>!!p.draft_output).length+"/"+data.parts.length+(data.clean_parts?" MP4 ready.":" drafts ready.");
    const allDrafts=exists&&data.parts.length===data.count&&data.parts.every(p=>!!p.draft_output);
    el("auto-bulk").hidden=!allDrafts;
    el("auto-bulk-duration-row").hidden=!data.parts.some(p=>p.voice_duration_warning);
    el("auto-bulk-silent-row").hidden=!data.parts.some(p=>p.auto_no_speech);
    el("auto-transcripts").hidden=!a.transcript_ready;
    el("auto-visual-files").hidden=!a.visual_ready;
    el("auto-visual-txt").href="/media/auto-visual?id="+encodeURIComponent(id)+"&token="+encodeURIComponent(token)+"&kind=txt";
    el("auto-visual-json").href="/media/auto-visual?id="+encodeURIComponent(id)+"&token="+encodeURIComponent(token)+"&kind=json";
    el("auto-txt").href="/media/auto-transcript?id="+encodeURIComponent(id)+"&token="+encodeURIComponent(token)+"&kind=txt";
    el("auto-srt").href="/media/auto-transcript?id="+encodeURIComponent(id)+"&token="+encodeURIComponent(token)+"&kind=srt";
  }

  if(exists){
    el("series-summary").textContent=data.parts.length+" parts · source "+duration(data.duration)+" · "+(data.parts.some(p=>p.visual_windows!==undefined)?"Timestamped speech + sampled visual evidence":data.timed?"Timestamped transcript":"Untimed transcript: approximate matching only — check every part")+". Plan is immutable; create a new project to change source, layout or split.";
    if(!number)number=1;list();if(force||changed||!detail)await loadPart()
  }buttons();window.flowUpdate?.();
 }finally{refreshing=false}
}
function showProgress(stage,pct,message){
 el("auto-phase").textContent=String(stage||"ready").replaceAll("_"," ");el("auto-percent").textContent=Math.round(pct||0)+"%";el("auto-progress").value=pct||0;el("auto-message").textContent=message||"";
}
let inspectId=0;
async function inspectRaw(){
 const id=++inspectId, project=current?.id, path=el("auto-raw").value.trim();
 const info=el("raw-info");
 info.textContent=path?"Reading streams…":"MP4 · MKV · MOV · AVI";
 if(!path)return;
 try{
   const result=await api("/api/inspect",{path});
   if(id!==inspectId||project!==current?.id||path!==el("auto-raw").value.trim())return;
   info.textContent=mediaFacts(result);
   if(!result.audio_count)el("auto-vision").checked=true;
   else if(+el("auto-track").value>result.audio_count)el("auto-track").value=1;
 }catch(e){if(id===inspectId&&project===current?.id)info.textContent=e.message}
}
el("check-edge").onclick=()=>perform(async()=>{
 const button=el("check-edge"), status=el("edge-result"), voice=el("auto-voice").value;
 button.disabled=true;status.textContent="Checking the online voice list…";
 try{
  await api("/api/edge-check",{voice,consent:el("auto-edge-consent").checked,rights:el("auto-edge-rights").checked});
  status.textContent=voice+" is listed. Speech generation can still fail.";
 }catch(e){status.textContent=e.message}finally{button.disabled=false}
});
function chooseRaw(value){
 el("auto-raw").value=value;
 if(!current)return;
 current.settings.MOVIE_PATH=value;
 const field=document.querySelector('[data-setting="MOVIE_PATH"]');if(field)field.value=value;
 const content=document.querySelector('[data-setting="CONTENT_MODE"]');if(content){content.value="source";current.settings.CONTENT_MODE="source";}
 markDirty();contentControls();window.autoFrame.source();
}
el("auto-pick-raw").onclick=()=>perform(async()=>{let d=await api("/api/pick",{kind:"movie"});if(d.path){chooseRaw(d.path);await inspectRaw()}});
el("auto-raw").onchange=()=>{chooseRaw(el("auto-raw").value);inspectRaw()};
el("auto-start").onclick=()=>perform(async()=>{
 const mode=el("auto-voice-mode").value;
 if(!el("auto-authorized").checked)throw Error("Confirm media rights before starting.");
 if(mode==="azure"&&!el("auto-consent").checked)throw Error("Confirm Azure consent before starting.");
 if(mode==="edge"&&(!el("auto-edge-consent").checked||!el("auto-edge-rights").checked))throw Error("Confirm Edge online text transmission and voice/service rights.");
 if(!el("auto-rights").value.trim())throw Error("Record source rights evidence.");
 if(!el("auto-raw").value.trim())throw Error("Choose a local raw video.");
 chooseRaw(el("auto-raw").value.trim());
 let profile=el("auto-profile").value;
 if(profile==="source"){profile="custom";setFormat("source")}
 if(profile!=="current"){current.settings.OUTPUT_PROFILE=profile;const f=document.querySelector('[data-setting="OUTPUT_PROFILE"]');if(f)f.value=profile;contentControls();}
 current.settings.COVER_SOURCE_CAPTIONS=el("auto-cover").checked;current.settings.BURN_SUBTITLES=true;
 const cover=document.querySelector('[data-setting="COVER_SOURCE_CAPTIONS"]');if(cover)cover.checked=current.settings.COVER_SOURCE_CAPTIONS;
 const burn=document.querySelector('[data-setting="BURN_SUBTITLES"]');if(burn)burn.checked=true;
 const options={stream_parts:true,voice_mode:mode,edge_consent:mode==="edge"&&el("auto-edge-consent").checked,edge_rights:mode==="edge"&&el("auto-edge-rights").checked,visual_enabled:el("auto-vision").checked,visual_model:el("auto-visual-model").value,visual_quality:el("auto-visual-quality").value,mode:el("auto-mode").value,minutes:Number(el("auto-minutes").value),count:Number(el("auto-count").value),model:el("auto-model").value,asr_model:el("auto-asr").value,device:el("auto-device").value,language:el("auto-language").value,audio_track:Number(el("auto-track").value),voice:el("auto-voice").value,rate:Number(el("auto-rate").value),rights_note:el("auto-rights").value,authorized:true,cloud_consent:mode==="azure"&&el("auto-consent").checked};
 const project=getBody(),f=profile==="current"?frame():null;
 if(profile!=="current"){delete project.settings.PORTRAIT_WIDTH;delete project.settings.PORTRAIT_LAYOUT;}
 if(f)Object.assign(project.settings,{PORTRAIT_WIDTH:f.width,PORTRAIT_LAYOUT:f.layout,OUTPUT_FORMAT:ratios[ratio.value].join(":"),OUTPUT_PROFILE:["square","feed"].includes(ratio.value)?"custom":ratio.value});
 await api("/api/series/auto-start",{...project,options,prepare_voice:mode!=="manual"&&el("prepare-voice").checked});
 dirty=false;el("save-state").textContent="Saved";latestStatus={running:true,project:current.id,stage:"starting",percent:0,message:"Starting One-Click",mode:"series_auto",logs:[]};await refresh(true);await poll();
});
el("auto-resume").onclick=()=>perform(async()=>{
 if(!askDiscard())return;
 if(autoState?.status?.stage==="preview_ready"&&(edited||captionEdited))throw Error("ပြင်ထားတဲ့ အသံနဲ့ စာတန်းကို အရင်သိမ်းပါ။");
 if(!confirm(manualMode()?"Resume saved script generation? No Azure is used.":edgeMode()?"Resume Edge online voice? I confirm text transmission and applicable voice/service rights; cached audio will be reused.":"Resume the saved One-Click job? Generated narration text may be sent to Azure Speech and charges may apply."))return;
 edited=false;captionEdited=false;await api("/api/series/auto-start",{id:current.id,resume:true,continue_after_preview:autoState?.status?.stage==="preview_ready",stream:"full",cloud_consent:!mp3Mode(),edge_consent:edgeMode(),edge_rights:edgeMode()});latestStatus={running:true,project:current.id,stage:"starting",percent:0,message:"Resuming One-Click",mode:"series_auto",logs:[]};buttons();await poll();
});
el("auto-refresh").onclick=()=>perform(()=>refresh(false));
el("auto-bulk-export").onclick=()=>perform(async()=>{
 if(edited||captionEdited)throw Error("Save your script/caption edits and regenerate drafts before confirming.");
 await api("/api/series/review-all",{id:current.id,confirmed:el("auto-bulk-confirm").checked,duration_override:el("auto-bulk-duration").checked,accept_silent:el("auto-bulk-silent").checked});
 await action("render",true);
});
el("series-play-draft").onclick=()=>{const player=el("series-draft-player");player.hidden=false;player.src=link((manifest.large_font_batch||manifest.clean_parts)&&detail?.part.output?"video":"draft",false);player.play().catch(()=>{});};

const frames=el("frames"),ratio=el("ecopyratio"),size=el("ecopywidth"),layout=el("ecopylayout");
const ratios={tiktok:[9,16],youtube_shorts:[9,16],youtube_long:[16,9],square:[1,1],feed:[4,5]};
let copySeq=0;
function resetFrame(){
 const c=current.settings;
 ratio.value=["tiktok","youtube_shorts"].includes(c.OUTPUT_PROFILE)?c.OUTPUT_PROFILE:"";
 setRatio();
 if(ratio.value&&c.PORTRAIT_WIDTH){
  size.value=String(c.PORTRAIT_WIDTH);if(!size.value)size.selectedIndex=0;
  layout.value=c.PORTRAIT_LAYOUT==="fill_9x16"?"fill":c.PORTRAIT_LAYOUT;
  if(!layout.value)layout.value="speaker_9x16";
  refreshCopy()
 }
}
window.resetFrame=resetFrame;
function setRatio(){
 const r=ratios[ratio.value];
 size.replaceChildren();
 size.parentElement.hidden=layout.parentElement.hidden=!r;
 if(r){
  const [x,y]=r;
  for(const short of [1080,720,x===4?544:540]){
   const w=x>y?short*x/y:short;
   size.add(new Option(w+" × "+w*y/x,w))
  }
  for(const opt of layout.options)opt.disabled=x!==9&&opt.value!=="fill";
  layout.value=x===9?"speaker_9x16":"fill";
 }
 refreshCopy()
}
function frame(){
 const r=ratios[ratio.value];
 return r?{width:+size.value,layout:layout.value==="fill"?"fill_"+r.join("x"):layout.value}:null
}
function copySettings(){return {id:current.id,part:number,...frame()}}
function copyURL(download){return "/media/portrait?"+new URLSearchParams({...copySettings(),token,download})}
async function refreshCopy(){
 const seq=++copySeq,f=frame();
 el("frame-name").textContent=f?"MP4 · "+size.selectedOptions[0].text+" · "+layout.selectedOptions[0].text.split(" · ")[0]:"AI Auto Reframe · Ratio & Size";
 el("copy-actions").hidden=true;
 if(!f||!detail?.part.draft_output||!detail.voice_ready||!number)return;
 try{
  const x=await api("/api/portrait?"+new URLSearchParams(copySettings()));
  if(seq!==copySeq)return;
  el("copy-actions").hidden=false;
  el("make-copy").hidden=x.ready;
  el("make-copy").disabled=!!latestStatus?.running;
  el("download-copy").hidden=el("play-copy").hidden=!x.ready;
  el("download-copy").href=copyURL(1)
 }catch(e){if(seq===copySeq)toast(e.message,true)}
}
window.refreshCopy=refreshCopy;
function previewChoice(){
 const f=frame();
 window.autoFrame.layout(f?{PORTRAIT_WIDTH:f.width,PORTRAIT_LAYOUT:f.layout,OUTPUT_FORMAT:ratios[ratio.value].join(":"),OUTPUT_PROFILE:["square","feed"].includes(ratio.value)?"custom":ratio.value}:null)
}
ratio.onchange=()=>{setRatio();previewChoice()};
size.onchange=layout.onchange=()=>{refreshCopy();previewChoice()};
el("auto-profile").addEventListener("change",()=>{
 const profile=el("auto-profile").value;
 if(profile==="current"){previewChoice();return}
 window.autoFrame.layout({OUTPUT_PROFILE:profile==="source"?"custom":profile,OUTPUT_FORMAT:profile==="source"?"source":profile==="youtube_long"?"16:9":"9:16",PORTRAIT_WIDTH:undefined,PORTRAIT_LAYOUT:undefined})
});
el("play-copy").onclick=()=>perform(async()=>{
 const player=el("series-draft-player");
 player.src=copyURL(0);player.hidden=false;await player.play()
});
el("make-copy").onclick=()=>perform(async()=>{
 el("make-copy").disabled=true;
 try{await api("/api/portrait",copySettings());await poll()}finally{await refreshCopy()}
});
window.refreshSeries=refresh;
async function action(action,all){
 if(!askDiscard())return;if(edited||captionEdited){edited=false;captionEdited=false;await loadPart()}
 const body={id:current.id,action,part:all?0:number,voice:el("series-voice").value,rate:Number(el("series-rate").value),cloud_consent:el("series-cloud").checked};
 if(action==="render"&&frame())body.frame=frame();
 await api("/api/series/start",body);
 latestStatus={running:true,project:current.id,stage:"starting",percent:0,message:"Starting series "+action,mode:"series_"+action,logs:[]};buttons();await poll()
}
function pick(id,kind){el(id).onclick=()=>perform(async()=>{let d=await api("/api/pick",{kind});if(d.path)el(kind==="transcript"?"series-transcript-path":kind==="audio"?"series-audio-path":"series-srt-path").value=d.path})}
pick("series-pick-transcript","transcript");pick("series-pick-audio","audio");pick("series-pick-srt","srt");
el("series-script").oninput=()=>{edited=true};
el("series-create").onclick=()=>perform(async()=>{
 await api("/api/series/create",{...getBody(),transcript:el("series-transcript").value,transcript_path:el("series-transcript-path").value,options:{mode:el("series-mode").value,minutes:Number(el("series-minutes").value),count:Number(el("series-count").value),model:el("series-model").value,authorized:el("series-authorized").checked,rights_note:el("series-rights").value}});
 dirty=false;el("save-state").textContent="Saved";await refresh(true);toast("Series plan created")
});
el("series-refresh").onclick=()=>perform(async()=>{if(askDiscard()){edited=false;captionEdited=false;await refresh(true)}});
for(const [id,actionName,all] of [["series-generate-all","generate",true],["series-generate-one","generate",false],["series-tts-one","synthesize",false],["series-tts-all","synthesize",true],["series-render-one","render",false],["series-render-all","render",true]])el(id).onclick=()=>perform(()=>action(actionName,all));
async function edit(approve){await api("/api/series/edit",{id:current.id,part:number,script:el("series-script").value,approve});edited=false;await refresh(true);toast(approve?"Script approved":"Script saved")}
el("series-save").onclick=()=>perform(()=>edit(false));el("series-approve").onclick=()=>perform(()=>edit(true));
el("series-import").onclick=()=>perform(async()=>{if(edited)throw Error("Save and approve the current narration first.");await api("/api/series/import",{id:current.id,part:number,audio:el("series-audio-path").value,srt:el("series-srt-path").value});await refresh(true);toast("Voice and captions imported")});
el("series-review").onclick=()=>perform(async()=>{if(edited||captionEdited)throw Error("Save and approve your script first.");await api("/api/series/review",{id:current.id,part:number,confirmed:el("series-confirm-review").checked,duration_override:el("series-duration-accept").checked});await refresh(true);toast("Media review recorded")});

el("manual-pick-folder").onclick=()=>perform(async()=>{let d=await api("/api/pick",{kind:"directory"});if(d.path)el("manual-folder").value=d.path});
el("manual-pick-part").onclick=()=>perform(async()=>{let d=await api("/api/pick",{kind:"audio"});if(d.path)el("manual-part-audio").value=d.path});
async function startManual(action,part=0){
 if(edited||captionEdited)throw Error("Save narration and caption edits first.");
 let body={id:current.id,action,part,authorized:el("manual-authorized").checked};
 if(action==="folder"){body.folder=el("manual-folder").value;if(!body.folder.trim())throw Error("Choose the MP3 folder.")}
 if(action==="part"){body.audio=el("manual-part-audio").value;if(!body.audio.trim())throw Error("Choose a local MP3 or WAV.")}
 if((action==="folder"||action==="part")&&!body.authorized)throw Error("Confirm rights to the imported recordings.");
 await api("/api/series/manual-start",body);
 latestStatus={running:true,project:current.id,stage:"starting",percent:0,message:"Starting local MP3 captions and drafts",mode:"series_manual_voice",logs:[]};buttons();await poll();
}
el("manual-batch").onclick=()=>perform(()=>startManual("folder"));
el("manual-resume").onclick=()=>perform(()=>startManual("resume"));
el("manual-import-part").onclick=()=>perform(()=>startManual("part",number));
el("manual-render-part").onclick=()=>perform(()=>startManual("resume",number));
el("series-captions").oninput=()=>{if(mp3Mode())captionEdited=true};
el("manual-save-captions").onclick=()=>perform(async()=>{
 if(edited)throw Error("Save the narration before changing captions.");
 await api("/api/series/manual-captions",{id:current.id,part:number,captions:el("series-captions").value});
 captionEdited=false;await refresh(true);toast("SRT saved. Resume draft to render the corrected captions.");
});

el("part-head").onclick=()=>{
 const rows=el("part-rows");rows.hidden=!rows.hidden;
 el("part-head").setAttribute("aria-expanded",String(!rows.hidden))
};
let lastScan=0,scanning=false,boardKey="",boardRun=0;
const stateLabels={transcribe:"အသံမှ စာပြောင်းနေသည်",visual:"ရုပ်ပုံ စစ်နေသည်",generate:"ဇာတ်ကြောင်း ရေးနေသည်",voice:"အသံထုတ်နေသည်",render:"ဗီဒီယို ထုတ်နေသည်",rendering:"ဗီဒီယို ထုတ်နေသည်",draft_rendering:"မူကြမ်း ထုတ်နေသည်",voice_ready:"အသံ အဆင်သင့်",generated:"ဇာတ်ကြောင်း အဆင်သင့်",retry:"ပြန်ကြိုးစားနေသည်",error:"ရပ်သွားသည်"};
function drawBoard(data,a){
 window.autoFrame.setParts(current.id,data.parts);
 const entries=data.parts,job=a.job,id=current.id,board=el("part-board");
 const clean=!!(data.large_font_batch||data.clean_parts);
 board.classList.toggle("large-font-batch",clean);
 const count=data.count||entries.length||(job?(job.mode==="fixed"?job.count:Math.ceil(job.duration/(job.minutes*60))):0);
 board.hidden=!count;
 const active=latestStatus?.running&&latestStatus.project===id;
 const status=a.status||{},pos=active?(Number(latestStatus.message?.match(/Part\s+(\d+)/i)?.[1])||status.part):0;
 const key=JSON.stringify([id,count,pos,active&&latestStatus.message,status.stage,entries.map(p=>[p.state,p.error,p.output,p.draft_output,p.audio_hash,p.draft_layout])]);
 if(!count){boardKey="";return}
 if(key===boardKey)return;
 boardKey=key;const run=++boardRun;
 const drafts=entries.filter(p=>p.draft_output).length,finals=entries.filter(p=>p.output).length;
 el("part-count").textContent=clean?"9:16 AI · 1080p · Final "+finals+" / "+count:"မူကြမ်း "+drafts+" / "+count+" · Final "+finals+" / "+count;
 const rows=el("part-rows"),frag=document.createDocumentFragment(),checks=[];
 function download(row,title,url,cls=""){
   const a=document.createElement("a");a.href=url;a.download="";a.textContent=title+" ↓";a.className=cls;
   a.setAttribute("aria-label",row.firstChild.textContent+" "+title);row.append(a)
 }
 for(let n=1;n<=count;n++){
  const p=entries[n-1]||{},row=document.createElement("div"),num=document.createElement("strong"),msg=document.createElement("span");
  row.className="part-line";num.textContent="Part "+String(n).padStart(2,"0");row.append(num,msg);
  const err=p.error||(status.stage==="error"&&status.part===n&&status.message);
  if(pos===n&&active){msg.textContent=latestStatus.message||stateLabels[status.stage]||"လုပ်နေသည်"}
  else if(err){msg.className="err";msg.title=err;msg.textContent=/Repetitive narration/i.test(err)?"ဇာတ်ကြောင်း ထပ်နေသည် · အဆင့် ၂ မှ ပြန်စပါ":"ရပ်သွားသည် · "+String(err).slice(0,140)}
  else if(p.output||p.draft_output){msg.className="ok";msg.textContent=p.output?"✓ Final ပြီးပါပြီ":"✓ မူကြမ်း ပြီးပါပြီ"}
  else if(p.state==="voice_ready"&&status.stage==="preview_ready"){
    msg.textContent="အသံနဲ့ စာတန်း အသင့်ဖြစ်ပါပြီ";
    if(!p.auto_no_speech){
      const btn=document.createElement("button");btn.className="btn outline";btn.textContent="▶ Play";
      btn.onclick=()=>{window.autoFrame.seek(p.start);el("sync-play").click();el("preview-stage").scrollIntoView({block:"center"})};
      row.append(btn)
    }
  }
  else if(data.large_font_batch&&p.state==="voice_ready")msg.textContent="စောင့်နေသည်";
  else msg.textContent=stateLabels[p.state]||"စောင့်နေသည်";
  if(p.output)download(row,"Download",link("video",true,n),"final");
  if(p.draft_output&&!(p.output&&clean)){
    download(row,"မူကြမ်း MP4",link("draft",true,n),data.large_font_batch?"final":"");
    if(!clean&&!p.draft_layout&&data.settings?.OUTPUT_PROFILE==="tiktok")checks.push([row,n])
  }
  frag.append(row)
 }
 if(!active&&a.exists&&entries.some(p=>p.error)&&!latestStatus?.running){
  const resume=document.createElement("button");resume.className="btn outline";resume.textContent="ပြန်ဆက်ရန်";
  resume.onclick=()=>{if(!latestStatus?.running)el("auto-resume").click()};
  frag.querySelector(".err")?.parentElement.append(resume)
 }
 const top=rows.scrollTop;rows.replaceChildren(frag);rows.scrollTop=top;
 async function check(){
   while(checks.length&&run===boardRun&&current?.id===id){
    const [row,part]=checks.shift(),q=new URLSearchParams({id,part,width:1080,layout:"speaker_9x16"});
    try{
     if((await api("/api/portrait?"+q)).ready&&run===boardRun){
      q.set("token",token);q.set("download","1");download(row,"9:16 AI · မူကြမ်း","/media/portrait?"+q,"final");row.lastChild.previousSibling.textContent="မူရင်းမူကြမ်း ↓"
     }
    }catch{}
   }
 }
 if(!active){check();check()}
}
window.checkParts=async(st,was)=>{
 if(!current||st.project!==current.id||!(st.mode?.startsWith("series_")||st.mode==="portrait"))return;
 if(!st.running&&!was?.running)return;
 if(scanning||(st.running&&Date.now()-lastScan<3000))return;
 const id=current.id;scanning=true;lastScan=Date.now();
 try{
  const [data,a]=await Promise.all([api("/api/series?id="+encodeURIComponent(id)),api("/api/series/auto?id="+encodeURIComponent(id))]);
  if(current?.id===id&&!!latestStatus?.running===!!st.running){
   if(data.clean_parts&&manifest&&id===projectId&&st.running){
     const ready=data.parts.filter((p,i)=>p.output&&!manifest.parts[i]?.output);
     if(ready.length)toast(ready.map(p=>"Part "+String(p.number).padStart(2,"0")).join(", ")+" · Download အဆင်သင့်ဖြစ်ပါပြီ");
     if(ready.length||data.parts.length!==manifest.parts.length){manifest=data;list()}
   }
   drawBoard(data,a)
  }
 }catch(e){console.warn("Part status",e.message)}finally{scanning=false}
};

// A local batch may publish completed drafts while another project owns the dashboard job.
let watchingDrafts=false;
setInterval(async()=>{
 if(watchingDrafts||!manifest?.large_font_batch||!current||current.id!==projectId||refreshing||document.hidden)return;
 if(manifest.parts.every(p=>p.output))return;
 const id=projectId;
 watchingDrafts=true;
 try{
  const data=await api("/api/series?id="+encodeURIComponent(id));
  if(current?.id!==id||projectId!==id||refreshing)return;
  const changed=data.parts.length!==manifest.parts.length||data.parts.some((p,i)=>p.output!==manifest.parts[i]?.output||p.state!==manifest.parts[i]?.state||p.draft_output!==manifest.parts[i]?.draft_output);
  if(!changed)return;
  const done=data.parts.filter((p,i)=>(p.output&&!manifest.parts[i]?.output)||(p.draft_output&&!manifest.parts[i]?.draft_output));
  manifest=data;drawBoard(data,autoState||{});list();
  if(done.length){
    toast(done.map(p=>"Part "+String(p.number).padStart(2,"0")).join(", ")+" · MP4 အဆင်သင့်ဖြစ်ပါပြီ");
    if(done.some(p=>p.number===number)&&!edited&&!captionEdited)await loadPart()
  }
 }catch(e){console.warn("Draft update",e.message)}finally{watchingDrafts=false}
},4000);
window.syncEdits=n=>{
 if(n!==number)return {};
 if(edited)throw Error("ဇာတ်ကြောင်း ပြောင်းထားလို့ အသံကို အရင်ပြန်ပြင်ဆင်ပါ။");
 return captionEdited?{captions:el("series-captions").value}:{};
};
window.seriesUnsaved=()=>edited||captionEdited;
window.seriesButtons=buttons;
})();
