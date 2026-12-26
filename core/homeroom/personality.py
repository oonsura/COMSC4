"""44-Question Student Personality (Big 5 + MBTI) & Grit Assessment Engine & Classroom Analytics."""
import io
import json
import statistics
from collections import Counter
from functools import lru_cache
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side


QUESTIONS_JSON_PATH = Path(__file__).resolve().parent / 'personality_questions.json'

BIG5_META = {
    'O': {
        'label': 'Openness (เปิดรับประสบการณ์)',
        'short': 'เปิดรับสิ่งใหม่ (O)',
        'high': 'มีความคิดสร้างสรรค์ ชอบลองวิธีใหม่ สนใจเรียนรู้ทักษะที่หลากหลาย',
        'mid': 'สมดุลระหว่างการลองสิ่งใหม่กับการใช้วิธีที่คุ้นเคย',
        'low': 'ถนัดแนวทางปฏิบัติที่มีขั้นตอนชัดเจน คุ้นเคย และเป็นรูปธรรม',
    },
    'C': {
        'label': 'Conscientiousness (ความรับผิดชอบ/มีวินัย)',
        'short': 'มีวินัย/รอบคอบ (C)',
        'high': 'วางแผนล่วงหน้า ทำงานละเอียด ส่งงานตรงเวลา และรับผิดชอบสูง',
        'mid': 'จัดระบบงานได้ตามสมควร แต่ควรเสริมวินัยช่วงงานเร่งด่วน',
        'low': 'ควรฝึกทำเช็กลิสต์และแบ่งเวลาทำงานย่อยๆ เพื่อลดการผัดวันประกันพรุ่ง',
    },
    'E': {
        'label': 'Extraversion (ความร่าเริง/เข้าสังคม)',
        'short': 'การเข้าสังคม (E)',
        'high': 'ได้พลังจากการพูดคุย ทำงานเป็นทีม กล้าแสดงออกและริเริ่มชวนคุย',
        'mid': 'เข้ากับกลุ่มได้คล่องแคล่วและทำงานคนเดียวได้ดีตามสถานการณ์',
        'low': 'ชอบสมาธิ ความสงบ และการคิดไตร่ตรองด้วยตนเองก่อนสื่อสาร',
    },
    'A': {
        'label': 'Agreeableness (ความเห็นอกเห็นใจ/ร่วมมือ)',
        'short': 'ความร่วมมือ/เห็นใจ (A)',
        'high': 'รับฟังเพื่อน ใส่ใจความรู้สึกผู้อื่น พร้อมช่วยเหลือและสร้างความสามัคคี',
        'mid': 'ร่วมมือกับเพื่อนได้ดีพร้อมกล้าแสดงมุมมองของตนเองอย่างเหมาะสม',
        'low': 'ตรงไปตรงมา ยึดความชัดเจนและความถูกต้องในมุมมองของตนเองเป็นหลัก',
    },
    'N': {
        'label': 'Neuroticism (ความอ่อนไหวต่อความเครียด)',
        'short': 'ความไวต่อความเครียด (N)',
        'high': 'รับรู้แรงกดดันและความกังวลได้ไว ควรได้รับกำลังใจและเทคนิคจัดการความเครียด',
        'mid': 'จัดการความเครียดได้ดีในสถานการณ์ทั่วไป อาจหวั่นไหวบ้างเมื่อกดดันสูง',
        'low': 'อารมณ์มั่นคง ตั้งสติได้ดีเมื่อเผชิญปัญหาหรือการสอบ',
    },
}

MBTI_AXIS_META = {
    'EI': ('E (Extravert)', 'I (Introvert)', 'E', 'I'),
    'SN': ('S (Sensing)', 'N (Intuition)', 'S', 'N'),
    'TF': ('T (Thinking)', 'F (Feeling)', 'T', 'F'),
    'JP': ('J (Judging)', 'P (Perceiving)', 'J', 'P'),
}

