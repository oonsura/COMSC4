"""
Views & Logic สำหรับระบบ "ห้องของฉัน" (Homeroom / Advisory Class)
ครอบคลุมทั้งฝั่ง Admin/ครูที่ปรึกษา และฝั่งนักเรียนในห้องประจำชั้น:
- แดชบอร์ดห้องของฉัน + กด "เข้าว่าที่" เฉพาะผู้ที่ยังทำไม่ครบ
- สมาชิก (เรียงตามเลขที่แถวละ 5 คน + Zoom รูป + รายละเอียดส่วนตัว)
- ลงคะแนนเสียง (สร้างโหวตแทรกรูป + นำเลขประจำตัวเข้าว่าที่)
- ว่าที่ (สรุปจำนวน + เรียงลำดับ + มอบหมายหน้าที่ + เก็บเหตุผลทุกครั้ง)
- หน้าที่รับผิดชอบ / เวรประจำวัน (ปฏิทินรายเดือน + หยุด ส.-อา. & วันหยุด + กี่คน/วัน + แจ้งเตือน + เข้าว่าที่บุคคล/กลุ่ม)
- กลุ่มงาน (นักเรียนเลือกกลุ่มเอง + เข้าว่าที่รายบุคคล/ทั้งกลุ่ม)
- ตั้งค่า (หน้าที่ในว่าที่ + วันหยุดเริ่มต้น สอบกลางภาค/สอบปลายภาค/หยุด/เรียนรด. + แบบกรอกรายละเอียดส่วนตัว)
"""
import calendar
import csv
import io
import json
import math
import random
import re
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Max
from django.http import HttpResponse, HttpResponseForbidden, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

from .models import (
    Classroom,
    HomeroomAdvisor,
    HomeroomAnnouncement,
    HomeroomAuditLog,
    HomeroomBankAccount,
    HomeroomDutyAssignment,
    HomeroomDutyGroup,
    HomeroomDutyGroupMember,
    HomeroomDutyMonthConfig,
    HomeroomFeeCollection,
    HomeroomFeePayment,
    HomeroomFinanceEntry,
    HomeroomGradeConfig,
    HomeroomGradeSubject,
    HomeroomHoliday,
    HomeroomHolidayType,
    HomeroomPersonalityConfig,
    HomeroomPersonalityResponse,
    HomeroomPhotoSubmission,
    HomeroomPoll,
    HomeroomPollOption,
    HomeroomPollVote,
    HomeroomPositionHolder,
    HomeroomProfileField,
    HomeroomStudentProfile,
    HomeroomStudentSubjectScore,
    HomeroomStudentTermGPA,
    HomeroomTask,
    HomeroomTaskStatus,
    HomeroomWaitlistDuty,
    HomeroomWaitlistEntry,
    HomeroomWorkGroup,
    HomeroomWorkGroupMember,
    HomeroomWorkGroupSet,
    HomeroomWorkingWeekend,
    SystemSetting,
    User,
)
from .homeroom import (
    approve_photo_submission_override,
    build_custom_report_excel_bytes,
    build_duty_stats_and_line_texts,
    build_fee_collections_context,
    build_gpa_template_data,
    build_gpa_template_workbook,
    build_grades_excel_bytes,
    build_homeroom_backup_zip_bytes,
    build_homeroom_profile_analytics,
    build_personality_excel_bytes,
    build_personality_summary_context,
    build_profile_summary_excel_bytes,
    build_single_fee_collection_summary,
    build_student_grades_context,
    build_teacher_grades_context,
    copy_homeroom_settings_from_source,
    collect_student_report_rows,
    deposit_fee_collection_to_room_account,
    dismiss_photo_submission,
    get_effective_personality_questions,
    get_first_advisor_signature,
    get_homeroom_audit_logs,
    get_report_field_catalog,
    log_homeroom_audit,
    paginate_report_rows,
    parse_gpa_import_data,
    parse_gpa_import_data_with_meta,
    score_personality_answers,
    swap_duty_dates,
    transfer_between_homeroom_accounts,
)
from .excel_import import (
    _clean as _clean_excel_val,
    build_workbook,
    csv_template_response,
    load_tabular_rows,
    normalize_header_text,
    parse_delimited_text,
    workbook_response,
)
from .services import get_active_students_qs, get_current_academic_year
from .homeroom.view_helpers import (
    THAI_MONTHS,
    _teacher_required,
    _homeroom_student_required,
    _M_ROOM_OPTIONS,
    STANDARD_HOMEROOM_PROFILE_FIELDS,
    _LEGACY_PLACEHOLDER_KEYS,
    _clean_csv_cell,
    seed_standard_homeroom_profile_fields,
    ensure_homeroom_defaults,
    get_homeroom_context_base,
    add_students_to_waitlist,
    get_homeroom_positions_summary,
    _parse_year_month,
    _safe_int,
    _get_student_profiles_and_fields,
    _format_room_short,
    _format_thai_phone,
    _format_thai_short_date,
    _get_homeroom_advisors,
    _format_advisors_line,
)
from .homeroom.duty_views import (
    build_monthly_duty_calendar,
    _get_duty_groups_state,
    _apply_duty_status,
    _rerun_month_duties_auto,
    _shift_duties_for_holiday,
    _get_carryover_batches,
    _get_last_and_next_duty_group,
    homeroom_duty_view,
    student_homeroom_duty_view,
)
from .homeroom.members_views import (
    _resolve_guardian_contact,
    _build_homeroom_contact_rows,
    _build_contacts_excel_bytes,
    _build_members_roster_excel_bytes,
    homeroom_members_view,
    homeroom_contacts_view,
    student_homeroom_members_view,
    student_homeroom_contacts_view,
    homeroom_member_print_view,
    homeroom_members_report_view,
)


# 50 หัวข้อรายละเอียดส่วนตัวมาตรฐาน (ตรงตามแบบฟอร์ม Google Form / Sheet 53 คอลัมน์)


_PROFILE_SID_EXACT_HEADERS = {
    'เลขประจำตัว', 'เลขประจำตัวนักเรียน', 'รหัสนักเรียน',
    'รหัสประจำตัว', 'รหัสประจำตัวนักเรียน', 'รหัส',
    'student_id', 'studentid', 'id',
}


def build_homeroom_profile_template_data(students=None):
    """สร้างหัวตารางและแถวตัวอย่าง/รายชื่อนักเรียนสำหรับ Template รายละเอียดส่วนตัว"""
    if not HomeroomProfileField.objects.exists():
        seed_standard_homeroom_profile_fields(replace_legacy_defaults=True)
    active_fields = list(HomeroomProfileField.objects.filter(is_active=True).order_by('order_no', 'id'))
    headers = ['เลขประจำตัว', 'ชื่อ-นามสกุล (อ้างอิง)'] + [pf.label for pf in active_fields]
    rows = []
    if students:
        for st in students:
            sid = (getattr(st, 'student_id', '') or '').strip()
            if sid:
                rows.append([sid, st.get_full_name()] + [''] * len(active_fields))
    if not rows:
        rows = [
            ['51443', 'นายสรวิชญ์ ชนะชาญชัย'] + [''] * len(active_fields),
            ['51456', 'นายรามิล เฉลิมวณิชย์'] + [''] * len(active_fields),
        ]
    return headers, rows, active_fields


@_teacher_required
def homeroom_profile_template_view(request):
    """ดาวน์โหลด Template สำหรับนำเข้าข้อมูลรายละเอียดส่วนตัว (.xlsx / .csv)"""
    setting, cur_yr, hr_cls, hr_code, students = get_homeroom_context_base()
    headers, rows, active_fields = build_homeroom_profile_template_data(students)
    fmt = (request.GET.get('fmt') or 'xlsx').strip().lower()
    room_slug = hr_code or 'homeroom'
    if fmt == 'csv':
        return csv_template_response(headers, rows, f'template_profile_{room_slug}_{cur_yr}.csv')

    guide_headers = ['ลำดับ', 'ชื่อหัวข้อคอลัมน์ (ใช้จับคู่)', 'รหัสฟิลด์', 'หมวดหมู่', 'ตัวเลือก/รูปแบบ']
    guide_rows = [
        ['บังคับ', 'เลขประจำตัว', 'student_id', 'ระบุตัวตน', 'เลขประจำตัวนักเรียน 5 หลัก (จำเป็นต้องมีคอลัมน์นี้)'],
        ['อ้างอิง', 'ชื่อ-นามสกุล (อ้างอิง)', '-', 'ระบุตัวตน', 'ใช้สำหรับอ้างอิงเท่านั้น ระบบจับคู่จากเลขประจำตัว'],
    ]
    for pf in active_fields:
        opts_txt = ', '.join(pf.get_options_list())
        guide_rows.append([
            pf.order_no,
            pf.label,
            pf.field_key,
            pf.section_name,
            opts_txt or pf.placeholder or pf.get_field_type_display(),
        ])
    guide_rows.append([
        'หมายเหตุ',
        'การเรียงลำดับคอลัมน์',
        '-',
        'คำแนะนำ',
        'ไม่จำเป็นต้องเรียงลำดับคอลัมน์ตามไฟล์ตัวอย่าง และเลือกใส่เฉพาะคอลัมน์ที่ต้องการได้ ขอเพียงมีคอลัมน์ "เลขประจำตัว"',
    ])
    wb = build_workbook([
        ('รายละเอียดส่วนตัว', headers, rows),
        ('คำอธิบายหัวข้อคอลัมน์', guide_headers, guide_rows),
    ])
    return workbook_response(wb, f'template_profile_{room_slug}_{cur_yr}.xlsx')


def import_homeroom_profile_rows(rows, academic_year=None):
    """นำเข้าข้อมูลรายละเอียดส่วนตัวจากแถวตาราง (ตรวจสอบและจับคู่ตามชื่อหัวข้อคอลัมน์ ไม่บังคับลำดับคอลัมน์)"""
    non_empty = [
        tuple(_clean_csv_cell(_clean_excel_val(c)) for c in row)
        for row in (rows or [])
        if row is not None and any(_clean_csv_cell(_clean_excel_val(c)) != '' for c in row)
    ]
    if not non_empty:
        return {
            'updated': 0, 'not_found': [], 'rooms': [],
            'matched_columns': [], 'ignored_columns': [],
            'error': 'ไม่พบข้อมูลสำหรับนำเข้า',
        }
    if len(non_empty) < 2:
        return {
            'updated': 0, 'not_found': [], 'rooms': [],
            'matched_columns': [], 'ignored_columns': [],
            'error': 'ข้อมูลต้องมีอย่างน้อย 1 แถวหัวตาราง และ 1 แถวข้อมูลนักเรียน',
        }

    # Seed ฟิลด์มาตรฐานเฉพาะเมื่อยังไม่มีฟิลด์มาตรฐานหลัก เพื่อไม่ทับชื่อหัวข้อที่ครูแก้ไขหรือเพิ่มเอง
    if not HomeroomProfileField.objects.filter(field_key='phone').exists():
        if not HomeroomProfileField.objects.exists() or HomeroomProfileField.objects.filter(field_key__in=_LEGACY_PLACEHOLDER_KEYS).exists():
            seed_standard_homeroom_profile_fields(replace_legacy_defaults=True)

    header_pos = None
    sid_col = None
    for pos, row in enumerate(non_empty[:5]):
        for idx, cell in enumerate(row):
            h_norm = normalize_header_text(cell)
            if h_norm and ('เลขประจำตัว' in h_norm or h_norm in _PROFILE_SID_EXACT_HEADERS):
                header_pos = pos
                sid_col = idx
                break
        if header_pos is not None:
            break

    if header_pos is None or sid_col is None:
        return {
            'updated': 0, 'not_found': [], 'rooms': [],
            'matched_columns': [], 'ignored_columns': [],
            'error': 'ไม่พบหัวข้อคอลัมน์ "เลขประจำตัว" (หรือ student_id) ในแถวหัวตาราง กรุณาตรวจสอบชื่อหัวข้อคอลัมน์ (สามารถสลับลำดับคอลัมน์ได้)',
        }

    headers = list(non_empty[header_pos])
    all_fields = list(HomeroomProfileField.objects.order_by('-is_active', 'order_no', 'id'))
    exact_map = {}
    stripped_map = {}
    field_label_by_key = {}
    for pf in all_fields:
        field_label_by_key.setdefault(pf.field_key, pf.label)
        lbl_norm = normalize_header_text(pf.label)
        key_norm = normalize_header_text(pf.field_key)
        if lbl_norm and lbl_norm not in exact_map:
            exact_map[lbl_norm] = pf.field_key
        if key_norm and key_norm not in exact_map:
            exact_map[key_norm] = pf.field_key
        lbl_stripped = re.sub(r'\s*[\(\[].*?[\)\]]', '', lbl_norm).strip()
        if lbl_stripped and lbl_stripped not in stripped_map:
            stripped_map[lbl_stripped] = pf.field_key

    kw_pairs = sorted(
        [(len(normalize_header_text(kw)), normalize_header_text(kw), spec[2]) for spec in STANDARD_HOMEROOM_PROFILE_FIELDS for kw in spec[8]],
        key=lambda x: x[0],
        reverse=True,
    )

    col_to_fkey = {}
    used_keys = set()

    # Pass 1: ชื่อหัวข้อตรงกับ label หรือ field_key ในระบบ
    for idx, h in enumerate(headers):
        if idx == sid_col:
            continue
        h_norm = normalize_header_text(h)
        if not h_norm:
            continue
        if h_norm in exact_map and exact_map[h_norm] not in used_keys:
            fkey = exact_map[h_norm]
            col_to_fkey[idx] = fkey
            used_keys.add(fkey)

    # Pass 2: ชื่อหัวข้อตรงหลังตัดวงเล็บคำอธิบายท้ายชื่อ
    for idx, h in enumerate(headers):
        if idx == sid_col or idx in col_to_fkey:
            continue
        h_norm = normalize_header_text(h)
        if not h_norm:
            continue
        h_stripped = re.sub(r'\s*[\(\[].*?[\)\]]', '', h_norm).strip()
        for cand in (h_norm, h_stripped):
            if cand and cand in stripped_map and stripped_map[cand] not in used_keys:
                fkey = stripped_map[cand]
                col_to_fkey[idx] = fkey
                used_keys.add(fkey)
                break

    # Pass 3: จับคู่คำสำคัญจาก Google Form 53 คอลัมน์ (คำสำคัญยาวสุดก่อน ป้องกันคำซ้อน)
    for idx, h in enumerate(headers):
        if idx == sid_col or idx in col_to_fkey:
            continue
        h_norm = normalize_header_text(h)
        if not h_norm:
            continue
        for _, kw_norm, fkey in kw_pairs:
            if fkey in used_keys:
                continue
            if kw_norm and kw_norm in h_norm:
                col_to_fkey[idx] = fkey
                used_keys.add(fkey)
                break

    # Pass 4: Fallback เฉพาะโครงสร้าง Google Form มาตรฐาน 53 คอลัมน์เดิม
    if len(col_to_fkey) < 25 and len(headers) >= 53 and sid_col == 1:
        for pos_offset, spec in enumerate(STANDARD_HOMEROOM_PROFILE_FIELDS):
            col_idx = 3 + pos_offset
            if col_idx < len(headers) and col_idx not in col_to_fkey and spec[2] not in used_keys:
                col_to_fkey[col_idx] = spec[2]
                used_keys.add(spec[2])

    matched_columns = []
    ignored_columns = []
    for idx, h in enumerate(headers):
        if idx == sid_col:
            continue
        if idx in col_to_fkey:
            fk = col_to_fkey[idx]
            matched_columns.append({'header': h, 'field_key': fk, 'label': field_label_by_key.get(fk, fk)})
        elif h:
            ignored_columns.append(h)

    if not col_to_fkey:
        return {
            'updated': 0, 'not_found': [], 'rooms': [],
            'matched_columns': [], 'ignored_columns': ignored_columns,
            'error': 'ไม่พบหัวข้อคอลัมน์ข้อมูลรายละเอียดส่วนตัวที่ตรงกับแบบฟอร์มในระบบ',
        }

    updated = 0
    not_found = []
    rooms_set = set()
    for raw_row in non_empty[header_pos + 1:]:
        raw_sid = _clean_csv_cell(raw_row[sid_col]) if sid_col < len(raw_row) else ''
        if raw_sid.lower().startswith('s') and raw_sid[1:].isdigit():
            raw_sid = raw_sid[1:]
        digits = re.sub(r'\D', '', raw_sid)
        sid = digits[:5] if len(digits) >= 5 else raw_sid
        if not sid:
            continue

        # ข้ามแถวที่ไม่ได้กรอกค่าในคอลัมน์รายละเอียดเลย (เช่น แถว Template ที่ยังเว้นว่าง)
        has_any_val = any(
            _clean_csv_cell(raw_row[col_idx]) != ''
            for col_idx in col_to_fkey
            if col_idx < len(raw_row)
        )
        if not has_any_val:
            continue

        st = None
        if academic_year:
            st = User.objects.filter(role=User.ROLE_STUDENT, academic_year=academic_year, student_id=sid).first()
        if not st:
            st = User.objects.filter(role=User.ROLE_STUDENT, student_id=sid).first()
        if not st:
            not_found.append(sid)
            continue

        prof, _ = HomeroomStudentProfile.objects.get_or_create(student=st)
        ans = prof.get_answers_dict()
        for col_idx, fkey in col_to_fkey.items():
            if col_idx < len(raw_row):
                val = _clean_csv_cell(raw_row[col_idx])
                if val != '':
                    ans[fkey] = val
                    if fkey == 'nickname':
                        prof.nickname = val[:80]
        prof.answers_json = json.dumps(ans, ensure_ascii=False)
        prof.save()
        updated += 1
        if st.room_code:
            rooms_set.add(st.room_code)

    return {
        'updated': updated,
        'not_found': not_found,
        'rooms': sorted(rooms_set),
        'matched_columns': matched_columns,
        'ignored_columns': ignored_columns,
        'error': '',
    }


def import_homeroom_profile_csv_text(csv_text, academic_year=None):
    """นำเข้าข้อมูลรายละเอียดส่วนตัวจากข้อความ CSV / TSV / Google Sheet (จับคู่ตามหัวข้อคอลัมน์)"""
    cleaned_raw = _clean_csv_cell(csv_text)
    if not cleaned_raw:
        return {'updated': 0, 'not_found': [], 'rooms': [], 'matched_columns': [], 'ignored_columns': [], 'error': ''}
    rows = parse_delimited_text(cleaned_raw)
    return import_homeroom_profile_rows(rows, academic_year=academic_year)


def import_homeroom_profile_file(uploaded_file, academic_year=None):
    """นำเข้าข้อมูลรายละเอียดส่วนตัวจากไฟล์ .xlsx / .xlsm / .csv (จับคู่ตามหัวข้อคอลัมน์)"""
    try:
        rows = load_tabular_rows(uploaded_file)
    except ValueError as ex:
        return {'updated': 0, 'not_found': [], 'rooms': [], 'matched_columns': [], 'ignored_columns': [], 'error': str(ex)}
    return import_homeroom_profile_rows(rows, academic_year=academic_year)


def assign_student_position_and_deduct_waitlist(
    student,
    duty,
    room_code,
    academic_year,
    actor=None,
    assign_mode='replace',
    note='',
    primary_entry=None,
):
    """กำหนดตำแหน่งล่าสุดให้นักเรียน (แทนที่หรือเพิ่ม) และลดรายการว่าที่ตาม waitlist_cost ของหน้าที่"""
    assign_mode = 'add' if assign_mode == 'add' else 'replace'
    now = timezone.now()
    clean_note = (note or '').strip()[:300]
    cost = max(1, int(getattr(duty, 'waitlist_cost', 1) or 1))
    deduct_note = clean_note or f'ลดว่าที่ตามหน้าที่ {duty.name} (ใช้ {cost} ว่าที่)'

    if assign_mode == 'replace':
        HomeroomPositionHolder.objects.filter(
            academic_year=academic_year,
            room_code=room_code,
            duty=duty,
            is_active=True,
        ).update(is_active=False)
        holder = HomeroomPositionHolder.objects.create(
            academic_year=academic_year,
            room_code=room_code,
            duty=duty,
            student=student,
            note=clean_note,
            waitlist_deducted=0,
            is_active=True,
            assigned_by=actor,
            assigned_at=now,
        )
    else:
        holder = HomeroomPositionHolder.objects.filter(
            academic_year=academic_year,
            room_code=room_code,
            duty=duty,
            student=student,
            is_active=True,
        ).first()
        if holder:
            if clean_note:
                holder.note = clean_note
            holder.assigned_by = actor
            holder.assigned_at = now
            holder.save(update_fields=['note', 'assigned_by', 'assigned_at'])
        else:
            holder = HomeroomPositionHolder.objects.create(
                academic_year=academic_year,
                room_code=room_code,
                duty=duty,
                student=student,
                note=clean_note,
                waitlist_deducted=0,
                is_active=True,
                assigned_by=actor,
                assigned_at=now,
            )

    deducted = 0
    if primary_entry is not None:
        was_unresolved = not primary_entry.is_resolved
        primary_entry.assigned_duty = duty
        primary_entry.assigned_duty_note = clean_note
        primary_entry.assigned_at = now
        primary_entry.is_resolved = True
        primary_entry.position_holder = holder
        primary_entry.save(update_fields=['assigned_duty', 'assigned_duty_note', 'assigned_at', 'is_resolved', 'position_holder'])
        if was_unresolved:
            deducted = 1
            remaining_to_deduct = max(0, cost - 1)
            if remaining_to_deduct > 0:
                extra_qs = (
                    HomeroomWaitlistEntry.objects.filter(
                        academic_year=academic_year,
                        room_code=room_code,
                        student=student,
                        is_resolved=False,
                    )
                    .exclude(pk=primary_entry.pk)
                    .order_by('created_at', 'id')[:remaining_to_deduct]
                )
                for extra in extra_qs:
                    extra.assigned_duty = duty
                    extra.assigned_duty_note = deduct_note
                    extra.assigned_at = now
                    extra.is_resolved = True
                    extra.position_holder = holder
                    extra.save(update_fields=['assigned_duty', 'assigned_duty_note', 'assigned_at', 'is_resolved', 'position_holder'])
                    deducted += 1
    else:
        pending_qs = (
            HomeroomWaitlistEntry.objects.filter(
                academic_year=academic_year,
                room_code=room_code,
                student=student,
                is_resolved=False,
            )
            .order_by('created_at', 'id')[:cost]
        )
        for pending in pending_qs:
            pending.assigned_duty = duty
            pending.assigned_duty_note = deduct_note
            pending.assigned_at = now
            pending.is_resolved = True
            pending.position_holder = holder
            pending.save(update_fields=['assigned_duty', 'assigned_duty_note', 'assigned_at', 'is_resolved', 'position_holder'])
            deducted += 1

    if deducted:
        holder.waitlist_deducted = int(holder.waitlist_deducted or 0) + deducted
        holder.save(update_fields=['waitlist_deducted'])
    return holder, deducted


def edit_waitlist_assignment(
    entry,
    new_duty,
    room_code,
    academic_year,
    actor=None,
    assign_mode='replace',
    note='',
):
    """แก้ไขการมอบหมายหน้าที่ของรายการว่าที่ (แก้ไขได้เฉพาะกรณีที่ยังอยู่ในตำแหน่งล่าสุดเท่านั้น)"""
    holder = entry.position_holder
    if holder is None and entry.assigned_duty_id:
        holder = (
            HomeroomPositionHolder.objects.filter(
                academic_year=academic_year,
                room_code=room_code,
                student=entry.student,
                duty=entry.assigned_duty,
            )
            .order_by('-is_active', '-assigned_at', '-id')
            .first()
        )

    if holder is not None and not holder.is_active:
        return (
            False,
            'ไม่สามารถแก้ไขได้ เนื่องจากนักเรียนคนนี้ทำหน้าที่และถูกแทนที่/พ้นตำแหน่งไปแล้ว หากต้องการรับหน้าที่ใหม่ต้องใช้จำนวนว่าที่ใหม่',
        )
    if entry.assigned_duty_id and holder is None:
        return False, 'ไม่สามารถแก้ไขรายการที่พ้นตำแหน่งแล้วได้'

    clean_note = (note or '').strip()[:300]
    now = timezone.now()

    if holder is not None:
        assign_mode = 'add' if assign_mode == 'add' else 'replace'
        if new_duty:
            new_cost = max(1, int(getattr(new_duty, 'waitlist_cost', 1) or 1))
            if assign_mode == 'replace':
                HomeroomPositionHolder.objects.filter(
                    academic_year=academic_year,
                    room_code=room_code,
                    duty=new_duty,
                    is_active=True,
                ).exclude(pk=holder.pk).update(is_active=False)

            linked = list(
                HomeroomWaitlistEntry.objects.filter(position_holder=holder).order_by('created_at', 'id')
            )
            if entry.id not in {x.id for x in linked}:
                entry.position_holder = holder
                entry.save(update_fields=['position_holder'])
                linked.insert(0, entry)

            if new_duty.id != holder.duty_id:
                if len(linked) > new_cost:
                    others = [x for x in linked if x.id != entry.id]
                    kept = [entry] + others[:max(0, new_cost - 1)]
                    kept_ids = {x.id for x in kept}
                    for rel in linked:
                        if rel.id not in kept_ids:
                            rel.is_resolved = False
                            rel.assigned_duty = None
                            rel.assigned_duty_note = ''
                            rel.assigned_at = None
                            rel.position_holder = None
                            rel.save(update_fields=['is_resolved', 'assigned_duty', 'assigned_duty_note', 'assigned_at', 'position_holder'])
                elif len(linked) < new_cost:
                    kept = list(linked)
                    need = new_cost - len(linked)
                    deduct_note = clean_note or f'ลดว่าที่ตามหน้าที่ {new_duty.name} (ใช้ {new_cost} ว่าที่)'
                    extra_qs = (
                        HomeroomWaitlistEntry.objects.filter(
                            academic_year=academic_year,
                            room_code=room_code,
                            student=entry.student,
                            is_resolved=False,
                        )
                        .exclude(pk__in=[x.id for x in kept])
                        .order_by('created_at', 'id')[:need]
                    )
                    for extra in extra_qs:
                        extra.assigned_duty = new_duty
                        extra.assigned_duty_note = deduct_note
                        extra.assigned_at = now
                        extra.is_resolved = True
                        extra.position_holder = holder
                        extra.save(update_fields=['assigned_duty', 'assigned_duty_note', 'assigned_at', 'is_resolved', 'position_holder'])
                        kept.append(extra)
                else:
                    kept = list(linked)
            else:
                kept = list(linked)

            entry.assigned_duty = new_duty
            entry.assigned_duty_note = clean_note
            entry.assigned_at = now
            entry.position_holder = holder
            entry.save(update_fields=['assigned_duty', 'assigned_duty_note', 'assigned_at', 'position_holder'])
            for k in kept:
                if k.id != entry.id:
                    k.assigned_duty = new_duty
                    k.assigned_at = now
                    k.position_holder = holder
                    k.save(update_fields=['assigned_duty', 'assigned_at', 'position_holder'])

            holder.duty = new_duty
            holder.note = clean_note
            holder.waitlist_deducted = len(kept)
            holder.assigned_by = actor
            holder.assigned_at = now
            holder.save(update_fields=['duty', 'note', 'waitlist_deducted', 'assigned_by', 'assigned_at'])
        else:
            entry.assigned_duty_note = clean_note
            entry.save(update_fields=['assigned_duty_note'])
            holder.note = clean_note
            holder.save(update_fields=['note'])

        return True, f'แก้ไขการมอบหมายตำแหน่ง "{holder.duty.name}" ให้ "{entry.student.get_full_name()}" เรียบร้อยแล้ว'

    entry.assigned_duty_note = clean_note
    entry.save(update_fields=['assigned_duty_note'])
    return True, 'แก้ไขหมายเหตุเรียบร้อยแล้ว'


