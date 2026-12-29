"""
CLANG Semester 1 Interactive Multi-Part Worksheets: Lessons 1–9 (clang_01 .. clang_09)

Each lesson provides 3 distinct neighbor-safe variants (ชุด A / ชุด B / ชุด C).
Every variant begins with a randomized video comprehension quiz (video_quiz)
plus 1–2 interactive practice parts (including 20-time no-copy typing drills
in Lessons 4A, 5A, and 9A).
"""
import random
from .clang_worksheets import register_clang_worksheet


def _make_video_quiz(part_id, pool, count=3, title='คำถามตรวจสอบการรับชมวิดีโอ', prompt='ตอบคำถามจากเนื้อหาในวิดีโอบทเรียนให้ครบทุกข้อ'):
    chosen = random.sample(pool, min(count, len(pool)))
    questions = []
    for idx, item in enumerate(chosen, start=1):
        choices_raw = list(item['choices'])
        random.shuffle(choices_raw)
        choices = []
        answer_id = ''
        for c_idx, (is_correct, text) in enumerate(choices_raw):
            cid = chr(ord('a') + c_idx)
            choices.append({'id': cid, 'text': text})
            if is_correct:
                answer_id = cid
        questions.append({
            'id': f'vq{idx}',
            'question': item['q'],
            'choices': choices,
            '_answer': answer_id,
        })
    return {
        'id': part_id,
        'type': 'video_quiz',
        'title': title,
        'prompt': prompt,
        'questions': questions,
    }


def _shuffled_not_equal(items, correct_order):
    out = list(items)
    if len(out) <= 1:
        return out
    for _ in range(15):
        random.shuffle(out)
        if [x['id'] for x in out] != list(correct_order):
            return out
    out[0], out[1] = out[1], out[0]
    return out


# =============================================================================
# Lesson 1: 100 ภาษาคอมพิวเตอร์ (clang_01)
# =============================================================================
_L01_VIDEO_POOL = [
    {
        'q': 'ภาษาเครื่อง (Machine Language) ใช้ตัวเลขใดในการเขียนคำสั่งที่คอมพิวเตอร์เข้าใจได้โดยตรง?',
        'choices': [(True, 'เลขฐานสอง (0 และ 1)'), (False, 'เลขฐานสิบ (0–9)'), (False, 'รหัสย่อภาษาอังกฤษ (MOV, ADD)'), (False, 'ประโยคภาษาอังกฤษสมบูรณ์')],
    },
    {
        'q': 'ข้อใดคือลักษณะสำคัญของภาษาระดับต่ำ (เช่น ภาษา Assembly)?',
        'choices': [(True, 'ใช้รหัสย่อ (Mnemonic) แทนคำสั่งเครื่องและอ้างอิงฮาร์ดแวร์โดยตรง'), (False, 'ทำงานโดยไม่ต้องผ่านตัวแปลภาษาเลย'), (False, 'ใช้ภาษาพูดของมนุษย์ได้ทันที'), (False, 'ไม่สามารถควบคุมฮาร์ดแวร์ได้')],
    },
    {
        'q': 'ตัวแปลภาษาแบบ Compiler ต่างจาก Interpreter อย่างไร?',
        'choices': [(True, 'Compiler แปลโค้ดทั้งหมดทั้งไฟล์ก่อนรัน ส่วน Interpreter แปลและรันทีละบรรทัด'), (False, 'Compiler แปลทีละบรรทัด ส่วน Interpreter แปลทั้งไฟล์'), (False, 'Compiler ใช้ได้กับภาษา Python เท่านั้น'), (False, 'ทั้งสองแบบมีขั้นตอนการทำงานเหมือนกันทุกประการ')],
    },
    {
        'q': 'เหตุใดภาษาซี (C) จึงยังคงถูกนำมาใช้เป็นพื้นฐานในการเรียนวิทยาการคำนวณ?',
        'choices': [(True, 'ทำงานเร็ว เข้าถึงหน่วยความจำได้ละเอียด และเป็นต้นแบบไวยากรณ์ของหลายภาษาสมัยใหม่'), (False, 'เพราะไม่ต้องเขียนโค้ดหรือคอมไพล์'), (False, 'เพราะเป็นภาษาเดียวที่ทำงานบนเว็บเบราว์เซอร์ได้'), (False, 'เพราะเป็นภาษาที่ไม่มีกฎไวยากรณ์')],
    },
    {
        'q': 'ข้อใดเป็นตัวอย่างของภาษาระดับสูง (High-level Language) ทั้งหมด?',
        'choices': [(True, 'C, Python, Java'), (False, 'Assembly, 010101'), (False, 'Machine Code, Binary'), (False, 'MOV AX, BX')],
    },
]


@register_clang_worksheet('clang_01')
def build_clang_01(variant_index, prev_challenge=None):
    parts = [_make_video_quiz('p_vq', _L01_VIDEO_POOL, count=3)]

    if variant_index == 0:
        lang_pool = [
            ('i1', '10110010 00001101', 'machine'),
            ('i2', '01001000 01100101', 'machine'),
            ('i3', 'MOV AX, 5', 'low'),
            ('i4', 'ADD BX, CX', 'low'),
            ('i5', 'printf("Hello"); (ภาษา C)', 'high'),
            ('i6', 'print("Hello") (ภาษา Python)', 'high'),
            ('i7', 'System.out.println("Hi"); (Java)', 'high'),
        ]
        chosen = (
            random.sample([x for x in lang_pool if x[2] == 'machine'], 2)
            + random.sample([x for x in lang_pool if x[2] == 'low'], 2)
            + random.sample([x for x in lang_pool if x[2] == 'high'], 2)
        )
        random.shuffle(chosen)
        parts.append({
            'id': 'p_cls',
            'type': 'classify',
            'title': 'จัดหมวดหมู่ภาษาคอมพิวเตอร์',
            'prompt': 'ลากหรือคลิกการ์ดคำสั่งต่อไปนี้ไปใส่ในระดับภาษาที่ถูกต้อง',
            'categories': [
                {'id': 'machine', 'label': 'ภาษาเครื่อง (Machine)'},
                {'id': 'low', 'label': 'ภาษาระดับต่ำ (Assembly)'},
                {'id': 'high', 'label': 'ภาษาระดับสูง (High-level)'},
            ],
            'items': [{'id': i, 'text': t, '_cat': c} for i, t, c in chosen],
        })
    elif variant_index == 1:
        order_items = [
            {'id': 's1', 'text': 'ภาษาเครื่อง (0 และ 1 — ใกล้ฮาร์ดแวร์ที่สุด)'},
            {'id': 's2', 'text': 'ภาษา Assembly (รหัสย่อ Mnemonic)'},
            {'id': 's3', 'text': 'ภาษาระดับสูง (เช่น C, Python, Java)'},
            {'id': 's4', 'text': 'ภาษายุคใหม่ / ภาษาธรรมชาติ (ใกล้มนุษย์ที่สุด)'},
        ]
        correct = ['s1', 's2', 's3', 's4']
        parts.append({
            'id': 'p_ord',
            'type': 'order_steps',
            'title': 'เรียงระดับภาษาจากใกล้ฮาร์ดแวร์ไปใกล้มนุษย์',
            'prompt': 'จัดลำดับข้อที่ 1 (ใกล้ฮาร์ดแวร์ที่สุด) ถึงข้อที่ 4 (ใกล้มนุษย์ที่สุด)',
            'items': _shuffled_not_equal(order_items, correct),
            '_correct_order': correct,
        })
        ci_items = [
            {'id': 'c1', 'text': 'แปลโค้ดทั้งหมดทั้งไฟล์ก่อนสั่งรัน', '_cat': 'comp'},
            {'id': 'c2', 'text': 'สร้างไฟล์ .exe / object code แยกออกมา', '_cat': 'comp'},
            {'id': 'c3', 'text': 'ตรวจจับ Syntax Error ทั้งโปรแกรมพร้อมกัน', '_cat': 'comp'},
            {'id': 'c4', 'text': 'แปลและสั่งทำงานทีละบรรทัด', '_cat': 'interp'},
            {'id': 'c5', 'text': 'เหมาะกับการทดลองโค้ด แต่รันช้ากว่า', '_cat': 'interp'},
            {'id': 'c6', 'text': 'หยุดทำงานทันทีเมื่อพบบรรทัดที่ผิด', '_cat': 'interp'},
        ]
        random.shuffle(ci_items)
        parts.append({
            'id': 'p_ci',
            'type': 'classify',
            'title': 'แยกคุณสมบัติ Compiler vs Interpreter',
            'prompt': 'จัดกลุ่มลักษณะการทำงานต่อไปนี้ให้ถูกต้อง',
            'categories': [
                {'id': 'comp', 'label': 'Compiler'},
                {'id': 'interp', 'label': 'Interpreter'},
            ],
            'items': ci_items,
        })
    else:
        scenarios = [
            {'id': 't1', 'label': 'โปรแกรมเมอร์เขียนโค้ดภาษา C แล้วแปลงเป็นไฟล์ .exe ก่อนรัน', 'input_type': 'select',
             'options': [{'value': 'compiler', 'label': 'Compiler'}, {'value': 'interpreter', 'label': 'Interpreter'}, {'value': 'assembler', 'label': 'Assembler'}],
             '_answer': 'compiler'},
            {'id': 't2', 'label': 'โค้ดที่มีคำสั่ง "MOV AX, 1" และ "SUB AX, 2"', 'input_type': 'select',
             'options': [{'value': 'machine', 'label': 'ภาษาเครื่อง'}, {'value': 'assembly', 'label': 'ภาษา Assembly'}, {'value': 'high', 'label': 'ภาษาระดับสูง'}],
             '_answer': 'assembly'},
            {'id': 't3', 'label': 'ระบบที่แปลคำสั่งแล้วสั่งทำงานทีละบรรทัด เหมาะกับการทดลอง', 'input_type': 'select',
             'options': [{'value': 'compiler', 'label': 'Compiler'}, {'value': 'interpreter', 'label': 'Interpreter'}, {'value': 'machine', 'label': 'ภาษาเครื่อง'}],
             '_answer': 'interpreter'},
            {'id': 't4', 'label': 'โค้ดที่เป็นเลขฐานสอง 01101001 โดยตรง', 'input_type': 'select',
             'options': [{'value': 'machine', 'label': 'ภาษาเครื่อง'}, {'value': 'assembly', 'label': 'ภาษา Assembly'}, {'value': 'high', 'label': 'ภาษาระดับสูง'}],
             '_answer': 'machine'},
        ]
        random.shuffle(scenarios)
        parts.append({
            'id': 'p_to',
            'type': 'trace_output',
            'title': 'เลือกชนิดภาษาและตัวแปลภาษาให้ตรงสถานการณ์',
            'prompt': 'อ่านสถานการณ์สั้นๆ ด้านขวาแล้วเลือกคำตอบที่ถูกต้อง',
            'code_lines': [
                'คำใบ้สรุป:',
                '- 0/1 => ภาษาเครื่อง',
                '- MOV/ADD => ภาษาระดับต่ำ (Assembly)',
                '- Compiler => แปลทั้งไฟล์ก่อนรัน',
                '- Interpreter => แปลและรันทีละบรรทัด',
            ],
            'questions': scenarios,
        })
        ci_items = [
            {'id': 'c1', 'text': 'ภาษา C ใช้ตัวแปลประเภทนี้', '_cat': 'comp'},
            {'id': 'c2', 'text': 'ประมวลผลเร็วกว่าหลังแปลเสร็จ', '_cat': 'comp'},
            {'id': 'c3', 'text': 'แปลทีละคำสั่ง ไม่สร้างไฟล์ .exe', '_cat': 'interp'},
            {'id': 'c4', 'text': 'แก้ไขและลองรันซ้ำได้ทันใจ', '_cat': 'interp'},
        ]
        random.shuffle(ci_items)
        parts.append({
            'id': 'p_ci',
            'type': 'classify',
            'title': 'แยกข้อเด่น Compiler vs Interpreter',
            'prompt': 'จัดกลุ่มให้ถูกต้องครบทั้ง 4 ข้อ',
            'categories': [{'id': 'comp', 'label': 'Compiler'}, {'id': 'interp', 'label': 'Interpreter'}],
            'items': ci_items,
        })

    return {'title': 'กิจกรรมที่ 1: 100 ภาษาคอมพิวเตอร์', 'parts': parts}


