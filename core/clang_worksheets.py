"""
Reusable Multi-Part CLANG Interactive Worksheet Engine (Semester 1)

Supports:
- 3 neighbor-safe variants per activity: (class_number + order_no) % 3
  guaranteeing any 3 consecutive class numbers receive distinct variants
  while each student rotates across A/B/C over successive lessons.
- Recursive client sanitization (strips every dict key starting with '_').
- Full validation across 9 interactive part types:
  1. video_quiz
  2. typing_drill (exact match, no-copy enforced on client)
  3. classify
  4. order_steps
  5. fill_blank
  6. fix_bug
  7. var_trace
  8. trace_output
  9. grid_output
"""
import copy
import math
import re

VARIANT_LABELS = ('ชุด A', 'ชุด B', 'ชุด C')
CLANG_WORKSHEET_BUILDERS = {}


def is_multipart_worksheet(ws_code):
    return str(ws_code or '').startswith(('clang_', 'sem2_'))


def register_clang_worksheet(ws_code):
    """Decorator to register a builder function for a CLANG worksheet code (e.g. 'clang_01')."""
    def _decorator(fn):
        CLANG_WORKSHEET_BUILDERS[str(ws_code)] = fn
        return fn
    return _decorator


def get_student_variant_index(student, activity):
    """Return 0, 1, or 2 such that consecutive class numbers get distinct variants."""
    cls_num = int(getattr(student, 'class_number', 0) or 0)
    if cls_num <= 0:
        cls_num = int(getattr(student, 'id', 0) or 0)
    ord_no = int(getattr(activity, 'order_no', 1) or 1)
    return (cls_num + ord_no) % 3


def generate_clang_challenge(ws_code, student=None, activity=None, prev_challenge=None):
    """Build a server-side CLANG multi-part challenge (includes '_' answer keys)."""
    variant_index = get_student_variant_index(student, activity)
    variant_label = VARIANT_LABELS[variant_index]
    builder = CLANG_WORKSHEET_BUILDERS.get(ws_code)
    if not builder:
        return {
            'type': 'clang_multi',
            'ws_code': ws_code,
            'variant_index': variant_index,
            'variant_label': variant_label,
            'title': getattr(activity, 'title', '') or ws_code,
            'parts': [],
            'unimplemented': True,
        }

    built = builder(variant_index, prev_challenge=prev_challenge) or {}
    return {
        'type': 'clang_multi',
        'ws_code': ws_code,
        'variant_index': variant_index,
        'variant_label': variant_label,
        'title': built.get('title') or (getattr(activity, 'title', '') or ws_code),
        'parts': built.get('parts') or [],
    }


def sanitize_challenge_for_client(obj):
    """Recursively deep-copy challenge and strip every dict key starting with '_'."""
    if isinstance(obj, dict):
        return {
            k: sanitize_challenge_for_client(v)
            for k, v in obj.items()
            if not (isinstance(k, str) and k.startswith('_'))
        }
    if isinstance(obj, list):
        return [sanitize_challenge_for_client(item) for item in obj]
    return copy.deepcopy(obj)


def _normalize_text(val):
    return re.sub(r'\s+', ' ', str(val if val is not None else '').strip())


def _normalize_code(val):
    """
    Normalize spacing around C punctuation/operators while keeping case,
    string literals, quotes, semicolons, format specifiers, and '&' intact.
    """
    s = str(val if val is not None else '').strip()
    if not s:
        return ''
    # Protect quoted strings/chars so internal spaces inside literals remain exact.
    tokens = []
    out = []
    i = 0
    n = len(s)
    while i < n:
        ch = s[i]
        if ch in ('"', "'"):
            quote = ch
            j = i + 1
            while j < n:
                if s[j] == '\\' and j + 1 < n:
                    j += 2
                    continue
                if s[j] == quote:
                    j += 1
                    break
                j += 1
            placeholder = f'\x00STR{len(tokens)}\x00'
            tokens.append(s[i:j])
            out.append(placeholder)
            i = j
        else:
            out.append(ch)
            i += 1
    code = ''.join(out)
    code = re.sub(r'\s+', ' ', code)
    # Collapse spaces around common C delimiters/operators outside strings.
    code = re.sub(r'\s*([(),;{}\[\]])\s*', r'\1', code)
    code = re.sub(r'\s*(==|!=|<=|>=|&&|\|\||\+=|-=|\*=|/=|%=|\+\+|--)\s*', r'\1', code)
    code = re.sub(r'\s*([+\-*/%=<>!&|])\s*', r'\1', code)
    code = code.strip()
    for idx, lit in enumerate(tokens):
        code = code.replace(f'\x00STR{idx}\x00', lit)
    return code