def _parse_decimal_amount(raw):
    s = str(raw or '').replace(',', '').strip()
    if not s:
        return Decimal('0.00')
    try:
        val = Decimal(s)
    except InvalidOperation:
        return Decimal('0.00')
    if val < 0:
        return Decimal('0.00')
    return val.quantize(Decimal('0.01'))


def _get_homeroom_finance_context(cur_yr, hr_cls, hr_code, start_date=None, end_date=None):
    is_filtered = bool(start_date or end_date)
    if start_date and end_date:
        report_range_label = f'{_format_thai_short_date(start_date)} ถึง {_format_thai_short_date(end_date)}'
    elif start_date:
        report_range_label = f'ตั้งแต่ {_format_thai_short_date(start_date)} เป็นต้นไป'
    elif end_date:
        report_range_label = f'ตั้งแต่เริ่มต้น ถึง {_format_thai_short_date(end_date)}'
    else:
        report_range_label = 'ทั้งหมด'

    if not hr_code:
        return {
            'accounts_data': [],
            'advance_data': None,
            'deposit_data': None,
            'combined_opening': Decimal('0.00'),
            'combined_opening_fmt': '0.00',
            'combined_balance': Decimal('0.00'),
            'combined_balance_fmt': '0.00',
            'combined_income': Decimal('0.00'),
            'combined_income_fmt': '0.00',
            'combined_expense': Decimal('0.00'),
            'combined_expense_fmt': '0.00',
            'combined_copy_text': '',
            'start_date': start_date,
            'end_date': end_date,
            'start_date_iso': start_date.isoformat() if start_date else '',
            'end_date_iso': end_date.isoformat() if end_date else '',
            'is_filtered': is_filtered,
            'report_range_label': report_range_label,
        }

    room_label = hr_cls.name if hr_cls else hr_code
    accounts_data = []
    by_type = {}
    ordered_account_defs = [
        (HomeroomBankAccount.TYPE_DEPOSIT, 'บัญชีเงินห้อง (บัญชีเงินฝาก)'),
        (HomeroomBankAccount.TYPE_ADVANCE, 'บัญชีเงินสำรองจ่าย'),
    ]
    for acct_type, acct_label in ordered_account_defs:
        acct, _ = HomeroomBankAccount.objects.get_or_create(
            academic_year=cur_yr,
            room_code=hr_code,
            account_type=acct_type,
        )
        all_entries = list(acct.entries.order_by('entry_date', 'id'))
        opening_bal = Decimal('0.00')
        filtered_entries = []
        for ent in all_entries:
            inc = Decimal(ent.income or 0).quantize(Decimal('0.01'))
            exp = Decimal(ent.expense or 0).quantize(Decimal('0.01'))
            if start_date and ent.entry_date < start_date:
                opening_bal += inc - exp
                continue
            if end_date and ent.entry_date > end_date:
                continue
            filtered_entries.append(ent)

        running = opening_bal
        total_inc = Decimal('0.00')
        total_exp = Decimal('0.00')
        entry_rows = []
        for ent in filtered_entries:
            inc = Decimal(ent.income or 0).quantize(Decimal('0.01'))
            exp = Decimal(ent.expense or 0).quantize(Decimal('0.01'))
            total_inc += inc
            total_exp += exp
            running += inc - exp
            entry_rows.append({
                'entry': ent,
                'thai_date': _format_thai_short_date(ent.entry_date),
                'iso_date': ent.entry_date.isoformat(),
                'income': inc,
                'expense': exp,
                'running': running,
                'income_fmt': f'{inc:,.2f}' if inc else '-',
                'expense_fmt': f'{exp:,.2f}' if exp else '-',
                'running_fmt': f'{running:,.2f}',
            })
        copy_text = acct.build_copy_text(room_label=room_label)
        info = {
            'account': acct,
            'account_type': acct_type,
            'label': acct_label,
            'entries': entry_rows,
            'opening_balance': opening_bal,
            'opening_balance_fmt': f'{opening_bal:,.2f}',
            'total_income': total_inc,
            'total_expense': total_exp,
            'balance': running,
            'total_income_fmt': f'{total_inc:,.2f}',
            'total_expense_fmt': f'{total_exp:,.2f}',
            'balance_fmt': f'{running:,.2f}',
            'copy_text': copy_text,
        }
        accounts_data.append(info)
        by_type[acct_type] = info

    adv = by_type[HomeroomBankAccount.TYPE_ADVANCE]
    dep = by_type[HomeroomBankAccount.TYPE_DEPOSIT]
    combined_open = adv['opening_balance'] + dep['opening_balance']
    combined_inc = adv['total_income'] + dep['total_income']
    combined_exp = adv['total_expense'] + dep['total_expense']
    combined_bal = adv['balance'] + dep['balance']
    combined_copy_text = (
        f"สรุปบัญชีห้อง {room_label} ปีการศึกษา {cur_yr} ({report_range_label})\n"
        f"{'-' * 36}\n"
        f"{dep['copy_text']}\n"
        f"ยอดคงเหลือ: {dep['balance_fmt']} บาท\n\n"
        f"{adv['copy_text']}\n"
        f"ยอดคงเหลือ: {adv['balance_fmt']} บาท\n"
        f"{'-' * 36}\n"
        f"ยอดคงเหลือรวมทั้งหมด: {combined_bal:,.2f} บาท"
    )
    return {
        'accounts_data': accounts_data,
        'advance_data': adv,
        'deposit_data': dep,
        'combined_opening': combined_open,
        'combined_opening_fmt': f'{combined_open:,.2f}',
        'combined_balance': combined_bal,
        'combined_balance_fmt': f'{combined_bal:,.2f}',
        'combined_income': combined_inc,
        'combined_income_fmt': f'{combined_inc:,.2f}',
        'combined_expense': combined_exp,
        'combined_expense_fmt': f'{combined_exp:,.2f}',
        'combined_copy_text': combined_copy_text,
        'start_date': start_date,
        'end_date': end_date,
        'start_date_iso': start_date.isoformat() if start_date else '',
        'end_date_iso': end_date.isoformat() if end_date else '',
        'is_filtered': is_filtered,
        'report_range_label': report_range_label,
    }


def _build_finance_report_excel_bytes(hr_cls, hr_code, cur_yr, fin_ctx, first_advisor=None):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

    wb = Workbook()
    ws = wb.active
    ws.title = 'รายงานบัญชีห้อง'

    # ตั้งค่าหน้ากระดาษให้พิมพ์ลงบน 1 หน้าเดียว (A4 แนวตั้ง)
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.page_setup.orientation = ws.ORIENTATION_PORTRAIT
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 1
    ws.print_options.horizontalCentered = True
    ws.page_margins.left = 0.35
    ws.page_margins.right = 0.35
    ws.page_margins.top = 0.35
    ws.page_margins.bottom = 0.35
    ws.page_margins.header = 0.15
    ws.page_margins.footer = 0.15

    thin = Side(style='thin', color='334155')
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    font_title = Font(name='TH Sarabun New', size=16, bold=True)
    font_sub = Font(name='TH Sarabun New', size=13, bold=True)
    font_hdr = Font(name='TH Sarabun New', size=12, bold=True)
    font_body = Font(name='TH Sarabun New', size=12)
    font_bold = Font(name='TH Sarabun New', size=12, bold=True)
    fill_hdr = PatternFill(fill_type='solid', start_color='E2E8F0', end_color='E2E8F0')
    fill_dep = PatternFill(fill_type='solid', start_color='DBEAFE', end_color='DBEAFE')
    fill_adv = PatternFill(fill_type='solid', start_color='FEF3C7', end_color='FEF3C7')
    fill_sum = PatternFill(fill_type='solid', start_color='DCFCE7', end_color='DCFCE7')

    widths = [13, 34, 14, 14, 15, 24]
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[chr(64 + i)].width = w

    room_label = hr_cls.name if hr_cls else hr_code
    r = 1
    ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=6)
    ws.cell(r, 1, f'รายงานบัญชีห้อง {room_label} ปีการศึกษา {cur_yr}').font = font_title
    ws.cell(r, 1).alignment = Alignment(horizontal='center', vertical='center')
    r += 1
    ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=6)
    ws.cell(r, 1, f'ช่วงวันที่รายงาน: {fin_ctx["report_range_label"]}').font = font_sub
    ws.cell(r, 1).alignment = Alignment(horizontal='center', vertical='center')
    r += 2

    # แสดงบัญชีเงินห้อง (บัญชีเงินฝาก) ก่อน ตามด้วยบัญชีเงินสำรองจ่าย (รายการ + สรุปของแต่ละบัญชี)
    for idx, item in enumerate(fin_ctx['accounts_data'], start=1):
        acct = item['account']
        is_dep = item['account_type'] == HomeroomBankAccount.TYPE_DEPOSIT
        sec_fill = fill_dep if is_dep else fill_adv

        ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=6)
        sec_cell = ws.cell(
            r, 1,
            f'{idx}. {item["label"]} — ธนาคาร: {acct.bank_name or "-"} | เลขที่บัญชี: {acct.account_number or "-"} | ชื่อบัญชี: {acct.account_holder or "-"}'
        )
        sec_cell.font = font_sub
        sec_cell.fill = sec_fill
        sec_cell.alignment = Alignment(horizontal='left', vertical='center')
        for col in range(1, 7):
            ws.cell(r, col).fill = sec_fill
            ws.cell(r, col).border = border
        r += 1

        for col, lbl in enumerate(['วันที่', 'รายการ', 'รับ (บาท)', 'จ่าย (บาท)', 'คงเหลือ (บาท)', 'หมายเหตุ'], start=1):
            c = ws.cell(r, col, lbl)
            c.font = font_hdr
            c.fill = fill_hdr
            c.border = border
            c.alignment = Alignment(horizontal='center', vertical='center')
        r += 1

        if fin_ctx['start_date']:
            for col, v in enumerate([fin_ctx['start_date_iso'], 'ยอดยกมา (ก่อนช่วงรายงาน)', 0.0, 0.0, float(item['opening_balance']), '-'], start=1):
                c = ws.cell(r, col, v)
                c.font = font_bold
                c.border = border
                if col == 1:
                    c.alignment = Alignment(horizontal='center', vertical='center')
                elif col in (3, 4, 5):
                    c.number_format = '#,##0.00'
                    c.alignment = Alignment(horizontal='right', vertical='center')
            r += 1

        if item['entries']:
            for er in item['entries']:
                vals = [er['thai_date'], er['entry'].description, float(er['income']), float(er['expense']), float(er['running']), er['entry'].note or '-']
                for col, v in enumerate(vals, start=1):
                    c = ws.cell(r, col, v)
                    c.font = font_body
                    c.border = border
                    if col == 1:
                        c.alignment = Alignment(horizontal='center', vertical='center')
                    elif col in (3, 4, 5):
                        c.number_format = '#,##0.00'
                        c.alignment = Alignment(horizontal='right', vertical='center')
                r += 1
        else:
            for col, v in enumerate(['-', 'ไม่มีรายการในช่วงวันที่ที่เลือก', 0.0, 0.0, float(item['balance']), '-'], start=1):
                c = ws.cell(r, col, v)
                c.font = font_body
                c.border = border
                if col == 1:
                    c.alignment = Alignment(horizontal='center', vertical='center')
                elif col in (3, 4, 5):
                    c.number_format = '#,##0.00'
                    c.alignment = Alignment(horizontal='right', vertical='center')
            r += 1

        sum_note = f'ยอดยกมา {item["opening_balance_fmt"]} บาท' if fin_ctx['start_date'] else ''
        for col, v in enumerate([f'สรุป {item["label"]}', '', float(item['total_income']), float(item['total_expense']), float(item['balance']), sum_note], start=1):
            c = ws.cell(r, col, v)
            c.font = font_bold
            c.fill = sec_fill
            c.border = border
            if col in (3, 4, 5):
                c.number_format = '#,##0.00'
                c.alignment = Alignment(horizontal='right', vertical='center')
        ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=2)
        ws.cell(r, 1).alignment = Alignment(horizontal='right', vertical='center')
        r += 2

    # ส่วนสรุปยอดคงเหลือรวมทั้งหมดท้ายรายงาน
    ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=6)
    ws.cell(r, 1, 'สรุปยอดคงเหลือรวมทั้งหมด (ทั้ง 2 บัญชี)').font = font_hdr
    r += 1
    for col, lbl in enumerate(['ประเภทบัญชี', 'ธนาคาร / เลขที่บัญชี', 'ยอดยกมา', 'รวมรับ', 'รวมจ่าย', 'ยอดคงเหลือ'], start=1):
        c = ws.cell(r, col, lbl)
        c.font = font_hdr
        c.fill = fill_hdr
        c.border = border
        c.alignment = Alignment(horizontal='center', vertical='center')
    r += 1
    for item in fin_ctx['accounts_data']:
        acct = item['account']
        bank_str = f'{acct.bank_name or "-"} ({acct.account_number or "-"})'
        vals = [
            item['label'],
            bank_str,
            float(item['opening_balance']),
            float(item['total_income']),
            float(item['total_expense']),
            float(item['balance']),
        ]
        for col, v in enumerate(vals, start=1):
            c = ws.cell(r, col, v)
            c.font = font_body
            c.border = border
            if col >= 3:
                c.number_format = '#,##0.00'
                c.alignment = Alignment(horizontal='right', vertical='center')
        r += 1

    comb_vals = [
        'รวมทั้งหมด (2 บัญชี)',
        '',
        float(fin_ctx['combined_opening']),
        float(fin_ctx['combined_income']),
        float(fin_ctx['combined_expense']),
        float(fin_ctx['combined_balance']),
    ]
    for col, v in enumerate(comb_vals, start=1):
        c = ws.cell(r, col, v)
        c.font = font_bold
        c.fill = fill_sum
        c.border = border
        if col >= 3:
            c.number_format = '#,##0.00'
            c.alignment = Alignment(horizontal='right', vertical='center')

    # ช่องลงชื่อครูที่ปรึกษาคนแรกคนเดียวท้ายรายงาน
    r += 2
    adv_name = (
        first_advisor.full_name.strip()
        if (first_advisor and (first_advisor.full_name or '').strip())
        else '............................................'
    )
    ws.merge_cells(start_row=r, start_column=4, end_row=r, end_column=6)
    ws.cell(r, 4, 'ลงชื่อ ......................................................').font = font_body
    ws.cell(r, 4).alignment = Alignment(horizontal='center', vertical='center')
    r += 1
    ws.merge_cells(start_row=r, start_column=4, end_row=r, end_column=6)
    ws.cell(r, 4, f'( {adv_name} )').font = font_bold
    ws.cell(r, 4).alignment = Alignment(horizontal='center', vertical='center')
    r += 1
    ws.merge_cells(start_row=r, start_column=4, end_row=r, end_column=6)
    ws.cell(r, 4, 'ครูที่ปรึกษา').font = font_body
    ws.cell(r, 4).alignment = Alignment(horizontal='center', vertical='center')

    # บีบลง 1 หน้าเมื่อความยาวเหมาะสม และปล่อยไหลหน้าใหม่อัตโนมัติเมื่อรายการทั้งปีมีจำนวนมาก
    ws.page_setup.fitToHeight = 1 if r <= 48 else 0

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


# =============================================================================
# 1. ฝั่ง Admin / ครูที่ปรึกษา ("ห้องของฉัน")
# =============================================================================
@_teacher_required
def homeroom_dashboard_view(request):
    setting, cur_yr, hr_cls, hr_code, students = get_homeroom_context_base()
    if request.method == 'POST' and hr_code:
        action = (request.POST.get('action') or '').strip()
        active_fields, required_fields, prof_map = _get_student_profiles_and_fields(students)

        if action == 'push_missing_photo_waitlist':
            targets = [st for st in students if not st.profile_photo]
            cnt = add_students_to_waitlist(
                targets,
                reason='ยังไม่อัปโหลดรูปประจำตัวในระบบ',
                source_type=HomeroomWaitlistEntry.SOURCE_PHOTO,
                room_code=hr_code,
                academic_year=cur_yr,
                actor=request.user,
                source_ref=f'photo_{cur_yr}',
            )
            messages.success(request, f'ส่งนักเรียนที่ยังไม่มีรูปประจำตัวเข้าว่าที่แล้ว {cnt} คน')
            return redirect('core:homeroom_dashboard')

        elif action == 'push_missing_profile_waitlist':
            targets = [st for st in students if not prof_map[st.id].is_completed(required_fields)]
            cnt = add_students_to_waitlist(
                targets,
                reason='ยังกรอกรายละเอียดส่วนตัวห้องของฉันไม่ครบถ้วน',
                source_type=HomeroomWaitlistEntry.SOURCE_PROFILE,
                room_code=hr_code,
                academic_year=cur_yr,
                actor=request.user,
                source_ref=f'profile_{cur_yr}',
            )
            messages.success(request, f'ส่งนักเรียนที่ยังกรอกข้อมูลส่วนตัวไม่ครบเข้าว่าที่แล้ว {cnt} คน')
            return redirect('core:homeroom_dashboard')

        elif action == 'push_poll_missing_waitlist':
            poll = get_object_or_404(HomeroomPoll, pk=_safe_int(request.POST.get('poll_id'), 0), room_code=hr_code)
            voted_ids = set(poll.votes.values_list('student_id', flat=True))
            targets = [st for st in students if st.id not in voted_ids]
            cnt = add_students_to_waitlist(
                targets,
                reason=f'ยังไม่ลงคะแนนเสียงหัวข้อ "{poll.title}"',
                source_type=HomeroomWaitlistEntry.SOURCE_POLL,
                room_code=hr_code,
                academic_year=cur_yr,
                actor=request.user,
                source_ref=f'poll_{poll.id}',
            )
            messages.success(request, f'ส่งผู้ยังไม่ลงคะแนน "{poll.title}" เข้าว่าที่แล้ว {cnt} คน')
            return redirect('core:homeroom_dashboard')

        elif action == 'push_group_missing_waitlist':
            gset = get_object_or_404(HomeroomWorkGroupSet, pk=_safe_int(request.POST.get('group_set_id'), 0), room_code=hr_code)
            joined_ids = set(
                HomeroomWorkGroupMember.objects.filter(group__group_set=gset).values_list('student_id', flat=True)
            )
            targets = [st for st in students if st.id not in joined_ids]
            cnt = add_students_to_waitlist(
                targets,
                reason=f'ยังไม่เข้ากลุ่มงาน "{gset.title}"',
                source_type=HomeroomWaitlistEntry.SOURCE_GROUP,
                room_code=hr_code,
                academic_year=cur_yr,
                actor=request.user,
                source_ref=f'group_{gset.id}',
            )
            messages.success(request, f'ส่งนักเรียนที่ยังไม่มีกลุ่มงาน "{gset.title}" เข้าว่าที่แล้ว {cnt} คน')
            return redirect('core:homeroom_dashboard')

        elif action == 'push_single_waitlist':
            st = get_object_or_404(User, pk=_safe_int(request.POST.get('student_id'), 0), role=User.ROLE_STUDENT)
            reason = (request.POST.get('reason') or 'ยังไม่ปฏิบัติภารกิจห้องของฉันให้เรียบร้อย').strip()
            src_type = (request.POST.get('source_type') or HomeroomWaitlistEntry.SOURCE_MANUAL).strip()
            add_students_to_waitlist(
                [st],
                reason=reason,
                source_type=src_type,
                room_code=hr_code,
                academic_year=cur_yr,
                actor=request.user,
                source_ref=(request.POST.get('source_ref') or '').strip(),
            )
            messages.success(request, f'ส่ง "{st.get_full_name()}" เข้าว่าที่แล้ว')
            return redirect('core:homeroom_dashboard')

        elif action == 'add_homeroom_task':
            title = (request.POST.get('title') or '').strip()
            if not title:
                messages.error(request, 'กรุณาระบุชื่อรายการงาน/กิจกรรม')
                return redirect('core:homeroom_dashboard')
            due_raw = (request.POST.get('due_date') or '').strip()
            due_dt = None
            if due_raw:
                try:
                    due_dt = date.fromisoformat(due_raw)
                except ValueError:
                    due_dt = None
            task = HomeroomTask.objects.create(
                academic_year=cur_yr,
                room_code=hr_code,
                title=title[:200],
                category=(request.POST.get('category') or 'งานห้อง').strip()[:50] or 'งานห้อง',
                description=(request.POST.get('description') or '').strip(),
                due_date=due_dt,
                created_by=request.user,
            )
            messages.success(request, f'เพิ่มรายการงาน "{task.title}" แล้ว')
            return redirect(f"{reverse('core:homeroom_dashboard')}?open_task={task.id}")

        elif action == 'update_homeroom_task':
            task = get_object_or_404(HomeroomTask, pk=_safe_int(request.POST.get('task_id'), 0), academic_year=cur_yr, room_code=hr_code)
            title = (request.POST.get('title') or '').strip()
            if title:
                task.title = title[:200]
            task.category = (request.POST.get('category') or task.category or 'งานห้อง').strip()[:50] or 'งานห้อง'
            task.description = (request.POST.get('description') or '').strip()
            due_raw = (request.POST.get('due_date') or '').strip()
            if due_raw:
                try:
                    task.due_date = date.fromisoformat(due_raw)
                except ValueError:
                    pass
            elif 'due_date' in request.POST:
                task.due_date = None
            task.save()
            messages.success(request, f'แก้ไขรายการงาน "{task.title}" เรียบร้อยแล้ว')
            return redirect(f"{reverse('core:homeroom_dashboard')}?open_task={task.id}")

        elif action == 'delete_homeroom_task':
            task = get_object_or_404(HomeroomTask, pk=_safe_int(request.POST.get('task_id'), 0), academic_year=cur_yr, room_code=hr_code)
            t_title = task.title
            task.delete()
            messages.info(request, f'ลบรายการงาน "{t_title}" แล้ว')
            return redirect('core:homeroom_dashboard')

        elif action == 'toggle_task_member_status':
            is_ajax = (request.POST.get('ajax') == '1')
            task = get_object_or_404(HomeroomTask, pk=_safe_int(request.POST.get('task_id'), 0), academic_year=cur_yr, room_code=hr_code)
            stu = get_object_or_404(User, pk=_safe_int(request.POST.get('student_id'), 0), role=User.ROLE_STUDENT, room_code=hr_code)
            st_obj, _ = HomeroomTaskStatus.objects.get_or_create(task=task, student=stu)
            if 'is_done' in request.POST:
                st_obj.is_done = (request.POST.get('is_done') == '1')
            elif 'note' not in request.POST:
                st_obj.is_done = not st_obj.is_done
            if 'note' in request.POST:
                st_obj.note = (request.POST.get('note') or '').strip()[:250]
            st_obj.save()
            done_cnt = task.statuses.filter(is_done=True).count()
            missing_cnt = max(0, len(students) - done_cnt)
            if is_ajax:
                return JsonResponse({
                    'ok': True,
                    'task_id': task.id,
                    'student_id': stu.id,
                    'is_done': st_obj.is_done,
                    'note': st_obj.note,
                    'done_count': done_cnt,
                    'missing_count': missing_cnt,
                    'total_students': len(students),
                })
            return redirect(f"{reverse('core:homeroom_dashboard')}?open_task={task.id}")

        elif action == 'bulk_task_status':
            task = get_object_or_404(HomeroomTask, pk=_safe_int(request.POST.get('task_id'), 0), academic_year=cur_yr, room_code=hr_code)
            mode = (request.POST.get('mode') or '').strip()
            target_done = (mode == 'all_done')
            for stu in students:
                st_obj, _ = HomeroomTaskStatus.objects.get_or_create(task=task, student=stu)
                if st_obj.is_done != target_done:
                    st_obj.is_done = target_done
                    st_obj.save(update_fields=['is_done', 'updated_at'])
            messages.success(request, f'อัปเดตสถานะทั้งห้องใน "{task.title}" เรียบร้อยแล้ว')
            return redirect(f"{reverse('core:homeroom_dashboard')}?open_task={task.id}")

        elif action == 'push_task_missing_waitlist':
            task = get_object_or_404(HomeroomTask, pk=_safe_int(request.POST.get('task_id'), 0), academic_year=cur_yr, room_code=hr_code)
            done_ids = set(task.statuses.filter(is_done=True).values_list('student_id', flat=True))
            targets = [st for st in students if st.id not in done_ids]
            cnt = add_students_to_waitlist(
                targets,
                reason=f'ยังไม่เสร็จสิ้นงาน "{task.title}"',
                source_type=HomeroomWaitlistEntry.SOURCE_MANUAL,
                room_code=hr_code,
                academic_year=cur_yr,
                actor=request.user,
                source_ref=f'task_{task.id}',
            )
            messages.success(request, f'ส่งผู้ค้างงาน "{task.title}" เข้าว่าที่แล้ว {cnt} คน')
            return redirect(f"{reverse('core:homeroom_dashboard')}?open_task={task.id}")

        elif action == 'dash_add_today_duty':
            today_d = timezone.localdate()
            stu = get_object_or_404(User, pk=_safe_int(request.POST.get('student_id'), 0), role=User.ROLE_STUDENT, room_code=hr_code)
            existing = HomeroomDutyAssignment.objects.filter(
                academic_year=cur_yr, room_code=hr_code, duty_date=today_d, student=stu
            ).first()
            if not existing:
                max_slot = HomeroomDutyAssignment.objects.filter(
                    academic_year=cur_yr, room_code=hr_code, duty_date=today_d
                ).aggregate(m=Max('slot_no'))['m'] or 0
                HomeroomDutyAssignment.objects.create(
                    academic_year=cur_yr,
                    room_code=hr_code,
                    duty_date=today_d,
                    student=stu,
                    slot_no=max_slot + 1,
                )
                messages.success(request, f'เพิ่ม "{stu.get_full_name()}" เข้าเวรประจำวันวันนี้แล้ว')
            return redirect('core:homeroom_dashboard')

        elif action == 'dash_toggle_today_duty':
            d_obj = get_object_or_404(HomeroomDutyAssignment, pk=_safe_int(request.POST.get('duty_id'), 0), academic_year=cur_yr, room_code=hr_code)
            d_obj.is_completed = not d_obj.is_completed
            d_obj.save(update_fields=['is_completed'])
            return redirect('core:homeroom_dashboard')

        elif action == 'dash_remove_today_duty':
            d_obj = get_object_or_404(HomeroomDutyAssignment, pk=_safe_int(request.POST.get('duty_id'), 0), academic_year=cur_yr, room_code=hr_code)
            d_name = d_obj.student.get_full_name()
            d_obj.delete()
            messages.info(request, f'นำ "{d_name}" ออกจากเวรประจำวันวันนี้แล้ว')
            return redirect('core:homeroom_dashboard')

        elif action == 'add_homeroom_announcement':
            title = (request.POST.get('title') or '').strip()[:200]
            body = (request.POST.get('body') or '').strip()
            badge_color = (request.POST.get('badge_color') or HomeroomAnnouncement.BADGE_PRIMARY).strip()
            if badge_color not in dict(HomeroomAnnouncement.BADGE_CHOICES):
                badge_color = HomeroomAnnouncement.BADGE_PRIMARY
            exp_raw = (request.POST.get('expires_at') or '').strip()
            exp_dt = None
            if exp_raw:
                try:
                    exp_dt = date.fromisoformat(exp_raw)
                except ValueError:
                    exp_dt = None
            if not title:
                messages.error(request, 'กรุณาระบุหัวข้อประกาศประจำห้อง')
                return redirect('core:homeroom_dashboard')
            ann = HomeroomAnnouncement.objects.create(
                academic_year=cur_yr,
                room_code=hr_code,
                title=title,
                body=body,
                badge_color=badge_color,
                is_pinned=(request.POST.get('is_pinned', '1') == '1'),
                is_active=True,
                expires_at=exp_dt,
                created_by=request.user,
            )
            log_homeroom_audit(
                cur_yr, hr_code, HomeroomAuditLog.MODULE_SETTINGS,
                'add_homeroom_announcement',
                f'สร้างประกาศประจำห้อง "{ann.title}"',
                actor=request.user,
            )
            messages.success(request, f'เผยแพร่ประกาศ "{ann.title}" บนแดชบอร์ดนักเรียนแล้ว')
            return redirect('core:homeroom_dashboard')

        elif action == 'toggle_homeroom_announcement_pin':
            ann = get_object_or_404(HomeroomAnnouncement, pk=_safe_int(request.POST.get('announcement_id'), 0), academic_year=cur_yr, room_code=hr_code)
            ann.is_pinned = not ann.is_pinned
            ann.save(update_fields=['is_pinned'])
            return redirect('core:homeroom_dashboard')

        elif action == 'toggle_homeroom_announcement_active':
            ann = get_object_or_404(HomeroomAnnouncement, pk=_safe_int(request.POST.get('announcement_id'), 0), academic_year=cur_yr, room_code=hr_code)
            ann.is_active = not ann.is_active
            ann.save(update_fields=['is_active'])
            return redirect('core:homeroom_dashboard')

        elif action == 'delete_homeroom_announcement':
            ann = get_object_or_404(HomeroomAnnouncement, pk=_safe_int(request.POST.get('announcement_id'), 0), academic_year=cur_yr, room_code=hr_code)
            t_ann = ann.title
            ann.delete()
            log_homeroom_audit(
                cur_yr, hr_code, HomeroomAuditLog.MODULE_SETTINGS,
                'delete_homeroom_announcement',
                f'ลบประกาศประจำห้อง "{t_ann}"',
                actor=request.user,
            )
            messages.info(request, f'ลบประกาศ "{t_ann}" แล้ว')
            return redirect('core:homeroom_dashboard')

    active_fields, required_fields, prof_map = _get_student_profiles_and_fields(students)
    missing_photo_students = [st for st in students if not st.profile_photo]
    missing_profile_students = [st for st in students if not prof_map[st.id].is_completed(required_fields)]

    polls_summary = []
    for poll in HomeroomPoll.objects.filter(academic_year=cur_yr, room_code=hr_code).order_by('-created_at', '-id')[:6]:
        voted_ids = set(poll.votes.values_list('student_id', flat=True))
        missing = [st for st in students if st.id not in voted_ids]
        poll_lines = [f'แจ้งลงคะแนนเสียง "{poll.title}" (ยังไม่ลงคะแนน {len(missing)} คน):'] + [
            f'{i}. เลขที่ {st.class_number or "-"} {st.get_full_name()}' for i, st in enumerate(missing, start=1)
        ]
        polls_summary.append({
            'poll': poll,
            'voted_count': len(voted_ids),
            'missing_students': missing,
            'line_missing_text': '\n'.join(poll_lines),
        })

    groups_summary = []
    for gset in HomeroomWorkGroupSet.objects.filter(academic_year=cur_yr, room_code=hr_code).order_by('-created_at', '-id')[:6]:
        joined_ids = set(HomeroomWorkGroupMember.objects.filter(group__group_set=gset).values_list('student_id', flat=True))
        missing = [st for st in students if st.id not in joined_ids]
        groups_summary.append({'group_set': gset, 'joined_count': len(joined_ids), 'missing_students': missing})

    today = timezone.localdate()
    today_duties = list(
        HomeroomDutyAssignment.objects.filter(academic_year=cur_yr, room_code=hr_code, duty_date=today)
        .select_related('student')
        .order_by('slot_no', 'student__class_number')
    )
    today_duty_student_ids = {d.student_id for d in today_duties}
    room_lbl = hr_cls.name if hr_cls else hr_code
    today_duty_lines = [f'เวรประจำวันวันนี้ ({today.strftime("%d/%m/%Y")}) ห้อง {room_lbl}']
    if today_duties:
        for i, d_item in enumerate(today_duties, start=1):
            today_duty_lines.append(f'{i}. เลขที่ {d_item.student.class_number or "-"} {d_item.student.get_full_name()}')
    else:
        today_duty_lines.append('ไม่มีรายการเวรวันนี้')
    line_today_duty_text = '\n'.join(today_duty_lines)
    line_missing_photo_text = '\n'.join(
        [f'แจ้งอัปโหลดรูปประจำตัว ห้อง {room_lbl} (ค้าง {len(missing_photo_students)} คน):']
        + [f'{i}. เลขที่ {st.class_number or "-"} {st.get_full_name()}' for i, st in enumerate(missing_photo_students, start=1)]
    )
    line_missing_profile_text = '\n'.join(
        [f'แจ้งกรอกรายละเอียดส่วนตัว ห้อง {room_lbl} (ค้าง {len(missing_profile_students)} คน):']
        + [f'{i}. เลขที่ {st.class_number or "-"} {st.get_full_name()}' for i, st in enumerate(missing_profile_students, start=1)]
    )

    tasks_data = []
    total_stu_count = len(students)
    for task in HomeroomTask.objects.filter(academic_year=cur_yr, room_code=hr_code).prefetch_related('statuses'):
        status_map = {st_rec.student_id: st_rec for st_rec in task.statuses.all()}
        member_rows = []
        done_cnt = 0
        missing_task_students = []
        for st in students:
            rec = status_map.get(st.id)
            is_done = bool(rec and rec.is_done)
            note = rec.note if rec else ''
            if is_done:
                done_cnt += 1
            else:
                missing_task_students.append(st)
            member_rows.append({
                'student': st,
                'nickname': prof_map[st.id].nickname,
                'is_done': is_done,
                'note': note,
            })
        pct = round((done_cnt / total_stu_count) * 100.0, 1) if total_stu_count else 0.0
        task_lines = [f'แจ้งติดตามงาน "{task.title}" ห้อง {room_lbl} (ค้าง {len(missing_task_students)} คน):'] + [
            f'{i}. เลขที่ {st.class_number or "-"} {st.get_full_name()}' for i, st in enumerate(missing_task_students, start=1)
        ]
        tasks_data.append({
            'task': task,
            'member_rows': member_rows,
            'done_count': done_cnt,
            'missing_students': missing_task_students,
            'missing_count': len(missing_task_students),
            'progress_pct': pct,
            'line_missing_text': '\n'.join(task_lines),
        })

    pending_waitlist_count = HomeroomWaitlistEntry.objects.filter(
        academic_year=cur_yr, room_code=hr_code, is_resolved=False
    ).count()
    announcements = (
        list(HomeroomAnnouncement.objects.filter(academic_year=cur_yr, room_code=hr_code))
        if hr_code else []
    )
    for ann in announcements:
        ann_lines = [f'[{ann.get_badge_color_display()}] {ann.title}']
        if ann.body:
            ann_lines.append(ann.body)
        ann.line_copy_text = '\n'.join(ann_lines)

    return render(request, 'homeroom/dashboard.html', {
        'hr_cls': hr_cls,
        'hr_code': hr_code,
        'students': students,
        'total_students': total_stu_count,
        'missing_photo_students': missing_photo_students,
        'missing_profile_students': missing_profile_students,
        'line_today_duty_text': line_today_duty_text,
        'line_missing_photo_text': line_missing_photo_text,
        'line_missing_profile_text': line_missing_profile_text,
        'polls_summary': polls_summary,
        'groups_summary': groups_summary,
        'today': today,
        'today_duties': today_duties,
        'today_duty_student_ids': today_duty_student_ids,
        'tasks_data': tasks_data,
        'total_tasks_count': len(tasks_data),
        'open_task_id': _safe_int(request.GET.get('open_task'), 0),
        'pending_waitlist_count': pending_waitlist_count,
        'announcements': announcements,
        'announcement_badge_choices': HomeroomAnnouncement.BADGE_CHOICES,
    })


