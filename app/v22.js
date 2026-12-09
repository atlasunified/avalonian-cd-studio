/* AVALONian 2.2 — integrated discovery tools and permanent header workspace.
   This module adds to v2.1 without rewriting existing music/burn services. */
(() => {
  'use strict';
  const $=id=>document.getElementById(id);
  const player=$('integratedPlayer'), dock=$('headerPlayer22');
  if(player&&dock){
    dock.appendChild(player);
    player.classList.add('header-player-inner22');
    const headerTitle=player.querySelector('.player-header');
    if(headerTitle)headerTitle.style.display='none';
  }
  const youtube=$('youtubeDialog'), artists=$('artistDialog');
  const root=document.body;
  function restoreDock(){
    for(const node of [youtube,artists]){
      if(!node)continue;
      if(node.parentElement!==root)root.appendChild(node);
      node.hidden=true;
      node.classList.remove('embedded-modal22');
    }
  }
  // Reattach the same pre-existing scanner/library DOM nodes rather than create
  // duplicate forms, IDs, search state or import handlers.
  const baseRender=window.renderDiscovery20;
  window.renderDiscovery20=function(){
    restoreDock();
    baseRender.apply(this,arguments);
    if(D20el().hidden)return;
    const container=$('embeddedDiscoveryTool22');
    if(!container)return;
    const tool=D20.page==='youtube'?youtube:D20.page==='artistlib'?artists:null;
    if(!tool)return;
    tool.classList.add('embedded-modal22');
    container.appendChild(tool);
    tool.hidden=false; // real in-page workspace, not a dialog
  };
  // Navigation from the existing functions and tool shortcuts lands in full-screen
  // Music Discovery, including the 'Find Video' workflow for linked tracks.
  window.openYoutube=function(){
    clearYoutube();
    if(D20el().hidden)openDiscovery20('youtube');
    else D20nav('youtube');
    renderYoutube();
    setTimeout(()=>$('ytQuery')?.focus(),30);
  };
  window.closeYoutube=function(){
    pendingArtistSongIndex=null;
    clearYoutube();
    D20nav('discover');
  };
  window.openArtistLibrary=function(){
    if(D20el().hidden)openDiscovery20('artistlib');
    else D20nav('artistlib');
    showSavedArtists();
    setTimeout(()=>$('artistQuery')?.focus(),30);
  };
  window.closeArtistLibraryView22=function(){if(!D20el().hidden&&D20.page==='artistlib')D20nav('artists');else if(artists)artists.hidden=true};
  if(artists){
    const close=artists.querySelector('.yt-top button');
    if(close)close.setAttribute('onclick',"D20nav('artists')");
  }
  // Returning to the studio must preserve source selection and CD state.
  const oldClose=window.closeDiscovery20;
  window.closeDiscovery20=function(){restoreDock();oldClose()};
  // Make the header a live status surface, no activity/conversion modal required.
  const act=$('activityFeed22'), conv=$('conversionFeed22');
  const escape=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  let lastJobSignature='';const jobTimes28=new Map();
  async function updateFeed(){
    try{
      const response=await fetch('/api/jobs',{cache:'no-store'});
      if(!response.ok)throw Error('Activity unavailable');
      const jobs=(await response.json()).jobs||[];
      const sig=JSON.stringify(jobs.slice(-15).map(j=>[j.id,j.status,j.progress,j.message]));
      if(sig===lastJobSignature)return;
      lastJobSignature=sig;
      const recent=jobs.slice(-3).reverse();
      window.activityJobs28=jobs.map(j=>{const signature=JSON.stringify([j.status,j.progress,j.message]);const previous=jobTimes28.get(j.id);const at28=previous?.signature===signature?previous.at28:Date.now();jobTimes28.set(j.id,{signature,at28});return {...j,at28}});
      if(window.renderActivity28)window.renderActivity28();else act.innerHTML=recent.length?recent.map(j=>`<div class="feed-entry22" title="${escape(j.message)}"><b class="${escape(j.status)}">${escape(j.status)}</b> ${escape(j.message)}</div>`).join(''):'<span class="muted">No recent activity</span>';
      const conversions=jobs.filter(j=>/convert|download|audio|import|wav|export/i.test(j.message||'')).slice(-3).reverse();
      conv.innerHTML=conversions.length?conversions.map(j=>`<div class="feed-entry22" title="${escape(j.message)}"><b class="${escape(j.status)}">${escape(j.status)}</b> ${escape(j.message)} ${Number.isFinite(Number(j.progress))&&Number(j.progress)>0?escape(j.progress)+'%':''}</div>`).join(''):'<span class="muted">No conversion jobs</span>';
    }catch(_){act.textContent='Activity connection unavailable';conv.textContent='Conversion status unavailable'}
  }
  updateFeed();setInterval(updateFeed,3500);
})();