def _matches_expected(user_val, expected, accept_list=None, mode='code'):
    norm_fn = _normalize_code if mode == 'code' else _normalize_text
    u_norm = norm_fn(user_val)
    candidates = [expected] + list(accept_list or [])
    for cand in candidates:
        if cand is None:
            continue
        if u_norm == norm_fn(cand):
            return True
    return False


def _try_parse_number(val):
    if isinstance(val, bool) or val is None:
        return None
    s = str(val).strip()
    if s == '':
        return None
    try:
        num = float(s)
        if math.isfinite(num):
            return num
    except (TypeError, ValueError):
        return None
    return None


def _matches_var_value(user_val, expected):
    exp_num = _try_parse_number(expected)
    if exp_num is not None:
        u_num = _try_parse_number(user_val)
        if u_num is None:
            return False
        return abs(u_num - exp_num) <= 1e-6
    return str(user_val if user_val is not None else '').strip() == str(expected).strip()


def _validate_part(part, ans):
    """Return (is_complete, is_correct, part_summary)."""
    ptype = part.get('type') or ''

    if ptype == 'video_quiz':
        questions = part.get('questions') or []
        if not questions or not isinstance(ans, dict):
            return False, False, ''
        ok_all = True
        for q in questions:
            qid = str(q.get('id'))
            val = str(ans.get(qid) if ans.get(qid) is not None else '').strip()
            if not val:
                return False, False, ''
            if val != str(q.get('_answer')):
                ok_all = False
        lbl = part.get('_summary_label') or 'ตอบคำถามวิดีโอ'
        return True, ok_all, f"{lbl}ถูก {len(questions)}/{len(questions)} ข้อ" if ok_all else ''

    if ptype == 'typing_drill':
        target_lines = list(part.get('target_lines') or [])
        repeat_count = int(part.get('repeat_count') or 0)
        if not target_lines or repeat_count <= 0 or not isinstance(ans, dict):
            return False, False, ''
        lines = ans.get('lines')
        if not isinstance(lines, list) or len(lines) < repeat_count:
            return False, False, ''
        ok_all = True
        for i in range(repeat_count):
            u_line = str(lines[i] if lines[i] is not None else '').strip()
            if not u_line:
                return False, False, ''
            exp_line = str(target_lines[i % len(target_lines)]).strip()
            if u_line != exp_line:
                ok_all = False
        return True, ok_all, f"ฝึกพิมพ์ถูกต้อง {repeat_count}/{repeat_count} ครั้ง" if ok_all else ''

    if ptype == 'classify':
        items = part.get('items') or []
        if not items or not isinstance(ans, dict):
            return False, False, ''
        valid_cats = {str(c.get('id')) for c in (part.get('categories') or [])}
        ok_all = True
        for item in items:
            iid = str(item.get('id'))
            u_cat = str(ans.get(iid) if ans.get(iid) is not None else '').strip()
            if not u_cat or (valid_cats and u_cat not in valid_cats):
                return False, False, ''
            if u_cat != str(item.get('_cat')):
                ok_all = False
        return True, ok_all, f"จัดหมวดหมู่ถูก {len(items)}/{len(items)} รายการ" if ok_all else ''

    if ptype == 'order_steps':
        correct_order = [str(x) for x in (part.get('_correct_order') or [])]
        items = part.get('items') or []
        expected_ids = {str(it.get('id')) for it in items}
        if not correct_order or not isinstance(ans, list):
            return False, False, ''
        user_order = [str(x) for x in ans if x is not None and str(x).strip() != '']
        if len(user_order) != len(expected_ids) or set(user_order) != expected_ids:
            return False, False, ''
        ok_all = (user_order == correct_order)
        return True, ok_all, f"เรียงลำดับถูกต้อง {len(correct_order)} ขั้นตอน" if ok_all else ''

    if ptype == 'fill_blank':
        blanks = part.get('blanks') or []
        mode = part.get('normalize') or 'code'
        if not blanks or not isinstance(ans, dict):
            return False, False, ''
        ok_all = True
        for b in blanks:
            bid = str(b.get('id'))
            u_val = str(ans.get(bid) if ans.get(bid) is not None else '').strip()
            if not u_val:
                return False, False, ''
            if not _matches_expected(u_val, b.get('_answer'), b.get('_accept'), mode=mode):
                ok_all = False
        return True, ok_all, f"เติมคำสั่งถูก {len(blanks)}/{len(blanks)} ช่อง" if ok_all else ''

    if ptype == 'fix_bug':
        editable_lines = [ln for ln in (part.get('lines') or []) if ln.get('editable')]
        if not editable_lines or not isinstance(ans, dict):
            return False, False, ''
        ok_all = True
        for ln in editable_lines:
            lno = str(ln.get('no'))
            u_val = str(ans.get(lno) if ans.get(lno) is not None else '').strip()
            if not u_val:
                return False, False, ''
            if not _matches_expected(u_val, ln.get('_answer'), ln.get('_accept'), mode='code'):
                ok_all = False
        return True, ok_all, f"แก้ไขโค้ดถูกต้อง {len(editable_lines)}/{len(editable_lines)} บรรทัด" if ok_all else ''

    if ptype == 'var_trace':
        variables = [str(v) for v in (part.get('variables') or [])]
        steps = part.get('steps') or []
        if not variables or not steps or not isinstance(ans, dict):
            return False, False, ''
        ok_all = True
        for st in steps:
            sid = str(st.get('id'))
            row_ans = ans.get(sid)
            if not isinstance(row_ans, dict):
                return False, False, ''
            exp_vals = st.get('_values') or {}
            for v in variables:
                if v not in exp_vals:
                    continue
                u_val = row_ans.get(v)
                if u_val is None or str(u_val).strip() == '':
                    return False, False, ''
                if not _matches_var_value(u_val, exp_vals[v]):
                    ok_all = False
        return True, ok_all, f"ติดตามค่าตัวแปรถูกครบ {len(steps)} ขั้นตอน" if ok_all else ''

    if ptype == 'trace_output':
        questions = part.get('questions') or []
        if not questions or not isinstance(ans, dict):
            return False, False, ''
        ok_all = True
        for q in questions:
            qid = str(q.get('id'))
            u_val = ans.get(qid)
            if u_val is None or str(u_val).strip() == '':
                return False, False, ''
            itype = q.get('input_type') or 'text'
            if itype == 'number':
                if not _matches_var_value(u_val, q.get('_answer')):
                    ok_all = False
            elif itype == 'select':
                if str(u_val).strip() != str(q.get('_answer')).strip():
                    ok_all = False
            else:
                if not _matches_expected(u_val, q.get('_answer'), q.get('_accept'), mode='text'):
                    ok_all = False
        return True, ok_all, f"ทายผลลัพธ์ถูกต้อง {len(questions)}/{len(questions)} ข้อ" if ok_all else ''

    if ptype == 'grid_output':
        rows = int(part.get('rows') or 0)
        cols = int(part.get('cols') or 0)
        exp_grid = part.get('_expected_grid') or []
        if rows <= 0 or cols <= 0 or len(exp_grid) != rows or not isinstance(ans, list):
            return False, False, ''
        if len(ans) != rows:
            return False, False, ''
        ok_all = True
        for r in range(rows):
            u_row = ans[r]
            e_row = exp_grid[r]
            if not isinstance(u_row, list) or len(u_row) != cols or len(e_row) != cols:
                return False, False, ''
            for c in range(cols):
                try:
                    uv = 1 if int(u_row[c]) else 0
                except (TypeError, ValueError):
                    return False, False, ''
                ev = 1 if int(e_row[c]) else 0
                if uv != ev:
                    ok_all = False
        return True, ok_all, f"วาดผลลัพธ์ตาราง {rows}×{cols} ถูกต้อง" if ok_all else ''

    return False, False, ''


