"""
CLANG Semester 1 Interactive Multi-Part Worksheets: Lessons 14–18 (Loops)
clang_14 (510 while), clang_15 (520 do while), clang_16 (521 break continue),
clang_17 (530 for), clang_18 (531 nested statement)
"""
import random
from .clang_worksheets import register_clang_worksheet
from .clang_worksheets_p1 import _make_video_quiz, _shuffled_not_equal


# =============================================================================
# Lesson 14: 510 while statement (clang_14)
# =============================================================================
_L14_VIDEO_POOL = [
    {
        'q': 'ลูป while (เงื่อนไข) ตรวจสอบเงื่อนไขเมื่อใด?',
        'choices': [(True, 'ก่อนเข้าทำงานชุดคำสั่งในลูปทุกครั้ง'), (False, 'หลังทำงานเสร็จ 1 รอบเสมอ'), (False, 'ทำแค่ครั้งเดียวตอนจบโปรแกรม'), (False, 'ไม่ตรวจสอบเงื่อนไข')],
    },
    {
        'q': 'ข้อใดคือองค์ประกอบ 3 ส่วนสำคัญของการวนซ้ำด้วย while?',
        'choices': [(True, 'ค่าเริ่มต้น, เงื่อนไขตรวจซ้ำ, การปรับค่าตัวนับ'), (False, 'Input, Output, Comment'), (False, 'Header, Body, Footer'), (False, 'if, else, return')],
    },
    {
        'q': 'หากลืมปรับค่าตัวนับ (เช่น i++) ภายในลูป while จะเกิดอะไรขึ้น?',
        'choices': [(True, 'เกิด Infinite Loop (วนไม่รู้จบ โปรแกรมค้าง)'), (False, 'โปรแกรมจบเร็วขึ้น'), (False, 'ลูปจะทำแค่ 1 รอบ'), (False, 'คอมไพเลอร์จะเพิ่ม i++ ให้เอง')],
    },
    {
        'q': 'หากเงื่อนไขของ while เป็นเท็จตั้งแต่รอบแรก ลูปจะทำงานกี่รอบ?',
        'choices': [(True, '0 รอบ (ไม่เข้าลูปเลย)'), (False, '1 รอบเสมอ'), (False, 'วนไม่รู้จบ'), (False, '2 รอบ')],
    },
    {
        'q': 'คำสั่ง while ในการพิมพ์เลขคี่ 1, 3, 5, ..., 19 ควรปรับค่า i อย่างไร?',
        'choices': [(True, 'i += 2;'), (False, 'i++;'), (False, 'i -= 2;'), (False, 'i *= 2;')],
    },
]


