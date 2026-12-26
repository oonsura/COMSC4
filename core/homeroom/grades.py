"""Homeroom Grades analytics, future-score calculator & statistical 5-group classifier."""
import csv
import io
import json
import re
import statistics
from decimal import Decimal, InvalidOperation

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

from core.excel_import import (
    _clean as _clean_cell,
    build_workbook,
    load_tabular_rows,
    normalize_header_text,
    parse_delimited_text,
)
from core.models import (
    HomeroomGradeConfig,
    HomeroomGradeSubject,
    HomeroomStudentSubjectScore,
    HomeroomStudentTermGPA,
)


GRADE_THRESHOLDS = [
    (80.0, '4.0', 4.0),
    (75.0, '3.5', 3.5),
    (70.0, '3.0', 3.0),
    (65.0, '2.5', 2.5),
    (60.0, '2.0', 2.0),
    (55.0, '1.5', 1.5),
    (50.0, '1.0', 1.0),
    (0.0, '0.0', 0.0),
]

STAT_GROUPS = [
    {
        'key': 'very_good',
        'label': 'ดีมาก',
        'badge': 'success',
        'color': '#16a34a',
        'rule': 'GPA >= ค่าเฉลี่ย + 1.0 SD (Z >= +1.0)',
    },
    {
        'key': 'good',
        'label': 'ดี',
        'badge': 'primary',
        'color': '#2563eb',
        'rule': 'ค่าเฉลี่ย + 0.5 SD <= GPA < ค่าเฉลี่ย + 1.0 SD',
    },
    {
        'key': 'moderate',
        'label': 'ปานกลาง',
        'badge': 'info',
        'color': '#0891b2',
        'rule': 'ค่าเฉลี่ย - 0.5 SD <= GPA < ค่าเฉลี่ย + 0.5 SD',
    },
    {
        'key': 'fair',
        'label': 'พอใช้',
        'badge': 'warning',
        'color': '#d97706',
        'rule': 'ค่าเฉลี่ย - 1.0 SD <= GPA < ค่าเฉลี่ย - 0.5 SD',
    },
    {
        'key': 'improve',
        'label': 'ปรับปรุง',
        'badge': 'danger',
        'color': '#dc2626',
        'rule': 'GPA < ค่าเฉลี่ย - 1.0 SD (Z < -1.0)',
    },
]
STAT_GROUP_BY_KEY = {g['key']: g for g in STAT_GROUPS}


def score_to_thai_grade(pct):
    """แปลงร้อยละคะแนน (0-100) เป็นเกรดระบบ 8 ระดับ (0.0 - 4.0)"""
    if pct is None:
        return '-', None
    val = float(pct)
    for cutoff, label, num in GRADE_THRESHOLDS:
        if val >= cutoff - 1e-9:
            return label, num
    return '0.0', 0.0


def compute_subject_future_targets(subject, score_obj=None):
    """คำนวณคะแนนกลางภาคที่สะสมได้ คะแนนคาดการณ์ และคะแนนที่ต้องทำเพิ่มหลังกลางภาคเพื่อลุ้นแต่ละเกรด"""
    pre_max = float(subject.pre_midterm_max or 0.0)
    mid_max = float(subject.midterm_max or 0.0)
    post_max = float(subject.post_midterm_max or 0.0)
    final_max = float(subject.final_max or 0.0)
    total_max = pre_max + mid_max + post_max + final_max
    if total_max <= 0:
        total_max = 100.0

    mid_total_max = pre_max + mid_max
    remaining_max = post_max + final_max

    pre_val = score_obj.pre_midterm_score if (score_obj and score_obj.pre_midterm_score is not None) else None
    mid_val = score_obj.midterm_score if (score_obj and score_obj.midterm_score is not None) else None
    post_val = score_obj.post_midterm_score if (score_obj and score_obj.post_midterm_score is not None) else None
    final_val = score_obj.final_score if (score_obj and score_obj.final_score is not None) else None

    has_midterm_input = (pre_val is not None) or (mid_val is not None)
    earned_midterm = (pre_val or 0.0) + (mid_val or 0.0)
    midterm_pct = (earned_midterm / mid_total_max * 100.0) if (has_midterm_input and mid_total_max > 0) else None

    has_projected = has_midterm_input or (post_val is not None) or (final_val is not None)
    projected_total = earned_midterm + (post_val or 0.0) + (final_val or 0.0)
    projected_pct = (projected_total / total_max * 100.0) if has_projected else None
    projected_grade_label, projected_grade_num = score_to_thai_grade(projected_pct)

    targets = []
    for cutoff_pct, g_label, _ in GRADE_THRESHOLDS[:-1]:  # 4.0 .. 1.0
        target_pts = round(cutoff_pct * total_max / 100.0, 2)
        needed = round(target_pts - earned_midterm, 2)
        if needed <= 0:
            status = 'achieved'
            needed_clamped = 0.0
            pct_rem = 0.0
        elif needed <= remaining_max + 1e-9:
            status = 'possible'
            needed_clamped = needed
            pct_rem = round((needed / remaining_max * 100.0), 1) if remaining_max > 0 else 0.0
        else:
            status = 'impossible'
            needed_clamped = needed
            pct_rem = round((needed / remaining_max * 100.0), 1) if remaining_max > 0 else 999.0
        targets.append({
            'grade': g_label,
            'cutoff_pct': cutoff_pct,
            'target_points': target_pts,
            'needed_after_midterm': needed_clamped,
            'needed_pct_of_remaining': pct_rem,
            'status': status,
        })

    # จุดที่ทำถึงแล้วแน่ๆ เมื่อไม่มีคะแนนหลังกลางภาคเลย (กรณี worst-case)
    max_possible_total = earned_midterm + remaining_max
    max_possible_pct = round(max_possible_total / total_max * 100.0, 2)
    max_possible_grade, _ = score_to_thai_grade(max_possible_pct)

    return {
        'subject': subject,
        'score_obj': score_obj,
        'pre_val': pre_val,
        'mid_val': mid_val,
        'post_val': post_val,
        'final_val': final_val,
        'pre_max': pre_max,
        'mid_max': mid_max,
        'post_max': post_max,
        'final_max': final_max,
        'total_max': round(total_max, 2),
        'mid_total_max': round(mid_total_max, 2),
        'remaining_max': round(remaining_max, 2),
        'has_midterm_input': has_midterm_input,
        'earned_midterm': round(earned_midterm, 2),
        'midterm_pct': round(midterm_pct, 1) if midterm_pct is not None else None,
        'has_projected': has_projected,
        'projected_total': round(projected_total, 2) if has_projected else None,
        'projected_pct': round(projected_pct, 1) if projected_pct is not None else None,
        'projected_grade_label': projected_grade_label,
        'projected_grade_num': projected_grade_num,
        'max_possible_total': round(max_possible_total, 2),
        'max_possible_pct': max_possible_pct,
        'max_possible_grade': max_possible_grade,
        'targets': targets,
    }


