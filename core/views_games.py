"""
Game Views & APIs for COMSC4 (Sorting, Algo Interactive, Bingo, Debsirin Lotto)
"""
import csv
import json
import random
from collections import Counter
from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Q, Sum
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .models import (
    BingoCard,
    BingoDrawnNumber,
    BingoRoom,
    BingoWinner,
    Classroom,
    LearningActivity,
    LottoResult,
    LottoSession,
    ScoreLog,
    ScoreRule,
    SortingActivity,
    SortingExamRecord,
    SortingScore,
    SystemSetting,
    User,
)
from .services import (
    ALGO_MODULES_META,
    auto_close_expired_attendance_sessions,
    build_sorting_steps,
    calculate_sorting_score,
    compute_bingo_number_hits,
    delete_bingo_room_and_recalculate,
    delete_lotto_session_and_recalculate,
    delete_sorting_activity_and_recalculate,
    draw_next_bingo_number,
    filter_sorting_qs_by_room,
    finalize_lotto_session_scores,
    finalize_sorting_exam_record,
    generate_student_bingo_grid,
    get_algo_module_meta,
    get_bingo_room_label,
    get_current_academic_year,
    get_current_semester,
    get_effective_drawn_list_and_set,
    get_effective_drawn_qs,
    get_latest_attendance_room_code,
    get_lotto_eligible_students_qs,
    get_semester_classrooms,
    get_sorting_room_filter_label,
    get_user_ui_preferences,
    get_valid_student_bingo_picks,
    normalize_bingo_room_filter,
    normalize_sorting_room_filter,
    revoke_bingo_room_scores,
    reward_sorting_exam_top_x,
    room_matches_sorting_filter,
    save_user_ui_preferences,
    unfinalize_lotto_session_and_recalculate,
)
from .view_helpers import (
    _parse_check_date,
    _safe_float,
    _safe_int,
    teacher_required,
)


def _sorting_short_code(mode_or_sort, order_str=''):
    m = (mode_or_sort or 'bubble').lower()
    if m.startswith('sel'):
        s_code = 'SEL'
    elif m.startswith('ins'):
        s_code = 'INS'
    else:
        s_code = 'BUB'
    if order_str:
        o_code = 'M' if order_str.lower() == 'desc' else 'L'
    else:
        o_code = 'M' if 'desc' in m else 'L'
    return s_code, o_code


def _build_sorting_live_data(activity, room_filter='', session_no=None):
    sess_no = int(session_no or activity.session_no or 1)
    rf = normalize_sorting_room_filter(room_filter)
    qs = SortingScore.objects.filter(activity=activity, session_no=sess_no).select_related('student', 'student__classroom')
    qs = filter_sorting_qs_by_room(qs, rf)

    now = timezone.now()
    per_student = {}
    for sc in qs.order_by('created_at', 'id'):
        sid = sc.student_id
        bucket = per_student.setdefault(sid, {
            'student': sc.student,
            'online': None,
            'playing': None,
            'completed': [],
            'last_touch': sc.updated_at,
        })
        if sc.updated_at and (not bucket['last_touch'] or sc.updated_at > bucket['last_touch']):
            bucket['last_touch'] = sc.updated_at
        if sc.status == 'online':
            bucket['online'] = sc
        elif sc.status == 'playing':
            bucket['playing'] = sc
        elif sc.status == 'completed':
            bucket['completed'].append(sc)

    players = []
    playing_legacy = []
    lb_entries = []

    for sid, b in per_student.items():
        st = b['student']
        comp_list = b['completed']
        latest_comp = max(comp_list, key=lambda x: (x.play_round_no, x.id)) if comp_list else None
        cum_score = max(float(latest_comp.cumulative_score or 0.0), float(latest_comp.score or 0.0)) if latest_comp else 0.0
        play_round_no = latest_comp.play_round_no if latest_comp else 0
        is_recent = bool(b['last_touch'] and (now - b['last_touch']) <= timedelta(seconds=90))

        if b['playing']:
            p = b['playing']
            state = 'playing'
            status_text = f'กำลังทำรอบ {p.current_round}/{p.total_rounds} (ผิด {p.attempts})'
            cur_r, tot_r, att = p.current_round, p.total_rounds, p.attempts
            playing_legacy.append({
                'student_pk': st.pk,
                'student_id': st.student_id or st.username,
                'name': st.get_full_name(),
                'room': st.room_display,
                'room_code': st.room_code or '',
                'number': st.class_number,
                'avatar': st.avatar_url,
                'initial': st.avatar_initial,
                'current_round': cur_r,
                'total_rounds': tot_r,
                'attempts': att,
            })
        elif latest_comp:
            state = 'completed'
            status_text = f'[เสร็จแล้ว รอบที่ {play_round_no} คะแนนสะสม {cum_score:.2f}]'
            cur_r, tot_r, att = latest_comp.right_rounds, latest_comp.total_rounds, latest_comp.attempts
        else:
            o = b['online']
            state = 'online'
            status_text = 'ออนไลน์ (พร้อมเล่น)'
            cur_r, tot_r, att = 0, activity.unit_count, 0

        players.append({
            'student_pk': st.pk,
            'student_id': st.student_id or st.username,
            'name': st.get_full_name(),
            'room': st.room_display,
            'room_code': st.room_code or '',
            'number': st.class_number,
            'avatar': st.avatar_url,
            'initial': st.avatar_initial,
            'state': state,
            'status_text': status_text,
            'current_round': cur_r,
            'total_rounds': tot_r,
            'attempts': att,
            'cumulative_score': round(cum_score, 2),
            'play_round_no': play_round_no,
            'is_recent_online': is_recent,
        })

        if latest_comp:
            any_rewarded = any(c.is_top_rewarded for c in comp_list)
            total_wrong = sum(c.attempts for c in comp_list)
            total_time = round(sum(c.time_used for c in comp_list), 2)
            lb_entries.append({
                'student_pk': st.pk,
                'student_id': st.student_id or st.username,
                'name': st.get_full_name(),
                'room': st.room_display,
                'room_code': st.room_code or '',
                'number': st.class_number,
                'avatar': st.avatar_url,
                'initial': st.avatar_initial,
                'play_round_no': play_round_no,
                'last_score': round(latest_comp.score, 2),
                'cumulative_score': round(cum_score, 2),
                'score': round(cum_score, 2),
                'time_used': round(latest_comp.time_used, 2),
                'total_time': total_time,
                'attempts': latest_comp.attempts,
                'total_attempts': total_wrong,
                'right_rounds': latest_comp.right_rounds,
                'algorithm_detail': latest_comp.algorithm_detail or '-',
                'is_exam_mode': latest_comp.is_exam_mode,
                'is_top_rewarded': any_rewarded,
            })

    players.sort(key=lambda x: (
        int(x['room_code']) if str(x['room_code']).isdigit() else 99,
        int(x['number'] or 0),
        str(x['student_id']),
    ))
    lb_entries.sort(key=lambda x: (
        -float(x['cumulative_score']),
        -int(x['play_round_no']),
        int(x['room_code']) if str(x['room_code']).isdigit() else 99,
        int(x['number'] or 0),
    ))
    for idx, item in enumerate(lb_entries, start=1):
        item['rank'] = idx

    return {
        'session_no': sess_no,
        'room_filter': rf,
        'room_filter_label': get_sorting_room_filter_label(rf),
        'broadcast_seq': activity.broadcast_seq,
        'broadcast_sort': activity.broadcast_sort,
        'broadcast_order': activity.broadcast_order,
        'broadcast_unit': activity.broadcast_unit,
        'broadcast_room_code': activity.broadcast_room_code,
        'is_exam_mode': activity.is_exam_mode,
        'top_x_reward': activity.top_x_reward,
        'players': players,
        'leaderboard': lb_entries,
        'playing': playing_legacy,
        'completed': lb_entries,
        'online_count': len(players),
        'playing_count': len(playing_legacy),
        'completed_count': len(lb_entries),
    }


def _guard_games_semester(request, is_teacher=False):
    if get_current_semester() == SystemSetting.SEMESTER_1:
        messages.info(request, 'ภาคเรียนที่ 1 (CLANG) ไม่มีระบบเกม')
        return redirect('core:teacher_dashboard' if is_teacher else 'core:student_dashboard')
    return None


@login_required
def student_algo_game_view(request, algo_slug):
    """หน้าเกมฝึกอัลกอริทึม 3 เกมใหม่ฝั่งนักเรียน (Linear Search, Binary Search, Leap Year)"""
    resp = _guard_games_semester(request, is_teacher=False)
    if resp:
        return resp
    meta = get_algo_module_meta(algo_slug)
    if not meta or not meta.get('is_game_menu'):
        raise Http404('ไม่พบเกมที่ระบุ')
    setting = SystemSetting.get()
    setting_field = meta.get('setting_field') or ''
    if setting_field and not getattr(setting, setting_field, True) and request.user.is_student_role:
        messages.warning(request, f'ขณะนี้ผู้ดูแลปิดเมนู "{meta["title"]}" ชั่วคราว')
        return redirect('core:student_dashboard')
    return render(request, 'games/algo_game.html', {
        'algo_meta': meta,
        'game_menus': [m for m in ALGO_MODULES_META if m.get('is_game_menu')],
        'is_teacher_view': False,
        'menu_is_open': bool(getattr(setting, setting_field, True)) if setting_field else True,
    })


@teacher_required
def teacher_algo_game_view(request, algo_slug):
    """หน้าจัดการและทดลองใช้งานเกมอัลกอริทึม 3 เกมใหม่ฝั่งครู/Admin"""
    resp = _guard_games_semester(request, is_teacher=True)
    if resp:
        return resp
    meta = get_algo_module_meta(algo_slug)
    if not meta or not meta.get('is_game_menu'):
        raise Http404('ไม่พบเกมที่ระบุ')
    setting = SystemSetting.get()
    setting_field = meta.get('setting_field') or ''
    if request.method == 'POST' and request.POST.get('action') == 'toggle_menu' and setting_field:
        cur_val = bool(getattr(setting, setting_field, True))
        setattr(setting, setting_field, not cur_val)
        setting.save(update_fields=[setting_field])
        status_txt = 'เปิด' if not cur_val else 'ปิด'
        messages.success(request, f'{status_txt}เมนู "{meta["title"]}" สำหรับนักเรียนแล้ว')
        return redirect('core:teacher_algo_game', algo_slug=meta['slug'])
    return render(request, 'games/algo_game.html', {
        'algo_meta': meta,
        'game_menus': [m for m in ALGO_MODULES_META if m.get('is_game_menu')],
        'is_teacher_view': True,
        'menu_is_open': bool(getattr(setting, setting_field, True)) if setting_field else True,
    })


@login_required
def student_sorting_view(request):
    resp = _guard_games_semester(request, is_teacher=False)
    if resp:
        return resp
    setting = SystemSetting.get()
    if not setting.sorting_menu_open and request.user.is_student_role:
        messages.warning(request, 'ขณะนี้ผู้ดูแลปิดเมนูกิจกรรมเรียงลำดับชั่วคราว')
        return redirect('core:student_dashboard')

    cur_yr = (request.user.academic_year if request.user.is_student_role else '') or get_current_academic_year()
    cur_sem = get_current_semester()
    activities = SortingActivity.objects.filter(academic_year=cur_yr, semester=cur_sem, is_active=True)
    act_id = (request.GET.get('activity_id') or '').strip()
    if act_id.isdigit():
        current_activity = activities.filter(pk=int(act_id)).first()
        if request.user.is_student_role and current_activity:
            save_user_ui_preferences(request.user, {'sorting_activity_id': current_activity.id})
    elif request.user.is_student_role:
        saved_sid = get_user_ui_preferences(request.user).get('sorting_activity_id')
        current_activity = activities.filter(pk=saved_sid).first() if saved_sid else None
        if current_activity is None:
            current_activity = activities.first()
    else:
        current_activity = activities.first()

    initial_nums = []
    expected_steps = []
    my_session_rounds = []
    my_cumulative_score = 0.0
    my_next_round_no = 1
    broadcast_state = {}

    student_in_exam = False
    if current_activity:
        initial_nums = current_activity.get_numbers_list()
        expected_steps = build_sorting_steps(initial_nums, current_activity.mode)
        st_grade = request.user.classroom.grade_level if request.user.classroom_id else ''
        student_in_exam = bool(
            current_activity.is_exam_mode
            and room_matches_sorting_filter(request.user.room_code, st_grade, current_activity.broadcast_room_code)
        )
        my_session_rounds = list(
            SortingScore.objects.filter(
                activity=current_activity,
                student=request.user,
                session_no=current_activity.session_no,
                status='completed',
            ).order_by('play_round_no', 'id')
        )
        if my_session_rounds:
            last_r = my_session_rounds[-1]
            my_cumulative_score = round(max(float(last_r.cumulative_score or 0.0), float(last_r.score or 0.0)), 2)
            my_next_round_no = len(my_session_rounds) + 1
        broadcast_state = {
            'session_no': current_activity.session_no,
            'broadcast_seq': current_activity.broadcast_seq,
            'broadcast_sort': current_activity.broadcast_sort,
            'broadcast_order': current_activity.broadcast_order,
            'broadcast_unit': current_activity.broadcast_unit,
            'broadcast_room_code': current_activity.broadcast_room_code,
            'is_exam_mode': current_activity.is_exam_mode,
            'student_in_exam': student_in_exam,
        }

    my_history = SortingScore.objects.filter(
        student=request.user, status='completed'
    ).select_related('activity').order_by('-created_at')[:15]

    top_scores = []
    if current_activity:
        qs_top = SortingScore.objects.filter(
            activity=current_activity, status='completed'
        ).select_related('student')
        if request.user.is_student_role:
            qs_top = qs_top.filter(student=request.user)
        top_scores = qs_top.order_by('-cumulative_score', '-score', 'time_used')[:6 if request.user.is_student_role else 10]

    return render(request, 'games/student_sorting.html', {
        'activities': activities,
        'current_activity': current_activity,
        'student_in_exam': student_in_exam,
        'initial_nums_json': json.dumps(initial_nums),
        'expected_steps_json': json.dumps(expected_steps),
        'my_session_rounds': my_session_rounds,
        'my_cumulative_score': my_cumulative_score,
        'my_next_round_no': my_next_round_no,
        'broadcast_state_json': json.dumps(broadcast_state),
        'my_history': my_history,
        'top_scores': top_scores,
    })


