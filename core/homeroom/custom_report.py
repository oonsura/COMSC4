"""Customizable A4 Student Report Builder (Field Picker, Ordering, Pagination, Preview & Excel Export)."""
import io
import math
from pathlib import Path

from django.db.models import Sum
from openpyxl import Workbook
from openpyxl.drawing.image import Image as XLImage
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.pagebreak import Break
from PIL import Image as PILImage, ImageOps

from core.models import (
    ActivitySubmission,
    HomeroomPersonalityResponse,
    HomeroomStudentProfile,
    LearningActivity,
    ScoreLog,
)


COMMON_REPORT_FIELDS = [
    {'key': 'photo', 'label': 'รูปภาพ', 'width': 13, 'align': 'center', 'is_photo': True},
    {'key': 'class_number', 'label': 'เลขที่', 'width': 8, 'align': 'center', 'is_photo': False},
    {'key': 'student_id', 'label': 'เลขประจำตัว', 'width': 14, 'align': 'center', 'is_photo': False},
    {'key': 'room_name', 'label': 'ห้องเรียน', 'width': 12, 'align': 'center', 'is_photo': False},
    {'key': 'full_name', 'label': 'ชื่อ - นามสกุล', 'width': 26, 'align': 'left', 'is_photo': False},
    {'key': 'first_name', 'label': 'ชื่อ', 'width': 16, 'align': 'left', 'is_photo': False},
    {'key': 'last_name', 'label': 'นามสกุล', 'width': 18, 'align': 'left', 'is_photo': False},
    {'key': 'nickname', 'label': 'ชื่อเล่น', 'width': 12, 'align': 'center', 'is_photo': False},
    {'key': 'national_id', 'label': 'เลขบัตรประจำตัวประชาชน', 'width': 22, 'align': 'center', 'is_photo': False},
    {'key': 'phone', 'label': 'เบอร์โทรนักเรียน', 'width': 16, 'align': 'center', 'is_photo': False},
    {'key': 'email', 'label': 'อีเมล', 'width': 26, 'align': 'left', 'is_photo': False},
    {'key': 'birth_date', 'label': 'วันเกิด', 'width': 15, 'align': 'center', 'is_photo': False},
    {'key': 'father_name', 'label': 'ชื่อบิดา', 'width': 22, 'align': 'left', 'is_photo': False},
    {'key': 'father_phone', 'label': 'เบอร์โทรบิดา', 'width': 16, 'align': 'center', 'is_photo': False},
    {'key': 'mother_name', 'label': 'ชื่อมารดา', 'width': 22, 'align': 'left', 'is_photo': False},
    {'key': 'mother_phone', 'label': 'เบอร์โทรมารดา', 'width': 16, 'align': 'center', 'is_photo': False},
    {'key': 'guardian_name', 'label': 'ชื่อผู้ปกครอง', 'width': 22, 'align': 'left', 'is_photo': False},
    {'key': 'guardian_phone', 'label': 'เบอร์โทรผู้ปกครอง', 'width': 16, 'align': 'center', 'is_photo': False},
    {'key': 'address', 'label': 'ที่อยู่', 'width': 32, 'align': 'left', 'is_photo': False},
    {'key': 'study_plan', 'label': 'แผนการเรียน', 'width': 18, 'align': 'center', 'is_photo': False},
    {'key': 'm_ton_gpax', 'label': 'GPAX ม.ต้น', 'width': 12, 'align': 'center', 'is_photo': False},
    {'key': 'rd_military', 'label': 'เรียน รด.', 'width': 12, 'align': 'center', 'is_photo': False},
    {'key': 'mbti_type', 'label': 'MBTI', 'width': 10, 'align': 'center', 'is_photo': False},
    {'key': 'grit_score', 'label': 'Grit', 'width': 10, 'align': 'center', 'is_photo': False},
    {'key': 'signature_blank', 'label': 'ลงชื่อ', 'width': 18, 'align': 'center', 'is_photo': False},
    {'key': 'note_blank', 'label': 'หมายเหตุ', 'width': 20, 'align': 'left', 'is_photo': False},
]

TEACHER_EXTRA_REPORT_FIELDS = [
    {'key': 'missing_count', 'label': 'จำนวนงานค้าง', 'width': 14, 'align': 'center', 'is_photo': False},
    {'key': 'missing_titles', 'label': 'รายการงานค้างส่ง', 'width': 36, 'align': 'left', 'is_photo': False},
    {'key': 'submitted_count', 'label': 'ส่งงานแล้ว (ชิ้น)', 'width': 16, 'align': 'center', 'is_photo': False},
    {'key': 'total_score', 'label': 'คะแนนรวม', 'width': 13, 'align': 'center', 'is_photo': False},
]


