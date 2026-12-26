"""Homeroom duty schedule views and calendar builders."""
import calendar
import re
from datetime import date, timedelta

from django.contrib import messages
from django.db import transaction
from django.db.models import Max, Prefetch
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

from ..models import (
    HomeroomAuditLog,
    HomeroomDutyAssignment,
    HomeroomDutyGroup,
    HomeroomDutyGroupMember,
    HomeroomDutyMonthConfig,
    HomeroomHoliday,
    HomeroomHolidayType,
    HomeroomWaitlistEntry,
    HomeroomWorkingWeekend,
    User,
)
from .audit import log_homeroom_audit
from .duty_extras import build_duty_stats_and_line_texts, swap_duty_dates
from .view_helpers import (
    THAI_MONTHS,
    _homeroom_student_required,
    _parse_year_month,
    _safe_int,
    _teacher_required,
    add_students_to_waitlist,
    get_homeroom_context_base,
    get_homeroom_positions_summary,
)


DEFAULT_OFF_TYPE_NAME = 'หยุด'
WEEKEND_WEEKDAYS = (5, 6)  # เสาร์=5, อาทิตย์=6
MEMBER_ORDER = ('order_no', 'student__class_number', 'id')


def _month_bounds(year, month):
    """คืน (วันที่ 1 ของเดือน, วันที่ 1 ของเดือนถัดไป)"""
    first = date(year, month, 1)
    nxt = date(year + 1, 1, 1) if month == 12 else date(year, month + 1, 1)
    return first, nxt


def _build_month_nav(year, month):
    """ข้อมูลนำทางเดือนก่อน/ถัดไป (ไม่ query ฐานข้อมูล)"""
    prev_y, prev_m = (year - 1, 12) if month == 1 else (year, month - 1)
    next_y, next_m = (year + 1, 1) if month == 12 else (year, month + 1)
    return {
        'year': year,
        'month': month,
        'month_label': f'{THAI_MONTHS[month]} {year + 543}',
        'prev_year': prev_y,
        'prev_month': prev_m,
        'next_year': next_y,
        'next_month': next_m,
    }


def _parse_iso_dates(raw_items):
    """แปลงรายการวันที่ ISO (คั่นด้วย , ; หรือเว้นวรรค) เป็น set ของ date โดยข้ามค่าที่ไม่ถูกต้อง"""
    parsed = set()
    for item in raw_items:
        for tok in re.split(r'[\s,;]+', str(item or '').strip()):
            if not tok:
                continue
            try:
                parsed.add(date.fromisoformat(tok))
            except ValueError:
                continue
    return parsed


def _is_default_weekend_off(d, holiday_type, title):
    """ตั้งเสาร์-อาทิตย์เป็น 'หยุด' ค่าเริ่มต้น -> ไม่ต้องสร้าง HomeroomHoliday เพิ่ม"""
    return bool(
        d.weekday() in WEEKEND_WEEKDAYS
        and holiday_type
        and holiday_type.name == DEFAULT_OFF_TYPE_NAME
        and title == DEFAULT_OFF_TYPE_NAME
    )


def _apply_holiday_date(academic_year, room_code, d_obj, ht, title):
    """บันทึกวันหยุด 1 วัน (ลบ HomeroomWorkingWeekend หากเป็นเสาร์-อาทิตย์ และไม่สร้าง HomeroomHoliday ซ้ำหากเป็น 'หยุด' ค่าเริ่มต้น)"""
    if d_obj.weekday() in WEEKEND_WEEKDAYS:
        HomeroomWorkingWeekend.objects.filter(
            academic_year=academic_year, room_code=room_code, work_date=d_obj
        ).delete()
    if _is_default_weekend_off(d_obj, ht, title):
        HomeroomHoliday.objects.filter(
            academic_year=academic_year, room_code=room_code, holiday_date=d_obj
        ).delete()
    else:
        HomeroomHoliday.objects.update_or_create(
            academic_year=academic_year,
            room_code=room_code,
            holiday_date=d_obj,
            defaults={'holiday_type': ht, 'title': title},
        )


def _members_prefetch():
    return Prefetch(
        'members',
        queryset=HomeroomDutyGroupMember.objects.select_related('student').order_by(*MEMBER_ORDER),
        to_attr='members_list',
    )


def _get_groups_with_members(academic_year, room_code):
    """กลุ่มเวรทั้งหมดพร้อม members_list (เรียงลำดับแล้ว) ใน 2 queries"""
    return list(
        HomeroomDutyGroup.objects.filter(academic_year=academic_year, room_code=room_code)
        .prefetch_related(_members_prefetch())
        .order_by('group_no', 'id')
    )


def _get_non_empty_groups(academic_year, room_code):
    return [g for g in _get_groups_with_members(academic_year, room_code) if g.members_list]


def _start_group_index(groups, start_gno):
    """ตำแหน่งกลุ่มแรกที่ group_no >= start_gno (ถ้าไม่มีเริ่มที่ 0)"""
    return next((i for i, g in enumerate(groups) if g.group_no >= start_gno), 0)


def _assign_group_to_date(academic_year, room_code, grp, target_d, actor=None):
    """ใส่สมาชิกทั้งกลุ่มลงเวรวันที่ target_d"""
    mems = getattr(grp, 'members_list', None)
    if mems is None:
        mems = list(grp.members.select_related('student').order_by(*MEMBER_ORDER))
    for slot_i, m in enumerate(mems, start=1):
        HomeroomDutyAssignment.objects.get_or_create(
            academic_year=academic_year,
            room_code=room_code,
            duty_date=target_d,
            student=m.student,
            defaults={
                'duty_group': grp,
                'group_no': grp.group_no,
                'slot_no': slot_i,
                'created_by': actor,
            },
        )


_SNAPSHOT_FIELDS = (
    'student_id', 'duty_group_id', 'group_no', 'slot_no', 'note', 'status',
    'is_completed', 'sent_to_waitlist', 'carryover_pending', 'rescheduled_to_date',
)


def _snapshot_assignment(da):
    return {f: getattr(da, f) for f in _SNAPSHOT_FIELDS}


def _list_work_days(academic_year, room_code, start_date, end_date_exclusive):
    """วันทำการทั้งหมดในช่วง (ตัดวันหยุด + เสาร์-อาทิตย์ที่ไม่ได้ยกเลิกหยุด)"""
    holidays_set, working_weekends_set = _get_off_days_sets(academic_year, room_code, start_date, end_date_exclusive)
    days = []
    cur_d = start_date
    while cur_d < end_date_exclusive:
        if not _is_off_day(cur_d, holidays_set, working_weekends_set):
            days.append(cur_d)
        cur_d += timedelta(days=1)
    return days


def _get_off_days_sets(academic_year, room_code, start_date, end_date_exclusive):
    """คืน (holidays_set, working_weekends_set) ในช่วง [start_date, end_date_exclusive)"""
    holidays_set = set(
        HomeroomHoliday.objects.filter(
            academic_year=academic_year,
            room_code=room_code,
            holiday_date__gte=start_date,
            holiday_date__lt=end_date_exclusive,
        ).values_list('holiday_date', flat=True)
    )
    working_weekends_set = set(
        HomeroomWorkingWeekend.objects.filter(
            academic_year=academic_year,
            room_code=room_code,
            work_date__gte=start_date,
            work_date__lt=end_date_exclusive,
        ).values_list('work_date', flat=True)
    )
    return holidays_set, working_weekends_set


def _is_off_day(d, holidays_set, working_weekends_set):
    """ตรวจว่าวันที่ d เป็นวันหยุดหรือไม่ (เสาร์-อาทิตย์เป็นวันหยุดค่าเริ่มต้น เว้นแต่ถูกยกเลิกวันหยุด)"""
    if d in holidays_set:
        return True
    if d.weekday() in WEEKEND_WEEKDAYS and d not in working_weekends_set:
        return True
    return False


