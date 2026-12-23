// Run the dashboard with a synthetic DOM and network-free observations.
import { readFileSync } from 'node:fs';
import assert from 'node:assert/strict';
import vm from 'node:vm';
import { timing } from './state.mjs';

const first = 0x20256fc;
const second = 0x2024750;
const ram = new Map([[0x3005aec,first], [0x3005af0,second], [second+14,1],
    [second+16,23], [second+17,4], [second+18,30], [first+0x1270+0x10c,128],
    [first+0x1270+0x10d,65]]);
const read = address => ram.get(address) ?? 0;
const game = {read8:read,read16:read,read32:read};
assert.deepEqual(timing(game), {badges:131,igt:4984.5});
ram.set(second+18,60);
assert.deepEqual(timing(game), {});

const html = readFileSync(new URL('index.html',import.meta.url),'utf8');
const canvas = { clearRect(){}, beginPath(){}, moveTo(){}, lineTo(){}, stroke(){}, arc(){}, fill(){} };
function element() {
    return {
        children: [], style: {}, getContext: () => canvas,
        replaceChildren(...rows) { this.children = rows; },
        append(...rows) { this.children.push(...rows); },
        insertCell() {
            this.lastChild = element();
            this.children.push(this.lastChild);
            return this.lastChild;
        }
    };
}
const elements = new Map([...html.matchAll(/id="([^"]+)"/g)].map(match=>[match[1],element()]));
const document = {
    getElementById: id => elements.get(id),
    querySelector: selector => elements.get(selector.slice(1)),
    createElement: element
};
const state = {
    connected:true, speed:16, measured:15.7, history:[], plan:['目的地へ'],
    game:{field:{map:'1.2',x:3,y:2}, trail:[{x:2,y:2},{x:3,y:2}], party:[{level:5,hp:8,max:11}]},
    race:{id:2,category:'full',status:'running',seconds:3723,igt:42000,local:3,total:4,
        stages:['カナズミ'],goals:[7200,3600,1800,900], splits:[{stage:0,real:200,igt:2500,delta:-8}]}
};
const context = vm.createContext({document, setTimeout(){}, fetch:async()=>({json:async()=>state})});
vm.runInContext(html.split('<script>')[1].split('</script>')[0], context);
await context.refresh();
assert.equal(elements.get('real').textContent,'01:02:03');
assert.equal(elements.get('igt').textContent,'11:40:00');
assert.equal(elements.get('ratio').textContent,'75.0%');
assert.equal(elements.get('estimate').textContent,'—');
assert.equal(elements.get('splits').children[0].lastChild.textContent,'−00:00:08');
assert.equal(elements.get('party').children.length,1);
assert.equal(elements.get('frame').hidden,false);
console.log('Synthetic timer, badge and dashboard checks passed');