def compute_statistical_gpa_groups(student_gpa_pairs, title='สรุปผลทางสถิติ'):
    """
    แบ่งกลุ่มนักเรียน 5 ระดับตามหลักสถิติ (Mean ± SD / Z-score):
      ดีมาก:    GPA >= Mean + 1.0 SD
      ดี:       Mean + 0.5 SD <= GPA < Mean + 1.0 SD
      ปานกลาง:  Mean - 0.5 SD <= GPA < Mean + 0.5 SD
      พอใช้:    Mean - 1.0 SD <= GPA < Mean - 0.5 SD
      ปรับปรุง: GPA < Mean - 1.0 SD
    student_gpa_pairs: iterable of (student_obj, float_gpa, extra_dict)
    """
    items = []
    for stu, gpa_val, extra in student_gpa_pairs:
        if gpa_val is None:
            continue
        items.append((stu, float(gpa_val), extra or {}))

    if not items:
        return {
            'title': title,
            'has_data': False,
            'count': 0,
            'mean': None,
            'sd': None,
            'median': None,
            'min_gpa': None,
            'max_gpa': None,
            'mean_fmt': '-',
            'sd_fmt': '-',
            'median_fmt': '-',
            'min_fmt': '-',
            'max_fmt': '-',
            'cutoffs': {},
            'tier_summary': [
                {**g, 'count': 0, 'pct': 0.0, 'range_text': '-', 'rows': []}
                for g in STAT_GROUPS
            ],
            'rows': [],
            'by_student_id': {},
            'chart_labels_json': json.dumps([g['label'] for g in STAT_GROUPS], ensure_ascii=False),
            'chart_counts_json': json.dumps([0] * len(STAT_GROUPS)),
            'chart_colors_json': json.dumps([g['color'] for g in STAT_GROUPS]),
        }

    vals = [g for _, g, _ in items]
    n = len(vals)
    mean_v = statistics.fmean(vals)
    sd_v = statistics.pstdev(vals) if n >= 2 else 0.0
    median_v = statistics.median(vals)
    min_v = min(vals)
    max_v = max(vals)

    c_vg = mean_v + 1.0 * sd_v
    c_good = mean_v + 0.5 * sd_v
    c_fair = mean_v - 0.5 * sd_v
    c_imp = mean_v - 1.0 * sd_v

    def _fmt_bound(v):
        return f'{max(0.0, min(4.0, v)):.2f}'

    range_map = {
        'very_good': f'>= {_fmt_bound(c_vg)}' if sd_v > 1e-9 else '-',
        'good': f'{_fmt_bound(c_good)} - {_fmt_bound(c_vg)}' if sd_v > 1e-9 else '-',
        'moderate': f'{_fmt_bound(c_fair)} - {_fmt_bound(c_good)}' if sd_v > 1e-9 else f'= {mean_v:.2f} (SD=0)',
        'fair': f'{_fmt_bound(c_imp)} - {_fmt_bound(c_fair)}' if sd_v > 1e-9 else '-',
        'improve': f'< {_fmt_bound(c_imp)}' if sd_v > 1e-9 else '-',
    }

    buckets = {g['key']: [] for g in STAT_GROUPS}
    rows = []
    by_student_id = {}

    sorted_items = sorted(items, key=lambda x: (-x[1], x[0].class_number or 9999, x[0].student_id or ''))
    for rank_idx, (stu, g, extra) in enumerate(sorted_items, start=1):
        if sd_v <= 1e-9:
            tkey = 'moderate'
            z_val = 0.0
        else:
            z_val = (g - mean_v) / sd_v
            if g >= c_vg - 1e-9:
                tkey = 'very_good'
            elif g >= c_good - 1e-9:
                tkey = 'good'
            elif g >= c_fair - 1e-9:
                tkey = 'moderate'
            elif g >= c_imp - 1e-9:
                tkey = 'fair'
            else:
                tkey = 'improve'

        gmeta = STAT_GROUP_BY_KEY[tkey]
        row = {
            'rank': rank_idx,
            'student': stu,
            'student_id': stu.student_id or '',
            'class_number': stu.class_number,
            'full_name': stu.get_full_name(),
            'gpa': round(g, 2),
            'gpa_fmt': f'{g:.2f}',
            'z_score': round(z_val, 2),
            'z_fmt': f'{z_val:+.2f}',
            'tier_key': tkey,
            'tier_label': gmeta['label'],
            'tier_badge': gmeta['badge'],
            'tier_color': gmeta['color'],
            'extra': extra,
        }
        buckets[tkey].append(row)
        rows.append(row)
        by_student_id[stu.id] = row

    tier_summary = []
    for gmeta in STAT_GROUPS:
        b_rows = buckets[gmeta['key']]
        cnt = len(b_rows)
        tier_summary.append({
            **gmeta,
            'count': cnt,
            'pct': round((cnt / n * 100.0), 1) if n else 0.0,
            'range_text': range_map[gmeta['key']],
            'rows': b_rows,
        })

    return {
        'title': title,
        'has_data': True,
        'count': n,
        'mean': round(mean_v, 3),
        'sd': round(sd_v, 3),
        'median': round(median_v, 3),
        'min_gpa': round(min_v, 2),
        'max_gpa': round(max_v, 2),
        'mean_fmt': f'{mean_v:.2f}',
        'sd_fmt': f'{sd_v:.2f}',
        'median_fmt': f'{median_v:.2f}',
        'min_fmt': f'{min_v:.2f}',
        'max_fmt': f'{max_v:.2f}',
        'cutoffs': {
            'very_good': round(c_vg, 2),
            'good': round(c_good, 2),
            'fair': round(c_fair, 2),
            'improve': round(c_imp, 2),
        },
        'range_map': range_map,
        'tier_summary': tier_summary,
        'rows': rows,
        'by_student_id': by_student_id,
        'chart_labels_json': json.dumps([t['label'] for t in tier_summary], ensure_ascii=False),
        'chart_counts_json': json.dumps([t['count'] for t in tier_summary]),
        'chart_colors_json': json.dumps([t['color'] for t in tier_summary]),
    }


