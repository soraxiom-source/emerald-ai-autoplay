// Navigation with elevation and surfing. nav(x,y) walks/surfs to (x,y) on the current map.
function navGrid(){
 const st=game.read32(0x03005b20),rows=game.read32(0x03005b24),d=game.read32(0x03005b28);
 const W=st-15,H=rows-14,LY=game.read32(0x02036fb8),wp=warps();
 const occ=new Set();for(let i=0;i<16;i++){const o=0x02036ff0+36*i;if(!(game.read8(o)&1)||game.read8(o+8)===255)continue;occ.add((game.read16(o+16)-7)+','+(game.read16(o+18)-7))}
 // returns {t:'L'|'W'|'X'|'J'|'P', z, b}
 const cell=(x,y)=>{if(x<0||y<0||x>=W||y>=H)return {t:'X'};const v=game.read16(d+2*((y+7)*st+x+7)),m=v&1023,z=v>>12;
  const ts=game.read32(LY+(m<512?16:20)),b=game.read16(game.read32(ts+16)+2*(m<512?m:m-512))&255;
  if(occ.has(x+','+y)||b===0xd0)return {t:'X',z,b};
  if(v&0xc00)return {t:(b>=0x38&&b<=0x3b)?'J':'X',z,b};
  if((b>=0x10&&b<=0x15)||b===0x1a||b===0x1b)return {t:'W',z,b};
  if(wp.has(x+','+y))return {t:'P',z,b};
  return {t:'L',z,b}};
 return {W,H,cell};
}
function playerZ(){return game.read8(0x02036ff0+0x0b)&15}
function navStep(g,a,b,z,surf,k,tx,ty){
 if(globalThis.navBan?.has(a+','+b+k)&&!(g.cell(a+dir[k][0],b+dir[k][1]).t==='W'&&!surf))return null;
 const [i,j]=dir[k];let nx=a+i,ny=b+j,c=g.cell(nx,ny);
 const fits=(c,z)=>c.z===0||c.z===15||z===0||c.z===z;
 if(c.t==='J'){if(surf||c.b!==LEDGE[k])return null;nx+=i;ny+=j;c=g.cell(nx,ny);if(c.t!=='L'&&!(c.t==='P'&&nx===tx&&ny===ty))return null;return [nx,ny,c.z===15?z:c.z,false,1]}
 if(c.t==='X')return null;
 if(c.t==='P'&&!(nx===tx&&ny===ty))return null;
 if(c.t==='W'){if(!surf&&globalThis.navBan?.has(a+','+b+k))return null;if(!fits(c,z)&&(surf||z!==3))return null;return [nx,ny,c.z===15?z:(c.z||z),true,surf?1:8]}
 if(surf){if(c.z!==3)return null;return [nx,ny,3,false,1]}
 if(!fits(c,z))return null;return [nx,ny,c.z===15?z:c.z,false,1];
}
function nav(tx,ty){
 let fails=0;
 for(let tries=0;tries<300;tries++){
  let s=state();
  if(s.battle){if(!fight()){tap('B',9,40);tap('A',9,40);if(++fails>12)return false}continue}
  if(s.locked){for(let j=0;j<25&&state().locked&&!state().battle;j++)tap('B',9,40);if(state().locked&&!state().battle)return false;continue}
  const f=s.field;if(!f)return false;if(f.x===tx&&f.y===ty)return true;
  const g=navGrid(),surf=g.cell(f.x,f.y).t==='W';
  const z0=playerZ();const sk=(x,y,z,w)=>x+','+y+','+z+','+(w?1:0);
  const startK=sk(f.x,f.y,z0,surf),prev=new Map([[startK,null]]),dist=new Map([[startK,0]]);
  // 0-1-ish BFS with small integer costs via bucket queue
  const buckets=[[ [f.x,f.y,z0,surf] ]];let goal=null;
  for(let cst=0;cst<buckets.length&&!goal;cst++){const bk=buckets[cst];if(!bk)continue;
   for(let qi=0;qi<bk.length;qi++){const [a,b,z,w]=bk[qi],key=sk(a,b,z,w);if(dist.get(key)!==cst)continue;
    if(a===tx&&b===ty){goal=key;break}
    for(const k of Object.keys(dir)){const r=navStep(g,a,b,z,w,k,tx,ty);if(!r)continue;const [nx,ny,nz,nw,c]=r,nk=sk(nx,ny,nz,nw),nd=cst+c;
     if(dist.has(nk)&&dist.get(nk)<=nd)continue;dist.set(nk,nd);prev.set(nk,[key,k,a,b,w,nw]);(buckets[nd]||(buckets[nd]=[])).push([nx,ny,nz,nw])}}}
  if(!goal){console.log('nav: no route',tx,ty,'from',f.x,f.y,'z',z0,'surf',surf);return false}
  const p=[];let key=goal;while(prev.get(key)){const e=prev.get(key);p.unshift(e);key=e[0]}
  // follow the plan while positions match; replan only on deviation
  {let idx=0,ok=true;const pts=p.map(e=>e[0].split(',').map(Number));
   // pts[i] is the cell before step i; compute after-positions
   while(idx<p.length){const [,k,,,w0,w1]=p[idx];const cur=state();if(cur.battle||cur.locked||!cur.field){ok=false;break}
    const ff=cur.field;if(ff.x!==pts[idx][0]||ff.y!==pts[idx][1]){ok=false;break}
    if(w1&&!w0){tap(dir[k][2],3,10);tap('A',9,60);tap('A',9,40);tap('A',9,140);for(let j=0;j<6&&state().locked&&!state().battle;j++)tap('B',9,30);
     const af=state().field;if(af&&af.x===ff.x&&af.y===ff.y)(globalThis.navBan||(globalThis.navBan=new Set())).add(ff.x+','+ff.y+k);ok=false;break}
    let n=1;while(idx+n<p.length&&n<6&&p[idx+n][1]===k&&p[idx+n][4]===p[idx+n][5]&&p[idx+n][4]===w0)n++;
    tap(dir[k][2],n*16-5,12);
    const a2=state().field;if(!a2){ok=false;break}
    // find how far along the plan we are
    let moved=false;for(let t=idx+1;t<=Math.min(p.length,idx+n+2);t++){const q2=t<p.length?pts[t]:[tx,ty];if(a2.x===q2[0]&&a2.y===q2[1]){idx=t;moved=true;break}}
    if(a2.x===tx&&a2.y===ty)return true;
    if(!moved){if(a2.x===ff.x&&a2.y===ff.y){tap(dir[k][2],16,20);const b2=state().field;if(b2&&b2.x===ff.x&&b2.y===ff.y){(globalThis.navBan||(globalThis.navBan=new Set())).add(ff.x+','+ff.y+k);if(++fails>12)return false}}ok=false;break}
   }
   continue}
  const [,k,,,w0,w1]=p[0];if(globalThis.NAVLOG)console.log('step',f.x,f.y,k,p.length);
  if(w1&&!w0){tap(dir[k][2],3,10);tap('A',9,60);tap('A',9,40);tap('A',9,140);for(let j=0;j<6&&state().locked&&!state().battle;j++)tap('B',9,30);
   const af=state().field;if(af&&af.x===f.x&&af.y===f.y){(globalThis.navBan||(globalThis.navBan=new Set())).add(f.x+','+f.y+k)}continue}
  let n=1;while(n<p.length&&n<6&&p[n][1]===k&&p[n][4]===p[n][5]&&p[n][4]===w0)n++;
  tap(dir[k][2],n*16-5,12);
  const a2=state().field;if(a2&&a2.x===f.x&&a2.y===f.y){tap(dir[k][2],16,20);const b2=state().field;if(b2&&b2.x===f.x&&b2.y===f.y){(globalThis.navBan||(globalThis.navBan=new Set())).add(f.x+','+f.y+k);if(++fails>12){console.log('nav: stuck at',f.x,f.y,k);return false}}}
 }
 return false;
}
// BFS from the player over nav rules; returns Map "x,y" -> steps
function reachMap(){
 const f=state().field,g=navGrid(),z0=playerZ(),surf=g.cell(f.x,f.y).t==='W';
 const seen=new Set([[f.x,f.y,z0,surf].join()]),out=new Map([[f.x+','+f.y,0]]),q=[[f.x,f.y,z0,surf,0]];
 for(let i=0;i<q.length;i++){const [a,b,z,w,d]=q[i];for(const k of Object.keys(dir)){const r=navStep(g,a,b,z,w,k,-1,-1);if(!r)continue;const key=r.slice(0,4).join();if(seen.has(key))continue;seen.add(key);q.push([...r.slice(0,4),d+1]);if(!out.has(r[0]+','+r[1]))out.set(r[0]+','+r[1],d+1)}}
 return {g,out};
}
function connRange(k){
 const C=game.read32(0x02036fb8+12);if(!C)return null;const n=game.read32(C),P=game.read32(C+4);const want={d:1,u:2,l:3,r:4}[k];const rs=[];
 for(let i=0;i<n;i++){const a=P+12*i;if(game.read8(a)!==want)continue;rs.push(game.read32(a+4)|0)}return rs;
}
// Robust battle loop for a strong lead: pick the move slot with PP (Ice Beam > Surf > EQ > Rock Smash), handle doubles' target prompts.
function fight2(){
 for(let r=0;r<30;r++){
  const st=state();if(!st.battle)return true;
  if(globalThis.FLEE&&!(st.flags&8)&&r<8){tap('Up',4,8);tap('Left',4,8);tap('Right',4,8);tap('Down',4,8);tap('A',8,30);for(let j=0;j<40&&state().battle;j++){tap('B',8,22)}continue}
  const u=st.uses||[1,1,1,1];const order=(globalThis.MOVEORDER||[1,0,3,2]).filter(i=>u[i]>0);const slot=order.length?order[r%2===1&&order.length>1&&r>6?1:0]:0;
  tap('Up',4,8);tap('Left',4,8);tap('A',8,30);tap('Up',4,8);tap('Left',4,8);if(slot%2)tap('Right',4,8);if(slot>=2)tap('Down',4,8);tap('A',8,30);tap('A',8,30);
  // partner (doubles): first move, default target
  if(st.flags&1){tap('Up',4,8);tap('Left',4,8);tap('A',8,30);tap('A',8,30);tap('A',8,30)}
  for(let j=0;j<40&&state().battle;j++){tap('B',8,22)}
 }
 return !state().battle;
}
// take the warp at (x,y): walk onto it / press into it until the map or position jumps
function takeWarp(x,y){
 const K={u:'Up',d:'Down',l:'Left',r:'Right'};const m=state().field?.map;
 const moved=()=>{const f=state().field;return !f||f.map!==m||Math.abs(f.x-x)+Math.abs(f.y-y)>2};
 const settle=()=>{for(let r=0;r<6&&(state().battle||state().locked);r++){if(state().battle)fight();else for(let j=0;j<30&&state().locked&&!state().battle;j++)tap('B',8,24)}};
 if(nav(x,y)){if(moved())return true;for(const k of 'udlr'){tap(K[k],16,40);run(30);if(moved())return true;const f=state().field;if(!f||f.x!==x||f.y!==y){if(!nav(x,y))break}}}
 if(moved())return true;
 for(const [dx,dy,k] of [[0,1,'u'],[0,-1,'d'],[1,0,'l'],[-1,0,'r']]){if(nav(x+dx,y+dy)){tap(K[k],20,60);run(30);settle();if(moved())return true}}
 return moved();
}