@_teacher_required
def homeroom_polls_view(request):
    setting, cur_yr, hr_cls, hr_code, students = get_homeroom_context_base()
    if request.method == 'POST' and hr_code:
        action = (request.POST.get('action') or '').strip()

        if action == 'create_poll':
            title = (request.POST.get('title') or '').strip()
            if not title:
                messages.error(request, 'กรุณาระบุหัวข้อการลงคะแนนเสียง')
                return redirect('core:homeroom_polls')
            poll = HomeroomPoll.objects.create(
                academic_year=cur_yr,
                room_code=hr_code,
                title=title[:250],
                description=(request.POST.get('description') or '').strip(),
                image=request.FILES.get('poll_image'),
                allow_multiple=(request.POST.get('allow_multiple') == '1'),
                is_open=True,
                created_by=request.user,
            )
            slots = request.POST.getlist('opt_slot')
            if slots:
                opt_ord = 0
                for slot in slots:
                    txt = (request.POST.get(f'opt_text_{slot}') or '').strip()
                    img = request.FILES.get(f'opt_image_{slot}')
                    if not txt and not img:
                        continue
                    opt_ord += 1
                    HomeroomPollOption.objects.create(
                        poll=poll,
                        order_no=opt_ord,
                        text=(txt or f'ตัวเลือกที่ {opt_ord}')[:250],
                        image=img,
                    )
            else:
                for idx, txt in enumerate(request.POST.getlist('option_texts'), start=1):
                    if txt.strip():
                        HomeroomPollOption.objects.create(poll=poll, order_no=idx, text=txt.strip()[:250])
            messages.success(request, f'สร้างแบบลงคะแนนเสียง "{poll.title}" เรียบร้อยแล้ว')
            return redirect('core:homeroom_polls')

        elif action == 'toggle_poll_open':
            poll = get_object_or_404(HomeroomPoll, pk=_safe_int(request.POST.get('poll_id'), 0), room_code=hr_code)
            poll.is_open = not poll.is_open
            poll.save(update_fields=['is_open'])
            messages.info(request, f'{"เปิด" if poll.is_open else "ปิด"}รับลงคะแนน "{poll.title}" แล้ว')
            return redirect('core:homeroom_polls')

        elif action == 'delete_poll':
            poll = get_object_or_404(HomeroomPoll, pk=_safe_int(request.POST.get('poll_id'), 0), room_code=hr_code)
            t = poll.title
            poll.delete()
            messages.info(request, f'ลบแบบลงคะแนนเสียง "{t}" แล้ว')
            return redirect('core:homeroom_polls')

        elif action == 'push_poll_nonvoters_waitlist':
            poll = get_object_or_404(HomeroomPoll, pk=_safe_int(request.POST.get('poll_id'), 0), room_code=hr_code)
            voted_ids = set(poll.votes.values_list('student_id', flat=True))
            targets = [st for st in students if st.id not in voted_ids]
            cnt = add_students_to_waitlist(
                targets,
                reason=f'ยังไม่ลงคะแนนเสียง "{poll.title}"',
                source_type=HomeroomWaitlistEntry.SOURCE_POLL,
                room_code=hr_code,
                academic_year=cur_yr,
                actor=request.user,
                source_ref=f'poll_{poll.id}',
            )
            messages.success(request, f'ส่งผู้ยังไม่ลงคะแนนจำนวน {cnt} คน เข้าว่าที่เรียบร้อยแล้ว')
            return redirect('core:homeroom_polls')

        elif action == 'push_single_waitlist':
            poll = get_object_or_404(HomeroomPoll, pk=_safe_int(request.POST.get('poll_id'), 0), room_code=hr_code)
            sid_raw = (request.POST.get('student_id') or '').strip()
            stu = User.objects.filter(role=User.ROLE_STUDENT, academic_year=cur_yr, room_code=hr_code).filter(
                pk=int(sid_raw) if sid_raw.isdigit() and User.objects.filter(pk=int(sid_raw)).exists() else -1
            ).first()
            if not stu:
                stu = User.objects.filter(role=User.ROLE_STUDENT, academic_year=cur_yr, room_code=hr_code, student_id=sid_raw).first()
            if not stu:
                messages.error(request, 'ไม่พบนักเรียนจากเลขประจำตัวที่ระบุ')
                return redirect('core:homeroom_polls')
            reason = (request.POST.get('reason') or f'ยังไม่ลงคะแนนเสียง "{poll.title}"').strip()
            add_students_to_waitlist(
                [stu],
                reason=reason,
                source_type=HomeroomWaitlistEntry.SOURCE_POLL,
                room_code=hr_code,
                academic_year=cur_yr,
                actor=request.user,
                source_ref=f'poll_{poll.id}_stu_{stu.id}',
            )
            messages.success(request, f'นำเลขประจำตัว {stu.student_id} ({stu.get_full_name()}) เข้าว่าที่เรียบร้อยแล้ว')
            return redirect('core:homeroom_polls')

    polls_data = []
    for poll in HomeroomPoll.objects.filter(academic_year=cur_yr, room_code=hr_code).prefetch_related('options', 'votes__student'):
        opts = list(poll.options.all())
        all_votes = list(poll.votes.select_related('student', 'option').all())
        voter_ids = {v.student_id for v in all_votes}
        total_voters = len(voter_ids)
        opt_rows = []
        for opt in opts:
            v_list = [v.student for v in all_votes if v.option_id == opt.id]
            pct = round((len(v_list) / total_voters) * 100.0, 1) if total_voters else 0.0
            opt_rows.append({'option': opt, 'count': len(v_list), 'percent': pct, 'voters': v_list})
        non_voters = [st for st in students if st.id not in voter_ids]
        polls_data.append({
            'poll': poll,
            'option_rows': opt_rows,
            'total_voters': total_voters,
            'non_voters': non_voters,
        })

    return render(request, 'homeroom/polls.html', {
        'hr_cls': hr_cls,
        'hr_code': hr_code,
        'students': students,
        'polls_data': polls_data,
    })


def _parse_waitlist_student_tokens(raw_text, students):
    """แยกเลขประจำตัว/เลขที่จากข้อความ (รองรับขึ้นบรรทัดใหม่ ช่องว่าง จุลภาค) คืน (matched_students, missing_tokens)"""
    tokens = [t.strip() for t in re.split(r'[\s,;]+', (raw_text or '').strip()) if t.strip()]
    by_sid = {str(st.student_id or '').strip(): st for st in students if st.student_id}
    by_num = {str(st.class_number): st for st in students if st.class_number}
    matched = []
    matched_ids = set()
    missing = []
    missing_seen = set()
    for tok in tokens:
        st = by_sid.get(tok) or by_num.get(tok)
        if st:
            if st.id not in matched_ids:
                matched.append(st)
                matched_ids.add(st.id)
        else:
            if tok not in missing_seen:
                missing.append(tok)
                missing_seen.add(tok)
    return matched, missing


WAITLIST_HEADER_ALIASES = {
    'เลขประจำตัว': 'student_id',
    'เลขประจำตัวนักเรียน': 'student_id',
    'รหัสนักเรียน': 'student_id',
    'รหัสประจำตัว': 'student_id',
    'รหัสประจำตัวนักเรียน': 'student_id',
    'รหัส': 'student_id',
    'student_id': 'student_id',
    'studentid': 'student_id',
    'id': 'student_id',
    'เลขที่': 'class_number',
    'ลำดับ': 'class_number',
    'class_number': 'class_number',
    'no': 'class_number',
    'no.': 'class_number',
    'เหตุผล': 'reason',
    'เหตุผลที่เข้าว่าที่': 'reason',
    'สาเหตุ': 'reason',
    'รายการ': 'reason',
    'หมายเหตุ': 'reason',
    'reason': 'reason',
    'note': 'reason',
    'ชื่อ-นามสกุล': '_ignored_ref',
    'ชื่อ - นามสกุล': '_ignored_ref',
    'ชื่อ นามสกุล': '_ignored_ref',
    'ชื่อ-สกุล': '_ignored_ref',
    'ชื่อ': '_ignored_ref',
    'full_name': '_ignored_ref',
    'fullname': '_ignored_ref',
    'name': '_ignored_ref',
}
_WAITLIST_COMPACT_ALIASES = {
    re.sub(r'[\s_\-]+', '', k.lower()): v for k, v in WAITLIST_HEADER_ALIASES.items()
}


def _resolve_waitlist_header(raw_header):
    norm = normalize_header_text(raw_header)
    if not norm:
        return None
    if norm in WAITLIST_HEADER_ALIASES:
        return WAITLIST_HEADER_ALIASES[norm]
    stripped = re.sub(r'\s*[\(\[].*?[\)\]]', '', norm).strip()
    if stripped in WAITLIST_HEADER_ALIASES:
        return WAITLIST_HEADER_ALIASES[stripped]
    compact = re.sub(r'[\s_\-]+', '', stripped)
    return _WAITLIST_COMPACT_ALIASES.get(compact)


def build_homeroom_waitlist_template_data(students=None):
    """สร้างหัวตารางและแถวตัวอย่าง/รายชื่อนักเรียนสำหรับ Template นำเข้าว่าที่"""
    headers = ['เลขประจำตัว', 'ชื่อ-นามสกุล (อ้างอิง)', 'เหตุผล']
    rows = []
    for st in (students or []):
        sid = (getattr(st, 'student_id', '') or '').strip()
        if sid:
            rows.append([sid, st.get_full_name(), ''])
    if not rows:
        rows = [
            ['51401', 'ตัวอย่าง นักเรียน 1', 'ไม่ส่งงาน'],
            ['51402', 'ตัวอย่าง นักเรียน 2', 'มาสาย'],
        ]
    return headers, rows


@_teacher_required
def homeroom_waitlist_template_view(request):
    """ดาวน์โหลด Template สำหรับนำเข้ารายชื่อนักเรียนเข้าว่าที่ (.xlsx / .csv)"""
    setting, cur_yr, hr_cls, hr_code, students = get_homeroom_context_base()
    headers, rows = build_homeroom_waitlist_template_data(students)
    fmt = (request.GET.get('fmt') or 'xlsx').strip().lower()
    room_slug = hr_code or 'homeroom'
    if fmt == 'csv':
        return csv_template_response(headers, rows, f'template_waitlist_{room_slug}_{cur_yr}.csv')
    guide_headers = ['ชื่อหัวตาราง (ภาษาไทย)', 'ชื่อหัวตาราง (ภาษาอังกฤษ)', 'บังคับ', 'คำอธิบาย', 'ตัวอย่าง']
    guide_rows = [
        ['เลขประจำตัว', 'student_id', 'บังคับ (หรือใช้ เลขที่)', 'เลขประจำตัวนักเรียน 5 หลักในห้องเรียน', '51401'],
        ['เลขที่', 'class_number', 'ทางเลือกแทนเลขประจำตัว', 'เลขที่ในห้องเรียน (กรณีไม่มีคอลัมน์เลขประจำตัว)', '1'],
        ['เหตุผล', 'reason', 'แนะนำ', 'ระบุเหตุผลเฉพาะนักเรียนที่ต้องการส่งเข้าว่าที่ (แถวที่เว้นว่างจะถูกข้ามอัตโนมัติ)', 'ไม่ส่งงาน'],
        ['ชื่อ-นามสกุล (อ้างอิง)', 'full_name', 'อ้างอิง', 'ใช้ดูอ้างอิงเท่านั้น ระบบจับคู่จากเลขประจำตัวหรือเลขที่', 'นายสรวิชญ์ ชนะชาญชัย'],
        ['การเรียงลำดับคอลัมน์', 'Column Order', 'หมายเหตุ', 'ไม่จำเป็นต้องเรียงลำดับคอลัมน์ตามไฟล์ตัวอย่าง ระบบตรวจสอบตามชื่อหัวข้อคอลัมน์อัตโนมัติ', 'สลับคอลัมน์ได้อิสระ'],
    ]
    wb = build_workbook([
        ('รายชื่อเข้าว่าที่', headers, rows),
        ('คำอธิบายการกรอกข้อมูล', guide_headers, guide_rows),
    ])
    return workbook_response(wb, f'template_waitlist_{room_slug}_{cur_yr}.xlsx')


def parse_waitlist_import_file(uploaded_file, students, default_reason=''):
    """อ่านไฟล์ Excel/CSV สำหรับนำเข้าว่าที่ (ตรวจสอบตามชื่อหัวข้อคอลัมน์ ไม่บังคับลำดับคอลัมน์)"""
    try:
        rows = load_tabular_rows(uploaded_file)
    except ValueError as ex:
        return [], [], {'error': str(ex), 'matched_columns': []}

    non_empty = [
        tuple(_clean_csv_cell(_clean_excel_val(c)) for c in row)
        for row in (rows or [])
        if row is not None and any(_clean_csv_cell(_clean_excel_val(c)) != '' for c in row)
    ]
    if not non_empty:
        return [], [], {'error': 'ไฟล์ไม่มีข้อมูล', 'matched_columns': []}

    header_pos = None
    header_resolved = []
    for pos, row in enumerate(non_empty[:5]):
        resolved = [_resolve_waitlist_header(c) for c in row]
        canon_set = {k for k in resolved if k and not k.startswith('_')}
        if 'student_id' in canon_set or 'class_number' in canon_set:
            header_pos = pos
            header_resolved = resolved
            break

    if header_pos is None:
        return [], [], {
            'error': 'ไม่พบหัวข้อคอลัมน์ระบุตัวนักเรียน ("เลขประจำตัว" หรือ "เลขที่") ในแถวหัวตาราง (สามารถสลับลำดับคอลัมน์ได้)',
            'matched_columns': [],
        }

    header_row = non_empty[header_pos]
    col_map = {}
    matched_columns = []
    for i, raw_h in enumerate(header_row):
        canon = header_resolved[i] if i < len(header_resolved) else None
        if canon and not canon.startswith('_') and canon not in col_map:
            col_map[canon] = i
            matched_columns.append({'header': raw_h, 'field': canon})

    has_reason_col = 'reason' in col_map
    fallback_reason = (default_reason or '').strip()
    if not has_reason_col and not fallback_reason:
        return [], [], {
            'error': 'ไฟล์ไม่มีคอลัมน์ "เหตุผล" กรุณาระบุเหตุผลสำรองในฟอร์มหรือเพิ่มคอลัมน์เหตุผลในไฟล์',
            'matched_columns': matched_columns,
        }

    by_sid = {str(st.student_id or '').strip(): st for st in students if st.student_id}
    by_num = {str(st.class_number): st for st in students if st.class_number}
    entries_to_add = []
    missing_tokens = []
    missing_seen = set()

    for row in non_empty[header_pos + 1:]:
        sid_raw = ''
        if 'student_id' in col_map and col_map['student_id'] < len(row):
            sid_raw = _clean_excel_val(row[col_map['student_id']]).replace(' ', '')
            if sid_raw.lower().startswith('s') and sid_raw[1:].isdigit():
                sid_raw = sid_raw[1:]
        num_raw = ''
        if 'class_number' in col_map and col_map['class_number'] < len(row):
            num_raw = _clean_excel_val(row[col_map['class_number']]).replace(' ', '')

        row_reason = ''
        if has_reason_col and col_map['reason'] < len(row):
            row_reason = _clean_csv_cell(row[col_map['reason']])

        if has_reason_col:
            if not row_reason:
                continue
            eff_reason = row_reason[:300]
        else:
            eff_reason = fallback_reason[:300]

        ident_token = sid_raw or num_raw
        if not ident_token:
            continue

        st = by_sid.get(sid_raw) if sid_raw else None
        if not st and num_raw:
            st = by_num.get(num_raw)

        if st:
            entries_to_add.append((st, eff_reason))
        elif ident_token not in missing_seen:
            missing_tokens.append(ident_token)
            missing_seen.add(ident_token)

    return entries_to_add, missing_tokens, {'error': '', 'matched_columns': matched_columns}


