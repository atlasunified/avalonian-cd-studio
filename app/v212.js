/* v2.12 — adjacent-column resizing, compact burn desk, unified mastering. */
const $212=id=>document.getElementById(id);
(()=>{
 const grid=$212('studioLayout'),panels=[...grid.querySelectorAll(':scope > .panel')];
 let widths;try{widths=JSON.parse(localStorage.getItem('avalonian-columns-v212')||'null')}catch(_){}
 if(!Array.isArray(widths)||widths.length!==3||widths.some(x=>!Number.isFinite(x)||x<=0)){
   let old;try{old=JSON.parse(localStorage.getItem('avalonian-columns-v21')||'null')}catch(_){}
   widths=Array.isArray(old)&&old.length===2&&old[0]>0&&old[1]>0&&old[0]+old[1]<100?[old[0],old[1],100-old[0]-old[1]]:[60,25,15];
 }
 const apply=()=>widths.forEach((x,i)=>grid.style.setProperty('--w212-'+i,x+'fr'));
 const persist=()=>localStorage.setItem('avalonian-columns-v212',JSON.stringify(widths));apply();
 grid.querySelectorAll(':scope > .splitter').forEach(old=>{
  const h=old.cloneNode(true);old.replaceWith(h);const n=Number(h.dataset.split)-1;
  function adjust(base,delta){const sum=base[n]+base[n+1],available=Math.max(1,grid.clientWidth-14),min=Math.min(sum/2,Math.max(8,140/available*100));widths=base.slice();widths[n]=Math.min(sum-min,Math.max(min,base[n]+delta));widths[n+1]=sum-widths[n];apply()}
  let drag=null;h.addEventListener('pointerdown',e=>{if(innerWidth<=950)return;e.preventDefault();drag={x:e.clientX,base:widths.slice(),available:grid.clientWidth-14};h.setPointerCapture(e.pointerId);h.classList.add('dragging')});
  h.addEventListener('pointermove',e=>{if(drag)adjust(drag.base,(e.clientX-drag.x)/drag.available*100)});
  const end=()=>{if(drag){drag=null;persist();h.classList.remove('dragging')}};h.addEventListener('pointerup',end);h.addEventListener('pointercancel',end);h.addEventListener('lostpointercapture',end);
  h.addEventListener('keydown',e=>{if(!['ArrowLeft','ArrowRight'].includes(e.key))return;e.preventDefault();adjust(widths.slice(),(e.key==='ArrowRight'?1:-1)*1);persist()});
  h.addEventListener('dblclick',()=>{widths=[60,25,15];apply();persist()});
 });
})();
// Keep the compact controls in a single wrapping strip, with no forced full-width rows.
(()=>{const setup=document.querySelector('.burn-setup'),strip=document.createElement('div');strip.className='disc-strip212';const parts=[...setup.children];
 const preset=$212('discPreset').closest('label'),gap=$212('gapMode27').closest('label'),speed=$212('burnSpeed').closest('label'),eject=$212('burnEject').closest('label');
 const drive=$212('burnDrive'),detect=setup.querySelector('[onclick="loadBurnDrives()"]'),diag=setup.querySelector('[onclick="diagnoseBurner()"]');
 detect.textContent='Detect';detect.title='Detect CD drive';diag.textContent='Diagnose';diag.title='Diagnose CD drive';
 for(const [el,text] of [[preset,'Disc size'],[gap,'Spacing'],[speed,'Speed']]){el.firstChild.textContent=text;el.className='disc-field212';}
 const driveLabel=document.createElement('label');driveLabel.className='disc-field212 drive212';driveLabel.append('Drive',drive);
 const action=document.createElement('div');action.className='disc-actions212';action.append($212('burnAction24'),setup.querySelector('[onclick="cancelBurn()"]'));
 strip.append(preset,gap,speed,driveLabel,detect,diag,eject,$212('burnRemaining'));
 const title=parts[0],plan=$212('discPlan24'),info=$212('discInfo');setup.replaceChildren(title,strip,plan,info,action);
})();
// Auto-save the previously open mix before selecting another one. Serialize rapid clicks.
let switchQueue212=Promise.resolve();
const browseMix212=window.openMixFolder25;
function selectMix212(id){switchQueue212=switchQueue212.catch(()=>{}).then(async()=>{
 if(!id||!S||!S.albums.some(x=>x.id===id))return;
 const a=album();if(a.id===id)return;
 await api('albums/save',{id:a.id,title:$212('aTitle').value,number:$212('aNum').value,subtitle:$212('aSubtitle').value});
 await api('albums/selection',{id});CD24.plan=null;await refresh();notify20('Mix saved · opened MX '+album().number,'done');
 }).catch(e=>notify20('Mix selection failed: '+e.message,'error'));return switchQueue212}
