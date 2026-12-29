"""
CLANG Semester 1 Interactive Multi-Part Worksheets: Lessons 10–13 (Conditionals)
clang_10 (410 if), clang_11 (420 if else 1), clang_12 (421 if else 2), clang_13 (411 ตัวเชื่อมประโยค)
"""
import random
from .clang_worksheets import register_clang_worksheet
from .clang_worksheets_p1 import _make_video_quiz, _shuffled_not_equal


# =============================================================================
# Lesson 10: 410 if (clang_10)
# =============================================================================
_L10_VIDEO_POOL = [
    {
        'q': 'คำสั่ง if (เงื่อนไข) { ... } จะทำงานชุดคำสั่งภายในปีกกาเมื่อใด?',
        'choices': [(True, 'เมื่อเงื่อนไขเป็นจริง (True / ค่าไม่เท่ากับ 0)'), (False, 'เมื่อเงื่อนไขเป็นเท็จเท่านั้น'), (False, 'ทำงานเสมอทุกครั้ง'), (False, 'ทำงานสลับรอบ')],
    },
    {
        'q': 'ในภาษาซี หากต้องการเปรียบเทียบว่า "a เท่ากับ 10 หรือไม่" ต้องเขียนเงื่อนไขอย่างไร?',
        'choices': [(True, 'a == 10'), (False, 'a = 10'), (False, 'a === 10'), (False, 'a := 10')],
    },
    {
        'q': 'ตัวดำเนินการเปรียบเทียบ "ไม่เท่ากับ" ในภาษาซีคือข้อใด?',
        'choices': [(True, '!='), (False, '<>'), (False, '=='), (False, '=/=')],
    },
    {
        'q': 'ถ้าต้องการตรวจสอบว่าคะแนน score ผ่านเกณฑ์ตั้งแต่ 50 ขึ้นไป ต้องเขียนอย่างไร?',
        'choices': [(True, 'if (score >= 50)'), (False, 'if (score > 50)'), (False, 'if (score <= 50)'), (False, 'if (score == 50)')],
    },
    {
        'q': 'หากเผลอใส่เซมิโคลอน ; หลังวงเล็บ if (score >= 50); จะเกิดผลอย่างไร?',
        'choices': [(True, 'คำสั่ง if จบที่ ; ทำให้บล็อก { } ถัดมาทำงานเสมอโดยไม่สนใจเงื่อนไข'), (False, 'โปรแกรมจะทำงานเร็วขึ้น'), (False, 'ไม่เกิดความแตกต่างใดๆ'), (False, 'โปรแกรมจะข้ามทุกบรรทัดที่เหลือ')],
    },
]


