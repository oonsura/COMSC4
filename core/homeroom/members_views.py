"""Homeroom members, contacts, print sheets, and custom A4/Excel report views."""
import csv
import io
import json
import math
import re

from django.contrib import messages
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

from ..models import (
    HomeroomAuditLog,
    HomeroomPhotoSubmission,
    HomeroomProfileField,
    HomeroomStudentProfile,
    HomeroomWaitlistEntry,
    User,
)
from .audit import log_homeroom_audit
from .custom_report import (
    build_custom_report_excel_bytes,
    collect_student_report_rows,
    get_report_field_catalog,
    paginate_report_rows,
)
from .photo_review import approve_photo_submission_override, dismiss_photo_submission
from .view_helpers import (
    _format_advisors_line,
    _format_room_short,
    _format_thai_phone,
    _get_homeroom_advisors,
    _get_student_profiles_and_fields,
    _homeroom_student_required,
    _safe_int,
    _teacher_required,
    add_students_to_waitlist,
    get_homeroom_context_base,
)


def _resolve_guardian_contact(ans):
    father_name = str(ans.get('father_name') or '').strip() or '-'
    father_phone = _format_thai_phone(ans.get('father_phone'))
    mother_name = str(ans.get('mother_name') or '').strip() or '-'
    mother_phone = _format_thai_phone(ans.get('mother_phone'))
    g_who = str(ans.get('guardian_who') or '').strip()
    g_other = str(ans.get('guardian_other_info') or '').strip()
    legacy_name = str(ans.get('parent_name') or '').strip()
    legacy_phone = _format_thai_phone(ans.get('parent_phone'))

    if any(k in g_who for k in ('แม่', 'มารดา')) and not any(k in g_who for k in ('พ่อ', 'บิดา')):
        return mother_name, mother_phone, 'คุณแม่'
    if any(k in g_who for k in ('พ่อ', 'บิดา')) and not any(k in g_who for k in ('แม่', 'มารดา')):
        return father_name, father_phone, 'คุณพ่อ'

    if g_other and g_other != '-':
        m = re.search(r'(0\d[\d\-\s]{7,13})', g_other)
        g_phone = _format_thai_phone(m.group(1)) if m else (legacy_phone if legacy_phone != '-' else '-')
        g_name = (g_other[:m.start()] + g_other[m.end():]).strip(' ,-/()') if m else g_other
        g_name = re.sub(r'\s+', ' ', g_name).strip() or (legacy_name or g_who or '-')
        return g_name, g_phone, (g_who or 'ผู้ปกครอง')

    if g_who and g_who != '-':
        return (legacy_name or g_who or '-'), legacy_phone, g_who
    if mother_name != '-' or mother_phone != '-':
        return mother_name, mother_phone, 'คุณแม่'
    if father_name != '-' or father_phone != '-':
        return father_name, father_phone, 'คุณพ่อ'
    if legacy_name or legacy_phone != '-':
        return (legacy_name or '-'), legacy_phone, 'ผู้ปกครอง'
    return '-', '-', '-'


def _build_homeroom_contact_rows(students, prof_map):
    rows = []
    for st in students:
        prof = prof_map[st.id]
        ans = prof.get_answers_dict()
        nickname = (prof.nickname or str(ans.get('nickname') or '')).strip() or '-'
        stu_phone = _format_thai_phone(ans.get('phone'))
        father_name = str(ans.get('father_name') or '').strip() or '-'
        father_phone = _format_thai_phone(ans.get('father_phone'))
        mother_name = str(ans.get('mother_name') or '').strip() or '-'
        mother_phone = _format_thai_phone(ans.get('mother_phone'))
        g_name, g_phone, g_rel = _resolve_guardian_contact(ans)
        rows.append({
            'student': st,
            'class_number': st.class_number,
            'student_id': (st.student_id or '').strip() or '-',
            'full_name': st.get_full_name(),
            'nickname': nickname,
            'phone': stu_phone,
            'father_name': father_name,
            'father_phone': father_phone,
            'mother_name': mother_name,
            'mother_phone': mother_phone,
            'guardian_name': g_name,
            'guardian_phone': g_phone,
            'guardian_relation': g_rel,
        })
    return rows