@_teacher_required
def homeroom_waitlist_view(request):
    setting, cur_yr, hr_cls, hr_code, students = get_homeroom_context_base()

    def _wl_redir(student_id=None):
        base = reverse('core:homeroom_waitlist')
        if student_id:
            return redirect(f'{base}?open={student_id}')
        return redirect(base)

    if request.method == 'POST' and hr_code:
        action = (request.POST.get('action') or '').strip()

        if action == 'validate_waitlist_student_ids':
            raw_text = (request.POST.get('student_ids_text') or '').strip()
            matched, missing = _parse_waitlist_student_tokens(raw_text, students)
            return JsonResponse({
                'ok': True,
                'matched': [
                    {
                        'id': st.id,
                        'student_id': st.student_id or '',
                        'class_number': st.class_number,
                        'name': st.get_full_name(),
                    }
                    for st in matched
                ],
                'missing': missing,
            })

        if action == 'add_waitlist_entry':
            reason = (request.POST.get('reason') or '').strip()
            if not reason:
                messages.error(request, 'กรุณาระบุเหตุผลที่นำรายชื่อเข้าว่าที่')
                return _wl_redir()
            picked_ids = {int(x) for x in request.POST.getlist('student_ids') if str(x).isdigit()}
            raw_text = (request.POST.get('student_ids_text') or '').strip()
            matched_from_text, missing_tokens = _parse_waitlist_student_tokens(raw_text, students)
            for st in matched_from_text:
                picked_ids.add(st.id)
            targets = [st for st in students if st.id in picked_ids]

            if missing_tokens and request.POST.get('confirm_missing') != '1':
                request.session['wl_import_draft'] = {
                    'student_ids_text': raw_text,
                    'reason': reason,
                    'missing_tokens': missing_tokens,
                    'matched_count': len(targets),
                }
                messages.warning(
                    request,
                    f'ไม่พบเลขประจำตัว/เลขที่ในห้อง: {", ".join(missing_tokens)} (พบตรงกัน {len(targets)} คน) — กรุณาตรวจสอบหรือยืนยันก่อนนำเข้า',
                )
                return _wl_redir()

            request.session.pop('wl_import_draft', None)
            cnt = add_students_to_waitlist(
                targets,
                reason=reason,
                source_type=HomeroomWaitlistEntry.SOURCE_MANUAL,
                room_code=hr_code,
                academic_year=cur_yr,
                actor=request.user,
            )
            if cnt:
                log_homeroom_audit(
                    cur_yr, hr_code, HomeroomAuditLog.MODULE_WAITLIST,
                    'add_waitlist_entry',
                    f'เพิ่มรายชื่อเข้าว่าที่ {cnt} คน',
                    detail=f'เหตุผล: {reason}',
                    actor=request.user,
                )
            messages.success(request, f'เพิ่มรายชื่อเข้าว่าที่แล้ว {cnt} คน พร้อมบันทึกเหตุผลเรียบร้อย')
            return _wl_redir()

        elif action == 'import_waitlist_file':
            up_file = request.FILES.get('waitlist_file')
            default_reason = (request.POST.get('default_reason') or '').strip()
            if not up_file:
                messages.warning(request, 'กรุณาเลือกไฟล์ .xlsx / .xlsm / .csv ก่อนนำเข้า')
                return _wl_redir()
            entries_to_add, missing_tokens, meta = parse_waitlist_import_file(
                up_file, students, default_reason=default_reason,
            )
            if meta.get('error'):
                messages.error(request, meta['error'])
                return _wl_redir()
            total_added = 0
            for st, eff_reason in entries_to_add:
                total_added += add_students_to_waitlist(
                    [st],
                    reason=eff_reason,
                    source_type=HomeroomWaitlistEntry.SOURCE_MANUAL,
                    room_code=hr_code,
                    academic_year=cur_yr,
                    actor=request.user,
                )
            if total_added:
                log_homeroom_audit(
                    cur_yr, hr_code, HomeroomAuditLog.MODULE_WAITLIST,
                    'import_waitlist_file',
                    f'นำเข้าไฟล์รายชื่อเข้าว่าที่ {total_added} คน',
                    actor=request.user,
                )
            if missing_tokens:
                messages.warning(
                    request,
                    f'นำเข้าจากไฟล์แล้ว {total_added} รายการ (ไม่พบในห้อง {len(missing_tokens)} รหัส: {", ".join(missing_tokens[:10])})',
                )
            elif total_added:
                messages.success(request, f'นำเข้าจากไฟล์เข้าว่าที่แล้ว {total_added} รายการเรียบร้อย')
            else:
                messages.info(request, 'ไม่พบแถวที่ระบุเหตุผลหรือรายชื่อสำหรับนำเข้าในไฟล์')
            return _wl_redir()

        elif action == 'assign_waitlist_duty':
            entry = get_object_or_404(HomeroomWaitlistEntry, pk=_safe_int(request.POST.get('entry_id'), 0), room_code=hr_code)
            if entry.is_resolved:
                messages.warning(request, 'รายการนี้ถูกมอบหมายหน้าที่ไปแล้ว กรุณาใช้ปุ่มแก้ไข (หากยังไม่ถูกแทนที่)')
                return _wl_redir(entry.student_id)
            duty = HomeroomWaitlistDuty.objects.filter(pk=_safe_int(request.POST.get('duty_id'), 0)).first()
            note = (request.POST.get('assigned_duty_note') or '').strip()
            assign_mode = (request.POST.get('assign_mode') or 'replace').strip()
            if not duty and not note:
                messages.warning(request, 'กรุณาเลือกหน้าที่ในว่าที่ หรือระบุรายละเอียดงาน')
                return _wl_redir(entry.student_id)
            if duty:
                _, deducted = assign_student_position_and_deduct_waitlist(
                    entry.student, duty, hr_code, cur_yr,
                    actor=request.user, assign_mode=assign_mode, note=note, primary_entry=entry,
                )
                mode_lbl = 'เพิ่มในตำแหน่งนี้' if assign_mode == 'add' else 'แทนที่ตำแหน่งเดิม'
                cost_msg = f' (ลดว่าที่ {deducted} รายการ ตามเกณฑ์ใช้ {max(1, int(duty.waitlist_cost or 1))} ว่าที่)' if deducted else ''
                log_homeroom_audit(
                    cur_yr, hr_code, HomeroomAuditLog.MODULE_WAITLIST,
                    'assign_waitlist_duty',
                    f'มอบหมายตำแหน่ง "{duty.name}" ({mode_lbl}) ให้ {entry.student.get_full_name()} (ลด {deducted} ว่าที่)',
                    actor=request.user,
                )
                messages.success(
                    request,
                    f'กำหนดตำแหน่ง "{duty.name}" ({mode_lbl}) ให้ "{entry.student.get_full_name()}" แล้ว{cost_msg} (คงประวัติเหตุผลเดิมไว้ครบถ้วน)',
                )
            else:
                entry.assigned_duty_note = note[:300]
                entry.assigned_at = timezone.now()
                entry.is_resolved = True
                entry.save(update_fields=['assigned_duty_note', 'assigned_at', 'is_resolved'])
                log_homeroom_audit(
                    cur_yr, hr_code, HomeroomAuditLog.MODULE_WAITLIST,
                    'assign_waitlist_duty',
                    f'มอบหมายงาน "{note[:80]}" ให้ {entry.student.get_full_name()}',
                    actor=request.user,
                )
                messages.success(request, f'กำหนดหน้าที่ให้ "{entry.student.get_full_name()}" แล้ว (คงประวัติเหตุผลเดิมไว้ครบถ้วน)')
            return _wl_redir(entry.student_id)

        elif action == 'edit_waitlist_duty':
            entry = get_object_or_404(HomeroomWaitlistEntry, pk=_safe_int(request.POST.get('entry_id'), 0), room_code=hr_code)
            if not entry.is_resolved:
                messages.warning(request, 'รายการนี้ยังไม่ได้มอบหมายหน้าที่')
                return _wl_redir(entry.student_id)
            duty = HomeroomWaitlistDuty.objects.filter(pk=_safe_int(request.POST.get('duty_id'), 0)).first()
            note = (request.POST.get('assigned_duty_note') or '').strip()
            assign_mode = (request.POST.get('assign_mode') or 'replace').strip()
            if not duty and not note:
                messages.warning(request, 'กรุณาเลือกหน้าที่ในว่าที่ หรือระบุรายละเอียดงาน')
                return _wl_redir(entry.student_id)
            ok, msg = edit_waitlist_assignment(
                entry, duty, hr_code, cur_yr,
                actor=request.user, assign_mode=assign_mode, note=note,
            )
            if ok:
                messages.success(request, msg)
            else:
                messages.error(request, msg)
            return _wl_redir(entry.student_id)

        elif action == 'assign_position':
            st = get_object_or_404(User, pk=_safe_int(request.POST.get('student_id'), 0), role=User.ROLE_STUDENT, room_code=hr_code)
            duty = get_object_or_404(HomeroomWaitlistDuty, pk=_safe_int(request.POST.get('duty_id'), 0), is_active=True)
            assign_mode = (request.POST.get('assign_mode') or 'replace').strip()
            note = (request.POST.get('note') or '').strip()
            _, deducted = assign_student_position_and_deduct_waitlist(
                st, duty, hr_code, cur_yr,
                actor=request.user, assign_mode=assign_mode, note=note, primary_entry=None,
            )
            mode_lbl = 'เพิ่มในตำแหน่งนี้' if assign_mode == 'add' else 'แทนที่ตำแหน่งเดิม'
            cost_msg = f' และลดว่าที่ {deducted} รายการ' if deducted else ''
            messages.success(request, f'มอบหมายตำแหน่ง "{duty.name}" ({mode_lbl}) ให้ "{st.get_full_name()}" แล้ว{cost_msg}')
            return _wl_redir(st.id)

        elif action == 'remove_position_holder':
            holder = get_object_or_404(HomeroomPositionHolder, pk=_safe_int(request.POST.get('holder_id'), 0), room_code=hr_code)
            holder.is_active = False
            holder.save(update_fields=['is_active'])
            messages.info(request, f'นำ "{holder.student.get_full_name()}" ออกจากตำแหน่งล่าสุด "{holder.duty.name}" แล้ว')
            return _wl_redir(holder.student_id)

        elif action == 'delete_waitlist_entry':
            entry = get_object_or_404(HomeroomWaitlistEntry, pk=_safe_int(request.POST.get('entry_id'), 0), room_code=hr_code)
            sid = entry.student_id
            st_name = entry.student.get_full_name()
            r_txt = entry.reason
            entry.delete()
            log_homeroom_audit(
                cur_yr, hr_code, HomeroomAuditLog.MODULE_WAITLIST,
                'delete_waitlist_entry',
                f'ลบรายการเข้าว่าที่ของ {st_name}',
                detail=f'เหตุผลเดิม: {r_txt}',
                actor=request.user,
            )
            messages.info(request, 'ลบรายการเข้าว่าที่เรียบร้อยแล้ว')
            return _wl_redir(sid)

        elif action == 'save_waitlist_orders':
            for st in students:
                prof, _ = HomeroomStudentProfile.objects.get_or_create(student=st)
                raw_o = (request.POST.get(f'order_{st.id}') or '').strip()
                if raw_o.isdigit():
                    prof.waitlist_order = int(raw_o)
                    prof.save(update_fields=['waitlist_order'])
            messages.success(request, 'บันทึกลำดับในตารางว่าที่เรียบร้อยแล้ว')
            return redirect(reverse('core:homeroom_waitlist') + '?sort=custom')

    sort_by = (request.GET.get('sort') or 'count_desc').strip()
    open_student_id = _safe_int(request.GET.get('open'), 0)
    _, _, prof_map = _get_student_profiles_and_fields(students)

    entries_by_student = {}
    for entry in HomeroomWaitlistEntry.objects.filter(academic_year=cur_yr, room_code=hr_code).select_related('assigned_duty', 'student', 'position_holder'):
        entries_by_student.setdefault(entry.student_id, []).append(entry)

    active_pos_by_student = {}
    past_pos_by_student = {}
    if hr_code:
        for ph in HomeroomPositionHolder.objects.filter(academic_year=cur_yr, room_code=hr_code).select_related('duty', 'student'):
            if ph.is_active:
                active_pos_by_student.setdefault(ph.student_id, []).append(ph)
            else:
                past_pos_by_student.setdefault(ph.student_id, []).append(ph)

    active_student_duty_pairs = {
        (ph.student_id, ph.duty_id)
        for ph_list in active_pos_by_student.values()
        for ph in ph_list
    }
    for st_entries in entries_by_student.values():
        for e in st_entries:
            if e.is_resolved:
                if e.position_holder is not None:
                    e.is_locked_replaced = not bool(e.position_holder.is_active)
                elif e.assigned_duty_id:
                    e.is_locked_replaced = (e.student_id, e.assigned_duty_id) not in active_student_duty_pairs
                else:
                    e.is_locked_replaced = False
                e.can_edit_assignment = not e.is_locked_replaced
            else:
                e.is_locked_replaced = False
                e.can_edit_assignment = False

    rows = []
    for st in students:
        prof = prof_map[st.id]
        st_entries = entries_by_student.get(st.id, [])
        pending_cnt = sum(1 for e in st_entries if not e.is_resolved)
        resolved_cnt = sum(1 for e in st_entries if e.is_resolved)
        rows.append({
            'student': st,
            'profile': prof,
            'nickname': prof.nickname,
            'waitlist_order': prof.waitlist_order or st.class_number or 999,
            'pending_count': pending_cnt,
            'resolved_count': resolved_cnt,
            'total_count': len(st_entries),
            'entries': st_entries,
            'active_positions': active_pos_by_student.get(st.id, []),
            'past_positions': past_pos_by_student.get(st.id, []),
        })

    if sort_by == 'custom':
        rows.sort(key=lambda r: (r['waitlist_order'], r['student'].class_number, r['student'].id))
    elif sort_by == 'count_asc':
        rows.sort(key=lambda r: (r['pending_count'], r['total_count'], r['student'].class_number))
    elif sort_by == 'class_number':
        rows.sort(key=lambda r: (r['student'].class_number, r['student'].id))
    else:
        sort_by = 'count_desc'
        rows.sort(key=lambda r: (-r['pending_count'], -r['total_count'], r['student'].class_number))

    duties = list(HomeroomWaitlistDuty.objects.filter(is_active=True).order_by('order_no', 'id'))
    positions_summary = get_homeroom_positions_summary(cur_yr, hr_code)

    total_students_count = len(rows)
    filter_q = (request.GET.get('q') or '').strip()
    filter_duty_id = (request.GET.get('duty_id') or '').strip()
    filter_status = (request.GET.get('status_filter') or '').strip()
    filter_source_type = (request.GET.get('source_type') or '').strip()
    filter_min_pending = (request.GET.get('min_pending') or '').strip()

    if filter_q:
        ql = filter_q.lower()
        rows = [
            r for r in rows
            if (
                ql in (r['student'].get_full_name() or '').lower()
                or ql in (r['student'].student_id or '').lower()
                or ql in str(r['student'].class_number or '').lower()
                or ql in (r['nickname'] or '').lower()
                or any(
                    ql in (e.reason or '').lower() or (e.assigned_duty and ql in (e.assigned_duty.name or '').lower())
                    for e in r['entries']
                )
            )
        ]

    if filter_duty_id:
        if filter_duty_id == 'active_any':
            rows = [r for r in rows if r['active_positions']]
        elif filter_duty_id == 'no_position':
            rows = [r for r in rows if not r['active_positions']]
        elif filter_duty_id == 'past_any':
            rows = [r for r in rows if r['past_positions']]
        elif filter_duty_id.isdigit():
            did = int(filter_duty_id)
            rows = [
                r for r in rows
                if (
                    any(ph.duty_id == did for ph in r['active_positions'])
                    or any(ph.duty_id == did for ph in r['past_positions'])
                    or any(e.assigned_duty_id == did for e in r['entries'])
                )
            ]

    if filter_status:
        if filter_status == 'has_pending':
            rows = [r for r in rows if r['pending_count'] > 0]
        elif filter_status == 'no_pending':
            rows = [r for r in rows if r['pending_count'] == 0]
        elif filter_status == 'has_history':
            rows = [r for r in rows if r['total_count'] > 0]
        elif filter_status == 'never':
            rows = [r for r in rows if r['total_count'] == 0]
        elif filter_status == 'locked_replaced':
            rows = [r for r in rows if any(e.is_locked_replaced for e in r['entries'])]

    if filter_source_type:
        rows = [r for r in rows if any(e.source_type == filter_source_type for e in r['entries'])]

    if filter_min_pending.isdigit() and int(filter_min_pending) > 0:
        min_p = int(filter_min_pending)
        rows = [r for r in rows if r['pending_count'] >= min_p]

    has_active_filters = any([filter_q, filter_duty_id, filter_status, filter_source_type, filter_min_pending])
    wl_import_draft = request.session.pop('wl_import_draft', None)

    return render(request, 'homeroom/waitlist.html', {
        'hr_cls': hr_cls,
        'hr_code': hr_code,
        'students': students,
        'rows': rows,
        'duties': duties,
        'positions_summary': positions_summary,
        'sort_by': sort_by,
        'open_student_id': open_student_id,
        'total_students_count': total_students_count,
        'filtered_count': len(rows),
        'filter_q': filter_q,
        'filter_duty_id': filter_duty_id,
        'filter_status': filter_status,
        'filter_source_type': filter_source_type,
        'filter_min_pending': filter_min_pending,
        'source_choices': HomeroomWaitlistEntry.SOURCE_CHOICES,
        'has_active_filters': has_active_filters,
        'wl_import_draft': wl_import_draft,
        'waitlist_audit_logs': get_homeroom_audit_logs(cur_yr, hr_code, module=HomeroomAuditLog.MODULE_WAITLIST, limit=80),
    })


WORK_GROUP_PASTEL_COLORS = [
    '#dbeafe', '#dcfce7', '#fef3c7', '#fce7f3',
    '#ede9fe', '#ffedd5', '#cffafe', '#ecfccb',
    '#ffe4e6', '#e0e7ff', '#ccfbf1', '#fae8ff',
]


def _pick_work_group_pastel_colors(count, existing_colors=None):
    """Pick soft pastel colors avoiding existing colors and keeping adjacent groups distinct."""
    existing_set = {c for c in (existing_colors or []) if c}
    pool_unused = [c for c in WORK_GROUP_PASTEL_COLORS if c not in existing_set]
    random.shuffle(pool_unused)
    pool_all = list(WORK_GROUP_PASTEL_COLORS)
    random.shuffle(pool_all)
    chosen = []
    prev_color = list(existing_colors)[-1] if existing_colors else None
    while len(chosen) < count:
        if pool_unused:
            cand = pool_unused.pop(0)
        else:
            if not pool_all:
                pool_all = list(WORK_GROUP_PASTEL_COLORS)
                random.shuffle(pool_all)
            cand = pool_all.pop(0)
            if cand == prev_color and len(WORK_GROUP_PASTEL_COLORS) > 1:
                pool_all.append(cand)
                cand = pool_all.pop(0)
        chosen.append(cand)
        prev_color = cand
    return chosen


def _ensure_work_group_colors(grps):
    missing = [g for g in grps if not (g.bg_color or '').strip()]
    if not missing:
        return
    used = [g.bg_color for g in grps if (g.bg_color or '').strip()]
    colors = _pick_work_group_pastel_colors(len(missing), existing_colors=used)
    for g, col in zip(missing, colors):
        g.bg_color = col
        g.save(update_fields=['bg_color'])


def _compute_work_group_set_metrics(gset, total_students):
    grps = list(gset.groups.prefetch_related('members__student').order_by('group_no', 'id'))
    _ensure_work_group_colors(grps)
    joined_ids = set()
    for g in grps:
        mems = list(g.members.all())
        g.members_list = mems
        g.capacity = g.get_max_members()
        g.member_count = len(mems)
        g.over_count = max(0, g.member_count - g.capacity)
        for m in mems:
            joined_ids.add(m.student_id)
    total_capacity = sum(g.capacity for g in grps)
    total_assigned = len(joined_ids)
    capacity_diff = total_capacity - total_students
    return {
        'groups': grps,
        'joined_ids': joined_ids,
        'total_students': total_students,
        'total_capacity': total_capacity,
        'total_assigned': total_assigned,
        'capacity_overflow': max(0, capacity_diff),
        'capacity_shortage': max(0, -capacity_diff),
        'total_member_overflow': sum(g.over_count for g in grps),
    }


def _compute_balanced_group_capacities(total_students, group_count):
    """คำนวณจำนวนคนต่อกลุ่มให้เฉลี่ยเท่ากันอัตโนมัติ (เช่น 38 คน / 6 กลุ่ม -> 7,7,6,6,6,6)"""
    g_cnt = max(1, int(group_count or 1))
    t_stu = max(0, int(total_students or 0))
    if t_stu <= 0:
        return [1] * g_cnt
    base, rem = divmod(t_stu, g_cnt)
    if base == 0:
        return [1] * g_cnt
    return [base + 1] * rem + [base] * (g_cnt - rem)


def _apply_work_group_capacity_updates(gset, post_data, uniform_only=False, total_students=None):
    """Update set-level group_count/max_members and optional per-group name/max_members overrides."""
    changed_fields = []
    if 'max_members' in post_data:
        new_max = _safe_int(post_data.get('max_members'), gset.max_members, min_val=1, max_val=50)
        if gset.max_members != new_max:
            gset.max_members = new_max
            changed_fields.append('max_members')

    if 'group_count' in post_data:
        new_gcnt = _safe_int(post_data.get('group_count'), gset.group_count, min_val=1, max_val=30)
        existing = list(gset.groups.order_by('group_no', 'id'))
        if new_gcnt > len(existing):
            used_colors = [g.bg_color for g in existing if (g.bg_color or '').strip()]
            needed = new_gcnt - len(existing)
            new_colors = _pick_work_group_pastel_colors(needed, existing_colors=used_colors)
            for idx, col in zip(range(len(existing) + 1, new_gcnt + 1), new_colors):
                HomeroomWorkGroup.objects.create(
                    group_set=gset, group_no=idx, name=f'กลุ่มที่ {idx}', bg_color=col
                )
        elif new_gcnt < len(existing):
            for extra_grp in existing[new_gcnt:]:
                extra_grp.delete()
        actual_cnt = gset.groups.count()
        if gset.group_count != actual_cnt:
            gset.group_count = actual_cnt
            changed_fields.append('group_count')

    if changed_fields:
        gset.save(update_fields=changed_fields)

    if uniform_only:
        gset.groups.update(max_members=None)
    elif post_data.get('auto_balance') == '1' and total_students is not None:
        all_grps = list(gset.groups.order_by('group_no', 'id'))
        caps = _compute_balanced_group_capacities(total_students, len(all_grps))
        base_cap = caps[-1] if caps else gset.max_members
        if gset.max_members != base_cap:
            gset.max_members = base_cap
            gset.save(update_fields=['max_members'])
        for grp, cap in zip(all_grps, caps):
            new_ov = None if cap == gset.max_members else cap
            grp_changed = []
            if grp.max_members != new_ov:
                grp.max_members = new_ov
                grp_changed.append('max_members')
            name_key = f'group_name_{grp.id}'
            if name_key in post_data:
                new_name = (post_data.get(name_key) or '').strip()[:120]
                if new_name and grp.name != new_name:
                    grp.name = new_name
                    grp_changed.append('name')
            if grp_changed:
                grp.save(update_fields=grp_changed)
    else:
        for grp in gset.groups.all():
            grp_changed = []
            key = f'group_max_{grp.id}'
            if key in post_data:
                val = _safe_int(post_data.get(key), grp.get_max_members(), min_val=1, max_val=50)
                new_override = None if val == gset.max_members else val
                if grp.max_members != new_override:
                    grp.max_members = new_override
                    grp_changed.append('max_members')
            name_key = f'group_name_{grp.id}'
            if name_key in post_data:
                new_name = (post_data.get(name_key) or '').strip()[:120]
                if new_name and grp.name != new_name:
                    grp.name = new_name
                    grp_changed.append('name')
            if grp_changed:
                grp.save(update_fields=grp_changed)


def _wg_locked_response(request, gset, is_ajax=False):
    msg = 'ชุดกลุ่มงานนี้ถูกกด SET ล็อกไว้แล้ว กรุณากดปุ่ม EDIT ก่อนแก้ไข'
    if is_ajax:
        return JsonResponse({'ok': False, 'error': msg}, status=403)
    messages.warning(request, msg)
    return redirect(f"{reverse('core:homeroom_groups')}?open_set={gset.id}")