@register_clang_worksheet('clang_10')
def build_clang_10(variant_index, prev_challenge=None):
    if variant_index == 0:
        s1 = random.randint(50, 95)
        s2 = random.randint(10, 49)
        s3 = 50
        s4 = random.randint(30, 48)
        qs = [
            {'id': 'q1', 'label': f'กรณี score = {s1}: แสดงคำว่า PASS หรือไม่?', 'input_type': 'select',
             'options': [{'value': 'yes', 'label': 'แสดง PASS'}, {'value': 'no', 'label': 'ไม่แสดง (ข้ามบล็อก if)'}], '_answer': 'yes'},
            {'id': 'q2', 'label': f'กรณี score = {s2}: แสดงคำว่า PASS หรือไม่?', 'input_type': 'select',
             'options': [{'value': 'yes', 'label': 'แสดง PASS'}, {'value': 'no', 'label': 'ไม่แสดง (ข้ามบล็อก if)'}], '_answer': 'no'},
            {'id': 'q3', 'label': f'กรณี score = {s3}: แสดงคำว่า PASS หรือไม่?', 'input_type': 'select',
             'options': [{'value': 'yes', 'label': 'แสดง PASS'}, {'value': 'no', 'label': 'ไม่แสดง (ข้ามบล็อก if)'}], '_answer': 'yes'},
            {'id': 'q4', 'label': f'กรณี score = {s4}: แสดงคำว่า END หรือไม่?', 'input_type': 'select',
             'options': [{'value': 'yes', 'label': 'แสดง END'}, {'value': 'no', 'label': 'ไม่แสดง END'}], '_answer': 'yes'},
        ]
        return {
            'title': 'กิจกรรมที่ 10: 410 if',
            'parts': [
                _make_video_quiz('p_vq', _L10_VIDEO_POOL, count=2),
                {
                    'id': 'p_to', 'type': 'trace_output',
                    'title': 'ทายเส้นทางการทำงานของ if',
                    'prompt': 'ดูโค้ดด้านซ้ายแล้วตอบผลลัพธ์สำหรับคะแนนแต่ละกรณี',
                    'code_lines': [
                        'if (score >= 50) {',
                        '    printf("PASS\\n");',
                        '}',
                        'printf("END\\n");',
                    ],
                    'questions': qs,
                },
            ],
        }

    parts = [_make_video_quiz('p_vq', _L10_VIDEO_POOL, count=3)]
    if variant_index == 1:
        parts.append({
            'id': 'p_fb', 'type': 'fill_blank', 'normalize': 'code',
            'title': 'เติมตัวดำเนินการเปรียบเทียบในคำสั่ง if',
            'prompt': 'คลิกชิปตัวดำเนินการให้ตรงกับคำอธิบายในคอมเมนต์',
            'word_bank': ['==', '!=', '>=', '<=', '>', '<'],
            'code_lines': [
                'if (a {{b1}} 10)  printf("เท่ากับ 10");',
                'if (b {{b2}} 0)   printf("ไม่เท่ากับ 0");',
                'if (s {{b3}} 50)  printf("ตั้งแต่ 50 ขึ้นไป");',
                'if (t {{b4}} 30)  printf("น้อยกว่า 30");',
            ],
            'blanks': [
                {'id': 'b1', 'placeholder': '?', '_answer': '=='},
                {'id': 'b2', 'placeholder': '?', '_answer': '!='},
                {'id': 'b3', 'placeholder': '?', '_answer': '>='},
                {'id': 'b4', 'placeholder': '?', '_answer': '<'},
            ],
        })
    else:
        parts.append({
            'id': 'p_bug', 'type': 'fix_bug',
            'title': 'ล่าบั๊กคำสั่ง if (4 จุด)',
            'prompt': 'แก้ไขบรรทัดสีแดงให้ถูกต้องตามหลักภาษาซี',
            'lines': [
                {'no': 1, 'code': 'int x = 10, score = 60;', 'editable': False},
                {'no': 2, 'code': 'if (x = 10)', 'editable': True, 'hint': 'ใช้ == เพื่อเปรียบเทียบความเท่ากัน', '_answer': 'if (x == 10)', '_accept': ['if (10 == x)']},
                {'no': 3, 'code': 'if (score >= 50);', 'editable': True, 'hint': 'ลบเครื่องหมาย ; ท้าย if', '_answer': 'if (score >= 50)'},
                {'no': 4, 'code': 'if score > 0', 'editable': True, 'hint': 'ต้องครอบเงื่อนไขด้วยวงเล็บ ( )', '_answer': 'if (score > 0)'},
                {'no': 5, 'code': 'printf("PASS")', 'editable': True, 'hint': 'ลืมเซมิโคลอน ; ปิดท้ายคำสั่ง', '_answer': 'printf("PASS");'},
            ],
        })
    return {'title': 'กิจกรรมที่ 10: 410 if', 'parts': parts}