GPA_HEADER_ALIASES = {
    'เลขประจำตัว': 'student_id',
    'เลขประจำตัวนักเรียน': 'student_id',
    'รหัสนักเรียน': 'student_id',
    'รหัสประจำตัว': 'student_id',
    'รหัสประจำตัวนักเรียน': 'student_id',
    'รหัส': 'student_id',
    'student_id': 'student_id',
    'studentid': 'student_id',
    'id': 'student_id',
    'code': 'student_id',
    'เกรดเฉลี่ย': 'gpa',
    'เกรดเฉลี่ยรวม': 'gpa',
    'เกรด': 'gpa',
    'ผลการเรียน': 'gpa',
    'เกรดเฉลี่ยสะสม': 'gpa',
    'gpa': 'gpa',
    'gpax': 'gpa',
    'grade': 'gpa',
    'grade_point': 'gpa',
    'gradepoint': 'gpa',
    'หมายเหตุ': 'note',
    'บันทึก': 'note',
    'คำอธิบาย': 'note',
    'ข้อสังเกต': 'note',
    'note': 'note',
    'notes': 'note',
    'remark': 'note',
    'remarks': 'note',
    'comment': 'note',
    'เลขที่': '_ignored_ref',
    'ลำดับ': '_ignored_ref',
    'ชื่อ-นามสกุล': '_ignored_ref',
    'ชื่อ - นามสกุล': '_ignored_ref',
    'ชื่อ นามสกุล': '_ignored_ref',
    'ชื่อ-สกุล': '_ignored_ref',
    'ชื่อ - สกุล': '_ignored_ref',
    'ชื่อ': '_ignored_ref',
    'ห้อง': '_ignored_ref',
    'ชั้น': '_ignored_ref',
    'class_number': '_ignored_ref',
    'no': '_ignored_ref',
    'no.': '_ignored_ref',
    'name': '_ignored_ref',
    'full_name': '_ignored_ref',
    'fullname': '_ignored_ref',
}
_GPA_COMPACT_ALIASES = {
    re.sub(r'[\s_\-]+', '', k.lower()): v for k, v in GPA_HEADER_ALIASES.items()
}


def _resolve_gpa_header(raw_header):
    norm = normalize_header_text(raw_header)
    if not norm:
        return None
    if norm in GPA_HEADER_ALIASES:
        return GPA_HEADER_ALIASES[norm]
    stripped = re.sub(r'\s*[\(\[].*?[\)\]]', '', norm).strip()
    if stripped in GPA_HEADER_ALIASES:
        return GPA_HEADER_ALIASES[stripped]
    compact = re.sub(r'[\s_\-]+', '', stripped)
    return _GPA_COMPACT_ALIASES.get(compact)


