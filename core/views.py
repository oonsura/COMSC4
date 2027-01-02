"""
Views & Real-time JSON APIs ของระบบ COMSC4
"""
import csv
import json
import random
import re
import secrets
import socket
import uuid
from collections import Counter
from datetime import date, datetime, timedelta
from functools import wraps
from pathlib import Path

from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.core.files.storage import default_storage
from django.db import transaction
from django.db.models import Count, Max, Q, Sum
from django.db.models.functions import Coalesce
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.html import strip_tags
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from .clang_worksheets import (
    challenge_has_video_typing_gate,
    get_student_variant_index,
    is_multipart_worksheet,
    sanitize_challenge_for_client,
    validate_clang_video_gate,
)
from .eduprint_client import (
    get_eduprint_client,
    get_eduprint_config_summary,
    update_eduprint_env_config,
)
from .excel_import import (
    STUDENT_COLUMNS,
    STUDENT_COLUMNS_TH,
    build_workbook,
    compute_eduprint_roster_diff,
    csv_template_response,
    import_students_file,
    import_students_from_preview,
    normalize_header_text,
    preview_students,
    preview_students_from_eduprint,
    resolve_classroom_code,
    students_export_workbook,
    students_template_data,
    students_template_workbook,
    workbook_response,
)
from .middleware import get_client_ip, get_device_summary
from .models import (
    AcademicYear,
    AIQuiz, AIQuizAttempt, AIQuizQuestion,
    ActivityAnswerKeyItem, ActivityBulkGradeBatch, ActivityExtensionRequest,
    ActivityGradingTier, ActivityGroup, ActivityGroupMember,
    ActivityInteractiveState, ActivityPresentationDraw, ActivitySubmission,
    AttendanceRecord, AttendanceSession,
    BingoCard, BingoDrawnNumber, BingoRoom, BingoWinner,
    Classroom, LabRoomLayout, LearningActivity, LessonAccessLog, LessonContent,
    LottoResult, LottoSession,
    ScoreLog, ScorePeriod, ScoreRule,
    SortingActivity, SortingExamRecord, SortingScore,
    StudentMaterialCheck, ScoreRankTier, SystemSetting, User, UserProfile, UserSession,
    VoteSummaryCoverImage, VoteSummaryQuestion, VoteSummaryReport,
)
from .services import (
    ALGO_MODULES_META,
    DEFAULT_SCORE_RANK_TIERS,
    GAME_SCORE_RULE_CODES,
    SYSTEM_RULE_LINK_CHOICES,
    VALID_AUTO_SEAT_DIRECTIONS,
    approve_extension_request,
    assign_student_to_activity_group,
    auto_close_expired_attendance_sessions,
    award_points_by_rule,
    build_academic_year_files_summary,
    build_auto_seat_numbers,
    build_default_grading_tiers,
    build_google_oauth_authorize_url,
    build_google_oauth_redirect_uri,
    build_non_full_score_feedback,
    build_room_period_stats_tabs,
    build_sorting_steps,
    bulk_grade_activity_submissions,
    bulk_grade_filtered_ungraded_submissions,
    calculate_sorting_score,
    check_bingo_win_patterns,
    clear_semester_scores_and_submissions,
    compute_bingo_number_hits,
    compute_group_max_size,
    compute_period_structure,
    compute_student_period_scores,
    compute_student_rank_overview,
    copy_classroom_layout,
    copy_lessons_and_activities_to_academic_year,
    create_new_academic_year,
    delete_activity_files_for_year,
    delete_all_data_for_academic_year,
    delete_attendance_session_and_recalculate,
    delete_sorting_activity_and_recalculate,
    delete_students_queryset,
    draw_next_bingo_number,
    ensure_academic_year_exists,
    ensure_activity_default_grading_tiers,
    ensure_activity_room_groups,
    ensure_attendance_consider_rules,
    ensure_default_algorithm_lessons,
    ensure_default_clang_lessons,
    ensure_default_lab_rooms,
    ensure_default_score_rank_tiers,
    ensure_default_score_rules,
    ensure_period2_interactive_worksheets,
    ensure_video_worksheets_from_lessons,
    evaluate_qa_itemized_answers,
    evaluate_student_submission_with_ai,
    filter_sorting_qs_by_room,
    finalize_lotto_session_scores,
    finalize_score_period,
    unfinalize_score_period,
    finalize_sorting_exam_record,
    fix_youtube_iframes_html,
    generate_ai_quiz_questions,
    generate_interactive_worksheet_challenge,
    generate_pkce_pair,
    generate_student_bingo_grid,
    generate_unique_student_username,
    get_active_score_period,
    get_active_students_qs,
    get_algo_module_meta,
    get_bingo_room_label,
    get_current_academic_year,
    get_current_semester,
    get_default_activity_max_score,
    get_effective_drawn_list_and_set,
    get_effective_drawn_qs,
    get_effective_period_max_score,
    get_google_oauth_config,
    get_group_source_activities_for_room,
    get_latest_attendance_room_code,
    get_lotto_eligible_students_qs,
    get_next_activity_bulk_grade_info,
    get_registered_student_ids,
    get_room_group_activity_and_members_map,
    get_semester_classrooms,
    get_semester_room_codes,
    get_sorting_room_filter_label,
    get_student_activity_access,
    get_student_activity_prereq_status,
    get_system_rule_link_choices,
    get_user_ui_preferences,
    get_valid_student_bingo_picks,
    is_student_allowed_in_current_semester,
    move_activity_order,
    move_lesson_order,
    normalize_bingo_room_filter,
    normalize_sorting_room_filter,
    parse_gdrive_folder_id,
    process_cropped_or_rotated_avatar,
    recalculate_all_students_total_scores,
    recalculate_period_students_scores,
    reject_extension_request,
    remember_activity_max_score,
    renumber_activities_order,
    renumber_lessons_units,
    reset_all_games_for_academic_year,
    resolve_score_rank,
    reward_sorting_exam_top_x,
    room_matches_sorting_filter,
    save_user_ui_preferences,
    seed_initial_comsc4_data,
    seed_sample_activities_room01,
    serialize_activity_groups_for_room,
    switch_current_academic_year,
    sync_activities_score_period,
    sync_presentation_draw_score_log,
    sync_submission_score_log,
    toggle_student_material_check,
    update_academic_year_info,
    upload_file_to_gdrive,
    validate_interactive_worksheet_submission,
    validate_student_bingo_pick,
    verify_admin_latest_password,
    verify_gdrive_folder_access,
    verify_google_oauth_code_and_fetch_identity,
)
from .vote_summary_service import (
    analyze_vote_summary_report,
    auto_detect_vote_schema,
    build_vote_summary_docx,
    build_vote_summary_pdf,
    build_vote_summary_template_data,
    build_vote_summary_template_workbook,
    fetch_google_sheet_rows,
    generate_qualitative_summary_text,
    parse_uploaded_vote_file,
)
from .homeroom import (
    build_custom_report_excel_bytes,
    collect_student_report_rows,
    get_report_field_catalog,
    paginate_report_rows,
)
from .ai_answer_keys import (
    ensure_ai_answer_keys_for_all_activities,
    generate_ai_answer_for_question,
)
from .view_helpers import (
    _parse_check_date,
    _safe_float,
    _safe_int,
    is_dangerous_upload_filename,
    teacher_required,
)
from .views_games import (
    _sorting_short_code,
    _build_sorting_live_data,
    _guard_games_semester,
    student_algo_game_view,
    teacher_algo_game_view,
    student_sorting_view,
    api_sorting_heartbeat,
    api_sorting_progress,
    api_sorting_submit,
    api_sorting_broadcast_play,
    api_sorting_live_board,
    api_sorting_student_history,
    teacher_sorting_export_csv_view,
    student_bingo_list_view,
    student_bingo_play_view,
    _build_bingo_drawn_scope_map,
    _build_bingo_drawn_by_room,
    api_bingo_state,
    api_bingo_draw,
    api_bingo_grant_picker,
    api_bingo_student_accept,
    api_bingo_student_pick,
    api_bingo_student_forfeit,
    student_lotto_view,
    teacher_sorting_manage_view,
    teacher_sorting_summary_view,
    _build_bingo_stats_context,
    teacher_bingo_manage_view,
    teacher_bingo_control_view,
    teacher_bingo_stats_view,
    _get_lotto_pending_points,
    _parse_lotto_filter_params,
    teacher_lotto_manage_view,
    api_lotto_draw,
    api_lotto_remove_result,
    api_lotto_finalize,
    api_lotto_state,
)


def admin_required(view_func):
    @wraps(view_func)
    @login_required
    def _wrapped(request, *args, **kwargs):
        if not request.user.is_admin_role:
            messages.error(request, 'หน้านี้สำหรับ Admin ผู้ดูแลระบบสูงสุดเท่านั้น')
            return redirect('core:home')
        return view_func(request, *args, **kwargs)
    return _wrapped


def _get_safe_next_url(request, candidate=''):
    raw = (candidate or request.POST.get('next') or request.GET.get('next') or '').strip()
    if raw and url_has_allowed_host_and_scheme(
        raw,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return raw
    return ''


def _finalize_user_login(request, user, force_takeover=False):
    """
    ตรวจสอบเงื่อนไข 1 Session ต่อบัญชี (A.1 / A.2):
    - หากผู้ใช้มี Session ที่ยัง Active อยู่ในระบบจากอุปกรณ์อื่น และยังไม่ได้กดยืนยัน force_takeover
      จะเก็บ pending_login_user_id ใน session แล้วพาไปหน้าเลือกอุปกรณ์ (Session Conflict Choice)
    """
    setting = SystemSetting.get()
    enforce = (
        (user.is_student_role and setting.enforce_single_session_student)
        or (user.is_teacher_role and setting.enforce_single_session_staff)
    )

    if not request.session.session_key:
        request.session.create()
    cur_key = request.session.session_key

    if enforce and not force_takeover and user.current_session_key and user.current_session_key != cur_key:
        active_old = UserSession.objects.filter(
            user=user, session_token=user.current_session_key, is_active=True
        ).first()
        if active_old:
            request.session['pending_login_user_id'] = user.pk
            request.session['pending_old_device'] = active_old.device_info or user.current_device_info or 'อุปกรณ์อื่น'
            request.session['pending_old_time'] = active_old.last_active.strftime('%d/%m/%Y %H:%M:%S')
            return redirect('core:session_conflict')

    # ปิด Session เดิมทั้งหมดแล้วเข้าสู่ระบบบนอุปกรณ์นี้
    UserSession.objects.filter(user=user, is_active=True).update(is_active=False)
    login(request, user)
    if not request.session.session_key:
        request.session.save()
    new_key = request.session.session_key
    device_str = get_device_summary(request)
    ip_str = get_client_ip(request)

    user.current_session_key = new_key
    user.current_device_info = device_str
    user.save(update_fields=['current_session_key', 'current_device_info'])

    UserSession.objects.create(
        user=user,
        session_token=new_key,
        device_info=device_str,
        ip_address=ip_str,
        is_active=True,
    )
    request.session.pop('pending_login_user_id', None)
    next_url = _get_safe_next_url(request, request.session.pop('post_login_next_url', ''))
    if next_url:
        return redirect(next_url)
    return redirect('core:home')


# =============================================================================
# ระบบล็อกอิน (Google OAuth @debsirin.ac.th + Username/Password + 1-Session Choice)
# =============================================================================
def csrf_failure_view(request, reason=''):
    """จัดการกรณี CSRF Token หมดอายุหรือแท็บค้างอย่างนุ่มนวล แทนหน้า Error 403 ดิบ"""
    auth_paths = {'/login/', '/login/google-oauth/', '/login/session-conflict/', '/logout/'}
    if request.path in auth_paths:
        messages.warning(
            request,
            'หน้าเข้าสู่ระบบหมดอายุ หรือมีการสลับ/ออกจากระบบในแท็บอื่น กรุณาลองเข้าสู่ระบบใหม่อีกครั้ง',
        )
        return redirect('core:login')
    return render(request, 'auth/csrf_error.html', {'reason': reason}, status=403)


def home_redirect_view(request):
    if User.objects.count() == 0:
        seed_initial_comsc4_data()
    if not request.user.is_authenticated:
        return redirect('core:login')
    if request.user.is_teacher_role:
        return redirect('core:teacher_dashboard')
    return redirect('core:student_attendance')


@never_cache
def login_view(request):
    if User.objects.count() == 0:
        seed_initial_comsc4_data()
    if request.user.is_authenticated:
        return redirect('core:home')

    setting = SystemSetting.get()
    cur_yr = get_current_academic_year()

    if request.method == 'POST':
        login_mode = request.POST.get('login_mode', 'staff')
        if login_mode == 'staff':
            username = (request.POST.get('username') or '').strip()
            password = (request.POST.get('password') or '').strip()
            client_ip = get_client_ip(request)
            norm_uname = re.sub(r'[^a-z0-9_.@-]', '_', username.lower())[:64] or 'empty'
            rl_user_key = f'comsc4_login_fail_u_{client_ip}_{norm_uname}'
            rl_ip_key = f'comsc4_login_fail_ip_{client_ip}'
            user_fails = int(cache.get(rl_user_key) or 0)
            ip_fails = int(cache.get(rl_ip_key) or 0)
            if user_fails >= 8 or ip_fails >= 25:
                messages.error(
                    request,
                    'พยายามเข้าสู่ระบบผิดพลาดเกินจำนวนครั้งที่กำหนด กรุณารอ 5 นาทีแล้วลองใหม่อีกครั้ง',
                )
                oauth_cfg = get_google_oauth_config(setting)
                return render(request, 'auth/login.html', {
                    'site_setting': setting,
                    'google_oauth_configured': oauth_cfg['is_configured'],
                    'google_oauth_redirect_uri': build_google_oauth_redirect_uri(request),
                    'next_url': _get_safe_next_url(request),
                }, status=429)
            user = authenticate(request, username=username, password=password)
            if not user or not user.is_active:
                user = None
                by_staff = User.objects.filter(
                    role__in=[User.ROLE_ADMIN, User.ROLE_TEACHER], is_active=True
                ).filter(Q(username__iexact=username) | Q(email__iexact=username)).first()
                if by_staff and by_staff.check_password(password):
                    user = by_staff
                else:
                    clean_sid = username[1:] if username.lower().startswith('s') and username[1:].isdigit() else username
                    by_stu = get_active_students_qs(cur_yr).filter(
                        Q(username__iexact=username) | Q(email__iexact=username) | Q(student_id=clean_sid)
                    ).first()
                    if by_stu and by_stu.check_password(password):
                        user = by_stu
            if user and user.is_active:
                if user.is_teacher_role or user.allow_password_login:
                    if user.is_student_role:
                        allowed_sem, err_sem = is_student_allowed_in_current_semester(user)
                        if not allowed_sem:
                            messages.error(request, err_sem)
                            return redirect('core:login')
                    cache.delete(rl_user_key)
                    return _finalize_user_login(request, user) if not _get_safe_next_url(request) else (
                        request.session.__setitem__('post_login_next_url', _get_safe_next_url(request))
                        or _finalize_user_login(request, user)
                    )
                messages.error(
                    request,
                    'บัญชีนักเรียนทั่วไปกรุณาเข้าสู่ระบบผ่านปุ่ม Google OAuth (@debsirin.ac.th) ทางด้านซ้าย '
                    '(เฉพาะผู้ดูแลหรือบัญชีกรณีพิเศษเท่านั้นที่ล็อกอินด้วยรหัสผ่านได้)'
                )
            else:
                cache.set(rl_user_key, user_fails + 1, 300)
                cache.set(rl_ip_key, ip_fails + 1, 300)
                messages.error(request, 'ชื่อผู้ใช้หรือรหัสผ่านไม่ถูกต้อง')

    oauth_cfg = get_google_oauth_config(setting)
    return render(request, 'auth/login.html', {
        'site_setting': setting,
        'google_oauth_configured': oauth_cfg['is_configured'],
        'google_oauth_redirect_uri': build_google_oauth_redirect_uri(request),
        'next_url': _get_safe_next_url(request),
    })


@never_cache
def google_oauth_login_view(request):
    """
    เริ่มกระบวนการ Google OAuth 2.0 + OIDC Authorization Code Flow with PKCE (S256):
    - ไม่อนุญาตให้พิมพ์อีเมลแล้วเข้าสู่ระบบตรงๆ โดยไม่ผ่านการยืนยันตัวตนจาก Google
    - สร้าง state, nonce และ PKCE code_verifier/code_challenge แล้วส่งผู้ใช้ไปหน้าลงชื่อเข้าใช้ของ Google
    """
    oauth_cfg = get_google_oauth_config()
    if not oauth_cfg['is_configured']:
        messages.error(
            request,
            'ยังไม่ได้ตั้งค่า Google OAuth Client ID และ Client Secret — '
            'กรุณากำหนด GOOGLE_OAUTH_CLIENT_ID, GOOGLE_OAUTH_CLIENT_SECRET และ GOOGLE_OAUTH_REDIRECT_URI ใน Environment Variable (.env) '
            'หรือให้ผู้ดูแลระบบตั้งค่าในเมนู "ตั้งค่าทั่วไป สีธีม OAuth & AI" ก่อนใช้งาน',
        )
        return redirect('core:login')

    state = secrets.token_urlsafe(32)
    nonce = secrets.token_urlsafe(24)
    code_verifier, code_challenge = generate_pkce_pair()
    redirect_uri = build_google_oauth_redirect_uri(request)

    request.session['google_oauth_state'] = state
    request.session['google_oauth_nonce'] = nonce
    request.session['google_oauth_code_verifier'] = code_verifier
    request.session['google_oauth_redirect_uri'] = redirect_uri
    request.session['google_oauth_ts'] = int(timezone.now().timestamp())

    safe_next = _get_safe_next_url(request)
    if safe_next:
        request.session['post_login_next_url'] = safe_next
    else:
        request.session.pop('post_login_next_url', None)

    auth_url = build_google_oauth_authorize_url(
        oauth_cfg['client_id'],
        redirect_uri,
        state,
        nonce,
        allowed_domain=oauth_cfg['allowed_domain'],
        code_challenge=code_challenge,
    )
    return redirect(auth_url)


@never_cache
def google_oauth_callback_view(request):
    """
    รับ Authorization Code จาก Google ตรวจสอบ state, แลก Token พร้อม PKCE code_verifier + ตรวจ ID Token/UserInfo กับ Google จริง
    แล้วจับคู่อีเมลที่ยืนยันแล้วกับบัญชี Admin/ครู หรือบัญชีนักเรียนในปีการศึกษาปัจจุบัน
    """
    oauth_session_keys = (
        'google_oauth_state',
        'google_oauth_nonce',
        'google_oauth_code_verifier',
        'google_oauth_redirect_uri',
        'google_oauth_ts',
    )
    oauth_error = (request.GET.get('error') or '').strip()
    if oauth_error:
        for k in oauth_session_keys:
            request.session.pop(k, None)
        request.session.pop('post_login_next_url', None)
        if oauth_error == 'access_denied':
            messages.warning(request, 'คุณได้ยกเลิกการเข้าสู่ระบบด้วยบัญชี Google')
        else:
            messages.error(request, f'Google ปฏิเสธการยืนยันตัวตน: {oauth_error}')
        return redirect('core:login')

    expected_state = request.session.pop('google_oauth_state', '')
    expected_nonce = request.session.pop('google_oauth_nonce', '')
    code_verifier = request.session.pop('google_oauth_code_verifier', '')
    expected_redirect_uri = request.session.pop('google_oauth_redirect_uri', '')
    oauth_ts = int(request.session.pop('google_oauth_ts', 0) or 0)

    code = (request.GET.get('code') or '').strip()
    state = (request.GET.get('state') or '').strip()
    now_ts = int(timezone.now().timestamp())

    if (
        not expected_state
        or not state
        or not secrets.compare_digest(expected_state, state)
        or not code
        or not code_verifier
        or not oauth_ts
        or (now_ts - oauth_ts) > 600
    ):
        request.session.pop('post_login_next_url', None)
        messages.error(request, 'รหัสยืนยันความปลอดภัย (OAuth State / PKCE) ไม่ถูกต้องหรือหมดอายุ กรุณากดเข้าสู่ระบบด้วย Google ใหม่อีกครั้ง')
        return redirect('core:login')

    oauth_cfg = get_google_oauth_config()
    if not oauth_cfg['is_configured']:
        request.session.pop('post_login_next_url', None)
        messages.error(request, 'ยังไม่ได้ตั้งค่า Google OAuth Client ID และ Client Secret')
        return redirect('core:login')

    try:
        identity = verify_google_oauth_code_and_fetch_identity(
            code=code,
            redirect_uri=expected_redirect_uri or build_google_oauth_redirect_uri(request),
            client_id=oauth_cfg['client_id'],
            client_secret=oauth_cfg['client_secret'],
            expected_nonce=expected_nonce,
            code_verifier=code_verifier,
        )
    except Exception as ex:
        request.session.pop('post_login_next_url', None)
        messages.error(request, f'การยืนยันตัวตนกับ Google ไม่สำเร็จ: {ex}')
        return redirect('core:login')

    email = (identity.get('email') or '').strip().lower()
    if not identity.get('email_verified') or '@' not in email:
        messages.error(request, 'บัญชี Google นี้ยังไม่ได้ยืนยันอีเมล จึงไม่สามารถเข้าสู่ระบบได้')
        return redirect('core:login')

    allowed_domain = oauth_cfg['allowed_domain']
    local_part, domain_part = email.split('@', 1)
    hd_val = (identity.get('hd') or '').strip().lower()
    if domain_part != allowed_domain or (hd_val and hd_val != allowed_domain):
        messages.error(
            request,
            f'ปฏิเสธการเข้าสู่ระบบ: ต้องใช้อีเมลโรงเรียนโดเมน @{allowed_domain} เท่านั้น (บัญชี Google ที่ใช้คือ {email})',
        )
        return redirect('core:login')

    cur_yr = get_current_academic_year()

    # 1. ตรวจสอบว่าเป็น Admin/ครู ที่ลงทะเบียนอีเมลโรงเรียนและอนุญาต Google OAuth หรือไม่ (A.2)
    staff_user = User.objects.filter(
        email__iexact=email,
        role__in=[User.ROLE_ADMIN, User.ROLE_TEACHER],
        allow_google_oauth=True,
        is_active=True,
    ).first()
    if staff_user:
        messages.success(request, f'ยืนยันตัวตน Google สำเร็จ ({staff_user.get_full_name()})')
        return _finalize_user_login(request, staff_user)

    # 2. ตรวจสอบรูปแบบอีเมลนักเรียน s[เลขประจำตัว 5 หลัก]@debsirin.ac.th ในปีการศึกษาปัจจุบัน (A.1)
    m = re.match(r'^s(\d{5})$', local_part, re.IGNORECASE)
    if not m:
        messages.error(
            request,
            f'บัญชี Google {email} ไม่มีสิทธิ์เข้าใช้งานในระบบ (ไม่ใช่บัญชีครู/ผู้ดูแลที่ลงทะเบียน และไม่ตรงรูปแบบนักเรียน s[5 หลัก]@{allowed_domain})',
        )
        return redirect('core:login')

    extracted_student_id = m.group(1)
    student = User.objects.filter(
        student_id=extracted_student_id,
        role=User.ROLE_STUDENT,
        academic_year=cur_yr,
        is_active=True,
    ).first()

    if not student:
        messages.error(
            request,
            f'ไม่พบเลขประจำตัวนักเรียน {extracted_student_id} (จากอีเมล {email}) ในฐานข้อมูลปีการศึกษา {cur_yr}',
        )
        return redirect('core:login')

    allowed_sem, err_sem = is_student_allowed_in_current_semester(student)
    if not allowed_sem:
        messages.error(request, err_sem)
        return redirect('core:login')

    if student.email.lower() != email:
        student.email = email
        student.save(update_fields=['email'])

    messages.success(
        request,
        f'ยืนยันตัวตน Google OAuth สำเร็จ: รหัสนักเรียน {student.student_id} ({student.get_full_name()})',
    )
    return _finalize_user_login(request, student)


@never_cache
def session_conflict_view(request):
    """
    A.1 หน้าจอให้ผู้ใช้งานเลือกว่าจะ:
    1) ใช้งานต่อที่อุปกรณ์ใหม่ (เตะอุปกรณ์เดิมออกทันที)
    2) คงอุปกรณ์เดิมไว้ (ยกเลิกการล็อกอินที่อุปกรณ์ใหม่นี้)
    """
    pending_uid = request.session.get('pending_login_user_id')
    if not pending_uid:
        return redirect('core:login')

    user = User.objects.filter(pk=pending_uid, is_active=True).first()
    if not user:
        request.session.pop('pending_login_user_id', None)
        return redirect('core:login')

    if request.method == 'POST':
        choice = request.POST.get('choice')
        if choice == 'new_device':
            messages.info(request, 'สลับมาใช้งานบนอุปกรณ์ใหม่เรียบร้อยแล้ว (อุปกรณ์เดิมถูกตัดออกจากระบบ)')
            return _finalize_user_login(request, user, force_takeover=True)
        else:
            request.session.pop('pending_login_user_id', None)
            messages.info(request, 'ยกเลิกการเข้าสู่ระบบบนอุปกรณ์นี้ เพื่อคงการใช้งานที่อุปกรณ์เดิม')
            return redirect('core:login')

    return render(request, 'auth/session_conflict.html', {
        'conflict_user': user,
        'old_device': request.session.get('pending_old_device', 'อุปกรณ์อื่น'),
        'old_time': request.session.get('pending_old_time', '-'),
        'new_device': get_device_summary(request),
    })


def logout_view(request):
    if request.user.is_authenticated:
        cur_key = request.session.session_key
        if cur_key:
            UserSession.objects.filter(user=request.user, session_token=cur_key).update(is_active=False)
        if request.user.current_session_key == cur_key:
            User.objects.filter(pk=request.user.pk).update(current_session_key='', current_device_info='')
    logout(request)
    return redirect('core:login')


# =============================================================================
# หน้าสำหรับนักเรียน (Student Views)
# =============================================================================
def _resolve_saved_period_id(user, raw_period_param, periods, pref_key, fallback_pref_key=None):
    """คืน period_id ที่เลือกอยู่พร้อมบันทึก/กู้คืนจาก UserProfile.ui_preferences_json"""
    valid_ids = [p.id for p in periods]
    if not valid_ids:
        return 0
    raw = (raw_period_param or '').strip()
    if raw.isdigit() and int(raw) in valid_ids:
        chosen_id = int(raw)
        if getattr(user, 'is_student_role', False):
            save_user_ui_preferences(user, {pref_key: chosen_id})
        return chosen_id
    prefs = get_user_ui_preferences(user) if getattr(user, 'is_student_role', False) else {}
    saved_val = prefs.get(pref_key) or (prefs.get(fallback_pref_key) if fallback_pref_key else None)
    if isinstance(saved_val, int) and saved_val in valid_ids:
        return saved_val
    if isinstance(saved_val, str) and saved_val.isdigit() and int(saved_val) in valid_ids:
        return int(saved_val)
    return valid_ids[0]


@login_required
def student_dashboard_view(request):
    student = request.user
    student.recalculate_total_score()
    cur_yr = (student.academic_year if student.is_student_role else '') or get_current_academic_year()
    cur_sem = get_current_semester()
    recent_scores = student.score_logs.filter(academic_year=cur_yr).filter(
        Q(score_period__semester=cur_sem) | Q(score_period__isnull=True, semester=cur_sem)
    ).select_related('rule', 'score_period')[:8]
    active_sorting = SortingActivity.objects.filter(academic_year=cur_yr, semester=cur_sem, is_active=True)[:3]
    active_bingo = BingoRoom.objects.filter(academic_year=cur_yr, semester=cur_sem, status__in=[BingoRoom.STATUS_OPEN, BingoRoom.STATUS_PLAYING])[:3]
    active_lotto = LottoSession.objects.filter(academic_year=cur_yr, semester=cur_sem, is_open=True)[:2]
    open_attendance = AttendanceSession.objects.filter(academic_year=cur_yr, semester=cur_sem, is_open=True)
    if student.classroom:
        open_attendance = open_attendance.filter(classroom=student.classroom)

    classmates = get_active_students_qs(cur_yr, room_code=student.room_code).order_by('class_number', 'student_id')
    my_lotto_wins = list(
        LottoResult.objects.filter(student=student, session__academic_year=cur_yr, session__semester=cur_sem, removed=False)
        .select_related('session')
        .order_by('-created_at', '-id')
    )
    my_lotto_count = len(my_lotto_wins)
    my_lotto_points = round(sum(float(w.points_awarded or 0.0) for w in my_lotto_wins if w.is_awarded), 2)
    tiers = ensure_default_score_rank_tiers()
    periods = list(ScorePeriod.objects.filter(academic_year=cur_yr, semester=cur_sem).order_by('order_no', 'id'))
    rank_overview = compute_student_rank_overview(student, periods=periods, tiers=tiers)
    active_period_id = _resolve_saved_period_id(
        student, request.GET.get('period_id'), periods, 'dashboard_period_id', fallback_pref_key='scores_period_id'
    )
    period_tabs = build_room_period_stats_tabs(student, student.room_code or '01', periods=periods, tiers=tiers)

    # Learning Path (18-stage visual progress map for student dashboard)
    lp_activities = [
        a for a in LearningActivity.objects.filter(
            academic_year=cur_yr, semester=cur_sem
        ).select_related('score_period', 'lesson').order_by('score_period__order_no', 'order_no', 'id')
        if a.applies_to_room(student.room_code)
    ]
    lp_submitted = set(
        ActivitySubmission.objects.filter(
            student=student, activity__in=lp_activities
        ).values_list('activity_id', flat=True)
    )
    learning_path = []
    learning_path_next = None
    first_unsubmitted_found = False
    for idx, a in enumerate(lp_activities, start=1):
        prereq = get_student_activity_prereq_status(
            a, student, ordered_activities=lp_activities, submitted_ids=lp_submitted
        )
        if a.id in lp_submitted:
            st_code = 'done'
        elif prereq['is_prereq_locked']:
            st_code = 'locked'
        elif not first_unsubmitted_found:
            st_code = 'current'
            first_unsubmitted_found = True
        else:
            st_code = 'open'
        node = {
            'step_no': idx,
            'order_no': a.order_no,
            'title': a.title,
            'activity_id': a.id,
            'lesson_id': a.lesson_id,
            'status': st_code,
        }
        learning_path.append(node)
        if st_code == 'current':
            learning_path_next = node
    lp_total = len(learning_path)
    lp_done = len(lp_submitted)
    lp_pct = round(lp_done * 100 / lp_total) if lp_total else 0

    return render(request, 'student/dashboard.html', {
        'recent_scores': recent_scores,
        'active_sorting': active_sorting,
        'active_bingo': active_bingo,
        'active_lotto': active_lotto,
        'open_attendance': open_attendance,
        'classmates': classmates,
        'my_lotto_wins': my_lotto_wins,
        'my_lotto_count': my_lotto_count,
        'my_lotto_points': my_lotto_points,
        'rank_overview': rank_overview,
        'period_tabs': period_tabs,
        'active_period_id': active_period_id,
        'learning_path': learning_path,
        'learning_path_done': lp_done,
        'learning_path_total': lp_total,
        'learning_path_pct': lp_pct,
        'learning_path_next': learning_path_next,
    })


@login_required
def student_profile_view(request):
    """A.4 หน้าโปรไฟล์นักเรียน: อัปโหลดรูป หมุนรูป และ Crop รูปสัดส่วน 1:1 + แก้ไขข้อมูลที่อนุญาต"""
    user = request.user
    profile, _ = UserProfile.objects.get_or_create(user=user)

    if request.method == 'POST':
        action = request.POST.get('action', 'update_info')
        if action == 'upload_cropped_avatar':
            import io as _io
            import base64 as _base64
            from .homeroom.photo_review import record_rejected_student_photo
            from .homeroom_views import add_students_to_waitlist
            from .models import HomeroomWaitlistEntry
            from .services import StudentPhotoValidationError
            cropped_b64 = request.POST.get('cropped_image_data', '')
            uploaded_file = request.FILES.get('avatar_file')
            rotate_deg = _safe_int(request.POST.get('rotate_deg'), 0)
            setting = SystemSetting.get()
            is_hr_stu = user.is_student_role and setting.is_homeroom_student(user)

            raw_photo_bytes = b''
            if cropped_b64 and ',' in cropped_b64:
                try:
                    raw_photo_bytes = _base64.b64decode(cropped_b64.split(',', 1)[1])
                except Exception:
                    raw_photo_bytes = b''
            elif uploaded_file:
                try:
                    uploaded_file.seek(0)
                    raw_photo_bytes = uploaded_file.read()
                    uploaded_file.seek(0)
                except Exception:
                    raw_photo_bytes = b''

            try:
                process_cropped_or_rotated_avatar(
                    user,
                    uploaded_file=uploaded_file,
                    cropped_base64=cropped_b64,
                    rotate_deg=rotate_deg,
                    enforce_face_check=is_hr_stu,
                )
                messages.success(request, 'อัปโหลด ตรวจสอบใบหน้า Auto-Crop และปรับขนาดรูปประจำตัวเรียบร้อยแล้ว')
            except StudentPhotoValidationError as vex:
                hr_room = setting.get_homeroom_code()
                if is_hr_stu and hr_room:
                    cur_yr = get_current_academic_year()
                    if raw_photo_bytes:
                        record_rejected_student_photo(user, raw_photo_bytes, vex.errors, cur_yr, hr_room)
                    if setting.homeroom_photo_strict_waitlist:
                        add_students_to_waitlist(
                            [user],
                            reason='อัปโหลดรูปประจำตัวไม่ถูกต้อง: ' + '; '.join(vex.errors),
                            source_type=HomeroomWaitlistEntry.SOURCE_PHOTO,
                            room_code=hr_room,
                            academic_year=cur_yr,
                            actor=user,
                            source_ref=f'photo_invalid_{cur_yr}_{user.id}',
                        )
                        messages.error(
                            request,
                            'รูปประจำตัวไม่ผ่านเกณฑ์ตรวจสอบ: ' + ' / '.join(vex.errors)
                            + ' — ระบบได้นำรายชื่อเข้าตารางว่าที่อัตโนมัติ และส่งรูปให้ครูพิจารณาแล้ว กรุณาอัปโหลดรูปหน้าตรงที่ชัดเจนใหม่อีกครั้ง',
                        )
                    else:
                        messages.warning(
                            request,
                            'รูปประจำตัวไม่ผ่านเกณฑ์ตรวจสอบ: ' + ' / '.join(vex.errors)
                            + ' — กรุณาอัปโหลดรูปหน้าตรงที่ชัดเจนใหม่ หรือรอครูที่ปรึกษาตรวจสอบอนุมัติรูปนี้',
                        )
                else:
                    messages.error(request, 'รูปประจำตัวไม่ผ่านเกณฑ์ตรวจสอบ: ' + ' / '.join(vex.errors))
            except Exception as ex:
                messages.error(request, f'ไม่สามารถบันทึกรูปภาพได้: {ex}')
            return redirect('core:student_profile')

        elif action == 'delete_avatar':
            if user.profile_photo:
                user.profile_photo.delete(save=True)
            profile.profile_image_url = ''
            profile.save()
            messages.info(request, 'ลบรูปประจำตัวเรียบร้อยแล้ว ระบบจะใช้รูปเริ่มต้นตามตัวอักษร')
            return redirect('core:student_profile')

        elif action == 'update_info':
            profile.bio = (request.POST.get('bio') or '').strip()
            profile.phone = (request.POST.get('phone') or '').strip()
            profile.save()
            group_name = (request.POST.get('group_name') or '').strip()
            if group_name:
                user.group_name = group_name
                user.save(update_fields=['group_name'])
            messages.success(request, 'บันทึกข้อมูลโปรไฟล์เรียบร้อยแล้ว')
            return redirect('core:student_profile')

    active_sessions = user.user_sessions.filter(is_active=True)[:5]
    return render(request, 'student/profile.html', {
        'profile': profile,
        'active_sessions': active_sessions,
    })


@login_required
def student_lessons_view(request):
    """เนื้อหาบทเรียนและแบบสอบถาม/แบบทดสอบภายในแต่ละบทเรียน"""
    cur_yr = (request.user.academic_year if request.user.is_student_role else '') or get_current_academic_year()
    cur_sem = get_current_semester()
    ensure_default_algorithm_lessons(academic_year=cur_yr, semester=cur_sem)
    lessons = list(LessonContent.objects.filter(academic_year=cur_yr, semester=cur_sem, is_published=True).order_by('unit_number', 'id'))
    raw_lid = (request.GET.get('lesson_id') or '').strip()
    if raw_lid == 'all':
        selected_lesson_id = 0
        if request.user.is_student_role:
            save_user_ui_preferences(request.user, {'lessons_lesson_id': 0})
    elif raw_lid.isdigit():
        selected_lesson_id = int(raw_lid)
        if request.user.is_student_role:
            save_user_ui_preferences(request.user, {'lessons_lesson_id': selected_lesson_id})
    elif request.user.is_student_role:
        prefs = get_user_ui_preferences(request.user)
        if 'lessons_lesson_id' in prefs:
            saved_lid = prefs.get('lessons_lesson_id') or 0
            selected_lesson_id = int(saved_lid) if str(saved_lid).isdigit() else 0
        else:
            selected_lesson_id = lessons[0].id if lessons else 0
    else:
        selected_lesson_id = lessons[0].id if lessons else 0

    active_quizzes = list(AIQuiz.objects.filter(academic_year=cur_yr, semester=cur_sem, is_active=True).prefetch_related('questions').order_by('id'))
    by_lesson = {}
    orphans = []
    for qz in active_quizzes:
        if qz.lesson_id:
            by_lesson.setdefault(qz.lesson_id, []).append(qz)
        else:
            orphans.append(qz)

    for idx, lesson in enumerate(lessons):
        l_quizzes = list(by_lesson.get(lesson.id, []))
        if idx == 0 and orphans:
            l_quizzes.extend(orphans)
        lesson.active_quizzes = l_quizzes

    # แสดงบทเรียนแยกหน่วยละ 1 หน้า (ไม่นำมาต่อเนื่องกัน)
    current_lesson = None
    prev_lesson = None
    next_lesson = None
    if selected_lesson_id:
        pos = next((i for i, l in enumerate(lessons) if l.id == selected_lesson_id), None)
        if pos is None:
            selected_lesson_id = 0
        else:
            current_lesson = lessons[pos]
            prev_lesson = lessons[pos - 1] if pos > 0 else None
            next_lesson = lessons[pos + 1] if pos < len(lessons) - 1 else None

    my_attempts = {
        a.quiz_id: a for a in AIQuizAttempt.objects.filter(student=request.user).order_by('created_at')
    }

    my_access = {}
    if request.user.is_student_role:
        if current_lesson and not request.session.get('_impersonate_teacher_id'):
            _record_lesson_access(request.user, current_lesson, 'view')
        my_access = {
            log.lesson_id: log for log in LessonAccessLog.objects.filter(student=request.user, lesson__in=lessons)
        }
    for lesson in lessons:
        lesson.my_access = my_access.get(lesson.id)

    user_room = (request.user.room_code or '').strip() if request.user.is_student_role else ''
    ordered_acts = [
        act for act in LearningActivity.objects.filter(
            academic_year=cur_yr, semester=cur_sem
        ).select_related('score_period', 'lesson').order_by('score_period__order_no', 'order_no', 'id')
        if (not request.user.is_student_role) or act.applies_to_room(user_room)
    ]
    submitted_act_ids = set(
        ActivitySubmission.objects.filter(
            student=request.user,
            activity__academic_year=cur_yr,
            activity__semester=cur_sem,
        ).values_list('activity_id', flat=True)
    ) if request.user.is_student_role else set()
    acts_by_lesson = {}
    for idx_a, act in enumerate(ordered_acts):
        act.is_submitted_by_me = (act.id in submitted_act_ids)
        if (
            request.user.is_student_role
            and act.require_prev_activity
            and not act.is_submitted_by_me
            and idx_a > 0
            and ordered_acts[idx_a - 1].id not in submitted_act_ids
        ):
            act.is_prereq_locked = True
            act.prereq_prev_activity = ordered_acts[idx_a - 1]
        else:
            act.is_prereq_locked = False
            act.prereq_prev_activity = None
        if act.lesson_id:
            acts_by_lesson.setdefault(act.lesson_id, []).append(act)
    for lesson in lessons:
        lesson.linked_activities = acts_by_lesson.get(lesson.id, [])

    return render(request, 'student/lessons.html', {
        'lessons': lessons,
        'current_lesson': current_lesson,
        'prev_lesson': prev_lesson,
        'next_lesson': next_lesson,
        'selected_lesson_id': selected_lesson_id,
        'my_attempts': my_attempts,
    })


def _record_lesson_access(student, lesson, action, extra=None):
    """บันทึกการเปิดบทเรียน / การทดลองชุดจำลอง / ความคืบหน้าวิดีโอของนักเรียน"""
    now = timezone.now()
    extra = extra or {}
    with transaction.atomic():
        log, _ = LessonAccessLog.objects.select_for_update().get_or_create(student=student, lesson=lesson)
        if action == 'view':
            log.view_count += 1
            log.first_viewed_at = log.first_viewed_at or now
            log.last_viewed_at = now
        elif action == 'video_progress':
            add_sec = max(0, min(120, _safe_int(extra.get('add_seconds'), 0)))
            pct = max(0, min(100, _safe_int(extra.get('pct'), 0)))
            log.video_watch_seconds += add_sec
            if pct > log.video_max_pct:
                log.video_max_pct = pct
            if not log.first_viewed_at:
                log.first_viewed_at = now
                log.view_count = max(1, log.view_count)
            log.last_viewed_at = now
        else:
            if action == 'anim':
                log.lab_anim_count += 1
            elif action == 'practice_step':
                log.lab_practice_count += 1
            elif action == 'practice_done':
                log.lab_practice_done_count += 1
            else:
                return log
            log.first_lab_at = log.first_lab_at or now
            log.last_lab_at = now
            # ทดลองชุดจำลองได้ก็ถือว่าเปิดบทเรียนแล้ว
            if not log.first_viewed_at:
                log.first_viewed_at = now
                log.last_viewed_at = now
                log.view_count = max(1, log.view_count)
        log.save()
    return log


@login_required
@require_POST
def api_lesson_track(request, lesson_id):
    """รับสัญญาณการทดลองชุดจำลองและความคืบหน้าการรับชมวิดีโอในบทเรียน"""
    if not request.user.is_student_role or request.session.get('_impersonate_teacher_id'):
        return JsonResponse({'ok': True, 'skipped': True})
    lesson = get_object_or_404(LessonContent, pk=lesson_id, is_published=True)
    action = (request.POST.get('action') or '').strip()
    if action not in ('anim', 'practice_step', 'practice_done', 'video_progress'):
        return JsonResponse({'ok': False, 'error': 'invalid action'}, status=400)
    extra = {
        'add_seconds': request.POST.get('add_seconds'),
        'pct': request.POST.get('pct'),
    }
    _record_lesson_access(request.user, lesson, action, extra=extra)
    return JsonResponse({'ok': True})


@login_required
def student_take_quiz_view(request, quiz_id):
    quiz = get_object_or_404(AIQuiz, pk=quiz_id, is_active=True)
    questions = list(quiz.questions.all())

    if request.method == 'POST':
        answers = {}
        correct_cnt = 0
        for q in questions:
            chosen = (request.POST.get(f'q_{q.id}') or '').strip().upper()
            answers[str(q.id)] = chosen
            if chosen == q.correct_choice.upper():
                correct_cnt += 1

        max_sc = round(len(questions) * float(quiz.points_per_question), 2)
        earned_sc = round(correct_cnt * float(quiz.points_per_question), 2)
        time_spent = _safe_int(request.POST.get('time_spent_seconds'), 0, min_val=0)

        already_attempted = AIQuizAttempt.objects.filter(quiz=quiz, student=request.user).exists()
        attempt = AIQuizAttempt.objects.create(
            quiz=quiz,
            student=request.user,
            score=earned_sc,
            max_score=max_sc,
            correct_count=correct_cnt,
            total_questions=len(questions),
            answers_json=json.dumps(answers),
            time_spent_seconds=time_spent,
        )

        if quiz.sync_to_total_score and not already_attempted and earned_sc > 0:
            q_yr = quiz.academic_year or get_current_academic_year()
            q_sem = (quiz.semester or get_current_semester()).strip() or '2'
            q_period = get_active_score_period(q_yr, semester=q_sem)
            ScoreLog.objects.create(
                student=request.user,
                score_period=q_period,
                academic_year=q_yr,
                semester=q_sem,
                points=earned_sc,
                reason=f'ทำแบบทดสอบ AI "{quiz.title}" ได้ {correct_cnt}/{len(questions)} ข้อ',
                source_module='quiz',
            )
            messages.success(request, f'ส่งแบบทดสอบสำเร็จ! ได้ {earned_sc}/{max_sc} คะแนน (บวกเข้าคะแนนรวมแล้ว)')
        else:
            messages.success(request, f'ส่งแบบทดสอบสำเร็จ! ได้ {earned_sc}/{max_sc} คะแนน')

        return render(request, 'student/quiz_result.html', {
            'quiz': quiz,
            'questions': questions,
            'attempt': attempt,
            'answers': answers,
        })

    return render(request, 'student/take_quiz.html', {
        'quiz': quiz,
        'questions': questions,
    })


@login_required
@require_POST
def api_activity_group_move(request, activity_id):
    """AJAX: นักเรียนลากกล่องชื่อตัวเองเข้ากลุ่ม หรือย้ายกลุ่ม (เรียงตามเลขที่)"""
    act = get_object_or_404(LearningActivity, pk=activity_id)
    target_gid = (request.POST.get('group_id') or '').strip()
    try:
        groups = assign_student_to_activity_group(act, request.user, target_group_id=target_gid)
        my_g = next((g for g in groups if g['is_mine']), None)
        return JsonResponse({
            'ok': True,
            'groups': groups,
            'my_group_id': my_g['id'] if my_g else None,
            'my_group_name': my_g['name'] if my_g else '',
        })
    except ValueError as ex:
        return JsonResponse({'ok': False, 'error': str(ex)}, status=400)


@login_required
def student_activities_view(request):
    """กิจกรรมของนักเรียน (เฉพาะผลงานตนเอง + แจ้งเตือนงานค้าง + ลากกล่องจับกลุ่ม + เฉพาะห้องที่กำหนด)"""
    cur_yr = (request.user.academic_year if request.user.is_student_role else '') or get_current_academic_year()
    cur_sem = get_current_semester()
    user_room = (request.user.room_code or '').strip()
    activities = [
        act for act in LearningActivity.objects.filter(academic_year=cur_yr, semester=cur_sem).select_related('score_period').order_by('score_period__order_no', 'order_no', 'id')
        if act.applies_to_room(user_room)
    ]
    if request.method == 'POST':
        action = (request.POST.get('action') or 'submit_work').strip()
        act_id = _safe_int(request.POST.get('activity_id'), 0, min_val=0)
        act = get_object_or_404(LearningActivity, pk=act_id)
        if not act.applies_to_room(user_room):
            messages.error(request, f'กิจกรรม "{act.title}" ไม่ได้กำหนดสำหรับห้องเรียนของคุณ')
            return redirect('core:student_activities')

        if action == 'request_extension':
            ext_access = get_student_activity_access(act, request.user)
            if ext_access.get('is_graded_locked'):
                messages.error(request, 'กิจกรรมนี้ตรวจและให้คะแนนแล้ว ไม่สามารถยื่นคำร้องส่งงานซ้ำได้อีก')
                return redirect(f'/student/activities/?activity_id={act.id}')
            reason = (request.POST.get('reason') or '').strip() or 'ขออนุญาตส่งงานล่าช้าเพิ่มเติม'
            pending_req = ActivityExtensionRequest.objects.filter(
                activity=act, student=request.user, status=ActivityExtensionRequest.STATUS_PENDING
            ).first()
            if pending_req:
                pending_req.reason = reason
                pending_req.save(update_fields=['reason'])
            else:
                ActivityExtensionRequest.objects.create(
                    activity=act,
                    student=request.user,
                    reason=reason,
                    status=ActivityExtensionRequest.STATUS_PENDING,
                )
            messages.success(request, f'ส่งคำร้องขอส่งงานล่าช้าสำหรับ "{act.title}" เรียบร้อยแล้ว กรุณารอครูผู้สอนอนุมัติ')
            return redirect('core:student_activities')

        submitted_ids_set = set(
            ActivitySubmission.objects.filter(
                student=request.user,
                activity__academic_year=cur_yr,
                activity__semester=cur_sem,
            ).values_list('activity_id', flat=True)
        )
        access = get_student_activity_access(
            act, request.user, ordered_activities=activities, submitted_ids=submitted_ids_set
        )
        if access['is_locked']:
            messages.error(request, f'ไม่สามารถส่งหรือแก้ไขงาน "{act.title}" ได้: {access["lock_reason"]}')
            return redirect(f'/student/activities/?activity_id={act.id}')

        work_title = (request.POST.get('work_title') or '').strip()
        work_text = (request.POST.get('work_text') or '').strip()
        work_file = request.FILES.get('work_file')
        if work_file:
            is_bad, bad_ext = is_dangerous_upload_filename(work_file.name)
            if is_bad:
                messages.error(request, f'ประเภทไฟล์ไม่ถูกต้อง — ไม่อนุญาตให้อัปโหลดไฟล์ประเภท {bad_ext} เพื่อความปลอดภัยของระบบ')
                return redirect(f'/student/activities/?activity_id={act.id}')
            allowed_exts = act.get_allowed_extensions_list()
            if allowed_exts:
                raw_name = (work_file.name or '').strip()
                file_ext = ('.' + raw_name.rsplit('.', 1)[-1].lower()) if '.' in raw_name else ''
                if file_ext not in allowed_exts:
                    messages.error(request, f'ประเภทไฟล์ไม่ถูกต้องสำหรับกิจกรรมนี้ (อนุญาตเฉพาะ {", ".join(allowed_exts)})')
                    return redirect(f'/student/activities/?activity_id={act.id}')
        sub_year = act.academic_year or get_current_academic_year()
        file_orig_name = (work_file.name or '')[:255] if work_file else ''
        file_orig_size = int(getattr(work_file, 'size', 0) or 0) if work_file else 0
        gd_file_id = ''
        gd_file_url = ''
        if work_file and act.storage_destination == LearningActivity.STORAGE_GDRIVE and act.gdrive_verified and act.gdrive_folder_id:
            gd_res = upload_file_to_gdrive(work_file, act.gdrive_folder_id)
            gd_file_id = gd_res.get('file_id') or ''
            gd_file_url = gd_res.get('file_url') or f'https://drive.google.com/drive/folders/{act.gdrive_folder_id}'
            if not gd_res.get('ok'):
                messages.warning(request, f'บันทึกไฟล์บนเซิร์ฟเวอร์แล้ว แต่ส่งขึ้น Google Drive ไม่สำเร็จ: {gd_res.get("error", "")}')

        qa_questions = act.get_qa_questions_list()
        has_qa_post = bool(qa_questions) and (
            any(f'qa_answer_{q["no"]}' in request.POST for q in qa_questions) or not work_text
        )
        qa_answers_json_val = '[]'
        prelim_detail_json_val = '[]'
        prelim_score_val = None
        has_existing_file = bool(
            work_file or ActivitySubmission.objects.filter(activity=act, student=request.user).exclude(work_file='').exists()
        )
        if has_qa_post:
            qa_map = {q['no']: (request.POST.get(f'qa_answer_{q["no"]}') or '').strip() for q in qa_questions}
            ai_eval = evaluate_qa_itemized_answers(act, request.user, qa_map, has_file=has_existing_file)
            if ai_eval.get('formatted_work_text'):
                work_text = ai_eval['formatted_work_text']
            qa_answers_json_val = json.dumps(ai_eval.get('qa_answers_list') or [], ensure_ascii=False)
            prelim_detail_json_val = json.dumps(ai_eval.get('items') or [], ensure_ascii=False)
            prelim_score_val = ai_eval.get('prelim_score')
        else:
            ai_eval = evaluate_student_submission_with_ai(
                act, request.user, work_title=work_title, work_text=work_text,
                has_file=has_existing_file,
            )
            max_sc = float(act.max_score or 5.0)
            if work_text or has_existing_file:
                prelim_score_val = max_sc if (ai_eval['is_sufficient'] and ai_eval['is_relevant']) else round(max_sc * 0.5, 1)

        if not work_title:
            if work_text:
                work_title = work_text.splitlines()[0][:80]
            elif work_file:
                work_title = f'ผลงานแนบไฟล์: {work_file.name[:60]}'
            else:
                work_title = act.title[:80]

        if act.is_group_activity:
            membership = ActivityGroupMember.objects.filter(activity=act, student=request.user).select_related('group').first()
            if not membership:
                messages.error(request, f'กรุณาลากกล่องชื่อของคุณเข้ากลุ่มก่อนส่งงาน "{act.title}"')
                return redirect(f'/student/activities/?activity_id={act.id}')
            member_students = [m.student for m in membership.group.members.select_related('student').all()]
            if request.user not in member_students:
                member_students.append(request.user)
            first_saved_file = None
            now_checked = timezone.now()
            for idx_m, m_st in enumerate(member_students):
                sub_m, _ = ActivitySubmission.objects.get_or_create(activity=act, student=m_st)
                if sub_m.score_awarded is not None:
                    continue
                sub_m.academic_year = sub_year
                sub_m.group = membership.group
                sub_m.work_title = work_title
                sub_m.work_text = work_text
                if has_qa_post:
                    sub_m.qa_answers_json = qa_answers_json_val
                    sub_m.prelim_detail_json = prelim_detail_json_val
                if prelim_score_val is not None:
                    sub_m.prelim_score = prelim_score_val
                    sub_m.prelim_checked_at = now_checked
                sub_m.ai_review_status = ai_eval['status']
                sub_m.ai_review_feedback = ai_eval['ai_feedback']
                sub_m.similarity_warning = ai_eval['similarity_warning']
                sub_m.similarity_score = ai_eval['similarity_score']
                if work_file:
                    sub_m.work_file_name = file_orig_name
                    sub_m.work_file_size = file_orig_size
                    sub_m.gdrive_file_id = gd_file_id
                    sub_m.gdrive_file_url = gd_file_url
                    if idx_m == 0:
                        sub_m.work_file = work_file
                        sub_m.save()
                        first_saved_file = sub_m.work_file.name
                    else:
                        sub_m.work_file = first_saved_file
                        sub_m.save()
                else:
                    sub_m.save()
            messages.success(request, f'ส่งผลงานกลุ่ม ({membership.group.name}) สำหรับ "{act.title}" ให้สมาชิก {len(member_students)} คนเรียบร้อยแล้ว')
            if ai_eval['similarity_warning']:
                messages.warning(request, ai_eval['similarity_warning'])
            elif not ai_eval['is_sufficient'] or not ai_eval['is_relevant']:
                messages.warning(request, f'ข้อแนะนำจาก AI: {ai_eval["ai_feedback"]}')
            return redirect(f'/student/activities/?activity_id={act.id}')

        sub, _ = ActivitySubmission.objects.get_or_create(activity=act, student=request.user)
        sub.academic_year = sub_year
        sub.work_title = work_title
        sub.work_text = work_text
        if has_qa_post:
            sub.qa_answers_json = qa_answers_json_val
            sub.prelim_detail_json = prelim_detail_json_val
        if prelim_score_val is not None:
            sub.prelim_score = prelim_score_val
            sub.prelim_checked_at = timezone.now()
        sub.ai_review_status = ai_eval['status']
        sub.ai_review_feedback = ai_eval['ai_feedback']
        sub.similarity_warning = ai_eval['similarity_warning']
        sub.similarity_score = ai_eval['similarity_score']
        if work_file:
            sub.work_file = work_file
            sub.work_file_name = file_orig_name
            sub.work_file_size = file_orig_size
            sub.gdrive_file_id = gd_file_id
            sub.gdrive_file_url = gd_file_url
        sub.save()
        messages.success(request, f'ส่งผลงานกิจกรรม "{act.title}" เรียบร้อยแล้ว')
        if ai_eval['similarity_warning']:
            messages.warning(request, ai_eval['similarity_warning'])
        elif not ai_eval['is_sufficient'] or not ai_eval['is_relevant']:
            messages.warning(request, f'ข้อแนะนำจาก AI: {ai_eval["ai_feedback"]}')
        if has_qa_post:
            return redirect(f'/student/activities/?activity_id={act.id}')
        return redirect('core:student_activities')

    room_students_qs = User.objects.filter(role=User.ROLE_STUDENT)
    if user_room:
        room_students_qs = room_students_qs.filter(room_code=user_room)
    student_room_total = room_students_qs.count()

    my_subs = {s.activity_id: s for s in ActivitySubmission.objects.filter(student=request.user)}
    submitted_ids_set = set(my_subs.keys())
    pending_activities = []

    for act in activities:
        sub_q = ActivitySubmission.objects.filter(activity=act)
        if user_room:
            sub_q = sub_q.filter(student__room_code=user_room)
        act.room_submitted_count = sub_q.count()
        act.room_total_students = student_room_total
        act.access = get_student_activity_access(
            act, request.user, ordered_activities=activities, submitted_ids=submitted_ids_set
        )
        act.revealed_answers = list(act.answer_key_items.filter(is_revealed=True).order_by('order_no', 'id'))
        act.my_sub = my_subs.get(act.id)
        act.qa_questions = act.get_qa_questions_list()
        ans_map = act.my_sub.get_qa_answers_map() if act.my_sub else {}
        prelim_map = {
            int(it.get('no') or 0): it
            for it in (act.my_sub.get_prelim_details_list() if act.my_sub else [])
        }
        act.qa_rows = []
        for q_item in act.qa_questions:
            q_no = int(q_item['no'])
            p_it = prelim_map.get(q_no) or {}
            act.qa_rows.append({
                'no': q_no,
                'question': q_item['question'],
                'max_points': q_item['max_points'],
                'answer': ans_map.get(q_no, ''),
                'prelim_status': p_it.get('status', ''),
                'prelim_earned': p_it.get('earned'),
                'prelim_feedback': p_it.get('feedback', ''),
                'thinking_process': p_it.get('thinking_process', ''),
                'strengths': p_it.get('strengths', ''),
                'missing_points': p_it.get('missing_points', ''),
                'model_hint': p_it.get('model_hint') or q_item.get('model_answer', ''),
            })
        if act.id not in my_subs:
            pending_activities.append(act)
        if act.is_group_activity:
            g_data = serialize_activity_groups_for_room(act, user_room or '01', current_student=request.user)
            act.groups_data = g_data
            act.groups_json = json.dumps(g_data, ensure_ascii=False).replace('</', '<\\/')
            act.my_group = next((g for g in g_data if g['is_mine']), None)
        else:
            act.groups_data = []
            act.groups_json = '[]'
            act.my_group = None

    # แยกใบงาน / กิจกรรม ตามช่วงคะแนน และแสดงแยกเป็นหน้า (ทีละ 1 ใบงาน ไม่ต่อเนื่องกัน)
    period_buckets = {}
    for act in activities:
        sp = act.score_period
        pkey = sp.id if sp else 0
        if pkey not in period_buckets:
            period_buckets[pkey] = {
                'period': sp,
                'period_id': pkey,
                'label': f'ช่วงที่ {sp.order_no}: {sp.name}' if sp else 'ใบงาน / กิจกรรมทั่วไป',
                'activities': [],
                'pending_count': 0,
                'submitted_count': 0,
            }
        period_buckets[pkey]['activities'].append(act)
        if act.id in my_subs:
            period_buckets[pkey]['submitted_count'] += 1
        else:
            period_buckets[pkey]['pending_count'] += 1
    period_groups = list(period_buckets.values())

    raw_period_id = (request.GET.get('period_id') or '').strip()
    selected_period_id = int(raw_period_id) if raw_period_id.isdigit() else 0

    filter_act_id = (request.GET.get('activity_id') or '').strip()
    if filter_act_id == 'all':
        selected_filter_activity_id = 0
        if request.user.is_student_role:
            save_user_ui_preferences(request.user, {'activities_activity_id': 0})
    elif filter_act_id.isdigit():
        selected_filter_activity_id = int(filter_act_id)
        if request.user.is_student_role:
            save_user_ui_preferences(request.user, {'activities_activity_id': selected_filter_activity_id})
    elif 'period_id' in request.GET:
        selected_filter_activity_id = 0
        if request.user.is_student_role:
            save_user_ui_preferences(request.user, {'activities_activity_id': 0})
    elif request.user.is_student_role:
        saved_aid = get_user_ui_preferences(request.user).get('activities_activity_id') or 0
        selected_filter_activity_id = int(saved_aid) if str(saved_aid).isdigit() else 0
    else:
        selected_filter_activity_id = 0

    current_activity = None
    prev_activity = None
    next_activity = None
    same_period_activities = []
    if selected_filter_activity_id:
        pos = next((i for i, a in enumerate(activities) if a.id == selected_filter_activity_id), None)
        if pos is None:
            selected_filter_activity_id = 0
        else:
            current_activity = activities[pos]
            prev_activity = activities[pos - 1] if pos > 0 else None
            next_activity = activities[pos + 1] if pos < len(activities) - 1 else None
            same_period_activities = [a for a in activities if a.score_period_id == current_activity.score_period_id]
            if not selected_period_id:
                selected_period_id = current_activity.score_period_id or 0

    visible_period_groups = (
        [pg for pg in period_groups if pg['period_id'] == selected_period_id]
        if (not current_activity and selected_period_id and any(pg['period_id'] == selected_period_id for pg in period_groups))
        else period_groups
    )

    return render(request, 'student/activities.html', {
        'activities': activities,
        'current_activity': current_activity,
        'prev_activity': prev_activity,
        'next_activity': next_activity,
        'same_period_activities': same_period_activities,
        'period_groups': period_groups,
        'visible_period_groups': visible_period_groups,
        'selected_period_id': selected_period_id,
        'my_subs': my_subs,
        'pending_activities': pending_activities,
        'selected_filter_activity_id': selected_filter_activity_id,
        'student_room_total': student_room_total,
        'room_display_label': request.user.room_display if user_room else 'ทุกห้องเรียน',
    })


def _get_or_init_interactive_ws_state(act, student):
    state, _ = ActivityInteractiveState.objects.get_or_create(activity=act, student=student)
    try:
        challenge = json.loads(state.challenge_json or '{}')
    except Exception:
        challenge = {}
    is_multi = is_multipart_worksheet(act.interactive_worksheet)
    if is_multi:
        expected_variant = get_student_variant_index(student, act)
        needs_upgrade = (
            not isinstance(challenge, dict)
            or challenge.get('type') != 'clang_multi'
            or challenge.get('ws_code') != act.interactive_worksheet
            or (not state.is_passed and challenge.get('variant_index') != expected_variant)
        )
    else:
        needs_upgrade = (
            not isinstance(challenge, dict)
            or challenge.get('type') != act.interactive_worksheet
            or (act.interactive_worksheet == LearningActivity.WS_BINARY_SEARCH and challenge.get('round_mode') != 'ceil' and not state.is_passed)
        )
    if needs_upgrade:
        challenge = generate_interactive_worksheet_challenge(
            act.interactive_worksheet, student=student, activity=act
        )
        state.challenge_json = json.dumps(challenge, ensure_ascii=False)
        state.is_passed = False
        state.passed_at = None
        state.save(update_fields=['challenge_json', 'is_passed', 'passed_at'])
    return state, challenge


def _get_next_activity_and_lesson_links(act, student):
    """หา URL ของกิจกรรมถัดไปและบทเรียนถัดไปหลังจากนักเรียนส่งผ่าน"""
    user_rc = (getattr(student, 'room_code', '') or '').strip() if getattr(student, 'is_student_role', False) else ''
    ordered = [
        a for a in LearningActivity.objects.filter(
            academic_year=act.academic_year,
            semester=act.semester,
        ).select_related('score_period', 'lesson').order_by('score_period__order_no', 'order_no', 'id')
        if (not user_rc) or a.applies_to_room(user_rc)
    ]
    pos = next((i for i, a in enumerate(ordered) if a.id == act.id), None)
    next_act = ordered[pos + 1] if (pos is not None and pos + 1 < len(ordered)) else None
    next_lesson = None
    if next_act and next_act.lesson_id:
        next_lesson = next_act.lesson
    elif act.lesson_id and act.lesson:
        next_lesson = LessonContent.objects.filter(
            academic_year=act.academic_year,
            semester=act.semester,
            is_published=True,
            unit_number__gt=act.lesson.unit_number,
        ).order_by('unit_number', 'id').first()
    return {
        'next_activity_url': f'{reverse("core:student_activities")}?activity_id={next_act.id}' if next_act else '',
        'next_activity_title': next_act.title if next_act else '',
        'next_lesson_url': f'{reverse("core:student_lessons")}?lesson_id={next_lesson.id}' if next_lesson else '',
        'next_lesson_title': next_lesson.title if next_lesson else '',
    }


@login_required
def api_activity_ws_state(request, activity_id):
    """คืนสถานะและชุดโจทย์สุ่มปัจจุบันของใบงานอัตโนมัติ"""
    act = get_object_or_404(LearningActivity, pk=activity_id)
    if not act.interactive_worksheet:
        return JsonResponse({'ok': False, 'error': 'กิจกรรมนี้ไม่ใช่ใบงานแบบสุ่มโจทย์อัตโนมัติ'}, status=400)
    user_room = (request.user.room_code or '').strip()
    if request.user.is_student_role and not act.applies_to_room(user_room):
        return JsonResponse({'ok': False, 'error': 'ใบงานนี้ไม่ได้กำหนดสำหรับห้องเรียนของคุณ'}, status=403)

    access = get_student_activity_access(act, request.user)
    prereq_prev = access.get('prereq_prev_activity')
    state, challenge = _get_or_init_interactive_ws_state(act, request.user)
    sub = ActivitySubmission.objects.filter(activity=act, student=request.user).first()
    resp_data = {
        'ok': True,
        'activity_id': act.id,
        'ws_type': act.interactive_worksheet,
        'challenge': sanitize_challenge_for_client(challenge),
        'video_gate_required': challenge_has_video_typing_gate(challenge),
        'video_gate_passed': bool(challenge.get('video_gate_passed')),
        'attempt_count': state.attempt_count,
        'wrong_count': state.wrong_count,
        'is_passed': state.is_passed,
        'submitted': bool(sub),
        'submission_summary': (sub.work_text or sub.work_title) if sub else '',
        'submitted_at': timezone.localtime(sub.submitted_at).strftime('%d/%m/%Y %H:%M') if sub else '',
        'is_locked': bool(access['is_locked']),
        'lock_reason': access.get('lock_reason', ''),
        'is_prereq_locked': bool(access.get('is_prereq_locked')),
        'is_graded_locked': bool(access.get('is_graded_locked')),
        'prereq_prev_activity_id': prereq_prev.id if prereq_prev else None,
        'prereq_prev_activity_title': prereq_prev.title if prereq_prev else '',
    }
    if sub:
        resp_data.update(_get_next_activity_and_lesson_links(act, request.user))
    return JsonResponse(resp_data)


@login_required
@require_POST
def api_activity_ws_submit(request, activity_id):
    """ตรวจคำตอบใบงานอัตโนมัติ: รองรับด่านวิดีโอแยกก่อนฝึกพิมพ์ 20 ครั้ง + ผิดสุ่มใหม่ + ถูกตั้ง prelim_score"""
    act = get_object_or_404(LearningActivity, pk=activity_id)
    if not act.interactive_worksheet:
        return JsonResponse({'ok': False, 'error': 'กิจกรรมนี้ไม่ใช่ใบงานแบบสุ่มโจทย์อัตโนมัติ'}, status=400)
    user_room = (request.user.room_code or '').strip()
    if request.user.is_student_role and not act.applies_to_room(user_room):
        return JsonResponse({'ok': False, 'error': 'ใบงานนี้ไม่ได้กำหนดสำหรับห้องเรียนของคุณ'}, status=403)
    access = get_student_activity_access(act, request.user)
    if access['is_locked']:
        return JsonResponse({'ok': False, 'error': access.get('lock_reason') or 'ใบงานปิดรับงานแล้ว'}, status=403)

    try:
        payload = json.loads(request.body.decode('utf-8') or '{}')
    except Exception:
        return JsonResponse({'ok': False, 'incomplete': True, 'message': 'รูปแบบข้อมูลคำตอบไม่ถูกต้อง'}, status=400)

    stage = str(payload.get('stage') or '').strip()

    with transaction.atomic():
        state, challenge = _get_or_init_interactive_ws_state(act, request.user)
        state = ActivityInteractiveState.objects.select_for_update().get(pk=state.pk)

        existing_sub = ActivitySubmission.objects.filter(activity=act, student=request.user).first()
        if state.is_passed and existing_sub:
            resp_done = {
                'ok': True,
                'passed': True,
                'reset': False,
                'already_passed': True,
                'message': f'คุณได้ส่งงาน "{act.title}" ผ่านครบ 100% เรียบร้อยแล้ว',
                'attempt_count': state.attempt_count,
                'wrong_count': state.wrong_count,
                'submitted': True,
                'submission_summary': existing_sub.work_text or existing_sub.work_title,
                'submitted_at': timezone.localtime(existing_sub.submitted_at).strftime('%d/%m/%Y %H:%M'),
            }
            resp_done.update(_get_next_activity_and_lesson_links(act, request.user))
            return JsonResponse(resp_done)

        if stage == 'video_gate':
            gate_res = validate_clang_video_gate(challenge, payload)
            if not gate_res.get('complete'):
                return JsonResponse({
                    'ok': False,
                    'incomplete': True,
                    'stage_passed': False,
                    'reset': False,
                    'message': gate_res.get('error_message') or 'กรุณาตอบคำถามจากวิดีโอให้ครบก่อน',
                }, status=400)
            state.attempt_count += 1
            if not gate_res.get('passed'):
                state.wrong_count += 1
                new_challenge = generate_interactive_worksheet_challenge(
                    act.interactive_worksheet, student=request.user, activity=act, prev_challenge=challenge
                )
                state.challenge_json = json.dumps(new_challenge, ensure_ascii=False)
                state.save()
                return JsonResponse({
                    'ok': False,
                    'stage_passed': False,
                    'reset': True,
                    'message': gate_res.get('error_message') or 'คำตอบจากวิดีโอยังไม่ถูกต้อง กรุณาลองชุดใหม่',
                    'attempt_count': state.attempt_count,
                    'wrong_count': state.wrong_count,
                    'challenge': sanitize_challenge_for_client(new_challenge),
                })
            challenge['video_gate_passed'] = True
            state.challenge_json = json.dumps(challenge, ensure_ascii=False)
            state.save(update_fields=['attempt_count', 'challenge_json', 'updated_at'])
            return JsonResponse({
                'ok': True,
                'stage_passed': True,
                'video_gate_passed': True,
                'reset': False,
                'message': 'ผ่านด่านคำถามจากวิดีโอแล้ว! เริ่มฝึกพิมพ์ 20 ครั้งได้เลย',
                'attempt_count': state.attempt_count,
                'wrong_count': state.wrong_count,
                'challenge': sanitize_challenge_for_client(challenge),
            })

        result = validate_interactive_worksheet_submission(challenge, payload)
        if not result.get('complete'):
            return JsonResponse({
                'ok': False,
                'incomplete': True,
                'passed': False,
                'reset': False,
                'message': result.get('error_message') or 'กรุณากรอกข้อมูลให้ครบทุกช่องก่อนกดส่งงาน',
            }, status=400)

        state.attempt_count += 1
        if not result.get('passed'):
            state.wrong_count += 1
            state.is_passed = False
            state.passed_at = None
            new_challenge = generate_interactive_worksheet_challenge(
                act.interactive_worksheet, student=request.user, activity=act, prev_challenge=challenge
            )
            state.challenge_json = json.dumps(new_challenge, ensure_ascii=False)
            state.save()
            return JsonResponse({
                'ok': False,
                'passed': False,
                'reset': True,
                'message': result.get('error_message') or 'คำตอบยังไม่ถูกต้อง ระบบสุ่มโจทย์ใหม่ให้แล้ว',
                'attempt_count': state.attempt_count,
                'wrong_count': state.wrong_count,
                'challenge': sanitize_challenge_for_client(new_challenge),
            })

        now_ts = timezone.now()
        state.is_passed = True
        state.passed_at = now_ts
        state.save()

        sub_year = act.academic_year or get_current_academic_year()
        summary_text = result.get('summary_text') or 'ผ่านการตรวจคำตอบอัตโนมัติ 100%'
        sub, _ = ActivitySubmission.objects.get_or_create(activity=act, student=request.user)
        sub.academic_year = sub_year
        sub.work_title = f'{act.title[:160]} (ตรวจอัตโนมัติผ่าน 100%)'[:200]
        sub.work_text = summary_text
        sub.prelim_score = float(act.max_score or 5.0)
        sub.prelim_checked_at = now_ts
        sub.ai_review_status = 'ok'
        sub.ai_review_feedback = 'ตรวจคำตอบอัตโนมัติผ่านถูกต้องครบทุกข้อ 100%'
        sub.similarity_warning = ''
        sub.similarity_score = 0.0
        sub.save()

    resp = {
        'ok': True,
        'passed': True,
        'reset': False,
        'message': f'ยอดเยี่ยม! ตอบถูกครบทุกข้อ ระบบบันทึกการส่งงาน "{act.title}" เข้าระบบเรียบร้อยแล้ว',
        'attempt_count': state.attempt_count,
        'wrong_count': state.wrong_count,
        'submitted': True,
        'submission_summary': summary_text,
        'submitted_at': timezone.localtime(sub.submitted_at).strftime('%d/%m/%Y %H:%M'),
    }
    resp.update(_get_next_activity_and_lesson_links(act, request.user))
    return JsonResponse(resp)


@login_required
def _get_lan_aware_client_ip(request):
    """คืน IP ของผู้ใช้งาน โดยหากเป็น loopback (127.0.0.1 / ::1) ให้แปลงเป็น IP วง LAN จริงของเครื่อง"""
    raw_ip = get_client_ip(request)
    if raw_ip in ('::1', 'localhost') or raw_ip.startswith('127.'):
        lan_ip = ''
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.connect(('8.8.8.8', 80))
                lan_ip = s.getsockname()[0]
        except Exception:
            try:
                lan_ip = socket.gethostbyname(socket.gethostname())
            except Exception:
                lan_ip = ''
        if lan_ip and not lan_ip.startswith('127.'):
            return lan_ip
    return raw_ip


def student_attendance_view(request):
    """เช็คชื่อเข้าเรียน 1 คลิก ("ยืนยันการเข้าเรียน") — ปิดอัตโนมัติใน 25 นาที และไม่แสดงปุ่มหากห้องยังไม่เปิด"""
    student = request.user
    cur_yr = (student.academic_year if student.is_student_role else '') or get_current_academic_year()
    cur_sem = get_current_semester()
    auto_close_expired_attendance_sessions(student.classroom if student.classroom_id else None)

    open_qs = AttendanceSession.objects.filter(academic_year=cur_yr, semester=cur_sem, is_open=True).select_related('classroom').order_by('-opened_at', '-created_at', '-id')
    if student.classroom:
        open_session = open_qs.filter(classroom=student.classroom).first()
        display_session = open_session or AttendanceSession.objects.filter(academic_year=cur_yr, semester=cur_sem, classroom=student.classroom).select_related('classroom').order_by('-opened_at', '-created_at', '-id').first()
    else:
        open_session = open_qs.first()
        display_session = open_session

    can_check_in = bool(open_session and open_session.is_open and not open_session.is_expired)
    current_session = open_session

    client_ip = _get_lan_aware_client_ip(request)
    if request.method == 'POST':
        if not can_check_in or not open_session:
            messages.error(request, 'ขณะนี้ห้องเรียนของคุณยังไม่ได้เปิดการเช็คชื่อ หรือหมดเวลาเช็คชื่อแล้ว')
            return redirect('core:student_attendance')

        room_obj = open_session.classroom
        disabled_set = room_obj.get_disabled_seats_set()
        taken_set = set(
            open_session.records.exclude(student=student).values_list('seat_row', 'seat_col')
        )

        raw_r = (request.POST.get('seat_row') or '').strip()
        raw_c = (request.POST.get('seat_col') or '').strip()
        if raw_r.isdigit() and raw_c.isdigit():
            seat_row = int(raw_r)
            seat_col = int(raw_c)
        else:
            my_assigned = room_obj.get_seat_for_class_number(student.class_number)
            if my_assigned and f'{my_assigned[0]}_{my_assigned[1]}' not in disabled_set and my_assigned not in taken_set:
                seat_row, seat_col = my_assigned
            else:
                existing_rec = AttendanceRecord.objects.filter(session=open_session, student=student).first()
                if existing_rec:
                    seat_row, seat_col = existing_rec.seat_row, existing_rec.seat_col
                else:
                    picked = None
                    for rr in room_obj.get_rows_sequence():
                        for cc in range(1, room_obj.get_effective_cols() + 1):
                            if f'{rr}_{cc}' not in disabled_set and (rr, cc) not in taken_set:
                                picked = (rr, cc)
                                break
                        if picked:
                            break
                    seat_row, seat_col = picked or (1, 1)

        if f'{seat_row}_{seat_col}' in disabled_set:
            messages.error(request, f'ตำแหน่งแถว {seat_row} คอลัมน์ {seat_col} เป็นทางเดินหรือที่นั่งที่ปิดใช้งาน กรุณาเลือกที่นั่งอื่น')
            return redirect('core:student_attendance')

        # ตรวจ IP หากครูกำหนด Prefix IP ห้องเรียนไว้
        allowed_ip = (open_session.allowed_ip_prefix or SystemSetting.get().attendance_check_ip_prefix or '').strip()
        if allowed_ip:
            prefixes = [p.strip() for p in allowed_ip.split(',') if p.strip()]
            if prefixes and not any(client_ip.startswith(p) for p in prefixes):
                messages.error(request, f'ไม่อนุญาตให้เช็คชื่อนอกเครือข่ายห้องเรียน (IP ของคุณ: {client_ip})')
                return redirect('core:student_attendance')

        taken = AttendanceRecord.objects.filter(
            session=open_session, seat_row=seat_row, seat_col=seat_col
        ).exclude(student=student).first()
        if taken:
            messages.error(request, f'ที่นั่งแถว {seat_row} คอลัมน์ {seat_col} มีเพื่อนเช็คชื่อนั่งไปแล้ว ({taken.student.get_full_name()})')
            return redirect('core:student_attendance')

        rec, created = AttendanceRecord.objects.update_or_create(
            session=open_session,
            student=student,
            defaults={
                'seat_row': seat_row,
                'seat_col': seat_col,
                'ip_address': client_ip,
                'status': AttendanceRecord.STATUS_PRESENT,
            }
        )
        if created and open_session.attendance_points > 0:
            award_points_by_rule(
                student=student,
                rule_code='attendance_on_time',
                default_name='เข้าเรียนตรงเวลาและเช็คชื่อตามแผนผังที่นั่ง',
                default_points=open_session.attendance_points,
                source_module='attendance',
                custom_reason=f'เช็คชื่อคาบ "{open_session.title}" ที่นั่ง {rec.seat_code} (IP: {client_ip})',
                attendance_session=open_session,
            )
        messages.success(request, f'เช็คชื่อสำเร็จ! ที่นั่งของคุณคือ {rec.seat_code} (IP: {client_ip})')
        return redirect('core:student_attendance')

    seat_map = {}
    my_record = None
    rows_range, cols_range = list(range(6, 0, -1)), list(range(1, 8))
    disabled_seats = set()
    custom_labels = {}
    board_position = 'bottom'
    row_order = 'bottom_to_top'
    seat_numbers = {}
    my_assigned_seat = None
    default_seat_row, default_seat_col = 1, 1
    lab_room = None
    room_obj = display_session.classroom if display_session else student.classroom
    if room_obj:
        lab_room = room_obj.lab_room
        rows_range = room_obj.get_rows_sequence()
        cols_range = list(range(1, room_obj.get_effective_cols() + 1))
        disabled_seats = room_obj.get_disabled_seats_set()
        custom_labels = room_obj.get_custom_labels_dict()
        valid_class_nos = set(
            get_active_students_qs(cur_yr, room_code=room_obj.code, class_number__gt=0)
            .values_list('class_number', flat=True)
        )
        seat_numbers = room_obj.get_seat_numbers_dict(valid_class_numbers=valid_class_nos)
        board_position = room_obj.get_effective_board_position()
        row_order = room_obj.get_row_order()
        my_assigned_seat = room_obj.get_seat_for_class_number(student.class_number)
        if my_assigned_seat:
            default_seat_row, default_seat_col = my_assigned_seat
        if display_session:
            for r in display_session.records.select_related('student'):
                seat_map[f'{r.seat_row}_{r.seat_col}'] = r
                if r.student_id == student.id:
                    my_record = r
                    default_seat_row, default_seat_col = r.seat_row, r.seat_col

    return render(request, 'student/attendance.html', {
        'current_session': display_session,
        'open_session': open_session,
        'can_check_in': can_check_in,
        'remaining_seconds': open_session.remaining_seconds if can_check_in else 0,
        'student_classroom': room_obj,
        'lab_room': lab_room,
        'seat_map': seat_map,
        'seat_numbers': seat_numbers,
        'my_assigned_seat': my_assigned_seat,
        'default_seat_row': default_seat_row,
        'default_seat_col': default_seat_col,
        'my_record': my_record,
        'rows_range': rows_range,
        'cols_range': cols_range,
        'disabled_seats': disabled_seats,
        'custom_labels': custom_labels,
        'board_position': board_position,
        'row_order': row_order,
        'client_ip': client_ip,
    })


def _resolve_room_seat_by_label(room_obj, raw_label):
    """จับคู่เลขเครื่องที่นักเรียนกรอกกับพิกัด (row, col) บนแผนผังห้อง"""
    val = str(raw_label or '').strip()
    if not val or not room_obj:
        return None, None, ''
    disabled_set = room_obj.get_disabled_seats_set()
    custom_labels = room_obj.get_custom_labels_dict()
    norm_num = str(int(val)) if val.isdigit() else val.upper()

    for k, lbl in custom_labels.items():
        if k in disabled_set:
            continue
        lbl_str = str(lbl or '').strip()
        if not lbl_str:
            continue
        lbl_norm = str(int(lbl_str)) if lbl_str.isdigit() else lbl_str.upper()
        if lbl_str == val or lbl_norm == norm_num:
            parts = k.split('_')
            if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
                return int(parts[0]), int(parts[1]), norm_num

    if val.isdigit():
        target_idx = int(val)
        idx = 0
        for rr in room_obj.get_rows_sequence():
            for cc in range(1, room_obj.get_effective_cols() + 1):
                k = f'{rr}_{cc}'
                if k in disabled_set:
                    continue
                idx += 1
                if idx == target_idx:
                    return rr, cc, norm_num
    return None, None, ''


def _recompute_session_seat_conflicts(session):
    """อัปเดตสถานะ seat_conflict ของบันทึกทั้งหมดในรอบเช็คชื่อเมื่อมีเลขเครื่องซ้ำกัน"""
    recs = list(session.records.exclude(status=AttendanceRecord.STATUS_ABSENT).select_related('student'))
    by_label = {}
    for r in recs:
        lbl = (r.self_seat_label or '').strip()
        if lbl:
            by_label.setdefault(lbl, []).append(r)
    for r in recs:
        lbl = (r.self_seat_label or '').strip()
        is_dup = bool(lbl and len(by_label.get(lbl, [])) > 1)
        if r.seat_conflict != is_dup:
            r.seat_conflict = is_dup
            r.save(update_fields=['seat_conflict'])
    return by_label


@login_required
def api_student_self_seat(request):
    """API สำหรับหน้าต่างบังคับให้นักเรียนระบุเลขเครื่องที่นั่ง และตรวจจับกรณีระบุที่นั่งซ้ำกัน"""
    student = request.user
    if not getattr(student, 'is_student_role', False):
        return JsonResponse({'ok': True, 'needs_seat': False, 'is_conflict': False})
    cur_yr = (student.academic_year if student.is_student_role else '') or get_current_academic_year()
    cur_sem = get_current_semester()
    auto_close_expired_attendance_sessions(student.classroom if student.classroom_id else None)
    if not student.classroom_id:
        return JsonResponse({'ok': True, 'needs_seat': False, 'is_conflict': False})

    open_session = (
        AttendanceSession.objects.filter(
            academic_year=cur_yr, semester=cur_sem, classroom=student.classroom, is_open=True, self_seat_mode=True
        )
        .select_related('classroom')
        .order_by('-opened_at', '-created_at', '-id')
        .first()
    )
    if not open_session or open_session.is_expired:
        return JsonResponse({'ok': True, 'needs_seat': False, 'is_conflict': False})

    if request.method == 'GET':
        rec = AttendanceRecord.objects.filter(session=open_session, student=student).first()
        if not rec or rec.status == AttendanceRecord.STATUS_ABSENT or not (rec.self_seat_label or '').strip():
            return JsonResponse({
                'ok': True,
                'needs_seat': True,
                'is_conflict': False,
                'current_seat': '',
                'conflict_peers': [],
                'session_id': open_session.id,
            })
        if rec.seat_conflict:
            peers = [
                {
                    'id': r.student_id,
                    'name': r.student.get_full_name(),
                    'class_number': r.student.class_number,
                    'checked_at': _fmt_local_time(r.checked_at),
                }
                for r in open_session.records.filter(
                    self_seat_label=rec.self_seat_label
                ).exclude(status=AttendanceRecord.STATUS_ABSENT).select_related('student').order_by('checked_at')
            ]
            return JsonResponse({
                'ok': True,
                'needs_seat': True,
                'is_conflict': True,
                'current_seat': rec.self_seat_label,
                'conflict_peers': peers,
                'session_id': open_session.id,
            })
        return JsonResponse({
            'ok': True,
            'needs_seat': False,
            'is_conflict': False,
            'current_seat': rec.self_seat_label,
            'checked_at': _fmt_local_time(rec.checked_at),
            'session_id': open_session.id,
        })

    if request.method != 'POST':
        return JsonResponse({'ok': False, 'error': 'Method not allowed'}, status=405)

    raw_label = (request.POST.get('seat_label') or '').strip()
    if not raw_label:
        return JsonResponse({'ok': False, 'error': 'กรุณากรอกเลขเครื่องที่นั่ง'}, status=400)

    seat_row, seat_col, norm_label = _resolve_room_seat_by_label(open_session.classroom, raw_label)
    if seat_row is None or seat_col is None:
        return JsonResponse({'ok': False, 'error': f'ไม่พบหมายเลขเครื่อง "{raw_label}" ในแผนผังห้องนี้'}, status=400)

    client_ip = _get_lan_aware_client_ip(request)
    allowed_ip = (open_session.allowed_ip_prefix or SystemSetting.get().attendance_check_ip_prefix or '').strip()
    if allowed_ip:
        prefixes = [p.strip() for p in allowed_ip.split(',') if p.strip()]
        if prefixes and not any(client_ip.startswith(p) for p in prefixes):
            return JsonResponse(
                {'ok': False, 'error': f'ไม่อนุญาตให้เช็คชื่อนอกเครือข่ายห้องเรียน (IP ของคุณ: {client_ip})'},
                status=403,
            )
    now_dt = timezone.now()
    rec = AttendanceRecord.objects.filter(session=open_session, student=student).first()
    if rec is None:
        rec = AttendanceRecord.objects.create(
            session=open_session,
            student=student,
            seat_row=seat_row,
            seat_col=seat_col,
            ip_address=client_ip,
            status=AttendanceRecord.STATUS_PRESENT,
            self_seat_label=norm_label,
            first_seat_label=norm_label,
            first_checked_at=now_dt,
            checked_at=now_dt,
        )
        if not ScoreLog.objects.filter(
            student=student, academic_year=cur_yr, source_module='attendance',
            reason__contains=f'[SESSION:{open_session.id}]'
        ).exists():
            award_points_by_rule(
                student=student,
                rule_code='attendance_on_time',
                default_name='เข้าเรียนตรงเวลาและเช็คชื่อตามแผนผังที่นั่ง',
                default_points=open_session.attendance_points,
                custom_reason=f'เข้าเรียน {open_session.classroom.name} เครื่อง {norm_label} [SESSION:{open_session.id}]',
                source_module='attendance',
                awarded_by=open_session.created_by,
                attendance_session=open_session,
            )
    else:
        if not rec.first_seat_label:
            rec.first_seat_label = norm_label
            rec.first_checked_at = rec.checked_at or now_dt
        if norm_label == rec.first_seat_label:
            rec.checked_at = rec.first_checked_at or rec.checked_at or now_dt
        else:
            rec.checked_at = now_dt
        rec.seat_row = seat_row
        rec.seat_col = seat_col
        rec.ip_address = client_ip
        rec.status = AttendanceRecord.STATUS_PRESENT
        rec.self_seat_label = norm_label
        rec.save(update_fields=[
            'seat_row', 'seat_col', 'ip_address', 'status',
            'self_seat_label', 'first_seat_label', 'first_checked_at', 'checked_at',
        ])

    by_label = _recompute_session_seat_conflicts(open_session)
    rec.refresh_from_db()
    peers = [
        {
            'id': r.student_id,
            'name': r.student.get_full_name(),
            'class_number': r.student.class_number,
            'checked_at': _fmt_local_time(r.checked_at),
        }
        for r in sorted(by_label.get(norm_label, []), key=lambda x: x.checked_at)
    ]
    return JsonResponse({
        'ok': True,
        'is_conflict': bool(rec.seat_conflict),
        'seat_label': norm_label,
        'checked_at': _fmt_local_time(rec.checked_at),
        'conflict_peers': peers if rec.seat_conflict else [],
        'message': (
            f'แจ้งเตือน: เครื่อง {norm_label} มีผู้ระบุซ้ำกัน กรุณาตรวจสอบและระบุที่นั่งใหม่'
            if rec.seat_conflict
            else f'บันทึกที่นั่งเครื่อง {norm_label} เรียบร้อยแล้ว ({_fmt_local_time(rec.checked_at)}น.)'
        ),
    })


@login_required
def student_scores_view(request):
    """หน้าดูถ้วยรางวัล 2 ช่วงคะแนน, เกณฑ์ 7 ระดับ และสถิติแยกตาม 2 ช่วงคะแนน (ไม่เปิดเผยชื่อเพื่อน)"""
    student = request.user
    student.recalculate_total_score()
    cur_yr = (student.academic_year if student.is_student_role else '') or get_current_academic_year()
    cur_sem = get_current_semester()
    my_logs = student.score_logs.filter(academic_year=cur_yr).filter(
        Q(score_period__semester=cur_sem) | Q(score_period__isnull=True, semester=cur_sem)
    ).select_related('rule', 'score_period').all()
    if student.is_student_role:
        room_code = student.room_code or '01'
    else:
        room_code = request.GET.get('room') or student.room_code or '01'
    leaderboard = list(
        get_active_students_qs(cur_yr, room_code=room_code).order_by('class_number', 'student_id')
    )
    classrooms = get_semester_classrooms(cur_sem)

    tiers = ensure_default_score_rank_tiers()
    periods = list(ScorePeriod.objects.filter(academic_year=cur_yr, semester=cur_sem).order_by('order_no', 'id'))
    rank_overview = compute_student_rank_overview(student, periods=periods, tiers=tiers)
    period_summaries = rank_overview['period_entries']
    active_period_id = _resolve_saved_period_id(
        student, request.GET.get('period_id'), periods, 'scores_period_id', fallback_pref_key='dashboard_period_id'
    )
    period_tabs = build_room_period_stats_tabs(student, room_code, periods=periods, tiers=tiers)

    for st in leaderboard:
        if st.id == student.id:
            st.rank_percent = rank_overview['overall_percent']
            st.rank_tier = rank_overview['overall_rank']
        else:
            st.rank_percent = None
            st.rank_tier = None

    room_obj = Classroom.objects.filter(code=room_code).first()
    selected_room_display = room_obj.name if room_obj else (student.room_display or f'4/{room_code}')

    return render(request, 'student/scores.html', {
        'my_logs': my_logs,
        'leaderboard': leaderboard,
        'selected_room': room_code,
        'selected_room_display': selected_room_display,
        'classrooms': classrooms,
        'period_summaries': period_summaries,
        'rank_overview': rank_overview,
        'period_tabs': period_tabs,
        'active_period_id': active_period_id,
    })


@login_required
@require_POST
def api_student_ui_pref(request):
    """บันทึกการตั้งค่าการใช้งานล่าสุดของนักเรียนลง UserProfile (ใช้ร่วมกันทุกครั้งที่ login ใหม่)"""
    payload = {}
    if request.body and (request.content_type or '').startswith('application/json'):
        try:
            payload = json.loads(request.body.decode('utf-8'))
        except Exception:
            payload = {}
    else:
        payload = request.POST.dict()

    if not isinstance(payload, dict):
        return JsonResponse({'ok': False, 'error': 'ข้อมูลไม่ถูกต้อง'}, status=400)

    updates = {}
    for int_key in ('scores_period_id', 'dashboard_period_id', 'lessons_lesson_id', 'activities_activity_id', 'sorting_activity_id'):
        if int_key in payload and str(payload.get(int_key)).strip() != '':
            raw_v = str(payload.get(int_key)).strip()
            if raw_v.isdigit():
                updates[int_key] = int(raw_v)

    nav_id = str(payload.get('sidebar_nav_id') or '').strip()
    allowed_navs = {'studentMainNav', 'studentLearnNav', 'studentLessonsNav', 'studentActivitiesNav', 'studentGamesNav'}
    if nav_id in allowed_navs and 'sidebar_is_open' in payload:
        raw_open = payload.get('sidebar_is_open')
        if isinstance(raw_open, bool):
            is_open = raw_open
        else:
            is_open = str(raw_open).strip().lower() in ('1', 'true', 'yes', 'on')
        updates['sidebar_open'] = {nav_id: is_open}

    prefs = save_user_ui_preferences(request.user, updates) if updates else get_user_ui_preferences(request.user)
    return JsonResponse({'ok': True, 'preferences': prefs})


# =============================================================================
# (ฝั่งนักเรียน & API) ระบบกิจกรรมเรียงลำดับ (DSBasicSorting แบบ Form1/Form2 เดิม)
# =============================================================================
SORTING_SHORT_MAP = {
    'bubble': 'BUB',
    'selection': 'SEL',
    'insertion': 'INS',
}


# =============================================================================
# (ฝั่งนักเรียน) หน้าเกม Bingo
# =============================================================================


# =============================================================================
# (ฝั่งนักเรียน) หน้าดูผลสุ่ม ID LOTTO
# =============================================================================


# =============================================================================
# หน้าสำหรับผู้ดูแล / ครูผู้สอน (Teacher Views)
# =============================================================================
@teacher_required
def teacher_dashboard_view(request):
    cur_yr = get_current_academic_year()
    cur_sem = get_current_semester()
    sem_classrooms = list(get_semester_classrooms(cur_sem))
    sem_room_codes = [c.code for c in sem_classrooms]
    base_students_qs = get_active_students_qs(cur_yr)
    if sem_room_codes:
        base_students_qs = base_students_qs.filter(room_code__in=sem_room_codes)
    total_students = base_students_qs.count()
    total_classrooms = len(sem_classrooms)
    total_lessons_count = LessonContent.objects.filter(academic_year=cur_yr, semester=cur_sem).count()
    total_activities_count = LearningActivity.objects.filter(academic_year=cur_yr, semester=cur_sem).count()
    active_sorting = SortingActivity.objects.filter(academic_year=cur_yr, semester=cur_sem, is_active=True).count()
    active_bingo = BingoRoom.objects.filter(academic_year=cur_yr, semester=cur_sem, status__in=['open', 'playing']).count()
    recent_score_logs = ScoreLog.objects.filter(academic_year=cur_yr).filter(
        Q(score_period__semester=cur_sem) | Q(score_period__isnull=True, semester=cur_sem)
    ).select_related('student', 'rule')[:10]
    top_students = base_students_qs.order_by('-total_score', 'room_code', 'class_number')[:10]
    recent_lotto = LottoResult.objects.filter(session__academic_year=cur_yr, session__semester=cur_sem, removed=False).select_related('student', 'session')[:8]
    online_qs = UserSession.objects.filter(
        user__role=User.ROLE_STUDENT, user__academic_year=cur_yr, user__is_active=True, is_active=True
    )
    if sem_room_codes:
        online_qs = online_qs.filter(user__room_code__in=sem_room_codes)
    online_sessions = list(online_qs.select_related('user', 'user__classroom').order_by('-last_active')[:40])

    return render(request, 'teacher/dashboard.html', {
        'total_students': total_students,
        'total_classrooms': total_classrooms,
        'total_lessons_count': total_lessons_count,
        'total_activities_count': total_activities_count,
        'active_sorting': active_sorting,
        'active_bingo': active_bingo,
        'recent_score_logs': recent_score_logs,
        'top_students': top_students,
        'recent_lotto': recent_lotto,
        'online_sessions': online_sessions,
        'online_students_count': len(online_sessions),
    })


@teacher_required
def teacher_impersonate_student_view(request, user_id):
    """(ฝั่งครู/แอดมิน) กดปุ่มดวงตาเพื่อเข้าดูและใช้งานระบบเสมือนเป็นนักเรียนคนนั้น"""
    student = get_object_or_404(User, pk=user_id, role=User.ROLE_STUDENT)
    teacher_id = request.user.id
    raw_ref = request.META.get('HTTP_REFERER') or ''
    if raw_ref and url_has_allowed_host_and_scheme(
        url=raw_ref, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        back_url = raw_ref
    else:
        back_url = '/teacher/students/'
    login(request, student, backend='django.contrib.auth.backends.ModelBackend')
    request.session['_impersonate_teacher_id'] = teacher_id
    request.session['_impersonate_back_url'] = back_url
    messages.info(request, f'กำลังเข้าใช้งานในมุมมองของนักเรียน: {student.get_full_name()}')
    return redirect('core:student_dashboard')


@login_required
def stop_impersonate_student_view(request):
    """ออกจากโหมดดูมุมมองนักเรียน กลับสู่บัญชีครู/ผู้ดูแลเดิม"""
    teacher_id = request.session.pop('_impersonate_teacher_id', None)
    back_url = request.session.pop('_impersonate_back_url', None)
    if teacher_id:
        teacher = User.objects.filter(pk=teacher_id, role__in=[User.ROLE_TEACHER, User.ROLE_ADMIN]).first()
        if teacher:
            login(request, teacher, backend='django.contrib.auth.backends.ModelBackend')
            messages.success(request, 'กลับสู่โหมดครู/ผู้ดูแลเรียบร้อยแล้ว')
            if back_url and url_has_allowed_host_and_scheme(
                url=back_url, allowed_hosts={request.get_host()}, require_https=request.is_secure()
            ):
                return redirect(back_url)
            return redirect('core:teacher_students')
    return redirect('core:login')


@teacher_required
def teacher_students_view(request):
    """จัดการโปรไฟล์นักเรียน: ดู ค้นหา เพิ่ม แก้ไข ลบรายคน/หลายรายการ/ทั้งหมด แยกตามปีการศึกษา (ดูปีย้อนหลังได้)"""
    cur_yr = get_current_academic_year()
    all_years = sorted(
        set(AcademicYear.objects.values_list('year', flat=True))
        | set(User.objects.filter(role=User.ROLE_STUDENT).exclude(academic_year='').values_list('academic_year', flat=True))
        | {cur_yr},
        reverse=True,
    )
    selected_year = (request.GET.get('year') or request.POST.get('year') or cur_yr).strip() or cur_yr
    is_past_year = (selected_year != cur_yr)
    q = (request.GET.get('q') or request.POST.get('q') or '').strip()

    if selected_year == cur_yr:
        base_qs = get_active_students_qs(cur_yr)
    else:
        base_qs = User.objects.filter(role=User.ROLE_STUDENT, academic_year=selected_year)

    raw_room_param = (request.GET.get('room') or request.POST.get('room') or '').strip()
    students_prefs = get_user_ui_preferences(request.user)
    students_room_pref_key = f'students_room_s{get_current_semester()}'
    if raw_room_param:
        room_filter = raw_room_param
        if request.method == 'GET' and 'room' in request.GET:
            save_user_ui_preferences(request.user, {students_room_pref_key: raw_room_param})
    elif students_prefs.get(students_room_pref_key):
        room_filter = str(students_prefs.get(students_room_pref_key)).strip()
    elif base_qs.filter(room_code='01').exists() or not base_qs.exists():
        room_filter = '01'
    else:
        populated_codes = list(base_qs.exclude(room_code='').values_list('room_code', flat=True).distinct())
        first_cls_code = (
            Classroom.objects.filter(code__in=populated_codes)
            .order_by('grade_level', 'code')
            .values_list('code', flat=True)
            .first()
        )
        room_filter = first_cls_code or (sorted(populated_codes)[0] if populated_codes else 'all')

    def _students_redir(yr=selected_year, rm=room_filter, search=q):
        from urllib.parse import urlencode
        params = {'year': yr, 'room': rm}
        if search:
            params['q'] = search
        return redirect(f"{reverse('core:teacher_students')}?{urlencode(params)}")

    if request.method == 'POST':
        action = (request.POST.get('action') or '').strip()
        if action == 'create_student':
            sid = (request.POST.get('student_id') or '').strip()
            prefix = (request.POST.get('title_prefix') or 'นาย').strip()
            fname = (request.POST.get('first_name') or '').strip()
            lname = (request.POST.get('last_name') or '').strip()
            rcode = (request.POST.get('room_code') or '01').strip()
            cno = _safe_int(request.POST.get('class_number'), 1, min_val=0)
            gname = (request.POST.get('group_name') or 'กลุ่ม A').strip()
            if not re.match(r'^\d{5}$', sid):
                messages.error(request, 'เลขประจำตัวนักเรียนต้องเป็นตัวเลข 5 หลัก')
            elif User.objects.filter(role=User.ROLE_STUDENT, academic_year=selected_year, student_id=sid).exists():
                messages.error(request, f'เลขประจำตัว {sid} มีอยู่ในระบบปีการศึกษา {selected_year} แล้ว')
            else:
                room_obj = Classroom.objects.filter(code=rcode).first()
                st = User(
                    username=generate_unique_student_username(sid, selected_year),
                    student_id=sid,
                    academic_year=selected_year,
                    email=f's{sid}@debsirin.ac.th',
                    title_prefix=prefix,
                    first_name=fname,
                    last_name=lname,
                    classroom=room_obj,
                    room_code=rcode,
                    class_number=cno,
                    group_name=gname,
                    role=User.ROLE_STUDENT,
                    is_active=(selected_year == cur_yr),
                    total_score=0.0,
                )
                st.set_password(sid)
                st.save()
                messages.success(request, f'เพิ่มนักเรียน {sid} ({st.get_full_name()}) ปีการศึกษา {selected_year} อีเมล {st.email} เรียบร้อยแล้ว')
                return _students_redir(yr=selected_year, rm=rcode, search='')

        elif action in ('delete_selected_students', 'delete_all_students'):
            confirm_pwd = request.POST.get('confirm_password') or ''
            fresh_actor = User.objects.filter(pk=request.user.pk).first()
            if not fresh_actor or not confirm_pwd or not fresh_actor.check_password(confirm_pwd):
                messages.error(request, 'รหัสผ่านยืนยันไม่ถูกต้อง! ไม่สามารถลบรายชื่อนักเรียนได้')
                return _students_redir()

            if action == 'delete_selected_students':
                raw_ids = list(request.POST.getlist('student_ids'))
                if len(raw_ids) == 1 and ',' in str(raw_ids[0]):
                    raw_ids = [x.strip() for x in str(raw_ids[0]).split(',') if x.strip()]
                clean_ids = [int(x) for x in raw_ids if str(x).strip().isdigit()]
                if not clean_ids:
                    messages.error(request, 'กรุณาเลือกนักเรียนอย่างน้อย 1 คนก่อนกดลบ')
                    return _students_redir()
                del_cnt = delete_students_queryset(base_qs.filter(pk__in=clean_ids))
                messages.success(request, f'ลบรายชื่อนักเรียนที่เลือกจำนวน {del_cnt} คน (ปีการศึกษา {selected_year}) เรียบร้อยแล้ว')
                return _students_redir()

            # delete_all_students
            delete_scope = (request.POST.get('delete_scope') or 'filtered').strip()
            del_qs = base_qs
            if delete_scope == 'filtered':
                if room_filter and room_filter != 'all':
                    del_qs = del_qs.filter(room_code=room_filter)
                if q:
                    del_qs = del_qs.filter(
                        Q(student_id__icontains=q) | Q(first_name__icontains=q) | Q(last_name__icontains=q) | Q(email__icontains=q)
                    )
                scope_label = f'ตามตัวกรองปัจจุบัน (ปีการศึกษา {selected_year})'
            else:
                scope_label = f'ทั้งหมดของปีการศึกษา {selected_year}'
            del_cnt = delete_students_queryset(del_qs)
            messages.success(request, f'ลบรายชื่อนักเรียน{scope_label} จำนวน {del_cnt} คนเรียบร้อยแล้ว')
            return _students_redir()

    qs = base_qs.select_related('classroom')
    if room_filter and room_filter != 'all':
        qs = qs.filter(room_code=room_filter)
    if q:
        qs = qs.filter(
            Q(student_id__icontains=q) | Q(first_name__icontains=q) | Q(last_name__icontains=q) | Q(email__icontains=q)
        )

    if request.GET.get('export') == 'xlsx':
        wb = students_export_workbook(qs.order_by('room_code', 'class_number', 'student_id'))
        return workbook_response(wb, f'รายชื่อนักเรียน_COMSC4_{selected_year}_{room_filter}.xlsx')

    students = list(qs.order_by('room_code', 'class_number', 'student_id'))
    classrooms = Classroom.objects.all().order_by('grade_level', 'code')

    return render(request, 'teacher/students.html', {
        'students': students,
        'classrooms': classrooms,
        'selected_room': room_filter,
        'q': q,
        'selected_year': selected_year,
        'cur_yr': cur_yr,
        'is_past_year': is_past_year,
        'all_years': all_years,
        'total_filtered_count': len(students),
        'year_total_count': base_qs.count(),
    })


@teacher_required
def teacher_students_report_view(request):
    """สร้างเอกสาร/รายงานในหน้าจัดการนักเรียน (เลือกหลายห้อง, เลือกเฉพาะผู้ค้างส่งงาน, จัดคอลัมน์, Preview A4, Export Excel)"""
    cur_yr = get_current_academic_year()
    cur_sem = get_current_semester()
    all_years = sorted(
        set(AcademicYear.objects.values_list('year', flat=True))
        | set(User.objects.filter(role=User.ROLE_STUDENT).exclude(academic_year='').values_list('academic_year', flat=True))
        | {cur_yr},
        reverse=True,
    )
    selected_year = (request.GET.get('year') or cur_yr).strip() or cur_yr
    selected_semester = (request.GET.get('semester') or cur_sem).strip() or cur_sem
    selected_rooms = [r.strip() for r in request.GET.getlist('rooms') if r.strip() and r.strip() != 'all']
    work_filter = (request.GET.get('work_filter') or 'all').strip()
    if work_filter not in ('all', 'missing_any', 'missing_activity', 'submitted_all'):
        work_filter = 'all'
    activity_id = (request.GET.get('activity_id') or '').strip()

    classrooms = list(Classroom.objects.all().order_by('grade_level', 'code'))
    qs = User.objects.filter(role=User.ROLE_STUDENT, academic_year=selected_year)
    if selected_rooms:
        qs = qs.filter(room_code__in=selected_rooms)
    students = list(qs.order_by('room_code', 'class_number', 'student_id'))

    catalog = get_report_field_catalog('teacher')
    raw_fields = (request.GET.get('fields') or '').strip()
    if raw_fields:
        selected_keys = [x.strip() for x in raw_fields.split(',') if x.strip()]
    else:
        selected_keys = ['room_name', 'class_number', 'student_id', 'full_name', 'missing_count', 'missing_titles']

    default_pp = 10 if 'photo' in selected_keys else 25
    per_page = _safe_int(request.GET.get('per_page'), default_pp, min_val=1, max_val=60)
    orientation = 'landscape' if request.GET.get('orientation') == 'landscape' else 'portrait'
    sort_by = (request.GET.get('sort_by') or 'class_number').strip()

    room_label = (
        ', '.join(c.name for c in classrooms if c.code in selected_rooms)
        if selected_rooms else 'ทุกห้องเรียน'
    )
    work_label_map = {
        'all': 'นักเรียนทั้งหมด',
        'missing_any': 'เฉพาะผู้ค้างส่งงาน (≥ 1 ชิ้น)',
        'missing_activity': 'เฉพาะผู้ยังไม่ส่งใบงานที่เลือก',
        'submitted_all': 'เฉพาะผู้ส่งงานครบแล้ว',
    }
    title = (request.GET.get('title') or f'รายงานข้อมูลนักเรียน ({room_label}) ปีการศึกษา {selected_year}').strip()
    subtitle = (request.GET.get('subtitle') or f'{work_label_map.get(work_filter, "")} · ภาคเรียนที่ {selected_semester} · หน้าละ {per_page} คน').strip()
    action = (request.GET.get('action') or '').strip()

    columns_meta, rows_data = collect_student_report_rows(
        students,
        selected_keys,
        mode='teacher',
        academic_year=selected_year,
        semester=selected_semester,
        work_filter=work_filter,
        activity_id=activity_id,
        sort_by=sort_by,
    )
    pages = paginate_report_rows(rows_data, per_page=per_page)

    if action == 'download':
        xlsx_bytes = build_custom_report_excel_bytes(
            title, subtitle, columns_meta, pages, orientation=orientation
        )
        resp = HttpResponse(
            xlsx_bytes,
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        )
        resp['Content-Disposition'] = f'attachment; filename="students_custom_report_{selected_year}_{work_filter}.xlsx"'
        return resp

    activities = list(
        LearningActivity.objects.filter(
            academic_year=selected_year, semester=selected_semester, is_active=True
        ).order_by('order_no', 'id')
    )

    return render(request, 'homeroom/custom_report.html', {
        'mode': 'teacher',
        'back_url': reverse('core:teacher_students') + f'?year={selected_year}',
        'back_label': 'กลับหน้าจัดการนักเรียน',
        'page_title': f'สร้างรายงาน / เอกสารนักเรียน (Custom A4 / Excel) — ปีการศึกษา {selected_year}',
        'catalog': catalog,
        'selected_keys': [c['key'] for c in columns_meta],
        'selected_keys_csv': ','.join(c['key'] for c in columns_meta),
        'selected_order_json': json.dumps([c['key'] for c in columns_meta], ensure_ascii=False),
        'columns_meta': columns_meta,
        'pages': pages,
        'total_rows': len(rows_data),
        'per_page': per_page,
        'orientation': orientation,
        'sort_by': sort_by,
        'report_title': title,
        'report_subtitle': subtitle,
        'show_preview': (action == 'preview' or request.GET.get('preview') == '1' or not action),
        'all_years': all_years,
        'selected_year': selected_year,
        'selected_semester': selected_semester,
        'classrooms': classrooms,
        'selected_rooms': selected_rooms,
        'work_filter': work_filter,
        'activity_id': activity_id,
        'activities': activities,
    })


@teacher_required
def teacher_import_students_view(request):
    """นำเข้ารายชื่อนักเรียนตามกระบวนการแบบโปรเจกต์ DSCOMPOSN (ตรวจสอบคอลัมน์ + Preview ก่อนนำเข้าจริง แยกตามปีการศึกษา)"""
    from pathlib import Path
    from django.conf import settings

    cur_yr = get_current_academic_year()
    all_years = sorted(
        set(AcademicYear.objects.values_list('year', flat=True))
        | set(User.objects.filter(role=User.ROLE_STUDENT).exclude(academic_year='').values_list('academic_year', flat=True))
        | {cur_yr},
        reverse=True,
    )
    selected_year = (request.GET.get('year') or request.POST.get('year') or cur_yr).strip() or cur_yr
    result = None
    preview = None
    if request.method == 'POST':
        action = request.POST.get('action', '')
        if action == 'confirm_import' and request.session.get('comsc4_import_students_preview'):
            pdata = request.session.pop('comsc4_import_students_preview')
            target_imp_yr = pdata.get('academic_year') or selected_year or cur_yr
            result = import_students_from_preview(pdata, academic_year=target_imp_yr)
            if target_imp_yr != cur_yr:
                User.objects.filter(role=User.ROLE_STUDENT, academic_year=target_imp_yr).update(is_active=False)
            messages.success(
                request,
                f'Import สำเร็จ (ปีการศึกษา {result.get("academic_year", target_imp_yr)}): เพิ่มใหม่ {result["created"]} คน, ทับข้อมูลเดิม {result["updated"]} คน'
            )
        elif action == 'load_default_csv':
            csv_path = Path(settings.BASE_DIR) / 'students_data.csv'
            if not csv_path.exists():
                csv_path = Path(settings.BASE_DIR) / 'student_data.csv'
            if csv_path.exists():
                with open(csv_path, 'rb') as fp:
                    result = import_students_file(fp, academic_year=selected_year)
                if selected_year != cur_yr:
                    User.objects.filter(role=User.ROLE_STUDENT, academic_year=selected_year).update(is_active=False)
                messages.success(
                    request,
                    f'โหลดข้อมูลเริ่มต้นจาก {csv_path.name} (ปีการศึกษา {selected_year}) สำเร็จ: เพิ่มใหม่ {result["created"]} คน, อัปเดต {result["updated"]} คน'
                )
            else:
                messages.error(request, 'ไม่พบไฟล์ students_data.csv ในโฟลเดอร์โปรเจกต์')
        elif 'file' in request.FILES:
            uploaded = request.FILES['file']
            if action == 'preview':
                try:
                    preview = preview_students(uploaded, academic_year=selected_year)
                    request.session['comsc4_import_students_preview'] = {
                        'academic_year': selected_year,
                        'filename': uploaded.name,
                        'rows': preview['rows'],
                        'present_fields': preview.get('present_fields', []),
                    }
                except ValueError as e:
                    messages.error(request, str(e))
            else:
                try:
                    result = import_students_file(uploaded, academic_year=selected_year)
                    if selected_year != cur_yr:
                        User.objects.filter(role=User.ROLE_STUDENT, academic_year=selected_year).update(is_active=False)
                    messages.success(
                        request,
                        f'Import สำเร็จ (ปีการศึกษา {selected_year}): เพิ่มใหม่ {result["created"]} คน, ทับข้อมูลเดิม {result["updated"]} คน'
                    )
                except ValueError as e:
                    messages.error(request, str(e))

    return render(request, 'teacher/import_students.html', {
        'title': f'Import ข้อมูลนักเรียน (CSV / Excel) · ปีการศึกษา {selected_year}',
        'current_academic_year': selected_year,
        'selected_year': selected_year,
        'cur_yr': cur_yr,
        'all_years': all_years,
        'result': result,
        'preview': preview,
        'columns': STUDENT_COLUMNS_TH,
        'columns_en': STUDENT_COLUMNS,
    })


@teacher_required
def teacher_students_template_view(request):
    lang = 'en' if request.GET.get('lang') == 'en' else 'th'
    fmt = (request.GET.get('fmt') or 'xlsx').strip().lower()
    if fmt == 'csv':
        headers, rows = students_template_data(lang=lang)
        fname = 'template_students_en.csv' if lang == 'en' else 'ตัวอย่างไฟล์นำเข้านักเรียน_COMSC4.csv'
        return csv_template_response(headers, rows, fname)
    wb = students_template_workbook(lang=lang)
    fname = 'template_students_en.xlsx' if lang == 'en' else 'ตัวอย่างไฟล์นำเข้านักเรียน_COMSC4.xlsx'
    return workbook_response(wb, fname)


def _require_teacher_json(request):
    """ตรวจสอบสิทธิ์ JSON API ฝั่ง Server-to-Server (เฉพาะครู/Admin เท่านั้น)"""
    if not request.user.is_authenticated:
        return JsonResponse({'ok': False, 'error': 'กรุณาเข้าสู่ระบบก่อนใช้งาน'}, status=401)
    if not request.user.is_teacher_role:
        return JsonResponse({'ok': False, 'error': 'สิทธิ์ไม่เพียงพอ (เฉพาะครูผู้สอนหรือผู้ดูแลระบบ)'}, status=403)
    return None


def _build_comsc4_room_counts(academic_year):
    rows = (
        User.objects.filter(role=User.ROLE_STUDENT, academic_year=academic_year)
        .values('room_code')
        .annotate(cnt=Count('id'))
    )
    return {str(r['room_code'] or '').strip(): int(r['cnt'] or 0) for r in rows}


def _enrich_eduprint_rooms(rooms_payload, academic_year):
    room_counts = _build_comsc4_room_counts(academic_year)
    for entry in rooms_payload.get('items') or []:
        _, rcode, _ = resolve_classroom_code(entry.get('level') or '4', entry.get('room') or '1')
        entry['comsc4_room_code'] = rcode
        entry['imported_count'] = room_counts.get(rcode, 0)
    return rooms_payload


@teacher_required
def teacher_eduprint_import_view(request):
    """หน้าเชื่อม API ระบบกลาง EDUPRINT: เลือกชั้น/ห้องที่ต้องการนำเข้า + ค้นหา/ดึงรายคน (Server-to-Server + Offline Fallback)"""
    cur_yr = get_current_academic_year()
    all_years = sorted(
        set(AcademicYear.objects.values_list('year', flat=True))
        | set(User.objects.filter(role=User.ROLE_STUDENT).exclude(academic_year='').values_list('academic_year', flat=True))
        | {cur_yr},
        reverse=True,
    )
    selected_year = (request.GET.get('year') or request.POST.get('year') or cur_yr).strip() or cur_yr
    client = get_eduprint_client()
    preview = None
    result = None
    roster_diff = None
    selected_rooms_set = set()

    if request.method == 'POST':
        action = (request.POST.get('action') or '').strip()
        if action in ('update_roster', 'sync_now'):
            # ช่องทางเดียวในหน้านี้ที่ติดต่อไปยัง EDUPRINT Server
            sync_res = client.sync(force=True)
            if not sync_res.get('ok'):
                messages.error(request, sync_res.get('error') or 'อัปเดตรายชื่อจาก EDUPRINT ไม่สำเร็จ')
            else:
                all_ep_students = client.get_all_cached_students()
                roster_diff = compute_eduprint_roster_diff(all_ep_students, academic_year=selected_year)
                request.session['comsc4_eduprint_diff_pending'] = {
                    'academic_year': selected_year,
                    'rows_by_sid': roster_diff['actionable_rows_by_sid'],
                }
                if sync_res.get('is_offline_fallback'):
                    messages.warning(
                        request,
                        f'เชื่อมต่อ EDUPRINT ไม่ได้ ({sync_res.get("warning") or "โหมดออฟไลน์"}) — '
                        f'ตรวจสอบจากแคชสำรองในเครื่อง พบการเปลี่ยนแปลง {roster_diff["total_changes"]} รายการ',
                    )
                elif sync_res.get('not_modified'):
                    messages.info(
                        request,
                        f'ข้อมูล EDUPRINT เป็นเวอร์ชันล่าสุดแล้ว (304 Not Modified · data_version: {sync_res.get("data_version") or "-"}) — '
                        f'พบความแตกต่างกับรายชื่อในระบบ {roster_diff["total_changes"]} รายการ',
                    )
                else:
                    messages.success(
                        request,
                        f'Update รายชื่อจาก EDUPRINT สำเร็จ: นักเรียน {sync_res.get("student_count", 0)} คน, '
                        f'ห้อง {sync_res.get("room_count", 0)} ห้อง · พบความเปลี่ยนแปลง {roster_diff["total_changes"]} รายการ',
                    )

        elif action == 'apply_diff':
            pending = request.session.pop('comsc4_eduprint_diff_pending', None) or {}
            target_imp_yr = (pending.get('academic_year') or selected_year or cur_yr).strip()
            rows_by_sid = pending.get('rows_by_sid') or {}
            update_sids = [s.strip() for s in request.POST.getlist('apply_update_sids') if s.strip()]
            deactivate_sids = [s.strip() for s in request.POST.getlist('deactivate_missing_sids') if s.strip()]

            selected_rows = [rows_by_sid[s] for s in update_sids if s in rows_by_sid]
            created_cnt, updated_cnt, err_list = 0, 0, []
            if selected_rows:
                imp_res = import_students_from_preview(
                    {'academic_year': target_imp_yr, 'rows': selected_rows},
                    academic_year=target_imp_yr,
                    preserve_existing_group=True,
                )
                created_cnt = imp_res['created']
                updated_cnt = imp_res['updated']
                err_list = imp_res['errors']
                if target_imp_yr != cur_yr:
                    User.objects.filter(role=User.ROLE_STUDENT, academic_year=target_imp_yr).update(is_active=False)

            deactivated_cnt = 0
            if deactivate_sids:
                deactivated_cnt = User.objects.filter(
                    role=User.ROLE_STUDENT,
                    academic_year=target_imp_yr,
                    student_id__in=deactivate_sids,
                    is_active=True,
                ).update(is_active=False)

            if not selected_rows and not deactivate_sids:
                messages.info(request, 'ไม่ได้เลือกรายการเปลี่ยนแปลงใดๆ')
            else:
                result = {
                    'created': created_cnt,
                    'updated': updated_cnt,
                    'deactivated': deactivated_cnt,
                    'errors': err_list,
                    'total': len(selected_rows) + deactivated_cnt,
                    'academic_year': target_imp_yr,
                }
                messages.success(
                    request,
                    f'อัปเดตการเปลี่ยนแปลงเรียบร้อยแล้ว (ปีการศึกษา {target_imp_yr}): '
                    f'เพิ่มใหม่ {created_cnt} คน, อัปเดต {updated_cnt} คน, ปิดใช้งาน {deactivated_cnt} คน',
                )

        elif action == 'preview_rooms':
            selected_rooms = [r.strip() for r in request.POST.getlist('selected_rooms') if r.strip()]
            selected_rooms_set = set(selected_rooms)
            if not selected_rooms:
                messages.error(request, 'กรุณาเลือกอย่างน้อย 1 ห้องเรียนก่อนกดตรวจสอบรายชื่อ (Preview)')
            else:
                fetched = client.get_students_for_selected_rooms(selected_rooms, cache_only=True)
                items = fetched.get('items') or []
                if not fetched.get('ok') and not items:
                    messages.error(request, (fetched.get('status') or {}).get('error') or 'ยังไม่มีข้อมูลแคชในเครื่อง กรุณากดปุ่ม "Update รายชื่อจาก EDUPRINT"')
                elif not items:
                    messages.warning(request, 'ไม่พบรายชื่อนักเรียนในห้องที่เลือกจากแคชในเครื่อง')
                else:
                    preview = preview_students_from_eduprint(items, academic_year=selected_year)
                    request.session['comsc4_eduprint_import_preview'] = {
                        'academic_year': selected_year,
                        'selected_rooms': selected_rooms,
                        'rows': preview['rows'],
                    }

        elif action == 'confirm_import':
            pdata = request.session.pop('comsc4_eduprint_import_preview', None)
            if not pdata:
                messages.error(request, 'ไม่พบข้อมูล Preview กรุณาเลือกห้องและกดตรวจสอบรายชื่อใหม่อีกครั้ง')
            else:
                target_imp_yr = (pdata.get('academic_year') or selected_year or cur_yr).strip()
                result = import_students_from_preview(
                    pdata,
                    academic_year=target_imp_yr,
                    preserve_existing_group=True,
                )
                if target_imp_yr != cur_yr:
                    User.objects.filter(role=User.ROLE_STUDENT, academic_year=target_imp_yr).update(is_active=False)
                messages.success(
                    request,
                    f'นำเข้าจาก EDUPRINT สำเร็จ (ปีการศึกษา {result.get("academic_year", target_imp_yr)}): '
                    f'เพิ่มใหม่ {result["created"]} คน, อัปเดต {result["updated"]} คน',
                )

        elif action == 'import_rooms':
            selected_rooms = [r.strip() for r in request.POST.getlist('selected_rooms') if r.strip()]
            selected_rooms_set = set(selected_rooms)
            if not selected_rooms:
                messages.error(request, 'กรุณาเลือกอย่างน้อย 1 ห้องเรียนก่อนนำเข้า')
            else:
                fetched = client.get_students_for_selected_rooms(selected_rooms, cache_only=True)
                items = fetched.get('items') or []
                if not fetched.get('ok') and not items:
                    messages.error(request, (fetched.get('status') or {}).get('error') or 'ยังไม่มีข้อมูลแคชในเครื่อง กรุณากดปุ่ม "Update รายชื่อจาก EDUPRINT"')
                elif not items:
                    messages.warning(request, 'ไม่พบรายชื่อนักเรียนในห้องที่เลือกจากแคชในเครื่อง')
                else:
                    pdata = preview_students_from_eduprint(items, academic_year=selected_year)
                    result = import_students_from_preview(
                        pdata,
                        academic_year=selected_year,
                        preserve_existing_group=True,
                    )
                    if selected_year != cur_yr:
                        User.objects.filter(role=User.ROLE_STUDENT, academic_year=selected_year).update(is_active=False)
                    messages.success(
                        request,
                        f'นำเข้าจาก EDUPRINT สำเร็จ (ปีการศึกษา {selected_year}): '
                        f'เพิ่มใหม่ {result["created"]} คน, อัปเดต {result["updated"]} คน',
                    )

        elif action == 'import_single':
            sid = (request.POST.get('student_id') or '').strip()
            if not sid:
                messages.error(request, 'กรุณาระบุเลขประจำตัวนักเรียนที่ต้องการนำเข้า')
            else:
                fetched = client.get_student_by_id(sid, cache_only=True)
                if not fetched.get('ok') or not fetched.get('item'):
                    messages.error(request, fetched.get('error') or f'ไม่พบนักเรียนรหัส {sid} ในแคชในเครื่อง')
                else:
                    pdata = preview_students_from_eduprint([fetched['item']], academic_year=selected_year)
                    result = import_students_from_preview(
                        pdata,
                        academic_year=selected_year,
                        preserve_existing_group=True,
                    )
                    if selected_year != cur_yr:
                        User.objects.filter(role=User.ROLE_STUDENT, academic_year=selected_year).update(is_active=False)
                    if result['errors']:
                        messages.error(request, f'ไม่สามารถนำเข้า {sid} ได้: {result["errors"][0][1]}')
                    else:
                        messages.success(
                            request,
                            f'นำเข้านักเรียน {sid} ({fetched["item"].get("full_name", "")}) เข้าปีการศึกษา {selected_year} สำเร็จ '
                            f'(เพิ่มใหม่ {result["created"]}, อัปเดต {result["updated"]})',
                        )

    # อ่านข้อมูลห้องจากแคชในเครื่องเท่านั้น (จะไม่ติดต่อ EDUPRINT จนกว่าจะกดปุ่ม Update รายชื่อ)
    rooms_payload = _enrich_eduprint_rooms(client.get_rooms(cache_only=True), selected_year)
    ep_status = rooms_payload.get('status') or client.get_status()
    levels = rooms_payload.get('levels') or []
    levels_rooms_map = {
        lv['level']: [
            {
                'room': r['room'],
                'key': r['key'],
                'label': r['label'],
                'short_label': r.get('short_label') or '',
                'student_count': r.get('student_count') or 0,
            }
            for r in lv['rooms']
        ]
        for lv in levels
    }

    return render(request, 'teacher/eduprint_import.html', {
        'selected_year': selected_year,
        'cur_yr': cur_yr,
        'all_years': all_years,
        'ep_status': ep_status,
        'levels': levels,
        'levels_rooms_json': json.dumps(levels_rooms_map, ensure_ascii=False),
        'total_ep_rooms': rooms_payload.get('count') or 0,
        'selected_rooms_set': selected_rooms_set,
        'preview': preview,
        'result': result,
        'roster_diff': roster_diff,
    })


def api_eduprint_status(request):
    """Server-to-Server Proxy: ตรวจสถานะการเชื่อมต่อและ data_version ของ EDUPRINT (TTL 5-10 นาที)"""
    err = _require_teacher_json(request)
    if err is not None:
        return err
    client = get_eduprint_client()
    status = client.ensure_fresh_snapshot(force=False)
    return JsonResponse({'ok': bool(status.get('ok')), 'status': status})


@require_POST
def api_eduprint_sync(request):
    """Server-to-Server Proxy: สั่งซิงก์ข้อมูลจาก EDUPRINT ทันที"""
    err = _require_teacher_json(request)
    if err is not None:
        return err
    client = get_eduprint_client()
    status = client.sync(force=True)
    return JsonResponse({'ok': bool(status.get('ok')), 'status': status})


def api_eduprint_rooms(request):
    """Server-to-Server Proxy: ดึงข้อมูลห้องเรียน แผนการเรียน และครูที่ปรึกษาจาก EDUPRINT (รองรับ cache_only=1)"""
    err = _require_teacher_json(request)
    if err is not None:
        return err
    level = (request.GET.get('level') or '').strip()
    room = (request.GET.get('room') or '').strip()
    cache_only = (request.GET.get('cache_only') == '1')
    selected_year = (request.GET.get('year') or get_current_academic_year()).strip() or get_current_academic_year()
    client = get_eduprint_client()
    data = _enrich_eduprint_rooms(client.get_rooms(level=level, room=room, cache_only=cache_only), selected_year)
    return JsonResponse(data)


def api_eduprint_students(request):
    """Server-to-Server Proxy: ค้นหารายชื่อนักเรียนจาก EDUPRINT (รองรับ cache_only=1 และ Offline Cache)"""
    err = _require_teacher_json(request)
    if err is not None:
        return err
    level = (request.GET.get('level') or '').strip()
    room = (request.GET.get('room') or '').strip()
    q = (request.GET.get('q') or '').strip()
    cache_only = (request.GET.get('cache_only') == '1')
    limit = _safe_int(request.GET.get('limit'), 50, min_val=1, max_val=500)
    offset = _safe_int(request.GET.get('offset'), 0, min_val=0)
    selected_year = (request.GET.get('year') or get_current_academic_year()).strip() or get_current_academic_year()

    client = get_eduprint_client()
    data = client.search_students(level=level, room=room, q=q, limit=limit, offset=offset, cache_only=cache_only)
    items = data.get('items') or []
    if items:
        sids = [str(it.get('student_id') or '').strip() for it in items if it.get('student_id')]
        existing_ids = set(
            User.objects.filter(
                role=User.ROLE_STUDENT,
                academic_year=selected_year,
                student_id__in=sids,
            ).values_list('student_id', flat=True)
        )
        for it in items:
            _, rcode, _ = resolve_classroom_code(it.get('level') or '4', it.get('room') or '1')
            it['already_in_comsc4'] = str(it.get('student_id') or '').strip() in existing_ids
            it['suggested_room_code'] = rcode
    return JsonResponse(data)


def api_eduprint_student_detail(request, student_id):
    """Server-to-Server Proxy: ดึงข้อมูลนักเรียนรายคนจาก EDUPRINT (รองรับ cache_only=1, ETag 304 และ Offline Fallback)"""
    err = _require_teacher_json(request)
    if err is not None:
        return err
    cache_only = (request.GET.get('cache_only') == '1')
    selected_year = (request.GET.get('year') or get_current_academic_year()).strip() or get_current_academic_year()
    client = get_eduprint_client()
    res = client.get_student_by_id(student_id, cache_only=cache_only)
    if not res.get('ok'):
        http_status = 404 if res.get('not_found') else 503
        return JsonResponse(res, status=http_status)
    item = res.get('item') or {}
    sid = str(item.get('student_id') or '').strip()
    _, rcode, _ = resolve_classroom_code(item.get('level') or '4', item.get('room') or '1')
    res['suggested_room_code'] = rcode
    res['already_in_comsc4'] = bool(
        sid and User.objects.filter(role=User.ROLE_STUDENT, academic_year=selected_year, student_id=sid).exists()
    )
    return JsonResponse(res)


@teacher_required
def teacher_student_edit_view(request, user_id):
    student = get_object_or_404(User, pk=user_id, role=User.ROLE_STUDENT)
    classrooms = Classroom.objects.all()
    student_year = student.academic_year or get_current_academic_year()

    if request.method == 'POST':
        action = request.POST.get('action', 'save_profile')
        if action == 'upload_photo':
            cropped_b64 = request.POST.get('cropped_image_data', '')
            uploaded_file = request.FILES.get('avatar_file')
            rotate_deg = _safe_int(request.POST.get('rotate_deg'), 0)
            try:
                process_cropped_or_rotated_avatar(student, uploaded_file=uploaded_file, cropped_base64=cropped_b64, rotate_deg=rotate_deg)
                messages.success(request, f'อัปเดตรูปประจำตัวของ {student.get_full_name()} เรียบร้อยแล้ว')
            except Exception as ex:
                messages.error(request, f'เกิดข้อผิดพลาด: {ex}')
        elif action == 'save_profile':
            student.title_prefix = (request.POST.get('title_prefix') or '').strip()
            student.first_name = (request.POST.get('first_name') or '').strip()
            student.last_name = (request.POST.get('last_name') or '').strip()
            rcode = (request.POST.get('room_code') or student.room_code).strip()
            student.room_code = rcode
            student.classroom = Classroom.objects.filter(code=rcode).first()
            student.class_number = _safe_int(request.POST.get('class_number'), student.class_number, min_val=0)
            student.group_name = (request.POST.get('group_name') or 'กลุ่ม A').strip()
            student.email = f's{student.student_id}@debsirin.ac.th'
            student.save()
            messages.success(request, 'บันทึกข้อมูลนักเรียนเรียบร้อยแล้ว')
            return redirect(f'/teacher/students/?year={student_year}&room={student.room_code}')

    return render(request, 'teacher/student_edit.html', {
        'student': student,
        'student_year': student_year,
        'classrooms': classrooms,
    })


def _get_previous_years_for_copy(cur_yr, requested_year=''):
    """คืนรายการปีการศึกษาก่อนหน้า (สำหรับเลือกคัดลอกบทเรียน/กิจกรรม) และปีต้นทางที่เลือก"""
    title_map = dict(AcademicYear.objects.values_list('year', 'title'))
    seen = set()
    year_codes = []
    for y in AcademicYear.objects.exclude(year=cur_yr).order_by('-year').values_list('year', flat=True):
        if y and y != cur_yr and y not in seen:
            seen.add(y)
            year_codes.append(y)
    for model in (LessonContent, LearningActivity):
        for y in model.objects.exclude(academic_year=cur_yr).values_list('academic_year', flat=True).distinct():
            if y and y != cur_yr and y not in seen:
                seen.add(y)
                year_codes.append(y)
    year_codes.sort(reverse=True)
    req = (requested_year or '').strip()
    copy_source_year = req if req in year_codes else (year_codes[0] if year_codes else '')
    prev_years = [{'year_code': y, 'title': title_map.get(y) or f'ปีการศึกษา {y}'} for y in year_codes]
    return prev_years, copy_source_year


@teacher_required
def teacher_lessons_quizzes_view(request):
    """(ฝั่งครู/Admin) จัดการบทเรียนแบบ Word + PDF + Auto-Save + วิดีโอ YouTube + แบบทดสอบ"""
    cur_yr = get_current_academic_year()
    cur_sem = get_current_semester()
    ensure_default_algorithm_lessons(academic_year=cur_yr, created_by=request.user, semester=cur_sem)
    valid_modules = {k for k, _ in LessonContent.INTERACTIVE_MODULE_CHOICES}

    def _lesson_redir(edit_id=None, create_mode=False, edit_quiz_id=None):
        params = []
        if create_mode:
            params.append('create=1')
        elif edit_id:
            params.append(f'edit={edit_id}')
        if edit_quiz_id:
            params.append(f'edit_quiz={edit_quiz_id}')
        qs = ('?' + '&'.join(params)) if params else ''
        return redirect(reverse('core:teacher_lessons_quizzes') + qs)

    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'copy_lessons_from_year':
            src_y = (request.POST.get('source_year') or '').strip()
            lesson_ids = [int(x) for x in request.POST.getlist('lesson_ids') if str(x).isdigit()]
            open_after = (request.POST.get('open_after') == '1')
            if not src_y or src_y == cur_yr:
                messages.warning(request, 'กรุณาเลือกปีการศึกษาต้นทางที่แตกต่างจากปีปัจจุบัน')
                return _lesson_redir(create_mode=open_after)
            if not lesson_ids:
                messages.warning(request, 'กรุณาเลือกบทเรียนที่ต้องการคัดลอกอย่างน้อย 1 บทเรียน')
                return _lesson_redir(create_mode=open_after)
            res = copy_lessons_and_activities_to_academic_year(
                src_y, cur_yr,
                lesson_ids=lesson_ids,
                activity_ids=[],
                allow_duplicate=open_after,
                created_by=request.user,
            )
            messages.success(
                request,
                f'คัดลอกบทเรียนจากปีการศึกษา {src_y} เรียบร้อยแล้ว ({res["lessons_copied"]} บทเรียน, ข้ามซ้ำ {res["lessons_skipped"]} รายการ)',
            )
            if open_after and res['created_lesson_ids']:
                return _lesson_redir(edit_id=res['created_lesson_ids'][0])
            return _lesson_redir()
        if action == 'create_lesson':
            title = (request.POST.get('title') or '').strip()
            if title:
                raw_unit = (request.POST.get('unit_number') or '').strip()
                if raw_unit.isdigit() and int(raw_unit) > 0:
                    unit_no = int(raw_unit)
                else:
                    max_u = LessonContent.objects.filter(academic_year=cur_yr, semester=cur_sem).aggregate(m=Max('unit_number'))['m'] or 0
                    unit_no = max_u + 1
                imod = (request.POST.get('interactive_module') or '').strip()
                if imod not in valid_modules:
                    imod = ''
                pdf_mode = (request.POST.get('pdf_display_mode') or LessonContent.PDF_EMBED).strip()
                if pdf_mode not in (LessonContent.PDF_EMBED, LessonContent.PDF_DOWNLOAD):
                    pdf_mode = LessonContent.PDF_EMBED
                _doc_pdf = request.FILES.get('document_pdf')
                _att_file = request.FILES.get('attachment')
                if (_doc_pdf and is_dangerous_upload_filename(_doc_pdf.name)[0]) or (_att_file and is_dangerous_upload_filename(_att_file.name)[0]):
                    messages.error(request, 'ไม่อนุญาตให้อัปโหลดไฟล์ประเภทนี้เพื่อความปลอดภัยของระบบ')
                    return _lesson_redir()
                lesson = LessonContent.objects.create(
                    academic_year=cur_yr,
                    semester=cur_sem,
                    unit_number=unit_no,
                    title=title[:200],
                    summary=(request.POST.get('summary') or '').strip(),
                    content_html=(request.POST.get('content_html') or '').strip(),
                    interactive_module=imod,
                    document_pdf=_doc_pdf,
                    pdf_display_mode=pdf_mode,
                    video_url=(request.POST.get('video_url') or '').strip()[:200],
                    attachment=_att_file,
                    is_published=(request.POST.get('is_published', '1') != '0'),
                    created_by=request.user,
                )
                messages.success(request, 'สร้างเนื้อหาบทเรียนใหม่เรียบร้อยแล้ว')
                if request.POST.get('stay_editor') == '1':
                    return _lesson_redir(edit_id=lesson.id)
        elif action == 'update_lesson':
            lesson = get_object_or_404(LessonContent, pk=_safe_int(request.POST.get('lesson_id'), 0), academic_year=cur_yr)
            lesson.unit_number = _safe_int(request.POST.get('unit_number'), lesson.unit_number, min_val=1)
            new_title = (request.POST.get('title') or '').strip()
            if new_title:
                lesson.title = new_title[:200]
            lesson.summary = (request.POST.get('summary') or '').strip()
            lesson.content_html = (request.POST.get('content_html') or '').strip()
            imod = (request.POST.get('interactive_module') or '').strip()
            if imod in valid_modules:
                lesson.interactive_module = imod
            pdf_mode = (request.POST.get('pdf_display_mode') or lesson.pdf_display_mode or LessonContent.PDF_EMBED).strip()
            if pdf_mode in (LessonContent.PDF_EMBED, LessonContent.PDF_DOWNLOAD):
                lesson.pdf_display_mode = pdf_mode
            lesson.video_url = (request.POST.get('video_url') or '').strip()[:200]
            lesson.is_published = (request.POST.get('is_published') == '1')
            if request.POST.get('clear_document_pdf') == '1' and lesson.document_pdf:
                lesson.document_pdf.delete(save=False)
                lesson.document_pdf = None
            if request.FILES.get('document_pdf') and not is_dangerous_upload_filename(request.FILES['document_pdf'].name)[0]:
                lesson.document_pdf = request.FILES['document_pdf']
            if request.POST.get('clear_attachment') == '1' and lesson.attachment:
                lesson.attachment.delete(save=False)
                lesson.attachment = None
            if request.FILES.get('attachment') and not is_dangerous_upload_filename(request.FILES['attachment'].name)[0]:
                lesson.attachment = request.FILES['attachment']
            lesson.save()
            messages.success(request, f'แก้ไขบทเรียน "{lesson.title}" เรียบร้อยแล้ว')
            if request.POST.get('stay_editor') == '1':
                return _lesson_redir(edit_id=lesson.id)
        elif action == 'move_lesson':
            lesson = get_object_or_404(LessonContent, pk=_safe_int(request.POST.get('lesson_id'), 0), academic_year=cur_yr)
            move_lesson_order(lesson, request.POST.get('direction'))
            messages.success(request, f'ปรับลำดับ "{lesson.title}" เรียบร้อยแล้ว')
        elif action == 'toggle_lesson_publish':
            lesson = get_object_or_404(LessonContent, pk=_safe_int(request.POST.get('lesson_id'), 0), academic_year=cur_yr)
            lesson.is_published = not lesson.is_published
            lesson.save(update_fields=['is_published'])
            messages.info(request, f'{"เผยแพร่" if lesson.is_published else "ซ่อน"}บทเรียน "{lesson.title}" แล้ว')
        elif action == 'delete_lesson':
            lesson = get_object_or_404(LessonContent, pk=_safe_int(request.POST.get('lesson_id'), 0), academic_year=cur_yr)
            l_title = lesson.title
            if lesson.attachment:
                lesson.attachment.delete(save=False)
            if lesson.document_pdf:
                lesson.document_pdf.delete(save=False)
            lesson.delete()
            renumber_lessons_units(cur_yr, semester=cur_sem)
            messages.info(request, f'ลบบทเรียน "{l_title}" เรียบร้อยแล้ว')
        elif action == 'generate_ai_quiz':
            title = (request.POST.get('title') or '').strip()
            topic = (request.POST.get('topic_prompt') or title).strip()
            q_count = _safe_int(request.POST.get('question_count'), 5, min_val=1, max_val=20)
            pts = _safe_float(request.POST.get('points_per_question'), 1.0, min_val=0.5)
            raw_lid = (request.POST.get('lesson_id') or '').strip()
            linked_lesson = (
                LessonContent.objects.filter(pk=int(raw_lid), academic_year=cur_yr, semester=cur_sem).first()
                if raw_lid.isdigit()
                else LessonContent.objects.filter(academic_year=cur_yr, semester=cur_sem).order_by('unit_number', 'id').first()
            )
            q_items, engine_name = generate_ai_quiz_questions(topic, count=q_count)
            quiz = AIQuiz.objects.create(
                lesson=linked_lesson,
                academic_year=cur_yr,
                semester=cur_sem,
                title=title or f'แบบทดสอบ: {topic}',
                topic_prompt=topic,
                ai_engine_used=engine_name,
                points_per_question=pts,
                sync_to_total_score=True,
                is_active=True,
                created_by=request.user,
            )
            for idx, item in enumerate(q_items, start=1):
                AIQuizQuestion.objects.create(
                    quiz=quiz,
                    order_no=idx,
                    question_text=item['q'],
                    choice_a=item['a'],
                    choice_b=item['b'],
                    choice_c=item['c'],
                    choice_d=item['d'],
                    correct_choice=item['ans'],
                    explanation=item.get('exp', ''),
                )
            messages.success(request, f'AI ({engine_name}) สร้างข้อสอบ "{quiz.title}" จำนวน {len(q_items)} ข้อสำเร็จ!')
            if raw_lid.isdigit() and request.POST.get('stay_editor') == '1':
                return _lesson_redir(edit_id=raw_lid, edit_quiz_id=quiz.id)
        elif action == 'create_manual_quiz':
            raw_lid = (request.POST.get('lesson_id') or '').strip()
            linked_lesson = LessonContent.objects.filter(pk=int(raw_lid), academic_year=cur_yr, semester=cur_sem).first() if raw_lid.isdigit() else None
            q_title = (request.POST.get('title') or '').strip() or (f'แบบทดสอบ: {linked_lesson.title}' if linked_lesson else 'แบบทดสอบใหม่')
            pts = _safe_float(request.POST.get('points_per_question'), 1.0, min_val=0.0)
            quiz = AIQuiz.objects.create(
                lesson=linked_lesson,
                academic_year=cur_yr,
                semester=cur_sem,
                title=q_title[:200],
                topic_prompt='สร้างเองโดยผู้สอน',
                ai_engine_used='Manual Editor',
                points_per_question=pts,
                sync_to_total_score=True,
                is_active=True,
                created_by=request.user,
            )
            AIQuizQuestion.objects.create(
                quiz=quiz,
                order_no=1,
                question_text='คำถามข้อที่ 1',
                choice_a='ตัวเลือก ก',
                choice_b='ตัวเลือก ข',
                choice_c='ตัวเลือก ค',
                choice_d='ตัวเลือก ง',
                correct_choice='A',
                explanation='',
            )
            messages.success(request, f'สร้างแบบทดสอบ "{quiz.title}" เรียบร้อยแล้ว')
            return _lesson_redir(edit_id=linked_lesson.id if linked_lesson else None, edit_quiz_id=quiz.id)
        elif action == 'save_quiz_questions':
            quiz = get_object_or_404(AIQuiz, pk=_safe_int(request.POST.get('quiz_id'), 0), academic_year=cur_yr)
            new_q_title = (request.POST.get('title') or '').strip()
            if new_q_title:
                quiz.title = new_q_title[:200]
            quiz.points_per_question = _safe_float(request.POST.get('points_per_question'), quiz.points_per_question, min_val=0.0)
            quiz.time_limit_minutes = _safe_int(request.POST.get('time_limit_minutes'), quiz.time_limit_minutes or 15, min_val=1, max_val=180)
            quiz.is_active = (request.POST.get('is_active') == '1')
            quiz.save()

            existing_qs = {q.id: q for q in quiz.questions.all()}
            kept_ids = []
            slots = request.POST.getlist('q_slot')
            for idx, slot in enumerate(slots, start=1):
                q_text = (request.POST.get(f'q_text_{slot}') or '').strip()
                if not q_text:
                    continue
                raw_qid = (request.POST.get(f'q_id_{slot}') or '').strip()
                q_obj = existing_qs.get(int(raw_qid)) if raw_qid.isdigit() else None
                if not q_obj:
                    q_obj = AIQuizQuestion(quiz=quiz)
                q_obj.order_no = idx
                q_obj.question_text = q_text
                q_obj.choice_a = (request.POST.get(f'q_a_{slot}') or 'ก').strip()[:300]
                q_obj.choice_b = (request.POST.get(f'q_b_{slot}') or 'ข').strip()[:300]
                q_obj.choice_c = (request.POST.get(f'q_c_{slot}') or 'ค').strip()[:300]
                q_obj.choice_d = (request.POST.get(f'q_d_{slot}') or 'ง').strip()[:300]
                ans_c = (request.POST.get(f'q_ans_{slot}') or 'A').strip().upper()
                q_obj.correct_choice = ans_c if ans_c in ('A', 'B', 'C', 'D') else 'A'
                q_obj.explanation = (request.POST.get(f'q_exp_{slot}') or '').strip()
                q_obj.save()
                kept_ids.append(q_obj.id)
            quiz.questions.exclude(id__in=kept_ids).delete()
            messages.success(request, f'บันทึกแบบทดสอบ "{quiz.title}" ({len(kept_ids)} ข้อ) เรียบร้อยแล้ว')
            return _lesson_redir(edit_id=quiz.lesson_id, edit_quiz_id=quiz.id)
        elif action == 'update_quiz':
            quiz = get_object_or_404(AIQuiz, pk=_safe_int(request.POST.get('quiz_id'), 0), academic_year=cur_yr)
            new_q_title = (request.POST.get('title') or '').strip()
            if new_q_title:
                quiz.title = new_q_title[:200]
            raw_lid = (request.POST.get('lesson_id') or '').strip()
            quiz.lesson = LessonContent.objects.filter(pk=int(raw_lid), academic_year=cur_yr, semester=cur_sem).first() if raw_lid.isdigit() else None
            quiz.points_per_question = _safe_float(request.POST.get('points_per_question'), quiz.points_per_question, min_val=0.0)
            quiz.is_active = (request.POST.get('is_active') == '1')
            quiz.save()
            messages.success(request, f'แก้ไขแบบทดสอบ "{quiz.title}" เรียบร้อยแล้ว')
        elif action == 'toggle_quiz_active':
            quiz = get_object_or_404(AIQuiz, pk=_safe_int(request.POST.get('quiz_id'), 0), academic_year=cur_yr)
            quiz.is_active = not quiz.is_active
            quiz.save(update_fields=['is_active'])
            messages.info(request, f'{"เปิดใช้งาน" if quiz.is_active else "ปิดใช้งาน"}แบบทดสอบ "{quiz.title}" แล้ว')
        elif action == 'delete_quiz':
            quiz = get_object_or_404(AIQuiz, pk=_safe_int(request.POST.get('quiz_id'), 0), academic_year=cur_yr)
            q_title = quiz.title
            lid = quiz.lesson_id
            quiz.delete()
            messages.info(request, f'ลบแบบทดสอบ "{q_title}" เรียบร้อยแล้ว')
            if request.POST.get('stay_editor') == '1' and lid:
                return _lesson_redir(edit_id=lid)
        return _lesson_redir(edit_id=request.POST.get('return_lesson_id') or None)

    lessons = list(LessonContent.objects.filter(academic_year=cur_yr, semester=cur_sem).prefetch_related('quizzes', 'quizzes__questions').order_by('unit_number', 'id'))
    quizzes = list(AIQuiz.objects.filter(academic_year=cur_yr, semester=cur_sem).select_related('lesson').prefetch_related('questions', 'attempts__student'))
    attempts = AIQuizAttempt.objects.filter(quiz__academic_year=cur_yr, quiz__semester=cur_sem).select_related('student', 'quiz').order_by('-created_at')[:30]

    edit_raw = (request.GET.get('edit') or '').strip()
    create_mode = (request.GET.get('create') == '1')
    editing_lesson = None
    if edit_raw.isdigit():
        editing_lesson = next((l for l in lessons if l.id == int(edit_raw)), None)
    if create_mode or editing_lesson:
        next_unit_no = (max((l.unit_number for l in lessons), default=0) + 1)
    else:
        next_unit_no = 1

    edit_quiz_raw = (request.GET.get('edit_quiz') or '').strip()
    editing_quiz = None
    if edit_quiz_raw.isdigit():
        editing_quiz = AIQuiz.objects.filter(pk=int(edit_quiz_raw), academic_year=cur_yr, semester=cur_sem).prefetch_related('questions').first()

    prev_years, copy_source_year = _get_previous_years_for_copy(cur_yr, request.GET.get('copy_year'))
    prev_year_lessons = []
    if copy_source_year:
        existing_lesson_titles = {l.title for l in lessons}
        prev_year_lessons = list(
            LessonContent.objects.filter(academic_year=copy_source_year, semester=cur_sem).order_by('unit_number', 'id')
        )
        for pl in prev_year_lessons:
            pl.already_copied = (pl.title in existing_lesson_titles)

    cur_edit_mod = editing_lesson.interactive_module if editing_lesson else ''
    if cur_sem == '1':
        sem_interactive_choices = [
            c for c in LessonContent.INTERACTIVE_MODULE_CHOICES
            if c[0] == '' or c[0].startswith('clang_') or (cur_edit_mod and c[0] == cur_edit_mod)
        ]
    else:
        sem_interactive_choices = [
            c for c in LessonContent.INTERACTIVE_MODULE_CHOICES
            if c[0] == '' or not c[0].startswith('clang_') or (cur_edit_mod and c[0] == cur_edit_mod)
        ]

    return render(request, 'teacher/lessons_quizzes.html', {
        'lessons': lessons,
        'quizzes': quizzes,
        'attempts': attempts,
        'create_mode': create_mode,
        'editing_lesson': editing_lesson,
        'editing_quiz': editing_quiz,
        'next_unit_no': next_unit_no,
        'interactive_choices': sem_interactive_choices,
        'pdf_display_choices': LessonContent.PDF_DISPLAY_CHOICES,
        'prev_years': prev_years,
        'copy_source_year': copy_source_year,
        'prev_year_lessons': prev_year_lessons,
    })


@teacher_required
def teacher_lesson_access_view(request):
    """ตรวจสอบการเข้าใช้งานบทเรียนของนักเรียน: เปิดบทเรียน / ทดลองชุดจำลองในแต่ละหน่วยหรือไม่"""
    cur_yr = get_current_academic_year()
    cur_sem = get_current_semester()
    lessons = list(LessonContent.objects.filter(academic_year=cur_yr, semester=cur_sem).order_by('unit_number', 'id'))
    classrooms = list(get_semester_classrooms(cur_sem, active_only=True))

    room_code = (request.GET.get('room') or '').strip()
    if not room_code and classrooms:
        room_code = classrooms[0].code
    status_filter = (request.GET.get('status') or 'all').strip()
    lesson_filter = _safe_int(request.GET.get('lesson'), 0)

    students_qs = get_active_students_qs(cur_yr)
    if room_code and room_code != 'all':
        students_qs = students_qs.filter(Q(classroom__code=room_code) | Q(classroom__isnull=True, room_code=room_code))
    students = list(students_qs.select_related('classroom').order_by('room_code', 'class_number', 'student_id'))

    logs = LessonAccessLog.objects.filter(student__in=students, lesson__in=lessons)
    log_map = {(lg.student_id, lg.lesson_id): lg for lg in logs}

    shown_lessons = [l for l in lessons if l.id == lesson_filter] if lesson_filter else lessons
    rows = []
    for st in students:
        cells = []
        viewed_cnt = 0
        lab_cnt = 0
        for l in shown_lessons:
            lg = log_map.get((st.id, l.id))
            viewed = bool(lg and lg.view_count)
            lab = bool(lg and lg.has_lab_activity)
            viewed_cnt += int(viewed)
            lab_cnt += int(lab)
            cells.append({'lesson': l, 'log': lg, 'viewed': viewed, 'lab': lab})
        row = {'student': st, 'cells': cells, 'viewed_cnt': viewed_cnt, 'lab_cnt': lab_cnt}
        if status_filter == 'not_viewed' and viewed_cnt == len(shown_lessons):
            continue
        if status_filter == 'not_lab' and lab_cnt >= sum(1 for l in shown_lessons if l.interactive_module):
            continue
        if status_filter == 'none' and (viewed_cnt or lab_cnt):
            continue
        rows.append(row)

    lesson_stats = []
    total_students = len(students) or 1
    for l in shown_lessons:
        v = sum(1 for st in students if (log_map.get((st.id, l.id)) and log_map[(st.id, l.id)].view_count))
        lb = sum(1 for st in students if (log_map.get((st.id, l.id)) and log_map[(st.id, l.id)].has_lab_activity))
        lesson_stats.append({
            'lesson': l,
            'viewed': v,
            'lab': lb,
            'viewed_pct': round(v * 100 / total_students),
            'lab_pct': round(lb * 100 / total_students),
        })

    # Misconception Analytics (from ActivityInteractiveState)
    ws_states = list(
        ActivityInteractiveState.objects.filter(
            student__in=students,
            activity__academic_year=cur_yr,
            activity__semester=cur_sem,
        ).select_related('student', 'activity')
    )
    act_agg = {}
    struggling_students = []
    for ws in ws_states:
        b = act_agg.setdefault(ws.activity_id, {
            'activity': ws.activity,
            'total_wrong': 0,
            'tried_count': 0,
            'struggling_count': 0,
        })
        b['total_wrong'] += int(ws.wrong_count or 0)
        if ws.attempt_count or ws.wrong_count or ws.is_passed:
            b['tried_count'] += 1
        if (ws.wrong_count or 0) >= 3:
            b['struggling_count'] += 1
            try:
                v_lbl = (json.loads(ws.challenge_json or '{}') or {}).get('variant_label', '')
            except Exception:
                v_lbl = ''
            struggling_students.append({
                'student': ws.student,
                'activity': ws.activity,
                'wrong_count': ws.wrong_count,
                'is_passed': ws.is_passed,
                'variant_label': v_lbl,
            })
    top_hard_activities = sorted(
        [b for b in act_agg.values() if b['total_wrong'] > 0],
        key=lambda x: x['total_wrong'],
        reverse=True,
    )[:3]
    for b in top_hard_activities:
        b['avg_wrong'] = round(b['total_wrong'] / b['tried_count'], 1) if b['tried_count'] else 0.0
    struggling_students.sort(key=lambda x: x['wrong_count'], reverse=True)
    struggling_students = struggling_students[:12]

    return render(request, 'teacher/lesson_access.html', {
        'lessons': lessons,
        'shown_lessons': shown_lessons,
        'classrooms': classrooms,
        'room_code': room_code,
        'status_filter': status_filter,
        'lesson_filter': lesson_filter,
        'rows': rows,
        'students_total': len(students),
        'lesson_stats': lesson_stats,
        'top_hard_activities': top_hard_activities,
        'struggling_students': struggling_students,
    })


@teacher_required
@require_POST
def api_lesson_autosave(request):
    """บันทึกบทเรียนอัตโนมัติ (สร้างใหม่หรือแก้ไขเดิม โดยไม่ใช้หน้าต่างลอย)"""
    cur_yr = get_current_academic_year()
    cur_sem = get_current_semester()
    valid_modules = {k for k, _ in LessonContent.INTERACTIVE_MODULE_CHOICES}
    raw_id = (request.POST.get('lesson_id') or '').strip()
    lesson = LessonContent.objects.filter(pk=int(raw_id), academic_year=cur_yr, semester=cur_sem).first() if raw_id.isdigit() else None

    title = (request.POST.get('title') or '').strip()
    summary = (request.POST.get('summary') or '').strip()
    content_html = (request.POST.get('content_html') or '').strip()
    imod = (request.POST.get('interactive_module') or '').strip()
    if imod not in valid_modules:
        imod = ''
    pdf_mode = (request.POST.get('pdf_display_mode') or LessonContent.PDF_EMBED).strip()
    if pdf_mode not in (LessonContent.PDF_EMBED, LessonContent.PDF_DOWNLOAD):
        pdf_mode = LessonContent.PDF_EMBED
    video_url = (request.POST.get('video_url') or '').strip()[:200]
    has_files = bool(request.FILES.get('document_pdf') or request.FILES.get('attachment'))

    if lesson is None and not title and not strip_tags(content_html).strip() and not summary and not imod and not has_files:
        return JsonResponse({'ok': True, 'skipped': True})

    if lesson is None:
        raw_unit = (request.POST.get('unit_number') or '').strip()
        if raw_unit.isdigit() and int(raw_unit) > 0:
            unit_no = int(raw_unit)
        else:
            max_u = LessonContent.objects.filter(academic_year=cur_yr, semester=cur_sem).aggregate(m=Max('unit_number'))['m'] or 0
            unit_no = max_u + 1
        lesson = LessonContent(
            academic_year=cur_yr,
            semester=cur_sem,
            unit_number=unit_no,
            created_by=request.user,
        )

    lesson.title = (title or lesson.title or 'บทเรียนใหม่ (ร่าง)')[:200]
    if 'unit_number' in request.POST and str(request.POST.get('unit_number') or '').strip().isdigit():
        lesson.unit_number = _safe_int(request.POST.get('unit_number'), lesson.unit_number, min_val=1)
    lesson.summary = summary
    lesson.content_html = content_html
    lesson.interactive_module = imod
    lesson.pdf_display_mode = pdf_mode
    lesson.video_url = video_url
    if 'is_published' in request.POST:
        lesson.is_published = (request.POST.get('is_published') == '1')
    if request.POST.get('clear_document_pdf') == '1' and lesson.document_pdf:
        lesson.document_pdf.delete(save=False)
        lesson.document_pdf = None
    if request.FILES.get('document_pdf') and not is_dangerous_upload_filename(request.FILES['document_pdf'].name)[0]:
        lesson.document_pdf = request.FILES['document_pdf']
    if request.POST.get('clear_attachment') == '1' and lesson.attachment:
        lesson.attachment.delete(save=False)
        lesson.attachment = None
    if request.FILES.get('attachment') and not is_dangerous_upload_filename(request.FILES['attachment'].name)[0]:
        lesson.attachment = request.FILES['attachment']
    lesson.save()

    return JsonResponse({
        'ok': True,
        'lesson_id': lesson.id,
        'unit_number': lesson.unit_number,
        'title': lesson.title,
        'saved_at': timezone.localtime().strftime('%H:%M:%S'),
        'document_pdf_url': lesson.document_pdf.url if lesson.document_pdf else '',
        'attachment_url': lesson.attachment.url if lesson.attachment else '',
    })


@teacher_required
@require_POST
def api_lesson_reorder(request):
    """เลื่อนลำดับบทเรียนขึ้น-ลง และปรับหน่วยที่ X อัตโนมัติ"""
    cur_yr = get_current_academic_year()
    payload = {}
    if request.body and (request.content_type or '').startswith('application/json'):
        try:
            payload = json.loads(request.body.decode('utf-8'))
        except Exception:
            payload = {}
    else:
        payload = request.POST
    lid = _safe_int(payload.get('lesson_id'), 0, min_val=0)
    direction = (payload.get('direction') or '').strip()
    lesson = get_object_or_404(LessonContent, pk=lid, academic_year=cur_yr)
    items = move_lesson_order(lesson, direction)
    return JsonResponse({'ok': True, 'items': items})


@teacher_required
@require_POST
def api_activity_reorder(request):
    """เลื่อนลำดับใบงานขึ้น-ลง และปรับหน่วยที่ X อัตโนมัติ"""
    cur_yr = get_current_academic_year()
    payload = {}
    if request.body and (request.content_type or '').startswith('application/json'):
        try:
            payload = json.loads(request.body.decode('utf-8'))
        except Exception:
            payload = {}
    else:
        payload = request.POST
    aid = _safe_int(payload.get('activity_id'), 0, min_val=0)
    direction = (payload.get('direction') or '').strip()
    act = get_object_or_404(LearningActivity, pk=aid, academic_year=cur_yr)
    items = move_activity_order(act, direction)
    return JsonResponse({'ok': True, 'items': items})


@teacher_required
def teacher_activities_view(request):
    """(ฝั่งครู) จัดการโครงสร้างใบงาน/กิจกรรม และโครงสร้างคะแนนแต่ละช่วง (รวมตรงไม่หาร vs เฉลี่ยสัดส่วน) โดยไม่ปนรายชื่อนักเรียน"""
    cur_yr = get_current_academic_year()
    cur_sem = get_current_semester()
    if not ScorePeriod.objects.filter(academic_year=cur_yr, semester=cur_sem).exists():
        get_active_score_period(cur_yr, semester=cur_sem)

    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'copy_activities_from_year':
            src_y = (request.POST.get('source_year') or '').strip()
            act_ids = [int(x) for x in request.POST.getlist('activity_ids') if str(x).isdigit()]
            target_pid_raw = (request.POST.get('target_period_id') or '').strip()
            target_pid = int(target_pid_raw) if target_pid_raw.isdigit() else None
            if not src_y or src_y == cur_yr:
                messages.warning(request, 'กรุณาเลือกปีการศึกษาต้นทางที่แตกต่างจากปีปัจจุบัน')
                return redirect('core:teacher_activities')
            if not act_ids:
                messages.warning(request, 'กรุณาเลือกกิจกรรม / ใบงานที่ต้องการคัดลอกอย่างน้อย 1 รายการ')
                return redirect('core:teacher_activities')
            if target_pid:
                tgt_p = ScorePeriod.objects.filter(pk=target_pid, academic_year=cur_yr, semester=cur_sem).first()
                if not tgt_p:
                    messages.error(request, 'ไม่พบช่วงคะแนนปลายทางที่เลือก')
                    return redirect('core:teacher_activities')
                if tgt_p.is_finalized:
                    messages.error(request, f'ช่วงคะแนน "{tgt_p.name}" สรุปและล็อกไว้แล้ว ไม่สามารถคัดลอกกิจกรรมลงในช่วงนี้ได้')
                    return redirect('core:teacher_activities')
            res = copy_lessons_and_activities_to_academic_year(
                src_y, cur_yr,
                lesson_ids=[],
                activity_ids=act_ids,
                target_period_id=target_pid,
                created_by=request.user,
            )
            messages.success(
                request,
                f'คัดลอกกิจกรรมจากปีการศึกษา {src_y} เรียบร้อยแล้ว ({res["activities_copied"]} รายการ, ข้ามซ้ำ {res["activities_skipped"]} รายการ)',
            )
            return redirect('core:teacher_activities')

        if action == 'seed_room01_samples':
            res = seed_sample_activities_room01(teacher_user=request.user, force_refresh_samples=True)
            messages.success(
                request,
                f'อัปเดตโจทย์และผลงานตัวอย่างห้อง ม.4/1 เรียบร้อยแล้ว '
                f'(กิจกรรมที่ 1 ตอบแล้ว 28/{res["total_r01"]} คน · กิจกรรมที่ 2 ภาพผลไม้ {res["total_r01"]}/{res["total_r01"]} คน)'
            )
            return redirect('core:teacher_activities')

        elif action == 'generate_video_worksheets':
            res = ensure_video_worksheets_from_lessons(
                academic_year=cur_yr, semester=cur_sem, created_by=request.user
            )
            created_cnt = len(res['created'])
            if created_cnt:
                messages.success(
                    request,
                    f'สร้างใบงานศึกษาจากวิดีโอครบทุกบทเรียนแล้ว {created_cnt} รายการ (ข้ามที่มีอยู่แล้ว {res["skipped"]} รายการ)',
                )
            else:
                messages.info(
                    request,
                    f'มีใบงานศึกษาจากวิดีโอครบทั้ง {res["total_lessons"]} บทเรียนอยู่แล้ว (ข้ามซ้ำ {res["skipped"]} รายการ)',
                )
            return redirect('core:teacher_activities')

        elif action == 'generate_ai_answer_keys_all':
            res = ensure_ai_answer_keys_for_all_activities(
                academic_year=cur_yr, semester=cur_sem
            )
            messages.success(
                request,
                f'สร้างเฉลย AI ครบทุกบทเรียนแล้ว ({res["activities_processed"]} ใบงาน · '
                f'เพิ่มใหม่ {res["items_created"]} ข้อ · อัปเดต {res["items_updated"]} ข้อ)',
            )
            return redirect('core:teacher_activities')

        elif action == 'create_period':
            max_ord = ScorePeriod.objects.filter(academic_year=cur_yr, semester=cur_sem).aggregate(m=Max('order_no'))['m'] or 0
            calc_mode = (request.POST.get('score_calc_mode') or ScorePeriod.CALC_DIRECT).strip()
            if calc_mode not in (ScorePeriod.CALC_DIRECT, ScorePeriod.CALC_PROPORTIONAL):
                calc_mode = ScorePeriod.CALC_DIRECT
            new_p = ScorePeriod.objects.create(
                name=(request.POST.get('name') or f'ช่วงคะแนนที่ {max_ord + 1}').strip(),
                academic_year=cur_yr,
                semester=cur_sem,
                order_no=_safe_int(request.POST.get('order_no'), max_ord + 1, min_val=1),
                max_score=_safe_float(request.POST.get('max_score'), 20.0, min_val=1.0),
                score_calc_mode=calc_mode,
                note=(request.POST.get('note') or '').strip(),
                is_finalized=False,
            )
            messages.success(request, f'สร้างช่วงคะแนน "{new_p.name}" (คะแนนเต็ม {new_p.max_score:g}) เรียบร้อยแล้ว')
            return redirect('core:teacher_activities')

        elif action == 'update_period_config':
            period = get_object_or_404(ScorePeriod, pk=request.POST.get('target_period_id'))
            if period.is_finalized:
                messages.error(request, f'ช่วงคะแนน "{period.name}" สรุปคะแนนและล็อกไว้แล้ว ไม่สามารถแก้ไขโครงสร้างได้')
                return redirect('core:teacher_activities')
            calc_mode = (request.POST.get('score_calc_mode') or period.score_calc_mode or ScorePeriod.CALC_DIRECT).strip()
            if calc_mode not in (ScorePeriod.CALC_DIRECT, ScorePeriod.CALC_PROPORTIONAL):
                calc_mode = ScorePeriod.CALC_DIRECT
            period.name = (request.POST.get('name') or period.name).strip()
            period.order_no = _safe_int(request.POST.get('order_no'), period.order_no, min_val=1)
            period.max_score = _safe_float(request.POST.get('max_score'), period.max_score, min_val=1.0)
            period.score_calc_mode = calc_mode
            if 'note' in request.POST:
                period.note = (request.POST.get('note') or '').strip()
            period.save()
            recalculate_period_students_scores(period)
            mode_lbl = 'รวมแบบไม่เฉลี่ยสัดส่วน (บวกตรง)' if calc_mode == ScorePeriod.CALC_DIRECT else 'รวมแบบเฉลี่ยสัดส่วน'
            messages.success(request, f'อัปเดตโครงสร้าง "{period.name}" (เต็ม {period.max_score:g} คะแนน · {mode_lbl}) เรียบร้อยแล้ว')
            return redirect('core:teacher_activities')

        elif action == 'create_activity':
            p_id = request.POST.get('score_period_id')
            period = (
                ScorePeriod.objects.filter(pk=p_id, academic_year=cur_yr, semester=cur_sem).first()
                if p_id else get_active_score_period(cur_yr, semester=cur_sem)
            )
            if period and period.is_finalized:
                messages.error(request, f'ช่วงคะแนน "{period.name}" สรุปคะแนนแล้ว ไม่สามารถสร้างกิจกรรมลงในช่วงนี้ได้')
                return redirect('core:teacher_activities')
            raw_ms = (request.POST.get('max_score') or '').strip()
            ms_val = _safe_float(raw_ms, get_default_activity_max_score(), min_val=1.0) if raw_ms else get_default_activity_max_score()
            act_yr = getattr(period, 'academic_year', '') or cur_yr
            next_ord = (
                LearningActivity.objects.filter(academic_year=act_yr, score_period=period).aggregate(m=Max('order_no'))['m'] or 0
            ) + 1
            new_act = LearningActivity.objects.create(
                title=(request.POST.get('title') or '').strip(),
                order_no=next_ord,
                description=(request.POST.get('description') or '').strip(),
                activity_type=request.POST.get('activity_type', LearningActivity.TYPE_GENERAL),
                academic_year=getattr(period, 'academic_year', '') or cur_yr,
                semester=getattr(period, 'semester', '') or cur_sem,
                score_period=period,
                max_score=ms_val,
                is_active=True,
                is_group_activity=(request.POST.get('is_group_activity') == '1'),
                max_group_size=_safe_int(request.POST.get('max_group_size'), 4, min_val=2, max_val=30),
                group_selection_open=(request.POST.get('group_selection_open', '1') == '1'),
                created_by=request.user,
            )
            remember_activity_max_score(new_act.max_score)
            ensure_activity_default_grading_tiers(new_act)
            if period:
                recalculate_period_students_scores(period)
            messages.success(request, f'สร้างกิจกรรม "{new_act.title}" ใน {period.name if period else "-"} เรียบร้อยแล้ว')
            return redirect('core:teacher_activities')

        elif action == 'toggle_group_selection':
            act = get_object_or_404(LearningActivity, pk=request.POST.get('target_activity_id'))
            act.group_selection_open = not act.group_selection_open
            act.save(update_fields=['group_selection_open'])
            state_lbl = 'เปิดระบบจับกลุ่ม' if act.group_selection_open else 'ปิดระบบจับกลุ่ม (ล็อกสมาชิกกลุ่ม)'
            messages.success(request, f'{state_lbl} สำหรับ "{act.title}" แล้ว')
            return redirect('core:teacher_activities')

        elif action == 'edit_activity':
            act = get_object_or_404(LearningActivity, pk=request.POST.get('target_activity_id'))
            old_period = act.score_period
            p_id = request.POST.get('score_period_id')
            new_period = (
                ScorePeriod.objects.filter(pk=p_id, academic_year=act.academic_year, semester=act.semester).first()
                if p_id else old_period
            )
            if (old_period and old_period.is_finalized) or (new_period and new_period.is_finalized):
                messages.error(request, 'ไม่สามารถแก้ไขหรือย้ายกิจกรรมที่อยู่ในช่วงคะแนนที่สรุปและล็อกแล้วได้')
                return redirect('core:teacher_activities')
            act.title = (request.POST.get('title') or act.title).strip()
            act.description = (request.POST.get('description') or '').strip()
            atype = (request.POST.get('activity_type') or act.activity_type).strip()
            if atype in (LearningActivity.TYPE_QA, LearningActivity.TYPE_IMAGE, LearningActivity.TYPE_GENERAL):
                act.activity_type = atype
            act.max_score = _safe_float(request.POST.get('max_score'), act.max_score or 10.0, min_val=1.0)
            act.score_period = new_period
            act.is_active = (request.POST.get('is_active', '1') == '1')
            act.save()
            if new_period != old_period:
                sync_activities_score_period([act], new_period)
            if old_period:
                recalculate_period_students_scores(old_period)
            if new_period and new_period != old_period:
                recalculate_period_students_scores(new_period)
            messages.success(request, f'แก้ไขกิจกรรม "{act.title}" เรียบร้อยแล้ว')
            return redirect('core:teacher_activities')

        elif action == 'update_activity_period':
            act = get_object_or_404(LearningActivity, pk=request.POST.get('target_activity_id'))
            old_period = act.score_period
            new_p = get_object_or_404(ScorePeriod, pk=request.POST.get('score_period_id'))
            if (old_period and old_period.is_finalized) or new_p.is_finalized:
                messages.error(request, 'ไม่สามารถย้ายกิจกรรมที่อยู่ในช่วงคะแนนที่สรุปและล็อกแล้วได้')
                return redirect('core:teacher_activities')
            act.score_period = new_p
            if request.POST.get('title'):
                act.title = request.POST.get('title').strip()
            if request.POST.get('max_score'):
                act.max_score = _safe_float(request.POST.get('max_score'), act.max_score or 10.0, min_val=1.0)
            act.save()
            if new_p != old_period:
                sync_activities_score_period([act], new_p)
            if old_period:
                recalculate_period_students_scores(old_period)
            recalculate_period_students_scores(new_p)
            messages.success(request, f'ปรับช่วงคะแนนของ "{act.title}" เป็น "{new_p.name}" เรียบร้อยแล้ว')
            return redirect('core:teacher_activities')

        elif action == 'toggle_activity_active':
            act = get_object_or_404(LearningActivity, pk=request.POST.get('target_activity_id'))
            act.is_active = not act.is_active
            act.save(update_fields=['is_active'])
            return redirect('core:teacher_activities')

        elif action == 'move_activity':
            act = get_object_or_404(LearningActivity, pk=request.POST.get('target_activity_id'))
            move_activity_order(act, request.POST.get('direction'))
            messages.success(request, f'ปรับลำดับใบงาน "{act.title}" เรียบร้อยแล้ว')
            return redirect('core:teacher_activities')

        elif action == 'delete_activity':
            act = get_object_or_404(LearningActivity, pk=request.POST.get('target_activity_id'))
            old_period = act.score_period
            act_yr = act.academic_year or cur_yr
            if old_period and old_period.is_finalized:
                messages.error(request, 'ไม่สามารถลบกิจกรรมที่อยู่ในช่วงคะแนนที่สรุปและล็อกแล้วได้')
                return redirect('core:teacher_activities')
            t_name = act.title
            affected_sids = set(
                ScoreLog.objects.filter(Q(activity=act) | Q(activity_submission__activity=act))
                .values_list('student_id', flat=True)
            )
            affected_sids.update(
                ActivitySubmission.objects.filter(activity=act, score_awarded__isnull=False)
                .values_list('student_id', flat=True)
            )
            act.delete()
            renumber_activities_order(act_yr, old_period.id if old_period else None)
            for st in User.objects.filter(pk__in=affected_sids):
                st.recalculate_total_score()
            if old_period:
                recalculate_period_students_scores(old_period)
            messages.info(request, f'ลบกิจกรรม "{t_name}" เรียบร้อยแล้ว')
            return redirect('core:teacher_activities')

    periods_all = list(ScorePeriod.objects.filter(academic_year=cur_yr, semester=cur_sem).order_by('order_no', 'id'))
    period_structures = [compute_period_structure(p) for p in periods_all]
    valid_act_period_ids = {p.id for p in periods_all}
    act_prefs = get_user_ui_preferences(request.user)
    act_period_pref_key = f'activities_period_id_s{cur_sem}'
    if 'period_id' in request.GET:
        raw_act_pid = (request.GET.get('period_id') or 'all').strip()
        if raw_act_pid.isdigit() and int(raw_act_pid) in valid_act_period_ids:
            selected_period_filter = str(int(raw_act_pid))
        else:
            selected_period_filter = 'all'
        save_user_ui_preferences(request.user, {act_period_pref_key: selected_period_filter})
    else:
        saved_act_pid = str(act_prefs.get(act_period_pref_key) or 'all').strip()
        if saved_act_pid.isdigit() and int(saved_act_pid) in valid_act_period_ids:
            selected_period_filter = str(int(saved_act_pid))
        else:
            selected_period_filter = 'all'
    visible_period_structures = (
        period_structures
        if selected_period_filter == 'all'
        else [ps for ps in period_structures if str(ps['period'].id) == selected_period_filter]
    )
    unassigned_activities = list(
        LearningActivity.objects.filter(academic_year=cur_yr, semester=cur_sem, score_period__isnull=True)
        .annotate(submission_count=Count('submissions'))
        .order_by('order_no', 'id')
    )
    total_course_max_score = round(sum(ps['target_max_score'] for ps in period_structures), 2)
    total_activities_count = LearningActivity.objects.filter(academic_year=cur_yr, semester=cur_sem).count()

    prev_years, copy_source_year = _get_previous_years_for_copy(cur_yr, request.GET.get('copy_year'))
    prev_year_activities = []
    if copy_source_year:
        existing_act_titles = set(
            LearningActivity.objects.filter(academic_year=cur_yr, semester=cur_sem).values_list('title', flat=True)
        )
        prev_year_activities = list(
            LearningActivity.objects.filter(academic_year=copy_source_year, semester=cur_sem)
            .select_related('score_period')
            .order_by('score_period__order_no', 'order_no', 'id')
        )
        for pa in prev_year_activities:
            pa.already_copied = (pa.title in existing_act_titles)

    return render(request, 'teacher/activities.html', {
        'period_structures': period_structures,
        'visible_period_structures': visible_period_structures,
        'selected_period_filter': selected_period_filter,
        'unassigned_activities': unassigned_activities,
        'total_course_max_score': total_course_max_score,
        'total_activities_count': total_activities_count,
        'all_periods': periods_all,
        'open_periods': ScorePeriod.objects.filter(academic_year=cur_yr, semester=cur_sem, is_finalized=False).order_by('order_no', 'id'),
        'activity_types': LearningActivity.TYPE_CHOICES,
        'calc_mode_choices': ScorePeriod.CALC_MODE_CHOICES,
        'active_period': get_active_score_period(cur_yr, semester=cur_sem),
        'default_activity_max_score': get_default_activity_max_score(),
        'prev_years': prev_years,
        'copy_source_year': copy_source_year,
        'prev_year_activities': prev_year_activities,
    })


@teacher_required
@require_POST
def api_activity_upload_media(request):
    """อัปโหลดรูปภาพหรือ PDF จากตัวแก้ไขแบบ Word เพื่อแทรกลงในใบงานหรือเฉลย"""
    up_file = request.FILES.get('file')
    kind = (request.POST.get('kind') or 'image').strip().lower()
    if not up_file:
        return JsonResponse({'ok': False, 'error': 'กรุณาเลือกไฟล์ที่ต้องการอัปโหลด'}, status=400)

    ext = Path(up_file.name).suffix.lower() if hasattr(up_file, 'name') else ''
    if kind == 'pdf':
        if ext != '.pdf':
            return JsonResponse({'ok': False, 'error': 'รองรับเฉพาะไฟล์ .pdf เท่านั้น'}, status=400)
        folder = 'activities/pdfs'
    else:
        if ext not in ('.png', '.jpg', '.jpeg', '.gif', '.webp', '.bmp'):
            return JsonResponse({'ok': False, 'error': 'รองรับเฉพาะไฟล์รูปภาพ (.png, .jpg, .webp, .gif, .bmp)'}, status=400)
        folder = 'activities/editor'

    rel_path = default_storage.save(f'{folder}/{uuid.uuid4().hex[:12]}{ext}', up_file)
    return JsonResponse({
        'ok': True,
        'url': default_storage.url(rel_path),
        'name': up_file.name,
        'kind': kind,
    })


@teacher_required
@require_POST
def api_activity_toggle_answer_item(request, activity_id):
    """เปิด/ปิด เฉลยใบงานทีละข้อ หรือทั้งหมด จากหน้า นำเสนอใบงาน"""
    act = get_object_or_404(LearningActivity, pk=activity_id)
    mode = (request.POST.get('mode') or 'single').strip().lower()
    now = timezone.now()
    if mode == 'reveal_all':
        act.answer_key_items.update(is_revealed=True, revealed_at=now)
    elif mode == 'hide_all':
        act.answer_key_items.update(is_revealed=False)
    else:
        item = get_object_or_404(ActivityAnswerKeyItem, pk=request.POST.get('item_id'), activity=act)
        item.is_revealed = not item.is_revealed
        item.revealed_at = now if item.is_revealed else None
        item.save(update_fields=['is_revealed', 'revealed_at'])

    items = [
        {
            'id': it.id,
            'order_no': it.order_no,
            'title': it.title,
            'is_revealed': it.is_revealed,
            'content_html': it.content_html,
            'pdf_url': it.pdf_file.url if it.pdf_file else '',
            'pdf_display_mode': it.pdf_display_mode,
        }
        for it in act.answer_key_items.all()
    ]
    return JsonResponse({
        'ok': True,
        'revealed_count': sum(1 for it in items if it['is_revealed']),
        'total_count': len(items),
        'items': items,
    })


@teacher_required
@require_POST
def api_activity_ai_generate_answer(request, activity_id):
    """AJAX: ให้ AI สร้างเฉลยคำตอบรายข้อ (ครูนำไปแก้ไขต่อได้ก่อนบันทึก)"""
    act = get_object_or_404(LearningActivity, pk=activity_id)
    order_no = _safe_int(request.POST.get('order_no'), 1, min_val=1)
    q_text = (request.POST.get('question_text') or '').strip()
    gen = generate_ai_answer_for_question(act, question_text=q_text, order_no=order_no)
    if request.POST.get('save_item') == '1':
        ak, _ = ActivityAnswerKeyItem.objects.update_or_create(
            activity=act,
            order_no=order_no,
            defaults={'title': gen['title'], 'content_html': gen['content_html']},
        )
        gen['item_id'] = ak.id
    return JsonResponse(gen)


def _parse_datetime_local(raw_val):
    s = (raw_val or '').strip()
    if not s:
        return None
    for fmt in ('%Y-%m-%dT%H:%M', '%Y-%m-%d %H:%M', '%Y-%m-%dT%H:%M:%S'):
        try:
            dt_obj = datetime.strptime(s, fmt)
            if timezone.is_naive(dt_obj):
                return timezone.make_aware(dt_obj, timezone.get_current_timezone())
            return dt_obj
        except ValueError:
            continue
    return None


@login_required
@require_POST
def api_activity_ai_check(request, activity_id):
    """ให้ AI ตรวจประเมินคำตอบเบื้องต้นระหว่างนักเรียนกำลังจะส่ง และเตือนเมื่อคล้ายคำตอบของเพื่อน"""
    act = get_object_or_404(LearningActivity, pk=activity_id)
    work_title = (request.POST.get('work_title') or '').strip()
    work_text = (request.POST.get('work_text') or '').strip()
    has_file = (
        request.POST.get('has_file') == '1'
        or bool(request.FILES.get('work_file'))
        or ActivitySubmission.objects.filter(activity=act, student=request.user).exclude(work_file='').exists()
    )
    qa_questions = act.get_qa_questions_list()
    if qa_questions and (any(f'qa_answer_{q["no"]}' in request.POST for q in qa_questions) or not work_text):
        qa_map = {q['no']: (request.POST.get(f'qa_answer_{q["no"]}') or '').strip() for q in qa_questions}
        res = evaluate_qa_itemized_answers(act, request.user, qa_map, has_file=has_file)
        return JsonResponse(res)
    res = evaluate_student_submission_with_ai(
        act, request.user, work_title=work_title, work_text=work_text, has_file=has_file
    )
    return JsonResponse(res)


@teacher_required
@require_POST
def api_activity_verify_gdrive(request):
    """AJAX: ตรวจสอบว่า Google Drive Folder ที่ระบุสามารถเข้าถึงและใช้งานได้จริงก่อนอนุมัติ"""
    folder_url = (request.POST.get('gdrive_folder_url') or '').strip()
    res = verify_gdrive_folder_access(folder_url)
    return JsonResponse(res)


@teacher_required
def teacher_activity_editor_view(request, activity_id=None):
    """ตัวจัดการใบงานแบบเต็มหน้า 3 แท็บ: 1) สร้าง/ตบแต่งใบงาน & PDF 2) เฉลยใบงานรายข้อ 3) กำหนดคะแนนแต่ละครั้งที่ตรวจ"""
    activity = get_object_or_404(LearningActivity, pk=activity_id) if activity_id else None
    active_tab = (request.GET.get('tab') or request.POST.get('active_tab') or 'worksheet').strip()
    if active_tab not in ('worksheet', 'answer', 'scoring'):
        active_tab = 'worksheet'

    if request.method == 'POST':
        if request.POST.get('action') == 'copy_single_activity_from_year' and not activity:
            cur_yr = get_current_academic_year()
            cur_sem = get_current_semester()
            src_y = (request.POST.get('source_year') or '').strip()
            src_act_raw = (request.POST.get('source_activity_id') or '').strip()
            target_pid_raw = (request.POST.get('target_period_id') or '').strip()
            target_pid = int(target_pid_raw) if target_pid_raw.isdigit() else None
            if not src_y or src_y == cur_yr or not src_act_raw.isdigit():
                messages.warning(request, 'กรุณาเลือกปีการศึกษาและกิจกรรมต้นทางให้ถูกต้อง')
                return redirect('core:teacher_activity_create')
            if target_pid:
                tgt_p = ScorePeriod.objects.filter(pk=target_pid, academic_year=cur_yr, semester=cur_sem).first()
                if not tgt_p or tgt_p.is_finalized:
                    messages.error(request, 'ช่วงคะแนนปลายทางไม่ถูกต้องหรือถูกล็อกแล้ว')
                    return redirect('core:teacher_activity_create')
            res = copy_lessons_and_activities_to_academic_year(
                src_y, cur_yr,
                lesson_ids=[],
                activity_ids=[int(src_act_raw)],
                target_period_id=target_pid,
                allow_duplicate=True,
                created_by=request.user,
            )
            if res['created_activity_ids']:
                messages.success(request, f'คัดลอกใบงานจากปีการศึกษา {src_y} เรียบร้อยแล้ว สามารถปรับแก้ต่อได้ทันที')
                return redirect('core:teacher_activity_edit', activity_id=res['created_activity_ids'][0])
            messages.warning(request, 'ไม่พบกิจกรรมต้นทางที่เลือก')
            return redirect('core:teacher_activity_create')

        cur_yr_edit = activity.academic_year if activity else get_current_academic_year()
        cur_sem_edit = activity.semester if activity else get_current_semester()
        old_period = activity.score_period if activity else None
        p_id = request.POST.get('score_period_id')
        new_period = (
            ScorePeriod.objects.filter(pk=p_id, academic_year=cur_yr_edit, semester=cur_sem_edit).first()
            if p_id else (old_period or get_active_score_period(cur_yr_edit, semester=cur_sem_edit))
        )
        if (old_period and old_period.is_finalized) or (new_period and new_period.is_finalized):
            messages.error(request, 'ช่วงคะแนนที่เกี่ยวข้องถูกสรุปและล็อกไว้แล้ว ไม่สามารถบันทึกการเปลี่ยนแปลงได้')
            if activity:
                return redirect(f'/teacher/activities/{activity.id}/edit/?tab={active_tab}')
            return redirect('core:teacher_activity_create')

        title = (request.POST.get('title') or '').strip()
        if not title:
            messages.error(request, 'กรุณาระบุชื่อใบงาน / กิจกรรม')
            return redirect(request.path)

        content_html = (request.POST.get('content_html') or '').strip()
        desc = (request.POST.get('description') or '').strip()
        if not desc and content_html:
            desc = re.sub(r'\s+', ' ', strip_tags(content_html)).strip()[:250]

        atype = (request.POST.get('activity_type') or LearningActivity.TYPE_GENERAL).strip()
        if atype not in (
            LearningActivity.TYPE_QA,
            LearningActivity.TYPE_IMAGE,
            LearningActivity.TYPE_OTHER_FILE,
            LearningActivity.TYPE_GENERAL,
        ):
            atype = LearningActivity.TYPE_GENERAL

        valid_ws_types = {k for k, _ in LearningActivity.INTERACTIVE_WORKSHEET_CHOICES}
        ws_type = (request.POST.get('interactive_worksheet') or '').strip()
        if ws_type not in valid_ws_types:
            ws_type = activity.interactive_worksheet if activity else ''

        academic_year = (
            request.POST.get('academic_year')
            or (activity.academic_year if activity else '')
            or get_current_academic_year()
        ).strip()[:20]
        allowed_file_extensions = (request.POST.get('allowed_file_extensions') or '').strip()[:255]
        storage_dest = (request.POST.get('storage_destination') or LearningActivity.STORAGE_LOCAL).strip()
        if storage_dest not in (LearningActivity.STORAGE_LOCAL, LearningActivity.STORAGE_GDRIVE):
            storage_dest = LearningActivity.STORAGE_LOCAL
        gdrive_url_raw = (request.POST.get('gdrive_folder_url') or '').strip()[:500]

        pdf_mode = (request.POST.get('pdf_display_mode') or LearningActivity.PDF_EMBED).strip()
        if pdf_mode not in (LearningActivity.PDF_EMBED, LearningActivity.PDF_DOWNLOAD):
            pdf_mode = LearningActivity.PDF_EMBED

        raw_max_sc = (request.POST.get('max_score') or '').strip()
        max_score_val = _safe_float(raw_max_sc, get_default_activity_max_score(), min_val=1.0) if raw_max_sc else get_default_activity_max_score()
        due_dt = _parse_datetime_local(request.POST.get('due_date'))
        is_active = (request.POST.get('is_active') == '1')
        is_group_act = (request.POST.get('is_group_activity') == '1')
        grp_count_raw = (request.POST.get('group_count') or '').strip()
        grp_count = max(2, min(30, int(grp_count_raw))) if (is_group_act and grp_count_raw.isdigit()) else (10 if is_group_act else 0)
        max_grp_size = _safe_int(request.POST.get('max_group_size'), 4, min_val=2, max_val=30)
        grp_sel_open = (request.POST.get('group_selection_open') == '1')

        target_rooms_json_val = activity.target_rooms_json if activity else '[]'
        if request.POST.get('target_rooms_present') == '1':
            if request.POST.get('target_all_rooms') == '1':
                target_rooms_json_val = '[]'
            else:
                all_valid_codes = set(Classroom.objects.values_list('code', flat=True))
                chosen_codes = []
                for rc in request.POST.getlist('target_room_codes'):
                    rc_clean = rc.strip().zfill(2) if rc.strip().isdigit() else rc.strip()
                    if rc_clean and (not all_valid_codes or rc_clean in all_valid_codes):
                        chosen_codes.append(rc_clean)
                chosen_set = sorted(set(chosen_codes))
                if not chosen_set or (all_valid_codes and set(chosen_set) >= all_valid_codes):
                    target_rooms_json_val = '[]'
                else:
                    target_rooms_json_val = json.dumps(chosen_set)

        if not activity:
            target_yr = academic_year or get_current_academic_year()
            target_sem = getattr(new_period, 'semester', '') or get_current_semester()
            next_ord = (
                LearningActivity.objects.filter(academic_year=target_yr, semester=target_sem, score_period=new_period).aggregate(m=Max('order_no'))['m'] or 0
            ) + 1
            activity = LearningActivity(created_by=request.user, order_no=next_ord, semester=target_sem)

        activity.title = title[:200]
        activity.description = desc
        activity.content_html = fix_youtube_iframes_html(content_html)
        if request.POST.get('qa_questions_form_present') == '1':
            q_texts = request.POST.getlist('qa_q_text')
            q_models = request.POST.getlist('qa_q_model')
            q_points = request.POST.getlist('qa_q_points')
            built_qs = []
            for idx_q, qt in enumerate(q_texts):
                qt_s = (qt or '').strip()
                if not qt_s:
                    continue
                qm_s = (q_models[idx_q] if idx_q < len(q_models) else '').strip()
                qp_raw = (q_points[idx_q] if idx_q < len(q_points) else '').strip()
                try:
                    qp_val = max(0.0, float(qp_raw)) if qp_raw else 0.0
                except ValueError:
                    qp_val = 0.0
                built_qs.append({
                    'no': len(built_qs) + 1,
                    'question': qt_s,
                    'model_answer': qm_s,
                    'max_points': qp_val,
                })
            activity.qa_questions_json = json.dumps(built_qs, ensure_ascii=False)
        activity.activity_type = atype
        activity.interactive_worksheet = ws_type
        if 'lesson_id' in request.POST:
            raw_lesson_id = (request.POST.get('lesson_id') or '').strip()
            if raw_lesson_id.isdigit():
                activity.lesson = LessonContent.objects.filter(pk=int(raw_lesson_id)).first()
            else:
                activity.lesson = None
        if 'require_prev_activity_present' in request.POST or 'require_prev_activity' in request.POST:
            activity.require_prev_activity = (request.POST.get('require_prev_activity') == '1')
        activity.academic_year = academic_year or get_current_academic_year()
        if new_period and new_period.semester:
            activity.semester = new_period.semester
        activity.allowed_file_extensions = allowed_file_extensions
        activity.score_period = new_period
        activity.max_score = max_score_val
        activity.due_date = due_dt
        activity.is_active = is_active
        activity.is_group_activity = is_group_act
        activity.group_count = grp_count
        activity.max_group_size = max_grp_size
        activity.group_selection_open = grp_sel_open
        activity.target_rooms_json = target_rooms_json_val
        activity.pdf_display_mode = pdf_mode

        if storage_dest == LearningActivity.STORAGE_GDRIVE:
            v_res = verify_gdrive_folder_access(gdrive_url_raw)
            activity.gdrive_folder_url = v_res.get('folder_url') or gdrive_url_raw
            activity.gdrive_folder_id = v_res.get('folder_id') or parse_gdrive_folder_id(gdrive_url_raw)
            activity.gdrive_verify_message = (v_res.get('message') or '')[:300]
            if v_res.get('ok'):
                activity.storage_destination = LearningActivity.STORAGE_GDRIVE
                activity.gdrive_verified = True
                activity.gdrive_verified_at = timezone.now()
            else:
                activity.storage_destination = LearningActivity.STORAGE_LOCAL
                activity.gdrive_verified = False
                messages.error(request, f'ไม่อนุมัติให้ใช้ Google Drive Folder: {activity.gdrive_verify_message} (ระบบสลับกลับเป็นเก็บในเซิร์ฟเวอร์ชั่วคราว)')
        else:
            activity.storage_destination = LearningActivity.STORAGE_LOCAL
            activity.gdrive_folder_url = gdrive_url_raw
            parsed_fid = parse_gdrive_folder_id(gdrive_url_raw)
            if parsed_fid != activity.gdrive_folder_id:
                activity.gdrive_folder_id = parsed_fid
                activity.gdrive_verified = False
                activity.gdrive_verify_message = ''
        # ตัวเลือก "พิจารณาแบบกลุ่ม" และ "พิจารณาตรวจสอบ" ใช้เฉพาะในหน้าตรวจสอบการส่งงานเท่านั้น (ไม่มีในหน้ากำหนดคะแนน/สร้างใบงาน)
        activity.require_group_complete = False
        activity.require_material_check = False
        activity.group_source_activity = None

        if request.POST.get('clear_worksheet_pdf') == '1' and activity.worksheet_pdf:
            activity.worksheet_pdf.delete(save=False)
            activity.worksheet_pdf = None
        if request.FILES.get('worksheet_pdf') and not is_dangerous_upload_filename(request.FILES['worksheet_pdf'].name)[0]:
            activity.worksheet_pdf = request.FILES['worksheet_pdf']
        activity.save()
        if activity.activity_type == LearningActivity.TYPE_QA and not (activity.interactive_worksheet or '').strip():
            try:
                cur_qa = json.loads(activity.qa_questions_json or '[]')
            except Exception:
                cur_qa = []
            if not cur_qa:
                auto_qs = activity.get_qa_questions_list()
                if auto_qs:
                    activity.qa_questions_json = json.dumps(auto_qs, ensure_ascii=False)
                    activity.save(update_fields=['qa_questions_json'])

        # Tab 2: เฉลยใบงานแต่ละข้อ
        existing_ans_map = {a.id: a for a in activity.answer_key_items.all()}
        ans_slots = request.POST.getlist('ans_slot')
        kept_ids = []
        now = timezone.now()
        for seq_idx, slot in enumerate(ans_slots, start=1):
            raw_id = (request.POST.get(f'ans_id_{slot}') or '').strip()
            ans_title = (request.POST.get(f'ans_title_{slot}') or f'ข้อที่ {seq_idx}').strip()[:200]
            ans_html = (request.POST.get(f'ans_html_{slot}') or '').strip()
            ans_pdf_mode = (request.POST.get(f'ans_pdf_mode_{slot}') or LearningActivity.PDF_EMBED).strip()
            if ans_pdf_mode not in (LearningActivity.PDF_EMBED, LearningActivity.PDF_DOWNLOAD):
                ans_pdf_mode = LearningActivity.PDF_EMBED
            ans_rev = (request.POST.get(f'ans_revealed_{slot}') == '1')
            ans_clear_pdf = (request.POST.get(f'ans_clear_pdf_{slot}') == '1')
            ans_pdf_file = request.FILES.get(f'ans_pdf_file_{slot}')
            if ans_pdf_file and is_dangerous_upload_filename(ans_pdf_file.name)[0]:
                ans_pdf_file = None
            raw_order = (request.POST.get(f'ans_order_{slot}') or '').strip()
            order_no = int(raw_order) if raw_order.isdigit() and int(raw_order) > 0 else seq_idx

            if not ans_title and not ans_html and not ans_pdf_file and not raw_id:
                continue

            item = existing_ans_map.get(int(raw_id)) if raw_id.isdigit() else None
            if not item:
                item = ActivityAnswerKeyItem(activity=activity)
            item.order_no = order_no
            item.title = ans_title
            item.content_html = ans_html
            item.pdf_display_mode = ans_pdf_mode
            if ans_rev and not item.is_revealed:
                item.revealed_at = now
            elif not ans_rev:
                item.revealed_at = None
            item.is_revealed = ans_rev
            if ans_clear_pdf and item.pdf_file:
                item.pdf_file.delete(save=False)
                item.pdf_file = None
            if ans_pdf_file:
                item.pdf_file = ans_pdf_file
            item.save()
            kept_ids.append(item.id)

        if request.POST.get('ans_form_present') == '1':
            activity.answer_key_items.exclude(id__in=kept_ids).delete()

        # Tab 3: กำหนดคะแนนแต่ละครั้งที่ตรวจ (ค่าเริ่มต้นอัตโนมัติ 3 รอบ และรอบที่ x เป็นต้นไปได้คะแนนรอบสุดท้าย)
        if request.POST.get('tiers_form_present') == '1':
            tier_rounds = request.POST.getlist('tier_round')
            tier_scores = request.POST.getlist('tier_score')
            tier_labels = request.POST.getlist('tier_label')
            activity.grading_tiers.all().delete()
            seen_rounds = set()
            for r_raw, s_raw, lbl_raw in zip(tier_rounds, tier_scores, tier_labels):
                r_str = (r_raw or '').strip()
                s_str = (s_raw or '').strip()
                if not s_str:
                    continue
                try:
                    r_no = int(r_str) if r_str.isdigit() else (len(seen_rounds) + 1)
                    sc_val = max(0.0, float(s_str))
                except ValueError:
                    continue
                if r_no < 1 or r_no in seen_rounds:
                    continue
                seen_rounds.add(r_no)
                ActivityGradingTier.objects.create(
                    activity=activity,
                    round_no=r_no,
                    score=sc_val,
                    label=(lbl_raw or f'ตรวจครั้งที่ {r_no}').strip()[:150],
                )
        if not activity.grading_tiers.exists():
            ensure_activity_default_grading_tiers(activity)
        remember_activity_max_score(activity.max_score)

        if new_period != old_period:
            sync_activities_score_period([activity], new_period)
        if old_period:
            recalculate_period_students_scores(old_period)
        if new_period and new_period != old_period:
            recalculate_period_students_scores(new_period)

        messages.success(request, f'บันทึกใบงาน "{activity.title}" เรียบร้อยแล้ว')
        return redirect(f'/teacher/activities/{activity.id}/edit/?tab={active_tab}')

    default_max_score = get_default_activity_max_score()
    answer_items = list(activity.answer_key_items.all()) if activity else []
    grading_tiers = list(activity.grading_tiers.all()) if activity else []
    tiers_are_auto_preview = False
    if not grading_tiers:
        grading_tiers = build_default_grading_tiers(activity.max_score if activity else default_max_score)
        tiers_are_auto_preview = True

    selected_target_rooms = set(activity.get_target_rooms_list()) if activity else set()
    grade_groups_dict = {}
    for c in Classroom.objects.all().order_by('grade_level', 'code'):
        g_key = str(c.grade_level or 'อื่นๆ')
        grade_groups_dict.setdefault(g_key, []).append(c)
    classrooms_by_grade = sorted(grade_groups_dict.items(), key=lambda x: (int(x[0]) if x[0].isdigit() else 99, x[0]))

    act_year = (activity.academic_year if activity else '') or get_current_academic_year()
    act_sem = (activity.semester if activity else '') or get_current_semester()
    prev_years, copy_source_year = ([], '')
    prev_year_activities = []
    if not activity:
        prev_years, copy_source_year = _get_previous_years_for_copy(act_year, request.GET.get('copy_year'))
        if copy_source_year:
            prev_year_activities = list(
                LearningActivity.objects.filter(academic_year=copy_source_year, semester=act_sem)
                .select_related('score_period')
                .order_by('score_period__order_no', 'order_no', 'id')
            )

    return render(request, 'teacher/activity_editor.html', {
        'activity': activity,
        'active_tab': active_tab,
        'answer_items': answer_items,
        'qa_questions_list': activity.get_qa_questions_list() if activity else [],
        'grading_tiers': grading_tiers,
        'tiers_are_auto_preview': tiers_are_auto_preview,
        'default_max_score': default_max_score,
        'classrooms_by_grade': classrooms_by_grade,
        'selected_target_rooms': selected_target_rooms,
        'target_all_rooms': (not selected_target_rooms),
        'open_periods': ScorePeriod.objects.filter(academic_year=act_year, semester=act_sem, is_finalized=False).order_by('order_no', 'id'),
        'all_periods': ScorePeriod.objects.filter(academic_year=act_year, semester=act_sem).order_by('order_no', 'id'),
        'activity_types': LearningActivity.TYPE_CHOICES,
        'interactive_worksheet_choices': [
            c for c in LearningActivity.INTERACTIVE_WORKSHEET_CHOICES
            if (
                c[0] == ''
                or (activity and c[0] == activity.interactive_worksheet)
                or (act_sem == '1' and c[0].startswith('clang_'))
                or (act_sem != '1' and not c[0].startswith('clang_'))
            )
        ],
        'semester_lessons': LessonContent.objects.filter(academic_year=act_year, semester=act_sem).order_by('unit_number', 'id'),
        'storage_choices': LearningActivity.STORAGE_CHOICES,
        'default_academic_year': get_current_academic_year(),
        'default_gdrive_url': SystemSetting.get().gdrive_default_folder_url,
        'pdf_display_choices': LearningActivity.PDF_DISPLAY_CHOICES,
        'due_date_value': (
            timezone.localtime(activity.due_date).strftime('%Y-%m-%dT%H:%M')
            if activity and activity.due_date else ''
        ),
        'prev_years': prev_years,
        'copy_source_year': copy_source_year,
        'prev_year_activities': prev_year_activities,
    })


@teacher_required
def teacher_presentations_view(request):
    """เมนูใหม่: นำเสนอใบงาน (เลือกห้อง/กิจกรรม, สุ่มระบุจำนวนคน, สุ่มต่อ/เริ่มใหม่, เวทีใหญ่ zoom ได้, ให้คะแนนทั้งหมด -1)"""
    cur_sem_pres = get_current_semester()
    classrooms = list(get_semester_classrooms(cur_sem_pres))
    pres_prefs = get_user_ui_preferences(request.user)
    default_pres_room = classrooms[0].code if classrooms else '01'
    room_code = (request.GET.get('room') or request.POST.get('room') or pres_prefs.get('pres_room') or default_pres_room).strip()
    if room_code != 'all' and room_code.isdigit():
        room_code = room_code.zfill(2)
    pres_view = (request.GET.get('view') or pres_prefs.get('pres_view') or 'stage').strip()
    if pres_view not in ('stage', 'consider'):
        pres_view = 'stage'

    draw_date = _parse_check_date(request.GET.get('draw_date') or request.POST.get('draw_date'))
    draw_date_str = draw_date.isoformat()
    only_registered = (
        (request.POST.get('only_registered') if request.method == 'POST' else request.GET.get('only_registered')) == '1'
    )
    registered_student_ids = get_registered_student_ids(room_code=room_code, target_date=draw_date)

    cur_yr = get_current_academic_year()
    cur_sem = get_current_semester()
    periods = list(
        ScorePeriod.objects.filter(academic_year=cur_yr, semester=cur_sem).order_by('order_no', 'id')
    )
    period_id_set = {p.id for p in periods}
    has_explicit_period = ('period_id' in request.GET) or ('period_id' in request.POST)
    if has_explicit_period:
        raw_period_id = (request.GET.get('period_id') or request.POST.get('period_id') or '').strip()
    elif request.GET.get('activity_id') or request.POST.get('activity_id'):
        raw_period_id = ''
    else:
        saved_pid = pres_prefs.get('pres_period_id')
        raw_period_id = str(saved_pid) if saved_pid else ''
    selected_period_id = int(raw_period_id) if (raw_period_id.isdigit() and int(raw_period_id) in period_id_set) else None

    activities_sem_all = list(
        LearningActivity.objects.filter(academic_year=cur_yr, semester=cur_sem)
        .select_related('score_period')
        .order_by('score_period__order_no', 'order_no', 'id')
    )
    if selected_period_id is not None:
        activities_all = [a for a in activities_sem_all if a.score_period_id == selected_period_id]
    else:
        activities_all = activities_sem_all

    act_id_param = request.GET.get('activity_id') or request.POST.get('activity_id') or pres_prefs.get('pres_activity_id')
    selected_activity = (
        next((a for a in activities_all if str(a.id) == str(act_id_param)), None)
        if act_id_param
        else None
    ) or (activities_all[0] if activities_all else None)

    if request.method == 'GET':
        pref_updates = {}
        if request.GET.get('room') and pres_prefs.get('pres_room') != room_code:
            pref_updates['pres_room'] = room_code
        if 'period_id' in request.GET and pres_prefs.get('pres_period_id') != (selected_period_id or 0):
            pref_updates['pres_period_id'] = selected_period_id or 0
        if selected_activity and request.GET.get('activity_id') and pres_prefs.get('pres_activity_id') != selected_activity.id:
            pref_updates['pres_activity_id'] = selected_activity.id
        if request.GET.get('view') and pres_prefs.get('pres_view') != pres_view:
            pref_updates['pres_view'] = pres_view
        if pref_updates:
            save_user_ui_preferences(request.user, pref_updates)

    draws_day_qs = ActivityPresentationDraw.objects.filter(
        draw_date=draw_date,
        activity__academic_year=cur_yr,
        activity__semester=cur_sem,
    )
    if selected_period_id is not None:
        draws_day_qs = draws_day_qs.filter(activity__score_period_id=selected_period_id)
    if room_code != 'all':
        draws_day_qs = draws_day_qs.filter(student__room_code=room_code)
    max_db_round = draws_day_qs.aggregate(m=Max('round_no'))['m'] or 1
    sess_round_key = f'pres_active_round_{room_code}_{draw_date_str}'
    active_round = max(max_db_round, int(request.session.get(sess_round_key) or 1))

    def _pres_redirect(aid=None, sel_draw=None, view=None):
        target_aid = aid if aid is not None else (selected_activity.id if selected_activity else '')
        qs = f'room={room_code}&period_id={selected_period_id or ""}&activity_id={target_aid}&draw_date={draw_date_str}'
        if only_registered:
            qs += '&only_registered=1'
        if sel_draw:
            qs += f'&selected_draw_id={sel_draw}'
        if view:
            qs += f'&view={view}'
        return redirect(f'/teacher/presentations/?{qs}')

    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'consider_score':
            if not selected_activity:
                messages.error(request, 'ไม่พบกิจกรรมที่เลือก')
                return _pres_redirect(view='consider')
            if room_code == 'all':
                messages.error(request, 'กรุณาเลือกห้องเรียนก่อนพิจารณาคะแนน')
                return _pres_redirect(view='consider')
            parsed_ids = []
            for raw_val in request.POST.getlist('student_ids'):
                for part in str(raw_val).split(','):
                    if part.strip().isdigit():
                        parsed_ids.append(int(part.strip()))
            targets = list(
                User.objects.filter(role=User.ROLE_STUDENT, room_code=room_code, pk__in=parsed_ids)
                .order_by('class_number', 'student_id')
            )
            pts = _safe_float(request.POST.get('points'), 0.0, -100.0, 100.0)
            if not targets:
                messages.error(request, 'ไม่พบนักเรียนที่เลือก')
                return _pres_redirect(view='consider')
            if pts == 0:
                messages.error(request, 'กรุณาระบุคะแนนที่ไม่เป็น 0 (กด + หรือ -)')
                return _pres_redirect(view='consider')
            target_period = selected_activity.score_period or get_active_score_period()
            if target_period and target_period.is_finalized:
                messages.error(request, f'ช่วงคะแนน "{target_period.name}" สรุปคะแนนและล็อกไว้แล้ว ไม่สามารถให้คะแนนเพิ่มได้')
                return _pres_redirect(view='consider')
            grp = None
            raw_gid = (request.POST.get('group_id') or '').strip()
            if raw_gid.isdigit():
                grp = ActivityGroup.objects.filter(pk=int(raw_gid), activity=selected_activity).first()
            note = (request.POST.get('reason') or '').strip()[:120]
            label = f'พิจารณาคะแนน "{selected_activity.title[:60]}"'
            if grp:
                label += f' ({grp.name})'
            if note:
                label += f' - {note}'
            created_logs = []
            try:
                for st in targets:
                    created_logs.append(ScoreLog.objects.create(
                        student=st,
                        score_period=target_period,
                        academic_year=(getattr(target_period, 'academic_year', '') or selected_activity.academic_year or cur_yr),
                        semester=(getattr(target_period, 'semester', '') or selected_activity.semester or cur_sem),
                        points=pts,
                        reason=f'{label} [CONSIDER:{selected_activity.id}]',
                        source_module='manual',
                        awarded_by=request.user,
                    ))
            except ValueError as ex:
                for log in created_logs:
                    try:
                        log.delete()
                    except Exception:
                        pass
                messages.error(request, str(ex))
                return _pres_redirect(view='consider')
            save_user_ui_preferences(request.user, {'pres_consider_points': abs(pts)})
            who = grp.name if grp else ', '.join(f'#{s.class_number} {s.first_name}' for s in targets)
            messages.success(request, f'พิจารณาคะแนน {pts:+g} ให้ {who} ({len(targets)} คน) เรียบร้อยแล้ว')
            return _pres_redirect(view='consider')

        elif action == 'set_group_no':
            if not selected_activity:
                messages.error(request, 'ไม่พบกิจกรรมที่เลือก')
                return _pres_redirect(view='consider')
            grp = get_object_or_404(ActivityGroup, pk=_safe_int(request.POST.get('group_id'), 0), activity=selected_activity)
            new_no = _safe_int(request.POST.get('group_no'), 0)
            if new_no < 1 or new_no > 99:
                messages.error(request, 'เลขกลุ่มต้องอยู่ระหว่าง 1 - 99')
                return _pres_redirect(view='consider')
            old_no = grp.group_no
            if new_no != old_no:
                with transaction.atomic():
                    other = (
                        ActivityGroup.objects.filter(activity=selected_activity, room_code=grp.room_code, group_no=new_no)
                        .exclude(pk=grp.pk)
                        .first()
                    )
                    if other:
                        other.group_no = 30000 + other.id % 1000
                        other.save(update_fields=['group_no'])
                    grp.group_no = new_no
                    if (grp.name or '').strip() in ('', f'กลุ่มที่ {old_no}'):
                        grp.name = f'กลุ่มที่ {new_no}'
                    grp.save(update_fields=['group_no', 'name'])
                    if other:
                        other.group_no = old_no
                        if (other.name or '').strip() in ('', f'กลุ่มที่ {new_no}'):
                            other.name = f'กลุ่มที่ {old_no}'
                        other.save(update_fields=['group_no', 'name'])
                swap_txt = f' (สลับกับกลุ่มเดิมที่ใช้เลข {new_no})' if other else ''
                messages.success(request, f'กำหนดเป็นกลุ่มที่ {new_no} เรียบร้อยแล้ว{swap_txt}')
            return _pres_redirect(view='consider')

        elif action == 'reset_presentation_round':
            if draws_day_qs.filter(round_no=active_round).exists():
                active_round = max_db_round + 1
            request.session[sess_round_key] = active_round
            messages.info(request, f'เริ่มรอบการสุ่มใหม่ (รอบที่ {active_round}) เรียบร้อยแล้ว นักเรียนที่ส่งงานทุกคนพร้อมถูกสุ่มอีกครั้ง')
            return _pres_redirect()

        elif action == 'random_present':
            if not selected_activity:
                messages.error(request, 'ไม่พบกิจกรรมที่เลือก')
                return _pres_redirect()

            draw_mode = (request.POST.get('draw_mode') or 'continue').strip().lower()
            if draw_mode not in ('continue', 'reset'):
                draw_mode = 'continue'

            if draw_mode == 'reset':
                if draws_day_qs.filter(round_no=max_db_round).exists():
                    target_round = max_db_round + 1
                else:
                    target_round = active_round
                request.session[sess_round_key] = target_round
                excluded_sids = set()
            else:
                target_round = active_round
                excluded_sids = set(
                    draws_day_qs.filter(round_no=target_round).values_list('student_id', flat=True)
                )

            subs_qs = ActivitySubmission.objects.filter(activity=selected_activity).select_related(
                'student', 'student__classroom'
            )
            if room_code != 'all':
                subs_qs = subs_qs.filter(student__room_code=room_code)
            pool = [
                s for s in subs_qs
                if s.student_id not in excluded_sids
                and (not only_registered or s.student_id in registered_student_ids)
            ]

            raw_count = (request.POST.get('draw_count') or '').strip()
            try:
                draw_count = int(raw_count)
            except (TypeError, ValueError):
                messages.error(request, 'กรุณาระบุจำนวนคนที่จะสุ่มเป็นตัวเลขจำนวนเต็ม')
                return _pres_redirect()

            if draw_count < 1:
                messages.error(request, 'กรุณาระบุจำนวนคนที่จะสุ่มตั้งแต่ 1 คนขึ้นไป')
                return _pres_redirect()

            if draw_count > len(pool):
                reg_note = 'ที่ลงทะเบียนแล้วและ' if only_registered else ''
                messages.error(
                    request,
                    f'จำนวนที่ระบุ ({draw_count} คน) เกินจำนวนนักเรียน{reg_note}ส่งงานและคงเหลือให้สุ่ม ({len(pool)} คน)'
                )
                return _pres_redirect()

            picked_subs = random.sample(pool, draw_count)
            cur_max_order = draws_day_qs.filter(round_no=target_round).aggregate(m=Max('order_index'))['m'] or 0
            next_order = cur_max_order + 1
            first_new_draw = None
            for sub in picked_subs:
                d_obj = ActivityPresentationDraw.objects.create(
                    activity=selected_activity,
                    submission=sub,
                    student=sub.student,
                    classroom=sub.student.classroom,
                    draw_date=draw_date,
                    round_no=target_round,
                    order_index=next_order,
                )
                if not first_new_draw:
                    first_new_draw = d_obj
                sub.is_presented = True
                sub.save(update_fields=['is_presented'])
                next_order += 1

            names = ', '.join(f'#{s.student.class_number} {s.student.first_name}' for s in picked_subs)
            mode_txt = 'เริ่มสุ่มใหม่' if draw_mode == 'reset' else 'สุ่มต่อจากเดิม'
            messages.success(request, f'{mode_txt} ({len(picked_subs)} คน · รอบที่ {target_round}): {names}')
            return _pres_redirect(selected_activity.id, first_new_draw.id if first_new_draw else None)

        elif action == 'remove_draw':
            draw_obj = get_object_or_404(ActivityPresentationDraw, pk=request.POST.get('draw_id'))
            reason = (request.POST.get('removed_reason') or 'ไม่อยู่ในห้อง / ข้ามรอบนำเสนอ').strip()
            draw_obj.is_removed = True
            draw_obj.removed_reason = reason[:255]
            draw_obj.save(update_fields=['is_removed', 'removed_reason'])
            messages.info(request, f'นำรายชื่อ {draw_obj.student.get_full_name()} ออกจากรายการนำเสนอแล้ว ({draw_obj.removed_reason})')
            return _pres_redirect(draw_obj.activity_id)

        elif action == 'restore_draw':
            draw_obj = get_object_or_404(ActivityPresentationDraw, pk=request.POST.get('draw_id'))
            draw_obj.is_removed = False
            draw_obj.removed_reason = ''
            draw_obj.save(update_fields=['is_removed', 'removed_reason'])
            messages.success(request, f'คืนรายชื่อ {draw_obj.student.get_full_name()} กลับเข้าสู่รายการนำเสนอแล้ว')
            return _pres_redirect(draw_obj.activity_id, draw_obj.id)

        elif action == 'grade_draw':
            draw_obj = get_object_or_404(ActivityPresentationDraw, pk=request.POST.get('draw_id'))
            target_period = draw_obj.activity.score_period or get_active_score_period()
            if target_period.is_finalized:
                messages.error(request, f'ช่วงคะแนน "{target_period.name}" สรุปคะแนนและล็อกไว้แล้ว ไม่สามารถให้คะแนนเพิ่มได้')
                return _pres_redirect(draw_obj.activity_id, draw_obj.id)
            score_val = _safe_float(request.POST.get('score_awarded'), draw_obj.activity.max_score or 5.0)
            feedback = (request.POST.get('feedback') or '').strip()
            draw_obj.is_graded = True
            draw_obj.score_awarded = score_val
            draw_obj.feedback = feedback[:300]
            draw_obj.save(update_fields=['is_graded', 'score_awarded', 'feedback'])
            if draw_obj.submission:
                draw_obj.submission.score_awarded = score_val
                draw_obj.submission.feedback = feedback[:300]
                draw_obj.submission.is_presented = True
                draw_obj.submission.save(update_fields=['score_awarded', 'feedback', 'is_presented'])
            sync_presentation_draw_score_log(
                draw_obj,
                score_val,
                reason=f'คะแนนนำเสนอใบงาน "{draw_obj.activity.title}"' + (f' ({feedback})' if feedback else ''),
                teacher_user=request.user,
                target_period=target_period,
            )
            messages.success(request, f'ให้คะแนน {draw_obj.student.get_full_name()} (+{score_val:g} คะแนน) เรียบร้อยแล้ว')
            return _pres_redirect(draw_obj.activity_id, draw_obj.id)

        elif action == 'grade_all_submitted':
            if not selected_activity:
                messages.error(request, 'ไม่พบกิจกรรมที่เลือก')
                return _pres_redirect()
            try:
                batch, graded_subs = bulk_grade_activity_submissions(
                    selected_activity, room_code=room_code, teacher_user=request.user
                )
                if batch is None:
                    messages.warning(request, 'นักเรียนที่ส่งใบงานในกิจกรรมนี้ได้รับคะแนนครบทุกคนแล้ว (ไม่มีรายการใหม่ให้คะแนน)')
                else:
                    messages.success(
                        request,
                        f'ให้คะแนนทั้งหมดครั้งที่ {batch.batch_no} สำเร็จ! มอบ +{batch.score_given:g} คะแนน ให้ผู้ส่งงาน {batch.graded_count} คน'
                    )
            except ValueError as e:
                messages.error(request, str(e))
            return _pres_redirect(selected_activity.id, request.POST.get('selected_draw_id'))

        elif action == 'toggle_answer_item':
            if selected_activity:
                item = get_object_or_404(ActivityAnswerKeyItem, pk=request.POST.get('item_id'), activity=selected_activity)
                item.is_revealed = not item.is_revealed
                item.revealed_at = timezone.now() if item.is_revealed else None
                item.save(update_fields=['is_revealed', 'revealed_at'])
                state_lbl = 'เปิดเฉลย' if item.is_revealed else 'ปิดเฉลย'
                messages.success(request, f'{state_lbl} "{item.title}" เรียบร้อยแล้ว')
            return _pres_redirect()

        elif action == 'reveal_all_answers':
            if selected_activity:
                selected_activity.answer_key_items.update(is_revealed=True, revealed_at=timezone.now())
                messages.success(request, f'เปิดเฉลยทั้งหมดของ "{selected_activity.title}" เรียบร้อยแล้ว')
            return _pres_redirect()

        elif action == 'hide_all_answers':
            if selected_activity:
                selected_activity.answer_key_items.update(is_revealed=False)
                messages.info(request, f'ซ่อนเฉลยทั้งหมดของ "{selected_activity.title}" แล้ว')
            return _pres_redirect()

    students_in_room_qs = get_active_students_qs(cur_yr)
    if room_code != 'all':
        students_in_room_qs = students_in_room_qs.filter(room_code=room_code)
    total_room_students = students_in_room_qs.count()

    consider_mode = 'group' if (selected_activity and selected_activity.is_group_activity) else 'single'
    consider_students = []
    consider_groups = []
    consider_ungrouped = []
    if selected_activity and room_code != 'all':
        cons_map = {
            row['student_id']: float(row['s'] or 0.0)
            for row in ScoreLog.objects.filter(
                reason__contains=f'[CONSIDER:{selected_activity.id}]', student__room_code=room_code
            ).values('student_id').annotate(s=Sum('points'))
        }
        submitted_ids_room = set(
            ActivitySubmission.objects.filter(activity=selected_activity, student__room_code=room_code)
            .values_list('student_id', flat=True)
        )
        room_students = list(students_in_room_qs.order_by('class_number', 'student_id'))
        for st in room_students:
            consider_students.append({
                'id': st.id,
                'class_number': st.class_number,
                'student_id': st.student_id or st.username,
                'first_name': st.first_name or st.username,
                'last_name': st.last_name or '',
                'submitted': st.id in submitted_ids_room,
                'consider_total': round(cons_map.get(st.id, 0.0), 2),
            })
        if consider_mode == 'group':
            grouped_ids = set()
            for g in serialize_activity_groups_for_room(selected_activity, room_code):
                if not g['members']:
                    continue
                for m in g['members']:
                    grouped_ids.add(m['user_id'])
                    m['submitted'] = m['user_id'] in submitted_ids_room
                    m['consider_total'] = round(cons_map.get(m['user_id'], 0.0), 2)
                g['member_ids_csv'] = ','.join(str(m['user_id']) for m in g['members'])
                consider_groups.append(g)
            consider_ungrouped = [s for s in consider_students if s['id'] not in grouped_ids]

    activity_cards = []
    for act in activities_all:
        sub_q = ActivitySubmission.objects.filter(activity=act)
        if room_code != 'all':
            sub_q = sub_q.filter(student__room_code=room_code)
        act.room_submitted_count = sub_q.count()
        act.room_total_students = total_room_students
        activity_cards.append(act)

    submissions_for_selected = []
    submitted_student_ids = set()
    ungraded_submitted_count = 0
    if selected_activity:
        sub_qs = ActivitySubmission.objects.filter(activity=selected_activity).select_related('student', 'student__classroom')
        if room_code != 'all':
            sub_qs = sub_qs.filter(student__room_code=room_code)
        submissions_for_selected = list(sub_qs.order_by('student__room_code', 'student__class_number'))
        submitted_student_ids = {s.student_id for s in submissions_for_selected}
        ungraded_submitted_count = sum(1 for s in submissions_for_selected if s.score_awarded is None)

    draws_round_qs = draws_day_qs.filter(round_no=active_round).select_related(
        'activity', 'submission', 'student', 'student__classroom'
    )
    active_draws = list(draws_round_qs.filter(is_removed=False).order_by('order_index', 'id'))
    removed_draws = list(draws_round_qs.filter(is_removed=True).order_by('-order_index', '-id'))

    drawn_in_round_ids = set(draws_day_qs.filter(round_no=active_round).values_list('student_id', flat=True))
    other_activity_drawn_count = (
        draws_day_qs.filter(round_no=active_round).exclude(activity=selected_activity).count()
        if selected_activity else 0
    )
    eligible_continue_count = sum(1 for sid in submitted_student_ids if sid not in drawn_in_round_ids)
    eligible_reset_count = len(submitted_student_ids)
    reg_submitted_ids = submitted_student_ids & registered_student_ids
    registered_submitted_count = len(reg_submitted_ids)
    eligible_reg_continue_count = sum(1 for sid in reg_submitted_ids if sid not in drawn_in_round_ids)
    eligible_reg_reset_count = registered_submitted_count

    sel_draw_id = request.GET.get('selected_draw_id')
    selected_draw = None
    if sel_draw_id and active_draws:
        selected_draw = next((d for d in active_draws if str(d.id) == str(sel_draw_id)), None)
    if not selected_draw and active_draws:
        if selected_activity:
            selected_draw = next((d for d in active_draws if d.activity_id == selected_activity.id), None)
        if not selected_draw:
            selected_draw = active_draws[0]

    image_exts = ('.png', '.jpg', '.jpeg', '.gif', '.webp', '.bmp', '.svg')
    act_index_map = {a.id: idx for idx, a in enumerate(activities_all, start=1)}

    def _short_activity_label(act):
        m = re.search(r'กิจกรรมที่\s*\d+', act.title or '')
        if m:
            return re.sub(r'\s+', ' ', m.group(0)).strip()
        return f'กิจกรรมที่ {act_index_map.get(act.id, act.id)}'

    def _clean_student_answer(sub):
        if not sub:
            return ''
        txt = (sub.work_text or sub.work_title or '').strip()
        txt = re.sub(r'\s*(?:—\s*โดย|\(โดย)[^)]*\)?\s*$', '', txt).strip()
        return txt

    presenters_payload = []
    for d in active_draws:
        sub = d.submission
        file_url = ''
        is_image = False
        file_name = ''
        if sub and sub.work_file:
            file_url = sub.work_file.url
            file_name = sub.work_file.name or ''
            is_image = file_name.lower().endswith(image_exts)
        short_act_lbl = _short_activity_label(d.activity)
        short_fullname = f'{d.student.first_name} {d.student.last_name}'.strip() or d.student.username
        answer_text = _clean_student_answer(sub)
        d.short_activity_label = short_act_lbl
        d.student_short_fullname = short_fullname
        presenters_payload.append({
            'draw_id': d.id,
            'order_index': d.order_index,
            'activity_id': d.activity_id,
            'short_activity_label': short_act_lbl,
            'activity_title': d.activity.title,
            'activity_type': d.activity.activity_type,
            'max_score': float(d.activity.max_score or 5),
            'student_name': short_fullname,
            'student_id': d.student.student_id or d.student.username,
            'class_number': d.student.class_number,
            'room_display': d.student.room_display,
            'avatar_url': d.student.avatar_url or '',
            'avatar_initial': d.student.avatar_initial or '',
            'answer_text': answer_text,
            'file_url': file_url,
            'file_name': file_name,
            'is_image': is_image,
            'is_graded': d.is_graded or (sub is not None and sub.score_awarded is not None),
            'score_awarded': d.score_awarded if d.is_graded else (sub.score_awarded if sub else None),
            'feedback': d.feedback or (sub.feedback if sub else ''),
            'period_finalized': bool(d.activity.score_period and d.activity.score_period.is_finalized),
        })

    selected_draw_is_image = False
    selected_draw_answer_text = ''
    selected_draw_short_act_label = ''
    if selected_draw:
        selected_draw_short_act_label = getattr(selected_draw, 'short_activity_label', _short_activity_label(selected_draw.activity))
        selected_draw_answer_text = _clean_student_answer(selected_draw.submission)
        if selected_draw.submission and selected_draw.submission.work_file:
            selected_draw_is_image = (selected_draw.submission.work_file.name or '').lower().endswith(image_exts)

    bulk_grade_info = get_next_activity_bulk_grade_info(selected_activity, room_code=room_code)
    selected_room_label = 'ทุกห้อง' if room_code == 'all' else (f'ม.4/{int(room_code)}' if room_code.isdigit() else room_code)
    answer_key_items = list(selected_activity.answer_key_items.all()) if selected_activity else []
    revealed_answers_count = sum(1 for it in answer_key_items if it.is_revealed)
    answer_items_payload = [
        {
            'id': it.id,
            'order_no': it.order_no,
            'title': it.title,
            'is_revealed': it.is_revealed,
            'content_html': it.content_html,
            'pdf_url': it.pdf_file.url if it.pdf_file else '',
            'pdf_display_mode': it.pdf_display_mode,
        }
        for it in answer_key_items
    ]

    return render(request, 'teacher/presentations.html', {
        'pres_view': pres_view,
        'consider_mode': consider_mode,
        'consider_students': consider_students,
        'consider_groups': consider_groups,
        'consider_ungrouped': consider_ungrouped,
        'consider_default_points': abs(_safe_float(pres_prefs.get('pres_consider_points'), 1.0)) or 1.0,
        'classrooms': classrooms,
        'periods': periods,
        'selected_period_id': selected_period_id,
        'selected_room': room_code,
        'selected_room_label': selected_room_label,
        'draw_date_str': draw_date_str,
        'active_round': active_round,
        'activities': activity_cards,
        'selected_activity': selected_activity,
        'total_room_students': total_room_students,
        'submitted_count': len(submissions_for_selected),
        'only_registered': only_registered,
        'registered_submitted_count': registered_submitted_count,
        'ungraded_submitted_count': ungraded_submitted_count,
        'eligible_continue_count': eligible_continue_count,
        'eligible_reset_count': eligible_reset_count,
        'eligible_reg_continue_count': eligible_reg_continue_count,
        'eligible_reg_reset_count': eligible_reg_reset_count,
        'has_other_activity_draws': other_activity_drawn_count > 0,
        'other_activity_drawn_count': other_activity_drawn_count,
        'active_draws': active_draws,
        'removed_draws': removed_draws,
        'selected_draw': selected_draw,
        'selected_draw_is_image': selected_draw_is_image,
        'selected_draw_answer_text': selected_draw_answer_text,
        'selected_draw_short_act_label': selected_draw_short_act_label,
        'presenters_json': json.dumps(presenters_payload, ensure_ascii=False).replace('</', '<\\/'),
        'answer_key_items': answer_key_items,
        'revealed_answers_count': revealed_answers_count,
        'answer_items_json': json.dumps(answer_items_payload, ensure_ascii=False).replace('</', '<\\/'),
        'bulk_grade_info': bulk_grade_info,
    })


def _build_filtered_submissions_data(request):
    """รวบรวมข้อมูลสำหรับหน้า ตรวจสอบการส่งงาน & Export ตาม filter ห้อง/ช่วงคะแนน/กิจกรรม/สถานะ/ค้นหา"""
    params = request.GET if request.method == 'GET' else request.POST
    cur_yr = get_current_academic_year()
    cur_sem = get_current_semester()

    is_auth_user = getattr(getattr(request, 'user', None), 'is_authenticated', False)
    subm_prefs = get_user_ui_preferences(request.user) if is_auth_user else {}
    k_room = f'subm_room_s{cur_sem}'
    k_pid = f'subm_period_id_s{cur_sem}'
    k_aid = f'subm_activity_id_s{cur_sem}'
    k_status = 'subm_status'

    filter_keys = ('room', 'period_id', 'activity_id', 'status')
    has_explicit_filters = (request.method == 'GET') and any(k in request.GET for k in filter_keys)
    if request.method == 'GET' and has_explicit_filters:
        raw_room = (params.get('room') or subm_prefs.get(k_room) or '01').strip()
        period_id = (params.get('period_id') or 'all').strip()
        activity_id = (params.get('activity_id') or 'all').strip()
        status_filter = (params.get('status') or 'all').strip()
    elif request.method == 'GET':
        raw_room = str(subm_prefs.get(k_room) or '01').strip() or '01'
        period_id = str(subm_prefs.get(k_pid) or 'all').strip() or 'all'
        activity_id = str(subm_prefs.get(k_aid) or 'all').strip() or 'all'
        status_filter = str(subm_prefs.get(k_status) or 'all').strip() or 'all'
    else:
        raw_room = (params.get('room') or '01').strip()
        period_id = (params.get('period_id') or 'all').strip()
        activity_id = (params.get('activity_id') or 'all').strip()
        status_filter = (params.get('status') or 'all').strip()

    if raw_room.lower() == 'all':
        room_filter = ''
    else:
        room_filter = normalize_sorting_room_filter(raw_room)

    search_q = (params.get('q') or '').strip()

    students_qs = get_active_students_qs(cur_yr).select_related('classroom')
    if room_filter.startswith('grade:'):
        students_qs = students_qs.filter(classroom__grade_level=room_filter.split(':', 1)[1])
    elif room_filter:
        students_qs = students_qs.filter(room_code=room_filter)
    if search_q:
        q_filter = Q(first_name__icontains=search_q) | Q(last_name__icontains=search_q) | Q(student_id__icontains=search_q)
        if search_q.isdigit():
            q_filter |= Q(class_number=int(search_q))
        students_qs = students_qs.filter(q_filter)
    students = list(students_qs.order_by('room_code', 'class_number', 'student_id'))

    valid_period_ids = set(
        ScorePeriod.objects.filter(academic_year=cur_yr, semester=cur_sem).values_list('id', flat=True)
    )
    if period_id != 'all' and not (period_id.isdigit() and int(period_id) in valid_period_ids):
        period_id = 'all'

    acts_qs = (
        LearningActivity.objects.filter(academic_year=cur_yr, semester=cur_sem)
        .select_related('score_period')
        .order_by('score_period__order_no', 'order_no', 'id')
    )
    if period_id != 'all':
        acts_qs = acts_qs.filter(score_period_id=int(period_id))
    period_activities = list(acts_qs)
    if activity_id != 'all':
        if activity_id.isdigit() and any(a.id == int(activity_id) for a in period_activities):
            filtered_activities = [a for a in period_activities if a.id == int(activity_id)]
        else:
            activity_id = 'all'
            filtered_activities = period_activities
    else:
        filtered_activities = period_activities

    if is_auth_user and has_explicit_filters:
        save_user_ui_preferences(request.user, {
            k_room: raw_room,
            k_pid: period_id,
            k_aid: activity_id,
            k_status: status_filter,
        })

    subs_map = {}
    if students and filtered_activities:
        for s in ActivitySubmission.objects.filter(
            activity__in=filtered_activities, student__in=students
        ).select_related('activity', 'activity__score_period', 'student'):
            subs_map[(s.activity_id, s.student_id)] = s

    now = timezone.now()
    ext_map = {}
    if students and filtered_activities:
        for ex in (
            ActivityExtensionRequest.objects.filter(
                activity__in=filtered_activities,
                student__in=students,
                status=ActivityExtensionRequest.STATUS_APPROVED,
                approved_until__gte=now,
            ).order_by('approved_until', 'id')
        ):
            ext_map[(ex.activity_id, ex.student_id)] = ex

    rows = []
    ungraded_subs = []
    submitted_count = 0
    ungraded_count = 0
    graded_count = 0
    missing_count = 0
    late_count = 0
    round_info_cache = {}
    rc_summary_arg = room_filter if (room_filter and not room_filter.startswith('grade:')) else 'all'

    def _get_round_info(act_obj, rc_code):
        key = (act_obj.id, rc_code or 'all')
        if key not in round_info_cache:
            round_info_cache[key] = get_next_activity_bulk_grade_info(act_obj, rc_code or 'all')
        return round_info_cache[key]

    activity_round_summaries = []
    for act in filtered_activities:
        r_info = _get_round_info(act, rc_summary_arg)
        activity_round_summaries.append({
            'activity': act,
            'room_code': r_info['room_code'],
            'graded_rounds_count': r_info['graded_rounds_count'],
            'next_round_no': r_info['batch_no'],
            'next_score': r_info['next_score'],
            'last_tier_round': r_info.get('last_tier_round'),
        })

    ws_state_map = {}
    if filtered_activities and students:
        for ws in ActivityInteractiveState.objects.filter(activity__in=filtered_activities, student__in=students):
            ws_state_map[(ws.activity_id, ws.student_id)] = ws

    total_applicable_rows = 0
    for st in students:
        for act in filtered_activities:
            if not act.applies_to_room(st.room_code):
                continue
            total_applicable_rows += 1
            sub = subs_map.get((act.id, st.id))
            ws_st = ws_state_map.get((act.id, st.id))
            active_ext = ext_map.get((act.id, st.id))
            r_info = _get_round_info(act, st.room_code or 'all')
            graded_round_no = None
            is_late = False
            if sub:
                submitted_count += 1
                if act.due_date and sub.submitted_at and sub.submitted_at > act.due_date:
                    is_late = True
                    late_count += 1
                if sub.score_awarded is None:
                    ungraded_count += 1
                    status_code = 'ungraded'
                    status_label = 'ส่งแล้ว (ยังไม่ตรวจ)' if not is_late else 'ส่งช้า (ยังไม่ตรวจ)'
                else:
                    graded_count += 1
                    status_code = 'graded'
                    status_label = f'ตรวจแล้ว ({sub.score_awarded:g})' if not is_late else f'ส่งช้า-ตรวจแล้ว ({sub.score_awarded:g})'
                    if sub.graded_round_no:
                        graded_round_no = sub.graded_round_no
                    else:
                        m_round = re.search(r'ครั้งที่\s*(\d+)', sub.feedback or '')
                        graded_round_no = int(m_round.group(1)) if m_round else 1
            else:
                missing_count += 1
                if act.due_date and now > act.due_date:
                    is_late = True
                    late_count += 1
                    status_code = 'missing'
                    status_label = 'เลยกำหนดยังไม่ส่ง'
                else:
                    status_code = 'missing'
                    status_label = 'ยังไม่ส่ง'

            if status_filter == 'submitted' and not sub:
                continue
            if status_filter == 'ungraded' and not (sub and sub.score_awarded is None):
                continue
            if status_filter == 'graded' and not (sub and sub.score_awarded is not None):
                continue
            if status_filter == 'missing' and sub is not None:
                continue
            if status_filter == 'late' and not is_late:
                continue

            if sub and sub.score_awarded is None:
                ungraded_subs.append(sub)

            ws_variant_label = ''
            if ws_st and ws_st.challenge_json:
                try:
                    ws_variant_label = (json.loads(ws_st.challenge_json) or {}).get('variant_label', '')
                except Exception:
                    ws_variant_label = ''

            rows.append({
                'student': st,
                'activity': act,
                'submission': sub,
                'active_ext': active_ext,
                'is_late': is_late,
                'status_code': status_code,
                'status_label': status_label,
                'graded_round_no': graded_round_no,
                'activity_graded_rounds': r_info['graded_rounds_count'],
                'activity_next_round': r_info['batch_no'],
                'activity_next_score': r_info['next_score'],
                'prelim_score': sub.prelim_score if sub else None,
                'prelim_details': sub.get_prelim_details_list() if sub else [],
                'ws_variant_label': ws_variant_label,
                'ws_attempt_count': ws_st.attempt_count if ws_st else 0,
                'ws_wrong_count': ws_st.wrong_count if ws_st else 0,
                'ws_is_passed': bool(ws_st.is_passed) if ws_st else False,
            })

    prelim_ready_count = sum(1 for s in ungraded_subs if s.prelim_score is not None)
    return {
        'room_filter': room_filter or 'all',
        'room_filter_label': get_sorting_room_filter_label(room_filter),
        'period_id': period_id,
        'activity_id': activity_id,
        'period_activities': period_activities,
        'status_filter': status_filter,
        'search_q': search_q,
        'rows': rows,
        'ungraded_subs': ungraded_subs,
        'prelim_ready_count': prelim_ready_count,
        'activity_round_summaries': activity_round_summaries,
        'summary': {
            'total_rows': total_applicable_rows,
            'filtered_rows': len(rows),
            'submitted_count': submitted_count,
            'ungraded_count': ungraded_count,
            'graded_count': graded_count,
            'missing_count': missing_count,
            'late_count': late_count,
        },
    }


@teacher_required
def teacher_submissions_view(request):
    """เมนูใหม่: ตรวจสอบการส่งงาน (กรองชั้น/ห้อง/ช่วงคะแนน/กิจกรรม/สถานะ + ให้คะแนนที่ยังไม่ตรวจลดตามสัดส่วน + อนุมัติคำร้อง + Export)"""
    if request.method == 'POST':
        action = (request.POST.get('action') or '').strip()
        back_qs = (request.POST.get('back_qs') or '').strip()
        redir_url = f'/teacher/submissions/?{back_qs}' if back_qs else '/teacher/submissions/'

        if action == 'approve_extension':
            ext_req = get_object_or_404(ActivityExtensionRequest, pk=request.POST.get('request_id'))
            custom_until = _parse_datetime_local(request.POST.get('approved_until'))
            note = (request.POST.get('teacher_note') or '').strip()
            approve_extension_request(ext_req, request.user, approved_until=custom_until, teacher_note=note)
            until_str = timezone.localtime(ext_req.approved_until).strftime('%d/%m/%Y %H:%M')
            messages.success(
                request,
                f'อนุมัติให้ {ext_req.student.get_full_name()} ส่ง "{ext_req.activity.title}" เพิ่มได้ถึง {until_str}'
            )
            return redirect(redir_url)

        elif action == 'reject_extension':
            ext_req = get_object_or_404(ActivityExtensionRequest, pk=request.POST.get('request_id'))
            note = (request.POST.get('teacher_note') or '').strip()
            reject_extension_request(ext_req, request.user, teacher_note=note)
            messages.info(request, f'ปฏิเสธคำร้องของ {ext_req.student.get_full_name()} แล้ว')
            return redirect(redir_url)

        elif action == 'run_prelim_check_filtered':
            fdata = _build_filtered_submissions_data(request)
            targets = list(fdata['ungraded_subs'])
            if not targets:
                messages.warning(request, 'ไม่มีรายการส่งงานที่รอการตรวจในตัวกรองปัจจุบัน')
                return redirect(redir_url)
            now_chk = timezone.now()
            checked_cnt = 0
            full_cnt = 0
            partial_cnt = 0
            for sub in targets:
                act = sub.activity
                max_sc = float(act.max_score or 5.0)
                if act.interactive_worksheet:
                    ws_passed = ActivityInteractiveState.objects.filter(
                        activity=act, student=sub.student, is_passed=True
                    ).exists()
                    if ws_passed or sub.prelim_score is not None:
                        sub.prelim_score = float(sub.prelim_score) if sub.prelim_score is not None else max_sc
                        sub.ai_review_status = 'ok'
                        sub.ai_review_feedback = 'ตรวจคำตอบอัตโนมัติผ่านถูกต้องครบทุกข้อ 100%'
                    else:
                        sub.prelim_score = 0.0
                        sub.ai_review_status = 'warning'
                        sub.ai_review_feedback = 'ยังทำใบงานสุ่มอัตโนมัติไม่ผ่านครบ 100%'
                elif act.get_qa_questions_list():
                    qa_qs = act.get_qa_questions_list()
                    ans_map = sub.get_qa_answers_map()
                    if not ans_map and sub.work_text:
                        ans_map = {q['no']: sub.work_text for q in qa_qs}
                    res = evaluate_qa_itemized_answers(
                        act, sub.student, ans_map, has_file=bool(sub.work_file)
                    )
                    sub.prelim_score = res.get('prelim_score')
                    sub.prelim_detail_json = json.dumps(res.get('items') or [], ensure_ascii=False)
                    sub.ai_review_status = res.get('status', '')
                    sub.ai_review_feedback = res.get('ai_feedback', '')
                else:
                    has_content = bool((sub.work_text or '').strip() or sub.work_file)
                    if not has_content:
                        sub.prelim_score = 0.0
                        sub.ai_review_status = 'warning'
                        sub.ai_review_feedback = 'ไม่พบข้อความคำตอบหรือไฟล์แนบในรายการส่งงาน'
                    else:
                        ai_eval = evaluate_student_submission_with_ai(
                            act, sub.student,
                            work_title=sub.work_title,
                            work_text=sub.work_text,
                            has_file=bool(sub.work_file),
                        )
                        is_ok = bool(
                            ai_eval.get('is_sufficient')
                            and ai_eval.get('is_relevant')
                            and not ai_eval.get('similarity_warning')
                        )
                        sub.prelim_score = max_sc if is_ok else round(max_sc * 0.5, 1)
                        sub.ai_review_status = ai_eval.get('status', '')
                        sub.ai_review_feedback = ai_eval.get('ai_feedback', '')
                        sub.similarity_warning = ai_eval.get('similarity_warning', '')
                        sub.similarity_score = ai_eval.get('similarity_score', 0.0)
                sub.prelim_checked_at = now_chk
                sub.save(update_fields=[
                    'prelim_score', 'prelim_detail_json', 'prelim_checked_at',
                    'ai_review_status', 'ai_review_feedback',
                    'similarity_warning', 'similarity_score',
                ])
                checked_cnt += 1
                if sub.prelim_score is not None and float(sub.prelim_score) >= max_sc - 1e-6:
                    full_cnt += 1
                else:
                    partial_cnt += 1
            messages.success(
                request,
                f'ระบบช่วยตรวจเบื้องต้นตามตัวกรองแล้ว {checked_cnt} รายการ (เต็ม {full_cnt}, ไม่เต็ม {partial_cnt}) — ตรวจสอบเหตุผลแล้วกดยืนยันคะแนนได้เลย'
            )
            return redirect(redir_url)

        elif action == 'reanalyze_submission':
            sub = get_object_or_404(ActivitySubmission, pk=request.POST.get('submission_id'))
            qa_qs = sub.activity.get_qa_questions_list()
            if qa_qs:
                ans_map = sub.get_qa_answers_map()
                if not ans_map and sub.work_text:
                    ans_map = {q['no']: sub.work_text for q in qa_qs}
                res = evaluate_qa_itemized_answers(
                    sub.activity, sub.student, ans_map, has_file=bool(sub.work_file)
                )
                sub.prelim_score = res.get('prelim_score')
                sub.prelim_detail_json = json.dumps(res.get('items') or [], ensure_ascii=False)
                sub.prelim_checked_at = timezone.now()
                sub.ai_review_status = res.get('status', '')
                sub.ai_review_feedback = res.get('ai_feedback', '')
                sub.save(update_fields=[
                    'prelim_score', 'prelim_detail_json', 'prelim_checked_at',
                    'ai_review_status', 'ai_review_feedback',
                ])
                messages.success(request, f'วิเคราะห์คำตอบรายข้อของ {sub.student.get_full_name()} เรียบร้อยแล้ว')
            return redirect(redir_url)

        elif action == 'grade_single_submission':
            sub = get_object_or_404(ActivitySubmission, pk=request.POST.get('submission_id'))
            target_period = sub.activity.score_period or get_active_score_period()
            if target_period.is_finalized:
                messages.error(request, f'ช่วงคะแนน "{target_period.name}" สรุปคะแนนและล็อกไว้แล้ว')
                return redirect(redir_url)
            r_info = get_next_activity_bulk_grade_info(sub.activity, sub.student.room_code or 'all')
            raw_sc = (request.POST.get('score_awarded') or '').strip()
            if raw_sc:
                score_val = float(raw_sc)
            elif sub.prelim_score is not None:
                score_val = float(sub.prelim_score)
            else:
                score_val = float(r_info['next_score'])
            feedback = (request.POST.get('feedback') or '').strip()
            if not feedback and score_val < float(sub.activity.max_score or 0.0) - 1e-6:
                feedback = build_non_full_score_feedback(
                    sub, score_val, full_score=sub.activity.max_score, round_no=(sub.graded_round_no or r_info['batch_no'])
                )
            sub.score_awarded = score_val
            if not sub.graded_round_no:
                sub.graded_round_no = r_info['batch_no']
            sub.feedback = feedback[:300]
            sub.save(update_fields=['score_awarded', 'graded_round_no', 'feedback'])
            sync_submission_score_log(
                sub,
                score_val,
                reason=f'ให้คะแนนผลงาน "{sub.activity.title}"' + (f' ({feedback})' if feedback else ''),
                teacher_user=request.user,
                target_period=target_period,
            )
            messages.success(request, f'ให้คะแนน {sub.student.get_full_name()} (+{score_val:g} คะแนน) เรียบร้อยแล้ว')
            return redirect(redir_url)

        elif action == 'confirm_all_prelim_scores':
            fdata = _build_filtered_submissions_data(request)
            candidates = [s for s in fdata['ungraded_subs'] if s.prelim_score is not None]
            if not candidates:
                messages.warning(request, 'ยังไม่มีรายการที่มีผลตรวจประเมินเบื้องต้นรอการยืนยัน')
                return redirect(redir_url)
            confirmed_cnt = 0
            locked_cnt = 0
            for sub in candidates:
                target_period = sub.activity.score_period or get_active_score_period()
                if target_period and target_period.is_finalized:
                    locked_cnt += 1
                    continue
                r_info = get_next_activity_bulk_grade_info(sub.activity, sub.student.room_code or 'all')
                sc_val = float(sub.prelim_score)
                sub.score_awarded = sc_val
                if not sub.graded_round_no:
                    sub.graded_round_no = r_info['batch_no']
                if not sub.feedback:
                    if sc_val < float(sub.activity.max_score or 0.0) - 1e-6:
                        sub.feedback = build_non_full_score_feedback(
                            sub, sc_val, full_score=sub.activity.max_score, round_no=(sub.graded_round_no or r_info['batch_no'])
                        )
                    else:
                        sub.feedback = 'ตรวจเบื้องต้นและยืนยันคะแนนโดยครูผู้สอน'
                sub.save(update_fields=['score_awarded', 'graded_round_no', 'feedback'])
                sync_submission_score_log(
                    sub,
                    sc_val,
                    reason=f'ยืนยันคะแนนประเมินเบื้องต้น "{sub.activity.title}"',
                    teacher_user=request.user,
                    target_period=target_period,
                )
                confirmed_cnt += 1
            if confirmed_cnt:
                extra_l = f' (ข้ามช่วงคะแนนถูกล็อก {locked_cnt} รายการ)' if locked_cnt else ''
                messages.success(request, f'ยืนยันคะแนนประเมินเบื้องต้นให้คะแนนจริงแล้ว {confirmed_cnt} รายการ{extra_l}')
            else:
                messages.warning(request, 'ไม่สามารถยืนยันคะแนนได้เนื่องจากช่วงคะแนนถูกล็อกไว้แล้ว')
            return redirect(redir_url)

        elif action == 'grade_all_ungraded':
            fdata = _build_filtered_submissions_data(request)
            ungraded = fdata['ungraded_subs']
            if not ungraded:
                messages.warning(request, 'ไม่มีรายการส่งงานที่รอการตรวจในตัวกรองปัจจุบัน')
                return redirect(redir_url)
            grade_mode = (request.POST.get('grade_mode') or 'tier_auto').strip()
            pct_val = _safe_float(request.POST.get('percent_value'), 80.0, min_val=0.0)
            override_sc = None
            if request.POST.get('use_override_score') == '1':
                raw_ov = (request.POST.get('override_score') or '').strip()
                if raw_ov != '':
                    try:
                        override_sc = max(0.0, float(raw_ov))
                    except ValueError:
                        override_sc = None
            consider_grp = (request.POST.get('consider_group') == '1')
            consider_mat = (request.POST.get('consider_material_check') == '1')
            grp_src_id = (request.POST.get('group_source_activity_id') or '').strip() or None
            c_date = _parse_check_date(request.POST.get('check_date'))
            rc_arg = fdata['room_filter'] if fdata['room_filter'] != 'all' and not fdata['room_filter'].startswith('grade:') else 'all'
            res = bulk_grade_filtered_ungraded_submissions(
                ungraded,
                room_code=rc_arg,
                grade_mode=grade_mode,
                percent_value=pct_val,
                teacher_user=request.user,
                override_score=override_sc,
                consider_group=consider_grp,
                consider_material_check=consider_mat,
                group_source_activity_id=grp_src_id,
                check_date=c_date,
            )
            skip_notes = []
            if res.get('skipped_group_incomplete_count'):
                skip_notes.append(f'ข้ามกลุ่มที่สมาชิกส่งไม่ครบ {res["skipped_group_incomplete_count"]} คน')
            if res.get('skipped_unchecked_count'):
                skip_notes.append(f'ข้ามผู้ที่ยังไม่ได้รับการตรวจสอบ {res["skipped_unchecked_count"]} คน')
            if res.get('skipped_locked_count'):
                skip_notes.append(f'ช่วงคะแนนถูกล็อก {res["skipped_locked_count"]} คน')
            skip_txt = f' ({", ".join(skip_notes)})' if skip_notes else ''
            if res['graded_count'] > 0:
                messages.success(
                    request,
                    f'ให้คะแนนผลงานที่ยังไม่ตรวจจำนวน {res["graded_count"]} รายการเรียบร้อยแล้ว ({"; ".join(res["details"][:3])}){skip_txt}'
                )
            elif skip_notes:
                messages.warning(request, f'ไม่มีรายการที่ผ่านเงื่อนไขให้คะแนนในรอบนี้: {", ".join(skip_notes)}')
            else:
                messages.warning(request, 'ไม่สามารถให้คะแนนได้เนื่องจากช่วงคะแนนที่เกี่ยวข้องถูกสรุปล็อกไว้แล้ว')
            return redirect(redir_url)

    cur_yr = get_current_academic_year()
    cur_sem = get_current_semester()
    fdata = _build_filtered_submissions_data(request)
    pending_reqs = list(
        ActivityExtensionRequest.objects.filter(
            status=ActivityExtensionRequest.STATUS_PENDING,
            activity__academic_year=cur_yr,
            activity__semester=cur_sem,
        )
        .select_related('activity', 'student', 'student__classroom')
        .order_by('-created_at')
    )
    recent_exts = list(
        ActivityExtensionRequest.objects.filter(activity__academic_year=cur_yr, activity__semester=cur_sem)
        .exclude(status=ActivityExtensionRequest.STATUS_PENDING)
        .select_related('activity', 'student', 'reviewed_by')
        .order_by('-reviewed_at')[:15]
    )
    grade_levels = [
        g for g in Classroom.objects.values_list('grade_level', flat=True).distinct().order_by('grade_level') if g
    ]
    room_for_groups = fdata['room_filter'] if fdata['room_filter'] != 'all' and not fdata['room_filter'].startswith('grade:') else 'all'
    group_source_activities = get_group_source_activities_for_room(room_for_groups)
    if not group_source_activities and room_for_groups != 'all':
        group_source_activities = get_group_source_activities_for_room('all')
    has_existing_groups = bool(group_source_activities)

    selected_activity_obj = None
    if fdata['activity_id'].isdigit():
        selected_activity_obj = LearningActivity.objects.filter(
            pk=int(fdata['activity_id']), academic_year=cur_yr, semester=cur_sem
        ).first()
    if selected_activity_obj:
        selected_full_score = int(round(selected_activity_obj.max_score or 5))
        matched_summary = next((s for s in fdata['activity_round_summaries'] if s['activity'].id == selected_activity_obj.id), None)
        selected_next_score = matched_summary['next_score'] if matched_summary else get_default_activity_max_score()
    elif fdata['activity_round_summaries']:
        first_sum = fdata['activity_round_summaries'][0]
        selected_full_score = int(round(first_sum['activity'].max_score or 5))
        selected_next_score = first_sum['next_score']
    else:
        selected_full_score = int(round(get_default_activity_max_score()))
        selected_next_score = float(selected_full_score)

    return render(request, 'teacher/submissions.html', {
        'classrooms': get_semester_classrooms(cur_sem),
        'grade_levels': grade_levels,
        'periods': ScorePeriod.objects.filter(academic_year=cur_yr, semester=cur_sem).order_by('order_no', 'id'),
        'all_activities': fdata['period_activities'],
        'pending_requests': pending_reqs,
        'recent_extensions': recent_exts,
        'rows': fdata['rows'],
        'prelim_ready_count': fdata['prelim_ready_count'],
        'activity_round_summaries': fdata['activity_round_summaries'],
        'summary': fdata['summary'],
        'has_existing_groups': has_existing_groups,
        'group_source_activities': group_source_activities,
        'selected_activity_obj': selected_activity_obj,
        'selected_full_score': selected_full_score,
        'selected_next_score': selected_next_score,
        'selected_next_score_int': int(round(selected_next_score)),
        'selected_check_date': (request.GET.get('check_date') or timezone.localdate().strftime('%Y-%m-%d')),
        'selected_room': fdata['room_filter'],
        'selected_room_label': fdata['room_filter_label'],
        'selected_period_id': fdata['period_id'],
        'selected_activity_id': fdata['activity_id'],
        'selected_status': fdata['status_filter'],
        'search_q': fdata['search_q'],
        'current_qs': request.GET.urlencode() or f'room={fdata["room_filter"]}',
        'default_two_days': (timezone.localtime(timezone.now() + timedelta(days=2))).strftime('%Y-%m-%dT%H:%M'),
    })


@teacher_required
def teacher_submissions_export_view(request):
    """Export รายการส่งงานและคะแนนเป็น Excel (.xlsx) หรือ CSV ตามตัวกรองห้องหรือทั้งหมด"""
    fdata = _build_filtered_submissions_data(request)
    fmt = (request.GET.get('fmt') or 'xlsx').strip().lower()
    rows = fdata['rows']
    headers = ['ห้อง', 'เลขที่', 'รหัสประจำตัว', 'ชื่อ-นามสกุล', 'ช่วงคะแนน', 'ใบงาน/กิจกรรม', 'สถานะ', 'ครั้งที่ตรวจ', 'เวลาส่ง', 'คะแนนที่ได้', 'คะแนนเต็ม', 'ข้อเสนอแนะ']

    def _to_export_row(item):
        st = item['student']
        act = item['activity']
        sub = item['submission']
        sub_time = timezone.localtime(sub.submitted_at).strftime('%Y-%m-%d %H:%M') if sub and sub.submitted_at else '-'
        sc_got = f'{sub.score_awarded:g}' if sub and sub.score_awarded is not None else '-'
        round_str = f'ครั้งที่ {item["graded_round_no"]}' if item.get('graded_round_no') else f'รอตรวจ (รอบถัดไป: ครั้งที่ {item["activity_next_round"]})'
        fb = sub.feedback if sub else ''
        return [
            st.room_display,
            st.class_number,
            st.student_id or st.username,
            st.get_full_name(),
            act.score_period.name if act.score_period else '-',
            act.title,
            item['status_label'],
            round_str,
            sub_time,
            sc_got,
            f'{act.max_score:g}',
            fb,
        ]

    room_tag = fdata['room_filter'].replace(':', '_')
    if fmt == 'csv':
        response = HttpResponse(content_type='text/csv; charset=utf-8-sig')
        response['Content-Disposition'] = f'attachment; filename="COMSC4_Submissions_{room_tag}.csv"'
        response.write('\ufeff')
        writer = csv.writer(response)
        writer.writerow(headers)
        for item in rows:
            writer.writerow(_to_export_row(item))
        return response

    sheets = []
    if fdata['room_filter'] in ('all', '') or fdata['room_filter'].startswith('grade:'):
        all_export = [_to_export_row(it) for it in rows]
        sheets.append(('สรุปรวมทั้งหมด', headers, all_export))
        by_room = {}
        for it in rows:
            by_room.setdefault(it['student'].room_display, []).append(_to_export_row(it))
        for r_name, r_rows in by_room.items():
            sheets.append((r_name, headers, r_rows))
    else:
        sheets.append((fdata['room_filter_label'], headers, [_to_export_row(it) for it in rows]))

    wb = build_workbook(sheets)
    return workbook_response(wb, f'COMSC4_Submissions_{room_tag}.xlsx')


def _serialize_student_seat_card(st, online_map, material_map, att_rec=None):
    m = material_map.get(st.id)
    sess_obj = online_map.get(st.id)
    online_info = None
    if sess_obj:
        online_info = {
            'ip': sess_obj.ip_address or '-',
            'device': sess_obj.device_info or '-',
            'login_at': sess_obj.created_at.strftime('%H:%M:%S'),
            'last_active': sess_obj.last_active.strftime('%H:%M:%S'),
        }
    return {
        'id': st.id,
        'student_id': st.student_id or st.username,
        'name': st.get_full_name(),
        'first_name': st.first_name or st.username,
        'class_number': st.class_number,
        'avatar': st.avatar_url,
        'initial': st.avatar_initial,
        'total_score': round(float(st.total_score or 0.0), 2),
        'is_online': bool(sess_obj),
        'online_info': online_info,
        'is_checked_in': bool(att_rec),
        'has_book': bool(m and m.has_book),
        'has_notebook': bool(m and m.has_notebook),
        'note': (m.note if m else ''),
    }


ATTENDANCE_REOPEN_WINDOW_MINUTES = 50


def _fmt_local_time(dt):
    if not dt:
        return '-'
    return (timezone.localtime(dt) if timezone.is_aware(dt) else dt).strftime('%H:%M:%S')


def _fmt_thai_be_date_time(dt):
    if not dt:
        return '-', '-'
    local_dt = timezone.localtime(dt) if timezone.is_aware(dt) else dt
    be_year = local_dt.year + 543 if local_dt.year < 2400 else local_dt.year
    return f'{local_dt.day:02d}/{local_dt.month:02d}/{be_year}', local_dt.strftime('%H:%M:%S')


def _get_classroom_day_sessions_qs(classroom, check_date=None, cur_yr=None, cur_sem=None):
    yr = cur_yr or get_current_academic_year()
    sem = cur_sem or get_current_semester()
    cdate = check_date or timezone.localdate()
    tz = timezone.get_current_timezone()
    day_start = timezone.make_aware(datetime.combine(cdate, datetime.min.time()), tz)
    day_end = day_start + timedelta(days=1)
    return (
        AttendanceSession.objects.filter(academic_year=yr, semester=sem, classroom=classroom)
        .filter(
            Q(summarized_at__gte=day_start, summarized_at__lt=day_end)
            | Q(opened_at__gte=day_start, opened_at__lt=day_end)
            | Q(created_at__gte=day_start, created_at__lt=day_end)
        )
        .annotate(eff_open_dt=Coalesce('opened_at', 'created_at', 'summarized_at'))
        .order_by('-eff_open_dt', '-id')
    )


def _find_recent_reopenable_session(classroom, check_date=None, now=None, cur_yr=None, cur_sem=None):
    """
    ตรวจว่าห้องเรียนนี้มีการเปิดเช็คชื่อในวันเดียวกันไปเมื่อไม่ถึง 50 นาทีหรือไม่
    หากระยะเวลาห่างกันไม่ถึง 50 นาที ให้คืนรอบเดิมในวันนั้นมาเปิดใช้งานต่อแทนการสร้างใหม่
    """
    cdate = check_date or timezone.localdate()
    now_dt = now or timezone.now()
    latest = (
        _get_classroom_day_sessions_qs(classroom, check_date=cdate, cur_yr=cur_yr, cur_sem=cur_sem)
        .filter(Q(opened_at__isnull=False) | Q(is_summarized=True))
        .first()
    )
    if not latest:
        return None
    ref_dt = latest.opened_at or latest.created_at or latest.summarized_at
    if not ref_dt:
        return None
    diff_sec = (now_dt - ref_dt).total_seconds()
    if diff_sec < ATTENDANCE_REOPEN_WINDOW_MINUTES * 60:
        return latest
    return None


def _attach_unlinked_attendance_items_to_session(classroom, sess, check_date=None):
    """ผูกรายการเช็คหนังสือ/สมุดและคะแนนเช็คชื่อในวันเดียวกันที่ยังไม่ผูก session เข้ากับรอบนี้"""
    if not sess or not classroom:
        return
    cur_yr = sess.academic_year or get_current_academic_year()
    cdate = check_date or timezone.localdate()
    unlinked_mats = list(
        StudentMaterialCheck.objects.filter(
            academic_year=cur_yr,
            classroom=classroom,
            check_date=cdate,
            session__isnull=True,
            is_summarized=False,
        )
    )
    if unlinked_mats:
        mat_log_ids = []
        for m in unlinked_mats:
            if m.book_score_log_id:
                mat_log_ids.append(m.book_score_log_id)
            if m.notebook_score_log_id:
                mat_log_ids.append(m.notebook_score_log_id)
        if mat_log_ids:
            ScoreLog.objects.filter(pk__in=mat_log_ids, attendance_session__isnull=True).update(
                attendance_session=sess
            )
        StudentMaterialCheck.objects.filter(pk__in=[m.id for m in unlinked_mats]).update(session=sess)

    batch_prefix = f'ATT{classroom.code}_{cdate.strftime("%Y%m%d")}_'
    ScoreLog.objects.filter(
        academic_year=cur_yr,
        attendance_session__isnull=True,
    ).filter(
        Q(source_module='attendance', reason__contains=f'[BATCH:{batch_prefix}')
        | Q(
            source_module='manual',
            student__room_code=classroom.code,
            reason__contains=f'(ให้จากแผนผังที่นั่ง {classroom.name} วันที่ {cdate.strftime("%d/%m/%Y")})',
        )
    ).update(attendance_session=sess)


def _sync_and_summarize_attendance_session(classroom, sess, check_date=None, user=None, finalize=True):
    """บันทึกสถานะลงทะเบียน/สมุด-หนังสือลงในรอบเช็คชื่อ พร้อมอัปเดตตัวเลขสรุป [ลงทะเบียน] [ขาด] [ทั้งหมด]"""
    cur_yr = sess.academic_year or get_current_academic_year()
    cdate = check_date or timezone.localdate()
    students = list(
        get_active_students_qs(cur_yr, room_code=classroom.code).order_by('class_number', 'student_id')
    )

    _attach_unlinked_attendance_items_to_session(classroom, sess, check_date=cdate)

    if finalize:
        StudentMaterialCheck.objects.filter(session=sess).update(is_summarized=True)

    existing_records = {r.student_id: r for r in sess.records.all()}
    explicit_absent_ids = {
        sid for sid, rec in existing_records.items() if rec.status == AttendanceRecord.STATUS_ABSENT
    }

    if finalize and (not sess.is_summarized or sess.is_open):
        online_ids = set(
            UserSession.objects.filter(
                user__role=User.ROLE_STUDENT,
                user__academic_year=cur_yr,
                user__is_active=True,
                user__room_code=classroom.code,
                is_active=True,
            ).values_list('user_id', flat=True)
        )
        mat_map = {
            m.student_id: m
            for m in StudentMaterialCheck.objects.filter(session=sess)
            if (m.has_book or m.has_notebook)
        }
        for st in students:
            if st.id in existing_records or st.id in explicit_absent_ids:
                continue
            if st.id in online_ids or st.id in mat_map:
                assigned_rc = classroom.get_seat_for_class_number(st.class_number)
                mat_item = mat_map.get(st.id)
                sr = (mat_item.seat_row if mat_item and mat_item.seat_row else 0) or (assigned_rc[0] if assigned_rc else 1)
                sc = (mat_item.seat_col if mat_item and mat_item.seat_col else 0) or (assigned_rc[1] if assigned_rc else 1)
                AttendanceRecord.objects.create(
                    session=sess,
                    student=st,
                    seat_row=sr,
                    seat_col=sc,
                    status=AttendanceRecord.STATUS_PRESENT,
                )

    reg_cnt = sess.records.exclude(status=AttendanceRecord.STATUS_ABSENT).count()
    total_cnt = len(students)
    abs_cnt = max(0, total_cnt - reg_cnt)

    sess.registered_count_snapshot = reg_cnt
    sess.absent_count_snapshot = abs_cnt
    sess.total_students_snapshot = total_cnt
    if finalize:
        sess.is_open = False
        sess.is_summarized = True
        sess.summarized_at = timezone.now()
    sess.save()
    return sess


def _build_classroom_seating_snapshot(classroom, current_session=None, check_date=None, override_lab_room=None):
    """สร้างข้อมูลแผนผังที่นั่ง สถานะ Login สด รายชื่อขาด/ไม่ลงทะเบียน และคะแนนย้อนหลังประจำวันของห้องเรียน"""
    cur_yr = get_current_academic_year()
    cdate = check_date or timezone.localdate()
    students = list(
        get_active_students_qs(cur_yr, room_code=classroom.code).order_by('class_number', 'student_id')
    )
    students_by_no = {int(st.class_number): st for st in students if st.class_number}

    active_sess = current_session if (current_session and current_session.classroom_id == classroom.id) else None
    unsummarized_checks_qs = StudentMaterialCheck.objects.filter(
        academic_year=cur_yr, classroom=classroom, check_date=cdate,
        session__isnull=True, is_summarized=False,
    )
    has_summarized_today = (
        _get_classroom_day_sessions_qs(classroom, check_date=cdate, cur_yr=cur_yr)
        .filter(is_summarized=True)
        .exists()
    )
    is_reset_screen = bool(active_sess is None and has_summarized_today and not unsummarized_checks_qs.exists())

    online_map = {}
    material_map = {}
    att_by_seat = {}
    att_by_student = {}
    explicit_absent_ids = set()

    if not is_reset_screen:
        show_live_online = True
        if active_sess is not None and not active_sess.is_open:
            show_live_online = False

        if show_live_online:
            for sess_obj in (
                UserSession.objects.filter(
                    user__role=User.ROLE_STUDENT, user__academic_year=cur_yr, user__is_active=True,
                    user__room_code=classroom.code, is_active=True
                )
                .select_related('user')
                .order_by('-last_active')
            ):
                online_map.setdefault(sess_obj.user_id, sess_obj)

        if active_sess is not None:
            if not active_sess.is_summarized:
                for m in unsummarized_checks_qs:
                    material_map[m.student_id] = m
            for m in StudentMaterialCheck.objects.filter(classroom=classroom, session=active_sess):
                material_map[m.student_id] = m
            for r in active_sess.records.select_related('student'):
                if r.status == AttendanceRecord.STATUS_ABSENT:
                    explicit_absent_ids.add(r.student_id)
                else:
                    att_by_seat[f'{r.seat_row}_{r.seat_col}'] = r
                    att_by_student[r.student_id] = r
        else:
            for m in unsummarized_checks_qs:
                material_map[m.student_id] = m

    valid_class_nos = {int(st.class_number) for st in students if st.class_number}
    if override_lab_room is not None:
        disabled_seats = override_lab_room.get_disabled_seats_set()
        custom_labels = override_lab_room.get_machine_labels_dict()
        seat_rows = int(override_lab_room.seat_rows or classroom.get_effective_rows())
        seat_cols = int(override_lab_room.seat_cols or classroom.get_effective_cols())
    else:
        disabled_seats = classroom.get_disabled_seats_set()
        custom_labels = classroom.get_custom_labels_dict()
        seat_rows = classroom.get_effective_rows()
        seat_cols = classroom.get_effective_cols()
    seat_numbers = classroom.get_seat_numbers_dict(valid_class_numbers=valid_class_nos)

    is_self_seat = bool(active_sess.self_seat_mode if active_sess else classroom.self_seat_mode)
    conflict_by_label = {}
    conflict_by_seat = {}
    if active_sess is not None and not is_reset_screen:
        label_groups = {}
        for r in active_sess.records.select_related('student'):
            if r.status == AttendanceRecord.STATUS_ABSENT:
                continue
            lbl = (r.self_seat_label or '').strip()
            if lbl:
                label_groups.setdefault(lbl, []).append(r)
        for lbl, recs in label_groups.items():
            if len(recs) > 1:
                items = [
                    {
                        'id': rec.student_id,
                        'class_number': rec.student.class_number,
                        'name': rec.student.get_full_name(),
                        'checked_at': _fmt_local_time(rec.checked_at),
                    }
                    for rec in sorted(recs, key=lambda x: x.checked_at)
                ]
                conflict_by_label[lbl] = items
                for rec in recs:
                    conflict_by_seat[f'{rec.seat_row}_{rec.seat_col}'] = items

    seats_data = {}
    for r in range(1, seat_rows + 1):
        for c in range(1, seat_cols + 1):
            key = f'{r}_{c}'
            assigned_no = seat_numbers.get(key)
            att_rec = att_by_seat.get(key)
            if is_self_seat or active_sess is None:
                st = att_rec.student if att_rec else None
            else:
                st = att_rec.student if att_rec else (students_by_no.get(assigned_no) if assigned_no else None)
            seats_data[key] = {
                'seat_key': key,
                'row': r,
                'col': c,
                'disabled': key in disabled_seats,
                'label': custom_labels.get(key, f'แถว {r}, ที่ {c}'),
                'custom_label': custom_labels.get(key, ''),
                'assigned_number': assigned_no,
                'attendance_record_id': att_rec.id if att_rec else None,
                'conflict_students': conflict_by_seat.get(key, []),
                'student': _serialize_student_seat_card(st, online_map, material_map, att_rec=att_rec) if st else None,
            }

    online_students = []
    absent_students = []
    registered_students = []
    for st in students:
        att_r = att_by_student.get(st.id)
        sess_obj = online_map.get(st.id)
        mat_obj = material_map.get(st.id)
        has_mat = bool(mat_obj and (mat_obj.has_book or mat_obj.has_notebook))
        assigned_rc = classroom.get_seat_for_class_number(st.class_number)
        sr = att_r.seat_row if att_r else (assigned_rc[0] if assigned_rc else 0)
        sc = att_r.seat_col if att_r else (assigned_rc[1] if assigned_rc else 0)
        if sess_obj:
            item = _serialize_student_seat_card(st, online_map, material_map, att_rec=att_r)
            item['seat_row'] = sr
            item['seat_col'] = sc
            online_students.append(item)
        if st.id not in explicit_absent_ids and (att_r or sess_obj or has_mat):
            reg_dt = att_r.checked_at if att_r else (sess_obj.created_at if sess_obj else mat_obj.updated_at)
            reg_source = 'checkin' if att_r else ('login' if sess_obj else 'material')
            registered_students.append({
                'id': st.id,
                'class_number': st.class_number,
                'student_id': st.student_id or st.username,
                'name': st.get_full_name(),
                'first_name': st.first_name or st.username,
                'seat_row': sr,
                'seat_col': sc,
                'total_score': round(float(st.total_score or 0.0), 2),
                'registered_at': _fmt_local_time(reg_dt),
                'registered_ts': reg_dt.timestamp(),
                'reg_source': reg_source,
                'has_book': bool(mat_obj and mat_obj.has_book),
                'has_notebook': bool(mat_obj and mat_obj.has_notebook),
            })
        else:
            absent_students.append({
                'id': st.id,
                'class_number': st.class_number,
                'student_id': st.student_id or st.username,
                'name': st.get_full_name(),
                'first_name': st.first_name or st.username,
                'seat_row': sr,
                'seat_col': sc,
                'total_score': round(float(st.total_score or 0.0), 2),
            })

    registered_students.sort(key=lambda x: (x['registered_ts'], x['class_number'], x['id']))

    batch_prefix = f'ATT{classroom.code}_{cdate.strftime("%Y%m%d")}_'
    batch_logs = list(
        ScoreLog.objects.filter(
            academic_year=cur_yr,
            student__room_code=classroom.code,
            source_module='attendance',
            reason__contains=f'[BATCH:{batch_prefix}',
        )
        .select_related('student')
        .order_by('-created_at', 'student__class_number')
    )
    batches_map = {}
    batch_order = []
    for log in batch_logs:
        m_batch = re.search(r'\[BATCH:([^\]]+)\]', log.reason or '')
        if not m_batch:
            continue
        bid = m_batch.group(1)
        if bid not in batches_map:
            clean_label = re.sub(r'\s*\[BATCH:[^\]]+\]', '', log.reason or '').strip()
            batches_map[bid] = {
                'batch_id': bid,
                'label': clean_label,
                'points': round(float(log.points), 2),
                'student_count': 0,
                'students': [],
                'created_at': _fmt_local_time(log.created_at),
                '_seen_ids': set(),
            }
            batch_order.append(bid)
        b_entry = batches_map[bid]
        s = log.student
        if s.id not in b_entry['_seen_ids']:
            b_entry['_seen_ids'].add(s.id)
            b_entry['students'].append({
                'id': s.id,
                'class_number': s.class_number,
                'student_id': s.student_id or s.username,
                'first_name': s.first_name or s.username,
                'last_name': s.last_name or '',
                'name': s.get_full_name(),
                'points': round(float(log.points), 2),
            })
            b_entry['student_count'] += 1

    recent_score_batches = []
    for bid in batch_order:
        b = batches_map[bid]
        b.pop('_seen_ids', None)
        b['students'].sort(key=lambda x: (int(x.get('class_number') or 9999), x['id']))
        recent_score_batches.append(b)

    book_count = sum(1 for st in students if material_map.get(st.id) and material_map[st.id].has_book)
    notebook_count = sum(1 for st in students if material_map.get(st.id) and material_map[st.id].has_notebook)

    return {
        'classroom_id': classroom.id,
        'classroom_code': classroom.code,
        'classroom_name': classroom.name,
        'lab_room_id': classroom.lab_room_id,
        'lab_room_name': classroom.lab_room.name if classroom.lab_room_id else '',
        'check_date': cdate.isoformat(),
        'board_position': (override_lab_room.board_position if override_lab_room is not None else classroom.get_effective_board_position()),
        'session_is_open': bool(active_sess and active_sess.is_open),
        'session_elapsed_seconds': active_sess.elapsed_seconds if (active_sess and active_sess.is_open) else 0,
        'self_seat_mode': is_self_seat,
        'seat_conflicts': [
            {'seat_label': lbl, 'students': items}
            for lbl, items in sorted(conflict_by_label.items())
        ],
        'seats': seats_data,
        'online_students': online_students,
        'absent_students': absent_students,
        'registered_students': registered_students,
        'recent_score_batches': recent_score_batches,
        'summary': {
            'total_students': len(students),
            'online_count': len(online_students),
            'checked_in_count': len(att_by_student),
            'absent_count': len(absent_students),
            'registered_count': len(registered_students),
            'book_count': book_count,
            'notebook_count': notebook_count,
        },
    }


@teacher_required
def teacher_attendance_view(request):
    """ฝั่งครู: จัดการแผนผังห้องกลาง (134, 135, 136...), ผูกห้องเรียนกับแผนผังห้อง, จัดที่นั่งรายห้อง และเช็คหนังสือ/สมุด"""
    auto_close_expired_attendance_sessions()
    if LabRoomLayout.objects.count() == 0:
        ensure_default_lab_rooms()
    classrooms = get_semester_classrooms(get_current_semester()).select_related('lab_room')
    lab_rooms = LabRoomLayout.objects.all()
    check_date = _parse_check_date(request.GET.get('check_date') or request.POST.get('check_date'))
    check_date_str = check_date.isoformat()

    if request.method == 'POST':
        action = request.POST.get('action')
        sess_id = request.POST.get('session_id') or ''
        cid = request.POST.get('classroom_id') or ''
        tab = request.POST.get('tab') or ''
        lab_id = request.POST.get('lab_room_id') or ''
        qs_parts = []
        if sess_id:
            qs_parts.append(f'session_id={sess_id}')
        elif cid:
            qs_parts.append(f'classroom_id={cid}')
        if check_date_str:
            qs_parts.append(f'check_date={check_date_str}')
        if tab:
            qs_parts.append(f'tab={tab}')
        if lab_id and tab == 'lab':
            qs_parts.append(f'lab_room_id={lab_id}')
        redir_qs = ('?' + '&'.join(qs_parts)) if qs_parts else ''

        if action == 'create_session':
            room = get_object_or_404(Classroom, pk=request.POST.get('classroom_id'))
            cur_yr_post = get_current_academic_year()
            cur_sem_post = get_current_semester()
            now_dt = timezone.now()
            today_date = timezone.localdate(now_dt)
            recent_sess = _find_recent_reopenable_session(room, check_date=today_date, now=now_dt, cur_yr=cur_yr_post, cur_sem=cur_sem_post)
            allow_multi = bool(SystemSetting.get().allow_multi_room_attendance)
            req_auto_close = _safe_int(request.POST.get('auto_close_minutes'), 0, min_val=0, max_val=240)
            if recent_sess is not None:
                if allow_multi:
                    AttendanceSession.objects.filter(classroom=room, semester=cur_sem_post, is_open=True).exclude(pk=recent_sess.pk).update(is_open=False)
                else:
                    AttendanceSession.objects.filter(academic_year=cur_yr_post, semester=cur_sem_post, is_open=True).exclude(pk=recent_sess.pk).update(is_open=False)
                recent_sess.is_open = True
                recent_sess.opened_at = now_dt
                recent_sess.auto_close_minutes = req_auto_close
                recent_sess.save(update_fields=['is_open', 'opened_at', 'auto_close_minutes'])
                _attach_unlinked_attendance_items_to_session(room, recent_sess, check_date=today_date)
                d_str, t_str = _fmt_thai_be_date_time(
                    recent_sess.summarized_at or recent_sess.opened_at or recent_sess.created_at
                )
                messages.info(
                    request,
                    f'ห้อง {room.name} มีประวัติการเช็คชื่อเมื่อ {d_str} {t_str}น. '
                    f'ระบบจึงนำประวัติเดิมในวันนั้นมาเปิดใช้งานต่อ'
                )
                return redirect(f'/teacher/attendance/?session_id={recent_sess.id}&classroom_id={room.id}&check_date={today_date.isoformat()}')

            code = (request.POST.get('check_in_code') or f'DS{random.randint(1000, 9999)}').strip().upper()
            if allow_multi:
                AttendanceSession.objects.filter(classroom=room, semester=cur_sem_post, is_open=True).update(is_open=False)
            else:
                AttendanceSession.objects.filter(academic_year=cur_yr_post, semester=cur_sem_post, is_open=True).update(is_open=False)
            use_ip = (request.POST.get('use_ip_restriction') or '1').strip() != '0'
            allowed_ip_val = (request.POST.get('allowed_ip_prefix') or '').strip() if use_ip else ''
            sess = AttendanceSession.objects.create(
                classroom=room,
                title=(request.POST.get('title') or f'คาบเรียน {room.name}').strip(),
                academic_year=cur_yr_post,
                semester=cur_sem_post,
                check_in_code=code,
                allowed_ip_prefix=allowed_ip_val,
                attendance_points=_safe_float(request.POST.get('attendance_points'), 1.0, min_val=0.0),
                is_open=True,
                self_seat_mode=room.self_seat_mode,
                opened_at=now_dt,
                auto_close_minutes=req_auto_close,
                created_by=request.user,
            )
            _attach_unlinked_attendance_items_to_session(room, sess, check_date=today_date)
            messages.success(request, f'เปิดเช็คชื่อห้อง {room.name} เรียบร้อยแล้ว')
            return redirect(f'/teacher/attendance/?session_id={sess.id}&classroom_id={room.id}&check_date={today_date.isoformat()}')
        elif action == 'toggle_self_seat_mode':
            room = get_object_or_404(Classroom, pk=request.POST.get('classroom_id'))
            room.self_seat_mode = not room.self_seat_mode
            room.save(update_fields=['self_seat_mode'])
            raw_sess_id = (request.POST.get('session_id') or '').strip()
            if raw_sess_id.isdigit():
                AttendanceSession.objects.filter(pk=int(raw_sess_id), classroom=room).update(self_seat_mode=room.self_seat_mode)
            else:
                AttendanceSession.objects.filter(classroom=room, semester=get_current_semester(), is_open=True).update(self_seat_mode=room.self_seat_mode)
            redir_parts = [f'classroom_id={room.id}']
            if raw_sess_id.isdigit():
                redir_parts.append(f'session_id={raw_sess_id}')
            if check_date_str:
                redir_parts.append(f'check_date={check_date_str}')
            return redirect('/teacher/attendance/?' + '&'.join(redir_parts))
        elif action == 'toggle_session':
            sess = get_object_or_404(AttendanceSession.objects.select_related('classroom'), pk=request.POST.get('session_id'))
            sess.is_open = not sess.is_open
            if sess.is_open:
                if SystemSetting.get().allow_multi_room_attendance:
                    AttendanceSession.objects.filter(classroom=sess.classroom, semester=sess.semester, is_open=True).exclude(pk=sess.pk).update(is_open=False)
                else:
                    AttendanceSession.objects.filter(academic_year=sess.academic_year, semester=sess.semester, is_open=True).exclude(pk=sess.pk).update(is_open=False)
                sess.opened_at = timezone.now()
                sess.auto_close_minutes = 0
                sess.save(update_fields=['is_open', 'opened_at', 'auto_close_minutes'])
                messages.success(request, f'เปิดเช็คชื่อห้อง {sess.classroom.name} เรียบร้อยแล้ว')
            else:
                sess.save(update_fields=['is_open'])
                messages.info(request, f'ปิดเช็คชื่อห้อง {sess.classroom.name} เรียบร้อยแล้ว')
            side_q = f'&side_tab={request.POST.get("side_tab")}' if request.POST.get('side_tab') else ''
            if sess.is_open:
                return redirect(f'/teacher/attendance/?session_id={sess.id}&classroom_id={sess.classroom_id}&check_date={check_date_str}{side_q}')
            return redirect(f'/teacher/attendance/?classroom_id={sess.classroom_id}&check_date={check_date_str}{side_q}')
        elif action == 'rename_session':
            sess = get_object_or_404(AttendanceSession.objects.select_related('classroom'), pk=request.POST.get('session_id'))
            new_title = (request.POST.get('title') or '').strip()[:150]
            if new_title:
                sess.title = new_title
                sess.save(update_fields=['title'])
                messages.success(request, f'แก้ไขหัวข้อคาบเรียนเป็น "{new_title}" เรียบร้อยแล้ว')
            redir_parts = [f'classroom_id={sess.classroom_id}']
            if check_date_str:
                redir_parts.append(f'check_date={check_date_str}')
            redir_parts.append('side_tab=history')
            return redirect('/teacher/attendance/?' + '&'.join(redir_parts))
        elif action == 'summarize_all_sessions':
            cur_yr_post = get_current_academic_year()
            cur_sem_post = get_current_semester()
            unsummarized_qs = AttendanceSession.objects.filter(
                academic_year=cur_yr_post, semester=cur_sem_post, is_summarized=False
            ).select_related('classroom')
            open_qs = AttendanceSession.objects.filter(
                academic_year=cur_yr_post, semester=cur_sem_post, is_open=True
            ).select_related('classroom')
            target_sessions = {s.id: s for s in unsummarized_qs}
            for s in open_qs:
                target_sessions[s.id] = s
            saved_cnt = 0
            for s in target_sessions.values():
                loc_dt = timezone.localtime(s.opened_at or s.created_at) if timezone.is_aware(s.opened_at or s.created_at) else (s.opened_at or s.created_at)
                _sync_and_summarize_attendance_session(
                    s.classroom, s, check_date=loc_dt.date(), user=request.user, finalize=True
                )
                saved_cnt += 1
            messages.success(request, f'บันทึกประวัติทั้งหมด {saved_cnt} คาบเรียนเรียบร้อยแล้ว')
            redir_parts = []
            if cid:
                redir_parts.append(f'classroom_id={cid}')
            if check_date_str:
                redir_parts.append(f'check_date={check_date_str}')
            redir_parts.append('side_tab=history')
            return redirect('/teacher/attendance/?' + '&'.join(redir_parts))
        elif action == 'delete_session':
            sess = get_object_or_404(AttendanceSession.objects.select_related('classroom'), pk=request.POST.get('session_id'))
            room_name = sess.classroom.name
            target_cid = cid or str(sess.classroom_id)
            ref_dt = sess.summarized_at or sess.opened_at or sess.created_at
            d_str, t_str = _fmt_thai_be_date_time(ref_dt)
            try:
                deleted_logs_cnt, _ = delete_attendance_session_and_recalculate(sess)
                score_note = f' และลบคะแนนที่เกี่ยวข้อง {deleted_logs_cnt} รายการ' if deleted_logs_cnt else ''
                messages.success(
                    request,
                    f'ลบประวัติการเช็คชื่อ {d_str} {t_str}น. {room_name}{score_note} เรียบร้อยแล้ว'
                )
            except ValueError as ex:
                messages.error(request, str(ex))
            redir_parts = []
            if target_cid:
                redir_parts.append(f'classroom_id={target_cid}')
            if check_date_str:
                redir_parts.append(f'check_date={check_date_str}')
            side_tab_val = (request.POST.get('side_tab') or 'history').strip()
            if side_tab_val:
                redir_parts.append(f'side_tab={side_tab_val}')
            return redirect('/teacher/attendance/' + (('?' + '&'.join(redir_parts)) if redir_parts else ''))
        elif action == 'summarize_session':
            cur_yr_post = get_current_academic_year()
            cur_sem_post = get_current_semester()
            raw_sess_id = (request.POST.get('session_id') or '').strip()
            sess = (
                AttendanceSession.objects.select_related('classroom').filter(pk=int(raw_sess_id)).first()
                if raw_sess_id.isdigit() else None
            )
            room = sess.classroom if sess else get_object_or_404(Classroom, pk=request.POST.get('classroom_id'))
            if sess is None:
                sess = (
                    AttendanceSession.objects.filter(academic_year=cur_yr_post, semester=cur_sem_post, classroom=room, is_open=True)
                    .order_by('-opened_at', '-created_at', '-id')
                    .first()
                )
            if sess is None:
                recent_sess = _find_recent_reopenable_session(room, check_date=check_date, cur_yr=cur_yr_post)
                has_unsummarized = StudentMaterialCheck.objects.filter(
                    academic_year=cur_yr_post, semester=cur_sem_post, classroom=room, check_date=check_date,
                    session__isnull=True, is_summarized=False,
                ).exists()
                if recent_sess is not None:
                    if not has_unsummarized:
                        d_str, t_str = _fmt_thai_be_date_time(
                            recent_sess.summarized_at or recent_sess.opened_at or recent_sess.created_at
                        )
                        messages.info(
                            request,
                            f'ห้อง {room.name} เช็คชื่อไปแล้วเมื่อ {d_str} {t_str}น. '
                            f'ระบบจึงเปิดประวัติเดิมขึ้นมาแก้ไข/ปรับปรุง'
                        )
                        return redirect(f'/teacher/attendance/?session_id={recent_sess.id}&classroom_id={room.id}&check_date={check_date_str}')
                    sess = recent_sess
                else:
                    sess = AttendanceSession.objects.create(
                        classroom=room,
                        title=f'คาบเรียน {room.name}',
                        academic_year=cur_yr_post,
                        semester=cur_sem_post,
                        check_in_code=f'DS{random.randint(1000, 9999)}',
                        attendance_points=1.0,
                        is_open=False,
                        created_by=request.user,
                    )

            _sync_and_summarize_attendance_session(room, sess, check_date=check_date, user=request.user, finalize=True)
            raw_pending_groups = (request.POST.get('pending_score_groups_json') or '').strip()
            if raw_pending_groups:
                try:
                    pending_groups = json.loads(raw_pending_groups)
                except Exception:
                    pending_groups = []
                if isinstance(pending_groups, list):
                    for grp_item in pending_groups:
                        if not isinstance(grp_item, dict):
                            continue
                        raw_ids = grp_item.get('student_ids') or []
                        parsed_ids = [int(x) for x in raw_ids if str(x).isdigit()]
                        if not parsed_ids:
                            continue
                        targets = list(
                            User.objects.filter(role=User.ROLE_STUDENT, room_code=room.code, pk__in=parsed_ids)
                            .order_by('class_number', 'student_id')
                        )
                        if not targets:
                            continue
                        sess_sem = (getattr(sess, 'semester', '') or get_current_semester()).strip() or '2'
                        rule_id = str(grp_item.get('rule_id') or '').strip()
                        rule = ScoreRule.objects.filter(pk=int(rule_id), semester=sess_sem, is_active=True).first() if rule_id.isdigit() else None
                        custom_reason = str(grp_item.get('reason') or grp_item.get('title') or '').strip()
                        if rule is not None:
                            pts = rule.signed_points
                            label = custom_reason or rule.name
                        else:
                            try:
                                pts = float(grp_item.get('points', -1.0))
                            except (TypeError, ValueError):
                                pts = -1.0
                            if pts == 0:
                                continue
                            label = custom_reason or f'พิจารณาคะแนน ({len(targets)} คน)'
                        batch_id = f'ATT{room.code}_{check_date.strftime("%Y%m%d")}_{uuid.uuid4().hex[:6].upper()}'
                        apply_to_group = bool(grp_item.get('apply_to_group'))
                        group_act_id = str(grp_item.get('group_activity_id') or '').strip() or None
                        entries, _, _, _ = _build_attendance_batch_entries(
                            room, targets, pts, label, apply_to_group, group_act_id, check_date, batch_id,
                        )
                        if pts < 0:
                            AttendanceRecord.objects.filter(session=sess, student__in=targets).update(
                                status=AttendanceRecord.STATUS_LATE
                            )
                        for ent in entries:
                            ScoreLog.objects.create(
                                student=ent['student'],
                                rule=rule,
                                attendance_session=sess,
                                academic_year=cur_yr_post,
                                semester=sess_sem,
                                points=pts,
                                reason=ent['reason'],
                                source_module='attendance',
                                awarded_by=request.user,
                            )
            save_user_ui_preferences(request.user, {
                'att_include_material_fail': False,
                'att_include_last_x': False,
                'att_include_absent': False,
            })
            d_str, t_str = _fmt_thai_be_date_time(sess.summarized_at or sess.created_at)
            messages.success(
                request,
                f'บันทึกคาบสอน {room.name} ({d_str} {t_str}) '
                f'[{sess.registered_count_snapshot}] [{sess.absent_count_snapshot}] [{sess.total_students_snapshot}] '
                f'และรีเซ็ตหน้าจอกลับเป็นค่าเริ่มต้นเรียบร้อยแล้ว'
            )
            redir_params = f'?classroom_id={room.id}'
            if check_date_str:
                redir_params += f'&check_date={check_date_str}'
            return redirect(f'/teacher/attendance/{redir_params}')
        elif action == 'assign_classroom_lab_room':
            room = get_object_or_404(Classroom, pk=request.POST.get('classroom_id'))
            lab = get_object_or_404(LabRoomLayout, pk=request.POST.get('lab_room_id'))
            room.lab_room = lab
            room.seat_rows = lab.seat_rows
            room.seat_cols = lab.seat_cols
            room.board_position = lab.board_position
            room.save(update_fields=['lab_room', 'seat_rows', 'seat_cols', 'board_position'])
            messages.success(
                request,
                f'กำหนดให้ {room.name} ใช้แผนผัง "{lab.name}" ({lab.seat_rows}×{lab.seat_cols}) เรียบร้อยแล้ว'
            )
            return redirect(f'/teacher/attendance/{redir_qs}')
        elif action == 'bulk_assign_classroom_lab_rooms':
            lab_map = {str(l.id): l for l in LabRoomLayout.objects.all()}
            updated_count = 0
            for room in classrooms:
                raw_lab_id = (request.POST.get(f'class_lab_{room.id}') or '').strip()
                if raw_lab_id in lab_map:
                    lab = lab_map[raw_lab_id]
                    if (
                        room.lab_room_id != lab.id
                        or room.seat_rows != lab.seat_rows
                        or room.seat_cols != lab.seat_cols
                        or room.board_position != lab.board_position
                    ):
                        room.lab_room = lab
                        room.seat_rows = lab.seat_rows
                        room.seat_cols = lab.seat_cols
                        room.board_position = lab.board_position
                        room.save(update_fields=['lab_room', 'seat_rows', 'seat_cols', 'board_position'])
                        updated_count += 1
            messages.success(
                request,
                f'บันทึกการจับคู่ห้องเรียนกับห้องคอมเรียบร้อยแล้ว (อัปเดต {updated_count} ห้อง)'
                if updated_count else 'บันทึกการจับคู่ห้องเรียนกับห้องคอมเรียบร้อยแล้ว'
            )
            return redirect(f'/teacher/attendance/{redir_qs}')
        elif action == 'create_lab_room':
            lab_name = (request.POST.get('lab_name') or '').strip()
            if not lab_name:
                messages.error(request, 'กรุณาระบุชื่อแผนผังห้อง (เช่น ห้อง 137)')
                return redirect(f'/teacher/attendance/?classroom_id={cid}&tab=lab')
            existing = LabRoomLayout.objects.filter(name=lab_name).first()
            if existing:
                messages.error(request, f'มีแผนผังชื่อ "{lab_name}" อยู่ในระบบแล้ว')
                return redirect(f'/teacher/attendance/?classroom_id={cid}&tab=lab&lab_room_id={existing.id}')
            rows = _safe_int(request.POST.get('seat_rows'), 6, min_val=1, max_val=15)
            cols = _safe_int(request.POST.get('seat_cols'), 7, min_val=1, max_val=15)
            bpos = request.POST.get('board_position') or LabRoomLayout.BOARD_BOTTOM
            if bpos not in (LabRoomLayout.BOARD_BOTTOM, LabRoomLayout.BOARD_TOP):
                bpos = LabRoomLayout.BOARD_BOTTOM
            r_order = 'bottom_to_top' if bpos == LabRoomLayout.BOARD_BOTTOM else 'top_to_bottom'
            num_map = build_auto_seat_numbers(
                rows, cols, list(range(1, rows * cols + 1)), direction='col_front_to_back'
            )
            cfg = {
                'machine_labels': {k: f'{v:02d}' for k, v in num_map.items()},
                'disabled_seats': [],
                'row_order': r_order,
                'auto_direction': 'col_front_to_back',
            }
            new_lab = LabRoomLayout.objects.create(
                name=lab_name[:100],
                seat_rows=rows,
                seat_cols=cols,
                board_position=bpos,
                layout_config=json.dumps(cfg),
            )
            messages.success(request, f'สร้างแผนผัง "{new_lab.name}" ({rows}×{cols}) พร้อมเลขเครื่องแนวตั้งเริ่มต้นเรียบร้อยแล้ว')
            return redirect(f'/teacher/attendance/?classroom_id={cid}&tab=lab&lab_room_id={new_lab.id}')
        elif action == 'save_lab_room_design':
            lab = get_object_or_404(LabRoomLayout, pk=request.POST.get('lab_room_id'))
            new_name = (request.POST.get('lab_name') or '').strip()
            if new_name and new_name != lab.name:
                if LabRoomLayout.objects.filter(name=new_name).exclude(pk=lab.pk).exists():
                    messages.error(request, f'มีแผนผังชื่อ "{new_name}" อยู่ในระบบแล้ว')
                    return redirect(f'/teacher/attendance/?classroom_id={cid}&tab=lab&lab_room_id={lab.id}')
                lab.name = new_name[:100]
            new_rows = _safe_int(request.POST.get('seat_rows'), lab.seat_rows or 6, min_val=1, max_val=15)
            new_cols = _safe_int(request.POST.get('seat_cols'), lab.seat_cols or 7, min_val=1, max_val=15)
            bpos = request.POST.get('board_position') or lab.board_position or LabRoomLayout.BOARD_BOTTOM
            if bpos not in (LabRoomLayout.BOARD_BOTTOM, LabRoomLayout.BOARD_TOP):
                bpos = LabRoomLayout.BOARD_BOTTOM
            lab.seat_rows = new_rows
            lab.seat_cols = new_cols
            lab.board_position = bpos
            ld = lab.get_layout_dict()
            row_order = request.POST.get('row_order') or (
                'bottom_to_top' if bpos == LabRoomLayout.BOARD_BOTTOM else 'top_to_bottom'
            )
            ld['row_order'] = row_order if row_order in ('bottom_to_top', 'top_to_bottom') else 'bottom_to_top'
            auto_dir = (request.POST.get('auto_direction') or '').strip()
            if auto_dir in VALID_AUTO_SEAT_DIRECTIONS:
                ld['auto_direction'] = auto_dir
            machine_prefix = (request.POST.get('machine_prefix') or '').strip()[:8]
            machine_start_raw = (request.POST.get('machine_start') or '1').strip()
            ld['machine_prefix'] = machine_prefix
            ld['machine_start'] = int(machine_start_raw) if machine_start_raw.isdigit() else 1
            if request.POST.get('resize_only') != '1':
                new_disabled = []
                new_labels = {}
                for r in range(1, new_rows + 1):
                    for c in range(1, new_cols + 1):
                        key = f'{r}_{c}'
                        if request.POST.get(f'seat_dis_{key}') == '1':
                            new_disabled.append(key)
                        raw_lbl = (request.POST.get(f'seat_lbl_{key}') or '').strip()
                        if raw_lbl:
                            new_labels[key] = raw_lbl[:30]
                ld['disabled_seats'] = sorted(new_disabled)
                ld['machine_labels'] = new_labels
            lab.layout_config = json.dumps(ld)
            lab.save()
            lab.sync_linked_classrooms()
            messages.success(request, f'บันทึกแผนผัง "{lab.name}" ({lab.seat_rows}×{lab.seat_cols}) เรียบร้อยแล้ว')
            return redirect(f'/teacher/attendance/?classroom_id={cid}&tab=lab&lab_room_id={lab.id}')
        elif action == 'copy_lab_room_layout':
            lab = get_object_or_404(LabRoomLayout, pk=request.POST.get('lab_room_id'))
            src_lab = get_object_or_404(LabRoomLayout, pk=request.POST.get('source_lab_room_id'))
            if lab.pk == src_lab.pk:
                messages.warning(request, 'กรุณาเลือกแผนผังห้องต้นทางอื่นที่ไม่ใช่ห้องปัจจุบัน')
                return redirect(f'/teacher/attendance/?classroom_id={cid}&tab=lab&lab_room_id={lab.id}')
            src_ld = src_lab.get_layout_dict()
            new_ld = dict(src_ld)
            new_ld['disabled_seats'] = sorted([str(x) for x in src_lab.get_disabled_seats_set()])
            new_ld['machine_labels'] = dict(src_lab.get_machine_labels_dict())
            lab.seat_rows = src_lab.seat_rows
            lab.seat_cols = src_lab.seat_cols
            lab.board_position = src_lab.board_position
            lab.layout_config = json.dumps(new_ld)
            lab.save()
            lab.sync_linked_classrooms()
            messages.success(
                request,
                f'คัดลอกแผนผังจาก "{src_lab.name}" มายัง "{lab.name}" ({lab.seat_rows}×{lab.seat_cols}) เรียบร้อยแล้ว'
            )
            return redirect(f'/teacher/attendance/?classroom_id={cid}&tab=lab&lab_room_id={lab.id}')
        elif action == 'quick_toggle_lab_board':
            lab = get_object_or_404(LabRoomLayout, pk=request.POST.get('lab_room_id'))
            new_pos = LabRoomLayout.BOARD_TOP if lab.board_position == LabRoomLayout.BOARD_BOTTOM else LabRoomLayout.BOARD_BOTTOM
            lab.board_position = new_pos
            ld = lab.get_layout_dict()
            ld['row_order'] = 'bottom_to_top' if new_pos == LabRoomLayout.BOARD_BOTTOM else 'top_to_bottom'
            lab.layout_config = json.dumps(ld)
            lab.save()
            lab.sync_linked_classrooms()
            messages.success(request, f'สลับกระดานดำ "{lab.name}" เป็น "{lab.get_board_position_display()}" เรียบร้อยแล้ว')
            return redirect(f'/teacher/attendance/?classroom_id={cid}&tab=lab&lab_room_id={lab.id}')
        elif action == 'delete_lab_room':
            lab = get_object_or_404(LabRoomLayout, pk=request.POST.get('lab_room_id'))
            if LabRoomLayout.objects.count() <= 1:
                messages.error(request, 'ต้องมีแผนผังห้องอย่างน้อย 1 ห้องในระบบ')
                return redirect(f'/teacher/attendance/?classroom_id={cid}&tab=lab&lab_room_id={lab.id}')
            fallback_lab = LabRoomLayout.objects.exclude(pk=lab.pk).order_by('id').first()
            lab.classrooms.update(
                lab_room=fallback_lab,
                seat_rows=fallback_lab.seat_rows,
                seat_cols=fallback_lab.seat_cols,
                board_position=fallback_lab.board_position,
            )
            deleted_name = lab.name
            lab.delete()
            messages.info(request, f'ลบแผนผัง "{deleted_name}" แล้ว (ห้องเรียนที่เคยใช้ถูกย้ายไป "{fallback_lab.name}")')
            return redirect(f'/teacher/attendance/?classroom_id={cid}&tab=lab&lab_room_id={fallback_lab.id}')
        elif action == 'reset_class_seats_to_lab_default':
            room = get_object_or_404(Classroom, pk=request.POST.get('classroom_id'))
            ld = room.get_layout_dict()
            overrides = ld.get('seat_overrides_by_lab')
            if isinstance(overrides, dict) and room.lab_room_id:
                overrides.pop(str(room.lab_room_id), None)
                ld['seat_overrides_by_lab'] = overrides
            ld.pop('seat_numbers', None)
            room.layout_config = json.dumps(ld)
            room.save(update_fields=['layout_config'])
            lab_name = room.lab_room.name if room.lab_room_id else 'ผังหลัก'
            messages.success(request, f'รีเซ็ตที่นั่งห้อง {room.name} ให้ตรงตามเลขเครื่องของ {lab_name} เรียบร้อยแล้ว')
            return redirect(f'/teacher/attendance/{redir_qs}')
        elif action == 'update_classroom_layout':
            room = get_object_or_404(Classroom, pk=request.POST.get('classroom_id'))
            new_rows = _safe_int(request.POST.get('seat_rows'), room.get_effective_rows() or 6, min_val=1, max_val=15)
            new_cols = _safe_int(request.POST.get('seat_cols'), room.get_effective_cols() or 7, min_val=1, max_val=15)
            new_bpos = request.POST.get('board_position', Classroom.BOARD_BOTTOM)
            row_order = request.POST.get('row_order') or (
                'bottom_to_top' if new_bpos == Classroom.BOARD_BOTTOM else 'top_to_bottom'
            )
            disabled_raw = (request.POST.get('disabled_seats_csv') or '').strip()
            disabled_list = [x.strip() for x in disabled_raw.split(',') if x.strip()]
            clean_order = row_order if row_order in ('bottom_to_top', 'top_to_bottom') else 'bottom_to_top'
            if room.lab_room_id:
                lab = room.lab_room
                lab.seat_rows = new_rows
                lab.seat_cols = new_cols
                lab.board_position = new_bpos
                lab_ld = lab.get_layout_dict()
                lab_ld['disabled_seats'] = disabled_list
                lab_ld['row_order'] = clean_order
                lab.layout_config = json.dumps(lab_ld)
                lab.save()
                lab.sync_linked_classrooms()
                room.refresh_from_db()
            else:
                room.seat_rows = new_rows
                room.seat_cols = new_cols
                room.board_position = new_bpos
                layout_dict = room.get_layout_dict()
                layout_dict['disabled_seats'] = disabled_list
                layout_dict['row_order'] = clean_order
                room.layout_config = json.dumps(layout_dict)
                room.save()
            messages.success(
                request,
                f'บันทึกแผนผังห้องเรียน {room.name} ({room.seat_rows} แถว × {room.seat_cols} คอลัมน์, '
                f'ตำแหน่งกระดานดำ: {room.get_board_position_display()}) เรียบร้อยแล้ว'
            )
            return redirect(f'/teacher/attendance/{redir_qs}')
        elif action == 'save_seat_design_bulk':
            room = get_object_or_404(Classroom, pk=request.POST.get('classroom_id'))
            eff_rows = room.get_effective_rows()
            eff_cols = room.get_effective_cols()
            has_lbl_or_dis = any(k.startswith(('seat_lbl_', 'seat_dis_')) for k in request.POST.keys())
            new_labels = {}
            if has_lbl_or_dis:
                new_disabled = []
                for r in range(1, eff_rows + 1):
                    for c in range(1, eff_cols + 1):
                        key = f'{r}_{c}'
                        if request.POST.get(f'seat_dis_{key}') == '1':
                            new_disabled.append(key)
                        raw_lbl = (request.POST.get(f'seat_lbl_{key}') or '').strip()
                        if raw_lbl:
                            new_labels[key] = raw_lbl[:30]
                disabled_set = set(new_disabled)
                if room.lab_room_id:
                    lab = room.lab_room
                    lab_ld = lab.get_layout_dict()
                    lab_ld['disabled_seats'] = sorted(new_disabled)
                    lab_ld['machine_labels'] = new_labels
                    lab.layout_config = json.dumps(lab_ld)
                    lab.save(update_fields=['layout_config'])
            else:
                disabled_set = room.get_disabled_seats_set()
                new_disabled = sorted(list(disabled_set))

            new_seat_nums = {}
            for r in range(1, eff_rows + 1):
                for c in range(1, eff_cols + 1):
                    key = f'{r}_{c}'
                    raw_num = (request.POST.get(f'seat_num_{key}') or '').strip()
                    if key not in disabled_set and raw_num.isdigit() and int(raw_num) > 0:
                        new_seat_nums[key] = int(raw_num)

            layout_dict = room.get_layout_dict()
            if has_lbl_or_dis and not room.lab_room_id:
                layout_dict['custom_labels'] = new_labels
                layout_dict['disabled_seats'] = sorted(new_disabled)
            if room.lab_room_id:
                overrides = layout_dict.get('seat_overrides_by_lab')
                if not isinstance(overrides, dict):
                    overrides = {}
                overrides[str(room.lab_room_id)] = new_seat_nums
                layout_dict['seat_overrides_by_lab'] = overrides
            layout_dict['seat_numbers'] = new_seat_nums
            auto_dir = (request.POST.get('auto_direction') or '').strip()
            if auto_dir in VALID_AUTO_SEAT_DIRECTIONS:
                layout_dict['auto_direction'] = auto_dir
            room.layout_config = json.dumps(layout_dict)
            room.save(update_fields=['layout_config'])
            unassigned_cnt = max(0, (eff_rows * eff_cols) - len(new_disabled) - len(new_seat_nums))
            messages.success(
                request,
                f'บันทึกที่นั่งนักเรียนห้อง {room.name} เรียบร้อยแล้ว '
                f'(ระบุเลขที่ {len(new_seat_nums)} ที่ · ว่าง {unassigned_cnt} ที่)'
            )
            return redirect(f'/teacher/attendance/{redir_qs}')
        elif action == 'auto_assign_seat_numbers':
            room = get_object_or_404(Classroom, pk=request.POST.get('classroom_id'))
            eff_rows = room.get_effective_rows()
            eff_cols = room.get_effective_cols()
            disabled_set = room.get_disabled_seats_set()
            direction = (request.POST.get('direction') or 'col_front_to_back').strip()
            if direction not in VALID_AUTO_SEAT_DIRECTIONS:
                direction = 'col_front_to_back'
            per_col = (request.POST.get('per_col') or '').strip()
            st_nos = list(
                get_active_students_qs(get_current_academic_year(), room_code=room.code, class_number__gt=0)
                .order_by('class_number')
                .values_list('class_number', flat=True)
            )
            if not st_nos:
                enabled_count = max(0, (eff_rows * eff_cols) - len(disabled_set))
                st_nos = list(range(1, enabled_count + 1))
            new_seat_nums = build_auto_seat_numbers(
                eff_rows,
                eff_cols,
                st_nos,
                disabled_seats=disabled_set,
                direction=direction,
                per_col=per_col or None,
            )
            layout_dict = room.get_layout_dict()
            if room.lab_room_id:
                overrides = layout_dict.get('seat_overrides_by_lab')
                if not isinstance(overrides, dict):
                    overrides = {}
                overrides[str(room.lab_room_id)] = new_seat_nums
                layout_dict['seat_overrides_by_lab'] = overrides
            layout_dict['seat_numbers'] = new_seat_nums
            layout_dict['auto_direction'] = direction
            room.layout_config = json.dumps(layout_dict)
            room.save(update_fields=['layout_config'])
            messages.success(request, f'เรียงเลขที่ผู้นั่งอัตโนมัติในห้อง {room.name} จำนวน {len(new_seat_nums)} ที่นั่ง (ที่นั่งที่เหลือเว้นว่าง) เรียบร้อยแล้ว')
            return redirect(f'/teacher/attendance/{redir_qs}')
        elif action == 'copy_classroom_layout':
            room = get_object_or_404(Classroom, pk=request.POST.get('classroom_id'))
            src_room = get_object_or_404(Classroom, pk=request.POST.get('source_classroom_id'))
            if room.pk == src_room.pk:
                messages.warning(request, 'กรุณาเลือกห้องต้นทางอื่นที่ไม่ใช่ห้องปัจจุบัน')
                return redirect(f'/teacher/attendance/{redir_qs}')
            copy_numbers_mode = (request.POST.get('copy_numbers_mode') or 'auto_vertical').strip()
            per_col = (request.POST.get('per_col') or '').strip()
            copy_classroom_layout(src_room, room, copy_numbers_mode=copy_numbers_mode, per_col=per_col)
            messages.success(
                request,
                f'คัดลอกโครงสร้างผังจาก {src_room.name} มายัง {room.name} ({room.seat_rows} แถว × {room.seat_cols} คอลัมน์) เรียบร้อยแล้ว'
            )
            return redirect(f'/teacher/attendance/{redir_qs}')
        elif action == 'copy_layout_to_rooms':
            src_room = get_object_or_404(Classroom, pk=request.POST.get('classroom_id'))
            target_ids = request.POST.getlist('target_classroom_ids')
            copy_numbers_mode = (request.POST.get('copy_numbers_mode') or 'auto_vertical').strip()
            per_col = (request.POST.get('per_col') or '').strip()
            copied_names = []
            for tid in target_ids:
                t_room = Classroom.objects.filter(pk=tid).first()
                if t_room and t_room.pk != src_room.pk:
                    copy_classroom_layout(src_room, t_room, copy_numbers_mode=copy_numbers_mode, per_col=per_col)
                    copied_names.append(t_room.name)
            if copied_names:
                messages.success(
                    request,
                    f'คัดลอกผังจาก {src_room.name} ไปยัง {len(copied_names)} ห้อง ({", ".join(copied_names)}) เรียบร้อยแล้ว'
                )
            else:
                messages.warning(request, 'กรุณาเลือกห้องปลายทางอย่างน้อย 1 ห้อง')
            return redirect(f'/teacher/attendance/{redir_qs}')
        elif action == 'quick_toggle_board':
            room = get_object_or_404(Classroom, pk=request.POST.get('classroom_id'))
            if room.lab_room_id:
                lab = room.lab_room
                new_pos = LabRoomLayout.BOARD_TOP if lab.board_position == LabRoomLayout.BOARD_BOTTOM else LabRoomLayout.BOARD_BOTTOM
                lab.board_position = new_pos
                lab_ld = lab.get_layout_dict()
                lab_ld['row_order'] = 'bottom_to_top' if new_pos == LabRoomLayout.BOARD_BOTTOM else 'top_to_bottom'
                lab.layout_config = json.dumps(lab_ld)
                lab.save()
                lab.sync_linked_classrooms()
                room.refresh_from_db()
            else:
                new_pos = Classroom.BOARD_TOP if room.board_position == Classroom.BOARD_BOTTOM else Classroom.BOARD_BOTTOM
                room.board_position = new_pos
                layout_dict = room.get_layout_dict()
                layout_dict['row_order'] = 'bottom_to_top' if new_pos == Classroom.BOARD_BOTTOM else 'top_to_bottom'
                room.layout_config = json.dumps(layout_dict)
                room.save()
            messages.success(request, f'ย้ายกระดานดำห้อง {room.name} เป็น "{room.get_board_position_display()}" เรียบร้อยแล้ว')
            return redirect(f'/teacher/attendance/{redir_qs}')
        elif action == 'toggle_single_seat':
            room = get_object_or_404(Classroom, pk=request.POST.get('classroom_id'))
            seat_key = (request.POST.get('seat_key') or '').strip()
            if room.lab_room_id:
                lab = room.lab_room
                lab_ld = lab.get_layout_dict()
                disabled_set = set(str(x) for x in lab_ld.get('disabled_seats', []))
                if seat_key in disabled_set:
                    disabled_set.remove(seat_key)
                else:
                    disabled_set.add(seat_key)
                lab_ld['disabled_seats'] = sorted(list(disabled_set))
                lab.layout_config = json.dumps(lab_ld)
                lab.save()
            else:
                layout_dict = room.get_layout_dict()
                disabled_set = set(str(x) for x in layout_dict.get('disabled_seats', []))
                if seat_key in disabled_set:
                    disabled_set.remove(seat_key)
                else:
                    disabled_set.add(seat_key)
                layout_dict['disabled_seats'] = sorted(list(disabled_set))
                room.layout_config = json.dumps(layout_dict)
                room.save()
            return redirect(f'/teacher/attendance/{redir_qs}')
        elif action == 'set_seat_label':
            room = get_object_or_404(Classroom, pk=request.POST.get('classroom_id'))
            seat_key = (request.POST.get('seat_key') or '').strip()
            label_text = (request.POST.get('seat_label') or '').strip()
            if room.lab_room_id:
                lab = room.lab_room
                lab_ld = lab.get_layout_dict()
                labels_dict = lab_ld.get('machine_labels') or lab_ld.get('custom_labels') or {}
                if not isinstance(labels_dict, dict):
                    labels_dict = {}
                if label_text:
                    labels_dict[seat_key] = label_text[:30]
                else:
                    labels_dict.pop(seat_key, None)
                lab_ld['machine_labels'] = labels_dict
                lab.layout_config = json.dumps(lab_ld)
                lab.save()
            else:
                layout_dict = room.get_layout_dict()
                labels_dict = layout_dict.get('custom_labels') or {}
                if not isinstance(labels_dict, dict):
                    labels_dict = {}
                if label_text:
                    labels_dict[seat_key] = label_text[:30]
                else:
                    labels_dict.pop(seat_key, None)
                layout_dict['custom_labels'] = labels_dict
                room.layout_config = json.dumps(layout_dict)
                room.save()
            messages.success(request, f'อัปเดตป้ายชื่อที่นั่ง {seat_key} เรียบร้อยแล้ว')
            return redirect(f'/teacher/attendance/{redir_qs}')
        elif action == 'move_student_seat':
            sess = get_object_or_404(AttendanceSession, pk=request.POST.get('session_id'))
            rec = get_object_or_404(AttendanceRecord, pk=request.POST.get('record_id'), session=sess)
            new_r = _safe_int(request.POST.get('new_row'), rec.seat_row, min_val=1, max_val=sess.classroom.get_effective_rows())
            new_c = _safe_int(request.POST.get('new_col'), rec.seat_col, min_val=1, max_val=sess.classroom.get_effective_cols())
            if f'{new_r}_{new_c}' in sess.classroom.get_disabled_seats_set():
                messages.error(request, f'ตำแหน่งแถว {new_r} คอลัมน์ {new_c} ถูกตั้งเป็นทางเดิน/ปิดที่นั่งไว้')
                return redirect(f'/teacher/attendance/?session_id={sess.id}')
            other = AttendanceRecord.objects.filter(session=sess, seat_row=new_r, seat_col=new_c).exclude(pk=rec.pk).first()
            if other:
                old_r, old_c = rec.seat_row, rec.seat_col
                other.seat_row, other.seat_col = 99, 99
                other.save(update_fields=['seat_row', 'seat_col'])
                rec.seat_row, rec.seat_col = new_r, new_c
                rec.save(update_fields=['seat_row', 'seat_col'])
                other.seat_row, other.seat_col = old_r, old_c
                other.save(update_fields=['seat_row', 'seat_col'])
            else:
                rec.seat_row, rec.seat_col = new_r, new_c
                rec.save(update_fields=['seat_row', 'seat_col'])
            messages.success(request, f'ย้ายที่นั่งของ {rec.student.get_full_name()} ไปยังแถว {new_r} ที่ {new_c} เรียบร้อยแล้ว')
            return redirect(f'/teacher/attendance/?session_id={sess.id}')

    cur_yr = get_current_academic_year()
    cur_sem = get_current_semester()
    sessions = (
        AttendanceSession.objects.filter(academic_year=cur_yr, semester=cur_sem)
        .select_related('classroom')
        .annotate(
            present_count=Count('records', filter=~Q(records__status=AttendanceRecord.STATUS_ABSENT)),
            sort_dt=Coalesce('summarized_at', 'opened_at', 'created_at'),
        )
        .order_by('-sort_dt', '-id')
    )
    open_sessions = sessions.filter(is_open=True)
    sel_id = request.GET.get('session_id')
    sel_cid = request.GET.get('classroom_id')
    current_session = sessions.filter(pk=sel_id).first() if sel_id else (
        open_sessions.filter(classroom_id=sel_cid).first() if sel_cid else open_sessions.first()
    )
    edit_classroom = (
        Classroom.objects.select_related('lab_room').filter(pk=sel_cid).first() if sel_cid
        else (current_session.classroom if current_session else classrooms.first())
    )

    all_student_nos_by_room = {}
    room_totals_by_code = {}
    for r_code, c_no in (
        get_active_students_qs(cur_yr)
        .values_list('room_code', 'class_number')
    ):
        room_totals_by_code[r_code] = room_totals_by_code.get(r_code, 0) + 1
        if c_no and int(c_no) > 0:
            all_student_nos_by_room.setdefault(r_code, set()).add(int(c_no))

    sessions_ordered = sorted(
        list(sessions),
        key=lambda item: (
            max([dt for dt in (item.summarized_at, item.opened_at, item.created_at) if dt]),
            item.id,
        ),
        reverse=True,
    )
    scored_session_ids = set(
        ScoreLog.objects.filter(
            attendance_session_id__in=[s.id for s in sessions_ordered]
        ).values_list('attendance_session_id', flat=True)
    ) if sessions_ordered else set()
    history_rows = []
    for s in sessions_ordered:
        ts_list = [dt for dt in (s.summarized_at, s.opened_at, s.created_at) if dt]
        ref_dt = max(ts_list) if ts_list else None
        d_be, t_hms = _fmt_thai_be_date_time(ref_dt)
        loc_ref = timezone.localtime(ref_dt) if (ref_dt and timezone.is_aware(ref_dt)) else (ref_dt or timezone.now())
        total_cnt = (
            s.total_students_snapshot
            if (s.is_summarized and s.total_students_snapshot > 0)
            else room_totals_by_code.get(s.classroom.code, 0)
        )
        reg_cnt = int(getattr(s, 'present_count', 0) or 0)
        abs_cnt = max(0, total_cnt - reg_cnt)
        history_rows.append({
            'id': s.id,
            'classroom_id': s.classroom_id,
            'classroom_name': s.classroom.name,
            'title': s.title,
            'check_in_code': s.check_in_code,
            'date_be': d_be,
            'time_hms': t_hms,
            'check_date_iso': loc_ref.date().isoformat(),
            'registered_count': reg_cnt,
            'absent_count': abs_cnt,
            'total_count': total_cnt,
            'is_open': s.is_open,
            'is_summarized': s.is_summarized,
            'has_saved_scores': bool((s.id in scored_session_ids) or s.is_summarized),
        })

    classrooms_list = list(classrooms)
    classroom_status_map = {}
    for c in classrooms_list:
        valid_nos = all_student_nos_by_room.get(c.code, set())
        seat_nums = c.get_seat_numbers_dict(valid_class_numbers=valid_nos)
        seated_nos = set(seat_nums.values()) & valid_nos
        missing_count = len(valid_nos) - len(seated_nos)
        c.seat_total_students = len(valid_nos)
        c.seat_assigned_count = len(seated_nos)
        c.seat_missing_count = missing_count
        c.seat_is_complete = (missing_count == 0)
        classroom_status_map[c.id] = (
            c.seat_total_students,
            c.seat_assigned_count,
            c.seat_missing_count,
            c.seat_is_complete,
        )

    if edit_classroom and edit_classroom.id in classroom_status_map:
        (
            edit_classroom.seat_total_students,
            edit_classroom.seat_assigned_count,
            edit_classroom.seat_missing_count,
            edit_classroom.seat_is_complete,
        ) = classroom_status_map[edit_classroom.id]

    sel_lab_id = request.GET.get('lab_room_id')
    edit_lab_room = (
        LabRoomLayout.objects.filter(pk=sel_lab_id).first() if sel_lab_id
        else (edit_classroom.lab_room if edit_classroom and edit_classroom.lab_room_id else lab_rooms.first())
    )

    seat_map = {}
    rows_range, cols_range = list(range(6, 0, -1)), list(range(1, 8))
    disabled_seats = set()
    custom_labels = {}
    seat_numbers = {}
    board_position = 'bottom'
    row_order = 'bottom_to_top'
    disabled_seats_csv = ''
    seating_snapshot = None
    students_by_no_map = {}
    student_numbers_list = []
    auto_direction = 'col_front_to_back'
    has_custom_seat_override = False
    temp_lab_id = (request.GET.get('temp_lab_room_id') or '').strip()
    temp_lab_room = LabRoomLayout.objects.filter(pk=int(temp_lab_id)).first() if temp_lab_id.isdigit() else None
    active_display_lab_room = temp_lab_room or (edit_classroom.lab_room if edit_classroom and edit_classroom.lab_room_id else None)
    if edit_classroom:
        if temp_lab_room is not None:
            rows_range = temp_lab_room.get_rows_sequence()
            cols_range = list(range(1, int(temp_lab_room.seat_cols or 7) + 1))
            disabled_seats = temp_lab_room.get_disabled_seats_set()
            custom_labels = temp_lab_room.get_machine_labels_dict()
            board_position = temp_lab_room.board_position or 'bottom'
            row_order = temp_lab_room.get_row_order()
        else:
            rows_range = edit_classroom.get_rows_sequence()
            cols_range = list(range(1, edit_classroom.get_effective_cols() + 1))
            disabled_seats = edit_classroom.get_disabled_seats_set()
            custom_labels = edit_classroom.get_custom_labels_dict()
            board_position = edit_classroom.get_effective_board_position()
            row_order = edit_classroom.get_row_order()
        disabled_seats_csv = ', '.join(sorted(list(disabled_seats)))
        room_students = list(
            get_active_students_qs(cur_yr, room_code=edit_classroom.code)
            .order_by('class_number', 'student_id')
        )
        students_by_no_map = {
            str(st.class_number): (st.first_name or st.username)
            for st in room_students if st.class_number
        }
        student_numbers_list = [int(st.class_number) for st in room_students if st.class_number]
        seat_numbers = edit_classroom.get_seat_numbers_dict(valid_class_numbers=set(student_numbers_list))
        has_custom_seat_override = edit_classroom.has_custom_seat_override()
        seating_snapshot = _build_classroom_seating_snapshot(
            edit_classroom, current_session, check_date, override_lab_room=temp_lab_room
        )
        ld_dir = edit_classroom.get_layout_dict().get('auto_direction', 'col_front_to_back')
        auto_direction = ld_dir if ld_dir in VALID_AUTO_SEAT_DIRECTIONS else 'col_front_to_back'
    if current_session and edit_classroom and current_session.classroom_id == edit_classroom.id:
        for r in current_session.records.exclude(status=AttendanceRecord.STATUS_ABSENT).select_related('student'):
            seat_map[f'{r.seat_row}_{r.seat_col}'] = r

    lab_rows_range = list(range(6, 0, -1))
    lab_cols_range = list(range(1, 8))
    lab_disabled_seats = set()
    lab_machine_labels = {}
    lab_board_position = 'bottom'
    lab_row_order = 'bottom_to_top'
    lab_auto_direction = 'col_front_to_back'
    lab_linked_classrooms = []
    lab_machine_prefix = ''
    lab_machine_start = 1
    if edit_lab_room:
        lab_rows_range = edit_lab_room.get_rows_sequence()
        lab_cols_range = list(range(1, edit_lab_room.seat_cols + 1))
        lab_disabled_seats = edit_lab_room.get_disabled_seats_set()
        lab_machine_labels = edit_lab_room.get_machine_labels_dict()
        lab_board_position = edit_lab_room.board_position or 'bottom'
        lab_row_order = edit_lab_room.get_row_order()
        lab_ld = edit_lab_room.get_layout_dict()
        lab_ld_dir = lab_ld.get('auto_direction', 'col_front_to_back')
        lab_auto_direction = lab_ld_dir if lab_ld_dir in VALID_AUTO_SEAT_DIRECTIONS else 'col_front_to_back'
        lab_machine_prefix = (lab_ld.get('machine_prefix') or '').strip()
        lab_machine_start = int(lab_ld.get('machine_start') or 1)
        lab_linked_classrooms = list(edit_lab_room.classrooms.order_by('code').values_list('name', flat=True))

    raw_tab = (request.GET.get('tab') or 'live').strip()
    raw_side_tab = (request.GET.get('side_tab') or '').strip()
    teacher_prefs = get_user_ui_preferences(request.user)
    valid_side_tabs = ('consider', 'students', 'history')
    legacy_side_map = {'reg': 'students', 'online': 'students', 'absent': 'students'}
    if raw_tab in ('history', 'online', 'absent', 'consider', 'students'):
        active_tab = 'live'
        active_side_tab = legacy_side_map.get(raw_tab, raw_tab)
    else:
        active_tab = raw_tab if raw_tab in ('live', 'design', 'lab') else 'live'
        if not raw_side_tab:
            raw_side_tab = str(teacher_prefs.get('att_side_tab') or '')
        raw_side_tab = legacy_side_map.get(raw_side_tab, raw_side_tab)
        active_side_tab = raw_side_tab if raw_side_tab in valid_side_tabs else 'consider'
    room_group_activities = get_group_source_activities_for_room(edit_classroom.code) if edit_classroom else []
    room_groups_by_activity = {}
    if edit_classroom and room_group_activities:
        for ga in room_group_activities:
            room_groups_by_activity[str(ga.id)] = [
                {
                    'id': g['id'],
                    'group_no': g['group_no'],
                    'name': g['name'],
                    'member_ids': [m['user_id'] for m in g['members']],
                }
                for g in serialize_activity_groups_for_room(ga, edit_classroom.code)
                if g['members']
            ]
    teacher_att_prefs = {k: teacher_prefs.get(k) for k in TEACHER_UI_PREF_TYPES if k.startswith('att_') and k in teacher_prefs}
    cur_sem_att = get_current_semester()
    if not ScoreRule.objects.filter(semester=cur_sem_att).exists():
        ensure_default_score_rules(semester=cur_sem_att)
    att_consider_rules = ensure_attendance_consider_rules(semester=cur_sem_att)
    is_session_open_for_room = bool(
        current_session and edit_classroom and current_session.classroom_id == edit_classroom.id and current_session.is_open
    )
    if not is_session_open_for_room:
        active_side_tab = 'history'

    raw_ip = _get_lan_aware_client_ip(request)
    ip_parts = raw_ip.split('.')
    client_ip_prefix = ('.'.join(ip_parts[:3]) + '.') if len(ip_parts) == 4 else raw_ip

    thai_weekdays = ['จันทร์', 'อังคาร', 'พุธ', 'พฤหัสบดี', 'ศุกร์', 'เสาร์', 'อาทิตย์']
    thai_months = [
        '', 'มกราคม', 'กุมภาพันธ์', 'มีนาคม', 'เมษายน', 'พฤษภาคม', 'มิถุนายน',
        'กรกฎาคม', 'สิงหาคม', 'กันยายน', 'ตุลาคม', 'พฤศจิกายน', 'ธันวาคม',
    ]
    check_date_thai_full = (
        f'วัน{thai_weekdays[check_date.weekday()]} {check_date.day} '
        f'{thai_months[check_date.month]} {check_date.year + 543}'
    )

    all_history_summarized = bool(history_rows) and all(h['is_summarized'] for h in history_rows)
    today_iso = timezone.localdate().isoformat()

    return render(request, 'teacher/attendance.html', {
        'classrooms': classrooms_list,
        'edit_classroom': edit_classroom,
        'lab_rooms': lab_rooms,
        'edit_lab_room': edit_lab_room,
        'active_display_lab_room': active_display_lab_room,
        'is_temp_lab_room': bool(temp_lab_room),
        'lab_rows_range': lab_rows_range,
        'lab_cols_range': lab_cols_range,
        'lab_disabled_seats': lab_disabled_seats,
        'lab_machine_labels': lab_machine_labels,
        'lab_board_position': lab_board_position,
        'lab_row_order': lab_row_order,
        'lab_auto_direction': lab_auto_direction,
        'lab_machine_prefix': lab_machine_prefix,
        'lab_machine_start': lab_machine_start,
        'lab_linked_classrooms': lab_linked_classrooms,
        'has_custom_seat_override': has_custom_seat_override,
        'sessions': sessions,
        'history_rows': history_rows,
        'all_history_summarized': all_history_summarized,
        'today_iso': today_iso,
        'current_session': current_session,
        'current_session_remaining_seconds': (
            current_session.remaining_seconds
            if current_session and current_session.is_open and (not edit_classroom or current_session.classroom_id == edit_classroom.id)
            else 0
        ),
        'current_session_elapsed_seconds': (
            current_session.elapsed_seconds
            if current_session and current_session.is_open and (not edit_classroom or current_session.classroom_id == edit_classroom.id)
            else 0
        ),
        'seat_map': seat_map,
        'seat_numbers': seat_numbers,
        'seating_snapshot': seating_snapshot,
        'seating_snapshot_json': json.dumps(seating_snapshot or {}),
        'students_by_no_json': json.dumps(students_by_no_map, ensure_ascii=False),
        'student_numbers_json': json.dumps(student_numbers_list),
        'auto_direction': auto_direction,
        'check_date_str': check_date_str,
        'check_date_thai_full': check_date_thai_full,
        'client_ip': raw_ip,
        'client_ip_prefix': client_ip_prefix,
        'is_session_open_for_room': is_session_open_for_room,
        'score_rules': (
            ScoreRule.objects.filter(semester=cur_sem_att, is_active=True).exclude(code__in=GAME_SCORE_RULE_CODES)
            if not SystemSetting.get().is_games_enabled(cur_sem_att)
            else ScoreRule.objects.filter(semester=cur_sem_att, is_active=True)
        ),
        'att_consider_rules_json': json.dumps({
            k: {
                'id': str(v.id),
                'code': v.code,
                'name': v.name,
                'points': v.signed_points,
                'is_active': v.is_active,
            }
            for k, v in att_consider_rules.items()
        }, ensure_ascii=False),
        'room_group_activities': room_group_activities,
        'room_groups_by_activity_json': json.dumps(room_groups_by_activity, ensure_ascii=False),
        'active_tab': active_tab,
        'active_side_tab': active_side_tab,
        'teacher_att_prefs_json': json.dumps(teacher_att_prefs, ensure_ascii=False),
        'rows_range': rows_range,
        'cols_range': cols_range,
        'disabled_seats': disabled_seats,
        'disabled_seats_csv': disabled_seats_csv,
        'custom_labels': custom_labels,
        'board_position': board_position,
        'row_order': row_order,
    })


@teacher_required
def api_classroom_seating_live(request, classroom_id):
    """คืนสถานะแผนผังที่นั่ง นักเรียนที่ Login สด และสถานะเช็คหนังสือ/สมุดแบบ Real-time"""
    classroom = get_object_or_404(Classroom, pk=classroom_id)
    auto_close_expired_attendance_sessions(classroom)
    cur_yr = get_current_academic_year()
    cur_sem = get_current_semester()
    sess_id = request.GET.get('session_id')
    current_session = (
        AttendanceSession.objects.filter(pk=sess_id, classroom=classroom).first()
        if sess_id
        else AttendanceSession.objects.filter(academic_year=cur_yr, semester=cur_sem, classroom=classroom, is_open=True).first()
    )
    check_date = _parse_check_date(request.GET.get('check_date'))
    temp_lab_id = (request.GET.get('temp_lab_room_id') or '').strip()
    temp_lab_room = LabRoomLayout.objects.filter(pk=int(temp_lab_id)).first() if temp_lab_id.isdigit() else None
    snapshot = _build_classroom_seating_snapshot(
        classroom, current_session, check_date, override_lab_room=temp_lab_room
    )
    snapshot['ok'] = True
    snapshot['session_is_open'] = bool(current_session and current_session.is_open and not current_session.is_expired)
    snapshot['session_remaining_seconds'] = current_session.remaining_seconds if snapshot['session_is_open'] else 0
    snapshot['session_elapsed_seconds'] = current_session.elapsed_seconds if snapshot['session_is_open'] else 0
    return JsonResponse(snapshot)


@teacher_required
@require_POST
def api_classroom_seat_check(request, classroom_id):
    """ผู้ดูแลคลิกที่ตำแหน่งที่นั่ง (หรือรายชื่อนักเรียนที่ Login) เพื่อเช็คหนังสือ/สมุดและเพิ่มคะแนนอัตโนมัติ"""
    classroom = get_object_or_404(Classroom, pk=classroom_id)
    check_date = _parse_check_date(request.POST.get('check_date'))
    cur_yr = get_current_academic_year()
    cur_sem = get_current_semester()
    sess_id = (request.POST.get('session_id') or '').strip()
    reopened_history = False
    current_session = (
        AttendanceSession.objects.filter(pk=int(sess_id), classroom=classroom).first()
        if sess_id.isdigit() else None
    )
    if current_session is None:
        current_session = AttendanceSession.objects.filter(
            academic_year=cur_yr, semester=cur_sem, classroom=classroom, is_open=True
        ).first()
    if current_session is None:
        recent_sess = _find_recent_reopenable_session(classroom, check_date=check_date, cur_yr=cur_yr)
        if recent_sess is not None:
            current_session = recent_sess
            reopened_history = True

    check_type = (request.POST.get('check_type') or 'toggle_book').strip()
    if check_type == 'toggle_all_registered':
        pre_snap = _build_classroom_seating_snapshot(classroom, current_session, check_date)
        reg_list = pre_snap.get('registered_students') or []
        if not reg_list:
            return JsonResponse({'ok': False, 'error': 'ยังไม่มีนักเรียนที่ลงทะเบียนในรอบนี้'}, status=400)
        all_done = all(s.get('has_book') and s.get('has_notebook') for s in reg_list)
        target_state = not all_done
        reg_map = {s['id']: s for s in reg_list}
        users = User.objects.filter(pk__in=list(reg_map.keys()), role=User.ROLE_STUDENT, is_active=True)
        try:
            for st in users:
                info = reg_map.get(st.id, {})
                toggle_student_material_check(
                    classroom=classroom,
                    student=st,
                    check_type='set',
                    teacher_user=request.user,
                    check_date=check_date,
                    seat_row=info.get('seat_row') or 0,
                    seat_col=info.get('seat_col') or 0,
                    session=current_session,
                    has_book=target_state,
                    has_notebook=target_state,
                )
        except ValueError as ex:
            return JsonResponse({'ok': False, 'error': str(ex)}, status=400)
        snapshot = _build_classroom_seating_snapshot(classroom, current_session, check_date)
        msg = (
            f'ตรวจสอบหนังสือ/สมุดให้ผู้ลงทะเบียนทั้งหมด {len(reg_list)} คนเรียบร้อยแล้ว'
            if target_state
            else f'ยกเลิกการตรวจสอบผู้ลงทะเบียนทั้งหมด {len(reg_list)} คนแล้ว'
        )
        return JsonResponse({
            **snapshot,
            'ok': True,
            'all_checked': target_state,
            'checked_count': len(reg_list),
            'active_session_id': current_session.id if current_session else None,
            'reopened_history': reopened_history,
            'message': msg,
        })

    seat_row = _safe_int(request.POST.get('seat_row'), 0, min_val=0)
    seat_col = _safe_int(request.POST.get('seat_col'), 0, min_val=0)
    student_pk = request.POST.get('student_id')

    student = None
    if student_pk and str(student_pk).isdigit():
        student = User.objects.filter(pk=int(student_pk), role=User.ROLE_STUDENT, is_active=True).first()

    if not student and seat_row and seat_col:
        if current_session:
            rec = (
                AttendanceRecord.objects.filter(session=current_session, seat_row=seat_row, seat_col=seat_col)
                .exclude(status=AttendanceRecord.STATUS_ABSENT)
                .select_related('student')
                .first()
            )
            if rec:
                student = rec.student
        if not student:
            assigned_no = classroom.get_seat_numbers_dict().get(f'{seat_row}_{seat_col}')
            if assigned_no:
                student = get_active_students_qs(cur_yr, room_code=classroom.code, class_number=assigned_no).first()

    if not student:
        return JsonResponse({
            'ok': False,
            'error': 'ตำแหน่งนี้ยังไม่ได้ระบุเลขที่ผู้นั่งและยังไม่มีนักเรียนเช็คชื่อ กรุณาระบุเลขที่ในหน้าออกแบบแผนผังหรือคลิกจากรายชื่อผู้ที่ Login',
        }, status=400)

    check_type = (request.POST.get('check_type') or 'toggle_book').strip()
    note = request.POST.get('note')
    has_book_arg = None
    has_notebook_arg = None
    if check_type == 'set':
        if 'has_book' in request.POST:
            has_book_arg = request.POST.get('has_book') in ('1', 'true', 'True', 'yes')
        if 'has_notebook' in request.POST:
            has_notebook_arg = request.POST.get('has_notebook') in ('1', 'true', 'True', 'yes')

    status_msg = ''
    try:
        if check_type in ('mark_present', 'mark_absent'):
            if current_session is None:
                current_session = AttendanceSession.objects.create(
                    classroom=classroom,
                    title=f'คาบเรียน {classroom.name}',
                    academic_year=cur_yr,
                    semester=cur_sem,
                    check_in_code=f'DS{random.randint(1000, 9999)}',
                    attendance_points=1.0,
                    is_open=False,
                    created_by=request.user,
                )
            assigned_rc = classroom.get_seat_for_class_number(student.class_number)
            sr = seat_row or (assigned_rc[0] if assigned_rc else 1)
            sc = seat_col or (assigned_rc[1] if assigned_rc else 1)
            desired_status = (
                AttendanceRecord.STATUS_PRESENT if check_type == 'mark_present' else AttendanceRecord.STATUS_ABSENT
            )
            AttendanceRecord.objects.update_or_create(
                session=current_session,
                student=student,
                defaults={'seat_row': sr, 'seat_col': sc, 'status': desired_status},
            )
            _sync_and_summarize_attendance_session(
                classroom, current_session, check_date=check_date, user=request.user, finalize=False
            )
            chk = (
                StudentMaterialCheck.objects.filter(classroom=classroom, student=student, session=current_session)
                .order_by('-id')
                .first()
            )
            status_msg = f'อัปเดตสถานะการเข้าเรียนของ {student.get_full_name()} เป็น "{"มาเรียน" if check_type == "mark_present" else "ขาดเรียน"}" แล้ว'
        else:
            chk = toggle_student_material_check(
                classroom=classroom,
                student=student,
                check_type=check_type,
                teacher_user=request.user,
                check_date=check_date,
                seat_row=seat_row,
                seat_col=seat_col,
                session=current_session,
                has_book=has_book_arg,
                has_notebook=has_notebook_arg,
                note=note,
            )
            if current_session is not None and (current_session.is_summarized or not current_session.is_open):
                if chk.has_book or chk.has_notebook:
                    assigned_rc = classroom.get_seat_for_class_number(student.class_number)
                    sr = seat_row or (assigned_rc[0] if assigned_rc else 1)
                    sc = seat_col or (assigned_rc[1] if assigned_rc else 1)
                    AttendanceRecord.objects.update_or_create(
                        session=current_session,
                        student=student,
                        defaults={'seat_row': sr, 'seat_col': sc, 'status': AttendanceRecord.STATUS_PRESENT},
                    )
                _sync_and_summarize_attendance_session(
                    classroom, current_session, check_date=check_date, user=request.user, finalize=False
                )

        extra_rule_id = request.POST.get('extra_rule_id')
        extra_msg = ''
        if extra_rule_id and str(extra_rule_id).isdigit():
            eff_sem_mat = (getattr(current_session, 'semester', '') or get_current_semester()).strip() or '2'
            rule = ScoreRule.objects.filter(pk=int(extra_rule_id), semester=eff_sem_mat, is_active=True).first()
            if rule:
                ScoreLog.objects.create(
                    student=student,
                    rule=rule,
                    attendance_session=current_session,
                    academic_year=cur_yr,
                    semester=eff_sem_mat,
                    points=rule.signed_points,
                    reason=f'{rule.name} (ให้จากแผนผังที่นั่ง {classroom.name} วันที่ {check_date.strftime("%d/%m/%Y")})',
                    source_module='manual',
                    awarded_by=request.user,
                )
                extra_msg = f' และบันทึก "{rule.name}"'
    except ValueError as ex:
        return JsonResponse({'ok': False, 'error': str(ex)}, status=400)

    student.refresh_from_db()
    snapshot = _build_classroom_seating_snapshot(classroom, current_session, check_date)
    has_book_val = bool(chk.has_book) if chk else False
    has_nb_val = bool(chk.has_notebook) if chk else False
    note_val = (chk.note if chk else '')
    reopen_prefix = 'เปิดประวัติเดิมขึ้นมาแก้ไข: ' if reopened_history else ''
    final_msg = status_msg or (
        f'{reopen_prefix}อัปเดตสถานะของ {student.get_full_name()} '
        f'(หนังสือ: {"✓" if has_book_val else "✕"} · สมุด: {"✓" if has_nb_val else "✕"}){extra_msg} '
        f'(คะแนนรวม {student.total_score:.1f})'
    )
    return JsonResponse({
        'ok': True,
        'active_session_id': current_session.id if current_session else None,
        'reopened_history': reopened_history,
        'student_id': student.id,
        'student_code': student.student_id or student.username,
        'student_name': student.get_full_name(),
        'class_number': student.class_number,
        'has_book': has_book_val,
        'has_notebook': has_nb_val,
        'note': note_val,
        'total_score': round(float(student.total_score or 0.0), 2),
        'summary': snapshot['summary'],
        'seats': snapshot['seats'],
        'online_students': snapshot['online_students'],
        'absent_students': snapshot['absent_students'],
        'registered_students': snapshot['registered_students'],
        'message': final_msg,
    })


def _build_attendance_batch_entries(classroom, targets, pts, label, apply_to_group, group_act_id,
                                    check_date, batch_id, causes=None):
    """คำนวณรายชื่อที่จะได้รับ/ถูกหักคะแนน (รวมสมาชิกกลุ่มเมื่อเลือก "พิจารณาเป็นกลุ่ม") ใช้ร่วมกันทั้ง preview และบันทึกจริง"""
    causes = causes or {}
    date_txt = check_date.strftime('%d/%m/%Y')
    reason_text = f'{label[:160]} ({classroom.name} {date_txt}) [BATCH:{batch_id}]'
    grp_act, st_to_grp, grp_to_members = (None, {}, {})
    if apply_to_group:
        grp_act, st_to_grp, grp_to_members = get_room_group_activity_and_members_map(
            classroom.code, group_activity_id=group_act_id
        )

    entries = []
    seen_ids = set()
    for st in targets:
        seen_ids.add(st.id)
        entries.append({
            'student': st,
            'reason': reason_text,
            'kind': 'direct',
            'cause': causes.get(st.id, ''),
            'group': st_to_grp.get(st.id) if grp_act else None,
        })

    group_count = 0
    if grp_act:
        tag = '[GROUP_LATE_PENALTY]' if pts < 0 else '[GROUP_CONSIDER]'
        for st in targets:
            grp = st_to_grp.get(st.id)
            if not grp:
                continue
            for mate in grp_to_members.get(grp.id, []):
                if mate.id in seen_ids:
                    continue
                seen_ids.add(mate.id)
                mate_reason = (
                    f'{label[:105]} (ร่วมกลุ่ม {grp.name} · {grp_act.title[:35]}) '
                    f'({classroom.name} {date_txt}) {tag} [BATCH:{batch_id}]'
                )
                entries.append({
                    'student': mate,
                    'reason': mate_reason,
                    'kind': 'group',
                    'cause': '',
                    'group': grp,
                })
                group_count += 1

    groups_map = {}
    for ent in entries:
        grp = ent['group']
        key = grp.id if grp else 0
        if key not in groups_map:
            groups_map[key] = {
                'group_id': key,
                'group_no': grp.group_no if grp else 9999,
                'group_name': grp.name if grp else 'ไม่มีกลุ่ม (พิจารณารายบุคคล)',
                'members': [],
            }
        st = ent['student']
        cur_total = round(float(st.total_score or 0.0), 2)
        groups_map[key]['members'].append({
            'id': st.id,
            'class_number': st.class_number,
            'student_id': st.student_id or st.username,
            'name': st.get_full_name(),
            'kind': ent['kind'],
            'cause': ent['cause'],
            'points': pts,
            'total_score': cur_total,
            'new_total': round(cur_total + pts, 2),
        })
    preview_groups = sorted(groups_map.values(), key=lambda g: (g['group_no'], g['group_id']))
    for g in preview_groups:
        g['members'].sort(key=lambda m: (int(m['class_number'] or 9999), m['id']))
    return entries, preview_groups, grp_act, group_count


TEACHER_UI_PREF_TYPES = {
    'att_side_tab': 'str',
    'att_last_x': 'int',
    'att_include_last_x': 'bool',
    'att_include_material_fail': 'bool',
    'att_include_absent': 'bool',
    'att_mat_rule_id': 'str',
    'att_lx_rule_id': 'str',
    'att_abs_rule_id': 'str',
    'att_include_numbers': 'bool',
    'att_numbers_text': 'str',
    'att_include_groups': 'bool',
    'att_target_mode': 'str',
    'att_student_filter': 'str',
    'att_rule_id': 'str',
    'att_points': 'float',
    'att_reason': 'str',
    'att_apply_group': 'bool',
    'att_group_activity_id': 'str',
    'pres_view': 'str',
    'pres_consider_points': 'float',
}


@teacher_required
@require_POST
def api_teacher_ui_pref(request):
    """จดจำการตั้งค่า/ตัวเลือกล่าสุดของครู (เช็คชื่อ, พิจารณาคะแนน, นำเสนอใบงาน) เพื่อใช้ครั้งถัดไป"""
    payload = {}
    if request.body and (request.content_type or '').startswith('application/json'):
        try:
            payload = json.loads(request.body.decode('utf-8'))
        except Exception:
            payload = {}
    else:
        payload = request.POST.dict()
    if not isinstance(payload, dict):
        return JsonResponse({'ok': False, 'error': 'ข้อมูลไม่ถูกต้อง'}, status=400)

    updates = {}
    for key, typ in TEACHER_UI_PREF_TYPES.items():
        if key not in payload:
            continue
        val = payload.get(key)
        if typ == 'int':
            updates[key] = _safe_int(val, 5, 1, 50)
        elif typ == 'float':
            updates[key] = _safe_float(val, 0.0, -100.0, 100.0)
        elif typ == 'bool':
            updates[key] = val if isinstance(val, bool) else str(val).strip().lower() in ('1', 'true', 'yes', 'on')
        else:
            updates[key] = str(val if val is not None else '').strip()[:120]
    prefs = save_user_ui_preferences(request.user, updates) if updates else get_user_ui_preferences(request.user)
    return JsonResponse({'ok': True, 'preferences': {k: prefs.get(k) for k in TEACHER_UI_PREF_TYPES if k in prefs}})


@teacher_required
@require_POST
def api_classroom_attendance_batch_score(request, classroom_id):
    """บันทึกคะแนนกลุ่มนักเรียน (เช่น X คนสุดท้ายที่ลงทะเบียน) และยกเลิกการบันทึกคะแนนย้อนหลังได้"""
    classroom = get_object_or_404(Classroom, pk=classroom_id)
    check_date = _parse_check_date(request.POST.get('check_date'))
    cur_yr = get_current_academic_year()
    cur_sem = get_current_semester()
    sess_id = (request.POST.get('session_id') or '').strip()
    current_session = (
        AttendanceSession.objects.filter(pk=sess_id, classroom=classroom).first()
        if sess_id.isdigit()
        else AttendanceSession.objects.filter(academic_year=cur_yr, semester=cur_sem, classroom=classroom, is_open=True).first()
    )
    if current_session is None:
        current_session = _find_recent_reopenable_session(classroom, check_date=check_date, cur_yr=cur_yr)
    action = (request.POST.get('action') or 'award').strip()

    if action in ('award', 'preview'):
        parsed_ids = []
        for raw_val in request.POST.getlist('student_ids'):
            for part in str(raw_val).split(','):
                s = part.strip()
                if s.isdigit():
                    parsed_ids.append(int(s))
        targets = list(
            User.objects.filter(role=User.ROLE_STUDENT, room_code=classroom.code, pk__in=parsed_ids)
            .order_by('class_number', 'student_id')
        )
        if not targets:
            return JsonResponse({'ok': False, 'error': 'กรุณาเลือกนักเรียนอย่างน้อย 1 คน'}, status=400)

        rule_id = (request.POST.get('rule_id') or '').strip()
        raw_points = (request.POST.get('points') or '').strip()
        custom_reason = (request.POST.get('reason') or '').strip()
        eff_sem_batch = (getattr(current_session, 'semester', '') or get_current_semester()).strip() or '2'
        rule = None
        if rule_id.isdigit():
            rule = ScoreRule.objects.filter(pk=int(rule_id), semester=eff_sem_batch, is_active=True).first()
        if rule is not None:
            pts = rule.signed_points
            label = custom_reason or rule.name
        else:
            rule = None
            try:
                pts = float(raw_points or -1.0)
            except (TypeError, ValueError):
                return JsonResponse({'ok': False, 'error': 'รูปแบบคะแนนไม่ถูกต้อง'}, status=400)
            if pts == 0:
                return JsonResponse({'ok': False, 'error': 'กรุณาระบุค่าคะแนนที่ไม่เป็น 0'}, status=400)
            label = custom_reason or f'ลงทะเบียนช้า ({len(targets)} คนสุดท้าย)'

        causes = {}
        raw_causes = (request.POST.get('causes_json') or '').strip()
        if raw_causes:
            try:
                parsed_causes = json.loads(raw_causes)
                if isinstance(parsed_causes, dict):
                    for k, v in parsed_causes.items():
                        if str(k).isdigit():
                            causes[int(k)] = str(v or '')[:80]
            except Exception:
                causes = {}

        batch_id = f'ATT{classroom.code}_{check_date.strftime("%Y%m%d")}_{uuid.uuid4().hex[:6].upper()}'
        apply_to_group = (request.POST.get('apply_to_group') or '1').strip() != '0'
        group_act_id = (request.POST.get('group_activity_id') or '').strip() or None
        entries, preview_groups, grp_act, group_penalty_count = _build_attendance_batch_entries(
            classroom, targets, pts, label, apply_to_group, group_act_id, check_date, batch_id, causes=causes,
        )

        if action == 'preview':
            return JsonResponse({
                'ok': True,
                'points': pts,
                'label': label,
                'apply_to_group': bool(apply_to_group and grp_act),
                'group_activity_title': grp_act.title if grp_act else '',
                'groups': preview_groups,
                'direct_count': len(targets),
                'group_penalty_count': group_penalty_count,
                'affected_count': len(entries),
            })

        if pts < 0 and current_session:
            AttendanceRecord.objects.filter(session=current_session, student__in=targets).update(
                status=AttendanceRecord.STATUS_LATE
            )

        created_logs = []
        try:
            for ent in entries:
                log = ScoreLog.objects.create(
                    student=ent['student'],
                    rule=rule,
                    attendance_session=current_session,
                    academic_year=cur_yr,
                    semester=eff_sem_batch,
                    points=pts,
                    reason=ent['reason'],
                    source_module='attendance',
                    awarded_by=request.user,
                )
                created_logs.append(log)
        except ValueError as ex:
            for log in created_logs:
                try:
                    log.delete()
                except Exception:
                    pass
            return JsonResponse({'ok': False, 'error': str(ex)}, status=400)

        snapshot = _build_classroom_seating_snapshot(classroom, current_session, check_date)
        grp_msg = f' (รวมสมาชิกกลุ่มกิจกรรมอีก {group_penalty_count} คน)' if group_penalty_count else ''
        return JsonResponse({
            **snapshot,
            'ok': True,
            'batch_id': batch_id,
            'direct_count': len(targets),
            'group_penalty_count': group_penalty_count,
            'affected_count': len(entries),
            'message': f'บันทึกคะแนน ({pts:+g}) ให้นักเรียน {len(entries)} คนเรียบร้อยแล้ว{grp_msg}',
        })

    if action == 'cancel':
        batch_id = (request.POST.get('batch_id') or '').strip()
        if not batch_id or not batch_id.startswith(f'ATT{classroom.code}_'):
            return JsonResponse({'ok': False, 'error': 'รหัสชุดคะแนนไม่ถูกต้อง'}, status=400)
        logs = list(
            ScoreLog.objects.filter(
                student__room_code=classroom.code,
                source_module='attendance',
                reason__contains=f'[BATCH:{batch_id}]',
            ).select_related('student')
        )
        if not logs:
            return JsonResponse({'ok': False, 'error': 'ไม่พบรายการคะแนนชุดนี้ หรือถูกยกเลิกไปแล้ว'}, status=404)
        first_log = logs[0]
        clean_label = re.sub(r'\s*\[BATCH:[^\]]+\]', '', first_log.reason or '').strip()
        removed_items = [
            {
                'student_id': lg.student_id,
                'class_number': lg.student.class_number,
                'name': lg.student.get_full_name(),
                'points': round(float(lg.points), 2),
                'rule_id': lg.rule_id,
                'reason': lg.reason,
            }
            for lg in logs
        ]
        removed_batch = {
            'type': 'batch',
            'batch_id': batch_id,
            'label': clean_label,
            'points': round(float(first_log.points), 2),
            'rule_id': first_log.rule_id,
            'items': removed_items,
        }
        cancelled_count = 0
        try:
            for log in logs:
                log.delete()
                cancelled_count += 1
        except ValueError as ex:
            return JsonResponse({'ok': False, 'error': str(ex)}, status=400)

        snapshot = _build_classroom_seating_snapshot(classroom, current_session, check_date)
        return JsonResponse({
            **snapshot,
            'ok': True,
            'batch_id': batch_id,
            'cancelled_count': cancelled_count,
            'removed_batch': removed_batch,
            'message': f'นำกลุ่มคะแนนออก {cancelled_count} รายการเรียบร้อยแล้ว',
        })

    if action == 'remove_student':
        batch_id = (request.POST.get('batch_id') or '').strip()
        raw_sid = (request.POST.get('student_id') or '').strip()
        if not batch_id or not batch_id.startswith(f'ATT{classroom.code}_') or not raw_sid.isdigit():
            return JsonResponse({'ok': False, 'error': 'ข้อมูลไม่ถูกต้อง'}, status=400)
        logs = list(
            ScoreLog.objects.filter(
                student_id=int(raw_sid),
                student__room_code=classroom.code,
                source_module='attendance',
                reason__contains=f'[BATCH:{batch_id}]',
            ).select_related('student')
        )
        if not logs:
            return JsonResponse({'ok': False, 'error': 'ไม่พบรายชื่อนักเรียนในกลุ่มคะแนนนี้'}, status=404)
        first_log = logs[0]
        clean_label = re.sub(r'\s*\[BATCH:[^\]]+\]', '', first_log.reason or '').strip()
        removed_item = {
            'type': 'student',
            'batch_id': batch_id,
            'label': clean_label,
            'points': round(float(first_log.points), 2),
            'rule_id': first_log.rule_id,
            'items': [
                {
                    'student_id': lg.student_id,
                    'class_number': lg.student.class_number,
                    'name': lg.student.get_full_name(),
                    'points': round(float(lg.points), 2),
                    'rule_id': lg.rule_id,
                    'reason': lg.reason,
                }
                for lg in logs
            ],
        }
        try:
            for log in logs:
                log.delete()
        except ValueError as ex:
            return JsonResponse({'ok': False, 'error': str(ex)}, status=400)

        snapshot = _build_classroom_seating_snapshot(classroom, current_session, check_date)
        return JsonResponse({
            **snapshot,
            'ok': True,
            'batch_id': batch_id,
            'removed_item': removed_item,
            'message': f'นำ {first_log.student.get_full_name()} ออกจากกลุ่มคะแนนเรียบร้อยแล้ว',
        })

    if action == 'restore':
        batch_id = (request.POST.get('batch_id') or '').strip()
        if not batch_id or not batch_id.startswith(f'ATT{classroom.code}_'):
            return JsonResponse({'ok': False, 'error': 'รหัสชุดคะแนนไม่ถูกต้อง'}, status=400)
        try:
            items = json.loads(request.POST.get('items_json') or '[]')
        except Exception:
            items = []
        if not isinstance(items, list) or not items:
            return JsonResponse({'ok': False, 'error': 'ไม่มีข้อมูลสำหรับเรียกคืน'}, status=400)

        restored_logs = []
        try:
            for item in items:
                if not isinstance(item, dict) or not str(item.get('student_id') or '').isdigit():
                    continue
                st = User.objects.filter(
                    pk=int(item['student_id']), role=User.ROLE_STUDENT, room_code=classroom.code
                ).first()
                if not st:
                    continue
                exists = ScoreLog.objects.filter(
                    student=st,
                    source_module='attendance',
                    reason__contains=f'[BATCH:{batch_id}]',
                ).exists()
                if exists:
                    continue
                rid = item.get('rule_id')
                eff_sem_res = (getattr(current_session, 'semester', '') or get_current_semester()).strip() or '2'
                rule = ScoreRule.objects.filter(pk=int(rid), semester=eff_sem_res, is_active=True).first() if rid and str(rid).isdigit() else None
                pts = float(item.get('points', 0))
                if pts == 0:
                    continue
                reason = str(item.get('reason') or f'เรียกคืนคะแนน [BATCH:{batch_id}]')[:255]
                if f'[BATCH:{batch_id}]' not in reason:
                    reason = f'{reason[:220]} [BATCH:{batch_id}]'
                lg = ScoreLog.objects.create(
                    student=st,
                    rule=rule,
                    attendance_session=current_session,
                    academic_year=cur_yr,
                    semester=eff_sem_res,
                    points=pts,
                    reason=reason,
                    source_module='attendance',
                    awarded_by=request.user,
                )
                restored_logs.append(lg)
        except ValueError as ex:
            for lg in restored_logs:
                try:
                    lg.delete()
                except Exception:
                    pass
            return JsonResponse({'ok': False, 'error': str(ex)}, status=400)

        snapshot = _build_classroom_seating_snapshot(classroom, current_session, check_date)
        return JsonResponse({
            **snapshot,
            'ok': True,
            'batch_id': batch_id,
            'restored_count': len(restored_logs),
            'message': f'เรียกคืนรายการคะแนน {len(restored_logs)} รายการเรียบร้อยแล้ว',
        })

    return JsonResponse({'ok': False, 'error': 'ไม่รองรับคำสั่งนี้'}, status=400)


@teacher_required
def teacher_scores_view(request):
    """(ฝั่งครู) จัดการช่วงคะแนน (แยกตามภาคเรียน สรุปแล้วล็อก), CRUD กฎคะแนนแยกตามภาคเรียน, และบวก/ลบคะแนนแยกตามช่วง"""
    cur_yr = get_current_academic_year()
    cur_sem = get_current_semester()
    classrooms = list(get_semester_classrooms(cur_sem))
    valid_room_codes = {c.code for c in classrooms}
    default_room = classrooms[0].code if classrooms else '01'
    scores_prefs = get_user_ui_preferences(request.user)
    scores_room_key = f'scores_room_s{cur_sem}'
    scores_pid_key = f'scores_period_id_s{cur_sem}'

    explicit_room = (request.GET.get('room') or request.POST.get('room') or '').strip()
    if explicit_room:
        room_code = explicit_room.zfill(2) if explicit_room.isdigit() else explicit_room
        if room_code in valid_room_codes:
            save_user_ui_preferences(request.user, {scores_room_key: room_code})
    else:
        saved_room = str(scores_prefs.get(scores_room_key) or '').strip()
        if saved_room.isdigit():
            saved_room = saved_room.zfill(2)
        room_code = saved_room if saved_room in valid_room_codes else default_room

    if not ScoreRule.objects.filter(semester=cur_sem).exists():
        ensure_default_score_rules(semester=cur_sem)
    ensure_attendance_consider_rules(semester=cur_sem)
    active_period = get_active_score_period(cur_yr, semester=cur_sem)
    periods = list(ScorePeriod.objects.filter(academic_year=cur_yr, semester=cur_sem).prefetch_related('activities').all())
    valid_period_ids = {p.id for p in periods}

    sel_pid = (request.GET.get('period_id') or request.POST.get('period_id') or '').strip()
    if sel_pid:
        selected_period = ScorePeriod.objects.filter(pk=sel_pid, academic_year=cur_yr, semester=cur_sem).first()
        if selected_period:
            save_user_ui_preferences(request.user, {scores_pid_key: selected_period.id})
        else:
            selected_period = active_period
    else:
        saved_pid = str(scores_prefs.get(scores_pid_key) or '').strip()
        if saved_pid.isdigit() and int(saved_pid) in valid_period_ids:
            selected_period = ScorePeriod.objects.filter(pk=int(saved_pid), academic_year=cur_yr, semester=cur_sem).first()
        else:
            selected_period = active_period
    selected_period = selected_period or (periods[0] if periods else active_period)

    games_on_sem = SystemSetting.get().is_games_enabled(cur_sem)
    sem_link_choices = get_system_rule_link_choices(cur_sem)
    valid_links = dict(sem_link_choices)

    def _scores_redir(pid=None):
        target_pid = pid or (selected_period.id if selected_period else '')
        if target_pid:
            save_user_ui_preferences(request.user, {scores_pid_key: target_pid})
        return redirect(f'/teacher/scores/?room={room_code}&period_id={target_pid}')

    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'create_rule':
            is_auto_flag = (request.POST.get('is_auto') == '1')
            link_code = (request.POST.get('link_code') or '').strip()
            if is_auto_flag and link_code in valid_links:
                existing = ScoreRule.objects.filter(code=link_code, semester=cur_sem).first()
                if existing:
                    existing.code = f'manual_{existing.id}_{random.randint(100, 999)}'
                    existing.is_auto = False
                    existing.save(update_fields=['code', 'is_auto'])
                code = link_code
            else:
                code = (request.POST.get('code') or f'rule_{random.randint(1000, 9999)}').strip()
            ScoreRule.objects.create(
                code=code,
                semester=cur_sem,
                name=(request.POST.get('name') or 'กฎคะแนนใหม่').strip(),
                rule_type=request.POST.get('rule_type', ScoreRule.TYPE_PLUS),
                points=abs(_safe_float(request.POST.get('points'), 1.0)),
                note=(request.POST.get('note') or '').strip(),
                is_auto=is_auto_flag,
                is_active=True,
            )
            messages.success(request, f'เพิ่มกฎคะแนนใหม่ในภาคเรียนที่ {cur_sem} เรียบร้อยแล้ว')
            return _scores_redir()

        elif action == 'update_rule':
            rule = get_object_or_404(ScoreRule, pk=request.POST.get('rule_id'), semester=cur_sem)
            is_auto_flag = (request.POST.get('is_auto') == '1')
            link_code = (request.POST.get('link_code') or '').strip()
            if is_auto_flag and link_code in valid_links and rule.code != link_code:
                existing = ScoreRule.objects.filter(code=link_code, semester=cur_sem).exclude(pk=rule.pk).first()
                if existing:
                    existing.code = f'manual_{existing.id}_{random.randint(100, 999)}'
                    existing.is_auto = False
                    existing.save(update_fields=['code', 'is_auto'])
                rule.code = link_code
            rule.name = (request.POST.get('name') or rule.name).strip()
            rule.rule_type = request.POST.get('rule_type', rule.rule_type)
            rule.points = abs(_safe_float(request.POST.get('points'), rule.points or 1.0))
            rule.note = (request.POST.get('note') or '').strip()
            rule.is_auto = is_auto_flag
            rule.is_active = (request.POST.get('is_active', '1') == '1')
            rule.save()
            messages.success(request, f'แก้ไขกฎคะแนน "{rule.name}" เรียบร้อยแล้ว')
            return _scores_redir()

        elif action == 'delete_rule':
            rule = get_object_or_404(ScoreRule, pk=request.POST.get('rule_id'), semester=cur_sem)
            r_name = rule.name
            rule.delete()
            messages.info(request, f'ลบกฎคะแนน "{r_name}" เรียบร้อยแล้ว')
            return _scores_redir()

        elif action == 'create_period':
            max_ord = ScorePeriod.objects.filter(academic_year=cur_yr, semester=cur_sem).aggregate(m=Max('order_no'))['m'] or 0
            calc_mode = (request.POST.get('score_calc_mode') or ScorePeriod.CALC_DIRECT).strip()
            if calc_mode not in (ScorePeriod.CALC_DIRECT, ScorePeriod.CALC_PROPORTIONAL):
                calc_mode = ScorePeriod.CALC_DIRECT
            new_p = ScorePeriod.objects.create(
                name=(request.POST.get('name') or f'ช่วงคะแนนที่ {max_ord + 1}').strip(),
                academic_year=cur_yr,
                semester=cur_sem,
                order_no=_safe_int(request.POST.get('order_no'), max_ord + 1, min_val=1),
                max_score=_safe_float(request.POST.get('max_score'), 20.0, min_val=1.0),
                score_calc_mode=calc_mode,
                note=(request.POST.get('note') or '').strip(),
                is_finalized=False,
            )
            messages.success(request, f'สร้าง "{new_p.name}" เรียบร้อยแล้ว (มีคะแนนบวก/ลบและกิจกรรมพร้อมใช้งาน)')
            return _scores_redir(new_p.id)

        elif action == 'update_period':
            period = get_object_or_404(ScorePeriod, pk=request.POST.get('target_period_id'), academic_year=cur_yr, semester=cur_sem)
            if period.is_finalized:
                messages.error(request, 'ช่วงคะแนนนี้สรุปคะแนนและล็อกไว้แล้ว ไม่สามารถแก้ไขได้')
                return _scores_redir(period.id)
            calc_mode = (request.POST.get('score_calc_mode') or period.score_calc_mode or ScorePeriod.CALC_DIRECT).strip()
            if calc_mode not in (ScorePeriod.CALC_DIRECT, ScorePeriod.CALC_PROPORTIONAL):
                calc_mode = ScorePeriod.CALC_DIRECT
            period.name = (request.POST.get('name') or period.name).strip()
            period.order_no = _safe_int(request.POST.get('order_no'), period.order_no, min_val=1)
            period.max_score = _safe_float(request.POST.get('max_score'), period.max_score, min_val=1.0)
            period.score_calc_mode = calc_mode
            period.note = (request.POST.get('note') or '').strip()
            period.save()
            recalculate_period_students_scores(period)
            messages.success(request, f'อัปเดตข้อมูล "{period.name}" เรียบร้อยแล้ว')
            return _scores_redir(period.id)

        elif action == 'assign_period_activities':
            period = get_object_or_404(ScorePeriod, pk=request.POST.get('target_period_id'), academic_year=cur_yr, semester=cur_sem)
            if period.is_finalized:
                messages.error(request, 'ไม่สามารถเปลี่ยนแปลงกิจกรรมของช่วงคะแนนที่สรุปและล็อกแล้วได้')
                return _scores_redir(period.id)
            chosen_ids = {int(x) for x in request.POST.getlist('activity_ids') if str(x).isdigit()}
            # ถอดกิจกรรมเดิมที่เคยอยู่ในช่วงนี้หากไม่ได้ติ๊กเลือก (ย้ายออกได้)
            removed_acts = list(LearningActivity.objects.filter(score_period=period).exclude(id__in=chosen_ids))
            if removed_acts:
                LearningActivity.objects.filter(id__in=[a.id for a in removed_acts]).update(score_period=None)
                sync_activities_score_period(removed_acts, None)
            # ดึงเฉพาะกิจกรรมในภาคเรียนเดียวกันที่ไม่ได้อยู่ในช่วงที่ล็อกแล้วเข้ามาในช่วงนี้
            movable = LearningActivity.objects.filter(
                id__in=chosen_ids, academic_year=cur_yr, semester=cur_sem
            ).filter(
                Q(score_period__isnull=True) | Q(score_period__is_finalized=False)
            )
            movable_list = list(movable)
            if movable_list:
                LearningActivity.objects.filter(id__in=[a.id for a in movable_list]).update(score_period=period)
                sync_activities_score_period(movable_list, period)
            recalculate_period_students_scores(period)
            messages.success(request, f'อัปเดตรายการกิจกรรมในช่วง "{period.name}" เรียบร้อยแล้ว')
            return _scores_redir(period.id)

        elif action == 'delete_period':
            period = get_object_or_404(ScorePeriod, pk=request.POST.get('target_period_id'), academic_year=cur_yr, semester=cur_sem)
            if period.is_finalized:
                messages.error(request, 'ไม่สามารถลบช่วงคะแนนที่สรุปและล็อกแล้วได้')
                return _scores_redir(period.id)
            if period.score_logs.exists():
                messages.error(request, 'ไม่สามารถลบช่วงคะแนนนี้ได้เนื่องจากมีบันทึกคะแนนแล้ว')
                return _scores_redir(period.id)
            p_name = period.name
            LearningActivity.objects.filter(score_period=period).update(score_period=None)
            period.delete()
            next_p = get_active_score_period(cur_yr, semester=cur_sem)
            messages.info(request, f'ลบ "{p_name}" เรียบร้อยแล้ว')
            return _scores_redir(next_p.id)

        elif action == 'finalize_period':
            period = get_object_or_404(ScorePeriod, pk=request.POST.get('target_period_id'), academic_year=cur_yr, semester=cur_sem)
            closed_p, next_p = finalize_score_period(period, teacher_user=request.user)
            messages.warning(
                request,
                f'สรุปคะแนนและล็อก "{closed_p.name}" เรียบร้อยแล้ว! ระบบจะไม่อนุญาตให้บวก/ลบในช่วงนี้ได้อีก และสลับไป "{next_p.name}" ให้อัตโนมัติ'
            )
            return _scores_redir(next_p.id)

        elif action == 'unfinalize_period':
            period = get_object_or_404(ScorePeriod, pk=request.POST.get('target_period_id'), academic_year=cur_yr, semester=cur_sem)
            unfinalize_score_period(period, actor=request.user)
            messages.success(
                request,
                f'ยกเลิกการสรุปคะแนนและปลดล็อก "{period.name}" เรียบร้อยแล้ว สามารถแก้ไขกิจกรรมและบวก/ลบคะแนนในช่วงนี้ได้อีกครั้ง'
            )
            return _scores_redir(period.id)

        elif action == 'award_student':
            st = get_object_or_404(User, pk=request.POST.get('student_id'))
            target_pid = request.POST.get('target_period_id') or (selected_period.id if selected_period else '')
            period = get_object_or_404(ScorePeriod, pk=target_pid, academic_year=cur_yr, semester=cur_sem)
            if period.is_finalized:
                messages.error(
                    request,
                    f'ช่วงคะแนน "{period.name}" สรุปคะแนนและล็อกไว้แล้ว! ไม่สามารถบวกหรือลบคะแนนในส่วนนี้ได้ กรุณาไปดำเนินการในช่วงคะแนนถัดไป'
                )
                return _scores_redir(period.id)

            rule_id = request.POST.get('rule_id')
            custom_points = request.POST.get('custom_points')
            custom_note = (request.POST.get('custom_reason') or '').strip()

            if custom_points not in (None, ''):
                pts = abs(float(custom_points))
                ctype = request.POST.get('custom_type', ScoreRule.TYPE_PLUS)
                signed_pts = pts if ctype == ScoreRule.TYPE_PLUS else -pts
                ScoreLog.objects.create(
                    student=st,
                    score_period=period,
                    academic_year=getattr(period, 'academic_year', '') or cur_yr,
                    semester=period.semester,
                    points=signed_pts,
                    reason=custom_note or f'{"บวก" if signed_pts >= 0 else "ลบ"}คะแนนใน {period.name}',
                    source_module='manual',
                    awarded_by=request.user,
                )
                messages.success(request, f'บันทึก {signed_pts:+g} คะแนน ให้ {st.get_full_name()} ใน {period.name} เรียบร้อยแล้ว')
            else:
                rule = get_object_or_404(ScoreRule, pk=rule_id, semester=cur_sem)
                ScoreLog.objects.create(
                    student=st,
                    rule=rule,
                    score_period=period,
                    academic_year=getattr(period, 'academic_year', '') or cur_yr,
                    semester=period.semester,
                    points=rule.signed_points,
                    reason=custom_note or rule.name,
                    source_module='manual',
                    awarded_by=request.user,
                )
                messages.success(request, f'บันทึกคะแนน {rule} ให้กับ {st.get_full_name()} ใน {period.name} เรียบร้อยแล้ว')
            return _scores_redir(period.id)

    rules_qs = ScoreRule.objects.filter(semester=cur_sem)
    if not games_on_sem:
        rules_qs = rules_qs.exclude(code__in=GAME_SCORE_RULE_CODES)
    rules = list(rules_qs.order_by('is_auto', 'id'))
    system_rule_link_map = dict(sem_link_choices)
    auto_rules = []
    manual_rules = []
    for r in rules:
        r.linked_label = system_rule_link_map.get(r.code, '')
        if r.is_auto:
            auto_rules.append(r)
        else:
            manual_rules.append(r)
    classrooms = list(get_semester_classrooms(cur_sem))
    students = list(get_active_students_qs(cur_yr, room_code=room_code).order_by('class_number'))
    period_logs_map = compute_student_period_scores(
        selected_period,
        ScoreLog.objects.filter(score_period=selected_period, student__room_code=room_code),
        student_ids=[st.id for st in students],
    )
    student_rows = []
    for st in students:
        pstat = period_logs_map.get(
            st.id, {'raw_activity': 0.0, 'activity': 0.0, 'plus': 0.0, 'minus': 0.0, 'net': 0.0}
        )
        student_rows.append({
            'student': st,
            'raw_activity_pts': round(pstat['raw_activity'], 2),
            'activity_pts': round(pstat['activity'], 2),
            'plus_pts': round(pstat['plus'], 2),
            'minus_pts': round(pstat['minus'], 2),
            'period_raw_net': round(float(pstat.get('raw_net', pstat['net'])), 2),
            'period_was_capped': bool(pstat.get('was_capped')),
            'period_net': round(pstat['net'], 2),
        })

    all_activities = list(
        LearningActivity.objects.filter(academic_year=cur_yr, semester=cur_sem)
        .select_related('score_period')
        .order_by('score_period__order_no', 'order_no', 'id')
    )
    period_activity_ids = {a.id for a in all_activities if a.score_period_id == selected_period.id}
    recent_logs = ScoreLog.objects.filter(score_period=selected_period).select_related('student', 'rule', 'score_period').order_by('-created_at')[:30]
    selected_period_structure = compute_period_structure(selected_period) if selected_period else None
    selected_period_raw_act_sum = (
        round(sum(float(a.max_score or 0) for a in selected_period.activities.all()), 1)
        if selected_period else 0.0
    )

    return render(request, 'teacher/scores.html', {
        'rules': rules,
        'auto_rules': auto_rules,
        'manual_rules': manual_rules,
        'system_rule_link_choices': sem_link_choices,
        'classrooms': classrooms,
        'periods': periods,
        'selected_period_id': selected_period.id if selected_period else None,
        'selected_room': room_code,
        'selected_period': selected_period,
        'selected_period_structure': selected_period_structure,
        'selected_period_raw_act_sum': selected_period_raw_act_sum,
        'calc_mode_choices': ScorePeriod.CALC_MODE_CHOICES,
        'active_period': active_period,
        'all_activities': all_activities,
        'period_activity_ids': period_activity_ids,
        'students': students,
        'student_rows': student_rows,
        'recent_logs': recent_logs,
    })


# =============================================================================
# (ฝั่งครู) จัดการและสรุปคะแนนกิจกรรมเรียงลำดับ (DSBasicSorting)
# =============================================================================


# =============================================================================
# (ฝั่งครู) จัดการห้อง Bingo, หมุนวงล้อออกเลข, และดูสถิติ Bingo แยกห้อง/กลุ่ม
# =============================================================================


# =============================================================================
# (ฝั่งครู) จัดการระบบสุ่ม Debsirin Lotto (ใช้เลขประจำตัวนักเรียน 5 หลัก)
# =============================================================================


# =============================================================================
# หน้าสำหรับ Admin (ผู้ดูแลระบบสูงสุด - ข้อ 4 สำหรับ Admin)
# =============================================================================
@admin_required
def admin_manage_staff_view(request):
    """
    A.2 จัดการผู้ดูแล (รวมตั้งค่า 1-Session ต่อบัญชี และ Session ออนไลน์):
    - เพิ่มบัญชีด้วย username/password หรือระบุเป็นอีเมลโรงเรียน @debsirin.ac.th
    - ตั้งค่านโยบายจำกัด 1 Session ต่อบัญชี และตัดการเชื่อมต่อ Session ที่ออนไลน์อยู่
    """
    setting = SystemSetting.get()
    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'create_staff':
            role = request.POST.get('role', User.ROLE_TEACHER)
            username = (request.POST.get('username') or '').strip()
            email = (request.POST.get('email') or '').strip().lower()
            password = (request.POST.get('password') or '1234').strip()
            fname = (request.POST.get('first_name') or '').strip()
            lname = (request.POST.get('last_name') or '').strip()
            allow_oauth = (request.POST.get('allow_google_oauth') == '1')

            if not username and email:
                username = email.split('@')[0]

            if not username:
                messages.error(request, 'กรุณาระบุ Username หรืออีเมลโรงเรียน @debsirin.ac.th')
            elif User.objects.filter(username__iexact=username).exists():
                messages.error(request, f'ชื่อผู้ใช้ {username} มีอยู่ในระบบแล้ว')
            else:
                u = User.objects.create_user(
                    username=username,
                    password=password,
                    email=email,
                    first_name=fname or username,
                    last_name=lname,
                    role=role if role in (User.ROLE_ADMIN, User.ROLE_TEACHER) else User.ROLE_TEACHER,
                    allow_google_oauth=allow_oauth,
                    is_superuser=(role == User.ROLE_ADMIN),
                )
                messages.success(
                    request,
                    f'เพิ่มบัญชี {u.get_role_display()} "{u.username}" (อีเมล: {u.email or "-"}) เรียบร้อยแล้ว'
                )
                return redirect('core:admin_manage_staff')

        elif action == 'delete_staff':
            target = get_object_or_404(User, pk=request.POST.get('user_id'))
            if target.pk == request.user.pk:
                messages.error(request, 'ไม่สามารถลบบัญชีที่กำลังล็อกอินอยู่ได้')
            else:
                target.delete()
                messages.info(request, 'ลบบัญชีผู้ดูแลเรียบร้อยแล้ว')
            return redirect('core:admin_manage_staff')

        elif action == 'save_policy':
            setting.enforce_single_session_student = (request.POST.get('enforce_single_session_student') == '1')
            setting.enforce_single_session_staff = (request.POST.get('enforce_single_session_staff') == '1')
            setting.save(update_fields=['enforce_single_session_student', 'enforce_single_session_staff'])
            messages.success(request, 'บันทึกนโยบายจำกัด 1 Session ต่อบัญชีเรียบร้อยแล้ว')
            return redirect('core:admin_manage_staff')

        elif action == 'revoke_session':
            sess = get_object_or_404(UserSession, pk=request.POST.get('session_id'))
            sess.is_active = False
            sess.save(update_fields=['is_active'])
            User.objects.filter(pk=sess.user_id, current_session_key=sess.session_token).update(
                current_session_key='', current_device_info=''
            )
            messages.info(request, f'ตัดการเชื่อมต่อ Session ของ {sess.user.get_full_name()} เรียบร้อยแล้ว')
            return redirect('core:admin_manage_staff')

    staff_users = User.objects.filter(role__in=[User.ROLE_ADMIN, User.ROLE_TEACHER]).order_by('role', 'username')
    active_sessions = UserSession.objects.filter(is_active=True).select_related('user').order_by('-last_active')[:60]
    return render(request, 'admin_panel/manage_staff.html', {
        'staff_users': staff_users,
        'setting': setting,
        'active_sessions': active_sessions,
    })


@admin_required
def admin_oauth_settings_view(request):
    """ตั้งค่าทั่วไป สีธีมผู้ดูแล/นักเรียน เมนูเกม ปีการศึกษา Google OAuth (@debsirin.ac.th) และ AI API"""
    ensure_academic_year_exists()
    setting = SystemSetting.get()
    if request.method == 'POST':
        prev_sem = (setting.current_semester or SystemSetting.SEMESTER_2).strip()
        action = (request.POST.get('action') or 'save_all').strip()

        def _save_eduprint_from_post(clear_key=False):
            return update_eduprint_env_config(
                base_url=request.POST.get('eduprint_api_base_url'),
                new_api_key=request.POST.get('eduprint_api_key_new'),
                clear_api_key=clear_key,
                ttl_seconds=request.POST.get('eduprint_meta_ttl_seconds'),
                timeout_seconds=request.POST.get('eduprint_api_timeout_seconds'),
            )

        if action == 'save_eduprint_api':
            try:
                _save_eduprint_from_post()
                messages.success(request, 'บันทึกการตั้งค่า EDUPRINT API ลงไฟล์ .env และโหลดค่าใหม่เรียบร้อยแล้ว')
            except ValueError as exc:
                messages.error(request, str(exc))
            return redirect(f"{reverse('core:admin_oauth_settings')}#setTabEduprint")

        if action == 'clear_eduprint_key':
            try:
                _save_eduprint_from_post(clear_key=True)
                messages.info(request, 'ล้างค่า EDUPRINT_API_KEY ในไฟล์ .env เรียบร้อยแล้ว')
            except ValueError as exc:
                messages.error(request, str(exc))
            return redirect(f"{reverse('core:admin_oauth_settings')}#setTabEduprint")

        if action == 'test_eduprint_api':
            try:
                _save_eduprint_from_post()
            except ValueError as exc:
                messages.error(request, str(exc))
                return redirect(f"{reverse('core:admin_oauth_settings')}#setTabEduprint")
            res = get_eduprint_client().sync(force=True)
            if not res.get('ok'):
                messages.error(request, f"ทดสอบเชื่อมต่อ EDUPRINT ไม่สำเร็จ: {res.get('error') or 'เชื่อมต่อไม่ได้'}")
            elif res.get('is_offline_fallback'):
                messages.warning(
                    request,
                    f"เชื่อมต่อ EDUPRINT ไม่ได้ ({res.get('warning') or 'โหมดออฟไลน์'}) — ใช้แคชสำรองในเครื่องแทน",
                )
            elif res.get('not_modified'):
                messages.info(
                    request,
                    f"เชื่อมต่อ EDUPRINT สำเร็จ (304 Not Modified · data_version: {res.get('data_version') or '-'})",
                )
            else:
                messages.success(
                    request,
                    f"เชื่อมต่อและซิงก์ EDUPRINT สำเร็จ: นักเรียน {res.get('student_count', 0)} คน, "
                    f"ห้อง {res.get('room_count', 0)} ห้อง (data_version: {res.get('data_version') or '-'})",
                )
            return redirect(f"{reverse('core:admin_oauth_settings')}#setTabEduprint")

        if action == 'reset_theme_colors':
            target_sem = (request.POST.get('theme_editing_semester') or prev_sem).strip()
            if target_sem == SystemSetting.SEMESTER_1:
                setting.semester1_theme_colors_json = '{}'
                setting.save(update_fields=['semester1_theme_colors_json', 'updated_at'])
            else:
                setting.theme_colors_json = '{}'
                setting.save(update_fields=['theme_colors_json', 'updated_at'])
            messages.success(request, f'รีเซ็ตชุดสีธีมภาคเรียนที่ {target_sem} กลับสู่สีมาตรฐานเรียบร้อยแล้ว')
            return redirect('core:admin_oauth_settings')

        if action == 'verify_default_gdrive':
            if request.POST.get('clear_gdrive_service_account_json') == '1':
                setting.gdrive_service_account_json = ''
            else:
                sa_new = (request.POST.get('gdrive_service_account_json') or '').strip()
                if sa_new:
                    setting.gdrive_service_account_json = sa_new
            df_raw = (request.POST.get('gdrive_default_folder_url') or setting.gdrive_default_folder_url or '').strip()
            setting.gdrive_default_folder_url = df_raw
            res = verify_gdrive_folder_access(df_raw, setting=setting)
            setting.gdrive_default_folder_verified = bool(res.get('ok'))
            if res.get('ok') and res.get('folder_url'):
                setting.gdrive_default_folder_url = res['folder_url']
            setting.save()
            if res.get('ok'):
                messages.success(request, res['message'])
            else:
                messages.error(request, res['message'])
            return redirect('core:admin_oauth_settings')

        if 'site_title' in request.POST:
            st_title = (request.POST.get('site_title') or '').strip()[:150]
            if st_title:
                setting.site_title = st_title
        if 'site_subtitle' in request.POST:
            setting.site_subtitle = (request.POST.get('site_subtitle') or '').strip()[:200]
        if 'last_activity_max_score' in request.POST:
            raw_ms = (request.POST.get('last_activity_max_score') or '').strip()
            try:
                setting.last_activity_max_score = max(1.0, float(raw_ms))
            except ValueError:
                pass
        if 'sidebar_heading_size_px' in request.POST:
            raw_fs = (request.POST.get('sidebar_heading_size_px') or '').strip()
            try:
                setting.sidebar_heading_size_px = max(11, min(22, int(raw_fs)))
            except ValueError:
                pass
        if request.POST.get('game_toggles_present') == '1':
            setting.sorting_menu_open = (request.POST.get('sorting_menu_open') == '1')
            setting.bingo_menu_open = (request.POST.get('bingo_menu_open') == '1')
            setting.lotto_menu_open = (request.POST.get('lotto_menu_open') == '1')

        if 'allowed_oauth_domain' in request.POST:
            setting.allowed_oauth_domain = (request.POST.get('allowed_oauth_domain') or 'debsirin.ac.th').strip().lstrip('@')
        if 'google_client_id' in request.POST:
            setting.google_client_id = (request.POST.get('google_client_id') or '').strip()
        if 'ai_provider' in request.POST:
            setting.ai_provider = request.POST.get('ai_provider') or 'gemini'
        for _sec_field, _clr_key in (
            ('google_client_secret', 'clear_google_client_secret'),
            ('gemini_api_key', 'clear_gemini_api_key'),
            ('claude_api_key', 'clear_claude_api_key'),
            ('gdrive_service_account_json', 'clear_gdrive_service_account_json'),
        ):
            if request.POST.get(_clr_key) == '1':
                setattr(setting, _sec_field, '')
            else:
                _new_sec = (request.POST.get(_sec_field) or '').strip()
                if _new_sec:
                    setattr(setting, _sec_field, _new_sec)
        if 'attendance_check_ip_prefix' in request.POST:
            setting.attendance_check_ip_prefix = (request.POST.get('attendance_check_ip_prefix') or '').strip()
        if 'allow_multi_room_attendance' in request.POST:
            setting.allow_multi_room_attendance = (request.POST.get('allow_multi_room_attendance') == '1')

        raw_ay = (request.POST.get('current_academic_year') or '').strip()[:20]
        ay_error_msg = ''
        if raw_ay and raw_ay != setting.current_academic_year:
            if AcademicYear.objects.filter(year=raw_ay).exists():
                switch_current_academic_year(raw_ay)
                setting = SystemSetting.get()
            else:
                ay_error_msg = f'ยังไม่ได้สร้างปีการศึกษา "{raw_ay}" กรุณากดปุ่ม "ขึ้นปีการศึกษาใหม่" เพื่อสร้างก่อนใช้งาน'

        if request.POST.get('semester_config_present') == '1':
            new_sem = (request.POST.get('current_semester') or '2').strip()
            if new_sem not in (SystemSetting.SEMESTER_1, SystemSetting.SEMESTER_2):
                new_sem = SystemSetting.SEMESTER_2
            setting.current_semester = new_sem
            setting.set_semester_rooms(SystemSetting.SEMESTER_1, request.POST.getlist('semester1_rooms'))
            setting.set_semester_rooms(SystemSetting.SEMESTER_2, request.POST.getlist('semester2_rooms'))
            raw_hr = (request.POST.get('homeroom_class_code') or '').strip()[:20]
            setting.homeroom_class_code = raw_hr.zfill(2) if raw_hr.isdigit() and len(raw_hr) < 2 else raw_hr
        elif 'homeroom_class_code' in request.POST:
            raw_hr = (request.POST.get('homeroom_class_code') or '').strip()[:20]
            setting.homeroom_class_code = raw_hr.zfill(2) if raw_hr.isdigit() and len(raw_hr) < 2 else raw_hr

        if 'gdrive_default_folder_url' in request.POST:
            new_gd_url = (request.POST.get('gdrive_default_folder_url') or '').strip()[:500]
            if new_gd_url != setting.gdrive_default_folder_url:
                setting.gdrive_default_folder_verified = False
            setting.gdrive_default_folder_url = new_gd_url

        theme_sem = (request.POST.get('theme_editing_semester') or prev_sem).strip()
        if any(f'theme_{k}' in request.POST for k in SystemSetting.DEFAULT_THEME_COLORS):
            theme_data = setting.get_theme_colors(theme_sem)
            for key in SystemSetting.DEFAULT_THEME_COLORS:
                raw_hex = (request.POST.get(f'theme_{key}') or '').strip()
                if re.match(r'^#[0-9a-fA-F]{6}$', raw_hex):
                    theme_data[key] = raw_hex
            if theme_sem == SystemSetting.SEMESTER_1:
                setting.semester1_theme_colors_json = json.dumps(theme_data, ensure_ascii=False)
            else:
                setting.theme_colors_json = json.dumps(theme_data, ensure_ascii=False)
        setting.save()
        if setting.current_semester != prev_sem:
            ensure_default_score_rules(semester=setting.current_semester)
            recalculate_all_students_total_scores(academic_year=setting.current_academic_year)
        if setting.current_semester == SystemSetting.SEMESTER_1:
            ensure_default_clang_lessons(academic_year=setting.current_academic_year, created_by=request.user)
            ensure_video_worksheets_from_lessons(
                academic_year=setting.current_academic_year,
                semester=SystemSetting.SEMESTER_1,
                created_by=request.user,
            )
        eduprint_err_msg = ''
        if request.POST.get('eduprint_config_present') == '1':
            try:
                _save_eduprint_from_post()
            except ValueError as exc:
                eduprint_err_msg = str(exc)

        if ay_error_msg:
            messages.error(request, ay_error_msg)
        elif eduprint_err_msg:
            messages.error(request, eduprint_err_msg)
        else:
            messages.success(request, 'บันทึกการตั้งค่าระบบ ปีการศึกษา ภาคเรียน สีธีม Google OAuth AI API และ Google Drive เรียบร้อยแล้ว')
        return redirect('core:admin_oauth_settings')

    cur_yr = (setting.current_academic_year or '2569').strip()
    academic_years = list(AcademicYear.objects.order_by('-year', '-created_at'))
    suggested_next_year = str(int(cur_yr) + 1) if cur_yr.isdigit() else f'{cur_yr}_new'
    oauth_cfg = get_google_oauth_config(setting)
    classrooms_all = list(Classroom.objects.all().order_by('grade_level', 'code'))
    return render(request, 'admin_panel/oauth_settings.html', {
        'setting': setting,
        'theme_colors': setting.get_theme_colors(setting.current_semester),
        'academic_years': academic_years,
        'suggested_next_year': suggested_next_year,
        'google_oauth_config': oauth_cfg,
        'google_oauth_redirect_uri': build_google_oauth_redirect_uri(request),
        'classrooms_all': classrooms_all,
        'semester1_rooms': set(setting.get_semester_rooms(SystemSetting.SEMESTER_1)),
        'semester2_rooms': set(setting.get_semester_rooms(SystemSetting.SEMESTER_2)),
        'eduprint_config': get_eduprint_config_summary(),
        'eduprint_status': get_eduprint_client().get_status(),
    })


@admin_required
def admin_session_settings_view(request):
    """ตั้งค่า Session (บังคับ 1 session ต่อบัญชี) และดู/เตะ Session ที่กำลังออนไลน์"""
    setting = SystemSetting.get()
    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'save_policy':
            setting.enforce_single_session_student = (request.POST.get('enforce_single_session_student') == '1')
            setting.enforce_single_session_staff = (request.POST.get('enforce_single_session_staff') == '1')
            setting.save(update_fields=['enforce_single_session_student', 'enforce_single_session_staff'])
            messages.success(request, 'บันทึกนโยบายจำกัด 1 Session ต่อบัญชีเรียบร้อยแล้ว')
        elif action == 'revoke_session':
            sess = get_object_or_404(UserSession, pk=request.POST.get('session_id'))
            sess.is_active = False
            sess.save(update_fields=['is_active'])
            User.objects.filter(pk=sess.user_id, current_session_key=sess.session_token).update(
                current_session_key='', current_device_info=''
            )
            messages.info(request, f'ตัดการเชื่อมต่อ Session ของ {sess.user.get_full_name()} เรียบร้อยแล้ว')
        return redirect('core:admin_session_settings')

    active_sessions = UserSession.objects.filter(is_active=True).select_related('user').order_by('-last_active')[:60]
    return render(request, 'admin_panel/session_settings.html', {
        'setting': setting,
        'active_sessions': active_sessions,
    })


@admin_required
def admin_rank_settings_view(request):
    """ตั้งค่าระดับถ้วยรางวัลตามช่วงคะแนนรวมทั้ง 2 ช่วง (คิดเป็น % เต็ม 100%) พร้อมอัปโหลดรูปถ้วยรางวัลแทนได้"""
    tiers = ensure_default_score_rank_tiers()
    if request.method == 'POST':
        action = (request.POST.get('action') or 'save_ranks').strip()
        if action == 'reset_defaults':
            ensure_default_score_rank_tiers(reset=True)
            messages.success(request, 'คืนค่าระดับตามช่วงคะแนน (% และรูปถ้วยรางวัลมาตรฐาน) เรียบร้อยแล้ว')
            return redirect('core:admin_rank_settings')

        for tier in tiers:
            raw_name = (request.POST.get(f'name_{tier.id}') or '').strip()
            if raw_name:
                tier.name = raw_name[:60]
            op = (request.POST.get(f'operator_{tier.id}') or tier.operator).strip()
            if op in (ScoreRankTier.OP_GTE, ScoreRankTier.OP_GT):
                tier.operator = op
            raw_pct = (request.POST.get(f'min_percent_{tier.id}') or '').strip()
            if raw_pct != '':
                try:
                    tier.min_percent = max(0.0, min(100.0, round(float(raw_pct), 2)))
                except ValueError:
                    pass
            raw_col = (request.POST.get(f'color_{tier.id}') or '').strip()
            if re.match(r'^#[0-9a-fA-F]{6}$', raw_col):
                tier.color_hex = raw_col
            if request.POST.get(f'reset_icon_{tier.id}') == '1' and tier.custom_icon:
                tier.custom_icon.delete(save=False)
                tier.custom_icon = None
            up_icon = request.FILES.get(f'custom_icon_{tier.id}')
            if up_icon and not is_dangerous_upload_filename(up_icon.name)[0]:
                tier.custom_icon = up_icon
            tier.save()

        messages.success(request, 'บันทึกการตั้งค่าระดับตามช่วงคะแนน (%) และรูปถ้วยรางวัลเรียบร้อยแล้ว')
        return redirect('core:admin_rank_settings')

    periods = list(
        ScorePeriod.objects.filter(academic_year=get_current_academic_year(), semester=get_current_semester()).order_by('order_no', 'id')
    )
    for p in periods:
        p.effective_max = get_effective_period_max_score(p)
    overall_max = round(sum(float(p.effective_max or 0.0) for p in periods), 2)
    return render(request, 'admin_panel/rank_settings.html', {
        'tiers': tiers,
        'periods': periods,
        'overall_max': overall_max,
    })


@admin_required
def admin_data_files_view(request):
    """เมนูไฟล์ข้อมูล & ขึ้นปีการศึกษาใหม่: สร้างปีการศึกษา คัดลอกบทเรียน/กิจกรรม รีเซ็ตเกม และลบข้อมูล/ไฟล์สะสมพร้อมตรวจรหัสผ่าน Admin ล่าสุด"""
    ensure_academic_year_exists()
    setting = SystemSetting.get()
    selected_year = (request.GET.get('year') or request.POST.get('filter_year') or '').strip()

    if request.method == 'POST':
        action = (request.POST.get('action') or '').strip()
        if action == 'create_academic_year':
            new_year = (request.POST.get('new_year') or '').strip()[:20]
            source_year = (request.POST.get('source_year') or setting.current_academic_year or '2569').strip()[:20]
            ay_title = (request.POST.get('title') or '').strip()[:120]
            try:
                ay = create_new_academic_year(
                    new_year, source_year=source_year, title=ay_title, created_by=request.user
                )
                messages.success(
                    request,
                    f'สร้างและเปิดใช้งานปีการศึกษาใหม่ "{ay.year}" เรียบร้อยแล้ว! '
                    f'ระบบรีเซ็ตเกมทั้งหมด (Sorting, Bingo, ID LOTTO) และแยกฐานข้อมูลนักเรียนเพื่อรองรับการอัปโหลดรายชื่อใหม่แล้ว '
                    f'กรุณาเลือกคัดลอกบทเรียน/กิจกรรมจากปี {source_year} ด้านล่าง'
                )
                return redirect(f'/admin-panel/data-files/?copy_from={source_year}&setup_new_year={ay.year}#copyFromPrevYearCard')
            except ValueError as ex:
                messages.error(request, str(ex))
            return redirect('core:admin_data_files')

        if action == 'copy_from_year':
            src_y = (request.POST.get('source_year') or '').strip()
            tgt_y = (request.POST.get('target_year') or setting.current_academic_year or '').strip()
            lesson_ids = request.POST.getlist('lesson_ids')
            activity_ids = request.POST.getlist('activity_ids')
            try:
                res = copy_lessons_and_activities_to_academic_year(
                    src_y,
                    tgt_y,
                    lesson_ids=lesson_ids,
                    activity_ids=activity_ids,
                    created_by=request.user,
                )
                skip_txt = (
                    f' (ข้ามรายการที่เคยคัดลอกแล้ว: บทเรียน {res["lessons_skipped"]}, กิจกรรม {res["activities_skipped"]})'
                    if (res['lessons_skipped'] or res['activities_skipped']) else ''
                )
                messages.success(
                    request,
                    f'คัดลอกจากปีการศึกษา {src_y} เข้าสู่ปีการศึกษา {tgt_y} สำเร็จ: '
                    f'บทเรียน {res["lessons_copied"]} บทเรียน, กิจกรรม {res["activities_copied"]} กิจกรรม{skip_txt}'
                )
            except ValueError as ex:
                messages.error(request, str(ex))
            return redirect(f'/admin-panel/data-files/?copy_from={src_y}&setup_new_year={tgt_y}#copyFromPrevYearCard')

        if action == 'switch_academic_year':
            tgt_y = (request.POST.get('target_year') or '').strip()
            try:
                ay = switch_current_academic_year(tgt_y)
                messages.success(request, f'สลับปีการศึกษาปัจจุบันเป็น "{ay.year}" เรียบร้อยแล้ว')
            except ValueError as ex:
                messages.error(request, str(ex))
            return redirect('core:admin_data_files')

        if action == 'edit_academic_year':
            tgt_y = (request.POST.get('target_year') or '').strip()
            new_title = (request.POST.get('new_title') or '').strip()
            new_year_code = (request.POST.get('new_year_code') or '').strip()
            try:
                ay = update_academic_year_info(tgt_y, new_title=new_title, new_year_code=new_year_code)
                messages.success(request, f'อัปเดตข้อมูลปีการศึกษา "{ay.year}" ({ay.title}) เรียบร้อยแล้ว')
            except ValueError as ex:
                messages.error(request, str(ex))
            return redirect('core:admin_data_files')

        target_year = (request.POST.get('target_year') or '').strip()
        admin_pwd = request.POST.get('admin_password') or ''
        if not verify_admin_latest_password(request.user, admin_pwd):
            messages.error(request, 'รหัสผ่าน Admin ไม่ถูกต้อง! กรุณากรอกรหัสผ่านล่าสุดของบัญชี Admin เพื่อยืนยันการดำเนินการ')
            qs_y = f'?year={selected_year}' if selected_year else ''
            return redirect(f'/admin-panel/data-files/{qs_y}')

        if action == 'reset_year_games':
            rst_yr = target_year or (setting.current_academic_year or '2569')
            reset_all_games_for_academic_year(
                rst_yr,
                deactivate_previous=(rst_yr == get_current_academic_year()),
                created_by=request.user,
            )
            messages.success(request, f'รีเซ็ตเกมทั้งหมด (Sorting, Bingo, ID LOTTO) ของปีการศึกษา {rst_yr} เรียบร้อยแล้ว')
        elif action == 'delete_single_file':
            file_target = (request.POST.get('file_target') or '').strip()
            cnt, freed = delete_activity_files_for_year(target_year, file_target=file_target)
            messages.success(request, f'ลบไฟล์ที่เลือก ({cnt} รายการ) เรียบร้อยแล้ว')
        elif action == 'delete_year_files':
            if not target_year:
                messages.error(request, 'กรุณาระบุปีการศึกษาที่ต้องการลบไฟล์')
            else:
                cnt, _ = delete_activity_files_for_year(target_year)
                messages.success(request, f'ลบไฟล์สะสมการทำกิจกรรมทั้งหมดของปีการศึกษา {target_year} จำนวน {cnt} ไฟล์เรียบร้อยแล้ว')
        elif action == 'clear_semester_scores':
            sem_target = (request.POST.get('file_target') or '').strip()
            if request.POST.get('confirm_delete_year') != '1':
                messages.error(request, 'กรุณาติ๊กยืนยันก่อนเคลียร์คะแนนและงานส่ง')
            elif not target_year or sem_target not in ('1', '2'):
                messages.error(request, 'กรุณาระบุปีการศึกษาและภาคเรียนให้ถูกต้อง')
            else:
                res = clear_semester_scores_and_submissions(target_year, sem_target)
                messages.success(
                    request,
                    f'เคลียร์คะแนน การส่งงาน และประวัติเช็คชื่อเฉพาะภาคเรียนที่ {sem_target} ปีการศึกษา {target_year} เรียบร้อยแล้ว '
                    f'(ลบ {res["deleted_records"]} รายการ, ไฟล์ส่งงาน {res["deleted_files"]} ไฟล์ — บทเรียน ใบงาน กฎคะแนน และอีกภาคเรียนยังอยู่ครบ)'
                )
        elif action == 'delete_year_data':
            if request.POST.get('confirm_delete_year') != '1':
                messages.error(request, 'กรุณาติ๊กยืนยันก่อนลบข้อมูลทั้งปีการศึกษา')
            elif not target_year:
                messages.error(request, 'กรุณาระบุปีการศึกษาที่ต้องการลบข้อมูล')
            else:
                res = delete_all_data_for_academic_year(target_year)
                messages.success(
                    request,
                    f'ลบข้อมูลและไฟล์กิจกรรมทั้งหมดของปีการศึกษา {target_year} เรียบร้อยแล้ว '
                    f'(ลบ {res["deleted_records"]} รายการ, ไฟล์ {res["deleted_files"]} ไฟล์, คืนพื้นที่ {res["freed_display"]})'
                )

        qs_y = f'?year={selected_year}' if selected_year else ''
        return redirect(f'/admin-panel/data-files/{qs_y}')

    summary = build_academic_year_files_summary(selected_year=selected_year)
    cur_yr = summary['current_academic_year']
    academic_years = list(AcademicYear.objects.order_by('-year', '-created_at'))
    ay_cur = next((ay for ay in academic_years if ay.year == cur_yr), None)
    suggested_next_year = str(int(cur_yr) + 1) if cur_yr.isdigit() else f'{cur_yr}_new'
    available_source_years = [y for y in summary['years'] if y != cur_yr]
    setup_new_year = (request.GET.get('setup_new_year') or '').strip()
    copy_source_year = (request.GET.get('copy_from') or '').strip()
    if not copy_source_year or copy_source_year == cur_yr:
        if ay_cur and ay_cur.copied_from_year and ay_cur.copied_from_year != cur_yr and ay_cur.copied_from_year in available_source_years:
            copy_source_year = ay_cur.copied_from_year
        elif available_source_years:
            copy_source_year = available_source_years[0]
        else:
            copy_source_year = ''

    source_lessons = []
    source_activities = []
    if copy_source_year:
        copied_lesson_ids = set(
            LessonContent.objects.filter(academic_year=cur_yr, copied_from__isnull=False).values_list('copied_from_id', flat=True)
        )
        copied_activity_ids = set(
            LearningActivity.objects.filter(academic_year=cur_yr, copied_from__isnull=False).values_list('copied_from_id', flat=True)
        )
        source_lessons = list(LessonContent.objects.filter(academic_year=copy_source_year).order_by('unit_number', 'id'))
        for l_obj in source_lessons:
            l_obj.already_copied = (l_obj.id in copied_lesson_ids)
        source_activities = list(
            LearningActivity.objects.filter(academic_year=copy_source_year).select_related('score_period').order_by('order_no', 'id')
        )
        for a_obj in source_activities:
            a_obj.already_copied = (a_obj.id in copied_activity_ids)

    return render(request, 'admin_panel/data_files.html', {
        'setting': setting,
        'selected_year': selected_year,
        'academic_years': academic_years,
        'suggested_next_year': suggested_next_year,
        'setup_new_year': setup_new_year,
        'copy_source_year': copy_source_year,
        'available_source_years': available_source_years,
        'source_lessons': source_lessons,
        'source_activities': source_activities,
        **summary,
    })


# =============================================================================
# เมนูการทำงาน (ครู / Admin): สร้างสรุปการลงคะแนนจาก Google Form & Sheet
# =============================================================================
def _apply_vote_sheet_data(report, headers, rows, auto_populate_questions=True):
    """อัปเดตข้อมูลจาก Sheet/CSV/Excel ลง VoteSummaryReport และตรวจจับคำถามอัตโนมัติ (ถ้ายังไม่มี)"""
    report.cached_headers_json = json.dumps(headers, ensure_ascii=False)
    report.cached_rows_json = json.dumps(rows, ensure_ascii=False)
    report.last_synced_at = timezone.now()

    schema = auto_detect_vote_schema(headers, rows)
    norm_headers = {normalize_header_text(h): h for h in headers}
    for attr, schema_key in (
        ('id_column_name', 'id_column_name'),
        ('room_column_name', 'room_column_name'),
        ('number_column_name', 'number_column_name'),
        ('email_column_name', 'email_column_name'),
    ):
        cur_col = getattr(report, attr, '') or ''
        cur_norm = normalize_header_text(cur_col)
        if cur_col and cur_col in headers:
            continue
        if cur_col and cur_norm in norm_headers:
            setattr(report, attr, norm_headers[cur_norm])
        elif schema[schema_key]:
            setattr(report, attr, schema[schema_key])
    report.save()

    if auto_populate_questions and not report.questions.exists():
        for idx, q_meta in enumerate(schema['questions'], start=1):
            VoteSummaryQuestion.objects.create(
                report=report,
                order_no=idx,
                title=q_meta['title'][:300],
                sheet_column_name=q_meta['sheet_column_name'][:250],
                question_type=q_meta['question_type'],
                options_json=json.dumps(q_meta.get('options') or [], ensure_ascii=False),
                include_in_report=True,
            )


@teacher_required
def teacher_vote_summary_template_view(request, report_id=None):
    """ดาวน์โหลด Template สำหรับนำเข้าข้อมูลสรุปการลงคะแนน (.xlsx / .csv)"""
    report = get_object_or_404(VoteSummaryReport, pk=report_id) if report_id else None
    fmt = (request.GET.get('fmt') or 'xlsx').strip().lower()
    suffix = f'_{report.id}' if report else '_standard'
    if fmt == 'csv':
        headers, rows = build_vote_summary_template_data(report=report)
        return csv_template_response(headers, rows, f'template_vote_summary{suffix}.csv')
    wb = build_vote_summary_template_workbook(report=report)
    return workbook_response(wb, f'template_vote_summary{suffix}.xlsx')


@teacher_required
def teacher_vote_summary_list_view(request):
    """หน้ารายการและสร้างสรุปการลงคะแนน (เมนู การทำงาน -> สร้างสรุปการลงคะแนน)"""
    cur_yr = get_current_academic_year()
    cur_sem = get_current_semester()

    if request.method == 'POST':
        action = (request.POST.get('action') or 'create_report').strip()
        if action == 'delete_report':
            rep = get_object_or_404(VoteSummaryReport, pk=_safe_int(request.POST.get('report_id'), 0))
            t_name = rep.title
            rep.delete()
            messages.info(request, f'ลบสรุปการลงคะแนน "{t_name}" เรียบร้อยแล้ว')
            return redirect('core:teacher_vote_summary_list')

        title = (request.POST.get('title') or '').strip()
        if not title:
            messages.error(request, 'กรุณาระบุชื่อรายงาน / โครงการ')
            return redirect('core:teacher_vote_summary_list')

        rep = VoteSummaryReport.objects.create(
            title=title[:250],
            subtitle=(request.POST.get('subtitle') or '').strip()[:250],
            event_date_text=(request.POST.get('event_date_text') or '').strip()[:150],
            organization_name=(request.POST.get('organization_name') or 'โรงเรียนเทพศิรินทร์').strip()[:200],
            prepared_by=(request.POST.get('prepared_by') or 'ศูนย์คอมพิวเตอร์โรงเรียนเทพศิรินทร์').strip()[:200],
            academic_year=(request.POST.get('academic_year') or cur_yr).strip()[:20] or cur_yr,
            semester=cur_sem,
            google_form_url=(request.POST.get('google_form_url') or '').strip()[:500],
            google_sheet_url=(request.POST.get('google_sheet_url') or '').strip()[:500],
            chart_color_hex=(request.POST.get('chart_color_hex') or '#b45349').strip()[:20],
            logo_image=request.FILES.get('logo_image'),
            uploaded_data_file=request.FILES.get('uploaded_data_file'),
            created_by=request.user,
        )

        for idx, img_f in enumerate(request.FILES.getlist('cover_images'), start=1):
            VoteSummaryCoverImage.objects.create(report=rep, image=img_f, order_no=idx)

        if rep.uploaded_data_file:
            try:
                headers, rows = parse_uploaded_vote_file(rep.uploaded_data_file)
                _apply_vote_sheet_data(rep, headers, rows, auto_populate_questions=True)
                messages.success(request, f'สร้างรายงาน "{rep.title}" และนำเข้าข้อมูลจากไฟล์ {len(rows)} แถวเรียบร้อยแล้ว')
            except Exception as ex:
                messages.warning(request, f'สร้างรายงานแล้ว แต่ไม่สามารถอ่านไฟล์ข้อมูลได้: {ex}')
        elif rep.google_sheet_url:
            try:
                headers, rows = fetch_google_sheet_rows(rep.google_sheet_url)
                _apply_vote_sheet_data(rep, headers, rows, auto_populate_questions=True)
                messages.success(request, f'สร้างรายงาน "{rep.title}" และดึงข้อมูลจาก Google Sheet จำนวน {len(rows)} แถวเรียบร้อยแล้ว')
            except Exception as ex:
                messages.warning(request, f'สร้างรายงาน "{rep.title}" แล้ว แต่ดึงข้อมูล Google Sheet ยังไม่สำเร็จ: {ex}')
        else:
            messages.success(request, f'สร้างสรุปการลงคะแนน "{rep.title}" เรียบร้อยแล้ว สามารถเพิ่มหัวข้อและลิงก์ Sheet ต่อได้ทันที')

        return redirect('core:teacher_vote_summary_detail', report_id=rep.id)

    reports = list(
        VoteSummaryReport.objects.prefetch_related('cover_images', 'questions').order_by('-updated_at', '-id')
    )
    academic_years = sorted(
        {cur_yr} | set(AcademicYear.objects.values_list('year', flat=True)),
        reverse=True,
    )
    return render(request, 'teacher/vote_summary_list.html', {
        'reports': reports,
        'cur_yr': cur_yr,
        'academic_years': academic_years,
    })


@teacher_required
def teacher_vote_summary_detail_view(request, report_id):
    """หน้าตั้งค่ารายงาน สรุปผลกราฟ/ค่าเฉลี่ย เช็ครายชื่อ DB (รายห้อง/รายระดับ/ทั้งหมด) และดาวน์โหลด Word/PDF"""
    report = get_object_or_404(VoteSummaryReport, pk=report_id)
    scope = (request.GET.get('scope') or request.POST.get('scope') or 'all').strip().lower()
    grade_level = (request.GET.get('grade') or request.POST.get('grade') or '').strip()
    room_code = (request.GET.get('room') or request.POST.get('room') or '').strip()

    def _detail_redir():
        params = [f'scope={scope}']
        if grade_level:
            params.append(f'grade={grade_level}')
        if room_code:
            params.append(f'room={room_code}')
        return redirect(reverse('core:teacher_vote_summary_detail', args=[report.id]) + '?' + '&'.join(params))

    if request.method == 'POST':
        action = (request.POST.get('action') or '').strip()

        if action == 'save_report_meta':
            new_title = (request.POST.get('title') or '').strip()
            if new_title:
                report.title = new_title[:250]
            report.subtitle = (request.POST.get('subtitle') or '').strip()[:250]
            report.event_date_text = (request.POST.get('event_date_text') or '').strip()[:150]
            report.organization_name = (request.POST.get('organization_name') or '').strip()[:200]
            report.prepared_by = (request.POST.get('prepared_by') or '').strip()[:200]
            report.academic_year = (request.POST.get('academic_year') or report.academic_year).strip()[:20]
            report.google_form_url = (request.POST.get('google_form_url') or '').strip()[:500]
            report.google_sheet_url = (request.POST.get('google_sheet_url') or '').strip()[:500]
            c_hex = (request.POST.get('chart_color_hex') or '').strip()
            if re.match(r'^#[0-9a-fA-F]{6}$', c_hex):
                report.chart_color_hex = c_hex
            if request.POST.get('clear_logo') == '1' and report.logo_image:
                report.logo_image.delete(save=False)
                report.logo_image = None
            if request.FILES.get('logo_image'):
                report.logo_image = request.FILES['logo_image']
            report.save()
            messages.success(request, 'บันทึกข้อมูลหน้าปกและลิงก์ฟอร์มเรียบร้อยแล้ว')
            return _detail_redir()

        elif action == 'upload_cover_images':
            files = request.FILES.getlist('cover_images')
            if not files:
                messages.warning(request, 'กรุณาเลือกรูปภาพอย่างน้อย 1 รูป')
                return _detail_redir()
            max_ord = report.cover_images.aggregate(m=Max('order_no'))['m'] or 0
            for idx, img_f in enumerate(files, start=1):
                VoteSummaryCoverImage.objects.create(report=report, image=img_f, order_no=max_ord + idx)
            messages.success(request, f'เพิ่มรูปภาพหน้าปกจำนวน {len(files)} รูปเรียบร้อยแล้ว (จัดเรียงอัตโนมัติตามจำนวนภาพ)')
            return _detail_redir()

        elif action == 'delete_cover_image':
            ci = get_object_or_404(VoteSummaryCoverImage, pk=_safe_int(request.POST.get('cover_id'), 0), report=report)
            if ci.image:
                ci.image.delete(save=False)
            ci.delete()
            for idx, item in enumerate(report.cover_images.order_by('order_no', 'id'), start=1):
                if item.order_no != idx:
                    VoteSummaryCoverImage.objects.filter(pk=item.pk).update(order_no=idx)
            messages.info(request, 'ลบรูปภาพหน้าปกเรียบร้อยแล้ว')
            return _detail_redir()

        elif action == 'move_cover_image':
            ci = get_object_or_404(VoteSummaryCoverImage, pk=_safe_int(request.POST.get('cover_id'), 0), report=report)
            direction = (request.POST.get('direction') or '').strip().lower()
            items = list(report.cover_images.order_by('order_no', 'id'))
            pos = next((i for i, x in enumerate(items) if x.id == ci.id), None)
            if pos is not None:
                if direction == 'up' and pos > 0:
                    items[pos - 1], items[pos] = items[pos], items[pos - 1]
                elif direction == 'down' and pos < len(items) - 1:
                    items[pos + 1], items[pos] = items[pos], items[pos + 1]
                for idx, x in enumerate(items, start=1):
                    VoteSummaryCoverImage.objects.filter(pk=x.pk).update(order_no=idx)
            return _detail_redir()

        elif action == 'sync_sheet':
            if 'google_sheet_url' in request.POST:
                report.google_sheet_url = (request.POST.get('google_sheet_url') or '').strip()[:500]
                report.save(update_fields=['google_sheet_url'])
            up_file = request.FILES.get('uploaded_data_file')
            replace_q = (request.POST.get('replace_questions') == '1')
            try:
                if up_file:
                    report.uploaded_data_file = up_file
                    headers, rows = parse_uploaded_vote_file(up_file)
                else:
                    headers, rows = fetch_google_sheet_rows(report.google_sheet_url)
                if replace_q:
                    report.questions.all().delete()
                _apply_vote_sheet_data(report, headers, rows, auto_populate_questions=(replace_q or not report.questions.exists()))
                messages.success(request, f'ดึงข้อมูลผลลัพธ์สำเร็จ ({len(headers)} คอลัมน์, {len(rows)} รายการ)')
            except Exception as ex:
                messages.error(request, str(ex))
            return _detail_redir()

        elif action == 'auto_detect_questions':
            headers = report.get_cached_headers()
            rows = report.get_cached_rows()
            if not headers:
                messages.warning(request, 'ยังไม่มีข้อมูลคอลัมน์ กรุณาดึงข้อมูลจาก Google Sheet หรืออัปโหลดไฟล์ CSV/Excel ก่อน')
                return _detail_redir()
            if request.POST.get('replace_questions') == '1':
                report.questions.all().delete()
            existing_cols = set(report.questions.values_list('sheet_column_name', flat=True))
            schema = auto_detect_vote_schema(headers, rows)
            max_ord = report.questions.aggregate(m=Max('order_no'))['m'] or 0
            added = 0
            for q_meta in schema['questions']:
                if q_meta['sheet_column_name'] in existing_cols:
                    continue
                max_ord += 1
                VoteSummaryQuestion.objects.create(
                    report=report,
                    order_no=max_ord,
                    title=q_meta['title'][:300],
                    sheet_column_name=q_meta['sheet_column_name'][:250],
                    question_type=q_meta['question_type'],
                    options_json=json.dumps(q_meta.get('options') or [], ensure_ascii=False),
                    include_in_report=True,
                )
                added += 1
            messages.success(request, f'ตรวจจับและเพิ่มหัวข้อคำถามให้อัตโนมัติ {added} ข้อเรียบร้อยแล้ว')
            return _detail_redir()

        elif action == 'save_db_columns':
            report.id_column_name = (request.POST.get('id_column_name') or '').strip()[:200]
            report.room_column_name = (request.POST.get('room_column_name') or '').strip()[:200]
            report.number_column_name = (request.POST.get('number_column_name') or '').strip()[:200]
            report.email_column_name = (request.POST.get('email_column_name') or '').strip()[:200]
            report.save(update_fields=['id_column_name', 'room_column_name', 'number_column_name', 'email_column_name', 'updated_at'])
            messages.success(request, 'บันทึกการจับคู่คอลัมน์ตรวจสอบรายชื่อกับฐานข้อมูลนักเรียนเรียบร้อยแล้ว')
            return _detail_redir()

        elif action == 'add_question':
            q_title = (request.POST.get('title') or '').strip()
            if not q_title:
                messages.warning(request, 'กรุณาระบุชื่อหัวข้อคำถาม')
                return _detail_redir()
            q_type = (request.POST.get('question_type') or VoteSummaryQuestion.TYPE_RATING).strip()
            if q_type not in dict(VoteSummaryQuestion.TYPE_CHOICES):
                q_type = VoteSummaryQuestion.TYPE_RATING
            raw_opts = (request.POST.get('options_text') or '').strip()
            opts = [x.strip() for x in raw_opts.splitlines() if x.strip()] if raw_opts else []
            max_ord = report.questions.aggregate(m=Max('order_no'))['m'] or 0
            VoteSummaryQuestion.objects.create(
                report=report,
                order_no=_safe_int(request.POST.get('order_no'), max_ord + 1, min_val=1),
                title=q_title[:300],
                sheet_column_name=((request.POST.get('sheet_column_name') or q_title).strip())[:250],
                question_type=q_type,
                options_json=json.dumps(opts, ensure_ascii=False),
                include_in_report=True,
            )
            messages.success(request, f'เพิ่มหัวข้อ "{q_title}" เรียบร้อยแล้ว')
            return _detail_redir()

        elif action == 'update_question':
            q_obj = get_object_or_404(VoteSummaryQuestion, pk=_safe_int(request.POST.get('question_id'), 0), report=report)
            new_t = (request.POST.get('title') or '').strip()
            if new_t:
                q_obj.title = new_t[:300]
            q_obj.order_no = _safe_int(request.POST.get('order_no'), q_obj.order_no, min_val=1)
            q_obj.sheet_column_name = (request.POST.get('sheet_column_name') or q_obj.sheet_column_name).strip()[:250]
            q_type = (request.POST.get('question_type') or q_obj.question_type).strip()
            if q_type in dict(VoteSummaryQuestion.TYPE_CHOICES):
                q_obj.question_type = q_type
            raw_opts = (request.POST.get('options_text') or '').strip()
            if 'options_text' in request.POST:
                opts = [x.strip() for x in raw_opts.splitlines() if x.strip()]
                q_obj.options_json = json.dumps(opts, ensure_ascii=False)
            q_obj.include_in_report = (request.POST.get('include_in_report') == '1')
            q_obj.save()
            messages.success(request, f'อัปเดตหัวข้อ "{q_obj.title}" เรียบร้อยแล้ว')
            return _detail_redir()

        elif action == 'delete_question':
            q_obj = get_object_or_404(VoteSummaryQuestion, pk=_safe_int(request.POST.get('question_id'), 0), report=report)
            q_title = q_obj.title
            q_obj.delete()
            messages.info(request, f'ลบหัวข้อ "{q_title}" เรียบร้อยแล้ว')
            return _detail_redir()

        elif action == 'save_qualitative_summary':
            report.qualitative_summary_text = (request.POST.get('qualitative_summary_text') or '').strip()
            report.save(update_fields=['qualitative_summary_text', 'updated_at'])
            messages.success(request, 'บันทึกสรุปคำชื่นชม ข้อเสนอแนะ อุปสรรค และปัญหาเรียบร้อยแล้ว')
            return _detail_redir()

        elif action == 'generate_qualitative_summary':
            analysis_cur = analyze_vote_summary_report(report, scope=scope, grade_level=grade_level, room_code=room_code)
            summary_txt = generate_qualitative_summary_text(report, analysis_cur)
            if summary_txt:
                report.qualitative_summary_text = summary_txt
                report.save(update_fields=['qualitative_summary_text', 'updated_at'])
                messages.success(request, 'สังเคราะห์สรุปคำชื่นชม ข้อเสนอแนะ อุปสรรค และปัญหาอัตโนมัติเรียบร้อยแล้ว')
            else:
                messages.warning(request, 'ไม่พบคำตอบข้อความ/ข้อเสนอแนะสำหรับนำมาสรุป')
            return _detail_redir()

    analysis = analyze_vote_summary_report(report, scope=scope, grade_level=grade_level, room_code=room_code)
    questions = list(report.questions.order_by('order_no', 'id'))
    for qm in questions:
        qm.options_text = '\n'.join(qm.get_options_list())
    cover_images = list(report.cover_images.order_by('order_no', 'id'))
    classrooms = list(Classroom.objects.all().order_by('grade_level', 'code'))
    grade_levels = sorted({str(c.grade_level) for c in classrooms if c.grade_level})
    academic_years = sorted(
        {get_current_academic_year(), report.academic_year} | set(AcademicYear.objects.values_list('year', flat=True)),
        reverse=True,
    )
    return render(request, 'teacher/vote_summary_detail.html', {
        'report': report,
        'analysis': analysis,
        'questions': questions,
        'question_types': VoteSummaryQuestion.TYPE_CHOICES,
        'cover_images': cover_images,
        'sheet_headers': report.get_cached_headers(),
        'classrooms': classrooms,
        'grade_levels': grade_levels,
        'academic_years': academic_years,
        'scope': scope,
        'grade_level': grade_level,
        'room_code': room_code,
    })


@teacher_required
def teacher_vote_summary_export_view(request, report_id, fmt):
    """ส่งออกรายงานสรุปผลการลงคะแนนเป็น Word (.docx) หรือ PDF (.pdf)"""
    report = get_object_or_404(VoteSummaryReport, pk=report_id)
    scope = (request.GET.get('scope') or 'all').strip().lower()
    grade_level = (request.GET.get('grade') or '').strip()
    room_code = (request.GET.get('room') or '').strip()
    analysis = analyze_vote_summary_report(report, scope=scope, grade_level=grade_level, room_code=room_code)

    fmt_clean = (fmt or 'docx').strip().lower()
    safe_base = re.sub(r'[\\/:*?"<>|]+', '_', report.title or 'vote_summary').strip() or 'vote_summary'
    from urllib.parse import quote
    if fmt_clean == 'pdf':
        buf = build_vote_summary_pdf(report, analysis)
        resp = HttpResponse(buf.getvalue(), content_type='application/pdf')
        fname = f'{safe_base}.pdf'
        resp['Content-Disposition'] = f"attachment; filename=\"vote_summary.pdf\"; filename*=UTF-8''{quote(fname)}"
        return resp

    buf = build_vote_summary_docx(report, analysis)
    resp = HttpResponse(
        buf.getvalue(),
        content_type='application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    )
    fname = f'{safe_base}.docx'
    resp['Content-Disposition'] = f"attachment; filename=\"vote_summary.docx\"; filename*=UTF-8''{quote(fname)}"
    return resp

