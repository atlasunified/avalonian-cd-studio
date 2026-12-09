/* v2.9: persistent shared header, mix mastering, series organization. */
const $29=id=>document.getElementById(id);
const header29=document.querySelector('.studio22-header');
function headerHeight29(){document.documentElement.style.setProperty('--header29-height',Math.ceil(header29.getBoundingClientRect().bottom)+'px')}
new ResizeObserver(headerHeight29).observe(header29);window.addEventListener('resize',headerHeight29);headerHeight29();
function syncWorkspace29(){const b=$29('workspaceToggle29'),open=!D20el().hidden;b.textContent=open?'CD Studio':'Music Discovery';b.setAttribute('aria-pressed',String(open));document.body.classList.toggle('discovery-open',open);headerHeight29()}
const open29=window.openDiscovery20,close29=window.closeDiscovery20;
window.openDiscovery20=function(){open29.apply(this,arguments);syncWorkspace29()};
window.closeDiscovery20=function(){close29.apply(this,arguments);syncWorkspace29()};
function toggleWorkspace29(){if(D20el().hidden)openDiscovery20(D20.page||'discover');else closeDiscovery20()}
// One physical header, player, and activity feed. Discovery search remains a workspace toolbar.
syncWorkspace29();
Object.assign(themeList26,{
 highcontrast:['#101213', '#17191a', '#262929', '#b9c1bf', '#f9faf7', '#dce2de', '#f6de91', '#373e3b'],
 darkterminal:['#171e1b', '#212a25', '#2d3931', '#495c50', '#e0ebe3', '#adc2b2', '#a6ceb3', '#39473e']
});
// v2.8 applies stored theme before these two presets are defined. Restore them
// from the database after initial state arrives, or from the browser immediately.
const lateTheme29=localStorage.getItem('av-theme28');
if(lateTheme29&&lateTheme29 in themeList26)applyTheme28(lateTheme29);
const settings29=window.openSettings20;window.openSettings20=function(){settings29.apply(this,arguments);const picker=$29('theme26');if(!picker)return;for(const [id,label] of [['highcontrast','High Contrast · black / white / yellow'],['darkterminal','Dark Terminal · black / phosphor green']]){const opt=document.createElement('option');opt.value=id;opt.textContent=label;picker.append(opt)}picker.value=document.documentElement.dataset.theme};
// Series name is the existing mix.title; no data migration or new mix records.
const collator29=new Intl.Collator(undefined,{numeric:true,sensitivity:'base'});
function seriesName29(m){return String(m.title||'').trim()||'Untitled Series'}
function mixGroups29(mixes){const groups=new Map();for(const m of mixes){const label=seriesName29(m),key=label.toLocaleLowerCase();if(!groups.has(key))groups.set(key,{key,label,mixes:[]});groups.get(key).mixes.push(m)}return [...groups.values()].sort((a,b)=>collator29.compare(a.label,b.label)).map(g=>({...g,mixes:g.mixes.sort((a,b)=>collator29.compare(String(a.number||'').replace(/^MX\s*/i,''),String(b.number||'').replace(/^MX\s*/i,''))||collator29.compare(a.subtitle||'',b.subtitle||'')||String(a.id).localeCompare(String(b.id)))}))}
const seriesKey29=key=>'@series:'+encodeURIComponent(key).replace(/'/g,'%27');
function openSeries29(key){selectedVirtualArtistId=null;artistDocked=false;selectedArtistAlbum=null;selectedLibraryAlbum='';catalogMode='albums';selectedFolder=key;expandedFolders.add('@mixes');expandedFolders.add(key);visibleLimit=200;$29('search').value='';renderCatalog()}
window.mixTree25=function(depth){const pad=4+Math.min(depth,10)*12,open=expandedFolders.has('@mixes');let html=`<div class="tree-line" style="padding-left:${pad}px"><button class="tree-expander" onclick="toggleFolder('@mixes')">${open?'▾':'▸'}</button><button class="tree-select ${selectedFolder==='@mixes'?'selected':''}" onclick="openMixFolder25('')">CD Mixes</button><span class="node-count">${S.albums.length}</span></div>`;
 if(!open)return html;
 for(const g of mixGroups29(S.albums)){const key=seriesKey29(g.key),expanded=expandedFolders.has(key);html+=`<div class="tree-line" style="padding-left:${pad+12}px"><button class="tree-expander" onclick="toggleFolder('${encodeURIComponent(key)}')">${expanded?'▾':'▸'}</button><button class="tree-select ${selectedFolder===key?'selected':''}" onclick="openSeries29('${esc(key)}')">${esc(g.label)}</button><span class="node-count">${g.mixes.length}</span></div>`;if(expanded)html+=g.mixes.map(m=>`<div class="tree-line" style="padding-left:${pad+24}px"><span class="tree-expander">·</span><button class="tree-select ${selectedFolder==='@mix:'+m.id?'selected':''}" onclick="openMixFolder25('${esc(m.id)}')">MX ${esc(m.number)} · ${esc(m.subtitle)}</button><span class="node-count">${m.tracks.length}</span>${mixReadinessDot210(m)}</div>`).join('')}
 return html;
};
const cards29=window.mixCards25;window.mixCards25=function(mixes,label){const groups=mixGroups29(mixes);return groups.length?groups.map(g=>cards29(g.mixes,g.label)).join(''):'<div class="pad muted">No saved mixes match.</div>'};
const renderMix29=window.renderMixCatalog25;window.renderMixCatalog25=function(local,q){if(catalogMode==='songs' && !selectedFolder.startsWith('@mix:')){
 const tracks=new Map(S.tracks.map(t=>[t.id,t]));
 const groups=mixGroups29(S.albums).filter(g=>selectedFolder==='@mixes'||seriesKey29(g.key)===selectedFolder);
 const parts=[];
 for(const group of groups)for(const mix of group.mixes){
   const rows=mix.tracks.map((id,i)=>({track:tracks.get(id),i})).filter(({track})=>track&&(!q||[track.title,track.artist,mix.title,mix.subtitle].join(' ').toLowerCase().includes(q)));
   if(rows.length)parts.push('<h3>'+esc(group.label)+' · MX '+esc(mix.number)+' · '+esc(mix.subtitle)+'</h3>'+rows.map(({track,i})=>`<div class="catalogrow"><button onclick="preview('${esc(track.id)}')">▶</button><div class="details"><strong>${i+1} · ${esc(track.title)}</strong><div class="artist">${esc(track.artist)}</div></div><span>${ts(track.duration)}</span></div>`).join(''));
 }
 $29('library').innerHTML=parts.join('')||'<p class="hint">No matching songs.</p>';
 $29('modeSongs').classList.add('active');$29('modeAlbums').classList.remove('active');renderFolders(local);$29('folderInfo').textContent='CD Mixes · Songs';return;
}if(!selectedFolder.startsWith('@series:'))return renderMix29(local,q);const g=mixGroups29(matchingMixes25(q)).find(g=>seriesKey29(g.key)===selectedFolder);$29('library').innerHTML='<div class="album-header"><button onclick="openMixFolder25(\'\')">← CD Mixes</button><strong>'+esc(g?.label||'Series')+'</strong></div>'+cards29(g?.mixes||[],g?.label||'Series');$29('modeAlbums').classList.add('active');$29('modeSongs').classList.remove('active');renderFolders(local);$29('folderInfo').textContent='CD Mixes · '+(g?.label||'Series')};
const selectFolder29=window.selectFolder26;window.selectFolder26=function(value){if(value.startsWith('@series:'))return openSeries29(value);return selectFolder29(value)};

// Keep the saved-mix chooser in series order too, not just the source tree.
const oldCD29=window.cd24render;window.cd24render=function(){oldCD29.apply(this,arguments);if(!S||!album())return;const b=$29('normBadge29');if(b){const n=album().audio_normalization;b.textContent=n?'Normalization saved · '+Number(n.target).toFixed(1)+' LUFS':'Original loudness';b.classList.toggle('normalized29',!!n)}};
const N29={mix:null,job:null,run:0};
function normRows29(j){const rows=j.normalization_rows||[];$29('normRows29').innerHTML=rows.length?'<div class="norm-head29"><span>Recording</span><span>Original LUFS</span><span>True peak</span><span>Gain / Target</span></div>'+rows.map(r=>`<div class="norm-row29"><div><strong>${esc(r.title)}</strong><small>${esc(r.artist)}</small></div><span>${Number(r.lufs).toFixed(2)}</span><span>${Number(r.peak).toFixed(2)} dBTP</span><span>${r.gain_db==null?'Measuring…':(r.gain_db>0?'+':'')+Number(r.gain_db).toFixed(2)+' dB / '+Number(r.after_lufs).toFixed(2)+' LUFS'}</span></div>`).join(''):'<div class="pad muted">Analyze the mix to see individual loudness measurements.</div>'}
function openNormalize29(){const a=album();if(!a?.tracks.length)return notify20('Add tracks before normalizing.');N29.mix=a.id;N29.job=null;++N29.run;$29('applyNorm29').disabled=true;$29('normStatus29').textContent=a.audio_normalization?'Saved normalization: '+Number(a.audio_normalization.target).toFixed(2)+' LUFS. Analyze again after changing audio or trims.':'No normalization applied.';normRows29({});$29('normalizeDialog29').showModal()}
async function analyzeNormalize29(){const mid=N29.mix,run=++N29.run;N29.job=null;$29('applyNorm29').disabled=true;$29('normStatus29').textContent='Preparing loudness measurements…';normRows29({});try{const r=await api('mix/normalize-analyze',{album:mid});for(;;){const response=await fetch('/api/jobs/'+encodeURIComponent(r.job),{cache:'no-store'}),d=await response.json();if(!response.ok||!d.job)throw Error(d.error||'Loudness job unavailable');if(run!==N29.run)return;const j=d.job;normRows29(j);$29('normStatus29').textContent=j.message+' · '+(j.progress||0)+'%';if(!['queued','running'].includes(j.status)){if(j.status==='done'){N29.job=r.job;$29('applyNorm29').disabled=false;notify20(j.message,'done')}else notify20(j.message,'error');break}await new Promise(r=>setTimeout(r,800))}}catch(e){if(run===N29.run)$29('normStatus29').textContent=e.message;notify20(e.message,'error')}}
async function applyNormalize29(){if(!N29.job)return;try{await api('mix/normalize-apply',{album:N29.mix,job:N29.job});CD24.plan=null;await refresh();$29('normStatus29').textContent='Normalization saved. Gain will be applied during CD preflight.';$29('applyNorm29').disabled=true;notify20('Mix loudness normalization saved','done')}catch(e){$29('normStatus29').textContent=e.message;notify20(e.message,'error')}}
async function resetNormalize29(){try{await api('mix/normalize-reset',{album:N29.mix});++N29.run;N29.job=null;CD24.plan=null;await refresh();$29('normStatus29').textContent='Original loudness restored for this mix.';$29('applyNorm29').disabled=true;normRows29({});notify20('Mix normalization reset')}catch(e){notify20(e.message,'error')}}
const scanBtn29=document.querySelector('button[onclick="scanMix27()"]');if(scanBtn29){const b=document.createElement('div');b.id='normBadge29';b.className='hint';scanBtn29.parentElement.after(b)}
// Credit must be separate from the song. Prefer real structured credit. Do not
// use a stale cached artist_name if it matches a non-artist card's song title.
function credited29(a){if(!a)return '';const clean=v=>typeof v==='string'?v.trim():'';const title=clean(a.title);const video=!!a.video_id||['song','video'].includes(a.type);const albumRow=a.type==='album'||String(a.browse_id||'').startsWith('MPRE');const explicitArtist=a.type==='artist'&&!video&&!albumRow;
 const artist=clean(a.artist),credit=clean(a.artist_credit)||clean(a.artist_name);const different=v=>v&&v.toLocaleLowerCase()!==title.toLocaleLowerCase();
 if(video||albumRow||!explicitArtist)return [clean(a.artist_credit),artist,credit].find(different)||'';
 return clean(a.artist_credit)|| (different(artist)&&(!String(a.browse_id||'').startsWith('UC')||different(credit))?artist:'') || title;
}
window.artistName28=credited29;
let exploreToken29=0;
window.explore28=async function(i){const a=D23.feedRows?.[i];if(!a)return notify20('This result is no longer available. Refresh discovery.');const token=++exploreToken29;let name=credited29(a);if(!name){try{const r=await d23get('music/artist-credit',{video_id:a.video_id||'',browse_id:a.browse_id||''});if(token!==exploreToken29)return;name=r.artist||''}catch(e){return notify20('Artist credit unavailable: '+e.message,'error')}}if(!name)return notify20('No credited artist returned for this recording. Search by artist name manually.');return D20artistByName(name)};
// Always pass the stable card index to the explicit artist action; Find / Import
// stays a separate recording action. Never turn a track title into an artist query.
window.d23feedOpen=function(i){const a=D23.feedRows?.[i];if(!a)return notify20('Refresh discovery to retry.');if(a.playlist_id)return d23playlist(a.playlist_id);if(a.video_id||['song','video'].includes(a.type))return d23openVideoRows([a],a.title);if(a.type==='album')return d23searchExactAlbum(a.title,credited29(a));return explore28(i)};
window.d23ytCard=function(a,i){const song=!!a.video_id||['song','video'].includes(a.type);const primary=a.playlist_id?'Open playlist':song?'Find / Import':a.type==='album'?'View album':'Explore artist';const secondary=!a.playlist_id&&(song||a.type==='album')?'Explore artist':a.url?'Source':'';return D20card(a.title,credited29(a)||a.artist,a.artwork,(a.rank?'#'+a.rank+' · ':'')+(a.type||''),primary,`d23feedOpen(${i})`,secondary,secondary==='Explore artist'?`explore28(${i})`:`d23feedSource(${i})`)};