MBTI_PROFILES = {
    'INTJ': ('นักวางแผนเชิงกลยุทธ์', 'มองการณ์ไกล คิดเป็นระบบ ชอบวิเคราะห์หาวิธีปรับปรุงให้มีประสิทธิภาพ', 'ตั้งเป้าหมายระยะยาวและจัดเวลาลงมือทำเป็นขั้น'),
    'INTP': ('นักคิดเชิงตรรกะ', 'ชอบตั้งคำถาม ค้นหาเหตุผลลึกซึ้ง และแก้โจทย์ซับซ้อนด้วยตนเอง', 'สรุปไอเดียเป็น Mind Map หรือเขียนบันทึกกันลืมกำหนดส่ง'),
    'ENTJ': ('ผู้นำเชิงบริหาร', 'กล้าตัดสินใจ มุ่งเน้นเป้าหมาย จัดการทีมและวางแผนได้เด็ดขาด', 'เปิดพื้นที่รับฟังมุมมองเพื่อนร่วมกลุ่มเพื่อให้ทีมทำงานราบรื่น'),
    'ENTP': ('นักโต้วาที/นักประดิษฐ์ไอเดีย', 'หัวไว ชอบความท้าทายและทดลองแนวคิดแหวกแนว', 'โฟกัสงานหลักทีละอย่างจนจบก่อนเริ่มโปรเจกต์ใหม่'),
    'INFJ': ('นักแนะนำผู้มองลึก', 'เข้าใจผู้อื่น มีอุดมการณ์ชัดเจน ทำงานด้วยความตั้งใจจริง', 'แบ่งเวลาพักใจเพื่อไม่ให้รับภาระความรู้สึกผู้อื่นมากเกินไป'),
    'INFP': ('นักอุดมคติสร้างสรรค์', 'อ่อนโยน จินตนาการดี ซื่อสัตย์ต่อคุณค่าในใจตนเอง', 'กำหนดเดดไลน์ย่อยช่วยให้ผลงานสร้างสรรค์สำเร็จตามเวลา'),
    'ENFJ': ('ผู้นำแห่งแรงบันดาลใจ', 'สื่อสารเก่ง ใส่ใจเพื่อนร่วมทีม ชอบผลักดันให้ทุกคนเติบโตไปด้วยกัน', 'อย่าลืมจัดสรรเวลาดูแลความเหนื่อยล้าของตนเองด้วย'),
    'ENFP': ('นักสร้างสีสันและแรงบันดาลใจ', 'กระตือรือร้น มีไอเดียใหม่ตลอดเวลา เข้ากับคนรอบข้างง่าย', 'ใช้ตารางเตือนความจำช่วยคุมรายละเอียดและงานต่อเนื่อง'),
    'ISTJ': ('ผู้รับผิดชอบที่พึ่งพาได้', 'ซื่อสัตย์ มีวินัย เชื่อถือข้อเท็จจริงและทำตามแผนอย่างสม่ำเสมอ', 'เปิดโอกาสลองวิธีเรียนรู้ใหม่ๆ ร่วมกับเพื่อนบ้าง'),
    'ISFJ': ('ผู้พิทักษ์ที่อบอุ่น', 'ละเอียดรอบคอบ ใส่ใจคนรอบข้าง ไม่ค่อยพลาดงานที่ได้รับมอบหมาย', 'กล้าปฏิเสธหรือขอความช่วยเหลือเมื่อภาระงานมากเกินไป'),
    'ESTJ': ('นักจัดการภาคปฏิบัติ', 'ตรงไปตรงมา ยึดความถูกต้อง จัดระเบียบกลุ่มและคุมเวลาได้ยอดเยี่ยม', 'สื่อสารด้วยความนุ่มนวลและชื่นชมความพยายามของเพื่อน'),
    'ESFJ': ('ผู้ประสานงานแห่งห้องเรียน', 'เป็นมิตร ช่วยเหลือเพื่อนเต็มที่ ทำให้บรรยากาศในห้องอบอุ่นสามัคคี', 'ตัดสินใจบนพื้นฐานข้อมูลควบคู่กับความสัมพันธ์'),
    'ISTP': ('นักแก้ปัญหาเฉพาะหน้า', 'ใจเย็น เรียนรู้จากการลงมือทำจริง ถนัดงานช่าง เทคโนโลยี หรือปฏิบัติการ', 'วางแผนงานระยะยาวล่วงหน้าเพื่อลดความเร่งรีบช่วงท้าย'),
    'ISFP': ('ศิลปินผู้รักความสงบ', 'อ่อนโยน ยืดหยุ่น ชอบเรียนรู้ผ่านประสบการณ์และลงมือสร้างสรรค์', 'จัดตารางทบทวนบทเรียนสั้นๆ ทุกวันอย่างสม่ำเสมอ'),
    'ESTP': ('นักลงมือทำจอมพลัง', 'คล่องตัว กล้าลองผิดลองถูก เรียนรู้ไวเมื่ออยู่ในสถานการณ์จริง', 'ทบทวนผลลัพธ์และความรอบคอบก่อนส่งงานสำคัญ'),
    'ESFP': ('ผู้สร้างพลังบวกให้ทีม', 'ร่าเริง สดใส ทำงานร่วมกับเพื่อนสนุก ช่วยคลายความตึงเครียดให้ห้อง', 'แบ่งเวลาซ้อม/อ่านหนังสือในมุมสงบช่วงก่อนสอบ'),
}