@login_required
@require_POST
def api_sorting_heartbeat(request, activity_id):
    """แจ้งสถานะออนไลน์ของนักเรียนในกิจกรรม Sorting และรับคำสั่ง PLAY จากครูแบบ Real-time"""
    activity = get_object_or_404(SortingActivity, pk=activity_id)
    if request.user.is_student_role:
        sess_no = activity.session_no
        playing = SortingScore.objects.filter(
            activity=activity, student=request.user, session_no=sess_no, status='playing'
        ).first()
        if playing:
            playing.save(update_fields=['updated_at'])
        else:
            online_obj = SortingScore.objects.filter(
                activity=activity, student=request.user, session_no=sess_no, status='online'
            ).first()
            if online_obj:
                online_obj.save(update_fields=['updated_at'])
            else:
                SortingScore.objects.create(
                    activity=activity,
                    student=request.user,
                    session_no=sess_no,
                    status='online',
                    total_rounds=activity.unit_count,
                    current_round=0,
                    is_exam_mode=activity.is_exam_mode,
                )

    st_grade = request.user.classroom.grade_level if request.user.classroom_id else ''
    student_in_exam = bool(
        activity.is_exam_mode
        and room_matches_sorting_filter(request.user.room_code, st_grade, activity.broadcast_room_code)
    )

    return JsonResponse({
        'ok': True,
        'session_no': activity.session_no,
        'broadcast_seq': activity.broadcast_seq,
        'broadcast_sort': activity.broadcast_sort,
        'broadcast_order': activity.broadcast_order,
        'broadcast_unit': activity.broadcast_unit,
        'broadcast_room_code': activity.broadcast_room_code,
        'is_exam_mode': activity.is_exam_mode,
        'student_in_exam': student_in_exam,
        'student_room_code': request.user.room_code or '',
        'student_grade_level': st_grade,
    })


@login_required
@require_POST
def api_sorting_progress(request, activity_id):
    """รับอัปเดตสถานะความคืบหน้าสดขณะนักเรียนกำลังเรียงลำดับแต่ละรอบ (เหมือน PROGRESS ใน Form1.cs)"""
    activity = get_object_or_404(SortingActivity, pk=activity_id)
    cur_round = _safe_int(request.POST.get('current_round'), 1, min_val=1)
    total_rounds = _safe_int(request.POST.get('total_rounds'), activity.unit_count, min_val=1)
    wrong_attempts = _safe_int(request.POST.get('attempts'), 0, min_val=0)
    time_used = _safe_float(request.POST.get('time_used'), 0.0, min_val=0.0)
    sess_no = _safe_int(request.POST.get('session_no'), activity.session_no or 1, min_val=1)
    algo_detail = (request.POST.get('algorithm_detail') or '').strip()

    SortingScore.objects.filter(
        activity=activity, student=request.user, session_no=sess_no, status='online'
    ).delete()

    prog = SortingScore.objects.filter(
        activity=activity, student=request.user, session_no=sess_no, status='playing'
    ).first()
    if not prog:
        prog = SortingScore.objects.create(
            activity=activity,
            student=request.user,
            session_no=sess_no,
            status='playing',
            current_round=cur_round,
            total_rounds=total_rounds,
            attempts=wrong_attempts,
            time_used=time_used,
            algorithm_detail=algo_detail,
            is_exam_mode=activity.is_exam_mode,
        )
    else:
        prog.current_round = cur_round
        prog.total_rounds = total_rounds
        prog.attempts = wrong_attempts
        prog.time_used = time_used
        if algo_detail:
            prog.algorithm_detail = algo_detail
        prog.save(update_fields=['current_round', 'total_rounds', 'attempts', 'time_used', 'algorithm_detail', 'updated_at'])

    return JsonResponse({'ok': True, 'session_no': sess_no})


@login_required
@require_POST
def api_sorting_submit(request, activity_id):
    """บันทึกคะแนนเมื่อนักเรียนเรียงลำดับจบรอบ (รองรับคะแนนสะสมและประวัติทีละรอบเหมือน Form1.cs)"""
    activity = get_object_or_404(SortingActivity, pk=activity_id, is_active=True)
    right_rounds = _safe_int(request.POST.get('right_rounds'), activity.unit_count, min_val=0)
    wrong_attempts = _safe_int(request.POST.get('attempts'), 0, min_val=0)
    time_used = _safe_float(request.POST.get('time_used'), 0.0, min_val=0.0)
    unit_count = _safe_int(request.POST.get('unit_count'), activity.unit_count, min_val=4, max_val=10)
    sess_no = _safe_int(request.POST.get('session_no'), activity.session_no or 1, min_val=1)
    sort_type = (request.POST.get('sort_type') or '').strip()
    sort_order = (request.POST.get('sort_order') or '').strip()
    passed_count = _safe_int(request.POST.get('passed_count'), unit_count, min_val=0)

    final_score = calculate_sorting_score(right_rounds, wrong_attempts, time_used, unit_count)
    prev_qs = SortingScore.objects.filter(
        activity=activity, student=request.user, session_no=sess_no, status='completed'
    )
    play_round_no = prev_qs.count() + 1
    prev_total = prev_qs.aggregate(s=Sum('score'))['s'] or 0.0
    cumulative_score = round(float(prev_total) + float(final_score), 2)

    s_code, o_code = _sorting_short_code(sort_type or activity.mode, sort_order)
    algo_detail = (request.POST.get('algorithm_detail') or '').strip()
    if not algo_detail:
        algo_detail = (
            f'{play_round_no} {s_code} {unit_count} ({passed_count}) {o_code} : '
            f'ถูก {right_rounds} ผิด {wrong_attempts} เวลา {int(round(time_used))} = {final_score:g} คะแนน'
        )

    SortingScore.objects.filter(
        activity=activity, student=request.user, session_no=sess_no, status__in=['playing', 'online']
    ).delete()
    sc = SortingScore.objects.create(
        activity=activity,
        student=request.user,
        session_no=sess_no,
        play_round_no=play_round_no,
        score=final_score,
        cumulative_score=cumulative_score,
        time_used=round(time_used, 2),
        attempts=wrong_attempts,
        right_rounds=right_rounds,
        current_round=right_rounds,
        total_rounds=unit_count,
        status='completed',
        algorithm_detail=algo_detail[:100],
        is_exam_mode=activity.is_exam_mode,
    )
    return JsonResponse({
        'ok': True,
        'score': sc.score,
        'cumulative_score': sc.cumulative_score,
        'play_round_no': sc.play_round_no,
        'time_used': sc.time_used,
        'attempts': sc.attempts,
        'right_rounds': sc.right_rounds,
        'algorithm_detail': sc.algorithm_detail,
        'is_exam_mode': sc.is_exam_mode,
        'session_no': sc.session_no,
    })


@teacher_required
@require_POST
def api_sorting_broadcast_play(request, activity_id):
    """คำสั่ง PLAY จากผู้ดูแล -> เปิดรอบสอบใหม่ทันทีตามห้อง/ระดับชั้นที่เลือก และสร้างบันทึกสถิติรอบสอบ"""
    activity = get_object_or_404(SortingActivity, pk=activity_id)
    sort_type = (request.POST.get('sort_type') or 'bubble').strip().lower()
    if sort_type not in ('bubble', 'selection', 'insertion'):
        sort_type = 'bubble'
    sort_order = (request.POST.get('sort_order') or 'asc').strip().lower()
    if sort_order not in ('asc', 'desc'):
        sort_order = 'asc'
    unit_val = _safe_int(request.POST.get('unit_count'), 7)
    if unit_val < 4 or unit_val > 10:
        unit_val = 7
    room_code = normalize_sorting_room_filter(request.POST.get('room_code'))

    # ปิดบันทึกรอบสอบที่กำลังค้างอยู่เดิมก่อนเริ่มรอบใหม่
    if activity.exam_records.filter(status=SortingExamRecord.STATUS_ACTIVE).exists():
        finalize_sorting_exam_record(activity, room_filter=activity.broadcast_room_code or '', teacher_user=request.user, status=SortingExamRecord.STATUS_FINISHED)

    activity.broadcast_sort = sort_type
    activity.broadcast_order = sort_order
    activity.broadcast_unit = unit_val
    activity.broadcast_room_code = room_code
    activity.broadcast_seq = int(activity.broadcast_seq or 0) + 1
    activity.session_no = int(activity.session_no or 1) + 1
    activity.mode = f'{sort_type}_{sort_order}'
    if unit_val >= 5:
        activity.unit_count = unit_val
    activity.is_exam_mode = True
    activity.exam_closed_rewarded = False
    activity.save()

    sort_label = {
        'bubble': 'Bubble Sort (การเรียงแบบฟองสบู่)',
        'selection': 'Selection Sort (การเรียงแบบเลือก)',
        'insertion': 'Insertion Sort (การเรียงแบบแทรก)',
    }[sort_type]
    order_label = 'น้อย >> มาก' if sort_order == 'asc' else 'มาก >> น้อย'
    unit_label = 'สุ่ม (5-9 ตัว)' if unit_val == 4 else f'{unit_val} ตัว'
    room_label = get_sorting_room_filter_label(room_code)

    exam_rec = SortingExamRecord.objects.create(
        activity=activity,
        session_no=activity.session_no,
        title=f'รอบสอบ #{activity.session_no}: {sort_label} ({order_label})',
        room_filter=room_code,
        room_label=room_label,
        sort_type=sort_type,
        sort_order=sort_order,
        unit_count=unit_val,
        status=SortingExamRecord.STATUS_ACTIVE,
        created_by=request.user,
    )

    return JsonResponse({
        'ok': True,
        'broadcast_seq': activity.broadcast_seq,
        'session_no': activity.session_no,
        'exam_record_id': exam_rec.id,
        'is_exam_mode': activity.is_exam_mode,
        'summary_text': f'ส่งคำสั่ง PLAY: {sort_label} ({order_label}, {unit_label}) ไปยัง {room_label} สำเร็จ!',
    })


@login_required
def api_sorting_live_board(request, activity_id):
    """คืนค่าข้อมูลผู้เล่นทุกคนและตารางอันดับคะแนนสะสม Real-time สำหรับหน้าจอควบคุมครู (Form2.cs)"""
    activity = get_object_or_404(SortingActivity, pk=activity_id)
    room_filter = request.GET.get('room', '')
    session_no = request.GET.get('session_no')
    data = _build_sorting_live_data(activity, room_filter=room_filter, session_no=session_no)
    data['ok'] = True
    return JsonResponse(data)


@teacher_required
def api_sorting_student_history(request, activity_id, student_id):
    """คืนประวัติการเรียงทุกรอบของนักเรียนที่เลือกในเซสชันปัจจุบัน (listBox3 ใน Form2.cs)"""
    activity = get_object_or_404(SortingActivity, pk=activity_id)
    student = get_object_or_404(User, pk=student_id)
    sess_no = _safe_int(request.GET.get('session_no'), activity.session_no or 1, min_val=1)
    rounds = list(
        SortingScore.objects.filter(
            activity=activity, student=student, session_no=sess_no, status='completed'
        ).order_by('play_round_no', 'id')
    )
    cum = round(max([max(float(r.cumulative_score or 0.0), float(r.score or 0.0)) for r in rounds], default=0.0), 2)
    return JsonResponse({
        'ok': True,
        'session_no': sess_no,
        'student': {
            'id': student.pk,
            'student_id': student.student_id or student.username,
            'name': student.get_full_name(),
            'room': student.room_display,
            'number': student.class_number,
            'avatar': student.avatar_url,
            'initial': student.avatar_initial,
        },
        'cumulative_score': cum,
        'rounds': [
            {
                'play_round_no': r.play_round_no,
                'detail': r.algorithm_detail or f'รอบที่ {r.play_round_no}',
                'score': round(r.score, 2),
                'cumulative_score': round(max(float(r.cumulative_score or 0.0), float(r.score or 0.0)), 2),
                'time_used': r.time_used,
                'attempts': r.attempts,
                'right_rounds': r.right_rounds,
                'created_at': r.created_at.strftime('%H:%M:%S'),
            }
            for r in rounds
        ],
    })


@teacher_required
def teacher_sorting_export_csv_view(request, activity_id):
    """Export ผลคะแนนกิจกรรมเรียงลำดับเป็น CSV (UTF-8 BOM เหมือนปุ่ม Export ใน Form2.cs)"""
    resp = _guard_games_semester(request, is_teacher=True)
    if resp:
        return resp
    activity = get_object_or_404(SortingActivity, pk=activity_id)
    room_filter = normalize_sorting_room_filter(request.GET.get('room', ''))
    data = _build_sorting_live_data(activity, room_filter=room_filter)
    room_tag = room_filter.replace(':', '_') if room_filter else 'all'

    response = HttpResponse(content_type='text/csv; charset=utf-8-sig')
    response['Content-Disposition'] = f'attachment; filename="DSBasicSorting_Act{activity.id}_Session{data["session_no"]}_{room_tag}.csv"'
    response.write('\ufeff')
    writer = csv.writer(response)
    writer.writerow(['อันดับ', 'ห้อง', 'เลขที่', 'รหัสประจำตัว', 'ชื่อ-นามสกุล', 'จำนวนรอบที่เล่น', 'รายละเอียดรอบล่าสุด', 'จำนวนที่ผิดล่าสุด', 'เวลาล่าสุด(วินาที)', 'คะแนนสะสมรวม'])
    for item in data['leaderboard']:
        writer.writerow([
            item['rank'],
            item['room'],
            item['number'],
            item['student_id'],
            item['name'],
            item['play_round_no'],
            item['algorithm_detail'],
            item['attempts'],
            item['time_used'],
            item['cumulative_score'],
        ])
    return response


