(function () {
  'use strict';

  // หมายเหตุ: ภายในโค้ดเก็บอาเรย์แบบ 0-based แต่ "แสดงผลและคำอธิบาย" ใช้ index เริ่มต้นที่ 1 (A[1] .. A[n])
  const ALGO_INFO = {
    linear_search: {
      title: 'การค้นหาข้อมูลแบบเรียงลำดับ',
      desc: 'ตรวจสอบข้อมูลทีละตำแหน่งจากซ้ายไปขวา ตั้งแต่ index 1 ไปเรื่อยๆ จนกว่าจะพบค่าเป้าหมายหรือตรวจสอบครบทุกตำแหน่ง',
      kind: 'search',
    },
    binary_search: {
      title: 'การค้นหาข้อมูลแบบเรียงทวิภาค',
      desc: 'หากชุดข้อมูลเริ่มต้นยังไม่เรียงลำดับจะเรียงจากน้อยไปมากก่อน จากนั้นเริ่ม left (L) = 1, right (R) = n คิดค่ากลาง [ (L+R)/2 ] (เลือกปัดทศนิยมขึ้นหรือปัดทศนิยมลง) แล้วตัดครึ่งทีละรอบ',
      kind: 'search',
    },
    leap_year: {
      title: 'ปีอธิกสุรทิน',
      desc: 'ตรวจสอบปี ค.ศ. (หากเป็น พ.ศ. ให้ลบ 543 ก่อน) ด้วยเงื่อนไขหาร 4, 100 และ 400 เพื่อสรุปว่ากุมภาพันธ์มี 29 หรือ 28 วัน',
      kind: 'leap',
    },
    bubble_sort: {
      title: 'การเรียงลำดับแบบฟอง',
      desc: 'เปรียบเทียบข้อมูลคู่ที่อยู่ติดกัน A[j] กับ A[j+1] ตั้งแต่ j = 1 ถึง n-1 หากลำดับไม่ถูกต้องให้สลับที่กัน ทำซ้ำจนครบ N รอบ (แม้ข้อมูลจะเรียงแล้วก็ยังต้องเปรียบเทียบต่อจนครบ N รอบ)',
      kind: 'sort',
    },
    selection_sort: {
      title: 'การเรียงลำดับแบบเลือก',
      desc: 'รอบที่ i หาค่าที่น้อยที่สุด (เรียงน้อยไปมาก) หรือมากที่สุด (เรียงมากไปน้อย) ในช่วง A[i..n] แล้วนำมาสลับกับ A[i] — รอบที่ 1 สลับกับตัวลำดับที่ 1 ทำจนครบ N รอบ',
      kind: 'sort',
    },
    insertion_sort: {
      title: 'การเรียงลำดับแบบแทรก',
      desc: 'ถือว่า A[1] เรียงแล้ว หยิบค่า key = A[i] (i = 2..n) ขึ้นมา เลื่อนข้อมูลด้านซ้ายที่ผิดลำดับไปทางขวาทีละช่อง แล้วแทรก key ลงตำแหน่งที่ถูกต้อง',
      kind: 'sort',
    },
  };

  function esc(str) {
    return String(str == null ? '' : str)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  function parseNumberArray(raw, sortAsc) {
    const parts = String(raw || '')
      .split(/[\s,]+/)
      .map(s => s.trim())
      .filter(Boolean);
    const nums = [];
    for (const p of parts) {
      const n = Number(p);
      if (Number.isFinite(n)) nums.push(Math.round(n * 100) / 100);
    }
    const clean = nums.slice(0, 10);
    if (clean.length < 3) return null;
    if (sortAsc) return clean.slice().sort((a, b) => a - b);
    return clean;
  }

  function randomInt(min, max) {
    return Math.floor(Math.random() * (max - min + 1)) + min;
  }

  function generateRandomArray(count, sortedAsc) {
    const set = new Set();
    while (set.size < count) {
      set.add(randomInt(3, 89));
    }
    const arr = Array.from(set);
    if (sortedAsc) arr.sort((a, b) => a - b);
    return arr;
  }

  function addPtr(pointers, idx0, lbl) {
    if (idx0 < 0) return;
    if (!pointers[idx0]) pointers[idx0] = [];
    pointers[idx0].push(lbl);
  }

  function dirText(asc) {
    return asc ? 'น้อยไปมาก' : 'มากไปน้อย';
  }

  // ---------- Step Builders ----------

  function buildLinearSearchSteps(arr, target) {
    const n = arr.length;
    const steps = [{
      arr: arr.slice(),
      target,
      activeIdx: -1,
      foundIdx: -1,
      checkedSet: [],
      title: 'เริ่มต้นชุดข้อมูล',
      explain: `เตรียมค้นหาค่าเป้าหมาย ${target} ในอาเรย์ A[1..${n}] จำนวน ${n} ช่อง โดยเริ่มตรวจจาก index 1 (ตัวแรก) ไปทางขวาทีละช่อง`,
      practice: null,
    }];
    const checked = [];
    for (let i0 = 0; i0 < n; i0++) {
      const i = i0 + 1;
      const val = arr[i0];
      const isHit = (val === target);
      const isLast = (i === n);
      checked.push(i0);
      const resultChoice = isHit ? 'found' : (isLast ? 'not_found' : 'next');
      let exp = `ครั้งที่ ${i}: ตรวจ index ${i} ได้ค่า A[${i}] = ${val} เปรียบเทียบกับ ${target} → `;
      if (isHit) {
        exp += `เท่ากัน! พบข้อมูลที่ index ${i} (เปรียบเทียบไปทั้งหมด ${i} ครั้ง)`;
      } else if (isLast) {
        exp += `ไม่เท่ากัน และตรวจครบทั้ง ${n} ช่องแล้ว → ไม่พบข้อมูล ${target} (เปรียบเทียบ ${n} ครั้ง)`;
      } else {
        exp += `ไม่เท่ากัน → เลื่อนไปตรวจ index ${i + 1}`;
      }
      steps.push({
        arr: arr.slice(),
        target,
        activeIdx: i0,
        foundIdx: isHit ? i0 : -1,
        checkedSet: checked.slice(),
        pointers: { [i0]: ['i'] },
        title: `ตรวจ index ${i}`,
        explain: exp,
        practice: {
          prompt: `กำลังตรวจสอบตำแหน่ง index ${i} กรุณาระบุค่า A[${i}] และผลลัพธ์จากการเปรียบเทียบกับค่าเป้าหมาย ${target}`,
          fields: [
            { name: 'val', label: `ค่า A[${i}]`, type: 'number', placeholder: '?' },
            {
              name: 'decision',
              label: 'ผลการเปรียบเทียบ',
              type: 'select',
              options: [
                ['found', `เท่ากับ ${target} — พบข้อมูลแล้ว`],
                ['next', `ไม่เท่ากับ ${target} — เลื่อนตรวจช่องถัดไป`],
                ['not_found', `ไม่เท่ากับ ${target} และเป็นช่องสุดท้าย — ไม่พบข้อมูล`],
              ],
            },
          ],
          validate(ans) {
            const v = Number(ans.val);
            if (!Number.isFinite(v) || v !== val) {
              return { ok: false, msg: `ค่า A[${i}] ยังไม่ถูกต้อง กรุณาดูตัวเลขในช่อง index ${i}` };
            }
            if (ans.decision !== resultChoice) {
              return { ok: false, msg: `ผลการเปรียบเทียบยังไม่ถูกต้อง (เปรียบเทียบ ${val} กับ ${target})` };
            }
            return { ok: true, msg: `ถูกต้อง! ${exp}` };
          },
        },
      });
      if (isHit) break;
    }
    return steps;
  }

  function buildBinarySearchSteps(arr, target, midRound) {
    const mode = (midRound === 'floor') ? 'floor' : 'ceil';
    const roundLabel = (mode === 'floor') ? 'ปัดทศนิยมลง' : 'ปัดทศนิยมขึ้น';
    const raw = arr.slice();
    const sorted = arr.slice().sort((a, b) => a - b);
    const n = sorted.length;
    const isAlreadySorted = raw.every((v, idx) => v === sorted[idx]);
    const steps = [];

    if (!isAlreadySorted) {
      steps.push({
        arr: raw,
        target,
        isUnsortedIntro: true,
        mid: -1,
        foundIdx: -1,
        pointers: {},
        title: 'ขั้นเตรียมข้อมูล: ชุดข้อมูลยังไม่เรียงลำดับ',
        explain: `ข้อมูลเริ่มต้น [${raw.join(', ')}] ยังไม่เรียงลำดับ\nเนื่องจากทวิภาคต้องค้นหาบนข้อมูลที่เรียงลำดับแล้ว ขั้นต่อไปจะนำมาเรียงจากน้อยไปมากก่อน`,
        practice: null,
      });
    }

    steps.push({
      arr: sorted.slice(),
      target,
      left: 1,
      right: n,
      mid: -1,
      foundIdx: -1,
      pointers: { 0: ['left (L)'], [n - 1]: ['right (R)'] },
      title: isAlreadySorted ? 'เริ่มต้นขอบเขตค้นหา' : 'ขั้นที่ 1: เรียงลำดับและกำหนดขอบเขตเริ่มต้น',
      explain: `ข้อมูลเรียงจากน้อยไปมากแล้ว: [${sorted.join(', ')}]\nกำหนดขอบเขตเริ่มต้น left (L) = 1 (ตารางลำดับที่ 1) และ right (R) = ${n} (ตารางลำดับที่ ${n}) เพื่อค้นหาเป้าหมาย (${target})`,
      practice: null,
    });

    let left = 1;
    let right = n;
    let round = 1;
    while (left <= right) {
      const rawMid = (left + right) / 2;
      const hasHalf = !Number.isInteger(rawMid);
      const mid = (mode === 'floor') ? Math.floor(rawMid) : Math.ceil(rawMid);
      const midVal = sorted[mid - 1];
      const pointers = {};
      addPtr(pointers, left - 1, 'left');
      addPtr(pointers, mid - 1, 'mid');
      addPtr(pointers, right - 1, 'right');

      const midFormula = hasHalf
        ? `[ (L+R)/2 ] = [ (${left}+${right})/2 ] = ${rawMid} ${roundLabel} = ${mid}`
        : `[ (L+R)/2 ] = [ (${left}+${right})/2 ] = ${mid}`;

      const curLeft = left;
      const curRight = right;

      // ขั้นคิดค่า mid
      steps.push({
        arr: sorted.slice(),
        target,
        left: curLeft,
        right: curRight,
        mid,
        foundIdx: -1,
        pointers,
        title: `รอบที่ ${round} — ขั้นที่ 1: คำนวณหาค่า mid`,
        explain: `รอบที่ ${round}: left (L) = ${curLeft}, right (R) = ${curRight}\n${midFormula}\nได้ตำแหน่งกึ่งกลางคือ ตารางลำดับที่ ${mid} (มีค่าเท่ากับ ${midVal})`,
        practice: null,
      });

      let nextBranch = 'found';
      let nextBoundary = mid;
      let cmpExp = `${midFormula}\n`;
      if (midVal === target) {
        nextBranch = 'found';
        cmpExp += `เป้าหมาย (${target}) = ตารางลำดับที่ ${mid} (${midVal}) → ใช่! พบข้อมูลที่ตารางลำดับที่ ${mid} (ใช้ทั้งหมด ${round} รอบ)`;
      } else if (target < midVal) {
        nextBranch = 'left';
        nextBoundary = mid - 1;
        cmpExp += `เป้าหมาย (${target}) = ตารางลำดับที่ ${mid} (${midVal}) → ไม่ใช่\nเป้าหมาย (${target}) < ตารางลำดับที่ ${mid} (${midVal}) → right = ตารางลำดับที่ ${mid} - 1 = ${nextBoundary}`;
      } else {
        nextBranch = 'right';
        nextBoundary = mid + 1;
        cmpExp += `เป้าหมาย (${target}) = ตารางลำดับที่ ${mid} (${midVal}) → ไม่ใช่\nเป้าหมาย (${target}) > ตารางลำดับที่ ${mid} (${midVal}) → left = ตารางลำดับที่ ${mid} + 1 = ${nextBoundary}`;
      }

      // ขั้นเปรียบเทียบและปรับขอบเขต
      steps.push({
        arr: sorted.slice(),
        target,
        left: curLeft,
        right: curRight,
        mid,
        foundIdx: midVal === target ? mid - 1 : -1,
        pointers,
        title: `รอบที่ ${round} — ขั้นที่ 2: เปรียบเทียบกับเป้าหมาย (${target})`,
        explain: cmpExp,
        practice: {
          prompt: `รอบที่ ${round}: ขอบเขตปัจจุบัน left (L) = ${curLeft}, right (R) = ${curRight} (เป้าหมาย ${target}) จงคำนวณค่า mid (${roundLabel}), ค่าในตารางลำดับที่ mid และเลือกการปรับขอบเขต`,
          fields: [
            { name: 'mid', label: `[ (L+R)/2 ] = [ (${curLeft}+${curRight})/2 ] (${roundLabel})`, type: 'number', placeholder: '?' },
            { name: 'midVal', label: 'ค่าในตารางลำดับที่ mid', type: 'number', placeholder: '?' },
            {
              name: 'branch',
              label: 'เปรียบเทียบเป้าหมายกับตารางลำดับที่ mid',
              type: 'select',
              options: [
                ['found', `เท่ากับ ${target} — ใช่! พบข้อมูลแล้ว`],
                ['left', `เป้าหมาย (${target}) < ตารางลำดับที่ mid — ปรับ right = mid - 1`],
                ['right', `เป้าหมาย (${target}) > ตารางลำดับที่ mid — ปรับ left = mid + 1`],
              ],
            },
            { name: 'newBound', label: 'ค่าขอบเขตใหม่ (right ใหม่ หรือ left ใหม่; ถ้าพบใส่ค่า mid)', type: 'number', placeholder: '?' },
          ],
          validate(ans) {
            if (Number(ans.mid) !== mid) {
              return { ok: false, msg: `คำนวณ mid ผิด: ${midFormula}` };
            }
            if (Number(ans.midVal) !== midVal) {
              return { ok: false, msg: `ค่าในตารางลำดับที่ ${mid} ยังไม่ถูกต้อง` };
            }
            if (ans.branch !== nextBranch) {
              return { ok: false, msg: `ผลการเปรียบเทียบยังไม่ถูกต้อง (เปรียบเทียบ ${target} กับตารางลำดับที่ ${mid} (${midVal}))` };
            }
            if (Number(ans.newBound) !== nextBoundary) {
              return { ok: false, msg: `ค่าขอบเขตใหม่ยังไม่ถูกต้อง (ถ้าไปซ้าย right = ${mid} - 1, ถ้าไปขวา left = ${mid} + 1, ถ้าพบใส่ ${mid})` };
            }
            return { ok: true, msg: `ถูกต้อง! ${cmpExp}` };
          },
        },
      });

      if (midVal === target) break;
      if (target < midVal) right = mid - 1;
      else left = mid + 1;
      round++;
    }

    if (left > right) {
      steps.push({
        arr: sorted.slice(),
        target,
        left,
        right,
        mid: -1,
        foundIdx: -1,
        notFound: true,
        pointers: {},
        title: 'สิ้นสุด: ไม่พบข้อมูล',
        explain: `เนื่องจาก left (${left}) > right (${right}) ไม่เหลือช่วงให้ค้นหาแล้ว จึงสรุปว่าไม่พบเป้าหมาย (${target}) ในชุดข้อมูลนี้`,
        practice: {
          prompt: `ขณะนี้ขอบเขต left = ${left} และ right = ${right} (left > right) จงสรุปผลการค้นหา`,
          fields: [
            {
              name: 'summary',
              label: 'สรุปผล',
              type: 'select',
              options: [
                ['not_found', 'ไม่พบข้อมูลเนื่องจาก left > right'],
                ['found', 'พบข้อมูลในตาราง'],
              ],
            },
          ],
          validate(ans) {
            if (ans.summary !== 'not_found') {
              return { ok: false, msg: 'เมื่อ left > right แปลว่าไม่มีช่วงเหลือให้ค้นหาแล้ว' };
            }
            return { ok: true, msg: `ถูกต้อง! สรุปผลว่าไม่พบเป้าหมาย (${target})` };
          },
        },
      });
    }
    return steps;
  }

  function buildLeapYearSteps(inputYear, era) {
    const isBE = (era === 'BE');
    const ceYear = isBE ? (inputYear - 543) : inputYear;
    const mod4 = ((ceYear % 4) + 4) % 4;
    const mod100 = ((ceYear % 100) + 100) % 100;
    const mod400 = ((ceYear % 400) + 400) % 400;

    const steps = [{
      inputYear,
      era,
      ceYear,
      stage: 'init',
      activeNodes: ['start'],
      passedNodes: [],
      result: null,
      title: 'เริ่มต้นตรวจสอบปี',
      explain: `เตรียมตรวจสอบปี ${isBE ? 'พ.ศ.' : 'ค.ศ.'} ${inputYear}`,
      practice: null,
    }];

    const passed = ['start'];
    if (isBE) {
      steps.push({
        inputYear,
        era,
        ceYear,
        stage: 'convert',
        activeNodes: ['convert'],
        passedNodes: passed.slice(),
        result: null,
        title: 'แปลง พ.ศ. เป็น ค.ศ.',
        explain: `แปลง พ.ศ. ${inputYear} เป็น ค.ศ. = ${inputYear} - 543 = ค.ศ. ${ceYear}`,
        practice: {
          prompt: `ขั้นที่ 1: แปลงปี พ.ศ. ${inputYear} เป็นปี ค.ศ. (นำ พ.ศ. - 543)`,
          fields: [
            { name: 'ce', label: `ค.ศ. = ${inputYear} - 543`, type: 'number', placeholder: '?' },
          ],
          validate(ans) {
            if (Number(ans.ce) !== ceYear) {
              return { ok: false, msg: `ยังคำนวณไม่ถูก: ${inputYear} - 543 ไม่เท่ากับ ${ans.ce || '?'}` };
            }
            return { ok: true, msg: `ถูกต้อง! พ.ศ. ${inputYear} ตรงกับ ค.ศ. ${ceYear}` };
          },
        },
      });
      passed.push('convert');
    }

    // Step mod 4
    const div4Ok = (mod4 === 0);
    steps.push({
      inputYear,
      era,
      ceYear,
      stage: 'mod4',
      mod4,
      activeNodes: ['mod4'],
      passedNodes: passed.slice(),
      result: div4Ok ? null : 'normal',
      title: 'ตรวจสอบหารด้วย 4',
      explain: `${ceYear} ÷ 4 ได้เศษ ${mod4} → ${div4Ok ? 'หารด้วย 4 ลงตัว! ต้องตรวจเงื่อนไขหาร 100 ต่อ' : 'หารด้วย 4 ไม่ลงตัว → สรุปเป็นปีปกติ (กุมภาพันธ์มี 28 วัน)'}`,
      practice: {
        prompt: `คำนวณเศษจากการหารปี ค.ศ. ${ceYear} ด้วย 4 แล้วเลือกขั้นตอนถัดไป`,
        fields: [
          { name: 'rem4', label: `เศษของ ${ceYear} ÷ 4`, type: 'number', placeholder: '?' },
          {
            name: 'next4',
            label: 'การตัดสินใจ',
            type: 'select',
            options: [
              ['not_div', 'หารไม่ลงตัว (เศษ > 0) — สรุปเป็นปีปกติ 28 วัน'],
              ['check_100', 'หารลงตัว (เศษ = 0) — ตรวจสอบหารด้วย 100 ต่อ'],
            ],
          },
        ],
        validate(ans) {
          if (Number(ans.rem4) !== mod4) {
            return { ok: false, msg: `เศษจากการหาร ${ceYear} ด้วย 4 ยังไม่ถูก` };
          }
          const expected = div4Ok ? 'check_100' : 'not_div';
          if (ans.next4 !== expected) {
            return { ok: false, msg: 'การตัดสินใจยังไม่ตรงกับค่าเศษที่ได้' };
          }
          return { ok: true, msg: `ถูกต้อง! ${ceYear} mod 4 = ${mod4}` };
        },
      },
    });
    passed.push('mod4');

    if (div4Ok) {
      const div100Ok = (mod100 === 0);
      steps.push({
        inputYear,
        era,
        ceYear,
        stage: 'mod100',
        mod4,
        mod100,
        activeNodes: ['mod100'],
        passedNodes: passed.slice(),
        result: div100Ok ? null : 'leap',
        title: 'ตรวจสอบหารด้วย 100',
        explain: `${ceYear} ÷ 100 ได้เศษ ${mod100} → ${div100Ok ? 'หารด้วย 100 ลงตัว! ต้องตรวจเงื่อนไขหาร 400 ต่อ' : 'หารด้วย 100 ไม่ลงตัว → สรุปเป็นปีอธิกสุรทิน (กุมภาพันธ์มี 29 วัน)'}`,
        practice: {
          prompt: `คำนวณเศษจากการหารปี ค.ศ. ${ceYear} ด้วย 100 แล้วเลือกขั้นตอนถัดไป`,
          fields: [
            { name: 'rem100', label: `เศษของ ${ceYear} ÷ 100`, type: 'number', placeholder: '?' },
            {
              name: 'next100',
              label: 'การตัดสินใจ',
              type: 'select',
              options: [
                ['leap', 'หาร 100 ไม่ลงตัว (เศษ > 0) — เป็นปีอธิกสุรทิน 29 วัน'],
                ['check_400', 'หาร 100 ลงตัว (เศษ = 0) — ตรวจสอบหารด้วย 400 ต่อ'],
              ],
            },
          ],
          validate(ans) {
            if (Number(ans.rem100) !== mod100) {
              return { ok: false, msg: `เศษจากการหาร ${ceYear} ด้วย 100 ยังไม่ถูก` };
            }
            const expected = div100Ok ? 'check_400' : 'leap';
            if (ans.next100 !== expected) {
              return { ok: false, msg: 'การตัดสินใจยังไม่ตรงกับเงื่อนไขหาร 100' };
            }
            return { ok: true, msg: `ถูกต้อง! ${ceYear} mod 100 = ${mod100}` };
          },
        },
      });
      passed.push('mod100');

      if (div100Ok) {
        const div400Ok = (mod400 === 0);
        steps.push({
          inputYear,
          era,
          ceYear,
          stage: 'mod400',
          mod4,
          mod100,
          mod400,
          activeNodes: ['mod400'],
          passedNodes: passed.slice(),
          result: div400Ok ? 'leap' : 'normal',
          title: 'ตรวจสอบหารด้วย 400',
          explain: `${ceYear} ÷ 400 ได้เศษ ${mod400} → ${div400Ok ? 'หาร 400 ลงตัว → เป็นปีอธิกสุรทิน (กุมภาพันธ์มี 29 วัน)' : 'หาร 400 ไม่ลงตัว → เป็นปีปกติ (กุมภาพันธ์มี 28 วัน)'}`,
          practice: {
            prompt: `คำนวณเศษจากการหารปี ค.ศ. ${ceYear} ด้วย 400 แล้วสรุปผล`,
            fields: [
              { name: 'rem400', label: `เศษของ ${ceYear} ÷ 400`, type: 'number', placeholder: '?' },
              {
                name: 'final',
                label: 'ผลสรุป',
                type: 'select',
                options: [
                  ['leap', 'หาร 400 ลงตัว — เป็นปีอธิกสุรทิน (กุมภาพันธ์มี 29 วัน)'],
                  ['normal', 'หาร 400 ไม่ลงตัว — เป็นปีปกติ (กุมภาพันธ์มี 28 วัน)'],
                ],
              },
            ],
            validate(ans) {
              if (Number(ans.rem400) !== mod400) {
                return { ok: false, msg: `เศษจากการหาร ${ceYear} ด้วย 400 ยังไม่ถูก` };
              }
              const expected = div400Ok ? 'leap' : 'normal';
              if (ans.final !== expected) {
                return { ok: false, msg: 'ผลสรุปยังไม่สอดคล้องกับเศษจากการหาร 400' };
              }
              return { ok: true, msg: `ยอดเยี่ยม! สรุปผลปี ค.ศ. ${ceYear} ถูกต้องครบทุกขั้น` };
            },
          },
        });
      }
    }

    return steps;
  }

  function buildBubbleSortSteps(arr, asc) {
    const a = arr.slice();
    const n = a.length;
    const steps = [{
      arr: a.slice(),
      sortedFrom: n,
      pointers: {},
      title: 'ชุดข้อมูลเริ่มต้น',
      explain: `เตรียมเรียงลำดับแบบฟอง ${dirText(asc)} จำนวน N = ${n} ตัว ในแต่ละรอบจะเปรียบเทียบคู่ติดกัน A[j] กับ A[j+1] ตั้งแต่ j = 1 ถึง ${n - 1} และต้องทำครบ ${n} รอบ`,
      practice: null,
    }];

    for (let p = 1; p <= n; p++) {
      let swapsInPass = 0;
      for (let j0 = 0; j0 < n - 1; j0++) {
        const j = j0 + 1;
        const preArr = a.slice();
        const beforeLeft = a[j0];
        const beforeRight = a[j0 + 1];
        const shouldSwap = asc ? (beforeLeft > beforeRight) : (beforeLeft < beforeRight);
        if (shouldSwap) {
          a[j0] = beforeRight;
          a[j0 + 1] = beforeLeft;
          swapsInPass++;
        }
        const afterLeft = a[j0];
        const afterRight = a[j0 + 1];
        const cond = asc ? `${beforeLeft} > ${beforeRight}` : `${beforeLeft} < ${beforeRight}`;
        const exp = `รอบที่ ${p}/${n} คู่ที่ ${j}: เปรียบเทียบ A[${j}] = ${beforeLeft} กับ A[${j + 1}] = ${beforeRight} → `
          + (shouldSwap
            ? `${cond} จริง ผิดลำดับ จึงสลับที่กัน! ได้ A[${j}] = ${afterLeft}, A[${j + 1}] = ${afterRight}`
            : `ลำดับถูกต้องแล้ว (${dirText(asc)}) ไม่ต้องสลับ`);

        steps.push({
          arr: a.slice(),
          practiceArr: preArr,
          sortedFrom: n - (p - 1),
          compareIndices: [j0, j0 + 1],
          swapped: shouldSwap,
          round: p,
          pointers: { [j0]: ['j'], [j0 + 1]: ['j+1'] },
          title: `รอบที่ ${p}: คู่ A[${j}], A[${j + 1}]`,
          explain: exp,
          practice: {
            prompt: `รอบที่ ${p}/${n}: พิจารณาคู่ A[${j}] = ${beforeLeft} และ A[${j + 1}] = ${beforeRight} แบบ ${dirText(asc)} ต้องสลับหรือไม่ และค่าหลังขั้นนี้เป็นเท่าไร`,
            fields: [
              {
                name: 'swap',
                label: 'การสลับตำแหน่ง',
                type: 'select',
                options: [
                  ['yes', 'สลับที่กัน'],
                  ['no', 'ไม่ต้องสลับ'],
                ],
              },
              { name: 'leftVal', label: `ค่าใหม่ที่ A[${j}]`, type: 'number', placeholder: '?' },
              { name: 'rightVal', label: `ค่าใหม่ที่ A[${j + 1}]`, type: 'number', placeholder: '?' },
            ],
            validate(ans) {
              if ((ans.swap === 'yes') !== shouldSwap) {
                return { ok: false, msg: `พิจารณาใหม่: ${beforeLeft} กับ ${beforeRight} (${dirText(asc)})` };
              }
              if (Number(ans.leftVal) !== afterLeft || Number(ans.rightVal) !== afterRight) {
                return { ok: false, msg: `ค่าหลังขั้นนี้ที่ A[${j}] และ A[${j + 1}] ยังไม่ถูกต้อง` };
              }
              return { ok: true, msg: `ถูกต้อง! ${exp}` };
            },
          },
        });
      }
      let sumExp = `จบรอบที่ ${p}/${n}: ข้อมูลเป็น [${a.join(', ')}] รอบนี้สลับไป ${swapsInPass} ครั้ง`;
      if (p < n) {
        sumExp += ` → ค่าที่${asc ? 'มาก' : 'น้อย'}ที่สุดลำดับที่ ${p} ลอยไปอยู่ที่ A[${n - p + 1}] แล้ว`;
      }
      if (swapsInPass === 0) {
        sumExp += ' (รอบนี้ไม่มีการสลับเลย ข้อมูลเรียงแล้ว แต่ยังต้องทำงานเปรียบเทียบต่อจนครบ N รอบ)';
      }
      sumExp += (p < n) ? ` → เริ่มรอบที่ ${p + 1}` : ` → ครบ ${n} รอบ การเรียงลำดับเสร็จสมบูรณ์`;
      steps.push({
        arr: a.slice(),
        sortedFrom: n - p,
        round: p,
        pointers: {},
        title: `สรุปรอบที่ ${p}`,
        explain: sumExp,
        practice: null,
      });
    }

    steps[steps.length - 1].sortedFrom = 0;
    steps[steps.length - 1].done = true;
    return steps;
  }

  function buildSelectionSortSteps(arr, asc) {
    const a = arr.slice();
    const n = a.length;
    const word = asc ? 'น้อยที่สุด' : 'มากที่สุด';
    const shortWord = asc ? 'น้อยสุด' : 'มากสุด';
    const ptrName = asc ? 'min' : 'max';
    const steps = [{
      arr: a.slice(),
      sortedEnd: -1,
      pointers: {},
      title: 'ชุดข้อมูลเริ่มต้น',
      explain: `เตรียมเรียงลำดับแบบเลือก ${dirText(asc)} จำนวน N = ${n} ตัว: รอบที่ i จะหาค่าที่${word}ในช่วง A[i..${n}] แล้วสลับกับ A[i] (รอบที่ 1 สลับกับตัวลำดับที่ 1) ทำจนครบ ${n} รอบ`,
      practice: null,
    }];

    for (let i0 = 0; i0 < n; i0++) {
      const i = i0 + 1;
      const preArr = a.slice();
      let t0 = i0;
      if (i0 < n - 1) {
        steps.push({
          arr: a.slice(),
          sortedEnd: i0 - 1,
          minIdx: t0,
          pointers: { [i0]: ['i', ptrName] },
          title: `รอบที่ ${i}: เริ่มต้น`,
          explain: `รอบที่ ${i}/${n}: ส่วนที่ยังไม่เรียงคือ A[${i}..${n}] = [${a.slice(i0).join(', ')}] เริ่มสมมติให้ A[${i}] = ${a[i0]} เป็นค่าที่${word} (${ptrName} = ${i}) แล้วไล่เทียบตั้งแต่ A[${i + 1}] ถึง A[${n}]`,
          practice: null,
        });
        for (let j0 = i0 + 1; j0 < n; j0++) {
          const j = j0 + 1;
          const better = asc ? (a[j0] < a[t0]) : (a[j0] > a[t0]);
          const oldT = t0;
          if (better) t0 = j0;
          const ptrs = {};
          addPtr(ptrs, i0, 'i');
          addPtr(ptrs, j0, 'j');
          addPtr(ptrs, t0, ptrName);
          steps.push({
            arr: a.slice(),
            sortedEnd: i0 - 1,
            minIdx: t0,
            scanIdx: j0,
            pointers: ptrs,
            title: `รอบที่ ${i}: เทียบ A[${j}]`,
            explain: `รอบที่ ${i}: เทียบ A[${j}] = ${a[j0]} กับค่าที่${shortWord}ตอนนี้ A[${oldT + 1}] = ${a[oldT]} → `
              + (better
                ? `${a[j0]} ${asc ? '<' : '>'} ${a[oldT]} จึงเปลี่ยน ${ptrName} = ${j}`
                : `ไม่${asc ? 'น้อยกว่า' : 'มากกว่า'} ${ptrName} ยังเป็น ${oldT + 1} เหมือนเดิม`),
            practice: null,
          });
        }
      }
      const chosenVal = preArr[t0];
      const targetIdx = t0 + 1;
      if (t0 !== i0) {
        const tmp = a[i0];
        a[i0] = a[t0];
        a[t0] = tmp;
      }
      let exp;
      if (i0 === n - 1) {
        exp = `รอบที่ ${i}/${n}: เหลือ A[${i}] = ${chosenVal} เพียงตัวเดียว จึงเป็นค่าที่${word}ของช่วงนี้เอง สลับกับตัวเอง (ไม่เปลี่ยนแปลง) → ครบ ${n} รอบ เรียงลำดับเสร็จสมบูรณ์ [${a.join(', ')}]`;
      } else {
        exp = `รอบที่ ${i}/${n}: ค่าที่${word}ในช่วง A[${i}..${n}] คือ ${chosenVal} (อยู่ที่ index ${targetIdx}) → `
          + (t0 !== i0
            ? `นำมาสลับกับ A[${i}] = ${preArr[i0]} ได้ [${a.join(', ')}]`
            : `อยู่ที่ A[${i}] อยู่แล้ว จึงสลับกับตัวเอง (ไม่เปลี่ยนแปลง)`)
          + ` → A[1..${i}] เรียงลำดับแล้ว`;
      }

      steps.push({
        arr: a.slice(),
        practiceArr: preArr,
        sortedEnd: i0,
        compareIndices: [i0, t0],
        swapped: t0 !== i0,
        pointers: { [i0]: ['i'] },
        title: `รอบที่ ${i}: สลับ A[${i}] กับ A[${targetIdx}]`,
        explain: exp,
        practice: {
          prompt: `รอบที่ ${i}/${n}: พิจารณาส่วนที่ยังไม่เรียง A[${i}..${n}] = [${preArr.slice(i0).join(', ')}] ค่าที่${word}คือค่าใด อยู่ index ใด และหลังสลับกับ A[${i}] แล้ว A[${i}] มีค่าเท่าไร?`,
          fields: [
            { name: 'targetIdx', label: `index ที่เลือก (${i}..${n})`, type: 'number', placeholder: '?' },
            { name: 'chosenVal', label: `ค่าที่${shortWord}ที่เลือกได้`, type: 'number', placeholder: '?' },
            { name: 'newAi', label: `ค่าที่ A[${i}] หลังสลับ`, type: 'number', placeholder: '?' },
          ],
          validate(ans) {
            if (Number(ans.targetIdx) !== targetIdx) {
              return { ok: false, msg: `ตำแหน่ง index ที่${shortWord}ในช่วง ${i}..${n} ยังไม่ถูกต้อง` };
            }
            if (Number(ans.chosenVal) !== chosenVal) {
              return { ok: false, msg: `ค่า A[${targetIdx}] ยังไม่ถูกต้อง` };
            }
            if (Number(ans.newAi) !== a[i0]) {
              return { ok: false, msg: `ค่าที่ A[${i}] หลังสลับควรเป็นค่าที่เลือกได้` };
            }
            return { ok: true, msg: `ถูกต้อง! ${exp}` };
          },
        },
      });
    }
    steps[steps.length - 1].sortedEnd = n - 1;
    steps[steps.length - 1].done = true;
    return steps;
  }

  function buildInsertionSortSteps(arr, asc) {
    const a = arr.slice();
    const n = a.length;
    const steps = [{
      arr: a.slice(),
      sortedEnd: 0,
      pointers: { 0: ['เรียงแล้ว'] },
      title: 'ชุดข้อมูลเริ่มต้น',
      explain: `ถือว่า A[1] = ${a[0]} เรียงอยู่แล้ว จากนั้นจะหยิบ A[i] ตั้งแต่ index 2 ถึง ${n} มาแทรกทีละตัว (ทั้งหมด ${n - 1} รอบ)`,
      practice: null,
    }];

    for (let i0 = 1; i0 < n; i0++) {
      const i = i0 + 1;
      const key = a[i0];
      const preArr = a.slice();
      const holeArr = a.slice();
      holeArr[i0] = null;
      steps.push({
        arr: holeArr,
        sortedEnd: i0 - 1,
        keyVal: key,
        holeIdx: i0,
        pointers: { [i0]: ['ช่องว่าง'] },
        title: `รอบที่ ${i0}: หยิบ key = A[${i}]`,
        explain: `รอบที่ ${i0}/${n - 1}: หยิบ key = A[${i}] = ${key} ขึ้นมา (ช่อง ${i} ว่าง) แล้วเทียบกับข้อมูลด้านซ้าย A[1..${i - 1}] = [${a.slice(0, i0).join(', ')}] ที่เรียงไว้แล้ว ทีละตัวจากขวาไปซ้าย`,
        practice: null,
      });
      let j0 = i0 - 1;
      while (j0 >= 0) {
        const j = j0 + 1;
        const mustShift = asc ? (a[j0] > key) : (a[j0] < key);
        if (mustShift) {
          a[j0 + 1] = a[j0];
          const disp = a.slice();
          disp[j0] = null;
          steps.push({
            arr: disp,
            sortedEnd: i0,
            keyVal: key,
            holeIdx: j0,
            scanIdx: j0 + 1,
            pointers: { [j0 + 1]: ['เลื่อน'], [j0]: ['ช่องว่าง'] },
            title: `รอบที่ ${i0}: เลื่อน A[${j}]`,
            explain: `รอบที่ ${i0}: A[${j}] = ${a[j0 + 1]} ${asc ? 'มากกว่า' : 'น้อยกว่า'} key = ${key} → เลื่อน ${a[j0 + 1]} ไปไว้ที่ A[${j + 1}] ช่องว่างขยับมาที่ A[${j}]`,
            practice: null,
          });
          j0--;
        } else {
          const disp = a.slice();
          disp[j0 + 1] = null;
          steps.push({
            arr: disp,
            sortedEnd: i0,
            keyVal: key,
            holeIdx: j0 + 1,
            scanIdx: j0,
            pointers: { [j0]: ['หยุด'], [j0 + 1]: ['ช่องว่าง'] },
            title: `รอบที่ ${i0}: เทียบ A[${j}] แล้วหยุด`,
            explain: `รอบที่ ${i0}: A[${j}] = ${a[j0]} ไม่${asc ? 'มากกว่า' : 'น้อยกว่า'} key = ${key} → หยุดเลื่อน ตำแหน่งแทรกคือช่องว่าง A[${j + 1}]`,
            practice: null,
          });
          break;
        }
      }
      const insertIdx0 = j0 + 1;
      const insertIdx = insertIdx0 + 1;
      a[insertIdx0] = key;
      const prefixAfter = a.slice(0, i0 + 1);
      const exp = `รอบที่ ${i0}: แทรก key = ${key} ลงที่ A[${insertIdx}]${j0 < 0 ? ' (เลื่อนจนถึงต้นอาเรย์แล้ว)' : ''} → ส่วนหน้า A[1..${i}] เรียงแล้วเป็น [${prefixAfter.join(', ')}]`
        + (i0 === n - 1 ? ' → เรียงลำดับเสร็จสมบูรณ์' : '');

      steps.push({
        arr: a.slice(),
        practiceArr: preArr,
        sortedEnd: i0,
        keyIdx: insertIdx0,
        pointers: { [insertIdx0]: ['แทรก key'] },
        title: `รอบที่ ${i0}: แทรก ${key} ที่ A[${insertIdx}]`,
        explain: exp,
        practice: {
          prompt: `รอบที่ ${i0}: หยิบ A[${i}] = ${key} ไปแทรกในส่วนหน้าที่เรียงแล้วแบบ ${dirText(asc)} ต้องแทรกที่ index ใด และส่วนหน้า A[1..${i}] หลังแทรกเป็นอย่างไร?`,
          fields: [
            { name: 'keyVal', label: `ค่า key = A[${i}]`, type: 'number', placeholder: '?' },
            { name: 'insertIdx', label: `index ที่นำ key ไปแทรก (1..${i})`, type: 'number', placeholder: '?' },
            { name: 'prefixCsv', label: `ลำดับค่า A[1..${i}] หลังแทรก (คั่นด้วยจุลภาค)`, type: 'text', placeholder: 'เช่น 3, 5, 9' },
          ],
          validate(ans) {
            if (Number(ans.keyVal) !== key) {
              return { ok: false, msg: `ค่า key ที่หยิบมาจาก A[${i}] ยังไม่ถูกต้อง` };
            }
            if (Number(ans.insertIdx) !== insertIdx) {
              return { ok: false, msg: `ตำแหน่ง index ที่แทรก ${key} ยังไม่ถูกต้อง` };
            }
            const parsedPrefix = String(ans.prefixCsv || '')
              .split(/[\s,]+/)
              .map(s => s.trim())
              .filter(Boolean)
              .map(Number);
            if (
              parsedPrefix.length !== prefixAfter.length
              || parsedPrefix.some((v, idx) => !Number.isFinite(v) || v !== prefixAfter[idx])
            ) {
              return { ok: false, msg: `ลำดับค่า A[1..${i}] หลังแทรกยังไม่ตรง กรุณาตรวจซ้ำ` };
            }
            return { ok: true, msg: `ถูกต้อง! ${exp}` };
          },
        },
      });
    }
    steps[steps.length - 1].done = true;
    return steps;
  }

  // ---------- Stage Renderers ----------

  function renderArrayVisual(step, algoType) {
    const arr = step.arr || [];
    const nums = arr.filter(v => typeof v === 'number');
    const maxVal = Math.max(10, ...nums.map(v => Math.abs(v)));
    const ptrs = step.pointers || {};

    let html = '<div class="algo-stage-array">';
    arr.forEach((val, idx) => {
      const classes = ['algo-cell'];
      const badgeTags = ptrs[idx] ? ptrs[idx].slice() : [];
      const isHole = (val === null || val === undefined);

      if (algoType === 'linear_search') {
        if (step.foundIdx === idx) classes.push('is-found');
        else if (step.activeIdx === idx) classes.push('is-active');
        else if ((step.checkedSet || []).includes(idx)) classes.push('is-checked');
      } else if (algoType === 'binary_search') {
        const lBound = (typeof step.left === 'number') ? step.left : step.low;
        const rBound = (typeof step.right === 'number') ? step.right : step.high;
        if (step.foundIdx === idx) classes.push('is-found');
        else if (step.mid === idx + 1) classes.push('is-active');
        else if (!step.isUnsortedIntro && typeof lBound === 'number' && typeof rBound === 'number' && (idx + 1 < lBound || idx + 1 > rBound)) {
          classes.push('is-dimmed');
        }
      } else if (algoType === 'bubble_sort') {
        if (idx >= (step.sortedFrom ?? arr.length)) classes.push('is-sorted');
        if ((step.compareIndices || []).includes(idx)) {
          classes.push(step.swapped ? 'is-swap' : 'is-active');
        }
      } else if (algoType === 'selection_sort') {
        if (idx <= (step.sortedEnd ?? -1)) classes.push('is-sorted');
        if ((step.compareIndices || []).includes(idx)) {
          classes.push(step.swapped ? 'is-swap' : 'is-active');
        } else {
          if (step.minIdx === idx) classes.push('is-min');
          if (step.scanIdx === idx) classes.push('is-active');
        }
      } else if (algoType === 'insertion_sort') {
        if (idx <= (step.sortedEnd ?? -1)) classes.push('is-sorted');
        if (step.keyIdx === idx) classes.push('is-swap');
        if (step.scanIdx === idx) classes.push('is-active');
      }
      if (isHole) classes.push('is-hole');

      const barH = isHole ? 4 : Math.max(18, Math.round((Math.abs(val) / maxVal) * 76));
      html += `
        <div class="${classes.join(' ')}">
          <div class="algo-ptr-row">${badgeTags.map(t => `<span class="algo-ptr-badge">${esc(t)}</span>`).join('')}</div>
          <div class="algo-bar" style="height:${barH}px;"></div>
          <div class="algo-box">${isHole ? '&nbsp;' : esc(val)}</div>
          <div class="algo-idx">[${idx + 1}]</div>
        </div>
      `;
    });
    html += '</div>';

    if (typeof step.target === 'number') {
      html = `<div class="mb-2 d-flex flex-wrap justify-content-center gap-2"><span class="badge bg-dark fs-6 px-3 py-1">ค่าเป้าหมายที่ค้นหา: <span class="text-warning">${esc(step.target)}</span></span>${step.isUnsortedIntro ? '<span class="badge bg-warning text-dark fs-6 px-3 py-1">ชุดข้อมูลเริ่มต้น (ยังไม่เรียงลำดับ — ขั้นต่อไปจะเรียงจากน้อยไปมากก่อนค้นหา)</span>' : ''}</div>` + html;
    }
    if (typeof step.keyVal === 'number') {
      html = `<div class="mb-2 d-flex justify-content-center"><span class="badge bg-purple fs-6 px-3 py-1" style="background:#7e22ce;">key = ${esc(step.keyVal)}</span></div>` + html;
    }
    if (typeof step.round === 'number' && algoType === 'bubble_sort') {
      html = `<div class="mb-1 text-center small fw-bold text-secondary">รอบที่ ${esc(step.round)} / ${arr.length}</div>` + html;
    }
    return html;
  }

  function renderLeapVisual(step) {
    const isBE = (step.era === 'BE');
    const nodes = [];
    if (isBE) {
      nodes.push({ id: 'convert', title: '1. แปลง พ.ศ. → ค.ศ.', sub: `${step.inputYear} - 543 = ${step.ceYear}` });
    }
    nodes.push({ id: 'mod4', title: 'หารด้วย 4', sub: `${step.ceYear} ÷ 4${step.mod4 != null ? ' (เศษ ' + step.mod4 + ')' : ''}` });
    nodes.push({ id: 'mod100', title: 'หารด้วย 100', sub: `${step.ceYear} ÷ 100${step.mod100 != null ? ' (เศษ ' + step.mod100 + ')' : ''}` });
    nodes.push({ id: 'mod400', title: 'หารด้วย 400', sub: `${step.ceYear} ÷ 400${step.mod400 != null ? ' (เศษ ' + step.mod400 + ')' : ''}` });

    let flowHtml = `
      <div class="d-flex flex-wrap justify-content-center gap-2 mb-3">
        <span class="badge bg-dark fs-6 px-3 py-2">ปีที่ตรวจสอบ: ${isBE ? 'พ.ศ.' : 'ค.ศ.'} ${esc(step.inputYear)} ${isBE ? '→ ค.ศ. ' + esc(step.ceYear) : ''}</span>
      </div>
      <div class="algo-leap-flow">
    `;
    nodes.forEach((nd, i) => {
      const isAct = (step.activeNodes || []).includes(nd.id);
      const isPass = (step.passedNodes || []).includes(nd.id);
      const cls = isAct ? 'is-active' : (isPass ? 'is-passed' : '');
      flowHtml += `
        <div class="algo-leap-node ${cls}">
          <div class="fw-bold small">${esc(nd.title)}</div>
          <div class="small text-muted">${esc(nd.sub)}</div>
        </div>
      `;
      if (i < nodes.length - 1) flowHtml += '<div class="algo-leap-arrow"><i class="bi bi-arrow-right"></i></div>';
    });
    flowHtml += '</div>';

    if (step.result === 'leap') {
      flowHtml += '<div class="alert alert-success text-center fw-bold py-2 mt-3 mb-0"><i class="bi bi-check-circle-fill me-1"></i>เป็นปีอธิกสุรทิน — เดือนกุมภาพันธ์มี 29 วัน</div>';
    } else if (step.result === 'normal') {
      flowHtml += '<div class="alert alert-secondary text-center fw-bold py-2 mt-3 mb-0"><i class="bi bi-calendar-x me-1"></i>เป็นปีปกติ — เดือนกุมภาพันธ์มี 28 วัน</div>';
    }
    return flowHtml;
  }

  // ---------- Instance Controller ----------

  function setupLabInstance(root, overrideType) {
    const algoType = (overrideType || root.dataset.algoType || 'linear_search').trim();
    if (algoType.startsWith('clang_')) {
      return;
    }
    if (!ALGO_INFO[algoType]) {
      root.innerHTML = '';
      return;
    }
    root.dataset.algoType = algoType;
    const meta = ALGO_INFO[algoType];

    // ---- บันทึกการทดลองใช้งาน (เฉพาะในหน้าบทเรียนที่มี data-track-url) ----
    const trackUrl = root.dataset.trackUrl || '';
    let animTracked = false;
    function getCsrf() {
      if (typeof window.getCsrfTokenValue === 'function') return window.getCsrfTokenValue();
      const m = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/);
      if (m) return decodeURIComponent(m[1]);
      const inp = document.querySelector('input[name="csrfmiddlewaretoken"]');
      return inp ? inp.value : '';
    }
    function track(action) {
      if (!trackUrl) return;
      try {
        const fd = new FormData();
        fd.append('action', action);
        fetch(trackUrl, {
          method: 'POST',
          body: fd,
          credentials: 'same-origin',
          headers: { 'X-CSRFToken': getCsrf() },
        }).catch(() => {});
      } catch (e) { /* ignore */ }
    }
    function trackAnimOnce() {
      if (animTracked) return;
      animTracked = true;
      track('anim');
    }
    function practiceIndices() {
      const out = [];
      state.steps.forEach((s, i) => { if (s && s.practice) out.push(i); });
      return out;
    }
    function firstPracticeIdx() {
      const lst = practiceIndices();
      return lst.length ? lst[0] : state.steps.length;
    }
    function nextPracticeIdx(from) {
      for (let k = from + 1; k < state.steps.length; k++) {
        if (state.steps[k].practice) return k;
      }
      return state.steps.length;
    }

    // Initial data
    const state = {
      algoType,
      mode: 'animate', // 'animate' or 'practice'
      arr: algoType === 'binary_search' ? [34, 12, 56, 6, 41, 18, 20, 9] : [14, 7, 25, 9, 31, 18],
      target: algoType === 'binary_search' ? 34 : 9,
      asc: true,
      midRound: 'ceil',
      leapYear: 2024,
      leapEra: 'CE',
      steps: [],
      animIdx: 0,
      practiceIdx: 1,
      timer: null,
      speedMs: 850,
    };

    function rebuildSteps() {
      stopAuto();
      if (state.algoType === 'linear_search') {
        state.steps = buildLinearSearchSteps(state.arr, state.target);
      } else if (state.algoType === 'binary_search') {
        state.steps = buildBinarySearchSteps(state.arr, state.target, state.midRound);
      } else if (state.algoType === 'leap_year') {
        state.steps = buildLeapYearSteps(state.leapYear, state.leapEra);
      } else if (state.algoType === 'bubble_sort') {
        state.steps = buildBubbleSortSteps(state.arr, state.asc);
      } else if (state.algoType === 'selection_sort') {
        state.steps = buildSelectionSortSteps(state.arr, state.asc);
      } else if (state.algoType === 'insertion_sort') {
        state.steps = buildInsertionSortSteps(state.arr, state.asc);
      }
      state.animIdx = 0;
      state.practiceIdx = firstPracticeIdx();
    }

    function stopAuto() {
      if (state.timer) {
        clearInterval(state.timer);
        state.timer = null;
      }
      const playBtn = root.querySelector('[data-role="btn-play"]');
      if (playBtn) playBtn.innerHTML = '<i class="bi bi-play-fill me-1"></i>เล่นอัตโนมัติ';
    }

    function renderInputBar() {
      if (state.algoType === 'leap_year') {
        return `
          <div class="row g-2 align-items-end">
            <div class="col-md-3">
              <label class="form-label small fw-bold mb-1">รูปแบบปี</label>
              <select class="form-select form-select-sm" data-role="leap-era">
                <option value="CE" ${state.leapEra === 'CE' ? 'selected' : ''}>คริสต์ศักราช (ค.ศ.)</option>
                <option value="BE" ${state.leapEra === 'BE' ? 'selected' : ''}>พุทธศักราช (พ.ศ.)</option>
              </select>
            </div>
            <div class="col-md-4">
              <label class="form-label small fw-bold mb-1">กรอกปีที่ต้องการตรวจสอบ</label>
              <input type="number" class="form-control form-control-sm fw-bold" data-role="leap-year-input" value="${esc(state.leapYear)}">
            </div>
            <div class="col-md-5 d-flex flex-wrap gap-2">
              <button type="button" class="btn btn-sm btn-primary fw-bold" data-role="btn-apply-data">
                <i class="bi bi-check2-circle me-1"></i>ใช้ปีนี้ทดลอง
              </button>
              <button type="button" class="btn btn-sm btn-warning text-dark fw-bold" data-role="btn-random-data">
                <i class="bi bi-shuffle me-1"></i>สุ่มปีตัวอย่าง
              </button>
            </div>
          </div>
        `;
      }

      const isSearch = (meta.kind === 'search');
      const isSort = (meta.kind === 'sort');
      return `
        <div class="row g-2 align-items-end">
          <div class="${isSearch ? 'col-md-5' : 'col-md-5'}">
            <label class="form-label small fw-bold mb-1">ชุดข้อมูลตัวเลข (กรอกเองคั่นด้วยจุลภาค 3-10 ตัว)</label>
            <input type="text" class="form-control form-control-sm fw-semibold" data-role="arr-input" value="${esc(state.arr.join(', '))}">
          </div>
          ${isSearch ? `
          <div class="col-md-2">
            <label class="form-label small fw-bold mb-1">ค่าเป้าหมาย</label>
            <input type="number" class="form-control form-control-sm fw-bold text-center" data-role="target-input" value="${esc(state.target)}">
          </div>
          ` : ''}
          ${isSort ? `
          <div class="col-md-3">
            <label class="form-label small fw-bold mb-1">ทิศทางการเรียง</label>
            <select class="form-select form-select-sm" data-role="sort-dir">
              <option value="asc" ${state.asc ? 'selected' : ''}>น้อยไปมาก</option>
              <option value="desc" ${!state.asc ? 'selected' : ''}>มากไปน้อย</option>
            </select>
          </div>
          ` : ''}
          ${state.algoType === 'binary_search' ? `
          <div class="col-md-3">
            <label class="form-label small fw-bold mb-1">วิธีปัดเศษหาค่ากลาง (mid)</label>
            <select class="form-select form-select-sm" data-role="mid-round">
              <option value="ceil" ${state.midRound === 'ceil' ? 'selected' : ''}>ปัดทศนิยมขึ้น (ค่าเริ่มต้น)</option>
              <option value="floor" ${state.midRound === 'floor' ? 'selected' : ''}>ปัดทศนิยมลง</option>
            </select>
          </div>
          ` : ''}
          <div class="${state.algoType === 'binary_search' ? 'col-md-12 col-lg-auto' : 'col-md-4'} d-flex flex-wrap gap-2">
            <button type="button" class="btn btn-sm btn-primary fw-bold" data-role="btn-apply-data">
              <i class="bi bi-check2-circle me-1"></i>ใช้ข้อมูลที่กรอก
            </button>
            <button type="button" class="btn btn-sm btn-warning text-dark fw-bold" data-role="btn-random-data">
              <i class="bi bi-shuffle me-1"></i>สุ่มข้อมูล
            </button>
          </div>
        </div>
      `;
    }

    function renderStageAndControls() {
      const animWrap = root.querySelector('[data-role="anim-area"]');
      const pracWrap = root.querySelector('[data-role="practice-area"]');
      if (!animWrap || !pracWrap) return;

      const isAnim = (state.mode === 'animate');
      animWrap.classList.toggle('d-none', !isAnim);
      pracWrap.classList.toggle('d-none', isAnim);

      root.querySelector('[data-role="mode-anim"]')?.classList.toggle('btn-primary', isAnim);
      root.querySelector('[data-role="mode-anim"]')?.classList.toggle('btn-outline-primary', !isAnim);
      root.querySelector('[data-role="mode-practice"]')?.classList.toggle('btn-success', !isAnim);
      root.querySelector('[data-role="mode-practice"]')?.classList.toggle('btn-outline-success', isAnim);

      if (isAnim) {
        const step = state.steps[state.animIdx] || state.steps[0];
        const stageHtml = (state.algoType === 'leap_year') ? renderLeapVisual(step) : renderArrayVisual(step, state.algoType);
        root.querySelector('[data-role="anim-stage"]').innerHTML = stageHtml;
        root.querySelector('[data-role="anim-counter"]').innerText = `Step ${state.animIdx} / ${Math.max(0, state.steps.length - 1)}`;
        root.querySelector('[data-role="anim-explain"]').innerHTML = `
          <div class="fw-bold text-primary mb-1">${esc(step.title)}</div>
          <div class="small text-dark" style="white-space:pre-line;">${esc(step.explain)}</div>
        `;
        const logEl = root.querySelector('[data-role="anim-log"]');
        if (logEl) {
          let logHtml = '';
          for (let i = 0; i <= state.animIdx; i++) {
            const s = state.steps[i];
            logHtml += `<div class="py-1 border-bottom ${i === state.animIdx ? 'fw-bold text-primary' : 'text-muted'}">Step ${i}: ${esc(s.explain)}</div>`;
          }
          logEl.innerHTML = logHtml;
          logEl.scrollTop = logEl.scrollHeight;
        }
      } else {
        renderPracticeStep();
      }
    }

    function renderPracticeStep() {
      const totalPractice = practiceIndices().length;
      const pracStage = root.querySelector('[data-role="practice-stage"]');
      const pracForm = root.querySelector('[data-role="practice-form-box"]');
      const pracCounter = root.querySelector('[data-role="practice-counter"]');
      const pracFb = root.querySelector('[data-role="practice-feedback"]');

      if (state.practiceIdx >= state.steps.length) {
        const finalStep = state.steps[state.steps.length - 1];
        pracStage.innerHTML = (state.algoType === 'leap_year') ? renderLeapVisual(finalStep) : renderArrayVisual(finalStep, state.algoType);
        pracCounter.innerText = `สำเร็จครบ ${totalPractice} / ${totalPractice} ขั้นตอน`;
        pracForm.innerHTML = `
          <div class="alert alert-success mb-0 d-flex flex-wrap justify-content-between align-items-center gap-2">
            <div><i class="bi bi-trophy-fill text-warning me-2"></i><b>ยอดเยี่ยม!</b> คุณคำนวณและตอบถูกครบทุกขั้นตอนแล้ว</div>
            <button type="button" class="btn btn-sm btn-success fw-bold" data-role="btn-practice-restart">
              <i class="bi bi-arrow-repeat me-1"></i>ฝึกซ้ำอีกรอบ
            </button>
          </div>
        `;
        pracFb.innerHTML = '';
        pracForm.querySelector('[data-role="btn-practice-restart"]')?.addEventListener('click', () => {
          state.practiceIdx = firstPracticeIdx();
          renderPracticeStep();
        });
        return;
      }

      const prevStep = state.steps[Math.max(0, state.practiceIdx - 1)];
      const curStep = state.steps[state.practiceIdx];
      // แสดงสถานะ "ก่อน" ทำขั้นนี้ เพื่อให้นักเรียนคิดคำตอบเอง (ไม่เฉลยล่วงหน้า)
      const displayStep = Object.assign({}, curStep);
      if (state.algoType === 'bubble_sort' || state.algoType === 'selection_sort' || state.algoType === 'insertion_sort') {
        const baseArr = curStep.practiceArr || prevStep.arr || curStep.arr;
        displayStep.arr = baseArr.slice();
        displayStep.swapped = false;
        if (state.algoType === 'selection_sort') {
          displayStep.compareIndices = [];
          displayStep.minIdx = -1;
          displayStep.scanIdx = -1;
          displayStep.sortedEnd = (curStep.sortedEnd ?? 0) - 1;
        } else if (state.algoType === 'insertion_sort') {
          displayStep.keyIdx = -1;
          displayStep.scanIdx = -1;
          displayStep.pointers = { [curStep.sortedEnd]: ['key'] };
          displayStep.sortedEnd = (curStep.sortedEnd ?? 1) - 1;
        }
      } else if (state.algoType === 'leap_year') {
        displayStep.result = null;
      }

      const pIdxList = practiceIndices();
      const pos = pIdxList.indexOf(state.practiceIdx) + 1;
      pracStage.innerHTML = (state.algoType === 'leap_year') ? renderLeapVisual(displayStep) : renderArrayVisual(displayStep, state.algoType);
      pracCounter.innerText = `ขั้นที่ ${pos} / ${totalPractice}`;

      const pr = curStep.practice;
      if (!pr) return;

      let fieldsHtml = '<div class="row g-2 align-items-end">';
      for (const f of pr.fields) {
        const colCls = (f.type === 'select' || f.type === 'text') ? 'col-md-5' : 'col-md-3';
        fieldsHtml += `<div class="${colCls}">`;
        fieldsHtml += `<label class="form-label small fw-bold mb-1">${esc(f.label)}</label>`;
        if (f.type === 'select') {
          fieldsHtml += `<select class="form-select form-select-sm fw-semibold" data-pfield="${esc(f.name)}">`;
          for (const [val, lbl] of f.options) {
            fieldsHtml += `<option value="${esc(val)}">${esc(lbl)}</option>`;
          }
          fieldsHtml += '</select>';
        } else {
          fieldsHtml += `<input type="${esc(f.type)}" step="any" class="form-control form-control-sm fw-bold" data-pfield="${esc(f.name)}" placeholder="${esc(f.placeholder || '')}">`;
        }
        fieldsHtml += '</div>';
      }
      fieldsHtml += `
        <div class="col-md-auto">
          <button type="button" class="btn btn-sm btn-success fw-bold px-3" data-role="btn-check-step">
            <i class="bi bi-check2-square me-1"></i>ตรวจคำตอบเพื่อไปขั้นถัดไป
          </button>
        </div>
      </div>`;

      pracForm.innerHTML = `
        <div class="fw-bold text-success mb-2"><i class="bi bi-pencil-fill me-1"></i>${esc(pr.prompt)}</div>
        ${fieldsHtml}
      `;
      pracFb.innerHTML = '';

      pracForm.querySelector('[data-role="btn-check-step"]')?.addEventListener('click', () => {
        const ans = {};
        pracForm.querySelectorAll('[data-pfield]').forEach(el => {
          ans[el.dataset.pfield] = el.value;
        });
        const res = pr.validate(ans);
        if (res.ok) {
          pracFb.innerHTML = `<div class="alert alert-success py-2 px-3 small fw-semibold mt-2 mb-0"><i class="bi bi-check-circle-fill me-1"></i>${esc(res.msg)}</div>`;
          track('practice_step');
          state.practiceIdx = nextPracticeIdx(state.practiceIdx);
          if (state.practiceIdx >= state.steps.length) track('practice_done');
          setTimeout(() => renderPracticeStep(), 550);
        } else {
          pracFb.innerHTML = `<div class="alert alert-danger py-2 px-3 small fw-semibold mt-2 mb-0"><i class="bi bi-exclamation-triangle-fill me-1"></i>${esc(res.msg)}</div>`;
        }
      });
    }

    root.innerHTML = `
      <div class="card border-2 border-primary-subtle shadow-sm algo-lab-card">
        <div class="card-header bg-light d-flex flex-wrap justify-content-between align-items-center gap-2">
          <div>
            <span class="fw-bold text-primary"><i class="bi bi-cpu-fill me-1"></i>ชุดจำลองการทำงาน: ${esc(meta.title)}</span>
            <div class="text-muted small">${esc(meta.desc)}</div>
          </div>
          <div class="btn-group btn-group-sm" role="group">
            <button type="button" class="btn btn-primary fw-bold" data-role="mode-anim">
              <i class="bi bi-play-circle me-1"></i>ตัวอย่าง Animation ทีละ Step
            </button>
            <button type="button" class="btn btn-outline-success fw-bold" data-role="mode-practice">
              <i class="bi bi-calculator me-1"></i>ฝึกเติมคำตอบทีละขั้น
            </button>
          </div>
        </div>
        <div class="card-body">
          <div class="border rounded-3 p-2 bg-light mb-3" data-role="input-bar">${renderInputBar()}</div>

          <div data-role="anim-area">
            <div class="border rounded-3 p-3 bg-white mb-2" data-role="anim-stage"></div>
            <div class="d-flex flex-wrap justify-content-between align-items-center gap-2 mb-2">
              <div class="d-flex flex-wrap gap-1 align-items-center">
                <button type="button" class="btn btn-sm btn-outline-secondary fw-bold" data-role="btn-reset"><i class="bi bi-skip-backward-fill me-1"></i>เริ่มใหม่</button>
                <button type="button" class="btn btn-sm btn-outline-primary fw-bold" data-role="btn-prev"><i class="bi bi-chevron-left"></i> ก่อนหน้า</button>
                <button type="button" class="btn btn-sm btn-primary fw-bold" data-role="btn-next">ถัดไป 1 Step <i class="bi bi-chevron-right"></i></button>
                <button type="button" class="btn btn-sm btn-success fw-bold" data-role="btn-play"><i class="bi bi-play-fill me-1"></i>เล่นอัตโนมัติ</button>
              </div>
              <div class="d-flex align-items-center gap-2">
                <select class="form-select form-select-sm" style="width:auto;" data-role="speed-select">
                  <option value="1300">ช้า</option>
                  <option value="850" selected>ปกติ</option>
                  <option value="400">เร็ว</option>
                </select>
                <span class="badge bg-dark" data-role="anim-counter">Step 0 / 0</span>
              </div>
            </div>
            <div class="border rounded-3 p-2 bg-primary-subtle border-primary-subtle mb-2" data-role="anim-explain"></div>
            <div class="border rounded-3 p-2 bg-light small" style="max-height:130px;overflow-y:auto;" data-role="anim-log"></div>
          </div>

          <div data-role="practice-area" class="d-none">
            <div class="d-flex justify-content-between align-items-center mb-2">
              <span class="badge bg-success fs-6 px-3 py-1" data-role="practice-counter">ขั้นที่ 1</span>
              <button type="button" class="btn btn-sm btn-outline-secondary" data-role="btn-practice-reset">
                <i class="bi bi-arrow-counterclockwise me-1"></i>เริ่มฝึกใหม่
              </button>
            </div>
            <div class="border rounded-3 p-3 bg-white mb-2" data-role="practice-stage"></div>
            <div class="border rounded-3 p-3 bg-success-subtle border-success-subtle" data-role="practice-form-box"></div>
            <div data-role="practice-feedback"></div>
          </div>
        </div>
      </div>
    `;

    function bindInputBar() {
      const inpBar = root.querySelector('[data-role="input-bar"]');
      if (!inpBar) return;
      inpBar.querySelector('[data-role="btn-apply-data"]')?.addEventListener('click', () => {
        if (state.algoType === 'leap_year') {
          const eraEl = inpBar.querySelector('[data-role="leap-era"]');
          const yEl = inpBar.querySelector('[data-role="leap-year-input"]');
          const yVal = parseInt(yEl?.value || '2024', 10);
          if (!Number.isFinite(yVal) || yVal < 1) {
            alert('กรุณากรอกปีเป็นตัวเลขที่ถูกต้อง');
            return;
          }
          state.leapEra = eraEl?.value === 'BE' ? 'BE' : 'CE';
          state.leapYear = yVal;
        } else {
          const arrEl = inpBar.querySelector('[data-role="arr-input"]');
          const parsed = parseNumberArray(arrEl?.value, false);
          if (!parsed) {
            alert('กรุณากรอกตัวเลขอย่างน้อย 3 ตัว คั่นด้วยจุลภาค');
            return;
          }
          state.arr = parsed;
          const tEl = inpBar.querySelector('[data-role="target-input"]');
          if (tEl) {
            const tv = Number(tEl.value);
            if (!Number.isFinite(tv)) {
              alert('กรุณากรอกค่าเป้าหมายเป็นตัวเลข');
              return;
            }
            state.target = tv;
          }
          const dirEl = inpBar.querySelector('[data-role="sort-dir"]');
          if (dirEl) state.asc = (dirEl.value !== 'desc');
          const midEl = inpBar.querySelector('[data-role="mid-round"]');
          if (midEl) state.midRound = (midEl.value === 'floor') ? 'floor' : 'ceil';
        }
        rebuildSteps();
        renderStageAndControls();
        trackAnimOnce();
      });

      inpBar.querySelector('[data-role="mid-round"]')?.addEventListener('change', (e) => {
        state.midRound = (e.target.value === 'floor') ? 'floor' : 'ceil';
        rebuildSteps();
        renderStageAndControls();
        trackAnimOnce();
      });

      inpBar.querySelector('[data-role="btn-random-data"]')?.addEventListener('click', () => {
        if (state.algoType === 'leap_year') {
          const samplesCE = [1900, 2000, 2020, 2023, 2024, 2100, 2028, 1996, 2025];
          const ce = samplesCE[randomInt(0, samplesCE.length - 1)];
          state.leapEra = Math.random() < 0.5 ? 'BE' : 'CE';
          state.leapYear = state.leapEra === 'BE' ? ce + 543 : ce;
        } else {
          const cnt = randomInt(5, 8);
          state.arr = generateRandomArray(cnt, false);
          if (meta.kind === 'search') {
            state.target = Math.random() < 0.72
              ? state.arr[randomInt(0, state.arr.length - 1)]
              : randomInt(1, 95);
          }
        }
        inpBar.innerHTML = renderInputBar();
        bindInputBar();
        rebuildSteps();
        renderStageAndControls();
        trackAnimOnce();
      });
    }

    bindInputBar();
    rebuildSteps();
    renderStageAndControls();

    root.querySelector('[data-role="mode-anim"]')?.addEventListener('click', () => {
      state.mode = 'animate';
      renderStageAndControls();
    });
    root.querySelector('[data-role="mode-practice"]')?.addEventListener('click', () => {
      stopAuto();
      state.mode = 'practice';
      renderStageAndControls();
    });
    root.querySelector('[data-role="btn-reset"]')?.addEventListener('click', () => {
      stopAuto();
      state.animIdx = 0;
      renderStageAndControls();
    });
    root.querySelector('[data-role="btn-prev"]')?.addEventListener('click', () => {
      stopAuto();
      state.animIdx = Math.max(0, state.animIdx - 1);
      renderStageAndControls();
    });
    root.querySelector('[data-role="btn-next"]')?.addEventListener('click', () => {
      stopAuto();
      state.animIdx = Math.min(state.steps.length - 1, state.animIdx + 1);
      renderStageAndControls();
      trackAnimOnce();
    });
    root.querySelector('[data-role="btn-play"]')?.addEventListener('click', () => {
      if (state.timer) {
        stopAuto();
        return;
      }
      trackAnimOnce();
      if (state.animIdx >= state.steps.length - 1) {
        state.animIdx = 0;
      }
      const playBtn = root.querySelector('[data-role="btn-play"]');
      if (playBtn) playBtn.innerHTML = '<i class="bi bi-pause-fill me-1"></i>หยุดชั่วคราว';
      state.timer = setInterval(() => {
        if (state.animIdx < state.steps.length - 1) {
          state.animIdx += 1;
          renderStageAndControls();
        } else {
          stopAuto();
        }
      }, state.speedMs);
    });
    root.querySelector('[data-role="speed-select"]')?.addEventListener('change', (e) => {
      state.speedMs = parseInt(e.target.value || '850', 10) || 850;
      if (state.timer) {
        stopAuto();
        root.querySelector('[data-role="btn-play"]')?.click();
      }
    });
    root.querySelector('[data-role="btn-practice-reset"]')?.addEventListener('click', () => {
      state.practiceIdx = firstPracticeIdx();
      renderPracticeStep();
    });
  }

  window.initAlgoInteractiveLabs = function () {
    document.querySelectorAll('[data-algo-lab]').forEach(el => {
      if ((el.dataset.algoType || '').trim().startsWith('clang_')) return;
      if (el.dataset.initialized === '1') return;
      el.dataset.initialized = '1';
      setupLabInstance(el);
    });
  };

  window.renderAlgoLabInto = function (el, algoKey) {
    if (!el) return;
    el.dataset.initialized = '1';
    setupLabInstance(el, algoKey);
  };

  document.addEventListener('DOMContentLoaded', window.initAlgoInteractiveLabs);
})();