window.openMix24=id=>window.openMixFolder25(id);
window.openMixFolder25=function(id){browseMix212(id);if(id)return selectMix212(id)};
// The existing dialogs share the same underlying audio functions. Move normalization
// into the mastering workspace; keep the waveform editor as a focused sub-tool.
const master212=$212('scanDialog27'),norm212=$212('normalizeDialog29');
const originalScan212=window.scanMix27, originalRows212=window.scanRows27, originalTrim212=window.saveTrim27;
const reviewPane212=document.createElement('section');reviewPane212.id='reviewPane212';
const normPane212=document.createElement('section');normPane212.id='normPane212';normPane212.hidden=true;
const head212=master212.querySelector('.yt-top');head212.querySelector('h2').textContent='Audio Mastering';
for(const node of [...master212.children])if(node!==head212)reviewPane212.append(node);
for(const node of [...norm212.children])if(!node.classList.contains('yt-top'))normPane212.append(node);
const summary212=document.createElement('div');summary212.id='masterSummary212';summary212.className='master-summary212';
const nav212=document.createElement('div');nav212.className='master-nav212';nav212.innerHTML='<button id="reviewTab212" onclick="masterTab212(\'review\')">01 · Duration & metadata</button><button id="normTab212" onclick="masterTab212(\'norm\')">02 · Loudness</button><button id="commitTab212" onclick="masterTab212(\'commit\')">03 · Apply to masters</button>';
const commitPane212=document.createElement('section');commitPane212.id='commitPane212';commitPane212.hidden=true;commitPane212.innerHTML='<h3>Write approved edits to audio masters</h3><p class="hint">Apply saved trims and loudness gain permanently to managed CD-format WAV downloads. Shared mixes use the same recording. External originals are never overwritten; their edits are applied only during burn preparation.</p><div id="commitSummary212"></div><button class="primary" id="commitAction212" onclick="commitFromMaster212()">Commit approved edits to masters</button><p class="hint">One temporary output at a time; no retained duplicate masters. Irreversible after replacement.</p>';
master212.append(summary212,nav212,reviewPane212,normPane212,commitPane212);
const reviewTools212=reviewPane212.querySelector('.row');const accept212=document.createElement('button');accept212.id='approveAll212';accept212.textContent='Pass all flagged lengths';accept212.onclick=()=>approveLengths212();reviewTools212.append(accept212);
const filter212=document.createElement('label');filter212.className='toggle';filter212.innerHTML='<input type="checkbox" id="reviewOnly212" onchange="scanRows27()"> Review only';reviewTools212.append(filter212);
const scanInfo212=reviewPane212.querySelector('p.hint');scanInfo212.textContent='Compare actual audio with release lengths (±3 s). Approve intentional live/alternate versions or trim them. Metadata-only changes do not modify the audio.';
const applyNormButton212=$212('applyNorm29');applyNormButton212.textContent='Save gain adjustments';const autoNorm212=document.createElement('button');autoNorm212.className='primary';autoNorm212.textContent='Analyze & save normalization';autoNorm212.onclick=async()=>{autoNorm212.disabled=true;try{await analyzeNormalize29();if(N29.job)await applyNormalize29();updateMaster212()}finally{autoNorm212.disabled=false}};applyNormButton212.parentNode.prepend(autoNorm212);
function masterMix212(){return S?.albums.find(m=>m.id===AUD27.scanMix)||album()}
function updateMaster212(){if(!S||!album())return;const a=masterMix212(),s=a.mastering_status||{},rows=AUD27.results||[],pending=rows.filter(r=>['unknown','review'].includes(r.status)).length;
 summary212.innerHTML=`<div><small>MIX</small><strong>MX ${esc(a.number)} · ${esc(a.subtitle)}</strong></div><div><small>DURATION</small><strong>${ts(total(a))}</strong></div><div><small>REVIEW</small><strong class="${s.scan==='complete'?'pass212':''}">${s.scan==='complete'?'Complete':s.scan==='review'?s.pending+' pending':'Scan required'}</strong></div><div><small>LOUDNESS</small><strong class="${s.normalized?'pass212':''}">${s.normalized?'Normalized':'Not normalized'}</strong></div>`;
 accept212.disabled=!pending||scans28.get(a.id)?.status==='running';const edits=Object.keys(a.audio_edits||{}).length,gains=Object.values(a.audio_normalization?.gains||{}).filter(x=>Math.abs(x)>1e-6).length;
 const managed=S.tracks.filter(t=>a.tracks.includes(t.id)&&t.online_managed);
 const tags=managed.filter(t=>t.master_tags_pending).length;
 const flagged=managed.filter(t=>t.title_needs_review);
 $212('commitSummary212').textContent=`${tags} reviewed tag update(s) · ${edits} pending trim(s) · ${gains} nonzero gain adjustment(s) · ${s.ready?'Review and normalization complete':'Complete review and normalization first'}`;
 $212('commitAction212').disabled=!s.ready||flagged.length>0||!(edits||gains||tags);for(const t of flagged){const b=document.createElement('button');b.textContent='Repair title · '+(t.title||'Untitled');b.onclick=()=>repairTags(t.id);$212('commitSummary212').append(b)}}
