"""Analytics, interactive charts payload, copy-ready summaries & Excel export for Homeroom student profiles."""
import io
import json
import math
import re
import statistics
from collections import Counter

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side


PALETTE = [
    '#2563eb', '#16a34a', '#f59e0b', '#dc2626', '#7c3aed',
    '#0891b2', '#db2777', '#ea580c', '#65a30d', '#4f46e5',
    '#0d9488', '#be123c', '#9333ea', '#0284c7', '#ca8a04',
]

THAI_SHORT_MONTHS = [
    '', 'ม.ค.', 'ก.พ.', 'มี.ค.', 'เม.ย.', 'พ.ค.', 'มิ.ย.',
    'ก.ค.', 'ส.ค.', 'ก.ย.', 'ต.ค.', 'พ.ย.', 'ธ.ค.',
]


def _extract_float(raw, min_val=None, max_val=None):
    txt = str(raw or '').strip()
    if not txt or txt == '-':
        return None
    m = re.search(r'-?\d+(?:\.\d+)?', txt.replace(',', ''))
    if not m:
        return None
    try:
        val = float(m.group(0))
    except ValueError:
        return None
    if min_val is not None and val < min_val:
        return None
    if max_val is not None and val > max_val:
        return None
    return val


def _extract_birth_month(raw):
    txt = str(raw or '').strip()
    if not txt or txt == '-':
        return None
    # YYYY-MM-DD or YYYY/MM/DD
    m = re.match(r'^(\d{4})[-/](\d{1,2})[-/](\d{1,2})', txt)
    if m:
        mo = int(m.group(2))
        return mo if 1 <= mo <= 12 else None
    # DD/MM/YYYY or DD-MM-YYYY
    m2 = re.match(r'^(\d{1,2})[-/](\d{1,2})[-/](\d{4})', txt)
    if m2:
        mo = int(m2.group(2))
        return mo if 1 <= mo <= 12 else None
    return None


def _parse_multi_values(raw):
    if isinstance(raw, (list, tuple)):
        return [str(x).strip() for x in raw if str(x).strip()]
    txt = str(raw or '').strip()
    if not txt or txt == '-':
        return []
    if txt.startswith('[') and txt.endswith(']'):
        try:
            arr = json.loads(txt)
            if isinstance(arr, list):
                return [str(x).strip() for x in arr if str(x).strip()]
        except Exception:
            pass
    parts = [p.strip() for p in re.split(r'[|\n,]+', txt) if p.strip()]
    return parts


def _calc_numeric_stats(values):
    if not values:
        return {'count': 0, 'avg': 0.0, 'min': 0.0, 'max': 0.0, 'avg_fmt': '-', 'min_fmt': '-', 'max_fmt': '-'}
    avg_v = sum(values) / len(values)
    min_v = min(values)
    max_v = max(values)
    return {
        'count': len(values),
        'avg': round(avg_v, 2),
        'min': round(min_v, 2),
        'max': round(max_v, 2),
        'avg_fmt': f'{avg_v:.2f}',
        'min_fmt': f'{min_v:.2f}',
        'max_fmt': f'{max_v:.2f}',
    }


def _make_freq_card(
    card_id,
    title,
    subtitle,
    category,
    default_type,
    counter_map,
    students_by_label,
    total_students,
    ordered_labels=None,
    wide=False,
):
    if ordered_labels is None:
        ordered_labels = [k for k, _ in counter_map.most_common()]
    else:
        seen = set(ordered_labels)
        ordered_labels = list(ordered_labels) + [k for k in counter_map.keys() if k not in seen]

    labels = []
    values = []
    rows = []
    denom = sum(counter_map.values()) or total_students or 1
    for lbl in ordered_labels:
        cnt = int(counter_map.get(lbl, 0))
        if cnt == 0 and len(ordered_labels) > 10:
            continue
        pct = round((cnt / denom) * 100.0, 1) if denom else 0.0
        st_names = students_by_label.get(lbl, [])
        preview = ', '.join(st_names[:8]) + (f' (+{len(st_names) - 8})' if len(st_names) > 8 else '')
        labels.append(lbl)
        values.append(cnt)
        rows.append({
            'label': lbl,
            'count': cnt,
            'pct': pct,
            'students_preview': preview,
        })

    if not labels:
        labels = ['ยังไม่มีข้อมูล']
        values = [0]
        rows = [{'label': 'ยังไม่มีข้อมูล', 'count': 0, 'pct': 0.0, 'students_preview': ''}]

    copy_lines = [f'{title} (ข้อมูล {sum(values)} รายการ):']
    tsv_lines = [f'{title}\tจำนวน (คน)\tร้อยละ (%)']
    for r in rows:
        copy_lines.append(f'- {r["label"]}: {r["count"]} คน ({r["pct"]:.1f}%)')
        tsv_lines.append(f'{r["label"]}\t{r["count"]}\t{r["pct"]:.1f}%')

    colors = [PALETTE[i % len(PALETTE)] for i in range(len(labels))]
    return {
        'id': card_id,
        'title': title,
        'subtitle': subtitle,
        'category': category,
        'default_type': default_type,
        'wide': wide,
        'labels': labels,
        'datasets': [
            {
                'label': 'จำนวน (คน)',
                'data': values,
                'backgroundColor': colors,
                'borderColor': colors if default_type != 'line' else '#2563eb',
                'borderWidth': 2,
                'tension': 0.3,
                'fill': False,
            }
        ],
        'total_responses': sum(values),
        'rows': rows,
        'copy_text': '\n'.join(copy_lines),
        'copy_tsv': '\n'.join(tsv_lines),
    }