@register_clang_worksheet('clang_14')
def build_clang_14(variant_index, prev_challenge=None):
    if variant_index == 0:
        start = random.randint(1, 3)
        step = random.choice([1, 2])
        vals = [start + k * step for k in range(4)]
        end_val = vals[-1]
        steps_trace = []
        s_acc = 0
        for r_idx, v in enumerate(vals, start=1):
            s_acc += v
            steps_trace.append({
                'id': f'r{r_idx}',
                'line_label': f'หลังจบรอบที่ {r_idx}',
                '_values': {'i': v + step, 'sum': s_acc},
            })
        return {
            'title': 'กิจกรรมที่ 14: 510 while statement',
            'parts': [
                _make_video_quiz('p_vq', _L14_VIDEO_POOL, count=2),
                {
                    'id': 'p_vt', 'type': 'var_trace',
                    'title': 'ตารางไล่ลูป while สะสมผลรวม',
                    'prompt': 'กรอกค่าตัวแปร i และ sum หลังจากจบรอบที่ 1–4',
                    'code_lines': [
                        f'int i = {start}, sum = 0;',
                        f'while (i <= {end_val}) {{',
                        '    sum += i;',
                        f'    i += {step};',
                        '}',
                    ],
                    'variables': ['i', 'sum'],
                    'steps': steps_trace,
                },
            ],
        }

    if variant_index == 1:
        limit = random.choice([4, 5, 6])
        steps = [
            {'id': 'w1', 'text': 'int i = 1;'},
            {'id': 'w2', 'text': f'while (i <= {limit}) {{'},
            {'id': 'w3', 'text': '    printf("%d ", i);'},
            {'id': 'w4', 'text': '    i++;'},
            {'id': 'w5', 'text': '}'},
        ]
        correct = [x['id'] for x in steps]
        return {
            'title': 'กิจกรรมที่ 14: 510 while statement',
            'parts': [
                _make_video_quiz('p_vq', _L14_VIDEO_POOL, count=3),
                {
                    'id': 'p_ord', 'type': 'order_steps', 'is_code': True,
                    'title': f'เรียงบล็อกโค้ด while พิมพ์เลข 1..{limit}',
                    'prompt': 'จัดลำดับบรรทัดโค้ดทั้ง 5 บรรทัดให้ทำงานครบและไม่เป็น Infinite Loop',
                    'items': _shuffled_not_equal(steps, correct),
                    '_correct_order': correct,
                },
            ],
        }

    n_a = random.choice([4, 5, 6])
    return {
        'title': 'กิจกรรมที่ 14: 510 while statement',
        'parts': [
            _make_video_quiz('p_vq', _L14_VIDEO_POOL, count=2),
            {
                'id': 'p_bug', 'type': 'fix_bug',
                'title': 'ล่าบั๊กลูป while ไม่รู้จบ (3 จุด)',
                'prompt': 'แก้ไขบรรทัดสีแดงให้พิมพ์เลข 1 ถึง 5 ได้ถูกต้อง',
                'lines': [
                    {'no': 1, 'code': 'int i = 1;', 'editable': False},
                    {'no': 2, 'code': 'while (i <= 5); {', 'editable': True, 'hint': 'ลบ ; หลังวงเล็บ while', '_answer': 'while (i <= 5) {'},
                    {'no': 3, 'code': '    printf("%d ", i);', 'editable': False},
                    {'no': 4, 'code': '    i--;', 'editable': True, 'hint': 'ต้องเพิ่มค่า i ขึ้นด้วย i++', '_answer': '    i++;', '_accept': ['++i;', 'i += 1;', 'i = i + 1;']},
                    {'no': 5, 'code': '}', 'editable': False},
                    {'no': 6, 'code': 'printf("END")', 'editable': True, 'hint': 'ลืมเซมิโคลอน ; ปิดท้ายคำสั่ง', '_answer': 'printf("END");'},
                ],
            },
            {
                'id': 'p_to', 'type': 'trace_output',
                'title': 'นับจำนวนรอบของลูป while',
                'prompt': 'ตอบจำนวนรอบที่ลูปทำงานจริง',
                'code_lines': [
                    f'int i = 1; while (i <= {n_a}) {{ i++; }}',
                    'int j = 10; while (j <= 5) { j++; }',
                ],
                'questions': [
                    {'id': 'q1', 'label': f'ลูป i (เริ่ม 1, เงื่อนไข i <= {n_a}) ทำงานกี่รอบ?', 'input_type': 'number', '_answer': n_a},
                    {'id': 'q2', 'label': 'ลูป j (เริ่ม 10, เงื่อนไข j <= 5) ทำงานกี่รอบ?', 'input_type': 'number', '_answer': 0},
                ],
            },
        ],
    }


# =============================================================================
# Lesson 15: 520 do while statement (clang_15)
# =============================================================================
_L15_VIDEO_POOL = [
    {
        'q': 'ความแตกต่างที่สำคัญที่สุดระหว่าง while กับ do...while คือข้อใด?',
        'choices': [(True, 'do...while ทำก่อน 1 รอบแล้วค่อยตรวจเงื่อนไข จึงทำงานอย่างน้อย 1 รอบเสมอ'), (False, 'while ทำงานอย่างน้อย 1 รอบเสมอ'), (False, 'do...while ใช้กับตัวเลขทศนิยมเท่านั้น'), (False, 'ทั้งสองแบบเหมือนกันทุกประการ')],
    },
    {
        'q': 'สถานการณ์ใดเหมาะสมที่สุดกับการเลือกใช้ do...while?',
        'choices': [(True, 'แสดงเมนูหรือรับรหัสผ่านจากผู้ใช้ที่ต้องทำอย่างน้อย 1 ครั้งก่อนตรวจซ้ำ'), (False, 'คำนวณ 2 + 2 ครั้งเดียว'), (False, 'ประกาศตัวแปร'), (False, 'นำเข้า stdio.h')],
    },
    {
        'q': 'โครงสร้าง do { ... } while (เงื่อนไข); มีจุดที่ต้องระวังเป็นพิเศษตรงใด?',
        'choices': [(True, 'ต้องใส่เซมิโคลอน ; ปิดท้ายหลัง while (เงื่อนไข); เสมอ'), (False, 'ห้ามใส่ ; ท้าย while'), (False, 'ต้องใส่ ; หลังคำว่า do'), (False, 'ห้ามใช้ปีกกา { }')],
    },
    {
        'q': 'หากกำหนด int i = 10; แล้วเข้า do { printf("%d", i); i++; } while (i <= 5); จะพิมพ์เลขใด?',
        'choices': [(True, '10 (ทำงาน 1 รอบ)'), (False, 'ไม่พิมพ์อะไรเลย'), (False, '1 2 3 4 5'), (False, 'พิมพ์วนไม่รู้จบ')],
    },
    {
        'q': 'ถ้า i = 10 และใช้ while (i <= 5) แทน do...while ลูปจะทำงานกี่รอบ?',
        'choices': [(True, '0 รอบ'), (False, '1 รอบ'), (False, '5 รอบ'), (False, '10 รอบ')],
    },
]