PART_FAIL_TIPS = {
    'video_quiz': 'ทบทวนเนื้อหาจากวิดีโอบทเรียนอีกครั้ง',
    'typing_drill': 'ตรวจสอบตัวพิมพ์เล็ก-ใหญ่ ช่องว่าง และเครื่องหมาย ; " \' &',
    'classify': 'ทบทวนเกณฑ์การแยกหมวดหมู่ของแต่ละกลุ่ม',
    'order_steps': 'ไล่ลำดับการทำงานทีละขั้นจากบนลงล่าง',
    'fill_blank': 'ตรวจสอบชนิดข้อมูล รูปแบบคำสั่ง และตัวดำเนินการที่เลือก',
    'fix_bug': 'เช็ก ; ปิดท้าย, วงเล็บ ( ), เครื่องหมาย == และ &',
    'var_trace': 'คำนวณค่าตัวแปรใหม่ทีละบรรทัด โดยใช้ค่าล่าสุดที่ทับไว้แล้ว',
    'trace_output': 'ลองไล่ค่าและเงื่อนไขทีละบรรทัดตามกฎภาษาซี',
    'grid_output': 'เช็กลูปนอก (แถว i) และลูปใน (คอลัมน์ j) ให้ตรงจำนวนช่อง',
}


def challenge_has_video_typing_gate(challenge):
    """Return True when a CLANG challenge combines video_quiz and typing_drill."""
    if not isinstance(challenge, dict):
        return False
    types = {p.get('type') for p in (challenge.get('parts') or [])}
    return ('video_quiz' in types) and ('typing_drill' in types)


