// Read-only observations for Japanese Emerald revision 0 (BPEJ, CRC 4881f3f8).
import { crc32 } from 'node:zlib';

function party(game) {
    const count = game.read8(0x0202418d);
    if (count > 6) return null;
    const members = [];
    for (let i = 0; i < count; i++) {
        const slot = 0x02024190 + i * 100;
        const level = game.read8(slot + 84);
        const hp = game.read16(slot + 86);
        const max = game.read16(slot + 88);
        if (!level || level > 100 || hp > max || !max || max > 999) return null;
        members.push({ level, hp, max, status: game.read32(slot + 80) });
    }
    return members;
}

function field(game, includeGrid) {
    const save = game.read32(0x03005aec);
    const stride = game.read32(0x03005b20);
    const rows = game.read32(0x03005b24);
    const data = game.read32(0x03005b28);
    const width = stride - 15;
    const height = rows - 14;
    if (save < 0x02000000 || save > 0x0203fff8 || width < 1 || height < 1 ||
        data < 0x02000000 || data + stride * rows * 2 > 0x02040000) return null;
    const x = game.read16(save);
    const y = game.read16(save + 2);
    if (x >= width || y >= height) return null;
    const map = game.read8(save + 4) + '.' + game.read8(save + 5);
    const occupied = new Set();
    let facing = 0;
    for (let i = 0; i < 16; i++) {
        const obj = 0x02036ff0 + 36 * i;
        if (!(game.read8(obj) & 1)) continue;
        const ox = game.read16(obj + 16) - 7;
        const oy = game.read16(obj + 18) - 7;
        if (game.read8(obj + 8) === 255 && ox === x && oy === y) {
            facing = game.read8(obj + 24) & 15;
        } else {
            occupied.add(oy * width + ox);
        }
    }
    if (!facing || facing > 4) return null;
    const result = { map, x, y, facing };
    if (!includeGrid) return result;

    const tile = (col, row) => game.read16(data + 2 * ((row + 7) * stride + col + 7));
    const elevation = tile(x, y) >>> 12;
    result.grid = [];
    for (let row = 0; row < height; row++) {
        let line = '';
        for (let col = 0; col < width; col++) {
            const cell = tile(col, row);
            const z = cell >>> 12;
            const blocked = (cell & 0xc00) || (cell & 1023) === 1023 ||
                (z && elevation && z !== elevation && z !== 15) || occupied.has(row * width + col);
            line += blocked ? '#' : '.';
        }
        result.grid.push(line);
    }
    return result;
}

function screen(game) {
    const start = game.m._emu_video();
    const pixels = game.m.HEAPU8.subarray(start, start + 240 * 160 * 4);
    function region(x, y, w, h) {
        let hash = 0;
        for (let row = y; row < y + h; row++) {
            const offset = (row * 240 + x) * 4;
            hash = crc32(pixels.subarray(offset, offset + w * 4), hash);
        }
        return hash;
    }
    // Only accept the red down arrow on a light dialogue panel.
    const red = i => pixels[i] > 180 && pixels[i+1] < 110 && pixels[i+2] < 110;
    let white = 0;
    let arrow = false;
    for (let y = 119; y < 151; y++) {
        for (let x = 16; x < 222; x++) {
            const i = 4 * (y * 240 + x);
            if (pixels[i] > 235 && pixels[i+1] > 235 && pixels[i+2] > 235) white++;
            if (red(i) && red(i+4) && red(i+8) && red(i+12) && red(i+16) &&
                red(i+968) && red(i+1928) && !red(i+1920) && !red(i+1936)) arrow = true;
        }
    }
    return {
        arrow: arrow && white > 4200,
        menu: region(188, 8, 44, 80),
        prompt: region(0, 112, 240, 48),
        choices: region(8, 68, 48, 40),
        command: region(128, 118, 108, 36),
        move: region(0, 118, 154, 36)
    };
}

export function observe(game, includeGrid = false) {
    const battle = Boolean(game.read8(0x03002799) & 2);
    const state = {
        battle, party: party(game), field: battle ? null : field(game, includeGrid),
        locked: Boolean(game.read8(0x03000f2c)),
        callback: game.read32(0x03002364)
    };
    if (battle) {
        state.flags = game.read32(0x02022c90);
        state.hp = game.read16(0x02023d28 + 40);
        state.max = game.read16(0x02023d28 + 44);
        state.moves = Array.from({length: 4}, (_, slot) => game.read16(0x02023d28 + 12 + 2 * slot));
        state.uses = Array.from({length: 4}, (_, slot) => game.read8(0x02023d28 + 36 + slot));
    }
    if (includeGrid) state.screen = screen(game);
    return state;
}

// Keep ticking values out of the input guard, which compares consecutive frames.
export function timing(game) {
    const first = game.read32(0x03005aec);
    const second = game.read32(0x03005af0);
    if (first < 0x02000000 || first > 0x0203c278 ||
        second < 0x02000000 || second > 0x0203f0d4) return {};
    const hours = game.read16(second + 14);
    const minutes = game.read8(second + 16);
    const seconds = game.read8(second + 17);
    const frames = game.read8(second + 18);
    if (hours > 999 || minutes >= 60 || seconds >= 60 || frames >= 60) return {};
    let badges = 0;
    for (let i = 0; i < 8; i++) {
        const flag = 0x867 + i;
        const byte = game.read8(first + 0x1270 + (flag >> 3));
        if (byte & (1 << (flag & 7))) badges |= 1 << i;
    }
    return { badges, igt: hours * 3600 + minutes * 60 + seconds + frames / 60 };
}