@_teacher_required
def homeroom_groups_view(request):
    setting, cur_yr, hr_cls, hr_code, students = get_homeroom_context_base()
    if request.method == 'POST' and hr_code:
        action = (request.POST.get('action') or '').strip()

        if action == 'create_group_set':
            title = (request.POST.get('title') or '').strip()
            if not title:
                messages.error(request, 'กรุณาระบุชื่อชุดกลุ่มงาน')
                return redirect('core:homeroom_groups')
            g_cnt = _safe_int(request.POST.get('group_count'), 6, min_val=1, max_val=30)
            raw_max = (request.POST.get('max_members') or '').strip()
            if raw_max:
                m_cnt = _safe_int(raw_max, 6, min_val=1, max_val=50)
                caps = [m_cnt] * g_cnt
            else:
                caps = _compute_balanced_group_capacities(len(students), g_cnt)
                m_cnt = caps[-1] if caps else 6
            gset = HomeroomWorkGroupSet.objects.create(
                academic_year=cur_yr,
                room_code=hr_code,
                title=title[:200],
                description=(request.POST.get('description') or '').strip(),
                group_count=g_cnt,
                max_members=m_cnt,
                selection_open=(request.POST.get('selection_open', '1') == '1'),
                created_by=request.user,
            )
            colors = _pick_work_group_pastel_colors(g_cnt)
            for idx, col, cap in zip(range(1, g_cnt + 1), colors, caps):
                HomeroomWorkGroup.objects.create(
                    group_set=gset,
                    group_no=idx,
                    name=f'กลุ่มที่ {idx}',
                    max_members=(None if cap == m_cnt else cap),
                    bg_color=col,
                )
            messages.success(request, f'สร้างกลุ่มงาน "{gset.title}" ({g_cnt} กลุ่ม เฉลี่ยสมาชิกอัตโนมัติ) เรียบร้อยแล้ว')
            return redirect(f"{reverse('core:homeroom_groups')}?open_set={gset.id}")

        elif action == 'autosave_work_group_meta':
            gset_id = _safe_int(request.POST.get('group_set_id'), 0)
            grp_id = _safe_int(request.POST.get('group_id'), 0)
            grp = None
            if grp_id:
                grp = get_object_or_404(HomeroomWorkGroup, pk=grp_id, group_set__room_code=hr_code)
                gset = grp.group_set
                if gset.is_set:
                    return _wg_locked_response(request, gset, is_ajax=True)
                grp_fields = []
                if 'name' in request.POST:
                    new_name = (request.POST.get('name') or '').strip()[:120]
                    if new_name and grp.name != new_name:
                        grp.name = new_name
                        grp_fields.append('name')
                if 'max_members' in request.POST:
                    val = _safe_int(request.POST.get('max_members'), grp.get_max_members(), min_val=1, max_val=50)
                    new_ov = None if val == gset.max_members else val
                    if grp.max_members != new_ov:
                        grp.max_members = new_ov
                        grp_fields.append('max_members')
                if grp_fields:
                    grp.save(update_fields=grp_fields)
            else:
                gset = get_object_or_404(HomeroomWorkGroupSet, pk=gset_id, room_code=hr_code)
                if gset.is_set:
                    return _wg_locked_response(request, gset, is_ajax=True)
                if 'max_members' in request.POST:
                    new_m = _safe_int(request.POST.get('max_members'), gset.max_members, min_val=1, max_val=50)
                    if gset.max_members != new_m:
                        gset.max_members = new_m
                        gset.save(update_fields=['max_members'])

            metrics = _compute_work_group_set_metrics(gset, len(students))
            over_cnt = 0
            cap_val = gset.max_members
            grp_name = ''
            if grp:
                for g_item in metrics['groups']:
                    if g_item.id == grp.id:
                        over_cnt = g_item.over_count
                        cap_val = g_item.capacity
                        grp_name = g_item.name
                        break
            return JsonResponse({
                'ok': True,
                'group_set_id': gset.id,
                'group_id': grp.id if grp else 0,
                'name': grp_name,
                'capacity': cap_val,
                'over_count': over_cnt,
                'total_students': metrics['total_students'],
                'total_capacity': metrics['total_capacity'],
                'total_assigned': metrics['total_assigned'],
                'capacity_overflow': metrics['capacity_overflow'],
                'capacity_shortage': metrics['capacity_shortage'],
                'total_member_overflow': metrics['total_member_overflow'],
            })

        elif action == 'update_group_capacities':
            gset = get_object_or_404(HomeroomWorkGroupSet, pk=_safe_int(request.POST.get('group_set_id'), 0), room_code=hr_code)
            if gset.is_set:
                return _wg_locked_response(request, gset)
            _apply_work_group_capacity_updates(gset, request.POST, uniform_only=False, total_students=len(students))
            messages.success(request, f'บันทึกข้อมูลกลุ่ม "{gset.title}" เรียบร้อยแล้ว')
            return redirect(f"{reverse('core:homeroom_groups')}?open_set={gset.id}")

        elif action == 'apply_uniform_capacity':
            gset = get_object_or_404(HomeroomWorkGroupSet, pk=_safe_int(request.POST.get('group_set_id'), 0), room_code=hr_code)
            if gset.is_set:
                return _wg_locked_response(request, gset)
            _apply_work_group_capacity_updates(gset, request.POST, uniform_only=True, total_students=len(students))
            messages.success(request, f'ปรับจำนวนสมาชิกทุกกลุ่มใน "{gset.title}" เป็นกลุ่มละ {gset.max_members} คนแล้ว')
            return redirect(f"{reverse('core:homeroom_groups')}?open_set={gset.id}")

        elif action == 'set_group_set':
            gset = get_object_or_404(HomeroomWorkGroupSet, pk=_safe_int(request.POST.get('group_set_id'), 0), room_code=hr_code)
            if not gset.is_set:
                _apply_work_group_capacity_updates(gset, request.POST, uniform_only=False, total_students=len(students))
                gset.is_set = True
                gset.save(update_fields=['is_set'])
            messages.success(request, f'ยืนยันชุดกลุ่มงาน "{gset.title}" (SET) และล็อกการแก้ไขแล้ว หากต้องการแก้ไขกรุณากด EDIT')
            return redirect(f"{reverse('core:homeroom_groups')}?open_set={gset.id}")

        elif action == 'edit_group_set':
            gset = get_object_or_404(HomeroomWorkGroupSet, pk=_safe_int(request.POST.get('group_set_id'), 0), room_code=hr_code)
            gset.is_set = False
            gset.save(update_fields=['is_set'])
            messages.info(request, f'เปิดโหมดแก้ไข (EDIT) สำหรับ "{gset.title}" แล้ว')
            return redirect(f"{reverse('core:homeroom_groups')}?open_set={gset.id}")

        elif action == 'toggle_group_open':
            gset = get_object_or_404(HomeroomWorkGroupSet, pk=_safe_int(request.POST.get('group_set_id'), 0), room_code=hr_code)
            if gset.is_set:
                return _wg_locked_response(request, gset)
            gset.selection_open = not gset.selection_open
            gset.save(update_fields=['selection_open'])
            return redirect(f"{reverse('core:homeroom_groups')}?open_set={gset.id}")

        elif action == 'delete_group_set':
            gset = get_object_or_404(HomeroomWorkGroupSet, pk=_safe_int(request.POST.get('group_set_id'), 0), room_code=hr_code)
            if gset.is_set:
                return _wg_locked_response(request, gset)
            t = gset.title
            gset.delete()
            messages.info(request, f'ลบชุดกลุ่มงาน "{t}" แล้ว')
            return redirect('core:homeroom_groups')

        elif action == 'assign_member_to_group':
            grp = get_object_or_404(HomeroomWorkGroup, pk=_safe_int(request.POST.get('group_id'), 0), group_set__room_code=hr_code)
            if grp.group_set.is_set:
                return _wg_locked_response(request, grp.group_set)
            stu = get_object_or_404(User, pk=_safe_int(request.POST.get('student_id'), 0), role=User.ROLE_STUDENT)
            HomeroomWorkGroupMember.objects.filter(group__group_set=grp.group_set, student=stu).delete()
            HomeroomWorkGroupMember.objects.create(group=grp, student=stu)
            messages.success(request, f'จัด "{stu.get_full_name()}" เข้า {grp.name} แล้ว')
            return redirect(f"{reverse('core:homeroom_groups')}?open_set={grp.group_set_id}")

        elif action == 'remove_member_from_group':
            mem = get_object_or_404(HomeroomWorkGroupMember, pk=_safe_int(request.POST.get('member_id'), 0), group__group_set__room_code=hr_code)
            set_id = mem.group.group_set_id
            if mem.group.group_set.is_set:
                return _wg_locked_response(request, mem.group.group_set)
            mem.delete()
            return redirect(f"{reverse('core:homeroom_groups')}?open_set={set_id}")

        elif action == 'push_group_member_waitlist':
            mem = get_object_or_404(HomeroomWorkGroupMember, pk=_safe_int(request.POST.get('member_id'), 0), group__group_set__room_code=hr_code)
            set_id = mem.group.group_set_id
            if not mem.group.group_set.is_set:
                messages.warning(request, 'กรุณากดปุ่ม SET ยืนยันชุดกลุ่มงานก่อนส่งสมาชิกในกลุ่มเข้าว่าที่')
                return redirect(f"{reverse('core:homeroom_groups')}?open_set={set_id}")
            reason = (request.POST.get('reason') or f'กลุ่มงาน "{mem.group.group_set.title}" ({mem.group.name})').strip()
            add_students_to_waitlist(
                [mem.student],
                reason=reason,
                source_type=HomeroomWaitlistEntry.SOURCE_GROUP,
                room_code=hr_code,
                academic_year=cur_yr,
                actor=request.user,
                source_ref=f'grp_mem_{mem.group_id}_{mem.student_id}',
            )
            messages.success(request, f'ส่ง "{mem.student.get_full_name()}" เข้าว่าที่แล้ว')
            return redirect(f"{reverse('core:homeroom_groups')}?open_set={set_id}")

        elif action == 'push_whole_group_waitlist':
            grp = get_object_or_404(HomeroomWorkGroup, pk=_safe_int(request.POST.get('group_id'), 0), group_set__room_code=hr_code)
            set_id = grp.group_set_id
            if not grp.group_set.is_set:
                messages.warning(request, 'กรุณากดปุ่ม SET ยืนยันชุดกลุ่มงานก่อนส่งสมาชิกในกลุ่มเข้าว่าที่')
                return redirect(f"{reverse('core:homeroom_groups')}?open_set={set_id}")
            mems = [m.student for m in grp.members.select_related('student').all()]
            reason = (request.POST.get('reason') or f'ส่งทั้งกลุ่ม "{grp.group_set.title} - {grp.name}" เข้าว่าที่').strip()
            cnt = add_students_to_waitlist(
                mems,
                reason=reason,
                source_type=HomeroomWaitlistEntry.SOURCE_GROUP,
                room_code=hr_code,
                academic_year=cur_yr,
                actor=request.user,
                source_ref=f'grp_whole_{grp.id}',
            )
            messages.success(request, f'ส่งสมาชิกทั้งหมดของ {grp.name} เข้าว่าที่แล้ว {cnt} คน')
            return redirect(f"{reverse('core:homeroom_groups')}?open_set={set_id}")

        elif action == 'push_ungrouped_waitlist':
            gset = get_object_or_404(HomeroomWorkGroupSet, pk=_safe_int(request.POST.get('group_set_id'), 0), room_code=hr_code)
            joined_ids = set(HomeroomWorkGroupMember.objects.filter(group__group_set=gset).values_list('student_id', flat=True))
            targets = [st for st in students if st.id not in joined_ids]
            reason = (request.POST.get('reason') or f'ยังไม่เข้ากลุ่มงาน "{gset.title}"').strip()
            cnt = add_students_to_waitlist(
                targets,
                reason=reason,
                source_type=HomeroomWaitlistEntry.SOURCE_GROUP,
                room_code=hr_code,
                academic_year=cur_yr,
                actor=request.user,
                source_ref=f'grp_missing_{gset.id}',
            )
            messages.success(request, f'ส่งนักเรียนที่ยังไม่มีกลุ่มใน "{gset.title}" เข้าว่าที่แล้ว {cnt} คน')
            return redirect(f"{reverse('core:homeroom_groups')}?open_set={gset.id}")

        elif action == 'move_work_group_member':
            is_ajax = (request.POST.get('ajax') == '1')
            gset = get_object_or_404(HomeroomWorkGroupSet, pk=_safe_int(request.POST.get('group_set_id'), 0), academic_year=cur_yr, room_code=hr_code)
            if gset.is_set:
                return _wg_locked_response(request, gset, is_ajax=is_ajax)
            st = get_object_or_404(User, pk=_safe_int(request.POST.get('student_id'), 0), role=User.ROLE_STUDENT, room_code=hr_code)
            target_gid = _safe_int(request.POST.get('target_group_id'), 0)
            force = (request.POST.get('force') == '1')
            if target_gid == 0:
                HomeroomWorkGroupMember.objects.filter(group__group_set=gset, student=st).delete()
                if is_ajax:
                    return JsonResponse({'ok': True, 'group_id': 0, 'message': f'นำ {st.get_full_name()} ออกจากกลุ่มแล้ว'})
                messages.info(request, f'นำ "{st.get_full_name()}" ออกจากกลุ่มงานแล้ว')
                return redirect(f"{reverse('core:homeroom_groups')}?open_set={gset.id}")

            grp = get_object_or_404(HomeroomWorkGroup, pk=target_gid, group_set=gset)
            cap = grp.get_max_members()
            cur_cnt = grp.members.exclude(student=st).count()
            if cur_cnt >= cap and not force:
                err_msg = f'{grp.name} มีสมาชิกครบ {cap} คนแล้ว'
                if is_ajax:
                    return JsonResponse({'ok': False, 'error': err_msg}, status=400)
                messages.warning(request, err_msg)
                return redirect(f"{reverse('core:homeroom_groups')}?open_set={gset.id}")

            HomeroomWorkGroupMember.objects.filter(group__group_set=gset, student=st).delete()
            HomeroomWorkGroupMember.objects.create(group=grp, student=st)
            if is_ajax:
                return JsonResponse({'ok': True, 'group_id': grp.id, 'message': f'ย้าย {st.get_full_name()} ไป {grp.name} แล้ว'})
            messages.success(request, f'จัด "{st.get_full_name()}" เข้า {grp.name} แล้ว')
            return redirect(f"{reverse('core:homeroom_groups')}?open_set={gset.id}")

        elif action == 'auto_fill_work_groups':
            gset = get_object_or_404(HomeroomWorkGroupSet, pk=_safe_int(request.POST.get('group_set_id'), 0), academic_year=cur_yr, room_code=hr_code)
            if gset.is_set:
                return _wg_locked_response(request, gset)
            if request.POST.get('clear_existing') == '1':
                HomeroomWorkGroupMember.objects.filter(group__group_set=gset).delete()
            grps = list(gset.groups.order_by('group_no', 'id'))
            already_ids = set(HomeroomWorkGroupMember.objects.filter(group__group_set=gset).values_list('student_id', flat=True))
            remaining = [st for st in students if st.id not in already_ids]
            added = 0
            for st in remaining:
                for grp in grps:
                    if grp.members.count() < grp.get_max_members():
                        HomeroomWorkGroupMember.objects.create(group=grp, student=st)
                        added += 1
                        break
            messages.success(request, f'จัดสมาชิกเข้ากลุ่มอัตโนมัติใน "{gset.title}" เพิ่ม {added} คนแล้ว')
            return redirect(f"{reverse('core:homeroom_groups')}?open_set={gset.id}")

    group_sets_data = []
    total_students = len(students)
    room_lbl = hr_cls.name if hr_cls else hr_code
    for gset in HomeroomWorkGroupSet.objects.filter(academic_year=cur_yr, room_code=hr_code):
        metrics = _compute_work_group_set_metrics(gset, total_students)
        ungrouped = [st for st in students if st.id not in metrics['joined_ids']]
        line_parts = [f'สรุปกลุ่มงาน "{gset.title}" ห้อง {room_lbl} (จัดเข้ากลุ่ม {metrics["total_assigned"]}/{total_students} คน)']
        for g in metrics['groups']:
            mem_names = ', '.join(f'{m.student.class_number}.{m.student.first_name}' for m in g.members_list)
            line_parts.append(f'- {g.name} ({g.member_count}/{g.capacity}): {mem_names or "ว่าง"}')
        if ungrouped:
            ug_names = ', '.join(f'{st.class_number}.{st.first_name}' for st in ungrouped)
            line_parts.append(f'ยังไม่เข้ากลุ่ม ({len(ungrouped)} คน): {ug_names}')
        group_sets_data.append({
            'group_set': gset,
            'groups': metrics['groups'],
            'ungrouped': ungrouped,
            'total_students': metrics['total_students'],
            'total_capacity': metrics['total_capacity'],
            'total_assigned': metrics['total_assigned'],
            'capacity_overflow': metrics['capacity_overflow'],
            'capacity_shortage': metrics['capacity_shortage'],
            'total_member_overflow': metrics['total_member_overflow'],
            'line_summary_text': '\n'.join(line_parts),
        })

    return render(request, 'homeroom/groups.html', {
        'hr_cls': hr_cls,
        'hr_code': hr_code,
        'students': students,
        'group_sets_data': group_sets_data,
        'open_set_id': _safe_int(request.GET.get('open_set'), 0),
    })

    return render(request, 'homeroom/groups.html', {
        'hr_cls': hr_cls,
        'hr_code': hr_code,
        'students': students,
        'group_sets_data': group_sets_data,
    })


@_teacher_required
def homeroom_settings_view(request):
    setting, cur_yr, hr_cls, hr_code, students = get_homeroom_context_base()
    if request.GET.get('export') == 'backup_zip' and hr_code:
        _, _, prof_map = _get_student_profiles_and_fields(students)
        roster_bytes = _build_members_roster_excel_bytes(hr_cls, hr_code, cur_yr, students, prof_map)
        advisors = _get_homeroom_advisors(cur_yr, hr_code)
        advisors_line = _format_advisors_line(advisors, setting.homeroom_contact_teachers)
        all_rows = _build_homeroom_contact_rows(students, prof_map)
        contacts_bytes = _build_contacts_excel_bytes(hr_cls, hr_code, cur_yr, advisors_line, all_rows)
        fin_ctx = _get_homeroom_finance_context(cur_yr, hr_cls, hr_code)
        first_adv = get_first_advisor_signature(cur_yr, hr_code)
        fin_bytes = _build_finance_report_excel_bytes(hr_cls, hr_code, cur_yr, fin_ctx, first_advisor=first_adv)
        zip_bytes = build_homeroom_backup_zip_bytes(hr_cls, hr_code, cur_yr, roster_bytes, contacts_bytes, fin_bytes)
        resp = HttpResponse(zip_bytes, content_type='application/zip')
        resp['Content-Disposition'] = f'attachment; filename="homeroom_backup_{hr_code}_{cur_yr}.zip"'
        return resp
    if request.method == 'POST':
        action = (request.POST.get('action') or '').strip()

        # 1. หน้าที่ในว่าที่
        if action == 'add_duty':
            name = (request.POST.get('name') or '').strip()
            if name:
                max_o = HomeroomWaitlistDuty.objects.aggregate(m=Max('order_no'))['m'] or 0
                HomeroomWaitlistDuty.objects.create(
                    order_no=max_o + 1,
                    name=name[:150],
                    description=(request.POST.get('description') or '').strip()[:300],
                    waitlist_cost=_safe_int(request.POST.get('waitlist_cost'), 1, min_val=1, max_val=20),
                    is_active=True,
                )
                messages.success(request, f'เพิ่มหน้าที่ในว่าที่ "{name}" เรียบร้อยแล้ว')
            return redirect('core:homeroom_settings')

        elif action == 'update_duty':
            d = get_object_or_404(HomeroomWaitlistDuty, pk=_safe_int(request.POST.get('duty_id'), 0))
            name = (request.POST.get('name') or '').strip()
            if name:
                d.name = name[:150]
            d.description = (request.POST.get('description') or '').strip()[:300]
            d.waitlist_cost = _safe_int(request.POST.get('waitlist_cost'), d.waitlist_cost or 1, min_val=1, max_val=20)
            d.save(update_fields=['name', 'description', 'waitlist_cost'])
            messages.success(request, f'บันทึกข้อมูลหน้าที่ "{d.name}" (ใช้ {d.waitlist_cost} ว่าที่) เรียบร้อยแล้ว')
            return redirect('core:homeroom_settings')

        elif action == 'delete_duty':
            d = get_object_or_404(HomeroomWaitlistDuty, pk=_safe_int(request.POST.get('duty_id'), 0))
            d.delete()
            messages.info(request, 'ลบหน้าที่ในว่าที่แล้ว')
            return redirect('core:homeroom_settings')

        # 2. ประเภทวันหยุด + วันหยุดในปฏิทิน
        elif action == 'add_holiday_type':
            name = (request.POST.get('name') or '').strip()
            if name:
                max_o = HomeroomHolidayType.objects.aggregate(m=Max('order_no'))['m'] or 0
                HomeroomHolidayType.objects.get_or_create(
                    name=name[:100],
                    defaults={
                        'order_no': max_o + 1,
                        'color_hex': (request.POST.get('color_hex') or '#f59e0b').strip()[:20],
                        'bg_color_hex': (request.POST.get('bg_color_hex') or '#fff7ed').strip()[:20],
                    },
                )
                messages.success(request, f'เพิ่มประเภทวันหยุด "{name}" แล้ว')
            return redirect('core:homeroom_settings')

        elif action == 'update_holiday_type':
            ht = get_object_or_404(HomeroomHolidayType, pk=_safe_int(request.POST.get('type_id'), 0))
            new_name = (request.POST.get('name') or '').strip()
            if new_name and new_name != ht.name and not ht.is_default:
                if not HomeroomHolidayType.objects.filter(name=new_name[:100]).exclude(pk=ht.pk).exists():
                    ht.name = new_name[:100]
            c_val = (request.POST.get('color_hex') or '').strip()
            bg_val = (request.POST.get('bg_color_hex') or '').strip()
            if re.match(r'^#[0-9a-fA-F]{3,8}$', c_val):
                ht.color_hex = c_val[:20]
            if re.match(r'^#[0-9a-fA-F]{3,8}$', bg_val):
                ht.bg_color_hex = bg_val[:20]
            ht.save()
            messages.success(request, f'อัปเดตสีประเภทวันหยุด "{ht.name}" เรียบร้อยแล้ว')
            return redirect('core:homeroom_settings')

        elif action == 'delete_holiday_type':
            ht = get_object_or_404(HomeroomHolidayType, pk=_safe_int(request.POST.get('type_id'), 0))
            ht.delete()
            return redirect('core:homeroom_settings')

        elif action == 'add_holiday_range':
            if not hr_code:
                messages.warning(request, 'กรุณาตั้งค่าชั้น/ห้องประจำชั้นก่อน')
                return redirect('core:homeroom_settings')
            s_raw = (request.POST.get('start_date') or '').strip()
            e_raw = (request.POST.get('end_date') or s_raw).strip()
            try:
                d_start = date.fromisoformat(s_raw)
                d_end = date.fromisoformat(e_raw)
                if d_end < d_start:
                    d_end = d_start
            except ValueError:
                messages.error(request, 'รูปแบบวันที่ไม่ถูกต้อง')
                return redirect('core:homeroom_settings')
            ht = HomeroomHolidayType.objects.filter(pk=_safe_int(request.POST.get('holiday_type_id'), 0)).first()
            title = (request.POST.get('title') or (ht.name if ht else 'วันหยุด')).strip()[:200]
            note = (request.POST.get('note') or '').strip()[:250]
            cur_d = d_start
            cnt = 0
            added_dates = []
            while cur_d <= d_end and cnt <= 60:
                if cur_d.weekday() in (5, 6):
                    HomeroomWorkingWeekend.objects.filter(
                        academic_year=cur_yr, room_code=hr_code, work_date=cur_d
                    ).delete()
                HomeroomHoliday.objects.update_or_create(
                    academic_year=cur_yr, room_code=hr_code, holiday_date=cur_d,
                    defaults={'holiday_type': ht, 'title': title, 'note': note},
                )
                added_dates.append(cur_d)
                cur_d += timedelta(days=1)
                cnt += 1
            shifted_total = 0
            for d_item in reversed(added_dates):
                shifted_total += _shift_duties_for_holiday(cur_yr, hr_code, d_item, actor=request.user)
            shift_msg = f' (เลื่อนกลุ่มเวรที่ยังไม่แสดงผล {shifted_total} วันทำการ)' if shifted_total else ''
            messages.success(request, f'เพิ่มวันหยุด "{title}" จำนวน {cnt} วันเรียบร้อยแล้ว{shift_msg}')
            return redirect('core:homeroom_settings')

        elif action == 'delete_holiday':
            hol = get_object_or_404(HomeroomHoliday, pk=_safe_int(request.POST.get('holiday_id'), 0))
            hol_yr = hol.academic_year
            hol_rc = hol.room_code
            hol_dt = hol.holiday_date
            hol.delete()
            if hol_rc:
                rerun_cnt = _rerun_month_duties_auto(hol_yr, hol_rc, hol_dt.year, hol_dt.month, actor=request.user)
                if rerun_cnt:
                    messages.info(request, f'ลบวันหยุดและรันเลขกลุ่มเวรอัตโนมัติใหม่ {rerun_cnt} วันทำการแล้ว')
            return redirect('core:homeroom_settings')

        # 3. แบบกรอกรายละเอียดส่วนตัว
        elif action == 'add_profile_field':
            label = (request.POST.get('label') or '').strip()
            if not label:
                messages.warning(request, 'กรุณาระบุชื่อหัวข้อข้อมูลส่วนตัว')
                return redirect('core:homeroom_settings')
            raw_key = re.sub(r'[^0-9A-Za-z_]', '_', (request.POST.get('field_key') or '').strip())
            if not raw_key:
                raw_key = f'custom_{int(timezone.now().timestamp())}'
            while HomeroomProfileField.objects.filter(field_key=raw_key).exists():
                raw_key = f'{raw_key}_x'
            ftype = (request.POST.get('field_type') or HomeroomProfileField.TYPE_TEXT).strip()
            if ftype not in dict(HomeroomProfileField.TYPE_CHOICES):
                ftype = HomeroomProfileField.TYPE_TEXT
            opts = [x.strip() for x in (request.POST.get('options_text') or '').splitlines() if x.strip()]
            max_o = HomeroomProfileField.objects.aggregate(m=Max('order_no'))['m'] or 0
            HomeroomProfileField.objects.create(
                order_no=_safe_int(request.POST.get('order_no'), max_o + 1, min_val=1),
                section_name=(request.POST.get('section_name') or 'ข้อมูลทั่วไป').strip()[:120],
                field_key=raw_key[:80],
                label=label[:150],
                field_type=ftype,
                options_json=json.dumps(opts, ensure_ascii=False),
                placeholder=(request.POST.get('placeholder') or '').strip()[:150],
                is_required=(request.POST.get('is_required') == '1'),
                is_active=True,
            )
            messages.success(request, f'เพิ่มหัวข้อกรอกข้อมูล "{label}" เรียบร้อยแล้ว')
            return redirect('core:homeroom_settings')

        elif action == 'load_standard_profile_fields':
            seed_standard_homeroom_profile_fields(replace_legacy_defaults=True)
            messages.success(request, 'โหลดหัวข้อรายละเอียดส่วนตัวมาตรฐานครบ 50 หัวข้อ (6 หมวด) เรียบร้อยแล้ว')
            return redirect('core:homeroom_settings')

        elif action == 'import_profile_csv':
            up_file = request.FILES.get('csv_file')
            raw_text = (request.POST.get('csv_text') or '').strip()
            if up_file:
                res = import_homeroom_profile_file(up_file, academic_year=cur_yr)
            elif raw_text:
                res = import_homeroom_profile_csv_text(raw_text, academic_year=cur_yr)
            else:
                messages.warning(request, 'กรุณาอัปโหลดไฟล์ Excel/CSV หรือวางข้อความข้อมูลจาก Sheet ก่อนนำเข้า')
                return redirect(reverse('core:homeroom_settings') + '#importCsvSection')

            if res.get('error'):
                messages.error(request, res['error'])
                return redirect(reverse('core:homeroom_settings') + '#importCsvSection')

            matched_cnt = len(res.get('matched_columns') or [])
            msg = f'นำเข้าข้อมูลรายละเอียดส่วนตัวสำเร็จ {res["updated"]} คน (จับคู่ได้ {matched_cnt} คอลัมน์)'
            if res['not_found']:
                msg += f' (ไม่พบเลขประจำตัวในระบบ {len(res["not_found"])} คน: {", ".join(res["not_found"][:10])})'
            if res['updated'] > 0:
                messages.success(request, msg)
            else:
                messages.warning(request, msg)
            return redirect(reverse('core:homeroom_settings') + '#importCsvSection')

        elif action == 'delete_profile_field':
            pf = get_object_or_404(HomeroomProfileField, pk=_safe_int(request.POST.get('field_id'), 0))
            if pf.field_key == 'nickname':
                messages.warning(request, 'ไม่สามารถลบช่อง "ชื่อเล่น" ที่จำเป็นสำหรับหน้าสมาชิกได้')
                return redirect('core:homeroom_settings')
            pf.delete()
            return redirect('core:homeroom_settings')

        elif action == 'toggle_profile_field':
            pf = get_object_or_404(HomeroomProfileField, pk=_safe_int(request.POST.get('field_id'), 0))
            pf.is_active = not pf.is_active
            pf.save(update_fields=['is_active'])
            return redirect(reverse('core:homeroom_settings') + '#hrSetProfile')

        elif action == 'update_profile_field':
            pf = get_object_or_404(HomeroomProfileField, pk=_safe_int(request.POST.get('field_id'), 0))
            pf.order_no = _safe_int(request.POST.get('order_no'), pf.order_no, min_val=1, max_val=999)
            pf.section_name = (request.POST.get('section_name') or pf.section_name or 'ข้อมูลทั่วไป').strip()[:120]
            new_label = (request.POST.get('label') or '').strip()
            if new_label:
                pf.label = new_label[:150]
            ftype = (request.POST.get('field_type') or pf.field_type).strip()
            if ftype in dict(HomeroomProfileField.TYPE_CHOICES):
                pf.field_type = ftype
            opts = [x.strip() for x in (request.POST.get('options_text') or '').splitlines() if x.strip()]
            pf.options_json = json.dumps(opts, ensure_ascii=False)
            pf.placeholder = (request.POST.get('placeholder') or '').strip()[:150]
            pf.is_required = (request.POST.get('is_required') == '1')
            pf.is_active = (request.POST.get('is_active') == '1')
            pf.save()
            messages.success(request, f'บันทึกการแก้ไขหัวข้อ "{pf.label}" เรียบร้อยแล้ว')
            return redirect(reverse('core:homeroom_settings') + '#hrSetProfile')

        elif action == 'save_advisors':
            if not hr_code:
                messages.warning(request, 'กรุณาตั้งค่าชั้น/ห้อง ประจำชั้นก่อน')
                return redirect('core:homeroom_settings')
            names = request.POST.getlist('advisor_name')
            phones = request.POST.getlist('advisor_phone')
            offices = request.POST.getlist('advisor_office')
            max_len = max(len(names), len(phones), len(offices), 2)
            HomeroomAdvisor.objects.filter(academic_year=cur_yr, room_code=hr_code).delete()
            ord_no = 1
            for i in range(max_len):
                nm = (names[i] if i < len(names) else '').strip()[:150]
                ph_raw = (phones[i] if i < len(phones) else '').strip()[:40]
                ph = _format_thai_phone(ph_raw) if ph_raw and ph_raw != '-' else ''
                ofc = (offices[i] if i < len(offices) else '').strip()[:100]
                if i < 2 or nm or ph or ofc:
                    HomeroomAdvisor.objects.create(
                        academic_year=cur_yr,
                        room_code=hr_code,
                        order_no=ord_no,
                        full_name=nm,
                        phone=ph,
                        office_room=ofc,
                    )
                    ord_no += 1
            messages.success(request, 'บันทึกข้อมูลครูที่ปรึกษาเรียบร้อยแล้ว')
            return redirect(reverse('core:homeroom_settings') + '#hrSetAdvisors')

        elif action == 'save_photo_policy':
            setting.homeroom_photo_strict_waitlist = (request.POST.get('homeroom_photo_strict_waitlist') == '1')
            setting.save(update_fields=['homeroom_photo_strict_waitlist'])
            if hr_code:
                log_homeroom_audit(
                    cur_yr, hr_code, HomeroomAuditLog.MODULE_SETTINGS,
                    'save_photo_policy',
                    f'ตั้งค่านโยบายตรวจรูป: {"ส่งเข้าว่าที่ทันทีเมื่อไม่ผ่าน" if setting.homeroom_photo_strict_waitlist else "แจ้งเตือนและส่งให้ครูอนุมัติ (ยังไม่เข้าว่าที่ทันที)"}',
                    actor=request.user,
                )
            messages.success(request, 'บันทึกการตั้งค่าระบบตรวจรูปประจำตัวเรียบร้อยแล้ว')
            return redirect(reverse('core:homeroom_settings') + '#hrSetBackup')

        elif action == 'copy_settings_from_year':
            if not hr_code:
                messages.warning(request, 'กรุณาตั้งค่าชั้น/ห้อง ประจำชั้นก่อน')
                return redirect('core:homeroom_settings')
            src_yr = (request.POST.get('source_year') or '').strip()
            src_room = (request.POST.get('source_room') or hr_code).strip()
            try:
                res = copy_homeroom_settings_from_source(src_yr, src_room, cur_yr, hr_code, actor=request.user)
                messages.success(
                    request,
                    f'คัดลอกตั้งค่าจากปี {src_yr} ({src_room}) เรียบร้อยแล้ว (ครูที่ปรึกษา {res["copied_advisors"]} ท่าน, หน้าที่ว่าที่ {res["duties_count"]} รายการ, ประเภทวันหยุด {res["holiday_types_count"]} ประเภท)',
                )
            except ValueError as vex:
                messages.error(request, str(vex))
            return redirect(reverse('core:homeroom_settings') + '#hrSetBackup')

        elif action == 'save_profile_open_toggle':
            setting.homeroom_profile_open = (request.POST.get('homeroom_profile_open') == '1')
            setting.save(update_fields=['homeroom_profile_open'])
            if hr_code:
                log_homeroom_audit(
                    cur_yr, hr_code, HomeroomAuditLog.MODULE_SETTINGS,
                    'save_profile_open_toggle',
                    f'ตั้งค่าเมนูรายละเอียดส่วนตัวนักเรียน: {"เปิด" if setting.homeroom_profile_open else "ปิด"}',
                    actor=request.user,
                )
            messages.success(
                request,
                f'{"เปิด" if setting.homeroom_profile_open else "ปิด (ซ่อนจากเมนูนักเรียน)"} แบบกรอกรายละเอียดส่วนตัวเรียบร้อยแล้ว'
            )
            return redirect(reverse('core:homeroom_settings') + '#hrSetProfile')

        elif action == 'save_personality_config':
            if not hr_code:
                messages.warning(request, 'กรุณาตั้งค่าชั้น/ห้อง ประจำชั้นก่อน')
                return redirect('core:homeroom_settings')
            pcfg, _ = HomeroomPersonalityConfig.objects.get_or_create(
                academic_year=cur_yr, room_code=hr_code
            )
            pcfg.is_open = (request.POST.get('is_open') == '1')
            pcfg.allow_retake = (request.POST.get('allow_retake') == '1')
            pcfg.show_result_to_student = (request.POST.get('show_result_to_student') == '1')
            pcfg.instructions = (request.POST.get('instructions') or '').strip()
            pcfg.save()
            log_homeroom_audit(
                cur_yr, hr_code, HomeroomAuditLog.MODULE_SETTINGS,
                'save_personality_config',
                f'ตั้งค่าแบบวิเคราะห์ลักษณะ 44 ข้อ: {"เปิด" if pcfg.is_open else "ปิด"}',
                actor=request.user,
            )
            messages.success(request, 'บันทึกการตั้งค่าแบบวิเคราะห์ลักษณะเรียบร้อยแล้ว')
            return redirect(reverse('core:homeroom_settings') + '#hrSetPersonality')

        elif action == 'reset_personality_questions':
            if hr_code:
                pcfg, _ = HomeroomPersonalityConfig.objects.get_or_create(
                    academic_year=cur_yr, room_code=hr_code
                )
                pcfg.custom_questions_json = '[]'
                pcfg.save(update_fields=['custom_questions_json', 'updated_at'])
                messages.info(request, 'รีเซ็ตชุดคำถาม 44 ข้อเป็นค่ามาตรฐานแล้ว')
            return redirect(reverse('core:homeroom_settings') + '#hrSetPersonality')

        elif action == 'reset_student_personality':
            if hr_code:
                stu_id = _safe_int(request.POST.get('student_id'), 0)
                if stu_id:
                    HomeroomPersonalityResponse.objects.filter(
                        academic_year=cur_yr, room_code=hr_code, student_id=stu_id
                    ).delete()
                    messages.info(request, 'ล้างผลการทำแบบประเมินของนักเรียนที่เลือกแล้ว')
            return redirect(reverse('core:homeroom_settings') + '#hrSetPersonality')

    duties = list(HomeroomWaitlistDuty.objects.order_by('order_no', 'id'))
    holiday_types = list(HomeroomHolidayType.objects.order_by('order_no', 'id'))
    holidays = list(
        HomeroomHoliday.objects.filter(academic_year=cur_yr, room_code=hr_code).select_related('holiday_type').order_by('holiday_date')
    ) if hr_code else []
    advisors = _get_homeroom_advisors(cur_yr, hr_code, ensure_min_two=True)
    profile_fields = list(HomeroomProfileField.objects.order_by('order_no', 'id'))
    for pf in profile_fields:
        opts_list = pf.get_options_list()
        pf.options_text = '\n'.join(opts_list)
        pf.options_count = len(opts_list)
        pf.edit_json = json.dumps({
            'id': pf.id,
            'order_no': pf.order_no,
            'section_name': pf.section_name or '',
            'field_key': pf.field_key,
            'label': pf.label,
            'field_type': pf.field_type,
            'options_text': pf.options_text,
            'placeholder': pf.placeholder or '',
            'is_required': bool(pf.is_required),
            'is_active': bool(pf.is_active),
        }, ensure_ascii=False)

    available_source_years = sorted(
        {
            str(y)
            for y in HomeroomAdvisor.objects.values_list('academic_year', flat=True).distinct()
            if str(y or '').strip() and str(y) != str(cur_yr)
        },
        reverse=True,
    )
    all_classrooms = list(Classroom.objects.order_by('grade_level', 'code'))
    personality_config = None
    personality_completed_students = []
    if hr_code:
        personality_config, _ = HomeroomPersonalityConfig.objects.get_or_create(
            academic_year=cur_yr, room_code=hr_code
        )
        personality_completed_students = list(
            HomeroomPersonalityResponse.objects.filter(
                academic_year=cur_yr, room_code=hr_code
            ).select_related('student').order_by('student__class_number', 'student__student_id')
        )
    personality_questions = get_effective_personality_questions(personality_config)
    return render(request, 'homeroom/settings.html', {
        'hr_cls': hr_cls,
        'hr_code': hr_code,
        'cur_yr': cur_yr,
        'setting': setting,
        'duties': duties,
        'holiday_types': holiday_types,
        'holidays': holidays,
        'advisors': advisors,
        'profile_fields': profile_fields,
        'field_type_choices': HomeroomProfileField.TYPE_CHOICES,
        'available_source_years': available_source_years,
        'all_classrooms': all_classrooms,
        'personality_config': personality_config,
        'personality_questions': personality_questions,
        'personality_completed_students': personality_completed_students,
    })


