(function () {
  'use strict';

  function esc(str) {
    return String(str == null ? '' : str)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  function getCsrf() {
    if (typeof window.getCsrfTokenValue === 'function') return window.getCsrfTokenValue();
    const m = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/);
    if (m) return decodeURIComponent(m[1]);
    const inp = document.querySelector('input[name="csrfmiddlewaretoken"]');
    return inp ? inp.value : '';
  }

  function initInteractiveWorksheet(root) {
    const stateUrl = root.dataset.stateUrl;
    const submitUrl = root.dataset.submitUrl;
    if (!stateUrl || !submitUrl) return;

    const ctx = {
      data: null,
      alertHtml: '',
      focusedCellByQ: {},
    };

    function showSubmittedView(d) {
      const nextBtns = [];
      if (d.next_lesson_url) {
        nextBtns.push(`<a href="${esc(d.next_lesson_url)}" class="btn btn-sm btn-outline-primary fw-bold"><i class="bi bi-journal-code me-1"></i>ไปเรียนบทถัดไป${d.next_lesson_title ? ': ' + esc(d.next_lesson_title) : ''}</a>`);
      }
      if (d.next_activity_url) {
        nextBtns.push(`<a href="${esc(d.next_activity_url)}" class="btn btn-sm btn-success fw-bold px-3"><i class="bi bi-arrow-right-circle-fill me-1"></i>ทำกิจกรรมถัดไป (ปลดล็อกแล้ว!)</a>`);
      }
      root.innerHTML = `
        <div class="alert alert-success border-success-subtle mb-0">
          <div class="d-flex flex-wrap justify-content-between align-items-center gap-2 mb-2">
            <div class="fw-bold">
              <i class="bi bi-check-circle-fill me-1"></i>ส่งงานเรียบร้อยแล้ว (ตรวจคำตอบอัตโนมัติผ่านครบทุกข้อ 100%)
            </div>
            <div class="small text-muted">
              ${d.submitted_at ? 'ส่งเมื่อ ' + esc(d.submitted_at) + ' · ' : ''}ส่งทั้งหมด ${esc(d.attempt_count || 1)} ครั้ง
            </div>
          </div>
          ${ctx.alertHtml ? `<div class="mb-2">${ctx.alertHtml}</div>` : ''}
          <div class="bg-white border rounded p-2 small" style="white-space:pre-line;">${esc(d.submission_summary || '')}</div>
          ${nextBtns.length ? `<div class="d-flex flex-wrap gap-2 mt-3 pt-2 border-top border-success-subtle">${nextBtns.join('')}</div>` : ''}
        </div>
      `;
    }

    function renderSorting(ch) {
      const questions = ch.questions || [];
      let html = '';
      questions.forEach((q, qIdx) => {
        const dirBadge = q.direction === 'asc'
          ? '<span class="badge bg-primary">น้อยไปมาก</span>'
          : '<span class="badge bg-warning text-dark">มากไปน้อย</span>';
        html += `
          <div class="card border mb-3 ws-sort-q-card" data-qid="${esc(q.id)}">
            <div class="card-header bg-light d-flex flex-wrap justify-content-between align-items-center gap-2 py-2">
              <div class="fw-bold text-dark">${esc(q.label)} ${dirBadge}</div>
              <div class="small text-muted">จำนวน ${q.numbers.length} ตัว · ${q.rounds} รอบ (พิมพ์เลข หรือ คลิก/ลากเลขด้านล่างลงช่องได้)</div>
            </div>
            <div class="card-body p-2 p-md-3">
              <div class="mb-2">
                <div class="small fw-bold text-secondary mb-1">ชุดตัวเลขสุ่มเริ่มต้น (คลิกหรือลากใส่ช่องที่ต้องการ):</div>
                <div class="d-flex flex-wrap gap-2">
                  ${q.numbers.map((num, idx) => `
                    <button type="button" class="btn btn-sm btn-outline-primary fw-bold ws-num-chip"
                            draggable="true" data-qid="${esc(q.id)}" data-num="${esc(num)}"
                            title="คลิกหรือลากเลข ${esc(num)} ลงในช่อง">
                      <span class="badge bg-primary-subtle text-primary me-1">${idx + 1}</span>${esc(num)}
                    </button>
                  `).join('')}
                </div>
              </div>
              <div class="table-responsive">
                <table class="table table-sm table-bordered align-middle text-center mb-0">
                  <thead class="table-light small">
                    <tr>
                      <th style="width:76px;">รอบที่</th>
                      ${q.numbers.map((_, ci) => `<th>ช่อง ${ci + 1}</th>`).join('')}
                      <th style="width:66px;">ล้าง</th>
                    </tr>
                  </thead>
                  <tbody>
                    ${Array.from({ length: q.rounds }, (_, rIdx) => `
                      <tr>
                        <td class="fw-bold small bg-light">รอบ ${rIdx + 1}</td>
                        ${q.numbers.map((_, cIdx) => `
                          <td class="p-1">
                            <input type="number" step="1" class="form-control form-control-sm text-center fw-bold ws-sort-cell"
                                   data-qid="${esc(q.id)}" data-row="${rIdx}" data-col="${cIdx}"
                                   data-qidx="${qIdx}" placeholder="?">
                          </td>
                        `).join('')}
                        <td class="p-1">
                          <button type="button" class="btn btn-sm btn-outline-secondary py-0 px-2 ws-clear-row"
                                  data-qid="${esc(q.id)}" data-row="${rIdx}" title="ล้างตัวเลขในรอบ ${rIdx + 1}">
                            <i class="bi bi-eraser"></i>
                          </button>
                        </td>
                      </tr>
                    `).join('')}
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        `;
      });
      return html;
    }

    function renderLeapYear(ch) {
      const questions = ch.questions || [];
      const reasons = ch.reason_choices || [];
      let html = '<div class="row g-3">';
      questions.forEach(q => {
        const eraBadge = q.era === 'BE'
          ? '<span class="badge bg-info text-dark">ปี พ.ศ.</span>'
          : '<span class="badge bg-primary">ปี ค.ศ.</span>';
        html += `
          <div class="col-md-6">
            <div class="card border h-100 ws-leap-q-card" data-qid="${esc(q.id)}">
              <div class="card-header bg-light d-flex justify-content-between align-items-center py-2">
                <span class="fw-bold">ข้อที่ ${q.no}: ${eraBadge}</span>
                <span class="fs-5 fw-bold text-primary">${esc(q.era_label)} ${esc(q.display_year)}</span>
              </div>
              <div class="card-body p-3">
                <div class="fw-bold small mb-2">1. ปีนี้เป็นปีอธิกสุรทินหรือไม่?</div>
                <div class="d-flex flex-wrap gap-2 mb-3">
                  <label class="border rounded px-2 py-1 small fw-semibold flex-fill" style="cursor:pointer;">
                    <input class="form-check-input me-1 ws-leap-radio" type="radio" name="leap_${esc(ctx.data.activity_id)}_${esc(q.id)}" value="yes" data-qid="${esc(q.id)}">
                    เป็นปีอธิกสุรทิน (29 วัน)
                  </label>
                  <label class="border rounded px-2 py-1 small fw-semibold flex-fill" style="cursor:pointer;">
                    <input class="form-check-input me-1 ws-leap-radio" type="radio" name="leap_${esc(ctx.data.activity_id)}_${esc(q.id)}" value="no" data-qid="${esc(q.id)}">
                    ไม่เป็นปีอธิกสุรทิน (28 วัน)
                  </label>
                </div>
                <div class="fw-bold small mb-2">2. เลือกเหตุผลที่ถูกต้องตามเงื่อนไข:</div>
                <div class="d-flex flex-column gap-1">
                  ${reasons.map(rc => `
                    <label class="border rounded px-2 py-1 small" style="cursor:pointer;">
                      <input class="form-check-input me-1 ws-leap-reason" type="radio" name="reason_${esc(ctx.data.activity_id)}_${esc(q.id)}" value="${esc(rc.code)}" data-qid="${esc(q.id)}">
                      ${esc(rc.label)}
                    </label>
                  `).join('')}
                </div>
              </div>
            </div>
          </div>
        `;
      });
      html += '</div>';
      return html;
    }

    function renderArrayStrip(nums) {
      return `
        <div class="ws-array-strip mb-2">
          ${nums.map((n, i) => `
            <div class="ws-array-box">
              <div class="ws-array-val">${esc(n)}</div>
              <div class="ws-array-idx">[${i + 1}]</div>
            </div>
          `).join('')}
        </div>
      `;
    }

    function renderLinearSearch(ch) {
      const nums = ch.numbers || [];
      const questions = ch.questions || [];
      return `
        <div class="border rounded-3 p-3 bg-light mb-3">
          <div class="small fw-bold text-secondary mb-2">ชุดข้อมูลสุ่ม 12 ข้อมูล (นับ index 1 ถึง 12):</div>
          ${renderArrayStrip(nums)}
        </div>
        <div class="table-responsive">
          <table class="table table-sm table-bordered align-middle mb-0">
            <thead class="table-light small text-center">
              <tr>
                <th style="width:70px;">ข้อที่</th>
                <th style="width:120px;">ค่าเป้าหมาย</th>
                <th>ผลการค้นหา</th>
                <th style="width:155px;">ตำแหน่ง index (1-12)</th>
                <th style="width:170px;">จำนวนครั้งที่เปรียบเทียบ</th>
              </tr>
            </thead>
            <tbody>
              ${questions.map(q => `
                <tr class="ws-ls-row" data-qid="${esc(q.id)}">
                  <td class="text-center fw-bold">${q.no}</td>
                  <td class="text-center"><span class="badge bg-dark fs-6 px-3">${esc(q.target)}</span></td>
                  <td>
                    <select class="form-select form-select-sm fw-semibold ws-ls-status" data-qid="${esc(q.id)}">
                      <option value="">-- เลือกผล --</option>
                      <option value="found">พบข้อมูล</option>
                      <option value="not_found">ไม่พบข้อมูล</option>
                    </select>
                  </td>
                  <td>
                    <input type="number" min="1" max="${nums.length}" step="1" class="form-control form-control-sm text-center fw-bold ws-ls-idx"
                           data-qid="${esc(q.id)}" placeholder="1..${nums.length}">
                  </td>
                  <td>
                    <input type="number" min="1" max="${nums.length}" step="1" class="form-control form-control-sm text-center fw-bold ws-ls-comp"
                           data-qid="${esc(q.id)}" placeholder="1..${nums.length}">
                  </td>
                </tr>
              `).join('')}
            </tbody>
          </table>
        </div>
      `;
    }

    function renderBinarySearch(ch) {
      const questions = ch.questions || [];
      let html = `
        <div class="alert alert-info py-2 px-3 small mb-3">
          <i class="bi bi-calculator me-1"></i><b>การคิดตำแหน่งกลาง (mid):</b> ใช้สูตร <b>[ (L + R) / 2 ]</b> หากได้ผลหารลงท้ายด้วย .5 ให้<b>ปัดทศนิยมขึ้น</b>
        </div>
      `;
      questions.forEach(q => {
        const n = q.numbers.length;
        html += `
          <div class="card border mb-3 ws-bs-q-card" data-qid="${esc(q.id)}" data-rounds="${q.round_count}">
            <div class="card-header bg-light d-flex flex-wrap justify-content-between align-items-center gap-2 py-2">
              <span class="fw-bold">ข้อที่ ${q.no}: ค้นหาข้อมูลแบบทวิภาค (ตารางลำดับที่ 1 ถึง ${n})</span>
              <span class="badge bg-dark fs-6 px-3">ค่าเป้าหมาย: <span class="text-warning">${esc(q.target)}</span></span>
            </div>
            <div class="card-body p-3">
              ${renderArrayStrip(q.numbers)}
              <div class="table-responsive mb-3">
                <table class="table table-sm table-bordered align-middle text-center mb-0">
                  <thead class="table-light small">
                    <tr>
                      <th style="width:70px;">รอบที่</th>
                      <th style="width:90px;">left (L)</th>
                      <th style="width:90px;">right (R)</th>
                      <th style="width:90px;">mid</th>
                      <th style="width:125px;">ตารางลำดับที่ mid</th>
                      <th>การตัดสินใจในรอบนี้</th>
                    </tr>
                  </thead>
                  <tbody>
                    ${Array.from({ length: q.round_count }, (_, rIdx) => `
                      <tr class="ws-bs-round-row" data-qid="${esc(q.id)}" data-row="${rIdx}">
                        <td class="fw-bold small bg-light">รอบ ${rIdx + 1}</td>
                        <td class="p-1"><input type="number" min="1" max="${n}" step="1" class="form-control form-control-sm text-center fw-bold ws-bs-low" placeholder="?"></td>
                        <td class="p-1"><input type="number" min="1" max="${n}" step="1" class="form-control form-control-sm text-center fw-bold ws-bs-high" placeholder="?"></td>
                        <td class="p-1"><input type="number" min="1" max="${n}" step="1" class="form-control form-control-sm text-center fw-bold ws-bs-mid" placeholder="?"></td>
                        <td class="p-1"><input type="number" step="1" class="form-control form-control-sm text-center fw-bold ws-bs-mval" placeholder="?"></td>
                        <td class="p-1">
                          <select class="form-select form-select-sm fw-semibold ws-bs-action">
                            <option value="">-- เลือก --</option>
                            <option value="found">เป้าหมาย = ตารางลำดับที่ mid (พบข้อมูลแล้ว)</option>
                            <option value="left">เป้าหมาย &lt; ตารางลำดับที่ mid (ปรับ right = mid - 1)</option>
                            <option value="right">เป้าหมาย &gt; ตารางลำดับที่ mid (ปรับ left = mid + 1)</option>
                          </select>
                        </td>
                      </tr>
                    `).join('')}
                  </tbody>
                </table>
              </div>
              <div class="row g-2 align-items-end bg-light border rounded p-2">
                <div class="col-md-6">
                  <label class="form-label small fw-bold mb-1">สรุปผลการค้นหาข้อที่ ${q.no}</label>
                  <select class="form-select form-select-sm fw-semibold ws-bs-final-status" data-qid="${esc(q.id)}">
                    <option value="">-- เลือกผลสรุป --</option>
                    <option value="found">พบข้อมูลในชุดข้อมูล</option>
                    <option value="not_found">ไม่พบข้อมูล</option>
                  </select>
                </div>
                <div class="col-md-6">
                  <label class="form-label small fw-bold mb-1">ตารางลำดับที่พบข้อมูล (1-${n})</label>
                  <input type="number" min="1" max="${n}" step="1" class="form-control form-control-sm text-center fw-bold ws-bs-final-idx"
                         data-qid="${esc(q.id)}" placeholder="ระบุเมื่อพบข้อมูล">
                </div>
              </div>
            </div>
          </div>
        `;
      });
      return html;
    }

    function collectAndCheckCompleteness() {
      const ch = ctx.data.challenge;
      const t = ch.type;

      if (t === 'clang_multi' && window.ClangWorksheetEngine) {
        return window.ClangWorksheetEngine.collect(root, ch);
      }

      if (t === 'sorting_bubble' || t === 'sorting_selection' || t === 'sorting_insertion') {
        const answers = {};
        let filled = 0;
        let total = 0;
        (ch.questions || []).forEach(q => {
          const rows = [];
          for (let r = 0; r < q.rounds; r++) {
            const rowVals = [];
            for (let c = 0; c < q.numbers.length; c++) {
              total++;
              const inp = root.querySelector(`.ws-sort-cell[data-qid="${q.id}"][data-row="${r}"][data-col="${c}"]`);
              const raw = inp ? inp.value.trim() : '';
              if (raw !== '' && Number.isInteger(Number(raw))) {
                filled++;
                rowVals.push(Number(raw));
              } else {
                rowVals.push(null);
              }
            }
            rows.push(rowVals);
          }
          answers[q.id] = rows;
        });
        return { complete: filled === total && total > 0, label: `กรอกแล้ว ${filled} / ${total} ช่อง`, answers };
      }

      if (t === 'leap_year') {
        const answers = {};
        let done = 0;
        const total = (ch.questions || []).length;
        (ch.questions || []).forEach(q => {
          const r1 = root.querySelector(`.ws-leap-radio[data-qid="${q.id}"]:checked`);
          const r2 = root.querySelector(`.ws-leap-reason[data-qid="${q.id}"]:checked`);
          const isLeap = r1 ? r1.value : '';
          const reason = r2 ? r2.value : '';
          if (isLeap && reason) done++;
          answers[q.id] = { is_leap: isLeap, reason };
        });
        return { complete: done === total && total > 0, label: `เลือกครบแล้ว ${done} / ${total} ข้อ`, answers };
      }

      if (t === 'linear_search') {
        const answers = {};
        let done = 0;
        const total = (ch.questions || []).length;
        (ch.questions || []).forEach(q => {
          const stEl = root.querySelector(`.ws-ls-status[data-qid="${q.id}"]`);
          const idxEl = root.querySelector(`.ws-ls-idx[data-qid="${q.id}"]`);
          const compEl = root.querySelector(`.ws-ls-comp[data-qid="${q.id}"]`);
          const st = stEl ? stEl.value : '';
          const idxRaw = idxEl ? idxEl.value.trim() : '';
          const compRaw = compEl ? compEl.value.trim() : '';
          const compOk = compRaw !== '' && Number.isInteger(Number(compRaw));
          const idxOk = (st === 'not_found') || (st === 'found' && idxRaw !== '' && Number.isInteger(Number(idxRaw)));
          if (st && compOk && idxOk) done++;
          answers[q.id] = {
            status: st,
            found_idx: st === 'found' ? idxRaw : null,
            comparisons: compRaw,
          };
        });
        return { complete: done === total && total > 0, label: `ตอบครบแล้ว ${done} / ${total} ข้อ`, answers };
      }

      if (t === 'binary_search') {
        const answers = {};
        let filled = 0;
        let total = 0;
        (ch.questions || []).forEach(q => {
          const rounds = [];
          for (let r = 0; r < q.round_count; r++) {
            const row = root.querySelector(`.ws-bs-round-row[data-qid="${q.id}"][data-row="${r}"]`);
            const lo = row?.querySelector('.ws-bs-low')?.value.trim() || '';
            const hi = row?.querySelector('.ws-bs-high')?.value.trim() || '';
            const mi = row?.querySelector('.ws-bs-mid')?.value.trim() || '';
            const mv = row?.querySelector('.ws-bs-mval')?.value.trim() || '';
            const ac = row?.querySelector('.ws-bs-action')?.value || '';
            total += 5;
            [lo, hi, mi, mv].forEach(v => { if (v !== '' && Number.isInteger(Number(v))) filled++; });
            if (ac) filled++;
            rounds.push({ left: lo, right: hi, mid: mi, mid_val: mv, action: ac });
          }
          const st = root.querySelector(`.ws-bs-final-status[data-qid="${q.id}"]`)?.value || '';
          const fidx = root.querySelector(`.ws-bs-final-idx[data-qid="${q.id}"]`)?.value.trim() || '';
          total += 1;
          if (st) filled++;
          if (st === 'found') {
            total += 1;
            if (fidx !== '' && Number.isInteger(Number(fidx))) filled++;
          }
          answers[q.id] = {
            rounds,
            status: st,
            found_idx: st === 'found' ? fidx : null,
          };
        });
        return { complete: filled === total && total > 0, label: `กรอกครบ ${filled} / ${total} ช่อง`, answers };
      }

      return { complete: false, label: '', answers: {} };
    }

    function updateProgressAndButton() {
      const info = collectAndCheckCompleteness();
      const prog = root.querySelector('[data-role="ws-progress"]');
      const btn = root.querySelector('[data-role="ws-submit-btn"]');
      if (prog) {
        prog.textContent = info.label;
        prog.className = `badge ${info.complete ? 'bg-success' : 'bg-secondary'} fs-6 px-3 py-1`;
      }
      if (btn) btn.disabled = !info.complete;
    }

    function bindEvents() {
      const ch = ctx.data.challenge;
      const t = ch.type;

      if (t === 'clang_multi' && window.ClangWorksheetEngine) {
        window.ClangWorksheetEngine.bind(root, ch, updateProgressAndButton);
        const gateBtn = root.querySelector('[data-role="cws-check-video-gate"]');
        if (gateBtn) {
          gateBtn.addEventListener('click', () => {
            const gInfo = window.ClangWorksheetEngine.collectVideoGate(root, ch);
            if (!gInfo.complete) {
              ctx.alertHtml = '<div class="alert alert-warning py-2 px-3 small fw-bold mb-2">กรุณาตอบคำถามจากวิดีโอให้ครบทุกข้อก่อนกดปลดล็อกด่านฝึกพิมพ์</div>';
              renderActive();
              return;
            }
            gateBtn.disabled = true;
            gateBtn.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span>กำลังตรวจ...';
            fetch(submitUrl, {
              method: 'POST',
              credentials: 'same-origin',
              headers: { 'Content-Type': 'application/json', 'X-CSRFToken': getCsrf() },
              body: JSON.stringify({ stage: 'video_gate', answers: gInfo.answers }),
            })
              .then(r => r.json())
              .then(res => {
                if (res.stage_passed) {
                  ctx.alertHtml = `<div class="alert alert-success py-2 px-3 small fw-bold mb-2"><i class="bi bi-unlock-fill me-1"></i>${esc(res.message || 'ผ่านด่านคำถามวิดีโอแล้ว!')}</div>`;
                  if (res.challenge) ctx.data.challenge = res.challenge;
                  ctx.data.attempt_count = res.attempt_count;
                  renderActive();
                  return;
                }
                ctx.alertHtml = `<div class="alert alert-danger py-2 px-3 small fw-bold mb-2"><i class="bi bi-exclamation-triangle-fill me-1"></i>${esc(res.message || 'คำตอบยังไม่ถูกต้อง')}</div>`;
                if (res.reset && res.challenge) {
                  ctx.data.challenge = res.challenge;
                  ctx.data.attempt_count = res.attempt_count;
                  ctx.data.wrong_count = res.wrong_count;
                }
                renderActive();
              })
              .catch(() => {
                ctx.alertHtml = '<div class="alert alert-danger py-2 px-3 small mb-2">ไม่สามารถเชื่อมต่อเซิร์ฟเวอร์ได้</div>';
                renderActive();
              });
          });
        }
        root.querySelector('[data-role="ws-submit-btn"]')?.addEventListener('click', submitCurrent);
        updateProgressAndButton();
        return;
      }

      if (t === 'sorting_bubble' || t === 'sorting_selection' || t === 'sorting_insertion') {
        const allCells = Array.from(root.querySelectorAll('.ws-sort-cell'));
        allCells.forEach(inp => {
          inp.addEventListener('focus', () => {
            ctx.focusedCellByQ[inp.dataset.qid] = inp;
          });
          inp.addEventListener('input', updateProgressAndButton);
          inp.addEventListener('keydown', (e) => {
            if (e.key === 'Enter' || e.key === ' ') {
              e.preventDefault();
              const qCells = allCells.filter(c => c.dataset.qid === inp.dataset.qid);
              const idx = qCells.indexOf(inp);
              if (idx >= 0 && idx + 1 < qCells.length) qCells[idx + 1].focus();
            }
          });
          inp.addEventListener('dragover', (e) => {
            e.preventDefault();
            inp.classList.add('border-primary', 'bg-primary-subtle');
          });
          inp.addEventListener('dragleave', () => {
            inp.classList.remove('border-primary', 'bg-primary-subtle');
          });
          inp.addEventListener('drop', (e) => {
            e.preventDefault();
            inp.classList.remove('border-primary', 'bg-primary-subtle');
            const num = e.dataTransfer.getData('text/plain');
            if (num !== '') {
              inp.value = num;
              updateProgressAndButton();
            }
          });
        });

        root.querySelectorAll('.ws-num-chip').forEach(chip => {
          chip.addEventListener('dragstart', (e) => {
            e.dataTransfer.setData('text/plain', chip.dataset.num);
          });
          chip.addEventListener('click', () => {
            const qid = chip.dataset.qid;
            const qCells = allCells.filter(c => c.dataset.qid === qid);
            let target = ctx.focusedCellByQ[qid];
            if (!target || !document.body.contains(target)) {
              target = qCells.find(c => c.value.trim() === '') || qCells[0];
            }
            if (!target) return;
            target.value = chip.dataset.num;
            updateProgressAndButton();
            const pos = qCells.indexOf(target);
            const nextEmpty = qCells.slice(pos + 1).find(c => c.value.trim() === '') || qCells[pos + 1];
            if (nextEmpty) {
              nextEmpty.focus();
            }
          });
        });

        root.querySelectorAll('.ws-clear-row').forEach(btn => {
          btn.addEventListener('click', () => {
            const qid = btn.dataset.qid;
            const row = btn.dataset.row;
            root.querySelectorAll(`.ws-sort-cell[data-qid="${qid}"][data-row="${row}"]`).forEach(c => { c.value = ''; });
            updateProgressAndButton();
          });
        });
      }

      if (t === 'leap_year') {
        root.querySelectorAll('.ws-leap-radio, .ws-leap-reason').forEach(el => {
          el.addEventListener('change', updateProgressAndButton);
        });
      }

      if (t === 'linear_search') {
        root.querySelectorAll('.ws-ls-status').forEach(sel => {
          sel.addEventListener('change', () => {
            const qid = sel.dataset.qid;
            const idxEl = root.querySelector(`.ws-ls-idx[data-qid="${qid}"]`);
            if (idxEl) {
              if (sel.value === 'not_found') {
                idxEl.value = '';
                idxEl.disabled = true;
              } else {
                idxEl.disabled = false;
              }
            }
            updateProgressAndButton();
          });
        });
        root.querySelectorAll('.ws-ls-idx, .ws-ls-comp').forEach(el => {
          el.addEventListener('input', updateProgressAndButton);
        });
      }

      if (t === 'binary_search') {
        root.querySelectorAll('.ws-bs-final-status').forEach(sel => {
          sel.addEventListener('change', () => {
            const qid = sel.dataset.qid;
            const idxEl = root.querySelector(`.ws-bs-final-idx[data-qid="${qid}"]`);
            if (idxEl) {
              if (sel.value === 'not_found') {
                idxEl.value = '';
                idxEl.disabled = true;
              } else {
                idxEl.disabled = false;
              }
            }
            updateProgressAndButton();
          });
        });
        root.querySelectorAll('.ws-bs-low, .ws-bs-high, .ws-bs-mid, .ws-bs-mval, .ws-bs-final-idx').forEach(el => {
          el.addEventListener('input', updateProgressAndButton);
        });
        root.querySelectorAll('.ws-bs-action').forEach(el => {
          el.addEventListener('change', updateProgressAndButton);
        });
      }

      root.querySelector('[data-role="ws-submit-btn"]')?.addEventListener('click', submitCurrent);
      updateProgressAndButton();
    }

    function renderActive() {
      const d = ctx.data;
      if (d.submitted || d.is_passed) {
        showSubmittedView(d);
        return;
      }
      const ch = d.challenge || {};
      let bodyHtml = '';
      if (ch.type === 'clang_multi' && window.ClangWorksheetEngine) {
        bodyHtml = window.ClangWorksheetEngine.render(ch, d.activity_id);
      } else if (ch.type === 'sorting_bubble' || ch.type === 'sorting_selection' || ch.type === 'sorting_insertion') {
        bodyHtml = renderSorting(ch);
      } else if (ch.type === 'leap_year') {
        bodyHtml = renderLeapYear(ch);
      } else if (ch.type === 'linear_search') {
        bodyHtml = renderLinearSearch(ch);
      } else if (ch.type === 'binary_search') {
        bodyHtml = renderBinarySearch(ch);
      }

      const variantBadge = ch.variant_label
        ? `<span class="badge bg-info text-dark border border-info-subtle px-2 py-1"><i class="bi bi-layers-fill me-1"></i>${esc(ch.variant_label)}</span>`
        : '';

      root.innerHTML = `
        <div class="border rounded-3 p-3 bg-white">
          <div class="d-flex flex-wrap justify-content-between align-items-center gap-2 mb-2">
            <div class="d-flex flex-wrap align-items-center gap-1">
              ${variantBadge}
              <span class="badge bg-primary-subtle text-primary border border-primary-subtle px-2 py-1">
                <i class="bi bi-shuffle me-1"></i>โจทย์สุ่มเฉพาะตัวคุณ (สุ่มใหม่แล้ว ${esc(d.wrong_count || 0)} ครั้ง)
              </span>
            </div>
            <span class="badge bg-secondary fs-6 px-3 py-1" data-role="ws-progress">กำลังเตรียม...</span>
          </div>
          <div data-role="ws-alert-slot">${ctx.alertHtml}</div>
          ${bodyHtml}
          <div class="d-flex flex-wrap justify-content-between align-items-center gap-2 mt-3 pt-2 border-top">
            <span class="small text-muted">
              <i class="bi bi-shield-check me-1 text-primary"></i>ต้องตอบให้ครบทุกช่องและถูกต้อง 100% ระบบจึงจะบันทึกส่งงาน (หากผิดจะสุ่มโจทย์ใหม่ทันที)
            </span>
            <button type="button" class="btn btn-success fw-bold px-4" data-role="ws-submit-btn" disabled>
              <i class="bi bi-send-check-fill me-1"></i>ตรวจสอบและส่งงาน
            </button>
          </div>
        </div>
      `;
      bindEvents();
    }

    function submitCurrent() {
      const info = collectAndCheckCompleteness();
      if (!info.complete) return;
      const btn = root.querySelector('[data-role="ws-submit-btn"]');
      if (btn) {
        btn.disabled = true;
        btn.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span>กำลังตรวจคำตอบ...';
      }
      fetch(submitUrl, {
        method: 'POST',
        credentials: 'same-origin',
        headers: {
          'Content-Type': 'application/json',
          'X-CSRFToken': getCsrf(),
        },
        body: JSON.stringify({ answers: info.answers }),
      })
        .then(r => r.json())
        .then(res => {
          if (res.passed) {
            ctx.alertHtml = '';
            ctx.data.submitted = true;
            ctx.data.is_passed = true;
            ctx.data.attempt_count = res.attempt_count;
            ctx.data.wrong_count = res.wrong_count;
            ctx.data.submission_summary = res.submission_summary;
            ctx.data.submitted_at = res.submitted_at;
            ctx.data.next_activity_url = res.next_activity_url || '';
            ctx.data.next_activity_title = res.next_activity_title || '';
            ctx.data.next_lesson_url = res.next_lesson_url || '';
            ctx.data.next_lesson_title = res.next_lesson_title || '';
            showSubmittedView(ctx.data);
            return;
          }
          ctx.alertHtml = `
            <div class="alert alert-danger py-2 px-3 small fw-bold mb-3">
              <i class="bi bi-exclamation-triangle-fill me-1"></i>${esc(res.message || 'คำตอบยังไม่ถูกต้อง ระบบสุ่มโจทย์ใหม่แล้ว')}
            </div>
          `;
          if (res.reset && res.challenge) {
            ctx.data.challenge = res.challenge;
            ctx.data.attempt_count = res.attempt_count;
            ctx.data.wrong_count = res.wrong_count;
            ctx.focusedCellByQ = {};
          }
          renderActive();
          root.querySelector('[data-role="ws-alert-slot"]')?.scrollIntoView({ behavior: 'smooth', block: 'center' });
        })
        .catch(() => {
          ctx.alertHtml = '<div class="alert alert-danger py-2 px-3 small mb-3">ไม่สามารถเชื่อมต่อเซิร์ฟเวอร์ได้ กรุณาลองใหม่อีกครั้ง</div>';
          renderActive();
        });
    }

    root.innerHTML = '<div class="text-muted small py-2"><span class="spinner-border spinner-border-sm me-1"></span>กำลังโหลดใบงานสุ่มโจทย์...</div>';
    fetch(stateUrl, { credentials: 'same-origin' })
      .then(r => r.json())
      .then(d => {
        if (!d.ok) {
          root.innerHTML = `<div class="alert alert-warning small mb-0">${esc(d.error || 'ไม่สามารถโหลดใบงานได้')}</div>`;
          return;
        }
        ctx.data = d;
        renderActive();
      })
      .catch(() => {
        root.innerHTML = '<div class="alert alert-danger small mb-0">โหลดข้อมูลใบงานไม่สำเร็จ กรุณารีเฟรชหน้า</div>';
      });
  }

  document.addEventListener('DOMContentLoaded', () => {
    document.querySelectorAll('.interactive-ws-root').forEach(initInteractiveWorksheet);
  });
})();