@lru_cache(maxsize=1)
def load_default_personality_questions():
    """โหลดชุดคำถามมาตรฐานทั้ง 44 ข้อจากไฟล์ JSON"""
    data = json.loads(QUESTIONS_JSON_PATH.read_text(encoding='utf-8'))
    return data


def get_effective_personality_questions(config=None):
    """คืนรายการคำถาม 44 ข้อที่ใช้งานจริง (รองรับการปรับแต่งต่อห้อง)"""
    if config is not None:
        raw_custom = (getattr(config, 'custom_questions_json', '') or '').strip()
        if raw_custom and raw_custom != '[]':
            try:
                parsed = json.loads(raw_custom)
                if isinstance(parsed, list) and len(parsed) == 44:
                    return parsed
            except Exception:
                pass
    return load_default_personality_questions()


def _grit_level_meta(score):
    if score >= 4.0:
        return 'สูงมาก', 'success', 'มีความมุ่งมั่นพากเพียรสูงมาก คงเส้นคงวาและไม่ยอมแพ้ต่ออุปสรรค'
    if score >= 3.4:
        return 'สูง', 'primary', 'มีความอดทนและความพยายามดี สามารถพัฒนาต่อเนื่องได้'
    if score >= 2.6:
        return 'ปานกลาง', 'info', 'มีความพยายามในระดับพอเหมาะ ควรฝึกตั้งเป้าหมายระยะยาวให้ชัดเจนขึ้น'
    return 'ควรพัฒนา', 'warning', 'ควรได้รับการโค้ชเสริมแรงจูงใจ การแบ่งเป้าหมายใหญ่เป็นขั้นย่อย และการติดตามสม่ำเสมอ'


def _big5_level_label(avg):
    if avg >= 3.75:
        return 'สูง', 'high'
    if avg >= 2.75:
        return 'ปานกลาง', 'mid'
    return 'ต่ำ', 'low'