# =============================================================================
# Lesson 11: 420 if else 1 (clang_11)
# =============================================================================
_L11_VIDEO_POOL = [
    {
        'q': 'คำสั่ง if...else แตกต่างจาก if เดี่ยวอย่างไร?',
        'choices': [(True, 'if...else มี 2 ทางเลือกชัดเจน (ทำ if เมื่อจริง หรือทำ else เมื่อเท็จ)'), (False, 'if...else ใช้ตรวจสอบซ้ำหลายรอบเหมือนลูป'), (False, 'if...else ทำงานทั้ง 2 บล็อกพร้อมกัน'), (False, 'ไม่มีความแตกต่าง')],
    },
    {
        'q': 'เงื่อนไขใดใช้ตรวจสอบว่าจำนวนเต็ม n เป็น "เลขคู่" ได้ถูกต้อง?',
        'choices': [(True, 'n % 2 == 0'), (False, 'n / 2 == 0'), (False, 'n % 2 == 1'), (False, 'n * 2 == 0')],
    },
    {
        'q': 'ข้อใดกล่าวถึงคำสั่ง else ได้ถูกต้อง?',
        'choices': [(True, 'ห้ามเขียนเงื่อนไขต่อท้าย else และไม่ต้องใส่ ; หลัง else'), (False, 'ต้องเขียนเงื่อนไขต่อท้าย else ทุกครั้ง'), (False, 'ต้องใส่ ; หลัง else เสมอ'), (False, 'else สามารถเขียนเดี่ยวๆ โดยไม่มี if ได้')],
    },
    {
        'q': 'หากเผลอใส่ ; หลัง if (n > 0); แล้วมี else ตามมาจะเกิดอะไรขึ้น?',
        'choices': [(True, 'เกิด Error เพราะ else ไม่มี if ที่จับคู่ได้'), (False, 'ทำงานได้ปกติทุกกรณี'), (False, 'else จะทำงานก่อน if'), (False, 'โปรแกรมจะไม่แสดงผลอะไรเลย')],
    },
    {
        'q': 'สถานการณ์ใดเหมาะสมที่สุดกับการใช้ if...else?',
        'choices': [(True, 'ตัดสินผล "สอบผ่าน" หรือ "สอบตก" ซึ่งต้องเลือกอย่างใดอย่างหนึ่งเสมอ'), (False, 'แสดงข้อความทักทาย 10 รอบ'), (False, 'ประกาศตัวแปร 5 ตัว'), (False, 'เก็บชื่อนักเรียนหลายคน')],
    },
]