# =============================================================================
# Lesson 2: 101 ขั้นตอนการพัฒนาโปรแกรม (clang_02)
# =============================================================================
_L02_VIDEO_POOL = [
    {
        'q': 'ขั้นตอนแรกสุดของการพัฒนาโปรแกรมคอมพิวเตอร์คือข้อใด?',
        'choices': [(True, 'วิเคราะห์และกำหนดปัญหา (ระบุ Input, Process, Output)'), (False, 'เริ่มพิมพ์โค้ดทันที'), (False, 'แจกจ่ายโปรแกรมให้ผู้ใช้'), (False, 'ทำคู่มือการใช้งาน')],
    },
    {
        'q': 'ในขั้นวิเคราะห์ปัญหา IPO ย่อมาจากอะไร?',
        'choices': [(True, 'Input - Process - Output'), (False, 'Internet - Program - OS'), (False, 'Index - Print - Order'), (False, 'Integer - Pointer - Object')],
    },
    {
        'q': 'เครื่องมือใดนิยมใช้ในขั้น "ออกแบบอัลกอริทึม"?',
        'choices': [(True, 'รหัสเทียม (Pseudocode) และผังงาน (Flowchart)'), (False, 'Compiler และ Debugger'), (False, 'ไฟล์ .exe และฮาร์ดดิสก์'), (False, 'โปรแกรมตารางเงินเดือน')],
    },
    {
        'q': 'หากเขียนโค้ดโดยข้ามขั้นวิเคราะห์ปัญหาและออกแบบอัลกอริทึม จะเกิดผลเสียใดมากที่สุด?',
        'choices': [(True, 'โครงสร้างสับสน เกิด Logic Error ง่าย และแก้บั๊กยาก'), (False, 'คอมพิวเตอร์จะทำงานเร็วขึ้นสองเท่า'), (False, 'ไม่ต้องใช้ตัวแปรในโปรแกรม'), (False, 'โปรแกรมจะไม่มีข้อผิดพลาดเลย')],
    },
    {
        'q': 'ขั้นตอนการตรวจหาและแก้ไขข้อผิดพลาดของโปรแกรมเรียกว่าอะไร?',
        'choices': [(True, 'Testing & Debugging'), (False, 'Input Analysis'), (False, 'Documentation'), (False, 'Binary Coding')],
    },
]