@register_clang_worksheet('clang_15')
def build_clang_15(variant_index, prev_challenge=None):
    if variant_index == 0:
        big = random.randint(10, 20)
        k = random.choice([3, 4])
        return {
            'title': 'กิจกรรมที่ 15: 520 do while statement',
            'parts': [
                _make_video_quiz('p_vq', _L15_VIDEO_POOL, count=2),
                {
                    'id': 'p_to', 'type': 'trace_output',
                    'title': 'เปรียบเทียบ while vs do...while',
                    'prompt': 'ตอบจำนวนรอบและค่าสุดท้ายของตัวแปร',
                    'code_lines': [
                        f'// ชุดที่ 1: i = {big}',
                        f'while (i <= 5) {{ i++; }}',
                        f'do {{ i++; }} while (i <= 5);',
                        f'// ชุดที่ 2: x = 1',
                        f'do {{ x++; }} while (x <= {k});',
                    ],
                    'questions': [
                        {'id': 'q1', 'label': f'while (i <= 5) เมื่อ i={big} ทำงานกี่รอบ?', 'input_type': 'number', '_answer': 0},
                        {'id': 'q2', 'label': f'do...while (i <= 5) เมื่อ i={big} ทำงานกี่รอบ?', 'input_type': 'number', '_answer': 1},
                        {'id': 'q3', 'label': f'หลัง do...while เมื่อ i={big} ค่า i สุดท้ายคือ?', 'input_type': 'number', '_answer': big + 1},
                        {'id': 'q4', 'label': f'ชุดที่ 2 (x เริ่ม 1, while x <= {k}): ทำงานกี่รอบ?', 'input_type': 'number', '_answer': k},
                    ],
                },
            ],
        }

    if variant_index == 1:
        lim = random.choice([3, 4, 5])
        steps = [
            {'id': 'd1', 'text': 'int i = 1;'},
            {'id': 'd2', 'text': 'do {'},
            {'id': 'd3', 'text': '    printf("%d ", i);'},
            {'id': 'd4', 'text': '    i++;'},
            {'id': 'd5', 'text': f'}} while (i <= {lim});'},
        ]
        correct = [x['id'] for x in steps]
        return {
            'title': 'กิจกรรมที่ 15: 520 do while statement',
            'parts': [
                _make_video_quiz('p_vq', _L15_VIDEO_POOL, count=3),
                {
                    'id': 'p_ord', 'type': 'order_steps', 'is_code': True,
                    'title': 'เรียงโครงสร้าง do...while ให้ถูกต้อง',
                    'prompt': 'เรียงบรรทัดโค้ดทั้ง 5 บรรทัดให้ครบถ้วน',
                    'items': _shuffled_not_equal(steps, correct),
                    '_correct_order': correct,
                },
                {
                    'id': 'p_fb', 'type': 'fill_blank', 'normalize': 'code',
                    'title': 'เติมคำสำคัญโครงสร้าง do...while',
                    'prompt': 'คลิกชิปเพื่อเติมคำสำคัญที่หายไป',
                    'word_bank': ['do', 'while', ';'],
                    'code_lines': [
                        '{{b1}} {',
                        '    i++;',
                        '} {{b2}} (i <= 5){{b3}}',
                    ],
                    'blanks': [
                        {'id': 'b1', 'placeholder': '?', '_answer': 'do'},
                        {'id': 'b2', 'placeholder': '?', '_answer': 'while'},
                        {'id': 'b3', 'placeholder': '?', '_answer': ';'},
                    ],
                },
            ],
        }

    return {
        'title': 'กิจกรรมที่ 15: 520 do while statement',
        'parts': [
            _make_video_quiz('p_vq', _L15_VIDEO_POOL, count=3),
            {
                'id': 'p_bug', 'type': 'fix_bug',
                'title': 'ล่าบั๊ก do...while (3 จุด)',
                'prompt': 'แก้ไขบรรทัดสีแดงให้พิมพ์เลข 1 ถึง 5 ได้ถูกต้อง',
                'lines': [
                    {'no': 1, 'code': 'int i = 1;', 'editable': False},
                    {'no': 2, 'code': 'do {', 'editable': False},
                    {'no': 3, 'code': '    printf("%d", i)', 'editable': True, 'hint': 'ลืมเซมิโคลอน ; ปิดท้าย printf', '_answer': '    printf("%d", i);'},
                    {'no': 4, 'code': '    i--;', 'editable': True, 'hint': 'ต้องเพิ่มค่า i ด้วย i++', '_answer': '    i++;', '_accept': ['++i;', 'i += 1;', 'i = i + 1;']},
                    {'no': 5, 'code': '} while (i <= 5)', 'editable': True, 'hint': 'ลืมเซมิโคลอน ; หลัง while(...);', '_answer': '} while (i <= 5);'},
                ],
            },
        ],
    }