def _validate_profile_field_value(field, raw_val):
    """ตรวจสอบความถูกต้องและความครบถ้วนของคำตอบ 1 หัวข้อ คืนข้อความผิดพลาดหรือ None"""
    val = str(raw_val or '').strip()
    if field.is_required and not val:
        return f'ยังไม่ได้กรอก "{field.label}"'
    if not val:
        return None

    fkey = field.field_key
    if fkey == 'national_id':
        digits = re.sub(r'\D', '', val)
        if len(digits) != 13:
            return f'"{field.label}" ต้องมีตัวเลขครบ 13 หลัก'
    elif fkey == 'phone':
        digits = re.sub(r'\D', '', val)
        if not (len(digits) in (9, 10) and digits.startswith('0')):
            return f'"{field.label}" รูปแบบเบอร์โทรไม่ถูกต้อง (9-10 หลัก ขึ้นต้นด้วย 0)'
    elif fkey in ('father_phone', 'mother_phone'):
        if val != '-':
            digits = re.sub(r'\D', '', val)
            if not (len(digits) in (9, 10) and digits.startswith('0')):
                return f'"{field.label}" รูปแบบเบอร์โทรไม่ถูกต้อง (หรือใส่ -)'
    elif fkey == 'birth_date' or field.field_type == HomeroomProfileField.TYPE_DATE:
        try:
            date.fromisoformat(val)
        except ValueError:
            return f'"{field.label}" ต้องเป็นวันที่รูปแบบ YYYY-MM-DD'
    elif fkey == 'height_cm':
        try:
            v = float(val)
        except ValueError:
            return f'"{field.label}" ต้องเป็นตัวเลข'
        if not (50 <= v <= 250):
            return f'"{field.label}" ต้องอยู่ระหว่าง 50 - 250 ซม.'
    elif fkey == 'weight_kg':
        try:
            v = float(val)
        except ValueError:
            return f'"{field.label}" ต้องเป็นตัวเลข'
        if not (15 <= v <= 250):
            return f'"{field.label}" ต้องอยู่ระหว่าง 15 - 250 กก.'
    elif fkey == 'm_ton_gpax':
        try:
            v = float(val)
        except ValueError:
            return f'"{field.label}" ต้องเป็นตัวเลขทศนิยม เช่น 3.75'
        if not (0.0 <= v <= 4.0):
            return f'"{field.label}" ต้องอยู่ระหว่าง 0.00 - 4.00'
    elif field.field_type == HomeroomProfileField.TYPE_NUMBER:
        try:
            float(val)
        except ValueError:
            return f'"{field.label}" ต้องเป็นตัวเลขเท่านั้น'

    if field.field_type == HomeroomProfileField.TYPE_SELECT:
        opts = field.get_options_list()
        if opts and val not in opts:
            return f'"{field.label}" กรุณาเลือกจากตัวเลือกที่กำหนด'
    return None


def _validate_profile_section(section_fields, ans_dict, nickname=''):
    """ตรวจสอบหัวข้อทั้งหมดในหมวด คืน (errors, invalid_keys)"""
    ans = ans_dict or {}
    errors = []
    invalid_keys = []
    for f in section_fields:
        raw_val = nickname if f.field_key == 'nickname' else ans.get(f.field_key, '')
        err = _validate_profile_field_value(f, raw_val)
        if err:
            errors.append(err)
            invalid_keys.append(f.field_key)
    return errors, invalid_keys


def _group_fields_by_section(active_fields):
    """จัดกลุ่มหัวข้อตามหมวดหมู่ คืน [(section_name, [field, ...]), ...]"""
    buckets = {}
    for f in active_fields:
        sec_title = (f.section_name or 'ข้อมูลทั่วไป').strip()
        buckets.setdefault(sec_title, []).append(f)
    return list(buckets.items())


def _extract_section_post_values(request, section_fields, ans_dict, nickname=''):
    """อ่านค่าจาก request.POST เฉพาะฟิลด์ในหมวดที่ระบุ อัปเดตลง ans_dict และคืน (ans_dict, nickname)"""
    ans = dict(ans_dict or {})
    nick = nickname or ''
    for f in section_fields:
        if f.field_type == HomeroomProfileField.TYPE_CHECKBOX:
            vals = [v.strip() for v in request.POST.getlist(f'field_{f.field_key}') if v.strip()]
            val = ', '.join(vals)
        else:
            val = (request.POST.get(f'field_{f.field_key}') or '').strip()
        if f.field_key == 'nickname':
            nick = val[:80]
        ans[f.field_key] = val
    return ans, nick


def _build_profile_form_sections(active_fields, ans_dict, nickname=''):
    """จัดเตรียม field_rows และ field_sections สำหรับแบบฟอร์มกรอกรายละเอียดส่วนตัว"""
    ans = ans_dict or {}
    field_rows = []
    sec_buckets = {}
    for f in active_fields:
        val = str((nickname if f.field_key == 'nickname' else ans.get(f.field_key, '')) or '')
        opts = list(f.get_options_list())
        if f.field_type == HomeroomProfileField.TYPE_SELECT and val and val not in opts:
            opts.append(val)
        selected_list = [x.strip() for x in val.split(',') if x.strip()] if f.field_type == HomeroomProfileField.TYPE_CHECKBOX else []
        if f.field_type == HomeroomProfileField.TYPE_CHECKBOX:
            for item in selected_list:
                if item not in opts:
                    opts.append(item)
        err_msg = _validate_profile_field_value(f, val)
        row_item = {
            'field': f,
            'value': val,
            'options': opts,
            'selected_list': selected_list,
            'error_msg': err_msg,
        }
        field_rows.append(row_item)
        sec_title = (f.section_name or 'ข้อมูลทั่วไป').strip()
        sec_buckets.setdefault(sec_title, []).append(row_item)
    field_sections = []
    for idx, (sec, rlist) in enumerate(sec_buckets.items()):
        errors = [r['error_msg'] for r in rlist if r['error_msg']]
        invalid_keys = [r['field'].field_key for r in rlist if r['error_msg']]
        field_sections.append({
            'index': idx,
            'section_name': sec,
            'rows': rlist,
            'errors': errors,
            'invalid_keys': invalid_keys,
            'is_section_valid': len(errors) == 0,
            'missing_count': len(errors),
        })
    return field_rows, field_sections


@_teacher_required
def homeroom_profile_preview_view(request):
    """เปิดดู ทดลองกรอกแบบฟอร์มรายละเอียดส่วนตัว (Sandbox) และแก้ไขรายละเอียดส่วนตัวของนักเรียนรายบุคคล"""
    setting, cur_yr, hr_cls, hr_code, students = get_homeroom_context_base()
    active_fields = list(HomeroomProfileField.objects.filter(is_active=True).order_by('order_no', 'id'))
    required_fields = [f for f in active_fields if f.is_required]
    sections_list = _group_fields_by_section(active_fields)

    req_sid = _safe_int(request.GET.get('student_id') or request.POST.get('student_id'), 0)
    target_student = next((st for st in students if st.id == req_sid), None) if req_sid else None

    if request.method == 'POST':
        action = (request.POST.get('action') or '').strip()
        if action == 'reset_preview':
            request.session.pop('hr_profile_preview_answers', None)
            messages.info(request, 'ล้างข้อมูลทดลองกรอกเรียบร้อยแล้ว')
            return redirect('core:homeroom_profile_preview')

        if action in ('autosave_section', 'next_section') and sections_list:
            sec_idx = _safe_int(request.POST.get('section_index'), 0, min_val=0, max_val=len(sections_list) - 1)
            sec_title, sec_fields = sections_list[sec_idx]
            if target_student:
                prof, _ = HomeroomStudentProfile.objects.get_or_create(student=target_student)
                ans, nick = _extract_section_post_values(request, sec_fields, prof.get_answers_dict(), prof.nickname)
                prof.nickname = nick
                prof.answers_json = json.dumps(ans, ensure_ascii=False)
                prof.save()
                is_completed = prof.is_completed(required_fields)
            else:
                sess_ans = dict(request.session.get('hr_profile_preview_answers') or {})
                ans, nick = _extract_section_post_values(request, sec_fields, sess_ans, str(sess_ans.get('nickname') or ''))
                request.session['hr_profile_preview_answers'] = ans
                is_completed = all(
                    str((nick if f.field_key == 'nickname' else ans.get(f.field_key, '')) or '').strip()
                    for f in required_fields
                ) if required_fields else bool(ans)

            errors, invalid_keys = _validate_profile_section(sec_fields, ans, nick)
            next_idx = min(sec_idx + 1, len(sections_list) - 1)
            if action == 'autosave_section':
                return JsonResponse({
                    'ok': True,
                    'saved_at': timezone.localtime().strftime('%H:%M:%S'),
                    'section_index': sec_idx,
                    'valid': len(errors) == 0,
                    'errors': errors,
                    'invalid_keys': invalid_keys,
                    'is_completed': is_completed,
                })
            would_waitlist = bool(errors) and (target_student is None)
            msg = (
                f'บันทึกหมวด "{sec_title}" แล้ว (พบข้อมูลไม่ครบ/ไม่ถูกต้อง {len(errors)} ข้อ — หากเป็นนักเรียนจะถูกนำเข้าว่าที่อัตโนมัติ)'
                if would_waitlist else
                f'บันทึกหมวด "{sec_title}" เรียบร้อยแล้ว'
            )
            if request.POST.get('ajax') == '1':
                return JsonResponse({
                    'ok': True,
                    'valid': len(errors) == 0,
                    'waitlisted': False,
                    'would_waitlist': would_waitlist,
                    'section_index': sec_idx,
                    'next_index': next_idx,
                    'is_last': sec_idx == len(sections_list) - 1,
                    'errors': errors,
                    'invalid_keys': invalid_keys,
                    'is_completed': is_completed,
                    'message': msg,
                })
            if errors:
                messages.warning(request, msg)
            else:
                messages.success(request, msg)
            redir = reverse('core:homeroom_profile_preview')
            q = f'?student_id={target_student.id}&tab={next_idx}' if target_student else f'?tab={next_idx}'
            return redirect(redir + q)

        if action == 'save_student_profile' and target_student:
            prof, _ = HomeroomStudentProfile.objects.get_or_create(student=target_student)
            ans = prof.get_answers_dict()
            for f in active_fields:
                if f.field_type == HomeroomProfileField.TYPE_CHECKBOX:
                    vals = [v.strip() for v in request.POST.getlist(f'field_{f.field_key}') if v.strip()]
                    val = ', '.join(vals)
                else:
                    val = (request.POST.get(f'field_{f.field_key}') or '').strip()
                if f.field_key == 'nickname':
                    prof.nickname = val[:80]
                ans[f.field_key] = val
            prof.answers_json = json.dumps(ans, ensure_ascii=False)
            prof.save()
            messages.success(request, f'บันทึกรายละเอียดส่วนตัวของ "{target_student.get_full_name()}" เรียบร้อยแล้ว')
            return redirect(f'{reverse("core:homeroom_profile_preview")}?student_id={target_student.id}')

        # โหมดทดลองกรอก (Sandbox) — เก็บเฉพาะใน session ไม่บันทึกทับข้อมูลจริง
        ans = {}
        for f in active_fields:
            if f.field_type == HomeroomProfileField.TYPE_CHECKBOX:
                vals = [v.strip() for v in request.POST.getlist(f'field_{f.field_key}') if v.strip()]
                val = ', '.join(vals)
            else:
                val = (request.POST.get(f'field_{f.field_key}') or '').strip()
            ans[f.field_key] = val
        request.session['hr_profile_preview_answers'] = ans
        missing_labels = [f.label for f in required_fields if not str(ans.get(f.field_key, '')).strip()]
        if not missing_labels:
            messages.success(request, 'ทดลองส่งแบบฟอร์มสำเร็จ! กรอกข้อมูลที่บังคับครบทุกข้อ (ไม่กระทบข้อมูลนักเรียนจริง)')
        else:
            sample = ', '.join(missing_labels[:3])
            more = f' และอีก {len(missing_labels) - 3} ข้อ' if len(missing_labels) > 3 else ''
            messages.warning(
                request,
                f'ทดลองส่งแบบฟอร์มแล้ว แต่ยังกรอกข้อบังคับไม่ครบ {len(missing_labels)} ข้อ ({sample}{more})',
            )
        return redirect('core:homeroom_profile_preview')

    if target_student:
        prof, _ = HomeroomStudentProfile.objects.get_or_create(student=target_student)
        ans = prof.get_answers_dict()
        nickname = prof.nickname
        missing_required = [
            f for f in required_fields
            if not str((nickname if f.field_key == 'nickname' else ans.get(f.field_key, '')) or '').strip()
        ]
        is_completed = prof.is_completed(required_fields)
        has_preview_data = bool(ans or nickname)
    else:
        ans = dict(request.session.get('hr_profile_preview_answers') or {})
        nickname = str(ans.get('nickname') or '')
        missing_required = [
            f for f in required_fields
            if not str((nickname if f.field_key == 'nickname' else ans.get(f.field_key, '')) or '').strip()
        ]
        is_completed = (len(missing_required) == 0 and bool(ans)) if required_fields else bool(ans)
        has_preview_data = bool(ans)

    field_rows, field_sections = _build_profile_form_sections(active_fields, ans, nickname=nickname)
    active_tab_idx = _safe_int(request.GET.get('tab'), 0, min_val=0, max_val=max(0, len(field_sections) - 1))

    return render(request, 'homeroom/profile_preview.html', {
        'hr_cls': hr_cls,
        'hr_code': hr_code,
        'students': students,
        'target_student': target_student,
        'field_rows': field_rows,
        'field_sections': field_sections,
        'active_tab_idx': active_tab_idx,
        'is_completed': is_completed,
        'missing_required': missing_required,
        'has_preview_data': has_preview_data,
    })


# =============================================================================
# 2. ฝั่งนักเรียนในห้องประจำชั้น ("ห้องของฉัน")
# =============================================================================
@_homeroom_student_required
def student_homeroom_profile_view(request):
    ensure_homeroom_defaults()
    setting = SystemSetting.get()
    hr_cls = setting.get_homeroom_classroom()
    hr_code = setting.get_homeroom_code()
    cur_yr = get_current_academic_year()
    prof, _ = HomeroomStudentProfile.objects.get_or_create(student=request.user)
    active_fields = list(HomeroomProfileField.objects.filter(is_active=True).order_by('order_no', 'id'))
    required_fields = [f for f in active_fields if f.is_required]
    sections_list = _group_fields_by_section(active_fields)

    if request.method == 'POST':
        action = (request.POST.get('action') or '').strip()
        if not setting.homeroom_profile_open:
            if action == 'autosave_section':
                return JsonResponse({'ok': False, 'error': 'ครูที่ปรึกษาปิดการกรอกรายละเอียดส่วนตัวชั่วคราว'}, status=403)
            messages.error(request, 'ครูที่ปรึกษาปิดเมนูแบบกรอกรายละเอียดส่วนตัวชั่วคราว')
            return redirect('core:student_homeroom_profile')
        if action in ('autosave_section', 'next_section') and sections_list:
            sec_idx = _safe_int(request.POST.get('section_index'), 0, min_val=0, max_val=len(sections_list) - 1)
            sec_title, sec_fields = sections_list[sec_idx]
            ans, nick = _extract_section_post_values(request, sec_fields, prof.get_answers_dict(), prof.nickname)
            prof.nickname = nick
            prof.answers_json = json.dumps(ans, ensure_ascii=False)
            prof.save()

            errors, invalid_keys = _validate_profile_section(sec_fields, ans, prof.nickname)
            is_completed = prof.is_completed(required_fields)
            next_idx = min(sec_idx + 1, len(sections_list) - 1)

            if action == 'autosave_section':
                return JsonResponse({
                    'ok': True,
                    'saved_at': timezone.localtime().strftime('%H:%M:%S'),
                    'section_index': sec_idx,
                    'valid': len(errors) == 0,
                    'errors': errors,
                    'invalid_keys': invalid_keys,
                    'is_completed': is_completed,
                })

            waitlisted = False
            if errors and hr_code:
                reason = f'กรอกรายละเอียดส่วนตัว ({sec_title}) ไม่ครบ/ไม่ถูกต้อง: ' + '; '.join(errors[:3])
                add_students_to_waitlist(
                    [request.user],
                    reason=reason,
                    source_type=HomeroomWaitlistEntry.SOURCE_PROFILE,
                    room_code=hr_code,
                    academic_year=cur_yr,
                    actor=request.user,
                    source_ref=f'profile_sec_{cur_yr}_{sec_idx}',
                )
                waitlisted = True

            msg = (
                f'บันทึก "{sec_title}" แล้ว แต่พบข้อมูลไม่ครบ/ไม่ถูกต้อง {len(errors)} ข้อ ระบบนำรายชื่อเข้าว่าที่อัตโนมัติ'
                if waitlisted else
                f'บันทึก "{sec_title}" เรียบร้อยแล้ว'
            )
            if request.POST.get('ajax') == '1':
                return JsonResponse({
                    'ok': True,
                    'valid': len(errors) == 0,
                    'waitlisted': waitlisted,
                    'section_index': sec_idx,
                    'next_index': next_idx,
                    'is_last': sec_idx == len(sections_list) - 1,
                    'errors': errors,
                    'invalid_keys': invalid_keys,
                    'is_completed': is_completed,
                    'message': msg,
                })
            if waitlisted:
                messages.warning(request, msg)
            else:
                messages.success(request, msg)
            return redirect(f'{reverse("core:student_homeroom_profile")}?tab={next_idx}')

        ans = prof.get_answers_dict()
        for f in active_fields:
            if f.field_type == HomeroomProfileField.TYPE_CHECKBOX:
                vals = [v.strip() for v in request.POST.getlist(f'field_{f.field_key}') if v.strip()]
                val = ', '.join(vals)
            else:
                val = (request.POST.get(f'field_{f.field_key}') or '').strip()
            if f.field_key == 'nickname':
                prof.nickname = val[:80]
            ans[f.field_key] = val
        prof.answers_json = json.dumps(ans, ensure_ascii=False)
        prof.save()
        messages.success(request, 'บันทึกรายละเอียดส่วนตัว (ห้องของฉัน) เรียบร้อยแล้ว')
        return redirect('core:student_homeroom_profile')

    ans = prof.get_answers_dict()
    field_rows, field_sections = _build_profile_form_sections(active_fields, ans, nickname=prof.nickname)
    active_tab_idx = _safe_int(request.GET.get('tab'), 0, min_val=0, max_val=max(0, len(field_sections) - 1))

    return render(request, 'homeroom/student_profile.html', {
        'hr_cls': hr_cls,
        'profile': prof,
        'field_rows': field_rows,
        'field_sections': field_sections,
        'active_tab_idx': active_tab_idx,
        'is_completed': prof.is_completed(required_fields),
        'profile_is_closed': (not setting.homeroom_profile_open),
    })