def _infer_field_category(field_key, section_name):
    sec = str(section_name or '')
    fk = str(field_key or '')
    if fk in ('study_plan', 'm1_room', 'm2_room', 'm3_room', 'm_ton_gpax', 'target_faculty', 'reason_sci_math'):
        return 'academic'
    if fk in ('rd_military', 'living_with', 'parents_status', 'father_award', 'mother_award', 'scholarship_request'):
        return 'family'
    if fk in ('want_football', 'class_positions', 'integrated_project_exp'):
        return 'skills'
    if 'หมวด 2' in sec or 'หมวด 6' in sec:
        return 'academic'
    if 'หมวด 3' in sec or 'หมวด 4' in sec:
        return 'family'
    if 'หมวด 5' in sec:
        return 'skills'
    return 'overview'


def _build_profile_insights(room_label, cur_yr, students, prof_map, gpax_vals, gpax_stats):
    """วิเคราะห์และแปลผลข้อมูลส่วนตัวเชิงลึกสำหรับครูที่ปรึกษา"""
    bmi_values = []
    bmi_groups = Counter()
    bmi_names = {}
    health_alerts = []
    allergy_alerts = []
    scholarship_alerts = []
    family_care_alerts = []
    rotc_students = []
    new_students = []
    study_plan_cnt = Counter()
    gpax_high = []
    gpax_support = []
    talent_pools = {
        'ดนตรี': [],
        'ศิลปะ': [],
        'กีฬา/ฟุตบอล': [],
        'ภาษา': [],
        'คอมพิวเตอร์/กราฟิก/เขียนโค้ด': [],
    }
    leader_students = []

    for st in students:
        ans = prof_map[st.id].get_answers_dict()
        short_lbl = f'{st.class_number or "-"}.{st.first_name or st.student_id}'

        # 1. BMI & สุขภาพ
        h_val = _extract_float(ans.get('height_cm'), min_val=80.0, max_val=240.0)
        w_val = _extract_float(ans.get('weight_kg'), min_val=20.0, max_val=240.0)
        if (h_val is None or w_val is None) and ans.get('height_weight') and '/' in str(ans.get('height_weight')):
            parts = str(ans.get('height_weight')).split('/', 1)
            if h_val is None:
                h_val = _extract_float(parts[0], min_val=80.0, max_val=240.0)
            if w_val is None:
                w_val = _extract_float(parts[1], min_val=20.0, max_val=240.0)
        if h_val and w_val and h_val > 0:
            bmi = w_val / ((h_val / 100.0) ** 2)
            bmi_values.append(bmi)
            if bmi < 18.5:
                grp_b = 'น้ำหนักน้อย (< 18.5)'
            elif bmi < 23.0:
                grp_b = 'สมส่วน (18.5 - 22.9)'
            elif bmi < 25.0:
                grp_b = 'ท้วม / น้ำหนักเกิน (23.0 - 24.9)'
            else:
                grp_b = 'เกณฑ์อ้วน (>= 25.0)'
            bmi_groups[grp_b] += 1
            bmi_names.setdefault(grp_b, []).append(f'{short_lbl} ({bmi:.1f})')

        cd = str(ans.get('chronic_disease') or '').strip()
        if cd and cd not in ('-', 'ไม่มี', 'ไม่มีโรคประจำตัว'):
            health_alerts.append(f'{short_lbl}: {cd[:40]}')
        fa = str(ans.get('food_allergy') or '').strip()
        if fa and fa not in ('-', 'ไม่มี', 'ไม่แพ้'):
            allergy_alerts.append(f'{short_lbl}: {fa[:40]}')

        # 2. วิชาการ & เด็กใหม่
        g_val = _extract_float(ans.get('m_ton_gpax'), min_val=0.0, max_val=4.0)
        if g_val is not None:
            if g_val >= 3.50:
                gpax_high.append(f'{short_lbl} ({g_val:.2f})')
            elif g_val < 3.00:
                gpax_support.append(f'{short_lbl} ({g_val:.2f})')
        sp = str(ans.get('study_plan') or '').strip()
        if sp:
            study_plan_cnt[sp] += 1
        if str(ans.get('m3_room') or '').strip() == 'เด็กใหม่' or (
            str(ans.get('prev_school') or '').strip() not in ('', '-')
        ):
            new_students.append(short_lbl)

        # 3. ทุนการศึกษา, ครอบครัว & รด.
        sch = str(ans.get('scholarship_request') or '').strip()
        if sch and sch not in ('-', 'ไม่มี', 'ไม่ต้องการ'):
            scholarship_alerts.append(f'{short_lbl}: {sch[:45]}')
        liv = str(ans.get('living_with') or '').strip()
        pst = str(ans.get('parents_status') or '').strip()
        if (liv and liv not in ('บิดา มารดา',)) or (pst and pst not in ('ปกติ',)):
            note_f = '/'.join(x for x in (liv, pst) if x)
            family_care_alerts.append(f'{short_lbl} ({note_f})')
        if str(ans.get('rd_military') or '').strip() == 'เรียน':
            rotc_students.append(short_lbl)

        # 4. ความสามารถพิเศษ & ผู้นำห้อง
        def _has_talent(val):
            t = str(val or '').strip()
            return bool(t and t not in ('-', 'ไม่มี', 'ไม่ถนัด'))

        if _has_talent(ans.get('talent_music')):
            talent_pools['ดนตรี'].append(short_lbl)
        if _has_talent(ans.get('talent_art')):
            talent_pools['ศิลปะ'].append(short_lbl)
        if _has_talent(ans.get('talent_sport')) or str(ans.get('want_football') or '').strip() == 'อยากลงเล่น':
            talent_pools['กีฬา/ฟุตบอล'].append(short_lbl)
        if _has_talent(ans.get('talent_language')):
            talent_pools['ภาษา'].append(short_lbl)
        if any(_has_talent(ans.get(k)) for k in ('skill_photo_edit', 'skill_video_edit', 'skill_programming')):
            talent_pools['คอมพิวเตอร์/กราฟิก/เขียนโค้ด'].append(short_lbl)

        pos_list = _parse_multi_values(ans.get('class_positions'))
        if any(p in ('หัวหน้าห้อง', 'รองหัวหน้าห้อง', 'เหรัญญิกห้อง', 'หัวหน้ากลุ่มวิชาการ') for p in pos_list):
            leader_students.append(short_lbl)

    bmi_avg_fmt = f'{(sum(bmi_values) / len(bmi_values)):.2f}' if bmi_values else '-'
    gpax_med_fmt = f'{statistics.median(gpax_vals):.2f}' if gpax_vals else '-'
    gpax_sd_fmt = f'{statistics.pstdev(gpax_vals):.2f}' if len(gpax_vals) >= 2 else '0.00'
    top_plans = ', '.join(f'{k} ({v} คน)' for k, v in study_plan_cnt.most_common(3)) or '-'

    recs = []
    if health_alerts or allergy_alerts:
        recs.append(f'ควรบันทึกข้อมูลผู้มีโรคประจำตัว ({len(health_alerts)} คน) และผู้แพ้อาหาร ({len(allergy_alerts)} คน) ไว้ในบัญชีรายชื่อเฝ้าระวังประจำห้องและค่ายกิจกรรม')
    if scholarship_alerts or family_care_alerts:
        recs.append(f'จัดลำดับนัดเยี่ยมบ้าน/สัมภาษณ์สวัสดิการก่อนสำหรับผู้แจ้งขอทุน ({len(scholarship_alerts)} คน) และผู้มีบริบทครอบครัวควรดูแลเป็นพิเศษ ({len(family_care_alerts)} คน)')
    if rotc_students:
        recs.append(f'มีนักเรียนเรียน รด. {len(rotc_students)} คน ควรกำหนดวันเรียน รด. เป็นวันหยุดเวรหรือกระจายไม่ให้ซ้ำกลุ่มเดียวกัน')
    if gpax_support:
        recs.append(f'จัดกิจกรรมเพื่อนช่วยเพื่อน/ติวเสริมให้กลุ่มพื้นฐาน GPAX < 3.00 ({len(gpax_support)} คน) โดยจับคู่กับกลุ่มเรียนเด่น GPAX >= 3.50 ({len(gpax_high)} คน)')
    if new_students:
        recs.append(f'ติดตามการปรับตัวของนักเรียนเข้าใหม่ ({len(new_students)} คน) ในช่วงเดือนแรกของภาคเรียน')
    if not recs:
        recs.append('ภาพรวมข้อมูลห้องสมดุลและครบถ้วนดี ควรติดตามอัปเดตข้อมูลนักเรียนที่ยังกรอกไม่ครบให้เรียบร้อย')

    insights_lines = [
        f'บทวิเคราะห์และแปลผลข้อมูลส่วนตัว ห้อง {room_label} ปีการศึกษา {cur_yr}',
        f'1) สุขภาพ & BMI: ค่า BMI เฉลี่ย {bmi_avg_fmt} ({len(bmi_values)} คน) | โรคประจำตัว {len(health_alerts)} คน | แพ้อาหาร {len(allergy_alerts)} คน',
        f'2) วิชาการ: GPAX เฉลี่ย {gpax_stats["avg_fmt"]} (มัธยฐาน {gpax_med_fmt}, SD {gpax_sd_fmt}) | เรียนเด่น>=3.50: {len(gpax_high)} คน | เสริมพื้นฐาน<3.00: {len(gpax_support)} คน | แผนยอดนิยม: {top_plans}',
        f'3) สวัสดิการ & รด.: ขอทุน {len(scholarship_alerts)} คน | ดูแลครอบครัวพิเศษ {len(family_care_alerts)} คน | เรียน รด. {len(rotc_students)} คน | เด็กใหม่ {len(new_students)} คน',
        '4) ข้อเสนอแนะเชิงปฏิบัติ: ' + ' / '.join(recs),
    ]

    return {
        'bmi_count': len(bmi_values),
        'bmi_avg_fmt': bmi_avg_fmt,
        'bmi_summary': [{'label': k, 'count': bmi_groups[k]} for k in ('น้ำหนักน้อย (< 18.5)', 'สมส่วน (18.5 - 22.9)', 'ท้วม / น้ำหนักเกิน (23.0 - 24.9)', 'เกณฑ์อ้วน (>= 25.0)') if bmi_groups.get(k)],
        'health_alerts': health_alerts,
        'allergy_alerts': allergy_alerts,
        'gpax_median_fmt': gpax_med_fmt,
        'gpax_sd_fmt': gpax_sd_fmt,
        'gpax_high': gpax_high,
        'gpax_support': gpax_support,
        'top_plans_text': top_plans,
        'new_students': new_students,
        'scholarship_alerts': scholarship_alerts,
        'family_care_alerts': family_care_alerts,
        'rotc_students': rotc_students,
        'talent_pools': [{'name': k, 'count': len(v), 'preview': ', '.join(v[:6])} for k, v in talent_pools.items() if v],
        'leader_students': leader_students,
        'recommendations': recs,
        'copy_text': '\n'.join(insights_lines),
    }