def build_gpa_template_data(students, lang='th'):
    """สร้างหัวตารางและแถวตัวอย่าง/รายชื่อนักเรียนสำหรับ Template นำเข้า GPA"""
    headers = (
        ['student_id', 'full_name', 'gpa', 'note']
        if lang == 'en'
        else ['เลขประจำตัว', 'ชื่อ-นามสกุล (อ้างอิง)', 'เกรดเฉลี่ย', 'หมายเหตุ']
    )
    rows = []
    for st in (students or []):
        sid = (getattr(st, 'student_id', '') or '').strip()
        if sid:
            rows.append([sid, st.get_full_name(), '', ''])
    if not rows:
        rows = [
            ['51401', 'ตัวอย่าง นักเรียน 1', '3.75', ''],
            ['51440', 'ตัวอย่าง นักเรียน 2', '3.20', 'ต้องติดตาม'],
        ]
    return headers, rows


def build_gpa_template_workbook(hr_cls, hr_code, cur_yr, selected_semester, students, lang='th'):
    """สร้างไฟล์ Excel Template สำหรับนำเข้า GPA พร้อมชีตคำอธิบาย"""
    headers, rows = build_gpa_template_data(students, lang=lang)
    guide_headers = ['ชื่อหัวตาราง (ภาษาไทย)', 'ชื่อหัวตาราง (ภาษาอังกฤษ)', 'บังคับ', 'คำอธิบาย', 'ตัวอย่าง']
    guide_rows = [
        ['เลขประจำตัว', 'student_id', 'บังคับ', 'เลขประจำตัวนักเรียน 5 หลักในห้องเรียน', '51401'],
        ['เกรดเฉลี่ย', 'gpa', 'บังคับ', 'เกรดเฉลี่ยรวม (0.00 - 4.00) หากเว้นว่างในแถวใด ระบบจะข้ามแถวนั้นอัตโนมัติ', '3.75'],
        ['หมายเหตุ', 'note', 'ไม่บังคับ', 'ข้อความเพิ่มเติมหรือข้อสังเกตของนักเรียน', 'ต้องติดตาม'],
        ['ชื่อ-นามสกุล (อ้างอิง)', 'full_name', 'อ้างอิง', 'ใช้ดูอ้างอิงเท่านั้น ระบบจับคู่จากเลขประจำตัว (จะมีหรือไม่มีก็ได้)', 'นายสรวิชญ์ ชนะชาญชัย'],
        ['การเรียงลำดับคอลัมน์', 'Column Order', 'หมายเหตุ', 'ไม่จำเป็นต้องเรียงลำดับคอลัมน์ตามไฟล์ตัวอย่าง ระบบจะตรวจสอบและจับคู่ข้อมูลตามชื่อหัวข้อคอลัมน์อัตโนมัติ', 'สลับคอลัมน์ได้อิสระ'],
    ]
    return build_workbook([
        (f'เกรดเฉลี่ย เทอม {selected_semester}', headers, rows),
        ('คำอธิบายการกรอกข้อมูล', guide_headers, guide_rows),
    ])


def _extract_gpa_sid(raw_val):
    s = _clean_cell(raw_val).replace(' ', '')
    if s.lower().startswith('s') and s[1:].isdigit():
        s = s[1:]
    return s


