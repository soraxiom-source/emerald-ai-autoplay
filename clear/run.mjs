// One-shot runner usable from any agent (Codex, Claude Code, shell).
// Each call restores the full emulator state, runs the command line, and snapshots it again,
// so no long-running process or chat-held stdin is needed.
//   node run.mjs --boot my-save.sav                start fresh from an in-game save
//   node run.mjs "10,5 talk A:9:40:3 save"          run commands (see core.js / AGENTS.md)
//   node run.mjs --cp before-gym "..."              snapshot the state as states/before-gym.gz first
//   node run.mjs --restore before-gym               roll back
import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {crc32,deflateSync,gzipSync,gunzipSync} from 'node:zlib';
process.chdir(path.dirname(fileURLToPath(import.meta.url)));
const {GbaEmulator,FRAME_CYCLES}=await import('../external/GB-Link-Switch-LDN-latest/web/js/emu/emulator.js');
const {observe,timing}=await import('../state.mjs');
const args=process.argv.slice(2);let boot,cp,restore;const cmds=[];
for(let i=0;i<args.length;i++){
 if(args[i]==='--boot')boot=args[++i];else if(args[i]==='--cp')cp=args[++i];else if(args[i]==='--restore')restore=args[++i];else cmds.push(args[i]);
}
fs.mkdirSync('states',{recursive:true});
const name=n=>{if(!/^[\w.-]+$/.test(n))throw Error('bad name');return `states/${n}.gz`};
const CUR='states/current.gz';
if(restore){fs.copyFileSync(name(restore),CUR);if(!cmds.length&&!boot)cmds.push('')}
const rom=fs.readFileSync(process.env.EMERALD_ROM||'../rom/BPEJ.gba');
if(crc32(rom)!==0x4881f3f8)throw Error('rom');
const game=await GbaEmulator.create();
const keys=['A','B','Select','Start','Right','Left','Up','Down','R','L'];
if(boot){if(!game.load(rom,fs.readFileSync(boot)))throw Error('load')}
else{
 if(!fs.existsSync(CUR))throw Error('no state: use --boot <file.sav>');
 if(!game.load(rom,null))throw Error('load');
 const snap=gunzipSync(fs.readFileSync(CUR));
 const meta=JSON.parse(fs.readFileSync('states/current.json','utf8'));
 if(game.m.HEAPU8.length!==snap.length)throw Error('heap size');
 game.m.HEAPU8.set(snap);
}
if(cp)fs.copyFileSync(CUR,name(cp));
function chunk(n,data){const payload=Buffer.concat([Buffer.from(n),data]);const out=Buffer.alloc(payload.length+8);out.writeUInt32BE(data.length);payload.copy(out,4);out.writeUInt32BE(crc32(payload),out.length-4);return out}
function framePng(){
 const h=Buffer.alloc(13);h.writeUInt32BE(240);h.writeUInt32BE(160,4);h[8]=8;h[9]=6;
 const rows=Buffer.alloc(961*160),start=game.m._emu_video();
 for(let y=0;y<160;y++)rows.set(game.m.HEAPU8.subarray(start+y*960,start+y*960+960),y*961+1);
 return Buffer.concat([Buffer.from('89504e470d0a1a0a','hex'),chunk('IHDR',h),chunk('IDAT',deflateSync(rows)),chunk('IEND',Buffer.alloc(0))]);
}
let run=(n,k)=>{game.setKeys('local',k?1<<keys.indexOf(k):0);for(let i=0;i<n;i++){game.m._emu_run(FRAME_CYCLES);game.m._emu_audio()}game.setKeys('local',0)};
let line=boot?'w:200:0 A:9:70:5 A:9:250 '+cmds.join(' '):cmds.join(' ');
globalThis.deadline=Date.now()+(+process.env.RUN_SECONDS||100)*1000;
let error=null;
try{eval(fs.readFileSync('policy.js','utf8'))}catch(e){error=String(e.message||e)}
const atomic=(f,d)=>{fs.writeFileSync(f+'.tmp',d);fs.renameSync(f+'.tmp',f)};
atomic(CUR,gzipSync(Buffer.from(game.m.HEAPU8),{level:1}));
atomic('states/current.json',JSON.stringify({frames:game.frames,at:new Date().toISOString()}));
atomic('now.png',framePng());
const s=observe(game);
console.log(JSON.stringify({error,map:s.field?.map,x:s.field?.x,y:s.field?.y,facing:s.field?.facing,locked:s.locked,battle:s.battle?{hp:s.hp,moves:s.moves,uses:s.uses,flags:s.flags}:null,party:s.party,...timing(game),frames:game.frames}));
