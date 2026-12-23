const state=()=>observe(game,true);
function warps(){const E=game.read32(0x02036fb8+4),n=game.read8(E+1),W=game.read32(E+8),r=new Set();for(let i=0;i<n;i++)r.add(game.read16(W+8*i)+','+game.read16(W+8*i+2));return r}
const LEDGE={r:0x38,l:0x39,u:0x3a,d:0x3b};
function beh(x,y){const LY=game.read32(0x02036fb8),st=game.read32(0x03005b20),m=game.read16(game.read32(0x03005b28)+2*((y+7)*st+x+7))&1023;const ts=game.read32(LY+(m<512?16:20));return game.read16(game.read32(ts+16)+2*(m<512?m:m-512))&255}
function tap(k,n=7,w=23){run(n,k);run(w)}
const dir={u:[0,-1,'Up'],d:[0,1,'Down'],l:[-1,0,'Left'],r:[1,0,'Right']};
function path(f,x,y,block){
 const q=[[f.x,f.y,'']],seen=new Set(),warp=warps();
 const ok=(c,d)=>f.grid[d]?.[c]==='.'&&(!warp.has(c+','+d)||(c===x&&d===y));
 for (let [a,b,p] of q){
 if(a===x&&b===y)return p;
 if(seen.has(a+','+b))continue;seen.add(a+','+b);
 for(const [k,[i,j]] of Object.entries(dir)){
 if(block.has(a+','+b+k))continue;
 if(ok(a+i,b+j))q.push([a+i,b+j,p+k]);
 else if(f.grid[b+j]?.[a+i]!==undefined&&beh(a+i,b+j)===LEDGE[k]&&ok(a+2*i,b+2*j))q.push([a+2*i,b+2*j,p+k]);
 }
 }
}
function fight(){
 let s=state();if(!s.battle)return true;
 if(globalThis.FIGHT2!==false)return fight2();
 if(s.flags===4){
 for(let i=0;i<7;i++){s=state();if(!s.battle)return true;if(s.screen.command===26991728)break;tap('B',8,53)}
 if(state().screen.command!==26991728)return false;
 tap('Right');tap('Down');tap('A',9,140);
 if(state().battle)tap('B',7,65);
 }else if(s.flags===12){
 for(let i=0;i<138;i++){
 s=state();if(!s.battle)break;
 if(s.screen.command===26991728&&s.max===274&&s.uses[0]===0){
 let slot=[2,1,3].find(j=>s.uses[j]>0);if(!slot)return false;
 tap('A');tap('Up');tap('Left');if(slot>=2)tap('Down');if(slot%2)tap('Right');tap('A',9,130);continue
 }
 tap('A',8,23)
 }
 }else return false;
 run(50);return !state().battle
}
function walk(x,y){
 let blocks=new Set(),map=state().field?.map;
 for(let i=0;i<112;i++){
 let s=state();
 if(s.battle){if(!fight())return false;continue}
 if(s.locked){run(115);s=state();if(s.battle)continue}
 if(!s.field||s.locked||s.field.map!==map)return false;
 let f=s.field,p=path(f,x,y,blocks);
 if(p===undefined)return false;if(!p.length)return true;
 let k=p[0],n=1;while(n<7&&p[n]===k)n++;
 tap(dir[k][2],n*16-5,21);
 let a=state().field;
 if(a&&a.x===f.x&&a.y===f.y)blocks.add(f.x+','+f.y+k);
 }return false
}
function advance(x,y){
 const initial=state().field?.map;
 for(let i=0;i<10;i++){
 if(walk(x,y))return true;
 let s=state();
 if(!s.battle&&!s.locked)return false;
 if(s.field&&s.field.map!==initial)return false;
 for(let j=0;j<25&&state().locked&&!state().battle;j++)tap('B',9,48);
 if(state().battle&& !fight())return false;
 run(90);
 if(state().field?.map!==initial)return false;
 }return false
}