def parse_gpa_import_data_with_meta(students, raw_text='', uploaded_file=None):
    """แยกข้อมูลนำเข้า GPA จากไฟล์ .xlsx/.xlsm/.csv หรือข้อความวาง (จับคู่ตามชื่อหัวข้อคอลัมน์ ไม่บังคับลำดับ)"""
    stu_by_sid = {
        str(st.student_id).strip(): st
        for st in students
        if str(st.student_id or '').strip()
    }
    valid_map = {}  # student_id -> (stu, Decimal, note)
    unknown_ids = []
    invalid_rows = []
    meta = {'matched_columns': [], 'ignored_columns': [], 'header_error': ''}

    sources = []
    if uploaded_file is not None:
        try:
            file_rows = load_tabular_rows(uploaded_file)
            sources.append(file_rows)
        except ValueError as ex:
            meta['header_error'] = str(ex)
            return [], [], [str(ex)], meta

    if (raw_text or '').strip():
        sources.append(parse_delimited_text(raw_text))

    for src_rows in sources:
        non_empty = [
            tuple(_clean_cell(c) for c in row)
            for row in (src_rows or [])
            if row is not None and any(_clean_cell(c) != '' for c in row)
        ]
        if not non_empty:
            continue

        header_pos = None
        header_resolved = []
        partial_missing = None
        for pos, row in enumerate(non_empty[:5]):
            resolved = [_resolve_gpa_header(c) for c in row]
            canon_set = {k for k in resolved if k and not k.startswith('_')}
            if 'student_id' in canon_set and 'gpa' in canon_set:
                header_pos = pos
                header_resolved = resolved
                break
            if partial_missing is None and canon_set and not any(re.match(r'^s?\d{5}$', _clean_cell(c), re.I) for c in row):
                missing = []
                if 'student_id' not in canon_set:
                    missing.append('เลขประจำตัว')
                if 'gpa' not in canon_set:
                    missing.append('เกรดเฉลี่ย')
                partial_missing = missing

        if header_pos is not None:
            header_row = non_empty[header_pos]
            col_map = {}
            for i, raw_h in enumerate(header_row):
                canon = header_resolved[i] if i < len(header_resolved) else None
                if canon and not canon.startswith('_'):
                    if canon not in col_map:
                        col_map[canon] = i
                        meta['matched_columns'].append({'header': raw_h, 'field': canon})
                elif raw_h:
                    meta['ignored_columns'].append(raw_h)

            sid_idx = col_map['student_id']
            gpa_idx = col_map['gpa']
            note_idx = col_map.get('note')

            for row in non_empty[header_pos + 1:]:
                sid_raw = row[sid_idx] if sid_idx < len(row) else ''
                gpa_raw = row[gpa_idx] if gpa_idx < len(row) else ''
                note_raw = row[note_idx] if (note_idx is not None and note_idx < len(row)) else ''
                sid_cand = _extract_gpa_sid(sid_raw)
                if not sid_cand and not gpa_raw:
                    continue
                if gpa_raw == '':
                    # ข้ามแถวที่เว้นว่างเกรด (เช่น แถวจาก Template ที่ pre-fill นักเรียนไว้)
                    continue
                if not sid_cand:
                    invalid_rows.append(' '.join(c for c in row if c))
                    continue
                if sid_cand not in stu_by_sid:
                    unknown_ids.append(sid_cand)
                    continue
                try:
                    val = Decimal(gpa_raw)
                    if Decimal('0.00') <= val <= Decimal('4.00'):
                        gpa_dec = val.quantize(Decimal('0.01'))
                    else:
                        invalid_rows.append(f'{sid_cand}: เกรดไม่ถูกต้อง (ต้องอยู่ระหว่าง 0.00 - 4.00)')
                        continue
                except (InvalidOperation, ValueError):
                    invalid_rows.append(f'{sid_cand}: เกรดไม่ถูกต้อง (ต้องอยู่ระหว่าง 0.00 - 4.00)')
                    continue
                valid_map[sid_cand] = (stu_by_sid[sid_cand], gpa_dec, note_raw[:200])
            continue

        if partial_missing:
            meta['header_error'] = f'ไฟล์ขาดหัวข้อคอลัมน์บังคับ: {", ".join(partial_missing)}'
            continue

        # โหมดไม่มีหัวตาราง (เช่น วางข้อความเร็ว "51401 3.75" หรือ "1 51401 3.55" หรือ "3.75 51401")
        for parts in non_empty:
            head_low = parts[0].lower()
            if head_low in ('student_id', 'id', 'no', 'เลขประจำตัว', 'รหัสนักเรียน', 'เลขที่'):
                continue
            if len(parts) < 2:
                invalid_rows.append(' '.join(parts))
                continue

            sid = None
            sid_idx = None
            for idx, tok in enumerate(parts):
                cand = _extract_gpa_sid(tok)
                if cand in stu_by_sid:
                    sid = cand
                    sid_idx = idx
                    break

            if sid is None:
                cand_sid = _extract_gpa_sid(parts[0])
                if cand_sid.isdigit() and len(cand_sid) >= 4:
                    unknown_ids.append(cand_sid)
                elif len(parts) >= 2:
                    cand_sid2 = _extract_gpa_sid(parts[1])
                    if cand_sid2.isdigit() and len(cand_sid2) >= 4:
                        unknown_ids.append(cand_sid2)
                    else:
                        invalid_rows.append(' '.join(parts))
                else:
                    invalid_rows.append(' '.join(parts))
                continue

            gpa_dec = None
            gpa_idx = None
            # ลำดับความสำคัญ: (1) ค่าทศนิยมมีจุดหรืออยู่หลังเลขประจำตัว (2) ค่าอื่นที่อยู่ในช่วง 0.00 - 4.00
            for pass_strict in (True, False):
                for idx, tok in enumerate(parts):
                    if idx == sid_idx:
                        continue
                    if pass_strict and ('.' not in tok and idx < sid_idx):
                        continue
                    try:
                        val = Decimal(tok)
                        if Decimal('0.00') <= val <= Decimal('4.00'):
                            gpa_dec = val.quantize(Decimal('0.01'))
                            gpa_idx = idx
                            break
                    except (InvalidOperation, ValueError):
                        pass
                if gpa_dec is not None:
                    break

            if gpa_dec is None:
                invalid_rows.append(f'{sid}: เกรดไม่ถูกต้อง (ต้องอยู่ระหว่าง 0.00 - 4.00)')
                continue

            note_parts = [tok for idx, tok in enumerate(parts) if idx not in (sid_idx, gpa_idx) and idx > min(sid_idx, gpa_idx)]
            valid_map[sid] = (stu_by_sid[sid], gpa_dec, ' '.join(note_parts)[:200])

    seen_u = set()
    uniq_unknown = []
    for u in unknown_ids:
        if u not in seen_u:
            seen_u.add(u)
            uniq_unknown.append(u)

    return list(valid_map.values()), uniq_unknown, invalid_rows, meta