# =============================================================================
# Lesson 16: 521 break continue (clang_16)
# =============================================================================
_L16_VIDEO_POOL = [
    {
        'q': 'คำสั่ง break ภายในลูปทำหน้าที่อะไร?',
        'choices': [(True, 'หยุดและออกจากลูปทันที ไม่ทำรอบที่เหลืออีก'), (False, 'ข้ามรอบปัจจุบันไปรอบถัดไป'), (False, 'เริ่มนับ i ใหม่จาก 1'), (False, 'ลบตัวแปรทั้งหมด')],
    },
    {
        'q': 'คำสั่ง continue ภายในลูปทำหน้าที่อะไร?',
        'choices': [(True, 'ข้ามคำสั่งที่เหลือของรอบปัจจุบัน แล้วไปเริ่มตรวจเงื่อนไขรอบถัดไป'), (False, 'ออกจากลูปทันที'), (False, 'ปิดโปรแกรมทันที'), (False, 'ทำงานซ้ำรอบเดิม')],
    },
    {
        'q': 'จาก for(i=1;i<=10;i++){ if(i==4) continue; if(i==7) break; printf("%d ", i); } จะแสดงเลขใด?',
        'choices': [(True, '1 2 3 5 6'), (False, '1 2 3 4 5 6 7'), (False, '1 2 3 5 6 8 9 10'), (False, '1 2 3')],
    },
    {
        'q': 'กรณีรับค่าจากผู้ใช้ใน while(1) และต้องการออกเมื่อผู้ใช้พิมพ์ 0 ควรใช้คำสั่งใด?',
        'choices': [(True, 'if (num == 0) break;'), (False, 'if (num == 0) continue;'), (False, 'if (num = 0) break;'), (False, 'while (num == 0);')],
    },
    {
        'q': 'หากในลูปมีคำสั่ง if (i == 3) continue; เลขใดจะไม่ถูกพิมพ์ออกหน้าจอ?',
        'choices': [(True, 'เลข 3 เท่านั้น'), (False, 'เลข 3 และเลขที่มากกว่า 3 ทั้งหมด'), (False, 'ทุกเลขยกเว้น 3'), (False, 'ไม่มีเลขถูกข้าม')],
    },
]


