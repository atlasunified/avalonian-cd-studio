/* v2.8: integrated notifications, reliable discovery actions, reviewable mix QC and durable themes. */
const el28=id=>document.getElementById(id);
// The persistent header feed is the destination for ordinary notifications.
// Destructive operations and the final physical burn retain explicit confirmation.
const notices28=[];
window.renderActivity28=function(){
 const feed=el28('activityFeed22'),mirror=el28('discoveryActivity28');
 const jobs=(window.activityJobs28||[]).slice(-10).reverse();
 const items=[...notices28.slice(-10).reverse(),...jobs].sort((a,b)=>(b.at28||0)-(a.at28||0)).slice(0,14);
 const html=items.length?items.map(j=>`<div class="feed-entry22" title="${esc(j.message||'')}"><b class="${esc(j.status||'info')}">${esc(j.status||'info')}</b> ${esc(j.message||'')}</div>`).join(''):'<span class="muted">No recent activity</span>';
 if(feed)feed.innerHTML=html;
 if(mirror)mirror.innerHTML=html;
};
window.notify20=function(message,status='info'){
 const text=String(message??'').trim();if(!text)return;
 if(notices28.at(-1)?.message===text)return;
 notices28.push({message:text,status,at28:Date.now()});if(notices28.length>40)notices28.shift();
 renderActivity28();
};
window.alert=message=>notify20(message,/fail|error|unavailable|blocked|could not/i.test(String(message))?'error':'info');
let lastDiscInfo28='';const di28=el28('discInfo');
if(di28)new MutationObserver(()=>{const text=di28.textContent.trim();if(text&&text!==lastDiscInfo28){lastDiscInfo28=text;notify20(text,/unavailable|no optical|failed/i.test(text)?'error':'info')}}).observe(di28,{childList:true,characterData:true,subtree:true});
// The one capacity warning is displayed in the existing pill. Remove the
// duplicate line without removing the ID used by the older render functions.
const cd28base=window.cd24render;window.cd24render=function(){cd28base.apply(this,arguments);if(!S||!album())return;const bubble=el28('mixRemaining');if(bubble&&cd24limit()===null)bubble.textContent='Insert disc or choose manual plan';};
// Render an activity mirror while Discovery covers the main header.
// Use the provider's actual artist credit, never a song title as an artist.
function artistName28(a){if(!a)return '';if(a.artist_name)return String(a.artist_name).trim();if(String(a.browse_id||'').startsWith('UC'))return String(a.title||a.artist||'').trim();if(a.artist)return String(a.artist).trim();return a.type==='artist'?String(a.title||'').trim():''}
function explore28(i){const a=D23.feedRows?.[i],name=artistName28(a);if(!name)return notify20('No artist credit is available for this recording. Search the artist by name.');D20artistByName(name)}
function directVideo28(a){const id=String(a.video_id||a.id||'');if(!/^[A-Za-z0-9_-]{11}$/.test(id))return null;return {id,url:'https://www.youtube.com/watch?v='+id,title:String(a.title||'YouTube recording'),channel:artistName28(a)||String(a.artist||''),duration:Number(a.duration)||0,thumbnail:a.artwork||a.thumbnail||'https://i.ytimg.com/vi/'+id+'/mqdefault.jpg',imported:(S?.tracks||[]).some(t=>t.youtube_id===id&&t.status!=='error'),artist_match:false}}
window.d23openVideoRows=function(rows,label){
 // Navigate first, then populate the mounted scanner once. Do not depend on
 // a reset-prone old modal or on a provider-supplied watch URL.
 pendingArtistSongIndex=null;D23.linkTarget=null;
 if(D20el().hidden)openDiscovery20('youtube');else D20nav('youtube');
 clearYoutube();const videos=rows.map(directVideo28).filter(Boolean);const first=rows[0]||{};const query=[artistName28(first),first.title].filter(Boolean).join(' ');
 el28('ytQuery').value=query||String(label||'');ytResults=videos;ytBusy=false;ytSelected.clear();
 if(videos.length){if(videos.length===1&&!videos[0].imported)ytSelected.add(videos[0].id);el28('ytInfo').textContent=`${label||'Selected recordings'} · ${videos.length} recording(s) ready to select and import`;renderYoutube();return}
 if(el28('ytQuery').value.trim().length>=2){searchYoutube('general');return}
 el28('ytInfo').textContent='No usable video reference returned. Search for the recording manually.';renderYoutube();
};
window.d23feedOpen=function(i){const a=D23.feedRows?.[i];if(!a)return notify20('That result is no longer available. Refresh discovery.');if(a.playlist_id)return d23playlist(a.playlist_id);if(a.video_id||['song','video'].includes(a.type))return d23openVideoRows([a],a.title);if(a.type==='album'){return d23searchExactAlbum(a.title,artistName28(a))}return explore28(i)};
window.d23ytCard=function(a,i){const song=!!a.video_id||['song','video'].includes(a.type);const primary=a.playlist_id?'Open playlist':song?'Find / Import':'Explore';const secondary=!a.playlist_id&&(song||a.type==='album')&&artistName28(a)?'Explore artist':a.url?'Source':'';return D20card(a.title,a.artist,a.artwork,(a.rank?'#'+a.rank+' · ':'')+(a.type||''),primary,`d23feedOpen(${i})`,secondary,secondary==='Explore artist'?`explore28(${i})`:`d23feedSource(${i})`)};
window.d23scanSong=function(q){pendingArtistSongIndex=null;D23.linkTarget=null;if(D20el().hidden)openDiscovery20('youtube');else D20nav('youtube');clearYoutube();el28('ytQuery').value=q;searchYoutube('general')};
// Album track Find Video: open the mounted scanner before installing linking
// state, avoiding reset of the target index as the page changes.
window.D20video=function(i){const b=D20albumReady();if(!b)return notify20('Import album first.');const a={...D20.artist},albums=D20.albums,t=b.tracks?.[i];if(!t)return;
 if(D20el().hidden)openDiscovery20('youtube');else D20nav('youtube');clearYoutube();
 D23.linkTarget={artist:a,albumId:b.id,index:i};selectedArtistResult={artist:a,albums};selectedArtistAlbum=b;pendingArtistSongIndex=i;
 el28('ytQuery').value=[t.artist||a.name,t.title].filter(Boolean).join(' ');searchYoutube('artist');notify20('Select Link to album track on the matching recording.');
};
// Durable appearance. Store immediately in browser AND Data/library.json.
// On an upgrade or changed localhost port, the database restores the theme.
Object.assign(themeList26,{
 midnight:['#18222e', '#232e3a', '#303e4b', '#4a6072', '#e4eaf0', '#b1c1cf', '#a2c7df', '#3b4c5a'],
 terracotta:['#29231f', '#382f29', '#463a33', '#66564a', '#f0e9df', '#ccbfb3', '#e1b593', '#50443c'],
 ocean:['#192728', '#233334', '#304345', '#486466', '#e4eded', '#b2cac8', '#9ccdc3', '#394e50'],
 terminal:['#20271e', '#2a3428', '#384335', '#54634e', '#e6ece2', '#bccab6', '#bacc9c', '#434f40']
});
const theme28base=window.setTheme26;let themeChange28=0,themeLoaded28=false,themeQueue28=Promise.resolve();
function applyTheme28(name){if(!(name in themeList26))name='dark';theme28base(name);if(el28('theme26'))el28('theme26').value=name}
// v2.6's startup knows only its four themes; remember the new values across reloads.
const stored28=localStorage.getItem('av-theme28')||localStorage.getItem('av-theme26')||'dark';applyTheme28(stored28);
window.setTheme26=function(name){if(!(name in themeList26))return;themeChange28++;applyTheme28(name);localStorage.setItem('av-theme28',name);themeQueue28=themeQueue28.catch(()=>{}).then(()=>api('preferences/theme',{theme:name})).catch(e=>notify20('Theme saved in browser; database preference unavailable: '+e.message,'error'));};
function restoreTheme28(){if(themeLoaded28||!S)return;themeLoaded28=true;if(themeChange28)return;const saved=S.preferences?.theme;if(saved&&saved in themeList26){applyTheme28(saved);localStorage.setItem('av-theme28',saved)}else if(stored28!=='dark'){window.setTheme26(stored28)}}
const themeRender28=window.render;window.render=function(){themeRender28.apply(this,arguments);restoreTheme28()};
if(S)restoreTheme28();
const settings28=window.openSettings20;window.openSettings20=function(){settings28.apply(this,arguments);const picker=el28('theme26');if(!picker)return;for(const [id,label] of [['midnight','Midnight · electric blue'],['terracotta','Terracotta · copper / sand'],['ocean','Ocean · deep teal / mint'],['terminal','Terminal · phosphor green']]){const o=document.createElement('option');o.value=id;o.textContent=label;picker.append(o)}picker.value=document.documentElement.dataset.theme};
// Mix scanner: show measured rows immediately and update while metadata
// requests run. Keep a completed scan visible when reopening the dialog.
const scans28=new Map();let scanEpoch28=0;
function time28(n){return n==null||!Number.isFinite(Number(n))?'—':dur27(Number(n))}
window.scanRows27=function(){const area=el28('scanRows27'),rows=AUD27.results||[],scan=scans28.get(AUD27.scanMix);
 if(!rows.length){area.innerHTML='<div class="scan-empty28">No measured rows yet. Results appear here as each audio file is checked.</div>';return}
 area.innerHTML=`<div class="scan-head28"><span>Recording</span><span>Actual / Mix</span><span>Listed / Δ</span><span>Result / edit</span></div>`+rows.map((r,i)=>{const diff=Number(r.difference);const known=r.difference!=null&&Number.isFinite(diff);const candidates=r.candidates||[];return `<div class="audit27 ${esc(r.status||'unknown')}"><div><strong>${esc(r.title||'Untitled')}</strong><small>${esc(r.artist||'Artist unknown')}</small><small>${esc(r.error||r.reference?.source||'No reference length')}</small>${r.lookup_error?'<small>Metadata service unavailable</small>':''}</div><div>File ${time28(r.actual)}<br>Mix ${time28(r.effective)}</div><div>Listed ${time28(r.reference?.seconds)}<br>${known?(diff>=0?'+':'')+diff.toFixed(2)+' s':'Unverified'}</div><div><b>${r.status==='ok'?'PASS':r.status==='review'?'REVIEW':r.status==='unavailable'?'MISSING AUDIO':'UNVERIFIED'}</b><br><button class="tiny" data-edit28="${i}" ${r.status==='unavailable'?'disabled':''}>Edit waveform</button></div>${candidates.length?`<div class="scan-match28"><label>MusicBrainz recording candidate (review before applying)<select data-candidate28="${i}">${candidates.map(c=>`<option value="${esc(c.id)}">${esc(c.artist)} — ${esc(c.title)} · ${time28(c.duration)}${c.disambiguation?' · '+esc(c.disambiguation):''}</option>`).join('')}</select></label><button data-match28="${i}" ${scan?.job&&scan.status==='done'?'':'disabled'}>Use selected metadata</button></div>`:''}</div>`}).join('');
 area.querySelectorAll('[data-edit28]').forEach(b=>b.onclick=()=>openAudio27(rows[Number(b.dataset.edit28)].id,AUD27.scanMix));
 area.querySelectorAll('[data-match28]').forEach(b=>b.onclick=async()=>{const i=Number(b.dataset.match28),row=rows[i],rid=area.querySelector(`[data-candidate28="${i}"]`).value;b.disabled=true;try{const result=await api('mix/confirm-metadata',{job:scan.job,track:row.id,recording_id:rid});row.title=result.track.title;row.artist=result.track.artist;row.candidates=[];const activeRow=scan?.rows?.find(x=>x.id===row.id);if(activeRow)activeRow.candidates=[];row.reference={seconds:result.track.reference_duration||null,source:'MusicBrainz candidate approved by user'};row.difference=row.reference.seconds==null?null:row.effective-row.reference.seconds;row.status=row.difference==null?'unknown':Math.abs(row.difference)>3?'review':'ok';await refresh();scanRows27();notify20('Recording metadata saved: '+row.title,'done')}catch(e){b.disabled=false;notify20(e.message,'error')}});
};
window.scanMix27=async function(forceLookup=false){const a=album();if(!a?.tracks.length)return notify20('Add songs to your mix first.');const mid=a.id,token=++scanEpoch28,prior=scans28.get(mid),lookup=forceLookup||el28('lookup27').checked;
 AUD27.scanMix=mid;AUD27.results=prior?.rows||[];if(!el28('scanDialog27').open)el28('scanDialog27').showModal();scanRows27();el28('scanStatus27').textContent='Checking local audio…';
 const scan={job:null,rows:AUD27.results,status:'running'};scans28.set(mid,scan);
 try{const r=await api('mix/audio-scan',{album:mid,online_lookup:lookup,match_metadata:forceLookup});scan.job=r.job;
  for(;;){const response=await fetch('/api/jobs/'+encodeURIComponent(r.job),{cache:'no-store'});const data=await response.json();if(!response.ok||!data.job)throw Error(data.error||'Scan job unavailable');const j=data.job;
   const sig=JSON.stringify(j.audit||[])+j.status,changed=scan.sig!==sig;scan.sig=sig;if(Array.isArray(j.audit))scan.rows=j.audit;scan.status=j.status;
   if(token===scanEpoch28&&AUD27.scanMix===mid){AUD27.results=scan.rows;if(changed)scanRows27();el28('scanStatus27').textContent=(j.message||'Scanning')+' · '+scan.rows.length+'/'+a.tracks.length+' tracks · '+(j.progress||0)+'%'}
   if(!['queued','running'].includes(j.status)){const summary=scan.rows.length+' tracks measured · '+scan.rows.filter(x=>x.status==='review').length+' need duration review · '+scan.rows.filter(x=>x.status==='unavailable').length+' missing audio · '+scan.rows.filter(x=>x.status==='unknown').length+' unverified. '+(j.status==='error'?'Scan error: '+j.message:'No audio changed.');if(token===scanEpoch28&&AUD27.scanMix===mid)el28('scanStatus27').textContent=summary;notify20(summary,j.status==='error'?'error':'done');break}
   await new Promise(resolve=>setTimeout(resolve,850));
  }
 }catch(e){if(token===scanEpoch28)el28('scanStatus27').textContent='Scan failed: '+e.message;notify20('Mix scan: '+e.message,'error')}
};
renderActivity28();