@register_clang_worksheet('clang_02')
def build_clang_02(variant_index, prev_challenge=None):
    parts = [_make_video_quiz('p_vq', _L02_VIDEO_POOL, count=3)]

    if variant_index == 0:
        steps = [
            {'id': 's1', 'text': 'วิเคราะห์และกำหนดปัญหา (Problem Analysis)'},
            {'id': 's2', 'text': 'ออกแบบอัลกอริทึม (Algorithm Design: Flowchart / Pseudocode)'},
            {'id': 's3', 'text': 'เขียนโปรแกรม (Coding)'},
            {'id': 's4', 'text': 'ทดสอบและแก้ไขข้อผิดพลาด (Testing & Debugging)'},
            {'id': 's5', 'text': 'จัดทำเอกสารและคู่มือ (Documentation)'},
            {'id': 's6', 'text': 'บำรุงรักษาและปรับปรุงโปรแกรม (Maintenance)'},
        ]
        correct = [x['id'] for x in steps]
        parts.append({
            'id': 'p_ord',
            'type': 'order_steps',
            'title': 'เรียงลำดับขั้นตอนการพัฒนาโปรแกรม 6 ขั้น',
            'prompt': 'จัดลำดับตั้งแต่ขั้นที่ 1 (เริ่มต้น) จนถึงขั้นที่ 6 (ดูแลระยะยาว)',
            'items': _shuffled_not_equal(steps, correct),
            '_correct_order': correct,
        })
    elif variant_index == 1:
        ipo_sets = [
            (
                'คำนวณพื้นที่สี่เหลี่ยมผืนผ้า',
                [
                    ('i1', 'รับค่าความกว้าง (width)', 'in'),
                    ('i2', 'รับค่าความยาว (height)', 'in'),
                    ('i3', 'คำนวณ area = width * height', 'proc'),
                    ('i4', 'ตรวจสอบว่าค่ากว้างและยาวเป็นบวก', 'proc'),
                    ('i5', 'แสดงค่าพื้นที่ area บนหน้าจอ', 'out'),
                    ('i6', 'พิมพ์ข้อความสรุปผลพื้นที่ (ตร.ม.)', 'out'),
                ],
            ),
            (
                'คำนวณค่าไฟฟ้าประจำเดือน',
                [
                    ('i1', 'รับจำนวนหน่วยไฟที่ใช้ (unit)', 'in'),
                    ('i2', 'รับอัตราค่าไฟต่อหน่วย (rate)', 'in'),
                    ('i3', 'คำนวณ bill = unit * rate', 'proc'),
                    ('i4', 'บวกภาษีมูลค่าเพิ่ม 7% เข้ากับ bill', 'proc'),
                    ('i5', 'แสดงยอดค่าไฟสุทธิที่ต้องชำระ', 'out'),
                    ('i6', 'พิมพ์ใบแจ้งยอดค่าไฟฟ้า', 'out'),
                ],
            ),
            (
                'คำนวณคะแนนเฉลี่ย 3 วิชา',
                [
                    ('i1', 'รับคะแนนสอบ 3 วิชา (s1, s2, s3)', 'in'),
                    ('i2', 'ป้อนรหัสประจำตัวนักเรียน', 'in'),
                    ('i3', 'หาผลรวม sum = s1 + s2 + s3', 'proc'),
                    ('i4', 'คำนวณค่าเฉลี่ย avg = sum / 3.0', 'proc'),
                    ('i5', 'แสดงค่าเฉลี่ย avg ทศนิยม 2 ตำแหน่ง', 'out'),
                    ('i6', 'แสดงผลเกรดที่ได้รับบนหน้าจอ', 'out'),
                ],
            ),
        ]
        topic, items_raw = random.choice(ipo_sets)
        random.shuffle(items_raw)
        parts.append({
            'id': 'p_ipo',
            'type': 'classify',
            'title': f'แยกส่วน IPO: {topic}',
            'prompt': 'ลากหรือคลิกการ์ดต่อไปนี้ไปใส่ในกล่อง Input / Process / Output',
            'categories': [
                {'id': 'in', 'label': 'Input (ข้อมูลเข้า)'},
                {'id': 'proc', 'label': 'Process (ประมวลผล)'},
                {'id': 'out', 'label': 'Output (ผลลัพธ์)'},
            ],
            'items': [{'id': i, 'text': t, '_cat': c} for i, t, c in items_raw],
        })
    else:
        steps = [
            {'id': 's1', 'text': 'วิเคราะห์หา Input, Process และ Output ของโจทย์'},
            {'id': 's2', 'text': 'ร่าง Flowchart หรือ Pseudocode ลำดับขั้นตอน'},
            {'id': 's3', 'text': 'แปลงแบบที่ออกแบบไว้เป็นโค้ดภาษาซี'},
            {'id': 's4', 'text': 'ทดลองรันและแก้ไขข้อผิดพลาด (Debug)'},
            {'id': 's5', 'text': 'สรุปเอกสารและส่งมอบโปรแกรม'},
        ]
        correct = [x['id'] for x in steps]
        parts.append({
            'id': 'p_ord',
            'type': 'order_steps',
            'title': 'เรียงแผนการพัฒนาโปรแกรมให้ถูกต้อง',
            'prompt': 'จัดลำดับตั้งแต่ขั้นวิเคราะห์จนถึงส่งมอบ',
            'items': _shuffled_not_equal(steps, correct),
            '_correct_order': correct,
        })
        parts.append({
            'id': 'p_fb',
            'type': 'fill_blank',
            'display_style': 'prose',
            'normalize': 'text',
            'title': 'เติมคำสำคัญในขั้นตอนการพัฒนาโปรแกรม',
            'prompt': 'คลิกชิปคำศัพท์ด้านบนเพื่อเติมลงในช่องว่างให้ถูกต้อง',
            'word_bank': ['Input', 'Process', 'Output', 'Flowchart', 'Debugging', 'Coding'],
            'code_lines': [
                '1. การระบุข้อมูลที่ต้องรับเข้าโปรแกรมเรียกว่า {{b1}}',
                '2. สูตรคำนวณหรือขั้นตอนการตัดสินใจอยู่ในส่วน {{b2}}',
                '3. แผนภาพสัญลักษณ์ที่ใช้ช่วยออกแบบอัลกอริทึมเรียกว่า {{b3}}',
                '4. การตรวจสอบและแก้ไขข้อผิดพลาดในโปรแกรมเรียกว่า {{b4}}',
            ],
            'blanks': [
                {'id': 'b1', 'placeholder': '?', '_answer': 'Input'},
                {'id': 'b2', 'placeholder': '?', '_answer': 'Process'},
                {'id': 'b3', 'placeholder': '?', '_answer': 'Flowchart'},
                {'id': 'b4', 'placeholder': '?', '_answer': 'Debugging'},
            ],
        })

    return {'title': 'กิจกรรมที่ 2: 101 ขั้นตอนการพัฒนาโปรแกรม', 'parts': parts}


# =============================================================================
# Lesson 3: 110 ประวัติภาษาซี (clang_03)
# =============================================================================
_L03_VIDEO_POOL = [
    {
        'q': 'ใครคือผู้พัฒนาภาษาซี (C)?',
        'choices': [(True, 'Dennis Ritchie'), (False, 'Bjarne Stroustrup'), (False, 'Guido van Rossum'), (False, 'James Gosling')],
    },
    {
        'q': 'ภาษาซีถูกพัฒนาขึ้นที่ห้องปฏิบัติการใด?',
        'choices': [(True, 'Bell Labs (Bell Telephone Laboratories)'), (False, 'Google Research'), (False, 'Microsoft Redmond'), (False, 'IBM Tokyo Lab')],
    },
    {
        'q': 'ภาษาซีถูกพัฒนาขึ้นในช่วงปี ค.ศ. ใด?',
        'choices': [(True, 'ค.ศ. 1972'), (False, 'ค.ศ. 1995'), (False, 'ค.ศ. 2005'), (False, 'ค.ศ. 1950')],
    },
    {
        'q': 'ภาษาซีถูกพัฒนาขึ้นเพื่อใช้พัฒนาระบบปฏิบัติการใด?',
        'choices': [(True, 'UNIX'), (False, 'Android'), (False, 'Windows 11'), (False, 'iOS')],
    },
    {
        'q': 'ข้อใดกล่าวถึงสายวิวัฒนาการของภาษาซีได้ถูกต้อง?',
        'choices': [(True, 'ภาษา B (Ken Thompson) → ภาษา C (Dennis Ritchie) → ภาษา C++ (Bjarne Stroustrup)'), (False, 'ภาษา C++ → ภาษา C → ภาษา B'), (False, 'ภาษา Python → ภาษา C → ภาษา Java'), (False, 'ภาษา Java → ภาษา B → ภาษา C')],
    },
]


