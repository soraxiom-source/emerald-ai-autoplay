// Local mGBA runner for gamectl.py, using the existing GBA WebAssembly core.
import { randomUUID } from 'node:crypto';
import { observe, timing } from './state.mjs';
import fs from 'node:fs';
import net from 'node:net';
import path from 'node:path';
import { crc32, deflateSync } from 'node:zlib';
import { fileURLToPath } from 'node:url';
import { GbaEmulator, FRAME_CYCLES, GBA_CYCLES_PER_SECOND } from './external/GB-Link-Switch-LDN-latest/web/js/emu/emulator.js';

const root = path.dirname(fileURLToPath(import.meta.url));
const session = path.join(root, 'session');
fs.mkdirSync(session, {recursive: true});
const fresh = process.argv.includes('--fresh');
const trial = process.argv.includes('--trial');
if (trial && fresh) throw Error('試走と通しの両方は指定できません');
const boot = randomUUID();
let inputs = 0;
const previous = process.argv.find(arg => arg.startsWith('--from='))?.slice(7);
if (previous && (!trial || !/^[a-f0-9-]{36}$/.test(previous))) throw Error('invalid trial id');
const romPath = process.argv.slice(2).find(arg => !arg.startsWith('--'));
const rom = fs.readFileSync(romPath ?? process.env.EMERALD_ROM ?? path.join(root, 'rom/BPEJ.gba'));
const code = rom.toString('ascii', 0xac, 0xb0);
if (!/^BPE[EJDFIS]$/.test(code)) throw Error('エメラルドのROMを指定してください');
const supported = code === 'BPEJ' && crc32(rom) === 0x4881f3f8;
const original = path.join(session, previous ? code + '-' + previous + '.sav' : code + '.sav');
const save = fresh || trial ? path.join(session, code + '-' + boot + '.sav') : original;
if (trial) {
    if (fs.statSync(original).size !== 131072) throw Error('試走元のセーブを確認してください');
    fs.copyFileSync(original, save, fs.constants.COPYFILE_EXCL);
}
const game = await GbaEmulator.create();
if (!game.load(rom, fs.existsSync(save) ? fs.readFileSync(save) : null)) throw Error('ROM load failed');
game.onSaveChange = bytes => {
    fs.writeFileSync(save + '.tmp', bytes);
    fs.renameSync(save + '.tmp', save);
    if (trial && bytes.length === 131072) {
        const marker = path.join(session, 'latest-trial');
        fs.writeFileSync(marker + '.tmp', boot);
        fs.renameSync(marker + '.tmp', marker);
    }
};

// Keep one second of unpitched stereo PCM for each spectator request.
const audioRate = 24000;
const pcm = Buffer.alloc(audioRate * 4);
let audioHead = 0;
game.m._emu_set_sample_rate(audioRate);
game.audioPaced = true;
game.pushAudio = (offset, samples) => {
    const bytes = Buffer.from(game.m.HEAP16.buffer, offset * 2, samples * 4);
    const first = bytes.copy(pcm, audioHead);
    if (first < bytes.length) bytes.copy(pcm, 0, first);
    audioHead = (audioHead + bytes.length) % pcm.length;
};

function chunk(name, data) {
    const payload = Buffer.concat([Buffer.from(name), data]);
    const out = Buffer.alloc(payload.length + 8);
    out.writeUInt32BE(data.length);
    payload.copy(out, 4);
    out.writeUInt32BE(crc32(payload), out.length - 4);
    return out;
}
function screenshot(dest) {
    const parent = fs.realpathSync(path.dirname(dest));
    if (path.dirname(parent) !== fs.realpathSync(session) || path.basename(dest) !== 'frame.png')
        throw Error('invalid capture destination');
    fs.writeFileSync(dest, framePng(), {flag:'wx'});
}
function framePng() {
    const header = Buffer.alloc(13);
    header.writeUInt32BE(240);
    header.writeUInt32BE(160, 4);
    header[8] = 8;
    header[9] = 6;
    const rows = Buffer.alloc(961 * 160);
    const start = game.m._emu_video();
    for (let y = 0; y < 160; y++) {
        const offset = start + y * 960;
        rows.set(game.m.HEAPU8.subarray(offset, offset + 960), y * 961 + 1);
    }
    return Buffer.concat([Buffer.from('89504e470d0a1a0a','hex'), chunk('IHDR',header),
        chunk('IDAT',deflateSync(rows)), chunk('IEND',Buffer.alloc(0))]);
}