def build_homeroom_profile_analytics(hr_cls, hr_code, cur_yr, students, active_fields, required_fields, prof_map):
    """สร้างชุดข้อมูลสถิติและกราฟ (วงกลม/โดนัท/เส้น/แท่ง) จากการกรอกข้อมูลส่วนตัวของนักเรียนในห้อง"""
    room_label = hr_cls.name if hr_cls else (hr_code or '-')
    total_students = len(students)

    completed_students = []
    incomplete_students = []
    gpax_vals = []
    height_vals = []
    weight_vals = []

    stu_labels = []
    stu_gpax_series = []
    stu_height_series = []
    stu_weight_series = []

    gpax_buckets = Counter()
    gpax_bucket_names = {}
    gpax_bucket_order = ['3.80 - 4.00', '3.50 - 3.79', '3.00 - 3.49', '2.50 - 2.99', 'ต่ำกว่า 2.50']

    birth_month_cnt = Counter()
    birth_month_names = {}

    for st in students:
        prof = prof_map[st.id]
        ans = prof.get_answers_dict()
        is_done = prof.is_completed(required_fields)
        short_lbl = f'{st.class_number or "-"}.{st.first_name or st.student_id}'
        if is_done:
            completed_students.append(short_lbl)
        else:
            incomplete_students.append(short_lbl)

        stu_labels.append(short_lbl)

        g_val = _extract_float(ans.get('m_ton_gpax'), min_val=0.0, max_val=4.0)
        stu_gpax_series.append(round(g_val, 2) if g_val is not None else None)
        if g_val is not None:
            gpax_vals.append(g_val)
            if g_val >= 3.80:
                b_lbl = '3.80 - 4.00'
            elif g_val >= 3.50:
                b_lbl = '3.50 - 3.79'
            elif g_val >= 3.00:
                b_lbl = '3.00 - 3.49'
            elif g_val >= 2.50:
                b_lbl = '2.50 - 2.99'
            else:
                b_lbl = 'ต่ำกว่า 2.50'
            gpax_buckets[b_lbl] += 1
            gpax_bucket_names.setdefault(b_lbl, []).append(f'{short_lbl} ({g_val:.2f})')

        h_val = _extract_float(ans.get('height_cm'), min_val=80.0, max_val=240.0)
        w_val = _extract_float(ans.get('weight_kg'), min_val=20.0, max_val=240.0)
        if (h_val is None or w_val is None) and ans.get('height_weight') and '/' in str(ans.get('height_weight')):
            parts = str(ans.get('height_weight')).split('/', 1)
            if h_val is None:
                h_val = _extract_float(parts[0], min_val=80.0, max_val=240.0)
            if w_val is None:
                w_val = _extract_float(parts[1], min_val=20.0, max_val=240.0)

        stu_height_series.append(round(h_val, 1) if h_val is not None else None)
        stu_weight_series.append(round(w_val, 1) if w_val is not None else None)
        if h_val is not None:
            height_vals.append(h_val)
        if w_val is not None:
            weight_vals.append(w_val)

        b_mo = _extract_birth_month(ans.get('birth_date'))
        if b_mo:
            m_lbl = THAI_SHORT_MONTHS[b_mo]
            birth_month_cnt[m_lbl] += 1
            birth_month_names.setdefault(m_lbl, []).append(short_lbl)

    gpax_stats = _calc_numeric_stats(gpax_vals)
    height_stats = _calc_numeric_stats(height_vals)
    weight_stats = _calc_numeric_stats(weight_vals)
    completed_count = len(completed_students)
    incomplete_count = len(incomplete_students)
    completion_pct = round((completed_count / total_students) * 100.0, 1) if total_students else 0.0

    chart_cards = []

    # 1. กราฟวงกลม: สถานะความครบถ้วนการกรอกข้อมูลส่วนตัว
    comp_cnt = Counter({'กรอกข้อมูลครบถ้วน': completed_count, 'ยังกรอกไม่ครบ': incomplete_count})
    comp_names = {'กรอกข้อมูลครบถ้วน': completed_students, 'ยังกรอกไม่ครบ': incomplete_students}
    chart_cards.append(
        _make_freq_card(
            card_id='completion_status',
            title='1. สถานะการกรอกรายละเอียดส่วนตัว',
            subtitle=f'ครบ {completed_count}/{total_students} คน ({completion_pct:.1f}%)',
            category='overview',
            default_type='pie',
            counter_map=comp_cnt,
            students_by_label=comp_names,
            total_students=total_students,
            ordered_labels=['กรอกข้อมูลครบถ้วน', 'ยังกรอกไม่ครบ'],
        )
    )

    # 2. กราฟเส้น: การกระจายเกรดเฉลี่ย ม.ต้น (GPAX)
    chart_cards.append(
        _make_freq_card(
            card_id='gpax_distribution',
            title='2. การกระจายเกรดเฉลี่ย ม.ต้น (GPAX)',
            subtitle=f'กรอกแล้ว {gpax_stats["count"]} คน · เฉลี่ย {gpax_stats["avg_fmt"]} (ต่ำสุด {gpax_stats["min_fmt"]} / สูงสุด {gpax_stats["max_fmt"]})',
            category='numeric',
            default_type='line',
            counter_map=gpax_buckets,
            students_by_label=gpax_bucket_names,
            total_students=total_students,
            ordered_labels=gpax_bucket_order,
        )
    )

    # 3. กราฟเส้นรายเลขที่: เกรดเฉลี่ย ม.ต้น (เทียบเส้นค่าเฉลี่ยห้อง)
    if gpax_vals:
        avg_line = [gpax_stats['avg'] for _ in stu_labels]
        gpax_line_rows = [
            {'label': lbl, 'count': val if val is not None else '-', 'pct': '', 'students_preview': ''}
            for lbl, val in zip(stu_labels, stu_gpax_series)
            if val is not None
        ]
        gpax_copy = [f'เกรดเฉลี่ย ม.ต้น ห้อง {room_label} (เฉลี่ย {gpax_stats["avg_fmt"]}, จำนวน {gpax_stats["count"]} คน):']
        gpax_tsv = ['เลขที่/ชื่อ\tเกรดเฉลี่ย ม.ต้น']
        for lbl, val in zip(stu_labels, stu_gpax_series):
            if val is not None:
                gpax_copy.append(f'- {lbl}: {val:.2f}')
                gpax_tsv.append(f'{lbl}\t{val:.2f}')
        chart_cards.append({
            'id': 'gpax_by_student_line',
            'title': '3. กราฟเส้นแนวโน้มเกรดเฉลี่ย ม.ต้น รายเลขที่',
            'subtitle': f'ค่าเฉลี่ยห้อง {gpax_stats["avg_fmt"]} · สูงสุด {gpax_stats["max_fmt"]} · ต่ำสุด {gpax_stats["min_fmt"]}',
            'category': 'numeric',
            'default_type': 'line',
            'wide': True,
            'labels': stu_labels,
            'datasets': [
                {
                    'label': 'เกรดเฉลี่ย ม.ต้น',
                    'data': stu_gpax_series,
                    'borderColor': '#2563eb',
                    'backgroundColor': 'rgba(37, 99, 235, 0.14)',
                    'borderWidth': 2.5,
                    'tension': 0.25,
                    'fill': True,
                    'spanGaps': True,
                },
                {
                    'label': f'ค่าเฉลี่ยห้อง ({gpax_stats["avg_fmt"]})',
                    'data': avg_line,
                    'borderColor': '#dc2626',
                    'backgroundColor': 'transparent',
                    'borderWidth': 1.8,
                    'borderDash': [6, 4],
                    'pointRadius': 0,
                    'fill': False,
                },
            ],
            'total_responses': gpax_stats['count'],
            'rows': gpax_line_rows,
            'copy_text': '\n'.join(gpax_copy),
            'copy_tsv': '\n'.join(gpax_tsv),
        })

    # 4. กราฟเส้นรายเลขที่: ส่วนสูง (ซม.) และน้ำหนัก (กก.)
    if height_vals or weight_vals:
        hw_rows = [
            {
                'label': lbl,
                'count': f'{h if h is not None else "-"} ซม. / {w if w is not None else "-"} กก.',
                'pct': '',
                'students_preview': '',
            }
            for lbl, h, w in zip(stu_labels, stu_height_series, stu_weight_series)
            if h is not None or w is not None
        ]
        hw_copy = [
            f'ส่วนสูงและน้ำหนัก ห้อง {room_label} (ส่วนสูงเฉลี่ย {height_stats["avg_fmt"]} ซม., น้ำหนักเฉลี่ย {weight_stats["avg_fmt"]} กก.):'
        ]
        hw_tsv = ['เลขที่/ชื่อ\tส่วนสูง (ซม.)\tน้ำหนัก (กก.)']
        for lbl, h, w in zip(stu_labels, stu_height_series, stu_weight_series):
            if h is not None or w is not None:
                hw_copy.append(f'- {lbl}: สูง {h or "-"} ซม. / หนัก {w or "-"} กก.')
                hw_tsv.append(f'{lbl}\t{h or ""}\t{w or ""}')
        chart_cards.append({
            'id': 'height_weight_line',
            'title': '4. กราฟเส้นส่วนสูง (ซม.) และน้ำหนัก (กก.) รายเลขที่',
            'subtitle': f'ส่วนสูงเฉลี่ย {height_stats["avg_fmt"]} ซม. · น้ำหนักเฉลี่ย {weight_stats["avg_fmt"]} กก.',
            'category': 'numeric',
            'default_type': 'line',
            'wide': True,
            'dual_axis': True,
            'labels': stu_labels,
            'datasets': [
                {
                    'label': 'ส่วนสูง (ซม.)',
                    'data': stu_height_series,
                    'borderColor': '#16a34a',
                    'backgroundColor': 'rgba(22, 163, 74, 0.12)',
                    'borderWidth': 2.2,
                    'tension': 0.25,
                    'yAxisID': 'y',
                    'spanGaps': True,
                },
                {
                    'label': 'น้ำหนัก (กก.)',
                    'data': stu_weight_series,
                    'borderColor': '#f59e0b',
                    'backgroundColor': 'rgba(245, 158, 11, 0.12)',
                    'borderWidth': 2.2,
                    'tension': 0.25,
                    'yAxisID': 'y1',
                    'spanGaps': True,
                },
            ],
            'total_responses': max(height_stats['count'], weight_stats['count']),
            'rows': hw_rows,
            'copy_text': '\n'.join(hw_copy),
            'copy_tsv': '\n'.join(hw_tsv),
        })

    # 5. กราฟเส้น: เดือนเกิดของสมาชิก (ม.ค. - ธ.ค.)
    chart_cards.append(
        _make_freq_card(
            card_id='birth_month_line',
            title='5. จำนวนสมาชิกตามเดือนเกิด (ม.ค. - ธ.ค.)',
            subtitle=f'ข้อมูลวันเกิด {sum(birth_month_cnt.values())} คน',
            category='overview',
            default_type='line',
            counter_map=birth_month_cnt,
            students_by_label=birth_month_names,
            total_students=total_students,
            ordered_labels=THAI_SHORT_MONTHS[1:],
        )
    )

    # 6. ทุกหัวข้อแบบ Select / Checkbox ที่เปิดใช้งาน
    preferred_pie = {'study_plan', 'religion', 'parents_status'}
    preferred_doughnut = {'rd_military', 'want_football', 'living_with'}
    card_idx = len(chart_cards) + 1
    for pf in active_fields:
        if pf.field_type not in ('select', 'checkbox'):
            continue
        cnt_map = Counter()
        names_map = {}
        responded = 0
        for st in students:
            ans = prof_map[st.id].get_answers_dict()
            raw_val = ans.get(pf.field_key, '')
            short_lbl = f'{st.class_number or "-"}.{st.first_name or st.student_id}'
            if pf.field_type == 'checkbox':
                vals = _parse_multi_values(raw_val)
                if vals:
                    responded += 1
                    for v in vals:
                        cnt_map[v] += 1
                        names_map.setdefault(v, []).append(short_lbl)
                else:
                    cnt_map['ยังไม่ระบุ'] += 1
                    names_map.setdefault('ยังไม่ระบุ', []).append(short_lbl)
            else:
                v_str = str(raw_val or '').strip()
                if v_str:
                    responded += 1
                    cnt_map[v_str] += 1
                    names_map.setdefault(v_str, []).append(short_lbl)
                else:
                    cnt_map['ยังไม่ระบุ'] += 1
                    names_map.setdefault('ยังไม่ระบุ', []).append(short_lbl)

        if pf.field_key in preferred_pie:
            def_type = 'pie'
        elif pf.field_key in preferred_doughnut:
            def_type = 'doughnut'
        elif pf.field_type == 'select' and len(pf.get_options_list()) <= 6:
            def_type = 'pie'
        else:
            def_type = 'bar'

        opts_order = pf.get_options_list()
        if 'ยังไม่ระบุ' in cnt_map:
            opts_order = opts_order + ['ยังไม่ระบุ']

        chart_cards.append(
            _make_freq_card(
                card_id=f'field_{pf.field_key}',
                title=f'{card_idx}. {pf.label}',
                subtitle=f'ตอบแล้ว {responded}/{total_students} คน ({pf.section_name or "ข้อมูลทั่วไป"})',
                category=_infer_field_category(pf.field_key, pf.section_name),
                default_type=def_type,
                counter_map=cnt_map,
                students_by_label=names_map,
                total_students=total_students,
                ordered_labels=opts_order,
            )
        )
        card_idx += 1

    # 7. ฟิลด์ข้อความสำคัญด้านสุขภาพ ทุนการศึกษา จังหวัด และคณะเป้าหมาย
    binary_text_defs = [
        ('chronic_disease', 'โรคประจำตัว', 'overview', 'มีโรคประจำตัว (ระบุ)', 'ไม่มีโรคประจำตัว (-)'),
        ('food_allergy', 'การแพ้อาหาร', 'overview', 'มีประวัติแพ้อาหาร (ระบุ)', 'ไม่แพ้อาหาร (-)'),
        ('scholarship_request', 'ความต้องการขอทุนการศึกษา', 'family', 'ต้องการขอทุน (ระบุเหตุผล)', 'ไม่ต้องการขอทุน (-)'),
    ]
    for fk, lbl_title, cat_key, yes_lbl, no_lbl in binary_text_defs:
        cnt_map = Counter()
        names_map = {}
        for st in students:
            ans = prof_map[st.id].get_answers_dict()
            v = str(ans.get(fk) or '').strip()
            short_lbl = f'{st.class_number or "-"}.{st.first_name or st.student_id}'
            if not v:
                cnt_map['ยังไม่กรอก'] += 1
                names_map.setdefault('ยังไม่กรอก', []).append(short_lbl)
            elif v in ('-', 'ไม่มี', 'ไม่ต้องการ', 'ไม่แพ้'):
                cnt_map[no_lbl] += 1
                names_map.setdefault(no_lbl, []).append(short_lbl)
            else:
                cnt_map[yes_lbl] += 1
                names_map.setdefault(yes_lbl, []).append(f'{short_lbl}: {v[:40]}')
        chart_cards.append(
            _make_freq_card(
                card_id=f'special_{fk}',
                title=f'{card_idx}. สรุป{lbl_title}',
                subtitle=f'พบผู้ระบุ "{yes_lbl}" จำนวน {cnt_map.get(yes_lbl, 0)} คน',
                category=cat_key,
                default_type='doughnut',
                counter_map=cnt_map,
                students_by_label=names_map,
                total_students=total_students,
                ordered_labels=[yes_lbl, no_lbl, 'ยังไม่กรอก'],
            )
        )
        card_idx += 1

    text_top_defs = [
        ('target_faculty', 'คณะเป้าหมายที่ต้องการศึกษาต่อ', 'academic'),
        ('hometown_province', 'จังหวัดบ้านเกิด', 'overview'),
    ]
    for fk, lbl_title, cat_key in text_top_defs:
        raw_cnt = Counter()
        raw_names = {}
        for st in students:
            ans = prof_map[st.id].get_answers_dict()
            v = str(ans.get(fk) or '').strip()
            if not v or v == '-':
                continue
            short_lbl = f'{st.class_number or "-"}.{st.first_name or st.student_id}'
            raw_cnt[v] += 1
            raw_names.setdefault(v, []).append(short_lbl)
        if raw_cnt:
            top10 = raw_cnt.most_common(10)
            top_map = Counter(dict(top10))
            top_names = {k: raw_names[k] for k, _ in top10}
            others_cnt = sum(c for k, c in raw_cnt.items() if k not in top_map)
            if others_cnt:
                top_map['อื่นๆ'] = others_cnt
                top_names['อื่นๆ'] = []
                for k in raw_cnt:
                    if k not in dict(top10):
                        top_names['อื่นๆ'].extend(raw_names[k])
            chart_cards.append(
                _make_freq_card(
                    card_id=f'top_{fk}',
                    title=f'{card_idx}. {lbl_title}',
                    subtitle=f'ระบุข้อมูลแล้ว {sum(raw_cnt.values())} คน',
                    category=cat_key,
                    default_type='bar',
                    counter_map=top_map,
                    students_by_label=top_names,
                    total_students=total_students,
                )
            )
            card_idx += 1

    # รวมข้อความสรุปทั้งหมดสำหรับ Copy
    insights = _build_profile_insights(room_label, cur_yr, students, prof_map, gpax_vals, gpax_stats)
    combined_lines = [
        f'สรุปผลการกรอกข้อมูลส่วนตัว ห้อง {room_label} ปีการศึกษา {cur_yr}',
        f'สมาชิกทั้งหมด {total_students} คน · กรอกครบ {completed_count} คน ({completion_pct:.1f}%) · ยังไม่ครบ {incomplete_count} คน',
        f'เกรดเฉลี่ย ม.ต้น (GPAX): เฉลี่ย {gpax_stats["avg_fmt"]} (มัธยฐาน {insights["gpax_median_fmt"]}, SD {insights["gpax_sd_fmt"]}, ต่ำสุด {gpax_stats["min_fmt"]} / สูงสุด {gpax_stats["max_fmt"]})',
        f'ส่วนสูงเฉลี่ย: {height_stats["avg_fmt"]} ซม. · น้ำหนักเฉลี่ย: {weight_stats["avg_fmt"]} กก. · BMI เฉลี่ย: {insights["bmi_avg_fmt"]}',
        '-' * 40,
        insights['copy_text'],
        '-' * 40,
    ]
    tsv_all = [
        f'สรุปผลการกรอกข้อมูลส่วนตัว ห้อง {room_label} ปีการศึกษา {cur_yr}',
        f'สมาชิกทั้งหมด\t{total_students}\tกรอกครบ\t{completed_count}\tร้อยละ\t{completion_pct:.1f}%',
        '',
    ]
    for c in chart_cards:
        combined_lines.append(c['copy_text'])
        combined_lines.append('')
        tsv_all.append(c['copy_tsv'])
        tsv_all.append('')

    chart_payload = [
        {
            'id': c['id'],
            'title': c['title'],
            'default_type': c['default_type'],
            'dual_axis': bool(c.get('dual_axis')),
            'labels': c['labels'],
            'datasets': c['datasets'],
        }
        for c in chart_cards
    ]

    return {
        'total_students': total_students,
        'completed_count': completed_count,
        'incomplete_count': incomplete_count,
        'completion_pct': completion_pct,
        'gpax_stats': gpax_stats,
        'height_stats': height_stats,
        'weight_stats': weight_stats,
        'insights': insights,
        'chart_cards': chart_cards,
        'chart_payload_json': json.dumps(chart_payload, ensure_ascii=False),
        'combined_copy_text': '\n'.join(combined_lines).strip(),
        'combined_copy_tsv': '\n'.join(tsv_all).strip(),
    }


