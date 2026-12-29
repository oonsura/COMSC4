import copy
from datetime import timedelta
from django.core.cache import cache
from django.db.models import Q
from django.db.models.signals import post_delete, post_save
from django.urls import reverse
from django.utils import timezone
from .models import (
    ActivityExtensionRequest,
    ActivitySubmission,
    AttendanceSession,
    BingoRoom,
    Classroom,
    HomeroomAnnouncement,
    HomeroomDutyAssignment,
    HomeroomDutyMonthConfig,
    HomeroomPersonalityConfig,
    HomeroomPersonalityResponse,
    HomeroomPoll,
    HomeroomPollVote,
    HomeroomProfileField,
    HomeroomStudentProfile,
    HomeroomWorkGroupMember,
    HomeroomWorkGroupSet,
    LearningActivity,
    LessonContent,
    ScorePeriod,
    SortingActivity,
    SystemSetting,
)
from .services import get_user_ui_preferences

CONTEXT_CACHE_TTL = 30
_CTX_VER_KEY_PREFIX = 'comsc4_ctx_ver:'
_CACHE_GROUPS = ('global', 'lessons', 'activities', 'homeroom')
_SIGNALS_REGISTERED = False


def _ctx_cache_ver(group):
    key = f'{_CTX_VER_KEY_PREFIX}{group}'
    val = cache.get(key)
    if val is None:
        val = 1
        cache.set(key, val, 86400)
    return val


def invalidate_site_context_cache(group=None):
    groups = [group] if group else list(_CACHE_GROUPS)
    for grp in groups:
        key = f'{_CTX_VER_KEY_PREFIX}{grp}'
        cur = cache.get(key)
        next_val = (int(cur) + 1) if cur is not None else 2
        cache.set(key, next_val, 86400)


def _make_signal_invalidator(group):
    def _handler(sender, **kwargs):
        invalidate_site_context_cache(group)
    return _handler


def register_context_cache_signals():
    global _SIGNALS_REGISTERED
    if _SIGNALS_REGISTERED:
        return
    _SIGNALS_REGISTERED = True
    group_models = {
        'global': (SystemSetting, Classroom, SortingActivity, BingoRoom, ActivityExtensionRequest),
        'lessons': (LessonContent,),
        'activities': (LearningActivity, ScorePeriod),
        'homeroom': (
            HomeroomDutyMonthConfig,
            HomeroomProfileField,
            HomeroomPersonalityConfig,
            HomeroomAnnouncement,
            HomeroomPoll,
            HomeroomWorkGroupSet,
        ),
    }
    for group, models in group_models.items():
        handler = _make_signal_invalidator(group)
        for model_cls in models:
            uid_prefix = f'comsc4_ctx_inv_{group}_{model_cls._meta.label_lower}'
            post_save.connect(handler, sender=model_cls, weak=False, dispatch_uid=f'{uid_prefix}_save')
            post_delete.connect(handler, sender=model_cls, weak=False, dispatch_uid=f'{uid_prefix}_del')


def _is_light_hex(hex_color):
    s = str(hex_color or '').strip().lstrip('#')
    if len(s) != 6:
        return False
    try:
        r = int(s[0:2], 16)
        g = int(s[2:4], 16)
        b = int(s[4:6], 16)
        return (0.299 * r + 0.587 * g + 0.114 * b) > 165
    except ValueError:
        return False


def _get_shared_global_snapshot():
    ver = _ctx_cache_ver('global')
    cache_key = f'comsc4_ctx_global_v{ver}'
    snap = cache.get(cache_key)
    if snap is not None:
        return snap

    setting = SystemSetting.get()
    cur_yr = (setting.current_academic_year or '2569').strip() or '2569'
    raw_sem = (setting.current_semester or '2').strip()
    cur_sem = raw_sem if raw_sem in ('1', '2') else '2'
    games_enabled = setting.is_games_enabled(cur_sem)
    if games_enabled:
        active_sorting_count = SortingActivity.objects.filter(
            academic_year=cur_yr, semester=cur_sem, is_active=True
        ).count()
        active_bingo_count = BingoRoom.objects.filter(
            academic_year=cur_yr, semester=cur_sem, status__in=['open', 'playing']
        ).count()
    else:
        active_sorting_count = 0
        active_bingo_count = 0

    homeroom_class_code = setting.get_homeroom_code()
    homeroom_classroom = (
        Classroom.objects.filter(code=homeroom_class_code).first() if homeroom_class_code else None
    )
    theme_colors = setting.get_theme_colors(cur_sem)
    snap = {
        'setting': setting,
        'cur_yr': cur_yr,
        'cur_sem': cur_sem,
        'games_enabled': games_enabled,
        'active_sorting_count': active_sorting_count,
        'active_bingo_count': active_bingo_count,
        'theme_colors': theme_colors,
        'effective_course_name': setting.get_effective_course_name(cur_sem),
        'effective_site_title': setting.get_effective_site_title(),
        'effective_site_subtitle': setting.get_effective_site_subtitle(),
        'semester_allowed_rooms': setting.get_semester_rooms(cur_sem),
        'homeroom_class_code': homeroom_class_code,
        'homeroom_classroom': homeroom_classroom,
        'homeroom_profile_open': bool(setting.homeroom_profile_open),
    }
    cache.set(cache_key, snap, CONTEXT_CACHE_TTL)
    return snap