@login_required
def student_bingo_list_view(request):
    resp = _guard_games_semester(request, is_teacher=False)
    if resp:
        return resp
    setting = SystemSetting.get()
    if not setting.bingo_menu_open and request.user.is_student_role:
        messages.warning(request, 'ขณะนี้ผู้ดูแลปิดเมนูเกม Bingo ชั่วคราว')
        return redirect('core:student_dashboard')

    cur_yr = (request.user.academic_year if request.user.is_student_role else '') or get_current_academic_year()
    cur_sem = get_current_semester()
    rooms = list(
        BingoRoom.objects.filter(academic_year=cur_yr, semester=cur_sem)
        .exclude(status=BingoRoom.STATUS_CLOSED)
        .order_by('-created_at')
    )
    my_room_code = normalize_bingo_room_filter(request.user.room_code or '01')
    my_card_room_ids = set(
        BingoCard.objects.filter(student=request.user, room__in=rooms).values_list('room_id', flat=True)
    )
    for r in rooms:
        r.my_has_card = r.id in my_card_room_ids
        r.my_is_locked_out = (not r.my_has_card) and get_effective_drawn_qs(r, my_room_code).exists()
    return render(request, 'games/student_bingo_list.html', {'rooms': rooms})


@login_required
def student_bingo_play_view(request, room_id):
    resp = _guard_games_semester(request, is_teacher=False)
    if resp:
        return resp
    room = get_object_or_404(BingoRoom, pk=room_id)
    card = BingoCard.objects.filter(room=room, student=request.user).first()
    mn, mx = room.get_min_max_range()
    corners, centers, special_indices = room.get_corner_and_center_indices()

    my_room_code = normalize_bingo_room_filter(request.user.room_code or '01')
    has_drawn_for_my_room = get_effective_drawn_qs(room, my_room_code).exists()

    if request.method == 'POST':
        action = request.POST.get('action')
        if action in ('auto_create_card', 'manual_create_card'):
            if has_drawn_for_my_room:
                if card:
                    messages.warning(request, 'เกมเริ่มออกเลขไปแล้ว ไม่สามารถเปลี่ยนตาราง Bingo ได้')
                else:
                    messages.warning(request, 'เกมเริ่มออกเลขตัวแรกไปแล้ว คุณไม่ได้สร้างตารางก่อนเริ่มเกม จึงถือว่าไม่ได้เข้าร่วมในรอบนี้')
                return redirect('core:student_bingo_play', room_id=room.id)
            try:
                if action == 'manual_create_card':
                    raw_vals = request.POST.getlist('cell_num')
                    custom_nums = [int(v) for v in raw_vals if str(v).strip()]
                    grid = generate_student_bingo_grid(room, custom_numbers=custom_nums)
                else:
                    grid = generate_student_bingo_grid(room)

                BingoCard.objects.update_or_create(
                    room=room,
                    student=request.user,
                    defaults={'card_data': json.dumps(grid), 'is_locked': True}
                )
                messages.success(request, f'บันทึกตาราง Bingo ขนาด {room.size}×{room.size} เรียบร้อยแล้ว!')
            except Exception as ex:
                messages.error(request, f'ไม่สามารถสร้างตารางได้: {ex}')
            return redirect('core:student_bingo_play', room_id=room.id)

    grid_numbers = card.get_grid_list() if card else [None] * (room.size * room.size)
    pool_numbers = list(range(mn, mx + 1))
    drawn_list, _ = get_effective_drawn_list_and_set(room, my_room_code)
    winners = room.winners.select_related('student').order_by('rank_order')
    my_win = room.winners.filter(student=request.user).first()
    my_room_winners = winners.filter(student__room_code=my_room_code).order_by('room_rank_order', 'won_at')

    winners_by_room_dict = {}
    for w in winners:
        rc = w.room_code or w.student.room_code or '99'
        r_label = w.student.room_display
        winners_by_room_dict.setdefault((int(rc) if rc.isdigit() else 99, r_label), []).append(w)
    winners_by_room = [(k[1], v) for k, v in sorted(winners_by_room_dict.items(), key=lambda x: x[0])]

    is_my_pick_turn = bool(
        card and room.allow_student_pick and room.active_picker_student_id == request.user.id
    )
    my_valid_pick_numbers = get_valid_student_bingo_picks(room, request.user) if is_my_pick_turn else []
    active_picker_info = None
    if room.active_picker_student_id and room.active_picker_student:
        ps = room.active_picker_student
        active_picker_info = {
            'id': ps.id,
            'name': ps.get_full_name(),
            'class_number': ps.class_number,
            'room_display': ps.room_display,
            'room_code': ps.room_code,
        }

    return render(request, 'games/student_bingo_play.html', {
        'room': room,
        'card': card,
        'has_drawn_for_my_room': has_drawn_for_my_room,
        'is_locked_out': (not card) and has_drawn_for_my_room,
        'my_room_code': my_room_code,
        'grid_numbers': grid_numbers,
        'grid_json': json.dumps(grid_numbers),
        'pool_numbers': pool_numbers,
        'pool_json': json.dumps(pool_numbers),
        'drawn_json': json.dumps(drawn_list),
        'drawn_scope_json': json.dumps(_build_bingo_drawn_scope_map(room, my_room_code)),
        'corners_json': json.dumps(sorted(list(corners))),
        'centers_json': json.dumps(sorted(list(centers))),
        'min_num': mn,
        'max_num': mx,
        'total_cells': room.size * room.size,
        'winners': winners,
        'my_win': my_win,
        'my_room_winners': my_room_winners,
        'winners_by_room': winners_by_room,
        'is_my_pick_turn': is_my_pick_turn,
        'active_picker_accepted': bool(room.active_picker_accepted) if is_my_pick_turn else False,
        'my_valid_pick_numbers_json': json.dumps(my_valid_pick_numbers),
        'active_picker': active_picker_info,
    })


def _build_bingo_drawn_scope_map(room, room_filter):
    """คืน dict {str(number): 'all' | 'room'} สำหรับแยกสีเลขที่ออกทั้งระดับ (เขียว) vs เฉพาะห้อง (เหลือง)"""
    scope_map = {}
    for d in get_effective_drawn_qs(room, room_filter):
        key = str(d.number)
        norm = normalize_bingo_room_filter(d.target_room_code)
        if norm == 'all':
            scope_map[key] = 'all'
        elif key not in scope_map:
            scope_map[key] = 'room'
    return scope_map


def _build_bingo_readiness_data(room, selected_room_filter='all'):
    """สรุปความพร้อมการสร้างตาราง Bingo แยกตามห้องเรียนและรายชื่อนักเรียนที่สร้าง/ยังไม่สร้าง"""
    rf = normalize_bingo_room_filter(selected_room_filter)
    st_qs = User.objects.filter(
        role=User.ROLE_STUDENT,
        is_active=True,
        academic_year=room.academic_year,
    ).select_related('classroom').order_by('room_code', 'class_number', 'student_id')
    if room.classroom_id:
        target_rc = normalize_bingo_room_filter(room.classroom.code)
        st_qs = st_qs.filter(room_code=target_rc)
    if room.group_filter:
        st_qs = st_qs.filter(group_name__iexact=room.group_filter)

    students = list(st_qs)
    card_student_ids = set(room.cards.values_list('student_id', flat=True))

    all_drawn_rows = list(room.drawn_numbers.values_list('target_room_code', flat=True))
    all_drawn_count = sum(1 for t_rc in all_drawn_rows if normalize_bingo_room_filter(t_rc) == 'all')
    room_own_drawn = {}
    for t_rc in all_drawn_rows:
        norm = normalize_bingo_room_filter(t_rc)
        room_own_drawn[norm] = room_own_drawn.get(norm, 0) + 1

    created_by_rc = {}
    missing_by_rc = {}
    for st in students:
        rc = normalize_bingo_room_filter(st.room_code or '01')
        item = {
            'id': st.id,
            'class_number': st.class_number,
            'name': st.get_full_name(),
            'room_display': st.room_display,
            'room_code': rc,
        }
        if st.id in card_student_ids:
            created_by_rc.setdefault(rc, []).append(item)
        else:
            missing_by_rc.setdefault(rc, []).append(item)

    all_created = []
    all_missing = []
    by_room_map = {}

    room_codes = sorted(
        set(created_by_rc.keys()) | set(missing_by_rc.keys()) | {
            normalize_bingo_room_filter(c.code) for c in get_semester_classrooms(room.semester)
        },
        key=lambda x: (0, int(x)) if x.isdigit() else (1, x),
    )
    for rc in room_codes:
        c_list = created_by_rc.get(rc, [])
        m_list = missing_by_rc.get(rc, [])
        all_created.extend(c_list)
        all_missing.extend(m_list)
        total = len(c_list) + len(m_list)
        c_cnt = len(c_list)
        m_cnt = len(m_list)
        pct = round((c_cnt * 100.0 / total), 1) if total else 0.0
        has_drawn = (all_drawn_count > 0) or (room_own_drawn.get(rc, 0) > 0)
        by_room_map[rc] = {
            'total_students': total,
            'created_count': c_cnt,
            'missing_count': m_cnt,
            'percent': pct,
            'is_complete': (total > 0 and m_cnt == 0),
            'has_drawn': has_drawn,
        }

    total_all = len(all_created) + len(all_missing)
    c_all = len(all_created)
    m_all = len(all_missing)
    by_room_map['all'] = {
        'total_students': total_all,
        'created_count': c_all,
        'missing_count': m_all,
        'percent': round((c_all * 100.0 / total_all), 1) if total_all else 0.0,
        'is_complete': (total_all > 0 and m_all == 0),
        'has_drawn': all_drawn_count > 0 or len(all_drawn_rows) > 0,
    }

    if rf == 'all':
        scope_meta = by_room_map['all']
        scope_created = all_created
        scope_missing = all_missing
        # For 'all' scope, check if there is at least one 'all' draw specifically
        scope_has_drawn = all_drawn_count > 0
    else:
        scope_meta = by_room_map.get(rf, {
            'total_students': 0,
            'created_count': 0,
            'missing_count': 0,
            'percent': 0.0,
            'is_complete': False,
            'has_drawn': all_drawn_count > 0 or room_own_drawn.get(rf, 0) > 0,
        })
        scope_created = created_by_rc.get(rf, [])
        scope_missing = missing_by_rc.get(rf, [])
        scope_has_drawn = scope_meta['has_drawn']

    scope_readiness = {
        'room_code': rf,
        'room_label': get_bingo_room_label(rf),
        'total_students': scope_meta['total_students'],
        'created_count': scope_meta['created_count'],
        'missing_count': scope_meta['missing_count'],
        'percent': scope_meta['percent'],
        'is_complete': scope_meta['is_complete'],
        'has_drawn': scope_has_drawn,
        'created_students': scope_created,
        'missing_students': scope_missing,
    }
    return by_room_map, scope_readiness


def _build_bingo_drawn_by_room(room, readiness_by_room=None):
    """สรุปรายการตัวเลขที่ออกไปแล้วและสถานะความพร้อมสร้างตารางแยกตาม 'ทั้งระดับ (all)' และแต่ละห้องเรียน"""
    if readiness_by_room is None:
        readiness_by_room, _ = _build_bingo_readiness_data(room, 'all')

    all_drawn = list(room.drawn_numbers.order_by('created_at', 'id').values_list('target_room_code', 'number'))
    own_map = {}
    for t_rc, num in all_drawn:
        norm = normalize_bingo_room_filter(t_rc)
        own_map.setdefault(norm, []).append(num)

    cards_by_rc = {}
    for c_rc, c_cnt in room.cards.values('student__room_code').annotate(cnt=Count('id')).values_list('student__room_code', 'cnt'):
        cards_by_rc[normalize_bingo_room_filter(c_rc or '01')] = c_cnt

    winners_by_rc = {}
    for w_rc, w_cnt in room.winners.values('room_code').annotate(cnt=Count('id')).values_list('room_code', 'cnt'):
        winners_by_rc[normalize_bingo_room_filter(w_rc or '01')] = w_cnt

    all_nums = own_map.get('all', [])
    all_set = set(all_nums)
    all_rd = readiness_by_room.get('all', {})
    summary = [{
        'room_code': 'all',
        'room_label': 'ทุกห้องพร้อมกัน',
        'own_numbers': all_nums,
        'effective_numbers': all_nums,
        'effective_items': [{'number': n, 'scope': 'all'} for n in all_nums],
        'drawn_count': len(all_nums),
        'cards_count': room.cards.count(),
        'winners_count': room.winners.count(),
        'total_students': all_rd.get('total_students', 0),
        'created_count': all_rd.get('created_count', room.cards.count()),
        'missing_count': all_rd.get('missing_count', 0),
        'readiness_percent': all_rd.get('percent', 0.0),
        'is_complete': all_rd.get('is_complete', False),
        'has_drawn': len(all_nums) > 0,
    }]
    for c in get_semester_classrooms(room.semester).order_by('code'):
        rc = normalize_bingo_room_filter(c.code)
        own = own_map.get(rc, [])
        eff, _ = get_effective_drawn_list_and_set(room, rc)
        rd = readiness_by_room.get(rc, {})
        summary.append({
            'room_code': rc,
            'room_label': c.name,
            'own_numbers': own,
            'effective_numbers': eff,
            'effective_items': [{'number': n, 'scope': ('all' if n in all_set else 'room')} for n in eff],
            'drawn_count': len(eff),
            'own_count': len(own),
            'cards_count': cards_by_rc.get(rc, 0),
            'winners_count': winners_by_rc.get(rc, 0),
            'total_students': rd.get('total_students', 0),
            'created_count': rd.get('created_count', cards_by_rc.get(rc, 0)),
            'missing_count': rd.get('missing_count', 0),
            'readiness_percent': rd.get('percent', 0.0),
            'is_complete': rd.get('is_complete', False),
            'has_drawn': len(eff) > 0,
        })
    return summary