def build_monthly_duty_calendar(year, month, academic_year, room_code):
    """สร้างข้อมูลปฏิทินรายเดือน พร้อมวันหยุด (เสาร์-อาทิตย์ค่าเริ่มต้นคือหยุด สามารถยกเลิกได้) และเวรประจำวัน"""
    today = timezone.localdate()
    first_day, next_month_first = _month_bounds(year, month)
    last_day = next_month_first - timedelta(days=1)

    holidays_map = {
        h.holiday_date: h
        for h in HomeroomHoliday.objects.filter(
            academic_year=academic_year,
            room_code=room_code,
            holiday_date__gte=first_day,
            holiday_date__lte=last_day,
        ).select_related('holiday_type')
    }
    working_weekends_set = set(
        HomeroomWorkingWeekend.objects.filter(
            academic_year=academic_year,
            room_code=room_code,
            work_date__gte=first_day,
            work_date__lte=last_day,
        ).values_list('work_date', flat=True)
    )
    default_weekend_ht = HomeroomHolidayType.objects.filter(name=DEFAULT_OFF_TYPE_NAME).first()
    duties_by_date = {}
    for da in (
        HomeroomDutyAssignment.objects.filter(
            academic_year=academic_year,
            room_code=room_code,
            duty_date__gte=first_day,
            duty_date__lte=last_day,
        )
        .select_related('student', 'student__homeroom_profile')
        .order_by('duty_date', 'slot_no', 'student__class_number', 'id')
    ):
        duties_by_date.setdefault(da.duty_date, []).append(da)

    cal = calendar.Calendar(firstweekday=6)  # อาทิตย์ -> เสาร์
    weeks = []
    for week_dates in cal.monthdatescalendar(year, month):
        row = []
        for d in week_dates:
            in_month = (d.month == month)
            is_weekend = d.weekday() in WEEKEND_WEEKDAYS
            hol = holidays_map.get(d) if in_month else None
            is_working_weekend = bool(in_month and is_weekend and d in working_weekends_set and not hol)
            is_default_weekend_holiday = bool(in_month and is_weekend and not hol and not is_working_weekend)
            is_off_day = bool(hol or is_default_weekend_holiday) if in_month else is_weekend

            if hol:
                off_title = hol.title
                off_color_hex = hol.holiday_type.color_hex if hol.holiday_type else '#f59e0b'
                off_bg_color_hex = (hol.holiday_type.bg_color_hex or '#fff7ed') if hol.holiday_type else '#fff7ed'
            elif is_default_weekend_holiday:
                off_title = default_weekend_ht.name if default_weekend_ht else DEFAULT_OFF_TYPE_NAME
                off_color_hex = default_weekend_ht.color_hex if default_weekend_ht else '#64748b'
                off_bg_color_hex = (default_weekend_ht.bg_color_hex or '#e2e8f0') if default_weekend_ht else '#e2e8f0'
            else:
                off_title = ''
                off_color_hex = ''
                off_bg_color_hex = ''

            duties = duties_by_date.get(d, []) if in_month else []
            group_no = next((x.group_no for x in duties if getattr(x, 'group_no', 0)), 0)
            if not duties:
                day_status = 'empty'
            elif any(x.status == HomeroomDutyAssignment.STATUS_NOT_DONE for x in duties):
                day_status = HomeroomDutyAssignment.STATUS_NOT_DONE
            elif any(x.status == HomeroomDutyAssignment.STATUS_DEFER_NEXT for x in duties):
                day_status = HomeroomDutyAssignment.STATUS_DEFER_NEXT
            elif all(x.status == HomeroomDutyAssignment.STATUS_DONE or x.is_completed for x in duties):
                day_status = HomeroomDutyAssignment.STATUS_DONE
            else:
                day_status = HomeroomDutyAssignment.STATUS_PENDING
            row.append({
                'date': d,
                'iso': d.isoformat(),
                'day': d.day,
                'in_month': in_month,
                'is_today': (d == today),
                'is_weekend': is_weekend,
                'is_working_weekend': is_working_weekend,
                'is_default_weekend_holiday': is_default_weekend_holiday,
                'holiday': hol,
                'is_off_day': is_off_day,
                'off_title': off_title,
                'off_color_hex': off_color_hex,
                'off_bg_color_hex': off_bg_color_hex,
                'duties': duties,
                'group_no': group_no,
                'day_status': day_status,
            })
        weeks.append(row)

    cal_data = _build_month_nav(year, month)
    cal_data.update({
        'weeks': weeks,
        'first_day': first_day,
        'last_day': last_day,
        'holidays_map': holidays_map,
    })
    return cal_data


