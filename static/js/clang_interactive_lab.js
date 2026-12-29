(function () {
  'use strict';

  function esc(str) {
    return String(str == null ? '' : str)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  function clampInt(val, min, max, fallback) {
    const n = parseInt(String(val == null ? '' : val).trim(), 10);
    if (!Number.isFinite(n)) return fallback;
    return Math.max(min, Math.min(max, n));
  }

  function getCsrf() {
    if (typeof window.getCsrfTokenValue === 'function') return window.getCsrfTokenValue();
    const m = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/);
    if (m) return decodeURIComponent(m[1]);
    const inp = document.querySelector('input[name="csrfmiddlewaretoken"]');
    return inp ? inp.value : '';
  }

  function injectStylesOnce() {
    if (document.getElementById('clangLabStyles')) return;
    const style = document.createElement('style');
    style.id = 'clangLabStyles';
    style.textContent = `
      .clab-card {
        border: 2px solid #93c5fd;
        border-radius: 14px;
        background: #f8fbff;
        overflow: hidden;
        box-shadow: 0 4px 14px rgba(15, 23, 42, 0.08);
      }
      .clab-header {
        background: linear-gradient(135deg, #0f172a, #1e3a8a);
        color: #fff;
        padding: 0.75rem 1rem;
      }
      .clab-code-panel {
        background: #0f172a;
        color: #e2e8f0;
        border-radius: 10px;
        padding: 0.6rem 0.4rem;
        font-family: 'Consolas', 'Courier New', monospace;
        font-size: 0.9rem;
        line-height: 1.7;
        overflow-x: auto;
      }
      .clab-code-line {
        display: flex;
        align-items: center;
        gap: 0.55rem;
        padding: 0.1rem 0.6rem;
        border-left: 4px solid transparent;
        border-radius: 4px;
        white-space: pre;
        transition: background-color 0.25s ease, border-color 0.25s ease;
      }
      .clab-code-line.is-active {
        background: rgba(250, 204, 21, 0.24);
        border-left-color: #facc15;
        color: #fef08a;
        font-weight: 700;
      }
      .clab-line-no {
        min-width: 1.4rem;
        text-align: right;
        color: #64748b;
        font-size: 0.76rem;
        user-select: none;
      }
      .clab-eval-banner {
        background: linear-gradient(90deg, #fef9c3, #ffedd5);
        border: 2px solid #f59e0b;
        border-radius: 10px;
        padding: 0.55rem 0.85rem;
        font-family: 'Consolas', 'Courier New', monospace;
        font-size: 0.95rem;
        font-weight: 700;
        color: #7c2d12;
      }
      .clab-ram-grid {
        display: grid;
        grid-template-columns: repeat(auto-fill, minmax(132px, 1fr));
        gap: 0.65rem;
      }
      @keyframes clabVarPop {
        0% { transform: scale(1); box-shadow: 0 0 0 0 rgba(245, 158, 11, 0.55); }
        45% { transform: scale(1.06); box-shadow: 0 0 0 8px rgba(245, 158, 11, 0); }
        100% { transform: scale(1); box-shadow: 0 0 0 0 rgba(245, 158, 11, 0); }
      }
      .clab-var-card {
        background: #fff;
        border: 2px solid #cbd5e1;
        border-radius: 12px;
        padding: 0.55rem 0.65rem;
        text-align: center;
        transition: all 0.28s ease;
      }
      .clab-var-card.is-new {
        border-color: #22c55e;
        background: #f0fdf4;
        animation: clabVarPop 0.55s ease;
      }
      .clab-var-card.is-changed {
        border-color: #f59e0b;
        background: #fffbeb;
        animation: clabVarPop 0.55s ease;
      }
      .clab-var-card.is-read {
        border-color: #3b82f6;
        background: #eff6ff;
      }
      .clab-var-head {
        display: flex;
        justify-content: space-between;
        align-items: center;
        font-family: 'Consolas', 'Courier New', monospace;
        font-size: 0.78rem;
        margin-bottom: 0.25rem;
      }
      .clab-var-val {
        font-family: 'Consolas', 'Courier New', monospace;
        font-size: 1.55rem;
        font-weight: 800;
        color: #0f172a;
        line-height: 1.25;
      }
      .clab-var-old {
        font-size: 0.72rem;
        color: #b45309;
        font-weight: 700;
        min-height: 1.1rem;
      }
      .clab-var-history {
        display: flex;
        flex-wrap: wrap;
        justify-content: center;
        gap: 3px;
        margin-top: 0.3rem;
        padding-top: 0.25rem;
        border-top: 1px dashed #cbd5e1;
        font-size: 0.68rem;
      }
      .clab-console {
        background: #020617;
        color: #4ade80;
        font-family: 'Consolas', 'Courier New', monospace;
        font-size: 0.88rem;
        border-radius: 10px;
        padding: 0.55rem 0.85rem;
        min-height: 46px;
        white-space: pre-wrap;
      }
      .clab-explain-box {
        background: #ffffff;
        border-left: 4px solid #2563eb;
        border-radius: 8px;
        padding: 0.6rem 0.85rem;
        font-size: 0.9rem;
        color: #1e293b;
        box-shadow: 0 1px 4px rgba(15, 23, 42, 0.06);
      }
    `;
    document.head.appendChild(style);
  }

  function cloneVars(varsObj) {
    const out = {};
    Object.keys(varsObj || {}).forEach(k => {
      const v = varsObj[k];
      out[k] = { type: v.type, value: v.value, history: v.history.slice() };
    });
    return out;
  }

  function makeStep(state, opts) {
    return {
      lineIdx: opts.lineIdx,
      evalText: opts.evalText || '',
      explain: opts.explain || '',
      vars: cloneVars(state.vars),
      newVars: (opts.newVars || []).slice(),
      changedVars: opts.changedVars ? Object.assign({}, opts.changedVars) : {},
      readVars: (opts.readVars || []).slice(),
      consoleLines: state.consoleLines.slice(),
    };
  }

  function declareVar(state, name, type, val) {
    state.vars[name] = { type, value: val, history: [val] };
  }

  function updateVar(state, name, newVal) {
    const oldVal = state.vars[name].value;
    state.vars[name].value = newVal;
    state.vars[name].history.push(newVal);
    return oldVal;
  }

  function renderRamAndConsole(step) {
    const varNames = Object.keys(step.vars || {});
    const ramHtml = varNames.length
      ? varNames.map(name => {
          const info = step.vars[name];
          const isNew = (step.newVars || []).includes(name);
          const hasChanged = Object.prototype.hasOwnProperty.call(step.changedVars || {}, name);
          const isRead = (step.readVars || []).includes(name);
          const cls = isNew ? 'is-new' : (hasChanged ? 'is-changed' : (isRead ? 'is-read' : ''));
          const oldBadge = isNew
            ? '<span class="badge bg-success">สร้างกล่องใหม่</span>'
            : (hasChanged
                ? `<span>เดิม ${esc(step.changedVars[name])} → ใหม่ ${esc(info.value)}</span>`
                : (isRead ? '<span class="text-primary">ถูกดึงไปคำนวณ</span>' : '&nbsp;'));
          const histHtml = info.history.map((h, i) => {
            const isLast = i === info.history.length - 1;
            return `<span class="badge ${isLast ? 'bg-primary' : 'bg-light text-secondary border'}">${esc(h)}</span>`;
          }).join('<span class="text-muted">→</span>');
          return `
            <div class="clab-var-card ${cls}">
              <div class="clab-var-head">
                <span class="badge bg-info-subtle text-info-emphasis border border-info-subtle">${esc(info.type)}</span>
                <span class="fw-bold text-dark">${esc(name)}</span>
              </div>
              <div class="clab-var-val">${esc(info.value)}</div>
              <div class="clab-var-old">${oldBadge}</div>
              <div class="clab-var-history" title="ประวัติค่าที่เคยเก็บ">${histHtml}</div>
            </div>
          `;
        }).join('')
      : '<div class="text-muted small py-3 text-center border rounded bg-white">ยังไม่มีการจองกล่องตัวแปรในหน่วยความจำ (RAM)</div>';

    const consoleHtml = (step.consoleLines && step.consoleLines.length)
      ? esc(step.consoleLines.join('\n'))
      : '<span class="text-secondary">// รอคำสั่ง printf(...)</span>';

    return `
      <div class="mb-2">
        <div class="small fw-bold text-primary mb-1"><i class="bi bi-memory me-1"></i>กล่องหน่วยความจำตัวแปร (RAM)</div>
        <div class="clab-ram-grid">${ramHtml}</div>
      </div>
      <div>
        <div class="small fw-bold text-dark mb-1"><i class="bi bi-terminal-fill me-1"></i>หน้าจอแสดงผล (Console Output)</div>
        <div class="clab-console">${consoleHtml}</div>
      </div>
    `;
  }

  // Registry for all CLANG animation lab modules (Phase 2, Phase 3, Phase 4)
  const CLANG_LAB_MODULES = (window.CLANG_LAB_MODULES = window.CLANG_LAB_MODULES || {});

  // -------- Phase 2 Module 1: clang_var_calc --------
  CLANG_LAB_MODULES.clang_var_calc = {
    title: 'ชุดจำลองกล่องตัวแปรและการคำนวณ (ภาษาซี)',
    desc: 'สังเกตว่าเมื่อประกาศตัวแปร ระบบจะจองกล่องใน RAM และเมื่อมีคำสั่งคำนวณ ค่าเดิมจะถูกเขียนทับด้วยค่าใหม่อย่างไร',
    scenarios: [
      {
        id: 'update',
        label: '1. เปลี่ยนค่าตัวแปร',
        inputs: [
          { key: 'a', label: 'a เริ่มต้น', min: 1, max: 30, defaultVal: 5 },
          { key: 'b', label: 'b เริ่มต้น', min: 1, max: 30, defaultVal: 3 },
        ],
        build(vals) {
          const a0 = clampInt(vals.a, 1, 30, 5);
          const b0 = clampInt(vals.b, 1, 30, 3);
          const lines = [
            `int a = ${a0};`,
            `int b = ${b0};`,
            'a = a + 3;',
            'b = a * 2;',
            'a = b - 4;',
            'printf("a=%d, b=%d\\n", a, b);',
          ];
          const s = { vars: {}, consoleLines: [] };
          const steps = [makeStep(s, { lineIdx: -1, evalText: 'พร้อมเริ่มต้นโปรแกรม', explain: 'กด "ถัดไป" หรือ "เล่นอัตโนมัติ" เพื่อดูการทำงานทีละบรรทัด' })];

          declareVar(s, 'a', 'int', a0);
          steps.push(makeStep(s, { lineIdx: 0, newVars: ['a'], evalText: `จองกล่อง int a ← เก็บค่า ${a0}`, explain: `ประกาศตัวแปร a ชนิด int และกำหนดค่าเริ่มต้นเป็น ${a0}` }));

          declareVar(s, 'b', 'int', b0);
          steps.push(makeStep(s, { lineIdx: 1, newVars: ['b'], evalText: `จองกล่อง int b ← เก็บค่า ${b0}`, explain: `ประกาศตัวแปร b ชนิด int และกำหนดค่าเริ่มต้นเป็น ${b0}` }));

          const a1 = a0 + 3;
          const oldA1 = updateVar(s, 'a', a1);
          steps.push(makeStep(s, { lineIdx: 2, changedVars: { a: oldA1 }, readVars: ['a'], evalText: `a = a + 3  →  ${a0} + 3  →  ${a1}  ➜ ทับลงกล่อง a`, explain: `ดึงค่าปัจจุบันของ a (${a0}) มาบวก 3 ได้ ${a1} แล้วนำไปเขียนทับค่าเดิมในกล่อง a` }));

          const b1 = a1 * 2;
          const oldB1 = updateVar(s, 'b', b1);
          steps.push(makeStep(s, { lineIdx: 3, changedVars: { b: oldB1 }, readVars: ['a'], evalText: `b = a * 2  →  ${a1} * 2  →  ${b1}  ➜ ทับลงกล่อง b`, explain: `ใช้ค่าล่าสุดของ a (${a1}) คูณ 2 ได้ ${b1} แล้วนำไปทับค่าเดิม (${oldB1}) ในกล่อง b` }));

          const a2 = b1 - 4;
          const oldA2 = updateVar(s, 'a', a2);
          steps.push(makeStep(s, { lineIdx: 4, changedVars: { a: oldA2 }, readVars: ['b'], evalText: `a = b - 4  →  ${b1} - 4  →  ${a2}  ➜ ทับลงกล่อง a`, explain: `ดึงค่าล่าสุดของ b (${b1}) ลบด้วย 4 ได้ ${a2} แล้วนำไปเขียนทับค่าเดิม (${oldA2}) ในกล่อง a (สังเกตแถบประวัติใต้กล่อง)` }));

          s.consoleLines.push(`a=${a2}, b=${b1}`);
          steps.push(makeStep(s, { lineIdx: 5, readVars: ['a', 'b'], evalText: `printf → a=${a2}, b=${b1}`, explain: `แสดงผลค่าปัจจุบันล่าสุดในกล่อง a (${a2}) และ b (${b1}) ออกทางหน้าจอ Console` }));

          return { lines, steps };
        },
      },
      {
        id: 'div_mod',
        label: '2. หารจำนวนเต็ม & %',
        inputs: [
          { key: 'x', label: 'x ตัวตั้ง', min: 1, max: 99, defaultVal: 17 },
          { key: 'y', label: 'y ตัวหาร', min: 2, max: 12, defaultVal: 5 },
        ],
        build(vals) {
          const x = clampInt(vals.x, 1, 99, 17);
          const y = clampInt(vals.y, 2, 12, 5);
          const q = Math.trunc(x / y);
          const r = x % y;
          const lines = [
            `int x = ${x};`,
            `int y = ${y};`,
            'int q = x / y;',
            'int r = x % y;',
            'printf("ผลหาร=%d เศษ=%d\\n", q, r);',
          ];
          const s = { vars: {}, consoleLines: [] };
          const steps = [makeStep(s, { lineIdx: -1, evalText: 'เปรียบเทียบ / (หารเอาผลลัพธ์ตัดเศษ) กับ % (หารเอาเศษ)', explain: 'ทดลองเปลี่ยนค่า x และ y เพื่อสังเกตความแตกต่างระหว่างการหารจำนวนเต็มและ Modulo (%)' })];

          declareVar(s, 'x', 'int', x);
          steps.push(makeStep(s, { lineIdx: 0, newVars: ['x'], evalText: `จองกล่อง int x ← ${x}`, explain: `เก็บตัวตั้ง x = ${x} (ชนิดจำนวนเต็ม int)` }));
          declareVar(s, 'y', 'int', y);
          steps.push(makeStep(s, { lineIdx: 1, newVars: ['y'], evalText: `จองกล่อง int y ← ${y}`, explain: `เก็บตัวหาร y = ${y} (ชนิดจำนวนเต็ม int)` }));
          declareVar(s, 'q', 'int', q);
          steps.push(makeStep(s, { lineIdx: 2, newVars: ['q'], readVars: ['x', 'y'], evalText: `q = ${x} / ${y} = ${(x / y).toFixed(2)} → ตัดเศษทิ้งได้ ${q}`, explain: `เมื่อ int หาร int ในภาษาซี ระบบจะตัดทศนิยมทิ้ง เหลือเฉพาะจำนวนเต็ม ${q}` }));
          declareVar(s, 'r', 'int', r);
          steps.push(makeStep(s, { lineIdx: 3, newVars: ['r'], readVars: ['x', 'y'], evalText: `r = ${x} % ${y} = ${r} (เศษเหลือ)`, explain: `ตัวดำเนินการ % (Modulo) หาเศษจากการหาร ${x} ด้วย ${y} ได้เศษ ${r}` }));
          s.consoleLines.push(`ผลหาร=${q} เศษ=${r}`);
          steps.push(makeStep(s, { lineIdx: 4, readVars: ['q', 'r'], evalText: `printf → ผลหาร=${q} เศษ=${r}`, explain: `แสดงค่า q = ${q} และ r = ${r} ออกทางหน้าจอ` }));
          return { lines, steps };
        },
      },
      {
        id: 'precedence',
        label: '3. ลำดับความสำคัญ',
        inputs: [
          { key: 'a', label: 'a', min: 1, max: 20, defaultVal: 5 },
          { key: 'b', label: 'b', min: 1, max: 20, defaultVal: 3 },
          { key: 'c', label: 'c', min: 1, max: 20, defaultVal: 2 },
        ],
        build(vals) {
          const a = clampInt(vals.a, 1, 20, 5);
          const b = clampInt(vals.b, 1, 20, 3);
          const c = clampInt(vals.c, 1, 20, 2);
          const r1 = a + b * c;
          const r2 = (a + b) * c;
          const lines = [
            `int a = ${a}, b = ${b}, c = ${c};`,
            'int r1 = a + b * c;',
            'int r2 = (a + b) * c;',
            'printf("r1=%d, r2=%d\\n", r1, r2);',
          ];
          const s = { vars: {}, consoleLines: [] };
          const steps = [makeStep(s, { lineIdx: -1, evalText: 'ลำดับการทำงาน: ( ) ก่อน → * / % → + -', explain: 'เปรียบเทียบผลลัพธ์ระหว่างไม่ใส่วงเล็บกับใส่วงเล็บ' })];
          declareVar(s, 'a', 'int', a);
          declareVar(s, 'b', 'int', b);
          declareVar(s, 'c', 'int', c);
          steps.push(makeStep(s, { lineIdx: 0, newVars: ['a', 'b', 'c'], evalText: `a=${a}, b=${b}, c=${c}`, explain: 'สร้างกล่องตัวแปรทั้ง 3 กล่องพร้อมกัน' }));
          declareVar(s, 'r1', 'int', r1);
          steps.push(makeStep(s, { lineIdx: 1, newVars: ['r1'], readVars: ['a', 'b', 'c'], evalText: `r1 = ${a} + (${b} * ${c}) = ${a} + ${b * c} = ${r1}`, explain: `ทำคูณก่อนบวก: ${b} * ${c} = ${b * c} แล้วค่อยบวก ${a} ได้ ${r1}` }));
          declareVar(s, 'r2', 'int', r2);
          steps.push(makeStep(s, { lineIdx: 2, newVars: ['r2'], readVars: ['a', 'b', 'c'], evalText: `r2 = (${a} + ${b}) * ${c} = ${a + b} * ${c} = ${r2}`, explain: `มีวงเล็บ จึงทำบวกในวงเล็บก่อน: ${a} + ${b} = ${a + b} แล้วค่อยคูณ ${c} ได้ ${r2}` }));
          s.consoleLines.push(`r1=${r1}, r2=${r2}`);
          steps.push(makeStep(s, { lineIdx: 3, readVars: ['r1', 'r2'], evalText: `printf → r1=${r1}, r2=${r2}`, explain: 'เห็นได้ว่าตำแหน่งวงเล็บเปลี่ยนผลลัพธ์ได้อย่างชัดเจน' }));
          return { lines, steps };
        },
      },
    ],
  };

  // -------- Phase 2 Module 2: clang_var_shorthand --------
  CLANG_LAB_MODULES.clang_var_shorthand = {
    title: 'ชุดจำลองตัวแปรกับรูปแบบย่อ (ภาษาซี)',
    desc: 'ดูการกระจายรูปเต็มของตัวดำเนินการย่อ (+=, -=, *=, %=) และความแตกต่างระหว่าง a++ (Postfix) กับ ++c (Prefix)',
    scenarios: [
      {
        id: 'compound',
        label: '1. ตัวดำเนินการย่อ (+=, -=, *=, %=)',
        inputs: [
          { key: 'x', label: 'x เริ่มต้น', min: 1, max: 30, defaultVal: 6 },
        ],
        build(vals) {
          const x0 = clampInt(vals.x, 1, 30, 6);
          const lines = [
            `int x = ${x0};`,
            'x += 5;',
            'x -= 3;',
            'x *= 2;',
            'x %= 7;',
            'printf("x = %d\\n", x);',
          ];
          const s = { vars: {}, consoleLines: [] };
          const steps = [makeStep(s, { lineIdx: -1, evalText: 'พร้อมเริ่มต้นจำลองตัวดำเนินการย่อ', explain: 'สังเกตการแปลงรูปย่อเป็นรูปเต็มในแถบคำนวณด้านบน' })];

          declareVar(s, 'x', 'int', x0);
          steps.push(makeStep(s, { lineIdx: 0, newVars: ['x'], evalText: `จองกล่อง int x ← ${x0}`, explain: `กำหนดค่าเริ่มต้น x = ${x0}` }));

          const x1 = x0 + 5;
          const o1 = updateVar(s, 'x', x1);
          steps.push(makeStep(s, { lineIdx: 1, changedVars: { x: o1 }, evalText: `x += 5  ≡  x = x + 5  →  ${o1} + 5 = ${x1}`, explain: `บวกเพิ่มเข้ากล่อง x อีก 5 ค่าเปลี่ยนจาก ${o1} เป็น ${x1}` }));

          const x2 = x1 - 3;
          const o2 = updateVar(s, 'x', x2);
          steps.push(makeStep(s, { lineIdx: 2, changedVars: { x: o2 }, evalText: `x -= 3  ≡  x = x - 3  →  ${o2} - 3 = ${x2}`, explain: `ลบออกจากกล่อง x ไป 3 ค่าเปลี่ยนจาก ${o2} เป็น ${x2}` }));

          const x3 = x2 * 2;
          const o3 = updateVar(s, 'x', x3);
          steps.push(makeStep(s, { lineIdx: 3, changedVars: { x: o3 }, evalText: `x *= 2  ≡  x = x * 2  →  ${o3} * 2 = ${x3}`, explain: `คูณค่าในกล่อง x ด้วย 2 ค่าเปลี่ยนจาก ${o3} เป็น ${x3}` }));

          const x4 = x3 % 7;
          const o4 = updateVar(s, 'x', x4);
          steps.push(makeStep(s, { lineIdx: 4, changedVars: { x: o4 }, evalText: `x %= 7  ≡  x = x % 7  →  ${o4} % 7 = ${x4}`, explain: `หารเอาเศษด้วย 7 แล้วเก็บเศษกลับลงกล่อง x ได้ ${x4}` }));

          s.consoleLines.push(`x = ${x4}`);
          steps.push(makeStep(s, { lineIdx: 5, readVars: ['x'], evalText: `printf → x = ${x4}`, explain: `ค่าสุดท้ายที่เหลืออยู่ในกล่อง x คือ ${x4}` }));
          return { lines, steps };
        },
      },
      {
        id: 'inc_dec',
        label: '2. a++ (Postfix) vs ++c (Prefix)',
        inputs: [
          { key: 'a', label: 'ค่าเริ่มต้น', min: 0, max: 30, defaultVal: 5 },
        ],
        build(vals) {
          const a0 = clampInt(vals.a, 0, 30, 5);
          const lines = [
            `int a = ${a0};`,
            'int b = a++;',
            `int c = ${a0};`,
            'int d = ++c;',
            'printf("a=%d b=%d | c=%d d=%d\\n", a, b, c, d);',
          ];
          const s = { vars: {}, consoleLines: [] };
          const steps = [makeStep(s, { lineIdx: -1, evalText: 'จับตาจังหวะการ "ใช้ค่า" กับ "เพิ่มค่า" ของ a++ และ ++c', explain: 'Postfix ใช้ค่าก่อนแล้วค่อยบวก · Prefix บวกก่อนแล้วค่อยใช้ค่า' })];

          declareVar(s, 'a', 'int', a0);
          steps.push(makeStep(s, { lineIdx: 0, newVars: ['a'], evalText: `จองกล่อง int a ← ${a0}`, explain: `กำหนดค่าเริ่มต้นให้ a = ${a0}` }));

          declareVar(s, 'b', 'int', a0);
          steps.push(makeStep(s, { lineIdx: 1, newVars: ['b'], readVars: ['a'], evalText: `ขั้นตอน 1/2 (Postfix): ส่งค่าเดิมของ a (${a0}) ไปเก็บใน b ก่อน`, explain: `b ได้รับค่าเดิมของ a คือ ${a0} ก่อนที่ a จะถูกบวกเพิ่ม` }));

          const a1 = a0 + 1;
          updateVar(s, 'a', a1);
          steps.push(makeStep(s, { lineIdx: 1, changedVars: { a: a0 }, evalText: `ขั้นตอน 2/2 (Postfix): จากนั้นค่อยเพิ่มค่า a ขึ้น 1 → ${a1}`, explain: `a เปลี่ยนจาก ${a0} เป็น ${a1} แต่ b ยังคงเป็น ${a0} เหมือนเดิม!` }));

          declareVar(s, 'c', 'int', a0);
          steps.push(makeStep(s, { lineIdx: 2, newVars: ['c'], evalText: `จองกล่อง int c ← ${a0}`, explain: `กำหนดค่าเริ่มต้นให้ c = ${a0} เท่ากับ a ตอนเริ่ม` }));

          const c1 = a0 + 1;
          updateVar(s, 'c', c1);
          steps.push(makeStep(s, { lineIdx: 3, changedVars: { c: a0 }, evalText: `ขั้นตอน 1/2 (Prefix): เพิ่มค่า c ขึ้น 1 ก่อน → ${c1}`, explain: `สำหรับ ++c ระบบจะเพิ่มค่า c จาก ${a0} เป็น ${c1} ทันทีก่อนนำไปใช้งาน` }));

          declareVar(s, 'd', 'int', c1);
          steps.push(makeStep(s, { lineIdx: 3, newVars: ['d'], readVars: ['c'], evalText: `ขั้นตอน 2/2 (Prefix): นำค่าใหม่ของ c (${c1}) ไปเก็บใน d`, explain: `d จึงได้รับค่า ${c1} (ต่างจาก b ที่ได้รับ ${a0})` }));

          s.consoleLines.push(`a=${a1} b=${a0} | c=${c1} d=${c1}`);
          steps.push(makeStep(s, { lineIdx: 4, readVars: ['a', 'b', 'c', 'd'], evalText: `a=${a1}, b=${a0}  vs  c=${c1}, d=${c1}`, explain: `สรุป: ค่าสุดท้ายของ a กับ c เท่ากัน (${a1}) แต่ค่าที่ส่งออก b (${a0}) ≠ d (${c1})` }));
          return { lines, steps };
        },
      },
    ],
  };

  function extractPredictCheckpoints(built) {
    const steps = (built && built.steps) || [];
    const lines = (built && built.lines) || [];
    const cps = [];
    for (let i = 1; i < steps.length; i++) {
      const prev = steps[i - 1];
      const cur = steps[i];
      const lineTxt = (cur.lineIdx >= 0 && cur.lineIdx < lines.length) ? lines[cur.lineIdx].trim() : '';

      // 1) Variable value changed
      const changedKeys = Object.keys(cur.changedVars || {});
      if (changedKeys.length > 0 && cur.vars && cur.vars[changedKeys[0]]) {
        const vName = changedKeys[0];
        const expected = cur.vars[vName].value;
        if (Number.isFinite(Number(expected))) {
          cps.push({
            stepIdx: i,
            prevIdx: i - 1,
            kind: 'number',
            prompt: `เมื่อรัน "${lineTxt || cur.evalText}" แล้ว ค่าในกล่องตัวแปร ${vName} จะเป็นเท่าไร?`,
            answer: Number(expected),
          });
          continue;
        }
      }

      // 2) Newly declared computed variable (contains operator or assignment to another var)
      if (i >= 2 && cur.newVars && cur.newVars.length === 1) {
        const vName = cur.newVars[0];
        const expected = cur.vars && cur.vars[vName] ? cur.vars[vName].value : null;
        if (expected !== null && Number.isFinite(Number(expected)) && /[\+\-\*\/%]|=/.test(lineTxt)) {
          cps.push({
            stepIdx: i,
            prevIdx: i - 1,
            kind: 'number',
            prompt: `เมื่อรัน "${lineTxt}" แล้ว ค่าใหม่ที่เก็บลงกล่อง ${vName} จะเป็นเท่าไร?`,
            answer: Number(expected),
          });
          continue;
        }
      }

      // 3) Conditional True/False outcome
      const f = cur.flow || {};
      const pf = prev.flow || {};
      if ((f.nCond === 'true' || f.nCond === 'false') && pf.nCond !== f.nCond) {
        cps.push({
          stepIdx: i,
          prevIdx: i - 1,
          kind: 'bool',
          prompt: `เงื่อนไข "${f.condLabel || lineTxt}" จะเป็น จริง หรือ เท็จ?`,
          answer: f.nCond === 'true',
        });
        continue;
      }
      if (typeof f.res === 'boolean' && typeof pf.res !== 'boolean') {
        cps.push({
          stepIdx: i,
          prevIdx: i - 1,
          kind: 'bool',
          prompt: `ผลลัพธ์รวมของเงื่อนไขตรรกะ "${lineTxt}" จะเป็น จริง หรือ เท็จ?`,
          answer: f.res,
        });
        continue;
      }
      if (Array.isArray(f.rules) && Array.isArray(pf.rules)) {
        const newlyEval = f.rules.findIndex((r, idx) => (r.st === 'true' || r.st === 'false') && pf.rules[idx] && pf.rules[idx].st === '');
        if (newlyEval >= 0) {
          cps.push({
            stepIdx: i,
            prevIdx: i - 1,
            kind: 'bool',
            prompt: `เงื่อนไข "${f.rules[newlyEval].label}" จะเป็น จริง หรือ เท็จ?`,
            answer: f.rules[newlyEval].st === 'true',
          });
          continue;
        }
      }
      if (f.phase && (f.phase === 'cond_true' || f.phase === 'cond_false') && pf.phase !== f.phase) {
        cps.push({
          stepIdx: i,
          prevIdx: i - 1,
          kind: 'bool',
          prompt: `เมื่อถึงจุดตรวจเงื่อนไข "${lineTxt || cur.evalText}" ผลจะเป็น จริง (วนต่อ) หรือ เท็จ (ออกจากลูป)?`,
          answer: f.phase === 'cond_true',
        });
        continue;
      }

      // 4) Nested loop star count checkpoint
      if (typeof f.count === 'number' && typeof pf.count === 'number' && f.count > pf.count && (f.count % 2 === 0 || i === steps.length - 1)) {
        cps.push({
          stepIdx: i,
          prevIdx: i - 1,
          kind: 'number',
          prompt: `เมื่อพิมพ์ดาวรอบถัดไปนี้แล้ว จำนวน * ที่พิมพ์ทั้งหมดจะเป็นกี่ดวง?`,
          answer: f.count,
        });
      }
    }
    return cps.slice(0, 6);
  }

  function setupClangLab(root) {
    const algoType = (root.dataset.algoType || '').trim();
    const mod = CLANG_LAB_MODULES[algoType];
    if (!mod) return;

    injectStylesOnce();
    const trackUrl = root.dataset.trackUrl || '';
    let animTracked = false;
    let timer = null;

    const state = {
      scenarioIdx: 0,
      stepIdx: 0,
      speedMs: 950,
      inputVals: {},
      built: { lines: [], steps: [] },
      mode: 'animate',
      checkpoints: [],
      cpIdx: 0,
      cpFeedback: '',
      cpDone: false,
    };

    function trackAction(action) {
      if (!trackUrl) return;
      if (action === 'anim') {
        if (animTracked) return;
        animTracked = true;
      }
      try {
        const fd = new FormData();
        fd.append('action', action);
        fetch(trackUrl, {
          method: 'POST',
          headers: { 'X-CSRFToken': getCsrf() },
          body: fd,
        }).catch(() => {});
      } catch (e) {}
    }

    function trackAnimOnce() { trackAction('anim'); }

    function stopAuto() {
      if (timer) {
        clearInterval(timer);
        timer = null;
      }
      const btn = root.querySelector('[data-role="clab-play"]');
      if (btn) btn.innerHTML = '<i class="bi bi-play-fill me-1"></i>เล่นอัตโนมัติ';
    }

    function initScenarioDefaults() {
      const sc = mod.scenarios[state.scenarioIdx];
      state.inputVals = {};
      (sc.inputs || []).forEach(inp => {
        state.inputVals[inp.key] = inp.defaultVal;
      });
      rebuild();
    }

    function rebuild() {
      const sc = mod.scenarios[state.scenarioIdx];
      state.built = sc.build(state.inputVals);
      state.stepIdx = 0;
      state.checkpoints = extractPredictCheckpoints(state.built);
      state.cpIdx = 0;
      state.cpFeedback = '';
      state.cpDone = false;
    }

    function renderPredictFrame() {
      const sc = mod.scenarios[state.scenarioIdx];
      const built = state.built;
      const stageSlot = root.querySelector('[data-role="clab-stage"]');
      const stepBadge = root.querySelector('[data-role="clab-step-badge"]');
      if (!stageSlot) return;

      if (!state.checkpoints.length) {
        stageSlot.innerHTML = '<div class="alert alert-info small mb-0">สถานการณ์นี้ไม่มีจุดให้ทาย กดสลับกลับไปโหมดดูแอนิเมชันได้เลยครับ</div>';
        return;
      }

      if (state.cpDone) {
        const lastStep = built.steps[built.steps.length - 1];
        const visualHtml = mod.renderVisual ? mod.renderVisual(lastStep, sc, built) : renderRamAndConsole(lastStep);
        if (stepBadge) stepBadge.textContent = `ทายถูกครบ ${state.checkpoints.length}/${state.checkpoints.length}!`;
        stageSlot.innerHTML = `
          <div class="alert alert-success fw-bold mb-3">
            <i class="bi bi-trophy-fill text-warning me-1"></i>ยอดเยี่ยม! คุณทายผลการทำงานถูกครบทั้ง ${state.checkpoints.length} ขั้นตอนแล้ว!
            <button type="button" class="btn btn-sm btn-outline-success ms-2 fw-bold" data-role="clab-predict-restart">ฝึกทายอีกรอบ</button>
          </div>
          ${visualHtml}
        `;
        stageSlot.querySelector('[data-role="clab-predict-restart"]')?.addEventListener('click', () => {
          state.cpIdx = 0;
          state.cpDone = false;
          state.cpFeedback = '';
          renderFrame();
        });
        return;
      }

      const cp = state.checkpoints[state.cpIdx];
      const prevStep = built.steps[cp.prevIdx] || built.steps[0];
      const targetStep = built.steps[cp.stepIdx] || prevStep;
      const codeHtml = built.lines.map((ln, idx) => `
        <div class="clab-code-line ${targetStep.lineIdx === idx ? 'is-active' : ''}">
          <span class="clab-line-no">${idx + 1}</span><span>${esc(ln)}</span>
        </div>
      `).join('');
      const visualHtml = mod.renderVisual ? mod.renderVisual(prevStep, sc, built) : renderRamAndConsole(prevStep);

      if (stepBadge) stepBadge.textContent = `ข้อทาย ${state.cpIdx + 1} / ${state.checkpoints.length}`;

      const inputCtrl = cp.kind === 'bool'
        ? `<div class="d-flex flex-wrap gap-2 mt-2">
             <button type="button" class="btn btn-sm btn-success fw-bold px-3" data-predict-bool="true"><i class="bi bi-check-lg me-1"></i>จริง (True)</button>
             <button type="button" class="btn btn-sm btn-danger fw-bold px-3" data-predict-bool="false"><i class="bi bi-x-lg me-1"></i>เท็จ (False)</button>
           </div>`
        : `<div class="input-group input-group-sm mt-2" style="max-width:260px;">
             <input type="number" step="any" class="form-control fw-bold text-center" data-role="clab-predict-num" placeholder="พิมพ์คำตอบที่ทาย...">
             <button type="button" class="btn btn-primary fw-bold" data-role="clab-predict-submit">ตรวจคำตอบ</button>
           </div>`;

      stageSlot.innerHTML = `
        <div class="alert alert-warning border-2 border-warning mb-3">
          <div class="fw-bold text-dark"><i class="bi bi-lightbulb-fill text-warning me-1"></i>ฝึกทายข้อที่ ${state.cpIdx + 1}/${state.checkpoints.length}: ${esc(cp.prompt)}</div>
          ${inputCtrl}
          ${state.cpFeedback ? `<div class="mt-2 small fw-bold">${state.cpFeedback}</div>` : ''}
        </div>
        <div class="row g-3 align-items-start">
          <div class="col-lg-6">
            <div class="small fw-bold text-dark mb-1"><i class="bi bi-code-slash me-1"></i>บรรทัดที่กำลังจะทำงาน (สีเหลือง)</div>
            <div class="clab-code-panel mb-2">${codeHtml}</div>
          </div>
          <div class="col-lg-6">
            <div class="small fw-bold text-secondary mb-1">สถานะก่อนรันบรรทัดนี้</div>
            ${visualHtml}
          </div>
        </div>
      `;

      function handleCheck(userAns) {
        const ok = (cp.kind === 'bool')
          ? (userAns === cp.answer)
          : (Number.isFinite(Number(userAns)) && String(userAns).trim() !== '' && Math.abs(Number(userAns) - Number(cp.answer)) <= 1e-6);
        if (ok) {
          trackAction('practice_step');
          state.cpFeedback = '<span class="text-success"><i class="bi bi-check-circle-fill me-1"></i>ถูกต้อง!</span>';
          if (state.cpIdx + 1 >= state.checkpoints.length) {
            state.cpDone = true;
            trackAction('practice_done');
          } else {
            state.cpIdx += 1;
            state.cpFeedback = '<span class="text-success"><i class="bi bi-check-circle-fill me-1"></i>ข้อก่อนหน้าถูกต้อง! ลองทายขั้นต่อไปได้เลย</span>';
          }
          renderFrame();
        } else {
          state.cpFeedback = '<span class="text-danger"><i class="bi bi-x-circle-fill me-1"></i>ยังไม่ตรงครับ ลองดูค่าตัวแปรล่าสุดด้านขวาแล้วคำนวณใหม่อีกครั้ง</span>';
          renderFrame();
        }
      }

      stageSlot.querySelectorAll('[data-predict-bool]').forEach(btn => {
        btn.addEventListener('click', () => handleCheck(btn.dataset.predictBool === 'true'));
      });
      stageSlot.querySelector('[data-role="clab-predict-submit"]')?.addEventListener('click', () => {
        const inp = stageSlot.querySelector('[data-role="clab-predict-num"]');
        handleCheck(inp ? inp.value : '');
      });
      stageSlot.querySelector('[data-role="clab-predict-num"]')?.addEventListener('keydown', (e) => {
        if (e.key === 'Enter') {
          e.preventDefault();
          handleCheck(e.target.value);
        }
      });
    }

    function renderFrame() {
      if (state.mode === 'predict') {
        renderPredictFrame();
        return;
      }
      const sc = mod.scenarios[state.scenarioIdx];
      const built = state.built;
      const step = built.steps[state.stepIdx] || built.steps[0];
      const total = built.steps.length;

      const codeHtml = built.lines.map((ln, idx) => `
        <div class="clab-code-line ${step.lineIdx === idx ? 'is-active' : ''}">
          <span class="clab-line-no">${idx + 1}</span><span>${esc(ln)}</span>
        </div>
      `).join('');

      const stageSlot = root.querySelector('[data-role="clab-stage"]');
      if (stageSlot) {
        const visualHtml = mod.renderVisual
          ? mod.renderVisual(step, sc, built)
          : renderRamAndConsole(step);
        stageSlot.innerHTML = `
          <div class="clab-eval-banner mb-3">
            <i class="bi bi-calculator-fill me-1"></i>${esc(step.evalText || 'พร้อมเริ่มต้น')}
          </div>
          <div class="row g-3 align-items-start">
            <div class="col-lg-6">
              <div class="small fw-bold text-dark mb-1"><i class="bi bi-code-slash me-1"></i>โค้ดภาษาซี</div>
              <div class="clab-code-panel mb-2">${codeHtml}</div>
              <div class="clab-explain-box">${esc(step.explain)}</div>
            </div>
            <div class="col-lg-6">${visualHtml}</div>
          </div>
        `;
      }

      const stepBadge = root.querySelector('[data-role="clab-step-badge"]');
      if (stepBadge) stepBadge.textContent = `ขั้นที่ ${state.stepIdx + 1} / ${total}`;
      const prevBtn = root.querySelector('[data-role="clab-prev"]');
      if (prevBtn) prevBtn.disabled = state.stepIdx <= 0;
      const nextBtn = root.querySelector('[data-role="clab-next"]');
      if (nextBtn) nextBtn.disabled = state.stepIdx >= total - 1;
    }

    function renderShell() {
      const sc = mod.scenarios[state.scenarioIdx];
      const tabsHtml = mod.scenarios.map((s, idx) => `
        <button type="button" class="btn btn-sm ${idx === state.scenarioIdx ? 'btn-primary fw-bold' : 'btn-outline-primary'}"
                data-clab-sc="${idx}">${esc(s.label)}</button>
      `).join('');

      const inputsHtml = (sc.inputs || []).map(inp => `
        <div class="d-flex align-items-center gap-1">
          <label class="small fw-bold text-secondary mb-0">${esc(inp.label)}:</label>
          <input type="number" class="form-control form-control-sm text-center fw-bold" style="width:72px;"
                 data-clab-input="${esc(inp.key)}" min="${inp.min}" max="${inp.max}" value="${esc(state.inputVals[inp.key])}">
        </div>
      `).join('');

      root.innerHTML = `
        <div class="clab-card">
          <div class="clab-header d-flex flex-wrap justify-content-between align-items-center gap-2">
            <div>
              <div class="fw-bold fs-6"><i class="bi bi-cpu-fill text-warning me-1"></i>${esc(mod.title)}</div>
              <div class="small text-white-50">${esc(mod.desc)}</div>
            </div>
            <span class="badge bg-warning text-dark fs-6 px-3" data-role="clab-step-badge"></span>
          </div>
          <div class="p-3">
            <div class="d-flex flex-wrap justify-content-between align-items-center gap-2 mb-3">
              <div class="d-flex flex-wrap align-items-center gap-1">
                ${tabsHtml}
                <span class="vr mx-1"></span>
                <button type="button" class="btn btn-sm ${state.mode === 'animate' ? 'btn-dark fw-bold' : 'btn-outline-dark'}" data-clab-mode="animate">
                  <i class="bi bi-play-circle me-1"></i>ดูแอนิเมชัน
                </button>
                <button type="button" class="btn btn-sm ${state.mode === 'predict' ? 'btn-warning fw-bold text-dark' : 'btn-outline-warning text-dark'}" data-clab-mode="predict">
                  <i class="bi bi-lightbulb-fill me-1"></i>ฝึกทายทีละขั้น (${state.checkpoints.length})
                </button>
              </div>
              ${inputsHtml ? `
                <div class="d-flex flex-wrap align-items-center gap-2 bg-white border rounded px-2 py-1">
                  ${inputsHtml}
                  <button type="button" class="btn btn-sm btn-outline-success fw-bold" data-role="clab-apply-inputs">
                    <i class="bi bi-arrow-repeat me-1"></i>อัปเดตตัวเลข
                  </button>
                </div>
              ` : ''}
            </div>
            <div data-role="clab-stage"></div>
            <div class="d-flex flex-wrap justify-content-between align-items-center gap-2 mt-3 pt-2 border-top">
              <div class="d-flex flex-wrap gap-2">
                <button type="button" class="btn btn-sm btn-outline-secondary fw-bold" data-role="clab-reset">
                  <i class="bi bi-skip-start-fill me-1"></i>เริ่มใหม่
                </button>
                <button type="button" class="btn btn-sm btn-outline-primary fw-bold" data-role="clab-prev">
                  <i class="bi bi-chevron-left me-1"></i>ย้อนกลับ
                </button>
                <button type="button" class="btn btn-sm btn-success fw-bold px-3" data-role="clab-play">
                  <i class="bi bi-play-fill me-1"></i>เล่นอัตโนมัติ
                </button>
                <button type="button" class="btn btn-sm btn-primary fw-bold" data-role="clab-next">
                  ถัดไป<i class="bi bi-chevron-right ms-1"></i>
                </button>
              </div>
              <div class="d-flex align-items-center gap-2">
                <label class="small text-muted mb-0">ความเร็ว:</label>
                <select class="form-select form-select-sm" style="width:auto;" data-role="clab-speed">
                  <option value="1500" ${state.speedMs === 1500 ? 'selected' : ''}>ช้า (1.5s)</option>
                  <option value="950" ${state.speedMs === 950 ? 'selected' : ''}>ปกติ (0.95s)</option>
                  <option value="500" ${state.speedMs === 500 ? 'selected' : ''}>เร็ว (0.5s)</option>
                </select>
              </div>
            </div>
          </div>
        </div>
      `;

      root.querySelectorAll('[data-clab-sc]').forEach(btn => {
        btn.addEventListener('click', () => {
          stopAuto();
          state.scenarioIdx = parseInt(btn.dataset.clabSc, 10) || 0;
          initScenarioDefaults();
          renderShell();
        });
      });
      root.querySelectorAll('[data-clab-mode]').forEach(btn => {
        btn.addEventListener('click', () => {
          stopAuto();
          state.mode = btn.dataset.clabMode === 'predict' ? 'predict' : 'animate';
          state.cpIdx = 0;
          state.cpDone = false;
          state.cpFeedback = '';
          renderShell();
        });
      });
      root.querySelector('[data-role="clab-apply-inputs"]')?.addEventListener('click', () => {
        stopAuto();
        root.querySelectorAll('[data-clab-input]').forEach(inp => {
          state.inputVals[inp.dataset.clabInput] = inp.value;
        });
        rebuild();
        renderFrame();
        trackAnimOnce();
      });
      root.querySelector('[data-role="clab-reset"]')?.addEventListener('click', () => {
        stopAuto();
        state.stepIdx = 0;
        renderFrame();
      });
      root.querySelector('[data-role="clab-prev"]')?.addEventListener('click', () => {
        stopAuto();
        state.stepIdx = Math.max(0, state.stepIdx - 1);
        renderFrame();
      });
      root.querySelector('[data-role="clab-next"]')?.addEventListener('click', () => {
        stopAuto();
        state.stepIdx = Math.min(state.built.steps.length - 1, state.stepIdx + 1);
        renderFrame();
        trackAnimOnce();
      });
      root.querySelector('[data-role="clab-play"]')?.addEventListener('click', () => {
        if (timer) {
          stopAuto();
          return;
        }
        trackAnimOnce();
        if (state.stepIdx >= state.built.steps.length - 1) state.stepIdx = 0;
        const playBtn = root.querySelector('[data-role="clab-play"]');
        if (playBtn) playBtn.innerHTML = '<i class="bi bi-pause-fill me-1"></i>หยุดชั่วคราว';
        timer = setInterval(() => {
          if (state.stepIdx < state.built.steps.length - 1) {
            state.stepIdx += 1;
            renderFrame();
          } else {
            stopAuto();
          }
        }, state.speedMs);
      });
      root.querySelector('[data-role="clab-speed"]')?.addEventListener('change', (e) => {
        state.speedMs = parseInt(e.target.value || '950', 10) || 950;
        if (timer) {
          stopAuto();
          root.querySelector('[data-role="clab-play"]')?.click();
        }
      });

      renderFrame();
    }

    initScenarioDefaults();
    renderShell();
  }

  window.ClangLabHelpers = { esc, clampInt, cloneVars, makeStep, declareVar, updateVar, renderRamAndConsole };

  window.initClangInteractiveLabs = function () {
    document.querySelectorAll('[data-algo-lab]').forEach(el => {
      const t = (el.dataset.algoType || '').trim();
      if (!t.startsWith('clang_')) return;
      if (el.dataset.clangInitialized === '1') return;
      el.dataset.clangInitialized = '1';
      setupClangLab(el);
    });
  };

  document.addEventListener('DOMContentLoaded', window.initClangInteractiveLabs);
})();
