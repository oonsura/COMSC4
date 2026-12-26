"""
Middleware ควบคุม 1 Session ต่อบัญชี (A.1 & A.2)
- นักเรียน 1 คนใช้ได้ 1 session ในเวลาเดียวกัน
- หากล็อกอินซ้ำจากอุปกรณ์อื่น และผู้ใช้อุปกรณ์ใหม่เลือก "ใช้งานต่อที่อุปกรณ์ใหม่"
  ระบบจะอัปเดต current_session_key เป็นของเครื่องใหม่ และเตะเครื่องเดิมออกทันทีพร้อมแจ้งเตือน
"""
import time
from django.contrib import messages
from django.contrib.auth import logout
from django.http import JsonResponse
from django.shortcuts import redirect
from django.utils import timezone
from .models import SystemSetting, UserSession


class SingleSessionEnforcementMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, 'user', None)
        if user is not None and user.is_authenticated:
            setting = SystemSetting.get()
            if getattr(user, 'is_student_role', False) and not request.session.get('_impersonate_teacher_id'):
                cur_sem = (setting.current_semester or '2').strip() or '2'
                if not setting.is_room_allowed_for_semester(getattr(user, 'room_code', ''), semester=cur_sem):
                    if request.session.session_key:
                        UserSession.objects.filter(user=user, session_token=request.session.session_key).update(is_active=False)
                    logout(request)
                    course_name = setting.get_effective_course_name(cur_sem)
                    messages.warning(
                        request,
                        f'ห้องเรียนของคุณไม่ได้เปิดให้เข้าใช้งานในภาคเรียนที่ {cur_sem} ({course_name}) กรุณาติดต่อครูผู้สอน',
                    )
                    if request.headers.get('x-requested-with') == 'XMLHttpRequest' or request.path.startswith('/api/'):
                        return JsonResponse({'ok': False, 'error': 'semester_room_blocked', 'message': 'ห้องเรียนไม่ได้เปิดใช้งานในภาคเรียนนี้'}, status=403)
                    return redirect('core:login')
            enforce = (
                not request.session.get('_impersonate_teacher_id')
                and (
                    (user.is_student_role and setting.enforce_single_session_student)
                    or (user.is_teacher_role and setting.enforce_single_session_staff)
                )
            )
            current_key = request.session.session_key
            if enforce and user.current_session_key and current_key and user.current_session_key != current_key:
                UserSession.objects.filter(user=user, session_token=current_key).update(is_active=False)
                logout(request)
                messages.warning(
                    request,
                    'บัญชีของคุณถูกเข้าสู่ระบบและยืนยันใช้งานต่อจากอุปกรณ์อื่น ระบบจึงออกจากระบบบนอุปกรณ์นี้'
                )
                if request.headers.get('x-requested-with') == 'XMLHttpRequest' or request.path.startswith('/api/'):
                    return JsonResponse({'ok': False, 'error': 'session_kicked', 'message': 'ถูกเข้าสู่ระบบจากอุปกรณ์อื่น'}, status=401)
                return redirect('core:login')

            if current_key:
                client_ip = get_client_ip(request)
                now_ts = time.time()
                session_obj = getattr(request, 'session', None)
                last_ts = 0.0
                last_ip = ''
                if session_obj is not None:
                    try:
                        last_ts = float(session_obj.get('_last_active_sync_ts') or 0)
                        last_ip = str(session_obj.get('_last_active_sync_ip') or '')
                    except (TypeError, ValueError):
                        last_ts = 0.0
                        last_ip = ''
                if (now_ts - last_ts >= 45.0) or (last_ip != client_ip):
                    UserSession.objects.filter(user=user, session_token=current_key, is_active=True).update(
                        ip_address=client_ip,
                        last_active=timezone.now(),
                    )
                    if session_obj is not None:
                        session_obj['_last_active_sync_ts'] = now_ts
                        session_obj['_last_active_sync_ip'] = client_ip
        return self.get_response(request)


def get_client_ip(request):
    xff = request.META.get('HTTP_X_FORWARDED_FOR')
    if xff:
        return xff.split(',')[0].strip()
    return request.META.get('REMOTE_ADDR', '127.0.0.1')


def get_device_summary(request):
    ua = request.META.get('HTTP_USER_AGENT', '')
    ip = get_client_ip(request)
    browser = 'Web Browser'
    os_name = 'Device'
    if 'Edg/' in ua:
        browser = 'Microsoft Edge'
    elif 'Chrome/' in ua:
        browser = 'Google Chrome'
    elif 'Firefox/' in ua:
        browser = 'Mozilla Firefox'
    elif 'Safari/' in ua:
        browser = 'Safari'

    if 'Windows' in ua:
        os_name = 'Windows PC'
    elif 'Android' in ua:
        os_name = 'Android'
    elif 'iPhone' in ua or 'iPad' in ua:
        os_name = 'iOS'
    elif 'Macintosh' in ua:
        os_name = 'Mac'
    return f'{browser} บน {os_name} (IP: {ip})'
