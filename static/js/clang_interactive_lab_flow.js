(function () {
  'use strict';

  const H = window.ClangLabHelpers;
  if (!H) return;
  const { esc, clampInt, makeStep, declareVar, updateVar, renderRamAndConsole } = H;
  const MODS = (window.CLANG_LAB_MODULES = window.CLANG_LAB_MODULES || {});

  function injectFlowStylesOnce() {
    if (document.getElementById('clangLabFlowStyles')) return;
    const style = document.createElement('style');
    style.id = 'clangLabFlowStyles';
    style.textContent = `
      .clab-flow-wrap {
        display: flex;
        flex-direction: column;
        align-items: center;
        gap: 0.45rem;
        padding: 0.65rem;
        background: #fff;
        border: 1.5px solid #cbd5e1;
        border-radius: 12px;
        margin-bottom: 0.65rem;
      }
      .clab-flow-row {
        display: flex;
        flex-wrap: wrap;
        justify-content: center;
        align-items: center;
        gap: 0.65rem;
        width: 100%;
      }
      .clab-node {
        min-width: 118px;
        padding: 0.4rem 0.7rem;
        border-radius: 10px;
        border: 2px solid #cbd5e1;
        background: #f8fafc;
        color: #334155;
        font-size: 0.82rem;
        font-weight: 700;
        text-align: center;
        transition: all 0.25s ease;
      }
      .clab-node.is-diamond {
        border-radius: 22px;
        border-style: dashed;
        border-color: #6366f1;
        background: #eef2ff;
        color: #312e81;
      }
      .clab-node.is-active {
        transform: scale(1.05);
        border-color: #eab308;
        background: #fef9c3;
        color: #713f12;
        box-shadow: 0 4px 12px rgba(234, 179, 8, 0.35);
      }
      .clab-node.is-true {
        border-color: #16a34a;
        background: #dcfce7;
        color: #14532d;
      }
      .clab-node.is-false {
        border-color: #dc2626;
        background: #fee2e2;
        color: #7f1d1d;
      }
      .clab-node.is-skip {
        opacity: 0.42;
        text-decoration: line-through;
      }
      .clab-node.is-amber {
        border-color: #d97706;
        background: #fef3c7;
        color: #78350f;
      }
      .clab-arrow { color: #64748b; font-weight: 800; font-size: 0.95rem; }
      .clab-cascade-item {
        display: flex;
        justify-content: space-between;
        align-items: center;
        gap: 0.5rem;
        padding: 0.42rem 0.7rem;
        border-radius: 8px;
        border: 2px solid #cbd5e1;
        background: #f8fafc;
        font-size: 0.84rem;
        margin-bottom: 0.35rem;
        transition: all 0.2s ease;
      }
      .clab-cascade-item.is-active { border-color: #eab308; background: #fef9c3; font-weight: 700; }
      .clab-cascade-item.is-true { border-color: #16a34a; background: #dcfce7; font-weight: 700; color: #14532d; }
      .clab-cascade-item.is-false { border-color: #dc2626; background: #fee2e2; color: #7f1d1d; }
      .clab-cascade-item.is-skip { opacity: 0.45; }
      .clab-gate-pill {
        display: inline-flex;
        align-items: center;
        gap: 0.35rem;
        padding: 0.38rem 0.65rem;
        border-radius: 10px;
        border: 2px solid #cbd5e1;
        background: #fff;
        font-family: 'Consolas', 'Courier New', monospace;
        font-size: 0.85rem;
        font-weight: 700;
      }
      .clab-gate-pill.is-true { border-color: #16a34a; background: #dcfce7; color: #14532d; }
      .clab-gate-pill.is-false { border-color: #dc2626; background: #fee2e2; color: #7f1d1d; }
      .clab-trace-tbl { font-size: 0.8rem; background: #fff; }
      .clab-trace-tbl tr.is-latest { background: #fef9c3; font-weight: 700; }
      .clab-star-grid { border-collapse: separate; border-spacing: 5px; margin: 0 auto; }
      .clab-star-cell {
        width: 38px;
        height: 38px;
        border: 2px solid #cbd5e1;
        border-radius: 8px;
        background: #f8fafc;
        text-align: center;
        font-family: 'Consolas', 'Courier New', monospace;
        font-size: 1.2rem;
        font-weight: 800;
        color: #94a3b8;
        transition: all 0.2s ease;
      }
      .clab-star-cell.is-lit {
        background: #1d4ed8;
        border-color: #1e3a8a;
        color: #fef08a;
      }
      .clab-star-cell.is-current {
        background: #f59e0b;
        border-color: #b45309;
        color: #fff;
        transform: scale(1.1);
        box-shadow: 0 3px 10px rgba(245, 158, 11, 0.45);
      }
    `;
    document.head.appendChild(style);
  }

  function makeFlowStep(state, opts) {
    const base = makeStep(state, opts);
    base.flow = opts.flow || {};
    return base;
  }

  function renderTraceTable(trace) {
    if (!trace || !trace.headers || !trace.rows) return '';
    const rowsHtml = trace.rows.length
      ? trace.rows.map((r, idx) => `
          <tr class="${idx === trace.rows.length - 1 ? 'is-latest' : ''}">
            ${r.map(cell => `<td>${esc(cell)}</td>`).join('')}
          </tr>
        `).join('')
      : `<tr><td colspan="${trace.headers.length}" class="text-muted py-2">รอเริ่มวนซ้ำ...</td></tr>`;
    return `
      <div class="mb-2">
        <div class="small fw-bold text-secondary mb-1"><i class="bi bi-table me-1"></i>ตารางติดตามรอบการทำงาน (Trace Table)</div>
        <div class="table-responsive">
          <table class="table table-sm table-bordered text-center align-middle mb-0 clab-trace-tbl">
            <thead class="table-light"><tr>${trace.headers.map(h => `<th>${esc(h)}</th>`).join('')}</tr></thead>
            <tbody>${rowsHtml}</tbody>
          </table>
        </div>
      </div>
    `;
  }

  function nodeCls(status, extra) {
    const map = {
      active: 'is-active',
      true: 'is-true',
      false: 'is-false',
      skip: 'is-skip',
      amber: 'is-amber',
    };
    return `clab-node ${extra || ''} ${map[status] || ''}`.trim();
  }

  // =========================================================================
  // Phase 3: Conditionals (clang_if, clang_if_else, clang_if_elseif, clang_logic)
  // =========================================================================

  MODS.clang_if = {
    title: 'ชุดจำลองเงื่อนไข if (ทางเลือกเดียว)',
    desc: 'ทดลองเปลี่ยนค่าคะแนนแล้วสังเกตลูกศรบน Flowchart ว่าโปรแกรมเข้าบล็อก if หรือข้ามไปบรรทัดถัดไป',
    scenarios: [{
      id: 'pass',
      label: 'if (score >= 50)',
      inputs: [{ key: 'score', label: 'คะแนน (score)', min: 0, max: 100, defaultVal: 65 }],
      build(vals) {
        injectFlowStylesOnce();
        const score = clampInt(vals.score, 0, 100, 65);
        const isPass = score >= 50;
        const lines = [
          `int score = ${score};`,
          'if (score >= 50)',
          '{',
          '    printf("PASS\\n");',
          '}',
          'printf("END\\n");',
        ];
        const s = { vars: {}, consoleLines: [] };
        const steps = [makeFlowStep(s, {
          lineIdx: -1, evalText: 'พร้อมจำลองคำสั่ง if ทางเลือกเดียว',
          explain: 'ลองเปลี่ยนคะแนนเป็น 40 (เท็จ) และ 65 (จริง) เพื่อเทียบเส้นทางที่ทำงาน',
          flow: { nStart: 'active', nCond: '', nBody: '', nEnd: '', condLabel: 'score >= 50 ?' },
        })];

        declareVar(s, 'score', 'int', score);
        steps.push(makeFlowStep(s, {
          lineIdx: 0, newVars: ['score'], evalText: `เก็บค่า score = ${score}`,
          explain: `กำหนดค่าตัวแปร score = ${score}`,
          flow: { nStart: 'true', nCond: '', nBody: '', nEnd: '', condLabel: 'score >= 50 ?' },
        }));

        steps.push(makeFlowStep(s, {
          lineIdx: 1, readVars: ['score'],
          evalText: `ตรวจเงื่อนไข: ${score} >= 50  →  ${isPass ? 'จริง (True)' : 'เท็จ (False)'}`,
          explain: isPass
            ? `${score} >= 50 เป็นจริง! โปรแกรมจะเข้าทำงานคำสั่งภายในปีกกา { }`
            : `${score} >= 50 เป็นเท็จ! โปรแกรมจะกระโดดข้ามบล็อก if ทั้งหมด`,
          flow: { nStart: 'true', nCond: isPass ? 'true' : 'false', nBody: isPass ? '' : 'skip', nEnd: '', condLabel: `${score} >= 50 ? (${isPass ? 'จริง' : 'เท็จ'})` },
        }));

        if (isPass) {
          s.consoleLines.push('PASS');
          steps.push(makeFlowStep(s, {
            lineIdx: 3, evalText: 'เข้าบล็อก if → printf("PASS")',
            explain: 'แสดงคำว่า PASS ออกทางหน้าจอ',
            flow: { nStart: 'true', nCond: 'true', nBody: 'active', nEnd: '', condLabel: `${score} >= 50 ? (จริง)` },
          }));
        } else {
          steps.push(makeFlowStep(s, {
            lineIdx: 5, evalText: 'ข้ามบล็อก if ทั้งหมดไปทำคำสั่งหลังปีกกา',
            explain: 'เพราะเงื่อนไขเป็นเท็จ จึงไม่พิมพ์คำว่า PASS',
            flow: { nStart: 'true', nCond: 'false', nBody: 'skip', nEnd: 'active', condLabel: `${score} >= 50 ? (เท็จ)` },
          }));
        }

        s.consoleLines.push('END');
        steps.push(makeFlowStep(s, {
          lineIdx: 5, evalText: 'printf("END") — ทำงานเสมอไม่ว่าเงื่อนไขจริงหรือเท็จ',
          explain: 'บรรทัดนี้อยู่นอกบล็อก if จึงทำงานเสมอในตอนท้าย',
          flow: { nStart: 'true', nCond: isPass ? 'true' : 'false', nBody: isPass ? 'true' : 'skip', nEnd: 'true', condLabel: `${score} >= 50 ? (${isPass ? 'จริง' : 'เท็จ'})` },
        }));

        return { lines, steps };
      },
    }],
    renderVisual(step) {
      const f = step.flow || {};
      const flowHtml = `
        <div class="clab-flow-wrap">
          <div class="${nodeCls(f.nStart)}">เริ่มต้น: รับค่า score</div>
          <div class="clab-arrow">↓</div>
          <div class="${nodeCls(f.nCond, 'is-diamond')}">${esc(f.condLabel || 'score >= 50 ?')}</div>
          <div class="clab-flow-row">
            <div class="text-center">
              <div class="small text-success fw-bold">จริง ↓</div>
              <div class="${nodeCls(f.nBody)}">printf("PASS")</div>
            </div>
            <div class="text-center">
              <div class="small text-danger fw-bold">เท็จ ↓</div>
              <div class="${nodeCls(f.nCond === 'false' ? 'false' : '')}">ข้ามบล็อก if</div>
            </div>
          </div>
          <div class="clab-arrow">↓</div>
          <div class="${nodeCls(f.nEnd)}">printf("END")</div>
        </div>
      `;
      return flowHtml + renderRamAndConsole(step);
    },
  };

  MODS.clang_if_else = {
    title: 'ชุดจำลองเงื่อนไข if...else (2 ทางเลือก)',
    desc: 'เปรียบเทียบการเลือกทางเดินระหว่างบล็อก if (เมื่อเงื่อนไขจริง) กับบล็อก else (เมื่อเงื่อนไขเท็จ)',
    scenarios: [
      {
        id: 'even_odd',
        label: '1. เลขคู่ / เลขคี่ (n % 2 == 0)',
        inputs: [{ key: 'n', label: 'n', min: -50, max: 100, defaultVal: 7 }],
        build(vals) {
          injectFlowStylesOnce();
          const n = clampInt(vals.n, -50, 100, 7);
          const rem = Math.abs(n % 2);
          const isEven = rem === 0;
          const lines = [
            `int n = ${n};`,
            'if (n % 2 == 0) {',
            '    printf("EVEN (เลขคู่)\\n");',
            '} else {',
            '    printf("ODD (เลขคี่)\\n");',
            '}',
            'printf("DONE\\n");',
          ];
          const s = { vars: {}, consoleLines: [] };
          const steps = [makeFlowStep(s, {
            lineIdx: -1, evalText: 'พร้อมจำลอง if...else ตรวจสอบเลขคู่/คี่',
            explain: 'ทุกกรณีต้องเลือกทำทางใดทางหนึ่งเสมอ (ไม่ทำทั้งสองทางพร้อมกัน)',
            flow: { condLabel: 'n % 2 == 0 ?', trueLabel: 'EVEN (คู่)', falseLabel: 'ODD (คี่)', nCond: '', nTrue: '', nFalse: '', nEnd: '' },
          })];
          declareVar(s, 'n', 'int', n);
          steps.push(makeFlowStep(s, {
            lineIdx: 0, newVars: ['n'], evalText: `เก็บค่า n = ${n}`,
            explain: `ประกาศตัวแปร n = ${n}`,
            flow: { condLabel: 'n % 2 == 0 ?', trueLabel: 'EVEN (คู่)', falseLabel: 'ODD (คี่)', nCond: '', nTrue: '', nFalse: '', nEnd: '' },
          }));
          steps.push(makeFlowStep(s, {
            lineIdx: 1, readVars: ['n'],
            evalText: `${n} % 2 = ${rem}  →  ${rem} == 0  →  ${isEven ? 'จริง' : 'เท็จ'}`,
            explain: isEven ? 'หารด้วย 2 ลงตัว (เศษ 0) → เข้าบล็อก if' : 'หารด้วย 2 เหลือเศษ → ข้ามไปเข้าบล็อก else',
            flow: { condLabel: `${n} % 2 == 0 ? (${isEven ? 'จริง' : 'เท็จ'})`, trueLabel: 'EVEN (คู่)', falseLabel: 'ODD (คี่)', nCond: isEven ? 'true' : 'false', nTrue: isEven ? '' : 'skip', nFalse: isEven ? 'skip' : '', nEnd: '' },
          }));
          s.consoleLines.push(isEven ? 'EVEN (เลขคู่)' : 'ODD (เลขคี่)');
          steps.push(makeFlowStep(s, {
            lineIdx: isEven ? 2 : 4,
            evalText: isEven ? 'ทำบล็อก if → แสดง EVEN (เลขคู่)' : 'ทำบล็อก else → แสดง ODD (เลขคี่)',
            explain: isEven ? 'บล็อก else จะถูกข้ามทั้งหมด' : 'บล็อก if จะถูกข้ามทั้งหมด',
            flow: { condLabel: `${n} % 2 == 0 ? (${isEven ? 'จริง' : 'เท็จ'})`, trueLabel: 'EVEN (คู่)', falseLabel: 'ODD (คี่)', nCond: isEven ? 'true' : 'false', nTrue: isEven ? 'true' : 'skip', nFalse: isEven ? 'skip' : 'true', nEnd: '' },
          }));
          s.consoleLines.push('DONE');
          steps.push(makeFlowStep(s, {
            lineIdx: 6, evalText: 'จบโครงสร้าง if...else → แสดง DONE',
            explain: 'ทั้งสองเส้นทางมารวมกันที่คำสั่งหลังบล็อก else',
            flow: { condLabel: `${n} % 2 == 0 ? (${isEven ? 'จริง' : 'เท็จ'})`, trueLabel: 'EVEN (คู่)', falseLabel: 'ODD (คี่)', nCond: isEven ? 'true' : 'false', nTrue: isEven ? 'true' : 'skip', nFalse: isEven ? 'skip' : 'true', nEnd: 'true' },
          }));
          return { lines, steps };
        },
      },
      {
        id: 'pass_fail',
        label: '2. สอบผ่าน / ไม่ผ่าน',
        inputs: [{ key: 'score', label: 'คะแนน', min: 0, max: 100, defaultVal: 45 }],
        build(vals) {
          injectFlowStylesOnce();
          const score = clampInt(vals.score, 0, 100, 45);
          const ok = score >= 50;
          const lines = [
            `int score = ${score};`,
            'if (score >= 50) {',
            '    printf("PASS\\n");',
            '} else {',
            '    printf("FAIL\\n");',
            '}',
            'printf("END\\n");',
          ];
          const s = { vars: {}, consoleLines: [] };
          const steps = [makeFlowStep(s, {
            lineIdx: -1, evalText: 'พร้อมจำลอง if...else ตัดผ่าน/ไม่ผ่าน',
            explain: 'กด "ถัดไป" เพื่อดูเส้นทางที่ถูกเลือก',
            flow: { condLabel: 'score >= 50 ?', trueLabel: 'PASS', falseLabel: 'FAIL', nCond: '', nTrue: '', nFalse: '', nEnd: '' },
          })];
          declareVar(s, 'score', 'int', score);
          steps.push(makeFlowStep(s, {
            lineIdx: 0, newVars: ['score'], evalText: `score = ${score}`, explain: `เก็บคะแนน ${score}`,
            flow: { condLabel: 'score >= 50 ?', trueLabel: 'PASS', falseLabel: 'FAIL', nCond: '', nTrue: '', nFalse: '', nEnd: '' },
          }));
          steps.push(makeFlowStep(s, {
            lineIdx: 1, readVars: ['score'],
            evalText: `${score} >= 50 → ${ok ? 'จริง (เข้า if)' : 'เท็จ (เข้า else)'}`,
            explain: ok ? 'คะแนนถึงเกณฑ์ 50 → เข้าทางจริง' : 'คะแนนไม่ถึง 50 → เข้าทาง else',
            flow: { condLabel: `${score} >= 50 ? (${ok ? 'จริง' : 'เท็จ'})`, trueLabel: 'PASS', falseLabel: 'FAIL', nCond: ok ? 'true' : 'false', nTrue: ok ? '' : 'skip', nFalse: ok ? 'skip' : '', nEnd: '' },
          }));
          s.consoleLines.push(ok ? 'PASS' : 'FAIL');
          steps.push(makeFlowStep(s, {
            lineIdx: ok ? 2 : 4, evalText: ok ? 'printf("PASS")' : 'printf("FAIL")',
            explain: ok ? 'แสดง PASS และข้ามบล็อก else' : 'แสดง FAIL และข้ามบล็อก if',
            flow: { condLabel: `${score} >= 50 ? (${ok ? 'จริง' : 'เท็จ'})`, trueLabel: 'PASS', falseLabel: 'FAIL', nCond: ok ? 'true' : 'false', nTrue: ok ? 'true' : 'skip', nFalse: ok ? 'skip' : 'true', nEnd: '' },
          }));
          s.consoleLines.push('END');
          steps.push(makeFlowStep(s, {
            lineIdx: 6, evalText: 'printf("END")', explain: 'ทำงานหลังจบ if...else เสมอ',
            flow: { condLabel: `${score} >= 50 ? (${ok ? 'จริง' : 'เท็จ'})`, trueLabel: 'PASS', falseLabel: 'FAIL', nCond: ok ? 'true' : 'false', nTrue: ok ? 'true' : 'skip', nFalse: ok ? 'skip' : 'true', nEnd: 'true' },
          }));
          return { lines, steps };
        },
      },
    ],
    renderVisual(step) {
      const f = step.flow || {};
      const flowHtml = `
        <div class="clab-flow-wrap">
          <div class="${nodeCls(f.nCond, 'is-diamond')}">${esc(f.condLabel || 'เงื่อนไข ?')}</div>
          <div class="clab-flow-row">
            <div class="text-center">
              <div class="small text-success fw-bold">จริง (if) ↓</div>
              <div class="${nodeCls(f.nTrue)}">${esc(f.trueLabel || 'บล็อก if')}</div>
            </div>
            <div class="text-center">
              <div class="small text-danger fw-bold">เท็จ (else) ↓</div>
              <div class="${nodeCls(f.nFalse)}">${esc(f.falseLabel || 'บล็อก else')}</div>
            </div>
          </div>
          <div class="clab-arrow">↓</div>
          <div class="${nodeCls(f.nEnd)}">คำสั่งหลัง if...else</div>
        </div>
      `;
      return flowHtml + renderRamAndConsole(step);
    },
  };

  MODS.clang_if_elseif = {
    title: 'ชุดจำลองเงื่อนไข if...else if...else (หลายทางเลือก)',
    desc: 'ดูการตรวจเงื่อนไขจากบนลงล่าง เมื่อเจอเงื่อนไขแรกที่เป็นจริงจะทำงานทันทีแล้วข้ามเงื่อนไขที่เหลือทั้งหมด',
    scenarios: [{
      id: 'grade',
      label: 'ตัดเกรด A / B / C / D / F',
      inputs: [{ key: 'score', label: 'คะแนน (0-100)', min: 0, max: 100, defaultVal: 74 }],
      build(vals) {
        injectFlowStylesOnce();
        const score = clampInt(vals.score, 0, 100, 74);
        const rules = [
          { label: 'if (score >= 80)', test: score >= 80, grade: 'A', line: 1 },
          { label: 'else if (score >= 70)', test: score >= 70, grade: 'B', line: 2 },
          { label: 'else if (score >= 60)', test: score >= 60, grade: 'C', line: 3 },
          { label: 'else if (score >= 50)', test: score >= 50, grade: 'D', line: 4 },
          { label: 'else', test: true, grade: 'F', line: 5 },
        ];
        const lines = [
          `int score = ${score};`,
          'if (score >= 80) printf("A");',
          'else if (score >= 70) printf("B");',
          'else if (score >= 60) printf("C");',
          'else if (score >= 50) printf("D");',
          'else printf("F");',
        ];
        const s = { vars: {}, consoleLines: [] };
        const statuses = ['', '', '', '', ''];
        const steps = [makeFlowStep(s, {
          lineIdx: -1, evalText: 'ตรวจไล่จากบนลงล่าง (มาก → น้อย)',
          explain: 'ลองเปลี่ยนคะแนนเป็น 92, 74, 55, 38 แล้วกดเล่นเพื่อดูการหยุดที่เงื่อนไขแรกที่เป็นจริง',
          flow: { rules: rules.map(r => ({ label: r.label, grade: r.grade, st: '' })) },
        })];

        declareVar(s, 'score', 'int', score);
        steps.push(makeFlowStep(s, {
          lineIdx: 0, newVars: ['score'], evalText: `score = ${score}`,
          explain: `เตรียมตรวจเงื่อนไขตัดเกรดสำหรับคะแนน ${score}`,
          flow: { rules: rules.map((r, i) => ({ label: r.label, grade: r.grade, st: statuses[i] })) },
        }));

        for (let i = 0; i < rules.length; i++) {
          const r = rules[i];
          if (r.test) {
            statuses[i] = 'true';
            for (let j = i + 1; j < rules.length; j++) statuses[j] = 'skip';
            s.consoleLines.push(`เกรด: ${r.grade}`);
            steps.push(makeFlowStep(s, {
              lineIdx: r.line, readVars: ['score'],
              evalText: `${r.label} → จริง! ได้เกรด ${r.grade} (ข้ามเงื่อนไขที่เหลือทั้งหมด)`,
              explain: `พบเงื่อนไขแรกที่เป็นจริงคือ ${r.label} จึงแสดงเกรด "${r.grade}" และไม่ตรวจข้อล่างต่อ`,
              flow: { rules: rules.map((x, idx) => ({ label: x.label, grade: x.grade, st: statuses[idx] })) },
            }));
            break;
          } else {
            statuses[i] = 'false';
            steps.push(makeFlowStep(s, {
              lineIdx: r.line, readVars: ['score'],
              evalText: `${r.label} → เท็จ (ตรวจข้อถัดไปด้านล่าง)`,
              explain: `${score} ไม่ผ่านเงื่อนไข ${r.label} จึงไหลลงไปตรวจ else if ข้อถัดไป`,
              flow: { rules: rules.map((x, idx) => ({ label: x.label, grade: x.grade, st: statuses[idx] })) },
            }));
          }
        }
        return { lines, steps };
      },
    }],
    renderVisual(step) {
      const rules = (step.flow && step.flow.rules) || [];
      const badgeText = { true: 'จริง → ทำงาน!', false: 'เท็จ', skip: 'ข้าม (Skip)', '': 'รอตรวจ' };
      const clsMap = { true: 'is-true', false: 'is-false', skip: 'is-skip', '': '' };
      const cascadeHtml = `
        <div class="mb-2">
          <div class="small fw-bold text-primary mb-1"><i class="bi bi-diagram-3-fill me-1"></i>ลำดับการตรวจเงื่อนไข (บน → ล่าง)</div>
          ${rules.map(r => `
            <div class="clab-cascade-item ${clsMap[r.st] || ''}">
              <span class="font-monospace">${esc(r.label)} → "${esc(r.grade)}"</span>
              <span class="badge ${r.st === 'true' ? 'bg-success' : (r.st === 'false' ? 'bg-danger' : 'bg-secondary')}">${badgeText[r.st] || 'รอตรวจ'}</span>
            </div>
          `).join('')}
        </div>
      `;
      return cascadeHtml + renderRamAndConsole(step);
    },
  };

  MODS.clang_logic = {
    title: 'ชุดจำลองตัวเชื่อมเงื่อนไข &&, ||, ! (ภาษาซี)',
    desc: 'ทดลองเปลี่ยนค่าตัวแปรเพื่อดูผลค่าความจริงย่อยแต่ละฝั่งก่อนเชื่อมด้วย AND (&&), OR (||) หรือ NOT (!)',
    scenarios: [
      {
        id: 'and_range',
        label: '1. && (AND) ช่วงคะแนน 50–79',
        inputs: [{ key: 'score', label: 'score', min: 0, max: 100, defaultVal: 65 }],
        build(vals) {
          injectFlowStylesOnce();
          const score = clampInt(vals.score, 0, 100, 65);
          const c1 = score >= 50;
          const c2 = score <= 79;
          const finalOk = c1 && c2;
          const lines = [
            `int score = ${score};`,
            'if (score >= 50 && score <= 79) {',
            '    printf("อยู่ช่วง 50-79\\n");',
            '} else {',
            '    printf("ไม่อยู่ในช่วง\\n");',
            '}',
          ];
          const s = { vars: {}, consoleLines: [] };
          declareVar(s, 'score', 'int', score);
          const steps = [
            makeFlowStep(s, {
              lineIdx: 0, newVars: ['score'], evalText: `score = ${score}`,
              explain: '&& (AND) จะเป็นจริงเมื่อทั้งสองเงื่อนไขเป็นจริงพร้อมกัน',
              flow: { c1Label: 'score >= 50', c1: null, op: '&&', c2Label: 'score <= 79', c2: null, res: null },
            }),
            makeFlowStep(s, {
              lineIdx: 1, readVars: ['score'],
              evalText: `เงื่อนไขซ้าย: ${score} >= 50 → ${c1 ? 'จริง' : 'เท็จ'}`,
              explain: 'ตรวจเงื่อนไขฝั่งซ้ายของ && ก่อน',
              flow: { c1Label: `${score} >= 50`, c1, op: '&&', c2Label: `${score} <= 79`, c2: null, res: null },
            }),
            makeFlowStep(s, {
              lineIdx: 1, readVars: ['score'],
              evalText: `เงื่อนไขขวา: ${score} <= 79 → ${c2 ? 'จริง' : 'เท็จ'}`,
              explain: `รวมผล: ${c1 ? 'จริง' : 'เท็จ'} && ${c2 ? 'จริง' : 'เท็จ'} = ${finalOk ? 'จริง' : 'เท็จ'}`,
              flow: { c1Label: `${score} >= 50`, c1, op: '&&', c2Label: `${score} <= 79`, c2, res: finalOk },
            }),
          ];
          s.consoleLines.push(finalOk ? 'อยู่ช่วง 50-79' : 'ไม่อยู่ในช่วง');
          steps.push(makeFlowStep(s, {
            lineIdx: finalOk ? 2 : 4, evalText: `ผลสุดท้าย = ${finalOk ? 'จริง (เข้า if)' : 'เท็จ (เข้า else)'}`,
            explain: finalOk ? 'ทั้ง 2 เงื่อนไขเป็นจริง จึงแสดงผลอยู่ในช่วง' : 'มีอย่างน้อย 1 เงื่อนไขเป็นเท็จ จึงเข้าบล็อก else',
            flow: { c1Label: `${score} >= 50`, c1, op: '&&', c2Label: `${score} <= 79`, c2, res: finalOk },
          }));
          return { lines, steps };
        },
      },
      {
        id: 'or_exam',
        label: '2. || (OR) สิทธิ์เข้าสอบ',
        inputs: [
          { key: 'abs', label: 'ขาดเรียน', min: 0, max: 10, defaultVal: 4 },
          { key: 'cert', label: 'ใบรับรอง(0/1)', min: 0, max: 1, defaultVal: 1 },
        ],
        build(vals) {
          injectFlowStylesOnce();
          const abs = clampInt(vals.abs, 0, 10, 4);
          const cert = clampInt(vals.cert, 0, 1, 1);
          const c1 = abs <= 2;
          const c2 = cert === 1;
          const finalOk = c1 || c2;
          const lines = [
            `int abs = ${abs}, cert = ${cert};`,
            'if (abs <= 2 || cert == 1) {',
            '    printf("มีสิทธิ์สอบ\\n");',
            '} else {',
            '    printf("หมดสิทธิ์สอบ\\n");',
            '}',
          ];
          const s = { vars: {}, consoleLines: [] };
          declareVar(s, 'abs', 'int', abs);
          declareVar(s, 'cert', 'int', cert);
          const steps = [
            makeFlowStep(s, {
              lineIdx: 0, newVars: ['abs', 'cert'], evalText: `abs=${abs}, cert=${cert}`,
              explain: '|| (OR) เป็นจริงเมื่อมีอย่างน้อย 1 เงื่อนไขที่เป็นจริง',
              flow: { c1Label: 'abs <= 2', c1: null, op: '||', c2Label: 'cert == 1', c2: null, res: null },
            }),
            makeFlowStep(s, {
              lineIdx: 1, readVars: ['abs', 'cert'],
              evalText: `(${abs} <= 2 → ${c1 ? 'จริง' : 'เท็จ'}) || (${cert} == 1 → ${c2 ? 'จริง' : 'เท็จ'})`,
              explain: `รวมผล: ${c1 ? 'จริง' : 'เท็จ'} || ${c2 ? 'จริง' : 'เท็จ'} = ${finalOk ? 'จริง' : 'เท็จ'}`,
              flow: { c1Label: `${abs} <= 2`, c1, op: '||', c2Label: `${cert} == 1`, c2, res: finalOk },
            }),
          ];
          s.consoleLines.push(finalOk ? 'มีสิทธิ์สอบ' : 'หมดสิทธิ์สอบ');
          steps.push(makeFlowStep(s, {
            lineIdx: finalOk ? 2 : 4, evalText: `ผลสุดท้าย = ${finalOk ? 'จริง (เข้า if)' : 'เท็จ (เข้า else)'}`,
            explain: finalOk ? 'มีข้อใดข้อหนึ่งเป็นจริง จึงมีสิทธิ์เข้าสอบ' : 'เป็นเท็จทั้งสองเงื่อนไข จึงหมดสิทธิ์สอบ',
            flow: { c1Label: `${abs} <= 2`, c1, op: '||', c2Label: `${cert} == 1`, c2, res: finalOk },
          }));
          return { lines, steps };
        },
      },
      {
        id: 'not_op',
        label: '3. ! (NOT) กลับค่าความจริง',
        inputs: [{ key: 'done', label: 'done (0/1)', min: 0, max: 1, defaultVal: 0 }],
        build(vals) {
          injectFlowStylesOnce();
          const done = clampInt(vals.done, 0, 1, 0);
          const inner = done === 1;
          const finalOk = !inner;
          const lines = [
            `int done = ${done};`,
            'if (!(done == 1)) {',
            '    printf("ยังไม่เสร็จ\\n");',
            '} else {',
            '    printf("เสร็จแล้ว\\n");',
            '}',
          ];
          const s = { vars: {}, consoleLines: [] };
          declareVar(s, 'done', 'int', done);
          const steps = [
            makeFlowStep(s, {
              lineIdx: 0, newVars: ['done'], evalText: `done = ${done}`,
              explain: '! (NOT) ใช้กลับค่าความจริง จากจริง→เท็จ และ เท็จ→จริง',
              flow: { c1Label: 'done == 1', c1: null, op: '!(...)', c2Label: '', c2: null, res: null },
            }),
            makeFlowStep(s, {
              lineIdx: 1, readVars: ['done'],
              evalText: `!(${inner ? 'จริง' : 'เท็จ'}) → ${finalOk ? 'จริง' : 'เท็จ'}`,
              explain: `ในวงเล็บได้ ${inner ? 'จริง' : 'เท็จ'} เมื่อกลับด้วย ! จึงได้ ${finalOk ? 'จริง' : 'เท็จ'}`,
              flow: { c1Label: `${done} == 1`, c1: inner, op: '!', c2Label: '', c2: null, res: finalOk },
            }),
          ];
          s.consoleLines.push(finalOk ? 'ยังไม่เสร็จ' : 'เสร็จแล้ว');
          steps.push(makeFlowStep(s, {
            lineIdx: finalOk ? 2 : 4, evalText: `printf → ${finalOk ? 'ยังไม่เสร็จ' : 'เสร็จแล้ว'}`,
            explain: 'ทำงานตามผลลัพธ์หลังกลับค่าความจริงแล้ว',
            flow: { c1Label: `${done} == 1`, c1: inner, op: '!', c2Label: '', c2: null, res: finalOk },
          }));
          return { lines, steps };
        },
      },
    ],
    renderVisual(step) {
      const f = step.flow || {};
      const pill = (lbl, val) => {
        if (!lbl) return '';
        const cls = val === true ? 'is-true' : (val === false ? 'is-false' : '');
        const tag = val === true ? 'จริง' : (val === false ? 'เท็จ' : '?');
        return `<span class="clab-gate-pill ${cls}">${esc(lbl)} → <span>${tag}</span></span>`;
      };
      const resBadge = f.res === true
        ? '<span class="badge bg-success fs-6 px-3">ผลรวม: จริง (True)</span>'
        : (f.res === false ? '<span class="badge bg-danger fs-6 px-3">ผลรวม: เท็จ (False)</span>' : '<span class="badge bg-secondary px-3">รอประเมิน</span>');
      const gateHtml = `
        <div class="clab-flow-wrap">
          <div class="clab-flow-row">
            ${f.op === '!' ? `<span class="badge bg-dark fs-6">!</span>` : ''}
            ${pill(f.c1Label, f.c1)}
            ${f.c2Label ? `<span class="badge bg-primary fs-6">${esc(f.op)}</span>${pill(f.c2Label, f.c2)}` : ''}
          </div>
          <div class="clab-arrow">↓</div>
          <div>${resBadge}</div>
        </div>
      `;
      return gateHtml + renderRamAndConsole(step);
    },
  };

  // =========================================================================
  // Phase 4: Loops (clang_while, clang_do_while, clang_break_continue, clang_for, clang_nested)
  // =========================================================================

  MODS.clang_while = {
    title: 'ชุดจำลองการวนซ้ำ while (ตรวจเงื่อนไขก่อนทำ)',
    desc: 'ติดตามครบ 3 ส่วนสำคัญ: ค่าเริ่มต้น → ตรวจเงื่อนไข → ทำงานและปรับค่าตัวนับ วนซ้ำจนกว่าเงื่อนไขจะเป็นเท็จ',
    scenarios: [
      {
        id: 'count',
        label: '1. นับเลข 1..N',
        inputs: [{ key: 'n', label: 'N', min: 1, max: 7, defaultVal: 4 }],
        build(vals) {
          injectFlowStylesOnce();
          const n = clampInt(vals.n, 1, 7, 4);
          const lines = [
            'int i = 1;',
            `while (i <= ${n}) {`,
            '    printf("%d ", i);',
            '    i++;',
            '}',
            'printf("\\nEND");',
          ];
          const s = { vars: {}, consoleLines: [] };
          const rows = [];
          const headers = ['รอบ', 'i ก่อนตรวจ', `i <= ${n} ?`, 'แสดงผล', 'i หลัง i++'];
          declareVar(s, 'i', 'int', 1);
          const steps = [makeFlowStep(s, {
            lineIdx: 0, newVars: ['i'], evalText: 'ส่วนที่ 1: กำหนดค่าเริ่มต้น i = 1',
            explain: 'สร้างกล่องตัวนับ i = 1 ก่อนเริ่มเข้าลูป while',
            flow: { phase: 'init', trace: { headers, rows: rows.slice() } },
          })];
          let outLine = '';
          for (let r = 1; r <= n; r++) {
            steps.push(makeFlowStep(s, {
              lineIdx: 1, readVars: ['i'], evalText: `รอบที่ ${r}: ตรวจ ${r} <= ${n} → จริง! (เข้าลูป)`,
              explain: `เงื่อนไขเป็นจริง จึงเข้าไปทำงานคำสั่งภายในปีกกา { }`,
              flow: { phase: 'cond_true', trace: { headers, rows: rows.slice() } },
            }));
            outLine += `${r} `;
            s.consoleLines = [outLine.trim()];
            const oldI = updateVar(s, 'i', r + 1);
            rows.push([`รอบ ${r}`, oldI, 'จริง', oldI, r + 1]);
            steps.push(makeFlowStep(s, {
              lineIdx: 3, changedVars: { i: oldI }, evalText: `พิมพ์ ${oldI} แล้วปรับค่า i++ (${oldI} → ${r + 1})`,
              explain: 'ปรับค่าตัวนับเพื่อไม่ให้เกิด Infinite Loop แล้ววนกลับไปตรวจเงื่อนไขใหม่',
              flow: { phase: 'update', trace: { headers, rows: rows.slice() } },
            }));
          }
          steps.push(makeFlowStep(s, {
            lineIdx: 1, readVars: ['i'], evalText: `ตรวจ ${n + 1} <= ${n} → เท็จ! (ออกจากลูป)`,
            explain: `เงื่อนไขเป็นเท็จแล้ว จึงกระโดดออกจากลูป while`,
            flow: { phase: 'cond_false', trace: { headers, rows: rows.slice() } },
          }));
          s.consoleLines = [outLine.trim(), 'END'];
          steps.push(makeFlowStep(s, {
            lineIdx: 5, evalText: 'จบโปรแกรม: printf("\\nEND")',
            explain: `วนซ้ำครบทั้งหมด ${n} รอบ และค่าสุดท้ายของ i = ${n + 1}`,
            flow: { phase: 'done', trace: { headers, rows: rows.slice() } },
          }));
          return { lines, steps };
        },
      },
      {
        id: 'sum',
        label: '2. หาผลรวมสะสม sum += i',
        inputs: [{ key: 'n', label: 'บวกถึง N', min: 1, max: 6, defaultVal: 4 }],
        build(vals) {
          injectFlowStylesOnce();
          const n = clampInt(vals.n, 1, 6, 4);
          const lines = [
            'int i = 1, sum = 0;',
            `while (i <= ${n}) {`,
            '    sum += i;',
            '    i++;',
            '}',
            'printf("sum=%d", sum);',
          ];
          const s = { vars: {}, consoleLines: [] };
          const headers = ['รอบ', 'i', 'sum เดิม', 'sum ใหม่', 'i ใหม่'];
          const rows = [];
          declareVar(s, 'i', 'int', 1);
          declareVar(s, 'sum', 'int', 0);
          const steps = [makeFlowStep(s, {
            lineIdx: 0, newVars: ['i', 'sum'], evalText: 'กำหนด i = 1, sum = 0',
            explain: 'เริ่มต้นตัวแปรสะสมผลรวม sum = 0',
            flow: { phase: 'init', trace: { headers, rows: rows.slice() } },
          })];
          let sum = 0;
          for (let i = 1; i <= n; i++) {
            const oldSum = sum;
            sum += i;
            updateVar(s, 'sum', sum);
            const oldI = updateVar(s, 'i', i + 1);
            rows.push([`รอบ ${i}`, i, oldSum, sum, i + 1]);
            steps.push(makeFlowStep(s, {
              lineIdx: 2, changedVars: { sum: oldSum, i: oldI },
              evalText: `รอบที่ ${i}: sum = ${oldSum} + ${i} = ${sum} · แล้ว i++ → ${i + 1}`,
              explain: `สะสมค่า ${i} เพิ่มลงกล่อง sum (${oldSum} → ${sum})`,
              flow: { phase: 'update', trace: { headers, rows: rows.slice() } },
            }));
          }
          s.consoleLines.push(`sum=${sum}`);
          steps.push(makeFlowStep(s, {
            lineIdx: 5, readVars: ['sum'], evalText: `ออกจากลูป → printf("sum=${sum}")`,
            explain: `ผลรวม 1 ถึง ${n} เท่ากับ ${sum}`,
            flow: { phase: 'done', trace: { headers, rows: rows.slice() } },
          }));
          return { lines, steps };
        },
      },
    ],
    renderVisual(step) {
      const f = step.flow || {};
      const ph = f.phase || '';
      const cycle = `
        <div class="clab-flow-wrap">
          <div class="clab-flow-row">
            <div class="${nodeCls(ph === 'init' ? 'active' : '')}">1. ค่าเริ่ม</div>
            <span class="clab-arrow">→</span>
            <div class="${nodeCls(ph === 'cond_true' ? 'true' : (ph === 'cond_false' ? 'false' : ''), 'is-diamond')}">2. ตรวจเงื่อนไข</div>
            <span class="clab-arrow">→</span>
            <div class="${nodeCls(ph === 'update' ? 'active' : '')}">3. ทำ + ปรับค่า ↺</div>
          </div>
        </div>
      `;
      return cycle + renderTraceTable(f.trace) + renderRamAndConsole(step);
    },
  };

  MODS.clang_do_while = {
    title: 'ชุดจำลอง do...while (ทำก่อนแล้วค่อยตรวจเงื่อนไข)',
    desc: 'ทดลองตั้งค่า i เริ่มต้นเป็น 10 (ทำให้เงื่อนไข i <= 3 เป็นเท็จตั้งแต่แรก) เพื่อเห็นว่า do...while ยังทำงานอย่างน้อย 1 รอบเสมอ!',
    scenarios: [{
      id: 'compare',
      label: 'ทดสอบ do...while (ลอง i = 10)',
      inputs: [{ key: 'i0', label: 'i เริ่มต้น', min: 1, max: 10, defaultVal: 10 }],
      build(vals) {
        injectFlowStylesOnce();
        const i0 = clampInt(vals.i0, 1, 10, 10);
        const lines = [
          `int i = ${i0};`,
          'do {',
          '    printf("%d ", i);',
          '    i++;',
          '} while (i <= 3);',
          'printf("\\nEND");',
        ];
        const s = { vars: {}, consoleLines: [] };
        const headers = ['รอบ', 'พิมพ์ค่า', 'i หลัง i++', 'ตรวจ i <= 3 ?'];
        const rows = [];
        declareVar(s, 'i', 'int', i0);
        const steps = [makeFlowStep(s, {
          lineIdx: 0, newVars: ['i'], evalText: `i = ${i0} (ยังไม่ตรวจเงื่อนไข!)`,
          explain: 'do...while จะเข้าไปทำคำสั่งในบล็อก do ทันทีโดยไม่ตรวจเงื่อนไขก่อน',
          flow: { phase: 'body', trace: { headers, rows: rows.slice() } },
        })];
        let cur = i0;
        let outLine = '';
        for (let round = 1; round <= 6; round++) {
          const printed = cur;
          outLine += `${printed} `;
          s.consoleLines = [outLine.trim()];
          cur += 1;
          updateVar(s, 'i', cur);
          const cont = cur <= 3;
          rows.push([`รอบ ${round}`, printed, cur, cont ? 'จริง (วนต่อ)' : 'เท็จ (ออก)']);
          steps.push(makeFlowStep(s, {
            lineIdx: 2, changedVars: { i: printed },
            evalText: `รอบที่ ${round}: ทำก่อนเลย! พิมพ์ ${printed} แล้ว i++ → ${cur}`,
            explain: 'ทำงานในบล็อก do เสร็จก่อนจึงค่อยไปตรวจเงื่อนไขด้านล่าง',
            flow: { phase: 'body', trace: { headers, rows: rows.slice() } },
          }));
          steps.push(makeFlowStep(s, {
            lineIdx: 4, readVars: ['i'],
            evalText: `ตรวจ while (${cur} <= 3); → ${cont ? 'จริง (วนกลับไปทำต่อ)' : 'เท็จ (ออกจากลูป)'}`,
            explain: cont ? 'เงื่อนไขเป็นจริง จึงวนกลับขึ้นไปที่ do {' : 'เงื่อนไขเป็นเท็จ จึงออกจากลูป (สังเกตว่าทำอย่างน้อย 1 รอบเสมอ!)',
            flow: { phase: cont ? 'cond_true' : 'cond_false', trace: { headers, rows: rows.slice() } },
          }));
          if (!cont) break;
        }
        s.consoleLines = [outLine.trim(), 'END'];
        steps.push(makeFlowStep(s, {
          lineIdx: 5, evalText: 'จบโปรแกรม: printf("\\nEND")',
          explain: `สังเกต: แม้เริ่มต้น i=${i0} จะมากกว่า 3 ก็ยังทำงาน 1 รอบ!`,
          flow: { phase: 'done', trace: { headers, rows: rows.slice() } },
        }));
        return { lines, steps };
      },
    }],
    renderVisual(step) {
      const f = step.flow || {};
      const ph = f.phase || '';
      const diag = `
        <div class="clab-flow-wrap">
          <div class="clab-flow-row">
            <div class="${nodeCls(ph === 'body' ? 'active' : '')}">1. ทำใน do { ... } ก่อนเสมอ</div>
            <span class="clab-arrow">→</span>
            <div class="${nodeCls(ph === 'cond_true' ? 'true' : (ph === 'cond_false' ? 'false' : ''), 'is-diamond')}">2. ตรวจ while(...);</div>
          </div>
        </div>
      `;
      return diag + renderTraceTable(f.trace) + renderRamAndConsole(step);
    },
  };

  MODS.clang_break_continue = {
    title: 'ชุดจำลองคำสั่ง break และ continue ในลูป',
    desc: 'ดูความแตกต่างชัดเจน: continue ข้ามรอบปัจจุบันไปรอบถัดไป · break หยุดและออกจากลูปทันที',
    scenarios: [{
      id: 'bc',
      label: 'for (1..8) พร้อม continue & break',
      inputs: [
        { key: 'skipVal', label: 'continue ที่', min: 1, max: 6, defaultVal: 4 },
        { key: 'stopVal', label: 'break ที่', min: 3, max: 8, defaultVal: 7 },
      ],
      build(vals) {
        injectFlowStylesOnce();
        const skipVal = clampInt(vals.skipVal, 1, 6, 4);
        const stopVal = clampInt(vals.stopVal, 3, 8, 7);
        const lines = [
          'for (int i = 1; i <= 8; i++) {',
          `    if (i == ${skipVal}) continue;`,
          `    if (i == ${stopVal}) break;`,
          '    printf("%d ", i);',
          '}',
          'printf("\\nEND");',
        ];
        const s = { vars: {}, consoleLines: [] };
        const badges = Array.from({ length: 8 }, (_, idx) => ({ n: idx + 1, st: '' }));
        const steps = [makeFlowStep(s, {
          lineIdx: -1, evalText: `ข้ามเลข ${skipVal} ด้วย continue · หยุดลูปเมื่อถึงเลข ${stopVal} ด้วย break`,
          explain: 'กด "ถัดไป" เพื่อสังเกตสีของแต่ละรอบ (เขียว=พิมพ์, ส้ม=ข้าม, แดง=หยุดออกลูป)',
          flow: { badges: badges.map(b => Object.assign({}, b)) },
        })];
        let outLine = '';
        for (let i = 1; i <= 8; i++) {
          if (!s.vars.i) declareVar(s, 'i', 'int', i);
          else updateVar(s, 'i', i);
          if (i === skipVal) {
            badges[i - 1].st = 'amber';
            steps.push(makeFlowStep(s, {
              lineIdx: 1, readVars: ['i'], evalText: `i == ${i} → continue! ข้าม printf ไปรอบถัดไป`,
              explain: `เจอ continue ที่ i=${i} จึงไม่พิมพ์เลข ${i} แต่กระโดดไปเพิ่ม i++ เพื่อทำรอบต่อไป`,
              flow: { badges: badges.map(b => Object.assign({}, b)) },
            }));
            continue;
          }
          if (i === stopVal) {
            badges[i - 1].st = 'false';
            for (let k = i + 1; k <= 8; k++) badges[k - 1].st = 'skip';
            steps.push(makeFlowStep(s, {
              lineIdx: 2, readVars: ['i'], evalText: `i == ${i} → break! หยุดและออกจากลูปทันที`,
              explain: `เจอ break ที่ i=${i} จึงยุติการทำงานของลูปทันที รอบที่เหลือถูกยกเลิกทั้งหมด`,
              flow: { badges: badges.map(b => Object.assign({}, b)) },
            }));
            break;
          }
          badges[i - 1].st = 'true';
          outLine += `${i} `;
          s.consoleLines = [outLine.trim()];
          steps.push(makeFlowStep(s, {
            lineIdx: 3, readVars: ['i'], evalText: `i = ${i} → พิมพ์ ${i}`,
            explain: `ไม่ตรงเงื่อนไข continue หรือ break จึงพิมพ์ ${i} ออกทางหน้าจอ`,
            flow: { badges: badges.map(b => Object.assign({}, b)) },
          }));
        }
        s.consoleLines = [outLine.trim(), 'END'];
        steps.push(makeFlowStep(s, {
          lineIdx: 5, evalText: `จบโปรแกรม — ตัวเลขที่พิมพ์ออกหน้าจอ: ${outLine.trim() || '(ไม่มี)'}`,
          explain: 'compare ให้เห็นชัดว่า continue ข้ามแค่ 1 รอบ แต่ break ออกจากลูปถาวร',
          flow: { badges: badges.map(b => Object.assign({}, b)) },
        }));
        return { lines, steps };
      },
    }],
    renderVisual(step) {
      const badges = (step.flow && step.flow.badges) || [];
      const rowHtml = `
        <div class="clab-flow-wrap">
          <div class="small fw-bold text-secondary mb-1">สถานะรอบ i = 1 ถึง 8 (เขียว=พิมพ์, ส้ม=continue, แดง=break)</div>
          <div class="d-flex flex-wrap justify-content-center gap-2">
            ${badges.map(b => `<div class="${nodeCls(b.st)}" style="min-width:44px; padding:0.35rem 0.5rem;">${b.n}</div>`).join('')}
          </div>
        </div>
      `;
      return rowHtml + renderRamAndConsole(step);
    },
  };

  MODS.clang_for = {
    title: 'ชุดจำลองการวนซ้ำ for (init; cond; update)',
    desc: 'เห็นลำดับการทำงานจริงของ 3 ส่วนในวงเล็บ for(1: เริ่มต้น; 2: เงื่อนไข; 3: ปรับค่า) อย่างชัดเจน',
    scenarios: [
      {
        id: 'mul',
        label: '1. แม่สูตรคูณ (1..6)',
        inputs: [{ key: 'n', label: 'แม่สูตรคูณ', min: 2, max: 12, defaultVal: 5 }],
        build(vals) {
          injectFlowStylesOnce();
          const n = clampInt(vals.n, 2, 12, 5);
          const lines = [
            `int n = ${n};`,
            'for (int i = 1; i <= 6; i++) {',
            '    printf("%d x %d = %d\\n", n, i, n * i);',
            '}',
          ];
          const s = { vars: {}, consoleLines: [] };
          const headers = ['รอบ', 'i', 'เงื่อนไข i<=6', 'Output'];
          const rows = [];
          declareVar(s, 'n', 'int', n);
          const steps = [makeFlowStep(s, {
            lineIdx: 0, newVars: ['n'], evalText: `n = ${n}`,
            explain: 'เตรียมตัวแปรแม่สูตรคูณ n',
            flow: { part: '', trace: { headers, rows: rows.slice() } },
          })];
          declareVar(s, 'i', 'int', 1);
          steps.push(makeFlowStep(s, {
            lineIdx: 1, newVars: ['i'], evalText: 'ส่วนที่ 1 (Init): int i = 1 (ทำครั้งเดียวก่อนเริ่มลูป)',
            explain: 'กำหนดค่าเริ่มต้นให้ตัวนับ i = 1',
            flow: { part: 'init', trace: { headers, rows: rows.slice() } },
          }));
          for (let i = 1; i <= 6; i++) {
            const lineOut = `${n} x ${i} = ${n * i}`;
            s.consoleLines.push(lineOut);
            rows.push([`รอบ ${i}`, i, 'จริง', lineOut]);
            steps.push(makeFlowStep(s, {
              lineIdx: 2, readVars: ['n', 'i'], evalText: `ส่วนที่ 2 (Cond): ${i} <= 6 จริง → พิมพ์ "${lineOut}"`,
              explain: `ทำงานคำสั่งภายในลูปสำหรับ i = ${i}`,
              flow: { part: 'cond', trace: { headers, rows: rows.slice() } },
            }));
            const oldI = updateVar(s, 'i', i + 1);
            steps.push(makeFlowStep(s, {
              lineIdx: 1, changedVars: { i: oldI }, evalText: `ส่วนที่ 3 (Update): i++ (${oldI} → ${i + 1})`,
              explain: 'เมื่อจบรอบแล้วจะทำส่วนที่ 3 ปรับค่า i แล้วกลับไปตรวจส่วนที่ 2',
              flow: { part: 'update', trace: { headers, rows: rows.slice() } },
            }));
          }
          steps.push(makeFlowStep(s, {
            lineIdx: 1, readVars: ['i'], evalText: 'ส่วนที่ 2 (Cond): 7 <= 6 เป็นเท็จ → ออกจากลูป for',
            explain: 'ทำงานครบทั้ง 6 รอบเรียบร้อยแล้ว',
            flow: { part: 'done', trace: { headers, rows: rows.slice() } },
          }));
          return { lines, steps };
        },
      },
      {
        id: 'step2',
        label: '2. นับเพิ่มทีละ 2 (i += 2)',
        inputs: [{ key: 'limit', label: 'ไม่เกิน', min: 4, max: 12, defaultVal: 10 }],
        build(vals) {
          injectFlowStylesOnce();
          const limit = clampInt(vals.limit, 4, 12, 10);
          const lines = [
            `for (int i = 2; i <= ${limit}; i += 2) {`,
            '    printf("%d ", i);',
            '}',
          ];
          const s = { vars: {}, consoleLines: [] };
          const headers = ['รอบ', 'i', `i <= ${limit}`, 'i หลัง i+=2'];
          const rows = [];
          declareVar(s, 'i', 'int', 2);
          const steps = [makeFlowStep(s, {
            lineIdx: 0, newVars: ['i'], evalText: 'ส่วนที่ 1 (Init): int i = 2',
            explain: 'เริ่มนับเลขคู่ตัวแรก i = 2',
            flow: { part: 'init', trace: { headers, rows: rows.slice() } },
          })];
          let outLine = '';
          let r = 0;
          for (let i = 2; i <= limit; i += 2) {
            r += 1;
            outLine += `${i} `;
            s.consoleLines = [outLine.trim()];
            const oldI = updateVar(s, 'i', i + 2);
            rows.push([`รอบ ${r}`, oldI, 'จริง', i + 2]);
            steps.push(makeFlowStep(s, {
              lineIdx: 1, changedVars: { i: oldI }, evalText: `พิมพ์ ${oldI} → ปรับค่า i += 2 (${oldI} → ${i + 2})`,
              explain: 'กระโดดค่าทีละ 2 จนกว่าจะเกินขอบเขต',
              flow: { part: 'update', trace: { headers, rows: rows.slice() } },
            }));
          }
          steps.push(makeFlowStep(s, {
            lineIdx: 0, readVars: ['i'], evalText: `ตรวจเงื่อนไข ${s.vars.i.value} <= ${limit} → เท็จ (ออกจากลูป)`,
            explain: `พิมพ์เลขคู่ทั้งหมด ${r} ตัว`,
            flow: { part: 'done', trace: { headers, rows: rows.slice() } },
          }));
          return { lines, steps };
        },
      },
    ],
    renderVisual(step) {
      const f = step.flow || {};
      const p = f.part || '';
      const bar = `
        <div class="clab-flow-wrap">
          <div class="clab-flow-row">
            <div class="${nodeCls(p === 'init' ? 'active' : '')}">1. Init (ครั้งเดียว)</div>
            <span class="clab-arrow">→</span>
            <div class="${nodeCls(p === 'cond' ? 'true' : (p === 'done' ? 'false' : ''), 'is-diamond')}">2. Condition</div>
            <span class="clab-arrow">→</span>
            <div class="${nodeCls(p === 'update' ? 'amber' : '')}">3. Update ↺</div>
          </div>
        </div>
      `;
      return bar + renderTraceTable(f.trace) + renderRamAndConsole(step);
    },
  };

  MODS.clang_nested = {
    title: 'ชุดจำลองลูปซ้อนลูป (Nested Loop) วาดตารางดาว *',
    desc: 'สังเกตว่าลูปนอก (i) เดิน 1 แถว ลูปใน (j) จะวนจนครบทุกคอลัมน์ก่อนขึ้นบรรทัดใหม่ด้วย printf("\\n")',
    scenarios: [
      {
        id: 'rect',
        label: '1. สี่เหลี่ยมดาว (R × C)',
        inputs: [
          { key: 'rows', label: 'แถว (R)', min: 2, max: 5, defaultVal: 3 },
          { key: 'cols', label: 'คอลัมน์ (C)', min: 2, max: 5, defaultVal: 4 },
        ],
        build(vals) {
          injectFlowStylesOnce();
          const R = clampInt(vals.rows, 2, 5, 3);
          const C = clampInt(vals.cols, 2, 5, 4);
          const lines = [
            `for (int i = 1; i <= ${R}; i++) {`,
            `    for (int j = 1; j <= ${C}; j++) {`,
            '        printf("*");',
            '    }',
            '    printf("\\n");',
            '}',
          ];
          const s = { vars: {}, consoleLines: [] };
          const grid = Array.from({ length: R }, () => Array(C).fill(0));
          const steps = [makeFlowStep(s, {
            lineIdx: -1, evalText: `เตรียมวาดสี่เหลี่ยม ${R} แถว × ${C} คอลัมน์ (รวม ${R * C} ดวง)`,
            explain: 'ลูปนอก i ควบคุมแถว · ลูปใน j ควบคุมคอลัมน์ในแถวนั้น',
            flow: { R, C, grid: grid.map(r => r.slice()), curR: -1, curC: -1, count: 0 },
          })];
          let count = 0;
          for (let i = 1; i <= R; i++) {
            if (!s.vars.i) declareVar(s, 'i', 'int', i);
            else updateVar(s, 'i', i);
            for (let j = 1; j <= C; j++) {
              if (!s.vars.j) declareVar(s, 'j', 'int', j);
              else updateVar(s, 'j', j);
              grid[i - 1][j - 1] = 1;
              count += 1;
              s.consoleLines = grid.map(row => row.map(v => (v ? '*' : '')).join('')).filter(Boolean);
              steps.push(makeFlowStep(s, {
                lineIdx: 2, readVars: ['i', 'j'],
                evalText: `แถว i=${i}, คอลัมน์ j=${j} → พิมพ์ '*' (ครั้งที่ ${count}/${R * C})`,
                explain: `ลูปนอกคงที่ที่ i=${i} ขณะที่ลูปใน j เดินไปช่องที่ ${j}`,
                flow: { R, C, grid: grid.map(r => r.slice()), curR: i - 1, curC: j - 1, count },
              }));
            }
            steps.push(makeFlowStep(s, {
              lineIdx: 4, readVars: ['i'],
              evalText: `จบลูปในแถวที่ ${i} → printf("\\n") ขึ้นบรรทัดใหม่`,
              explain: `ครบ ${C} คอลัมน์ในแถว ${i} แล้ว จึงขึ้นบรรทัดใหม่ก่อนเพิ่ม i`,
              flow: { R, C, grid: grid.map(r => r.slice()), curR: -1, curC: -1, count },
            }));
          }
          return { lines, steps };
        },
      },
      {
        id: 'tri',
        label: '2. สามเหลี่ยมดาว (j <= i)',
        inputs: [{ key: 'rows', label: 'สูง (R)', min: 2, max: 5, defaultVal: 4 }],
        build(vals) {
          injectFlowStylesOnce();
          const R = clampInt(vals.rows, 2, 5, 4);
          const total = (R * (R + 1)) / 2;
          const lines = [
            `for (int i = 1; i <= ${R}; i++) {`,
            '    for (int j = 1; j <= i; j++) {',
            '        printf("*");',
            '    }',
            '    printf("\\n");',
            '}',
          ];
          const s = { vars: {}, consoleLines: [] };
          const grid = Array.from({ length: R }, () => Array(R).fill(0));
          const steps = [makeFlowStep(s, {
            lineIdx: -1, evalText: `เตรียมวาดสามเหลี่ยมดาวสูง ${R} แถว (รวม ${total} ดวง)`,
            explain: 'สังเกตเงื่อนไขลูปในคือ j <= i ทำให้แถวที่ i มีดาว i ดวง',
            flow: { R, C: R, grid: grid.map(r => r.slice()), curR: -1, curC: -1, count: 0 },
          })];
          let count = 0;
          for (let i = 1; i <= R; i++) {
            if (!s.vars.i) declareVar(s, 'i', 'int', i);
            else updateVar(s, 'i', i);
            for (let j = 1; j <= i; j++) {
              if (!s.vars.j) declareVar(s, 'j', 'int', j);
              else updateVar(s, 'j', j);
              grid[i - 1][j - 1] = 1;
              count += 1;
              s.consoleLines = grid.map(row => row.map(v => (v ? '*' : '')).join('')).filter(Boolean);
              steps.push(makeFlowStep(s, {
                lineIdx: 2, readVars: ['i', 'j'],
                evalText: `แถว i=${i}, j=${j} (<= ${i}) → พิมพ์ '*' (${count}/${total})`,
                explain: `ในแถวที่ ${i} ลูปในจะพิมพ์ดาวทั้งหมด ${i} ดวง`,
                flow: { R, C: R, grid: grid.map(r => r.slice()), curR: i - 1, curC: j - 1, count },
              }));
            }
          }
          return { lines, steps };
        },
      },
    ],
    renderVisual(step) {
      const f = step.flow || {};
      const grid = f.grid || [];
      const R = f.R || 0;
      const C = f.C || 0;
      const tableHtml = `
        <div class="clab-flow-wrap">
          <div class="d-flex justify-content-between align-items-center w-100 px-1 mb-1">
            <span class="small fw-bold text-primary">ตารางผลลัพธ์ (${R}×${C})</span>
            <span class="badge bg-dark">จำนวน * ที่พิมพ์แล้ว: ${f.count || 0}</span>
          </div>
          <table class="clab-star-grid">
            <thead>
              <tr><th></th>${Array.from({ length: C }, (_, c) => `<th class="small text-center text-muted">j=${c + 1}</th>`).join('')}</tr>
            </thead>
            <tbody>
              ${grid.map((row, r) => `
                <tr>
                  <th class="small text-primary px-1">i=${r + 1}</th>
                  ${row.map((val, c) => {
                    const isCur = (r === f.curR && c === f.curC);
                    const cls = isCur ? 'is-current' : (val ? 'is-lit' : '');
                    return `<td class="clab-star-cell ${cls}">${val ? '*' : '&nbsp;'}</td>`;
                  }).join('')}
                </tr>
              `).join('')}
            </tbody>
          </table>
        </div>
      `;
      return tableHtml + renderRamAndConsole(step);
    },
  };
})();