@register_clang_worksheet('clang_03')
def build_clang_03(variant_index, prev_challenge=None):
    parts = [_make_video_quiz('p_vq', _L03_VIDEO_POOL, count=3)]

    if variant_index == 0:
        timeline = [
            {'id': 't1', 'text': 'ALGOL 60 (ต้นแบบแนวคิดภาษาโครงสร้าง)'},
            {'id': 't2', 'text': 'BCPL (Martin Richards)'},
            {'id': 't3', 'text': 'ภาษา B (Ken Thompson)'},
            {'id': 't4', 'text': 'ภาษา C (Dennis Ritchie, Bell Labs, 1972)'},
            {'id': 't5', 'text': 'ภาษา C++ (Bjarne Stroustrup — เพิ่ม OOP)'},
            {'id': 't6', 'text': 'ANSI C (กำหนดมาตรฐานสากล C89)'},
        ]
        correct = [x['id'] for x in timeline]
        parts.append({
            'id': 'p_ord',
            'type': 'order_steps',
            'title': 'เรียงไทม์ไลน์วิวัฒนาการภาษาซี',
            'prompt': 'เรียงลำดับจากยุคเก่าสุด (1) ไปสู่ยุคใหม่กว่า (6)',
            'items': _shuffled_not_equal(timeline, correct),
            '_correct_order': correct,
        })
    elif variant_index == 1:
        parts.append({
            'id': 'p_fb',
            'type': 'fill_blank',
            'display_style': 'prose',
            'normalize': 'text',
            'title': 'เติมข้อมูลประวัติภาษาซี',
            'prompt': 'คลิกชิปคำตอบด้านบนเพื่อเติมข้อมูลประวัติภาษาซีให้สมบูรณ์',
            'word_bank': ['Dennis Ritchie', 'Bell Labs', '1972', 'UNIX', 'Ken Thompson', 'Bjarne Stroustrup'],
            'code_lines': [
                'ภาษาซีพัฒนาขึ้นโดย {{b1}} ในปี ค.ศ. {{b2}}',
                'ณ ห้องปฏิบัติการ {{b3}} เพื่อใช้พัฒนาระบบปฏิบัติการ {{b4}}',
                'โดยต่อยอดมาจากภาษา B ของ {{b5}} และถูกนำไปต่อยอดเป็น C++ ภายหลัง',
            ],
            'blanks': [
                {'id': 'b1', 'placeholder': 'ชื่อผู้สร้าง', '_answer': 'Dennis Ritchie'},
                {'id': 'b2', 'placeholder': 'ปี ค.ศ.', '_answer': '1972'},
                {'id': 'b3', 'placeholder': 'ห้องปฏิบัติการ', '_answer': 'Bell Labs'},
                {'id': 'b4', 'placeholder': 'ระบบปฏิบัติการ', '_answer': 'UNIX'},
                {'id': 'b5', 'placeholder': 'ผู้สร้างภาษา B', '_answer': 'Ken Thompson'},
            ],
        })
    else:
        feat_items = [
            {'id': 'f1', 'text': 'ทำงานรวดเร็ว ประสิทธิภาพสูงใกล้เคียง Assembly', '_cat': 'yes'},
            {'id': 'f2', 'text': 'ย้ายไปคอมไพล์ข้ามแพลตฟอร์มได้ (Portability)', '_cat': 'yes'},
            {'id': 'f3', 'text': 'เป็นภาษาเชิงโครงสร้าง แบ่งฟังก์ชันเป็นสัดส่วน', '_cat': 'yes'},
            {'id': 'f4', 'text': 'ทำงานได้เฉพาะบนระบบปฏิบัติการ Windows เท่านั้น', '_cat': 'no'},
            {'id': 'f5', 'text': 'ไม่ต้องคอมไพล์ สามารถรันโค้ดดิบได้ตรงๆ เหมือน HTML', '_cat': 'no'},
            {'id': 'f6', 'text': 'ห้ามจัดการหน่วยความจำหรือใช้ตัวแปรตัวเลข', '_cat': 'no'},
        ]
        random.shuffle(feat_items)
        parts.append({
            'id': 'p_cls',
            'type': 'classify',
            'title': 'แยกจุดเด่นของภาษาซี',
            'prompt': 'แยกการ์ดที่เป็นจุดเด่นจริงของภาษาซี กับข้อความที่ไม่ถูกต้อง',
            'categories': [
                {'id': 'yes', 'label': 'จุดเด่นของภาษาซี'},
                {'id': 'no', 'label': 'ไม่ใช่ลักษณะของภาษาซี'},
            ],
            'items': feat_items,
        })

    return {'title': 'กิจกรรมที่ 3: 110 ประวัติภาษาซี', 'parts': parts}


# =============================================================================
# Lesson 4: 111 ส่วนประกอบภาษาซี (clang_04) — 4A has 20-time no-copy typing drill
# =============================================================================
_L04_VIDEO_POOL = [
    {
        'q': 'ส่วนหัว #include <stdio.h> มีหน้าที่อะไรในโปรแกรมภาษาซี?',
        'choices': [(True, 'นำเข้าไฟล์ Header มาตรฐานด้าน Input/Output เช่น printf() และ scanf()'), (False, 'ใช้สั่งปิดโปรแกรมทันที'), (False, 'ใช้สร้างไฟล์รูปภาพ'), (False, 'ใช้ประกาศตัวแปรจำนวนเต็ม')],
    },
    {
        'q': 'เหตุใดทุกโปรแกรมภาษาซีต้องมีฟังก์ชัน main()?',
        'choices': [(True, 'เป็นจุดเริ่มต้นแรกที่โปรแกรมภาษาซีจะเรียกทำงานเสมอ'), (False, 'เพื่อเปลี่ยนสีพื้นหลังหน้าจอ'), (False, 'ใช้เก็บหมายเหตุเท่านั้น'), (False, 'เป็นฟังก์ชันเสริมที่ใส่หรือไม่ใส่ก็ได้')],
    },
    {
        'q': 'เครื่องหมายปีกกา { } ในภาษาซีใช้ทำหน้าที่อะไร?',
        'choices': [(True, 'กำหนดขอบเขตเริ่มต้นและสิ้นสุดของบล็อกคำสั่งหรือฟังก์ชัน'), (False, 'ใช้จบคำสั่งแทนเครื่องหมายเซมิโคลอน'), (False, 'ใช้ใส่ข้อความที่จะแสดงผล'), (False, 'ใช้หารเอาเศษ')],
    },
    {
        'q': 'คำสั่งในภาษาซีทุกคำสั่งต้องปิดท้ายด้วยเครื่องหมายใด?',
        'choices': [(True, 'เซมิโคลอน ( ; )'), (False, 'โคลอน ( : )'), (False, 'จุลภาค ( , )'), (False, 'เครื่องหมายตกใจ ( ! )')],
    },
    {
        'q': 'ข้อใดคือการเขียน Comment (หมายเหตุที่ไม่ถูกคอมไพล์) ในภาษาซีที่ถูกต้อง?',
        'choices': [(True, '// คำอธิบาย หรือ /* คำอธิบาย */'), (False, '# คำอธิบาย'), (False, '<!-- คำอธิบาย -->'), (False, '** คำอธิบาย **')],
    },
]


@register_clang_worksheet('clang_04')
def build_clang_04(variant_index, prev_challenge=None):
    if variant_index == 0:
        return {
            'title': 'กิจกรรมที่ 4: 111 ส่วนประกอบภาษาซี (ฝึกพิมพ์โครงสร้าง)',
            'parts': [
                _make_video_quiz('p_vq', _L04_VIDEO_POOL, count=2),
                {
                    'id': 'p_type',
                    'type': 'typing_drill',
                    'title': 'ฝึกพิมพ์โครงสร้างหลักภาษาซี 20 ครั้ง (ห้าม Copy)',
                    'prompt': 'พิมพ์สลับระหว่าง #include <stdio.h> และ int main() ให้ครบ 20 ครั้ง (ห้าม Copy/Paste)',
                    'target_lines': ['#include <stdio.h>', 'int main()'],
                    'repeat_count': 20,
                },
            ],
        }

    parts = [_make_video_quiz('p_vq', _L04_VIDEO_POOL, count=3)]
    msg = random.choice(['Hello Debsirin!', 'Welcome to C!', 'Hello World!', 'I love coding!'])

    if variant_index == 1:
        code_steps = [
            {'id': 'c1', 'text': '#include <stdio.h>'},
            {'id': 'c2', 'text': 'int main()'},
            {'id': 'c3', 'text': '{'},
            {'id': 'c4', 'text': f'    printf("{msg}\\n");'},
            {'id': 'c5', 'text': '    return 0;'},
            {'id': 'c6', 'text': '}'},
        ]
        correct = [x['id'] for x in code_steps]
        parts.append({
            'id': 'p_ord',
            'type': 'order_steps',
            'is_code': True,
            'title': 'เรียงบรรทัดโครงสร้างโปรแกรมภาษาซี',
            'prompt': 'เรียงลำดับบรรทัดโค้ดทั้ง 6 บรรทัดให้เป็นโปรแกรมภาษาซีที่คอมไพล์ผ่านได้',
            'items': _shuffled_not_equal(code_steps, correct),
            '_correct_order': correct,
        })
    else:
        parts.append({
            'id': 'p_bug',
            'type': 'fix_bug',
            'title': 'ล่าบั๊กโครงสร้างโปรแกรมภาษาซี (4 จุด)',
            'prompt': 'แก้ไขบรรทัดสีแดงให้ถูกต้องตามหลักไวยากรณ์ภาษาซี',
            'lines': [
                {'no': 1, 'code': 'include <stdio.h>', 'editable': True, 'hint': 'ลืมเครื่องหมาย # หน้า include', '_answer': '#include <stdio.h>'},
                {'no': 2, 'code': 'int main(', 'editable': True, 'hint': 'วงเล็บปิดของ main() หายไป', '_answer': 'int main()'},
                {'no': 3, 'code': '{', 'editable': False},
                {'no': 4, 'code': f'printf("{msg}")', 'editable': True, 'hint': 'ลืมเซมิโคลอน ; ปิดท้ายคำสั่ง', '_answer': f'printf("{msg}");'},
                {'no': 5, 'code': 'return 0', 'editable': True, 'hint': 'ลืมเซมิโคลอน ; ปิดท้าย return 0', '_answer': 'return 0;'},
                {'no': 6, 'code': '}', 'editable': False},
            ],
        })

    return {'title': 'กิจกรรมที่ 4: 111 ส่วนประกอบภาษาซี', 'parts': parts}