def _get_pending_extension_requests_count(cur_yr, cur_sem):
    ver = _ctx_cache_ver('global')
    cache_key = f'comsc4_ctx_ext_v{ver}_{cur_yr}_{cur_sem}'
    val = cache.get(cache_key)
    if val is None:
        val = ActivityExtensionRequest.objects.filter(
            status=ActivityExtensionRequest.STATUS_PENDING,
            activity__academic_year=cur_yr,
            activity__semester=cur_sem,
        ).count()
        cache.set(cache_key, val, CONTEXT_CACHE_TTL)
    return val


def _get_shared_lessons(cur_yr, cur_sem):
    ver = _ctx_cache_ver('lessons')
    cache_key = f'comsc4_ctx_lessons_v{ver}_{cur_yr}_{cur_sem}'
    lessons = cache.get(cache_key)
    if lessons is None:
        lessons = list(
            LessonContent.objects.filter(
                academic_year=cur_yr, semester=cur_sem, is_published=True
            ).order_by('unit_number', 'id')
        )
        cache.set(cache_key, lessons, CONTEXT_CACHE_TTL)
    return lessons


def _get_shared_activities(cur_yr, cur_sem):
    ver = _ctx_cache_ver('activities')
    cache_key = f'comsc4_ctx_acts_v{ver}_{cur_yr}_{cur_sem}'
    acts = cache.get(cache_key)
    if acts is None:
        acts = list(
            LearningActivity.objects.filter(academic_year=cur_yr, semester=cur_sem)
            .select_related('score_period', 'lesson')
            .order_by('score_period__order_no', 'order_no', 'id')
        )
        cache.set(cache_key, acts, CONTEXT_CACHE_TTL)
    return acts


def _get_shared_homeroom_snapshot(cur_yr, room_code, today):
    ver = _ctx_cache_ver('homeroom')
    cache_key = f'comsc4_ctx_hr_v{ver}_{cur_yr}_{room_code}_{today.isoformat()}'
    snap = cache.get(cache_key)
    if snap is not None:
        return snap

    pub_ym_pairs = set(
        HomeroomDutyMonthConfig.objects.filter(
            academic_year=cur_yr,
            room_code=room_code,
            is_published=True,
        ).values_list('year', 'month')
    )
    open_hr_poll_ids = list(
        HomeroomPoll.objects.filter(
            academic_year=cur_yr, room_code=room_code, is_open=True
        ).values_list('id', flat=True)
    )
    req_fields = list(HomeroomProfileField.objects.filter(is_active=True, is_required=True))
    p_cfg = HomeroomPersonalityConfig.objects.filter(
        academic_year=cur_yr, room_code=room_code
    ).first()
    homeroom_personality_open = bool(p_cfg is None or p_cfg.is_open)
    open_gset_ids = list(
        HomeroomWorkGroupSet.objects.filter(
            academic_year=cur_yr, room_code=room_code, selection_open=True
        ).values_list('id', flat=True)
    )
    homeroom_announcements = list(
        HomeroomAnnouncement.objects.filter(
            academic_year=cur_yr,
            room_code=room_code,
            is_active=True,
        )
        .filter(Q(expires_at__isnull=True) | Q(expires_at__gte=today))
        .order_by('-is_pinned', '-created_at', '-id')[:6]
    )
    snap = {
        'pub_ym_pairs': pub_ym_pairs,
        'open_hr_poll_ids': open_hr_poll_ids,
        'req_fields': req_fields,
        'homeroom_personality_open': homeroom_personality_open,
        'open_gset_ids': open_gset_ids,
        'homeroom_announcements': homeroom_announcements,
    }
    cache.set(cache_key, snap, CONTEXT_CACHE_TTL)
    return snap


