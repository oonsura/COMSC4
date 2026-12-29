"""
Semester 2 Upgraded Multi-Part Interactive Worksheets (Non-Sorting Topics)

Topics covered (leaving Bubble / Selection / Insertion Sort untouched):
- sem2_linear_search: การค้นหาข้อมูลแบบเรียงลำดับ (Linear Search, 1-based index)
- sem2_binary_search: การค้นหาข้อมูลแบบเรียงทวิภาค (Binary Search, 1-based index, mid=ceil((L+R)/2))
- sem2_leap_year:     ปีอธิกสุรทิน (พ.ศ. และ ค.ศ., กฎหาร 400 / 100 / 4)

Each topic provides 3 neighbor-safe variants (ชุด A / ชุด B / ชุด C) selected by
(class_number + order_no) % 3, and every attempt generates fresh random data.
"""
import random
from .clang_worksheets import register_clang_worksheet


def _make_concept_quiz(part_id, pool, count=2, title='เช็กความเข้าใจจากบทเรียน'):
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
            'id': f'cq{idx}',
            'question': item['q'],
            'choices': choices,
            '_answer': answer_id,
        })
    return {
        'id': part_id,
        'type': 'video_quiz',
        'title': title,
        'prompt': 'ตอบคำถามหลักการสำคัญจากบทเรียนให้ถูกต้องครบทุกข้อ',
        'badge_label': 'เช็กความเข้าใจบทเรียน',
        'badge_cls': 'bg-primary',
        'badge_icon': 'bi-lightbulb-fill',
        'tip_text': 'ทบทวนเนื้อหาบทเรียนและทดลองเล่นสื่อจำลองก่อนตอบ (หากตอบผิด ระบบจะสุ่มโจทย์ใหม่ทั้งหมด)',
        '_summary_label': 'ตอบคำถามความเข้าใจบทเรียน',
        '_fail_tip': 'ทบทวนหลักการสำคัญจากบทเรียนอีกครั้งก่อนตอบ',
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


def _prev_signature(prev_challenge):
    """Extract a simple signature from prev_challenge to avoid repeating identical random data."""
    if not isinstance(prev_challenge, dict):
        return None
    for part in (prev_challenge.get('parts') or []):
        av = part.get('array_visual')
        if isinstance(av, dict) and av.get('numbers'):
            return tuple(av['numbers'])
        if part.get('type') == 'var_trace' and part.get('steps'):
            return tuple(st.get('line_label', '') for st in part['steps'])
        if part.get('type') == 'classify' and part.get('items'):
            return tuple(it.get('text', '') for it in part['items'])
    return None


def _gen_unsorted_unique(n, low=1, high=99, exclude_sig=None):
    for _ in range(40):
        nums = random.sample(range(low, high + 1), n)
        if nums == sorted(nums) or nums == sorted(nums, reverse=True):
            nums[0], nums[-1] = nums[-1], nums[0]
        if exclude_sig is None or tuple(nums) != exclude_sig:
            return nums
    return nums


def _gen_sorted_unique(n, low=2, high=98, exclude_sig=None):
    for _ in range(40):
        nums = sorted(random.sample(range(low, high + 1), n))
        if exclude_sig is None or tuple(nums) != exclude_sig:
            return nums
    return nums


# =============================================================================
# 1. การค้นหาข้อมูลแบบเรียงลำดับ (sem2_linear_search)
# =============================================================================
_LS_CONCEPT_POOL = [
    {
        'q': 'การค้นหาข้อมูลแบบเรียงลำดับ (Linear Search) ในบทเรียนเริ่มต้นตรวจสอบจากตำแหน่งใด?',
        'choices': [
            (True, 'ตำแหน่งแรกสุด คือ index 1 แล้วไล่ไปทางขวาทีละช่อง'),
            (False, 'ตำแหน่งกึ่งกลางของชุดข้อมูลเสมอ'),
            (False, 'ตำแหน่งสุดท้ายแล้วไล่ย้อนกลับมาข้างหน้า'),
            (False, 'สุ่มเลือกตำแหน่งใดก็ได้แล้วเทียบครั้งเดียว'),
        ],
    },
    {
        'q': 'ข้อใดกล่าวถูกต้องเกี่ยวกับเงื่อนไขของชุดข้อมูลก่อนใช้ Linear Search?',
        'choices': [
            (True, 'ใช้ได้กับข้อมูลทุกแบบ ไม่จำเป็นต้องเรียงลำดับมาก่อน'),
            (False, 'ต้องเรียงลำดับจากน้อยไปมากก่อนเสมอ'),
            (False, 'ต้องเรียงลำดับจากมากไปน้อยก่อนเสมอ'),
            (False, 'ต้องมีจำนวนข้อมูลเป็นเลขคู่เท่านั้น'),
        ],
    },
    {
        'q': 'เมื่อเปรียบเทียบพบว่าค่าที่ตำแหน่งปัจจุบัน "ตรงกับค่าเป้าหมาย" แล้วควรทำอย่างไร?',
        'choices': [
            (True, 'หยุดค้นหาทันที และตอบตำแหน่ง index ที่พบข้อมูล'),
            (False, 'ตรวจต่อไปจนครบตัวสุดท้ายแล้วจึงตอบ'),
            (False, 'ย้อนกลับไปตรวจ index 1 ซ้ำอีกครั้ง'),
            (False, 'สลับค่าเป้าหมายไปไว้ตำแหน่งที่ 1'),
        ],
    },
    {
        'q': 'หากมีข้อมูล N ตัว และค่าเป้าหมาย "ไม่มีอยู่" ในชุดข้อมูล Linear Search ต้องเปรียบเทียบกี่ครั้ง?',
        'choices': [
            (True, 'N ครั้ง (ตรวจครบทุกตำแหน่งตั้งแต่ index 1 ถึง N)'),
            (False, '1 ครั้งเท่านั้น'),
            (False, 'N / 2 ครั้งเสมอ'),
            (False, '0 ครั้ง เพราะรู้ก่อนแล้วว่าไม่มี'),
        ],
    },
    {
        'q': 'กรณีใดที่การค้นหาแบบเรียงลำดับทำงาน "เร็วที่สุด" (Best Case = 1 ครั้ง)?',
        'choices': [
            (True, 'ค่าเป้าหมายอยู่ที่ตำแหน่งแรก (index 1)'),
            (False, 'ค่าเป้าหมายอยู่ที่ตำแหน่งกลาง'),
            (False, 'ค่าเป้าหมายอยู่ที่ตำแหน่งสุดท้าย (index N)'),
            (False, 'ไม่มีค่าเป้าหมายอยู่ในชุดข้อมูล'),
        ],
    },
    {
        'q': 'กรณีใดที่การค้นหาแบบเรียงลำดับทำงาน "ช้าที่สุด" (Worst Case = N ครั้ง)?',
        'choices': [
            (True, 'ค่าเป้าหมายอยู่ที่ตำแหน่งสุดท้าย หรือไม่พบข้อมูลในชุดข้อมูล'),
            (False, 'ค่าเป้าหมายอยู่ที่ตำแหน่งแรก (index 1)'),
            (False, 'ค่าเป้าหมายอยู่ที่ตำแหน่ง index 2'),
            (False, 'ชุดข้อมูลถูกเรียงลำดับจากน้อยไปมากแล้ว'),
        ],
    },
]


@register_clang_worksheet('sem2_linear_search')
def build_sem2_linear_search(variant_index, prev_challenge=None):
    prev_sig = _prev_signature(prev_challenge)
    p1 = _make_concept_quiz('p1', _LS_CONCEPT_POOL, count=2)

    if variant_index == 0:
        nums = _gen_unsorted_unique(10, 1, 99, exclude_sig=prev_sig)
        idx_pool = [
            random.choice([0, 1, 2]),
            random.choice([3, 4, 5, 6]),
            random.choice([7, 8, 9]),
        ]
        present_targets = [nums[i] for i in idx_pool]
        absent_target = random.choice([x for x in range(1, 100) if x not in nums])
        targets = present_targets + [absent_target]
        random.shuffle(targets)

        steps = []
        for i, t in enumerate(targets, start=1):
            if t in nums:
                pos1 = nums.index(t) + 1
                steps.append({
                    'id': f's{i}',
                    'line_label': f'ค้นหาค่า {t}',
                    '_values': {'index': pos1, 'จำนวนครั้งเทียบ': pos1},
                })
            else:
                steps.append({
                    'id': f's{i}',
                    'line_label': f'ค้นหาค่า {t}',
                    '_values': {'index': 0, 'จำนวนครั้งเทียบ': len(nums)},
                })

        p2 = {
            'id': 'p2',
            'type': 'var_trace',
            'title': 'ไล่ตารางค้นหาข้อมูลแบบเรียงลำดับ (10 ตัว)',
            'prompt': 'นับตำแหน่งเริ่มจาก index 1 (ซ้าย→ขวา) หากไม่พบข้อมูลให้ใส่ index = 0 และระบุจำนวนครั้งที่เปรียบเทียบให้ครบทุกแถว',
            'array_visual': {'label': 'ชุดข้อมูล 10 ตัว (index 1–10)', 'numbers': nums},
            'variables': ['index', 'จำนวนครั้งเทียบ'],
            'steps': steps,
            '_fail_tip': 'นับตำแหน่งเริ่มจาก index 1 จากซ้ายไปขวา หากไม่พบใส่ index = 0 และเทียบครบ 10 ครั้ง',
        }
        p3 = {
            'id': 'p3',
            'type': 'trace_output',
            'title': 'วิเคราะห์ชุดข้อมูลสุ่มนี้',
            'prompt': 'ตอบคำถามสั้นๆ โดยอ้างอิงจากชุดข้อมูล 10 ตัวด้านบน',
            'questions': [
                {
                    'id': 'q1',
                    'label': 'ค่าใดในชุดข้อมูลนี้ที่ค้นหาได้เร็วที่สุด (เปรียบเทียบเพียง 1 ครั้ง)?',
                    'input_type': 'number',
                    '_answer': nums[0],
                },
                {
                    'id': 'q2',
                    'label': 'หากค้นหาตัวเลขที่ไม่มีอยู่ในชุดข้อมูลนี้ ต้องเปรียบเทียบทั้งหมดกี่ครั้ง?',
                    'input_type': 'number',
                    '_answer': len(nums),
                },
            ],
            '_fail_tip': 'ค้นหาเร็วที่สุดคือค่าที่อยู่ index 1 ส่วนกรณีไม่พบต้องเทียบครบทุกตัว (10 ครั้ง)',
        }
        return {'title': 'การค้นหาข้อมูลแบบเรียงลำดับ (ชุด A)', 'parts': [p1, p2, p3]}

    if variant_index == 1:
        ordered_items = [
            {'id': 'st1', 'text': 'กำหนดค่าเป้าหมาย และเริ่มต้นตรวจสอบที่ตำแหน่ง index = 1'},
            {'id': 'st2', 'text': 'อ่านค่าในตำแหน่งปัจจุบัน แล้วนำมาเปรียบเทียบกับค่าเป้าหมาย'},
            {'id': 'st3', 'text': 'ถ้าค่าตรงกัน ให้หยุดค้นหาทันทีและตอบตำแหน่ง index ที่พบ'},
            {'id': 'st4', 'text': 'ถ้าค่าไม่ตรงกัน ให้เลื่อนไปตรวจสอบตำแหน่งถัดไปทางขวา (index + 1)'},
            {'id': 'st5', 'text': 'หากตรวจจนครบถึงตัวสุดท้ายแล้วยังไม่ตรงกัน ให้สรุปว่า "ไม่พบข้อมูล"'},
        ]
        correct_order = [it['id'] for it in ordered_items]
        p2 = {
            'id': 'p2',
            'type': 'order_steps',
            'title': 'เรียงขั้นตอนการทำงานของ Linear Search',
            'prompt': 'จัดเรียงขั้นตอนการค้นหาข้อมูลแบบเรียงลำดับจากขั้นแรกไปขั้นสุดท้ายให้ถูกต้อง',
            'items': _shuffled_not_equal(ordered_items, correct_order),
            '_correct_order': correct_order,
            '_fail_tip': 'เริ่มที่ index 1 → อ่านและเทียบ → ถ้าตรงหยุดตอบ → ถ้าไม่ตรงเลื่อนขวา → ถ้าหมดสรุปไม่พบ',
        }

        nums = _gen_unsorted_unique(8, 1, 99, exclude_sig=prev_sig)
        i1, i2 = sorted(random.sample(range(len(nums)), 2))
        t1, t2 = nums[i1], nums[i2]
        t_abs = random.choice([x for x in range(1, 100) if x not in nums])

        p3 = {
            'id': 'p3',
            'type': 'trace_output',
            'title': 'ทายผลการค้นหาจากชุดข้อมูลสุ่ม (8 ตัว)',
            'prompt': 'ไล่ตรวจสอบจาก index 1 ไปทางขวาทีละตำแหน่งแล้วตอบคำถามให้ครบทั้ง 4 ข้อ',
            'array_visual': {'label': 'ชุดข้อมูล 8 ตัว (index 1–8)', 'numbers': nums},
            'questions': [
                {
                    'id': 'q1',
                    'label': f'ค้นหาค่า {t1} จะพบที่ตำแหน่ง index ใด?',
                    'input_type': 'number',
                    '_answer': i1 + 1,
                },
                {
                    'id': 'q2',
                    'label': f'ค้นหาค่า {t2} ต้องเปรียบเทียบทั้งหมดกี่ครั้งจึงพบ?',
                    'input_type': 'number',
                    '_answer': i2 + 1,
                },
                {
                    'id': 'q3',
                    'label': f'ค้นหาค่า {t_abs} ผลลัพธ์เป็นอย่างไร?',
                    'input_type': 'select',
                    'options': [
                        {'value': 'found', 'label': 'พบข้อมูลในชุดข้อมูล'},
                        {'value': 'not_found', 'label': 'ไม่พบข้อมูลในชุดข้อมูล'},
                    ],
                    '_answer': 'not_found',
                },
                {
                    'id': 'q4',
                    'label': f'ค้นหาค่า {t_abs} ต้องเปรียบเทียบทั้งหมดกี่ครั้ง?',
                    'input_type': 'number',
                    '_answer': len(nums),
                },
            ],
            '_fail_tip': 'index เริ่มนับจาก 1 และจำนวนครั้งที่เทียบกรณีพบจะเท่ากับตำแหน่ง index ที่พบพอดี',
        }
        return {'title': 'การค้นหาข้อมูลแบบเรียงลำดับ (ชุด B)', 'parts': [p1, p2, p3]}

    # Variant 2 (ชุด C)
    nums10 = _gen_unsorted_unique(10, 1, 99, exclude_sig=prev_sig)
    fast_idx = random.sample([0, 1, 2], 2)
    slow_idx = random.sample([3, 4, 5, 6, 7, 8, 9], 2)
    absent2 = random.sample([x for x in range(1, 100) if x not in nums10], 2)
    cls_items = (
        [{'id': f'f{i}', 'text': f'ค้นหา {nums10[idx]}', '_cat': 'fast'} for i, idx in enumerate(fast_idx, 1)]
        + [{'id': f'm{i}', 'text': f'ค้นหา {nums10[idx]}', '_cat': 'mid_slow'} for i, idx in enumerate(slow_idx, 1)]
        + [{'id': f'n{i}', 'text': f'ค้นหา {val}', '_cat': 'not_found'} for i, val in enumerate(absent2, 1)]
    )
    random.shuffle(cls_items)
    p2 = {
        'id': 'p2',
        'type': 'classify',
        'title': 'จัดกลุ่มความเร็วในการค้นหา (Linear Search)',
        'prompt': 'ลากหรือคลิกจัดกลุ่มเป้าหมายทั้ง 6 ค่า ตามจำนวนครั้งที่ต้องเปรียบเทียบจริงจากชุดข้อมูลด้านล่าง',
        'array_visual': {'label': 'ชุดข้อมูล 10 ตัว (index 1–10)', 'numbers': nums10},
        'categories': [
            {'id': 'fast', 'label': 'เปรียบเทียบ 1–3 ครั้ง'},
            {'id': 'mid_slow', 'label': 'เปรียบเทียบ 4–10 ครั้ง'},
            {'id': 'not_found', 'label': 'ไม่พบข้อมูล (เทียบ 10 ครั้ง)'},
        ],
        'items': cls_items,
        '_fail_tip': 'ตรวจดูว่าค่าเป้าหมายอยู่ที่ index 1–3, index 4–10 หรือไม่มีอยู่ในชุดข้อมูล',
    }

    nums6 = _gen_unsorted_unique(6, 1, 99)
    target_idx = random.choice([3, 4])  # 0-based -> index 4 or 5
    target_val = nums6[target_idx]
    trace_steps = [
        {
            'id': f't{step}',
            'line_label': f'ครั้งที่ {step}',
            '_values': {
                'index': step,
                'ค่าที่ตรวจ': nums6[step - 1],
                'เทียบสะสม': step,
            },
        }
        for step in range(1, target_idx + 2)
    ]
    p3 = {
        'id': 'p3',
        'type': 'var_trace',
        'title': f'ติดตามการตรวจทีละขั้นจนพบค่าเป้าหมาย {target_val}',
        'prompt': f'กรอกตำแหน่ง index ค่าที่อ่านได้ และจำนวนครั้งเทียบสะสมตั้งแต่ครั้งที่ 1 จนพบค่า {target_val}',
        'array_visual': {
            'label': 'ชุดข้อมูล 6 ตัว (index 1–6)',
            'numbers': nums6,
            'target': target_val,
        },
        'variables': ['index', 'ค่าที่ตรวจ', 'เทียบสะสม'],
        'steps': trace_steps,
        '_fail_tip': 'เริ่มครั้งที่ 1 ที่ index 1 แล้วไล่ทีละช่องจนถึงค่าเป้าหมายที่กำหนด',
    }
    return {'title': 'การค้นหาข้อมูลแบบเรียงลำดับ (ชุด C)', 'parts': [p1, p2, p3]}


# =============================================================================
# 2. การค้นหาข้อมูลแบบเรียงทวิภาค (sem2_binary_search)
# =============================================================================
_BS_CONCEPT_POOL = [
    {
        'q': 'ข้อกำหนดสำคัญที่สุดก่อนเริ่มต้นการค้นหาข้อมูลแบบเรียงทวิภาค (Binary Search) คืออะไร?',
        'choices': [
            (True, 'ชุดข้อมูลต้องถูกเรียงลำดับจากน้อยไปมากแล้วเท่านั้น'),
            (False, 'ชุดข้อมูลต้องมีแต่เลขคู่เท่านั้น'),
            (False, 'สามารถค้นหาได้ทันทีแม้ข้อมูลยังไม่เรียงลำดับ'),
            (False, 'ต้องลบตัวที่อยู่ตรงกลางออกก่อนค้นหา'),
        ],
    },
    {
        'q': 'สำหรับข้อมูล 12 ตัว (ตารางลำดับที่ 1 ถึง 12) ค่าเริ่มต้นของ L และ R ในรอบที่ 1 คือข้อใด?',
        'choices': [
            (True, 'L = 1 และ R = 12'),
            (False, 'L = 0 และ R = 11'),
            (False, 'L = 1 และ R = 6'),
            (False, 'L = 6 และ R = 12'),
        ],
    },
    {
        'q': 'ตามกฎของบทเรียนและใบงานนี้ (ปัดทศนิยมขึ้น) เมื่อ L = 1 และ R = 12 ค่า mid มีค่าเท่าใด?',
        'choices': [
            (True, '7 (จาก (1 + 12) / 2 = 6.5 ปัดทศนิยมขึ้นเป็น 7)'),
            (False, '6 (จาก (1 + 12) / 2 = 6.5 ปัดทศนิยมลง)'),
            (False, '5'),
            (False, '8'),
        ],
    },
    {
        'q': 'หากค่าเป้าหมาย "มากกว่า" ค่าในตารางลำดับที่ mid ต้องปรับขอบเขตค้นหาอย่างไร?',
        'choices': [
            (True, 'ปรับ L = mid + 1 เพื่อค้นหาเฉพาะครึ่งขวา'),
            (False, 'ปรับ R = mid - 1 เพื่อค้นหาเฉพาะครึ่งซ้าย'),
            (False, 'ปรับ R = mid + 1'),
            (False, 'หยุดค้นหาแล้วสรุปว่าไม่พบข้อมูลทันที'),
        ],
    },
    {
        'q': 'หากค่าเป้าหมาย "น้อยกว่า" ค่าในตารางลำดับที่ mid ต้องปรับขอบเขตค้นหาอย่างไร?',
        'choices': [
            (True, 'ปรับ R = mid - 1 เพื่อค้นหาเฉพาะครึ่งซ้าย'),
            (False, 'ปรับ L = mid + 1 เพื่อค้นหาเฉพาะครึ่งขวา'),
            (False, 'ปรับ L = mid - 1'),
            (False, 'ย้อนกลับไปใช้ L = 1 และ R = 12 ใหม่'),
        ],
    },
    {
        'q': 'เงื่อนไขใดที่บ่งชี้ว่า "ไม่พบข้อมูล" ในการค้นหาแบบเรียงทวิภาค?',
        'choices': [
            (True, 'ขอบซ้ายมากกว่าขอบขวา (L > R) ไม่มีช่วงข้อมูลเหลือให้ตรวจแล้ว'),
            (False, 'ค่า mid เป็นเลขคี่'),
            (False, 'ค่าเป้าหมายน้อยกว่าค่าที่ mid ในรอบที่ 1'),
            (False, 'ค้นหาไปแล้วครบ 2 รอบ'),
        ],
    },
]


def _pick_bs_case(want_found, exact_rounds=None, min_rounds=2, max_rounds=4, exclude_sig=None):
    from .services import compute_binary_search_trace_1based

    for _ in range(180):
        s_nums = _gen_sorted_unique(12, 2, 98, exclude_sig=exclude_sig)
        if want_found:
            t = random.choice(s_nums)
        else:
            absent = [x for x in range(1, 99) if x not in s_nums]
            t = random.choice(absent)
        tr = compute_binary_search_trace_1based(s_nums, t, round_mode='ceil')
        rc = len(tr['rounds'])
        if exact_rounds is not None:
            if rc == exact_rounds:
                return s_nums, t, tr
        elif min_rounds <= rc <= max_rounds:
            return s_nums, t, tr

    # Deterministic fallback matching rules
    s_nums = sorted(random.sample(range(2, 98), 12))
    t = s_nums[1] if want_found else (s_nums[0] - 1)
    tr = compute_binary_search_trace_1based(s_nums, t, round_mode='ceil')
    return s_nums, t, tr


@register_clang_worksheet('sem2_binary_search')
def build_sem2_binary_search(variant_index, prev_challenge=None):
    prev_sig = _prev_signature(prev_challenge)
    p1 = _make_concept_quiz('p1', _BS_CONCEPT_POOL, count=2)

    if variant_index == 0:
        s_nums, target, tr = _pick_bs_case(True, exact_rounds=3, exclude_sig=prev_sig)
        rounds = tr['rounds']
        steps = [
            {
                'id': f'r{idx}',
                'line_label': f'รอบที่ {idx}',
                '_values': {
                    'L': r['left'],
                    'R': r['right'],
                    'mid': r['mid'],
                    'ค่าที่ mid': r['mid_val'],
                },
            }
            for idx, r in enumerate(rounds, start=1)
        ]
        p2 = {
            'id': 'p2',
            'type': 'var_trace',
            'title': f'ตารางติดตาม Binary Search (เป้าหมาย {target}, ปัดทศนิยมขึ้น)',
            'prompt': 'ใช้ตารางลำดับที่ 1–12 และสูตร mid = ปัดขึ้น((L + R) / 2) กรอกค่า L, R, mid และค่าในตารางลำดับที่ mid ให้ครบทั้ง 3 รอบ',
            'array_visual': {
                'label': 'ชุดข้อมูลเรียงแล้ว 12 ตัว (ลำดับที่ 1–12)',
                'numbers': s_nums,
                'target': target,
                'note': 'สูตรตำแหน่งกลาง: mid = [ (L + R) / 2 ] — หากลงท้าย .5 ให้ปัดทศนิยมขึ้น',
            },
            'variables': ['L', 'R', 'mid', 'ค่าที่ mid'],
            'steps': steps,
            '_fail_tip': 'เริ่ม L=1, R=12, mid=ปัดขึ้น((L+R)/2) หาก target > ค่าที่ mid ปรับ L=mid+1, หาก target < ค่าที่ mid ปรับ R=mid-1',
        }

        r1 = rounds[0]
        r1_act = 'right' if r1['action'] == 'right' else ('left' if r1['action'] == 'left' else 'found')
        p3 = {
            'id': 'p3',
            'type': 'trace_output',
            'title': 'สรุปผลและเปรียบเทียบกับ Linear Search',
            'prompt': 'ตอบคำถามวิเคราะห์จากการค้นหาชุดข้อมูลเดียวกันด้านบน',
            'questions': [
                {
                    'id': 'q1',
                    'label': f'พบค่าเป้าหมาย {target} ที่ตารางลำดับที่เท่าไร?',
                    'input_type': 'number',
                    '_answer': tr['found_idx'],
                },
                {
                    'id': 'q2',
                    'label': f'ในรอบที่ 1 (mid = 7, ค่า = {r1["mid_val"]}) ต้องปรับช่วงอย่างไรต่อ?',
                    'input_type': 'select',
                    'options': [
                        {'value': 'left', 'label': 'R = mid - 1 (ตัดครึ่งขวา ไปค้นครึ่งซ้าย)'},
                        {'value': 'right', 'label': 'L = mid + 1 (ตัดครึ่งซ้าย ไปค้นครึ่งขวา)'},
                        {'value': 'found', 'label': 'พบข้อมูลทันทีที่ mid = 7'},
                    ],
                    '_answer': r1_act,
                },
                {
                    'id': 'q3',
                    'label': f'หากใช้ Linear Search ค้นหา {target} ในตารางเดียวกัน ต้องเปรียบเทียบกี่ครั้ง?',
                    'input_type': 'number',
                    '_answer': tr['found_idx'],
                },
            ],
            '_fail_tip': 'เทียบ target กับค่าที่ mid = 7 เพื่อเลือกฝั่งตัดครึ่ง ส่วน Linear Search จะเทียบเท่ากับลำดับที่พบ',
        }
        return {'title': 'การค้นหาข้อมูลแบบเรียงทวิภาค (ชุด A)', 'parts': [p1, p2, p3]}

    if variant_index == 1:
        ordered_items = [
            {'id': 'bs1', 'text': 'ตรวจสอบและเรียงลำดับชุดข้อมูลจากน้อยไปมากก่อนเริ่มค้นหา'},
            {'id': 'bs2', 'text': 'กำหนดขอบเขตเริ่มต้น L = 1 และ R = N (ตำแหน่งสุดท้าย)'},
            {'id': 'bs3', 'text': 'คำนวณตำแหน่งกลาง mid = [ (L + R) / 2 ] (ลงท้าย .5 ปัดทศนิยมขึ้น)'},
            {'id': 'bs4', 'text': 'เปรียบเทียบค่าเป้าหมายกับตารางลำดับที่ mid ถ้าตรงกันให้หยุดและตอบ mid'},
            {'id': 'bs5', 'text': 'ถ้าไม่ตรง ให้ตัดครึ่ง (L = mid + 1 หรือ R = mid - 1) ทำซ้ำจนพบหรือ L > R'},
        ]
        correct_order = [it['id'] for it in ordered_items]
        p2 = {
            'id': 'p2',
            'type': 'order_steps',
            'title': 'เรียงขั้นตอนการทำงานของ Binary Search',
            'prompt': 'เรียงลำดับขั้นตอนการค้นหาแบบเรียงทวิภาคตั้งแต่ขั้นเตรียมข้อมูลจนถึงเงื่อนไขจบการทำงาน',
            'items': _shuffled_not_equal(ordered_items, correct_order),
            '_correct_order': correct_order,
            '_fail_tip': 'เรียงข้อมูลก่อน → กำหนด L,R → หา mid → เทียบ A[mid] → ตัดครึ่งทำซ้ำจนพบหรือ L > R',
        }

        s_nums, target, tr = _pick_bs_case(False, min_rounds=3, max_rounds=4, exclude_sig=prev_sig)
        rounds = tr['rounds']
        r1 = rounds[0]
        r2 = rounds[1]
        n_rounds = len(rounds)

        correct_rng = f'L={r2["left"]}, R={r2["right"]}'
        rng_candidates = [
            correct_rng,
            'L=1, R=6',
            'L=8, R=12',
            'L=1, R=7',
            'L=7, R=12',
            'L=1, R=5',
        ]
        unique_rng = []
        for c in rng_candidates:
            if c not in unique_rng:
                unique_rng.append(c)
        rng_opts = unique_rng[:4]
        random.shuffle(rng_opts)

        correct_res = f'ไม่พบข้อมูล (ตรวจครบ {n_rounds} รอบ)'
        res_opts = [
            correct_res,
            f'ไม่พบข้อมูล (ตรวจครบ {n_rounds + 1 if n_rounds < 4 else n_rounds - 1} รอบ)',
            f'พบข้อมูลที่ลำดับที่ {r2["mid"]} ({n_rounds} รอบ)',
            f'พบข้อมูลที่ลำดับที่ {r1["mid"]} (1 รอบ)',
        ]
        random.shuffle(res_opts)

        p3 = {
            'id': 'p3',
            'type': 'trace_output',
            'title': f'วิเคราะห์การค้นหาค่าเป้าหมาย {target} (ปัดทศนิยมขึ้น)',
            'prompt': 'ไล่การแบ่งครึ่งด้วยสูตร mid = ปัดขึ้น((L + R) / 2) แล้วตอบคำถามให้ครบทั้ง 4 ข้อ',
            'array_visual': {
                'label': 'ชุดข้อมูลเรียงแล้ว 12 ตัว (ลำดับที่ 1–12)',
                'numbers': s_nums,
                'target': target,
                'note': 'ใช้สูตร mid = [ (L + R) / 2 ] แบบปัดทศนิยมขึ้นเมื่อได้ .5',
            },
            'questions': [
                {
                    'id': 'q1',
                    'label': 'รอบที่ 1 (L = 1, R = 12) คำนวณตำแหน่ง mid (ปัดขึ้น) ได้เท่าไร?',
                    'input_type': 'number',
                    '_answer': r1['mid'],
                },
                {
                    'id': 'q2',
                    'label': f'หลังเทียบเป้าหมาย ({target}) กับค่าที่ลำดับที่ {r1["mid"]} ({r1["mid_val"]}) รอบที่ 2 จะมีขอบเขตใด?',
                    'input_type': 'select',
                    'options': [{'value': opt, 'label': opt} for opt in rng_opts],
                    '_answer': correct_rng,
                },
                {
                    'id': 'q3',
                    'label': 'ในรอบที่ 2 คำนวณตำแหน่ง mid (ปัดขึ้น) ได้เท่าไร?',
                    'input_type': 'number',
                    '_answer': r2['mid'],
                },
                {
                    'id': 'q4',
                    'label': 'เมื่อไล่ค้นหาจนสิ้นสุด (L > R) ผลลัพธ์และจำนวนรอบทั้งหมดคือข้อใด?',
                    'input_type': 'select',
                    'options': [{'value': opt, 'label': opt} for opt in res_opts],
                    '_answer': correct_res,
                },
            ],
            '_fail_tip': 'คำนวณ mid ปัดขึ้นทีละรอบจน L > R แล้วนับจำนวนรอบทั้งหมดที่ตรวจจริง',
        }
        return {'title': 'การค้นหาข้อมูลแบบเรียงทวิภาค (ชุด B)', 'parts': [p1, p2, p3]}

    # Variant 2 (ชุด C)
    s_nums_cls = _gen_sorted_unique(12, 2, 98, exclude_sig=prev_sig)
    mid_idx_0 = 6  # 1-based mid = 7 from L=1, R=12 with ceil
    mid_val = s_nums_cls[mid_idx_0]
    left_picks = random.sample(s_nums_cls[:mid_idx_0], 2)
    right_picks = random.sample(s_nums_cls[mid_idx_0 + 1:], 3)
    cls_items = (
        [{'id': f'l{i}', 'text': f'เป้าหมาย {v}', '_cat': 'go_left'} for i, v in enumerate(left_picks, 1)]
        + [{'id': 'h1', 'text': f'เป้าหมาย {mid_val}', '_cat': 'hit'}]
        + [{'id': f'r{i}', 'text': f'เป้าหมาย {v}', '_cat': 'go_right'} for i, v in enumerate(right_picks, 1)]
    )
    random.shuffle(cls_items)

    p2 = {
        'id': 'p2',
        'type': 'classify',
        'title': 'แยกทิศทางตัดครึ่งหลังตรวจรอบที่ 1 (mid = 7)',
        'prompt': f'ในรอบที่ 1 (L = 1, R = 12 → mid = 7 ค่าที่ตำแหน่ง 7 คือ {mid_val}) จัดกลุ่มเป้าหมายทั้ง 6 ค่าว่าต้องไปทางใดต่อ',
        'array_visual': {
            'label': 'ชุดข้อมูลเรียงแล้ว 12 ตัว (ลำดับที่ 1–12)',
            'numbers': s_nums_cls,
            'highlight_idx': 7,
            'note': f'ไฮไลต์ mid = 7 มีค่า {mid_val}',
        },
        'categories': [
            {'id': 'go_left', 'label': 'ไปครึ่งซ้าย (ปรับ R = mid - 1)'},
            {'id': 'hit', 'label': 'พบข้อมูลทันที (ที่ mid = 7)'},
            {'id': 'go_right', 'label': 'ไปครึ่งขวา (ปรับ L = mid + 1)'},
        ],
        'items': cls_items,
        '_fail_tip': f'ค่าที่น้อยกว่า {mid_val} ให้ไปครึ่งซ้าย, เท่ากับ {mid_val} พบข้อมูลทันที, มากกว่า {mid_val} ไปครึ่งขวา',
    }

    s_nums_tr, target_tr, tr = _pick_bs_case(True, min_rounds=2, max_rounds=3)
    rounds = tr['rounds']
    steps = [
        {
            'id': f'tr{idx}',
            'line_label': f'รอบที่ {idx}',
            '_values': {
                'L': r['left'],
                'R': r['right'],
                'mid': r['mid'],
                'ค่าที่ mid': r['mid_val'],
            },
        }
        for idx, r in enumerate(rounds, start=1)
    ]
    p3 = {
        'id': 'p3',
        'type': 'var_trace',
        'title': f'ไล่ตาราง Binary Search จนพบค่าเป้าหมาย {target_tr}',
        'prompt': f'คำนวณ L, R, mid (ปัดขึ้น) และค่าที่ตำแหน่ง mid ทีละรอบจนพบ {target_tr} ({len(rounds)} รอบ)',
        'array_visual': {
            'label': 'ชุดข้อมูลเรียงแล้ว 12 ตัว (ลำดับที่ 1–12)',
            'numbers': s_nums_tr,
            'target': target_tr,
            'note': 'L เริ่มที่ 1, R เริ่มที่ 12 · สูตร mid = ปัดขึ้น((L + R) / 2)',
        },
        'variables': ['L', 'R', 'mid', 'ค่าที่ mid'],
        'steps': steps,
        '_fail_tip': 'ตรวจดูว่า target มากกว่าหรือน้อยกว่าค่าที่ mid เพื่อปรับ L = mid+1 หรือ R = mid-1',
    }
    return {'title': 'การค้นหาข้อมูลแบบเรียงทวิภาค (ชุด C)', 'parts': [p1, p2, p3]}


# =============================================================================
# 3. ปีอธิกสุรทิน (sem2_leap_year)
# =============================================================================
_LEAP_CONCEPT_POOL = [
    {
        'q': 'หากได้รับค่าปีเป็นพุทธศักราช (พ.ศ.) ต้องทำสิ่งใดเป็นขั้นตอนแรกก่อนนำไปตรวจหาร 4, 100, 400?',
        'choices': [
            (True, 'ลบด้วย 543 เพื่อแปลงเป็นปีคริสต์ศักราช (ค.ศ.) ก่อน'),
            (False, 'บวกด้วย 543 เพื่อแปลงเป็น ค.ศ.'),
            (False, 'นำปี พ.ศ. ไปหารด้วย 4 ได้เลยโดยไม่ต้องแปลง'),
            (False, 'หารด้วย 100 แล้วค่อยลบ 543'),
        ],
    },
    {
        'q': 'ปีอธิกสุรทิน (Leap Year) มีลักษณะแตกต่างจากปีปกติอย่างไร?',
        'choices': [
            (True, 'เดือนกุมภาพันธ์มี 29 วัน และรวมทั้งปีมี 366 วัน'),
            (False, 'เดือนกุมภาพันธ์มี 28 วัน และรวมทั้งปีมี 365 วัน'),
            (False, 'เดือนกุมภาพันธ์มี 30 วัน'),
            (False, 'เดือนเมษายนมี 31 วัน'),
        ],
    },
    {
        'q': 'ปี ค.ศ. 1900 (พ.ศ. 2443) เป็นปีอธิกสุรทินหรือไม่ เพราะเหตุใด?',
        'choices': [
            (True, 'ไม่เป็น เพราะหาร 4 และ 100 ลงตัว แต่หาร 400 ไม่ลงตัว'),
            (False, 'เป็น เพราะหาร 4 ลงตัว'),
            (False, 'เป็น เพราะหาร 400 ลงตัว'),
            (False, 'ไม่เป็น เพราะหาร 4 ไม่ลงตัว'),
        ],
    },
    {
        'q': 'ปี ค.ศ. 2000 (พ.ศ. 2543) เป็นปีอธิกสุรทินหรือไม่ เพราะเหตุใด?',
        'choices': [
            (True, 'เป็น เพราะหาร 4, 100 และ 400 ลงตัวทั้งหมด'),
            (False, 'ไม่เป็น เพราะลงท้ายด้วย 00'),
            (False, 'ไม่เป็น เพราะหาร 400 ไม่ลงตัว'),
            (False, 'ไม่เป็น เพราะเป็นปี พ.ศ.'),
        ],
    },
    {
        'q': 'ปี ค.ศ. 2024 (พ.ศ. 2567) จัดเป็นปีประเภทใดตามผังงาน?',
        'choices': [
            (True, 'เป็นปีอธิกสุรทิน (หาร 4 ลงตัว แต่หาร 100 ไม่ลงตัว)'),
            (False, 'ปีปกติ (หาร 4 ไม่ลงตัว)'),
            (False, 'ปีปกติ (หาร 100 ลงตัว แต่หาร 400 ไม่ลงตัว)'),
            (False, 'เป็นปีอธิกสุรทิน (หาร 400 ลงตัว)'),
        ],
    },
    {
        'q': 'หากนำปี ค.ศ. หารด้วย 4 แล้วมีเศษเหลือ (หารไม่ลงตัว) ควรตัดสินใจอย่างไรตามผังงาน?',
        'choices': [
            (True, 'ตอบทันทีว่าเป็นปีปกติ (เดือนกุมภาพันธ์มี 28 วัน) ไม่ต้องตรวจ 100 หรือ 400 ต่อ'),
            (False, 'ต้องนำไปตรวจหาร 100 และ 400 ต่อเสมอ'),
            (False, 'ตอบทันทีว่าเป็นปีอธิกสุรทิน (29 วัน)'),
            (False, 'นำไปบวก 543 แล้วหาร 4 ใหม่'),
        ],
    },
]

_LEAP_REASON_OPTIONS = [
    {'value': 'not_div_4', 'label': 'ไม่ใช่ปีอธิกสุรทิน — หาร 4 ไม่ลงตัว (ก.พ. 28 วัน)'},
    {'value': 'div_4_not_100', 'label': 'เป็นปีอธิกสุรทิน — หาร 4 ลงตัว แต่หาร 100 ไม่ลงตัว (ก.พ. 29 วัน)'},
    {'value': 'div_100_not_400', 'label': 'ไม่ใช่ปีอธิกสุรทิน — หาร 100 ลงตัว แต่หาร 400 ไม่ลงตัว (ก.พ. 28 วัน)'},
    {'value': 'div_400', 'label': 'เป็นปีอธิกสุรทิน — หาร 400 ลงตัว (ก.พ. 29 วัน)'},
]


def _pick_leap_four_years(prev_sig=None):
    from .services import compute_leap_year_solution

    pool_not_4 = [y for y in range(1981, 2046) if y % 4 != 0]
    pool_div_4 = [y for y in range(1980, 2049) if y % 4 == 0 and y % 100 != 0]
    pool_div_100 = [1700, 1800, 1900, 2100, 2200, 2300]
    pool_div_400 = [1600, 2000, 2400]

    for _ in range(20):
        chosen_ce = [
            random.choice(pool_not_4),
            random.choice(pool_div_4),
            random.choice(pool_div_100),
            random.choice(pool_div_400),
        ]
        random.shuffle(chosen_ce)
        eras = ['BE', 'BE', 'CE', 'CE']
        random.shuffle(eras)
        rows = []
        for ce, era in zip(chosen_ce, eras):
            disp = (ce + 543) if era == 'BE' else ce
            era_lbl = 'พ.ศ.' if era == 'BE' else 'ค.ศ.'
            ce_calc, is_leap, r_code = compute_leap_year_solution(era, disp)
            rows.append({
                'era': era,
                'era_label': era_lbl,
                'display_year': disp,
                'label': f'{era_lbl} {disp}',
                'ce_year': ce_calc,
                'is_leap': is_leap,
                'reason': r_code,
                'feb_days': 29 if is_leap else 28,
            })
        sig = tuple(r['label'] for r in rows)
        if prev_sig is None or sig != prev_sig:
            return rows
    return rows


@register_clang_worksheet('sem2_leap_year')
def build_sem2_leap_year(variant_index, prev_challenge=None):
    from .services import compute_leap_year_solution

    prev_sig = _prev_signature(prev_challenge)
    p1 = _make_concept_quiz('p1', _LEAP_CONCEPT_POOL, count=2)

    if variant_index == 0:
        rows = _pick_leap_four_years(prev_sig=prev_sig)
        steps = [
            {
                'id': f'y{i}',
                'line_label': r['label'],
                '_values': {
                    'ปี ค.ศ.': r['ce_year'],
                    'เศษหาร 4': r['ce_year'] % 4,
                    'วัน ก.พ.': r['feb_days'],
                },
            }
            for i, r in enumerate(rows, start=1)
        ]
        p2 = {
            'id': 'p2',
            'type': 'var_trace',
            'title': 'ตารางแปลง พ.ศ. → ค.ศ. และตรวจจำนวนวันเดือนกุมภาพันธ์',
            'prompt': 'หากเป็นปี พ.ศ. ให้ลบด้วย 543 เพื่อแปลงเป็น ค.ศ. ก่อน จากนั้นหาเศษจากการหารด้วย 4 และจำนวนวันเดือนกุมภาพันธ์ (28 หรือ 29)',
            'variables': ['ปี ค.ศ.', 'เศษหาร 4', 'วัน ก.พ.'],
            'steps': steps,
            '_fail_tip': 'สูตรแปลง: ค.ศ. = พ.ศ. - 543 จากนั้นเช็กกฎหาร 400 → 100 → 4 (อธิกสุรทินมี 29 วัน)',
        }
        p3 = {
            'id': 'p3',
            'type': 'trace_output',
            'title': 'เลือกผลสรุปและเหตุผลให้ครบทั้ง 4 ปี',
            'prompt': 'เลือกคำอธิบายตามผังงานปีอธิกสุรทินที่ถูกต้องสำหรับแต่ละปีด้านล่าง',
            'questions': [
                {
                    'id': f'r{i}',
                    'label': f'ข้อ {i}: {r["label"]} (ค.ศ. {r["ce_year"]})',
                    'input_type': 'select',
                    'options': _LEAP_REASON_OPTIONS,
                    '_answer': r['reason'],
                }
                for i, r in enumerate(rows, start=1)
            ],
            '_fail_tip': 'ระวังปีที่ลงท้ายด้วย 00 (หาร 100 ลงตัว): ต้องหาร 400 ลงตัวเท่านั้นจึงจะเป็นปีอธิกสุรทิน',
        }
        return {'title': 'ปีอธิกสุรทิน พ.ศ. และ ค.ศ. (ชุด A)', 'parts': [p1, p2, p3]}

    if variant_index == 1:
        ordered_items = [
            {'id': 'ly1', 'text': 'รับค่าปีและตรวจว่าเป็น พ.ศ. หรือ ค.ศ. (ถ้า พ.ศ. ให้ลบด้วย 543)'},
            {'id': 'ly2', 'text': 'ตรวจปี ค.ศ. หารด้วย 4 ลงตัวหรือไม่ (ถ้าไม่ลงตัว → ปีปกติ ก.พ. 28 วัน)'},
            {'id': 'ly3', 'text': 'ถ้าหาร 4 ลงตัว ตรวจหารด้วย 100 ลงตัวหรือไม่ (ถ้าไม่ลงตัว → อธิกสุรทิน 29 วัน)'},
            {'id': 'ly4', 'text': 'ถ้าหาร 100 ลงตัว ตรวจหารด้วย 400 (ลงตัว → 29 วัน / ไม่ลงตัว → 28 วัน)'},
            {'id': 'ly5', 'text': 'สรุปผลว่าเป็นปีปกติหรือปีอธิกสุรทิน แล้วจบการทำงาน'},
        ]
        correct_order = [it['id'] for it in ordered_items]
        p2 = {
            'id': 'p2',
            'type': 'order_steps',
            'title': 'เรียงขั้นตอนตามผังงาน (Flowchart) ปีอธิกสุรทิน',
            'prompt': 'เรียงลำดับขั้นตอนการตัดสินปีอธิกสุรทินตั้งแต่รับค่าปีจนจบการทำงานให้ตรงกับผังงาน',
            'items': _shuffled_not_equal(ordered_items, correct_order),
            '_correct_order': correct_order,
            '_fail_tip': 'ตรวจชนิดปี พ.ศ./ค.ศ. → หาร 4 → หาร 100 → หาร 400 → สรุปผลและจบการทำงาน',
        }

        base4 = _pick_leap_four_years()
        used_ce = {r['ce_year'] for r in base4}
        extra_pool = [y for y in range(1975, 2048) if y not in used_ce]
        extra_ce = random.sample(extra_pool, 2)
        be_count = sum(1 for r in base4 if r['era'] == 'BE')
        extra_eras = []
        for _ in range(2):
            if be_count < 3:
                extra_eras.append('BE')
                be_count += 1
            else:
                extra_eras.append('CE')

        all6 = list(base4)
        for ce, era in zip(extra_ce, extra_eras):
            disp = (ce + 543) if era == 'BE' else ce
            era_lbl = 'พ.ศ.' if era == 'BE' else 'ค.ศ.'
            ce_calc, is_leap, r_code = compute_leap_year_solution(era, disp)
            all6.append({
                'era': era,
                'era_label': era_lbl,
                'display_year': disp,
                'label': f'{era_lbl} {disp}',
                'ce_year': ce_calc,
                'is_leap': is_leap,
                'reason': r_code,
            })
        random.shuffle(all6)

        cls_items = [
            {
                'id': f'yr{i}',
                'text': r['label'],
                '_cat': 'leap' if r['is_leap'] else 'normal',
            }
            for i, r in enumerate(all6, start=1)
        ]
        p3 = {
            'id': 'p3',
            'type': 'classify',
            'title': 'คัดแยก 6 ปีสุ่ม (พ.ศ. และ ค.ศ.)',
            'prompt': 'ลากหรือคลิกจัดกลุ่มทั้ง 6 ปี (มีปี พ.ศ. 3 ปี และ ค.ศ. 3 ปี) ให้ตรงตามเงื่อนไขปีอธิกสุรทิน',
            'categories': [
                {'id': 'leap', 'label': 'เป็นปีอธิกสุรทิน (ก.พ. 29 วัน)'},
                {'id': 'normal', 'label': 'ปีปกติ (ก.พ. 28 วัน)'},
            ],
            'items': cls_items,
            '_fail_tip': 'แปลง พ.ศ. เป็น ค.ศ. โดยลบ 543 ก่อน แล้วตรวจกฎ 400 / 100 / 4 อย่างรอบคอบ',
        }
        return {'title': 'ปีอธิกสุรทิน พ.ศ. และ ค.ศ. (ชุด B)', 'parts': [p1, p2, p3]}

    # Variant 2 (ชุด C)
    p2 = {
        'id': 'p2',
        'type': 'fill_blank',
        'title': 'เติมหลักเกณฑ์ผังงานปีอธิกสุรทินให้สมบูรณ์',
        'prompt': 'เลือกตัวเลขเงื่อนไขที่ถูกต้องลงในช่องว่างทั้ง 4 ช่อง',
        'display_style': 'prose',
        'normalize': 'text',
        'code_lines': [
            '1) หากข้อมูลเป็นปี พ.ศ. ให้นำปี พ.ศ. ลบด้วย {{b1}} เพื่อแปลงเป็นปี ค.ศ.',
            '2) ปี ค.ศ. ที่หารด้วย {{b2}} ลงตัว จะเป็นปีอธิกสุรทินเสมอ (เช่น ค.ศ. 2000)',
            '3) ปี ค.ศ. ที่หารด้วย {{b3}} ลงตัว แต่หารด้วย 400 ไม่ลงตัว จะเป็นปีปกติ ก.พ. 28 วัน (เช่น ค.ศ. 1900)',
            '4) ปี ค.ศ. ที่หารด้วย {{b4}} ลงตัว แต่หารด้วย 100 ไม่ลงตัว จะเป็นปีอธิกสุรทิน ก.พ. 29 วัน (เช่น ค.ศ. 2024)',
        ],
        'blanks': [
            {'id': 'b1', 'placeholder': 'เลือกเลข', 'options': ['4', '100', '400', '543'], '_answer': '543'},
            {'id': 'b2', 'placeholder': 'เลือกเลข', 'options': ['4', '100', '400', '543'], '_answer': '400'},
            {'id': 'b3', 'placeholder': 'เลือกเลข', 'options': ['4', '100', '400', '543'], '_answer': '100'},
            {'id': 'b4', 'placeholder': 'เลือกเลข', 'options': ['4', '100', '400', '543'], '_answer': '4'},
        ],
        '_fail_tip': 'ทบทวนตัวเลขเงื่อนไขทั้ง 4 ค่า: แปลง พ.ศ.=-543 และตรวจหาร 400, 100, 4',
    }

    rows = _pick_leap_four_years(prev_sig=prev_sig)
    be_rows = [r for r in rows if r['era'] == 'BE']
    qs = []
    q_idx = 1
    for r in be_rows:
        qs.append({
            'id': f'conv{q_idx}',
            'label': f'แปลง {r["label"]} เป็นปี ค.ศ.',
            'input_type': 'number',
            '_answer': r['ce_year'],
        })
        q_idx += 1
    for idx, r in enumerate(rows, start=1):
        qs.append({
            'id': f'ans{idx}',
            'label': f'ผลสรุปของ {r["label"]}',
            'input_type': 'select',
            'options': _LEAP_REASON_OPTIONS,
            '_answer': r['reason'],
        })

    p3 = {
        'id': 'p3',
        'type': 'trace_output',
        'title': 'แปลง พ.ศ. → ค.ศ. และตัดสินปีสุ่มทั้ง 4 กรณี',
        'prompt': 'แปลงปี พ.ศ. เป็น ค.ศ. และเลือกเหตุผลที่ถูกต้องตามผังงานครบทั้ง 4 ปี',
        'questions': qs,
        '_fail_tip': 'นำปี พ.ศ. ลบ 543 ก่อน แล้วตรวจเงื่อนไขหาร 4, 100, 400 ให้ครบทั้ง 4 ปี',
    }
    return {'title': 'ปีอธิกสุรทิน พ.ศ. และ ค.ศ. (ชุด C)', 'parts': [p1, p2, p3]}