def parse_gpa_import_data(students, raw_text='', uploaded_file=None):
    """แยกข้อมูลนำเข้า GPA จากข้อความวาง (เลขประจำตัว เกรด) หรือไฟล์ .xlsx/.csv"""
    valid_rows, uniq_unknown, invalid_rows, _ = parse_gpa_import_data_with_meta(
        students,
        raw_text=raw_text,
        uploaded_file=uploaded_file,
    )
    return valid_rows, uniq_unknown, invalid_rows


def build_grades_excel_bytes(hr_cls, hr_code, cur_yr, selected_semester, term_stats, combined_stats=None):
    """ส่งออกสรุปผลเกรดเฉลี่ยและการแบ่งกลุ่มทางสถิติเป็น Excel (.xlsx)"""
    wb = Workbook()
    ws = wb.active
    ws.title = f'สรุปเกรดเทอม {selected_semester}'

    thin = Side(style='thin', color='334155')
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    f_title = Font(name='TH Sarabun New', size=16, bold=True)
    f_sub = Font(name='TH Sarabun New', size=13, bold=True)
    f_hdr = Font(name='TH Sarabun New', size=12, bold=True)
    f_body = Font(name='TH Sarabun New', size=12)
    fill_hdr = PatternFill(fill_type='solid', start_color='DBEAFE', end_color='DBEAFE')
    fill_col = PatternFill(fill_type='solid', start_color='E2E8F0', end_color='E2E8F0')

    for col_idx, w in enumerate([10, 14, 30, 14, 14, 18, 30], start=1):
        ws.column_dimensions[chr(64 + col_idx)].width = w

    room_label = hr_cls.name if hr_cls else hr_code
    r = 1
    ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=7)
    ws.cell(r, 1, f'สรุปผลการเรียนและจัดกลุ่มทางสถิติ ห้อง {room_label} ปีการศึกษา {cur_yr} (ภาคเรียนที่ {selected_semester})').font = f_title
    ws.cell(r, 1).alignment = Alignment(horizontal='center', vertical='center')
    r += 2

    def _write_stats_block(start_r, stats_dict):
        cur_r = start_r
        ws.merge_cells(start_row=cur_r, start_column=1, end_row=cur_r, end_column=7)
        c = ws.cell(
            cur_r, 1,
            f'{stats_dict["title"]} | จำนวน {stats_dict["count"]} คน · '
            f'ค่าเฉลี่ย (Mean) {stats_dict["mean_fmt"]} · SD {stats_dict["sd_fmt"]} · '
            f'มัธยฐาน {stats_dict["median_fmt"]} (ต่ำสุด {stats_dict["min_fmt"]} / สูงสุด {stats_dict["max_fmt"]})',
        )
        c.font = f_sub
        for col in range(1, 8):
            ws.cell(cur_r, col).fill = fill_hdr
            ws.cell(cur_r, col).border = border
        cur_r += 1

        # ตารางสรุป 5 กลุ่ม
        for col, lbl in enumerate(['กลุ่มระดับผล', 'จำนวน (คน)', 'ร้อยละ', 'เกณฑ์ช่วง GPA (Mean ± SD)', 'ความหมายทางสถิติ', '', ''], start=1):
            cell = ws.cell(cur_r, col, lbl)
            cell.font = f_hdr
            cell.fill = fill_col
            cell.border = border
        ws.merge_cells(start_row=cur_r, start_column=5, end_row=cur_r, end_column=7)
        cur_r += 1
        for t in stats_dict['tier_summary']:
            ws.cell(cur_r, 1, t['label']).font = f_hdr
            ws.cell(cur_r, 2, t['count']).font = f_body
            ws.cell(cur_r, 3, f'{t["pct"]:.1f}%').font = f_body
            ws.cell(cur_r, 4, t['range_text']).font = f_body
            ws.merge_cells(start_row=cur_r, start_column=5, end_row=cur_r, end_column=7)
            ws.cell(cur_r, 5, t['rule']).font = f_body
            for col in range(1, 8):
                ws.cell(cur_r, col).border = border
            cur_r += 1
        cur_r += 1

        # ตารางรายชื่อ
        for col, lbl in enumerate(['อันดับ', 'เลขประจำตัว', 'ชื่อ - นามสกุล', 'เลขที่', 'GPA', 'Z-Score', 'กลุ่มประเมินผล'], start=1):
            cell = ws.cell(cur_r, col, lbl)
            cell.font = f_hdr
            cell.fill = fill_col
            cell.border = border
            cell.alignment = Alignment(horizontal='center', vertical='center')
        cur_r += 1
        for row in stats_dict['rows']:
            vals = [
                row['rank'],
                row['student_id'],
                row['full_name'],
                row['class_number'] or '-',
                row['gpa_fmt'],
                row['z_fmt'],
                row['tier_label'],
            ]
            for col, v in enumerate(vals, start=1):
                cell = ws.cell(cur_r, col, v)
                cell.font = f_body
                cell.border = border
                if col in (1, 2, 4, 5, 6, 7):
                    cell.alignment = Alignment(horizontal='center', vertical='center')
            cur_r += 1
        return cur_r + 2

    r = _write_stats_block(r, term_stats)
    if combined_stats and combined_stats.get('has_data'):
        _write_stats_block(r, combined_stats)

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def build_teacher_grades_context(cur_yr, hr_code, students, selected_semester='1'):
    """สร้างข้อมูลทั้งหมดสำหรับหน้า ผลการเรียน ของครูที่ปรึกษา"""
    selected_semester = '2' if str(selected_semester) == '2' else '1'
    config, _ = HomeroomGradeConfig.objects.get_or_create(
        academic_year=cur_yr,
        room_code=hr_code,
    )

    subjects = list(
        HomeroomGradeSubject.objects.filter(
            academic_year=cur_yr,
            room_code=hr_code,
            semester=selected_semester,
        ).order_by('order_no', 'id')
    )
    active_subjects = [s for s in subjects if s.is_active]

    # คะแนนที่นักเรียนกรอกไว้ในภาคเรียนนี้
    scores_qs = HomeroomStudentSubjectScore.objects.filter(
        subject__in=active_subjects,
        student__in=students,
    )
    score_map = {(sc.subject_id, sc.student_id): sc for sc in scores_qs}

    student_midterm_rows = []
    for st in students:
        filled_cnt = 0
        sub_cells = []
        for subj in active_subjects:
            sc = score_map.get((subj.id, st.id))
            calc = compute_subject_future_targets(subj, sc)
            if calc['has_midterm_input']:
                filled_cnt += 1
            sub_cells.append(calc)
        student_midterm_rows.append({
            'student': st,
            'filled_cnt': filled_cnt,
            'total_subjects': len(active_subjects),
            'cells': sub_cells,
        })

    # GPA รายภาคเรียน 1 & 2
    gpa_qs = HomeroomStudentTermGPA.objects.filter(
        academic_year=cur_yr,
        room_code=hr_code,
        student__in=students,
    ).select_related('student')
    gpa_t1_map = {}
    gpa_t2_map = {}
    for g in gpa_qs:
        if g.semester == HomeroomGradeSubject.SEMESTER_1:
            gpa_t1_map[g.student_id] = g
        elif g.semester == HomeroomGradeSubject.SEMESTER_2:
            gpa_t2_map[g.student_id] = g

    t1_pairs = [
        (st, float(gpa_t1_map[st.id].gpa), {'note': gpa_t1_map[st.id].note})
        for st in students if st.id in gpa_t1_map
    ]
    t2_pairs = [
        (st, float(gpa_t2_map[st.id].gpa), {'note': gpa_t2_map[st.id].note})
        for st in students if st.id in gpa_t2_map
    ]
    term1_stats = compute_statistical_gpa_groups(t1_pairs, title='สรุปผลทางสถิติ ภาคเรียนที่ 1')
    term2_stats = compute_statistical_gpa_groups(t2_pairs, title='สรุปผลทางสถิติเฉพาะ ภาคเรียนที่ 2')

    combined_pairs = []
    for st in students:
        g1 = gpa_t1_map.get(st.id)
        g2 = gpa_t2_map.get(st.id)
        if g1 is not None and g2 is not None:
            avg_2t = round((float(g1.gpa) + float(g2.gpa)) / 2.0, 2)
            combined_pairs.append((
                st,
                avg_2t,
                {'t1': f'{float(g1.gpa):.2f}', 't2': f'{float(g2.gpa):.2f}'},
            ))
    combined_stats = compute_statistical_gpa_groups(
        combined_pairs,
        title='สรุปผลทางสถิติรวม 2 ภาคเรียน (ภาคเรียนที่ 1 + ภาคเรียนที่ 2)',
    )

    active_term_stats = term2_stats if selected_semester == '2' else term1_stats
    active_gpa_map = gpa_t2_map if selected_semester == '2' else gpa_t1_map

    student_gpa_inputs = []
    for st in students:
        g_obj = active_gpa_map.get(st.id)
        stat_row = active_term_stats['by_student_id'].get(st.id)
        comb_row = combined_stats['by_student_id'].get(st.id)
        student_gpa_inputs.append({
            'student': st,
            'gpa_val': f'{float(g_obj.gpa):.2f}' if g_obj else '',
            'note': g_obj.note if g_obj else '',
            'stat_row': stat_row,
            'comb_row': comb_row,
            't1_val': f'{float(gpa_t1_map[st.id].gpa):.2f}' if st.id in gpa_t1_map else '-',
            't2_val': f'{float(gpa_t2_map[st.id].gpa):.2f}' if st.id in gpa_t2_map else '-',
        })

    term1_subject_count = HomeroomGradeSubject.objects.filter(
        academic_year=cur_yr, room_code=hr_code, semester=HomeroomGradeSubject.SEMESTER_1
    ).count()

    return {
        'config': config,
        'selected_semester': selected_semester,
        'subjects': subjects,
        'active_subjects': active_subjects,
        'term1_subject_count': term1_subject_count,
        'student_midterm_rows': student_midterm_rows,
        'term1_stats': term1_stats,
        'term2_stats': term2_stats,
        'combined_stats': combined_stats,
        'active_term_stats': active_term_stats,
        'student_gpa_inputs': student_gpa_inputs,
    }