for(let w of line.trim().split(/ +/)){
 if(!w)continue;
 if(w.startsWith('exit:')){
  // exit:u|d|l|r[:index] walk to the reachable edge tile in that direction (nearest, or index-th from left/top) and leave the map
  const [,k,idx]=w.split(':');const f=state().field;if(!f)break;const h=f.grid.length,wd=f.grid[0].length;
  const cells=[];for(let i=0;i<(k==='u'||k==='d'?wd:h);i++){const x=k==='l'?0:k==='r'?wd-1:i,y=k==='u'?0:k==='d'?h-1:i;const p=path(f,x,y,new Set());if(p!==undefined)cells.push([x,y,p.length])}
  if(!cells.length){console.log('no exit',k);break}
  const c=idx!==undefined?cells[+idx]:cells.sort((a,b)=>a[2]-b[2])[0];const m=f.map;
  if(!advance(c[0],c[1])&&state().field?.map===m)break;
  for(let i=0;i<6&&state().field?.map===m;i++)tap(dir[k][2],16,30);
  run(60);continue}
 if(w.startsWith('to:')){
  // to:x,y,k  walk to (x,y) then press k until the map changes (doors, stairs, cave mouths)
  const [x,y,k]=w.slice(3).split(',');const m=state().field?.map;
  advance(+x,+y);
  const same=()=>{const f=state().field;return !f||(f.map===m&&Math.abs(f.x-x)+Math.abs(f.y-y)<=1)};
  for(let i=0;i<4&&same();i++)tap(dir[k][2],16,40);
  run(60);if(same()){console.log('to: did not warp');break}continue}
 if(w.startsWith('door:')){
  // door:x,y  Petalburg-gym style door: stand below (x,y), face up, A then yes
  const [x,y]=w.slice(5).split(',').map(Number);advance(x,y+1);tap('Up',3,20);
  tap('A',9,60);tap('A',9,60);tap('A',9,60);tap('A',9,60);run(200);continue}
 if(w.startsWith('nav:')){const [x,y]=w.slice(4).split(',').map(Number);if(!nav(x,y))break;continue}
 if(w.startsWith('navexit:')){
  for(let r=0;r<5&&(state().battle||state().locked);r++){if(state().battle)fight();else tap('B',9,40);run(30)}
  const [,k,idx0]=w.split(':');let idx=idx0,rng=null;if(idx0&&idx0.includes('-')){rng=idx0.split('-').map(Number);idx=undefined}const f=state().field;if(!f)break;const m=f.map;const {g,out}=reachMap();const offs=connRange(k)||[];
  const cand=[];for(let i=0;i<(k==='u'||k==='d'?g.W:g.H);i++){const x=k==='l'?0:k==='r'?g.W-1:i,y=k==='u'?0:k==='d'?g.H-1:i;const d=out.get(x+','+y);if(d===undefined)continue;
   const along=(k==='u'||k==='d')?x:y;if(offs.length&&!offs.some(o=>along>=o))continue;if(rng&&(along<rng[0]||along>rng[1]))continue;cand.push([x,y,d])}
  cand.sort((a,b)=>a[2]-b[2]);let ok=false;
  for(const c of (idx!==undefined?[cand[+idx]]:cand.slice(0,6))){if(!c)continue;if(!nav(c[0],c[1])){if(state().field?.map!==m){ok=true;break}continue}
   for(let i=0;i<4&&state().field?.map===m;i++)tap(dir[k][2],16,30);if(state().field?.map!==m){ok=true;break}}
  run(40);if(!ok){console.log('navexit failed');break}continue}
 if(w.startsWith('warp:')){const [x,y]=w.slice(5).split(',').map(Number);if(!takeWarp(x,y)){console.log('warp failed',x,y);break}run(40);continue}
 if(w.startsWith('js:')){eval(fs.readFileSync(w.slice(3),'utf8'));continue}
 if(w==="south"){let f=state().field;if(f)console.log(f.grid.map((r,i)=>i+r.replaceAll("#"," ").trimEnd()).slice(-25).join("\n"));continue}
 if(w==="near"){let f=state().field;if(f)console.log(f.grid.map((r,i)=>i+r.replaceAll("#"," ").trimEnd()).slice(Math.max(0,f.y-23),f.y+4).join("\n"));continue}
 if(w==="map"){console.log(state().field.grid.map((r,i)=>i+r.replaceAll("#"," ").trimEnd()).join("\n"));continue}
 if(w==='!'){if(!fight())break;continue}
 if(w==='grid'){console.log(state().field?.grid.join('\n'));continue}
 if(w==='save'){fs.writeFileSync('result.sav',game.getSave());continue}
 if(w==='quit')process.exit(0);
 if(w.includes(',')){if(!advance(...w.split(',').map(Number)))break;continue}
 if(w==='talk'){for(let i=0;i<45&&state().locked&&!state().battle;i++)tap('B',9,40);continue}
 let [k,n,d,r]=w.split(':');if(dir[k]){tap(dir[k][2],+(n||12),+(d||35));continue}
 if(!['A','B','Start','Select','w'].includes(k))throw Error(k)
 for(let i=0;i<+(r||1);i++)tap(k==='w'?null:k,+(n||9),+(d||32));
}
