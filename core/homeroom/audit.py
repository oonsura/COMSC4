"""Audit log helpers for Homeroom ("ห้องของฉัน")."""
from core.models import HomeroomAuditLog


def log_homeroom_audit(cur_yr, hr_code, module, action, summary, detail='', actor=None):
    """บันทึกประวัติการแก้ไขการทำงานในระบบห้องของฉัน"""
    if not hr_code:
        return None
    actor_user = actor if (actor and getattr(actor, 'is_authenticated', False)) else None
    return HomeroomAuditLog.objects.create(
        academic_year=str(cur_yr or '2569')[:20],
        room_code=str(hr_code)[:20],
        module=str(module)[:30],
        action=str(action)[:60],
        summary=str(summary or '')[:300],
        detail=str(detail or ''),
        actor=actor_user,
    )


def get_homeroom_audit_logs(cur_yr, hr_code, module=None, limit=120):
    """ดึงประวัติการแก้ไขล่าสุดของห้อง"""
    if not hr_code:
        return []
    qs = HomeroomAuditLog.objects.filter(
        academic_year=str(cur_yr or '2569'),
        room_code=str(hr_code),
    ).select_related('actor')
    if module:
        qs = qs.filter(module=module)
    return list(qs[:limit])