@login_required
def api_bingo_state(request, room_id):
    room = get_object_or_404(BingoRoom, pk=room_id)
    raw_rf = request.GET.get('room_filter')
    if raw_rf:
        rf = normalize_bingo_room_filter(raw_rf)
        if not request.user.is_student_role:
            save_user_ui_preferences(request.user, {f'bingo_room_filter_{room.id}': rf})
    elif request.user.is_student_role:
        rf = normalize_bingo_room_filter(request.user.room_code or '01')
    elif room.classroom:
        rf = normalize_bingo_room_filter(room.classroom.code)
    else:
        saved_bf = get_user_ui_preferences(request.user).get(f'bingo_room_filter_{room.id}')
        rf = normalize_bingo_room_filter(saved_bf) if saved_bf else 'all'

    drawn_qs = get_effective_drawn_qs(room, rf).select_related('drawn_by_student')
    drawn_nums, _ = get_effective_drawn_list_and_set(room, rf)
    last_drawn = drawn_qs.last()

    cards_count_in_scope = room.cards.count() if rf == 'all' else room.cards.filter(student__room_code=rf).count()
    drawn_history = []
    for idx, d in enumerate(drawn_qs, start=1):
        elig = d.eligible_cards_count
        hits = d.hit_count
        pct = round((hits * 100.0 / elig), 1) if elig else 0.0
        drawn_history.append({
            'order': idx,
            'number': d.number,
            'target_room_code': d.target_room_code,
            'target_room_label': get_bingo_room_label(d.target_room_code),
            'mode_display': d.get_drawn_by_mode_display(),
            'picker': d.drawn_by_student.get_full_name() if d.drawn_by_student else '',
            'hit_count': hits,
            'eligible_cards_count': elig,
            'hit_percent': pct,
            'time': d.created_at.strftime('%H:%M:%S'),
        })

    latest_hit_stats = compute_bingo_number_hits(room, last_drawn.number, rf) if last_drawn else None

    winners_qs = room.winners.select_related('student', 'student__classroom').order_by('rank_order')
    if rf != 'all':
        winners_qs_filtered = winners_qs.filter(room_code=rf)
    else:
        winners_qs_filtered = winners_qs

    winners = []
    grouped = {}
    for w in winners_qs_filtered:
        r_label = w.student.room_display
        rc = w.room_code or w.student.room_code or '99'
        item = {
            'rank': w.rank_order,
            'room_rank': w.room_rank_order,
            'student_id': w.student.student_id or w.student.username,
            'name': w.student.get_full_name(),
            'room': r_label,
            'room_code': rc,
            'avatar': w.student.avatar_url,
            'initial': w.student.avatar_initial,
            'pattern': w.win_pattern,
            'winning_number': w.winning_number,
            'score_awarded': w.score_awarded,
            'won_at': w.won_at.strftime('%H:%M:%S'),
        }
        winners.append(item)
        grouped.setdefault((int(rc) if rc.isdigit() else 99, r_label), []).append(item)

    winners_by_room = {k[1]: v for k, v in sorted(grouped.items(), key=lambda x: x[0])}

    student_has_card = BingoCard.objects.filter(room=room, student=request.user).exists()
    is_my_pick_turn = bool(
        room.allow_student_pick and room.active_picker_student_id == request.user.id
        and student_has_card
    )
    my_valid_pick_numbers = get_valid_student_bingo_picks(room, request.user) if is_my_pick_turn else []
    active_picker_payload = None
    if room.active_picker_student_id and room.active_picker_student:
        ps = room.active_picker_student
        active_picker_payload = {
            'id': ps.id,
            'student_id': ps.student_id or ps.username,
            'name': ps.get_full_name(),
            'class_number': ps.class_number,
            'room_display': ps.room_display,
            'room_code': room.active_picker_room_code or ps.room_code,
            'accepted': bool(room.active_picker_accepted),
        }

    if request.user.is_student_role:
        scope_readiness = None
        drawn_by_room_data = []
        picker_candidates = []
    else:
        readiness_by_room, scope_readiness = _build_bingo_readiness_data(room, rf)
        drawn_by_room_data = _build_bingo_drawn_by_room(room, readiness_by_room=readiness_by_room)
        picker_cards_qs = room.cards.select_related('student', 'student__classroom').order_by('student__room_code', 'student__class_number')
        if rf != 'all':
            picker_cards_qs = picker_cards_qs.filter(student__room_code=rf)
        picker_candidates = [
            {
                'id': c.student.id,
                'class_number': c.student.class_number,
                'name': c.student.get_full_name(),
                'room_code': normalize_bingo_room_filter(c.student.room_code or '01'),
                'room_display': c.student.room_display,
            }
            for c in picker_cards_qs
        ]

    return JsonResponse({
        'ok': True,
        'room_status': room.status,
        'draw_condition': room.draw_condition,
        'draw_condition_display': room.get_draw_condition_display(),
        'room_filter': rf,
        'room_filter_label': get_bingo_room_label(rf),
        'is_grade_wide': room.is_grade_wide,
        'continuous_play': room.continuous_play,
        'allow_student_pick': room.allow_student_pick,
        'active_picker': active_picker_payload,
        'picker_candidates': picker_candidates,
        'is_my_pick_turn': is_my_pick_turn,
        'student_has_card': student_has_card,
        'is_locked_out': (not student_has_card) and bool(drawn_nums),
        'has_drawn_in_scope': bool(drawn_nums),
        'active_picker_accepted': bool(room.active_picker_accepted) if is_my_pick_turn else False,
        'my_valid_pick_numbers': my_valid_pick_numbers,
        'last_picker_event': room.last_picker_event or '',
        'drawn_numbers': drawn_nums,
        'drawn_scope_map': _build_bingo_drawn_scope_map(room, rf),
        'drawn_history': drawn_history,
        'drawn_by_room': drawn_by_room_data,
        'scope_readiness': scope_readiness,
        'last_number': last_drawn.number if last_drawn else None,
        'last_mode': last_drawn.get_drawn_by_mode_display() if last_drawn else '',
        'last_picker': last_drawn.drawn_by_student.get_full_name() if (last_drawn and last_drawn.drawn_by_student) else '',
        'latest_hit_stats': latest_hit_stats,
        'cards_count': room.cards.count(),
        'cards_count_in_scope': cards_count_in_scope,
        'winners': winners,
        'winners_by_room': winners_by_room,
    })


@teacher_required
@require_POST
def api_bingo_draw(request, room_id):
    """ครูผู้สอนกดหมุนวงล้อสุ่มเลข Bingo (รองรับเลือกออกเลขรายห้องหรือทั้งระดับ + คืนสถิติจำนวนคนที่ได้รับเลข)"""
    room = get_object_or_404(BingoRoom, pk=room_id)
    mode = request.POST.get('mode', BingoDrawnNumber.MODE_NORMAL)
    manual_num = request.POST.get('number')
    req_condition = (request.POST.get('draw_condition') or '').strip()
    valid_conditions = {k for k, _ in BingoRoom._meta.get_field('draw_condition').choices}
    if req_condition in valid_conditions and req_condition != room.draw_condition:
        room.draw_condition = req_condition
        room.save(update_fields=['draw_condition'])
    target_room_code = normalize_bingo_room_filter(
        request.POST.get('target_room_code') or (room.classroom.code if room.classroom else 'all')
    )
    try:
        drawn_obj, new_winners = draw_next_bingo_number(
            room,
            mode=mode,
            chosen_number=int(manual_num) if (manual_num and manual_num.isdigit()) else None,
            teacher=request.user,
            target_room_code=target_room_code,
        )
        return JsonResponse({
            'ok': True,
            'number': drawn_obj.number,
            'draw_condition': room.draw_condition,
            'draw_condition_display': room.get_draw_condition_display(),
            'target_room_code': drawn_obj.target_room_code,
            'target_room_label': get_bingo_room_label(drawn_obj.target_room_code),
            'mode_display': drawn_obj.get_drawn_by_mode_display(),
            'hit_stats': getattr(drawn_obj, 'hit_stats', None),
            'new_winners': [
                {
                    'name': w.student.get_full_name(),
                    'student_id': w.student.student_id,
                    'room': w.student.room_display,
                    'room_rank': w.room_rank_order,
                    'pattern': w.win_pattern,
                    'score_awarded': w.score_awarded,
                }
                for w in new_winners
            ],
        })
    except Exception as ex:
        return JsonResponse({'ok': False, 'error': str(ex)}, status=400)


@teacher_required
@require_POST
def api_bingo_grant_picker(request, room_id):
    """ครูผู้สอนกดให้สิทธิ์นักเรียนเลขที่ X ในห้องที่เลือกเป็นผู้ออกเลขวงล้อ Bingo (หรือยกเลิกสิทธิ์)"""
    room = get_object_or_404(BingoRoom, pk=room_id)
    action = (request.POST.get('action') or 'grant').strip()
    if action == 'revoke':
        room.active_picker_student = None
        room.active_picker_room_code = ''
        room.active_picker_granted_at = None
        room.active_picker_accepted = False
        room.last_picker_event = 'ครูผู้สอนยกเลิกสิทธิ์การออกเลขแล้ว'
        room.save(update_fields=['active_picker_student', 'active_picker_room_code', 'active_picker_granted_at', 'active_picker_accepted', 'last_picker_event'])
        return JsonResponse({'ok': True, 'active_picker': None, 'last_picker_event': room.last_picker_event})

    student_pk = (request.POST.get('student_id') or '').strip()
    raw_rc = (request.POST.get('room_code') or '').strip()
    raw_no = (request.POST.get('class_number') or '').strip()

    student = None
    room_yr = (getattr(room, 'academic_year', '') or get_current_academic_year()).strip()
    if student_pk.isdigit():
        student = User.objects.filter(pk=int(student_pk), role=User.ROLE_STUDENT, academic_year=room_yr, is_active=True).first()
    elif raw_no.isdigit():
        st_qs = User.objects.filter(role=User.ROLE_STUDENT, academic_year=room_yr, is_active=True, class_number=int(raw_no))
        if raw_rc and raw_rc.lower() != 'all':
            norm_rc = raw_rc.zfill(2) if raw_rc.isdigit() else raw_rc
            st_qs = st_qs.filter(room_code=norm_rc)
        student = st_qs.filter(bingo_cards__room=room).first() or st_qs.first()

    if not student:
        return JsonResponse({'ok': False, 'error': 'ไม่พบนักเรียนตามเลขที่/ห้องที่ระบุ'}, status=404)

    if not BingoCard.objects.filter(room=room, student=student).exists():
        return JsonResponse(
            {'ok': False, 'error': f'{student.room_display} เลขที่ {student.class_number} {student.get_full_name()} ยังไม่ได้สร้างตาราง Bingo ในรอบนี้'},
            status=400,
        )

    st_rc = normalize_bingo_room_filter(student.room_code or '01')
    room.active_picker_student = student
    room.active_picker_room_code = st_rc
    room.active_picker_granted_at = timezone.now()
    room.active_picker_accepted = False
    room.last_picker_event = f'ครูให้สิทธิ์ {student.room_display} เลขที่ {student.class_number} {student.get_full_name()} เป็นผู้ออกเลข'
    if not room.allow_student_pick:
        room.allow_student_pick = True
    room.save(update_fields=[
        'active_picker_student', 'active_picker_room_code', 'active_picker_granted_at',
        'active_picker_accepted', 'last_picker_event', 'allow_student_pick',
    ])
    valid_nums = get_valid_student_bingo_picks(room, student)
    return JsonResponse({
        'ok': True,
        'active_picker': {
            'id': student.id,
            'student_id': student.student_id or student.username,
            'name': student.get_full_name(),
            'class_number': student.class_number,
            'room_display': student.room_display,
            'room_code': st_rc,
            'accepted': False,
        },
        'valid_pick_count': len(valid_nums),
        'last_picker_event': room.last_picker_event,
        'message': f'เปิดสิทธิ์ให้ {student.room_display} เลขที่ {student.class_number} ({student.get_full_name()}) ออกเลขแล้ว (เลขที่เลือกได้ {len(valid_nums)} เลข)',
    })


@login_required
@require_POST
def api_bingo_student_accept(request, room_id):
    """นักเรียนกดรับสิทธิ์ออกเลขหลังจากครูเลือกให้สิทธิ์ เพื่อปลดล็อกปุ่มเลือกเลขบนกระดาน"""
    room = get_object_or_404(BingoRoom, pk=room_id)
    if room.active_picker_student_id != request.user.id:
        return JsonResponse({'ok': False, 'error': 'ไม่พบสิทธิ์การออกเลขของคุณในรอบนี้'}, status=403)
    room.active_picker_accepted = True
    room.last_picker_event = f'{request.user.room_display} เลขที่ {request.user.class_number} {request.user.get_full_name()} กดรับสิทธิ์ออกเลขแล้ว'
    room.save(update_fields=['active_picker_accepted', 'last_picker_event'])
    valid_nums = get_valid_student_bingo_picks(room, request.user)
    return JsonResponse({
        'ok': True,
        'active_picker_accepted': True,
        'my_valid_pick_numbers': valid_nums,
        'last_picker_event': room.last_picker_event,
        'message': 'รับสิทธิ์ออกเลขเรียบร้อยแล้ว สามารถเลือกตัวเลขที่ต้องการได้ทันที',
    })