def build_profile_summary_excel_bytes(hr_cls, hr_code, cur_yr, analytics):
    """ส่งออกสรุปผลการกรอกข้อมูลส่วนตัวทุกหมวดหมู่เป็นไฟล์ Excel (.xlsx)"""
    wb = Workbook()
    ws = wb.active
    ws.title = 'สรุปข้อมูลส่วนตัว'

    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.page_setup.orientation = ws.ORIENTATION_PORTRAIT
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0

    thin = Side(style='thin', color='334155')
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    f_title = Font(name='TH Sarabun New', size=16, bold=True)
    f_sub = Font(name='TH Sarabun New', size=13, bold=True)
    f_hdr = Font(name='TH Sarabun New', size=12, bold=True)
    f_body = Font(name='TH Sarabun New', size=12)
    fill_hdr = PatternFill(fill_type='solid', start_color='DBEAFE', end_color='DBEAFE')
    fill_col = PatternFill(fill_type='solid', start_color='E2E8F0', end_color='E2E8F0')

    for col_idx, w in enumerate([36, 16, 14, 48], start=1):
        ws.column_dimensions[chr(64 + col_idx)].width = w

    room_label = hr_cls.name if hr_cls else hr_code
    r = 1
    ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=4)
    ws.cell(r, 1, f'สรุปผลการกรอกข้อมูลส่วนตัว ห้อง {room_label} ปีการศึกษา {cur_yr}').font = f_title
    ws.cell(r, 1).alignment = Alignment(horizontal='center', vertical='center')
    r += 1

    ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=4)
    ws.cell(
        r, 1,
        f'นักเรียนทั้งหมด {analytics["total_students"]} คน · กรอกครบ {analytics["completed_count"]} คน ({analytics["completion_pct"]:.1f}%) · '
        f'GPAX เฉลี่ย {analytics["gpax_stats"]["avg_fmt"]} · สูงเฉลี่ย {analytics["height_stats"]["avg_fmt"]} ซม. · หนักเฉลี่ย {analytics["weight_stats"]["avg_fmt"]} กก.',
    ).font = f_sub
    ws.cell(r, 1).alignment = Alignment(horizontal='center', vertical='center')
    r += 2

    ins = analytics.get('insights') or {}
    if ins:
        ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=4)
        ws.cell(r, 1, 'บทวิเคราะห์และแปลผลข้อมูลสำหรับครูที่ปรึกษา').font = f_sub
        for col in range(1, 5):
            ws.cell(r, col).fill = fill_hdr
            ws.cell(r, col).border = border
        r += 1
        ins_rows = [
            ('สุขภาพ & ค่า BMI เฉลี่ย', ins.get('bmi_avg_fmt', '-'), f'โรคประจำตัว {len(ins.get("health_alerts", []))} คน / แพ้อาหาร {len(ins.get("allergy_alerts", []))} คน'),
            ('วิชาการ (GPAX มัธยฐาน / SD)', f'{ins.get("gpax_median_fmt", "-")} / {ins.get("gpax_sd_fmt", "-")}', f'เรียนเด่น >=3.50: {len(ins.get("gpax_high", []))} คน | เสริม <3.00: {len(ins.get("gpax_support", []))} คน'),
            ('สวัสดิการ ครอบครัว & รด.', f'ขอทุน {len(ins.get("scholarship_alerts", []))} / รด. {len(ins.get("rotc_students", []))} คน', f'ดูแลครอบครัวพิเศษ {len(ins.get("family_care_alerts", []))} คน | เด็กใหม่ {len(ins.get("new_students", []))} คน'),
            ('ข้อเสนอแนะเชิงปฏิบัติ', f'{len(ins.get("recommendations", []))} ข้อ', ' | '.join(ins.get('recommendations', []))),
        ]
        for k_lbl, val_txt, det_txt in ins_rows:
            ws.cell(r, 1, k_lbl).font = f_hdr
            ws.cell(r, 2, val_txt).font = f_body
            ws.merge_cells(start_row=r, start_column=3, end_row=r, end_column=4)
            ws.cell(r, 3, det_txt).font = f_body
            for col in range(1, 5):
                ws.cell(r, col).border = border
            r += 1
        r += 1

    for card in analytics['chart_cards']:
        ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=4)
        sec_cell = ws.cell(r, 1, f'{card["title"]} ({card["subtitle"]})')
        sec_cell.font = f_sub
        for col in range(1, 5):
            ws.cell(r, col).fill = fill_hdr
            ws.cell(r, col).border = border
        r += 1

        for col, lbl in enumerate(['รายการ / ตัวเลือก', 'จำนวน / ค่า', 'ร้อยละ (%)', 'รายชื่อนักเรียน (ตัวอย่าง)'], start=1):
            c = ws.cell(r, col, lbl)
            c.font = f_hdr
            c.fill = fill_col
            c.border = border
            c.alignment = Alignment(horizontal='center', vertical='center')
        r += 1

        for row in card['rows']:
            vals = [
                row['label'],
                row['count'],
                f'{row["pct"]:.1f}%' if row['pct'] != '' else '-',
                row.get('students_preview') or '-',
            ]
            for col, v in enumerate(vals, start=1):
                c = ws.cell(r, col, v)
                c.font = f_body
                c.border = border
                if col in (2, 3):
                    c.alignment = Alignment(horizontal='center', vertical='center')
            r += 1
        r += 1

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()
