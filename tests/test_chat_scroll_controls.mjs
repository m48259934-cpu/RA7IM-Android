import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import vm from 'node:vm';

const html = readFileSync(new URL('../app/src/main/assets/index.html', import.meta.url), 'utf8');

function extractFunction(name) {
  const start = html.indexOf('function ' + name + '(');
  assert.notEqual(start, -1, name + ' must exist in the shipped WebView HTML');
  const open = html.indexOf('{', start);
  let depth = 0;
  for (let i = open; i < html.length; i++) {
    if (html[i] === '{') depth++;
    else if (html[i] === '}' && --depth === 0) return html.slice(start, i + 1);
  }
  assert.fail('Unclosed function: ' + name);
}

function harness({ scrollTop = 0, scrollHeight = 1000, clientHeight = 500 } = {}) {
  const button = {
    classList: {
      values: new Set(),
      toggle(name, enabled) { enabled ? this.values.add(name) : this.values.delete(name); },
      contains(name) { return this.values.has(name); }
    },
    attrs: {},
    setAttribute(name, value) { this.attrs[name] = value; }
  };
  const scroller = {
    scrollTop, scrollHeight, clientHeight, calls: [],
    scrollTo(options) { this.calls.push(options); this.scrollTop = options.top; }
  };
  const context = {
    current: [{ role: 'user', text: 'test' }],
    document: { getElementById(id) { return id === 'messages' ? scroller : button; } },
    window: { matchMedia() { return { matches: false }; } }
  };
  vm.runInNewContext(extractFunction('updateJumpLatest') + '\n' + extractFunction('jumpToLatest'), context);
  return { context, button, scroller };
}

test('latest button appears when reader is away from the end', () => {
  const { context, button } = harness({ scrollTop: 100 });
  context.updateJumpLatest();
  assert.equal(button.classList.contains('visible'), true);
  assert.equal(button.attrs['aria-hidden'], 'false');
});

test('latest button hides when reader returns near the end', () => {
  const { context, button } = harness({ scrollTop: 350 });
  context.updateJumpLatest();
  assert.equal(button.classList.contains('visible'), false);
  assert.equal(button.attrs['aria-hidden'], 'true');
});

test('latest button stays hidden for an empty conversation', () => {
  const { context, button } = harness({ scrollTop: 0 });
  context.current = [];
  context.updateJumpLatest();
  assert.equal(button.classList.contains('visible'), false);
  assert.equal(button.attrs['aria-hidden'], 'true');
});

test('jump action scrolls to the actual bottom with smooth behavior', () => {
  const { context, scroller } = harness({ scrollTop: 100, scrollHeight: 1800, clientHeight: 500 });
  context.jumpToLatest();
  assert.equal(scroller.calls.length, 1);
  assert.equal(scroller.calls[0].top, 1800);
  assert.equal(scroller.calls[0].behavior, 'smooth');
  assert.equal(scroller.scrollTop, 1800);
});

test('jump action respects reduced-motion preference', () => {
  const { context, scroller } = harness({ scrollTop: 100 });
  context.window.matchMedia = () => ({ matches: true });
  context.jumpToLatest();
  assert.equal(scroller.calls[0].behavior, 'auto');
});


test('streamed assistant message retains activity events received before first answer delta', () => {
  assert.match(html, /assistantItem=\{role:'assistant',text:'',activities:pendingActivities\};pendingActivities=\[\];current\.push\(assistantItem\)/);
  assert.match(html, /event\.type==='thinking_delta'[\s\S]*?showActivity\('status'/);
  assert.match(html, /event\.type==='delta'\)showDelta\(event\.text\|\|''\)/);
});

test('stream recovery advances by event sequence and replays only newer events', () => {
  assert.match(html, /item\.sequence>lastEventSequence\)handleEvent\(item\.event,item\.sequence\)/);
  assert.match(html, /after='\+lastEventSequence/);
});

test('thinking indicator exposes a status notice rather than provider reasoning text', () => {
  assert.match(html, /label\.textContent='RA7IM يحلل الطلب ويرتب المعلومات'/);
  assert.doesNotMatch(html, /label\.textContent\s*=\s*event\.text/);
});