@register_clang_worksheet('clang_16')
def build_clang_16(variant_index, prev_challenge=None):
    if variant_index == 0:
        skip_v = random.choice([2, 3, 4])
        stop_v = random.choice([5, 6, 7])
        printed = [i for i in range(1, stop_v) if i != skip_v]
        return {
            'title': 'กิจกรรมที่ 16: 521 break continue',
            'parts': [
                _make_video_quiz('p_vq', _L16_VIDEO_POOL, count=2),
                {
                    'id': 'p_to', 'type': 'trace_output',
                    'title': 'ทายผลลัพธ์เมื่อมี continue และ break',
                    'prompt': 'ดูโค้ดด้านซ้ายแล้วตอบคำถามทั้ง 4 ข้อ',
                    'code_lines': [
                        'for (int i = 1; i <= 8; i++) {',
                        f'    if (i == {skip_v}) continue;',
                        f'    if (i == {stop_v}) break;',
                        '    printf("%d ", i);',
                        '}',
                    ],
                    'questions': [
                        {'id': 'q1', 'label': 'เลขใดถูกข้ามด้วย continue?', 'input_type': 'number', '_answer': skip_v},
                        {'id': 'q2', 'label': 'เลขใดทำให้ลูปหยุดด้วย break?', 'input_type': 'number', '_answer': stop_v},
                        {'id': 'q3', 'label': 'มีตัวเลขถูกพิมพ์ออกหน้าจอทั้งหมดกี่ตัว?', 'input_type': 'number', '_answer': len(printed)},
                        {'id': 'q4', 'label': 'ตัวเลขสุดท้ายที่ถูกพิมพ์ออกหน้าจอคือ?', 'input_type': 'number', '_answer': printed[-1]},
                    ],
                },
            ],
        }

    if variant_index == 1:
        skip_v = random.choice([2, 3])
        stop_v = random.choice([5, 6])
        out_str = ' '.join(str(i) for i in range(1, stop_v) if i != skip_v)
        return {
            'title': 'กิจกรรมที่ 16: 521 break continue',
            'parts': [
                _make_video_quiz('p_vq', _L16_VIDEO_POOL, count=3),
                {
                    'id': 'p_fb', 'type': 'fill_blank', 'normalize': 'code',
                    'title': f'เติมคำสั่งให้ได้ Output: {out_str}',
                    'prompt': f'เติม continue, break และตัวเลขให้หน้าจอแสดง "{out_str}"',
                    'word_bank': ['continue', 'break', str(skip_v), str(stop_v)],
                    'code_lines': [
                        'for (int i = 1; i <= 8; i++) {',
                        '    if (i == {{b1}}) {{b2}}; // ข้ามเลขนี้',
                        '    if (i == {{b3}}) {{b4}}; // หยุดที่เลขนี้',
                        '    printf("%d ", i);',
                        '}',
                    ],
                    'blanks': [
                        {'id': 'b1', 'placeholder': '?', '_answer': str(skip_v)},
                        {'id': 'b2', 'placeholder': '?', '_answer': 'continue'},
                        {'id': 'b3', 'placeholder': '?', '_answer': str(stop_v)},
                        {'id': 'b4', 'placeholder': '?', '_answer': 'break'},
                    ],
                },
            ],
        }

    skip_v = random.choice([2, 3])
    stop_v = random.choice([4, 5])
    items = []
    for i in range(1, 7):
        if i == skip_v:
            cat = 'skip'
        elif i >= stop_v:
            cat = 'stop'
        else:
            cat = 'print'
        items.append({'id': f'i{i}', 'text': f'i = {i}', '_cat': cat})
    random.shuffle(items)
    return {
        'title': 'กิจกรรมที่ 16: 521 break continue',
        'parts': [
            _make_video_quiz('p_vq', _L16_VIDEO_POOL, count=2),
            {
                'id': 'p_cls', 'type': 'classify',
                'title': f'แยกสถานะแต่ละรอบ (continue ที่ {skip_v}, break ที่ {stop_v})',
                'prompt': 'สำหรับลูป for (i = 1; i <= 6; i++) จัดกลุ่มค่า i ทั้ง 6 รอบให้ถูกต้อง',
                'categories': [
                    {'id': 'print', 'label': 'ถูกพิมพ์ออกหน้าจอ'},
                    {'id': 'skip', 'label': 'ถูกข้าม (continue)'},
                    {'id': 'stop', 'label': 'หยุด / ไม่ได้ทำ (break)'},
                ],
                'items': items,
            },
        ],
    }


# =============================================================================
# Lesson 17: 530 for statement (clang_17)
# =============================================================================
_L17_VIDEO_POOL = [
    {
        'q': 'ส่วนที่ 1 (Initialization) ใน for (ส่วน1; ส่วน2; ส่วน3) ทำงานกี่ครั้ง?',
        'choices': [(True, 'ทำเพียง 1 ครั้งตอนเริ่มต้นก่อนเข้าลูป'), (False, 'ทำทุกรอบที่วนซ้ำ'), (False, 'ทำตอนจบลูป'), (False, 'ไม่ทำงานเลย')],
    },
    {
        'q': 'ส่วนที่ 2 (Condition) ในคำสั่ง for ใช้ทำหน้าที่ใด?',
        'choices': [(True, 'ตรวจสอบเงื่อนไขก่อนเข้าทำงานในทุกรอบ'), (False, 'กำหนดค่าเริ่มต้น'), (False, 'เพิ่มค่าตัวนับหลังจบรอบ'), (False, 'แสดงผลออกหน้าจอ')],
    },
    {
        'q': 'ส่วนที่ 3 (Update) ในคำสั่ง for จะทำงานเมื่อใด?',
        'choices': [(True, 'หลังทำงานคำสั่งภายในปีกกาของแต่ละรอบเสร็จแล้ว'), (False, 'ก่อนเริ่มต้นลูป'), (False, 'เมื่อออกจากลูปแล้ว'), (False, 'แทนที่เงื่อนไข')],
    },
    {
        'q': 'เครื่องหมายใดใช้คั่นระหว่าง 3 ส่วนภายในวงเล็บของ for (...)?',
        'choices': [(True, 'เซมิโคลอน ( ; )'), (False, 'จุลภาค ( , )'), (False, 'โคลอน ( : )'), (False, 'ขีดล่าง ( _ )')],
    },
    {
        'q': 'ข้อใดคือข้อดีของ for เมื่อเทียบกับ while ในงานที่รู้จำนวนรอบแน่นอน?',
        'choices': [(True, 'รวมค่าเริ่มต้น เงื่อนไข และตัวปรับค่าไว้บรรทัดเดียว อ่านง่ายและลืมเพิ่มตัวนับยาก'), (False, 'ทำงานได้เฉพาะกับเลขคู่'), (False, 'ไม่ต้องใช้ตัวแปรนับรอบ'), (False, 'ไม่ต้องใส่ปีกกาแม้มีหลายคำสั่ง')],
    },
]