@login_required
@require_POST
def api_bingo_student_pick(request, room_id):
    """
    นักเรียนที่ได้รับสิทธิ์และกดรับสิทธิ์จากครูกดเลือกตัวเลขที่ต้องการให้ออก
    ผ่านระบบตรวจสอบเงื่อนไข:
    1) ต้องได้รับสิทธิ์และกดรับสิทธิ์แล้ว
    2) เลขต้องอยู่ในตารางของตนเองและยังไม่ถูกเปิด
    3) ต้องไม่ใช่ตำแหน่งมุมหรือตรงกลางตาราง
    4) จำลองการออกเลข (Simulation) หากทำให้ตัวเอง Bingo ทันที ระบบจะปฏิเสธ
    """
    room = get_object_or_404(BingoRoom, pk=room_id)
    if not room.allow_student_pick:
        return JsonResponse({'ok': False, 'error': 'ผู้ดูแลปิดโหมดให้นักเรียนเลือกตัวเลขในห้องนี้'}, status=400)
    if room.active_picker_student_id != request.user.id:
        return JsonResponse({'ok': False, 'error': 'ยังไม่ได้รับสิทธิ์ออกเลขในรอบนี้'}, status=403)
    if not room.active_picker_accepted:
        return JsonResponse({'ok': False, 'error': 'กรุณากดปุ่มรับสิทธิ์ออกเลขก่อนเลือกตัวเลข'}, status=403)

    chosen = request.POST.get('number')
    if not chosen or not str(chosen).lstrip('-').isdigit():
        return JsonResponse({'ok': False, 'error': 'กรุณาระบุตัวเลขที่ต้องการเลือก'}, status=400)

    st_rc = normalize_bingo_room_filter(room.active_picker_room_code or request.user.room_code or '01')
    try:
        drawn_obj, new_winners = draw_next_bingo_number(
            room,
            mode=BingoDrawnNumber.MODE_STUDENT,
            chosen_number=int(chosen),
            student=request.user,
            target_room_code=st_rc,
        )
        room.active_picker_student = None
        room.active_picker_room_code = ''
        room.active_picker_granted_at = None
        room.active_picker_accepted = False
        room.last_picker_event = f'{request.user.room_display} เลขที่ {request.user.class_number} {request.user.get_full_name()} ออกเลข {drawn_obj.number}'
        room.save(update_fields=['active_picker_student', 'active_picker_room_code', 'active_picker_granted_at', 'active_picker_accepted', 'last_picker_event'])
        return JsonResponse({
            'ok': True,
            'number': drawn_obj.number,
            'hit_stats': getattr(drawn_obj, 'hit_stats', None),
            'message': f'ออกหมายเลข {drawn_obj.number} ตามที่คุณเลือกเรียบร้อยแล้ว!',
            'new_winners': [w.student.get_full_name() for w in new_winners],
        })
    except Exception as ex:
        return JsonResponse({'ok': False, 'error': str(ex)}, status=400)


@login_required
@require_POST
def api_bingo_student_forfeit(request, room_id):
    """นักเรียนที่ได้รับสิทธิ์ออกเลขกดสละสิทธิ์เมื่อไม่มีตัวเลขที่เลือกได้ตามกติกา"""
    room = get_object_or_404(BingoRoom, pk=room_id)
    if room.active_picker_student_id != request.user.id:
        return JsonResponse({'ok': False, 'error': 'คุณไม่ได้อยู่ในสถานะผู้ได้รับสิทธิ์ออกเลข'}, status=403)
    room.active_picker_student = None
    room.active_picker_room_code = ''
    room.active_picker_granted_at = None
    room.active_picker_accepted = False
    room.last_picker_event = f'{request.user.room_display} เลขที่ {request.user.class_number} {request.user.get_full_name()} สละสิทธิ์การออกเลข'
    room.save(update_fields=['active_picker_student', 'active_picker_room_code', 'active_picker_granted_at', 'active_picker_accepted', 'last_picker_event'])
    return JsonResponse({
        'ok': True,
        'last_picker_event': room.last_picker_event,
        'message': 'สละสิทธิ์ออกเลขในรอบนี้เรียบร้อยแล้ว',
    })


@login_required
def student_lotto_view(request):
    resp = _guard_games_semester(request, is_teacher=False)
    if resp:
        return resp
    cur_yr = (request.user.academic_year if request.user.is_student_role else '') or get_current_academic_year()
    cur_sem = get_current_semester()
    my_wins = list(
        LottoResult.objects.filter(student=request.user, session__academic_year=cur_yr, session__semester=cur_sem, removed=False)
        .select_related('session')
        .order_by('-created_at', '-id')
    )
    my_lotto_count = len(my_wins)
    my_lotto_points = round(sum(float(w.points_awarded or 0.0) for w in my_wins if w.is_awarded), 2)
    return render(request, 'games/student_lotto.html', {
        'my_wins': my_wins,
        'my_lotto_count': my_lotto_count,
        'my_lotto_points': my_lotto_points,
    })


@teacher_required
def teacher_sorting_manage_view(request):
    resp = _guard_games_semester(request, is_teacher=True)
    if resp:
        return resp
    auto_close_expired_attendance_sessions()
    setting = SystemSetting.get()
    cur_yr = get_current_academic_year()
    cur_sem = get_current_semester()
    all_classrooms = list(get_semester_classrooms(cur_sem))
    all_room_codes_set = {c.code for c in all_classrooms}
    latest_att_room = get_latest_attendance_room_code()

    cur_yr = get_current_academic_year()
    cur_sem = get_current_semester()
    sort_prefs = get_user_ui_preferences(request.user)
    sort_room_key = f'sorting_manage_room_s{cur_sem}'
    sort_act_key = f'sorting_manage_activity_id_s{cur_sem}'

    params = request.POST if request.method == 'POST' else request.GET
    if params.get('room_all') == '1':
        room_filter = ''
        save_user_ui_preferences(request.user, {sort_room_key: 'all'})
    elif 'rooms' in params:
        picked_rooms = [r for r in params.getlist('rooms') if r.strip()]
        norm = normalize_sorting_room_filter(picked_rooms)
        norm_set = {c for c in norm.split(',') if c}
        room_filter = '' if (not norm or (all_room_codes_set and norm_set >= all_room_codes_set)) else norm
        save_user_ui_preferences(request.user, {sort_room_key: room_filter or 'all'})
    elif 'room' in params:
        raw_sr = (params.get('room') or '').strip()
        room_filter = '' if raw_sr.lower() == 'all' else normalize_sorting_room_filter(raw_sr)
        save_user_ui_preferences(request.user, {sort_room_key: room_filter or 'all'})
    elif sort_prefs.get(sort_room_key):
        saved_sr = str(sort_prefs.get(sort_room_key)).strip()
        room_filter = '' if saved_sr.lower() == 'all' else normalize_sorting_room_filter(saved_sr)
    else:
        room_filter = latest_att_room

    def _sort_redir(aid=None, force_room=None):
        rf_val = room_filter if force_room is None else force_room
        qs_parts = []
        if aid:
            qs_parts.append(f'activity_id={aid}')
        if rf_val:
            qs_parts.append(f'room={rf_val}')
        else:
            qs_parts.append('room=all')
        qs = '?' + '&'.join(qs_parts)
        return redirect(f'/teacher/sorting/{qs}')

    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'toggle_main_menu':
            setting.sorting_menu_open = not setting.sorting_menu_open
            setting.save(update_fields=['sorting_menu_open'])
            status_txt = 'เปิด' if setting.sorting_menu_open else 'ปิด'
            messages.success(request, f'{status_txt}เมนูกิจกรรมเรียงลำดับสำหรับนักเรียนเรียบร้อยแล้ว')
            return _sort_redir(request.POST.get('activity_id'))

        elif action == 'create_activity':
            act = SortingActivity.objects.create(
                title=(request.POST.get('title') or 'กิจกรรมเรียงลำดับข้อมูล').strip(),
                academic_year=get_current_academic_year(),
                semester=get_current_semester(),
                dataset=(request.POST.get('dataset') or '').strip(),
                unit_count=_safe_int(request.POST.get('unit_count'), 7, min_val=4, max_val=10),
                mode=request.POST.get('mode', SortingActivity.MODE_BUBBLE_ASC),
                time_limit=_safe_int(request.POST.get('time_limit'), 180, min_val=10),
                is_active=True,
                is_exam_mode=(request.POST.get('is_exam_mode') == '1'),
                top_x_reward=_safe_int(request.POST.get('top_x_reward'), 5, min_val=1, max_val=200),
                created_by=request.user,
            )
            messages.success(request, 'สร้างรอบกิจกรรมเรียงลำดับใหม่เรียบร้อยแล้ว')
            return _sort_redir(act.id)

        elif action == 'new_session':
            act = get_object_or_404(SortingActivity, pk=request.POST.get('activity_id'))
            act.session_no = int(act.session_no or 1) + 1
            act.exam_closed_rewarded = False
            act.save(update_fields=['session_no', 'exam_closed_rewarded'])
            messages.success(request, f'เริ่มเซสชันใหม่ (#{act.session_no}) ของ "{act.title}" เรียบร้อยแล้ว')
            return _sort_redir(act.id)

        elif action == 'clear_list':
            act = get_object_or_404(SortingActivity, pk=request.POST.get('activity_id'))
            del_qs = filter_sorting_qs_by_room(
                SortingScore.objects.filter(activity=act, session_no=act.session_no), room_filter
            )
            del_qs.delete()
            scope_lbl = get_sorting_room_filter_label(room_filter)
            messages.info(request, f'ล้างรายการผู้เล่นในเซสชัน #{act.session_no} ({scope_lbl}) แล้ว')
            return _sort_redir(act.id)

        elif action == 'toggle_activity':
            act = get_object_or_404(SortingActivity, pk=request.POST.get('activity_id'))
            act.is_active = not act.is_active
            act.save(update_fields=['is_active'])
            return _sort_redir(request.POST.get('selected_activity_id') or act.id)

        elif action == 'finish_exam':
            act = get_object_or_404(SortingActivity, pk=request.POST.get('activity_id'))
            rf_target = room_filter if room_filter != '' or 'room' in request.POST or 'rooms' in request.POST or request.POST.get('room_all') == '1' else (act.broadcast_room_code or '')
            rec = finalize_sorting_exam_record(
                act, room_filter=rf_target, teacher_user=request.user, status=SortingExamRecord.STATUS_FINISHED
            )
            messages.success(
                request,
                f'จบการสอบ "{rec.title}" ({rec.room_label}) และบันทึกสถิติแล้ว — '
                f'ผู้เข้าสอบ {rec.participant_count} คน · สูงสุด {rec.max_score:.2f} · เฉลี่ย {rec.avg_score:.2f} คะแนน'
            )
            return _sort_redir(act.id)

        elif action == 'pause_exam':
            act = get_object_or_404(SortingActivity, pk=request.POST.get('activity_id'))
            rf_target = room_filter or act.broadcast_room_code or ''
            rec = finalize_sorting_exam_record(
                act, room_filter=rf_target, teacher_user=request.user, status=SortingExamRecord.STATUS_PAUSED
            )
            messages.info(request, f'ปิดระบบสอบชั่วคราวแล้ว (บันทึกสถิติรอบ #{rec.session_no}) — นักเรียนยังฝึกเรียงลำดับได้ตามปกติ')
            return _sort_redir(act.id)

        elif action == 'reopen_exam':
            act = get_object_or_404(SortingActivity, pk=request.POST.get('activity_id'))
            rec_id = (request.POST.get('record_id') or '').strip()
            if rec_id.isdigit():
                rec = get_object_or_404(SortingExamRecord, pk=int(rec_id), activity=act)
                act.session_no = rec.session_no
                act.broadcast_room_code = rec.room_filter
                act.broadcast_sort = rec.sort_type
                act.broadcast_order = rec.sort_order
                act.broadcast_unit = rec.unit_count
                act.is_exam_mode = True
                act.broadcast_seq = int(act.broadcast_seq or 0) + 1
                act.save()
                rec.status = SortingExamRecord.STATUS_ACTIVE
                rec.ended_at = None
                rec.save(update_fields=['status', 'ended_at'])
                messages.success(request, f'เปิดระบบสอบรอบ #{rec.session_no} ({rec.room_label}) อีกครั้งเรียบร้อยแล้ว')
            else:
                act.is_exam_mode = True
                act.broadcast_room_code = room_filter
                act.broadcast_seq = int(act.broadcast_seq or 0) + 1
                act.save()
                cur_rec = SortingExamRecord.objects.filter(activity=act, session_no=act.session_no).first()
                if cur_rec:
                    cur_rec.status = SortingExamRecord.STATUS_ACTIVE
                    cur_rec.ended_at = None
                    cur_rec.save(update_fields=['status', 'ended_at'])
                messages.success(request, f'เปิดระบบสอบ "{act.title}" ({get_sorting_room_filter_label(room_filter)}) เรียบร้อยแล้ว')
            return _sort_redir(act.id)

        elif action == 'delete_exam_record':
            act = get_object_or_404(SortingActivity, pk=request.POST.get('activity_id'))
            rec = get_object_or_404(SortingExamRecord, pk=request.POST.get('record_id'), activity=act)
            t_lbl = rec.title
            rec.delete()
            messages.info(request, f'ลบสถิติ "{t_lbl}" เรียบร้อยแล้ว')
            return _sort_redir(act.id)

        elif action == 'delete_activity':
            act = get_object_or_404(SortingActivity, pk=request.POST.get('activity_id'))
            act_title = act.title
            try:
                del_logs, recalc_cnt = delete_sorting_activity_and_recalculate(act)
                messages.success(
                    request,
                    f'ลบกิจกรรม "{act_title}" เรียบร้อยแล้ว (ลบประวัติคะแนน {del_logs} รายการ และคำนวณคะแนนนักเรียนใหม่ {recalc_cnt} คน)'
                )
            except ValueError as ex:
                messages.error(request, str(ex))
            return _sort_redir(None)

        elif action == 'reward_top_x':
            act = get_object_or_404(SortingActivity, pk=request.POST.get('activity_id'))
            raw_topx = (request.POST.get('top_x_reward') or '').strip()
            top_x = max(1, min(200, int(raw_topx))) if raw_topx.isdigit() else max(1, int(act.top_x_reward or 5))
            act.top_x_reward = top_x
            act.save(update_fields=['top_x_reward'])
            winners, rewarded = reward_sorting_exam_top_x(
                act, teacher_user=request.user, room_filter=room_filter
            )
            scope_lbl = get_sorting_room_filter_label(room_filter)
            messages.success(
                request,
                f'มอบคะแนนบวก ({scope_lbl}) ตามกฎ "ทำกิจกรรมเรียงลำดับสูงสุดในรอบสอบ" ให้ {len(winners)} คน สูงสุด (เพิ่มคะแนนใหม่ {len(rewarded)} คน) เรียบร้อยแล้ว!'
            )
            return _sort_redir(act.id)

    score_count_filter = Q()
    if room_filter.startswith('grade:'):
        score_count_filter = Q(scores__student__classroom__grade_level=room_filter.split(':', 1)[1])
    elif room_filter:
        codes = [c for c in room_filter.split(',') if c]
        score_count_filter = Q(scores__student__room_code__in=codes)

    cur_yr = get_current_academic_year()
    cur_sem = get_current_semester()
    activities = SortingActivity.objects.filter(academic_year=cur_yr, semester=cur_sem).annotate(
        play_count=Count('scores', filter=score_count_filter)
    ).all()
    sel_id = request.GET.get('activity_id')
    if sel_id:
        selected_activity = activities.filter(pk=sel_id).first()
        if selected_activity:
            save_user_ui_preferences(request.user, {sort_act_key: selected_activity.id})
        else:
            selected_activity = activities.first()
    else:
        saved_aid = sort_prefs.get(sort_act_key)
        selected_activity = (
            activities.filter(pk=saved_aid).first() if saved_aid else None
        ) or activities.first()
    live_data = _build_sorting_live_data(selected_activity, room_filter=room_filter) if selected_activity else {}
    exam_records = list(
        SortingExamRecord.objects.filter(activity=selected_activity).order_by('-started_at', '-id')[:30]
    ) if selected_activity else []

    grade_levels = [
        g for g in Classroom.objects.values_list('grade_level', flat=True).distinct().order_by('grade_level') if g
    ]
    grade_groups_dict = {}
    selected_room_codes_set = set()
    if not room_filter:
        selected_room_codes_set = set(all_room_codes_set)
    elif room_filter.startswith('grade:'):
        lvl = room_filter.split(':', 1)[1]
        selected_room_codes_set = {c.code for c in all_classrooms if c.grade_level == lvl}
    else:
        selected_room_codes_set = {c for c in room_filter.split(',') if c}
    for c in all_classrooms:
        g_key = str(c.grade_level or 'อื่นๆ')
        grade_groups_dict.setdefault(g_key, []).append(c)
    classrooms_by_grade = sorted(grade_groups_dict.items(), key=lambda x: (int(x[0]) if x[0].isdigit() else 99, x[0]))

    return render(request, 'teacher/sorting_manage.html', {
        'activities': activities,
        'selected_activity': selected_activity,
        'live_data': live_data,
        'exam_records': exam_records,
        'classrooms': all_classrooms,
        'classrooms_by_grade': classrooms_by_grade,
        'grade_levels': grade_levels,
        'selected_room': room_filter,
        'selected_room_codes_set': selected_room_codes_set,
        'is_all_rooms_selected': (not room_filter),
        'default_attendance_room_code': latest_att_room,
        'selected_room_label': get_sorting_room_filter_label(room_filter),
        'mode_choices': SortingActivity.MODE_CHOICES,
    })