def get_report_field_catalog(mode='homeroom'):
    """คืนรายการฟิลด์ทั้งหมดที่เลือกใช้ใน Report ได้"""
    if mode == 'teacher':
        return list(COMMON_REPORT_FIELDS) + list(TEACHER_EXTRA_REPORT_FIELDS)
    return list(COMMON_REPORT_FIELDS)


def _first_nonempty(ans, *keys):
    for k in keys:
        v = ans.get(k)
        if v is None:
            continue
        if isinstance(v, list):
            joined = ', '.join(str(x).strip() for x in v if str(x).strip())
            if joined:
                return joined
        else:
            s = str(v).strip()
            if s:
                return s
    return ''


def collect_student_report_rows(
    students,
    selected_keys,
    mode='homeroom',
    academic_year=None,
    semester=None,
    work_filter='all',
    activity_id=None,
    sort_by='class_number',
):
    """รวบรวมข้อมูลนักเรียน กรองตามสถานะงานค้าง/ห้อง จัดเรียง และจัดรูปตามลำดับคอลัมน์ที่เลือก"""
    catalog = get_report_field_catalog(mode)
    field_by_key = {f['key']: f for f in catalog}

    clean_keys = []
    for k in (selected_keys or []):
        ks = str(k or '').strip()
        if ks in field_by_key and ks not in clean_keys:
            clean_keys.append(ks)
    if not clean_keys:
        clean_keys = ['class_number', 'student_id', 'full_name']

    columns_meta = [field_by_key[k] for k in clean_keys]
    students_list = list(students)
    student_ids = [st.id for st in students_list]

    prof_map = {}
    if student_ids:
        for p in HomeroomStudentProfile.objects.filter(student_id__in=student_ids):
            prof_map[p.student_id] = p

    pers_map = {}
    if student_ids and academic_year:
        for r in HomeroomPersonalityResponse.objects.filter(
            academic_year=academic_year, student_id__in=student_ids
        ):
            pers_map[r.student_id] = r

    need_work_stats = (
        mode == 'teacher'
        or work_filter != 'all'
        or any(k in clean_keys for k in ('missing_count', 'missing_titles', 'submitted_count', 'total_score'))
    )
    activities_list = []
    subs_by_stu = {}
    score_by_stu = {}

    if need_work_stats and student_ids:
        acts_qs = LearningActivity.objects.filter(is_active=True).order_by('order_no', 'id')
        if academic_year:
            acts_qs = acts_qs.filter(academic_year=academic_year)
        if semester:
            acts_qs = acts_qs.filter(semester=semester)
        activities_list = list(acts_qs)

        if activities_list:
            for s in ActivitySubmission.objects.filter(
                activity__in=activities_list, student_id__in=student_ids
            ).values_list('student_id', 'activity_id'):
                subs_by_stu.setdefault(s[0], set()).add(s[1])

        if 'total_score' in clean_keys:
            sc_qs = ScoreLog.objects.filter(student_id__in=student_ids)
            if academic_year:
                sc_qs = sc_qs.filter(academic_year=academic_year)
            if semester:
                sc_qs = sc_qs.filter(semester=semester)
            for row in sc_qs.values('student_id').annotate(tot=Sum('points')):
                score_by_stu[row['student_id']] = float(row['tot'] or 0.0)

    target_act_id = int(activity_id) if (activity_id and str(activity_id).isdigit()) else None

    rows_raw = []
    for st in students_list:
        prof = prof_map.get(st.id)
        ans = prof.get_answers_dict() if prof else {}
        pers = pers_map.get(st.id)

        # คำนวณสถานะการส่งงาน
        missing_acts = []
        submitted_cnt = 0
        if need_work_stats:
            sub_set = subs_by_stu.get(st.id, set())
            for act in activities_list:
                if not act.applies_to_room(st.room_code):
                    continue
                if act.id in sub_set:
                    submitted_cnt += 1
                else:
                    missing_acts.append(act)

        if work_filter == 'missing_any' and len(missing_acts) == 0:
            continue
        if work_filter == 'submitted_all' and len(missing_acts) > 0:
            continue
        if work_filter == 'missing_activity' and target_act_id:
            if not any(a.id == target_act_id for a in missing_acts):
                continue

        nickname = ((prof.nickname if prof else '') or str(ans.get('nickname') or '')).strip()
        room_disp = st.room_display or st.room_code or '-'
        tot_score = score_by_stu.get(st.id, 0.0)

        photo_url = ''
        photo_path = ''
        if getattr(st, 'profile_photo', None):
            try:
                photo_url = st.profile_photo.url
                photo_path = st.profile_photo.path
            except Exception:
                pass

        val_map = {
            'photo': photo_url or '-',
            'class_number': str(st.class_number) if st.class_number is not None else '-',
            'student_id': (st.student_id or '').strip() or '-',
            'room_name': room_disp,
            'full_name': st.get_full_name(),
            'first_name': st.first_name or '-',
            'last_name': st.last_name or '-',
            'nickname': nickname or '-',
            'national_id': _first_nonempty(ans, 'national_id', 'citizen_id', 'id_card') or '-',
            'phone': _first_nonempty(ans, 'phone', 'student_phone', 'mobile') or '-',
            'email': (st.email or '').strip() or '-',
            'birth_date': _first_nonempty(ans, 'birth_date', 'dob') or '-',
            'father_name': _first_nonempty(ans, 'father_name') or '-',
            'father_phone': _first_nonempty(ans, 'father_phone') or '-',
            'mother_name': _first_nonempty(ans, 'mother_name') or '-',
            'mother_phone': _first_nonempty(ans, 'mother_phone') or '-',
            'guardian_name': _first_nonempty(ans, 'guardian_name', 'parent_name') or '-',
            'guardian_phone': _first_nonempty(ans, 'guardian_phone', 'parent_phone') or '-',
            'address': _first_nonempty(ans, 'address', 'current_address', 'home_address') or '-',
            'study_plan': _first_nonempty(ans, 'study_plan') or '-',
            'm_ton_gpax': _first_nonempty(ans, 'm_ton_gpax') or '-',
            'rd_military': _first_nonempty(ans, 'rd_military') or '-',
            'mbti_type': (pers.mbti_type if pers and pers.mbti_type else '-'),
            'grit_score': (f'{pers.grit_score:.2f}' if pers else '-'),
            'signature_blank': '',
            'note_blank': '',
            'missing_count': str(len(missing_acts)),
            'missing_titles': ', '.join(a.title for a in missing_acts) if missing_acts else '-',
            'submitted_count': str(submitted_cnt),
            'total_score': f'{tot_score:g}',
        }

        cells = [
            {
                'key': col['key'],
                'value': val_map.get(col['key'], '-'),
                'align': col['align'],
                'is_photo': col['is_photo'],
                'photo_url': photo_url if col['is_photo'] else '',
            }
            for col in columns_meta
        ]
        rows_raw.append({
            'student': st,
            'room_code': str(st.room_code or ''),
            'class_number_num': st.class_number if st.class_number is not None else 9999,
            'student_id_str': str(st.student_id or ''),
            'first_name_str': str(st.first_name or ''),
            'missing_num': len(missing_acts),
            'photo_path': photo_path,
            'photo_url': photo_url,
            'val_map': val_map,
            'cells': cells,
        })

    if sort_by == 'student_id':
        rows_raw.sort(key=lambda r: (r['student_id_str'], r['class_number_num']))
    elif sort_by == 'first_name':
        rows_raw.sort(key=lambda r: (r['first_name_str'], r['room_code'], r['class_number_num']))
    elif sort_by == 'missing_desc':
        rows_raw.sort(key=lambda r: (-r['missing_num'], r['room_code'], r['class_number_num']))
    else:
        rows_raw.sort(key=lambda r: (r['room_code'], r['class_number_num'], r['student_id_str']))

    return columns_meta, rows_raw