@register_clang_worksheet('clang_17')
def build_clang_17(variant_index, prev_challenge=None):
    if variant_index == 0:
        preset = random.choice([
            (2, 10, 2, '2 4 6 8 10'),
            (1, 9, 2, '1 3 5 7 9'),
            (3, 12, 3, '3 6 9 12'),
        ])
        start, end_v, step, out_lbl = preset
        return {
            'title': 'กิจกรรมที่ 17: 530 for statement',
            'parts': [
                _make_video_quiz('p_vq', _L17_VIDEO_POOL, count=2),
                {
                    'id': 'p_fb', 'type': 'fill_blank', 'normalize': 'code',
                    'title': f'เติม 3 ส่วนของ for ให้ได้ Output: {out_lbl}',
                    'prompt': f'คลิกชิปเพื่อเติมให้ลูปพิมพ์ "{out_lbl}" ออกทางหน้าจอ',
                    'word_bank': [str(start), str(end_v), str(step), '1', '10'],
                    'code_lines': [
                        'for (int i = {{b1}}; i <= {{b2}}; i += {{b3}}) {',
                        '    printf("%d ", i);',
                        '}',
                    ],
                    'blanks': [
                        {'id': 'b1', 'placeholder': 'เริ่ม', '_answer': str(start)},
                        {'id': 'b2', 'placeholder': 'สิ้นสุด', '_answer': str(end_v)},
                        {'id': 'b3', 'placeholder': 'เพิ่มทีละ', '_answer': str(step)},
                    ],
                },
            ],
        }

    if variant_index == 1:
        start = random.randint(1, 3)
        step = random.choice([1, 2])
        vals = [start + k * step for k in range(4)]
        end_v = vals[-1]
        acc = 0
        steps_trace = []
        for idx, v in enumerate(vals, start=1):
            acc += v
            steps_trace.append({
                'id': f'f{idx}',
                'line_label': f'จบรอบที่ {idx} (i={v})',
                '_values': {'i': v + step, 'sum': acc},
            })
        return {
            'title': 'กิจกรรมที่ 17: 530 for statement',
            'parts': [
                _make_video_quiz('p_vq', _L17_VIDEO_POOL, count=2),
                {
                    'id': 'p_vt', 'type': 'var_trace',
                    'title': 'ตารางไล่ลูป for สะสมผลรวม',
                    'prompt': 'กรอกค่า i (หลัง Update i+=step) และค่า sum หลังจบแต่ละรอบ',
                    'code_lines': [
                        'int sum = 0;',
                        f'for (int i = {start}; i <= {end_v}; i += {step}) {{',
                        '    sum += i;',
                        '}',
                    ],
                    'variables': ['i', 'sum'],
                    'steps': steps_trace,
                },
            ],
        }

    n_k = random.choice([3, 4, 5])
    return {
        'title': 'กิจกรรมที่ 17: 530 for statement',
        'parts': [
            _make_video_quiz('p_vq', _L17_VIDEO_POOL, count=2),
            {
                'id': 'p_bug', 'type': 'fix_bug',
                'title': 'ล่าบั๊กคำสั่ง for (3 จุด)',
                'prompt': 'แก้ไขบรรทัดสีแดงให้พิมพ์เลข 1 ถึง 5 ได้ถูกต้อง',
                'lines': [
                    {'no': 1, 'code': 'for (int i = 1, i <= 5, i++) {', 'editable': True, 'hint': 'ใช้ ; คั่น 3 ส่วน ไม่ใช่ ,', '_answer': 'for (int i = 1; i <= 5; i++) {', '_accept': ['for (int i = 1; i <= 5; ++i) {', 'for (int i = 1; i <= 5; i += 1) {']},
                    {'no': 2, 'code': '    printf("%d", i)', 'editable': True, 'hint': 'ลืมเซมิโคลอน ; ปิดท้ายคำสั่ง', '_answer': '    printf("%d", i);'},
                    {'no': 3, 'code': '}', 'editable': False},
                    {'no': 4, 'code': 'printf("DONE")', 'editable': True, 'hint': 'ลืมเซมิโคลอน ; ปิดท้ายคำสั่ง', '_answer': 'printf("DONE");'},
                ],
            },
            {
                'id': 'p_to', 'type': 'trace_output',
                'title': 'คำนวณผลรวมและจำนวนรอบ',
                'prompt': 'ตอบเป็นตัวเลขให้ถูกต้อง',
                'code_lines': [
                    f'int sum = 0; for (int i = 1; i <= {n_k}; i++) sum += i;',
                ],
                'questions': [
                    {'id': 'q1', 'label': f'ลูปทำงานทั้งหมดกี่รอบ?', 'input_type': 'number', '_answer': n_k},
                    {'id': 'q2', 'label': f'ค่า sum สุดท้าย (1+...+{n_k}) คือ?', 'input_type': 'number', '_answer': n_k * (n_k + 1) // 2},
                ],
            },
        ],
    }


# =============================================================================
# Lesson 18: 531 nested statement (clang_18)
# =============================================================================
_L18_VIDEO_POOL = [
    {
        'q': 'ใน Nested Loop (ลูปซ้อนลูป) เมื่อลูปนอก (Outer) ทำงาน 1 รอบ ลูปใน (Inner) ทำอย่างไร?',
        'choices': [(True, 'ลูปในจะวนทำงานจนครบทุกรอบของตัวเองก่อน แล้วจึงกลับไปเพิ่มรอบลูปนอก'), (False, 'ลูปในทำงานเพียง 1 รอบแล้วจบโปรแกรม'), (False, 'ลูปนอกจะรอไม่เพิ่มค่าเลย'), (False, 'ทำเฉพาะลูปในโดยไม่สนใจลูปนอก')],
    },
    {
        'q': 'หากลูปนอกวน 4 รอบ และลูปในวน 5 รอบ คำสั่งภายในลูปในจะทำงานทั้งหมดกี่ครั้ง?',
        'choices': [(True, '20 ครั้ง (4 × 5)'), (False, '9 ครั้ง (4 + 5)'), (False, '5 ครั้ง'), (False, '4 ครั้ง')],
    },
    {
        'q': 'คำสั่ง printf("\\n"); หลังจบลูปในมีหน้าที่อะไรในการวาดตารางดาว?',
        'choices': [(True, 'ขึ้นบรรทัดใหม่เมื่อพิมพ์ดาวครบ 1 แถวแล้ว'), (False, 'ลบดาวที่พิมพ์ไป'), (False, 'หยุดลูปทันที'), (False, 'เว้นวรรคระหว่างดาว')],
    },
    {
        'q': 'เงื่อนไขลูปใน for (int j = 1; j <= i; j++) จะวาดรูปดาวลักษณะใด?',
        'choices': [(True, 'รูปสามเหลี่ยมดาว (แถวที่ i มีดาว i ดวง)'), (False, 'รูปสี่เหลี่ยมผืนผ้าเต็ม'), (False, 'ดาวเรียงบรรทัดเดียว'), (False, 'ไม่แสดงดาวเลย')],
    },
    {
        'q': 'ตัวแปรนับรอบของลูปนอกและลูปในควรตั้งชื่ออย่างไร?',
        'choices': [(True, 'ตั้งคนละชื่อกัน เช่น i และ j เพื่อไม่ให้ค่าชนกัน'), (False, 'ต้องตั้งชื่อซ้ำกันเป็น i ทั้งคู่'), (False, 'ห้ามใช้ตัวแปรในลูปใน'), (False, 'ใช้ได้เฉพาะชื่อ x เท่านั้น')],
    },
]


@register_clang_worksheet('clang_18')
def build_clang_18(variant_index, prev_challenge=None):
    if variant_index == 0:
        pattern = random.choice(['rect', 'tri', 'inv_tri'])
        if pattern == 'rect':
            R = random.choice([3, 4])
            C = random.choice([3, 4, 5])
            code = [
                f'for (int i = 1; i <= {R}; i++) {{',
                f'    for (int j = 1; j <= {C}; j++)',
                '        printf("*");',
                '    printf("\\n");',
                '}',
            ]
            exp = [[1 for _ in range(C)] for _ in range(R)]
        elif pattern == 'tri':
            R = random.choice([3, 4])
            C = R
            code = [
                f'for (int i = 1; i <= {R}; i++) {{',
                '    for (int j = 1; j <= i; j++)',
                '        printf("*");',
                '    printf("\\n");',
                '}',
            ]
            exp = [[1 if c <= r else 0 for c in range(C)] for r in range(R)]
        else:
            R = random.choice([3, 4])
            C = R
            code = [
                f'for (int i = 1; i <= {R}; i++) {{',
                f'    for (int j = 1; j <= {R} - i + 1; j++)',
                '        printf("*");',
                '    printf("\\n");',
                '}',
            ]
            exp = [[1 if c < (R - r) else 0 for c in range(C)] for r in range(R)]
        return {
            'title': 'กิจกรรมที่ 18: 531 nested statement',
            'parts': [
                _make_video_quiz('p_vq', _L18_VIDEO_POOL, count=2),
                {
                    'id': 'p_grid', 'type': 'grid_output',
                    'title': 'คลิกวาดตารางดาว * ตามโค้ดลูปซ้อน',
                    'prompt': 'คลิกช่องในตารางด้านขวาให้ตรงกับตำแหน่งที่ printf("*") แสดงผล',
                    'code_lines': code,
                    'rows': R,
                    'cols': C,
                    'symbol': '*',
                    '_expected_grid': exp,
                },
            ],
        }

    if variant_index == 1:
        shape = random.choice(['rect', 'tri'])
        if shape == 'rect':
            R = random.choice([3, 4])
            C = random.choice([4, 5])
            ans_inner = str(C)
            desc_line = f'// เป้าหมาย: สี่เหลี่ยมดาว {R} แถว × {C} คอลัมน์'
            bank = [str(R), str(C), 'i', '*', '\\n']
        else:
            R = random.choice([4, 5])
            ans_inner = 'i'
            desc_line = f'// เป้าหมาย: สามเหลี่ยมดาวสูง {R} แถว (แถวที่ i มี i ดวง)'
            bank = [str(R), 'i', 'j', '*', '\\n']
        return {
            'title': 'กิจกรรมที่ 18: 531 nested statement',
            'parts': [
                _make_video_quiz('p_vq', _L18_VIDEO_POOL, count=2),
                {
                    'id': 'p_fb', 'type': 'fill_blank', 'normalize': 'code',
                    'title': 'เติมขอบเขตลูปนอกและลูปใน',
                    'prompt': 'คลิกชิปคำสั่งให้โค้ดวาดรูปดาวได้ตรงตามเป้าหมาย',
                    'word_bank': bank,
                    'code_lines': [
                        desc_line,
                        'for (int i = 1; i <= {{b1}}; i++) {',
                        '    for (int j = 1; j <= {{b2}}; j++)',
                        '        printf("{{b3}}");',
                        '    printf("\\n");',
                        '}',
                    ],
                    'blanks': [
                        {'id': 'b1', 'placeholder': '?', '_answer': str(R)},
                        {'id': 'b2', 'placeholder': '?', '_answer': ans_inner},
                        {'id': 'b3', 'placeholder': '?', '_answer': '*'},
                    ],
                },
            ],
        }

    R = random.randint(3, 5)
    C = random.randint(3, 6)
    return {
        'title': 'กิจกรรมที่ 18: 531 nested statement',
        'parts': [
            _make_video_quiz('p_vq', _L18_VIDEO_POOL, count=2),
            {
                'id': 'p_to', 'type': 'trace_output',
                'title': 'คำนวณจำนวนรอบของลูปซ้อน',
                'prompt': 'ตอบจำนวนครั้งที่คำสั่งแต่ละบรรทัดทำงาน',
                'code_lines': [
                    f'// สี่เหลี่ยม: R={R}, C={C}',
                    f'for (i = 1; i <= {R}; i++) {{',
                    f'    for (j = 1; j <= {C}; j++) printf("*");',
                    '    printf("\\n");',
                    '}',
                    f'// สามเหลี่ยม: i=1..{R}, j=1..i',
                ],
                'questions': [
                    {'id': 'q1', 'label': f'สี่เหลี่ยม {R}×{C}: printf("*") ทำงานกี่ครั้ง?', 'input_type': 'number', '_answer': R * C},
                    {'id': 'q2', 'label': f'สี่เหลี่ยม {R}×{C}: printf("\\n") ทำงานกี่ครั้ง?', 'input_type': 'number', '_answer': R},
                    {'id': 'q3', 'label': f'สามเหลี่ยมสูง {R} แถว (j <= i): มีดาวทั้งหมดกี่ดวง?', 'input_type': 'number', '_answer': R * (R + 1) // 2},
                ],
            },
        ],
    }
