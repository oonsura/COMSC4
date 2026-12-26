"""Shared helpers and decorators for COMSC4 views."""
from datetime import datetime
from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect
from django.utils import timezone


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