@register_clang_worksheet('clang_11')
def build_clang_11(variant_index, prev_challenge=None):
    if variant_index == 0:
        steps = [
            {'id': 's1', 'text': 'if (n % 2 == 0) {'},
            {'id': 's2', 'text': '    printf("EVEN\\n");'},
            {'id': 's3', 'text': '} else {'},
            {'id': 's4', 'text': '    printf("ODD\\n");'},
            {'id': 's5', 'text': '}'},
        ]
        correct = [x['id'] for x in steps]
        return {
            'title': 'กิจกรรมที่ 11: 420 if else 1',
            'parts': [
                _make_video_quiz('p_vq', _L11_VIDEO_POOL, count=3),
                {
                    'id': 'p_ord', 'type': 'order_steps', 'is_code': True,
                    'title': 'เรียงโค้ด if...else ตรวจสอบเลขคู่/คี่',
                    'prompt': 'จัดลำดับบรรทัดโค้ดทั้ง 5 บรรทัดให้ทำงานถูกต้อง',
                    'items': _shuffled_not_equal(steps, correct),
                    '_correct_order': correct,
                },
            ],
        }

    parts = [_make_video_quiz('p_vq', _L11_VIDEO_POOL, count=2)]
    if variant_index == 1:
        even_n = random.choice([4, 8, 12, 16, 20])
        odd_n = random.choice([3, 7, 11, 15, 19])
        cut = random.choice([50, 60])
        hi = random.randint(cut, 95)
        lo = random.randint(15, cut - 5)
        parts.append({
            'id': 'p_to', 'type': 'trace_output',
            'title': 'ทายเส้นทางและผลลัพธ์ของ if...else',
            'prompt': 'เลือกคำตอบให้ตรงกับโค้ดด้านซ้าย',
            'code_lines': [
                '// ชุดที่ 1: ตรวจเลขคู่/คี่',
                'if (n % 2 == 0) printf("EVEN");',
                'else printf("ODD");',
                f'// ชุดที่ 2: ตรวจคะแนน (เกณฑ์ {cut})',
                f'if (score >= {cut}) printf("PASS");',
                'else printf("FAIL");',
            ],
            'questions': [
                {'id': 'q1', 'label': f'n = {even_n} แสดงผลใด?', 'input_type': 'select',
                 'options': [{'value': 'EVEN', 'label': 'EVEN'}, {'value': 'ODD', 'label': 'ODD'}], '_answer': 'EVEN'},
                {'id': 'q2', 'label': f'n = {odd_n} แสดงผลใด?', 'input_type': 'select',
                 'options': [{'value': 'EVEN', 'label': 'EVEN'}, {'value': 'ODD', 'label': 'ODD'}], '_answer': 'ODD'},
                {'id': 'q3', 'label': f'score = {hi} เข้าบล็อกใด?', 'input_type': 'select',
                 'options': [{'value': 'if', 'label': 'if (PASS)'}, {'value': 'else', 'label': 'else (FAIL)'}], '_answer': 'if'},
                {'id': 'q4', 'label': f'score = {lo} เข้าบล็อกใด?', 'input_type': 'select',
                 'options': [{'value': 'if', 'label': 'if (PASS)'}, {'value': 'else', 'label': 'else (FAIL)'}], '_answer': 'else'},
            ],
        })
    else:
        parts.append({
            'id': 'p_fb', 'type': 'fill_blank', 'normalize': 'code',
            'title': 'เติมโครงสร้าง if...else ตรวจเลขคู่/คี่',
            'prompt': 'คลิกชิปคำสั่งเพื่อเติมให้สมบูรณ์',
            'word_bank': ['if', 'else', '%', '=='],
            'code_lines': [
                '{{b1}} (n {{b2}} 2 {{b3}} 0) {',
                '    printf("EVEN");',
                '} {{b4}} {',
                '    printf("ODD");',
                '}',
            ],
            'blanks': [
                {'id': 'b1', 'placeholder': '?', '_answer': 'if'},
                {'id': 'b2', 'placeholder': '?', '_answer': '%'},
                {'id': 'b3', 'placeholder': '?', '_answer': '=='},
                {'id': 'b4', 'placeholder': '?', '_answer': 'else'},
            ],
        })
        parts.append({
            'id': 'p_bug', 'type': 'fix_bug',
            'title': 'แก้บั๊ก if...else (2 จุด)',
            'prompt': 'แก้ไขบรรทัดสีแดงให้ถูกต้อง',
            'lines': [
                {'no': 1, 'code': 'if (score >= 50); {', 'editable': True, 'hint': 'ลบ ; หลังวงเล็บ if', '_answer': 'if (score >= 50) {'},
                {'no': 2, 'code': '    printf("PASS");', 'editable': False},
                {'no': 3, 'code': '} else (score < 50) {', 'editable': True, 'hint': 'ห้ามใส่เงื่อนไขหลัง else', '_answer': '} else {'},
                {'no': 4, 'code': '    printf("FAIL");', 'editable': False},
                {'no': 5, 'code': '}', 'editable': False},
            ],
        })
    return {'title': 'กิจกรรมที่ 11: 420 if else 1', 'parts': parts}