# =============================================================================
# Lesson 5: 200 printf (clang_05) — 5A has 20-time no-copy typing drill
# =============================================================================
_L05_VIDEO_POOL = [
    {
        'q': 'ฟังก์ชัน printf() ในภาษาซีใช้ทำหน้าที่ใด?',
        'choices': [(True, 'แสดงข้อความหรือค่าตัวแปรออกทางหน้าจอ'), (False, 'รับค่าจากแป้นพิมพ์'), (False, 'ลบตัวแปรออกจากหน่วยความจำ'), (False, 'วนซ้ำคำสั่ง')],
    },
    {
        'q': 'รหัสควบคุม \\n และ \\t แตกต่างกันอย่างไร?',
        'choices': [(True, '\\n ใช้ขึ้นบรรทัดใหม่ ส่วน \\t ใช้เว้นวรรคแบบแท็บ (Tab)'), (False, '\\n ใช้เว้นแท็บ ส่วน \\t ใช้ขึ้นบรรทัดใหม่'), (False, 'ทั้งคู่ใช้ลบข้อความ'), (False, 'ใช้แสดงค่าตัวแปรทศนิยม')],
    },
    {
        'q': 'Format Specifier ใดใช้แสดงผลตัวแปรชนิดจำนวนเต็ม (int)?',
        'choices': [(True, '%d'), (False, '%f'), (False, '%c'), (False, '%s')],
    },
    {
        'q': 'หากต้องการแสดงค่า float ให้มีทศนิยม 2 ตำแหน่ง ต้องใช้ Format Specifier ใด?',
        'choices': [(True, '%.2f'), (False, '%2d'), (False, '%c2'), (False, '%.2d')],
    },
    {
        'q': 'Format Specifier ใดใช้แสดงผลอักขระ 1 ตัว (char)?',
        'choices': [(True, '%c'), (False, '%d'), (False, '%f'), (False, '%n')],
    },
]


@register_clang_worksheet('clang_05')
def build_clang_05(variant_index, prev_challenge=None):
    if variant_index == 0:
        pair = random.choice([
            ['printf("Hello C\\n");', 'printf("Score = %d\\n", score);'],
            ['printf("Debsirin\\n");', 'printf("Age = %d\\n", age);'],
            ['printf("Start\\tNow\\n");', 'printf("Num = %d\\n", num);'],
        ])
        return {
            'title': 'กิจกรรมที่ 5: 200 printf (ฝึกพิมพ์คำสั่ง)',
            'parts': [
                _make_video_quiz('p_vq', _L05_VIDEO_POOL, count=2),
                {
                    'id': 'p_type',
                    'type': 'typing_drill',
                    'title': 'ฝึกพิมพ์คำสั่ง printf 20 ครั้ง (ห้าม Copy)',
                    'prompt': 'พิมพ์คำสั่ง printf() สลับกันให้ตรงทุกตัวอักษรและเครื่องหมายครบ 20 ครั้ง',
                    'target_lines': pair,
                    'repeat_count': 20,
                },
            ],
        }

    parts = [_make_video_quiz('p_vq', _L05_VIDEO_POOL, count=3)]

    if variant_index == 1:
        age = random.randint(15, 18)
        gpa = random.choice(['3.50', '3.75', '3.85', '3.92'])
        grade = random.choice(['A', 'B', 'C'])
        parts.append({
            'id': 'p_fb',
            'type': 'fill_blank',
            'normalize': 'code',
            'title': 'เติม Format Specifier และ Escape Sequence ใน printf',
            'prompt': 'คลิกชิปคำสั่งเพื่อเติมรหัสควบคุมรูปแบบให้ตรงกับชนิดข้อมูล',
            'word_bank': ['%d', '%.2f', '%c', '%s', '\\n', '\\t'],
            'code_lines': [
                f'int age = {age};',
                f'float gpa = {gpa};',
                f"char grade = '{grade}';",
                'printf("Age = {{b1}}{{b2}}", age);',
                'printf("GPA = {{b3}}\\n", gpa);',
                'printf("Grade:{{b4}}{{b5}}\\n", grade);',
            ],
            'blanks': [
                {'id': 'b1', 'placeholder': 'int', '_answer': '%d'},
                {'id': 'b2', 'placeholder': 'ขึ้นบรรทัดใหม่', '_answer': '\\n'},
                {'id': 'b3', 'placeholder': 'ทศนิยม 2 ตำแหน่ง', '_answer': '%.2f'},
                {'id': 'b4', 'placeholder': 'แท็บ', '_answer': '\\t'},
                {'id': 'b5', 'placeholder': 'char', '_answer': '%c'},
            ],
        })
    else:
        n1 = random.randint(5, 25)
        n2 = random.randint(2, 9)
        parts.append({
            'id': 'p_bug',
            'type': 'fix_bug',
            'title': 'ล่าบั๊กคำสั่ง printf (3 จุด)',
            'prompt': 'แก้ไขบรรทัดสีแดงให้คอมไพล์และแสดงผลถูกต้อง',
            'lines': [
                {'no': 1, 'code': f'int x = {n1};', 'editable': False},
                {'no': 2, 'code': 'print("Hello\\n");', 'editable': True, 'hint': 'ในภาษาซีใช้ฟังก์ชัน printf ไม่ใช่ print', '_answer': 'printf("Hello\\n");'},
                {'no': 3, 'code': 'printf("x = %f\\n", x);', 'editable': True, 'hint': 'x เป็น int ต้องใช้ %d แทน %f', '_answer': 'printf("x = %d\\n", x);'},
                {'no': 4, 'code': 'printf("End")', 'editable': True, 'hint': 'ลืมเซมิโคลอน ; ปิดท้ายคำสั่ง', '_answer': 'printf("End");'},
            ],
        })
        parts.append({
            'id': 'p_to',
            'type': 'trace_output',
            'title': 'ทายผลลัพธ์จากคำสั่ง printf',
            'prompt': 'ดูโค้ดด้านซ้ายแล้วตอบผลลัพธ์ให้ถูกต้อง',
            'code_lines': [
                f'int a = {n1}, b = {n2};',
                'printf("A=%d\\n", a);',
                'printf("SUM=%d", a + b);',
            ],
            'questions': [
                {'id': 'q1', 'label': 'บรรทัดที่ 1 จะแสดงข้อความใด?', 'input_type': 'text', '_answer': f'A={n1}'},
                {'id': 'q2', 'label': 'บรรทัดที่ 2 จะแสดงข้อความใด?', 'input_type': 'text', '_answer': f'SUM={n1 + n2}'},
            ],
        })

    return {'title': 'กิจกรรมที่ 5: 200 printf', 'parts': parts}


# =============================================================================
# Lesson 6: 210 ตัวแปร (clang_06)
# =============================================================================
_L06_VIDEO_POOL = [
    {
        'q': 'กฎการตั้งชื่อตัวแปร (Identifier) ในภาษาซี ข้อใดถูกต้อง?',
        'choices': [(True, 'ขึ้นต้นด้วยตัวอักษรภาษาอังกฤษหรือ _ เท่านั้น ห้ามขึ้นต้นด้วยตัวเลข'), (False, 'ขึ้นต้นด้วยตัวเลขได้เสมอ'), (False, 'สามารถเว้นวรรคกลางชื่อได้'), (False, 'สามารถตั้งชื่อซ้ำกับ int หรือ if ได้')],
    },
    {
        'q': 'ตัวแปรชื่อ score และ Score ในภาษาซีถือเป็นตัวแปรเดียวกันหรือไม่?',
        'choices': [(True, 'คนละตัวกัน เพราะภาษาซีเป็น Case-sensitive'), (False, 'เป็นตัวแปรเดียวกันเสมอ'), (False, 'ระบบจะลบตัวที่สองทิ้ง'), (False, 'ใช้ชื่อขึ้นต้นด้วยตัวพิมพ์ใหญ่ไม่ได้')],
    },
    {
        'q': 'ชนิดข้อมูลใดเหมาะสมที่สุดสำหรับการเก็บตัวอักษรเพียง 1 ตัว (เช่น เกรด \'A\')?',
        'choices': [(True, 'char (ขนาด 1 byte)'), (False, 'int (ขนาด 4 bytes)'), (False, 'double (ขนาด 8 bytes)'), (False, 'float (ขนาด 4 bytes)')],
    },
    {
        'q': 'ชนิดข้อมูลใดเก็บเลขทศนิยมได้ความละเอียดสูงกว่าและใช้หน่วยความจำมากกว่า (8 bytes)?',
        'choices': [(True, 'double'), (False, 'float'), (False, 'int'), (False, 'char')],
    },
    {
        'q': 'ข้อใดเป็นชื่อตัวแปรที่ "ผิดกฎ" ของภาษาซี?',
        'choices': [(True, '2score'), (False, '_total'), (False, 'studentAge'), (False, 'room_no')],
    },
]