def _extract_private_student_tier(stats_dict, student_id):
    """ดึงเฉพาะกลุ่มและเกรดของนักเรียนเอง + เกณฑ์สถิติภาพรวมห้อง (ไม่เปิดเผยคะแนนผู้อื่น)"""
    my_row = stats_dict['by_student_id'].get(student_id)
    tiers_overview = [
        {
            'key': t['key'],
            'label': t['label'],
            'badge': t['badge'],
            'range_text': t['range_text'],
            'rule': t['rule'],
            'is_mine': bool(my_row and my_row['tier_key'] == t['key']),
        }
        for t in stats_dict['tier_summary']
    ]
    return {
        'title': stats_dict['title'],
        'has_room_data': stats_dict['has_data'],
        'has_my_gpa': my_row is not None,
        'my_gpa_fmt': my_row['gpa_fmt'] if my_row else '-',
        'my_tier_label': my_row['tier_label'] if my_row else 'ยังไม่มีข้อมูลเกรด',
        'my_tier_badge': my_row['tier_badge'] if my_row else 'secondary',
        'my_z_fmt': my_row['z_fmt'] if my_row else '-',
        'room_mean_fmt': stats_dict['mean_fmt'],
        'room_sd_fmt': stats_dict['sd_fmt'],
        'room_count': stats_dict['count'],
        'tiers_overview': tiers_overview,
    }