def score_personality_answers(answers_map, questions=None):
    """
    ตรวจให้คะแนนคำตอบทั้ง 44 ข้อ (Scale 1-5, กลับคะแนนข้อที่ isReversed=true ด้วย 6 - raw)
    คืน dict ผลลัพธ์ JSON-serializable ครบ BIG5, MBTI, GRIT
    """
    qs = questions or load_default_personality_questions()
    clean_answers = {}
    scored_by_cat = {'BIG5': {}, 'MBTI': {}, 'GRIT': {}}

    for q in qs:
        qid = int(q['id'])
        raw_val = answers_map.get(qid)
        if raw_val is None:
            raw_val = answers_map.get(str(qid))
        try:
            v = int(raw_val)
        except (TypeError, ValueError):
            raise ValueError(f'กรุณาตอบคำถามข้อที่ {qid} ให้ครบถ้วน (1-5)')
        if v < 1 or v > 5:
            raise ValueError(f'คะแนนคำถามข้อที่ {qid} ต้องอยู่ระหว่าง 1 ถึง 5')
        clean_answers[str(qid)] = v
        eff = (6 - v) if bool(q.get('isReversed')) else v
        scored_by_cat[q['category']].setdefault(q['trait'], []).append(eff)

    # 1. BIG 5
    big5_res = {}
    for trait in ('O', 'C', 'E', 'A', 'N'):
        vals = scored_by_cat['BIG5'].get(trait, [3])
        avg = round(sum(vals) / len(vals), 2)
        pct = round(((avg - 1.0) / 4.0) * 100.0, 1)
        lvl_th, lvl_key = _big5_level_label(avg)
        meta = BIG5_META[trait]
        big5_res[trait] = {
            'trait': trait,
            'label': meta['label'],
            'short': meta['short'],
            'avg': avg,
            'pct': pct,
            'level': lvl_th,
            'description': meta[lvl_key],
        }

    # 2. MBTI
    mbti_axes = {}
    letters = []
    for axis in ('EI', 'SN', 'TF', 'JP'):
        pos_lbl, neg_lbl, pos_c, neg_c = MBTI_AXIS_META[axis]
        vals = scored_by_cat['MBTI'].get(axis, [3])
        avg = round(sum(vals) / len(vals), 2)
        is_pos = (avg >= 3.0)
        chosen = pos_c if is_pos else neg_c
        letters.append(chosen)
        # ความเข้มของแนวโน้ม 50-100% บนฝั่งที่เลือก
        dist = abs(avg - 3.0) / 2.0
        pref_pct = round(50.0 + dist * 50.0, 1)
        mbti_axes[axis] = {
            'axis': axis,
            'avg': avg,
            'letter': chosen,
            'pos_label': pos_lbl,
            'neg_label': neg_lbl,
            'preference_pct': pref_pct,
            'pos_pct': round(((avg - 1.0) / 4.0) * 100.0, 1),
        }

    mbti_type = ''.join(letters)
    prof_name, prof_desc, prof_tip = MBTI_PROFILES.get(
        mbti_type,
        ('บุคลิกภาพผสมผสาน', 'มีความยืดหยุ่นในการปรับตัวตามบริบทการเรียนและการทำงาน', 'สังเกตจุดแข็งของตนเองและพัฒนาต่อเนื่อง'),
    )
    mbti_res = {
        'type': mbti_type,
        'title': prof_name,
        'description': prof_desc,
        'tip': prof_tip,
        'axes': mbti_axes,
    }

    # 3. GRIT
    ci_vals = scored_by_cat['GRIT'].get('CI', [3])
    pe_vals = scored_by_cat['GRIT'].get('PE', [3])
    all_grit = ci_vals + pe_vals
    ci_avg = round(sum(ci_vals) / len(ci_vals), 2)
    pe_avg = round(sum(pe_vals) / len(pe_vals), 2)
    grit_overall = round(sum(all_grit) / len(all_grit), 2)
    grit_pct = round(((grit_overall - 1.0) / 4.0) * 100.0, 1)
    grit_lvl, grit_badge, grit_desc = _grit_level_meta(grit_overall)

    grit_res = {
        'ci': ci_avg,
        'ci_label': 'ความคงเส้นคงวาของความสนใจ (CI)',
        'pe': pe_avg,
        'pe_label': 'ความเพียรพยายามมุ่งมั่น (PE)',
        'overall': grit_overall,
        'pct': grit_pct,
        'level': grit_lvl,
        'badge': grit_badge,
        'description': grit_desc,
    }

    return {
        'answers': clean_answers,
        'big5': big5_res,
        'mbti': mbti_res,
        'grit': grit_res,
    }