@register_clang_worksheet('clang_06')
def build_clang_06(variant_index, prev_challenge=None):
    parts = [_make_video_quiz('p_vq', _L06_VIDEO_POOL, count=3)]

    if variant_index == 0:
        valid_pool = ['score', '_count', 'student_id', 'roomNo', 'age2', 'totalSum', 'max_val']
        invalid_pool = ['1score', 'my name', 'int', 'total-sum', 'return', 'price$', 'for']
        chosen_ok = random.sample(valid_pool, 4)
        chosen_bad = random.sample(invalid_pool, 4)
        items = (
            [{'id': f'ok{i}', 'text': name, '_cat': 'valid'} for i, name in enumerate(chosen_ok)]
            + [{'id': f'bad{i}', 'text': name, '_cat': 'invalid'} for i, name in enumerate(chosen_bad)]
        )
        random.shuffle(items)
        parts.append({
            'id': 'p_cls',
            'type': 'classify',
            'title': 'จัดหมวดหมู่ชื่อตัวแปรภาษาซี (ถูกกฎ vs ผิดกฎ)',
            'prompt': 'พิจารณาชื่อตัวแปรทั้ง 8 ชื่อแล้วแยกใส่หมวดให้ถูกต้อง',
            'categories': [
                {'id': 'valid', 'label': 'ตั้งชื่อได้ (ถูกกฎ)'},
                {'id': 'invalid', 'label': 'ตั้งชื่อไม่ได้ (ผิดกฎ)'},
            ],
            'items': items,
        })
    elif variant_index == 1:
        age = random.randint(15, 19)
        height = random.choice(['168.5', '172.5', '175.0', '164.2'])
        pi_val = '3.141592653589'
        init = random.choice(['T', 'S', 'P', 'K'])
        parts.append({
            'id': 'p_fb',
            'type': 'fill_blank',
            'normalize': 'code',
            'title': 'เลือกชนิดข้อมูล (Data Type) ให้ตรงกับค่า',
            'prompt': 'คลิกชิปชนิดข้อมูลด้านบนเพื่อเติมให้เหมาะสมกับค่าที่ต้องการเก็บ',
            'word_bank': ['int', 'float', 'double', 'char'],
            'code_lines': [
                f'{{{{b1}}}} age = {age};            // จำนวนเต็ม',
                f'{{{{b2}}}} height = {height};       // ทศนิยมทั่วไป',
                f'{{{{b3}}}} pi = {pi_val}; // ทศนิยมความละเอียดสูง',
                f"{{{{b4}}}} initial = '{init}';         // อักขระ 1 ตัว",
            ],
            'blanks': [
                {'id': 'b1', 'placeholder': 'ชนิดข้อมูล', '_answer': 'int'},
                {'id': 'b2', 'placeholder': 'ชนิดข้อมูล', '_answer': 'float'},
                {'id': 'b3', 'placeholder': 'ชนิดข้อมูล', '_answer': 'double'},
                {'id': 'b4', 'placeholder': 'ชนิดข้อมูล', '_answer': 'char'},
            ],
        })
    else:
        age = random.randint(15, 18)
        score = random.choice(['8.5', '9.0', '7.5'])
        grade = random.choice(['A', 'B', 'C'])
        parts.append({
            'id': 'p_bug',
            'type': 'fix_bug',
            'title': 'ล่าบั๊กการประกาศตัวแปร (4 จุด)',
            'prompt': 'แก้ไขแต่ละบรรทัดสีแดงให้ถูกต้องตามคำใบ้',
            'lines': [
                {'no': 1, 'code': 'int 1num = 5;', 'editable': True, 'hint': 'ห้ามขึ้นต้นด้วยตัวเลข — แก้ชื่อตัวแปรเป็น num1', '_answer': 'int num1 = 5;'},
                {'no': 2, 'code': f'float my score = {score};', 'editable': True, 'hint': 'ห้ามเว้นวรรค — แก้ชื่อตัวแปรเป็น my_score', '_answer': f'float my_score = {score};'},
                {'no': 3, 'code': f'char grade = "{grade}";', 'editable': True, 'hint': "char ต้องใช้เครื่องหมาย ' ' ไม่ใช่ \" \"", '_answer': f"char grade = '{grade}';"},
                {'no': 4, 'code': f'int age = {age}', 'editable': True, 'hint': 'ลืมเซมิโคลอน ; ปิดท้ายคำสั่ง', '_answer': f'int age = {age};'},
            ],
        })

    return {'title': 'กิจกรรมที่ 6: 210 ตัวแปร', 'parts': parts}


# =============================================================================
# Lesson 7: 300 ตัวแปรกับการคำนวณ (clang_07)
# =============================================================================
_L07_VIDEO_POOL = [
    {
        'q': 'ตัวดำเนินการ % (Modulo) ในภาษาซีใช้ทำหน้าที่ใด?',
        'choices': [(True, 'หาเศษจากการหาร และใช้ได้กับจำนวนเต็ม (int) เท่านั้น'), (False, 'คำนวณเปอร์เซ็นต์ของทศนิยม'), (False, 'ยกกำลังสอง'), (False, 'หารปัดเศษขึ้น')],
    },
    {
        'q': 'ลำดับความสำคัญของตัวดำเนินการทางคณิตศาสตร์จากมากไปน้อยคือข้อใด?',
        'choices': [(True, '() → * / % → + -'), (False, '+ - → * / % → ()'), (False, '* / % → () → + -'), (False, 'ทำจากขวาไปซ้ายเสมอ')],
    },
    {
        'q': 'ผลลัพธ์ของนิพจน์ 5 + 3 * 2 % 4 ในภาษาซีมีค่าเท่าใด?',
        'choices': [(True, '7'), (False, '0'), (False, '4'), (False, '11')],
    },
    {
        'q': 'หาก int x = 7, y = 2; แล้วคำสั่ง int z = x / y; ตัวแปร z จะเก็บค่าเท่าใด?',
        'choices': [(True, '3 (ตัดเศษทศนิยมทิ้ง)'), (False, '3.5'), (False, '4 (ปัดขึ้น)'), (False, '1 (ได้เศษ)')],
    },
    {
        'q': 'ถ้าต้องการหาค่าเฉลี่ยของคะแนนจำนวนเต็ม 3 วิชาให้ได้ทศนิยมถูกต้อง ควรหารด้วยอะไร?',
        'choices': [(True, '3.0 (เลขทศนิยม)'), (False, '3 (เลขจำนวนเต็ม)'), (False, '% 3'), (False, '* 3')],
    },
]


