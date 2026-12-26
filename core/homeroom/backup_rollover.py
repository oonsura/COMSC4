"""Full room backup (ZIP) and academic-year settings rollover helpers."""
import io
import json
import zipfile

from django.db import transaction

from core.models import (
    HomeroomAdvisor,
    HomeroomAuditLog,
    HomeroomHoliday,
    HomeroomHolidayType,
    HomeroomProfileField,
    HomeroomTask,
    HomeroomWaitlistDuty,
    HomeroomWaitlistEntry,
    HomeroomWorkingWeekend,
)
from .audit import log_homeroom_audit


def build_homeroom_backup_zip_bytes(hr_cls, hr_code, cur_yr, roster_xlsx_bytes, contacts_xlsx_bytes, finance_xlsx_bytes):
    """สร้างไฟล์ ZIP สำรองข้อมูลห้องของฉันครบทั้ง Excel 3 ชุดและ JSON ข้อมูลตั้งค่า/ประวัติ"""
    advisors = list(
        HomeroomAdvisor.objects.filter(academic_year=cur_yr, room_code=hr_code)
        .order_by('order_no', 'id')
        .values('order_no', 'full_name', 'phone', 'office_room')
    )
    waitlist_duties = list(
        HomeroomWaitlistDuty.objects.order_by('order_no', 'id')
        .values('order_no', 'name', 'description', 'waitlist_cost', 'is_active')
    )
    holiday_types = list(
        HomeroomHolidayType.objects.order_by('order_no', 'id')
        .values('order_no', 'name', 'color_hex', 'bg_color_hex', 'is_default')
    )
    holidays = [
        {
            'date': h.holiday_date.isoformat(),
            'title': h.title,
            'type': h.holiday_type.name if h.holiday_type else '',
            'note': h.note,
        }
        for h in HomeroomHoliday.objects.filter(academic_year=cur_yr, room_code=hr_code).select_related('holiday_type')
    ]
    working_weekends = [
        {
            'date': ww.work_date.isoformat(),
            'created_by': ww.created_by.get_full_name() if ww.created_by else '',
            'created_at': ww.created_at.isoformat(),
        }
        for ww in HomeroomWorkingWeekend.objects.filter(
            academic_year=cur_yr, room_code=hr_code
        ).select_related('created_by')
    ]
    profile_fields = list(
        HomeroomProfileField.objects.order_by('order_no', 'id')
        .values('order_no', 'section_name', 'field_key', 'label', 'field_type', 'is_required', 'is_active')
    )
    tasks = [
        {
            'title': t.title,
            'category': t.category,
            'description': t.description,
            'due_date': t.due_date.isoformat() if t.due_date else '',
        }
        for t in HomeroomTask.objects.filter(academic_year=cur_yr, room_code=hr_code)
    ]
    waitlist_entries = [
        {
            'student_id': w.student.student_id,
            'student_name': w.student.get_full_name(),
            'reason': w.reason,
            'source_type': w.source_type,
            'is_resolved': w.is_resolved,
            'created_at': w.created_at.isoformat(),
        }
        for w in HomeroomWaitlistEntry.objects.filter(academic_year=cur_yr, room_code=hr_code).select_related('student')[:500]
    ]
    audit_logs = [
        {
            'module': l.module,
            'action': l.action,
            'summary': l.summary,
            'detail': l.detail,
            'actor': l.actor.get_full_name() if l.actor else '',
            'created_at': l.created_at.isoformat(),
        }
        for l in HomeroomAuditLog.objects.filter(academic_year=cur_yr, room_code=hr_code)[:500]
    ]

    snapshot = {
        'room_code': hr_code,
        'room_name': hr_cls.name if hr_cls else hr_code,
        'academic_year': cur_yr,
        'advisors': advisors,
        'waitlist_duties': waitlist_duties,
        'holiday_types': holiday_types,
        'holidays': holidays,
        'working_weekends': working_weekends,
        'profile_fields': profile_fields,
        'tasks': tasks,
        'waitlist_entries': waitlist_entries,
        'audit_logs': audit_logs,
    }

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr('members_roster.xlsx', roster_xlsx_bytes or b'')
        zf.writestr('contacts.xlsx', contacts_xlsx_bytes or b'')
        zf.writestr('finance_report.xlsx', finance_xlsx_bytes or b'')
        zf.writestr('homeroom_backup.json', json.dumps(snapshot, ensure_ascii=False, indent=2).encode('utf-8'))
    return buf.getvalue()


@transaction.atomic
def copy_homeroom_settings_from_source(src_yr, src_room, dst_yr, dst_room, actor=None):
    """คัดลอกครูที่ปรึกษา ประเภทวันหยุด และหน้าที่ในว่าที่จากปีการศึกษา/ห้องเดิมมาใช้งานในห้องปัจจุบัน"""
    src_yr = str(src_yr or '').strip()
    src_room = str(src_room or '').strip()
    dst_yr = str(dst_yr or '').strip()
    dst_room = str(dst_room or '').strip()
    if not src_yr or not dst_room:
        raise ValueError('กรุณาระบุปีการศึกษาต้นทางและห้องปลายทาง')

    if not src_room:
        src_room = dst_room

    src_advisors = list(
        HomeroomAdvisor.objects.filter(academic_year=src_yr, room_code=src_room).order_by('order_no', 'id')
    )
    copied_adv = 0
    if src_advisors and not (src_yr == dst_yr and src_room == dst_room):
        has_named_dst = any(
            (a.full_name or '').strip()
            for a in HomeroomAdvisor.objects.filter(academic_year=dst_yr, room_code=dst_room)
        )
        if not has_named_dst:
            HomeroomAdvisor.objects.filter(academic_year=dst_yr, room_code=dst_room).delete()
            for idx, adv in enumerate(src_advisors, start=1):
                HomeroomAdvisor.objects.create(
                    academic_year=dst_yr,
                    room_code=dst_room,
                    order_no=idx,
                    full_name=adv.full_name,
                    phone=adv.phone,
                    office_room=adv.office_room,
                )
                copied_adv += 1

    log_homeroom_audit(
        dst_yr,
        dst_room,
        HomeroomAuditLog.MODULE_SETTINGS,
        'copy_settings_from_year',
        f'คัดลอกตั้งค่าพื้นฐานจากปี {src_yr} ({src_room}) -> ปี {dst_yr} ({dst_room})',
        detail=f'คัดลอกครูที่ปรึกษา {copied_adv} รายการ (ประเภทวันหยุดและหน้าที่ว่าที่เป็นค่ากลางพร้อมใช้งาน)',
        actor=actor,
    )
    return {
        'copied_advisors': copied_adv,
        'duties_count': HomeroomWaitlistDuty.objects.count(),
        'holiday_types_count': HomeroomHolidayType.objects.count(),
    }
