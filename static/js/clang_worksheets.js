(function () {
  'use strict';

  function esc(str) {
    return String(str == null ? '' : str)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  const PART_BADGE_MAP = {
    video_quiz: { label: 'คำถามจากวิดีโอ', cls: 'bg-danger', icon: 'bi-youtube' },
    typing_drill: { label: 'ฝึกพิมพ์ (ห้าม Copy)', cls: 'bg-dark', icon: 'bi-keyboard-fill' },
    classify: { label: 'จัดหมวดหมู่', cls: 'bg-primary', icon: 'bi-collection-fill' },
    order_steps: { label: 'เรียงลำดับ', cls: 'bg-info text-dark', icon: 'bi-list-ol' },
    fill_blank: { label: 'เติมคำสั่ง', cls: 'bg-warning text-dark', icon: 'bi-input-cursor-text' },
    fix_bug: { label: 'แก้ไขโค้ด (Bug Hunter)', cls: 'bg-danger-subtle text-danger-emphasis border border-danger-subtle', icon: 'bi-bug-fill' },
    var_trace: { label: 'ติดตามค่าตัวแปร', cls: 'bg-success', icon: 'bi-box-seam-fill' },
    trace_output: { label: 'ทายผลลัพธ์', cls: 'bg-secondary', icon: 'bi-terminal-fill' },
    grid_output: { label: 'วาดตารางผลลัพธ์', cls: 'bg-primary-subtle text-primary-emphasis border border-primary-subtle', icon: 'bi-grid-3x3-gap-fill' },
  };

  function renderHeader(part, idx) {
    const base = PART_BADGE_MAP[part.type] || { label: 'กิจกรรม', cls: 'bg-secondary', icon: 'bi-puzzle-fill' };
    const meta = {
      label: part.badge_label || base.label,
      cls: part.badge_cls || base.cls,
      icon: part.badge_icon || base.icon,
    };
    return `
      <div class="cws-part-header">
        <div class="fw-bold text-dark">
          <span class="badge bg-dark me-1">ส่วนที่ ${idx + 1}</span>
          ${esc(part.title || meta.label)}
        </div>
        <span class="badge ${meta.cls}"><i class="bi ${meta.icon} me-1"></i>${meta.label}</span>
      </div>
    `;
  }

  function renderPrompt(part) {
    if (!part.prompt) return '';
    return `<div class="small text-secondary mb-2">${esc(part.prompt)}</div>`;
  }

  function renderArrayStrip(part) {
    const av = part.array_visual;
    if (!av || !Array.isArray(av.numbers) || !av.numbers.length) return '';
    const hiIdx = Number(av.highlight_idx || 0);
    const hasTarget = av.target !== undefined && av.target !== null && av.target !== '';
    return `
      <div class="border rounded-3 bg-light p-2 mb-3">
        <div class="d-flex flex-wrap justify-content-between align-items-center gap-2 mb-2">
          <span class="small fw-bold text-primary"><i class="bi bi-table me-1"></i>${esc(av.label || 'ชุดข้อมูล (index เริ่มที่ 1)')}</span>
          ${hasTarget ? `<span class="badge bg-danger fs-6 px-3"><i class="bi bi-bullseye me-1"></i>เป้าหมาย: ${esc(av.target)}</span>` : ''}
        </div>
        <div class="table-responsive">
          <table class="table table-sm table-bordered text-center align-middle mb-0 bg-white">
            <thead class="table-primary small">
              <tr>
                <th class="text-nowrap px-2" style="width:86px;">ลำดับที่</th>
                ${av.numbers.map((_, i) => `<th class="${(i + 1) === hiIdx ? 'bg-warning text-dark fw-bold' : ''}">${i + 1}</th>`).join('')}
              </tr>
            </thead>
            <tbody>
              <tr>
                <th class="small bg-light text-secondary text-nowrap px-2">ค่าข้อมูล</th>
                ${av.numbers.map((v, i) => `<td class="fw-bold font-monospace ${(i + 1) === hiIdx ? 'bg-warning-subtle text-dark border-warning border-2' : ''}">${esc(v)}</td>`).join('')}
              </tr>
            </tbody>
          </table>
        </div>
        ${av.note ? `<div class="small text-muted mt-1"><i class="bi bi-info-circle me-1"></i>${esc(av.note)}</div>` : ''}
      </div>
    `;
  }

  function renderVideoQuiz(part, actId) {
    const qs = part.questions || [];
    const tip = part.tip_text
      ? `<div class="alert alert-info py-1 px-2 small mb-2"><i class="bi bi-info-circle-fill me-1"></i><b>คำแนะนำ:</b> ${esc(part.tip_text)}</div>`
      : `<div class="alert alert-warning py-1 px-2 small mb-2"><i class="bi bi-play-circle-fill me-1"></i><b>คำแนะนำ:</b> ตรวจสอบคำตอบจากเนื้อหาวิดีโอให้มั่นใจก่อนกดส่ง (หากตอบผิดแม้แต่ข้อเดียว ระบบจะสุ่มโจทย์ใหม่ทั้งหมด)</div>`;
    return tip + qs.map((q, qIdx) => `
      <div class="border rounded-3 p-2 mb-2 bg-light-subtle cws-vq-item" data-pid="${esc(part.id)}" data-qid="${esc(q.id)}">
        <div class="small fw-bold mb-2">${qIdx + 1}. ${esc(q.question)}</div>
        <div class="row g-1">
          ${(q.choices || []).map(ch => `
            <div class="col-md-6">
              <label class="d-flex align-items-start gap-2 border rounded bg-white px-2 py-1 small h-100" style="cursor:pointer;">
                <input type="radio" class="form-check-input mt-1 cws-vq-radio"
                       name="cws_vq_${esc(actId)}_${esc(part.id)}_${esc(q.id)}"
                       value="${esc(ch.id)}" data-pid="${esc(part.id)}" data-qid="${esc(q.id)}">
                <span>${esc(ch.text)}</span>
              </label>
            </div>
          `).join('')}
        </div>
      </div>
    `).join('');
  }

  function renderTypingDrill(part) {
    const targets = part.target_lines || [];
    const total = Number(part.repeat_count || 0);
    return `
      <div class="cws-typing-wrap" data-pid="${esc(part.id)}" data-repeat="${total}">
        <div class="d-flex flex-wrap justify-content-between align-items-center gap-2 mb-2">
          <div class="small fw-bold text-danger">
            <i class="bi bi-shield-lock-fill me-1"></i>ห้าม Copy / Paste — พิมพ์เองทีละตัวอักษรให้ตรงทุกอักษร (รวมช่องว่างและเครื่องหมาย)
          </div>
          <span class="badge bg-dark fs-6 px-3 cws-typing-counter" data-pid="${esc(part.id)}">0 / ${total}</span>
        </div>
        <div class="progress mb-2" style="height:8px;">
          <div class="progress-bar bg-success cws-typing-bar" data-pid="${esc(part.id)}" style="width:0%"></div>
        </div>
        <div class="small text-muted mb-1">ข้อความที่ต้องพิมพ์ในรอบนี้:</div>
        <div class="cws-typing-target mb-2" data-role="typing-target">${esc(targets[0] || '')}</div>
        <div class="cws-typing-preview mb-2" data-role="typing-preview"></div>
        <div class="input-group input-group-sm">
          <input type="text" class="form-control font-monospace fw-bold cws-typing-input"
                 data-pid="${esc(part.id)}" placeholder="พิมพ์ข้อความด้านบนให้ตรงเป๊ะ แล้วกด Enter (หรือครบอัตโนมัติ)..."
                 autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false">
          <button type="button" class="btn btn-primary fw-bold cws-typing-commit" data-pid="${esc(part.id)}">
            <i class="bi bi-check2 me-1"></i>นับรอบ
          </button>
        </div>
        <div class="small text-danger fw-bold mt-1 d-none" data-role="typing-warn"></div>
        <div class="small text-success fw-bold mt-1 d-none" data-role="typing-done">
          <i class="bi bi-check-circle-fill me-1"></i>ฝึกพิมพ์ครบ ${total}/${total} ครั้งเรียบร้อยแล้ว!
        </div>
      </div>
    `;
  }

  function renderClassify(part) {
    const cats = part.categories || [];
    const items = part.items || [];
    return `
      <div class="cws-classify-wrap" data-pid="${esc(part.id)}">
        <div class="mb-2 p-2 rounded border bg-light">
          <div class="small fw-bold text-secondary mb-1">คลิกการ์ดแล้วคลิกหมวดหมู่ (หรือลากการ์ดไปวาง):</div>
          <div class="d-flex flex-wrap gap-2 cws-classify-pool" data-pid="${esc(part.id)}" data-cat="">
            ${items.map(it => `
              <button type="button" class="cws-classify-item" draggable="true"
                      data-pid="${esc(part.id)}" data-iid="${esc(it.id)}">
                ${esc(it.text)}
              </button>
            `).join('')}
          </div>
        </div>
        <div class="row g-2">
          ${cats.map(cat => `
            <div class="col-md-${cats.length === 2 ? '6' : (cats.length === 3 ? '4' : '6')}">
              <div class="small fw-bold text-primary mb-1"><i class="bi bi-folder2-open me-1"></i>${esc(cat.label)}</div>
              <div class="cws-dropzone d-flex flex-wrap align-content-start gap-2"
                   data-pid="${esc(part.id)}" data-cat="${esc(cat.id)}"></div>
            </div>
          `).join('')}
        </div>
      </div>
    `;
  }

  function renderOrderSteps(part) {
    const items = part.items || [];
    const isCode = Boolean(part.is_code);
    return `
      <div class="cws-order-list" data-pid="${esc(part.id)}">
        ${items.map((it, idx) => `
          <div class="cws-order-item ${isCode ? 'bg-dark text-light border-secondary' : ''}" draggable="true" data-pid="${esc(part.id)}" data-iid="${esc(it.id)}">
            <div class="d-flex align-items-center gap-2 min-w-0">
              <span class="badge bg-primary cws-order-pos">${idx + 1}</span>
              <span class="small fw-semibold ${isCode ? 'font-monospace text-warning' : ''}">${esc(it.text)}</span>
            </div>
            <div class="d-flex gap-1 flex-shrink-0">
              <button type="button" class="btn btn-sm ${isCode ? 'btn-outline-light' : 'btn-outline-secondary'} py-0 px-2 cws-order-up" title="เลื่อนขึ้น">
                <i class="bi bi-arrow-up"></i>
              </button>
              <button type="button" class="btn btn-sm ${isCode ? 'btn-outline-light' : 'btn-outline-secondary'} py-0 px-2 cws-order-down" title="เลื่อนลง">
                <i class="bi bi-arrow-down"></i>
              </button>
            </div>
          </div>
        `).join('')}
      </div>
    `;
  }

  function renderFillBlank(part) {
    const blanksById = {};
    (part.blanks || []).forEach(b => { blanksById[b.id] = b; });
    const chips = part.word_bank || [];
    const lines = part.code_lines || [];
    const isProse = part.display_style === 'prose';

    const codeHtml = lines.map((line, lIdx) => {
      const rendered = esc(line).replace(/\{\{([a-zA-Z0-9_]+)\}\}/g, (_, bid) => {
        const b = blanksById[bid] || { id: bid, placeholder: '?' };
        if (Array.isArray(b.options) && b.options.length > 0) {
          return `<select class="form-select form-select-sm cws-blank-input" data-pid="${esc(part.id)}" data-bid="${esc(bid)}">
            <option value="">${esc(b.placeholder || '-- เลือก --')}</option>
            ${b.options.map(opt => {
              const val = (typeof opt === 'object') ? opt.value : opt;
              const lbl = (typeof opt === 'object') ? opt.label : opt;
              return `<option value="${esc(val)}">${esc(lbl)}</option>`;
            }).join('')}
          </select>`;
        }
        return `<input type="text" class="cws-blank-input" data-pid="${esc(part.id)}" data-bid="${esc(bid)}" placeholder="${esc(b.placeholder || '...')}" autocomplete="off" spellcheck="false">`;
      });
      if (isProse) {
        return `<div class="mb-2" style="line-height:2.1;">${rendered}</div>`;
      }
      return `<div class="cws-code-line"><span class="cws-line-no">${lIdx + 1}</span><span>${rendered}</span></div>`;
    }).join('');

    const bankHtml = chips.length ? `
      <div class="mb-2">
        <div class="small fw-bold text-secondary mb-1">ตัวช่วยคำสั่ง (คลิกเพื่อเติมลงช่องที่เลือก):</div>
        <div class="d-flex flex-wrap gap-1">
          ${chips.map(ch => `
            <button type="button" class="btn btn-sm btn-outline-primary cws-chip" data-pid="${esc(part.id)}" data-chip="${esc(ch)}">${esc(ch)}</button>
          `).join('')}
        </div>
      </div>
    ` : '';

    if (isProse) {
      return `${bankHtml}<div class="border rounded-3 p-3 bg-light" style="font-size:0.95rem;">${codeHtml}</div>`;
    }
    return `${bankHtml}<div class="cws-code-box">${codeHtml}</div>`;
  }

  function renderFixBug(part) {
    const lines = part.lines || [];
    const htmlLines = lines.map(ln => {
      if (ln.editable) {
        return `
          <div class="cws-code-line py-1">
            <span class="cws-line-no">${esc(ln.no)}</span>
            <div class="flex-grow-1 d-flex flex-wrap align-items-center gap-2">
              <input type="text" class="form-control form-control-sm cws-fix-input"
                     data-pid="${esc(part.id)}" data-lno="${esc(ln.no)}"
                     value="${esc(ln.code)}" autocomplete="off" spellcheck="false">
              ${ln.hint ? `<span class="badge bg-warning text-dark"><i class="bi bi-lightbulb-fill me-1"></i>${esc(ln.hint)}</span>` : ''}
            </div>
          </div>
        `;
      }
      return `<div class="cws-code-line"><span class="cws-line-no">${esc(ln.no)}</span><span>${esc(ln.code)}</span></div>`;
    }).join('');
    return `<div class="cws-code-box">${htmlLines}</div>`;
  }

  function renderCodeSnippet(lines) {
    if (!Array.isArray(lines) || !lines.length) return '';
    return `<div class="cws-code-box">${lines.map((ln, idx) => `<div class="cws-code-line"><span class="cws-line-no">${idx + 1}</span><span>${esc(ln)}</span></div>`).join('')}</div>`;
  }

  function renderVarTrace(part) {
    const vars = part.variables || [];
    const steps = part.steps || [];
    const hasCode = Array.isArray(part.code_lines) && part.code_lines.length > 0;
    const tableHtml = `
      <div class="table-responsive cws-var-box">
        <table class="table table-sm table-bordered align-middle text-center mb-0">
          <thead class="table-light small">
            <tr>
              <th style="min-width:130px;">ขั้นตอน / รายการ</th>
              ${vars.map(v => `<th class="font-monospace text-primary">${esc(v)}</th>`).join('')}
            </tr>
          </thead>
          <tbody>
            ${steps.map(st => `
              <tr>
                <td class="small fw-semibold text-start bg-light">${esc(st.line_label)}</td>
                ${vars.map(v => `
                  <td class="p-1">
                    <input type="text" class="form-control form-control-sm text-center fw-bold font-monospace cws-var-input"
                           data-pid="${esc(part.id)}" data-sid="${esc(st.id)}" data-var="${esc(v)}"
                           placeholder="?" autocomplete="off">
                  </td>
                `).join('')}
              </tr>
            `).join('')}
          </tbody>
        </table>
      </div>
    `;
    if (!hasCode) return tableHtml;
    return `
      <div class="row g-3 align-items-start">
        <div class="col-lg-6">${renderCodeSnippet(part.code_lines)}</div>
        <div class="col-lg-6">${tableHtml}</div>
      </div>
    `;
  }

  function renderTraceOutput(part) {
    const qs = part.questions || [];
    const hasCode = Array.isArray(part.code_lines) && part.code_lines.length > 0;
    const renderQuestionCtrl = (q, qIdx) => {
      const itype = q.input_type || 'text';
      let ctrl = '';
      if (itype === 'select') {
        ctrl = `<select class="form-select form-select-sm fw-semibold cws-to-input" data-pid="${esc(part.id)}" data-qid="${esc(q.id)}">
          <option value="">-- เลือกคำตอบ --</option>
          ${(q.options || []).map(opt => `<option value="${esc(opt.value)}">${esc(opt.label)}</option>`).join('')}
        </select>`;
      } else if (itype === 'number') {
        ctrl = `<input type="number" step="any" class="form-control form-control-sm fw-bold font-monospace cws-to-input"
                       data-pid="${esc(part.id)}" data-qid="${esc(q.id)}" placeholder="?">`;
      } else {
        ctrl = `<input type="text" class="form-control form-control-sm fw-bold font-monospace cws-to-input"
                       data-pid="${esc(part.id)}" data-qid="${esc(q.id)}" placeholder="พิมพ์คำตอบสั้นๆ..." autocomplete="off">`;
      }
      return { ctrl, label: `${qIdx + 1}. ${esc(q.label)}` };
    };
    if (!hasCode) {
      return `
        <div class="row g-2">
          ${qs.map((q, qIdx) => {
            const item = renderQuestionCtrl(q, qIdx);
            return `<div class="col-md-6">
              <div class="border rounded-3 bg-light-subtle p-2 h-100">
                <label class="form-label small fw-bold mb-1">${item.label}</label>
                ${item.ctrl}
              </div>
            </div>`;
          }).join('')}
        </div>
      `;
    }
    return `
      <div class="row g-3 align-items-start">
        <div class="col-lg-6">${renderCodeSnippet(part.code_lines)}</div>
        <div class="col-lg-6">
          ${qs.map((q, qIdx) => {
            const item = renderQuestionCtrl(q, qIdx);
            return `<div class="mb-2">
              <label class="form-label small fw-bold mb-1">${item.label}</label>
              ${item.ctrl}
            </div>`;
          }).join('')}
        </div>
      </div>
    `;
  }

  function renderGridOutput(part) {
    const rows = Number(part.rows || 0);
    const cols = Number(part.cols || 0);
    const sym = part.symbol || '*';
    const gridRows = Array.from({ length: rows }, (_, r) => `
      <tr>
        <th class="small text-muted px-2">${r + 1}</th>
        ${Array.from({ length: cols }, (_, c) => `
          <td class="p-0">
            <button type="button" class="cws-grid-cell" data-pid="${esc(part.id)}" data-r="${r}" data-c="${c}" data-on="0" data-sym="${esc(sym)}">&nbsp;</button>
          </td>
        `).join('')}
      </tr>
    `).join('');
    return `
      <div class="row g-3 align-items-start">
        <div class="col-lg-6">${renderCodeSnippet(part.code_lines)}</div>
        <div class="col-lg-6">
          <div class="d-flex justify-content-between align-items-center mb-2">
            <span class="small fw-bold text-secondary">คลิกช่องเพื่อเปิด/ปิด "${esc(sym)}" (${rows}×${cols})</span>
            <button type="button" class="btn btn-sm btn-outline-secondary py-0 px-2 cws-grid-clear" data-pid="${esc(part.id)}">
              <i class="bi bi-eraser me-1"></i>ล้างตาราง
            </button>
          </div>
          <div class="table-responsive">
            <table class="cws-grid-table" data-pid="${esc(part.id)}" data-rows="${rows}" data-cols="${cols}">
              <thead>
                <tr>
                  <th></th>
                  ${Array.from({ length: cols }, (_, c) => `<th class="small text-center text-muted">${c + 1}</th>`).join('')}
                </tr>
              </thead>
              <tbody>${gridRows}</tbody>
            </table>
          </div>
        </div>
      </div>
    `;
  }

  function hasVideoTypingGate(ch) {
    const types = new Set((ch && ch.parts ? ch.parts : []).map(p => p.type));
    return types.has('video_quiz') && types.has('typing_drill');
  }

  function render(ch, activityId) {
    const parts = ch.parts || [];
    if (ch.unimplemented || !parts.length) {
      return `<div class="alert alert-info mb-0">
        <i class="bi bi-tools me-1"></i>กิจกรรมสำหรับชุดนี้ (${esc(ch.variant_label || '')}) กำลังอยู่ระหว่างจัดเตรียมเนื้อหา กรุณาติดตามในระยะถัดไป
      </div>`;
    }
    const useGate = hasVideoTypingGate(ch);
    const gatePassed = Boolean(ch.video_gate_passed);

    return parts.map((part, idx) => {
      if (useGate && part.type === 'video_quiz' && gatePassed) {
        return `
          <div class="cws-part-card border-success" data-pid="${esc(part.id)}" data-ptype="${esc(part.type)}">
            ${renderHeader(part, idx)}
            <div class="p-3 py-2 bg-success-subtle text-success-emphasis small fw-bold">
              <i class="bi bi-check-circle-fill me-1"></i>ผ่านด่านคำถามจากวิดีโอแล้ว! สามารถฝึกพิมพ์ 20 ครั้งด้านล่างได้โดยไม่เสียรอบจากคำถามวิดีโอ
            </div>
          </div>
        `;
      }
      if (useGate && part.type === 'typing_drill' && !gatePassed) {
        return `
          <div class="cws-part-card border-warning" data-pid="${esc(part.id)}" data-ptype="${esc(part.type)}">
            ${renderHeader(part, idx)}
            <div class="p-3 bg-light text-secondary small">
              <i class="bi bi-lock-fill text-warning me-1"></i><b>ด่านที่ 2 (ล็อกอยู่ชั่วคราว):</b> ตอบคำถามจากวิดีโอด้านบนและกด <b>"ตรวจคำถามวิดีโอเพื่อปลดล็อกด่านฝึกพิมพ์"</b> ให้ผ่านก่อน จึงจะเริ่มฝึกพิมพ์ ${esc(part.repeat_count || 20)} ครั้งได้ (ป้องกันการเสียรอบพิมพ์หากตอบวิดีโอผิด!)
            </div>
          </div>
        `;
      }

      let body = '';
      switch (part.type) {
        case 'video_quiz':
          body = renderVideoQuiz(part, activityId);
          if (useGate && !gatePassed) {
            body += `
              <div class="d-flex justify-content-end mt-2 pt-2 border-top">
                <button type="button" class="btn btn-sm btn-primary fw-bold px-3" data-role="cws-check-video-gate">
                  <i class="bi bi-unlock-fill me-1"></i>ตรวจคำถามวิดีโอเพื่อปลดล็อกด่านฝึกพิมพ์
                </button>
              </div>
            `;
          }
          break;
        case 'typing_drill': body = renderTypingDrill(part); break;
        case 'classify': body = renderClassify(part); break;
        case 'order_steps': body = renderOrderSteps(part); break;
        case 'fill_blank': body = renderFillBlank(part); break;
        case 'fix_bug': body = renderFixBug(part); break;
        case 'var_trace': body = renderVarTrace(part); break;
        case 'trace_output': body = renderTraceOutput(part); break;
        case 'grid_output': body = renderGridOutput(part); break;
        default: body = `<div class="text-muted small">ไม่รองรับรูปแบบกิจกรรม: ${esc(part.type)}</div>`;
      }
      return `
        <div class="cws-part-card" data-pid="${esc(part.id)}" data-ptype="${esc(part.type)}">
          ${renderHeader(part, idx)}
          <div class="p-3">
            ${renderPrompt(part)}
            ${renderArrayStrip(part)}
            ${body}
          </div>
        </div>
      `;
    }).join('');
  }

  function bindTypingDrill(root, part, state, onChange) {
    const pid = part.id;
    const targets = part.target_lines || [];
    const total = Number(part.repeat_count || 0);
    state.typing[pid] = [];

    const wrap = root.querySelector(`.cws-typing-wrap[data-pid="${pid}"]`);
    if (!wrap) return;
    const inp = wrap.querySelector('.cws-typing-input');
    const targetEl = wrap.querySelector('[data-role="typing-target"]');
    const prevEl = wrap.querySelector('[data-role="typing-preview"]');
    const warnEl = wrap.querySelector('[data-role="typing-warn"]');
    const doneEl = wrap.querySelector('[data-role="typing-done"]');
    const counterEl = wrap.querySelector('.cws-typing-counter');
    const barEl = wrap.querySelector('.cws-typing-bar');
    const commitBtn = wrap.querySelector('.cws-typing-commit');

    let lastVal = '';
    function showWarn(msg) {
      if (!warnEl) return;
      warnEl.textContent = msg;
      warnEl.classList.remove('d-none');
    }
    function clearWarn() {
      if (warnEl) warnEl.classList.add('d-none');
    }
    function currentTarget() {
      const idx = state.typing[pid].length;
      if (idx >= total) return '';
      return String(targets[idx % targets.length] || '');
    }
    function updatePreview(val) {
      const tgt = currentTarget();
      if (!prevEl) return;
      if (!val) { prevEl.innerHTML = ''; return; }
      let html = '';
      for (let i = 0; i < val.length; i++) {
        const ok = (i < tgt.length && val[i] === tgt[i]);
        html += `<span class="${ok ? 'cws-char-ok' : 'cws-char-bad'}">${esc(val[i])}</span>`;
      }
      prevEl.innerHTML = html;
    }
    function updateProgressUI() {
      const done = state.typing[pid].length;
      if (counterEl) counterEl.textContent = `${done} / ${total}`;
      if (barEl) barEl.style.width = `${total ? Math.round((done / total) * 100) : 0}%`;
      if (done >= total) {
        if (targetEl) targetEl.textContent = '✓ พิมพ์ครบแล้ว';
        if (inp) { inp.value = ''; inp.disabled = true; }
        if (commitBtn) commitBtn.disabled = true;
        if (doneEl) doneEl.classList.remove('d-none');
        if (prevEl) prevEl.innerHTML = '';
        clearWarn();
      } else {
        if (targetEl) targetEl.textContent = currentTarget();
      }
    }
    function tryCommit() {
      if (state.typing[pid].length >= total) return;
      const val = (inp ? inp.value : '').trim();
      const tgt = currentTarget().trim();
      if (val === tgt && tgt !== '') {
        state.typing[pid].push(val);
        lastVal = '';
        if (inp) inp.value = '';
        if (prevEl) prevEl.innerHTML = '';
        clearWarn();
        updateProgressUI();
        onChange();
      } else {
        showWarn('ยังพิมพ์ไม่ตรงกับข้อความต้นแบบ กรุณาตรวจสอบตัวอักษร ช่องว่าง และเครื่องหมายทุกตัว');
      }
    }

    if (inp) {
      ['paste', 'drop', 'contextmenu'].forEach(evName => {
        inp.addEventListener(evName, (e) => {
          e.preventDefault();
          showWarn('ไม่อนุญาตให้วาง (Paste) หรือลากข้อความ กรุณาพิมพ์ด้วยตนเอง');
        });
      });
      inp.addEventListener('keydown', (e) => {
        if ((e.ctrlKey || e.metaKey) && ['v', 'V'].includes(e.key)) {
          e.preventDefault();
          showWarn('ไม่อนุญาตให้กด Ctrl+V กรุณาพิมพ์ด้วยตนเอง');
          return;
        }
        if (e.shiftKey && e.key === 'Insert') {
          e.preventDefault();
          showWarn('ไม่อนุญาตให้วางข้อความ กรุณาพิมพ์ด้วยตนเอง');
          return;
        }
        if (e.key === 'Enter') {
          e.preventDefault();
          tryCommit();
        }
      });
      inp.addEventListener('input', () => {
        const cur = inp.value;
        if (cur.length - lastVal.length > 2) {
          inp.value = lastVal;
          showWarn('ตรวจพบการวางข้อความทีเดียวหลายตัวอักษร กรุณาพิมพ์ทีละตัวด้วยตนเอง');
          return;
        }
        lastVal = cur;
        clearWarn();
        updatePreview(cur);
        const tgt = currentTarget().trim();
        if (cur === tgt && tgt !== '') {
          tryCommit();
        }
      });
    }
    if (commitBtn) commitBtn.addEventListener('click', tryCommit);
    updateProgressUI();
  }

  function bind(root, ch, onChange) {
    const state = { typing: {}, focusedBlankByPid: {}, selectedClassifyByPid: {} };
    root._cwsState = state;
    const parts = ch.parts || [];

    parts.forEach(part => {
      const pid = part.id;
      if (part.type === 'video_quiz') {
        root.querySelectorAll(`.cws-vq-radio[data-pid="${pid}"]`).forEach(r => r.addEventListener('change', onChange));
      }

      if (part.type === 'typing_drill') {
        bindTypingDrill(root, part, state, onChange);
      }

      if (part.type === 'classify') {
        const wrap = root.querySelector(`.cws-classify-wrap[data-pid="${pid}"]`);
        if (!wrap) return;
        let draggedItem = null;
        wrap.querySelectorAll('.cws-classify-item').forEach(item => {
          item.addEventListener('dragstart', (e) => {
            draggedItem = item;
            if (e.dataTransfer) e.dataTransfer.setData('text/plain', item.dataset.iid);
          });
          item.addEventListener('click', (e) => {
            e.stopPropagation();
            const curSel = state.selectedClassifyByPid[pid];
            if (curSel === item) {
              item.classList.remove('is-selected');
              state.selectedClassifyByPid[pid] = null;
            } else {
              if (curSel) curSel.classList.remove('is-selected');
              item.classList.add('is-selected');
              state.selectedClassifyByPid[pid] = item;
            }
          });
        });
        wrap.querySelectorAll('.cws-dropzone, .cws-classify-pool').forEach(zone => {
          zone.addEventListener('dragover', (e) => { e.preventDefault(); zone.classList.add('drag-over'); });
          zone.addEventListener('dragleave', () => zone.classList.remove('drag-over'));
          zone.addEventListener('drop', (e) => {
            e.preventDefault();
            zone.classList.remove('drag-over');
            if (draggedItem && draggedItem.dataset.pid === pid) {
              zone.appendChild(draggedItem);
              draggedItem.classList.remove('is-selected');
              state.selectedClassifyByPid[pid] = null;
              draggedItem = null;
              onChange();
            }
          });
          zone.addEventListener('click', () => {
            const sel = state.selectedClassifyByPid[pid];
            if (sel && sel.dataset.pid === pid) {
              zone.appendChild(sel);
              sel.classList.remove('is-selected');
              state.selectedClassifyByPid[pid] = null;
              onChange();
            }
          });
        });
      }

      if (part.type === 'order_steps') {
        const list = root.querySelector(`.cws-order-list[data-pid="${pid}"]`);
        if (!list) return;
        let dragEl = null;
        function refreshNums() {
          list.querySelectorAll('.cws-order-pos').forEach((b, i) => { b.textContent = String(i + 1); });
        }
        list.querySelectorAll('.cws-order-item').forEach(item => {
          item.addEventListener('dragstart', () => { dragEl = item; });
          item.addEventListener('dragover', (e) => { e.preventDefault(); item.classList.add('drag-over'); });
          item.addEventListener('dragleave', () => item.classList.remove('drag-over'));
          item.addEventListener('drop', (e) => {
            e.preventDefault();
            item.classList.remove('drag-over');
            if (dragEl && dragEl !== item && dragEl.parentElement === list) {
              const all = Array.from(list.children);
              if (all.indexOf(dragEl) < all.indexOf(item)) list.insertBefore(dragEl, item.nextSibling);
              else list.insertBefore(dragEl, item);
              refreshNums();
              onChange();
            }
          });
          item.querySelector('.cws-order-up')?.addEventListener('click', () => {
            if (item.previousElementSibling) {
              list.insertBefore(item, item.previousElementSibling);
              refreshNums();
              onChange();
            }
          });
          item.querySelector('.cws-order-down')?.addEventListener('click', () => {
            if (item.nextElementSibling) {
              list.insertBefore(item.nextElementSibling, item);
              refreshNums();
              onChange();
            }
          });
        });
      }

      if (part.type === 'fill_blank') {
        const blanks = Array.from(root.querySelectorAll(`.cws-blank-input[data-pid="${pid}"]`));
        blanks.forEach(bl => {
          bl.addEventListener('focus', () => { state.focusedBlankByPid[pid] = bl; });
          bl.addEventListener('input', onChange);
          bl.addEventListener('change', onChange);
        });
        root.querySelectorAll(`.cws-chip[data-pid="${pid}"]`).forEach(chip => {
          chip.addEventListener('click', () => {
            let target = state.focusedBlankByPid[pid];
            if (!target || !document.body.contains(target)) {
              target = blanks.find(b => !b.value.trim()) || blanks[0];
            }
            if (!target) return;
            target.value = chip.dataset.chip;
            target.dispatchEvent(new Event('change', { bubbles: true }));
            onChange();
            const pos = blanks.indexOf(target);
            const nextEmpty = blanks.slice(pos + 1).find(b => !b.value.trim()) || blanks[pos + 1];
            if (nextEmpty) nextEmpty.focus();
          });
        });
      }

      if (part.type === 'fix_bug') {
        root.querySelectorAll(`.cws-fix-input[data-pid="${pid}"]`).forEach(inp => inp.addEventListener('input', onChange));
      }

      if (part.type === 'var_trace') {
        root.querySelectorAll(`.cws-var-input[data-pid="${pid}"]`).forEach(inp => inp.addEventListener('input', onChange));
      }

      if (part.type === 'trace_output') {
        root.querySelectorAll(`.cws-to-input[data-pid="${pid}"]`).forEach(inp => {
          inp.addEventListener('input', onChange);
          inp.addEventListener('change', onChange);
        });
      }

      if (part.type === 'grid_output') {
        root.querySelectorAll(`.cws-grid-cell[data-pid="${pid}"]`).forEach(cell => {
          cell.addEventListener('click', () => {
            const nextOn = cell.dataset.on === '1' ? '0' : '1';
            cell.dataset.on = nextOn;
            cell.classList.toggle('is-on', nextOn === '1');
            cell.innerHTML = nextOn === '1' ? esc(cell.dataset.sym || '*') : '&nbsp;';
            onChange();
          });
        });
        root.querySelector(`.cws-grid-clear[data-pid="${pid}"]`)?.addEventListener('click', () => {
          root.querySelectorAll(`.cws-grid-cell[data-pid="${pid}"]`).forEach(cell => {
            cell.dataset.on = '0';
            cell.classList.remove('is-on');
            cell.innerHTML = '&nbsp;';
          });
          onChange();
        });
      }
    });
  }

  function collect(root, ch) {
    const parts = ch.parts || [];
    const state = root._cwsState || { typing: {} };
    const answers = {};
    let doneParts = 0;

    if (ch.unimplemented || !parts.length) {
      return { complete: false, label: 'กำลังจัดเตรียมกิจกรรม', answers: {} };
    }

    const useGate = hasVideoTypingGate(ch);
    const gatePassed = Boolean(ch.video_gate_passed);

    parts.forEach(part => {
      const pid = part.id;
      let partDone = false;

      if (part.type === 'video_quiz') {
        if (useGate && gatePassed) {
          partDone = true;
        } else {
          const qs = part.questions || [];
          const obj = {};
          let filled = 0;
          qs.forEach(q => {
            const el = root.querySelector(`.cws-vq-radio[data-pid="${pid}"][data-qid="${q.id}"]:checked`);
            if (el) { obj[q.id] = el.value; filled++; }
          });
          answers[pid] = obj;
          partDone = (qs.length > 0 && filled === qs.length);
        }
      } else if (part.type === 'typing_drill') {
        const total = Number(part.repeat_count || 0);
        const lines = (state.typing && state.typing[pid]) ? state.typing[pid].slice() : [];
        answers[pid] = { lines };
        partDone = (total > 0 && lines.length >= total);
      } else if (part.type === 'classify') {
        const items = part.items || [];
        const obj = {};
        let placed = 0;
        items.forEach(it => {
          const el = root.querySelector(`.cws-classify-item[data-pid="${pid}"][data-iid="${it.id}"]`);
          const cat = el && el.parentElement ? (el.parentElement.dataset.cat || '') : '';
          if (cat) { obj[it.id] = cat; placed++; }
        });
        answers[pid] = obj;
        partDone = (items.length > 0 && placed === items.length);
      } else if (part.type === 'order_steps') {
        const list = root.querySelector(`.cws-order-list[data-pid="${pid}"]`);
        const ids = list ? Array.from(list.querySelectorAll('.cws-order-item')).map(el => el.dataset.iid) : [];
        answers[pid] = ids;
        partDone = (ids.length === (part.items || []).length && ids.length > 0);
      } else if (part.type === 'fill_blank') {
        const blanks = part.blanks || [];
        const obj = {};
        let filled = 0;
        blanks.forEach(b => {
          const el = root.querySelector(`.cws-blank-input[data-pid="${pid}"][data-bid="${b.id}"]`);
          const v = el ? el.value.trim() : '';
          if (v !== '') { obj[b.id] = v; filled++; }
        });
        answers[pid] = obj;
        partDone = (blanks.length > 0 && filled === blanks.length);
      } else if (part.type === 'fix_bug') {
        const editables = (part.lines || []).filter(ln => ln.editable);
        const obj = {};
        let filled = 0;
        editables.forEach(ln => {
          const el = root.querySelector(`.cws-fix-input[data-pid="${pid}"][data-lno="${ln.no}"]`);
          const v = el ? el.value.trim() : '';
          if (v !== '') { obj[String(ln.no)] = v; filled++; }
        });
        answers[pid] = obj;
        partDone = (editables.length > 0 && filled === editables.length);
      } else if (part.type === 'var_trace') {
        const vars = part.variables || [];
        const steps = part.steps || [];
        const obj = {};
        let filled = 0;
        const total = vars.length * steps.length;
        steps.forEach(st => {
          const rowObj = {};
          vars.forEach(v => {
            const el = root.querySelector(`.cws-var-input[data-pid="${pid}"][data-sid="${st.id}"][data-var="${v}"]`);
            const val = el ? el.value.trim() : '';
            if (val !== '') filled++;
            rowObj[v] = val;
          });
          obj[st.id] = rowObj;
        });
        answers[pid] = obj;
        partDone = (total > 0 && filled === total);
      } else if (part.type === 'trace_output') {
        const qs = part.questions || [];
        const obj = {};
        let filled = 0;
        qs.forEach(q => {
          const el = root.querySelector(`.cws-to-input[data-pid="${pid}"][data-qid="${q.id}"]`);
          const val = el ? el.value.trim() : '';
          if (val !== '') filled++;
          obj[q.id] = val;
        });
        answers[pid] = obj;
        partDone = (qs.length > 0 && filled === qs.length);
      } else if (part.type === 'grid_output') {
        const rows = Number(part.rows || 0);
        const cols = Number(part.cols || 0);
        const mat = [];
        let anyOn = false;
        for (let r = 0; r < rows; r++) {
          const rowArr = [];
          for (let c = 0; c < cols; c++) {
            const cell = root.querySelector(`.cws-grid-cell[data-pid="${pid}"][data-r="${r}"][data-c="${c}"]`);
            const v = (cell && cell.dataset.on === '1') ? 1 : 0;
            if (v) anyOn = true;
            rowArr.push(v);
          }
          mat.push(rowArr);
        }
        answers[pid] = mat;
        partDone = (rows > 0 && cols > 0 && anyOn);
      }

      if (partDone) doneParts++;
    });

    return {
      complete: (doneParts === parts.length && parts.length > 0),
      label: `ทำครบ ${doneParts} / ${parts.length} ส่วน`,
      answers,
    };
  }

  function collectVideoGate(root, ch) {
    const answers = {};
    let totalQ = 0;
    let filledQ = 0;
    (ch.parts || []).forEach(part => {
      if (part.type !== 'video_quiz') return;
      const pid = part.id;
      const qs = part.questions || [];
      const obj = {};
      qs.forEach(q => {
        totalQ++;
        const el = root.querySelector(`.cws-vq-radio[data-pid="${pid}"][data-qid="${q.id}"]:checked`);
        if (el) { obj[q.id] = el.value; filledQ++; }
      });
      answers[pid] = obj;
    });
    return { complete: totalQ > 0 && filledQ === totalQ, answers };
  }

  window.ClangWorksheetEngine = { render, bind, collect, collectVideoGate, hasVideoTypingGate };
})();