# =============================================================================
# Lesson 12: 421 if else 2 (clang_12)
# =============================================================================
_L12_VIDEO_POOL = [
    {
        'q': 'โครงสร้าง if...else if...else ตรวจสอบเงื่อนไขอย่างไร?',
        'choices': [(True, 'ไล่จากบนลงล่าง พบเงื่อนไขแรกที่เป็นจริงแล้วทำบล็อกนั้น จากนั้นข้ามส่วนที่เหลือ'), (False, 'ทำทุกบล็อกที่เป็นจริงพร้อมกัน'), (False, 'ไล่ตรวจจากล่างขึ้นบนเสมอ'), (False, 'สุ่มเลือกทำ 1 บล็อก')],
    },
    {
        'q': 'เหตุใดการตัดเกรดจึงต้องเรียงเงื่อนไขจาก >= 80 ลงมาหา >= 50?',
        'choices': [(True, 'หากตรวจ >= 50 ก่อน คะแนน 90 จะไปตรงเงื่อนไข >= 50 และได้เกรดผิดทันที'), (False, 'เพราะภาษาซีห้ามตรวจเลข 50 ก่อน'), (False, 'เพื่อให้โค้ดสั้นลง'), (False, 'ไม่มีผลต่อผลลัพธ์')],
    },
    {
        'q': 'บล็อก else สุดท้ายในชุด if...else if...else จะทำงานเมื่อใด?',
        'choices': [(True, 'เมื่อทุกเงื่อนไขด้านบนเป็นเท็จทั้งหมด'), (False, 'ทำงานทุกครั้ง'), (False, 'ทำงานเมื่อเงื่อนไขแรกเป็นจริง'), (False, 'ไม่ทำงานเลย')],
    },
    {
        'q': 'ใน 1 รอบการทำงานของชุด if...else if...else จะมีกี่บล็อกที่ถูกทำงาน?',
        'choices': [(True, 'มากที่สุดเพียง 1 บล็อก'), (False, 'อย่างน้อย 2 บล็อก'), (False, 'ทำงานครบทุกบล็อก'), (False, 'ขึ้นอยู่กับจำนวนตัวแปร')],
    },
    {
        'q': 'จากเกณฑ์ 80=A, 70=B, 60=C, 50=D, <50=F หาก score = 70 จะได้เกรดใด?',
        'choices': [(True, 'B'), (False, 'A'), (False, 'C'), (False, 'D')],
    },
]


@register_clang_worksheet('clang_12')
def build_clang_12(variant_index, prev_challenge=None):
    if variant_index == 0:
        scores = [
            (random.randint(80, 100), 'A'),
            (random.randint(70, 79), 'B'),
            (random.randint(50, 59), 'D'),
            (random.randint(20, 49), 'F'),
        ]
        random.shuffle(scores)
        opts = [{'value': g, 'label': f'เกรด {g}'} for g in ('A', 'B', 'C', 'D', 'F')]
        return {
            'title': 'กิจกรรมที่ 12: 421 if else 2',
            'parts': [
                _make_video_quiz('p_vq', _L12_VIDEO_POOL, count=2),
                {
                    'id': 'p_to', 'type': 'trace_output',
                    'title': 'ไล่คะแนนผ่านโค้ดตัดเกรด',
                    'prompt': 'เลือกเกรดที่โปรแกรมแสดงสำหรับคะแนนสุ่มแต่ละคน',
                    'code_lines': [
                        'if (score >= 80) printf("A");',
                        'else if (score >= 70) printf("B");',
                        'else if (score >= 60) printf("C");',
                        'else if (score >= 50) printf("D");',
                        'else printf("F");',
                    ],
                    'questions': [
                        {'id': f'q{i+1}', 'label': f'score = {sc}', 'input_type': 'select', 'options': opts, '_answer': gr}
                        for i, (sc, gr) in enumerate(scores)
                    ],
                },
            ],
        }

    parts = [_make_video_quiz('p_vq', _L12_VIDEO_POOL, count=3 if variant_index == 1 else 2)]
    if variant_index == 1:
        steps = [
            {'id': 'g1', 'text': 'if (score >= 80) printf("A");'},
            {'id': 'g2', 'text': 'else if (score >= 70) printf("B");'},
            {'id': 'g3', 'text': 'else if (score >= 60) printf("C");'},
            {'id': 'g4', 'text': 'else if (score >= 50) printf("D");'},
            {'id': 'g5', 'text': 'else printf("F");'},
        ]
        correct = [x['id'] for x in steps]
        parts.append({
            'id': 'p_ord', 'type': 'order_steps', 'is_code': True,
            'title': 'เรียงลำดับบล็อก if...else if...else สำหรับตัดเกรด',
            'prompt': 'เรียงจากเงื่อนไขบนสุด (เกรด A) ลงไปล่างสุด (เกรด F) เพื่อไม่ให้ช่วงคะแนนทับกัน',
            'items': _shuffled_not_equal(steps, correct),
            '_correct_order': correct,
        })
    else:
        parts.append({
            'id': 'p_fb', 'type': 'fill_blank', 'normalize': 'code',
            'title': 'เติมโครงสร้างและช่วงคะแนนใน if...else if...else',
            'prompt': 'คลิกชิปคำสั่งเพื่อเติมให้สมบูรณ์',
            'word_bank': ['if', 'else if', 'else', '80', '70', '60'],
            'code_lines': [
                '{{b1}} (score >= {{b2}}) printf("A");',
                '{{b3}} (score >= {{b4}}) printf("B");',
                'else if (score >= {{b5}}) printf("C");',
                '{{b6}} printf("ต่ำกว่า C");',
            ],
            'blanks': [
                {'id': 'b1', 'placeholder': '?', '_answer': 'if'},
                {'id': 'b2', 'placeholder': '?', '_answer': '80'},
                {'id': 'b3', 'placeholder': '?', '_answer': 'else if'},
                {'id': 'b4', 'placeholder': '?', '_answer': '70'},
                {'id': 'b5', 'placeholder': '?', '_answer': '60'},
                {'id': 'b6', 'placeholder': '?', '_answer': 'else'},
            ],
        })
    return {'title': 'กิจกรรมที่ 12: 421 if else 2', 'parts': parts}


