"""Duty calendar extras: swap two duty dates, duty statistics, and LINE-ready summaries."""
from datetime import date, timedelta

from django.db import transaction
from django.utils import timezone

from core.models import HomeroomAuditLog, HomeroomDutyAssignment, HomeroomDutyGroup
from .audit import log_homeroom_audit


@transaction.atomic
def swap_duty_dates(cur_yr, hr_code, date_a, date_b, actor=None):
    """สลับเวรประจำวันทั้งหมดระหว่าง date_a และ date_b อย่างปลอดภัย (ไม่ชน unique_together)"""
    if date_a == date_b:
        raise ValueError('กรุณาเลือกวันที่แตกต่างกัน 2 วัน')

    qs_a = HomeroomDutyAssignment.objects.filter(academic_year=cur_yr, room_code=hr_code, duty_date=date_a)
    qs_b = HomeroomDutyAssignment.objects.filter(academic_year=cur_yr, room_code=hr_code, duty_date=date_b)
    cnt_a = qs_a.count()
    cnt_b = qs_b.count()
    if cnt_a == 0 and cnt_b == 0:
        raise ValueError('ทั้งสองวันที่เลือกยังไม่มีรายการเวรให้สลับ')

    sentinel_date = date(1900, 1, 1)
    while HomeroomDutyAssignment.objects.filter(
        academic_year=cur_yr, room_code=hr_code, duty_date=sentinel_date
    ).exists():
        sentinel_date += timedelta(days=1)

    a_ids = list(qs_a.values_list('id', flat=True))
    b_ids = list(qs_b.values_list('id', flat=True))
    if a_ids:
        HomeroomDutyAssignment.objects.filter(pk__in=a_ids).update(duty_date=sentinel_date)
    if b_ids:
        HomeroomDutyAssignment.objects.filter(pk__in=b_ids).update(duty_date=date_a)
    if a_ids:
        HomeroomDutyAssignment.objects.filter(pk__in=a_ids).update(duty_date=date_b)

    log_homeroom_audit(
        cur_yr,
        hr_code,
        HomeroomAuditLog.MODULE_DUTY,
        'swap_duty_dates',
        f'สลับเวรประจำวันระหว่าง {date_a.strftime("%d/%m/%Y")} ({cnt_a} คน) กับ {date_b.strftime("%d/%m/%Y")} ({cnt_b} คน)',
        actor=actor,
    )
    return cnt_a, cnt_b


def _format_day_duty_line(room_label, label_title, target_date, rows):
    date_str = target_date.strftime('%d/%m/%Y')
    if not rows:
        return f'เวรประจำวัน{label_title} ({date_str}) ห้อง {room_label}: ไม่มีรายการเวร'
    grp_nos = sorted({r.group_no for r in rows if r.group_no})
    grp_txt = f' [กลุ่ม {", ".join(str(g) for g in grp_nos)}]' if grp_nos else ''
    lines = [f'เวรประจำวัน{label_title} ({date_str}) ห้อง {room_label}{grp_txt}']
    for idx, r in enumerate(rows, start=1):
        lines.append(f'{idx}. เลขที่ {r.student.class_number or "-"} {r.student.get_full_name()}')
    return '\n'.join(lines)