def build_personality_summary_context(
    hr_cls, hr_code, cur_yr, students, config, responses_map,
    mbti_filter='', grit_filter='', q=''
):
    """สร้างข้อมูลวิเคราะห์ภาพรวมห้องเรียนสำหรับครูที่ปรึกษา"""
    total_students = len(students)
    completed_resps = [responses_map[st.id] for st in students if st.id in responses_map]
    completed_count = len(completed_resps)
    completion_pct = round((completed_count / total_students * 100.0), 1) if total_students else 0.0

    big5_avgs = {}
    for trait, col_name in (('O', 'big5_o'), ('C', 'big5_c'), ('E', 'big5_e'), ('A', 'big5_a'), ('N', 'big5_n')):
        vals = [float(getattr(r, col_name) or 0.0) for r in completed_resps]
        avg_v = round(statistics.fmean(vals), 2) if vals else 0.0
        big5_avgs[trait] = {
            'trait': trait,
            'label': BIG5_META[trait]['short'],
            'avg': avg_v,
        }

    grit_vals = [float(r.grit_score or 0.0) for r in completed_resps]
    ci_vals = [float(r.grit_ci or 0.0) for r in completed_resps]
    pe_vals = [float(r.grit_pe or 0.0) for r in completed_resps]
    avg_grit = round(statistics.fmean(grit_vals), 2) if grit_vals else 0.0
    avg_ci = round(statistics.fmean(ci_vals), 2) if ci_vals else 0.0
    avg_pe = round(statistics.fmean(pe_vals), 2) if pe_vals else 0.0

    mbti_counter = Counter(r.mbti_type for r in completed_resps if r.mbti_type)
    grit_level_counter = Counter()
    stress_watch = []
    grit_coaching = []
    creative_leaders = []

    all_rows = []
    for st in students:
        resp = responses_map.get(st.id)
        short_lbl = f'{st.class_number or "-"}.{st.first_name or st.student_id}'
        if resp:
            g_lvl, g_badge, _ = _grit_level_meta(resp.grit_score)
            grit_level_counter[g_lvl] += 1
            if resp.big5_n >= 3.75:
                stress_watch.append(f'{short_lbl} (N={resp.big5_n:.2f})')
            if resp.grit_score < 2.6 or resp.big5_c < 2.75:
                grit_coaching.append(f'{short_lbl} (Grit={resp.grit_score:.2f}, C={resp.big5_c:.2f})')
            if resp.big5_o >= 3.75 and resp.big5_e >= 3.75:
                creative_leaders.append(f'{short_lbl} ({resp.mbti_type})')
            res_dict = resp.get_result_dict()
            mbti_title = (res_dict.get('mbti') or {}).get('title', '')
            row = {
                'student': st,
                'has_done': True,
                'response': resp,
                'mbti_type': resp.mbti_type,
                'mbti_title': mbti_title,
                'big5_o': round(resp.big5_o, 2),
                'big5_c': round(resp.big5_c, 2),
                'big5_e': round(resp.big5_e, 2),
                'big5_a': round(resp.big5_a, 2),
                'big5_n': round(resp.big5_n, 2),
                'grit_ci': round(resp.grit_ci, 2),
                'grit_pe': round(resp.grit_pe, 2),
                'grit_score': round(resp.grit_score, 2),
                'grit_level': g_lvl,
                'grit_badge': g_badge,
                'result_json': resp.result_json,
            }
        else:
            row = {
                'student': st,
                'has_done': False,
                'response': None,
                'mbti_type': '-',
                'mbti_title': '',
                'big5_o': None,
                'big5_c': None,
                'big5_e': None,
                'big5_a': None,
                'big5_n': None,
                'grit_ci': None,
                'grit_pe': None,
                'grit_score': None,
                'grit_level': 'ยังไม่ทำ',
                'grit_badge': 'secondary',
                'result_json': '{}',
            }
        all_rows.append(row)

    filtered_rows = []
    ql = (q or '').strip().lower()
    for row in all_rows:
        if mbti_filter and row['mbti_type'] != mbti_filter:
            continue
        if grit_filter == 'pending' and row['has_done']:
            continue
        elif grit_filter and grit_filter != 'pending' and row['grit_level'] != grit_filter:
            continue
        if ql:
            st = row['student']
            if not (
                ql in st.get_full_name().lower()
                or ql in (st.student_id or '').lower()
                or ql in (row['mbti_type'] or '').lower()
            ):
                continue
        filtered_rows.append(row)

    top_mbti = mbti_counter.most_common(1)[0] if mbti_counter else ('-', 0)
    room_label = hr_cls.name if hr_cls else hr_code
    copy_lines = [
        f'สรุปผลการวิเคราะห์บุคลิกภาพและความทรหดอดทน (44 ข้อ) ห้อง {room_label} ปีการศึกษา {cur_yr}',
        f'ตอบแบบประเมินแล้ว {completed_count}/{total_students} คน ({completion_pct:.1f}%)',
        f'ค่าเฉลี่ย Big 5 (เต็ม 5): O={big5_avgs["O"]["avg"]:.2f}, C={big5_avgs["C"]["avg"]:.2f}, E={big5_avgs["E"]["avg"]:.2f}, A={big5_avgs["A"]["avg"]:.2f}, N={big5_avgs["N"]["avg"]:.2f}',
        f'ค่าเฉลี่ยความทรหดอดทน (Grit): {avg_grit:.2f} (ความคงเส้นคงวา CI={avg_ci:.2f}, ความเพียร PE={avg_pe:.2f})',
        f'บุคลิกภาพ MBTI ที่พบมากที่สุด: {top_mbti[0]} ({top_mbti[1]} คน)',
        f'กลุ่มเฝ้าระวังความเครียด/อารมณ์ (N>=3.75): {len(stress_watch)} คน' + (f' -> {", ".join(stress_watch[:6])}' if stress_watch else ''),
        f'กลุ่มควรเสริมวินัยและความทรหด (Grit<2.60 หรือ C<2.75): {len(grit_coaching)} คน' + (f' -> {", ".join(grit_coaching[:6])}' if grit_coaching else ''),
    ]

    mbti_sorted = mbti_counter.most_common()
    grit_order = ['สูงมาก', 'สูง', 'ปานกลาง', 'ควรพัฒนา']

    return {
        'total_students': total_students,
        'completed_count': completed_count,
        'pending_count': total_students - completed_count,
        'completion_pct': completion_pct,
        'big5_avgs': big5_avgs,
        'avg_grit': avg_grit,
        'avg_ci': avg_ci,
        'avg_pe': avg_pe,
        'top_mbti': top_mbti[0],
        'top_mbti_count': top_mbti[1],
        'mbti_counts': mbti_sorted,
        'grit_counts': [(lvl, grit_level_counter.get(lvl, 0)) for lvl in grit_order],
        'stress_watch': stress_watch,
        'grit_coaching': grit_coaching,
        'creative_leaders': creative_leaders,
        'all_rows': all_rows,
        'rows': filtered_rows,
        'copy_text': '\n'.join(copy_lines),
        'big5_radar_labels_json': json.dumps([big5_avgs[t]['label'] for t in ('O', 'C', 'E', 'A', 'N')], ensure_ascii=False),
        'big5_radar_values_json': json.dumps([big5_avgs[t]['avg'] for t in ('O', 'C', 'E', 'A', 'N')]),
        'mbti_chart_labels_json': json.dumps([k for k, _ in mbti_sorted], ensure_ascii=False),
        'mbti_chart_counts_json': json.dumps([v for _, v in mbti_sorted]),
        'grit_chart_labels_json': json.dumps(grit_order, ensure_ascii=False),
        'grit_chart_counts_json': json.dumps([grit_level_counter.get(lvl, 0) for lvl in grit_order]),
    }