@teacher_required
def teacher_sorting_summary_view(request, activity_id):
    """F.3 หน้าสรุปคะแนนกิจกรรมเรียงลำดับ: ดูความคืบหน้าสด ดูอันดับ และเลือกผู้เล่น X คนสูงสุดเพื่อมอบคะแนนบวก (กรองเฉพาะชั้น/ห้องที่เลือก)"""
    resp = _guard_games_semester(request, is_teacher=True)
    if resp:
        return resp
    activity = get_object_or_404(SortingActivity, pk=activity_id)
    room_filter = normalize_sorting_room_filter(request.GET.get('room') or request.POST.get('room') or '')
    redir_qs = f'?room={room_filter}' if room_filter else ''

    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'reward_top_x':
            raw_topx = (request.POST.get('top_x_reward') or '').strip()
            top_x = max(1, min(200, int(raw_topx))) if raw_topx.isdigit() else max(1, int(activity.top_x_reward or 5))
            activity.top_x_reward = top_x
            activity.save(update_fields=['top_x_reward'])
            winners, rewarded = reward_sorting_exam_top_x(
                activity, teacher_user=request.user, room_filter=room_filter
            )
            scope_lbl = get_sorting_room_filter_label(room_filter)
            messages.success(
                request,
                f'มอบคะแนนบวก ({scope_lbl}) ตามกฎ "ทำกิจกรรมเรียงลำดับสูงสุดในรอบสอบ" ให้ {len(winners)} คน สูงสุด (เพิ่มคะแนนใหม่ {len(rewarded)} คน) เรียบร้อยแล้ว!'
            )
            return redirect(f'/teacher/sorting/{activity.id}/summary/{redir_qs}')
        elif action == 'new_session':
            activity.session_no = int(activity.session_no or 1) + 1
            activity.exam_closed_rewarded = False
            activity.save(update_fields=['session_no', 'exam_closed_rewarded'])
            messages.success(request, f'เริ่มเซสชันใหม่ (#{activity.session_no}) เรียบร้อยแล้ว')
            return redirect(f'/teacher/sorting/{activity.id}/summary/{redir_qs}')
        elif action == 'clear_list':
            filter_sorting_qs_by_room(
                SortingScore.objects.filter(activity=activity, session_no=activity.session_no),
                room_filter,
            ).delete()
            scope_lbl = get_sorting_room_filter_label(room_filter)
            messages.info(request, f'ล้างรายการผู้เล่นในเซสชัน #{activity.session_no} ({scope_lbl}) เรียบร้อยแล้ว')
            return redirect(f'/teacher/sorting/{activity.id}/summary/{redir_qs}')

    live_data = _build_sorting_live_data(activity, room_filter=room_filter)
    scores_qs = filter_sorting_qs_by_room(
        SortingScore.objects.filter(activity=activity, session_no=activity.session_no, status='completed').select_related('student'),
        room_filter,
    ).order_by('-cumulative_score', '-score', 'time_used', 'attempts')
    playing_qs = filter_sorting_qs_by_room(
        SortingScore.objects.filter(activity=activity, session_no=activity.session_no, status='playing').select_related('student'),
        room_filter,
    ).order_by('-updated_at')
    grade_levels = [
        g for g in Classroom.objects.values_list('grade_level', flat=True).distinct().order_by('grade_level') if g
    ]
    return render(request, 'teacher/sorting_summary.html', {
        'activity': activity,
        'live_data': live_data,
        'classrooms': Classroom.objects.all(),
        'grade_levels': grade_levels,
        'selected_room': room_filter,
        'selected_room_label': get_sorting_room_filter_label(room_filter),
        'scores': scores_qs,
        'playing': playing_qs,
    })


def _build_bingo_stats_context(request, default_room=None):
    """รวบรวมข้อมูลสถิติ Bingo แยกตามห้อง/กลุ่ม สำหรับแสดงรวมในหน้าจัดการและควบคุมวงล้อ"""
    cur_yr = get_current_academic_year()
    cur_sem = get_current_semester()
    room_filter = request.GET.get('classroom', '')
    group_filter = request.GET.get('group', '')
    bingo_room_id = request.GET.get('bingo_room_id', '')

    drawn_qs = BingoDrawnNumber.objects.filter(room__academic_year=cur_yr, room__semester=cur_sem).select_related('room__classroom', 'drawn_by_student')
    winner_qs = BingoWinner.objects.filter(room__academic_year=cur_yr, room__semester=cur_sem).select_related('room__classroom', 'student')

    if room_filter:
        rf_norm = normalize_bingo_room_filter(room_filter)
        drawn_qs = drawn_qs.filter(
            Q(target_room_code='all')
            | Q(target_room_code=rf_norm)
            | Q(room__classroom__code=rf_norm)
            | Q(drawn_by_student__room_code=rf_norm)
        )
        winner_qs = winner_qs.filter(student__room_code=rf_norm)
    if group_filter:
        drawn_qs = drawn_qs.filter(
            Q(room__group_filter__iexact=group_filter) | Q(drawn_by_student__group_name__iexact=group_filter)
        )
        winner_qs = winner_qs.filter(student__group_name__iexact=group_filter)

    all_freq = Counter(drawn_qs.values_list('number', flat=True)).most_common(15)
    student_pick_qs = drawn_qs.filter(drawn_by_mode=BingoDrawnNumber.MODE_STUDENT)
    student_pick_freq = Counter(student_pick_qs.values_list('number', flat=True)).most_common(15)

    w_by_room = list(
        winner_qs.values('student__room_code')
        .annotate(total=Count('id'))
        .order_by('student__room_code')
    )
    w_by_group = list(
        winner_qs.values('student__group_name')
        .annotate(total=Count('id'))
        .order_by('-total')
    )

    selected_room_obj = (
        BingoRoom.objects.filter(pk=bingo_room_id, academic_year=cur_yr, semester=cur_sem).first()
        if bingo_room_id
        else (default_room or BingoRoom.objects.filter(academic_year=cur_yr, semester=cur_sem).first())
    )
    unopened_numbers = []
    opened_in_selected = []
    drawn_by_room_summary = []
    recent_draws_with_hits = []
    if selected_room_obj:
        mn, mx = selected_room_obj.get_min_max_range()
        scope_rf = normalize_bingo_room_filter(room_filter) if room_filter else 'all'
        opened_in_selected, opened_set = get_effective_drawn_list_and_set(selected_room_obj, scope_rf)
        opened_in_selected = sorted(opened_in_selected)
        unopened_numbers = [n for n in range(mn, mx + 1) if n not in opened_set]
        drawn_by_room_summary = _build_bingo_drawn_by_room(selected_room_obj)
        recent_draws_with_hits = list(
            selected_room_obj.drawn_numbers.select_related('drawn_by_student').order_by('-created_at', '-id')[:40]
        )

    return {
        'stats_bingo_rooms': BingoRoom.objects.filter(academic_year=cur_yr, semester=cur_sem),
        'stats_selected_classroom': room_filter,
        'stats_selected_group': group_filter,
        'stats_selected_room_obj': selected_room_obj,
        'stats_all_freq': all_freq,
        'stats_student_pick_freq': student_pick_freq,
        'stats_winners_by_room': w_by_room,
        'stats_winners_by_group': w_by_group,
        'stats_unopened_numbers': unopened_numbers,
        'stats_opened_in_selected': opened_in_selected,
        'stats_drawn_by_room_summary': drawn_by_room_summary,
        'stats_recent_draws_with_hits': recent_draws_with_hits,
        'stats_recent_student_picks': list(student_pick_qs.order_by('-created_at')[:20]),
        'bingo_rooms': BingoRoom.objects.filter(academic_year=cur_yr, semester=cur_sem),
        'selected_classroom': room_filter,
        'selected_group': group_filter,
        'selected_room_obj': selected_room_obj,
        'all_freq': all_freq,
        'student_pick_freq': student_pick_freq,
        'winners_by_group': w_by_group,
        'unopened_numbers': unopened_numbers,
        'opened_in_selected': opened_in_selected,
        'drawn_by_room_summary': drawn_by_room_summary,
        'recent_draws_with_hits': recent_draws_with_hits,
        'recent_student_picks': list(student_pick_qs.order_by('-created_at')[:20]),
    }


def _verify_teacher_confirm_password(request):
    """ตรวจสอบรหัสผ่านบัญชีผู้ใช้งานปัจจุบันก่อนดำเนินการลบหรือล้างข้อมูลสำคัญ"""
    confirm_pwd = request.POST.get('confirm_password') or ''
    if not confirm_pwd:
        return False
    fresh_actor = User.objects.filter(pk=request.user.pk).first()
    return bool(fresh_actor and fresh_actor.check_password(confirm_pwd))