def build_duty_stats_and_line_texts(cur_yr, hr_code, hr_cls, students, year, month):
    """สรุปสถิติการทำเวรรายกลุ่ม/รายบุคคล และข้อความส่งเข้ากลุ่ม LINE"""
    if not hr_code:
        return {
            'duty_group_stats': [],
            'duty_student_stats': [],
            'line_today_text': '',
            'line_tomorrow_text': '',
            'line_month_text': '',
        }

    room_label = hr_cls.name if hr_cls else hr_code
    all_duties = list(
        HomeroomDutyAssignment.objects.filter(
            academic_year=str(cur_yr),
            room_code=str(hr_code),
        ).select_related('student').order_by('duty_date', 'slot_no', 'student__class_number')
    )

    # 1. สถิติรายกลุ่ม
    groups_map = {}
    for grp in HomeroomDutyGroup.objects.filter(academic_year=str(cur_yr), room_code=str(hr_code)).order_by('group_no'):
        groups_map[grp.group_no] = {
            'group_no': grp.group_no,
            'name': grp.name or f'กลุ่มที่ {grp.group_no}',
            'days_set': set(),
            'total_slots': 0,
            'done_count': 0,
            'not_done_count': 0,
            'defer_count': 0,
            'pending_count': 0,
        }

    # 2. สถิติรายคน
    stu_map = {
        st.id: {
            'student': st,
            'total': 0,
            'done': 0,
            'not_done': 0,
            'defer_next': 0,
            'pending': 0,
        }
        for st in students
    }

    for d in all_duties:
        st_row = stu_map.get(d.student_id)
        if st_row:
            st_row['total'] += 1
            if d.status == HomeroomDutyAssignment.STATUS_DONE or d.is_completed:
                st_row['done'] += 1
            elif d.status == HomeroomDutyAssignment.STATUS_NOT_DONE:
                st_row['not_done'] += 1
            elif d.status == HomeroomDutyAssignment.STATUS_DEFER_NEXT:
                st_row['defer_next'] += 1
            else:
                st_row['pending'] += 1

        if d.group_no:
            g_row = groups_map.setdefault(
                d.group_no,
                {
                    'group_no': d.group_no,
                    'name': f'กลุ่มที่ {d.group_no}',
                    'days_set': set(),
                    'total_slots': 0,
                    'done_count': 0,
                    'not_done_count': 0,
                    'defer_count': 0,
                    'pending_count': 0,
                },
            )
            g_row['days_set'].add(d.duty_date)
            g_row['total_slots'] += 1
            if d.status == HomeroomDutyAssignment.STATUS_DONE or d.is_completed:
                g_row['done_count'] += 1
            elif d.status == HomeroomDutyAssignment.STATUS_NOT_DONE:
                g_row['not_done_count'] += 1
            elif d.status == HomeroomDutyAssignment.STATUS_DEFER_NEXT:
                g_row['defer_count'] += 1
            else:
                g_row['pending_count'] += 1

    duty_group_stats = []
    for gno in sorted(groups_map.keys()):
        item = groups_map[gno]
        item['days_count'] = len(item.pop('days_set'))
        duty_group_stats.append(item)

    duty_student_stats = [stu_map[st.id] for st in students]

    # 3. ข้อความ LINE: วันนี้, พรุ่งนี้, ทั้งเดือน
    today = timezone.localdate()
    tomorrow = today + timedelta(days=1)
    today_rows = [d for d in all_duties if d.duty_date == today]
    tomorrow_rows = [d for d in all_duties if d.duty_date == tomorrow]
    line_today_text = _format_day_duty_line(room_label, 'วันนี้', today, today_rows)
    line_tomorrow_text = _format_day_duty_line(room_label, 'พรุ่งนี้', tomorrow, tomorrow_rows)

    month_rows = [d for d in all_duties if d.duty_date.year == year and d.duty_date.month == month]
    by_day = {}
    for d in month_rows:
        by_day.setdefault(d.duty_date, []).append(d)
    month_lines = [f'ตารางเวรประจำวัน ห้อง {room_label} เดือน {month:02d}/{year}']
    if by_day:
        for dt_key in sorted(by_day.keys()):
            day_rows = by_day[dt_key]
            grp_nos = sorted({r.group_no for r in day_rows if r.group_no})
            grp_str = f'กลุ่ม {grp_nos[0]}: ' if grp_nos else ''
            names = ', '.join(f'{r.student.class_number}.{r.student.first_name}' for r in day_rows)
            month_lines.append(f'- {dt_key.strftime("%d/%m")}: {grp_str}{names}')
    else:
        month_lines.append('(ยังไม่มีการจัดเวรในเดือนนี้)')

    return {
        'duty_group_stats': duty_group_stats,
        'duty_student_stats': duty_student_stats,
        'line_today_text': line_today_text,
        'line_tomorrow_text': line_tomorrow_text,
        'line_month_text': '\n'.join(month_lines),
    }