# =============================================================================
# Lesson 13: 411 ตัวเชื่อมประโยค (clang_13)
# =============================================================================
_L13_VIDEO_POOL = [
    {
        'q': 'ตัวเชื่อม && (AND) จะให้ผลลัพธ์เป็น "จริง" เมื่อใด?',
        'choices': [(True, 'เมื่อทุกเงื่อนไขเป็นจริงทั้งหมด'), (False, 'เมื่อมีอย่างน้อย 1 เงื่อนไขเป็นจริง'), (False, 'เมื่อทุกเงื่อนไขเป็นเท็จ'), (False, 'เสมอ')],
    },
    {
        'q': 'ตัวเชื่อม || (OR) จะให้ผลลัพธ์เป็น "เท็จ" เมื่อใด?',
        'choices': [(True, 'เมื่อทุกเงื่อนไขเป็นเท็จทั้งหมด'), (False, 'เมื่อมี 1 เงื่อนไขเป็นจริง'), (False, 'เมื่อเงื่อนไขแรกเป็นจริง'), (False, 'เมื่อเงื่อนไขที่สองเป็นจริง')],
    },
    {
        'q': 'ตัวเชื่อม ! (NOT) ทำหน้าที่อะไร?',
        'choices': [(True, 'กลับค่าความจริง (จริง→เท็จ, เท็จ→จริง)'), (False, 'เปรียบเทียบค่าเท่ากัน'), (False, 'หารเอาเศษ'), (False, 'บวกค่าเพิ่ม 1')],
    },
    {
        'q': 'ในภาษาซี ข้อใดเขียนเงื่อนไขตรวจสอบว่า score อยู่ระหว่าง 50 ถึง 79 ได้ถูกต้อง?',
        'choices': [(True, 'if (score >= 50 && score <= 79)'), (False, 'if (50 <= score <= 79)'), (False, 'if (score >= 50 || score <= 79)'), (False, 'if (score >= 50 & score <= 79)')],
    },
    {
        'q': 'เงื่อนไขให้เข้าสอบได้หาก "ขาดเรียน <= 2 วัน หรือ มีใบรับรองแพทย์ (cert == 1)" ควรใช้ตัวเชื่อมใด?',
        'choices': [(True, '|| (OR)'), (False, '&& (AND)'), (False, '! (NOT)'), (False, '==')],
    },
]