def _get_duty_groups_state(cur_yr, hr_code, students, slots_per_day):
    """คืน (duty_groups, unassigned_students, default_group_count)"""
    slots = max(1, int(slots_per_day or 2))
    default_group_count = max(1, (len(students) + slots - 1) // slots) if students else 1
    if not hr_code:
        return [], list(students), default_group_count
    groups = _get_groups_with_members(cur_yr, hr_code)
    assigned_ids = {m.student_id for g in groups for m in g.members_list}
    unassigned = [st for st in students if st.id not in assigned_ids]
    return groups, unassigned, default_group_count


def _apply_duty_status(assignments, new_status, actor, room_code, academic_year):
    """อัปเดตสถานะเวร 3 แบบ: ทำเรียบร้อย / ไม่ทำ(เข้าว่าที่+ค้าง) / ไปทำครั้งต่อไป(ค้าง)"""
    updated = 0
    waitlist_added = 0
    for da in assignments:
        if new_status == HomeroomDutyAssignment.STATUS_DONE:
            da.status = HomeroomDutyAssignment.STATUS_DONE
            da.is_completed = True
            da.carryover_pending = False
        elif new_status == HomeroomDutyAssignment.STATUS_NOT_DONE:
            da.status = HomeroomDutyAssignment.STATUS_NOT_DONE
            da.is_completed = False
            da.carryover_pending = True
            if not da.sent_to_waitlist:
                waitlist_added += add_students_to_waitlist(
                    [da.student],
                    reason=f'ไม่ทำเวรประจำวัน ({da.duty_date.strftime("%d/%m/%Y")})',
                    source_type=HomeroomWaitlistEntry.SOURCE_DUTY,
                    room_code=room_code,
                    academic_year=academic_year,
                    actor=actor,
                    source_ref=f'duty_notdone_{da.id}',
                )
                da.sent_to_waitlist = True
        elif new_status == HomeroomDutyAssignment.STATUS_DEFER_NEXT:
            da.status = HomeroomDutyAssignment.STATUS_DEFER_NEXT
            da.is_completed = False
            da.carryover_pending = True
        else:
            da.status = HomeroomDutyAssignment.STATUS_PENDING
            da.is_completed = False
            da.carryover_pending = False
        da.save(update_fields=['status', 'is_completed', 'carryover_pending', 'sent_to_waitlist'])
        updated += 1
    return updated, waitlist_added


@transaction.atomic
def _rerun_month_duties_auto(academic_year, room_code, year, month, actor=None):
    """รันเลขกลุ่มเวรประจำเดือน (year, month) ใหม่ตามลำดับวันทำการอัตโนมัติ (ใช้เมื่อยกเลิกวันหยุด)"""
    if not room_code:
        return 0
    non_empty_groups = _get_non_empty_groups(academic_year, room_code)
    if not non_empty_groups:
        return 0
    first_d, next_m_first = _month_bounds(year, month)
    existing_qs = HomeroomDutyAssignment.objects.filter(
        academic_year=academic_year, room_code=room_code, duty_date__gte=first_d, duty_date__lt=next_m_first
    )
    if not existing_qs.exists():
        return 0

    mcfg = HomeroomDutyMonthConfig.objects.filter(
        academic_year=academic_year, room_code=room_code, year=year, month=month
    ).first()
    _, _, auto_next_gno = _get_last_and_next_duty_group(academic_year, room_code, first_d, non_empty_groups)
    start_gno = mcfg.start_group_no if (mcfg and mcfg.start_group_no) else auto_next_gno

    work_days = _list_work_days(academic_year, room_code, first_d, next_m_first)
    existing_qs.delete()

    start_idx = _start_group_index(non_empty_groups, start_gno)
    for g_cursor, target_d in enumerate(work_days):
        grp = non_empty_groups[(start_idx + g_cursor) % len(non_empty_groups)]
        _assign_group_to_date(academic_year, room_code, grp, target_d, actor)
    return len(work_days)


@transaction.atomic
def _shift_duties_for_holiday(academic_year, room_code, holiday_date, actor=None):
    """กรณีเดือนยังไม่กดแสดงผลให้นักเรียนเห็น: เลื่อนกลุ่มเวรจากวันหยุดไปวันทำการถัดไปแบบเรียงลำดับ"""
    mcfg = HomeroomDutyMonthConfig.objects.filter(
        academic_year=academic_year,
        room_code=room_code,
        year=holiday_date.year,
        month=holiday_date.month,
    ).first()
    if mcfg and mcfg.is_published:
        return 0

    orig_qs = HomeroomDutyAssignment.objects.filter(
        academic_year=academic_year,
        room_code=room_code,
        duty_date=holiday_date,
    ).order_by('slot_no', 'id')
    carry_payload = [_snapshot_assignment(da) for da in orig_qs]
    if not carry_payload:
        return 0
    orig_qs.delete()

    _, next_m_first = _month_bounds(holiday_date.year, holiday_date.month)
    work_days = _list_work_days(academic_year, room_code, holiday_date + timedelta(days=1), next_m_first)

    shifted_days = 0
    for cur_d in work_days:
        if not carry_payload:
            break
        cur_qs = HomeroomDutyAssignment.objects.filter(
            academic_year=academic_year,
            room_code=room_code,
            duty_date=cur_d,
        ).order_by('slot_no', 'id')
        next_carry = [_snapshot_assignment(da) for da in cur_qs]
        if next_carry:
            cur_qs.delete()
        HomeroomDutyAssignment.objects.bulk_create([
            HomeroomDutyAssignment(
                academic_year=academic_year,
                room_code=room_code,
                duty_date=cur_d,
                created_by=actor,
                **item,
            )
            for item in carry_payload
        ])
        shifted_days += 1
        carry_payload = next_carry
    return shifted_days


def _get_carryover_batches(cur_yr, hr_code):
    """จัดกลุ่มรายการค้างเวร (ไม่ทำ / ครั้งหน้า) เป็นรายกลุ่มเพื่อแสดงใน List และเลือกนำมารวมใส่ปฏิทิน"""
    if not hr_code:
        return []
    pending_qs = (
        HomeroomDutyAssignment.objects.filter(
            academic_year=cur_yr,
            room_code=hr_code,
            carryover_pending=True,
        )
        .select_related('student', 'duty_group')
        .order_by('duty_date', 'group_no', 'slot_no', 'id')
    )
    batches = []
    bmap = {}
    for da in pending_qs:
        bkey = (da.duty_date, int(da.group_no or 0))
        if bkey not in bmap:
            bmap[bkey] = []
            batches.append((bkey, bmap[bkey]))
        bmap[bkey].append(da)

    result = []
    for (d_date, gno), items in batches:
        first_da = items[0]
        result.append({
            'key': f'{d_date.isoformat()}|{gno}',
            'duty_date': d_date,
            'group_no': gno,
            'duty_group': first_da.duty_group,
            'group_label': f'กลุ่มที่ {gno}' if gno else 'เวรรายบุคคล',
            'has_not_done': any(x.status == HomeroomDutyAssignment.STATUS_NOT_DONE for x in items),
            'has_defer_next': any(x.status == HomeroomDutyAssignment.STATUS_DEFER_NEXT for x in items),
            'assignments': items,
            'assignment_ids': [x.id for x in items],
        })
    return result


def _get_last_and_next_duty_group(cur_yr, hr_code, first_day, non_empty_groups):
    """หาเลขกลุ่มเวรล่าสุดก่อนเดือนนี้ และคืน (last_group_no, last_duty_date, next_group_no)"""
    if not hr_code or not non_empty_groups:
        return None, None, (non_empty_groups[0].group_no if non_empty_groups else 1)

    last_da = (
        HomeroomDutyAssignment.objects.filter(
            academic_year=cur_yr,
            room_code=hr_code,
            duty_date__lt=first_day,
            group_no__gt=0,
        )
        .exclude(note__startswith='ชดเชยเวรจาก')
        .order_by('-duty_date', '-id')
        .first()
    )
    if not last_da:
        last_da = (
            HomeroomDutyAssignment.objects.filter(
                academic_year=cur_yr,
                room_code=hr_code,
                duty_date__lt=first_day,
                group_no__gt=0,
            )
            .order_by('-duty_date', '-id')
            .first()
        )
    if not last_da:
        return None, None, non_empty_groups[0].group_no

    last_gno = last_da.group_no
    next_gno = next((g.group_no for g in non_empty_groups if g.group_no > last_gno), non_empty_groups[0].group_no)
    return last_gno, last_da.duty_date, next_gno


def _handle_setup_duty_groups(request, ctx):
    setting, cur_yr, hr_code = ctx['setting'], ctx['cur_yr'], ctx['hr_code']
    students, slots_per_day = ctx['students'], ctx['slots_per_day']
    new_slots = _safe_int(request.POST.get('slots_per_day'), slots_per_day, min_val=1, max_val=20)
    setting.homeroom_duty_slots_per_day = new_slots
    setting.save(update_fields=['homeroom_duty_slots_per_day'])
    default_cnt = max(1, (len(students) + new_slots - 1) // new_slots) if students else 1
    group_count = _safe_int(request.POST.get('group_count'), default_cnt, min_val=1, max_val=40)
    for gno in range(1, group_count + 1):
        HomeroomDutyGroup.objects.get_or_create(
            academic_year=cur_yr, room_code=hr_code, group_no=gno,
            defaults={'name': f'กลุ่มที่ {gno}'},
        )
    extra_qs = HomeroomDutyGroup.objects.filter(
        academic_year=cur_yr, room_code=hr_code, group_no__gt=group_count
    )
    deleted_groups_cnt = extra_qs.count()
    released_members_cnt = HomeroomDutyGroupMember.objects.filter(group__in=extra_qs).count()
    extra_qs.delete()

    # กรณีลดจำนวนคนต่อกลุ่ม (X) ให้นำสมาชิกส่วนเกินท้ายกลุ่มกลับออกมาที่รายการยังไม่มีกลุ่ม
    for grp in HomeroomDutyGroup.objects.filter(academic_year=cur_yr, room_code=hr_code).order_by('group_no', 'id'):
        mems = list(grp.members.order_by('order_no', 'id'))
        if len(mems) > new_slots:
            overflow = mems[new_slots:]
            released_members_cnt += len(overflow)
            HomeroomDutyGroupMember.objects.filter(pk__in=[m.id for m in overflow]).delete()

    msg = f'ปรับกลุ่มเวรเป็น {group_count} กลุ่ม (กลุ่มละ {new_slots} คน) เรียบร้อยแล้ว'
    if deleted_groups_cnt:
        msg += f' · ลบกลุ่มเกินออก {deleted_groups_cnt} กลุ่ม'
    if released_members_cnt:
        msg += f' (นำรายชื่อกลับออกมาเพื่อจัดใหม่ {released_members_cnt} คน)'
    messages.success(request, msg)
    return ctx['redir']('groups')


def _handle_auto_fill_duty_groups(request, ctx):
    setting, cur_yr, hr_code = ctx['setting'], ctx['cur_yr'], ctx['hr_code']
    students, slots_per_day = ctx['students'], ctx['slots_per_day']
    new_slots = _safe_int(request.POST.get('slots_per_day'), slots_per_day, min_val=1, max_val=20)
    if new_slots != slots_per_day:
        setting.homeroom_duty_slots_per_day = new_slots
        setting.save(update_fields=['homeroom_duty_slots_per_day'])
        slots_per_day = new_slots
    needed_cnt = max(1, (len(students) + slots_per_day - 1) // slots_per_day) if students else 1
    for gno in range(1, needed_cnt + 1):
        HomeroomDutyGroup.objects.get_or_create(
            academic_year=cur_yr, room_code=hr_code, group_no=gno,
            defaults={'name': f'กลุ่มที่ {gno}'},
        )
    if request.POST.get('clear_existing', '1') == '1':
        HomeroomDutyGroupMember.objects.filter(
            group__academic_year=cur_yr, group__room_code=hr_code
        ).delete()
        HomeroomDutyGroup.objects.filter(
            academic_year=cur_yr, room_code=hr_code, group_no__gt=needed_cnt
        ).delete()
    groups_list = list(
        HomeroomDutyGroup.objects.filter(academic_year=cur_yr, room_code=hr_code).order_by('group_no', 'id')
    )
    already_ids = set(
        HomeroomDutyGroupMember.objects.filter(
            group__academic_year=cur_yr, group__room_code=hr_code
        ).values_list('student_id', flat=True)
    )
    remaining = [st for st in students if st.id not in already_ids]
    for st in remaining:
        for grp in groups_list:
            cnt = grp.members.count()
            if cnt < slots_per_day:
                HomeroomDutyGroupMember.objects.create(group=grp, student=st, order_no=cnt + 1)
                break
    messages.success(request, f'จัดสมาชิกเข้ากลุ่มเวรอัตโนมัติ (กลุ่มละ {slots_per_day} คน) เรียบร้อยแล้ว')
    return ctx['redir']('groups')


def _handle_toggle_duty_group_open(request, ctx):
    setting = ctx['setting']
    setting.homeroom_duty_group_open = not bool(setting.homeroom_duty_group_open)
    setting.save(update_fields=['homeroom_duty_group_open'])
    messages.info(request, f'{"เปิด" if setting.homeroom_duty_group_open else "ปิด"}ให้นักเรียนเลือก/ลากกลุ่มเวรเองแล้ว')
    return ctx['redir']('groups')


def _handle_move_duty_group_member(request, ctx):
    cur_yr, hr_code, slots_per_day = ctx['cur_yr'], ctx['hr_code'], ctx['slots_per_day']
    is_ajax = (request.POST.get('ajax') == '1')
    st = get_object_or_404(User, pk=_safe_int(request.POST.get('student_id'), 0), role=User.ROLE_STUDENT, room_code=hr_code)
    target_gid = _safe_int(request.POST.get('target_group_id'), 0)
    force = (request.POST.get('force') == '1')
    if target_gid == 0:
        HomeroomDutyGroupMember.objects.filter(
            group__academic_year=cur_yr, group__room_code=hr_code, student=st
        ).delete()
        if is_ajax:
            return JsonResponse({'ok': True, 'message': f'นำ {st.get_full_name()} ออกจากกลุ่มแล้ว'})
        messages.info(request, f'นำ "{st.get_full_name()}" ออกจากกลุ่มเวรแล้ว')
        return ctx['redir']('groups')

    grp = get_object_or_404(HomeroomDutyGroup, pk=target_gid, academic_year=cur_yr, room_code=hr_code)
    cur_cnt = grp.members.exclude(student=st).count()
    if cur_cnt >= slots_per_day and not force:
        err_msg = f'{grp} มีสมาชิกครบ {slots_per_day} คนแล้ว'
        if is_ajax:
            return JsonResponse({'ok': False, 'error': err_msg}, status=400)
        messages.warning(request, err_msg)
        return ctx['redir']('groups')

    HomeroomDutyGroupMember.objects.filter(
        group__academic_year=cur_yr, group__room_code=hr_code, student=st
    ).delete()
    HomeroomDutyGroupMember.objects.create(group=grp, student=st, order_no=cur_cnt + 1)
    if is_ajax:
        return JsonResponse({'ok': True, 'group_no': grp.group_no, 'message': f'ย้าย {st.get_full_name()} ไป {grp} แล้ว'})
    messages.success(request, f'ย้าย "{st.get_full_name()}" เข้า {grp} เรียบร้อยแล้ว')
    return ctx['redir']('groups')


def _handle_toggle_month_publish(request, ctx):
    cur_yr, hr_code, yr, mo = ctx['cur_yr'], ctx['hr_code'], ctx['yr'], ctx['mo']
    mcfg, _ = HomeroomDutyMonthConfig.objects.get_or_create(
        academic_year=cur_yr, room_code=hr_code, year=yr, month=mo
    )
    mcfg.is_published = not mcfg.is_published
    mcfg.save(update_fields=['is_published', 'updated_at'])
    messages.success(
        request,
        f'{"เปิดแสดงผลที่สมาชิก" if mcfg.is_published else "ยกเลิกการแสดงผลที่สมาชิก"} สำหรับเดือน {THAI_MONTHS[mo]} {yr + 543} แล้ว'
    )
    return ctx['redir']('calendar')


def _handle_auto_run_duty_month(request, ctx):
    cur_yr, hr_code, students = ctx['cur_yr'], ctx['hr_code'], ctx['students']
    slots_per_day, yr, mo = ctx['slots_per_day'], ctx['yr'], ctx['mo']
    if not students:
        messages.warning(request, 'ยังไม่มีนักเรียนในห้องประจำชั้น')
        return ctx['redir']('calendar')
    clear_existing = (request.POST.get('clear_existing', '1') == '1')
    include_carryover = (request.POST.get('include_carryover', '1') == '1')
    explicit_mode = (request.POST.get('carryover_selection_mode') == 'explicit')
    selected_keys = set(request.POST.getlist('selected_carryover_batches'))

    non_empty_groups = _get_non_empty_groups(cur_yr, hr_code)
    if not non_empty_groups:
        needed_cnt = max(1, (len(students) + slots_per_day - 1) // slots_per_day)
        for gno in range(1, needed_cnt + 1):
            HomeroomDutyGroup.objects.get_or_create(
                academic_year=cur_yr, room_code=hr_code, group_no=gno,
                defaults={'name': f'กลุ่มที่ {gno}'},
            )
        groups_list = list(
            HomeroomDutyGroup.objects.filter(academic_year=cur_yr, room_code=hr_code).order_by('group_no', 'id')
        )
        for idx_s, st in enumerate(students):
            grp = groups_list[min(idx_s // slots_per_day, len(groups_list) - 1)]
            HomeroomDutyGroupMember.objects.get_or_create(group=grp, student=st, defaults={'order_no': (idx_s % slots_per_day) + 1})
        non_empty_groups = _get_non_empty_groups(cur_yr, hr_code)

    first_d, next_m_first = _month_bounds(yr, mo)
    _, _, auto_next_gno = _get_last_and_next_duty_group(cur_yr, hr_code, first_d, non_empty_groups)
    if request.POST.get('use_auto_next_group') == '1' or not (request.POST.get('start_group_no') or '').strip():
        start_gno = auto_next_gno
    else:
        start_gno = _safe_int(request.POST.get('start_group_no'), auto_next_gno, min_val=1, max_val=99)

    # Snapshot selected carryover batches BEFORE clear_existing deletion
    all_carry_batches = _get_carryover_batches(cur_yr, hr_code)
    if explicit_mode:
        chosen_batches = [b for b in all_carry_batches if b['key'] in selected_keys]
    elif include_carryover:
        chosen_batches = [
            b for b in all_carry_batches
            if b['duty_date'] < first_d or b['duty_date'] >= next_m_first
        ]
    else:
        chosen_batches = []

    carry_snapshots = [
        {
            'orig_date': b['duty_date'],
            'group_no': b['group_no'],
            'items': [
                {
                    'orig_id': ca.id,
                    'student_id': ca.student_id,
                    'duty_group_id': ca.duty_group_id,
                    'group_no': ca.group_no,
                }
                for ca in b['assignments']
            ],
        }
        for b in chosen_batches
    ]

    work_days = _list_work_days(cur_yr, hr_code, first_d, next_m_first)
    if clear_existing:
        HomeroomDutyAssignment.objects.filter(
            academic_year=cur_yr, room_code=hr_code, duty_date__gte=first_d, duty_date__lt=next_m_first
        ).delete()
        occupied_dates = set()
    else:
        occupied_dates = set(
            HomeroomDutyAssignment.objects.filter(
                academic_year=cur_yr, room_code=hr_code, duty_date__gte=first_d, duty_date__lt=next_m_first
            ).values_list('duty_date', flat=True)
        )

    mcfg, _ = HomeroomDutyMonthConfig.objects.get_or_create(
        academic_year=cur_yr, room_code=hr_code, year=yr, month=mo
    )
    mcfg.start_group_no = start_gno
    mcfg.save(update_fields=['start_group_no', 'updated_at'])

    day_cursor = 0
    carry_scheduled = 0
    if carry_snapshots and work_days:
        for batch in carry_snapshots:
            while day_cursor < len(work_days) and work_days[day_cursor] in occupied_dates:
                day_cursor += 1
            if day_cursor >= len(work_days):
                break
            target_d = work_days[day_cursor]
            day_cursor += 1
            occupied_dates.add(target_d)
            orig_ids = []
            for slot_i, item in enumerate(batch['items'], start=1):
                HomeroomDutyAssignment.objects.get_or_create(
                    academic_year=cur_yr,
                    room_code=hr_code,
                    duty_date=target_d,
                    student_id=item['student_id'],
                    defaults={
                        'duty_group_id': item['duty_group_id'],
                        'group_no': item['group_no'],
                        'slot_no': slot_i,
                        'note': f'ชดเชยเวรจาก {batch["orig_date"].strftime("%d/%m/%Y")}',
                        'created_by': request.user,
                    },
                )
                orig_ids.append(item['orig_id'])
                carry_scheduled += 1
            if orig_ids:
                HomeroomDutyAssignment.objects.filter(pk__in=orig_ids).update(
                    carryover_pending=False,
                    rescheduled_to_date=target_d,
                )

    start_idx = _start_group_index(non_empty_groups, start_gno)
    run_days = 0
    g_cursor = 0
    while day_cursor < len(work_days):
        target_d = work_days[day_cursor]
        day_cursor += 1
        if target_d in occupied_dates:
            continue
        grp = non_empty_groups[(start_idx + g_cursor) % len(non_empty_groups)]
        g_cursor += 1
        _assign_group_to_date(cur_yr, hr_code, grp, target_d, request.user)
        run_days += 1

    extra_msg = f' (รวมจัดชดเชยจากรายการค้างก่อน {carry_scheduled} รายการ)' if carry_scheduled else ''
    messages.success(request, f'รันเลขกลุ่มเวรเริ่มจากกลุ่มที่ {start_gno} ลงปฏิทินสำเร็จ {run_days} วันทำการ{extra_msg}')
    return ctx['redir']('calendar')


def _handle_assign_duty_group_day(request, ctx):
    cur_yr, hr_code = ctx['cur_yr'], ctx['hr_code']
    raw_d = (request.POST.get('duty_date') or '').strip()
    try:
        d_obj = date.fromisoformat(raw_d)
    except ValueError:
        messages.error(request, 'รูปแบบวันที่ไม่ถูกต้อง')
        return ctx['redir']('calendar')
    grp = get_object_or_404(HomeroomDutyGroup, pk=_safe_int(request.POST.get('group_id'), 0), academic_year=cur_yr, room_code=hr_code)
    if request.POST.get('replace_day', '1') == '1':
        HomeroomDutyAssignment.objects.filter(academic_year=cur_yr, room_code=hr_code, duty_date=d_obj).delete()
    _assign_group_to_date(cur_yr, hr_code, grp, d_obj, request.user)
    messages.success(request, f'กำหนด {grp} ลงวันที่ {d_obj.strftime("%d/%m/%Y")} เรียบร้อยแล้ว')
    return ctx['redir']('calendar')


def _handle_clear_duty_day(request, ctx):
    cur_yr, hr_code = ctx['cur_yr'], ctx['hr_code']
    raw_d = (request.POST.get('duty_date') or '').strip()
    try:
        d_obj = date.fromisoformat(raw_d)
        HomeroomDutyAssignment.objects.filter(academic_year=cur_yr, room_code=hr_code, duty_date=d_obj).delete()
        messages.info(request, f'ล้างเวรวันที่ {d_obj.strftime("%d/%m/%Y")} แล้ว')
    except ValueError:
        pass
    return ctx['redir']('calendar')


def _handle_mark_duty_day_status(request, ctx):
    cur_yr, hr_code = ctx['cur_yr'], ctx['hr_code']
    is_ajax = (request.POST.get('ajax') == '1')
    raw_d = (request.POST.get('duty_date') or '').strip()
    new_st = (request.POST.get('new_status') or HomeroomDutyAssignment.STATUS_DONE).strip()
    try:
        d_obj = date.fromisoformat(raw_d)
    except ValueError:
        if is_ajax:
            return JsonResponse({'ok': False, 'error': 'รูปแบบวันที่ไม่ถูกต้อง'}, status=400)
        messages.error(request, 'รูปแบบวันที่ไม่ถูกต้อง')
        return ctx['redir']('calendar')
    das = list(
        HomeroomDutyAssignment.objects.filter(
            academic_year=cur_yr, room_code=hr_code, duty_date=d_obj
        ).select_related('student')
    )
    cnt, wl_cnt = _apply_duty_status(das, new_st, request.user, hr_code, cur_yr)
    status_lbl = dict(HomeroomDutyAssignment.STATUS_CHOICES).get(new_st, new_st)
    extra = f' และส่งเลขประจำตัวเข้าว่าที่ {wl_cnt} คน' if wl_cnt else ''
    msg = f'บันทึกสถานะ "{status_lbl}" วันที่ {d_obj.strftime("%d/%m/%Y")} ({cnt} คน){extra}'
    if is_ajax:
        return JsonResponse({
            'ok': True,
            'duty_date': d_obj.isoformat(),
            'status': new_st,
            'status_label': status_lbl,
            'updated': cnt,
            'waitlist_added': wl_cnt,
            'message': msg,
        })
    messages.success(request, msg)
    return ctx['redir']('calendar')


def _handle_mark_duty_student_status(request, ctx):
    cur_yr, hr_code = ctx['cur_yr'], ctx['hr_code']
    is_ajax = (request.POST.get('ajax') == '1')
    da = get_object_or_404(HomeroomDutyAssignment, pk=_safe_int(request.POST.get('duty_id'), 0), room_code=hr_code)
    new_st = (request.POST.get('new_status') or HomeroomDutyAssignment.STATUS_DONE).strip()
    _, wl_cnt = _apply_duty_status([da], new_st, request.user, hr_code, cur_yr)
    status_lbl = da.get_status_display()
    extra = ' และนำเลขประจำตัวเข้าว่าที่แล้ว' if wl_cnt else ''
    msg = f'บันทึก "{da.student.get_full_name()}" เป็น "{status_lbl}"{extra}'
    if is_ajax:
        return JsonResponse({
            'ok': True,
            'duty_id': da.id,
            'status': da.status,
            'status_label': status_lbl,
            'waitlist_added': wl_cnt,
            'message': msg,
        })
    messages.success(request, msg)
    return ctx['redir']('calendar')


def _handle_schedule_carryover_batch(request, ctx):
    cur_yr, hr_code = ctx['cur_yr'], ctx['hr_code']
    batch_key = (request.POST.get('batch_key') or '').strip()
    raw_td = (request.POST.get('target_date') or '').strip()
    try:
        d_str, gno_str = batch_key.split('|', 1)
        orig_d = date.fromisoformat(d_str)
        gno_val = _safe_int(gno_str, 0)
        target_d = date.fromisoformat(raw_td)
    except (ValueError, AttributeError):
        messages.error(request, 'ข้อมูลกลุ่มค้างเวรหรือวันที่ไม่ถูกต้อง')
        return ctx['redir']('calendar')
    batch_items = list(
        HomeroomDutyAssignment.objects.filter(
            academic_year=cur_yr, room_code=hr_code, carryover_pending=True, duty_date=orig_d, group_no=gno_val
        ).select_related('student', 'duty_group').order_by('slot_no', 'id')
    )
    max_slot = HomeroomDutyAssignment.objects.filter(
        academic_year=cur_yr, room_code=hr_code, duty_date=target_d
    ).aggregate(m=Max('slot_no'))['m'] or 0
    for idx_item, ca in enumerate(batch_items, start=1):
        HomeroomDutyAssignment.objects.get_or_create(
            academic_year=cur_yr,
            room_code=hr_code,
            duty_date=target_d,
            student=ca.student,
            defaults={
                'duty_group': ca.duty_group,
                'group_no': ca.group_no,
                'slot_no': max_slot + idx_item,
                'note': f'ชดเชยเวรจาก {ca.duty_date.strftime("%d/%m/%Y")}',
                'created_by': request.user,
            },
        )
        ca.carryover_pending = False
        ca.rescheduled_to_date = target_d
        ca.save(update_fields=['carryover_pending', 'rescheduled_to_date'])
    messages.success(request, f'จัดกลุ่มค้างเวรลงวันที่ {target_d.strftime("%d/%m/%Y")} เรียบร้อยแล้ว ({len(batch_items)} คน)')
    return ctx['redir']('calendar')


def _handle_dismiss_carryover_batch(request, ctx):
    cur_yr, hr_code = ctx['cur_yr'], ctx['hr_code']
    batch_key = (request.POST.get('batch_key') or '').strip()
    try:
        d_str, gno_str = batch_key.split('|', 1)
        orig_d = date.fromisoformat(d_str)
        gno_val = _safe_int(gno_str, 0)
    except (ValueError, AttributeError):
        return ctx['redir']('calendar')
    HomeroomDutyAssignment.objects.filter(
        academic_year=cur_yr, room_code=hr_code, carryover_pending=True, duty_date=orig_d, group_no=gno_val
    ).update(carryover_pending=False)
    messages.info(request, 'นำกลุ่มค้างเวรออกจากรายการค้างแล้ว')
    return ctx['redir']('calendar')


def _handle_assign_duty(request, ctx):
    cur_yr, hr_code, students = ctx['cur_yr'], ctx['hr_code'], ctx['students']
    raw_d = (request.POST.get('duty_date') or '').strip()
    try:
        d_obj = date.fromisoformat(raw_d)
    except ValueError:
        messages.error(request, 'รูปแบบวันที่ไม่ถูกต้อง')
        return ctx['redir']()
    sids = [int(x) for x in request.POST.getlist('student_ids') if str(x).isdigit()]
    max_slot = HomeroomDutyAssignment.objects.filter(
        academic_year=cur_yr, room_code=hr_code, duty_date=d_obj
    ).aggregate(m=Max('slot_no'))['m'] or 0
    note = (request.POST.get('note') or '').strip()[:200]
    added = 0
    for st in students:
        if st.id not in sids:
            continue
        _, created = HomeroomDutyAssignment.objects.get_or_create(
            academic_year=cur_yr,
            room_code=hr_code,
            duty_date=d_obj,
            student=st,
            defaults={'slot_no': max_slot + 1, 'note': note, 'created_by': request.user},
        )
        if created:
            max_slot += 1
            added += 1
    messages.success(request, f'กำหนดเวรประจำวันที่ {d_obj.strftime("%d/%m/%Y")} เพิ่ม {added} คนเรียบร้อยแล้ว')
    return ctx['redir']()


def _handle_auto_assign_month(request, ctx):
    """Legacy compatibility handler: จัดเวรรายบุคคลทั้งเดือน (คงไว้เพื่อความเข้ากันได้ย้อนหลัง)"""
    setting, cur_yr, hr_code = ctx['setting'], ctx['cur_yr'], ctx['hr_code']
    students, yr, mo = ctx['students'], ctx['yr'], ctx['mo']
    if not students:
        messages.warning(request, 'ยังไม่มีนักเรียนในห้องประจำชั้น')
        return ctx['redir']()
    slots = max(1, int(setting.homeroom_duty_slots_per_day or 2))
    first_d, next_m_first = _month_bounds(yr, mo)
    if request.POST.get('clear_existing') == '1':
        HomeroomDutyAssignment.objects.filter(
            academic_year=cur_yr, room_code=hr_code, duty_date__gte=first_d, duty_date__lt=next_m_first
        ).delete()
    idx_stu = 0
    assigned_days = 0
    for cursor_d in _list_work_days(cur_yr, hr_code, first_d, next_m_first):
        existing_cnt = HomeroomDutyAssignment.objects.filter(
            academic_year=cur_yr, room_code=hr_code, duty_date=cursor_d
        ).count()
        needed = max(0, slots - existing_cnt)
        tries = 0
        while needed > 0 and tries < len(students) * 2:
            st = students[idx_stu % len(students)]
            idx_stu += 1
            tries += 1
            _, created = HomeroomDutyAssignment.objects.get_or_create(
                academic_year=cur_yr,
                room_code=hr_code,
                duty_date=cursor_d,
                student=st,
                defaults={'slot_no': existing_cnt + 1, 'created_by': request.user},
            )
            if created:
                existing_cnt += 1
                needed -= 1
        assigned_days += 1
    messages.success(request, f'จัดเวรประจำวันอัตโนมัติ (วันละ {slots} คน · เว้นวันหยุด) เรียบร้อยแล้ว {assigned_days} วัน')
    return ctx['redir']()


def _handle_push_duty_day_waitlist(request, ctx):
    """Legacy compatibility handler: ส่งกลุ่มเวรทั้งวันเข้าว่าที่"""
    cur_yr, hr_code = ctx['cur_yr'], ctx['hr_code']
    raw_d = (request.POST.get('duty_date') or '').strip()
    try:
        d_obj = date.fromisoformat(raw_d)
    except ValueError:
        messages.error(request, 'ไม่พบวันที่ต้องการ')
        return ctx['redir']()
    only_incomplete = (request.POST.get('only_incomplete') == '1')
    das = list(
        HomeroomDutyAssignment.objects.filter(academic_year=cur_yr, room_code=hr_code, duty_date=d_obj).select_related('student')
    )
    if only_incomplete:
        das = [d for d in das if not d.is_completed]
    reason = (request.POST.get('reason') or f'เวรประจำวัน ({d_obj.strftime("%d/%m/%Y")}) ยังไม่เรียบร้อย').strip()
    cnt = add_students_to_waitlist(
        [d.student for d in das],
        reason=reason,
        source_type=HomeroomWaitlistEntry.SOURCE_DUTY,
        room_code=hr_code,
        academic_year=cur_yr,
        actor=request.user,
        source_ref=f'duty_day_{d_obj.isoformat()}',
    )
    HomeroomDutyAssignment.objects.filter(pk__in=[d.id for d in das]).update(
        sent_to_waitlist=True,
        status=HomeroomDutyAssignment.STATUS_NOT_DONE,
        is_completed=False,
        carryover_pending=True,
    )
    messages.success(request, f'ส่งกลุ่มเวรวันที่ {d_obj.strftime("%d/%m/%Y")} เข้าว่าที่แล้ว {cnt} คน')
    return ctx['redir']()


def _handle_add_holiday_date(request, ctx):
    cur_yr, hr_code = ctx['cur_yr'], ctx['hr_code']
    raw_d = (request.POST.get('holiday_date') or '').strip()
    ht_id = _safe_int(request.POST.get('holiday_type_id'), 0)
    ht = HomeroomHolidayType.objects.filter(pk=ht_id).first()
    if ht:
        request.session['hr_last_holiday_type_id'] = ht.id
    title = (request.POST.get('title') or (ht.name if ht else 'วันหยุด')).strip()[:200]
    try:
        d_obj = date.fromisoformat(raw_d)
    except ValueError:
        messages.error(request, 'รูปแบบวันที่ไม่ถูกต้อง')
        return ctx['redir']()
    _apply_holiday_date(cur_yr, hr_code, d_obj, ht, title)
    mcfg_hol = HomeroomDutyMonthConfig.objects.filter(
        academic_year=cur_yr, room_code=hr_code, year=d_obj.year, month=d_obj.month
    ).first()
    is_pub_hol = bool(mcfg_hol and mcfg_hol.is_published)
    has_duties_on_day = HomeroomDutyAssignment.objects.filter(
        academic_year=cur_yr, room_code=hr_code, duty_date=d_obj
    ).exists()
    if not is_pub_hol and has_duties_on_day:
        shifted_days = _shift_duties_for_holiday(cur_yr, hr_code, d_obj, actor=request.user)
        messages.success(
            request,
            f'กำหนดวันหยุด "{title}" วันที่ {d_obj.strftime("%d/%m/%Y")} และเลื่อนกลุ่มเวรไปยังวันทำการถัดไปอัตโนมัติ ({shifted_days} วันทำการ)',
        )
    else:
        if request.POST.get('clear_duties', '1') == '1':
            HomeroomDutyAssignment.objects.filter(academic_year=cur_yr, room_code=hr_code, duty_date=d_obj).delete()
        messages.success(request, f'กำหนดวันหยุด "{title}" วันที่ {d_obj.strftime("%d/%m/%Y")} แล้ว')
    return ctx['redir']()


def _handle_remove_holiday_date(request, ctx):
    cur_yr, hr_code = ctx['cur_yr'], ctx['hr_code']
    hid = _safe_int(request.POST.get('holiday_id'), 0)
    if hid:
        hol = get_object_or_404(HomeroomHoliday, pk=hid, room_code=hr_code)
        hol_dt = hol.holiday_date
        hol.delete()
    else:
        raw_d = (request.POST.get('holiday_date') or '').strip()
        try:
            hol_dt = date.fromisoformat(raw_d)
        except ValueError:
            messages.error(request, 'รูปแบบวันที่ไม่ถูกต้อง')
            return ctx['redir']()
        HomeroomHoliday.objects.filter(
            academic_year=cur_yr, room_code=hr_code, holiday_date=hol_dt
        ).delete()
    if hol_dt.weekday() in WEEKEND_WEEKDAYS:
        HomeroomWorkingWeekend.objects.get_or_create(
            academic_year=cur_yr,
            room_code=hr_code,
            work_date=hol_dt,
            defaults={'created_by': request.user},
        )
    rerun_cnt = _rerun_month_duties_auto(cur_yr, hr_code, hol_dt.year, hol_dt.month, actor=request.user)
    rerun_msg = f' และรันเลขกลุ่มเวรอัตโนมัติใหม่ {rerun_cnt} วันทำการ' if rerun_cnt else ''
    messages.info(request, f'ยกเลิกวันหยุดดังกล่าวกลับเป็นวันธรรมดาแล้ว{rerun_msg}')
    return ctx['redir']()


def _handle_add_holiday_dates_batch(request, ctx):
    cur_yr, hr_code = ctx['cur_yr'], ctx['hr_code']
    sorted_dates = sorted(_parse_iso_dates(request.POST.getlist('holiday_dates')))
    if not sorted_dates:
        messages.warning(request, 'กรุณาเลือกวันที่ที่ต้องการตั้งค่าวันหยุดอย่างน้อย 1 วัน')
        return ctx['redir']()

    ht_id = _safe_int(request.POST.get('holiday_type_id'), 0)
    ht = HomeroomHolidayType.objects.filter(pk=ht_id).first()
    if ht:
        request.session['hr_last_holiday_type_id'] = ht.id
    title = (request.POST.get('title') or (ht.name if ht else 'วันหยุด')).strip()[:200]
    clear_duties = (request.POST.get('clear_duties', '1') == '1')

    for d_obj in sorted_dates:
        _apply_holiday_date(cur_yr, hr_code, d_obj, ht, title)

    pub_ym = set(
        HomeroomDutyMonthConfig.objects.filter(
            academic_year=cur_yr, room_code=hr_code, is_published=True
        ).values_list('year', 'month')
    )
    shifted_total = 0
    for d_obj in reversed(sorted_dates):
        if (d_obj.year, d_obj.month) in pub_ym:
            if clear_duties:
                HomeroomDutyAssignment.objects.filter(
                    academic_year=cur_yr, room_code=hr_code, duty_date=d_obj
                ).delete()
        else:
            if HomeroomDutyAssignment.objects.filter(
                academic_year=cur_yr, room_code=hr_code, duty_date=d_obj
            ).exists():
                shifted_total += _shift_duties_for_holiday(cur_yr, hr_code, d_obj, actor=request.user)

    log_homeroom_audit(
        cur_yr, hr_code, HomeroomAuditLog.MODULE_DUTY,
        'add_holiday_dates_batch',
        f'ตั้งค่าวันหยุด "{title}" พร้อมกัน {len(sorted_dates)} วัน',
        detail=', '.join(d.isoformat() for d in sorted_dates),
        actor=request.user,
    )
    shift_msg = f' (เลื่อนกลุ่มเวรที่ยังไม่แสดงผล {shifted_total} วันทำการ)' if shifted_total else ''
    messages.success(request, f'กำหนดวันหยุด "{title}" พร้อมกัน {len(sorted_dates)} วันเรียบร้อยแล้ว{shift_msg}')
    return ctx['redir']()


def _handle_remove_holiday_dates_batch(request, ctx):
    cur_yr, hr_code = ctx['cur_yr'], ctx['hr_code']
    parsed_dates = _parse_iso_dates(request.POST.getlist('holiday_dates'))
    if not parsed_dates:
        messages.warning(request, 'กรุณาเลือกวันที่ที่ต้องการยกเลิกวันหยุด')
        return ctx['redir']()
    del_cnt, _ = HomeroomHoliday.objects.filter(
        academic_year=cur_yr, room_code=hr_code, holiday_date__in=parsed_dates
    ).delete()
    weekend_cancelled_cnt = 0
    for d_obj in sorted(parsed_dates):
        if d_obj.weekday() in WEEKEND_WEEKDAYS:
            _, created_ww = HomeroomWorkingWeekend.objects.get_or_create(
                academic_year=cur_yr,
                room_code=hr_code,
                work_date=d_obj,
                defaults={'created_by': request.user},
            )
            if created_ww:
                weekend_cancelled_cnt += 1
    total_cancelled_cnt = del_cnt + weekend_cancelled_cnt
    rerun_total = 0
    for y_m, m_m in sorted({(d.year, d.month) for d in parsed_dates}):
        rerun_total += _rerun_month_duties_auto(cur_yr, hr_code, y_m, m_m, actor=request.user)
    log_homeroom_audit(
        cur_yr, hr_code, HomeroomAuditLog.MODULE_DUTY,
        'remove_holiday_dates_batch',
        f'ยกเลิกวันหยุดพร้อมกัน {total_cancelled_cnt} รายการ',
        detail=', '.join(d.isoformat() for d in sorted(parsed_dates)),
        actor=request.user,
    )
    rerun_msg = f' และรันเลขกลุ่มเวรอัตโนมัติใหม่ {rerun_total} วันทำการ' if rerun_total else ''
    messages.info(request, f'ยกเลิกวันหยุดที่เลือกแล้ว ({total_cancelled_cnt} รายการ){rerun_msg}')
    return ctx['redir']()


def _handle_update_holiday_type_colors(request, ctx):
    updated_cnt = 0
    for ht in HomeroomHolidayType.objects.all():
        c_val = (request.POST.get(f'color_{ht.id}') or '').strip()
        bg_val = (request.POST.get(f'bg_color_{ht.id}') or '').strip()
        changed = []
        if re.match(r'^#[0-9a-fA-F]{3,8}$', c_val):
            ht.color_hex = c_val[:20]
            changed.append('color_hex')
        if re.match(r'^#[0-9a-fA-F]{3,8}$', bg_val):
            ht.bg_color_hex = bg_val[:20]
            changed.append('bg_color_hex')
        if changed:
            ht.save(update_fields=changed)
            updated_cnt += 1
    messages.success(request, f'บันทึกสีพื้นหลังและสีป้ายวันหยุดเรียบร้อยแล้ว ({updated_cnt} ประเภท)')
    return ctx['redir']('calendar')


def _handle_swap_duty_dates(request, ctx):
    cur_yr, hr_code = ctx['cur_yr'], ctx['hr_code']
    raw_a = (request.POST.get('date_a') or '').strip()
    raw_b = (request.POST.get('date_b') or '').strip()
    try:
        dt_a = date.fromisoformat(raw_a)
        dt_b = date.fromisoformat(raw_b)
        cnt_a, cnt_b = swap_duty_dates(cur_yr, hr_code, dt_a, dt_b, actor=request.user)
        messages.success(
            request,
            f'สลับเวรประจำวันระหว่าง {dt_a.strftime("%d/%m/%Y")} ({cnt_a} คน) กับ {dt_b.strftime("%d/%m/%Y")} ({cnt_b} คน) เรียบร้อยแล้ว',
        )
    except ValueError as vex:
        messages.error(request, str(vex))
    return ctx['redir']('calendar')


_DUTY_ACTION_HANDLERS = {
    'setup_duty_groups': _handle_setup_duty_groups,
    'auto_fill_duty_groups': _handle_auto_fill_duty_groups,
    'toggle_duty_group_open': _handle_toggle_duty_group_open,
    'move_duty_group_member': _handle_move_duty_group_member,
    'toggle_month_publish': _handle_toggle_month_publish,
    'auto_run_duty_month': _handle_auto_run_duty_month,
    'assign_duty_group_day': _handle_assign_duty_group_day,
    'clear_duty_day': _handle_clear_duty_day,
    'mark_duty_day_status': _handle_mark_duty_day_status,
    'mark_duty_student_status': _handle_mark_duty_student_status,
    'schedule_carryover_batch': _handle_schedule_carryover_batch,
    'dismiss_carryover_batch': _handle_dismiss_carryover_batch,
    'assign_duty': _handle_assign_duty,
    'auto_assign_month': _handle_auto_assign_month,
    'push_duty_day_waitlist': _handle_push_duty_day_waitlist,
    'add_holiday_date': _handle_add_holiday_date,
    'remove_holiday_date': _handle_remove_holiday_date,
    'add_holiday_dates_batch': _handle_add_holiday_dates_batch,
    'remove_holiday_dates_batch': _handle_remove_holiday_dates_batch,
    'update_holiday_type_colors': _handle_update_holiday_type_colors,
    'swap_duty_dates': _handle_swap_duty_dates,
}


@_teacher_required
def homeroom_duty_view(request):
    setting, cur_yr, hr_cls, hr_code, students = get_homeroom_context_base()
    yr, mo = _parse_year_month(request)
    active_tab = (request.GET.get('tab') or request.POST.get('tab') or 'calendar').strip()
    if active_tab not in ('groups', 'calendar', 'stats'):
        active_tab = 'calendar'

    def _duty_redir(tab=None):
        t = tab or active_tab
        return redirect(f'{reverse("core:homeroom_duty")}?year={yr}&month={mo}&tab={t}')

    slots_per_day = max(1, int(setting.homeroom_duty_slots_per_day or 2))

    if request.method == 'POST' and hr_code:
        action = (request.POST.get('action') or '').strip()
        handler = _DUTY_ACTION_HANDLERS.get(action)
        if handler:
            return handler(request, {
                'setting': setting,
                'cur_yr': cur_yr,
                'hr_code': hr_code,
                'students': students,
                'slots_per_day': slots_per_day,
                'yr': yr,
                'mo': mo,
                'redir': _duty_redir,
            })

    cal_data = build_monthly_duty_calendar(yr, mo, cur_yr, hr_code) if hr_code else None
    holiday_types = list(HomeroomHolidayType.objects.order_by('order_no', 'id'))
    duty_groups, unassigned_students, default_group_count = _get_duty_groups_state(cur_yr, hr_code, students, slots_per_day)
    month_cfg = (
        HomeroomDutyMonthConfig.objects.get_or_create(academic_year=cur_yr, room_code=hr_code, year=yr, month=mo)[0]
        if hr_code else None
    )
    carryover_batches = _get_carryover_batches(cur_yr, hr_code)
    first_d, _ = _month_bounds(yr, mo)
    non_empty_groups = [g for g in duty_groups if getattr(g, 'members_list', [])]
    last_gno, last_duty_date, auto_next_gno = _get_last_and_next_duty_group(cur_yr, hr_code, first_d, non_empty_groups)
    month_has_duties = any(cell['duties'] for week in cal_data['weeks'] for cell in week) if cal_data else False
    form_start_group_no = (
        month_cfg.start_group_no if (month_has_duties and month_cfg and month_cfg.start_group_no) else auto_next_gno
    )
    positions_summary = get_homeroom_positions_summary(cur_yr, hr_code)
    default_off_ht = next((ht for ht in holiday_types if ht.name == DEFAULT_OFF_TYPE_NAME), None)
    last_holiday_type_id = request.session.get('hr_last_holiday_type_id')
    selected_holiday_type_id = last_holiday_type_id or (default_off_ht.id if default_off_ht else None)
    duty_extras = build_duty_stats_and_line_texts(cur_yr, hr_code, hr_cls, students, yr, mo)
    duty_ctx = {
        'hr_cls': hr_cls,
        'hr_code': hr_code,
        'students': students,
        'slots_per_day': slots_per_day,
        'cal': cal_data,
        'holiday_types': holiday_types,
        'active_tab': active_tab,
        'duty_groups': duty_groups,
        'unassigned_students': unassigned_students,
        'duty_group_open': bool(setting.homeroom_duty_group_open),
        'default_group_count': default_group_count,
        'month_cfg': month_cfg,
        'carryover_batches': carryover_batches,
        'last_group_no': last_gno,
        'last_duty_date': last_duty_date,
        'suggested_next_group_no': auto_next_gno,
        'month_has_duties': month_has_duties,
        'form_start_group_no': form_start_group_no,
        'positions_summary': positions_summary,
        'last_holiday_type_id': last_holiday_type_id,
        'selected_holiday_type_id': selected_holiday_type_id,
    }
    duty_ctx.update(duty_extras)
    return render(request, 'homeroom/duty.html', duty_ctx)


@_homeroom_student_required
def student_homeroom_duty_view(request):
    setting, cur_yr, hr_cls, hr_code, students = get_homeroom_context_base()
    yr, mo = _parse_year_month(request)
    active_tab = (request.GET.get('tab') or request.POST.get('tab') or 'calendar').strip()
    if active_tab not in ('groups', 'calendar', 'stats'):
        active_tab = 'calendar'
    slots_per_day = max(1, int(setting.homeroom_duty_slots_per_day or 2))

    if request.method == 'POST' and hr_code:
        action = (request.POST.get('action') or '').strip()
        if action == 'student_move_duty_group':
            is_ajax = (request.POST.get('ajax') == '1')
            if not setting.homeroom_duty_group_open:
                msg = 'ขณะนี้ครูประจำชั้นปิดรับการเลือก/ย้ายกลุ่มเวรแล้ว'
                if is_ajax:
                    return JsonResponse({'ok': False, 'error': msg}, status=403)
                messages.error(request, msg)
                return redirect(f'{reverse("core:student_homeroom_duty")}?year={yr}&month={mo}&tab=groups')

            req_sid = _safe_int(request.POST.get('student_id'), request.user.id)
            if req_sid != request.user.id:
                msg = 'นักเรียนสามารถจัดกลุ่มให้เฉพาะตนเองได้เท่านั้น'
                if is_ajax:
                    return JsonResponse({'ok': False, 'error': msg}, status=403)
                messages.error(request, msg)
                return redirect(f'{reverse("core:student_homeroom_duty")}?year={yr}&month={mo}&tab=groups')

            target_gid = _safe_int(request.POST.get('target_group_id'), 0)
            if target_gid == 0:
                HomeroomDutyGroupMember.objects.filter(
                    group__academic_year=cur_yr, group__room_code=hr_code, student=request.user
                ).delete()
                if is_ajax:
                    return JsonResponse({'ok': True, 'message': 'ออกจากกลุ่มเวรแล้ว'})
                messages.info(request, 'ออกจากกลุ่มเวรแล้ว')
                return redirect(f'{reverse("core:student_homeroom_duty")}?year={yr}&month={mo}&tab=groups')

            grp = get_object_or_404(HomeroomDutyGroup, pk=target_gid, academic_year=cur_yr, room_code=hr_code)
            cur_cnt = grp.members.exclude(student=request.user).count()
            if cur_cnt >= slots_per_day:
                msg = f'{grp} มีสมาชิกครบ {slots_per_day} คนแล้ว'
                if is_ajax:
                    return JsonResponse({'ok': False, 'error': msg}, status=400)
                messages.warning(request, msg)
                return redirect(f'{reverse("core:student_homeroom_duty")}?year={yr}&month={mo}&tab=groups')

            HomeroomDutyGroupMember.objects.filter(
                group__academic_year=cur_yr, group__room_code=hr_code, student=request.user
            ).delete()
            HomeroomDutyGroupMember.objects.create(group=grp, student=request.user, order_no=cur_cnt + 1)
            if is_ajax:
                return JsonResponse({'ok': True, 'group_no': grp.group_no, 'message': f'ย้ายเข้า {grp} เรียบร้อยแล้ว'})
            messages.success(request, f'เลือกเข้า {grp} เรียบร้อยแล้ว')
            return redirect(f'{reverse("core:student_homeroom_duty")}?year={yr}&month={mo}&tab=groups')

    month_cfg = HomeroomDutyMonthConfig.objects.filter(
        academic_year=cur_yr, room_code=hr_code, year=yr, month=mo
    ).first()
    is_month_published = bool(month_cfg and month_cfg.is_published)
    cal_data = build_monthly_duty_calendar(yr, mo, cur_yr, hr_code) if (hr_code and is_month_published) else None

    today = timezone.localdate()
    pub_ym_pairs = set(
        HomeroomDutyMonthConfig.objects.filter(
            academic_year=cur_yr, room_code=hr_code, is_published=True
        ).values_list('year', 'month')
    )
    my_upcoming_duties = [
        d for d in HomeroomDutyAssignment.objects.filter(
            academic_year=cur_yr, room_code=hr_code, student=request.user, duty_date__gte=today
        ).order_by('duty_date')
        if (d.duty_date.year, d.duty_date.month) in pub_ym_pairs
    ]
    my_today_duty = next((d for d in my_upcoming_duties if d.duty_date == today), None)
    duty_groups, unassigned_students, _ = _get_duty_groups_state(cur_yr, hr_code, students, slots_per_day)
    my_duty_group = next(
        (g for g in duty_groups if any(m.student_id == request.user.id for m in g.members_list)),
        None,
    )

    positions_summary = get_homeroom_positions_summary(cur_yr, hr_code)
    holiday_types = list(HomeroomHolidayType.objects.order_by('order_no', 'id'))

    return render(request, 'homeroom/student_duty.html', {
        'hr_cls': hr_cls,
        'cal': cal_data,
        'cal_nav': _build_month_nav(yr, mo) if hr_code else None,
        'is_month_published': is_month_published,
        'today': today,
        'my_today_duty': my_today_duty,
        'my_upcoming_duties': my_upcoming_duties,
        'active_tab': active_tab,
        'duty_groups': duty_groups,
        'unassigned_students': unassigned_students,
        'my_duty_group': my_duty_group,
        'duty_group_open': bool(setting.homeroom_duty_group_open),
        'slots_per_day': slots_per_day,
        'positions_summary': positions_summary,
        'holiday_types': holiday_types,
    })