def paginate_report_rows(rows_data, per_page=20):
    """แบ่งรายชื่อนักเรียนตามจำนวนคนต่อ 1 หน้า A4"""
    try:
        pp = int(per_page)
    except (TypeError, ValueError):
        pp = 20
    pp = max(1, min(60, pp))

    total = len(rows_data)
    if total == 0:
        return [{'page_no': 1, 'total_pages': 1, 'start_no': 1, 'rows': []}]

    total_pages = math.ceil(total / pp)
    pages = []
    for idx in range(total_pages):
        chunk = rows_data[idx * pp:(idx + 1) * pp]
        pages.append({
            'page_no': idx + 1,
            'total_pages': total_pages,
            'start_no': idx * pp + 1,
            'rows': chunk,
        })
    return pages


def build_custom_report_excel_bytes(title, subtitle, columns_meta, pages, orientation='portrait'):
    """สร้างไฟล์ Excel (.xlsx) จัดหน้า A4 แบ่งหน้าตามจำนวนคนต่อหน้า พร้อมแทรกรูปภาพนักเรียน"""
    wb = Workbook()
    ws = wb.active
    ws.title = 'รายงานนักเรียน'

    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.page_setup.orientation = ws.ORIENTATION_LANDSCAPE if orientation == 'landscape' else ws.ORIENTATION_PORTRAIT
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0

    thin = Side(style='thin', color='334155')
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    f_title = Font(name='TH Sarabun New', size=16, bold=True)
    f_sub = Font(name='TH Sarabun New', size=12, bold=True)
    f_hdr = Font(name='TH Sarabun New', size=12, bold=True)
    f_body = Font(name='TH Sarabun New', size=12)
    fill_hdr = PatternFill(fill_type='solid', start_color='DBEAFE', end_color='DBEAFE')

    num_cols = max(1, len(columns_meta))
    has_photo = any(c.get('is_photo') for c in columns_meta)
    for col_idx, col_meta in enumerate(columns_meta, start=1):
        col_letter = get_column_letter(col_idx)
        ws.column_dimensions[col_letter].width = col_meta.get('width', 16)

    keep_buffers = []
    r = 1
    total_pages = len(pages)

    for page_idx, page in enumerate(pages):
        # หัวรายงานของแต่ละหน้า
        ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=num_cols)
        t_cell = ws.cell(r, 1, title or 'รายงานรายชื่อนักเรียน')
        t_cell.font = f_title
        t_cell.alignment = Alignment(horizontal='center', vertical='center')
        r += 1

        ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=num_cols)
        sub_txt = f'{subtitle} (หน้า {page["page_no"]}/{total_pages})' if subtitle else f'หน้า {page["page_no"]}/{total_pages}'
        s_cell = ws.cell(r, 1, sub_txt)
        s_cell.font = f_sub
        s_cell.alignment = Alignment(horizontal='center', vertical='center')
        r += 1

        for col_idx, col_meta in enumerate(columns_meta, start=1):
            hc = ws.cell(r, col_idx, col_meta['label'])
            hc.font = f_hdr
            hc.fill = fill_hdr
            hc.border = border
            hc.alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)
        ws.row_dimensions[r].height = 24
        r += 1

        for row_item in page['rows']:
            row_h = 58 if has_photo else 22
            ws.row_dimensions[r].height = row_h
            for col_idx, cell_data in enumerate(row_item['cells'], start=1):
                col_letter = get_column_letter(col_idx)
                cell = ws.cell(r, col_idx)
                cell.border = border
                cell.font = f_body
                if cell_data['is_photo']:
                    p_path = row_item.get('photo_path') or ''
                    embedded = False
                    if p_path and Path(p_path).is_file():
                        try:
                            with PILImage.open(p_path) as im:
                                im_rgb = ImageOps.exif_transpose(im).convert('RGB')
                                im_rgb.thumbnail((68, 72))
                                buf = io.BytesIO()
                                im_rgb.save(buf, format='JPEG', quality=85)
                                buf.seek(0)
                                keep_buffers.append(buf)
                                xl_img = XLImage(buf)
                                xl_img.width = im_rgb.width
                                xl_img.height = im_rgb.height
                                ws.add_image(xl_img, f'{col_letter}{r}')
                                embedded = True
                        except Exception:
                            embedded = False
                    if not embedded:
                        cell.value = '-'
                        cell.alignment = Alignment(horizontal='center', vertical='center')
                else:
                    cell.value = cell_data['value']
                    horiz = 'center' if cell_data['align'] == 'center' else 'left'
                    cell.alignment = Alignment(horizontal=horiz, vertical='center', wrap_text=True)
            r += 1

        if not page['rows']:
            ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=num_cols)
            ec = ws.cell(r, 1, 'ไม่พบรายชื่อนักเรียนตามเงื่อนไขที่เลือก')
            ec.font = f_body
            ec.alignment = Alignment(horizontal='center', vertical='center')
            r += 1

        # แบ่งหน้า A4 จริงเมื่อขึ้นหน้าใหม่
        if page_idx < total_pages - 1:
            ws.row_breaks.append(Break(id=r - 1))

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()