const keys = ['A','B','Select','Start','Right','Left','Up','Down','R','L'];
const speed = 16;
const fps = GBA_CYCLES_PER_SECOND / FRAME_CYCLES;
let measured = 0;
let inputEvent = null;
const stopFile = path.join(session, 'stop');
let paused = fs.existsSync(stopFile);
let idle = false;
let lastInput = performance.now();
const idleMs = 10000;

function updatePause() {
    paused = fs.existsSync(stopFile);
    if (paused && inputEvent) {
        game.setKeys('chat', 0);
        inputEvent.reject(new Error('paused'));
        inputEvent = null;
    }
    if (!paused && !inputEvent && performance.now() - lastInput >= idleMs) idle = true;
}
setInterval(updatePause, 35);

const trail = [];
function trackPosition() {
    const pos = observe(game).field;
    if (!pos) return;
    const last = trail.at(-1);
    if (last?.map !== pos.map) trail.length = 0;
    if (pos.x !== last?.x || pos.y !== last?.y || !trail.length) {
        trail.push(pos);
        if (trail.length > 64) trail.shift();
    }
}

async function dispatch(message) {
    const [action, arg, count, delay, expected] = message.split(',');
    if (action === 'emerald.state') {
        if (!supported) throw Error('unsupported ROM');
        if (arg === 'snapshot') screenshot(count);
        if (arg === 'summary') {
            return JSON.stringify({ ...observe(game), ...timing(game), boot, fresh, trial, inputs, trail, paused, idle, frame: game.frames });
        }
        return JSON.stringify(observe(game, true));
    }
    if (action === 'emerald.audio') return Buffer.concat([pcm.subarray(audioHead), pcm.subarray(0, audioHead)]).toString('base64');
    if (action === 'emerald.frame') return [code, speed, measured, framePng().toString('base64')].join(':');
    if (action === 'core.getGameCode') return code;
    if (action === 'core.screenshot') screenshot(arg);
    else if (action === 'mgba-http.button.hold') {
        updatePause();
        if (paused) throw Error('paused');
        const frames = Number(count);
        const seconds = Number(delay ?? 0);
        if (inputEvent || !keys.includes(arg) || !Number.isInteger(frames) || frames < 1 || frames > 120)
            throw Error('invalid or overlapping input');
        if (!Number.isFinite(seconds) || seconds < 0 || seconds > 10) throw Error('invalid delay');
        if (expected) {
            if (!supported) throw Error('unsupported ROM');
            const current = observe(game, true);
            if (String(crc32(JSON.stringify(current))) !== expected) throw Error('state changed');
        }
        const release = game.frames + frames;
        idle = false;
        lastInput = performance.now();
        inputs++;
        game.setKeys('chat', 1 << keys.indexOf(arg));
        await new Promise((resolve, reject) => {
            inputEvent = { release, end: release + Math.round(seconds * fps), resolve, reject };
        });
    } else throw Error('unknown command');
    return '<|SUCCESS|>';
}

function runGame() {
    let lastTick = performance.now();
    let sampleTime = lastTick;
    let sampleFrame = game.frames;
    let budget = 0;
    setInterval(() => {
        const now = performance.now();
        if (paused || idle) {
            lastTick = sampleTime = now;
            sampleFrame = game.frames;
            budget = measured = 0;
            return;
        }
        // Limit catch-up after a stall or system sleep so the socket stays responsive.
        budget = Math.min(32, budget + (now - lastTick) * fps * speed / 1000);
        lastTick = now;
        while (budget >= 1) {
            const cycles = game.m._emu_run(FRAME_CYCLES);
            game.ran(cycles);
            budget -= cycles / FRAME_CYCLES;
            if (supported && game.frames % 8 === 0) trackPosition();
            if (inputEvent && game.frames >= inputEvent.release) {
                game.setKeys('chat', 0);
                inputEvent.release = Infinity;
            }
            if (inputEvent && game.frames >= inputEvent.end) {
                lastInput = performance.now();
                inputEvent.resolve();
                inputEvent = null;
            }
        }
        if (now - sampleTime >= 1000) {
            measured = (game.frames - sampleFrame) * 1000 / (now - sampleTime) / fps;
            sampleFrame = game.frames;
            sampleTime = now;
        }
    }, 5);
}
net.createServer(sock => {
    let input = '';
    sock.setTimeout(3000, () => sock.destroy());
    sock.on('error', () => {});
    sock.on('data', async bytes => {
        input += bytes;
        if (input.length > 4096) return sock.destroy();
        if (!input.endsWith('<|END|>')) return;
        try { sock.end(await dispatch(input.slice(0,-7)) + '<|END|>'); }
        catch { sock.end('<|ERROR|><|END|>'); }
    });
}).listen(8888, '127.0.0.1', () => {
    console.log('mGBA · ' + code);
    lastInput = performance.now();
    runGame();
});