def build_student_grades_context(cur_yr, hr_code, students, current_student, selected_semester='1'):
    """สร้างข้อมูลหน้า ผลการเรียน ของนักเรียน (รักษาความลับ ไม่แสดงเกรด/คะแนนของเพื่อนร่วมห้อง)"""
    selected_semester = '2' if str(selected_semester) == '2' else '1'
    config, _ = HomeroomGradeConfig.objects.get_or_create(
        academic_year=cur_yr,
        room_code=hr_code,
    )
    is_input_open = config.term2_input_open if selected_semester == '2' else config.term1_input_open

    subjects = list(
        HomeroomGradeSubject.objects.filter(
            academic_year=cur_yr,
            room_code=hr_code,
            semester=selected_semester,
            is_active=True,
        ).order_by('order_no', 'id')
    )
    my_scores = HomeroomStudentSubjectScore.objects.filter(
        subject__in=subjects,
        student=current_student,
    )
    my_score_map = {sc.subject_id: sc for sc in my_scores}

    subject_cards = []
    total_credits = 0.0
    weighted_grade_sum = 0.0
    for subj in subjects:
        calc = compute_subject_future_targets(subj, my_score_map.get(subj.id))
        subject_cards.append(calc)
        cr = float(subj.credits or 0.0)
        if calc['projected_grade_num'] is not None and cr > 0:
            total_credits += cr
            weighted_grade_sum += cr * calc['projected_grade_num']

    projected_gpa = round(weighted_grade_sum / total_credits, 2) if total_credits > 0 else None

    # คำนวณกลุ่มสถิติของห้องแบบปิดชื่อคนอื่น แล้วคืนเฉพาะกลุ่มของนักเรียนคนนี้เท่านั้น
    gpa_qs = HomeroomStudentTermGPA.objects.filter(
        academic_year=cur_yr,
        room_code=hr_code,
        student__in=students,
    ).select_related('student')
    gpa_t1_map = {}
    gpa_t2_map = {}
    for g in gpa_qs:
        if g.semester == HomeroomGradeSubject.SEMESTER_1:
            gpa_t1_map[g.student_id] = g
        elif g.semester == HomeroomGradeSubject.SEMESTER_2:
            gpa_t2_map[g.student_id] = g

    t1_stats = compute_statistical_gpa_groups(
        [(st, float(gpa_t1_map[st.id].gpa), {}) for st in students if st.id in gpa_t1_map],
        title='ผลการประเมินกลุ่มสถิติ ภาคเรียนที่ 1',
    )
    t2_stats = compute_statistical_gpa_groups(
        [(st, float(gpa_t2_map[st.id].gpa), {}) for st in students if st.id in gpa_t2_map],
        title='ผลการประเมินกลุ่มสถิติ ภาคเรียนที่ 2',
    )
    comb_pairs = []
    for st in students:
        g1 = gpa_t1_map.get(st.id)
        g2 = gpa_t2_map.get(st.id)
        if g1 is not None and g2 is not None:
            comb_pairs.append((st, round((float(g1.gpa) + float(g2.gpa)) / 2.0, 2), {}))
    comb_stats = compute_statistical_gpa_groups(
        comb_pairs,
        title='ผลการประเมินกลุ่มสถิติรวม 2 ภาคเรียน',
    )

    return {
        'config': config,
        'selected_semester': selected_semester,
        'is_input_open': is_input_open,
        'subject_cards': subject_cards,
        'total_credits': round(total_credits, 2),
        'projected_gpa': f'{projected_gpa:.2f}' if projected_gpa is not None else '-',
        'my_term1_group': _extract_private_student_tier(t1_stats, current_student.id),
        'my_term2_group': _extract_private_student_tier(t2_stats, current_student.id),
        'my_combined_group': _extract_private_student_tier(comb_stats, current_student.id),
    }