def _build_contacts_excel_bytes(hr_cls, hr_code, cur_yr, advisors_line, contact_rows):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.worksheet.pagebreak import Break

    wb = Workbook()
    ws = wb.active
    ws.title = 'ข้อมูลการติดต่อ'

    thin_side = Side(style='thin', color='000000')
    cell_border = Border(left=thin_side, right=thin_side, top=thin_side, bottom=thin_side)

    font_title = Font(name='TH Sarabun New', size=18, bold=True, color='000000')
    font_adv = Font(name='TH Sarabun New', size=13, bold=True, color='1E293B')
    font_hdr = Font(name='TH Sarabun New', size=14, bold=True, color='000000')
    font_num = Font(name='TH Sarabun New', size=13, bold=True, color='000000')
    font_text = Font(name='TH Sarabun New', size=13, bold=False, color='000000')
    font_stu_phone = Font(name='TH Sarabun New', size=13, bold=True, color='1E3A8A')
    font_parent_phone = Font(name='TH Sarabun New', size=13, bold=False, color='334155')
    font_guard_phone = Font(name='TH Sarabun New', size=13, bold=True, color='15803D')
    fill_adv = PatternFill(fill_type='solid', start_color='F8FAFC', end_color='F8FAFC')

    align_center = Alignment(horizontal='center', vertical='center')
    align_left = Alignment(horizontal='left', vertical='center', shrink_to_fit=True)

    col_widths = [6, 8.5, 23, 9, 14, 22, 14, 23, 14, 23, 14, 9.5]
    for idx, w in enumerate(col_widths, start=1):
        col_letter = chr(64 + idx)
        ws.column_dimensions[col_letter].width = w

    room_short = _format_room_short(hr_cls, hr_code)
    title_str = f'หมายเลขโทรศัพท์ ครอบครัว {room_short} ปีการศึกษา {cur_yr}'
    adv_clean = (advisors_line or '').strip()
    adv_row_str = f'ครูที่ปรึกษา: {adv_clean}' if adv_clean else 'ครูที่ปรึกษา: -'

    per_page = 20
    num_pages = max(2, math.ceil(len(contact_rows) / per_page)) if contact_rows else 2

    cur_row = 1
    for page_idx in range(num_pages):
        r_title = cur_row
        ws.merge_cells(start_row=r_title, start_column=1, end_row=r_title, end_column=12)
        ws.row_dimensions[r_title].height = 30
        tcell = ws.cell(row=r_title, column=1, value=title_str)
        tcell.font = font_title
        tcell.alignment = align_center
        for c in range(1, 13):
            ws.cell(row=r_title, column=c).border = Border(
                top=thin_side,
                left=thin_side if c == 1 else None,
                right=thin_side if c == 12 else None,
            )

        r_adv = cur_row + 1
        ws.merge_cells(start_row=r_adv, start_column=1, end_row=r_adv, end_column=12)
        ws.row_dimensions[r_adv].height = 24
        acell = ws.cell(row=r_adv, column=1, value=adv_row_str)
        acell.font = font_adv
        acell.alignment = Alignment(horizontal='center', vertical='center', shrink_to_fit=True)
        for c in range(1, 13):
            c_adv = ws.cell(row=r_adv, column=c)
            c_adv.fill = fill_adv
            c_adv.border = Border(
                bottom=thin_side,
                left=thin_side if c == 1 else None,
                right=thin_side if c == 12 else None,
            )

        r_hdr = cur_row + 2
        ws.row_dimensions[r_hdr].height = 24
        ws.cell(row=r_hdr, column=1, value='เลขที่')
        ws.cell(row=r_hdr, column=2, value='เลขปจต.')
        ws.merge_cells(start_row=r_hdr, start_column=3, end_row=r_hdr, end_column=5)
        ws.cell(row=r_hdr, column=3, value='นักเรียน')
        ws.merge_cells(start_row=r_hdr, start_column=6, end_row=r_hdr, end_column=7)
        ws.cell(row=r_hdr, column=6, value='คุณพ่อ')
        ws.merge_cells(start_row=r_hdr, start_column=8, end_row=r_hdr, end_column=9)
        ws.cell(row=r_hdr, column=8, value='คุณแม่')
        ws.merge_cells(start_row=r_hdr, start_column=10, end_row=r_hdr, end_column=12)
        ws.cell(row=r_hdr, column=10, value='ผู้ปกครอง')
        for c in range(1, 13):
            hc = ws.cell(row=r_hdr, column=c)
            hc.font = font_hdr
            hc.alignment = align_center
            hc.border = cell_border

        for slot in range(per_page):
            r_data = cur_row + 3 + slot
            ws.row_dimensions[r_data].height = 22
            data_idx = page_idx * per_page + slot
            item = contact_rows[data_idx] if data_idx < len(contact_rows) else None
            if item:
                vals = [
                    item['class_number'] or (data_idx + 1),
                    str(item['student_id']),
                    item['full_name'],
                    item['nickname'],
                    item['phone'],
                    item['father_name'],
                    item['father_phone'],
                    item['mother_name'],
                    item['mother_phone'],
                    item['guardian_name'],
                    item['guardian_phone'],
                    item['guardian_relation'],
                ]
            else:
                vals = [''] * 12

            for c in range(1, 13):
                dc = ws.cell(row=r_data, column=c, value=vals[c - 1])
                dc.border = cell_border
                if c in (1, 2):
                    dc.font = font_num
                    dc.alignment = align_center
                elif c in (3, 6, 8, 10):
                    dc.font = font_text
                    dc.alignment = align_left
                elif c == 5:
                    dc.font = font_stu_phone
                    dc.alignment = align_center
                elif c in (7, 9):
                    dc.font = font_parent_phone
                    dc.alignment = align_center
                elif c == 11:
                    dc.font = font_guard_phone
                    dc.alignment = align_center
                else:
                    dc.font = font_text
                    dc.alignment = align_center

        last_row = cur_row + 2 + per_page
        if page_idx < num_pages - 1:
            ws.row_breaks.append(Break(id=last_row))
        cur_row = last_row + 1

    ws.page_setup.orientation = ws.ORIENTATION_LANDSCAPE
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.page_margins.left = 0.25
    ws.page_margins.right = 0.25
    ws.page_margins.top = 0.25
    ws.page_margins.bottom = 0.25
    ws.print_options.horizontalCentered = True

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def _build_members_roster_excel_bytes(hr_cls, hr_code, cur_yr, students, prof_map):
    from PIL import Image as PILImage, ImageOps
    from openpyxl import Workbook
    from openpyxl.drawing.image import Image as XLImage
    from openpyxl.drawing.spreadsheet_drawing import AnchorMarker, OneCellAnchor
    from openpyxl.drawing.xdr import XDRPositiveSize2D
    from openpyxl.styles import Alignment, Border, Font, Side
    from openpyxl.utils.units import pixels_to_EMU
    from openpyxl.worksheet.pagebreak import Break

    wb = Workbook()
    ws = wb.active
    ws.title = 'ทำเนียบสมาชิก'

    thin_side = Side(style='thin', color='000000')
    font_title = Font(name='TH Sarabun New', size=20, bold=True, color='000000')
    font_line1 = Font(name='TH Sarabun New', size=11, bold=True, color='000000')
    font_line2 = Font(name='TH Sarabun New', size=10.5, bold=False, color='000000')
    align_center_shrink = Alignment(horizontal='center', vertical='center', shrink_to_fit=True)
    align_title = Alignment(horizontal='center', vertical='center')

    for c in range(1, 9):
        ws.column_dimensions[chr(64 + c)].width = 20.5

    room_short = _format_room_short(hr_cls, hr_code)
    title_str = f'โรงเรียนเทพศิรินทร์ มัธยมศึกษาปีที่ {room_short} ปีการศึกษา {cur_yr}'

    per_page = 40
    num_pages = max(1, math.ceil(len(students) / per_page)) if students else 1
    img_buffers = []
    cur_row = 1

    for page_idx in range(num_pages):
        r_title = cur_row
        ws.merge_cells(start_row=r_title, start_column=1, end_row=r_title, end_column=8)
        ws.row_dimensions[r_title].height = 34
        tcell = ws.cell(row=r_title, column=1, value=title_str)
        tcell.font = font_title
        tcell.alignment = align_title

        base_row = r_title + 1
        for gr in range(5):
            r_photo = base_row + gr * 3
            r_line1 = r_photo + 1
            r_line2 = r_photo + 2
            ws.row_dimensions[r_photo].height = 108
            ws.row_dimensions[r_line1].height = 17
            ws.row_dimensions[r_line2].height = 17

            for c in range(8):
                col_no = c + 1
                ws.cell(row=r_photo, column=col_no).border = Border(top=thin_side, left=thin_side, right=thin_side)
                ws.cell(row=r_line1, column=col_no).border = Border(left=thin_side, right=thin_side)
                ws.cell(row=r_line2, column=col_no).border = Border(left=thin_side, right=thin_side, bottom=thin_side)

                idx = page_idx * per_page + gr * 8 + c
                if idx >= len(students):
                    continue
                st = students[idx]
                prof = prof_map[st.id]
                ans = prof.get_answers_dict()
                nickname = (prof.nickname or str(ans.get('nickname') or '')).strip()
                phone = _format_thai_phone(ans.get('phone'))
                c_no = f'{int(st.class_number):02d}' if st.class_number else f'{idx + 1:02d}'
                sid = (st.student_id or '').strip()

                line1_parts = [c_no]
                if sid:
                    line1_parts.append(sid)
                if phone and phone != '-':
                    line1_parts.append(phone)
                line1_str = ' '.join(line1_parts)
                line2_str = f'{st.get_full_name()} ({nickname})' if nickname else st.get_full_name()

                c1 = ws.cell(row=r_line1, column=col_no, value=line1_str)
                c1.font = font_line1
                c1.alignment = align_center_shrink

                c2 = ws.cell(row=r_line2, column=col_no, value=line2_str)
                c2.font = font_line2
                c2.alignment = align_center_shrink

                if st.profile_photo:
                    try:
                        with st.profile_photo.open('rb') as fobj:
                            pil_img = ImageOps.exif_transpose(PILImage.open(fobj)).convert('RGB')
                            pil_img.thumbnail((108, 132), PILImage.Resampling.LANCZOS)
                            w, h = pil_img.size
                            buf = io.BytesIO()
                            pil_img.save(buf, format='PNG')
                            buf.seek(0)
                            img_buffers.append(buf)
                            xl_img = XLImage(buf)
                            xl_img.width = w
                            xl_img.height = h
                            col_off_px = max(4, (146 - w) // 2)
                            row_off_px = max(4, (142 - h) // 2)
                            marker = AnchorMarker(
                                col=c,
                                colOff=pixels_to_EMU(col_off_px),
                                row=r_photo - 1,
                                rowOff=pixels_to_EMU(row_off_px),
                            )
                            xl_img.anchor = OneCellAnchor(
                                _from=marker,
                                ext=XDRPositiveSize2D(pixels_to_EMU(w), pixels_to_EMU(h)),
                            )
                            ws.add_image(xl_img)
                    except Exception:
                        pass

        last_row = base_row + 14
        if page_idx < num_pages - 1:
            ws.row_breaks.append(Break(id=last_row))
        cur_row = last_row + 1

    ws.page_setup.orientation = ws.ORIENTATION_LANDSCAPE
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 1 if num_pages == 1 else 0
    ws.page_margins.left = 0.25
    ws.page_margins.right = 0.25
    ws.page_margins.top = 0.25
    ws.page_margins.bottom = 0.25
    ws.print_options.horizontalCentered = True

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


@_teacher_required
def homeroom_members_view(request):
    setting, cur_yr, hr_cls, hr_code, students = get_homeroom_context_base()
    if request.method == 'POST' and hr_code:
        act_m = (request.POST.get('action') or '').strip()
        if act_m == 'push_single_waitlist':
            st = get_object_or_404(User, pk=_safe_int(request.POST.get('student_id'), 0), role=User.ROLE_STUDENT)
            reason = (request.POST.get('reason') or 'ครูประจำชั้นส่งเข้าว่าที่จากหน้าสมาชิก').strip()
            add_students_to_waitlist(
                [st],
                reason=reason,
                source_type=HomeroomWaitlistEntry.SOURCE_MANUAL,
                room_code=hr_code,
                academic_year=cur_yr,
                actor=request.user,
            )
            messages.success(request, f'ส่ง "{st.get_full_name()}" เข้าว่าที่แล้ว')
            return redirect('core:homeroom_members')
        elif act_m == 'approve_photo_override':
            sub = get_object_or_404(
                HomeroomPhotoSubmission,
                pk=_safe_int(request.POST.get('submission_id'), 0),
                academic_year=cur_yr,
                room_code=hr_code,
            )
            approve_photo_submission_override(sub, actor=request.user)
            messages.success(request, f'อนุมัติรูปประจำตัวให้ "{sub.student.get_full_name()}" (Override) และปรับขนาด 480x480 แล้ว')
            return redirect('core:homeroom_members')
        elif act_m == 'dismiss_photo_submission':
            sub = get_object_or_404(
                HomeroomPhotoSubmission,
                pk=_safe_int(request.POST.get('submission_id'), 0),
                academic_year=cur_yr,
                room_code=hr_code,
            )
            dismiss_photo_submission(sub, actor=request.user)
            messages.info(request, f'ปิดรายการตรวจสอบรูปของ "{sub.student.get_full_name()}" แล้ว')
            return redirect('core:homeroom_members')
        elif act_m == 'save_member_profile_all':
            st = get_object_or_404(
                User, pk=_safe_int(request.POST.get('student_id'), 0), role=User.ROLE_STUDENT, room_code=hr_code
            )
            first_n = (request.POST.get('first_name') or '').strip()
            last_n = (request.POST.get('last_name') or '').strip()
            email_v = (request.POST.get('email') or '').strip()
            raw_cls_no = (request.POST.get('class_number') or '').strip()
            if first_n:
                st.first_name = first_n[:150]
            if last_n:
                st.last_name = last_n[:150]
            st.email = email_v[:254]
            if raw_cls_no.isdigit():
                st.class_number = int(raw_cls_no)
            st.save(update_fields=['first_name', 'last_name', 'email', 'class_number'])

            prof, _ = HomeroomStudentProfile.objects.get_or_create(student=st)
            ans = prof.get_answers_dict()
            active_fields_all = list(HomeroomProfileField.objects.filter(is_active=True).order_by('order_no', 'id'))
            for f in active_fields_all:
                key_name = f'pf_{f.field_key}'
                if f.field_type == HomeroomProfileField.TYPE_CHECKBOX:
                    ans[f.field_key] = [x.strip() for x in request.POST.getlist(key_name) if str(x).strip()]
                else:
                    ans[f.field_key] = (request.POST.get(key_name) or '').strip()
            nick_v = (request.POST.get('nickname') or ans.get('nickname') or '').strip()
            prof.nickname = nick_v[:80]
            if nick_v:
                ans['nickname'] = nick_v[:80]
            prof.answers_json = json.dumps(ans, ensure_ascii=False)
            prof.save()
            log_homeroom_audit(
                cur_yr, hr_code, HomeroomAuditLog.MODULE_SETTINGS,
                'save_member_profile_all',
                f'ครูแก้ไขข้อมูลส่วนตัวทั้งหมดของ {st.get_full_name()} จากหน้าสมาชิก',
                actor=request.user,
            )
            messages.success(request, f'บันทึกข้อมูลส่วนตัวทั้งหมดของ "{st.get_full_name()}" เรียบร้อยแล้ว')
            return redirect('core:homeroom_members')

    active_fields, required_fields, prof_map = _get_student_profiles_and_fields(students)
    if request.GET.get('export') == 'csv' and hr_code:
        resp = HttpResponse(content_type='text/csv; charset=utf-8-sig')
        resp['Content-Disposition'] = f'attachment; filename="homeroom_members_{hr_code}.csv"'
        resp.write('\ufeff')
        writer = csv.writer(resp)
        writer.writerow(['เลขที่', 'เลขประจำตัว', 'ชื่อ-นามสกุล'] + [f.label for f in active_fields])
        for st in students:
            prof = prof_map[st.id]
            ans = prof.get_answers_dict()
            row_vals = [st.class_number, st.student_id, st.get_full_name()]
            for f in active_fields:
                v = prof.nickname if f.field_key == 'nickname' else ans.get(f.field_key, '')
                row_vals.append(str(v or '-'))
            writer.writerow(row_vals)
        return resp

    if request.GET.get('export') == 'xlsx' and hr_code:
        xlsx_bytes = _build_members_roster_excel_bytes(hr_cls, hr_code, cur_yr, students, prof_map)
        resp = HttpResponse(
            xlsx_bytes,
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        )
        resp['Content-Disposition'] = f'attachment; filename="homeroom_members_{hr_code}_{cur_yr}.xlsx"'
        return resp

    wl_counts = {}
    for entry in HomeroomWaitlistEntry.objects.filter(academic_year=cur_yr, room_code=hr_code):
        d = wl_counts.setdefault(entry.student_id, {'pending': 0, 'total': 0})
        d['total'] += 1
        if not entry.is_resolved:
            d['pending'] += 1

    member_cards = []
    for st in students:
        prof = prof_map[st.id]
        ans = prof.get_answers_dict()
        detail_rows = []
        sec_buckets = {}
        for f in active_fields:
            val = prof.nickname if f.field_key == 'nickname' else ans.get(f.field_key, '')
            val_str = str(val or '-')
            detail_rows.append({'label': f.label, 'value': val_str})
            sec_title = (f.section_name or 'ข้อมูลทั่วไป').strip()
            sec_buckets.setdefault(sec_title, []).append({'label': f.label, 'value': val_str})
        detail_sections = [{'section': sec, 'rows': rlist} for sec, rlist in sec_buckets.items()]
        highlights = {
            'phone': str(ans.get('phone') or '-'),
            'line_id': str(ans.get('line_id') or '-'),
            'study_plan': str(ans.get('study_plan') or '-'),
            'rd_military': str(ans.get('rd_military') or '-'),
            'chronic_disease': str(ans.get('chronic_disease') or '-'),
            'food_allergy': str(ans.get('food_allergy') or '-'),
        }
        detail_payload = {
            'id': st.id,
            'student_id': st.student_id or '-',
            'class_number': st.class_number,
            'first_name': st.first_name or '',
            'last_name': st.last_name or '',
            'full_name': st.get_full_name(),
            'nickname': prof.nickname or '-',
            'nickname_raw': prof.nickname or '',
            'email': st.email or '-',
            'email_raw': st.email or '',
            'avatar_url': st.avatar_url or '',
            'avatar_initial': st.avatar_initial,
            'completed': prof.is_completed(required_fields),
            'has_photo': bool(st.profile_photo),
            'highlights': highlights,
            'detail_sections': detail_sections,
            'detail_rows': detail_rows,
            'raw_answers': ans,
            'waitlist_pending': wl_counts.get(st.id, {}).get('pending', 0),
            'waitlist_total': wl_counts.get(st.id, {}).get('total', 0),
        }
        member_cards.append({
            'student': st,
            'profile': prof,
            'nickname': prof.nickname,
            'completed': detail_payload['completed'],
            'waitlist_pending': detail_payload['waitlist_pending'],
            'waitlist_total': detail_payload['waitlist_total'],
            'detail_json': json.dumps(detail_payload, ensure_ascii=False),
        })

    pending_photo_reviews = (
        list(
            HomeroomPhotoSubmission.objects.filter(
                academic_year=cur_yr,
                room_code=hr_code,
                status=HomeroomPhotoSubmission.STATUS_REJECTED,
            ).select_related('student')
        )
        if hr_code else []
    )
    active_fields_meta = [
        {
            'field_key': f.field_key,
            'label': f.label,
            'section_name': (f.section_name or 'ข้อมูลทั่วไป').strip(),
            'field_type': f.field_type,
            'options': f.get_options_list(),
            'placeholder': f.placeholder or '',
            'is_required': bool(f.is_required),
        }
        for f in active_fields
    ]
    return render(request, 'homeroom/members.html', {
        'hr_cls': hr_cls,
        'hr_code': hr_code,
        'member_cards': member_cards,
        'pending_photo_reviews': pending_photo_reviews,
        'active_fields_meta_json': json.dumps(active_fields_meta, ensure_ascii=False),
    })


@_teacher_required
def homeroom_contacts_view(request):
    setting, cur_yr, hr_cls, hr_code, students = get_homeroom_context_base()
    _, _, prof_map = _get_student_profiles_and_fields(students)
    all_rows = _build_homeroom_contact_rows(students, prof_map)
    for r in all_rows:
        no_stu_phone = not r['phone'] or r['phone'] == '-'
        no_parent_phone = (not r['father_phone'] or r['father_phone'] == '-') and (
            not r['mother_phone'] or r['mother_phone'] == '-'
        )
        r['is_contact_incomplete'] = bool(no_stu_phone or no_parent_phone)
    incomplete_contact_students = [r['student'] for r in all_rows if r['is_contact_incomplete']]

    if request.method == 'POST' and hr_code:
        action = (request.POST.get('action') or '').strip()
        if action == 'save_contact_header':
            setting.homeroom_contact_teachers = (request.POST.get('homeroom_contact_teachers') or '').strip()[:255]
            setting.save(update_fields=['homeroom_contact_teachers'])
            messages.success(request, 'บันทึกข้อมูลครูที่ปรึกษาหัวตารางติดต่อเรียบร้อยแล้ว')
            return redirect('core:homeroom_contacts')
        if action == 'push_contacts_incomplete_waitlist':
            cnt = add_students_to_waitlist(
                incomplete_contact_students,
                reason='ข้อมูลเบอร์โทรติดต่อ (นักเรียนหรือผู้ปกครอง) ยังไม่ครบถ้วน',
                source_type=HomeroomWaitlistEntry.SOURCE_PROFILE,
                room_code=hr_code,
                academic_year=cur_yr,
                actor=request.user,
                source_ref=f'contacts_incomplete_{cur_yr}',
            )
            messages.success(request, f'ส่งนักเรียนที่เบอร์ติดต่อไม่ครบเข้าว่าที่แล้ว {cnt} คน')
            return redirect('core:homeroom_contacts')
        if action == 'push_contact_student_waitlist':
            st_obj = get_object_or_404(User, pk=_safe_int(request.POST.get('student_id'), 0), role=User.ROLE_STUDENT)
            cnt = add_students_to_waitlist(
                [st_obj],
                reason='ข้อมูลเบอร์โทรติดต่อ (นักเรียนหรือผู้ปกครอง) ยังไม่ครบถ้วน',
                source_type=HomeroomWaitlistEntry.SOURCE_PROFILE,
                room_code=hr_code,
                academic_year=cur_yr,
                actor=request.user,
                source_ref=f'contacts_incomplete_{cur_yr}_u{st_obj.id}',
            )
            messages.success(request, f'ส่ง {st_obj.get_full_name()} เข้าว่าที่แล้ว ({cnt} รายการ)')
            return redirect('core:homeroom_contacts')

    advisors = _get_homeroom_advisors(cur_yr, hr_code)
    advisors_line = _format_advisors_line(advisors, setting.homeroom_contact_teachers)

    if request.GET.get('export') == 'xlsx' and hr_code:
        xlsx_bytes = _build_contacts_excel_bytes(
            hr_cls, hr_code, cur_yr, advisors_line, all_rows
        )
        resp = HttpResponse(
            xlsx_bytes,
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        )
        resp['Content-Disposition'] = f'attachment; filename="homeroom_contacts_{hr_code}_{cur_yr}.xlsx"'
        return resp

    q = (request.GET.get('q') or '').strip()
    display_rows = all_rows
    if q:
        ql = q.lower()
        display_rows = [
            r for r in all_rows
            if (
                ql in r['full_name'].lower()
                or ql in r['nickname'].lower()
                or ql in r['student_id'].lower()
                or ql in r['phone'].lower()
                or ql in r['father_name'].lower()
                or ql in r['father_phone'].lower()
                or ql in r['mother_name'].lower()
                or ql in r['mother_phone'].lower()
                or ql in r['guardian_name'].lower()
                or ql in r['guardian_phone'].lower()
            )
        ]

    per_page = 20
    num_pages = max(2, math.ceil(len(display_rows) / per_page)) if display_rows else 2
    pages_data = []
    for p in range(num_pages):
        chunk = display_rows[p * per_page:(p + 1) * per_page]
        pages_data.append({
            'page_no': p + 1,
            'rows': chunk,
            'start_idx': p * per_page + 1,
            'end_idx': (p + 1) * per_page,
        })

    return render(request, 'homeroom/contacts.html', {
        'hr_cls': hr_cls,
        'hr_code': hr_code,
        'cur_yr': cur_yr,
        'room_short': _format_room_short(hr_cls, hr_code),
        'advisors': advisors,
        'advisors_line': advisors_line,
        'teachers_text': setting.homeroom_contact_teachers or '',
        'total_students': len(all_rows),
        'filtered_count': len(display_rows),
        'incomplete_contact_count': len(incomplete_contact_students),
        'q': q,
        'pages_data': pages_data,
    })


@_homeroom_student_required
def student_homeroom_members_view(request):
    setting, cur_yr, hr_cls, hr_code, students = get_homeroom_context_base()
    _, _, prof_map = _get_student_profiles_and_fields(students)
    member_cards = []
    for st in students:
        prof = prof_map[st.id]
        ans = prof.get_answers_dict()
        nickname = (prof.nickname or str(ans.get('nickname') or '')).strip()
        stu_phone = _format_thai_phone(ans.get('phone'))
        member_cards.append({
            'student': st,
            'nickname': nickname,
            'phone': stu_phone,
            'is_me': (st.id == request.user.id),
        })
    return render(request, 'homeroom/student_members.html', {
        'hr_cls': hr_cls,
        'hr_code': hr_code,
        'cur_yr': cur_yr,
        'member_cards': member_cards,
    })


@_homeroom_student_required
def student_homeroom_contacts_view(request):
    setting, cur_yr, hr_cls, hr_code, students = get_homeroom_context_base()
    _, _, prof_map = _get_student_profiles_and_fields(students)
    advisors = _get_homeroom_advisors(cur_yr, hr_code)
    advisors_line = _format_advisors_line(advisors, setting.homeroom_contact_teachers)
    q = (request.GET.get('q') or '').strip()

    contact_rows = []
    for st in students:
        prof = prof_map[st.id]
        ans = prof.get_answers_dict()
        nickname = (prof.nickname or str(ans.get('nickname') or '')).strip() or '-'
        stu_phone = _format_thai_phone(ans.get('phone'))
        row = {
            'class_number': st.class_number,
            'student_id': (st.student_id or '').strip() or '-',
            'full_name': st.get_full_name(),
            'nickname': nickname,
            'phone': stu_phone,
            'is_me': (st.id == request.user.id),
        }
        if q:
            ql = q.lower()
            if not (
                ql in row['full_name'].lower()
                or ql in row['nickname'].lower()
                or ql in row['student_id'].lower()
                or ql in row['phone'].lower()
            ):
                continue
        contact_rows.append(row)

    return render(request, 'homeroom/student_contacts.html', {
        'hr_cls': hr_cls,
        'hr_code': hr_code,
        'cur_yr': cur_yr,
        'room_short': _format_room_short(hr_cls, hr_code),
        'advisors': advisors,
        'advisors_line': advisors_line,
        'contact_rows': contact_rows,
        'q': q,
    })


@_teacher_required
def homeroom_member_print_view(request, student_id):
    setting, cur_yr, hr_cls, hr_code, students = get_homeroom_context_base()
    stu = get_object_or_404(User, pk=student_id, role=User.ROLE_STUDENT, room_code=hr_code)
    active_fields, required_fields, prof_map = _get_student_profiles_and_fields([stu])
    prof = prof_map[stu.id]
    ans = prof.get_answers_dict()

    sec_buckets = {}
    for f in active_fields:
        val = prof.nickname if f.field_key == 'nickname' else ans.get(f.field_key, '')
        if isinstance(val, list):
            val_str = ', '.join(str(x) for x in val if x) or '-'
        else:
            val_str = str(val or '-')
        sec_title = (f.section_name or 'ข้อมูลทั่วไป').strip()
        sec_buckets.setdefault(sec_title, []).append({'label': f.label, 'value': val_str})

    detail_sections = [{'section': sec, 'rows': rlist} for sec, rlist in sec_buckets.items()]
    advisors = _get_homeroom_advisors(cur_yr, hr_code)
    advisors_line = _format_advisors_line(advisors, setting.homeroom_contact_teachers)
    return render(request, 'homeroom/member_print.html', {
        'hr_cls': hr_cls,
        'hr_code': hr_code,
        'cur_yr': cur_yr,
        'student': stu,
        'profile': prof,
        'completed': prof.is_completed(required_fields),
        'detail_sections': detail_sections,
        'advisors_line': advisors_line,
        'today': timezone.localdate(),
    })


@_teacher_required
def homeroom_members_report_view(request):
    """สร้างรายงานหน้าสมาชิกแบบกำหนดคอลัมน์/เรียงลำดับ/จำนวนคนต่อหน้า A4/Preview และส่งออก Excel"""
    setting, cur_yr, hr_cls, hr_code, students = get_homeroom_context_base()
    catalog = get_report_field_catalog('homeroom')
    raw_fields = (request.GET.get('fields') or '').strip()
    if raw_fields:
        selected_keys = [x.strip() for x in raw_fields.split(',') if x.strip()]
    else:
        selected_keys = ['class_number', 'student_id', 'photo', 'full_name', 'nickname', 'national_id']

    default_pp = 10 if 'photo' in selected_keys else 20
    per_page = _safe_int(request.GET.get('per_page'), default_pp, min_val=1, max_val=60)
    orientation = 'landscape' if request.GET.get('orientation') == 'landscape' else 'portrait'
    sort_by = (request.GET.get('sort_by') or 'class_number').strip()
    room_label = hr_cls.name if hr_cls else (hr_code or '-')
    title = (request.GET.get('title') or f'รายงานข้อมูลสมาชิก ห้อง {room_label} ปีการศึกษา {cur_yr}').strip()
    subtitle = (request.GET.get('subtitle') or f'จำนวนคนต่อหน้า A4: {per_page} คน').strip()
    action = (request.GET.get('action') or '').strip()

    columns_meta, rows_data = collect_student_report_rows(
        students,
        selected_keys,
        mode='homeroom',
        academic_year=cur_yr,
        sort_by=sort_by,
    )
    pages = paginate_report_rows(rows_data, per_page=per_page)

    if action == 'download' and hr_code:
        xlsx_bytes = build_custom_report_excel_bytes(
            title, subtitle, columns_meta, pages, orientation=orientation
        )
        resp = HttpResponse(
            xlsx_bytes,
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        )
        resp['Content-Disposition'] = f'attachment; filename="homeroom_custom_report_{hr_code}_{cur_yr}.xlsx"'
        return resp

    selected_order_json = json.dumps([c['key'] for c in columns_meta], ensure_ascii=False)
    return render(request, 'homeroom/custom_report.html', {
        'mode': 'homeroom',
        'back_url': reverse('core:homeroom_members'),
        'back_label': 'กลับหน้าสมาชิก',
        'page_title': f'สร้างรายงานสมาชิก (Custom A4 / Excel) — ห้อง {room_label}',
        'catalog': catalog,
        'selected_keys': [c['key'] for c in columns_meta],
        'selected_keys_csv': ','.join(c['key'] for c in columns_meta),
        'selected_order_json': selected_order_json,
        'columns_meta': columns_meta,
        'pages': pages,
        'total_rows': len(rows_data),
        'per_page': per_page,
        'orientation': orientation,
        'sort_by': sort_by,
        'report_title': title,
        'report_subtitle': subtitle,
        'show_preview': (action == 'preview' or request.GET.get('preview') == '1' or not action),
        'hr_cls': hr_cls,
        'hr_code': hr_code,
        'cur_yr': cur_yr,
    })