def build_personality_excel_bytes(hr_cls, hr_code, cur_yr, summary_ctx):
    """ส่งออกสรุปแบบวิเคราะห์บุคลิกภาพและความทรหดอดทนเป็น Excel (.xlsx)"""
    wb = Workbook()
    ws = wb.active
    ws.title = 'สรุปวิเคราะห์ลักษณะ'

    thin = Side(style='thin', color='334155')
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    f_title = Font(name='TH Sarabun New', size=16, bold=True)
    f_sub = Font(name='TH Sarabun New', size=13, bold=True)
    f_hdr = Font(name='TH Sarabun New', size=12, bold=True)
    f_body = Font(name='TH Sarabun New', size=12)
    fill_hdr = PatternFill(fill_type='solid', start_color='DBEAFE', end_color='DBEAFE')

    widths = [8, 13, 28, 10, 10, 10, 10, 10, 10, 10, 10, 12, 14]
    for col_idx, w in enumerate(widths, start=1):
        col_letter = chr(64 + col_idx)
        ws.column_dimensions[col_letter].width = w

    room_label = hr_cls.name if hr_cls else hr_code
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(widths))
    ws.cell(1, 1, f'สรุปผลการวิเคราะห์บุคลิกภาพและความทรหดอดทน ห้อง {room_label} ปีการศึกษา {cur_yr}').font = f_title
    ws.cell(1, 1).alignment = Alignment(horizontal='center', vertical='center')

    ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=len(widths))
    ws.cell(
        2, 1,
        f'ทำแบบประเมินแล้ว {summary_ctx["completed_count"]}/{summary_ctx["total_students"]} คน · '
        f'Grit เฉลี่ย {summary_ctx["avg_grit"]:.2f} · MBTI พบบ่อย {summary_ctx["top_mbti"]}',
    ).font = f_sub
    ws.cell(2, 1).alignment = Alignment(horizontal='center', vertical='center')

    headers = ['เลขที่', 'เลขประจำตัว', 'ชื่อ - นามสกุล', 'MBTI', 'O', 'C', 'E', 'A', 'N', 'CI', 'PE', 'Grit รวม', 'ระดับ Grit']
    r = 4
    for col, lbl in enumerate(headers, start=1):
        c = ws.cell(r, col, lbl)
        c.font = f_hdr
        c.fill = fill_hdr
        c.border = border
        c.alignment = Alignment(horizontal='center', vertical='center')
    r += 1

    for row in summary_ctx['all_rows']:
        st = row['student']
        vals = [
            st.class_number or '-',
            st.student_id or '-',
            st.get_full_name(),
            row['mbti_type'],
            f'{row["big5_o"]:.2f}' if row['big5_o'] is not None else '-',
            f'{row["big5_c"]:.2f}' if row['big5_c'] is not None else '-',
            f'{row["big5_e"]:.2f}' if row['big5_e'] is not None else '-',
            f'{row["big5_a"]:.2f}' if row['big5_a'] is not None else '-',
            f'{row["big5_n"]:.2f}' if row['big5_n'] is not None else '-',
            f'{row["grit_ci"]:.2f}' if row['grit_ci'] is not None else '-',
            f'{row["grit_pe"]:.2f}' if row['grit_pe'] is not None else '-',
            f'{row["grit_score"]:.2f}' if row['grit_score'] is not None else '-',
            row['grit_level'],
        ]
        for col, v in enumerate(vals, start=1):
            c = ws.cell(r, col, v)
            c.font = f_body
            c.border = border
            if col != 3:
                c.alignment = Alignment(horizontal='center', vertical='center')
        r += 1

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()