@teacher_required
def teacher_bingo_manage_view(request):
    resp = _guard_games_semester(request, is_teacher=True)
    if resp:
        return resp
    setting = SystemSetting.get()
    classrooms = get_semester_classrooms(get_current_semester())
    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'toggle_main_menu':
            setting.bingo_menu_open = not setting.bingo_menu_open
            setting.save(update_fields=['bingo_menu_open'])
            messages.success(request, 'อัปเดตสถานะการเปิด/ปิดเมนู Bingo เรียบร้อยแล้ว')
            return redirect('core:teacher_bingo_manage')

        elif action == 'create_room':
            c_id = request.POST.get('classroom_id')
            room_obj = Classroom.objects.filter(pk=c_id).first() if c_id else None
            is_grade_wide = (request.POST.get('is_grade_wide') == '1') or (room_obj is None)
            if is_grade_wide:
                room_obj = None
            continuous_play = (request.POST.get('continuous_play', '1') == '1')
            patterns = request.POST.getlist('win_patterns') or ['all']
            custom_size = _safe_int(request.POST.get('size'), 5, min_val=2, max_val=12)
            num_range_str = (request.POST.get('number_range') or f'1-{max(36, custom_size * custom_size + 10)}').strip()
            room = BingoRoom.objects.create(
                title=(request.POST.get('title') or 'Bingo พร้อมกันทั้งระดับสายชั้น ม.4').strip(),
                academic_year=get_current_academic_year(),
                semester=get_current_semester(),
                classroom=room_obj,
                is_grade_wide=is_grade_wide,
                continuous_play=continuous_play,
                group_filter=(request.POST.get('group_filter') or '').strip(),
                size=custom_size,
                number_range=num_range_str,
                win_patterns=','.join(patterns),
                special_corner_center_rule=request.POST.get('special_corner_center_rule', 'student_fill_protected'),
                draw_condition=request.POST.get('draw_condition', 'normal'),
                allow_student_pick=(request.POST.get('allow_student_pick') == '1'),
                status=BingoRoom.STATUS_OPEN,
                created_by=request.user,
            )
            messages.success(request, f'สร้างห้อง Bingo "{room.title}" (ตาราง {room.size}×{room.size} เล่นต่อเนื่องทั้งระดับ) เรียบร้อยแล้ว')
            return redirect('core:teacher_bingo_control', room_id=room.id)

        elif action == 'delete_room':
            if not _verify_teacher_confirm_password(request):
                messages.error(request, 'รหัสผ่านยืนยันไม่ถูกต้อง! ไม่สามารถลบห้องเกม Bingo ได้')
                return redirect('core:teacher_bingo_manage')
            room = get_object_or_404(BingoRoom, pk=request.POST.get('room_id'))
            room_title = room.title
            try:
                del_logs, recalc_cnt = delete_bingo_room_and_recalculate(room)
                messages.success(
                    request,
                    f'ลบห้องเกม Bingo "{room_title}" เรียบร้อยแล้ว (ลบประวัติคะแนน {del_logs} รายการ และคำนวณคะแนนนักเรียนใหม่ {recalc_cnt} คน)'
                )
            except ValueError as ex:
                messages.error(request, str(ex))
            return redirect('core:teacher_bingo_manage')

    cur_yr = get_current_academic_year()
    cur_sem = get_current_semester()
    rooms = BingoRoom.objects.filter(academic_year=cur_yr, semester=cur_sem).annotate(card_count=Count('cards', distinct=True), winner_count=Count('winners', distinct=True)).all()
    stats_ctx = _build_bingo_stats_context(request)
    active_tab = (request.GET.get('tab') or ('stats' if (request.GET.get('classroom') or request.GET.get('group') or request.GET.get('bingo_room_id')) else 'rooms')).strip()
    return render(request, 'teacher/bingo_manage.html', {
        **stats_ctx,
        'winners_by_room': stats_ctx['stats_winners_by_room'],
        'rooms': rooms,
        'classrooms': classrooms,
        'active_tab': active_tab,
    })


@teacher_required
def teacher_bingo_control_view(request, room_id):
    """หน้าจอวงล้อออกเลข Bingo สำหรับผู้ดูแล รองรับ filter ออกเลขรายห้อง + ดูสถิติ + ให้สิทธิ์นักเรียนเลขที่ X ออกเลข"""
    resp = _guard_games_semester(request, is_teacher=True)
    if resp:
        return resp
    room = get_object_or_404(BingoRoom, pk=room_id)
    default_rf = room.classroom.code if room.classroom else (get_latest_attendance_room_code() or 'all')
    bingo_rf_key = f'bingo_room_filter_{room.id}'
    raw_explicit_rf = request.GET.get('room_filter') or request.POST.get('room_filter')
    if raw_explicit_rf:
        selected_room_filter = normalize_bingo_room_filter(raw_explicit_rf)
        save_user_ui_preferences(request.user, {bingo_rf_key: selected_room_filter})
    else:
        saved_bf = get_user_ui_preferences(request.user).get(bingo_rf_key)
        selected_room_filter = normalize_bingo_room_filter(saved_bf if saved_bf else default_rf)

    if request.method == 'POST':
        action = request.POST.get('action')
        if action in ('reset_drawn', 'reset_all_new_game', 'delete_room') and not _verify_teacher_confirm_password(request):
            messages.error(request, 'รหัสผ่านยืนยันไม่ถูกต้อง! ไม่สามารถล้างข้อมูลหรือลบห้อง Bingo ได้')
            return redirect(f'/teacher/bingo/{room.id}/control/?room_filter={selected_room_filter}')
        if action == 'update_settings':
            room.draw_condition = request.POST.get('draw_condition', room.draw_condition)
            room.allow_student_pick = (request.POST.get('allow_student_pick') == '1')
            room.continuous_play = (request.POST.get('continuous_play', '1') == '1')
            room.status = request.POST.get('status', room.status)
            room.save(update_fields=['draw_condition', 'allow_student_pick', 'continuous_play', 'status'])
            messages.success(request, 'อัปเดตการตั้งค่าห้อง Bingo เรียบร้อยแล้ว')
            return redirect(f'/teacher/bingo/{room.id}/control/?room_filter={selected_room_filter}')
        elif action == 'reset_drawn':
            reset_scope = normalize_bingo_room_filter(request.POST.get('reset_scope') or 'all')
            revoke_scores = (request.POST.get('revoke_scores') == '1')
            del_logs, recalc_cnt = 0, 0
            if revoke_scores:
                try:
                    del_logs, recalc_cnt = revoke_bingo_room_scores(room, scope=reset_scope)
                except ValueError as ex:
                    messages.error(request, str(ex))
                    return redirect(f'/teacher/bingo/{room.id}/control/?room_filter={selected_room_filter}')
            if reset_scope == 'all':
                room.drawn_numbers.all().delete()
                room.winners.all().delete()
                room.active_picker_student = None
                room.active_picker_room_code = ''
                room.active_picker_accepted = False
                room.active_picker_granted_at = None
                room.last_picker_event = ''
                room.status = BingoRoom.STATUS_OPEN
                room.save(update_fields=['status', 'active_picker_student', 'active_picker_room_code', 'active_picker_accepted', 'active_picker_granted_at', 'last_picker_event'])
                extra = f' (หักคะแนน {del_logs} รายการ และคำนวณใหม่ {recalc_cnt} คน)' if revoke_scores else ''
                messages.info(request, f'เริ่มรอบใหม่ทุกห้องเรียบร้อยแล้ว{extra}')
            else:
                room.drawn_numbers.filter(target_room_code=reset_scope).delete()
                room.winners.filter(room_code=reset_scope).delete()
                extra = f' (หักคะแนน {del_logs} รายการ และคำนวณใหม่ {recalc_cnt} คน)' if revoke_scores else ''
                messages.info(request, f'ล้างเลขที่ออกและผู้ชนะเฉพาะห้อง {get_bingo_room_label(reset_scope)} เรียบร้อยแล้ว{extra}')
            return redirect(f'/teacher/bingo/{room.id}/control/?room_filter={selected_room_filter}')
        elif action == 'reset_all_new_game':
            revoke_scores = (request.POST.get('revoke_scores') == '1')
            del_logs, recalc_cnt = 0, 0
            if revoke_scores:
                try:
                    del_logs, recalc_cnt = revoke_bingo_room_scores(room, scope='all')
                except ValueError as ex:
                    messages.error(request, str(ex))
                    return redirect(f'/teacher/bingo/{room.id}/control/?room_filter={selected_room_filter}')
            room.drawn_numbers.all().delete()
            room.winners.all().delete()
            room.cards.all().delete()
            room.active_picker_student = None
            room.active_picker_room_code = ''
            room.active_picker_granted_at = None
            room.active_picker_accepted = False
            room.last_picker_event = ''
            room.status = BingoRoom.STATUS_OPEN
            room.save(update_fields=['status', 'active_picker_student', 'active_picker_room_code', 'active_picker_granted_at', 'active_picker_accepted', 'last_picker_event'])
            extra = f' (หักคะแนน {del_logs} รายการ และคำนวณใหม่ {recalc_cnt} คน)' if revoke_scores else ''
            messages.info(request, f'เริ่มเกมใหม่ทั้งหมดเรียบร้อยแล้ว{extra}')
            return redirect(f'/teacher/bingo/{room.id}/control/?room_filter={selected_room_filter}')
        elif action == 'delete_room':
            room_title = room.title
            try:
                del_logs, recalc_cnt = delete_bingo_room_and_recalculate(room)
                messages.success(
                    request,
                    f'ลบห้องเกม Bingo "{room_title}" เรียบร้อยแล้ว (ลบประวัติคะแนน {del_logs} รายการ และคำนวณคะแนนนักเรียนใหม่ {recalc_cnt} คน)'
                )
                return redirect('core:teacher_bingo_manage')
            except ValueError as ex:
                messages.error(request, str(ex))
                return redirect(f'/teacher/bingo/{room.id}/control/?room_filter={selected_room_filter}')

    mn, mx = room.get_min_max_range()
    drawn_qs = get_effective_drawn_qs(room, selected_room_filter).select_related('drawn_by_student')
    drawn_nums, drawn_set = get_effective_drawn_list_and_set(room, selected_room_filter)
    unopened_nums = [x for x in range(mn, mx + 1) if x not in drawn_set]
    cards = room.cards.select_related('student', 'student__classroom').order_by('student__room_code', 'student__class_number')
    cards_count_in_scope = cards.count() if selected_room_filter == 'all' else cards.filter(student__room_code=selected_room_filter).count()

    room_card_students = [
        {
            'id': c.student.id,
            'class_number': c.student.class_number,
            'name': c.student.get_full_name(),
            'room_code': normalize_bingo_room_filter(c.student.room_code or '01'),
            'room_display': c.student.room_display,
        }
        for c in cards
    ]
    readiness_by_room, scope_readiness = _build_bingo_readiness_data(room, selected_room_filter)
    drawn_by_room = _build_bingo_drawn_by_room(room, readiness_by_room=readiness_by_room)

    winners_all = room.winners.select_related('student', 'student__classroom').order_by('rank_order')
    winners = winners_all if selected_room_filter == 'all' else winners_all.filter(room_code=selected_room_filter)

    winners_grouped = {}
    for w in winners:
        rc = w.room_code or w.student.room_code or '99'
        r_label = w.student.room_display
        winners_grouped.setdefault((int(rc) if rc.isdigit() else 99, r_label), []).append(w)
    winners_by_room = [(k[1], v) for k, v in sorted(winners_grouped.items(), key=lambda x: x[0])]

    cards_grouped = {}
    for c in cards:
        rc = c.student.room_code or '99'
        r_label = c.student.room_display
        key = (int(rc) if rc.isdigit() else 99, r_label)
        cards_grouped[key] = cards_grouped.get(key, 0) + 1
    room_cards_summary = [(k[1], v) for k, v in sorted(cards_grouped.items(), key=lambda x: x[0])]

    latest_drawn = drawn_qs.last()
    latest_hit_stats = compute_bingo_number_hits(room, latest_drawn.number, selected_room_filter) if latest_drawn else None
    stats_ctx = _build_bingo_stats_context(request, default_room=room)
    all_rooms_qs = get_semester_classrooms(room.semester)
    picker_room_default = selected_room_filter if selected_room_filter != 'all' else (get_latest_attendance_room_code() or (all_rooms_qs.first().code if all_rooms_qs.exists() else '01'))

    return render(request, 'teacher/bingo_control.html', {
        **stats_ctx,
        'room': room,
        'classrooms': all_rooms_qs,
        'selected_room_filter': selected_room_filter,
        'selected_room_label': get_bingo_room_label(selected_room_filter),
        'picker_room_default': picker_room_default,
        'room_card_students': room_card_students,
        'active_picker': room.active_picker_student,
        'drawn_qs': drawn_qs,
        'drawn_json': json.dumps(drawn_nums),
        'drawn_scope_json': json.dumps(_build_bingo_drawn_scope_map(room, selected_room_filter)),
        'drawn_by_room': drawn_by_room,
        'scope_readiness': scope_readiness,
        'scope_readiness_json': json.dumps(scope_readiness),
        'draw_condition_choices': BingoRoom._meta.get_field('draw_condition').choices,
        'latest_hit_stats': latest_hit_stats,
        'unopened_nums': unopened_nums,
        'min_num': mn,
        'max_num': mx,
        'all_range': list(range(mn, mx + 1)),
        'cards': cards,
        'cards_count_in_scope': cards_count_in_scope,
        'winners': winners,
        'winners_by_room': winners_by_room,
        'room_cards_summary': room_cards_summary,
    })


@teacher_required
def teacher_bingo_stats_view(request):
    """รวมสถิติ Bingo ไว้ในหน้าจัดการ Bingo แท็บสถิติ"""
    resp = _guard_games_semester(request, is_teacher=True)
    if resp:
        return resp
    qs = request.META.get('QUERY_STRING', '')
    suffix = f'&{qs}' if qs else ''
    return redirect(f'/teacher/bingo/?tab=stats{suffix}')


def _get_lotto_pending_points(session):
    rule = ScoreRule.objects.filter(code='lotto_picked', is_active=True).first()
    if rule:
        return float(rule.signed_points)
    return float(session.bonus_points or 1.0)


