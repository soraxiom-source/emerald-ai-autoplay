if(!globalThis.live){
 const ring=Buffer.alloc(96000);let head=0;
 game.m._emu_set_sample_rate(24000);
 const history=(()=>{try{return JSON.parse(fs.readFileSync('history.json','utf8'))}catch{return[]}})(),trail=[];
 const label=(()=>{try{const l=String(line||'').trim();return l.length>40?l.slice(0,40)+'…':l}catch{return ''}})()||'自動プレイ';
 const atomic=(name,data)=>{fs.writeFileSync(name+'.tmp',data);fs.renameSync(name+'.tmp',name)};
 let last=0,map='';
 const publish=idle=>{
  const s=observe(game),t=timing(game),f=s.field;
  if(f){if(map!==f.map){map=f.map;trail.length=0}
   if(f.x!==trail.at(-1)?.x||f.y!==trail.at(-1)?.y){trail.push({x:f.x,y:f.y});if(trail.length>100)trail.shift()}}
  atomic('live.png',framePng());
  atomic('live.pcm',Buffer.concat([ring.subarray(head),ring.subarray(0,head)]));
  atomic('live.json',JSON.stringify({game:{...s,...t,trail,idle,paused:fs.existsSync('pause'),frame:game.frames},history}));
  if(globalThis._histDirty){atomic('history.json',JSON.stringify(history));globalThis._histDirty=false}
  last=Date.now();
 };
 globalThis.live={publish,history};
 run=(n,k)=>{
  if(k){history.unshift([new Date().toISOString().slice(0,19).replace('T',' '),label+' · '+k+' × '+n+'f']);history.splice(12);globalThis._histDirty=true}
  game.setKeys('local',k?1<<keys.indexOf(k):0);
  try{
   for(let i=0;i<n;i++){
    if(i%8===0&&fs.existsSync('pause'))throw Error('paused');if(i%8===0&&globalThis.deadline&&Date.now()>globalThis.deadline)throw Error('time budget');
    game.m._emu_run(FRAME_CYCLES);
    const count=game.m._emu_audio();
    if(count>0)game.pushAudio?.(game.m._emu_audio_buffer()>>1,count);
    if(!globalThis.NOPUB&&Date.now()-last>65)publish(false);
   }
  }finally{game.setKeys('local',0)}
 };
 game.pushAudio=(off,n)=>{const b=Buffer.from(game.m.HEAP16.buffer,off*2,n*4);const first=b.copy(ring,head);if(first<b.length)b.copy(ring,0,first);head=(head+b.length)%ring.length};
}