function masterTab212(tab){for(const [key,pane] of [['review',reviewPane212],['norm',normPane212],['commit',commitPane212]]){pane.hidden=key!==tab;$212(key+'Tab212').classList.toggle('active',key===tab)}updateMaster212()}
function initNorm212(){const a=masterMix212();if(N29.mix===a.id)return;N29.mix=a.id;N29.job=null;++N29.run;$212('applyNorm29').disabled=true;$212('normStatus29').textContent=a.mastering_status?.normalized?'Saved normalization · '+Number(a.audio_normalization.target).toFixed(2)+' LUFS':'Analyze the actual trimmed audio before applying gain.';normRows29({})}
window.openNormalize29=function(){openMastering212('norm')};
function openMastering212(tab='review'){const a=album();if(!a?.tracks.length)return notify20('Add tracks to your mix first.');AUD27.scanMix=a.id;const active=scans28.get(a.id);AUD27.results=active?.status==='running'?active.rows:(a.mastering_status?.scan!=='not_scanned'?a.audio_qc210?.rows||[]:[]);if(active?.status==='done'&&AUD27.results.length){AUD27.results=AUD27.results.map(r=>({...r,candidates:active.rows.find(x=>x.id===r.id)?.candidates||[]}))}if(!master212.open)master212.showModal();initNorm212();masterTab212(tab);scanRows27();if(tab==='review'&&!AUD27.results.length&&active?.status!=='running')scanMix27();}
window.scanRows27=function(){originalRows212.apply(this,arguments);const rows=AUD27.results||[];const area=$212('scanRows27');area.querySelectorAll('.audit27').forEach((e,i)=>{const r=rows[i];if(!r)return;e.hidden=$212('reviewOnly212').checked&&!['review','unknown','unavailable'].includes(r.status);const state=e.querySelector('b');if(r.status==='accepted'&&state){state.textContent='PASS · approved';state.classList.add('pass212')}const old=e.querySelector('[data-edit28]')?.nextElementSibling;if(old?.tagName==='BUTTON'&&old.textContent==='Accept length'){old.textContent='Pass';old.onclick=()=>approveLengths212([r.id]);old.disabled=scans28.get(AUD27.scanMix)?.status==='running'}const wave=e.querySelector('[data-edit28]');if(wave)wave.textContent='Trim / audition';});updateMaster212()};
async function approveLengths212(ids){const rows=AUD27.results||[];ids=ids||rows.filter(r=>['review','unknown'].includes(r.status)).map(r=>r.id);if(!ids.length)return;try{await api('mix/accept-duration',{album:AUD27.scanMix,tracks:ids,confirm:true});await refresh();for(const r of rows)if(ids.includes(r.id))r.status='accepted';scanRows27();notify20('Approved '+ids.length+' recording length(s)','done')}catch(e){notify20(e.message,'error')}}
window.scanMix27=async function(force=false){if(!master212.open){return openMastering212('review')}masterTab212('review');await originalScan212(force);updateMaster212()};
window.saveTrim27=async function(){await originalTrim212();if(master212.open){const a=masterMix212(),old=AUD27.results||[];if(a.audio_qc210?.rows)AUD27.results=a.audio_qc210.rows.map(r=>({...r,candidates:old.find(x=>x.id===r.id)?.candidates||[]}));initNorm212();scanRows27();updateMaster212()}};
const normApply212=window.applyNormalize29;window.applyNormalize29=async function(){await normApply212();updateMaster212()};
const normReset212=window.resetNormalize29;window.resetNormalize29=async function(){await normReset212();updateMaster212()};
async function commitFromMaster212(){await commitMasters210();const a=masterMix212();AUD27.results=a.audio_qc210?.rows||[];scanRows27();updateMaster212()}
// Single full-bleed startup graphic supplied by the user. Sound remains in the Windows launcher.
window.showStartup210=function(){if($212('startup210'))return;const d=document.createElement('dialog');d.id='startup210';d.className='startup212';d.innerHTML='<img class="startup-art210" src="/ui/janette211.jpg" alt="Janette — AVALONian CD Studio"><button class="startup-skip212" aria-label="Continue to CD Studio" onclick="this.closest(\'dialog\').close()">Continue</button>';document.body.append(d);d.showModal();d.addEventListener('cancel',e=>e.preventDefault())};