def _parse_lotto_filter_params(data, session=None):
    """แยกค่าตัวกรองการสุ่ม ID LOTTO ทั้ง 4 ข้อจาก request params (POST หรือ GET)"""
    act_raw = (data.get('filter_activity_id') or '').strip()
    act_id = int(act_raw) if act_raw.isdigit() else (session.filter_activity_id if session and 'filter_activity_id' not in data else None)
    x_raw = (data.get('filter_last_x_count') or '').strip()
    x_cnt = max(1, min(50, int(x_raw))) if x_raw.isdigit() else (session.filter_last_x_count if session else 5)
    cdate = _parse_check_date(data.get('filter_check_date')) if data.get('filter_check_date') else (session.filter_check_date if session and session.filter_check_date else timezone.localdate())
    return {
        'filter_submitted_activity': (data.get('filter_submitted_activity') == '1'),
        'filter_activity_id': act_id,
        'filter_exclude_last_x': (data.get('filter_exclude_last_x') == '1'),
        'filter_last_x_count': x_cnt,
        'filter_material_checked': (data.get('filter_material_checked') == '1'),
        'filter_presented_activity': (data.get('filter_presented_activity') == '1'),
        'filter_check_date': cdate,
    }


@teacher_required
def teacher_lotto_manage_view(request):
    resp = _guard_games_semester(request, is_teacher=True)
    if resp:
        return resp
    setting = SystemSetting.get()
    classrooms = get_semester_classrooms(get_current_semester())

    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'create_session':
            cid = request.POST.get('classroom_id')
            room_obj = Classroom.objects.filter(pk=cid).first() if cid else None
            fp = _parse_lotto_filter_params(request.POST)
            sess = LottoSession.objects.create(
                title=(request.POST.get('title') or 'ID LOTTO').strip(),
                academic_year=get_current_academic_year(),
                semester=get_current_semester(),
                classroom=room_obj,
                group_filter=(request.POST.get('group_filter') or '').strip(),
                winner_count=_safe_int(request.POST.get('winner_count'), 5, min_val=1, max_val=50),
                only_never_picked_in_session=(request.POST.get('only_never_picked') == '1'),
                bonus_points=_safe_float(request.POST.get('bonus_points'), 1.0, min_val=0.0),
                filter_submitted_activity=fp['filter_submitted_activity'],
                filter_activity_id=fp['filter_activity_id'],
                filter_exclude_last_x=fp['filter_exclude_last_x'],
                filter_last_x_count=fp['filter_last_x_count'],
                filter_material_checked=fp['filter_material_checked'],
                filter_presented_activity=fp['filter_presented_activity'],
                filter_check_date=fp['filter_check_date'],
                is_open=True,
                created_by=request.user,
            )
            save_user_ui_preferences(request.user, {f'lotto_session_id_s{get_current_semester()}': sess.id})
            messages.success(request, f'สร้างรอบการสุ่ม "{sess.title}" เรียบร้อยแล้ว')
            return redirect(f'/teacher/lotto/?session_id={sess.id}')

        elif action == 'update_filters':
            sess = get_object_or_404(LottoSession, pk=request.POST.get('session_id'))
            fp = _parse_lotto_filter_params(request.POST, sess)
            for k, v in fp.items():
                setattr(sess, k, v)
            sess.save(update_fields=list(fp.keys()))
            messages.success(request, 'อัปเดตเงื่อนไขตัวกรองการสุ่ม ID LOTTO เรียบร้อยแล้ว')
            return redirect(f'/teacher/lotto/?session_id={sess.id}')

        elif action == 'finalize_scores':
            sess = get_object_or_404(LottoSession, pk=request.POST.get('session_id'))
            try:
                awarded, pts_each = finalize_lotto_session_scores(sess, teacher_user=request.user)
                if not awarded:
                    messages.info(request, 'ไม่มีรายชื่อรอสรุปคะแนนเพิ่มเติมในรอบนี้ (ผู้ที่ถูกลบออกจะไม่ได้รับคะแนน)')
                else:
                    messages.success(
                        request,
                        f'สรุปคะแนน ID LOTTO "{sess.title}" สำเร็จ! มอบ +{pts_each:g} คะแนน ให้นักเรียนที่คงเหลือ {len(awarded)} คนเรียบร้อยแล้ว'
                    )
            except ValueError as e:
                messages.error(request, str(e))
            return redirect(f'/teacher/lotto/?session_id={sess.id}')

        elif action == 'unfinalize_scores':
            sess = get_object_or_404(LottoSession, pk=request.POST.get('session_id'))
            try:
                del_logs, recalc_cnt = unfinalize_lotto_session_and_recalculate(sess)
                messages.success(
                    request,
                    f'ยกเลิกสรุปคะแนน "{sess.title}" เรียบร้อยแล้ว (ลบประวัติคะแนน {del_logs} รายการ และคำนวณใหม่ {recalc_cnt} คน)'
                )
            except ValueError as e:
                messages.error(request, str(e))
            return redirect(f'/teacher/lotto/?session_id={sess.id}')

        elif action == 'delete_session':
            sess = get_object_or_404(LottoSession, pk=request.POST.get('session_id'))
            s_title = sess.title
            try:
                del_logs, recalc_cnt = delete_lotto_session_and_recalculate(sess)
                messages.success(
                    request,
                    f'ลบรอบสุ่ม "{s_title}" เรียบร้อยแล้ว (ลบประวัติคะแนน {del_logs} รายการ และคำนวณใหม่ {recalc_cnt} คน)'
                )
                return redirect('core:teacher_lotto_manage')
            except ValueError as e:
                messages.error(request, str(e))
                return redirect(f'/teacher/lotto/?session_id={sess.id}')

    cur_yr = get_current_academic_year()
    cur_sem = get_current_semester()
    sessions = LottoSession.objects.filter(academic_year=cur_yr, semester=cur_sem).select_related('classroom', 'filter_activity').all()
    lotto_pref_key = f'lotto_session_id_s{cur_sem}'
    sel_id = request.GET.get('session_id')
    if sel_id:
        current_session = sessions.filter(pk=sel_id).first()
        if current_session:
            save_user_ui_preferences(request.user, {lotto_pref_key: current_session.id})
        else:
            current_session = sessions.first()
    else:
        saved_sid = get_user_ui_preferences(request.user).get(lotto_pref_key)
        current_session = (
            sessions.filter(pk=saved_sid).first() if saved_sid else None
        ) or sessions.first()

    results = []
    removed_results = []
    candidate_count = 0
    pending_count = 0
    awarded_count = 0
    effective_bonus_points = 1.0
    if current_session:
        results = current_session.results.filter(removed=False).select_related('student').order_by('-order_index')
        removed_results = current_session.results.filter(removed=True).select_related('student').order_by('-created_at')
        pending_count = current_session.results.filter(removed=False, is_awarded=False).count()
        awarded_count = current_session.results.filter(removed=False, is_awarded=True).count()
        effective_bonus_points = _get_lotto_pending_points(current_session)
        candidate_count = get_lotto_eligible_students_qs(current_session).count()

    return render(request, 'teacher/lotto_manage.html', {
        'classrooms': classrooms,
        'activities': LearningActivity.objects.filter(academic_year=cur_yr, semester=cur_sem).order_by('order_no', 'id'),
        'today_str': timezone.localdate().strftime('%Y-%m-%d'),
        'sessions': sessions,
        'current_session': current_session,
        'results': results,
        'removed_results': removed_results,
        'candidate_count': candidate_count,
        'pending_count': pending_count,
        'awarded_count': awarded_count,
        'effective_bonus_points': effective_bonus_points,
    })


@teacher_required
@require_POST
def api_lotto_draw(request, session_id):
    """
    สุ่มนักเรียน ID LOTTO จากรายชื่อตามเงื่อนไข (ห้อง/กลุ่ม/ยังไม่เคยถูกสุ่ม + ตัวกรองส่งงาน/ไม่ใช่ X คนสุดท้าย/ตรวจสอบแล้ว/นำเสนอแล้ว)
    - สร้างผลสุ่มในสถานะรอสรุป (is_awarded=False, ยังไม่บวกคะแนน จนกว่าครูจะกดปุ่มสรุปเพื่อให้คะแนน)
    """
    session = get_object_or_404(LottoSession, pk=session_id)
    if 'filters_present' in request.POST:
        fp = _parse_lotto_filter_params(request.POST, session)
        for k, v in fp.items():
            setattr(session, k, v)
        session.save(update_fields=list(fp.keys()))

    cand_qs = get_lotto_eligible_students_qs(session)

    pool = list(cand_qs)
    if not pool:
        return JsonResponse({'ok': False, 'error': 'ไม่มีรายชื่อนักเรียนที่ตรงตามเงื่อนไขคงเหลือให้สุ่มแล้ว'}, status=400)

    lucky_student = random.choice(pool)
    next_order = session.results.count() + 1
    pending_points = _get_lotto_pending_points(session)

    res = LottoResult.objects.create(
        session=session,
        student=lucky_student,
        order_index=next_order,
        points_awarded=0.0,
        is_awarded=False,
    )

    pending_count = session.results.filter(removed=False, is_awarded=False).count()
    awarded_count = session.results.filter(removed=False, is_awarded=True).count()
    sid_5 = (lucky_student.student_id or '00000').zfill(5)
    return JsonResponse({
        'ok': True,
        'result_id': res.id,
        'order_index': res.order_index,
        'student_id': sid_5,
        'digits_6': sid_5.zfill(6),
        'full_name': lucky_student.get_full_name(),
        'room_display': lucky_student.room_display,
        'class_number': lucky_student.class_number,
        'group_name': lucky_student.group_name,
        'avatar_url': lucky_student.avatar_url,
        'avatar_initial': lucky_student.avatar_initial,
        'points_awarded': 0.0,
        'pending_points': pending_points,
        'is_awarded': False,
        'pending_count': pending_count,
        'awarded_count': awarded_count,
        'total_score': lucky_student.total_score,
        'remaining_candidates': len(pool) - 1,
        'created_at': res.created_at.strftime('%H:%M:%S'),
    })


@teacher_required
@require_POST
def api_lotto_remove_result(request, session_id):
    """
    ลบชื่อนักเรียนออกจากรายการสุ่ม (เช่น นักเรียนไม่อยู่ในห้อง / ลาป่วย)
    - ถ้ายังไม่ได้สรุปคะแนน -> ลบออกโดยไม่เคยบวกคะแนน
    - ถ้าสรุปคะแนนไปแล้ว -> ดึงคะแนนคืน
    """
    session = get_object_or_404(LottoSession, pk=session_id)
    result_id = request.POST.get('result_id')
    reason = (request.POST.get('reason') or 'ไม่อยู่ในห้องเรียน / สละสิทธิ์').strip()

    res = get_object_or_404(LottoResult, pk=result_id, session=session)
    if not res.removed:
        res.removed = True
        res.removed_reason = reason
        if res.is_awarded and res.points_awarded:
            rev_pts = -abs(res.points_awarded)
            ScoreLog.objects.create(
                student=res.student,
                academic_year=session.academic_year or get_current_academic_year(),
                points=rev_pts,
                reason=f'ยกเลิกผลสุ่ม ID LOTTO รอบ "{session.title}" เหตุผล: {reason}',
                source_module='lotto',
                awarded_by=request.user,
            )
            res.is_awarded = False
            res.points_awarded = 0.0
        res.save(update_fields=['removed', 'removed_reason', 'is_awarded', 'points_awarded'])
    return JsonResponse({
        'ok': True,
        'result_id': res.id,
        'student_name': res.student.get_full_name(),
        'reason': res.removed_reason,
        'pending_count': session.results.filter(removed=False, is_awarded=False).count(),
        'awarded_count': session.results.filter(removed=False, is_awarded=True).count(),
    })


@teacher_required
@require_POST
def api_lotto_finalize(request, session_id):
    """ปุ่มสรุปเพื่อให้คะแนนนักเรียนที่สุ่มได้ทั้งหมดในรอบนี้ (ไม่นับรายชื่อที่ถูกลบออก)"""
    session = get_object_or_404(LottoSession, pk=session_id)
    try:
        awarded, pts_each = finalize_lotto_session_scores(session, teacher_user=request.user)
    except ValueError as e:
        return JsonResponse({'ok': False, 'error': str(e)}, status=400)
    total_awarded = session.results.filter(removed=False, is_awarded=True).count()
    return JsonResponse({
        'ok': True,
        'awarded_count': len(awarded),
        'total_awarded_in_session': total_awarded,
        'pending_count': 0,
        'points_each': pts_each,
        'awarded_result_ids': [r.id for r in awarded],
        'message': (
            f'สรุปคะแนน ID LOTTO สำเร็จ! มอบ +{pts_each:g} คะแนน ให้ผู้โชคดี {len(awarded)} คน'
            if awarded else 'ไม่มีรายชื่อรอสรุปคะแนนเพิ่มเติม'
        ),
    })


@login_required
def api_lotto_state(request, session_id):
    session = get_object_or_404(LottoSession, pk=session_id)
    pending_points = _get_lotto_pending_points(session)
    override_filters = None
    if request.GET.get('filters_present') == '1':
        override_filters = _parse_lotto_filter_params(request.GET, session)
    cand_count = get_lotto_eligible_students_qs(session, override_filters=override_filters).count()
    active_results = [
        {
            'id': r.id,
            'order_index': r.order_index,
            'student_id': (r.student.student_id or '').zfill(5),
            'full_name': r.student.get_full_name(),
            'room_display': r.student.room_display,
            'class_number': r.student.class_number,
            'avatar_url': r.student.avatar_url,
            'avatar_initial': r.student.avatar_initial,
            'points_awarded': r.points_awarded,
            'pending_points': pending_points,
            'is_awarded': r.is_awarded,
            'time': r.created_at.strftime('%H:%M:%S'),
        }
        for r in session.results.filter(removed=False).select_related('student').order_by('-order_index')
    ]
    return JsonResponse({
        'ok': True,
        'session_title': session.title,
        'candidate_count': cand_count,
        'results': active_results,
    })