@_homeroom_student_required
def student_homeroom_groups_view(request):
    setting, cur_yr, hr_cls, hr_code, students = get_homeroom_context_base()
    if request.method == 'POST':
        action = (request.POST.get('action') or 'join_group').strip()
        if action == 'join_group':
            grp = get_object_or_404(HomeroomWorkGroup, pk=_safe_int(request.POST.get('group_id'), 0), group_set__room_code=hr_code)
            gset = grp.group_set
            if gset.is_set:
                messages.error(request, f'ชุดกลุ่มงาน "{gset.title}" ยืนยัน (SET) และล็อกกลุ่มแล้ว ไม่สามารถเปลี่ยนกลุ่มได้')
                return redirect('core:student_homeroom_groups')
            if not gset.selection_open:
                messages.error(request, f'ชุดกลุ่มงาน "{gset.title}" ปิดรับการเลือกกลุ่มแล้ว')
                return redirect('core:student_homeroom_groups')
            cap = grp.get_max_members()
            cur_cnt = grp.members.exclude(student=request.user).count()
            if cur_cnt >= cap:
                messages.error(request, f'{grp.name} มีสมาชิกครบ {cap} คนแล้ว')
                return redirect('core:student_homeroom_groups')
            HomeroomWorkGroupMember.objects.filter(group__group_set=gset, student=request.user).delete()
            HomeroomWorkGroupMember.objects.create(group=grp, student=request.user)
            messages.success(request, f'เข้าร่วม {grp.name} ใน "{gset.title}" เรียบร้อยแล้ว')
            return redirect('core:student_homeroom_groups')

        elif action == 'student_move_work_group':
            is_ajax = (request.POST.get('ajax') == '1')
            gset = get_object_or_404(HomeroomWorkGroupSet, pk=_safe_int(request.POST.get('group_set_id'), 0), academic_year=cur_yr, room_code=hr_code)
            if gset.is_set:
                msg = f'ชุดกลุ่มงาน "{gset.title}" ยืนยัน (SET) และล็อกกลุ่มแล้ว ไม่สามารถย้ายกลุ่มได้'
                if is_ajax:
                    return JsonResponse({'ok': False, 'error': msg}, status=403)
                messages.error(request, msg)
                return redirect('core:student_homeroom_groups')
            if not gset.selection_open:
                msg = f'ชุดกลุ่มงาน "{gset.title}" ปิดรับการเลือก/ย้ายกลุ่มแล้ว'
                if is_ajax:
                    return JsonResponse({'ok': False, 'error': msg}, status=403)
                messages.error(request, msg)
                return redirect('core:student_homeroom_groups')

            req_sid = _safe_int(request.POST.get('student_id'), request.user.id)
            if req_sid != request.user.id:
                msg = 'นักเรียนสามารถย้ายกลุ่มให้เฉพาะตนเองได้เท่านั้น'
                if is_ajax:
                    return JsonResponse({'ok': False, 'error': msg}, status=403)
                messages.error(request, msg)
                return redirect('core:student_homeroom_groups')

            target_gid = _safe_int(request.POST.get('target_group_id'), 0)
            if target_gid == 0:
                HomeroomWorkGroupMember.objects.filter(group__group_set=gset, student=request.user).delete()
                if is_ajax:
                    return JsonResponse({'ok': True, 'group_id': 0, 'message': 'ออกจากกลุ่มงานแล้ว'})
                messages.info(request, 'ออกจากกลุ่มงานแล้ว')
                return redirect('core:student_homeroom_groups')

            grp = get_object_or_404(HomeroomWorkGroup, pk=target_gid, group_set=gset)
            cap = grp.get_max_members()
            cur_cnt = grp.members.exclude(student=request.user).count()
            if cur_cnt >= cap:
                msg = f'{grp.name} มีสมาชิกครบ {cap} คนแล้ว'
                if is_ajax:
                    return JsonResponse({'ok': False, 'error': msg}, status=400)
                messages.warning(request, msg)
                return redirect('core:student_homeroom_groups')

            HomeroomWorkGroupMember.objects.filter(group__group_set=gset, student=request.user).delete()
            HomeroomWorkGroupMember.objects.create(group=grp, student=request.user)
            if is_ajax:
                return JsonResponse({'ok': True, 'group_id': grp.id, 'message': f'ย้ายเข้า {grp.name} เรียบร้อยแล้ว'})
            messages.success(request, f'เข้าร่วม {grp.name} เรียบร้อยแล้ว')
            return redirect('core:student_homeroom_groups')

    group_sets_data = []
    for gset in HomeroomWorkGroupSet.objects.filter(academic_year=cur_yr, room_code=hr_code).prefetch_related('groups__members__student'):
        grps = list(gset.groups.all())
        _ensure_work_group_colors(grps)
        my_group = None
        joined_ids = set()
        for g in grps:
            mems = list(g.members.all())
            g.members_list = mems
            g.capacity = g.get_max_members()
            for m in mems:
                joined_ids.add(m.student_id)
            if any(m.student_id == request.user.id for m in mems):
                my_group = g
        ungrouped = [st for st in students if st.id not in joined_ids]
        group_sets_data.append({'group_set': gset, 'groups': grps, 'my_group': my_group, 'ungrouped': ungrouped})

    return render(request, 'homeroom/student_groups.html', {
        'hr_cls': hr_cls,
        'group_sets_data': group_sets_data,
    })


@_homeroom_student_required
def student_homeroom_waitlist_view(request):
    setting, cur_yr, hr_cls, hr_code, students = get_homeroom_context_base()
    _, _, prof_map = _get_student_profiles_and_fields(students)
    entries_by_student = {}
    for e in HomeroomWaitlistEntry.objects.filter(academic_year=cur_yr, room_code=hr_code).select_related('assigned_duty'):
        entries_by_student.setdefault(e.student_id, []).append(e)

    active_pos_by_student = {}
    if hr_code:
        for ph in HomeroomPositionHolder.objects.filter(academic_year=cur_yr, room_code=hr_code, is_active=True).select_related('duty'):
            active_pos_by_student.setdefault(ph.student_id, []).append(ph)

    my_entries = entries_by_student.get(request.user.id, [])
    my_active_positions = active_pos_by_student.get(request.user.id, [])
    rows = []
    for st in students:
        st_entries = entries_by_student.get(st.id, [])
        prof = prof_map[st.id]
        rows.append({
            'student': st,
            'nickname': prof.nickname,
            'pending_count': sum(1 for e in st_entries if not e.is_resolved),
            'total_count': len(st_entries),
            'entries': st_entries,
            'active_positions': active_pos_by_student.get(st.id, []),
            'is_me': (st.id == request.user.id),
        })
    rows.sort(key=lambda r: (-r['pending_count'], -r['total_count'], r['student'].class_number))

    total_students_count = len(rows)
    filter_q = (request.GET.get('q') or '').strip()
    filter_duty_id = (request.GET.get('duty_id') or '').strip()
    filter_status = (request.GET.get('status_filter') or '').strip()

    if filter_q:
        ql = filter_q.lower()
        rows = [
            r for r in rows
            if (
                ql in (r['student'].get_full_name() or '').lower()
                or ql in (r['student'].student_id or '').lower()
                or ql in str(r['student'].class_number or '').lower()
                or ql in (r['nickname'] or '').lower()
                or any(
                    ql in (e.reason or '').lower() or (e.assigned_duty and ql in (e.assigned_duty.name or '').lower())
                    for e in r['entries']
                )
            )
        ]

    if filter_duty_id:
        if filter_duty_id == 'active_any':
            rows = [r for r in rows if r['active_positions']]
        elif filter_duty_id == 'no_position':
            rows = [r for r in rows if not r['active_positions']]
        elif filter_duty_id.isdigit():
            did = int(filter_duty_id)
            rows = [
                r for r in rows
                if any(ph.duty_id == did for ph in r['active_positions']) or any(e.assigned_duty_id == did for e in r['entries'])
            ]

    if filter_status:
        if filter_status == 'has_pending':
            rows = [r for r in rows if r['pending_count'] > 0]
        elif filter_status == 'no_pending':
            rows = [r for r in rows if r['pending_count'] == 0]

    duties = list(HomeroomWaitlistDuty.objects.filter(is_active=True).order_by('order_no', 'id'))
    has_active_filters = any([filter_q, filter_duty_id, filter_status])

    return render(request, 'homeroom/student_waitlist.html', {
        'hr_cls': hr_cls,
        'my_entries': my_entries,
        'my_active_positions': my_active_positions,
        'positions_summary': get_homeroom_positions_summary(cur_yr, hr_code),
        'rows': rows,
        'duties': duties,
        'total_students_count': total_students_count,
        'filtered_count': len(rows),
        'filter_q': filter_q,
        'filter_duty_id': filter_duty_id,
        'filter_status': filter_status,
        'has_active_filters': has_active_filters,
    })


@_homeroom_student_required
def student_homeroom_polls_view(request):
    setting, cur_yr, hr_cls, hr_code, _ = get_homeroom_context_base()
    if request.method == 'POST':
        poll = get_object_or_404(HomeroomPoll, pk=_safe_int(request.POST.get('poll_id'), 0), room_code=hr_code)
        if not poll.is_open:
            messages.error(request, 'แบบลงคะแนนเสียงนี้ปิดรับโหวตแล้ว')
            return redirect('core:student_homeroom_polls')
        opt_ids = [int(x) for x in request.POST.getlist('option_ids') if str(x).isdigit()]
        if not poll.allow_multiple and len(opt_ids) > 1:
            opt_ids = opt_ids[:1]
        valid_opts = list(poll.options.filter(pk__in=opt_ids))
        if not valid_opts:
            messages.warning(request, 'กรุณาเลือกตัวเลือกอย่างน้อย 1 ข้อก่อนลงคะแนน')
            return redirect('core:student_homeroom_polls')
        HomeroomPollVote.objects.filter(poll=poll, student=request.user).delete()
        for opt in valid_opts:
            HomeroomPollVote.objects.create(poll=poll, option=opt, student=request.user)
        messages.success(request, f'บันทึกการลงคะแนนเสียงหัวข้อ "{poll.title}" เรียบร้อยแล้ว')
        return redirect('core:student_homeroom_polls')

    polls_data = []
    for poll in HomeroomPoll.objects.filter(academic_year=cur_yr, room_code=hr_code).prefetch_related('options', 'votes'):
        my_opt_ids = set(poll.votes.filter(student=request.user).values_list('option_id', flat=True))
        all_votes = list(poll.votes.all())
        voter_count = len({v.student_id for v in all_votes})
        opt_rows = []
        for opt in poll.options.all():
            cnt = sum(1 for v in all_votes if v.option_id == opt.id)
            pct = round((cnt / voter_count) * 100.0, 1) if voter_count else 0.0
            opt_rows.append({'option': opt, 'count': cnt, 'percent': pct, 'is_mine': (opt.id in my_opt_ids)})
        polls_data.append({
            'poll': poll,
            'option_rows': opt_rows,
            'has_voted': bool(my_opt_ids),
            'voter_count': voter_count,
        })

    return render(request, 'homeroom/student_polls.html', {
        'hr_cls': hr_cls,
        'polls_data': polls_data,
    })


@_teacher_required
def homeroom_finance_view(request):
    setting, cur_yr, hr_cls, hr_code, students = get_homeroom_context_base()
    active_tab = (request.GET.get('tab') or request.POST.get('tab') or 'all').strip()
    if active_tab not in ('all', 'report', 'fees', 'audit', HomeroomBankAccount.TYPE_ADVANCE, HomeroomBankAccount.TYPE_DEPOSIT):
        active_tab = 'all'

    if request.method == 'POST' and hr_code:
        action = (request.POST.get('action') or '').strip()

        if action == 'save_account_info':
            acct_type = (request.POST.get('account_type') or '').strip()
            if acct_type in (HomeroomBankAccount.TYPE_ADVANCE, HomeroomBankAccount.TYPE_DEPOSIT):
                acct, _ = HomeroomBankAccount.objects.get_or_create(
                    academic_year=cur_yr, room_code=hr_code, account_type=acct_type,
                )
                acct.bank_name = (request.POST.get('bank_name') or '').strip()[:120]
                acct.account_number = (request.POST.get('account_number') or '').strip()[:60]
                acct.account_holder = (request.POST.get('account_holder') or '').strip()[:200]
                acct.note = (request.POST.get('note') or '').strip()[:300]
                acct.save()
                log_homeroom_audit(
                    cur_yr, hr_code, HomeroomAuditLog.MODULE_FINANCE,
                    'save_account_info',
                    f'แก้ไขข้อมูลธนาคาร{acct.get_account_type_display()}: {acct.bank_name or "-"} ({acct.account_number or "-"})',
                    actor=request.user,
                )
                messages.success(request, f'บันทึกข้อมูล{acct.get_account_type_display()}เรียบร้อยแล้ว')
            return redirect(f"{reverse('core:homeroom_finance')}?tab={active_tab}")

        elif action == 'add_entry':
            acct_type = (request.POST.get('account_type') or '').strip()
            if acct_type not in (HomeroomBankAccount.TYPE_ADVANCE, HomeroomBankAccount.TYPE_DEPOSIT):
                messages.error(request, 'ไม่พบประเภทบัญชีที่ระบุ')
                return redirect(f"{reverse('core:homeroom_finance')}?tab={active_tab}")
            acct, _ = HomeroomBankAccount.objects.get_or_create(
                academic_year=cur_yr, room_code=hr_code, account_type=acct_type,
            )
            desc = (request.POST.get('description') or '').strip()[:300]
            inc = _parse_decimal_amount(request.POST.get('income'))
            exp = _parse_decimal_amount(request.POST.get('expense'))
            raw_date = (request.POST.get('entry_date') or '').strip()
            try:
                entry_dt = date.fromisoformat(raw_date) if raw_date else timezone.localdate()
            except ValueError:
                entry_dt = timezone.localdate()
            if not desc:
                messages.error(request, 'กรุณาระบุชื่อรายการ')
                return redirect(f"{reverse('core:homeroom_finance')}?tab={active_tab}")
            if inc == 0 and exp == 0:
                messages.error(request, 'กรุณาระบุยอดเงินรับหรือจ่ายอย่างน้อย 1 ช่อง')
                return redirect(f"{reverse('core:homeroom_finance')}?tab={active_tab}")
            receipt_file = request.FILES.get('receipt_image')
            HomeroomFinanceEntry.objects.create(
                account=acct,
                entry_date=entry_dt,
                description=desc,
                income=inc,
                expense=exp,
                note=(request.POST.get('note') or '').strip()[:300],
                receipt_image=receipt_file,
                created_by=request.user,
            )
            log_homeroom_audit(
                cur_yr, hr_code, HomeroomAuditLog.MODULE_FINANCE,
                'add_entry',
                f'เพิ่มรายการ "{desc}" ใน{acct.get_account_type_display()} (รับ {inc:,.2f} / จ่าย {exp:,.2f})',
                actor=request.user,
            )
            messages.success(request, f'เพิ่มรายการ "{desc}" ใน{acct.get_account_type_display()}แล้ว')
            return redirect(f"{reverse('core:homeroom_finance')}?tab={active_tab}")

        elif action == 'update_entry':
            ent = get_object_or_404(
                HomeroomFinanceEntry,
                pk=_safe_int(request.POST.get('entry_id'), 0),
                account__academic_year=cur_yr,
                account__room_code=hr_code,
            )
            desc = (request.POST.get('description') or '').strip()[:300]
            inc = _parse_decimal_amount(request.POST.get('income'))
            exp = _parse_decimal_amount(request.POST.get('expense'))
            raw_date = (request.POST.get('entry_date') or '').strip()
            try:
                entry_dt = date.fromisoformat(raw_date) if raw_date else ent.entry_date
            except ValueError:
                entry_dt = ent.entry_date
            if not desc:
                messages.error(request, 'กรุณาระบุชื่อรายการ')
                return redirect(f"{reverse('core:homeroom_finance')}?tab={active_tab}")
            if inc == 0 and exp == 0:
                messages.error(request, 'กรุณาระบุยอดเงินรับหรือจ่ายอย่างน้อย 1 ช่อง')
                return redirect(f"{reverse('core:homeroom_finance')}?tab={active_tab}")
            ent.entry_date = entry_dt
            ent.description = desc
            ent.income = inc
            ent.expense = exp
            ent.note = (request.POST.get('note') or '').strip()[:300]
            if request.POST.get('remove_receipt') == '1' and ent.receipt_image:
                ent.receipt_image.delete(save=False)
                ent.receipt_image = None
            if request.FILES.get('receipt_image'):
                ent.receipt_image = request.FILES.get('receipt_image')
            ent.save()
            log_homeroom_audit(
                cur_yr, hr_code, HomeroomAuditLog.MODULE_FINANCE,
                'update_entry',
                f'แก้ไขรายการ "{desc}" ใน{ent.account.get_account_type_display()} (รับ {inc:,.2f} / จ่าย {exp:,.2f})',
                actor=request.user,
            )
            messages.success(request, f'แก้ไขรายการ "{desc}" เรียบร้อยแล้ว')
            return redirect(f"{reverse('core:homeroom_finance')}?tab={active_tab}")

        elif action == 'delete_entry':
            ent = get_object_or_404(
                HomeroomFinanceEntry,
                pk=_safe_int(request.POST.get('entry_id'), 0),
                account__academic_year=cur_yr,
                account__room_code=hr_code,
            )
            desc = ent.description
            acct_disp = ent.account.get_account_type_display()
            inc_v, exp_v = ent.income, ent.expense
            ent.delete()
            log_homeroom_audit(
                cur_yr, hr_code, HomeroomAuditLog.MODULE_FINANCE,
                'delete_entry',
                f'ลบรายการ "{desc}" จาก{acct_disp} (รับ {inc_v:,.2f} / จ่าย {exp_v:,.2f})',
                actor=request.user,
            )
            messages.info(request, f'ลบรายการ "{desc}" แล้ว')
            return redirect(f"{reverse('core:homeroom_finance')}?tab={active_tab}")

        elif action == 'transfer_between_accounts':
            direction = (request.POST.get('direction') or 'deposit_to_advance').strip()
            amt = _parse_decimal_amount(request.POST.get('amount'))
            raw_date = (request.POST.get('entry_date') or '').strip()
            try:
                entry_dt = date.fromisoformat(raw_date) if raw_date else timezone.localdate()
            except ValueError:
                entry_dt = timezone.localdate()
            try:
                transfer_between_homeroom_accounts(
                    cur_yr=cur_yr,
                    hr_code=hr_code,
                    direction=direction,
                    entry_date=entry_dt,
                    amount=amt,
                    description=(request.POST.get('description') or '').strip(),
                    note=(request.POST.get('note') or '').strip(),
                    receipt_file=request.FILES.get('receipt_image'),
                    actor=request.user,
                )
                messages.success(request, f'บันทึกรายการโอน/เบิกชดเชยระหว่าง 2 บัญชี จำนวน {amt:,.2f} บาท เรียบร้อยแล้ว')
            except ValueError as vex:
                messages.error(request, str(vex))
            return redirect(f"{reverse('core:homeroom_finance')}?tab={active_tab}")

        elif action == 'create_fee_collection':
            title = (request.POST.get('title') or '').strip()[:200]
            amt = _parse_decimal_amount(request.POST.get('amount_per_student'))
            due_raw = (request.POST.get('due_date') or '').strip()
            due_dt = None
            if due_raw:
                try:
                    due_dt = date.fromisoformat(due_raw)
                except ValueError:
                    due_dt = None
            if not title or amt <= 0:
                messages.error(request, 'กรุณาระบุชื่อรายการเก็บเงินและยอดต่อคนที่มากกว่า 0 บาท')
                return redirect(f"{reverse('core:homeroom_finance')}?tab=fees")
            col = HomeroomFeeCollection.objects.create(
                academic_year=cur_yr,
                room_code=hr_code,
                title=title,
                amount_per_student=amt,
                due_date=due_dt,
                note=(request.POST.get('note') or '').strip()[:300],
                created_by=request.user,
            )
            log_homeroom_audit(
                cur_yr, hr_code, HomeroomAuditLog.MODULE_FINANCE,
                'create_fee_collection',
                f'สร้างรอบเก็บเงินห้อง "{col.title}" (คนละ {amt:,.2f} บาท)',
                actor=request.user,
            )
            messages.success(request, f'สร้างรอบเก็บเงิน "{col.title}" เรียบร้อยแล้ว')
            return redirect(f"{reverse('core:homeroom_finance')}?tab=fees&open_fee={col.id}")

        elif action == 'delete_fee_collection':
            col = get_object_or_404(HomeroomFeeCollection, pk=_safe_int(request.POST.get('collection_id'), 0), academic_year=cur_yr, room_code=hr_code)
            c_title = col.title
            col.delete()
            log_homeroom_audit(
                cur_yr, hr_code, HomeroomAuditLog.MODULE_FINANCE,
                'delete_fee_collection',
                f'ลบรอบเก็บเงินห้อง "{c_title}"',
                actor=request.user,
            )
            messages.info(request, f'ลบรอบเก็บเงิน "{c_title}" แล้ว')
            return redirect(f"{reverse('core:homeroom_finance')}?tab=fees")

        elif action == 'toggle_fee_payment':
            col = get_object_or_404(HomeroomFeeCollection, pk=_safe_int(request.POST.get('collection_id'), 0), academic_year=cur_yr, room_code=hr_code)
            stu = get_object_or_404(User, pk=_safe_int(request.POST.get('student_id'), 0), role=User.ROLE_STUDENT, room_code=hr_code)
            pay, _ = HomeroomFeePayment.objects.get_or_create(collection=col, student=stu)
            new_paid = (request.POST.get('is_paid') == '1') if ('is_paid' in request.POST) else (not pay.is_paid)
            pay.is_paid = new_paid
            if new_paid:
                pay.paid_amount = _parse_decimal_amount(request.POST.get('paid_amount')) or col.amount_per_student
                pay.paid_at = timezone.now()
            else:
                pay.paid_amount = Decimal('0.00')
                pay.paid_at = None
            if 'note' in request.POST:
                pay.note = (request.POST.get('note') or '').strip()[:200]
            pay.updated_by = request.user
            pay.save()
            room_lbl = hr_cls.name if hr_cls else hr_code
            summary = build_single_fee_collection_summary(col, room_lbl, students)
            if request.POST.get('ajax') == '1':
                return JsonResponse({
                    'ok': True,
                    'collection_id': col.id,
                    'student_id': stu.id,
                    'is_paid': pay.is_paid,
                    'paid_count': summary['paid_count'],
                    'unpaid_count': summary['unpaid_count'],
                    'total_collected_fmt': summary['total_collected_fmt'],
                    'pending_deposit_fmt': summary['pending_deposit_fmt'],
                    'line_unpaid_text': summary['line_unpaid_text'],
                })
            return redirect(f"{reverse('core:homeroom_finance')}?tab=fees&open_fee={col.id}")

        elif action == 'bulk_mark_fee_payments':
            col = get_object_or_404(HomeroomFeeCollection, pk=_safe_int(request.POST.get('collection_id'), 0), academic_year=cur_yr, room_code=hr_code)
            mark_done = (request.POST.get('mark_paid') == '1')
            now_dt = timezone.now() if mark_done else None
            for st in students:
                pay, _ = HomeroomFeePayment.objects.get_or_create(collection=col, student=st)
                pay.is_paid = mark_done
                pay.paid_amount = col.amount_per_student if mark_done else Decimal('0.00')
                pay.paid_at = now_dt
                pay.updated_by = request.user
                pay.save()
            messages.success(request, f'อัปเดตสถานะทั้งห้องเป็น {"ชำระแล้ว" if mark_done else "ยังไม่ชำระ"} ใน "{col.title}" แล้ว')
            return redirect(f"{reverse('core:homeroom_finance')}?tab=fees&open_fee={col.id}")

        elif action == 'push_unpaid_fee_waitlist':
            col = get_object_or_404(HomeroomFeeCollection, pk=_safe_int(request.POST.get('collection_id'), 0), academic_year=cur_yr, room_code=hr_code)
            paid_ids = set(col.payments.filter(is_paid=True).values_list('student_id', flat=True))
            targets = [st for st in students if st.id not in paid_ids]
            cnt = add_students_to_waitlist(
                targets,
                reason=f'ยังไม่ชำระค่าเก็บเงินห้อง "{col.title}" ({col.amount_per_student:,.2f} บาท)',
                source_type=HomeroomWaitlistEntry.SOURCE_MANUAL,
                room_code=hr_code,
                academic_year=cur_yr,
                actor=request.user,
                source_ref=f'fee_{col.id}',
            )
            log_homeroom_audit(
                cur_yr, hr_code, HomeroomAuditLog.MODULE_FINANCE,
                'push_unpaid_fee_waitlist',
                f'ส่งผู้ค้างชำระ "{col.title}" เข้าว่าที่ {cnt} คน',
                actor=request.user,
            )
            messages.success(request, f'ส่งผู้ค้างชำระ "{col.title}" เข้าตารางว่าที่แล้ว {cnt} คน')
            return redirect(f"{reverse('core:homeroom_finance')}?tab=fees&open_fee={col.id}")

        elif action == 'deposit_fee_collection':
            col = get_object_or_404(HomeroomFeeCollection, pk=_safe_int(request.POST.get('collection_id'), 0), academic_year=cur_yr, room_code=hr_code)
            try:
                _, delta = deposit_fee_collection_to_room_account(col, cur_yr, hr_code, actor=request.user)
                messages.success(request, f'นำยอดเงินที่เก็บได้จำนวน {delta:,.2f} บาท เข้าบัญชีเงินห้อง (รายการรับ) เรียบร้อยแล้ว')
            except ValueError as vex:
                messages.warning(request, str(vex))
            return redirect(f"{reverse('core:homeroom_finance')}?tab=fees&open_fee={col.id}")

    start_raw = (request.GET.get('start_date') or '').strip()
    end_raw = (request.GET.get('end_date') or '').strip()
    start_dt = None
    end_dt = None
    if start_raw:
        try:
            start_dt = date.fromisoformat(start_raw)
        except ValueError:
            start_dt = None
    if end_raw:
        try:
            end_dt = date.fromisoformat(end_raw)
        except ValueError:
            end_dt = None
    if start_dt and end_dt and end_dt < start_dt:
        start_dt, end_dt = end_dt, start_dt

    fin_ctx = _get_homeroom_finance_context(cur_yr, hr_cls, hr_code, start_date=start_dt, end_date=end_dt)
    first_advisor = get_first_advisor_signature(cur_yr, hr_code)

    if request.GET.get('export') == 'xlsx' and hr_code:
        xlsx_bytes = _build_finance_report_excel_bytes(hr_cls, hr_code, cur_yr, fin_ctx, first_advisor=first_advisor)
        resp = HttpResponse(
            xlsx_bytes,
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        )
        resp['Content-Disposition'] = f'attachment; filename="homeroom_finance_{hr_code}_{cur_yr}.xlsx"'
        return resp

    fin_ctx.update({
        'hr_cls': hr_cls,
        'hr_code': hr_code,
        'cur_yr': cur_yr,
        'active_tab': active_tab,
        'today_iso': timezone.localdate().isoformat(),
        'first_advisor': first_advisor,
        'fee_collections': build_fee_collections_context(cur_yr, hr_code, hr_cls, students),
        'open_fee_id': _safe_int(request.GET.get('open_fee'), 0),
        'audit_logs': get_homeroom_audit_logs(cur_yr, hr_code, limit=150),
    })
    return render(request, 'homeroom/finance.html', fin_ctx)


@_homeroom_student_required
def student_homeroom_finance_view(request):
    return HttpResponseForbidden('เมนูบัญชีห้องสงวนสิทธิ์เฉพาะครูประจำชั้นเท่านั้น')


@_teacher_required
def homeroom_profile_summary_view(request):
    setting, cur_yr, hr_cls, hr_code, students = get_homeroom_context_base()
    active_fields, required_fields, prof_map = _get_student_profiles_and_fields(students)
    if request.method == 'POST' and hr_code:
        action = (request.POST.get('action') or '').strip()
        if action == 'push_profile_incomplete_waitlist':
            targets = [st for st in students if not prof_map[st.id].is_completed(required_fields)]
            cnt = add_students_to_waitlist(
                targets,
                reason='ยังกรอกรายละเอียดส่วนตัวห้องของฉันไม่ครบถ้วน',
                source_type=HomeroomWaitlistEntry.SOURCE_PROFILE,
                room_code=hr_code,
                academic_year=cur_yr,
                actor=request.user,
                source_ref=f'profile_{cur_yr}',
            )
            messages.success(request, f'ส่งนักเรียนที่ยังกรอกข้อมูลส่วนตัวไม่ครบเข้าว่าที่แล้ว {cnt} คน')
            return redirect('core:homeroom_profile_summary')

    analytics = build_homeroom_profile_analytics(
        hr_cls, hr_code, cur_yr, students, active_fields, required_fields, prof_map
    )

    if request.GET.get('export') == 'xlsx' and hr_code:
        xlsx_bytes = build_profile_summary_excel_bytes(hr_cls, hr_code, cur_yr, analytics)
        resp = HttpResponse(
            xlsx_bytes,
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        )
        resp['Content-Disposition'] = f'attachment; filename="homeroom_profile_summary_{hr_code}_{cur_yr}.xlsx"'
        return resp

    ctx = {
        'hr_cls': hr_cls,
        'hr_code': hr_code,
        'cur_yr': cur_yr,
    }
    ctx.update(analytics)
    return render(request, 'homeroom/profile_summary.html', ctx)