@register_clang_worksheet('clang_13')
def build_clang_13(variant_index, prev_challenge=None):
    if variant_index == 0:
        x = random.randint(40, 90)
        y = random.choice([0, 1])
        tf_opts = [{'value': 'true', 'label': 'จริง (True)'}, {'value': 'false', 'label': 'เท็จ (False)'}]
        return {
            'title': 'กิจกรรมที่ 13: 411 ตัวเชื่อมประโยค',
            'parts': [
                _make_video_quiz('p_vq', _L13_VIDEO_POOL, count=2),
                {
                    'id': 'p_to', 'type': 'trace_output',
                    'title': 'ประเมินค่าความจริงของนิพจน์ตรรกะ',
                    'prompt': f'กำหนด x = {x}, y = {y} จงเลือกผลค่าความจริงของแต่ละข้อ',
                    'code_lines': [
                        f'int x = {x}, y = {y};',
                        '1) (x >= 50 && x <= 79)',
                        '2) (x >= 50 || y == 1)',
                        '3) !(y == 1)',
                        '4) (x < 50 && y == 1)',
                    ],
                    'questions': [
                        {'id': 'q1', 'label': 'ข้อ 1: (x >= 50 && x <= 79)', 'input_type': 'select', 'options': tf_opts, '_answer': 'true' if (50 <= x <= 79) else 'false'},
                        {'id': 'q2', 'label': 'ข้อ 2: (x >= 50 || y == 1)', 'input_type': 'select', 'options': tf_opts, '_answer': 'true' if (x >= 50 or y == 1) else 'false'},
                        {'id': 'q3', 'label': 'ข้อ 3: !(y == 1)', 'input_type': 'select', 'options': tf_opts, '_answer': 'true' if (not (y == 1)) else 'false'},
                        {'id': 'q4', 'label': 'ข้อ 4: (x < 50 && y == 1)', 'input_type': 'select', 'options': tf_opts, '_answer': 'true' if (x < 50 and y == 1) else 'false'},
                    ],
                },
            ],
        }

    parts = [_make_video_quiz('p_vq', _L13_VIDEO_POOL, count=3)]
    if variant_index == 1:
        parts.append({
            'id': 'p_fb', 'type': 'fill_blank', 'normalize': 'code',
            'title': 'เติมตัวเชื่อมตรรกศาสตร์ &&, ||, !',
            'prompt': 'คลิกชิปตัวเชื่อมที่ตรงกับความหมายในคอมเมนต์',
            'word_bank': ['&&', '||', '!'],
            'code_lines': [
                'if (score >= 50 {{b1}} score <= 79) // อยู่ระหว่าง 50 และ 79',
                'if (abs <= 2 {{b2}} cert == 1)     // อย่างใดอย่างหนึ่งเป็นจริง',
                'if ({{b3}}(is_locked == 1))         // ยังไม่ถูกล็อก',
                'if (age >= 15 {{b4}} age <= 18)     // ช่วงอายุ ม.ปลาย (15-18)',
            ],
            'blanks': [
                {'id': 'b1', 'placeholder': '?', '_answer': '&&'},
                {'id': 'b2', 'placeholder': '?', '_answer': '||'},
                {'id': 'b3', 'placeholder': '?', '_answer': '!'},
                {'id': 'b4', 'placeholder': '?', '_answer': '&&'},
            ],
        })
    else:
        parts.append({
            'id': 'p_bug', 'type': 'fix_bug',
            'title': 'ล่าบั๊กเงื่อนไขตัวเชื่อม (3 จุด)',
            'prompt': 'แก้ไขบรรทัดสีแดงให้เป็นเงื่อนไขภาษาซีที่ถูกต้อง',
            'lines': [
                {'no': 1, 'code': 'if (50 <= x <= 79)', 'editable': True, 'hint': 'แยกเป็น 2 เงื่อนไขเชื่อมด้วย &&', '_answer': 'if (x >= 50 && x <= 79)', '_accept': ['if (50 <= x && x <= 79)', 'if (x <= 79 && x >= 50)', 'if (x <= 79 && 50 <= x)']},
                {'no': 2, 'code': 'if (a > 0 & b > 0)', 'editable': True, 'hint': 'ตัวเชื่อม AND ต้องใช้ && สองตัว', '_answer': 'if (a > 0 && b > 0)', '_accept': ['if (b > 0 && a > 0)']},
                {'no': 3, 'code': 'if (x == 1 | x == 2)', 'editable': True, 'hint': 'ตัวเชื่อม OR ต้องใช้ || สองตัว', '_answer': 'if (x == 1 || x == 2)', '_accept': ['if (x == 2 || x == 1)']},
            ],
        })
    return {'title': 'กิจกรรมที่ 13: 411 ตัวเชื่อมประโยค', 'parts': parts}
