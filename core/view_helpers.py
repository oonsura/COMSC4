"""Shared helpers and decorators for COMSC4 views."""
import re
from datetime import datetime
from functools import wraps
from pathlib import Path

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect
from django.utils import timezone
from django.views.static import serve as django_static_serve

BLOCKED_UPLOAD_EXTENSIONS = frozenset({
    '.html', '.htm', '.xhtml', '.shtml', '.svg', '.svgz',
    '.js', '.mjs', '.cjs', '.swf', '.xml', '.xsl', '.xslt',
    '.php', '.phtml', '.asp', '.aspx', '.jsp',
    '.exe', '.bat', '.cmd', '.com', '.ps1', '.sh', '.vbs', '.msi', '.dll', '.scr', '.hta',
})
SAFE_INLINE_MEDIA_EXTENSIONS = frozenset({
    '.jpg', '.jpeg', '.png', '.gif', '.webp', '.bmp', '.ico',
    '.pdf', '.mp4', '.webm', '.mp3', '.wav', '.ogg',
})


def is_dangerous_upload_filename(filename):
    """ตรวจสอบว่าชื่อไฟล์ที่อัปโหลดมีนามสกุลอันตราย (HTML/SVG/JS/script/executable) หรือไม่"""
    clean = str(filename or '').strip().rstrip('. ')
    ext = ('.' + clean.rsplit('.', 1)[-1].lower()) if '.' in clean else ''
    return (ext in BLOCKED_UPLOAD_EXTENSIONS), ext


def safe_media_serve(request, path, document_root=None):
    """เสิร์ฟไฟล์ /media/ อย่างปลอดภัย: เพิ่ม nosniff และบังคับ sandbox + attachment สำหรับไฟล์ที่ไม่ใช่รูป/PDF/สื่อ"""
    resp = django_static_serve(request, path, document_root=document_root)
    resp['X-Content-Type-Options'] = 'nosniff'
    clean = str(path or '').strip().rstrip('. ')
    ext = ('.' + clean.rsplit('.', 1)[-1].lower()) if '.' in clean else ''
    if ext not in SAFE_INLINE_MEDIA_EXTENSIONS:
        resp['Content-Security-Policy'] = "sandbox; default-src 'none'"
        safe_name = re.sub(r'["\\\r\n]', '_', Path(path).name) or 'download'
        resp['Content-Disposition'] = f'attachment; filename="{safe_name}"'
    return resp


def _safe_int(val, default=0, min_val=None, max_val=None):
    try:
        res = int(str(val).strip()) if val is not None and str(val).strip() != '' else int(default)
    except (TypeError, ValueError):
        res = int(default)
    if min_val is not None:
        res = max(min_val, res)
    if max_val is not None:
        res = min(max_val, res)
    return res


def _safe_float(val, default=0.0, min_val=None, max_val=None):
    try:
        res = float(str(val).strip()) if val is not None and str(val).strip() != '' else float(default)
    except (TypeError, ValueError):
        res = float(default)
    if min_val is not None:
        res = max(min_val, res)
    if max_val is not None:
        res = min(max_val, res)
    return res


def teacher_required(view_func):
    @wraps(view_func)
    @login_required
    def _wrapped(request, *args, **kwargs):
        if not request.user.is_teacher_role:
            messages.error(request, 'หน้านี้สำหรับผู้ดูแล/ครูผู้สอนหรือ Admin เท่านั้น')
            return redirect('core:home')
        return view_func(request, *args, **kwargs)
    return _wrapped


def _parse_check_date(raw_date):
    if raw_date:
        try:
            return datetime.strptime(str(raw_date).strip(), '%Y-%m-%d').date()
        except ValueError:
            pass
    return timezone.localdate()
