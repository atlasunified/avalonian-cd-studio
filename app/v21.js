/* AVALONian v2.1: consistent header tools, no list in Mix Information, artwork, CD diagnostic modal. */
(() => {
  const storageKey='avalonian-columns-v21';
  // Preserve user-resized layouts only after the user starts resizing this release.
  const previous=localStorage.getItem(storageKey);
  const widths=previous?JSON.parse(previous):[60,25];
  const layout=document.getElementById('studioLayout');
  layout.style.setProperty('--col1',widths[0]+'%');layout.style.setProperty('--col2',widths[1]+'%');
  // Earlier resize handlers bind the same dividers. Capture pointer events here
  // to use 60/25/15 defaults and retain the new release's widths.
  document.querySelectorAll('#studioLayout .splitter').forEach(div => {
    const replacement=div.cloneNode(true);div.parentNode.replaceChild(replacement,div);
    replacement.addEventListener('pointerdown',ev=>{
      if(innerWidth<950)return;ev.preventDefault();replacement.setPointerCapture(ev.pointerId);
      const index=Number(replacement.dataset.split);
      const move=e=>{
        const bounds=layout.getBoundingClientRect();const x=(e.clientX-bounds.left)/bounds.width*100;
        if(index===1)widths[0]=Math.min(75,Math.max(25,x));
        else widths[1]=Math.max(15,Math.min(60,x-widths[0]));
        if(widths[0]+widths[1]>91){if(index===1)widths[0]=91-widths[1];else widths[1]=91-widths[0]}
        layout.style.setProperty('--col1',widths[0]+'%');layout.style.setProperty('--col2',widths[1]+'%');
      };
      const stop=()=>{replacement.removeEventListener('pointermove',move);localStorage.setItem(storageKey,JSON.stringify(widths));};
      replacement.addEventListener('pointermove',move);replacement.addEventListener('pointerup',stop,{once:true});replacement.addEventListener('pointercancel',stop,{once:true});
    });
    replacement.addEventListener('dblclick',()=>{widths[0]=60;widths[1]=25;layout.style.setProperty('--col1','60%');layout.style.setProperty('--col2','25%');localStorage.setItem(storageKey,JSON.stringify(widths))});
  });
  const originalRender=window.render;
  window.render=function(){originalRender.apply(this,arguments);renderMixArt21()};
  window.renderMixCards20=()=>{};
  window.diagnoseBurner=async function(){
    const dialog=document.getElementById('diag21');const output=document.getElementById('burnDiagnosis');const device=document.getElementById('burnDrive').value;
    output.replaceChildren();dialog.showModal();
    if(!device){const p=document.createElement('p');p.textContent='Select an optical drive in the Burn Sequence first.';output.appendChild(p);return}
    const status=document.createElement('p');status.textContent='Running non-writing diagnostics…';output.appendChild(status);
    try {
      const result=await api('burn/diagnose',{device_id:device,mode:document.getElementById('gapMode27')?.value||'tao'});status.remove();
      (result.stages||[]).forEach(stage=>{
        const row=document.createElement('div');row.className='diag-line21 '+(stage.ok?'ok':'fail');
        row.textContent=(stage.ok?'PASS':'FAIL')+' · '+stage.step+(stage.detail?' · '+stage.detail:'');output.appendChild(row);
      });
      (result.recommendations||[]).forEach(t=>{const row=document.createElement('p');row.className='hint';row.textContent=t;output.appendChild(row)});
      if(result.available_seconds){const row=document.createElement('p');row.textContent='Estimated disc space (exact audio check at burn): '+ts(result.available_seconds);output.appendChild(row)}
      if(result.writable){detectedDiscSeconds=result.available_seconds;if(typeof CD24!=='undefined')CD24.disc={...result,available_sectors:result.available_sectors};window.render()}else{detectedDiscSeconds=null;if(typeof CD24!=='undefined'){CD24.disc=null;CD24.plan=null;}window.render()}
    }catch(e){status.textContent='Diagnostic failed: '+e.message;status.className='diag-line21 fail'}
  };
})();
function openActivity21(){const d=document.getElementById('activity21');const original=document.getElementById('jobs');const mount=document.getElementById('activity21mount');if(original&&original.parentNode!==mount)mount.append(original);d.showModal()}
function openConversions21(){openActivity21()}
function renderMixArt21(){if(typeof album!=='function'||!S)return;const a=album();const area=document.getElementById('mixArtwork21');if(!area||!a)return;
 if(area.dataset.mixId===a.id)return;area.dataset.mixId=a.id;
 const image=document.createElement('img');image.alt='Artwork for '+a.subtitle;image.src='/api/mix-cover/'+encodeURIComponent(a.id)+'?t='+Date.now();
 image.onerror=()=>{area.replaceChildren();area.textContent='No disc artwork selected'};
 area.replaceChildren(image);
}
async function uploadMixArt21(input){if(!input.files?.length)return;const f=input.files[0];if(f.size>5*1024*1024){alert('Cover artwork must be under 5 MB');return}
 try {const data=await new Promise((resolve,reject)=>{const r=new FileReader();r.onload=()=>resolve(String(r.result).split(',')[1]);r.onerror=()=>reject(Error('Cannot read artwork'));r.readAsDataURL(f)});
 await api('mix-artwork',{id:album().id,data});document.getElementById('mixArtwork21').dataset.mixId='';renderMixArt21();notify20('Disc artwork saved')}
 catch(e){alert('Artwork could not be saved: '+e.message)}finally{input.value=''}
}
async function clearMixArt21(){if(!confirm('Remove artwork for this disc?'))return;try{await api('mix-artwork',{id:album().id,remove:true});document.getElementById('mixArtwork21').dataset.mixId='';renderMixArt21()}catch(e){alert(e.message)}}