@register_clang_worksheet('clang_07')
def build_clang_07(variant_index, prev_challenge=None):
    parts = [_make_video_quiz('p_vq', _L07_VIDEO_POOL, count=2)]

    if variant_index == 0:
        a0 = random.randint(3, 9)
        b0 = random.randint(2, 6)
        a1 = a0 + 4
        c1 = a1 * b0
        b1 = c1 % 5
        a2 = a1 + b1
        parts.append({
            'id': 'p_vt',
            'type': 'var_trace',
            'title': 'ติดตามกล่องตัวแปรทีละบรรทัด',
            'prompt': 'คำนวณและกรอกค่าปัจจุบันของตัวแปร a, b, c หลังจบแต่ละบรรทัด (หากยังไม่ถูกประกาศให้พิมพ์ -)',
            'code_lines': [
                f'int a = {a0}, b = {b0}, c = 0;',
                'a = a + 4;',
                'c = a * b;',
                'b = c % 5;',
                'a = a + b;',
            ],
            'variables': ['a', 'b', 'c'],
            'steps': [
                {'id': 'st1', 'line_label': 'หลังบรรทัดที่ 1', '_values': {'a': a0, 'b': b0, 'c': 0}},
                {'id': 'st2', 'line_label': 'หลังบรรทัดที่ 2 (a=a+4)', '_values': {'a': a1, 'b': b0, 'c': 0}},
                {'id': 'st3', 'line_label': 'หลังบรรทัดที่ 3 (c=a*b)', '_values': {'a': a1, 'b': b0, 'c': c1}},
                {'id': 'st4', 'line_label': 'หลังบรรทัดที่ 4 (b=c%5)', '_values': {'a': a1, 'b': b1, 'c': c1}},
                {'id': 'st5', 'line_label': 'หลังบรรทัดที่ 5 (a=a+b)', '_values': {'a': a2, 'b': b1, 'c': c1}},
            ],
        })
    elif variant_index == 1:
        a = random.randint(2, 9)
        b = random.randint(2, 6)
        c = random.randint(2, 5)
        x = random.randint(11, 29)
        y = random.randint(3, 6)
        parts.append({
            'id': 'p_to',
            'type': 'trace_output',
            'title': 'คำนวณผลลัพธ์ตามลำดับความสำคัญ',
            'prompt': 'ตอบผลลัพธ์เป็นตัวเลขให้ถูกต้องตามกฎภาษาซี',
            'code_lines': [
                f'int a = {a}, b = {b}, c = {c};',
                f'int x = {x}, y = {y};',
                '1) a + b * c',
                '2) (a + b) * c',
                '3) x / y   // หารจำนวนเต็ม',
                '4) x % y   // หารเอาเศษ',
            ],
            'questions': [
                {'id': 'q1', 'label': f'{a} + {b} * {c} =', 'input_type': 'number', '_answer': a + b * c},
                {'id': 'q2', 'label': f'({a} + {b}) * {c} =', 'input_type': 'number', '_answer': (a + b) * c},
                {'id': 'q3', 'label': f'{x} / {y} (int) =', 'input_type': 'number', '_answer': x // y},
                {'id': 'q4', 'label': f'{x} % {y} =', 'input_type': 'number', '_answer': x % y},
            ],
        })
    else:
        n1 = random.randint(10, 20)
        n2 = random.randint(3, 7)
        parts.append({
            'id': 'p_fb',
            'type': 'fill_blank',
            'normalize': 'code',
            'title': 'เติมตัวดำเนินการให้ได้ผลลัพธ์ตรงตามเป้าหมาย',
            'prompt': 'คลิกเลือกตัวดำเนินการ (+, -, *, /, %) ที่ทำให้ได้ค่าตามคอมเมนต์ด้านหลัง',
            'word_bank': ['+', '-', '*', '/', '%'],
            'code_lines': [
                f'int x = {n1}, y = {n2};',
                f'int r1 = x {{{{b1}}}} y; // ต้องการผลลัพธ์ = {n1 * n2}',
                f'int r2 = x {{{{b2}}}} y; // ต้องการเศษจากการหาร = {n1 % n2}',
                f'int r3 = x {{{{b3}}}} y; // ต้องการผลหารตัดเศษ = {n1 // n2}',
            ],
            'blanks': [
                {'id': 'b1', 'placeholder': '?', '_answer': '*'},
                {'id': 'b2', 'placeholder': '?', '_answer': '%'},
                {'id': 'b3', 'placeholder': '?', '_answer': '/'},
            ],
        })
        parts.append({
            'id': 'p_bug',
            'type': 'fix_bug',
            'title': 'แก้บั๊กสูตรคำนวณค่าเฉลี่ย (2 จุด)',
            'prompt': 'แก้ไขบรรทัดสีแดงให้คำนวณค่าเฉลี่ยทศนิยมได้อย่างถูกต้อง',
            'lines': [
                {'no': 1, 'code': 'float a = 80, b = 90;', 'editable': False},
                {'no': 2, 'code': 'float avg = a + b / 2.0;', 'editable': True, 'hint': 'ต้องใส่วงเล็บครอบ (a + b) เพื่อบวกก่อนหาร', '_answer': 'float avg = (a + b) / 2.0;', '_accept': ['float avg = (b + a) / 2.0;', 'float avg = (a + b) / 2.0f;']},
                {'no': 3, 'code': 'printf("%.2f", avg)', 'editable': True, 'hint': 'ลืมเซมิโคลอน ; ปิดท้ายคำสั่ง', '_answer': 'printf("%.2f", avg);'},
            ],
        })

    return {'title': 'กิจกรรมที่ 7: 300 ตัวแปรกับการคำนวณ', 'parts': parts}


# =============================================================================
# Lesson 8: 301 ตัวแปรกับรูปแบบย่อ (clang_08)
# =============================================================================
_L08_VIDEO_POOL = [
    {
        'q': 'คำสั่ง x += 10; มีความหมายตรงกับคำสั่งรูปเต็มข้อใด?',
        'choices': [(True, 'x = x + 10;'), (False, 'x = 10;'), (False, 'x = x * 10;'), (False, '10 = x + 10;')],
    },
    {
        'q': 'คำสั่ง y *= 2; มีความหมายตรงกับข้อใด?',
        'choices': [(True, 'y = y * 2;'), (False, 'y = y + 2;'), (False, 'y = 2;'), (False, 'y = y / 2;')],
    },
    {
        'q': 'คำสั่ง z %= 3; ทำหน้าที่อะไร?',
        'choices': [(True, 'หาร z ด้วย 3 แล้วนำเศษไปเก็บกลับใน z'), (False, 'คูณ z ด้วย 3%'), (False, 'ลบ z ออก 3'), (False, 'เพิ่มค่า z ทีละ 3')],
    },
    {
        'q': 'ข้อใดอธิบายความต่างระหว่าง ++a (Prefix) และ a++ (Postfix) ได้ถูกต้อง?',
        'choices': [(True, '++a เพิ่มค่าก่อนนำไปใช้ ส่วน a++ นำค่าเดิมไปใช้ก่อนแล้วค่อยเพิ่ม'), (False, '++a เพิ่มค่าทีละ 2 ส่วน a++ เพิ่มทีละ 1'), (False, 'a++ ใช้กับ float เท่านั้น'), (False, 'ทั้งสองแบบให้ผลเหมือนกันทุกกรณี')],
    },
    {
        'q': 'กำหนด int a = 5, b = a++; หลังรันคำสั่ง ค่าของ a และ b เป็นเท่าใด?',
        'choices': [(True, 'a = 6, b = 5'), (False, 'a = 6, b = 6'), (False, 'a = 5, b = 6'), (False, 'a = 5, b = 5')],
    },
]


@register_clang_worksheet('clang_08')
def build_clang_08(variant_index, prev_challenge=None):
    parts = [_make_video_quiz('p_vq', _L08_VIDEO_POOL, count=2)]

    if variant_index == 0:
        k1 = random.randint(3, 12)
        k2 = random.randint(2, 6)
        k3 = random.randint(2, 5)
        parts.append({
            'id': 'p_fb',
            'type': 'fill_blank',
            'normalize': 'code',
            'title': 'แปลงคำสั่งเต็มเป็นตัวดำเนินการแบบย่อ',
            'prompt': 'คลิกชิปตัวดำเนินการแบบย่อเพื่อเติมลงในช่องว่าง',
            'word_bank': ['+=', '-=', '*=', '/=', '%=', '++'],
            'code_lines': [
                f'x {{{{b1}}}} {k1}; // แทน x = x + {k1};',
                f'y {{{{b2}}}} {k2}; // แทน y = y * {k2};',
                f'z {{{{b3}}}} {k3}; // แทน z = z % {k3};',
                f'w {{{{b4}}}} {k2}; // แทน w = w - {k2};',
                'i{{b5}};     // แทน i = i + 1;',
            ],
            'blanks': [
                {'id': 'b1', 'placeholder': '?', '_answer': '+='},
                {'id': 'b2', 'placeholder': '?', '_answer': '*='},
                {'id': 'b3', 'placeholder': '?', '_answer': '%='},
                {'id': 'b4', 'placeholder': '?', '_answer': '-='},
                {'id': 'b5', 'placeholder': '?', '_answer': '++'},
            ],
        })
    elif variant_index == 1:
        x0 = random.randint(4, 10)
        y0 = random.randint(3, 8)
        x1 = x0 + 5
        y1 = y0 * 2
        x2 = x1 - 3
        y2 = y1 % 5
        parts.append({
            'id': 'p_vt',
            'type': 'var_trace',
            'title': 'ติดตามกล่องตัวแปรคำสั่งรูปแบบย่อ',
            'prompt': 'คำนวณค่าของ x และ y หลังจบแต่ละบรรทัด',
            'code_lines': [
                f'int x = {x0}, y = {y0};',
                'x += 5;',
                'y *= 2;',
                'x -= 3;',
                'y %= 5;',
            ],
            'variables': ['x', 'y'],
            'steps': [
                {'id': 's1', 'line_label': 'หลังบรรทัดที่ 1', '_values': {'x': x0, 'y': y0}},
                {'id': 's2', 'line_label': 'หลัง x += 5', '_values': {'x': x1, 'y': y0}},
                {'id': 's3', 'line_label': 'หลัง y *= 2', '_values': {'x': x1, 'y': y1}},
                {'id': 's4', 'line_label': 'หลัง x -= 3', '_values': {'x': x2, 'y': y1}},
                {'id': 's5', 'line_label': 'หลัง y %= 5', '_values': {'x': x2, 'y': y2}},
            ],
        })
    else:
        a0 = random.randint(3, 12)
        c0 = random.randint(3, 12)
        parts.append({
            'id': 'p_vt',
            'type': 'var_trace',
            'title': 'เปรียบเทียบค่า a++ (Postfix) vs ++c (Prefix)',
            'prompt': 'กรอกค่าของ a, b และ c, d หลังจบแต่ละคำสั่ง',
            'code_lines': [
                f'int a = {a0}, c = {c0};',
                'int b = a++;  // Postfix',
                'int d = ++c;  // Prefix',
            ],
            'variables': ['a', 'b', 'c', 'd'],
            'steps': [
                {'id': 's1', 'line_label': 'หลัง b = a++; (ใส่ค่า d เป็น 0)', '_values': {'a': a0 + 1, 'b': a0, 'c': c0, 'd': 0}},
                {'id': 's2', 'line_label': 'หลัง d = ++c;', '_values': {'a': a0 + 1, 'b': a0, 'c': c0 + 1, 'd': c0 + 1}},
            ],
        })
        parts.append({
            'id': 'p_to',
            'type': 'trace_output',
            'title': 'สรุปความเข้าใจ Postfix / Prefix',
            'prompt': 'เลือกคำตอบที่ถูกต้องทั้ง 2 ข้อ',
            'code_lines': [
                'int b = a++; // Postfix',
                'int d = ++c; // Prefix',
            ],
            'questions': [
                {'id': 'q1', 'label': 'รูปแบบใด "เพิ่มค่าก่อน แล้วค่อยนำไปใช้งาน"?', 'input_type': 'select',
                 'options': [{'value': 'pre', 'label': '++c (Prefix)'}, {'value': 'post', 'label': 'a++ (Postfix)'}],
                 '_answer': 'pre'},
                {'id': 'q2', 'label': 'ค่าของ b กับ a ในคำสั่ง b = a++; ต่างกันเท่าใด (a - b)?', 'input_type': 'number', '_answer': 1},
            ],
        })

    return {'title': 'กิจกรรมที่ 8: 301 ตัวแปรกับรูปแบบย่อ', 'parts': parts}


# =============================================================================
# Lesson 9: 310 scanf (clang_09) — 9A has 20-time no-copy typing drill
# =============================================================================
_L09_VIDEO_POOL = [
    {
        'q': 'เหตุใดในคำสั่ง scanf("%d", &num); จึงต้องใส่เครื่องหมาย & หน้าตัวแปร?',
        'choices': [(True, 'เพื่อส่งตำแหน่งที่อยู่ (Address) ในหน่วยความจำให้ scanf นำค่าไปเก็บได้'), (False, 'เพื่อสั่งขึ้นบรรทัดใหม่'), (False, 'เพื่อคูณค่าตัวแปรด้วย 2'), (False, 'เป็นตัวเลือกเสริม ไม่จำเป็นต้องใส่ก็ได้')],
    },
    {
        'q': 'หากต้องการรับค่าจำนวนเต็ม 1 ตัวเก็บไว้ในตัวแปร age ต้องเขียนอย่างไร?',
        'choices': [(True, 'scanf("%d", &age);'), (False, 'scanf("%d", age);'), (False, 'printf("%d", &age);'), (False, 'scanf("%f", &age);')],
    },
    {
        'q': 'ข้อใดคือคำสั่งรับค่าเลขทศนิยม (float) เก็บในตัวแปร weight?',
        'choices': [(True, 'scanf("%f", &weight);'), (False, 'scanf("%d", &weight);'), (False, 'scanf("%c", &weight);'), (False, 'scanf("%f", weight);')],
    },
    {
        'q': 'ข้อใดรับค่าจำนวนเต็ม 2 ตัว (a และ b) ในคำสั่ง scanf เดียวได้ถูกต้อง?',
        'choices': [(True, 'scanf("%d %d", &a, &b);'), (False, 'scanf("%d %d", a, b);'), (False, 'scanf(&a, &b, "%d %d");'), (False, 'scanf("%d, %d", a + b);')],
    },
    {
        'q': 'หากผู้ใช้พิมพ์ตัวอักษรใส่ช่องที่ scanf รอรับ %d จะเกิดอะไรขึ้น?',
        'choices': [(True, 'อ่านค่าไม่สำเร็จและตัวอักษรค้างอยู่ใน Input Buffer ทำให้ตัวแปรไม่ได้ค่าที่ถูกต้อง'), (False, 'ระบบจะแปลงตัวอักษรเป็นเลขสุ่มอัตโนมัติ'), (False, 'โปรแกรมจะลบไฟล์โค้ดทิ้ง'), (False, 'จะรับค่าเป็น 100 เสมอ')],
    },
]


@register_clang_worksheet('clang_09')
def build_clang_09(variant_index, prev_challenge=None):
    if variant_index == 0:
        pair = random.choice([
            ['scanf("%d", &num);', 'scanf("%f", &score);'],
            ['scanf("%d", &age);', 'scanf("%f", &height);'],
            ['scanf("%d", &val);', 'scanf("%f", &price);'],
        ])
        return {
            'title': 'กิจกรรมที่ 9: 310 scanf (ฝึกพิมพ์คำสั่ง)',
            'parts': [
                _make_video_quiz('p_vq', _L09_VIDEO_POOL, count=2),
                {
                    'id': 'p_type',
                    'type': 'typing_drill',
                    'title': 'ฝึกพิมพ์คำสั่ง scanf 20 ครั้ง (ห้าม Copy)',
                    'prompt': 'พิมพ์สลับกันให้จำแม่นเรื่องเครื่องหมาย & และ " " จนครบ 20 ครั้ง',
                    'target_lines': pair,
                    'repeat_count': 20,
                },
            ],
        }

    parts = [_make_video_quiz('p_vq', _L09_VIDEO_POOL, count=3)]

    if variant_index == 1:
        parts.append({
            'id': 'p_fb',
            'type': 'fill_blank',
            'normalize': 'code',
            'title': 'เติมคำสั่ง scanf ให้โปรแกรมรับค่าได้สมบูรณ์',
            'prompt': 'คลิกชิปคำสั่งด้านบนเพื่อเติมให้ครบทุกช่อง',
            'word_bank': ['scanf', '%d', '%f', '&a', '&b', 'a'],
            'code_lines': [
                'int a;',
                'float b;',
                '{{b1}}("{{b2}}", {{b3}}); // รับจำนวนเต็มเก็บใน a',
                'scanf("{{b4}}", {{b5}});  // รับทศนิยมเก็บใน b',
                'printf("sum = %.2f\\n", a + b);',
            ],
            'blanks': [
                {'id': 'b1', 'placeholder': 'ฟังก์ชันรับค่า', '_answer': 'scanf'},
                {'id': 'b2', 'placeholder': 'int', '_answer': '%d'},
                {'id': 'b3', 'placeholder': 'ที่อยู่ของ a', '_answer': '&a'},
                {'id': 'b4', 'placeholder': 'float', '_answer': '%f'},
                {'id': 'b5', 'placeholder': 'ที่อยู่ของ b', '_answer': '&b'},
            ],
        })
    else:
        parts.append({
            'id': 'p_bug',
            'type': 'fix_bug',
            'title': 'ล่าบั๊กคำสั่ง scanf และ printf (4 จุด)',
            'prompt': 'แก้ไขบรรทัดสีแดงให้ถูกต้องตามหลักภาษาซี',
            'lines': [
                {'no': 1, 'code': 'int num; float gpa;', 'editable': False},
                {'no': 2, 'code': 'scanf("%d", num);', 'editable': True, 'hint': 'ลืมเครื่องหมาย & หน้าตัวแปร num', '_answer': 'scanf("%d", &num);'},
                {'no': 3, 'code': 'scanf("%d", &gpa);', 'editable': True, 'hint': 'gpa เป็น float ต้องใช้ %f', '_answer': 'scanf("%f", &gpa);'},
                {'no': 4, 'code': 'printf("%d", &num);', 'editable': True, 'hint': 'printf ไม่ต้องใส่ & หน้าตัวแปร', '_answer': 'printf("%d", num);'},
                {'no': 5, 'code': 'scanf("%d", &num)', 'editable': True, 'hint': 'ลืมเซมิโคลอน ; ปิดท้ายคำสั่ง', '_answer': 'scanf("%d", &num);'},
            ],
        })

    return {'title': 'กิจกรรมที่ 9: 310 scanf', 'parts': parts}
