"""Photo validation queue and teacher override approval helpers for Homeroom."""
import io
import random
import re

from django.core.files.base import ContentFile
from django.utils import timezone
from PIL import Image, ImageOps

from core.models import HomeroomAuditLog, HomeroomPhotoSubmission, UserProfile
from .audit import log_homeroom_audit


def record_rejected_student_photo(student, raw_bytes, errors, cur_yr, hr_code):
    """เก็บรูปต้นฉบับที่ระบบตรวจรูปคัดตกไว้ให้ครูพิจารณาอนุมัติเอง (Override)"""
    if not hr_code or not raw_bytes:
        return None
    try:
        pil_img = Image.open(io.BytesIO(raw_bytes))
        pil_img = ImageOps.exif_transpose(pil_img)
        if pil_img.mode != 'RGB':
            pil_img = pil_img.convert('RGB')
        pil_img.thumbnail((800, 800), Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        pil_img.save(buf, format='JPEG', quality=80, optimize=True)
        stored_bytes = buf.getvalue()
    except Exception:
        stored_bytes = raw_bytes

    # ปิดรายการค้างเก่าของนักเรียนคนเดียวกันเพื่อให้เหลือรูปล่าสุดที่รอตรวจเพียงรายการเดียว
    HomeroomPhotoSubmission.objects.filter(
        academic_year=str(cur_yr),
        room_code=str(hr_code),
        student=student,
        status=HomeroomPhotoSubmission.STATUS_REJECTED,
    ).update(status=HomeroomPhotoSubmission.STATUS_DISMISSED)

    reason_text = '; '.join(errors) if isinstance(errors, (list, tuple)) else str(errors or '')
    sub = HomeroomPhotoSubmission(
        academic_year=str(cur_yr),
        room_code=str(hr_code),
        student=student,
        status=HomeroomPhotoSubmission.STATUS_REJECTED,
        reason=reason_text[:500],
    )
    safe_id = re.sub(r'[^a-zA-Z0-9_-]', '_', str(student.student_id or student.username))
    sub.original_image.save(f'review_{safe_id}_{int(random.random() * 10000)}.jpg', ContentFile(stored_bytes), save=True)
    return sub


def approve_photo_submission_override(submission, actor=None):
    """ครูอนุมัติรูปภาพที่ระบบคัดตกเอง (Override) พร้อม Auto-Crop 1:1 เป็น 480x480"""
    submission.original_image.open('rb')
    raw = submission.original_image.read()
    submission.original_image.close()

    pil_img = Image.open(io.BytesIO(raw))
    pil_img = ImageOps.exif_transpose(pil_img)
    if pil_img.mode != 'RGB':
        pil_img = pil_img.convert('RGB')

    w, h = pil_img.size
    side = min(w, h)
    left = max(0, (w - side) // 2)
    top = max(0, int((h - side) * 0.25))
    if top + side > h:
        top = max(0, h - side)
    cropped = pil_img.crop((left, top, left + side, top + side)).resize((480, 480), Image.Resampling.LANCZOS)

    buf = io.BytesIO()
    cropped.save(buf, format='JPEG', quality=82, optimize=True, progressive=True)
    out_bytes = buf.getvalue()

    student = submission.student
    safe_id = re.sub(r'[^a-zA-Z0-9_-]', '_', str(student.student_id or student.username))
    filename = f'avatar_override_{safe_id}_{int(random.random() * 10000)}.jpg'
    student.profile_photo.save(filename, ContentFile(out_bytes), save=True)

    profile, _ = UserProfile.objects.get_or_create(user=student)
    profile.profile_image_url = student.profile_photo.url
    profile.save(update_fields=['profile_image_url'])

    submission.status = HomeroomPhotoSubmission.STATUS_APPROVED
    submission.reviewed_by = actor if (actor and getattr(actor, 'is_authenticated', False)) else None
    submission.reviewed_at = timezone.now()
    submission.save(update_fields=['status', 'reviewed_by', 'reviewed_at'])

    log_homeroom_audit(
        submission.academic_year,
        submission.room_code,
        HomeroomAuditLog.MODULE_PHOTO,
        'approve_photo_override',
        f'ครูอนุมัติรูปประจำตัวให้ {student.get_full_name()} (Override)',
        detail=f'เหตุผลเดิมจากระบบ: {submission.reason}',
        actor=actor,
    )
    return student.profile_photo.url


def dismiss_photo_submission(submission, actor=None):
    """ปิดรายการรอตรวจรูปของนักเรียน"""
    submission.status = HomeroomPhotoSubmission.STATUS_DISMISSED
    submission.reviewed_by = actor if (actor and getattr(actor, 'is_authenticated', False)) else None
    submission.reviewed_at = timezone.now()
    submission.save(update_fields=['status', 'reviewed_by', 'reviewed_at'])
    log_homeroom_audit(
        submission.academic_year,
        submission.room_code,
        HomeroomAuditLog.MODULE_PHOTO,
        'dismiss_photo_submission',
        f'ปิดรายการตรวจสอบรูปของ {submission.student.get_full_name()}',
        actor=actor,
    )