def _parse_optional_float(raw, min_val=0.0, max_val=None):
    s = (raw or '').strip()
    if s == '':
        return None
    val = float(s)
    if val < min_val:
        val = min_val
    if max_val is not None and val > max_val:
        val = max_val
    return round(val, 2)


@_teacher_required
def homeroom_grades_template_view(request):
    """ดาวน์โหลด Template สำหรับนำเข้าเกรดเฉลี่ยรวม GPA (.xlsx / .csv)"""
    setting, cur_yr, hr_cls, hr_code, students = get_homeroom_context_base()
    selected_semester = '2' if request.GET.get('semester') == '2' else '1'
    lang = 'en' if request.GET.get('lang') == 'en' else 'th'
    fmt = (request.GET.get('fmt') or 'xlsx').strip().lower()
    room_slug = hr_code or 'homeroom'
    if fmt == 'csv':
        headers, rows = build_gpa_template_data(students, lang=lang)
        fname = f'template_gpa_{room_slug}_{cur_yr}_t{selected_semester}.csv'
        return csv_template_response(headers, rows, fname)
    wb = build_gpa_template_workbook(hr_cls, hr_code, cur_yr, selected_semester, students, lang=lang)
    fname = f'template_gpa_{room_slug}_{cur_yr}_t{selected_semester}.xlsx'
    return workbook_response(wb, fname)


@_teacher_required
def homeroom_grades_view(request):
    setting, cur_yr, hr_cls, hr_code, students = get_homeroom_context_base()
    selected_semester = '2' if (request.POST.get('semester') or request.GET.get('semester')) == '2' else '1'
    import_unknown_ids = []
    import_draft_text = ''

    if request.method == 'POST' and hr_code:
        action = request.POST.get('action', '')
        config, _ = HomeroomGradeConfig.objects.get_or_create(
            academic_year=cur_yr,
            room_code=hr_code,
        )

        if action == 'toggle_input_open':
            t_sem = '2' if request.POST.get('target_semester') == '2' else '1'
            if request.POST.get('is_open') in ('1', 'true', 'on'):
                new_val = True
            elif request.POST.get('is_open') in ('0', 'false', 'off'):
                new_val = False
            else:
                new_val = not (config.term2_input_open if t_sem == '2' else config.term1_input_open)
            if t_sem == '2':
                config.term2_input_open = new_val
            else:
                config.term1_input_open = new_val
            config.save()
            state_lbl = 'เปิด' if new_val else 'ปิด'
            messages.success(request, f'{state_lbl}ให้นักเรียนกรอกคะแนน ภาคเรียนที่ {t_sem} แล้ว')
            log_homeroom_audit(
                cur_yr, hr_code, 'grades', f'toggle_term{t_sem}',
                f'{state_lbl}การกรอกคะแนนนักเรียน เทอม {t_sem}', actor=request.user,
            )
            return redirect(f"{reverse('core:homeroom_grades')}?semester={selected_semester}")

        if action == 'add_subject':
            sem = '2' if request.POST.get('semester') == '2' else '1'
            name = (request.POST.get('name') or '').strip()
            code = (request.POST.get('subject_code') or '').strip()[:30]
            if not name:
                messages.error(request, 'กรุณาระบุชื่อรายวิชา')
                return redirect(f"{reverse('core:homeroom_grades')}?semester={sem}")
            try:
                credits = Decimal((request.POST.get('credits') or '1.00').strip()).quantize(Decimal('0.01'))
                if credits < Decimal('0.00'):
                    credits = Decimal('1.00')
            except (InvalidOperation, ValueError):
                credits = Decimal('1.00')

            pre_m = _parse_optional_float(request.POST.get('pre_midterm_max'), 0.0)
            mid_m = _parse_optional_float(request.POST.get('midterm_max'), 0.0)
            post_m = _parse_optional_float(request.POST.get('post_midterm_max'), 0.0)
            fin_m = _parse_optional_float(request.POST.get('final_max'), 0.0)

            max_ord = (
                HomeroomGradeSubject.objects.filter(
                    academic_year=cur_yr, room_code=hr_code, semester=sem
                ).aggregate(m=Max('order_no')).get('m') or 0
            )
            HomeroomGradeSubject.objects.create(
                academic_year=cur_yr,
                room_code=hr_code,
                semester=sem,
                order_no=max_ord + 1,
                subject_code=code,
                name=name[:150],
                credits=credits,
                pre_midterm_max=pre_m if pre_m is not None else 20.0,
                midterm_max=mid_m if mid_m is not None else 20.0,
                post_midterm_max=post_m if post_m is not None else 30.0,
                final_max=fin_m if fin_m is not None else 30.0,
            )
            messages.success(request, f'เพิ่มรายวิชา "{name}" (เทอม {sem}) เรียบร้อยแล้ว')
            log_homeroom_audit(
                cur_yr, hr_code, 'grades', 'add_subject',
                f'เพิ่มวิชา {code} {name} (เทอม {sem})', actor=request.user,
            )
            return redirect(f"{reverse('core:homeroom_grades')}?semester={sem}")

        if action == 'edit_subject':
            subj = get_object_or_404(
                HomeroomGradeSubject,
                pk=request.POST.get('subject_id'),
                academic_year=cur_yr,
                room_code=hr_code,
            )
            name = (request.POST.get('name') or '').strip()
            if name:
                subj.name = name[:150]
            subj.subject_code = (request.POST.get('subject_code') or '').strip()[:30]
            try:
                cr = Decimal((request.POST.get('credits') or str(subj.credits)).strip()).quantize(Decimal('0.01'))
                if cr >= Decimal('0.00'):
                    subj.credits = cr
            except (InvalidOperation, ValueError):
                pass
            for attr, field_name in (
                ('pre_midterm_max', 'pre_midterm_max'),
                ('midterm_max', 'midterm_max'),
                ('post_midterm_max', 'post_midterm_max'),
                ('final_max', 'final_max'),
            ):
                parsed = _parse_optional_float(request.POST.get(field_name), 0.0)
                if parsed is not None:
                    setattr(subj, attr, parsed)
            subj.is_active = (request.POST.get('is_active') == '1')
            subj.save()
            messages.success(request, f'อัปเดตรายวิชา "{subj.name}" เรียบร้อยแล้ว')
            return redirect(f"{reverse('core:homeroom_grades')}?semester={subj.semester}")

        if action == 'delete_subject':
            subj = get_object_or_404(
                HomeroomGradeSubject,
                pk=request.POST.get('subject_id'),
                academic_year=cur_yr,
                room_code=hr_code,
            )
            sem = subj.semester
            sname = subj.name
            subj.delete()
            messages.success(request, f'ลบรายวิชา "{sname}" เรียบร้อยแล้ว')
            return redirect(f"{reverse('core:homeroom_grades')}?semester={sem}")

        if action == 'copy_subjects_t1_to_t2':
            t1_subs = list(
                HomeroomGradeSubject.objects.filter(
                    academic_year=cur_yr, room_code=hr_code, semester=HomeroomGradeSubject.SEMESTER_1
                ).order_by('order_no', 'id')
            )
            existing_names = set(
                HomeroomGradeSubject.objects.filter(
                    academic_year=cur_yr, room_code=hr_code, semester=HomeroomGradeSubject.SEMESTER_2
                ).values_list('name', flat=True)
            )
            max_ord = (
                HomeroomGradeSubject.objects.filter(
                    academic_year=cur_yr, room_code=hr_code, semester=HomeroomGradeSubject.SEMESTER_2
                ).aggregate(m=Max('order_no')).get('m') or 0
            )
            created_cnt = 0
            for s in t1_subs:
                if s.name in existing_names:
                    continue
                max_ord += 1
                HomeroomGradeSubject.objects.create(
                    academic_year=cur_yr,
                    room_code=hr_code,
                    semester=HomeroomGradeSubject.SEMESTER_2,
                    order_no=max_ord,
                    subject_code=s.subject_code,
                    name=s.name,
                    credits=s.credits,
                    pre_midterm_max=s.pre_midterm_max,
                    midterm_max=s.midterm_max,
                    post_midterm_max=s.post_midterm_max,
                    final_max=s.final_max,
                    is_active=s.is_active,
                )
                created_cnt += 1
            messages.success(request, f'คัดลอกรายวิชาจากเทอม 1 มาเทอม 2 จำนวน {created_cnt} วิชาแล้ว')
            return redirect(f"{reverse('core:homeroom_grades')}?semester=2")

        if action == 'save_gpa_manual':
            sem = '2' if request.POST.get('semester') == '2' else '1'
            saved_cnt = 0
            cleared_cnt = 0
            bad_entries = []
            for st in students:
                raw_gpa = (request.POST.get(f'gpa_{st.id}') or '').strip()
                raw_note = (request.POST.get(f'note_{st.id}') or '').strip()[:200]
                if not raw_gpa:
                    del_cnt, _ = HomeroomStudentTermGPA.objects.filter(
                        academic_year=cur_yr, room_code=hr_code, student=st, semester=sem
                    ).delete()
                    cleared_cnt += del_cnt
                    continue
                try:
                    dec_val = Decimal(raw_gpa).quantize(Decimal('0.01'))
                    if dec_val < Decimal('0.00') or dec_val > Decimal('4.00'):
                        raise ValueError('range')
                except (InvalidOperation, ValueError):
                    bad_entries.append(st.student_id or st.get_full_name())
                    continue
                HomeroomStudentTermGPA.objects.update_or_create(
                    academic_year=cur_yr,
                    room_code=hr_code,
                    student=st,
                    semester=sem,
                    defaults={'gpa': dec_val, 'note': raw_note, 'updated_by': request.user},
                )
                saved_cnt += 1
            if bad_entries:
                messages.warning(request, f'พบเกรดไม่ถูกต้อง ({", ".join(bad_entries[:5])}) ต้องอยู่ระหว่าง 0.00 - 4.00')
            messages.success(request, f'บันทึกเกรดเฉลี่ย ภาคเรียนที่ {sem} จำนวน {saved_cnt} คน (ล้างข้อมูล {cleared_cnt} คน)')
            log_homeroom_audit(
                cur_yr, hr_code, 'grades', 'save_gpa_manual',
                f'บันทึกเกรดเทอม {sem} ({saved_cnt} คน)', actor=request.user,
            )
            return redirect(f"{reverse('core:homeroom_grades')}?semester={sem}#statSummary")

        if action == 'import_gpa_batch':
            sem = '2' if request.POST.get('semester') == '2' else '1'
            import_draft_text = request.POST.get('import_text') or ''
            valid_rows, unknown_ids, invalid_rows, imp_meta = parse_gpa_import_data_with_meta(
                students,
                raw_text=import_draft_text,
                uploaded_file=request.FILES.get('import_file'),
            )
            if imp_meta.get('header_error'):
                messages.error(request, imp_meta['header_error'])
            elif unknown_ids and request.POST.get('confirm_partial') != '1':
                import_unknown_ids = unknown_ids
                if not import_draft_text.strip() and valid_rows:
                    lines_draft = ['เลขประจำตัว\tเกรดเฉลี่ย\tหมายเหตุ']
                    for st_item, dec_item, note_item in valid_rows:
                        lines_draft.append(f'{st_item.student_id}\t{dec_item:.2f}\t{note_item}')
                    import_draft_text = '\n'.join(lines_draft)
                messages.warning(
                    request,
                    f'ไม่พบเลขประจำตัวนักเรียนในห้อง {len(unknown_ids)} คน: {", ".join(unknown_ids)} — กรุณาตรวจสอบหรือยืนยันนำเข้าเฉพาะรายชื่อที่พบ',
                )
            elif not valid_rows:
                messages.error(request, 'ไม่พบข้อมูลเกรดเฉลี่ยที่ถูกต้องสำหรับนำเข้า')
            else:
                for st, dec_val, note in valid_rows:
                    HomeroomStudentTermGPA.objects.update_or_create(
                        academic_year=cur_yr,
                        room_code=hr_code,
                        student=st,
                        semester=sem,
                        defaults={'gpa': dec_val, 'note': note, 'updated_by': request.user},
                    )
                if invalid_rows:
                    messages.warning(request, f'บางแถวไม่สามารถอ่านได้ ({len(invalid_rows)} แถว): {"; ".join(invalid_rows[:3])}')
                messages.success(request, f'นำเข้าเกรดเฉลี่ย ภาคเรียนที่ {sem} สำเร็จ {len(valid_rows)} คน')
                log_homeroom_audit(
                    cur_yr, hr_code, 'grades', 'import_gpa_batch',
                    f'นำเข้าเกรดเทอม {sem} ({len(valid_rows)} คน)', actor=request.user,
                )
                return redirect(f"{reverse('core:homeroom_grades')}?semester={sem}#statSummary")

        if action == 'clear_term_gpa':
            sem = '2' if request.POST.get('semester') == '2' else '1'
            deleted_cnt, _ = HomeroomStudentTermGPA.objects.filter(
                academic_year=cur_yr, room_code=hr_code, semester=sem
            ).delete()
            messages.info(request, f'ล้างข้อมูลเกรดเฉลี่ย ภาคเรียนที่ {sem} แล้ว ({deleted_cnt} รายการ)')
            return redirect(f"{reverse('core:homeroom_grades')}?semester={sem}")

        if action == 'push_grades_missing_waitlist':
            g_ctx = build_teacher_grades_context(cur_yr, hr_code, students, selected_semester=selected_semester)
            targets = [
                r['student'] for r in g_ctx.get('student_midterm_rows', [])
                if r.get('total_subjects', 0) > 0 and r.get('filled_cnt', 0) < r.get('total_subjects', 0)
            ]
            cnt = add_students_to_waitlist(
                targets,
                reason=f'ยังกรอกคะแนนกลางภาค (ภาคเรียนที่ {selected_semester}) ไม่ครบทุกวิชา',
                source_type=HomeroomWaitlistEntry.SOURCE_MANUAL,
                room_code=hr_code,
                academic_year=cur_yr,
                actor=request.user,
                source_ref=f'grades_mid_t{selected_semester}_{cur_yr}',
            )
            messages.success(request, f'ส่งนักเรียนที่ค้างกรอกคะแนนกลางภาคเข้าว่าที่แล้ว {cnt} คน')
            return redirect(f"{reverse('core:homeroom_grades')}?semester={selected_semester}")

        if action == 'push_grade_student_waitlist':
            st_obj = get_object_or_404(User, pk=_safe_int(request.POST.get('student_id'), 0), role=User.ROLE_STUDENT)
            cnt = add_students_to_waitlist(
                [st_obj],
                reason=f'ยังกรอกคะแนนกลางภาค (ภาคเรียนที่ {selected_semester}) ไม่ครบถ้วน',
                source_type=HomeroomWaitlistEntry.SOURCE_MANUAL,
                room_code=hr_code,
                academic_year=cur_yr,
                actor=request.user,
                source_ref=f'grades_mid_t{selected_semester}_{cur_yr}_u{st_obj.id}',
            )
            messages.success(request, f'ส่ง {st_obj.get_full_name()} เข้าว่าที่แล้ว ({cnt} รายการ)')
            return redirect(f"{reverse('core:homeroom_grades')}?semester={selected_semester}")

    ctx = build_teacher_grades_context(cur_yr, hr_code, students, selected_semester=selected_semester)

    if request.GET.get('export') == 'xlsx' and hr_code:
        xlsx_bytes = build_grades_excel_bytes(
            hr_cls,
            hr_code,
            cur_yr,
            selected_semester,
            ctx['active_term_stats'],
            ctx['combined_stats'] if selected_semester == '2' else None,
        )
        resp = HttpResponse(
            xlsx_bytes,
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        )
        resp['Content-Disposition'] = f'attachment; filename="homeroom_grades_{hr_code}_term{selected_semester}_{cur_yr}.xlsx"'
        return resp

    missing_midterm_count = sum(
        1 for r in ctx.get('student_midterm_rows', [])
        if r.get('total_subjects', 0) > 0 and r.get('filled_cnt', 0) < r.get('total_subjects', 0)
    )
    ctx.update({
        'hr_cls': hr_cls,
        'hr_code': hr_code,
        'cur_yr': cur_yr,
        'missing_midterm_count': missing_midterm_count,
        'import_unknown_ids': import_unknown_ids,
        'import_draft_text': import_draft_text,
    })
    return render(request, 'homeroom/grades.html', ctx)


@_homeroom_student_required
def student_homeroom_grades_view(request):
    setting, cur_yr, hr_cls, hr_code, students = get_homeroom_context_base()
    selected_semester = '2' if (request.POST.get('semester') or request.GET.get('semester')) == '2' else '1'

    if request.method == 'POST' and request.POST.get('action') == 'save_scores' and hr_code:
        config, _ = HomeroomGradeConfig.objects.get_or_create(
            academic_year=cur_yr,
            room_code=hr_code,
        )
        is_open = config.term2_input_open if selected_semester == '2' else config.term1_input_open
        if not is_open:
            messages.error(request, f'ขณะนี้ครูที่ปรึกษาปิดการกรอกคะแนน ภาคเรียนที่ {selected_semester} อยู่')
            return redirect(f"{reverse('core:student_homeroom_grades')}?semester={selected_semester}")

        subjects = list(
            HomeroomGradeSubject.objects.filter(
                academic_year=cur_yr,
                room_code=hr_code,
                semester=selected_semester,
                is_active=True,
            )
        )
        saved_cnt = 0
        for subj in subjects:
            pre_v = _parse_optional_float(request.POST.get(f'pre_{subj.id}'), 0.0, subj.pre_midterm_max)
            mid_v = _parse_optional_float(request.POST.get(f'mid_{subj.id}'), 0.0, subj.midterm_max)
            post_v = _parse_optional_float(request.POST.get(f'post_{subj.id}'), 0.0, subj.post_midterm_max)
            fin_v = _parse_optional_float(request.POST.get(f'final_{subj.id}'), 0.0, subj.final_max)

            if pre_v is None and mid_v is None and post_v is None and fin_v is None:
                HomeroomStudentSubjectScore.objects.filter(subject=subj, student=request.user).delete()
            else:
                HomeroomStudentSubjectScore.objects.update_or_create(
                    subject=subj,
                    student=request.user,
                    defaults={
                        'pre_midterm_score': pre_v,
                        'midterm_score': mid_v,
                        'post_midterm_score': post_v,
                        'final_score': fin_v,
                    },
                )
                saved_cnt += 1

        messages.success(request, f'บันทึกคะแนน ภาคเรียนที่ {selected_semester} ({saved_cnt} วิชา) และคำนวณเป้าหมายเกรดเรียบร้อยแล้ว')
        return redirect(f"{reverse('core:student_homeroom_grades')}?semester={selected_semester}")

    ctx = build_student_grades_context(
        cur_yr, hr_code, students, request.user, selected_semester=selected_semester
    )
    ctx.update({
        'hr_cls': hr_cls,
        'hr_code': hr_code,
        'cur_yr': cur_yr,
    })
    return render(request, 'homeroom/student_grades.html', ctx)


def _save_personality_submission(cur_yr, hr_code, student, answers_map, config):
    """คำนวณและบันทึกผลวิเคราะห์ลักษณะ 44 ข้อลง HomeroomPersonalityResponse"""
    questions = get_effective_personality_questions(config)
    result = score_personality_answers(answers_map, questions=questions)
    b5 = result['big5']
    grit = result['grit']
    mbti_t = result['mbti']['type']

    resp, _ = HomeroomPersonalityResponse.objects.update_or_create(
        academic_year=cur_yr,
        room_code=hr_code,
        student=student,
        defaults={
            'answers_json': json.dumps(result['answers'], ensure_ascii=False),
            'result_json': json.dumps(result, ensure_ascii=False),
            'big5_o': b5['O']['avg'],
            'big5_c': b5['C']['avg'],
            'big5_e': b5['E']['avg'],
            'big5_a': b5['A']['avg'],
            'big5_n': b5['N']['avg'],
            'mbti_type': mbti_t,
            'grit_ci': grit['ci'],
            'grit_pe': grit['pe'],
            'grit_score': grit['overall'],
        },
    )
    return resp, result


@_teacher_required
def homeroom_personality_summary_view(request):
    setting, cur_yr, hr_cls, hr_code, students = get_homeroom_context_base()
    config = None
    responses_map = {}
    if hr_code:
        config, _ = HomeroomPersonalityConfig.objects.get_or_create(
            academic_year=cur_yr, room_code=hr_code
        )
        for r in HomeroomPersonalityResponse.objects.filter(
            academic_year=cur_yr, room_code=hr_code, student__in=students
        ).select_related('student'):
            responses_map[r.student_id] = r

    if request.method == 'POST' and hr_code:
        action = (request.POST.get('action') or '').strip()
        if action == 'push_personality_pending_waitlist':
            targets = [st for st in students if st.id not in responses_map]
            cnt = add_students_to_waitlist(
                targets,
                reason='ยังไม่ทำแบบประเมินวิเคราะห์ลักษณะ (44 ข้อ)',
                source_type=HomeroomWaitlistEntry.SOURCE_MANUAL,
                room_code=hr_code,
                academic_year=cur_yr,
                actor=request.user,
                source_ref=f'personality_pending_{cur_yr}',
            )
            messages.success(request, f'ส่งนักเรียนที่ยังไม่ทำแบบวิเคราะห์ลักษณะเข้าว่าที่แล้ว {cnt} คน')
            return redirect('core:homeroom_personality_summary')
        if action == 'push_personality_student_waitlist':
            st_obj = get_object_or_404(User, pk=_safe_int(request.POST.get('student_id'), 0), role=User.ROLE_STUDENT)
            cnt = add_students_to_waitlist(
                [st_obj],
                reason='ยังไม่ทำแบบประเมินวิเคราะห์ลักษณะ (44 ข้อ)',
                source_type=HomeroomWaitlistEntry.SOURCE_MANUAL,
                room_code=hr_code,
                academic_year=cur_yr,
                actor=request.user,
                source_ref=f'personality_pending_{cur_yr}_u{st_obj.id}',
            )
            messages.success(request, f'ส่ง {st_obj.get_full_name()} เข้าว่าที่แล้ว ({cnt} รายการ)')
            return redirect('core:homeroom_personality_summary')

    mbti_filter = (request.GET.get('mbti') or '').strip().upper()
    grit_filter = (request.GET.get('grit') or '').strip()
    q = (request.GET.get('q') or '').strip()

    ctx = build_personality_summary_context(
        hr_cls, hr_code, cur_yr, students, config, responses_map,
        mbti_filter=mbti_filter, grit_filter=grit_filter, q=q,
    )

    if request.GET.get('export') == 'xlsx' and hr_code:
        xlsx_bytes = build_personality_excel_bytes(hr_cls, hr_code, cur_yr, ctx)
        resp = HttpResponse(
            xlsx_bytes,
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        )
        resp['Content-Disposition'] = f'attachment; filename="homeroom_personality_{hr_code}_{cur_yr}.xlsx"'
        return resp

    ctx.update({
        'hr_cls': hr_cls,
        'hr_code': hr_code,
        'cur_yr': cur_yr,
        'config': config,
        'mbti_filter': mbti_filter,
        'grit_filter': grit_filter,
        'q': q,
    })
    return render(request, 'homeroom/personality_summary.html', ctx)


@_homeroom_student_required
def student_homeroom_personality_view(request):
    setting, cur_yr, hr_cls, hr_code, students = get_homeroom_context_base()
    config, _ = HomeroomPersonalityConfig.objects.get_or_create(
        academic_year=cur_yr, room_code=hr_code
    )
    questions = get_effective_personality_questions(config)
    existing = HomeroomPersonalityResponse.objects.filter(
        academic_year=cur_yr, room_code=hr_code, student=request.user
    ).first()

    if request.method == 'POST' and hr_code:
        if not config.is_open:
            messages.error(request, 'ขณะนี้ครูที่ปรึกษาปิดรับการทำแบบวิเคราะห์ลักษณะอยู่')
            return redirect('core:student_homeroom_personality')
        if existing and not config.allow_retake:
            messages.error(request, 'คุณได้ส่งแบบวิเคราะห์ลักษณะแล้ว และครูที่ปรึกษาปิดการทำซ้ำไว้')
            return redirect('core:student_homeroom_personality')

        answers_map = {q['id']: request.POST.get(f'q_{q["id"]}') for q in questions}
        try:
            _, res = _save_personality_submission(cur_yr, hr_code, request.user, answers_map, config)
            messages.success(
                request,
                f'บันทึกผลแบบวิเคราะห์ลักษณะ 44 ข้อเรียบร้อยแล้ว (MBTI: {res["mbti"]["type"]} · Grit: {res["grit"]["overall"]:.2f})',
            )
            return redirect('core:student_homeroom_personality')
        except ValueError as vex:
            messages.error(request, str(vex))

    existing_answers = existing.get_answers_dict() if existing else {}
    existing_result = existing.get_result_dict() if existing else {}
    return render(request, 'homeroom/student_personality.html', {
        'hr_cls': hr_cls,
        'hr_code': hr_code,
        'cur_yr': cur_yr,
        'config': config,
        'questions': questions,
        'questions_json': json.dumps(questions, ensure_ascii=False),
        'existing_response': existing,
        'existing_answers_json': json.dumps(existing_answers, ensure_ascii=False),
        'existing_result_json': json.dumps(existing_result, ensure_ascii=False),
    })


@_homeroom_student_required
def api_student_homeroom_personality_submit(request):
    if request.method != 'POST':
        return JsonResponse({'ok': False, 'error': 'Method not allowed'}, status=405)

    _, cur_yr, _, hr_code, _ = get_homeroom_context_base()
    if not hr_code:
        return JsonResponse({'ok': False, 'error': 'ไม่พบข้อมูลห้องประจำชั้น'}, status=400)

    config, _ = HomeroomPersonalityConfig.objects.get_or_create(
        academic_year=cur_yr, room_code=hr_code
    )
    if not config.is_open:
        return JsonResponse({'ok': False, 'error': 'ขณะนี้ครูที่ปรึกษาปิดรับการทำแบบวิเคราะห์ลักษณะอยู่'}, status=403)

    existing = HomeroomPersonalityResponse.objects.filter(
        academic_year=cur_yr, room_code=hr_code, student=request.user
    ).first()
    if existing and not config.allow_retake:
        return JsonResponse({'ok': False, 'error': 'คุณส่งแบบประเมินแล้ว และไม่อนุญาตให้ทำซ้ำ'}, status=403)

    try:
        body = json.loads(request.body.decode('utf-8') or '{}')
    except Exception:
        body = {}
    answers_map = body.get('answers') if isinstance(body, dict) and isinstance(body.get('answers'), dict) else request.POST

    try:
        resp, result = _save_personality_submission(cur_yr, hr_code, request.user, answers_map, config)
    except ValueError as vex:
        return JsonResponse({'ok': False, 'error': str(vex)}, status=400)

    return JsonResponse({
        'ok': True,
        'response_id': resp.id,
        'show_result': bool(config.show_result_to_student),
        'result': result if config.show_result_to_student else None,
        'message': 'บันทึกคำตอบและผลวิเคราะห์ลักษณะเรียบร้อยแล้ว',
    })