def site_context(request):
    user = getattr(request, 'user', None)
    is_auth = bool(user and getattr(user, 'is_authenticated', False))
    user_role = getattr(user, 'role', '') if is_auth else ''
    has_session = hasattr(request, 'session') and request.session is not None
    is_impersonating_student = bool(request.session.get('_impersonate_teacher_id')) if has_session else False
    req_cache_key = (getattr(user, 'pk', None), user_role, is_impersonating_student)
    req_memo = getattr(request, '_comsc4_site_context_memo', None)
    if isinstance(req_memo, tuple) and len(req_memo) == 2 and req_memo[0] == req_cache_key:
        return req_memo[1]

    g = _get_shared_global_snapshot()
    setting = g['setting']
    cur_yr = g['cur_yr']
    cur_sem = g['cur_sem']
    theme_colors = g['theme_colors']
    homeroom_class_code = g['homeroom_class_code']
    homeroom_classroom = g['homeroom_classroom']
    homeroom_profile_open = g['homeroom_profile_open']

    pending_extension_requests_count = 0
    if is_auth and user_role != 'student':
        pending_extension_requests_count = _get_pending_extension_requests_count(cur_yr, cur_sem)

    nav_lessons = []
    nav_activities = []
    nav_activity_periods = []
    student_pending_activities_count = 0
    student_ui_prefs = {}
    student_sidebar_open = {}
    student_self_seat_active = False
    student_is_homeroom = False
    homeroom_today_duty = False
    homeroom_upcoming_duties = []
    homeroom_pending_polls_count = 0
    homeroom_personality_open = True
    homeroom_profile_incomplete = False
    homeroom_personality_pending = False
    homeroom_photo_missing = False
    homeroom_pending_groups_count = 0
    homeroom_notifications = []
    homeroom_announcements = []

    if is_auth and user_role == 'student':
        student_is_homeroom = setting.is_homeroom_student(user)
        if student_is_homeroom and homeroom_class_code:
            today = timezone.localdate()
            hr_snap = _get_shared_homeroom_snapshot(cur_yr, homeroom_class_code, today)
            pub_ym_pairs = hr_snap['pub_ym_pairs']
            if pub_ym_pairs:
                upcoming_qs = HomeroomDutyAssignment.objects.filter(
                    academic_year=cur_yr,
                    room_code=homeroom_class_code,
                    student=user,
                    duty_date__gte=today,
                    duty_date__lte=today + timedelta(days=7),
                ).order_by('duty_date')
                homeroom_upcoming_duties = [
                    d for d in upcoming_qs if (d.duty_date.year, d.duty_date.month) in pub_ym_pairs
                ]
                homeroom_today_duty = any(d.duty_date == today for d in homeroom_upcoming_duties)

            open_hr_poll_ids = hr_snap['open_hr_poll_ids']
            if open_hr_poll_ids:
                voted_hr_polls = set(
                    HomeroomPollVote.objects.filter(
                        poll_id__in=open_hr_poll_ids, student=user
                    ).values_list('poll_id', flat=True)
                )
                homeroom_pending_polls_count = sum(1 for pid in open_hr_poll_ids if pid not in voted_hr_polls)

            req_fields = hr_snap['req_fields']
            if homeroom_profile_open and req_fields:
                prof = HomeroomStudentProfile.objects.filter(student=user).first()
                homeroom_profile_incomplete = (prof is None) or (not prof.is_completed(req_fields))
            homeroom_photo_missing = not bool(user.profile_photo)

            homeroom_personality_open = hr_snap['homeroom_personality_open']
            if homeroom_personality_open:
                homeroom_personality_pending = not HomeroomPersonalityResponse.objects.filter(
                    academic_year=cur_yr, room_code=homeroom_class_code, student=user
                ).exists()

            open_gset_ids = hr_snap['open_gset_ids']
            if open_gset_ids:
                joined_gset_ids = set(
                    HomeroomWorkGroupMember.objects.filter(
                        group__group_set_id__in=open_gset_ids, student=user
                    ).values_list('group__group_set_id', flat=True)
                )
                homeroom_pending_groups_count = sum(1 for gid in open_gset_ids if gid not in joined_gset_ids)

            if homeroom_pending_polls_count:
                homeroom_notifications.append({
                    'title': f'มีลงคะแนนเสียงที่ยังไม่โหวต {homeroom_pending_polls_count} รายการ',
                    'url': reverse('core:student_homeroom_polls'),
                    'icon': 'bi-check2-square',
                    'variant': 'danger',
                })
            if homeroom_profile_incomplete:
                homeroom_notifications.append({
                    'title': 'ยังกรอกรายละเอียดส่วนตัวไม่ครบถ้วน',
                    'url': reverse('core:student_homeroom_profile'),
                    'icon': 'bi-person-vcard-fill',
                    'variant': 'warning',
                })
            if homeroom_photo_missing:
                homeroom_notifications.append({
                    'title': 'ยังไม่ได้อัปโหลดรูปประจำตัวนักเรียน',
                    'url': reverse('core:student_profile'),
                    'icon': 'bi-camera-fill',
                    'variant': 'warning',
                })
            if homeroom_pending_groups_count:
                homeroom_notifications.append({
                    'title': f'มีกลุ่มงานเปิดให้เลือกที่ยังไม่เข้ากลุ่ม {homeroom_pending_groups_count} ชุด',
                    'url': reverse('core:student_homeroom_groups'),
                    'icon': 'bi-diagram-3-fill',
                    'variant': 'info',
                })
            if homeroom_today_duty:
                homeroom_notifications.append({
                    'title': 'วันนี้คุณมีเวรประจำวันของห้อง',
                    'url': reverse('core:student_homeroom_duty'),
                    'icon': 'bi-calendar-event-fill',
                    'variant': 'success',
                })
            homeroom_announcements = hr_snap['homeroom_announcements']

        if getattr(user, 'classroom_id', None):
            student_self_seat_active = AttendanceSession.objects.filter(
                academic_year=cur_yr, semester=cur_sem, classroom_id=user.classroom_id, is_open=True, self_seat_mode=True
            ).exists()

        user_rc = getattr(user, 'room_code', '')
        nav_lessons = _get_shared_lessons(cur_yr, cur_sem)
        shared_activities = _get_shared_activities(cur_yr, cur_sem)
        nav_activities = [copy.copy(act) for act in shared_activities if act.applies_to_room(user_rc)]
        submitted_ids = set(
            ActivitySubmission.objects.filter(
                student=user,
                activity__academic_year=cur_yr,
                activity__semester=cur_sem,
            ).values_list('activity_id', flat=True)
        )
        period_buckets = {}
        for idx, act in enumerate(nav_activities):
            act.is_submitted_by_me = (act.id in submitted_ids)
            if (
                act.require_prev_activity
                and not act.is_submitted_by_me
                and idx > 0
                and nav_activities[idx - 1].id not in submitted_ids
            ):
                act.is_prereq_locked = True
                act.prereq_prev_activity = nav_activities[idx - 1]
            else:
                act.is_prereq_locked = False
                act.prereq_prev_activity = None
            sp = act.score_period
            pkey = sp.id if sp else 0
            if pkey not in period_buckets:
                period_buckets[pkey] = {
                    'period': sp,
                    'period_id': pkey,
                    'label': f'ช่วงที่ {sp.order_no}: {sp.name}' if sp else 'ใบงาน / กิจกรรมทั่วไป',
                    'activities': [],
                    'pending_count': 0,
                }
            period_buckets[pkey]['activities'].append(act)
            if not act.is_submitted_by_me:
                period_buckets[pkey]['pending_count'] += 1
        nav_activity_periods = list(period_buckets.values())
        student_pending_activities_count = sum(1 for a in nav_activities if not a.is_submitted_by_me)
        student_ui_prefs = get_user_ui_preferences(user)
        student_sidebar_open = student_ui_prefs.get('sidebar_open') or {}

    ctx = {
        'site_setting': setting,
        'current_semester': cur_sem,
        'effective_course_name': g['effective_course_name'],
        'effective_site_title': g['effective_site_title'],
        'effective_site_subtitle': g['effective_site_subtitle'],
        'semester_allowed_rooms': g['semester_allowed_rooms'],
        'games_enabled': g['games_enabled'],
        'theme_colors': theme_colors,
        'sidebar_is_light': _is_light_hex(
            theme_colors['student_sidebar_bg_1']
            if (user_role == 'student')
            else theme_colors['teacher_sidebar_bg_1']
        ),
        'active_sorting_count': g['active_sorting_count'],
        'active_bingo_count': g['active_bingo_count'],
        'pending_extension_requests_count': pending_extension_requests_count,
        'nav_lessons': nav_lessons,
        'nav_activities': nav_activities,
        'nav_activity_periods': nav_activity_periods,
        'student_pending_activities_count': student_pending_activities_count,
        'student_ui_prefs': student_ui_prefs,
        'student_sidebar_open': student_sidebar_open,
        'student_self_seat_active': student_self_seat_active,
        'is_impersonating_student': is_impersonating_student,
        'homeroom_class_code': homeroom_class_code,
        'homeroom_classroom': homeroom_classroom,
        'student_is_homeroom': student_is_homeroom,
        'homeroom_today_duty': homeroom_today_duty,
        'homeroom_upcoming_duties': homeroom_upcoming_duties,
        'homeroom_pending_polls_count': homeroom_pending_polls_count,
        'homeroom_profile_open': homeroom_profile_open,
        'homeroom_personality_open': homeroom_personality_open,
        'homeroom_profile_incomplete': homeroom_profile_incomplete,
        'homeroom_personality_pending': homeroom_personality_pending,
        'homeroom_photo_missing': homeroom_photo_missing,
        'homeroom_pending_groups_count': homeroom_pending_groups_count,
        'homeroom_notifications': homeroom_notifications,
        'homeroom_total_alerts_count': len(homeroom_notifications),
        'homeroom_announcements': homeroom_announcements,
    }
    try:
        request._comsc4_site_context_memo = (req_cache_key, ctx)
    except Exception:
        pass
    return ctx