def validate_clang_video_gate(challenge, payload):
    """Validate ONLY the video_quiz part(s) so students pass Stage 1 before typing 20 times."""
    if not isinstance(challenge, dict) or challenge.get('unimplemented'):
        return {'complete': False, 'passed': False, 'error_message': 'กิจกรรมชุดนี้กำลังอยู่ระหว่างจัดเตรียมเนื้อหา'}
    parts = [p for p in (challenge.get('parts') or []) if p.get('type') == 'video_quiz']
    if not parts:
        return {'complete': True, 'passed': True, 'error_message': ''}
    payload = payload if isinstance(payload, dict) else {}
    ans_map = payload.get('answers') if isinstance(payload.get('answers'), dict) else payload
    for idx, part in enumerate(parts, start=1):
        pid = str(part.get('id') or f'p{idx}')
        is_complete, is_correct, _ = _validate_part(part, ans_map.get(pid))
        if not is_complete:
            return {'complete': False, 'passed': False, 'error_message': 'กรุณาตอบคำถามจากวิดีโอให้ครบทุกข้อก่อนตรวจสอบ'}
        if not is_correct:
            return {
                'complete': True,
                'passed': False,
                'error_message': 'คำตอบจากวิดีโอยังไม่ถูกต้องครบทุกข้อ — กรุณาทบทวนวิดีโอแล้วลองชุดใหม่ (ยังไม่เสียรอบฝึกพิมพ์!)',
            }
    return {'complete': True, 'passed': True, 'error_message': ''}


def validate_clang_challenge(challenge, payload):
    """
    Validate a submitted multi-part CLANG interactive worksheet.
    All parts must be complete and 100% accurate to pass.
    If video_gate_passed is True, video_quiz part(s) are treated as already passed.
    """
    if not isinstance(challenge, dict) or challenge.get('unimplemented'):
        return {
            'complete': False,
            'passed': False,
            'error_message': 'กิจกรรมชุดนี้กำลังอยู่ระหว่างจัดเตรียมเนื้อหา',
            'summary_text': '',
        }

    parts = challenge.get('parts') or []
    if not parts:
        return {
            'complete': False,
            'passed': False,
            'error_message': 'ไม่พบรายการกิจกรรมย่อยในใบงานนี้',
            'summary_text': '',
        }

    payload = payload if isinstance(payload, dict) else {}
    ans_map = payload.get('answers') if isinstance(payload.get('answers'), dict) else payload
    gate_already_passed = bool(challenge.get('video_gate_passed'))

    wrong_titles = []
    fail_tips = []
    summary_lines = [f"{challenge.get('variant_label', '')} | ผ่านครบทุกส่วน {len(parts)}/{len(parts)} ส่วน".strip(' |')]

    for idx, part in enumerate(parts, start=1):
        pid = str(part.get('id') or f'p{idx}')
        ptype = part.get('type') or ''
        ptitle = part.get('title') or f'ส่วนที่ {idx}'
        if gate_already_passed and ptype == 'video_quiz':
            summary_lines.append(f'- {ptitle}: ผ่านด่านคำถามวิดีโอแล้ว')
            continue
        is_complete, is_correct, part_summary = _validate_part(part, ans_map.get(pid))
        if not is_complete:
            return {
                'complete': False,
                'passed': False,
                'error_message': 'กรุณาทำกิจกรรมให้ครบทุกส่วนและทุกข้อก่อนกดส่งงาน',
                'summary_text': '',
            }
        if not is_correct:
            wrong_titles.append(ptitle)
            tip = part.get('_fail_tip') or PART_FAIL_TIPS.get(ptype)
            if tip and tip not in fail_tips:
                fail_tips.append(tip)
        else:
            summary_lines.append(f'- {ptitle}: {part_summary}')

    if wrong_titles:
        tip_suffix = f' | คำใบ้หลักการ: {"; ".join(fail_tips)}' if fail_tips else ''
        return {
            'complete': True,
            'passed': False,
            'error_message': f'คำตอบยังไม่ถูกต้องใน: {", ".join(wrong_titles)} — ระบบสุ่มโจทย์ใหม่ให้แล้ว{tip_suffix}',
            'summary_text': '',
        }

    return {
        'complete': True,
        'passed': True,
        'error_message': '',
        'summary_text': '\n'.join(summary_lines),
    }


# Register built-in CLANG multi-part worksheet builders (all 18 lessons).
from . import clang_worksheets_p1  # noqa: E402,F401
from . import clang_worksheets_p2  # noqa: E402,F401
from . import clang_worksheets_p3  # noqa: E402,F401
# Register upgraded Semester 2 multi-part worksheet builders (non-sorting topics).
from . import sem2_worksheets  # noqa: E402,F401
