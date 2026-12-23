import json
import os
import re
import shutil
import subprocess
import unittest


class TestRecorderJS(unittest.TestCase):
    def test_recorder_modifier_release_orders_never_stick(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node not installed")
        html_path = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "macro_editor.html",
        )
        with open(html_path, "r", encoding="utf-8") as f:
            html = f.read()
        scripts = re.findall(r"<script[^>]*>([\s\S]*?)</script>", html)
        self.assertGreaterEqual(len(scripts), 2)
        main_js = scripts[-1]

        harness = r"""
const mainJs = %s;
const vm = require('vm');
const recorded = [];
const classListStub = () => ({ add(){}, remove(){}, toggle(){} });
const makeEl = (id) => ({
  id, value: id === 'rec-fixed-ms' ? '30' : '', checked: false, textContent: '',
  innerHTML: '', style: {}, dataset: {}, classList: classListStub(),
  addEventListener(){}, removeEventListener(){}, blur(){},
  querySelector(){ return null; }, querySelectorAll(){ return []; },
  appendChild(){}
});
const els = new Map();
const getEl = (id) => { if (!els.has(id)) els.set(id, makeEl(id)); return els.get(id); };
const listeners = {};
let nowVal = 100;
const sandbox = {
  console,
  Math, JSON, Object, Array, String, Number, parseInt, isNaN, RegExp, Date, Promise,
  URLSearchParams: class { get(){ return null; } },
  localStorage: { getItem(){ return null; }, setItem(){} },
  navigator: { language: 'zh-CN' },
  location: { search: '', href: '' },
  performance: { now(){ return (nowVal += 25); } },
  setTimeout: () => 1, clearTimeout(){},
  fetch: () => new Promise(() => {}),
  document: {
    documentElement: { dataset: { lang: 'zh', theme: 'dark' }, lang: 'zh-CN' },
    activeElement: null,
    getElementById: getEl,
    querySelector: (sel) => sel.includes('rec-time') ? { value: 'real' } : null,
    querySelectorAll: () => [],
    createElement: () => makeEl('dyn'),
  },
  window: {
    addEventListener(ev, fn){ listeners[ev] = fn; },
    removeEventListener(ev){ delete listeners[ev]; },
    matchMedia: () => ({ matches: false }),
  },
};
vm.createContext(sandbox);
vm.runInContext(mainJs, sandbox);

// Override DOM-coupled helpers only so we capture raw event objects directly
sandbox.addEvent = (evt) => { recorded.push(evt); };
sandbox.setLastEventDelay = () => {};
sandbox.checkRecLimit = () => false;
sandbox.markDirty = () => {};
sandbox.updateEmptyHint = () => {};
sandbox.updateMeter = () => {};
sandbox.estimatePayloadBytes = () => 10;

function replay(evts) {
  let mods = 0;
  const modRefs = new Array(8).fill(0);
  const keyRefs = new Map();
  for (const e of evts) {
    if (e.type !== 'key') continue;
    if (e.action === 'press') {
      for (let b = 0; b < 8; b++) if (e.modifier & (1 << b)) modRefs[b]++;
      if (e.keycode) keyRefs.set(e.keycode, (keyRefs.get(e.keycode) || 0) + 1);
    } else {
      for (let b = 0; b < 8; b++) {
        if (e.modifier & (1 << b)) modRefs[b] = Math.max(0, modRefs[b] - 1);
      }
      if (e.keycode) {
        const next = (keyRefs.get(e.keycode) || 0) - 1;
        if (next <= 0) keyRefs.delete(e.keycode); else keyRefs.set(e.keycode, next);
      }
    }
    mods = 0;
    for (let b = 0; b < 8; b++) if (modRefs[b] > 0) mods |= (1 << b);
  }
  return { mods, modRefs, keys: [...keyRefs.keys()] };
}

function runScenario(name, steps) {
  recorded.length = 0;
  sandbox.startRecord();
  for (const [kind, ev] of steps) {
    if (kind === 'stop') {
      sandbox.stopRecord();
    } else {
      const e = Object.assign({
        preventDefault(){}, stopPropagation(){}, repeat: false,
        ctrlKey: false, shiftKey: false, altKey: false, metaKey: false,
      }, ev);
      if (kind === 'down') listeners.keydown(e);
      if (kind === 'up') listeners.keyup(e);
    }
  }
  if (listeners.keydown) sandbox.stopRecord();
  return { name, recorded: recorded.slice(), end: replay(recorded) };
}

const results = [
  runScenario('shift_a_shift_up_first', [
    ['down', { code: 'ShiftLeft', shiftKey: true }],
    ['down', { code: 'KeyA', shiftKey: true }],
    ['up',   { code: 'ShiftLeft', shiftKey: false }],
    ['up',   { code: 'KeyA', shiftKey: false }],
  ]),
  runScenario('shift_a_key_up_first', [
    ['down', { code: 'ShiftLeft', shiftKey: true }],
    ['down', { code: 'KeyA', shiftKey: true }],
    ['up',   { code: 'KeyA', shiftKey: true }],
    ['up',   { code: 'ShiftLeft', shiftKey: false }],
  ]),
  runScenario('ctrl_c_v_shared_ctrl', [
    ['down', { code: 'ControlLeft', ctrlKey: true }],
    ['down', { code: 'KeyC', ctrlKey: true }],
    ['up',   { code: 'KeyC', ctrlKey: true }],
    ['down', { code: 'KeyV', ctrlKey: true }],
    ['up',   { code: 'KeyV', ctrlKey: true }],
    ['up',   { code: 'ControlLeft', ctrlKey: false }],
  ]),
  runScenario('standalone_shift_tap', [
    ['down', { code: 'ShiftLeft', shiftKey: true }],
    ['up',   { code: 'ShiftLeft', shiftKey: false }],
  ]),
  runScenario('stop_record_while_shift_held', [
    ['down', { code: 'ShiftLeft', shiftKey: true }],
    ['down', { code: 'KeyA', shiftKey: true }],
    ['stop', {}],
  ]),
];
console.log(JSON.stringify(results));
""" % json.dumps(main_js)

        import tempfile
        tf = tempfile.NamedTemporaryFile("w", suffix=".js", encoding="utf-8", delete=False)
        try:
            tf.write(harness)
            tf.close()
            proc = subprocess.run([node, tf.name], capture_output=True, text=True, check=True)
        finally:
            try:
                os.remove(tf.name)
            except OSError:
                pass
        results = json.loads(proc.stdout)
        for res in results:
            with self.subTest(scenario=res["name"]):
                self.assertGreater(len(res["recorded"]), 0)
                self.assertEqual(res["end"]["mods"], 0, res)
                self.assertEqual(res["end"]["modRefs"], [0] * 8, res)
                if res["name"] != "stop_record_while_shift_held":
                    self.assertEqual(res["end"]["keys"], [], res)
                else:
                    # A was never released before stopRecord, only modifier must be released
                    self.assertEqual(res["end"]["mods"], 0, res)
        # Ensure standalone_shift_tap did not emit release(0, 0)
        tap = next(r for r in results if r["name"] == "standalone_shift_tap")
        self.assertEqual(tap["recorded"][-1]["modifier"], 2)
        # Ensure ctrl_c_v only pressed Ctrl once
        ccv = next(r for r in results if r["name"] == "ctrl_c_v_shared_ctrl")
        ctrl_presses = [e for e in ccv["recorded"] if e["action"] == "press" and (e["modifier"] & 1)]
        ctrl_releases = [e for e in ccv["recorded"] if e["action"] == "release" and (e["modifier"] & 1)]
        self.assertEqual(len(ctrl_presses), 1)
        self.assertEqual(len(ctrl_releases), 1)


if __name__ == "__main__":
    unittest.main()
