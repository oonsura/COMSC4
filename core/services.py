"""
บริการหลักของระบบ COMSC4 (Services & Game Engines)
1. Image Rotate & Crop Engine (Pillow + Base64 / File Upload)
2. DSBasicSorting Engine (Bubble, Selection, Insertion Sort step-by-step + Formula + Top X Auto-Reward)
3. Bingo Engine (สร้างตารางพร้อมเงื่อนไขมุม/กลาง, Guard ตรวจสอบการเลือกเลขของนักเรียนไม่ให้มุม/กลาง/Bingo ทันที, ตรวจผู้ชนะ, สถิติ)
4. Debsirin Lotto Engine (สุ่มเลขประจำตัวนักเรียน 5 หลัก + ให้คะแนนบวกอัตโนมัติ)
5. AI Quiz Generator (รองรับ Gemini API / Claude API และคลังข้อสอบวิทยาการคำนวณอัจฉริยะ)
6. Initial Data Seeder (นำเข้ารายชื่อนักเรียนโรงเรียนเทพศิรินทร์จาก data.txt + สร้างกฎคะแนนมาตรฐาน)
"""
import base64
import hashlib
import io
import json
import math
import os
import random
import re
import secrets
import time as py_time
import urllib.parse
import urllib.request
import urllib.error
from datetime import datetime, time, timedelta
from difflib import SequenceMatcher
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont, ImageOps
from django.conf import settings
from django.core.files.base import ContentFile
from django.db import transaction
from django.db.models import Count, Max, Q, Sum
from django.utils import timezone
from django.utils.html import strip_tags

from .models import (
    AcademicYear,
    User, UserProfile, UserSession, LabRoomLayout, Classroom, ScorePeriod, ScoreRule, ScoreLog,
    SortingActivity, SortingExamRecord, SortingScore,
    BingoRoom, BingoCard, BingoDrawnNumber, BingoWinner,
    LottoSession, LottoResult,
    LessonContent, LessonAccessLog, AIQuiz, AIQuizAttempt, AIQuizQuestion, LearningActivity,
    ActivityAnswerKeyItem, ActivityExtensionRequest, ActivityGradingTier,
    ActivityGroup, ActivityGroupMember, ActivityInteractiveState,
    ActivitySubmission, ActivityPresentationDraw, ActivityBulkGradeBatch,
    AttendanceRecord, AttendanceSession, StudentMaterialCheck, SystemSetting, ScoreRankTier,
)


# =============================================================================
# 1. ระบบหมุน ตรวจสอบใบหน้า และ Crop รูปประจำตัว (A.4 + Homeroom Photo Validation)
# =============================================================================
class StudentPhotoValidationError(ValueError):
    """Error raised when uploaded student portrait fails clarity/frontal/sunglasses/hat checks."""

    def __init__(self, errors):
        self.errors = list(errors or [])
        super().__init__(' / '.join(self.errors))


_CASCADE_CACHE = {}


def _get_haar_cascade(filename):
    import cv2
    if filename not in _CASCADE_CACHE:
        path = os.path.join(cv2.data.haarcascades, filename)
        _CASCADE_CACHE[filename] = cv2.CascadeClassifier(path)
    return _CASCADE_CACHE[filename]


def validate_and_autocrop_student_photo(pil_img):
    """
    ตรวจสอบคุณภาพและใบหน้านักเรียนด้วย OpenCV + NumPy:
    - ความละเอียด ความคมชัด และแสงสว่าง
    - ใบหน้าหน้าตรง (ไม่หันข้าง และมีเพียง 1 คน)
    - ดวงตาชัดเจน (ไม่สวมแว่นดำ)
    - ศีรษะ/หน้าผากไม่สวมหมวกหรือถูกบดบัง
    และทำการ Crop อัตโนมัติรอบใบหน้าให้ได้สัดส่วนใกล้เคียงกัน (480x480)
    """
    import cv2
    import numpy as np

    errors = []
    w, h = pil_img.size
    if min(w, h) < 160:
        errors.append('ความละเอียดรูปภาพต่ำเกินไป (ต้องกว้างและสูงอย่างน้อย 160px)')

    rgb = np.array(pil_img)
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)

    lap_var = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    mean_bright = float(gray.mean())
    if lap_var < 25.0:
        errors.append('ภาพไม่คมชัดหรือเบลอ กรุณาอัปโหลดรูปที่เห็นรายละเอียดชัดเจน')
    if mean_bright < 35.0:
        errors.append('ภาพมืดเกินไป ไม่เห็นรายละเอียดใบหน้าชัดเจน')
    elif mean_bright > 245.0:
        errors.append('ภาพสว่างจ้าเกินไป ไม่เห็นรายละเอียดใบหน้าชัดเจน')

    face_cascade = _get_haar_cascade('haarcascade_frontalface_default.xml')
    alt_cascade = _get_haar_cascade('haarcascade_frontalface_alt2.xml')
    prof_cascade = _get_haar_cascade('haarcascade_profileface.xml')
    eye_glass_cascade = _get_haar_cascade('haarcascade_eye_tree_eyeglasses.xml')
    eye_cascade = _get_haar_cascade('haarcascade_eye.xml')

    faces = face_cascade.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=5, minSize=(48, 48))
    if len(faces) == 0:
        faces = alt_cascade.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=4, minSize=(48, 48))

    min_area = 0.015 * float(w * h)
    valid_faces = [tuple(int(v) for v in f) for f in faces if (f[2] * f[3]) >= min_area and min(f[2], f[3]) >= 48]

    face_box = None
    if not valid_faces:
        prof_l = prof_cascade.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=4, minSize=(48, 48))
        prof_r = prof_cascade.detectMultiScale(cv2.flip(gray, 1), scaleFactor=1.1, minNeighbors=4, minSize=(48, 48))
        if len(prof_l) > 0 or len(prof_r) > 0:
            errors.append('ใบหน้าหันข้าง กรุณาถ่ายภาพหน้าตรงให้เห็นใบหน้าชัดเจน')
        else:
            errors.append('ไม่พบใบหน้าหน้าตรงที่ชัดเจน (อาจหันข้าง ใส่หมวก สวมแว่นดำ หรือภาพไม่ชัด)')
    else:
        valid_faces.sort(key=lambda b: b[2] * b[3], reverse=True)
        largest_area = valid_faces[0][2] * valid_faces[0][3]
        prominent = [b for b in valid_faces if (b[2] * b[3]) >= 0.45 * largest_area]
        if len(prominent) > 1:
            errors.append('พบใบหน้ามากกว่า 1 คนในภาพ กรุณาอัปโหลดรูปเดี่ยวของตนเองเท่านั้น')

        fx, fy, fw, fh = valid_faces[0]
        face_box = (fx, fy, fw, fh)
        face_gray = gray[max(0, fy):min(h, fy + fh), max(0, fx):min(w, fx + fw)]

        if face_gray.size > 0 and float(cv2.Laplacian(face_gray, cv2.CV_64F).var()) < 20.0:
            errors.append('รายละเอียดบนใบหน้าไม่คมชัด กรุณาถ่ายภาพใหม่')

        # ตรวจสอบดวงตา / แว่นตาดำ
        eye_band = face_gray[int(0.18 * fh):int(0.50 * fh), int(0.10 * fw):int(0.90 * fw)]
        cheek_band = face_gray[int(0.55 * fh):int(0.82 * fh), int(0.20 * fw):int(0.80 * fw)]
        upper_face = face_gray[0:int(0.62 * fh), :]
        eyes_1 = eye_glass_cascade.detectMultiScale(upper_face, scaleFactor=1.08, minNeighbors=3, minSize=(14, 14)) if upper_face.size > 0 else ()
        eyes_2 = eye_cascade.detectMultiScale(upper_face, scaleFactor=1.08, minNeighbors=3, minSize=(14, 14)) if upper_face.size > 0 else ()
        eyes_found = max(len(eyes_1), len(eyes_2))

        if eye_band.size > 0 and cheek_band.size > 0:
            eye_mean = float(eye_band.mean())
            cheek_mean = float(cheek_band.mean())
            dark_ratio = float((eye_band < 52).mean())
            if eyes_found == 0 and (eye_mean < 52.0 or (cheek_mean - eye_mean) > 34.0 or dark_ratio > 0.52):
                errors.append('ตรวจพบแว่นกันแดดหรือบริเวณดวงตามืด ไม่เห็นดวงตาชัดเจน')

        # ตรวจสอบหมวก / สิ่งบดบังหน้าผากและศีรษะ
        crown_y1 = max(0, fy - int(0.30 * fh))
        crown_y2 = min(h, fy + int(0.22 * fh))
        crown_band = gray[crown_y1:crown_y2, max(0, fx):min(w, fx + fw)]
        if crown_band.shape[0] >= 12 and crown_band.shape[1] >= 24 and cheek_band.size > 0:
            sobel_y = np.abs(cv2.Sobel(crown_band, cv2.CV_64F, 0, 1, ksize=3))
            strong_thresh = max(35.0, float(sobel_y.mean() + 1.8 * sobel_y.std()))
            max_row_edge_ratio = float((sobel_y > strong_thresh).mean(axis=1).max())
            upper_half_mean = float(crown_band[:crown_band.shape[0] // 2, :].mean())
            cheek_mean = float(cheek_band.mean())
            if max_row_edge_ratio >= 0.60 and abs(cheek_mean - upper_half_mean) > 38.0:
                errors.append('ตรวจพบหมวกหรือสิ่งบดบังศีรษะ/หน้าผาก กรุณาถอดหมวกก่อนถ่ายภาพ')
            elif upper_half_mean < 42.0 and (cheek_mean - upper_half_mean) > 58.0:
                errors.append('ตรวจพบหมวกหรือเงามืดบดบังศีรษะ/หน้าผาก กรุณาถอดหมวกก่อนถ่ายภาพ')

    # Crop อัตโนมัติให้ได้ขนาดและสัดส่วนใบหน้ามาตรฐานเดียวกัน (480x480)
    if face_box:
        fx, fy, fw, fh = face_box
        cx = fx + fw / 2.0
        cy = fy + fh * 0.44
        side = max(int(round(max(fw, fh) / 0.46)), 160)
        x1 = int(round(cx - side / 2.0))
        y1 = int(round(cy - side / 2.0))
        x2 = x1 + side
        y2 = y1 + side
        pad_l = max(0, -x1)
        pad_t = max(0, -y1)
        pad_r = max(0, x2 - w)
        pad_b = max(0, y2 - h)
        if pad_l or pad_t or pad_r or pad_b:
            padded = cv2.copyMakeBorder(rgb, pad_t, pad_b, pad_l, pad_r, cv2.BORDER_REPLICATE)
            cropped_arr = padded[y1 + pad_t:y2 + pad_t, x1 + pad_l:x2 + pad_l]
            cropped_img = Image.fromarray(cropped_arr)
        else:
            cropped_img = pil_img.crop((x1, y1, x2, y2))
    else:
        side = min(w, h)
        left = (w - side) // 2
        top = (h - side) // 2
        cropped_img = pil_img.crop((left, top, left + side, top + side))

    cropped_img = cropped_img.resize((480, 480), Image.Resampling.LANCZOS)
    return {
        'valid': (len(errors) == 0),
        'errors': errors,
        'face_box': face_box,
        'cropped_img': cropped_img,
    }


def process_cropped_or_rotated_avatar(
    user, uploaded_file=None, cropped_base64=None, rotate_deg=0, enforce_face_check=False
):
    """
    รองรับทั้ง:
    1) ภาพที่ผ่านการหมุนและ Crop 1:1 จากหน้าเว็บ (Canvas Data URL Base64)
    2) ไฟล์รูปภาพอัปโหลดปกติ + ระบุองศาการหมุน แล้วตรวจสอบใบหน้า + Auto-Crop ให้สัดส่วนเท่ากัน + บีบอัดขนาดไฟล์
    """
    raw_bytes = None
    if cropped_base64 and ',' in cropped_base64:
        header, b64_data = cropped_base64.split(',', 1)
        raw_bytes = base64.b64decode(b64_data)
    elif uploaded_file:
        uploaded_file.seek(0)
        raw_bytes = uploaded_file.read()

    if not raw_bytes:
        raise ValueError('ไม่พบข้อมูลรูปภาพที่อัปโหลด')

    pil_img = Image.open(io.BytesIO(raw_bytes))
    pil_img = ImageOps.exif_transpose(pil_img)
    if pil_img.mode != 'RGB':
        pil_img = pil_img.convert('RGB')

    if rotate_deg and not cropped_base64:
        pil_img = pil_img.rotate(-float(rotate_deg), expand=True, resample=Image.Resampling.BICUBIC)

    res = validate_and_autocrop_student_photo(pil_img)
    if enforce_face_check and not res['valid']:
        raise StudentPhotoValidationError(res['errors'])

    pil_img = res['cropped_img']

    # บีบอัดและปรับขนาดให้เหมาะสมสำหรับทั้งเว็บและ Excel
    buf = io.BytesIO()
    pil_img.save(buf, format='JPEG', quality=82, optimize=True, progressive=True)
    out_bytes = buf.getvalue()

    safe_id = re.sub(r'[^a-zA-Z0-9_-]', '_', str(user.student_id or user.username))
    filename = f'avatar_{safe_id}_{int(random.random() * 10000)}.jpg'
    user.profile_photo.save(filename, ContentFile(out_bytes), save=True)

    profile, _ = UserProfile.objects.get_or_create(user=user)
    profile.profile_image_url = user.profile_photo.url
    profile.save()
    return user.profile_photo.url


# =============================================================================
# 2. ระบบช่วงคะแนน ระบบให้คะแนนตามกฎคะแนนอัตโนมัติ และเช็คหนังสือ/สมุด
# =============================================================================
def get_active_score_period(academic_year=None, semester=None):
    """คืนช่วงคะแนนที่ยังเปิดใช้งานอยู่ (ยังไม่สรุปคะแนน) ในปีการศึกษาและภาคเรียนปัจจุบัน หากไม่มีให้สร้างช่วงถัดไปอัตโนมัติ"""
    yr = (academic_year or get_current_academic_year()).strip()
    sem = (semester or get_current_semester()).strip() or '2'
    period = ScorePeriod.objects.filter(academic_year=yr, semester=sem, is_finalized=False).order_by('order_no', 'id').first()
    if period:
        return period
    max_ord = ScorePeriod.objects.filter(academic_year=yr, semester=sem).aggregate(m=Max('order_no'))['m'] or 0
    return ScorePeriod.objects.create(
        name=f'ช่วงคะแนนที่ {max_ord + 1}',
        academic_year=yr,
        semester=sem,
        order_no=max_ord + 1,
        max_score=20.0,
        is_finalized=False,
    )


def get_semester_classrooms(semester=None, active_only=False):
    """คืนรายการห้องเรียนที่เปิดใช้งานในภาคเรียนนั้น (fallback คืนทุกห้องหากยังไม่ได้ตั้งค่า)"""
    setting = SystemSetting.get()
    sem = (semester or get_current_semester()).strip() or '2'
    allowed = setting.get_semester_rooms(sem)
    qs = Classroom.objects.filter(is_active=True) if active_only else Classroom.objects.all()
    qs = qs.order_by('grade_level', 'code')
    if allowed:
        filtered = qs.filter(code__in=allowed)
        if filtered.exists():
            return filtered
    return qs


def get_semester_room_codes(semester=None):
    return list(get_semester_classrooms(semester=semester).values_list('code', flat=True))


def finalize_score_period(period, teacher_user=None):
    """สรุปคะแนนและล็อกช่วงคะแนนปัจจุบัน แล้วเปิดเตรียมช่วงคะแนนถัดไปอัตโนมัติ"""
    if not period.is_finalized:
        period.is_finalized = True
        period.finalized_at = timezone.now()
        period.finalized_by = teacher_user
        period.save(update_fields=['is_finalized', 'finalized_at', 'finalized_by'])
    next_period = get_active_score_period(period.academic_year, semester=period.semester)
    return period, next_period


def unfinalize_score_period(period, actor=None):
    """ยกเลิกการสรุปคะแนนและปลดล็อกช่วงคะแนนเพื่อให้แก้ไข/บวก/ลบคะแนนได้อีกครั้ง พร้อมบันทึก audit log"""
    if period.is_finalized:
        period.is_finalized = False
        period.finalized_at = None
        period.finalized_by = None
        period.save(update_fields=['is_finalized', 'finalized_at', 'finalized_by'])
        try:
            audit_dir = Path(getattr(settings, 'AUDIT_LOG_DIR', Path(settings.BASE_DIR) / 'audit_logs'))
            audit_dir.mkdir(parents=True, exist_ok=True)
            log_file = audit_dir / 'score_period_audit.log'
            actor_name = getattr(actor, 'username', None) or 'system'
            ts = timezone.localtime(timezone.now()).strftime('%Y-%m-%d %H:%M:%S')
            line = (
                f'[{ts}] UNFINALIZE actor={actor_name} period_id={period.id} '
                f'year={period.academic_year} sem={period.semester} name="{period.name}"\n'
            )
            with open(log_file, 'a', encoding='utf-8') as f:
                f.write(line)
        except Exception:
            pass
    return period


def award_points_by_rule(
    student,
    rule_code,
    default_name,
    default_points,
    source_module,
    custom_reason='',
    awarded_by=None,
    score_period=None,
    attendance_session=None,
):
    fallback_yr = getattr(attendance_session, 'academic_year', '') or None
    fallback_sem = getattr(attendance_session, 'semester', '') or None
    target_period = score_period or get_active_score_period(fallback_yr, semester=fallback_sem)
    if target_period.is_finalized:
        raise ValueError(f'ช่วงคะแนน "{target_period.name}" สรุปคะแนนและล็อกไว้แล้ว ไม่สามารถบวกหรือลบคะแนนได้')

    target_sem = (
        getattr(target_period, 'semester', '')
        or getattr(attendance_session, 'semester', '')
        or get_current_semester()
    ).strip() or '2'

    rule, _ = ScoreRule.objects.get_or_create(
        code=rule_code,
        semester=target_sem,
        defaults={
            'name': default_name,
            'rule_type': ScoreRule.TYPE_PLUS if default_points >= 0 else ScoreRule.TYPE_MINUS,
            'points': abs(float(default_points)),
            'is_auto': True,
            'note': f'ระบบให้อัตโนมัติจากกิจกรรม {source_module}',
        }
    )
    pts = rule.signed_points if rule.is_active else float(default_points)
    reason = custom_reason or rule.name
    log = ScoreLog.objects.create(
        student=student,
        rule=rule,
        score_period=target_period,
        attendance_session=attendance_session,
        academic_year=getattr(target_period, 'academic_year', '') or get_current_academic_year(),
        semester=target_sem,
        points=pts,
        reason=reason,
        source_module=source_module,
        awarded_by=awarded_by,
    )
    return log


def toggle_student_material_check(
    classroom,
    student,
    check_type,
    teacher_user=None,
    check_date=None,
    seat_row=0,
    seat_col=0,
    session=None,
    has_book=None,
    has_notebook=None,
    note=None,
):
    """เช็คหรือยกเลิกการนำหนังสือ/สมุดของนักเรียนในแผนผัง พร้อมเพิ่ม/ลบคะแนนจากกฎคะแนนอัตโนมัติ"""
    cdate = check_date or timezone.localdate()
    cur_yr = getattr(session, 'academic_year', '') or get_current_academic_year()
    cur_sem = (getattr(session, 'semester', '') or get_current_semester()).strip() or '2'
    chk = None
    if session is not None:
        chk = StudentMaterialCheck.objects.filter(
            classroom=classroom, student=student, session=session
        ).order_by('-id').first()
        if chk is None and not session.is_summarized:
            chk = StudentMaterialCheck.objects.filter(
                classroom=classroom, student=student, check_date=cdate, semester=cur_sem,
                session__isnull=True, is_summarized=False,
            ).order_by('-id').first()
            if chk is not None:
                chk.session = session
                existing_log_ids = [lid for lid in (chk.book_score_log_id, chk.notebook_score_log_id) if lid]
                if existing_log_ids:
                    ScoreLog.objects.filter(pk__in=existing_log_ids, attendance_session__isnull=True).update(
                        attendance_session=session
                    )
        if chk is None:
            chk = StudentMaterialCheck.objects.create(
                classroom=classroom,
                student=student,
                check_date=cdate,
                session=session,
                is_summarized=bool(session.is_summarized),
                academic_year=cur_yr,
                semester=cur_sem,
                seat_row=seat_row or 0,
                seat_col=seat_col or 0,
                checked_by=teacher_user,
            )
    else:
        chk = StudentMaterialCheck.objects.filter(
            classroom=classroom, student=student, check_date=cdate, semester=cur_sem,
            session__isnull=True, is_summarized=False,
        ).order_by('-id').first()
        if chk is None:
            chk = StudentMaterialCheck.objects.create(
                classroom=classroom,
                student=student,
                check_date=cdate,
                session=None,
                is_summarized=False,
                academic_year=cur_yr,
                semester=cur_sem,
                seat_row=seat_row or 0,
                seat_col=seat_col or 0,
                checked_by=teacher_user,
            )

    if check_type == 'toggle_book':
        new_book, new_notebook = (not chk.has_book), chk.has_notebook
    elif check_type == 'toggle_notebook':
        new_book, new_notebook = chk.has_book, (not chk.has_notebook)
    elif check_type == 'toggle_both':
        desired_both = not (chk.has_book and chk.has_notebook)
        new_book, new_notebook = desired_both, desired_both
    elif check_type == 'both_on':
        new_book, new_notebook = True, True
    elif check_type == 'both_off':
        new_book, new_notebook = False, False
    else:
        new_book = chk.has_book if has_book is None else bool(has_book)
        new_notebook = chk.has_notebook if has_notebook is None else bool(has_notebook)

    eff_session = session or chk.session
    for kind, desired, rule_code, rule_name in [
        ('book', new_book, 'bring_book', 'นำหนังสือเรียนมาเรียน'),
        ('notebook', new_notebook, 'bring_notebook', 'นำสมุดมาเรียน'),
    ]:
        log_field = f'{kind}_score_log'
        flag_field = f'has_{kind}'
        cur_log = getattr(chk, log_field)
        if desired and not cur_log:
            log = award_points_by_rule(
                student=student,
                rule_code=rule_code,
                default_name=rule_name,
                default_points=1.0,
                source_module='material',
                custom_reason=f'{rule_name} ({classroom.name} วันที่ {cdate.strftime("%d/%m/%Y")})',
                awarded_by=teacher_user,
                score_period=get_active_score_period(cur_yr, semester=cur_sem),
                attendance_session=eff_session,
            )
            setattr(chk, log_field, log)
        elif not desired and cur_log:
            cur_log.delete()
            setattr(chk, log_field, None)
        setattr(chk, flag_field, desired)

    if seat_row:
        chk.seat_row = int(seat_row)
    if seat_col:
        chk.seat_col = int(seat_col)
    if session is not None:
        chk.session = session
    if note is not None:
        chk.note = str(note).strip()[:200]
    if teacher_user is not None:
        chk.checked_by = teacher_user
    chk.save()
    student.recalculate_total_score()
    return chk


VALID_AUTO_SEAT_DIRECTIONS = (
    'col_front_to_back',
    'col_back_to_front',
    'col_front_to_back_rtl',
    'col_back_to_front_rtl',
    'col_snake',
    'row_front_to_back',
)


def build_auto_seat_numbers(
    seat_rows,
    seat_cols,
    student_numbers,
    disabled_seats=None,
    direction='col_front_to_back',
    per_col=None,
):
    """
    จัดเลขที่นั่งอัตโนมัติลงในผังห้องเรียน โดยมีแนวตั้ง (Column-first) เป็นค่าเริ่มต้น
    รองรับทิศทาง: col_front_to_back, col_back_to_front, col_front_to_back_rtl,
    col_back_to_front_rtl, col_snake, row_front_to_back
    และ per_col: None/'' (เต็มคอลัมน์), 'even' (แบ่งเท่ากัน), หรือจำนวนเต็ม k
    """
    seat_rows = max(1, int(seat_rows or 1))
    seat_cols = max(1, int(seat_cols or 1))
    disabled = {str(x) for x in (disabled_seats or [])}
    nums = []
    for n in (student_numbers or []):
        try:
            val = int(n)
            if val > 0:
                nums.append(val)
        except (TypeError, ValueError):
            continue

    if not nums:
        return {}

    if direction == 'row_front_to_back':
        seat_map = {}
        idx = 0
        for r in range(1, seat_rows + 1):
            for c in range(1, seat_cols + 1):
                key = f'{r}_{c}'
                if key in disabled:
                    continue
                if idx < len(nums):
                    seat_map[key] = nums[idx]
                    idx += 1
        return seat_map

    col_seq = (
        list(range(seat_cols, 0, -1))
        if direction in ('col_front_to_back_rtl', 'col_back_to_front_rtl')
        else list(range(1, seat_cols + 1))
    )
    back_to_front = direction in ('col_back_to_front', 'col_back_to_front_rtl')

    active_cols_data = []
    for col_idx, c in enumerate(col_seq):
        if direction == 'col_snake':
            seats_in_col = [f'{r}_{c}' for r in range(1, seat_rows + 1) if f'{r}_{c}' not in disabled]
        else:
            row_seq = range(seat_rows, 0, -1) if back_to_front else range(1, seat_rows + 1)
            seats_in_col = [f'{r}_{c}' for r in row_seq if f'{r}_{c}' not in disabled]
        if seats_in_col:
            active_cols_data.append((col_idx, seats_in_col))

    if not active_cols_data:
        return {}

    per_col_str = str(per_col).strip().lower() if per_col is not None else ''
    if per_col_str == 'even':
        caps = [len(seats) for _, seats in active_cols_data]
        if sum(caps) <= len(nums):
            quotas = caps[:]
        else:
            quotas = [0] * len(caps)
            remaining = len(nums)
            while remaining > 0:
                avail = [i for i in range(len(caps)) if quotas[i] < caps[i]]
                if not avail:
                    break
                q, rem = divmod(remaining, len(avail))
                if q == 0:
                    for pos, i in enumerate(avail[:rem]):
                        quotas[i] += 1
                    remaining = 0
                else:
                    added = 0
                    for pos, i in enumerate(avail):
                        want = q + (1 if pos < rem else 0)
                        give = min(want, caps[i] - quotas[i])
                        quotas[i] += give
                        added += give
                    remaining -= added
    else:
        fixed_limit = None
        if per_col_str and per_col_str.isdigit() and int(per_col_str) > 0:
            fixed_limit = int(per_col_str)
        quotas = [
            min(fixed_limit, len(seats)) if fixed_limit is not None else len(seats)
            for _, seats in active_cols_data
        ]

    seat_map = {}
    idx = 0
    for (col_idx, seats_in_col), limit in zip(active_cols_data, quotas):
        if idx >= len(nums) or limit <= 0:
            break
        chosen = seats_in_col[:limit]
        if direction == 'col_snake' and (col_idx % 2 == 1):
            chosen = list(reversed(chosen))
        for key in chosen:
            if idx >= len(nums):
                break
            seat_map[key] = nums[idx]
            idx += 1

    return seat_map


DEFAULT_LAB_ROOM_NAMES = ('ห้อง 134', 'ห้อง 135', 'ห้อง 136')


def ensure_default_lab_rooms():
    """สร้างแผนผังห้องเริ่มต้น (ห้อง 134, 135, 136) พร้อมเลขเครื่องแนวตั้ง และผูกห้องเรียนที่ยังไม่เลือกให้ใช้ห้อง 134"""
    labs = []
    for name in DEFAULT_LAB_ROOM_NAMES:
        lab, created = LabRoomLayout.objects.get_or_create(
            name=name,
            defaults={
                'seat_rows': 6,
                'seat_cols': 7,
                'board_position': LabRoomLayout.BOARD_BOTTOM,
            },
        )
        ld = lab.get_layout_dict()
        if created or ('machine_labels' not in ld and 'custom_labels' not in ld):
            num_map = build_auto_seat_numbers(
                lab.seat_rows,
                lab.seat_cols,
                list(range(1, lab.seat_rows * lab.seat_cols + 1)),
                direction='col_front_to_back',
            )
            ld['machine_labels'] = {k: f'{v:02d}' for k, v in num_map.items()}
            ld.setdefault('row_order', 'bottom_to_top')
            ld.setdefault('auto_direction', 'col_front_to_back')
            ld.setdefault('disabled_seats', [])
            lab.layout_config = json.dumps(ld)
            lab.save(update_fields=['layout_config'])
        labs.append(lab)

    default_lab = labs[0]
    unassigned = Classroom.objects.filter(lab_room__isnull=True)
    if unassigned.exists():
        unassigned.update(
            lab_room=default_lab,
            seat_rows=default_lab.seat_rows,
            seat_cols=default_lab.seat_cols,
            board_position=default_lab.board_position,
        )
    return labs


# =============================================================================
# 3. ระบบกิจกรรมเรียงลำดับ (DSBasicSorting Engine)
# ถอดแบบอัลกอริทึมจาก DSbasicsorting/Form1.cs 100%
# =============================================================================
def build_sorting_steps(initial_numbers, mode):
    """
    จำลองขั้นตอนการเรียงลำดับทีละรอบ (Round 1..N) เหมือนใน DSbasicsorting/Form1.cs
    และรองรับโหมดลากเรียงครั้งเดียว (asc / desc)
    คืนค่า list ของแต่ละรอบ: steps[0] = รอบที่ 1, steps[1] = รอบที่ 2 ...
    """
    arr = [int(x) for x in initial_numbers]
    n = len(arr)
    is_asc = 'desc' not in mode

    if mode in ('asc', 'desc'):
        target = sorted(arr) if is_asc else sorted(arr, reverse=True)
        return [target]

    steps = []
    cur = list(arr)

    if mode.startswith('bubble'):
        # เหมือน BuildBubbleSort() ใน Form1.cs
        for _i in range(1, n + 1):
            cur = list(cur)
            for j in range(0, n - 1):
                need_swap = (is_asc and cur[j] > cur[j + 1]) or (not is_asc and cur[j] < cur[j + 1])
                if need_swap:
                    cur[j], cur[j + 1] = cur[j + 1], cur[j]
            steps.append(list(cur))

    elif mode.startswith('selection'):
        # เหมือน BuildSelectionSort() ใน Form1.cs
        for i in range(1, n + 1):
            cur = list(cur)
            current_pos = i - 1
            target_idx = current_pos
            for j in range(current_pos + 1, n):
                if (is_asc and cur[j] < cur[target_idx]) or (not is_asc and cur[j] > cur[target_idx]):
                    target_idx = j
            cur[current_pos], cur[target_idx] = cur[target_idx], cur[current_pos]
            steps.append(list(cur))

    else:
        # เหมือน BuildInsertionSort() ใน Form1.cs
        for i in range(1, n + 1):
            cur = list(cur)
            if i > 1:
                key = cur[i - 1]
                j = i - 2
                if is_asc:
                    while j >= 0 and cur[j] > key:
                        cur[j + 1] = cur[j]
                        j -= 1
                else:
                    while j >= 0 and cur[j] < key:
                        cur[j + 1] = cur[j]
                        j -= 1
                cur[j + 1] = key
            steps.append(list(cur))

    return steps


def calculate_sorting_score(right_rounds, wrong_attempts, time_used_sec, unit_count):
    """
    สูตรคิดคะแนนจาก DSbasicsorting/Form1.cs (บรรทัด 587):
    double sum = ((right * 10) - (wrong * 2)) - (time / unit);
    """
    unit = max(1, int(unit_count or 7))
    raw = ((float(right_rounds) * 10.0) - (float(wrong_attempts) * 2.0)) - (float(time_used_sec) / float(unit))
    return round(raw, 2)


def normalize_sorting_room_filter(room_filter):
    """แปลงค่าตัวกรอง Sorting ให้เป็น '' (ทุกชั้น/ห้อง), 'grade:<ระดับชั้น>', '01' หรือหลายห้อง '01,02,03'"""
    if isinstance(room_filter, (list, tuple, set)):
        items = [str(x or '').strip() for x in room_filter if str(x or '').strip()]
        if not items or any(x.lower() == 'all' for x in items):
            return ''
        parts = []
        for x in items:
            parts.extend(p.strip() for p in x.split(',') if p.strip())
    else:
        rf = (str(room_filter) if room_filter is not None else '').strip()
        if not rf or rf.lower() == 'all':
            return ''
        if rf.lower().startswith('grade:'):
            lvl = rf.split(':', 1)[1].strip()
            return f'grade:{lvl}' if lvl else ''
        parts = [p.strip() for p in rf.split(',') if p.strip()]

    if not parts or any(p.lower() == 'all' for p in parts):
        return ''
    if len(parts) == 1 and parts[0].lower().startswith('grade:'):
        lvl = parts[0].split(':', 1)[1].strip()
        return f'grade:{lvl}' if lvl else ''
    codes = sorted({p.zfill(2) if p.isdigit() else p for p in parts if not p.lower().startswith('grade:')})
    return ','.join(codes)


def filter_sorting_qs_by_room(qs, room_filter=''):
    """กรอง QuerySet ของ SortingScore ให้ตรงเฉพาะชั้น/ห้อง (หรือหลายห้อง) ที่เลือกเท่านั้น"""
    rf = normalize_sorting_room_filter(room_filter)
    if not rf:
        return qs
    if rf.startswith('grade:'):
        lvl = rf.split(':', 1)[1]
        return qs.filter(student__classroom__grade_level=lvl)
    codes = [c for c in rf.split(',') if c]
    if len(codes) == 1:
        return qs.filter(student__room_code=codes[0])
    return qs.filter(student__room_code__in=codes)


def room_matches_sorting_filter(room_code, grade_level='', room_filter=''):
    """ตรวจสอบว่าห้องเรียนหรือระดับชั้นของนักเรียนตรงกับเงื่อนไขกรองของ Sorting หรือไม่"""
    rf = normalize_sorting_room_filter(room_filter)
    if not rf:
        return True
    if rf.startswith('grade:'):
        return str(grade_level or '').strip() == rf.split(':', 1)[1]
    rc = str(room_code or '').strip()
    if rc.isdigit():
        rc = rc.zfill(2)
    return rc in [c for c in rf.split(',') if c]


def get_sorting_room_filter_label(room_filter=''):
    """คืนชื่อแสดงผลของตัวกรองชั้น/ห้องใน Sorting"""
    rf = normalize_sorting_room_filter(room_filter)
    if not rf:
        return 'ทุกชั้น/ห้อง'
    if rf.startswith('grade:'):
        return f'ระดับชั้น ม.{rf.split(":", 1)[1]} ทั้งหมด'
    codes = [c for c in rf.split(',') if c]
    name_map = dict(Classroom.objects.filter(code__in=codes).values_list('code', 'name'))
    names = [name_map.get(c, f'ห้อง {c}') for c in codes]
    if len(names) <= 3:
        return ', '.join(names)
    return ', '.join(names[:3]) + f' (+{len(names) - 3} ห้อง)'


def reward_sorting_exam_top_x(activity, teacher_user=None, room_filter='', close_exam=None):
    """
    เมื่อผู้ดูแลปิดโหมดสอบ หรือกดมอบคะแนน Top X คนสูงสุด:
    คัดเลือกเฉพาะผู้เล่นในชั้น/ห้องที่เลือก (หรือทั้งหมดหากไม่ได้กรอง) แล้วมอบคะแนนตามกฎ
    """
    top_x = max(1, int(activity.top_x_reward or 5))
    rf = normalize_sorting_room_filter(room_filter)
    scope_label = get_sorting_room_filter_label(rf)

    base_qs = SortingScore.objects.filter(
        activity=activity, status='completed', session_no=activity.session_no
    ).select_related('student', 'student__classroom')
    exam_qs = filter_sorting_qs_by_room(base_qs, rf)
    if not exam_qs.exists():
        fallback_qs = SortingScore.objects.filter(
            activity=activity, status='completed'
        ).select_related('student', 'student__classroom')
        exam_qs = filter_sorting_qs_by_room(fallback_qs, rf)

    already_rewarded_sids = set(
        exam_qs.filter(is_top_rewarded=True).values_list('student_id', flat=True)
    )

    best_by_student = {}
    for sc in exam_qs:
        eff_score = max(float(sc.cumulative_score or 0.0), float(sc.score or 0.0))
        prev = best_by_student.get(sc.student_id)
        if prev is None or (eff_score, sc.play_round_no, sc.id) > (prev[0], prev[1].play_round_no, prev[1].id):
            best_by_student[sc.student_id] = (eff_score, sc)

    ranked = sorted(
        best_by_student.values(),
        key=lambda item: (-item[0], item[1].time_used, item[1].attempts, item[1].student.room_code or '', item[1].student.class_number),
    )
    winners = [item[1] for item in ranked[:top_x]]

    rewarded_list = []
    for rank, sc in enumerate(winners, start=1):
        display_pts = max(float(sc.cumulative_score or 0.0), float(sc.score or 0.0))
        if sc.student_id not in already_rewarded_sids and not sc.is_top_rewarded:
            already_rewarded_sids.add(sc.student_id)
            sc.is_top_rewarded = True
            sc.save(update_fields=['is_top_rewarded'])
            award_points_by_rule(
                student=sc.student,
                rule_code='sorting_top_exam',
                default_name='ทำกิจกรรมเรียงลำดับสูงสุดในรอบสอบ',
                default_points=2.0,
                source_module='sorting',
                custom_reason=f'ทำกิจกรรมเรียงลำดับสูงสุดในรอบสอบ ({activity.title} · {scope_label} · อันดับที่ {rank} ได้ {display_pts:.2f} คะแนน) [SORT_ACT:{activity.id}]',
                awarded_by=teacher_user,
                score_period=get_active_score_period(activity.academic_year, semester=activity.semester),
            )
            rewarded_list.append(sc)

    should_close = (rf == '') if close_exam is None else bool(close_exam)
    if should_close:
        activity.is_exam_mode = False
        activity.exam_closed_rewarded = True
        activity.save(update_fields=['is_exam_mode', 'exam_closed_rewarded'])
    return winners, rewarded_list


def finalize_sorting_exam_record(activity, room_filter='', teacher_user=None, status='finished'):
    """ปิดรอบสอบ (จบการสอบ หรือปิดชั่วคราว) พร้อมเก็บสถิติและอันดับคะแนนของรอบนั้นลง SortingExamRecord"""
    rf = normalize_sorting_room_filter(room_filter if room_filter is not None else (activity.broadcast_room_code or ''))
    scope_lbl = get_sorting_room_filter_label(rf)
    sess_no = int(activity.session_no or 1)

    base_qs = SortingScore.objects.filter(
        activity=activity, session_no=sess_no, status='completed'
    ).select_related('student', 'student__classroom')
    filtered_qs = filter_sorting_qs_by_room(base_qs, rf)

    best_by_student = {}
    for sc in filtered_qs:
        eff_score = round(max(float(sc.cumulative_score or 0.0), float(sc.score or 0.0)), 2)
        prev = best_by_student.get(sc.student_id)
        if prev is None or (eff_score, sc.play_round_no, sc.id) > (prev[0], prev[1].play_round_no, prev[1].id):
            best_by_student[sc.student_id] = (eff_score, sc)

    ranked = sorted(
        best_by_student.values(),
        key=lambda item: (-item[0], item[1].time_used, item[1].attempts, item[1].student.room_code or '', item[1].student.class_number),
    )

    stats_rows = []
    scores_vals = []
    for rank, (eff_sc, sc) in enumerate(ranked, start=1):
        scores_vals.append(eff_sc)
        stats_rows.append({
            'rank': rank,
            'student_id': sc.student.student_id or sc.student.username,
            'name': sc.student.get_full_name(),
            'room': sc.student.room_display,
            'class_number': sc.student.class_number,
            'score': eff_sc,
            'time_used': round(float(sc.time_used or 0.0), 1),
            'attempts': int(sc.attempts or 0),
            'detail': sc.algorithm_detail or '',
        })

    participant_cnt = len(stats_rows)
    avg_sc = round(sum(scores_vals) / participant_cnt, 2) if participant_cnt else 0.0
    max_sc = round(max(scores_vals), 2) if participant_cnt else 0.0

    rec = SortingExamRecord.objects.filter(activity=activity, session_no=sess_no).order_by('-id').first()
    if not rec:
        rec = SortingExamRecord(
            activity=activity,
            session_no=sess_no,
            title=f'รอบสอบ #{sess_no} — {activity.title}',
            created_by=teacher_user,
        )
    rec.room_filter = rf
    rec.room_label = scope_lbl
    rec.sort_type = activity.broadcast_sort or 'bubble'
    rec.sort_order = activity.broadcast_order or 'asc'
    rec.unit_count = int(activity.broadcast_unit or activity.unit_count or 7)
    rec.status = status
    rec.participant_count = participant_cnt
    rec.avg_score = avg_sc
    rec.max_score = max_sc
    rec.stats_json = json.dumps(stats_rows, ensure_ascii=False)
    rec.ended_at = timezone.now() if status == SortingExamRecord.STATUS_FINISHED else None
    rec.save()

    if status in (SortingExamRecord.STATUS_FINISHED, SortingExamRecord.STATUS_PAUSED):
        activity.is_exam_mode = False
        activity.save(update_fields=['is_exam_mode'])

    return rec


# =============================================================================
# 4. ระบบ Bingo Engine + Guard ตรวจสอบการเลือกเลขของนักเรียน
# =============================================================================
def generate_student_bingo_grid(room, custom_numbers=None):
    """
    สร้างหรือตรวจสอบตาราง Bingo ของนักเรียนตามขนาด (3x3, 4x4, 5x5) และช่วงตัวเลข
    พร้อมบังคับเงื่อนไขตำแหน่งมุมหรือตำแหน่งกลางตามที่ผู้ดูแลตั้งค่า (G.2)
    """
    n = int(room.size or 5)
    total_cells = n * n
    mn, mx = room.get_min_max_range()
    pool = list(range(mn, mx + 1))
    if len(pool) < total_cells:
        pool = list(range(1, total_cells + 10))

    corners, centers, special_indices = room.get_corner_and_center_indices()

    if custom_numbers and len(custom_numbers) == total_cells:
        nums = [int(x) for x in custom_numbers]
        if len(set(nums)) != total_cells:
            raise ValueError('ตัวเลขในตาราง Bingo ต้องไม่ซ้ำกัน')
        if any(x < mn or x > mx for x in nums):
            raise ValueError(f'ตัวเลขทุกช่องต้องอยู่ในช่วง {mn} ถึง {mx}')

        if room.special_corner_center_rule == 'even_corners_odd_center':
            for idx in corners:
                if nums[idx] % 2 != 0:
                    raise ValueError(f'ตามเงื่อนไขพิเศษของห้องนี้: ช่องมุมตารางต้องเป็น "เลขคู่" เท่านั้น (ช่องที่ {idx + 1})')
            for idx in centers:
                if nums[idx] % 2 == 0:
                    raise ValueError(f'ตามเงื่อนไขพิเศษของห้องนี้: ช่องตรงกลางตารางต้องเป็น "เลขคี่" เท่านั้น (ช่องที่ {idx + 1})')
        return nums

    # กรณีสุ่มสร้างตารางอัตโนมัติ (หรือล็อกมุม/กลางโดยระบบ)
    if room.special_corner_center_rule == 'even_corners_odd_center':
        evens = [x for x in pool if x % 2 == 0]
        odds = [x for x in pool if x % 2 == 1]
        random.shuffle(evens)
        random.shuffle(odds)
        grid = [0] * total_cells
        used = set()
        for idx in sorted(corners):
            val = evens.pop()
            grid[idx] = val
            used.add(val)
        for idx in sorted(centers):
            val = odds.pop()
            grid[idx] = val
            used.add(val)
        remaining = [x for x in pool if x not in used]
        random.shuffle(remaining)
        for i in range(total_cells):
            if grid[i] == 0:
                grid[i] = remaining.pop()
        return grid

    sampled = random.sample(pool, total_cells)
    return sampled


def check_bingo_win_patterns(room, grid_numbers, drawn_set):
    """
    ตรวจสอบว่าตาราง grid_numbers (ขนาด N*N) มีแนวที่ครบ Bingo ตาม win_patterns ของห้องหรือยัง
    คืนค่า list ของชื่อรูปแบบที่ชนะ (ถ้ายังไม่ชนะ คืน list ว่าง)
    """
    n = int(room.size or 5)
    if len(grid_numbers) != n * n:
        return []

    patterns_cfg = (room.win_patterns or 'all').lower()
    check_h = 'all' in patterns_cfg or 'horizontal' in patterns_cfg
    check_v = 'all' in patterns_cfg or 'vertical' in patterns_cfg
    check_d = 'all' in patterns_cfg or 'diagonal' in patterns_cfg
    check_c = 'four_corners' in patterns_cfg

    matched = []

    if check_h:
        for r in range(n):
            row_vals = [grid_numbers[r * n + c] for c in range(n)]
            if all(v in drawn_set for v in row_vals):
                matched.append(f'แนวนอน แถวที่ {r + 1}')

    if check_v:
        for c in range(n):
            col_vals = [grid_numbers[r * n + c] for r in range(n)]
            if all(v in drawn_set for v in col_vals):
                matched.append(f'แนวตั้ง คอลัมน์ที่ {c + 1}')

    if check_d:
        diag1 = [grid_numbers[i * n + i] for i in range(n)]
        if all(v in drawn_set for v in diag1):
            matched.append('แนวทแยงหลัก (ซ้ายบน-ขวาล่าง)')
        diag2 = [grid_numbers[i * n + (n - 1 - i)] for i in range(n)]
        if all(v in drawn_set for v in diag2):
            matched.append('แนวทแยงรอง (ขวาบน-ซ้ายล่าง)')

    if check_c:
        corners = [grid_numbers[0], grid_numbers[n - 1], grid_numbers[n * (n - 1)], grid_numbers[n * n - 1]]
        if all(v in drawn_set for v in corners):
            matched.append('4 มุมตาราง')

    return matched


def normalize_bingo_room_filter(target_room_code):
    """แปลงค่า filter ห้อง Bingo ให้เป็น 'all' หรือรหัสห้อง 2 หลัก เช่น '01'..'14'"""
    if target_room_code is None:
        return 'all'
    s = str(target_room_code).strip()
    if not s or s.lower() == 'all':
        return 'all'
    if s.isdigit():
        return s.zfill(2)
    return s


def get_bingo_room_label(room_code):
    """คืนชื่อแสดงผลของขอบเขตห้อง Bingo"""
    rc = normalize_bingo_room_filter(room_code)
    if rc == 'all':
        return 'ทุกห้อง (ทั้งระดับ)'
    c = Classroom.objects.filter(code=rc).first()
    if c:
        return c.name
    if rc.isdigit():
        return f'ม.4/{int(rc)}'
    if '-' in rc:
        g_part, r_part = rc.split('-', 1)
        if g_part.isdigit() and r_part.isdigit():
            return f'ม.{int(g_part)}/{int(r_part)}'
    return rc


def get_effective_drawn_qs(room, room_code='all'):
    """คืน QuerySet ของเลขที่ออกแล้วสำหรับขอบเขตที่เลือก (เฉพาะ 'all' หรือรวม 'all' + ห้องที่เลือก)"""
    rc = normalize_bingo_room_filter(room_code)
    if rc == 'all':
        return room.drawn_numbers.filter(target_room_code='all').order_by('created_at', 'id')
    return room.drawn_numbers.filter(target_room_code__in=['all', rc]).order_by('created_at', 'id')


def get_effective_drawn_list_and_set(room, room_code='all'):
    """คืน (list ของเลขที่ออกเรียงตามลำดับไม่ซ้ำ, set ของเลขที่ออก) สำหรับห้องที่กำหนด"""
    nums = []
    seen = set()
    for d in get_effective_drawn_qs(room, room_code).only('number'):
        if d.number not in seen:
            seen.add(d.number)
            nums.append(d.number)
    return nums, seen


def compute_bingo_number_hits(room, number, target_room_code='all'):
    """คำนวณสถิติว่าเลข number มีนักเรียนในห้องที่เลือก (หรือทุกห้อง) ได้รับลงในตารางกี่คน/กี่เปอร์เซ็นต์"""
    rc = normalize_bingo_room_filter(target_room_code)
    target_val = int(number)
    cards_qs = room.cards.select_related('student', 'student__classroom').order_by('student__room_code', 'student__class_number')
    if rc != 'all':
        cards_qs = cards_qs.filter(student__room_code=rc)

    cards = list(cards_qs)
    hit_students = []
    room_buckets = {}

    for card in cards:
        st = card.student
        st_rc = st.room_code or '99'
        st_label = st.room_display
        sort_key = (int(st_rc) if st_rc.isdigit() else 99, st_label)
        if sort_key not in room_buckets:
            room_buckets[sort_key] = {'room_code': st_rc, 'hits': 0, 'total': 0}
        room_buckets[sort_key]['total'] += 1

        grid = card.get_grid_list()
        if target_val in grid:
            room_buckets[sort_key]['hits'] += 1
            hit_students.append({
                'student_id': st.student_id or st.username,
                'name': st.get_full_name(),
                'room': st_label,
                'room_code': st_rc,
                'class_number': st.class_number,
                'avatar': st.avatar_url,
                'initial': st.avatar_initial,
            })

    by_room = {}
    for (_sk, r_label), b in sorted(room_buckets.items(), key=lambda x: x[0]):
        tot = b['total']
        by_room[r_label] = {
            'room_code': b['room_code'],
            'hits': b['hits'],
            'total': tot,
            'percent': round((b['hits'] * 100.0 / tot), 1) if tot else 0.0,
        }

    eligible_cnt = len(cards)
    hit_cnt = len(hit_students)
    return {
        'number': target_val,
        'target_room_code': rc,
        'target_room_label': get_bingo_room_label(rc),
        'hit_count': hit_cnt,
        'eligible_cards_count': eligible_cnt,
        'hit_percent': round((hit_cnt * 100.0 / eligible_cnt), 1) if eligible_cnt else 0.0,
        'hit_students': hit_students,
        'by_room': by_room,
    }


def validate_student_bingo_pick(room, student, chosen_number):
    """
    G.3 & G.4 การตรวจสอบเงื่อนไขการเลือกเลขของนักเรียน:
    1. ต้องเป็นตัวเลขที่ยังไม่ถูกเปิด (ตรวจสอบจากเลขที่ออกของทั้งระดับ + ห้องของนักเรียน)
    2. ก่อนนักเรียนเลือกเลข ระบบตรวจสอบว่าเลขนั้นอยู่ในตารางของตนเองหรือไม่
    3. ตัวเลขนั้นต้องไม่เป็นตำแหน่งมุมหรือตรงกลางของตาราง
    4. ระบบจำลองการออกเลขนั้น (Simulation) และตรวจว่าทำให้เกิดแนวชนะหรือไม่
       หากทำให้คนเลือก Bingo ทันที ให้ระบบปฏิเสธการเลือก!
    """
    mn, mx = room.get_min_max_range()
    num = int(chosen_number)
    if num < mn or num > mx:
        return False, f'หมายเลข {num} ไม่อยู่ในช่วงที่กำหนด ({mn}–{mx})'

    st_room_code = normalize_bingo_room_filter(student.room_code or '01')
    _, drawn_set = get_effective_drawn_list_and_set(room, st_room_code)
    if num in drawn_set:
        return False, f'หมายเลข {num} ถูกเปิดไปแล้ว กรุณาเลือกหมายเลขอื่น'

    card = BingoCard.objects.filter(room=room, student=student).first()
    if not card:
        return False, 'คุณยังไม่ได้สร้างตาราง Bingo ในห้องนี้'

    grid = card.get_grid_list()
    if num not in grid:
        return False, f'ปฏิเสธการเลือก: หมายเลข {num} ไม่ได้อยู่ในตาราง Bingo ของคุณ'

    idx = grid.index(num)
    corners, centers, _ = room.get_corner_and_center_indices()
    if idx in corners:
        return False, f'ปฏิเสธการเลือก (G.4): หมายเลข {num} อยู่ในตำแหน่ง "มุมตาราง" ห้ามนักเรียนเลือกเลขตำแหน่งมุม'
    if idx in centers:
        return False, f'ปฏิเสธการเลือก (G.4): หมายเลข {num} อยู่ในตำแหน่ง "กลางตาราง" ห้ามนักเรียนเลือกเลขตำแหน่งตรงกลาง'

    # จำลองการออกเลขนั้น (Simulation)
    simulated_drawn = set(drawn_set)
    simulated_drawn.add(num)
    simulated_wins = check_bingo_win_patterns(room, grid, simulated_drawn)
    if simulated_wins:
        return False, (
            f'ปฏิเสธการเลือก (G.4 Simulation Guard): หากออกหมายเลข {num} จะทำให้ตารางของคุณ '
            f'ชนะ Bingo ทันที ({", ".join(simulated_wins)}) ระบบไม่อนุญาตให้เลือกเลขที่ทำให้ตนเอง Bingo ทันที!'
        )

    return True, 'ผ่านเงื่อนไขการเลือกตัวเลข'


def draw_next_bingo_number(room, mode='normal', chosen_number=None, student=None, teacher=None, target_room_code='all'):
    """
    ดำเนินการออกเลข Bingo ตามโหมดและห้องที่เลือก filter (all=ทั้งระดับ หรือ 01-14=รายห้อง):
    - normal: สุ่มแบบปกติ
    - conditional: สุ่มแบบมีเงื่อนไข (เช่น ไม่ออกเลขคู่/คี่ หรือออกเฉพาะครึ่งช่วง)
    - student_pick: นักเรียนเลือกเลข (ออกให้ห้องของนักเรียนคนนั้นและผ่าน validate_student_bingo_pick)
    - teacher_manual: ผู้ดูแลพิมพ์ระบุเลข
    พร้อมคำนวณสถิติว่าเลขที่ออกมีนักเรียนในห้องที่เลือกได้รับกี่คน และตรวจหาผู้ชนะอัตโนมัติ
    """
    mn, mx = room.get_min_max_range()
    rc = normalize_bingo_room_filter(target_room_code)
    if mode == BingoDrawnNumber.MODE_STUDENT and student and rc == 'all':
        rc = normalize_bingo_room_filter(student.room_code or '01')

    _, drawn_set = get_effective_drawn_list_and_set(room, rc)

    effective_mode = mode
    if mode == BingoDrawnNumber.MODE_STUDENT:
        ok, msg = validate_student_bingo_pick(room, student, chosen_number)
        if not ok:
            raise ValueError(msg)
        target_num = int(chosen_number)
    elif mode == BingoDrawnNumber.MODE_MANUAL and chosen_number is not None:
        target_num = int(chosen_number)
        if target_num < mn or target_num > mx:
            raise ValueError(f'ตัวเลขต้องอยู่ในช่วง {mn}–{mx}')
        if target_num in drawn_set:
            raise ValueError(f'หมายเลข {target_num} ถูกเปิดไปแล้วใน{get_bingo_room_label(rc)}')
    else:
        candidates = [x for x in range(mn, mx + 1) if x not in drawn_set]
        if not candidates:
            raise ValueError(f'ตัวเลขในช่วงนี้ของ {get_bingo_room_label(rc)} ถูกเปิดครบทุกหมายเลขแล้ว')

        if mode == BingoDrawnNumber.MODE_CONDITIONAL or room.draw_condition != 'normal':
            cond = room.draw_condition
            mid = (mn + mx) // 2
            if cond == 'no_even':
                filtered = [x for x in candidates if x % 2 == 1]
            elif cond == 'no_odd':
                filtered = [x for x in candidates if x % 2 == 0]
            elif cond == 'only_low_half':
                filtered = [x for x in candidates if x <= mid]
            elif cond == 'only_high_half':
                filtered = [x for x in candidates if x > mid]
            else:
                filtered = candidates
            if cond != 'normal' and not filtered:
                raise ValueError(
                    f'ตัวเลขที่ตรงเงื่อนไข "{room.get_draw_condition_display()}" ของ {get_bingo_room_label(rc)} '
                    f'ถูกเปิดครบหมดแล้ว กรุณาเปลี่ยนเงื่อนไขการสุ่ม'
                )
            if filtered:
                candidates = filtered
            if mode == BingoDrawnNumber.MODE_NORMAL and cond != 'normal':
                effective_mode = BingoDrawnNumber.MODE_CONDITIONAL

        target_num = random.choice(candidates)

    hit_stats = compute_bingo_number_hits(room, target_num, rc)

    with transaction.atomic():
        drawn_obj = BingoDrawnNumber.objects.create(
            room=room,
            target_room_code=rc,
            number=target_num,
            drawn_by_mode=effective_mode,
            drawn_by_student=student if mode == BingoDrawnNumber.MODE_STUDENT else None,
            hit_count=hit_stats['hit_count'],
            eligible_cards_count=hit_stats['eligible_cards_count'],
        )
        if room.status in (BingoRoom.STATUS_OPEN, BingoRoom.STATUS_FINISHED):
            room.status = BingoRoom.STATUS_PLAYING
            room.save(update_fields=['status'])

        existing_winner_ids = set(room.winners.values_list('student_id', flat=True))
        next_rank = len(existing_winner_ids) + 1
        new_winners = []

        cards_qs = room.cards.select_related('student', 'student__classroom').order_by('created_at')
        if rc != 'all':
            cards_qs = cards_qs.filter(student__room_code=rc)

        room_drawn_cache = {}
        for card in cards_qs:
            if card.student_id in existing_winner_ids:
                continue
            st_room_code = normalize_bingo_room_filter(card.student.room_code or '01')
            if st_room_code not in room_drawn_cache:
                _, s_set = get_effective_drawn_list_and_set(room, st_room_code)
                room_drawn_cache[st_room_code] = s_set
            grid = card.get_grid_list()
            wins = check_bingo_win_patterns(room, grid, room_drawn_cache[st_room_code])
            if wins:
                room_rank = BingoWinner.objects.filter(room=room, room_code=st_room_code).count() + 1
                reason_tag = f' [BINGO_ROOM:{room.id}]'
                reason_base = f'ชนะเกม Bingo "{room.title}" (ห้อง {card.student.room_display} อันดับที่ {room_rank}, {", ".join(wins)}) ด้วยหมายเลข {target_num}'
                bingo_reason = f'{reason_base[:255 - len(reason_tag)]}{reason_tag}'
                log = award_points_by_rule(
                    student=card.student,
                    rule_code='bingo_winner',
                    default_name='ชนะเกม Bingo',
                    default_points=2.0,
                    source_module='bingo',
                    custom_reason=bingo_reason,
                    awarded_by=teacher,
                    score_period=get_active_score_period(room.academic_year, semester=room.semester),
                )
                w_obj = BingoWinner.objects.create(
                    room=room,
                    student=card.student,
                    room_code=st_room_code,
                    room_rank_order=room_rank,
                    win_pattern=', '.join(wins),
                    winning_number=target_num,
                    rank_order=next_rank,
                    score_awarded=log.points,
                )
                next_rank += 1
                new_winners.append(w_obj)

    drawn_obj.hit_stats = hit_stats
    return drawn_obj, new_winners


# =============================================================================
# 5. AI สร้างข้อสอบวิทยาการคำนวณ (Gemini API / Claude API / Smart CS Bank)
# =============================================================================
SMART_CS_TOPIC_TEMPLATES = {
    'linear_search': [
        {
            'q': 'การค้นหาข้อมูลแบบเรียงลำดับ (Linear Search) มีหลักการทำงานอย่างไร?',
            'a': 'ตรวจสอบข้อมูลทีละตัวตั้งแต่ตำแหน่งแรกไปเรื่อย ๆ จนกว่าจะพบหรือครบทุกตำแหน่ง',
            'b': 'แบ่งครึ่งชุดข้อมูลตรงกลางแล้วตัดทิ้งครึ่งหนึ่งทุกครั้ง',
            'c': 'สลับข้อมูลคู่ที่อยู่ติดกันจนกว่าข้อมูลจะเรียงจากน้อยไปมาก',
            'd': 'ต้องเรียงลำดับข้อมูลให้เรียบร้อยก่อนจึงจะค้นหาได้',
            'ans': 'A',
            'exp': 'Linear Search ไล่เปรียบเทียบค่าเป้าหมายกับสมาชิกทีละตำแหน่งตั้งแต่ต้นจนจบ ใช้ได้ทั้งข้อมูลที่เรียงแล้วและยังไม่เรียง',
        },
        {
            'q': 'ชุดข้อมูล [14, 7, 25, 9, 18] หากใช้ Linear Search ค้นหาเลข 9 ต้องเปรียบเทียบกี่ครั้ง?',
            'a': '4 ครั้ง', 'b': '1 ครั้ง', 'c': '2 ครั้ง', 'd': '5 ครั้ง', 'ans': 'A',
            'exp': 'ตรวจที่ index 0 (14), index 1 (7), index 2 (25), index 3 (9) รวม 4 ครั้งจึงพบข้อมูล',
        },
        {
            'q': 'กรณีแย่ที่สุด (Worst Case) ของการค้นหาแบบเรียงลำดับในข้อมูล n ตัว คือข้อใด?',
            'a': 'ไม่พบข้อมูล หรือข้อมูลอยู่ที่ตำแหน่งสุดท้าย ต้องตรวจครบ n ครั้ง',
            'b': 'ข้อมูลอยู่ที่ตำแหน่งแรกสุด ตรวจเพียง 1 ครั้ง',
            'c': 'ตรวจเพียง log2(n) ครั้ง',
            'd': 'ต้องตรวจ n x n ครั้ง',
            'ans': 'A',
            'exp': 'หากข้อมูลอยู่ที่ตำแหน่งสุดท้ายหรือไม่พบเลย Linear Search ต้องเปรียบเทียบครบทั้ง n ตัว',
        },
    ],
    'binary_search': [
        {
            'q': 'การค้นหาข้อมูลแบบเรียงทวิภาค (Binary Search) มีเงื่อนไขสำคัญอย่างไรก่อนเริ่มค้นหา?',
            'a': 'ข้อมูลในชุดนั้นต้องถูกเรียงลำดับไว้แล้ว',
            'b': 'ข้อมูลต้องมีจำนวนสมาชิกเป็นเลขคู่เสมอ',
            'c': 'ข้อมูลต้องมีค่าน้อยกว่า 100 เท่านั้น',
            'd': 'ข้อมูลต้องเรียงแบบสุ่มเพื่อความยุติธรรม',
            'ans': 'A',
            'exp': 'Binary Search อาศัยการเปรียบเทียบค่ากลางแล้วตัดครึ่งที่ไม่ใช่ทิ้ง จึงต้องเรียงลำดับข้อมูลก่อน',
        },
        {
            'q': 'ใน Binary Search หาก low = 0 และ high = 6 ค่า index กึ่งกลาง (mid) คือข้อใด?',
            'a': '3', 'b': '2', 'c': '4', 'd': '6', 'ans': 'A',
            'exp': 'คำนวณ mid = (low + high) // 2 = (0 + 6) // 2 = 3',
        },
        {
            'q': 'หากค่าเป้าหมายน้อยกว่าค่าที่ตำแหน่ง mid ในชุดข้อมูลที่เรียงจากน้อยไปมาก ต้องปรับขอบเขตอย่างไร?',
            'a': 'ปรับ high = mid - 1 เพื่อค้นหาเฉพาะฝั่งซ้าย',
            'b': 'ปรับ low = mid + 1 เพื่อค้นหาเฉพาะฝั่งขวา',
            'c': 'สิ้นสุดการค้นหาทันทีว่าไม่พบ',
            'd': 'นำ mid + 1 และ high - 1 พร้อมกัน',
            'ans': 'A',
            'exp': 'เพราะข้อมูลเรียงจากน้อยไปมาก ค่าที่น้อยกว่า A[mid] ย่อมอยู่ทางซ้าย (index < mid) จึงปรับ high = mid - 1',
        },
    ],
    'leap_year': [
        {
            'q': 'ปีอธิกสุรทิน (Leap Year) ในปีนั้นเดือนกุมภาพันธ์มีกี่วัน และปีนั้นมีทั้งหมดกี่วัน?',
            'a': 'เดือนกุมภาพันธ์มี 29 วัน และทั้งปีมี 366 วัน',
            'b': 'เดือนกุมภาพันธ์มี 28 วัน และทั้งปีมี 365 วัน',
            'c': 'เดือนกุมภาพันธ์มี 30 วัน และทั้งปีมี 366 วัน',
            'd': 'เดือนกุมภาพันธ์มี 29 วัน และทั้งปีมี 365 วัน',
            'ans': 'A',
            'exp': 'ปีอธิกสุรทินเพิ่มวันที่ 29 กุมภาพันธ์เข้ามา ทำให้มี 366 วันใน 1 ปี',
        },
        {
            'q': 'ข้อใดคือเงื่อนไขที่ถูกต้องในการตรวจสอบปี ค.ศ. ว่าเป็นปีอธิกสุรทินหรือไม่?',
            'a': 'หารด้วย 400 ลงตัว หรือ (หารด้วย 4 ลงตัว แต่หารด้วย 100 ไม่ลงตัว)',
            'b': 'หารด้วย 4 ลงตัวเพียงอย่างเดียวไม่มีข้อยกเว้น',
            'c': 'หารด้วย 100 ลงตัวทุกปีถือเป็นปีอธิกสุรทิน',
            'd': 'นำปี พ.ศ. มาหารด้วย 4 ลงตัวโดยไม่ต้องแปลงเป็น ค.ศ.',
            'ans': 'A',
            'exp': 'เช่น ค.ศ. 1900 หารด้วย 4 และ 100 ลงตัวแต่หาร 400 ไม่ลงตัว จึงไม่ใช่ปีอธิกสุรทิน ส่วน ค.ศ. 2000 หาร 400 ลงตัวจึงเป็นปีอธิกสุรทิน',
        },
        {
            'q': 'หากต้องการตรวจสอบปี พ.ศ. 2567 ว่าเป็นปีอธิกสุรทินหรือไม่ ขั้นแรกควรทำอย่างไร?',
            'a': 'แปลงเป็นปี ค.ศ. ก่อน โดยนำ 2567 - 543 = ค.ศ. 2024 แล้วนำไปตรวจเงื่อนไข',
            'b': 'นำ 2567 หาร 4 ทันที',
            'c': 'นำ 2567 + 543 ก่อนตรวจ',
            'd': 'นำ 2567 หาร 12 ดูเศษ',
            'ans': 'A',
            'exp': 'กฎปีอธิกสุรทินอ้างอิงตามปีคริสต์ศักราช จึงต้องลบ 543 เพื่อแปลงจาก พ.ศ. เป็น ค.ศ. (2567 - 543 = 2024 ซึ่งเป็นปีอธิกสุรทิน)',
        },
    ],
}

SMART_CS_QUESTION_TEMPLATES = [
    {
        'q': 'อัลกอริทึมการเรียงลำดับข้อมูล (Sorting Algorithm) ใดที่เปรียบเทียบข้อมูลคู่ที่อยู่ติดกันแล้วสลับตำแหน่งไปเรื่อย ๆ จนกว่าจะเรียงเสร็จ?',
        'a': 'Bubble Sort', 'b': 'Selection Sort', 'c': 'Insertion Sort', 'd': 'Binary Search', 'ans': 'A',
        'exp': 'Bubble Sort เปรียบเทียบข้อมูลคู่ที่อยู่ติดกันและสลับตำแหน่งหากลำดับไม่ถูกต้อง เหมือนฟองอากาศที่ลอยขึ้น'
    },
    {
        'q': 'หากมีชุดข้อมูล [12, 5, 9, 3] เมื่อผ่านการเรียงลำดับแบบ Selection Sort (น้อยไปมาก) ในรอบที่ 1 (Pass 1) จะได้ผลลัพธ์ใด?',
        'a': '[3, 5, 9, 12]', 'b': '[5, 9, 3, 12]', 'c': '[3, 12, 5, 9]', 'd': '[12, 9, 5, 3]', 'ans': 'A',
        'exp': 'Selection Sort รอบที่ 1 จะค้นหาค่าที่น้อยที่สุดในชุดข้อมูลคือ 3 แล้วนำมาสลับกับตำแหน่งแรก (12) จึงได้ [3, 5, 9, 12]'
    },
    {
        'q': 'อัลกอริทึม Insertion Sort มีหลักการทำงานคล้ายกับกิจกรรมใดในชีวิตประจำวันมากที่สุด?',
        'a': 'การหยิบไพ่ขึ้นมาทีละใบแล้วแทรกเข้าในตำแหน่งที่เรียงอยู่แล้วในมือ',
        'b': 'การโยนเหรียญเสี่ยงทายหัวก้อย',
        'c': 'การเปิดพจนานุกรมจากหน้ากึ่งกลางเล่ม',
        'd': 'การจับคู่ถุงเท้าที่มีสีเดียวกันจากกอง',
        'ans': 'A',
        'exp': 'Insertion Sort นำข้อมูลตัวถัดไปมาแทรก (Insert) ลงในส่วนของข้อมูลด้านซ้ายที่เรียงลำดับไว้เรียบร้อยแล้ว'
    },
    {
        'q': 'ความซับซ้อนของเวลา (Time Complexity) ในกรณีแย่ที่สุด (Worst Case) ของ Bubble Sort, Selection Sort และ Insertion Sort คือข้อใด?',
        'a': 'O(n²)', 'b': 'O(log n)', 'c': 'O(1)', 'd': 'O(n log n)', 'ans': 'A',
        'exp': 'อัลกอริทึมการเรียงลำดับพื้นฐานทั้ง 3 แบบมีลูปซ้อนกัน 2 ชั้น จึงมี Time Complexity ในกรณีแย่ที่สุดเป็น O(n²)'
    },
    {
        'q': 'ในแนวคิดเชิงคำนวณ (Computational Thinking) การแบ่งปัญหาใหญ่ออกเป็นปัญหาย่อย ๆ ที่จัดการได้ง่ายขึ้น เรียกว่าอะไร?',
        'a': 'Decomposition (การแยกส่วนประกอบและการย่อยปัญหา)',
        'b': 'Pattern Recognition (การหารูปแบบ)',
        'c': 'Abstraction (การคิดเชิงนามธรรม)',
        'd': 'Algorithm Design (การออกแบบขั้นตอนวิธี)',
        'ans': 'A',
        'exp': 'Decomposition คือการย่อยปัญหาที่ซับซ้อนออกเป็นส่วนย่อย ๆ เพื่อให้ง่ายต่อการแก้ปัญหาและพัฒนาโปรแกรม'
    },
    {
        'q': 'โครงสร้างข้อมูลใดทำงานในลักษณะ LIFO (Last-In, First-Out) เข้าทีหลังออกก่อน?',
        'a': 'Stack (สแต็ก)', 'b': 'Queue (คิว)', 'c': 'Array 2 มิติ', 'd': 'Linked List', 'ans': 'A',
        'exp': 'Stack มีหลักการวางซ้อนกันแบบ LIFO (Last-In, First-Out) ข้อมูลที่ใส่เข้าไปล่าสุดจะถูกนำออกมาก่อน'
    },
    {
        'q': 'การค้นหาแบบทวิภาค (Binary Search) มีเงื่อนไขสำคัญอย่างไรก่อนที่จะสามารถใช้งานได้?',
        'a': 'ข้อมูลในชุดนั้นจะต้องถูกเรียงลำดับ (Sorted) ไว้เรียบร้อยแล้ว',
        'b': 'ข้อมูลต้องมีจำนวนเป็นเลขคู่เท่านั้น',
        'c': 'ข้อมูลต้องไม่มีเลขซ้ำกันเลย',
        'd': 'ต้องเก็บข้อมูลไว้ในตัวแปรแบบ String เท่านั้น',
        'ans': 'A',
        'exp': 'Binary Search ใช้วิธีแบ่งครึ่งช่วงการค้นหา ดังนั้นข้อมูลจะต้องเรียงลำดับจากน้อยไปมากหรือมากไปน้อยก่อนเสมอ'
    },
]


def generate_ai_quiz_questions(topic_prompt, count=5):
    """
    เรียก Gemini API หรือ Claude API หากตั้งค่า API Key ไว้ใน SystemSetting
    หากไม่ได้ใส่ API Key ระบบจะใช้ Smart Computational Science Question Generator สร้างข้อสอบตามหัวข้อทันที
    """
    setting = SystemSetting.get()
    count = max(1, min(15, int(count or 5)))

    if setting.ai_provider == 'gemini' and setting.gemini_api_key.strip():
        try:
            url = f'https://generativelanguage.googleapis.com/v1beta/models/gemini-1.5-flash:generateContent?key={setting.gemini_api_key.strip()}'
            prompt = (
                f'สร้างข้อสอบปรนัย 4 ตัวเลือก วิชาวิทยาการคำนวณ ระดับมัธยมศึกษา จำนวน {count} ข้อ '
                f'ในหัวข้อ: "{topic_prompt}" โดยตอบกลับมาเป็น JSON Array เท่านั้น รูปแบบ: '
                '[{"q":"...","a":"...","b":"...","c":"...","d":"...","ans":"A","exp":"..."}]'
            )
            payload = json.dumps({'contents': [{'parts': [{'text': prompt}]}]}).encode('utf-8')
            req = urllib.request.Request(url, data=payload, headers={'Content-Type': 'application/json'})
            with urllib.request.urlopen(req, timeout=12) as resp:
                data = json.loads(resp.read().decode('utf-8'))
                text = data['candidates'][0]['content']['parts'][0]['text']
                m = re.search(r'\[.*\]', text, re.DOTALL)
                if m:
                    parsed = json.loads(m.group(0))
                    if isinstance(parsed, list) and parsed:
                        return parsed[:count], 'Google Gemini API'
        except Exception:
            pass

    elif setting.ai_provider == 'claude' and setting.claude_api_key.strip():
        try:
            url = 'https://api.anthropic.com/v1/messages'
            prompt = (
                f'สร้างข้อสอบปรนัย 4 ตัวเลือก วิชาวิทยาการคำนวณ จำนวน {count} ข้อ ในหัวข้อ "{topic_prompt}" '
                'ตอบเป็น JSON Array รูปแบบ [{"q":"...","a":"...","b":"...","c":"...","d":"...","ans":"A","exp":"..."}]'
            )
            payload = json.dumps({
                'model': 'claude-3-haiku-20240307',
                'max_tokens': 2000,
                'messages': [{'role': 'user', 'content': prompt}],
            }).encode('utf-8')
            req = urllib.request.Request(url, data=payload, headers={
                'Content-Type': 'application/json',
                'x-api-key': setting.claude_api_key.strip(),
                'anthropic-version': '2023-06-01',
            })
            with urllib.request.urlopen(req, timeout=12) as resp:
                data = json.loads(resp.read().decode('utf-8'))
                text = data['content'][0]['text']
                m = re.search(r'\[.*\]', text, re.DOTALL)
                if m:
                    parsed = json.loads(m.group(0))
                    if isinstance(parsed, list) and parsed:
                        return parsed[:count], 'Anthropic Claude API'
        except Exception:
            pass

    # Fallback: Smart CS Generator ที่เลือกคลังโจทย์ตรงหัวข้อก่อนแล้วสับเปลี่ยนตัวเลือกอัตโนมัติ
    tp_lower = (topic_prompt or '').lower()
    topic_key = None
    if any(k in tp_lower for k in ('ทวิภาค', 'binary', 'กึ่งกลาง')):
        topic_key = 'binary_search'
    elif any(k in tp_lower for k in ('ค้นหาแบบเรียงลำดับ', 'ค้นหาข้อมูลแบบเรียงลำดับ', 'linear', 'เชิงเส้น')):
        topic_key = 'linear_search'
    elif any(k in tp_lower for k in ('อธิกสุรทิน', 'leap')):
        topic_key = 'leap_year'

    if topic_key and topic_key in SMART_CS_TOPIC_TEMPLATES:
        pool = list(SMART_CS_TOPIC_TEMPLATES[topic_key]) + list(SMART_CS_QUESTION_TEMPLATES)
    else:
        pool = list(SMART_CS_QUESTION_TEMPLATES)
    results = []
    for i in range(count):
        base = dict(pool[i % len(pool)])
        choices = [('A', base['a']), ('B', base['b']), ('C', base['c']), ('D', base['d'])]
        correct_text = dict(choices).get(base['ans'], base['a'])
        vals = [c[1] for c in choices]
        random.shuffle(vals)
        new_ans = ['A', 'B', 'C', 'D'][vals.index(correct_text)]
        results.append({
            'q': f'[{topic_prompt or "วิทยาการคำนวณ"}] {base["q"]}',
            'a': vals[0],
            'b': vals[1],
            'c': vals[2],
            'd': vals[3],
            'ans': new_ans,
            'exp': base['exp'],
        })
    return results, 'Smart CS AI Generator (Built-in)'


# =============================================================================
# 6. นำเข้าข้อมูลเริ่มต้นจากโปรเจกต์เดิม (DebsirinLotto & DSbasicsorting)
# =============================================================================
ATTENDANCE_CONSIDER_RULES = [
    ('attendance_material_fail', 'ตรวจสอบ (ไม่นำหนังสือ/สมุด)', ScoreRule.TYPE_MINUS, 2.0, 'กฎพิจารณาคะแนนเช็คชื่อ: ตรวจสอบหนังสือ/สมุด', True),
    ('attendance_last_x', 'X คนสุดท้าย (ลงทะเบียนช้า)', ScoreRule.TYPE_MINUS, 2.0, 'กฎพิจารณาคะแนนเช็คชื่อ: X คนสุดท้าย', True),
    ('attendance_absent', 'ขาดเรียน (เช็คชื่อ)', ScoreRule.TYPE_MINUS, 2.0, 'กฎพิจารณาคะแนนเช็คชื่อ: ขาดเรียน', True),
]

SYSTEM_RULE_LINK_CHOICES = [
    ('attendance_on_time', 'เช็คชื่อ: เข้าเรียนตรงเวลา'),
    ('bring_book', 'เช็คชื่อ: นำหนังสือเรียนมาเรียน'),
    ('bring_notebook', 'เช็คชื่อ: นำสมุดมาเรียน'),
    ('attendance_material_fail', 'เช็คชื่อ: ตรวจสอบ (ไม่นำหนังสือ/สมุด)'),
    ('attendance_last_x', 'เช็คชื่อ: X คนสุดท้าย (ลงทะเบียนช้า)'),
    ('attendance_absent', 'เช็คชื่อ: ขาดเรียน'),
    ('sorting_top_exam', 'กิจกรรม: เรียงลำดับสูงสุดในรอบสอบ'),
    ('bingo_winner', 'เกม: ชนะเกม Bingo'),
    ('lotto_picked', 'เกม: ถูกสุ่มจาก Lotto'),
    ('quiz_passed', 'แบบทดสอบ AI: ผ่านเกณฑ์'),
]


DEFAULT_SCORE_RULES = [
    ('sorting_top_exam', 'ทำกิจกรรมเรียงลำดับสูงสุดในรอบสอบ', ScoreRule.TYPE_PLUS, 2.0, 'ระบบให้อัตโนมัติเมื่อปิดรอบสอบ', True),
    ('bingo_winner', 'ชนะเกม Bingo', ScoreRule.TYPE_PLUS, 2.0, 'ระบบให้อัตโนมัติเมื่อมีผู้ชนะ', True),
    ('lotto_picked', 'ถูกสุ่มจาก Lotto', ScoreRule.TYPE_PLUS, 1.0, 'ระบบให้อัตโนมัติเมื่อสุ่ม', True),
    ('attendance_on_time', 'เข้าเรียนตรงเวลาและเช็คชื่อตามแผนผังที่นั่ง', ScoreRule.TYPE_PLUS, 1.0, 'ระบบให้อัตโนมัติเมื่อเช็คชื่อ', True),
    ('bring_book', 'นำหนังสือเรียนมาเรียน', ScoreRule.TYPE_PLUS, 1.0, 'ครูคลิกเช็คจากแผนผังที่นั่งห้องเรียน', True),
    ('bring_notebook', 'นำสมุดมาเรียน', ScoreRule.TYPE_PLUS, 1.0, 'ครูคลิกเช็คจากแผนผังที่นั่งห้องเรียน', True),
    ('quiz_passed', 'ทำแบบทดสอบ AI ผ่านเกณฑ์', ScoreRule.TYPE_PLUS, 2.0, 'ระบบให้อัตโนมัติเมื่อส่งแบบทดสอบ', True),
    ('active_answer', 'ตอบคำถามหรือนำเสนอผลงานในชั้นเรียน', ScoreRule.TYPE_PLUS, 1.0, 'ครูผู้สอนกดให้คะแนน', False),
    ('late_submission', 'ส่งงานล่าช้ากว่ากำหนด', ScoreRule.TYPE_MINUS, 1.0, 'ครูผู้สอนกดหักคะแนน', False),
]


def ensure_attendance_consider_rules(semester=None):
    """สร้างกฎคะแนน 3 กลุ่มสำหรับหน้าเช็คชื่อแยกตามภาคเรียน (ตรวจสอบ, X คนสุดท้าย, ขาดเรียน)"""
    sem = (semester or get_current_semester()).strip() or '2'
    rules_map = {}
    for code, name, rtype, pts, note, is_auto in ATTENDANCE_CONSIDER_RULES:
        rule, created = ScoreRule.objects.get_or_create(
            code=code,
            semester=sem,
            defaults={'name': name, 'rule_type': rtype, 'points': pts, 'note': note, 'is_auto': is_auto}
        )
        if not created and not rule.is_auto and (rule.note or '').startswith('กฎพิจารณาคะแนนเช็คชื่อ:'):
            rule.is_auto = True
            rule.save(update_fields=['is_auto'])
        rules_map[code] = rule
    return rules_map


GAME_SCORE_RULE_CODES = ('sorting_top_exam', 'bingo_winner', 'lotto_picked')


def get_system_rule_link_choices(semester=None):
    """คืนรายการเชื่อมโยงกฎคะแนนอัตโนมัติตามภาคเรียน (ภาค 1 ไม่มี Sorting/Bingo/Lotto)"""
    sem = (semester or get_current_semester()).strip() or '2'
    if not SystemSetting.get().is_games_enabled(sem):
        return [item for item in SYSTEM_RULE_LINK_CHOICES if item[0] not in GAME_SCORE_RULE_CODES]
    return list(SYSTEM_RULE_LINK_CHOICES)


def ensure_default_score_rules(semester=None):
    """สร้างกฎคะแนนมาตรฐานแยกตามภาคเรียน (ไม่สร้างกฎเกมในภาคเรียนที่ 1)"""
    sem = (semester or get_current_semester()).strip() or '2'
    games_on = SystemSetting.get().is_games_enabled(sem)
    for code, name, rtype, pts, note, is_auto in DEFAULT_SCORE_RULES:
        if not games_on and code in GAME_SCORE_RULE_CODES:
            continue
        ScoreRule.objects.get_or_create(
            code=code,
            semester=sem,
            defaults={'name': name, 'rule_type': rtype, 'points': pts, 'note': note, 'is_auto': is_auto},
        )
    ensure_attendance_consider_rules(semester=sem)


def recalculate_all_students_total_scores(academic_year=None):
    """คำนวณ total_score ใหม่ให้นักเรียนทุกคนในปีการศึกษา (เรียกเมื่อสลับภาคเรียน)"""
    yr = (academic_year or get_current_academic_year()).strip()
    qs = User.objects.filter(role=User.ROLE_STUDENT, is_active=True)
    if yr:
        qs = qs.filter(academic_year=yr)
    for st in qs:
        st.recalculate_total_score()


def seed_initial_comsc4_data():
    """
    สร้างข้อมูลเริ่มต้นให้พร้อมใช้งานทันทีเมื่อรัน run.bat:
    1. Admin (admin / 1234) และ ครูผู้สอน (teacher / 1234)
    2. ห้องเรียน ม.4/1 ถึง ม.4/14 (รหัส 01 - 14, กระดานดำอยู่ล่างสุด)
    3. นำเข้ารายชื่อนักเรียนโรงเรียนเทพศิรินทร์จาก students_data.csv (ตามกระบวนการ DSCOMPOSN)
    4. สร้างกฎคะแนนมาตรฐาน (รวม 3 กฎจากระบบเกม และเช็คหนังสือ/สมุด)
    5. สร้างกิจกรรมเริ่มต้นของ DSBasicSorting, ห้อง Bingo (เล่นพร้อมกันทั้งระดับต่อเนื่อง) และรอบสุ่ม Debsirin Lotto
    """
    setting = SystemSetting.get()
    cur_yr = (setting.current_academic_year or '2569').strip() or '2569'
    ensure_academic_year_exists(cur_yr, make_current=True)

    # 1. สร้าง Admin และ Teacher เริ่มต้น (ไม่เขียนทับสิทธิ์หรือรหัสผ่านที่ผู้ใช้เปลี่ยนแล้ว)
    if not User.objects.filter(username='admin').exists():
        User.objects.create_superuser(
            'admin', '1234', first_name='ผู้ดูแลระบบสูงสุด', last_name='COMSC4',
            role=User.ROLE_ADMIN, email='oonsura@debsirin.ac.th',
            allow_google_oauth=True, allow_password_login=True,
        )
    else:
        adm_obj = User.objects.filter(username='admin').first()
        if adm_obj and (not adm_obj.email or adm_obj.email.lower() == 'admin@debsirin.ac.th'):
            adm_obj.email = 'oonsura@debsirin.ac.th'
            adm_obj.save(update_fields=['email'])
    if not User.objects.filter(username='teacher').exists():
        User.objects.create_user('teacher', '1234', first_name='ครูผู้สอน', last_name='วิทยาการคำนวณ', role=User.ROLE_TEACHER, email='teacher@debsirin.ac.th', allow_password_login=True)

    # 2. สร้างกฎคะแนนมาตรฐานแยกตามภาคเรียนปัจจุบัน
    ensure_default_score_rules(semester=get_current_semester())

    # 3. สร้างห้องเรียน 01 - 14 (กระดานดำอยู่ล่างสุดเป็นค่าเริ่มต้น)
    rooms_map = {}
    for i in range(1, 15):
        rcode = f'{i:02d}'
        room_obj, _ = Classroom.objects.get_or_create(
            code=rcode,
            defaults={
                'name': f'ม.4/{i}',
                'grade_level': '4',
                'seat_rows': 6,
                'seat_cols': 7,
                'board_position': Classroom.BOARD_BOTTOM,
            }
        )
        rooms_map[rcode] = room_obj

    # 3.1 สร้างแผนผังห้องเรียนกลางเริ่มต้น (ห้อง 134, 135, 136) และผูกห้องเรียนที่ยังไม่เลือกให้ใช้ห้อง 134
    ensure_default_lab_rooms()

    # 4. นำเข้ารายชื่อนักเรียนเริ่มต้นจากไฟล์ students_data.csv (หรือ student_data.csv)
    if User.objects.filter(role=User.ROLE_STUDENT, academic_year=cur_yr).exclude(student_id='99999').count() == 0:
        csv_candidates = [
            Path(settings.BASE_DIR) / 'students_data.csv',
            Path(settings.BASE_DIR) / 'student_data.csv',
        ]
        csv_file = next((p for p in csv_candidates if p.exists()), None)
        if csv_file:
            from .excel_import import import_students_file
            with open(csv_file, 'rb') as fp:
                import_students_file(fp, academic_year=cur_yr)

    # 4.1 เพิ่มนักเรียนกรณีพิเศษ 99999 เฉพาะเมื่อสร้างครั้งแรก (ไม่เขียนทับรหัสผ่าน/สถานะที่ผู้ใช้เปลี่ยนแล้ว)
    if os.environ.get('COMSC4_DISABLE_DEMO_STUDENT', '').strip().lower() not in ('1', 'true', 'yes'):
        room01 = rooms_map.get('01') or Classroom.objects.filter(code='01').first()
        max_no_01 = (
            User.objects.filter(role=User.ROLE_STUDENT, academic_year=cur_yr, room_code='01')
            .exclude(student_id='99999')
            .aggregate(m=Max('class_number'))['m']
            or 0
        )
        last_no_01 = max_no_01 + 1
        special_st = (
            User.objects.filter(role=User.ROLE_STUDENT, academic_year=cur_yr, student_id='99999').first()
            or User.objects.filter(username='99999').first()
        )
        if not special_st:
            sp_uname = '99999' if not User.objects.filter(username='99999').exists() else f'99999_{cur_yr}'
            special_st = User(
                username=sp_uname,
                student_id='99999',
                academic_year=cur_yr,
                email='s99999@debsirin.ac.th',
                title_prefix='นาย',
                first_name='สมชาย',
                last_name='ใจดี',
                classroom=room01,
                room_code='01',
                class_number=last_no_01,
                group_name='กลุ่ม A',
                role=User.ROLE_STUDENT,
                allow_password_login=True,
                is_active=True,
            )
            special_st.set_password('1234')
            special_st.save()
        else:
            upd_fields = []
            if not special_st.classroom_id and room01:
                special_st.classroom = room01
                upd_fields.append('classroom')
            if not (special_st.room_code or '').strip():
                special_st.room_code = '01'
                upd_fields.append('room_code')
            if not (special_st.academic_year or '').strip():
                special_st.academic_year = cur_yr
                upd_fields.append('academic_year')
            if upd_fields:
                special_st.save(update_fields=upd_fields)

    # 4.2 ห้องเรียนทุกห้องที่ผูกกับแผนผังห้อง (เช่น ห้อง 134) จะใช้นั่งตามเลขเครื่องเป็นค่าเริ่มต้นโดยอัตโนมัติ
    ensure_default_lab_rooms()

    teacher_user = User.objects.filter(role__in=[User.ROLE_TEACHER, User.ROLE_ADMIN]).first()

    # 5. สร้างกิจกรรมเริ่มต้นในแต่ละส่วนงาน
    if not SortingActivity.objects.filter(academic_year=cur_yr).exists():
        SortingActivity.objects.create(
            title='DSBasicSorting — กิจกรรมเรียงลำดับข้อมูล (Bubble ฟองสบู่ / Selection แบบเลือก / Insertion แบบแทรก)',
            academic_year=cur_yr,
            dataset='12, 5, 9, 1, 15, 8, 3',
            unit_count=7,
            mode=SortingActivity.MODE_BUBBLE_ASC,
            time_limit=180,
            is_active=True,
            is_exam_mode=True,
            top_x_reward=5,
            created_by=teacher_user,
        )

    if not BingoRoom.objects.filter(academic_year=cur_yr).exists():
        BingoRoom.objects.create(
            title='Bingo พร้อมกันทั้งระดับ ม.4 (เล่นต่อเนื่องหาผู้ชนะทุกห้อง)',
            academic_year=cur_yr,
            classroom=None,
            is_grade_wide=True,
            continuous_play=True,
            size=5,
            number_range='1-36',
            win_patterns='all',
            special_corner_center_rule='student_fill_protected',
            draw_condition='normal',
            allow_student_pick=True,
            status=BingoRoom.STATUS_OPEN,
            created_by=teacher_user,
        )

    if not LottoSession.objects.filter(academic_year=cur_yr).exists():
        LottoSession.objects.create(
            title='ID LOTTO',
            academic_year=cur_yr,
            classroom=rooms_map.get('01'),
            winner_count=5,
            only_never_picked_in_session=True,
            bonus_points=1.0,
            is_open=True,
            created_by=teacher_user,
        )

    ensure_default_score_rank_tiers()

    if not LessonContent.objects.filter(academic_year=cur_yr).exists():
        lesson = LessonContent.objects.create(
            academic_year=cur_yr,
            unit_number=1,
            title='อัลกอริทึมการจัดเรียงข้อมูล (Bubble, Selection, Insertion Sort)',
            summary='เรียนรู้หลักการและขั้นตอนการจัดเรียงข้อมูลพื้นฐานทั้ง 3 รูปแบบ (นับลำดับเริ่มที่ 1) พร้อมตารางเปรียบเทียบแบบเข้าใจง่าย',
            content_html=DEFAULT_UNIT1_SORTING_OVERVIEW_HTML,
            created_by=teacher_user,
        )
        quiz = AIQuiz.objects.create(
            lesson=lesson,
            academic_year=cur_yr,
            title='แบบทดสอบ AI: อัลกอริทึมการเรียงลำดับและแนวคิดเชิงคำนวณ',
            topic_prompt='Sorting Algorithms (Bubble, Selection, Insertion Sort) & Computational Thinking',
            ai_engine_used='Smart CS AI Generator',
            time_limit_minutes=15,
            points_per_question=1.0,
            sync_to_total_score=True,
            is_active=True,
            created_by=teacher_user,
        )
        q_list, _ = generate_ai_quiz_questions(quiz.topic_prompt, count=5)
        for idx, qd in enumerate(q_list, start=1):
            AIQuizQuestion.objects.create(
                quiz=quiz,
                order_no=idx,
                question_text=qd['q'],
                choice_a=qd['a'],
                choice_b=qd['b'],
                choice_c=qd['c'],
                choice_d=qd['d'],
                correct_choice=qd['ans'],
                explanation=qd['exp'],
            )

    ensure_default_algorithm_lessons(academic_year=cur_yr, created_by=teacher_user)

    seed_sample_activities_room01(teacher_user)

    if not AttendanceSession.objects.filter(academic_year=cur_yr).exists() and rooms_map.get('01'):
        AttendanceSession.objects.create(
            classroom=rooms_map['01'],
            academic_year=cur_yr,
            title='คาบเรียนวิทยาการคำนวณ สัปดาห์ที่ 1',
            check_in_code='DS2569',
            attendance_points=1.0,
            is_open=True,
            created_by=teacher_user,
        )


def _get_thai_font(size=30):
    """โหลดฟอนต์ THSarabunNew สำหรับวาดข้อความไทย/อังกฤษลงภาพ PNG"""
    font_candidates = [
        Path(settings.BASE_DIR) / 'static' / 'fonts' / 'THSarabunNew Bold.ttf',
        Path(settings.BASE_DIR) / 'static' / 'fonts' / 'THSarabunNew.ttf',
    ]
    for fp in font_candidates:
        if fp.exists():
            try:
                return ImageFont.truetype(str(fp), size=size)
            except Exception:
                pass
    return ImageFont.load_default()


def _draw_fruit_art(draw, key):
    """วาดภาพประกอบผลไม้แบบการ์ตูนสีสันสดใสบนแคนวาส 300x300"""
    outline = (30, 41, 59)
    leaf_green = (22, 163, 74)
    stem_brown = (120, 53, 15)
    if key == 'apple':
        draw.ellipse([72, 68, 178, 198], fill=(220, 38, 38), outline=outline, width=3)
        draw.ellipse([122, 68, 228, 198], fill=(220, 38, 38), outline=outline, width=3)
        draw.ellipse([90, 74, 210, 195], fill=(239, 68, 68))
        draw.arc([95, 85, 130, 130], start=180, end=270, fill=(254, 202, 202), width=5)
        draw.rectangle([146, 36, 155, 76], fill=stem_brown)
        draw.polygon([(153, 52), (195, 32), (188, 65)], fill=leaf_green, outline=outline)
    elif key == 'banana':
        draw.pieslice([65, 55, 235, 205], start=15, end=155, fill=(250, 204, 21), outline=outline, width=3)
        draw.pieslice([82, 42, 232, 178], start=15, end=155, fill=(254, 249, 195))
        draw.pieslice([55, 78, 220, 212], start=20, end=160, fill=(234, 179, 8), outline=outline, width=3)
        draw.pieslice([72, 64, 218, 185], start=20, end=160, fill=(254, 249, 195))
        draw.rectangle([198, 70, 216, 90], fill=stem_brown, outline=outline)
    elif key == 'orange':
        draw.ellipse([75, 58, 225, 204], fill=(249, 115, 22), outline=outline, width=3)
        draw.ellipse([90, 72, 128, 108], fill=(253, 186, 116))
        for dx, dy in [(170, 95), (188, 120), (165, 145), (130, 168), (110, 140), (148, 115)]:
            draw.ellipse([dx, dy, dx + 5, dy + 5], fill=(194, 65, 12))
        draw.rectangle([146, 36, 154, 62], fill=stem_brown)
        draw.polygon([(152, 46), (192, 30), (182, 60)], fill=leaf_green, outline=outline)
    elif key == 'watermelon':
        draw.ellipse([65, 54, 235, 204], fill=(21, 128, 61), outline=outline, width=3)
        for offset in (95, 128, 162, 194):
            draw.arc([offset - 18, 56, offset + 22, 202], start=250, end=110, fill=(134, 239, 172), width=6)
        draw.pieslice([95, 126, 225, 218], start=0, end=180, fill=(239, 68, 68), outline=(22, 163, 74), width=5)
        for sx, sy in [(135, 178), (158, 190), (182, 178), (148, 198), (170, 196)]:
            draw.ellipse([sx, sy, sx + 5, sy + 7], fill=(15, 23, 42))
    elif key == 'grape':
        draw.rectangle([145, 34, 155, 68], fill=stem_brown)
        draw.polygon([(154, 48), (192, 34), (182, 62)], fill=leaf_green, outline=outline)
        berry_centers = [
            (118, 82), (150, 82), (182, 82),
            (104, 112), (134, 112), (166, 112), (196, 112),
            (120, 142), (150, 142), (180, 142),
            (136, 172), (164, 172), (150, 194),
        ]
        for cx, cy in berry_centers:
            draw.ellipse([cx - 19, cy - 19, cx + 19, cy + 19], fill=(126, 34, 206), outline=outline, width=2)
            draw.ellipse([cx - 9, cy - 11, cx - 2, cy - 4], fill=(216, 180, 254))
    elif key == 'mango':
        draw.polygon(
            [(138, 56), (196, 70), (212, 130), (168, 198), (105, 192), (88, 128), (106, 74)],
            fill=(245, 158, 11),
            outline=outline,
        )
        draw.ellipse([96, 62, 206, 200], fill=(251, 191, 36), outline=outline, width=3)
        draw.ellipse([112, 82, 145, 125], fill=(254, 243, 199))
        draw.rectangle([146, 36, 154, 65], fill=stem_brown)
        draw.polygon([(152, 48), (192, 34), (182, 60)], fill=leaf_green, outline=outline)
    elif key == 'strawberry':
        draw.polygon([(82, 80), (218, 80), (150, 206)], fill=(225, 29, 72), outline=outline)
        draw.ellipse([82, 62, 218, 148], fill=(225, 29, 72), outline=outline, width=3)
        draw.polygon([(105, 76), (130, 52), (150, 74), (170, 52), (195, 76), (150, 88)], fill=leaf_green, outline=outline)
        for sx, sy in [(115, 108), (145, 105), (178, 108), (130, 135), (162, 135), (148, 164), (148, 186)]:
            draw.ellipse([sx, sy, sx + 5, sy + 8], fill=(254, 240, 138))
    elif key == 'pineapple':
        draw.polygon([(125, 72), (102, 28), (138, 56), (150, 18), (162, 56), (198, 28), (175, 72)], fill=leaf_green, outline=outline)
        draw.ellipse([92, 68, 208, 204], fill=(234, 179, 8), outline=outline, width=3)
        for off in range(-45, 55, 26):
            draw.line([(105, 135 + off), (195, 95 + off)], fill=(161, 98, 7), width=2)
            draw.line([(105, 95 + off), (195, 135 + off)], fill=(161, 98, 7), width=2)


def _ensure_sample_fruit_images(force_regenerate=False):
    """สร้างภาพผลไม้ตัวอย่าง PNG 300x300 ด้วย Pillow + ฟอนต์ THSarabunNew สำหรับกิจกรรมที่ 2 (ห้อง 4/1)"""
    fruits = [
        ('apple.png', 'Apple', 'แอปเปิ้ล', (220, 38, 38), (254, 226, 226)),
        ('banana.png', 'Banana', 'กล้วยหอม', (202, 138, 4), (254, 249, 195)),
        ('orange.png', 'Orange', 'ส้ม', (234, 88, 12), (255, 237, 213)),
        ('watermelon.png', 'Watermelon', 'แตงโม', (22, 163, 74), (220, 252, 231)),
        ('grape.png', 'Grape', 'องุ่น', (126, 34, 206), (243, 232, 255)),
        ('mango.png', 'Mango', 'มะม่วงสุก', (217, 119, 6), (254, 243, 199)),
        ('strawberry.png', 'Strawberry', 'สตรอว์เบอร์รี', (225, 29, 72), (255, 228, 230)),
        ('pineapple.png', 'Pineapple', 'สับปะรด', (161, 98, 7), (254, 240, 138)),
    ]
    fruit_dir = Path(settings.MEDIA_ROOT) / 'activities' / 'fruits'
    fruit_dir.mkdir(parents=True, exist_ok=True)
    title_font = _get_thai_font(34)
    sub_font = _get_thai_font(22)
    for fname, en_name, th_name, fg, bg in fruits:
        fpath = fruit_dir / fname
        if force_regenerate or not fpath.exists():
            img = Image.new('RGB', (300, 300), bg)
            draw = ImageDraw.Draw(img)
            draw.rounded_rectangle([12, 12, 288, 288], radius=24, fill=bg, outline=fg, width=3)
            draw.ellipse([54, 24, 246, 212], fill=(255, 255, 255))
            _draw_fruit_art(draw, fname.replace('.png', ''))
            draw.rounded_rectangle([24, 216, 276, 278], radius=14, fill=(255, 255, 255), outline=fg, width=2)
            label_text = f"{th_name} ({en_name})"
            try:
                bbox = draw.textbbox((0, 0), label_text, font=title_font)
                tw = bbox[2] - bbox[0]
                tx = max(32, (300 - tw) // 2)
            except Exception:
                tx = 56
            draw.text((tx, 222), label_text, fill=(15, 23, 42), font=title_font)
            draw.text((88, 252), "ตัวอย่างผลงาน ม.4/1", fill=fg, font=sub_font)
            img.save(fpath, format='PNG')
    return fruits


def seed_sample_activities_room01(teacher_user=None, force_refresh_samples=False):
    """
    สร้างช่วงคะแนนเริ่มต้น (ช่วงที่ 1 มีหลายกิจกรรม + ช่วงที่ 2 สำรอง)
    และกิจกรรมตัวอย่างสำหรับห้อง 4/1:
    - กิจกรรมที่ 1: ถามตอบ 1 + 1 = เท่าไร? (ตอบมาแล้ว 28/30 คน)
    - กิจกรรมที่ 2: แนบรูปภาพส่ง (แนบรูปผลไม้) (ส่งครบ 30/30 คน)
    """
    cur_yr = get_current_academic_year()
    if not ScorePeriod.objects.filter(academic_year=cur_yr).exists():
        p1 = ScorePeriod.objects.create(
            name='ช่วงคะแนนที่ 1 (ก่อนกลางภาค)',
            academic_year=cur_yr,
            order_no=1,
            max_score=20.0,
            is_finalized=False,
            note='รวมกิจกรรมที่ 1, กิจกรรมที่ 2 และคะแนนบวก/ลบในคาบ',
        )
        ScorePeriod.objects.create(
            name='ช่วงคะแนนที่ 2 (หลังกลางภาค)',
            academic_year=cur_yr,
            order_no=2,
            max_score=20.0,
            is_finalized=False,
            note='เปิดรับคะแนนช่วงถัดไปหลังจากสรุปช่วงที่ 1',
        )
    else:
        p1 = ScorePeriod.objects.filter(academic_year=cur_yr).order_by('order_no', 'id').first()

    LearningActivity.objects.filter(academic_year=cur_yr, score_period__isnull=True).update(score_period=p1)

    fruits = _ensure_sample_fruit_images(force_regenerate=force_refresh_samples)
    students_r01 = list(
        User.objects.filter(role=User.ROLE_STUDENT, academic_year=cur_yr, room_code='01').order_by('class_number', 'student_id')
    )

    act1_desc = (
        'โจทย์คำถามสั้นๆ ในชั้นเรียน: 1 + 1 เท่ากับเท่าไร? '
        'ให้นักเรียนพิมพ์คำตอบของตนเองพร้อมอธิบายเหตุผลสั้นๆ (ตัวอย่างห้อง ม.4/1 ตอบแล้ว 28 คน)'
    )
    act1 = LearningActivity.objects.filter(academic_year=cur_yr, title__startswith='กิจกรรมที่ 1:').first()
    if not act1:
        act1 = LearningActivity.objects.create(
            title='กิจกรรมที่ 1: ถามตอบ 1 + 1 = เท่าไร?',
            description=act1_desc,
            activity_type=LearningActivity.TYPE_QA,
            academic_year=cur_yr,
            score_period=p1,
            max_score=5.0,
            is_active=True,
            created_by=teacher_user,
        )
    elif force_refresh_samples:
        act1.description = act1_desc
        act1.activity_type = LearningActivity.TYPE_QA
        act1.score_period = act1.score_period or p1
        act1.is_active = True
        act1.save()

    act2_desc = (
        'ให้นักเรียนอัปโหลดรูปภาพผลไม้ที่ชื่นชอบคนละ 1 ภาพ (เช่น แอปเปิ้ล กล้วยหอม ส้ม แตงโม '
        'องุ่น มะม่วง สตรอว์เบอร์รี สับปะรด) พร้อมระบุชื่อผลไม้และเหตุผลสั้นๆ'
    )
    act2 = LearningActivity.objects.filter(academic_year=cur_yr, title__startswith='กิจกรรมที่ 2:').first()
    if not act2:
        act2 = LearningActivity.objects.create(
            title='กิจกรรมที่ 2: แนบรูปภาพส่ง (แนบรูปผลไม้)',
            description=act2_desc,
            activity_type=LearningActivity.TYPE_IMAGE,
            academic_year=cur_yr,
            score_period=p1,
            max_score=10.0,
            is_active=True,
            created_by=teacher_user,
        )
    elif force_refresh_samples:
        act2.description = act2_desc
        act2.activity_type = LearningActivity.TYPE_IMAGE
        act2.score_period = act2.score_period or p1
        act2.is_active = True
        act2.save()

    if students_r01 and (
        force_refresh_samples or ActivitySubmission.objects.filter(activity=act1, student__room_code='01').count() == 0
    ):
        # ส่งมาแล้ว 28 คน (เลขที่ 1..27 และ 30 (99999) เหลือ 2 คนยังไม่ส่ง)
        non_99999 = [s for s in students_r01 if s.student_id != '99999']
        st99 = next((s for s in students_r01 if s.student_id == '99999'), None)
        submitters_1 = non_99999[:27] + ([st99] if st99 else [])
        target_cnt_1 = max(1, min(28, len(students_r01) - 2 if len(students_r01) > 2 else len(students_r01)))
        submitters_1 = submitters_1[:target_cnt_1]
        answers = [
            '1 + 1 = 2',
            'เท่ากับ 2 ครับ',
            'คำตอบคือ 2',
            '2 ครับ',
        ]
        if force_refresh_samples:
            keep_ids = [s.id for s in submitters_1]
            ActivitySubmission.objects.filter(activity=act1, student__room_code='01').exclude(student_id__in=keep_ids).delete()
        for idx, st in enumerate(submitters_1):
            defaults = {
                'work_title': 'คำตอบ: 1 + 1 = 2',
                'work_text': answers[idx % len(answers)],
            }
            if force_refresh_samples:
                ActivitySubmission.objects.update_or_create(activity=act1, student=st, defaults=defaults)
            else:
                ActivitySubmission.objects.get_or_create(activity=act1, student=st, defaults=defaults)

    if students_r01 and (
        force_refresh_samples or ActivitySubmission.objects.filter(activity=act2, student__room_code='01').count() == 0
    ):
        for idx, st in enumerate(students_r01):
            fname, en_name, th_name, _fg, _bg = fruits[idx % len(fruits)]
            defaults = {
                'work_title': f'ภาพผลไม้: {th_name} ({en_name})',
                'work_text': f'ผลไม้ที่ชื่นชอบคือ {th_name} ({en_name}) — ส่งโดย {st.first_name} เลขที่ {st.class_number}',
                'work_file': f'activities/fruits/{fname}',
            }
            if force_refresh_samples:
                ActivitySubmission.objects.update_or_create(activity=act2, student=st, defaults=defaults)
            else:
                ActivitySubmission.objects.get_or_create(activity=act2, student=st, defaults=defaults)

    if act1 and not act1.answer_key_items.exists():
        ActivityAnswerKeyItem.objects.create(
            activity=act1,
            order_no=1,
            title='ข้อที่ 1: เฉลย 1 + 1',
            content_html='<p><strong>คำตอบที่ถูกต้องคือ 2</strong> (1 + 1 = 2)</p>',
            is_revealed=False,
        )

    if act1:
        ensure_activity_default_grading_tiers(act1)
    if act2:
        ensure_activity_default_grading_tiers(act2)

    # กิจกรรมที่ 3: กิจกรรมกลุ่มห้อง ม.4/1 แบ่งเป็น 10 กลุ่ม มีสมาชิกเลือกแล้ว 20 คน (ยกเว้น 99999)
    act3_desc = (
        'กิจกรรมกลุ่มประจำห้องเรียน ม.4/1 แบ่งเป็น 10 กลุ่ม '
        'ให้นักเรียนลากกล่องชื่อของตนเองไปวางในกลุ่มที่ต้องการ (สมาชิกเรียงลำดับตามเลขที่)'
    )
    act3 = LearningActivity.objects.filter(academic_year=cur_yr, title__startswith='กิจกรรมที่ 3:').first()
    if not act3:
        act3 = LearningActivity.objects.create(
            title='กิจกรรมที่ 3: กิจกรรมกลุ่ม (แบ่ง 10 กลุ่ม)',
            description=act3_desc,
            activity_type=LearningActivity.TYPE_GENERAL,
            academic_year=cur_yr,
            score_period=p1,
            max_score=10.0,
            is_active=True,
            is_group_activity=True,
            group_count=10,
            max_group_size=3,
            group_selection_open=True,
            target_rooms_json=json.dumps(['01']),
            created_by=teacher_user,
        )
    elif force_refresh_samples:
        act3.description = act3_desc
        act3.activity_type = LearningActivity.TYPE_GENERAL
        act3.score_period = act3.score_period or p1
        act3.max_score = 10.0
        act3.is_active = True
        act3.is_group_activity = True
        act3.group_count = 10
        act3.max_group_size = 3
        act3.group_selection_open = True
        act3.target_rooms_json = json.dumps(['01'])
        act3.save()

    ensure_activity_default_grading_tiers(act3)
    groups_r01 = ensure_activity_room_groups(act3, '01')

    if students_r01 and groups_r01 and (
        force_refresh_samples or ActivityGroupMember.objects.filter(activity=act3, group__room_code='01').count() == 0
    ):
        if force_refresh_samples:
            ActivityGroupMember.objects.filter(activity=act3, group__room_code='01').delete()
        non_99999_r01 = [s for s in students_r01 if (s.student_id or s.username) != '99999'][:20]
        # แบ่ง 20 คนลง 10 กลุ่ม -> กลุ่ม 1-2 เต็ม 3 คน, กลุ่ม 3-8 กลุ่มละ 2 คน, กลุ่ม 9-10 กลุ่มละ 1 คน
        quotas = [3, 3, 2, 2, 2, 2, 2, 2, 1, 1]
        cursor = 0
        for grp, q_cnt in zip(groups_r01[:10], quotas):
            for _ in range(q_cnt):
                if cursor >= len(non_99999_r01):
                    break
                ActivityGroupMember.objects.update_or_create(
                    activity=act3,
                    student=non_99999_r01[cursor],
                    defaults={'group': grp},
                )
                cursor += 1
        # กันเหนียว: 99999 ต้องยังไม่ถูกจัดเข้ากลุ่มใดในตัวอย่าง
        ActivityGroupMember.objects.filter(activity=act3, student__student_id='99999').delete()

    return {'act1': act1, 'act2': act2, 'act3': act3, 'total_r01': len(students_r01)}


def copy_classroom_layout(src_room, target_room, copy_numbers_mode='auto_vertical', per_col=None):
    """คัดลอกโครงสร้างแผนผัง (ขนาด แนวทางเดิน เลขเครื่อง กระดานดำ และการจัดเลขที่) จากห้องต้นทางไปยังห้องปลายทาง"""
    if not src_room or not target_room or src_room.pk == target_room.pk:
        return target_room
    src_ld = src_room.get_layout_dict()
    layout_dict = target_room.get_layout_dict()
    target_room.lab_room = src_room.lab_room
    target_room.seat_rows = src_room.get_effective_rows()
    target_room.seat_cols = src_room.get_effective_cols()
    target_room.board_position = src_room.get_effective_board_position()
    layout_dict['row_order'] = src_room.get_row_order()
    layout_dict['disabled_seats'] = sorted([str(x) for x in src_room.get_disabled_seats_set()])
    layout_dict['custom_labels'] = dict(src_room.get_custom_labels_dict())
    copied_dir = src_ld.get('auto_direction')
    if copied_dir not in VALID_AUTO_SEAT_DIRECTIONS:
        copied_dir = 'col_front_to_back'
    layout_dict['auto_direction'] = copied_dir

    if copy_numbers_mode == 'keep':
        new_nums = dict(src_room.get_seat_numbers_dict())
    elif copy_numbers_mode == 'clear':
        new_nums = {}
    else:
        disabled_set = set(layout_dict['disabled_seats'])
        st_nos = list(
            User.objects.filter(role=User.ROLE_STUDENT, room_code=target_room.code, class_number__gt=0)
            .order_by('class_number')
            .values_list('class_number', flat=True)
        )
        if not st_nos:
            enabled_count = max(0, (target_room.seat_rows * target_room.seat_cols) - len(disabled_set))
            st_nos = list(range(1, enabled_count + 1))
        new_nums = build_auto_seat_numbers(
            target_room.seat_rows,
            target_room.seat_cols,
            st_nos,
            disabled_seats=disabled_set,
            direction=copied_dir,
            per_col=per_col or None,
        )

    if target_room.lab_room_id:
        overrides = layout_dict.get('seat_overrides_by_lab')
        if not isinstance(overrides, dict):
            overrides = {}
        overrides[str(target_room.lab_room_id)] = new_nums
        layout_dict['seat_overrides_by_lab'] = overrides
    layout_dict['seat_numbers'] = new_nums
    target_room.layout_config = json.dumps(layout_dict)
    target_room.save()
    return target_room


# =============================================================================
# 7. ระบบสรุปคะแนน Lotto และให้คะแนนใบงานแบบลดหลั่นตามครั้งที่ให้คะแนน
# =============================================================================
@transaction.atomic
def finalize_lotto_session_scores(session, teacher_user=None):
    """สรุปคะแนน Debsirin Lotto: มอบคะแนนเฉพาะนักเรียนที่สุ่มได้และยังไม่ถูกลบออก"""
    pending = list(
        session.results.filter(removed=False, is_awarded=False)
        .select_related('student')
        .order_by('order_index', 'id')
    )
    if not pending:
        return [], 0.0

    active_period = get_active_score_period(session.academic_year, semester=session.semester)
    if active_period.is_finalized:
        raise ValueError(f'ช่วงคะแนน "{active_period.name}" สรุปคะแนนและล็อกไว้แล้ว กรุณาสร้างช่วงคะแนนถัดไปก่อนสรุปผลสุ่ม')

    now = timezone.now()
    points_each = 0.0
    for res in pending:
        reason_tag = f' [LOTTO_SESSION:{session.id}]'
        reason_base = f'สรุปผลสุ่ม ID LOTTO รอบ "{session.title}" (ลำดับที่ {res.order_index})'
        lotto_reason = f'{reason_base[:255 - len(reason_tag)]}{reason_tag}'
        log = award_points_by_rule(
            student=res.student,
            rule_code='lotto_picked',
            default_name='ถูกสุ่มจาก Lotto',
            default_points=session.bonus_points,
            source_module='lotto',
            custom_reason=lotto_reason,
            awarded_by=teacher_user,
            score_period=active_period,
        )
        points_each = float(log.points)
        res.points_awarded = points_each
        res.is_awarded = True
        res.awarded_at = now
        res.save(update_fields=['points_awarded', 'is_awarded', 'awarded_at'])

    session.is_finalized = True
    session.finalized_at = now
    session.save(update_fields=['is_finalized', 'finalized_at'])
    return pending, points_each


def _find_lotto_session_score_logs(session):
    """ค้นหา ScoreLog ทั้งหมดที่เกิดจากการสรุปผลสุ่มของ LottoSession นี้"""
    sess_id = session.id
    sess_title = session.title or ''
    base_qs = ScoreLog.objects.filter(
        source_module='lotto',
        academic_year=session.academic_year,
    ).filter(Q(semester=session.semester) | Q(semester=''))

    tagged_q = Q(reason__contains=f'[LOTTO_SESSION:{sess_id}]')
    has_dup_title = LottoSession.objects.filter(
        academic_year=session.academic_year,
        semester=session.semester,
        title=sess_title,
    ).exclude(pk=sess_id).exists()

    awarded_results = list(session.results.filter(is_awarded=True))
    legacy_q = Q(pk__in=[])
    if sess_title:
        untagged_base = ~Q(reason__contains='[LOTTO_SESSION:') & Q(
            reason__startswith=f'สรุปผลสุ่ม ID LOTTO รอบ "{sess_title}"'
        )
        if not has_dup_title:
            legacy_q = untagged_base
        elif awarded_results:
            res_cond = Q()
            for r in awarded_results:
                if r.awarded_at:
                    res_cond |= Q(
                        student_id=r.student_id,
                        created_at__gte=r.awarded_at - timedelta(minutes=10),
                        created_at__lte=r.awarded_at + timedelta(minutes=10),
                    )
                else:
                    res_cond |= Q(student_id=r.student_id)
            legacy_q = untagged_base & res_cond

    return list(base_qs.filter(tagged_q | legacy_q).select_related('score_period')), awarded_results


@transaction.atomic
def unfinalize_lotto_session_and_recalculate(session):
    """ยกเลิกการสรุปคะแนนรอบ Lotto พร้อมลบ ScoreLog และคำนวณคะแนนนักเรียนใหม่"""
    if session is None:
        return 0, 0
    matched_logs, awarded_results = _find_lotto_session_score_logs(session)
    for log in matched_logs:
        if log.score_period_id and log.score_period.is_finalized:
            raise ValueError(
                f'ไม่สามารถยกเลิกการสรุป "{session.title}" ได้ เนื่องจากคะแนนบางส่วนอยู่ในช่วงคะแนนที่สรุปล็อกไว้แล้ว'
            )

    affected_sids = {log.student_id for log in matched_logs}
    affected_sids.update(r.student_id for r in awarded_results)

    deleted_logs_count = len(matched_logs)
    if matched_logs:
        ScoreLog.objects.filter(pk__in=[l.id for l in matched_logs]).delete()

    session.results.filter(is_awarded=True).update(is_awarded=False, awarded_at=None)
    session.is_finalized = False
    session.finalized_at = None
    session.save(update_fields=['is_finalized', 'finalized_at'])

    recalculated_count = 0
    if affected_sids:
        for st in User.objects.filter(pk__in=affected_sids):
            st.recalculate_total_score()
            recalculated_count += 1
    return deleted_logs_count, recalculated_count


@transaction.atomic
def delete_lotto_session_and_recalculate(session):
    """ลบรอบสุ่ม Lotto พร้อมหัก/ลบ ScoreLog ที่มาจากรอบนี้และคำนวณคะแนนนักเรียนใหม่"""
    if session is None:
        return 0, 0
    matched_logs, awarded_results = _find_lotto_session_score_logs(session)
    for log in matched_logs:
        if log.score_period_id and log.score_period.is_finalized:
            raise ValueError(
                f'ไม่สามารถลบรอบสุ่ม "{session.title}" ได้ เนื่องจากคะแนนบางส่วนอยู่ในช่วงคะแนนที่สรุปล็อกไว้แล้ว'
            )

    affected_sids = {log.student_id for log in matched_logs}
    affected_sids.update(r.student_id for r in awarded_results)

    deleted_logs_count = len(matched_logs)
    if matched_logs:
        ScoreLog.objects.filter(pk__in=[l.id for l in matched_logs]).delete()

    session.delete()

    recalculated_count = 0
    if affected_sids:
        for st in User.objects.filter(pk__in=affected_sids):
            st.recalculate_total_score()
            recalculated_count += 1
    return deleted_logs_count, recalculated_count


def _normalize_bulk_room_code(room_code='all'):
    rc = (str(room_code) if room_code is not None else 'all').strip()
    if not rc or rc.lower() == 'all':
        return 'all'
    if rc.isdigit():
        return rc.zfill(2)
    return rc


def get_default_activity_max_score():
    """คืนคะแนนกิจกรรมล่าสุดที่จดจำไว้ (ค่าเริ่มต้น 5 คะแนน)"""
    setting = SystemSetting.get()
    return max(1.0, round(float(setting.last_activity_max_score or 5.0), 2))


def remember_activity_max_score(score_val):
    """บันทึกคะแนนกิจกรรมล่าสุดเพื่อเป็นค่าเริ่มต้นในกิจกรรมใหม่ถัดไป"""
    val = max(1.0, round(float(score_val or 5.0), 2))
    SystemSetting.objects.filter(pk=1).update(last_activity_max_score=val)
    SystemSetting.invalidate_cache()
    setting = SystemSetting.get()
    if setting.last_activity_max_score != val:
        setting.last_activity_max_score = val
        setting.save(update_fields=['last_activity_max_score'])
    return val


def build_default_grading_tiers(max_score=5.0):
    """สร้างเกณฑ์คะแนนอัตโนมัติ 3 ครั้ง (ครั้งที่ 1 เต็ม, ครั้งที่ 2 -1, ครั้งที่ 3 เป็นต้นไป -2 ต่ำสุด 1)"""
    full = max(1.0, round(float(max_score or 5.0), 2))
    return [
        {'round_no': 1, 'score': full, 'label': 'ตรวจครั้งที่ 1 (คะแนนเต็ม)'},
        {'round_no': 2, 'score': max(1.0, round(full - 1.0, 2)), 'label': 'ตรวจครั้งที่ 2'},
        {'round_no': 3, 'score': max(1.0, round(full - 2.0, 2)), 'label': 'ตรวจครั้งที่ 3 เป็นต้นไป'},
    ]


def ensure_activity_default_grading_tiers(activity):
    """สร้าง ActivityGradingTier เริ่มต้น 3 รอบให้กิจกรรมโดยอัตโนมัติหากยังไม่มี"""
    if not activity or activity.grading_tiers.exists():
        return []
    objs = [
        ActivityGradingTier(
            activity=activity,
            round_no=item['round_no'],
            score=item['score'],
            label=item['label'],
        )
        for item in build_default_grading_tiers(activity.max_score)
    ]
    return ActivityGradingTier.objects.bulk_create(objs)


def get_next_activity_bulk_grade_info(activity, room_code='all'):
    """คำนวณครั้งที่ให้คะแนนและคะแนนที่จะได้รับในครั้งถัดไป (ตรวจรอบที่ x เป็นต้นไปใช้คะแนนรอบสุดท้ายที่ตั้งไว้)"""
    rc = _normalize_bulk_room_code(room_code)
    if not activity:
        return {
            'room_code': rc,
            'batch_no': 1,
            'next_score': 1.0,
            'full_score': 1.0,
            'prior_batches': [],
            'tiers': [],
            'has_custom_tiers': False,
            'graded_rounds_count': 0,
            'last_tier_round': None,
        }
    prior_qs = ActivityBulkGradeBatch.objects.filter(activity=activity, room_code=rc).order_by('-batch_no', '-id')
    prior_batches = list(prior_qs[:10])
    prior_count = prior_qs.count()
    batch_no = prior_count + 1
    full_score = max(1.0, float(activity.max_score or 10.0))
    tiers = list(ActivityGradingTier.objects.filter(activity=activity).order_by('round_no', 'id'))
    if tiers:
        chosen = next((t for t in tiers if t.round_no == batch_no), None)
        if not chosen:
            if batch_no >= tiers[-1].round_no:
                chosen = tiers[-1]
            else:
                earlier = [t for t in tiers if t.round_no < batch_no]
                chosen = earlier[-1] if earlier else tiers[0]
        next_score = round(float(chosen.score), 2)
    else:
        next_score = max(1.0, round(full_score - float(prior_count), 2))
    return {
        'room_code': rc,
        'batch_no': batch_no,
        'next_score': next_score,
        'full_score': full_score,
        'prior_batches': prior_batches,
        'tiers': tiers,
        'has_custom_tiers': bool(tiers),
        'graded_rounds_count': prior_count,
        'last_tier_round': tiers[-1].round_no if tiers else None,
    }


@transaction.atomic
def bulk_grade_activity_submissions(activity, room_code='all', teacher_user=None):
    """ให้คะแนนนักเรียนทุกคนในห้องที่ส่งงานแล้วและยังไม่ได้คะแนน (บันทึกครั้งที่ตรวจลงผลงานด้วย)"""
    rc = _normalize_bulk_room_code(room_code)
    target_period = activity.score_period or get_active_score_period()
    if target_period.is_finalized:
        raise ValueError(f'ช่วงคะแนน "{target_period.name}" สรุปคะแนนและล็อกไว้แล้ว ไม่สามารถให้คะแนนเพิ่มเติมได้')

    subs_qs = ActivitySubmission.objects.filter(
        activity=activity, score_awarded__isnull=True
    ).select_related('student')
    if rc != 'all':
        subs_qs = subs_qs.filter(student__room_code=rc)

    ungraded_subs = list(subs_qs.order_by('student__room_code', 'student__class_number', 'id'))
    if not ungraded_subs:
        return None, []

    info = get_next_activity_bulk_grade_info(activity, rc)
    batch_no = info['batch_no']
    score_val = info['next_score']
    full_score = info['full_score']

    for sub in ungraded_subs:
        sub.score_awarded = score_val
        sub.graded_round_no = batch_no
        if not sub.feedback:
            sub.feedback = f'ให้คะแนนรวมครั้งที่ {batch_no} ({score_val:g}/{full_score:g} คะแนน)'
        sub.save(update_fields=['score_awarded', 'graded_round_no', 'feedback'])

        ActivityPresentationDraw.objects.filter(
            activity=activity, student=sub.student, is_removed=False, is_graded=False
        ).update(
            is_graded=True,
            score_awarded=score_val,
            feedback=sub.feedback[:300],
        )

        sync_submission_score_log(
            sub,
            score_val,
            reason=f'ให้คะแนนผลงานกิจกรรม "{activity.title}" (ครั้งที่ {batch_no}: {score_val:g} คะแนน)',
            teacher_user=teacher_user,
            target_period=target_period,
        )

    batch = ActivityBulkGradeBatch.objects.create(
        activity=activity,
        room_code=rc,
        batch_no=batch_no,
        score_given=score_val,
        graded_count=len(ungraded_subs),
        score_period=target_period,
        awarded_by=teacher_user,
    )
    return batch, ungraded_subs


# =============================================================================
# 8. โครงสร้างคะแนนรายช่วง (รวมตรงไม่หาร vs เฉลี่ยสัดส่วน)
# =============================================================================
def get_effective_period_max_score(period, raw_activity_sum=None):
    """คำนวณคะแนนเต็มอ้างอิงของช่วงคะแนน (ใช้ max_score ของช่วงเป็นหลัก ทั้งแบบเฉลี่ยสัดส่วนและไม่เฉลี่ยไม่เกินเต็มช่วง)"""
    if not period:
        return 0.0
    target_max = round(float(period.max_score or 0.0), 2)
    if target_max > 0:
        return target_max
    if raw_activity_sum is None:
        raw_activity_sum = float(
            LearningActivity.objects.filter(score_period=period).aggregate(s=Sum('max_score'))['s'] or 0.0
        )
    else:
        raw_activity_sum = float(raw_activity_sum or 0.0)
    return round(raw_activity_sum, 2)


def _find_legacy_activity_score_log(student, activity):
    """ค้นหา ScoreLog ของใบงานเดิมที่ยังไม่ผูก FK (ไม่นับรายการ [CONSIDER:...])"""
    title = (activity.title or '').strip()
    if not title:
        return None
    title_token = f'"{title}"'
    return (
        ScoreLog.objects.filter(
            student=student,
            source_module='activity',
            activity_submission__isnull=True,
        )
        .filter(Q(activity=activity) | Q(activity__isnull=True, reason__contains=title_token) | Q(activity__isnull=True, reason__contains=f'คะแนน {title}'))
        .exclude(reason__contains='[CONSIDER:')
        .order_by('-id')
        .first()
    )


def sync_submission_score_log(submission, score_val, reason='', teacher_user=None, target_period=None):
    """บันทึกหรืออัปเดต ScoreLog ของการส่งใบงานโดยไม่สร้างรายการซ้ำเมื่อแก้คะแนน"""
    act = submission.activity
    resolved_period = target_period or act.score_period or get_active_score_period(act.academic_year or None, semester=act.semester or None)
    if resolved_period and resolved_period.is_finalized:
        raise ValueError(f'ช่วงคะแนน "{resolved_period.name}" สรุปคะแนนและล็อกไว้แล้ว ไม่สามารถให้คะแนนเพิ่มได้')

    log = ScoreLog.objects.filter(student=submission.student, activity_submission=submission).order_by('-id').first()
    if log is None:
        log = _find_legacy_activity_score_log(submission.student, act)

    acad_year = getattr(resolved_period, 'academic_year', '') or act.academic_year or get_current_academic_year()
    sem_val = (getattr(resolved_period, 'semester', '') or getattr(act, 'semester', '') or get_current_semester()).strip() or '2'
    clean_reason = (reason or f'ให้คะแนนผลงาน "{act.title}"')[:255]
    pts = float(score_val or 0.0)
    if log is not None:
        log.score_period = resolved_period
        log.activity = act
        log.activity_submission = submission
        log.academic_year = acad_year
        log.semester = sem_val
        log.points = pts
        log.reason = clean_reason
        log.source_module = 'activity'
        if teacher_user is not None:
            log.awarded_by = teacher_user
        log.save()
        return log

    return ScoreLog.objects.create(
        student=submission.student,
        score_period=resolved_period,
        activity=act,
        activity_submission=submission,
        academic_year=acad_year,
        semester=sem_val,
        points=pts,
        reason=clean_reason,
        source_module='activity',
        awarded_by=teacher_user,
    )


def sync_presentation_draw_score_log(draw_obj, score_val, reason='', teacher_user=None, target_period=None):
    """บันทึกหรืออัปเดต ScoreLog จากการให้คะแนนนำเสนอผลงาน"""
    if draw_obj.submission_id and draw_obj.submission is not None:
        return sync_submission_score_log(
            draw_obj.submission,
            score_val,
            reason=reason,
            teacher_user=teacher_user,
            target_period=target_period,
        )
    act = draw_obj.activity
    resolved_period = target_period or act.score_period or get_active_score_period(act.academic_year or None, semester=act.semester or None)
    if resolved_period and resolved_period.is_finalized:
        raise ValueError(f'ช่วงคะแนน "{resolved_period.name}" สรุปคะแนนและล็อกไว้แล้ว ไม่สามารถให้คะแนนเพิ่มได้')

    log = _find_legacy_activity_score_log(draw_obj.student, act)
    acad_year = getattr(resolved_period, 'academic_year', '') or act.academic_year or get_current_academic_year()
    sem_val = (getattr(resolved_period, 'semester', '') or getattr(act, 'semester', '') or get_current_semester()).strip() or '2'
    clean_reason = (reason or f'คะแนนนำเสนอใบงาน "{act.title}"')[:255]
    pts = float(score_val or 0.0)
    if log is not None:
        log.score_period = resolved_period
        log.activity = act
        log.academic_year = acad_year
        log.semester = sem_val
        log.points = pts
        log.reason = clean_reason
        log.source_module = 'activity'
        if teacher_user is not None:
            log.awarded_by = teacher_user
        log.save()
        return log

    return ScoreLog.objects.create(
        student=draw_obj.student,
        score_period=resolved_period,
        activity=act,
        academic_year=acad_year,
        semester=sem_val,
        points=pts,
        reason=clean_reason,
        source_module='activity',
        awarded_by=teacher_user,
    )


def sync_activities_score_period(activities, new_period):
    """ซิงค์ score_period ของ ScoreLog ทั้งหมดที่ผูกกับใบงาน (รวมรายการเก่า) เมื่อย้ายหรือถอดใบงานออกจากช่วง"""
    act_list = list(activities or [])
    if not act_list:
        return
    act_ids = [a.id for a in act_list if getattr(a, 'id', None)]
    if not act_ids:
        return

    affected_sids = set(
        ActivitySubmission.objects.filter(activity_id__in=act_ids, score_awarded__isnull=False)
        .values_list('student_id', flat=True)
    )
    fk_logs = list(
        ScoreLog.objects.filter(
            Q(activity_id__in=act_ids) | Q(activity_submission__activity_id__in=act_ids)
        ).select_related('activity_submission')
    )
    new_pid = new_period.id if new_period else None
    new_yr = getattr(new_period, 'academic_year', '') if new_period else ''
    new_sem = (getattr(new_period, 'semester', '') or '').strip() if new_period else ''

    for log in fk_logs:
        affected_sids.add(log.student_id)
        update_fields = []
        if log.activity_id is None and log.activity_submission_id and log.activity_submission:
            log.activity_id = log.activity_submission.activity_id
            update_fields.append('activity_id')
        if log.score_period_id != new_pid:
            log.score_period_id = new_pid
            update_fields.append('score_period_id')
        if new_yr and log.academic_year != new_yr:
            log.academic_year = new_yr
            update_fields.append('academic_year')
        if new_sem and log.semester != new_sem:
            log.semester = new_sem
            update_fields.append('semester')
        if update_fields:
            ScoreLog.objects.filter(pk=log.pk).update(**{f: getattr(log, f) for f in update_fields})

    # Backfill legacy activity ScoreLogs that have activity=None
    for act in act_list:
        title = (act.title or '').strip()
        if not title:
            continue
        legacy_qs = (
            ScoreLog.objects.filter(
                source_module='activity',
                activity__isnull=True,
                activity_submission__isnull=True,
            )
            .filter(Q(reason__contains=f'"{title}"') | Q(reason__contains=f'คะแนน {title}'))
            .exclude(reason__contains='[CONSIDER:')
        )
        for log in legacy_qs:
            affected_sids.add(log.student_id)
            upd = {'activity_id': act.id, 'score_period_id': new_pid}
            if new_yr and log.academic_year != new_yr:
                upd['academic_year'] = new_yr
            ScoreLog.objects.filter(pk=log.pk).update(**upd)

    if affected_sids:
        for st in User.objects.filter(pk__in=affected_sids):
            st.recalculate_total_score()


def compute_period_structure(period):
    """คำนวณโครงสร้างกิจกรรม น้ำหนัก และคะแนนรวมของช่วงคะแนน (รวมแบบไม่หาร vs เฉลี่ยสัดส่วน)"""
    acts = list(
        LearningActivity.objects.filter(score_period=period)
        .annotate(submission_count=Count('submissions'))
        .order_by('order_no', 'id')
    )
    raw_activity_sum = round(sum(float(a.max_score or 0.0) for a in acts), 2)
    target_max = round(float(period.max_score or 0.0), 2)
    is_prop = (period.score_calc_mode == ScorePeriod.CALC_PROPORTIONAL)

    for a in acts:
        m = float(a.max_score or 0.0)
        a.share_pct = round((m * 100.0 / raw_activity_sum), 1) if raw_activity_sum > 0 else 0.0
        a.effective_max = round((m * target_max / raw_activity_sum), 2) if (is_prop and raw_activity_sum > 0) else round(m, 2)

    effective_activity_max = get_effective_period_max_score(period, raw_activity_sum=raw_activity_sum)
    diff_from_target = round(raw_activity_sum - target_max, 2)

    return {
        'period': period,
        'activities': acts,
        'raw_activity_sum': raw_activity_sum,
        'target_max_score': target_max,
        'effective_activity_max': effective_activity_max,
        'diff_from_target': diff_from_target,
        'is_proportional': is_prop,
    }


def compute_student_period_scores(period, logs_qs, student_ids=None):
    """คำนวณคะแนนนักเรียนแยกตามใบงาน / คะแนนพิเศษ(+) / คะแนนติดลบ(-) / รวมในช่วง ตามโหมดของ ScorePeriod"""
    period_id = period.id if period else None
    raw_buckets = {}
    seen_sub_ids = set()
    seen_student_act = set()
    legacy_reasons_by_sid = {}

    for sid, src, pts, reason, act_id, act_pid, sub_id in logs_qs.values_list(
        'student_id',
        'source_module',
        'points',
        'reason',
        'activity_id',
        'activity__score_period_id',
        'activity_submission_id',
    ):
        if act_id is not None and period_id is not None and act_pid != period_id:
            continue
        b = raw_buckets.setdefault(sid, {'raw_activity': 0.0, 'plus': 0.0, 'minus': 0.0})
        val = float(pts or 0.0)
        r_txt = reason or ''
        is_consider = '[CONSIDER:' in r_txt
        if src == 'activity' and not is_consider and val >= 0:
            b['raw_activity'] += val
            if sub_id:
                seen_sub_ids.add(sub_id)
            if act_id:
                seen_student_act.add((sid, act_id))
            legacy_reasons_by_sid.setdefault(sid, []).append(r_txt)
        elif val >= 0:
            b['plus'] += val
        else:
            b['minus'] += val

    if period_id is not None:
        sub_qs = ActivitySubmission.objects.filter(
            activity__score_period_id=period_id,
            score_awarded__isnull=False,
        )
        if student_ids is not None:
            sid_list = list(student_ids)
            if not sid_list:
                sub_qs = sub_qs.none()
            else:
                sub_qs = sub_qs.filter(student_id__in=sid_list)
        for sub_id, sid, act_id, act_title, sub_score in sub_qs.values_list(
            'id', 'student_id', 'activity_id', 'activity__title', 'score_awarded'
        ):
            if sub_id in seen_sub_ids or (sid, act_id) in seen_student_act:
                continue
            title_token = f'"{act_title}"'
            legacy_list = legacy_reasons_by_sid.get(sid, ())
            if any((title_token in r_str or f'คะแนน {act_title}' in r_str) for r_str in legacy_list):
                continue
            b = raw_buckets.setdefault(sid, {'raw_activity': 0.0, 'plus': 0.0, 'minus': 0.0})
            b['raw_activity'] += float(sub_score or 0.0)

    is_prop = bool(period and period.score_calc_mode == ScorePeriod.CALC_PROPORTIONAL)
    raw_max_sum = 0.0
    target_max = float(period.max_score or 0.0) if period else 0.0
    if is_prop:
        raw_max_sum = float(LearningActivity.objects.filter(score_period=period).aggregate(s=Sum('max_score'))['s'] or 0.0)

    stats = {}
    for sid, b in raw_buckets.items():
        raw_act = b['raw_activity']
        eff_act = round(raw_act * target_max / raw_max_sum, 2) if (is_prop and raw_max_sum > 0) else round(raw_act, 2)
        raw_net = round(eff_act + b['plus'] + b['minus'], 2)
        if period and not is_prop and target_max > 0 and raw_net > target_max:
            net = round(target_max, 2)
            was_capped = True
        else:
            net = raw_net
            was_capped = False
        stats[sid] = {
            'raw_activity': round(raw_act, 2),
            'activity': eff_act,
            'plus': round(b['plus'], 2),
            'minus': round(b['minus'], 2),
            'raw_net': raw_net,
            'was_capped': was_capped,
            'net': net,
        }
    return stats


def recalculate_period_students_scores(period):
    """อัปเดตคะแนนรวม (total_score) ของนักเรียนที่มีรายการคะแนนในช่วงนี้เมื่อมีการเปลี่ยนโหมดหรือกิจกรรม"""
    if not period:
        return
    sids = list(
        ScoreLog.objects.filter(score_period=period).values_list('student_id', flat=True).distinct()
    )
    if not sids:
        return
    for st in User.objects.filter(pk__in=sids):
        st.recalculate_total_score()


# =============================================================================
# 9. สิทธิ์ส่งงาน / คำร้องขยายเวลา (ปิดภายใน 2 วัน) / ให้คะแนนลดสัดส่วน
# =============================================================================
def get_student_activity_prereq_status(activity, student, ordered_activities=None, submitted_ids=None):
    """ตรวจสอบว่ากิจกรรมนี้ติดเงื่อนไขต้องส่งกิจกรรมก่อนหน้าหรือไม่"""
    if (
        not student
        or not getattr(student, 'is_student_role', False)
        or not getattr(activity, 'require_prev_activity', False)
    ):
        return {'is_prereq_locked': False, 'prev_activity': None, 'lock_reason': ''}

    if submitted_ids is None:
        submitted_ids = set(
            ActivitySubmission.objects.filter(
                student=student,
                activity__academic_year=activity.academic_year,
                activity__semester=activity.semester,
            ).values_list('activity_id', flat=True)
        )
    if activity.id in submitted_ids:
        return {'is_prereq_locked': False, 'prev_activity': None, 'lock_reason': ''}

    if ordered_activities is None:
        user_rc = (getattr(student, 'room_code', '') or '').strip()
        ordered_activities = [
            a for a in LearningActivity.objects.filter(
                academic_year=activity.academic_year,
                semester=activity.semester,
            ).select_related('score_period').order_by('score_period__order_no', 'order_no', 'id')
            if a.applies_to_room(user_rc)
        ]

    pos = next((i for i, a in enumerate(ordered_activities) if a.id == activity.id), None)
    if pos is not None and pos > 0:
        prev_act = ordered_activities[pos - 1]
        if prev_act.id not in submitted_ids:
            return {
                'is_prereq_locked': True,
                'prev_activity': prev_act,
                'lock_reason': f'กรุณาทำและส่งกิจกรรมก่อนหน้า "{prev_act.title}" ให้เสร็จก่อน จึงจะสามารถทำกิจกรรมนี้ได้',
            }
    return {'is_prereq_locked': False, 'prev_activity': None, 'lock_reason': ''}


def build_non_full_score_feedback(sub, score_val, full_score=None, round_no=None):
    """สร้างข้อความเหตุผล/คำแนะนำสำหรับนักเรียนอัตโนมัติเมื่อได้รับคะแนนไม่เต็ม"""
    max_sc = float(
        full_score if full_score is not None else (getattr(sub.activity, 'max_score', 5.0) or 5.0)
    )
    sc = float(score_val or 0.0)
    if sc >= max_sc - 1e-6:
        return ''
    parts = []
    sim_warn = (getattr(sub, 'similarity_warning', '') or '').strip()
    if sim_warn:
        parts.append(sim_warn)

    detail_items = []
    try:
        raw_det = getattr(sub, 'prelim_detail_json', '') or '[]'
        parsed = json.loads(raw_det)
        if isinstance(parsed, list):
            detail_items = parsed
    except Exception:
        detail_items = []

    non_pass = [
        d for d in detail_items
        if isinstance(d, dict) and d.get('status') != 'pass'
    ]
    if non_pass:
        for d in non_pass[:2]:
            no = d.get('no', '')
            reason_txt = (d.get('missing_points') or d.get('feedback') or '').strip()
            if reason_txt:
                parts.append(f'ข้อ {no}: {reason_txt}' if no else reason_txt)
    else:
        ai_fb = (getattr(sub, 'ai_review_feedback', '') or '').strip()
        if ai_fb and not ai_fb.startswith('ตรวจคำตอบอัตโนมัติผ่าน'):
            parts.append(ai_fb)

    if round_no and int(round_no) > 1:
        parts.append(f'ตรวจครั้งที่ {int(round_no)} (ลดคะแนนตามรอบการตรวจ)')

    if not parts:
        return f'ได้คะแนนไม่เต็ม ({sc:g}/{max_sc:g} คะแนน) — กรุณาตรวจสอบคำแนะนำเพิ่มเติมจากครูผู้สอน'

    uniq = []
    for p in parts:
        if p and p not in uniq:
            uniq.append(p)
    return ' · '.join(uniq)[:300]


def get_student_activity_access(activity, student, ordered_activities=None, submitted_ids=None):
    """ตรวจสอบว่านักเรียนคนนี้ยังส่งหรือแก้ไขใบงานนี้ได้หรือไม่ (รวมตรวจลำดับก่อนหน้า และล็อกถาวรเมื่อได้รับคะแนนแล้ว)"""
    now = timezone.now()
    active_ext = (
        ActivityExtensionRequest.objects.filter(
            activity=activity,
            student=student,
            status=ActivityExtensionRequest.STATUS_APPROVED,
            approved_until__gte=now,
        )
        .order_by('-approved_until', '-id')
        .first()
    )
    latest_ext = (
        ActivityExtensionRequest.objects.filter(activity=activity, student=student)
        .order_by('-created_at', '-id')
        .first()
    )

    graded_sub = (
        ActivitySubmission.objects.filter(
            activity=activity, student=student, score_awarded__isnull=False
        ).first()
        if student and getattr(student, 'is_student_role', False)
        else None
    )
    if graded_sub is not None:
        return {
            'is_locked': True,
            'is_prereq_locked': False,
            'is_graded_locked': True,
            'prereq_prev_activity': None,
            'lock_reason': f'ได้รับคะแนนแล้ว ({graded_sub.score_awarded:g}/{activity.max_score:g} คะแนน) ไม่สามารถส่งหรือแก้ไขงานซ้ำได้อีก',
            'active_ext': None,
            'latest_ext': latest_ext,
            'is_extended': False,
        }

    prereq = get_student_activity_prereq_status(
        activity, student, ordered_activities=ordered_activities, submitted_ids=submitted_ids
    )
    if prereq['is_prereq_locked']:
        return {
            'is_locked': True,
            'is_prereq_locked': True,
            'is_graded_locked': False,
            'prereq_prev_activity': prereq['prev_activity'],
            'lock_reason': prereq['lock_reason'],
            'active_ext': None,
            'latest_ext': latest_ext,
            'is_extended': False,
        }

    if active_ext:
        return {
            'is_locked': False,
            'is_prereq_locked': False,
            'is_graded_locked': False,
            'prereq_prev_activity': None,
            'lock_reason': '',
            'active_ext': active_ext,
            'latest_ext': latest_ext,
            'is_extended': True,
        }

    if activity.has_revealed_answers:
        return {
            'is_locked': True,
            'is_prereq_locked': False,
            'is_graded_locked': False,
            'prereq_prev_activity': None,
            'lock_reason': 'ครูเปิดเฉลยใบงานแล้ว ไม่สามารถส่งหรือแก้ไขงานได้',
            'active_ext': None,
            'latest_ext': latest_ext,
            'is_extended': False,
        }
    if not activity.is_active:
        return {
            'is_locked': True,
            'is_prereq_locked': False,
            'is_graded_locked': False,
            'prereq_prev_activity': None,
            'lock_reason': 'ใบงานนี้ปิดรับการส่งงานแล้ว',
            'active_ext': None,
            'latest_ext': latest_ext,
            'is_extended': False,
        }
    if activity.due_date and now > activity.due_date:
        return {
            'is_locked': True,
            'is_prereq_locked': False,
            'is_graded_locked': False,
            'prereq_prev_activity': None,
            'lock_reason': 'เลยกำหนดส่งงานแล้ว',
            'active_ext': None,
            'latest_ext': latest_ext,
            'is_extended': False,
        }
    return {
        'is_locked': False,
        'is_prereq_locked': False,
        'is_graded_locked': False,
        'prereq_prev_activity': None,
        'lock_reason': '',
        'active_ext': None,
        'latest_ext': latest_ext,
        'is_extended': False,
    }


def approve_extension_request(ext_req, teacher_user, approved_until=None, teacher_note=''):
    """อนุมัติคำร้องขอส่งงานล่าช้าเฉพาะนักเรียนคนนั้น (ค่าเริ่มต้น 2 วันนับจากเวลาที่อนุมัติ)"""
    now = timezone.now()
    target_until = approved_until or (now + timedelta(days=2))
    ext_req.status = ActivityExtensionRequest.STATUS_APPROVED
    ext_req.approved_until = target_until
    ext_req.teacher_note = (teacher_note or '').strip()[:255]
    ext_req.reviewed_by = teacher_user
    ext_req.reviewed_at = now
    ext_req.save()
    return ext_req


def reject_extension_request(ext_req, teacher_user, teacher_note=''):
    """ปฏิเสธคำร้องขอส่งงานล่าช้า"""
    now = timezone.now()
    ext_req.status = ActivityExtensionRequest.STATUS_REJECTED
    ext_req.teacher_note = (teacher_note or '').strip()[:255]
    ext_req.reviewed_by = teacher_user
    ext_req.reviewed_at = now
    ext_req.save()
    return ext_req


@transaction.atomic
def bulk_grade_filtered_ungraded_submissions(
    ungraded_subs,
    room_code='all',
    grade_mode='tier_auto',
    percent_value=80.0,
    teacher_user=None,
    override_score=None,
    consider_group=False,
    consider_material_check=False,
    group_source_activity_id=None,
    check_date=None,
):
    """
    ให้คะแนนผลงานที่ครูยังไม่ตรวจตามรอบของกิจกรรม (หรือคะแนนที่ครูกำหนดเอง)
    รองรับเงื่อนไขเพิ่มเติมสำหรับกิจกรรมเดี่ยว:
    - consider_group: พิจารณาแบบกลุ่ม (สมาชิกในกลุ่มเดียวกันต้องส่งกิจกรรมนี้ครบทุกคนจึงตรวจให้ทั้งกลุ่ม)
    - consider_material_check: พิจารณาตรวจสอบ (ต้องถูกกดตรวจสอบสมุด+หนังสือในวันที่ตรวจ)
    - เลือกทั้ง 2 เงื่อนไขพร้อมกัน: สมาชิกในกลุ่มทุกคนต้องทั้งส่งกิจกรรมนี้ และถูกตรวจสอบสมุด+หนังสือ
    """
    rc = _normalize_bulk_room_code(room_code)
    target_date = check_date or timezone.localdate()
    by_activity = {}
    for sub in ungraded_subs:
        if sub.score_awarded is None:
            by_activity.setdefault(sub.activity_id, []).append(sub)

    graded_count = 0
    skipped_locked_count = 0
    skipped_group_incomplete_count = 0
    skipped_unchecked_count = 0
    details = []
    pct = max(1.0, min(100.0, float(percent_value or 80.0)))

    checked_by_sem_cache = {}
    room_group_cache = {}

    for act_id, subs in by_activity.items():
        act = subs[0].activity
        target_period = act.score_period or get_active_score_period(act.academic_year or None, semester=act.semester or None)
        if target_period.is_finalized:
            skipped_locked_count += len(subs)
            continue

        act_sem_key = (act.semester or '').strip() or get_current_semester()
        if act_sem_key not in checked_by_sem_cache:
            checked_by_sem_cache[act_sem_key] = set(
                StudentMaterialCheck.objects.filter(
                    check_date=target_date, semester=act_sem_key, has_book=True, has_notebook=True
                ).values_list('student_id', flat=True)
            )
        checked_student_ids = checked_by_sem_cache[act_sem_key]

        use_grp = bool(consider_group) and not act.is_group_activity
        use_mat = bool(consider_material_check) and not act.is_group_activity
        src_grp_act_id = group_source_activity_id

        submitted_ids_all = set(
            ActivitySubmission.objects.filter(activity=act).values_list('student_id', flat=True)
        )

        eligible_subs = []
        for sub in subs:
            st = sub.student
            if use_grp:
                st_rc = (st.room_code or '01').strip() or '01'
                if (st_rc, src_grp_act_id) not in room_group_cache:
                    room_group_cache[(st_rc, src_grp_act_id)] = get_room_group_activity_and_members_map(
                        st_rc, group_activity_id=src_grp_act_id
                    )
                _, st_to_grp, grp_to_members = room_group_cache[(st_rc, src_grp_act_id)]
                grp = st_to_grp.get(st.id)
                if not grp:
                    skipped_group_incomplete_count += 1
                    continue
                members = grp_to_members.get(grp.id) or []
                if not members or any(m.id not in submitted_ids_all for m in members):
                    skipped_group_incomplete_count += 1
                    continue
                if use_mat and any(m.id not in checked_student_ids for m in members):
                    skipped_unchecked_count += 1
                    continue
            elif use_mat:
                if st.id not in checked_student_ids:
                    skipped_unchecked_count += 1
                    continue
            eligible_subs.append(sub)

        if not eligible_subs:
            continue

        info = get_next_activity_bulk_grade_info(act, rc)
        batch_no = info['batch_no']
        full_sc = info['full_score']

        if override_score is not None:
            score_val = max(0.0, round(float(override_score), 2))
            fb_text = f'ให้คะแนนรวมครั้งที่ {batch_no} ({score_val:g}/{full_sc:g} คะแนน)'
            create_batch_record = True
        elif grade_mode == 'percent':
            full_p = max(1.0, float(act.max_score or 5.0))
            score_val = max(1.0, round(full_p * pct / 100.0, 2))
            fb_text = f'ตรวจรวมลดตามสัดส่วน {pct:g}% (ครั้งที่ {batch_no}: {score_val:g}/{full_p:g} คะแนน)'
            create_batch_record = False
        else:
            score_val = info['next_score']
            fb_text = f'ให้คะแนนรวมครั้งที่ {batch_no} ({score_val:g}/{full_sc:g} คะแนน)'
            create_batch_record = True

        for sub in eligible_subs:
            sub.score_awarded = score_val
            sub.graded_round_no = batch_no
            if not sub.feedback:
                if score_val < float(act.max_score or 0.0) - 1e-6:
                    reason_fb = build_non_full_score_feedback(
                        sub, score_val, full_score=act.max_score, round_no=batch_no
                    )
                    sub.feedback = (reason_fb or fb_text)[:300]
                else:
                    sub.feedback = fb_text[:300]
            sub.save(update_fields=['score_awarded', 'graded_round_no', 'feedback'])
            ActivityPresentationDraw.objects.filter(
                activity=act, student=sub.student, is_removed=False, is_graded=False
            ).update(
                is_graded=True,
                score_awarded=score_val,
                feedback=sub.feedback[:300],
            )
            sync_submission_score_log(
                sub,
                score_val,
                reason=f'ให้คะแนนผลงาน "{act.title}" (ครั้งที่ {batch_no}: {score_val:g} คะแนน)',
                teacher_user=teacher_user,
                target_period=target_period,
            )
            graded_count += 1

        if create_batch_record:
            ActivityBulkGradeBatch.objects.create(
                activity=act,
                room_code=rc,
                batch_no=batch_no,
                score_given=score_val,
                graded_count=len(eligible_subs),
                score_period=target_period,
                awarded_by=teacher_user,
            )
        details.append(f'{act.title} (ครั้งที่ {batch_no}): +{score_val:g} คะแนน ({len(eligible_subs)} คน)')

    return {
        'graded_count': graded_count,
        'skipped_locked_count': skipped_locked_count,
        'skipped_group_incomplete_count': skipped_group_incomplete_count,
        'skipped_unchecked_count': skipped_unchecked_count,
        'details': details,
    }


# =============================================================================
# 10. ระบบตรวจสอบผู้ลงทะเบียน & จัดกลุ่มกิจกรรม (แบ่ง X กลุ่ม / ลากกล่องเข้ากลุ่ม)
# =============================================================================
def get_registered_student_ids(room_code='all', target_date=None):
    """คืนเซต ID ของนักเรียนที่ 'ลงทะเบียนแล้ว' (กำลัง Login ออนไลน์ หรือเช็คชื่อในคาบ/วันดังกล่าว)"""
    cur_yr = get_current_academic_year()
    rc = _normalize_bulk_room_code(room_code)
    tdate = target_date or timezone.localdate()
    tz = timezone.get_current_timezone()
    start_dt = timezone.make_aware(datetime.combine(tdate, time.min), tz)
    end_dt = start_dt + timedelta(days=1)

    sess_qs = UserSession.objects.filter(
        is_active=True, user__role=User.ROLE_STUDENT, user__academic_year=cur_yr, user__is_active=True
    )
    att_qs = AttendanceRecord.objects.filter(
        student__role=User.ROLE_STUDENT, student__academic_year=cur_yr, student__is_active=True,
        session__academic_year=cur_yr,
    ).filter(
        Q(session__is_open=True) | Q(checked_at__gte=start_dt, checked_at__lt=end_dt)
    )
    if rc != 'all':
        sess_qs = sess_qs.filter(user__room_code=rc)
        att_qs = att_qs.filter(student__room_code=rc)

    reg_ids = set(sess_qs.values_list('user_id', flat=True))
    reg_ids.update(att_qs.values_list('student_id', flat=True))
    return reg_ids


def compute_group_max_size(activity, room_code='01', group_no=1):
    """คำนวณจำนวนสมาชิกสูงสุดของกลุ่มตามจำนวนกลุ่มที่แบ่ง (group_count) หรือค่า fallback"""
    rc = (room_code or '01').strip() or '01'
    if not activity:
        return 4
    g_cnt = int(getattr(activity, 'group_count', 0) or 0)
    if g_cnt > 0:
        act_yr = (getattr(activity, 'academic_year', '') or get_current_academic_year()).strip()
        room_student_cnt = User.objects.filter(
            role=User.ROLE_STUDENT, academic_year=act_yr, room_code=rc, is_active=True
        ).count()
        base, rem = divmod(max(1, room_student_cnt), g_cnt)
        g_idx = int(group_no or 1)
        cap = base + (1 if g_idx <= rem else 0)
        return max(1, cap)
    return max(1, int(activity.max_group_size or 4))


def ensure_activity_room_groups(activity, room_code='01'):
    """สร้างกลุ่มตามจำนวนกลุ่มที่กำหนด (group_count) หรือคำนวณจากห้องเรียนอัตโนมัติ"""
    rc = (room_code or '01').strip() or '01'
    if not activity or not activity.is_group_activity:
        return []
    g_cnt = int(getattr(activity, 'group_count', 0) or 0)
    if g_cnt > 0:
        needed = max(2, g_cnt)
        ActivityGroup.objects.filter(activity=activity, room_code=rc, group_no__gt=needed).annotate(
            mc=Count('members')
        ).filter(mc=0).delete()
    else:
        act_yr = (getattr(activity, 'academic_year', '') or get_current_academic_year()).strip()
        room_student_cnt = User.objects.filter(
            role=User.ROLE_STUDENT, academic_year=act_yr, room_code=rc, is_active=True
        ).count()
        max_sz = max(1, int(activity.max_group_size or 4))
        needed = max(4, math.ceil(max(1, room_student_cnt) / max_sz) + 1)

    existing_nos = set(
        ActivityGroup.objects.filter(activity=activity, room_code=rc).values_list('group_no', flat=True)
    )
    for gno in range(1, needed + 1):
        if gno not in existing_nos:
            ActivityGroup.objects.get_or_create(
                activity=activity,
                room_code=rc,
                group_no=gno,
                defaults={'name': f'กลุ่มที่ {gno}'},
            )
    return list(
        ActivityGroup.objects.filter(activity=activity, room_code=rc)
        .prefetch_related('members__student')
        .order_by('group_no', 'id')
    )


def serialize_activity_groups_for_room(activity, room_code='01', current_student=None):
    """คืนรายการกลุ่มของห้องเรียน พร้อมจำนวนสมาชิกสูงสุดของแต่ละกลุ่มและรายชื่อเรียงตามเลขที่เสมอ"""
    rc = (room_code or '01').strip() or '01'
    groups = ensure_activity_room_groups(activity, rc)
    payload = []
    for g in groups:
        max_sz = compute_group_max_size(activity, rc, g.group_no)
        sorted_members = sorted(
            g.members.all(),
            key=lambda m: (int(m.student.class_number or 9999), str(m.student.student_id or ''), m.id),
        )
        m_list = []
        is_mine = False
        for m in sorted_members:
            st = m.student
            is_me = bool(current_student and st.id == current_student.id)
            if is_me:
                is_mine = True
            m_list.append({
                'user_id': st.id,
                'student_id': st.student_id or st.username,
                'class_number': st.class_number,
                'full_name': st.get_full_name(),
                'short_name': st.first_name or st.username,
                'avatar_url': st.avatar_url,
                'avatar_initial': st.avatar_initial,
                'is_me': is_me,
            })
        payload.append({
            'id': g.id,
            'group_no': g.group_no,
            'name': g.name or f'กลุ่มที่ {g.group_no}',
            'max_size': max_sz,
            'remaining_slots': max(0, max_sz - len(m_list)),
            'count': len(m_list),
            'is_full': len(m_list) >= max_sz,
            'is_mine': is_mine,
            'members': m_list,
        })
    return payload


@transaction.atomic
def assign_student_to_activity_group(activity, student, target_group_id=None):
    """ย้าย/นำกล่องนักเรียนเข้ากลุ่ม หรือออกจากกลุ่ม (ตราบเท่าที่ยังไม่ปิดระบบจับกลุ่ม)"""
    if not activity or not activity.is_group_activity:
        raise ValueError('กิจกรรมนี้ไม่ได้เปิดเป็นกิจกรรมกลุ่ม')
    if not activity.group_selection_open:
        raise ValueError('ครูผู้สอนปิดระบบจับกลุ่มสำหรับกิจกรรมนี้แล้ว ไม่สามารถย้ายกลุ่มได้')

    rc = (student.room_code or '01').strip() or '01'
    raw_gid = str(target_group_id or '').strip()
    if not raw_gid or raw_gid in ('0', 'leave', 'none'):
        ActivityGroupMember.objects.filter(activity=activity, student=student).delete()
        return serialize_activity_groups_for_room(activity, rc, current_student=student)

    target_group = ActivityGroup.objects.select_for_update().filter(pk=int(raw_gid), activity=activity).first()
    if not target_group:
        raise ValueError('ไม่พบกลุ่มเป้าหมายที่เลือก')
    if student.room_code and target_group.room_code != student.room_code:
        raise ValueError('ไม่สามารถเข้ากลุ่มของห้องเรียนอื่นได้')

    max_sz = compute_group_max_size(activity, target_group.room_code, target_group.group_no)
    other_cnt = target_group.members.exclude(student=student).count()
    if other_cnt >= max_sz:
        raise ValueError(f'{target_group.name} เต็มแล้ว (สูงสุด {max_sz} คน)')

    ActivityGroupMember.objects.update_or_create(
        activity=activity,
        student=student,
        defaults={'group': target_group},
    )
    return serialize_activity_groups_for_room(activity, target_group.room_code, current_student=student)


# =============================================================================
# 11. ระบบปิดเช็คชื่ออัตโนมัติ (25 นาที) & ดึงห้องเช็คชื่อล่าสุด
# =============================================================================
def auto_close_expired_attendance_sessions(classroom=None):
    """ปิดรอบเช็คชื่อที่เปิดเกินระยะเวลา 25 นาที (auto_close_minutes) โดยอัตโนมัติ"""
    qs = AttendanceSession.objects.filter(is_open=True)
    if classroom is not None:
        qs = qs.filter(classroom=classroom)
    closed_count = 0
    for sess in qs:
        if sess.is_expired:
            sess.is_open = False
            sess.save(update_fields=['is_open'])
            closed_count += 1
    return closed_count


def get_latest_attendance_room_code():
    """คืนรหัสห้องที่มีการเปิดเช็คชื่อล่าสุด (แม้ปิดระบบเช็คชื่อแล้วก็ตาม) สำหรับตั้งเป็นตัวกรองหลัก"""
    cur_yr = get_current_academic_year()
    latest = (
        AttendanceSession.objects.filter(academic_year=cur_yr)
        .select_related('classroom')
        .order_by('-opened_at', '-created_at', '-id')
        .first()
    )
    if latest and latest.classroom_id and latest.classroom.code:
        return latest.classroom.code
    return ''


# =============================================================================
# 12. กลุ่มกิจกรรมอ้างอิง / AI ตรวจคำตอบและคำตอบซ้ำเพื่อน / Bingo / ID LOTTO Filters
# =============================================================================
def get_group_source_activities_for_room(room_code='all'):
    """คืนรายการกิจกรรมกลุ่มที่มีการจัดแบ่งสมาชิกกลุ่มไว้แล้ว (สำหรับอ้างอิงกิจกรรมเดี่ยวหรือลงโทษเข้าสายทั้งกลุ่ม)"""
    cur_yr = get_current_academic_year()
    cur_sem = get_current_semester()
    rc = _normalize_bulk_room_code(room_code)
    qs = LearningActivity.objects.filter(is_group_activity=True, academic_year=cur_yr, semester=cur_sem)
    if rc != 'all':
        qs = qs.filter(group_members__group__room_code=rc)
    else:
        qs = qs.filter(group_members__isnull=False)
    return list(qs.distinct().order_by('-created_at', '-id'))


def get_room_group_activity_and_members_map(room_code, group_activity_id=None):
    """คืน (group_act, student_id->ActivityGroup, group_id->list[User]) สำหรับห้องเรียนที่ระบุ"""
    cur_yr = get_current_academic_year()
    cur_sem = get_current_semester()
    rc = (room_code or '01').strip() or '01'
    if rc.isdigit():
        rc = rc.zfill(2)

    group_act = None
    if group_activity_id and str(group_activity_id).isdigit():
        cand = LearningActivity.objects.filter(
            pk=int(group_activity_id), is_group_activity=True, academic_year=cur_yr, semester=cur_sem
        ).first()
        if cand and ActivityGroupMember.objects.filter(activity=cand, group__room_code=rc).exists():
            group_act = cand
    if not group_act:
        group_act = (
            LearningActivity.objects.filter(
                is_group_activity=True,
                academic_year=cur_yr,
                semester=cur_sem,
                group_members__group__room_code=rc,
            )
            .distinct()
            .order_by('-created_at', '-id')
            .first()
        )
    if not group_act:
        return None, {}, {}

    student_to_group = {}
    group_to_members = {}
    memberships = (
        ActivityGroupMember.objects.filter(activity=group_act, group__room_code=rc)
        .select_related('group', 'student')
        .order_by('student__class_number', 'student__student_id')
    )
    for m in memberships:
        student_to_group[m.student_id] = m.group
        group_to_members.setdefault(m.group_id, []).append(m.student)
    return group_act, student_to_group, group_to_members


def _normalize_compare_text(text):
    raw = str(text or '').strip().lower()
    raw = re.sub(r'\s+', ' ', raw)
    dense = re.sub(r'[\s\W_]+', '', raw)
    return raw, dense


def _char_ngrams(text, n=3):
    if len(text) < n:
        return {text} if text else set()
    return {text[i:i + n] for i in range(len(text) - n + 1)}


def check_submission_peer_similarity(activity, student, text):
    """ตรวจสอบว่าข้อความคำตอบของนักเรียนคล้ายกับเพื่อนที่ส่งมาก่อนหน้าหรือไม่ (ไม่เปิดเผยชื่อเพื่อน)"""
    raw_norm, dense = _normalize_compare_text(text)
    if len(dense) < 12:
        return {
            'is_similar': False,
            'similarity_percent': 0.0,
            'similarity_score': 0.0,
            'similarity_warning': '',
        }

    peers_qs = ActivitySubmission.objects.filter(activity=activity).exclude(student=student)
    if activity.is_group_activity and student is not None:
        my_mem = ActivityGroupMember.objects.filter(activity=activity, student=student).first()
        if my_mem:
            teammate_ids = ActivityGroupMember.objects.filter(
                activity=activity, group=my_mem.group
            ).values_list('student_id', flat=True)
            peers_qs = peers_qs.exclude(student_id__in=teammate_ids)

    my_grams = _char_ngrams(dense, 3)
    best_sim = 0.0
    for peer_sub in peers_qs.only('work_title', 'work_text'):
        peer_combined = ' '.join(
            p for p in [peer_sub.work_text or '', peer_sub.work_title or ''] if p.strip()
        ).strip()
        if not peer_combined:
            continue
        p_raw, p_dense = _normalize_compare_text(peer_combined)
        if len(p_dense) < 12:
            continue
        seq_ratio = SequenceMatcher(None, dense, p_dense).ratio()
        p_grams = _char_ngrams(p_dense, 3)
        union = my_grams | p_grams
        jaccard = (len(my_grams & p_grams) / float(len(union))) if union else 0.0
        sim = max(seq_ratio, jaccard)
        if raw_norm == p_raw:
            sim = 1.0
        if sim > best_sim:
            best_sim = sim

    pct = round(best_sim * 100.0, 1)
    if best_sim >= 0.72:
        return {
            'is_similar': True,
            'similarity_percent': pct,
            'similarity_score': round(best_sim, 3),
            'similarity_warning': f'พบข้อความคำตอบคล้ายกับเพื่อนนักเรียนที่ส่งมาแล้ว ({pct:g}%) กรุณาเรียบเรียงคำอธิบายด้วยตนเอง',
        }
    return {
        'is_similar': False,
        'similarity_percent': pct,
        'similarity_score': round(best_sim, 3),
        'similarity_warning': '',
    }


def evaluate_student_submission_with_ai(activity, student, work_title='', work_text='', has_file=False):
    """
    ตรวจประเมินคำตอบเบื้องต้นด้วย AI (Gemini/Claude หากตั้งค่า API Key ไว้ หรือ Smart Heuristic Engine)
    ว่าคำตอบเพียงพอและตรงกับคำถามหรือไม่ พร้อมเตือนเมื่อคล้ายคำตอบของเพื่อน
    """
    combined = (work_text or '').strip()
    if not combined:
        combined = (work_title or '').strip()
    elif work_title and work_title.strip() not in combined and not work_title.startswith('ผลงานรูปภาพ:'):
        combined = f'{work_title.strip()} {combined}'.strip()

    sim_info = check_submission_peer_similarity(activity, student, combined)
    raw_norm, dense = _normalize_compare_text(combined)

    prompt_parts = [activity.title or '', activity.description or '', strip_tags(activity.content_html or '')]
    for ak in activity.answer_key_items.all()[:5]:
        prompt_parts.append(ak.title or '')
        prompt_parts.append(strip_tags(ak.content_html or ''))
    prompt_text = ' '.join(p for p in prompt_parts if p).strip()
    _, prompt_dense = _normalize_compare_text(prompt_text)

    ai_engine = 'Smart Answer Check'
    is_sufficient = True
    is_relevant = True
    ai_feedback = 'คำตอบมีความครบถ้วนและตรงกับประเด็นคำถาม สามารถกดส่งได้'

    placeholders = {'ไม่รู้', 'ไม่ทราบ', 'ไม่มี', 'ทดสอบ', 'test', 'asdf', 'qwer', 'xxx', 'none', 'na', 'null', '-', '.', '...'}
    if not dense and not has_file:
        is_sufficient = False
        is_relevant = False
        ai_feedback = 'ยังไม่ได้ระบุคำตอบหรือแนบไฟล์ผลงาน กรุณากรอกรายละเอียดให้ครบก่อนส่ง'
    elif dense in placeholders or raw_norm in placeholders or (len(dense) >= 3 and len(set(dense)) == 1):
        is_sufficient = False
        is_relevant = False
        ai_feedback = 'คำตอบยังไม่ครบถ้วนหรือเป็นข้อความทดสอบ กรุณาอธิบายคำตอบที่แท้จริงให้ชัดเจน'
    elif has_file and activity.activity_type == LearningActivity.TYPE_IMAGE and not dense:
        is_sufficient = True
        is_relevant = True
        ai_feedback = 'แนบไฟล์ภาพผลงานแล้ว แนะนำให้พิมพ์คำอธิบายสั้นๆ ประกอบภาพเพิ่มเติม'
    else:
        setting = SystemSetting.get()
        used_external_ai = False
        api_prompt = (
            f'ตรวจคำตอบนักเรียนเบื้องต้นอย่างกระชับ:\n'
            f'โจทย์/กิจกรรม: {prompt_text[:600]}\n'
            f'คำตอบนักเรียน: {combined[:800]} (แนบไฟล์: {"มี" if has_file else "ไม่มี"})\n'
            f'ตอบกลับเป็น JSON Object เดียวเท่านั้น: '
            f'{{"is_sufficient": true/false, "is_relevant": true/false, "feedback": "คำแนะนำสั้นๆ ภาษาไทย"}}'
        )
        if setting.ai_provider == 'gemini' and (setting.gemini_api_key or '').strip():
            try:
                url = f'https://generativelanguage.googleapis.com/v1beta/models/gemini-1.5-flash:generateContent?key={setting.gemini_api_key.strip()}'
                payload = json.dumps({'contents': [{'parts': [{'text': api_prompt}]}]}).encode('utf-8')
                req = urllib.request.Request(url, data=payload, headers={'Content-Type': 'application/json'})
                with urllib.request.urlopen(req, timeout=8) as resp:
                    data = json.loads(resp.read().decode('utf-8'))
                    text_out = data['candidates'][0]['content']['parts'][0]['text']
                    m = re.search(r'\{.*\}', text_out, re.DOTALL)
                    if m:
                        parsed = json.loads(m.group(0))
                        is_sufficient = bool(parsed.get('is_sufficient', True))
                        is_relevant = bool(parsed.get('is_relevant', True))
                        ai_feedback = str(parsed.get('feedback') or ai_feedback)[:260]
                        ai_engine = 'Google Gemini AI'
                        used_external_ai = True
            except Exception:
                pass
        elif setting.ai_provider == 'claude' and (setting.claude_api_key or '').strip():
            try:
                url = 'https://api.anthropic.com/v1/messages'
                payload = json.dumps({
                    'model': 'claude-3-haiku-20240307',
                    'max_tokens': 300,
                    'messages': [{'role': 'user', 'content': api_prompt}],
                }).encode('utf-8')
                req = urllib.request.Request(url, data=payload, headers={
                    'Content-Type': 'application/json',
                    'x-api-key': setting.claude_api_key.strip(),
                    'anthropic-version': '2023-06-01',
                })
                with urllib.request.urlopen(req, timeout=8) as resp:
                    data = json.loads(resp.read().decode('utf-8'))
                    text_out = data['content'][0]['text']
                    m = re.search(r'\{.*\}', text_out, re.DOTALL)
                    if m:
                        parsed = json.loads(m.group(0))
                        is_sufficient = bool(parsed.get('is_sufficient', True))
                        is_relevant = bool(parsed.get('is_relevant', True))
                        ai_feedback = str(parsed.get('feedback') or ai_feedback)[:260]
                        ai_engine = 'Anthropic Claude AI'
                        used_external_ai = True
            except Exception:
                pass

        if not used_external_ai:
            is_short_math_prompt = bool(re.search(r'(\d+\s*[+\-×x*/=]\s*\d+|เท่าไร|กี่|คำนวณ|ผลลัพธ์)', prompt_text))
            has_digits = bool(re.search(r'\d', combined))
            if is_short_math_prompt:
                if not has_digits and len(dense) < 6:
                    is_sufficient = False
                    is_relevant = False
                    ai_feedback = 'คำถามลักษณะนี้ต้องการคำตอบที่เป็นตัวเลขหรือผลลัพธ์ที่ชัดเจน กรุณาตรวจสอบคำตอบอีกครั้ง'
                elif not has_digits and not any(k in dense for k in ('สอง', 'หนึ่ง', 'สาม', 'สี่', 'ห้า', 'คำตอบ', 'ตอบ')):
                    is_relevant = False
                    ai_feedback = 'คำตอบยังไม่พบตัวเลขหรือผลลัพธ์ที่สอดคล้องกับโจทย์คำถาม'
            else:
                if not has_file and len(dense) < 6:
                    is_sufficient = False
                    ai_feedback = 'คำตอบยังสั้นเกินไป แนะนำให้อธิบายรายละเอียดหรือเหตุผลให้ครบถ้วนมากขึ้น'
                elif len(prompt_dense) >= 6 and len(dense) >= 6:
                    # ตรวจสอบความสอดคล้องของคำสำคัญระหว่างโจทย์/เฉลย กับคำตอบ (ข้ามกรณีเฉลยไม่เปิดเผย)
                    ascii_ans_tokens = set(re.findall(r'[a-z0-9]{2,}', raw_norm))
                    ascii_prompt_tokens = set(re.findall(r'[a-z0-9]{2,}', prompt_text.lower()))
                    p_grams = _char_ngrams(prompt_dense, 3)
                    a_grams = _char_ngrams(dense, 3)
                    gram_overlap = len(p_grams & a_grams)
                    tok_overlap = len(ascii_ans_tokens & ascii_prompt_tokens)
                    off_topic_markers = ('หิวข้าว', 'กินข้าว', 'หมูปิ้ง', 'เล่นเกม', 'ง่วงนอน', 'สบายดี', 'อะไรก็ได้')
                    if (any(mk in dense for mk in off_topic_markers) or (len(prompt_dense) >= 15 and len(dense) >= 12)) and gram_overlap == 0 and tok_overlap == 0 and not has_file:
                        is_relevant = False
                        ai_feedback = 'คำตอบดูไม่สอดคล้องกับหัวข้อกิจกรรมที่ถาม กรุณาปรับคำตอบให้ตรงประเด็น'

    status = 'warning' if (not is_sufficient or not is_relevant or sim_info['is_similar']) else 'pass'
    return {
        'ok': True,
        'status': status,
        'is_sufficient': is_sufficient,
        'is_relevant': is_relevant,
        'ai_feedback': ai_feedback,
        'ai_engine': ai_engine,
        'is_similar': sim_info['is_similar'],
        'similarity_percent': sim_info['similarity_percent'],
        'similarity_score': sim_info['similarity_score'],
        'similarity_warning': sim_info['similarity_warning'],
    }


def _score_single_qa_item(q_item, ans_text):
    """ประเมินคำตอบรายข้อเบื้องต้นเทียบกับคำถามและแนวคำตอบ พร้อมวิเคราะห์กระบวนการตอบ"""
    from .ai_answer_keys import build_itemized_process_analysis

    q_no = int(q_item.get('no') or 1)
    q_txt = str(q_item.get('question') or '').strip()
    model_ans = str(q_item.get('model_answer') or '').strip()
    max_pts = float(q_item.get('max_points') or 1.0)
    ans = (ans_text or '').strip()
    raw_norm, dense = _normalize_compare_text(ans)

    def _finish(st_code, earned_pts, fb_txt):
        proc = build_itemized_process_analysis(q_item, ans, st_code, earned_pts, max_pts)
        return {
            'no': q_no,
            'question': q_txt,
            'answer': ans,
            'max_points': max_pts,
            'earned': earned_pts,
            'status': st_code,
            'feedback': fb_txt,
            'thinking_process': proc['thinking_process'],
            'strengths': proc['strengths'],
            'missing_points': proc['missing_points'],
            'model_hint': proc['model_hint'],
        }

    placeholders = {
        'ไม่รู้', 'ไม่ทราบ', 'ไม่มี', 'ทดสอบ', 'test', 'asdf', 'qwer',
        'xxx', 'none', 'na', 'null', '-', '.', '..', '...', '?',
    }
    if not dense:
        return _finish('empty', 0.0, 'ยังไม่ได้พิมพ์คำตอบข้อนี้')
    if dense in placeholders or raw_norm in placeholders or (len(dense) >= 3 and len(set(dense)) == 1):
        return _finish('warning', 0.0, 'คำตอบยังไม่ครบถ้วนหรือเป็นข้อความทดสอบ กรุณาอธิบายคำตอบให้ชัดเจน')

    off_topic_markers = ('หิวข้าว', 'กินข้าว', 'หมูปิ้ง', 'เล่นเกม', 'ง่วงนอน', 'สบายดี', 'อะไรก็ได้')
    if any(mk in dense for mk in off_topic_markers):
        return _finish('warning', round(max_pts * 0.2, 2), 'คำตอบดูไม่สอดคล้องกับคำถามข้อนี้ กรุณาปรับให้ตรงประเด็น')

    asks_number = bool(re.search(r'(กี่|เท่าไร|เท่าใด|ค่าของ|ผลลัพธ์|คำนวณ)', q_txt))
    asks_code = bool(re.search(r'(เขียนโค้ด|เขียนโปรแกรม|คำสั่ง|printf|scanf|if|for|while|do)', q_txt, re.IGNORECASE))
    has_digit = bool(re.search(r'\d', ans))
    has_code_syntax = bool(re.search(r'(#include|printf|scanf|int\s+|float\s+|char\s+|if\s*\(|for\s*\(|while\s*\(|do\s*\{|[;{}=%+\-*/<>])', ans, re.IGNORECASE))

    ref_text = f'{q_txt} {model_ans}'.strip()
    _, ref_dense = _normalize_compare_text(ref_text)
    gram_overlap = len(_char_ngrams(dense, 3) & _char_ngrams(ref_dense, 3)) if ref_dense else 0
    ascii_q = set(re.findall(r'[a-z0-9_]{2,}', ref_text.lower()))
    ascii_a = set(re.findall(r'[a-z0-9_]{2,}', ans.lower()))
    tok_overlap = len(ascii_q & ascii_a)

    model_hit_ratio = 1.0
    if model_ans:
        _, m_dense = _normalize_compare_text(model_ans)
        if m_dense:
            m_grams = _char_ngrams(m_dense, 3)
            a_grams = _char_ngrams(dense, 3)
            model_hit_ratio = (len(m_grams & a_grams) / max(1, len(m_grams)))

    if asks_code and has_code_syntax and len(dense) >= 8:
        status, ratio, fb = 'pass', 1.0, 'มีโครงสร้างโค้ด/คำสั่งสอดคล้องกับโจทย์'
    elif asks_number and has_digit and len(dense) >= 2:
        status, ratio, fb = 'pass', 1.0, 'ระบุคำตอบ/ผลลัพธ์เชิงตัวเลขสอดคล้องกับโจทย์'
    elif len(dense) >= 12 and (gram_overlap > 0 or tok_overlap > 0 or model_hit_ratio >= 0.15):
        if model_ans and model_hit_ratio < 0.08 and tok_overlap == 0:
            status, ratio, fb = 'partial', 0.7, 'อธิบายชัดเจน แต่ควรเสริมคำสำคัญให้ตรงแนวคำตอบมากขึ้น'
        else:
            status, ratio, fb = 'pass', 1.0, 'คำตอบครบถ้วนและสอดคล้องกับคำถาม'
    elif len(dense) >= 6:
        status, ratio, fb = 'partial', 0.65, 'คำตอบสั้นพอใช้ได้ แนะนำให้อธิบายรายละเอียดเพิ่มเติม'
    else:
        status, ratio, fb = 'warning', 0.3, 'คำตอบสั้นเกินไป แนะนำให้ขยายความให้ชัดเจนขึ้น'

    return _finish(status, round(max_pts * ratio, 2), fb)


def evaluate_qa_itemized_answers(activity, student, qa_answers_map, has_file=False):
    """
    ตรวจคำตอบแบบรายข้อ (textbox รายข้อ) และสรุปคะแนนประเมินเบื้องต้นให้ครูยืนยันอีกครั้ง
    """
    questions = activity.get_qa_questions_list()
    if not questions:
        combined_text = '\n'.join(str(v) for v in (qa_answers_map or {}).values() if str(v).strip())
        res = evaluate_student_submission_with_ai(
            activity, student, work_title='', work_text=combined_text, has_file=has_file
        )
        max_sc = float(activity.max_score or 5.0)
        if not combined_text.strip() and not has_file:
            p_sc = 0.0
        elif res['is_sufficient'] and res['is_relevant']:
            p_sc = max_sc
        else:
            p_sc = round(max_sc * 0.5, 1)
        res.update({
            'prelim_score': p_sc,
            'max_score': max_sc,
            'items': [],
            'qa_answers_list': [],
            'formatted_work_text': combined_text,
        })
        return res

    item_results = []
    qa_answers_list = []
    formatted_lines = []
    for q in questions:
        q_no = int(q['no'])
        ans_val = str((qa_answers_map or {}).get(q_no) or '').strip()
        qa_answers_list.append({'no': q_no, 'question': q['question'], 'answer': ans_val})
        if ans_val:
            formatted_lines.append(f'ข้อ {q_no}: {ans_val}')
        item_results.append(_score_single_qa_item(q, ans_val))

    formatted_work_text = '\n'.join(formatted_lines).strip()
    sim_info = check_submission_peer_similarity(activity, student, formatted_work_text)

    max_sc = float(activity.max_score or 5.0)
    raw_sum = sum(float(it['earned']) for it in item_results)
    sum_item_max = sum(float(it['max_points']) for it in item_results)
    if sum_item_max > 0 and abs(sum_item_max - max_sc) > 0.05:
        prelim_score = (raw_sum / sum_item_max) * max_sc
    else:
        prelim_score = raw_sum
    prelim_score = min(max_sc, max(0.0, prelim_score))
    if abs(prelim_score - round(prelim_score)) < 0.05:
        prelim_score = float(round(prelim_score))
    else:
        prelim_score = round(prelim_score, 1)

    pass_cnt = sum(1 for it in item_results if it['status'] == 'pass')
    empty_cnt = sum(1 for it in item_results if it['status'] == 'empty')
    warn_cnt = sum(1 for it in item_results if it['status'] == 'warning')
    is_sufficient = (empty_cnt == 0 and warn_cnt == 0)
    is_relevant = (warn_cnt < len(item_results))
    status = 'warning' if (empty_cnt > 0 or warn_cnt > 0 or sim_info['is_similar']) else 'pass'

    if empty_cnt > 0:
        ai_feedback = (
            f'ตรวจเบื้องต้น {len(item_results)} ข้อ (ครบ/ดี {pass_cnt} ข้อ, ยังไม่ได้ตอบ {empty_cnt} ข้อ) — '
            f'คะแนนประเมินเบื้องต้น {prelim_score:g}/{max_sc:g} (รอครูยืนยัน)'
        )
    elif warn_cnt > 0:
        ai_feedback = (
            f'ตรวจเบื้องต้น {len(item_results)} ข้อ (มี {warn_cnt} ข้อควรอธิบายเพิ่ม) — '
            f'คะแนนประเมินเบื้องต้น {prelim_score:g}/{max_sc:g} (รอครูยืนยัน)'
        )
    else:
        ai_feedback = (
            f'ตรวจเบื้องต้นครบทั้ง {len(item_results)} ข้อ (ตรงประเด็น {pass_cnt}/{len(item_results)} ข้อ) — '
            f'คะแนนประเมินเบื้องต้น {prelim_score:g}/{max_sc:g} (รอครูยืนยัน)'
        )

    return {
        'ok': True,
        'status': status,
        'is_sufficient': is_sufficient,
        'is_relevant': is_relevant,
        'ai_feedback': ai_feedback,
        'ai_engine': 'Smart Itemized Q&A Check',
        'is_similar': sim_info['is_similar'],
        'similarity_percent': sim_info['similarity_percent'],
        'similarity_score': sim_info['similarity_score'],
        'similarity_warning': sim_info['similarity_warning'],
        'prelim_score': prelim_score,
        'max_score': max_sc,
        'items': item_results,
        'qa_answers_list': qa_answers_list,
        'formatted_work_text': formatted_work_text,
    }


def get_valid_student_bingo_picks(room, student):
    """คืนรายการตัวเลขบนตาราง Bingo ของนักเรียนที่เลือกออกเลขได้ตามกติกา (ไม่ใช่มุม/กลาง และไม่ทำให้ตนเอง Bingo ทันที)"""
    card = BingoCard.objects.filter(room=room, student=student).first()
    if not card:
        return []
    valid = []
    seen = set()
    for num in card.get_grid_list():
        if num in seen:
            continue
        seen.add(num)
        ok, _ = validate_student_bingo_pick(room, student, num)
        if ok:
            valid.append(num)
    return sorted(valid)


def get_late_last_x_student_ids(room_code=None, target_date=None, last_x_count=5):
    """
    คืน set ของ student_id ที่ถือว่าเข้าสาย / เป็น X คนสุดท้ายของวัน (ใช้กรองใน ID LOTTO):
    - พิจารณาจาก ScoreLog ติดลบในหมวด attendance ในวันดังกล่าว หรือ AttendanceRecord ที่ status=late
    - หากยังไม่มีรายการบันทึกเข้าสาย จะดึง X คนสุดท้ายที่ลงทะเบียนในวันนั้น
    """
    tdate = target_date or timezone.localdate()
    tz = timezone.get_current_timezone()
    start_dt = timezone.make_aware(datetime.combine(tdate, time.min), tz)
    end_dt = start_dt + timedelta(days=1)

    rc = None
    if room_code and str(room_code).strip().lower() not in ('all', ''):
        rc = str(room_code).strip()
        if rc.isdigit():
            rc = rc.zfill(2)

    late_log_qs = ScoreLog.objects.filter(
        source_module='attendance',
        points__lt=0,
        created_at__range=(start_dt, end_dt),
    )
    if rc:
        late_log_qs = late_log_qs.filter(student__room_code=rc)
    late_ids = set(late_log_qs.values_list('student_id', flat=True))

    att_late_qs = AttendanceRecord.objects.filter(
        status=AttendanceRecord.STATUS_LATE,
        checked_at__range=(start_dt, end_dt),
    )
    if rc:
        att_late_qs = att_late_qs.filter(student__room_code=rc)
    late_ids.update(att_late_qs.values_list('student_id', flat=True))

    if late_ids:
        return late_ids

    # Fallback: X คนสุดท้ายที่เช็คชื่อหรือ Login ล่าสุดในวันนั้น
    x_n = max(1, min(50, int(last_x_count or 5)))
    time_map = {}
    rec_qs = AttendanceRecord.objects.filter(checked_at__range=(start_dt, end_dt))
    if rc:
        rec_qs = rec_qs.filter(student__room_code=rc)
    for sid, dt in rec_qs.values_list('student_id', 'checked_at'):
        if sid not in time_map or dt > time_map[sid]:
            time_map[sid] = dt

    sess_qs = UserSession.objects.filter(
        user__role=User.ROLE_STUDENT, is_active=True, last_active__range=(start_dt, end_dt)
    )
    if rc:
        sess_qs = sess_qs.filter(user__room_code=rc)
    for sid, dt in sess_qs.values_list('user_id', 'last_active'):
        if sid not in time_map or dt > time_map[sid]:
            time_map[sid] = dt

    ordered = sorted(time_map.items(), key=lambda kv: kv[1], reverse=True)
    return {sid for sid, _ in ordered[:x_n]}


def get_lotto_eligible_students_qs(session, override_filters=None):
    """คืน QuerySet นักเรียนที่มีสิทธิ์ถูกสุ่มใน ID LOTTO ตามห้อง กลุ่ม และ 4 ตัวกรองเพิ่มเติม"""
    ov = override_filters or {}
    sess_yr = (getattr(session, 'academic_year', '') or get_current_academic_year()).strip()
    cand_qs = User.objects.filter(role=User.ROLE_STUDENT, academic_year=sess_yr, is_active=True)

    rc = None
    if session.classroom_id and session.classroom.code:
        rc = session.classroom.code
        cand_qs = cand_qs.filter(room_code=rc)
    if session.group_filter:
        cand_qs = cand_qs.filter(group_name__iexact=session.group_filter)

    removed_ids = session.results.filter(removed=True).values_list('student_id', flat=True)
    cand_qs = cand_qs.exclude(id__in=removed_ids)
    if session.only_never_picked_in_session:
        picked_ids = session.results.values_list('student_id', flat=True)
        cand_qs = cand_qs.exclude(id__in=picked_ids)

    f_sub = ov.get('filter_submitted_activity', session.filter_submitted_activity)
    f_act_id = ov.get('filter_activity_id', session.filter_activity_id)
    f_excl_last_x = ov.get('filter_exclude_last_x', session.filter_exclude_last_x)
    f_last_x = ov.get('filter_last_x_count', session.filter_last_x_count or 5)
    f_mat = ov.get('filter_material_checked', session.filter_material_checked)
    f_pres = ov.get('filter_presented_activity', session.filter_presented_activity)
    f_date = ov.get('filter_check_date', session.filter_check_date) or timezone.localdate()

    if f_sub:
        sub_qs = ActivitySubmission.objects.all()
        if f_act_id and str(f_act_id).isdigit():
            sub_qs = sub_qs.filter(activity_id=int(f_act_id))
        cand_qs = cand_qs.filter(id__in=sub_qs.values_list('student_id', flat=True))

    if f_excl_last_x:
        late_ids = get_late_last_x_student_ids(room_code=rc, target_date=f_date, last_x_count=f_last_x)
        if late_ids:
            cand_qs = cand_qs.exclude(id__in=late_ids)

    if f_mat:
        checked_ids = StudentMaterialCheck.objects.filter(
            check_date=f_date, has_book=True, has_notebook=True
        ).values_list('student_id', flat=True)
        cand_qs = cand_qs.filter(id__in=checked_ids)

    if f_pres:
        pres_qs = ActivityPresentationDraw.objects.filter(is_removed=False)
        if f_act_id and str(f_act_id).isdigit():
            pres_qs = pres_qs.filter(activity_id=int(f_act_id))
        cand_qs = cand_qs.filter(id__in=pres_qs.values_list('student_id', flat=True))

    return cand_qs


# =============================================================================
# 13. ลบกิจกรรมเรียงลำดับพร้อมคำนวณคะแนนใหม่ & ระดับถ้วยรางวัลตามช่วงคะแนน (%)
# =============================================================================
@transaction.atomic
def delete_sorting_activity_and_recalculate(activity):
    """ลบกิจกรรมเรียงลำดับ พร้อมหัก/ลบ ScoreLog ที่มาจากกิจกรรมนี้ออกและคำนวณคะแนนนักเรียนใหม่"""
    if activity is None:
        return 0, 0
    act_id = activity.id
    act_title = activity.title or ''
    matched_logs_qs = ScoreLog.objects.filter(source_module='sorting').filter(
        Q(reason__contains=f'[SORT_ACT:{act_id}]')
        | (Q(reason__contains=f'({act_title} ') | Q(reason__contains=f'({act_title}·') | Q(reason__contains=f'({act_title})'))
    ).select_related('score_period')

    matched_logs = list(matched_logs_qs)
    for log in matched_logs:
        if log.score_period_id and log.score_period.is_finalized:
            raise ValueError(f'ไม่สามารถลบกิจกรรม "{act_title}" ได้ เนื่องจากคะแนนบางส่วนอยู่ในช่วงคะแนนที่สรุปล็อกไว้แล้ว')

    affected_sids = {log.student_id for log in matched_logs}
    affected_sids.update(
        SortingScore.objects.filter(activity=activity).values_list('student_id', flat=True)
    )

    deleted_logs_count = len(matched_logs)
    if matched_logs:
        ScoreLog.objects.filter(pk__in=[l.id for l in matched_logs]).delete()

    activity.delete()

    recalculated_count = 0
    if affected_sids:
        for st in User.objects.filter(pk__in=affected_sids):
            st.recalculate_total_score()
            recalculated_count += 1
    return deleted_logs_count, recalculated_count


def _find_bingo_room_score_logs(room, scope='all'):
    """ค้นหา ScoreLog ทั้งหมดที่มาจากห้องเกม Bingo นี้ (กรองตามห้องได้)"""
    room_id = room.id
    room_title = room.title or ''
    room_yr = room.academic_year
    room_sem = room.semester

    base_qs = ScoreLog.objects.filter(
        source_module='bingo',
        academic_year=room_yr,
    ).filter(Q(semester=room_sem) | Q(semester=''))

    norm_scope = normalize_bingo_room_filter(scope)
    winners_qs = BingoWinner.objects.filter(room=room)
    if norm_scope != 'all':
        base_qs = base_qs.filter(student__room_code=norm_scope)
        winners_qs = winners_qs.filter(room_code=norm_scope)

    tagged_q = Q(reason__contains=f'[BINGO_ROOM:{room_id}]')
    has_dup_title = BingoRoom.objects.filter(
        academic_year=room_yr,
        semester=room_sem,
        title=room_title,
    ).exclude(pk=room_id).exists()

    winners = list(winners_qs)
    legacy_q = Q(pk__in=[])
    if room_title:
        untagged_base = ~Q(reason__contains='[BINGO_ROOM:') & Q(reason__startswith=f'ชนะเกม Bingo "{room_title}"')
        if not has_dup_title:
            legacy_q = untagged_base
        elif winners:
            win_cond = Q()
            for w in winners:
                if w.won_at:
                    win_cond |= Q(
                        student_id=w.student_id,
                        created_at__gte=w.won_at - timedelta(minutes=10),
                        created_at__lte=w.won_at + timedelta(minutes=10),
                    )
                else:
                    win_cond |= Q(student_id=w.student_id)
            legacy_q = untagged_base & win_cond

    return list(base_qs.filter(tagged_q | legacy_q).select_related('score_period')), winners


@transaction.atomic
def revoke_bingo_room_scores(room, scope='all'):
    """ลบ ScoreLog ของผู้ชนะเกม Bingo ในห้อง/ขอบเขตที่ระบุและคำนวณคะแนนนักเรียนใหม่"""
    if room is None:
        return 0, 0
    matched_logs, winners = _find_bingo_room_score_logs(room, scope=scope)
    for log in matched_logs:
        if log.score_period_id and log.score_period.is_finalized:
            raise ValueError(
                f'ไม่สามารถหักคะแนนห้องเกม Bingo "{room.title}" ได้ เนื่องจากคะแนนบางส่วนอยู่ในช่วงคะแนนที่สรุปล็อกไว้แล้ว'
            )

    affected_sids = {log.student_id for log in matched_logs}
    affected_sids.update(w.student_id for w in winners)

    deleted_logs_count = len(matched_logs)
    if matched_logs:
        ScoreLog.objects.filter(pk__in=[l.id for l in matched_logs]).delete()

    recalculated_count = 0
    if affected_sids:
        for st in User.objects.filter(pk__in=affected_sids):
            st.recalculate_total_score()
            recalculated_count += 1
    return deleted_logs_count, recalculated_count


@transaction.atomic
def delete_bingo_room_and_recalculate(room):
    """ลบห้องเกม Bingo พร้อมหัก/ลบ ScoreLog ที่มาจากห้องนี้ออกและคำนวณคะแนนนักเรียนใหม่"""
    if room is None:
        return 0, 0
    matched_logs, winners = _find_bingo_room_score_logs(room, scope='all')
    for log in matched_logs:
        if log.score_period_id and log.score_period.is_finalized:
            raise ValueError(
                f'ไม่สามารถลบห้องเกม Bingo "{room.title}" ได้ เนื่องจากคะแนนบางส่วนอยู่ในช่วงคะแนนที่สรุปล็อกไว้แล้ว'
            )

    affected_sids = {log.student_id for log in matched_logs}
    affected_sids.update(w.student_id for w in winners)

    deleted_logs_count = len(matched_logs)
    if matched_logs:
        ScoreLog.objects.filter(pk__in=[l.id for l in matched_logs]).delete()

    room.delete()

    recalculated_count = 0
    if affected_sids:
        for st in User.objects.filter(pk__in=affected_sids):
            st.recalculate_total_score()
            recalculated_count += 1
    return deleted_logs_count, recalculated_count


@transaction.atomic
def delete_attendance_session_and_recalculate(sess):
    """ลบประวัติการเช็คชื่อ พร้อมลบคะแนนเช็คชื่อ คะแนนหนังสือ/สมุด และคะแนนที่ให้ในรอบนั้นทั้งหมด แล้วคำนวณคะแนนรวมใหม่"""
    if sess is None:
        return 0, 0
    ts_candidates = [dt for dt in (sess.summarized_at, sess.opened_at, sess.created_at) if dt]
    ref_dt = max(ts_candidates) if ts_candidates else None
    sess_date = (
        timezone.localtime(ref_dt).date()
        if (ref_dt and timezone.is_aware(ref_dt))
        else (ref_dt.date() if ref_dt else timezone.localdate())
    )
    tz = timezone.get_current_timezone()
    day_start = timezone.make_aware(datetime.combine(sess_date, datetime.min.time()), tz)
    day_end = day_start + timedelta(days=1)

    other_same_day_exists = (
        AttendanceSession.objects.filter(classroom=sess.classroom)
        .exclude(pk=sess.pk)
        .filter(
            Q(summarized_at__gte=day_start, summarized_at__lt=day_end)
            | Q(opened_at__gte=day_start, opened_at__lt=day_end)
            | Q(created_at__gte=day_start, created_at__lt=day_end)
        )
        .exists()
    )

    mat_qs = StudentMaterialCheck.objects.filter(session=sess)
    if not other_same_day_exists:
        mat_qs = StudentMaterialCheck.objects.filter(
            Q(session=sess)
            | Q(classroom=sess.classroom, check_date=sess_date, session__isnull=True)
        )
    mat_checks = list(mat_qs)
    mat_log_ids = set()
    for m in mat_checks:
        if m.book_score_log_id:
            mat_log_ids.add(m.book_score_log_id)
        if m.notebook_score_log_id:
            mat_log_ids.add(m.notebook_score_log_id)

    legacy_log_ids = set()
    for rec in sess.records.all():
        rec_dt = rec.checked_at or sess.created_at
        cand_qs = ScoreLog.objects.filter(
            student_id=rec.student_id,
            attendance_session__isnull=True,
            source_module='attendance',
            reason__startswith=f'เช็คชื่อคาบ "{sess.title}"',
        )
        if rec_dt:
            cand_qs = cand_qs.filter(
                created_at__gte=rec_dt - timedelta(minutes=10),
                created_at__lte=rec_dt + timedelta(minutes=10),
            )
        legacy_log_ids.update(cand_qs.values_list('id', flat=True))

    if not other_same_day_exists:
        batch_prefix = f'ATT{sess.classroom.code}_{sess_date.strftime("%Y%m%d")}_'
        legacy_log_ids.update(
            ScoreLog.objects.filter(
                attendance_session__isnull=True,
                source_module='attendance',
                reason__contains=f'[BATCH:{batch_prefix}',
            ).values_list('id', flat=True)
        )

    log_filter = Q(attendance_session=sess)
    if mat_log_ids or legacy_log_ids:
        log_filter |= Q(pk__in=(mat_log_ids | legacy_log_ids))

    matched_logs = list(ScoreLog.objects.filter(log_filter).select_related('score_period'))
    for log in matched_logs:
        if log.score_period_id and log.score_period.is_finalized:
            raise ValueError(
                'ไม่สามารถลบประวัติการเช็คชื่อนี้ได้ เนื่องจากคะแนนบางส่วนอยู่ในช่วงคะแนนที่สรุปและล็อกไว้แล้ว'
            )

    affected_sids = {log.student_id for log in matched_logs}
    affected_sids.update(m.student_id for m in mat_checks)
    affected_sids.update(sess.records.values_list('student_id', flat=True))

    deleted_logs_count = len(matched_logs)
    if matched_logs:
        ScoreLog.objects.filter(pk__in=[l.id for l in matched_logs]).delete()
    if mat_checks:
        StudentMaterialCheck.objects.filter(pk__in=[m.id for m in mat_checks]).delete()

    sess.delete()

    recalculated_count = 0
    if affected_sids:
        for st in User.objects.filter(pk__in=affected_sids):
            st.recalculate_total_score()
            recalculated_count += 1
    return deleted_logs_count, recalculated_count


DEFAULT_SCORE_RANK_TIERS = [
    {'order_no': 1, 'code': 'member', 'name': 'Member', 'operator': 'gte', 'min_percent': 0.0, 'color_hex': '#64748b', 'default_icon_path': '/static/ranks/trophy_member.png'},
    {'order_no': 2, 'code': 'bronze', 'name': 'Bronze', 'operator': 'gt', 'min_percent': 20.0, 'color_hex': '#c2410c', 'default_icon_path': '/static/ranks/trophy_bronze.png'},
    {'order_no': 3, 'code': 'silver', 'name': 'Silver', 'operator': 'gt', 'min_percent': 40.0, 'color_hex': '#475569', 'default_icon_path': '/static/ranks/trophy_silver.png'},
    {'order_no': 4, 'code': 'gold', 'name': 'Gold', 'operator': 'gt', 'min_percent': 50.0, 'color_hex': '#ca8a04', 'default_icon_path': '/static/ranks/trophy_gold.png'},
    {'order_no': 5, 'code': 'platinum', 'name': 'Platinum', 'operator': 'gt', 'min_percent': 70.0, 'color_hex': '#0891b2', 'default_icon_path': '/static/ranks/trophy_platinum.png'},
    {'order_no': 6, 'code': 'diamond', 'name': 'Diamond', 'operator': 'gt', 'min_percent': 80.0, 'color_hex': '#2563eb', 'default_icon_path': '/static/ranks/trophy_diamond.png'},
    {'order_no': 7, 'code': 'crown', 'name': 'Crown', 'operator': 'gte', 'min_percent': 95.0, 'color_hex': '#d97706', 'default_icon_path': '/static/ranks/trophy_crown.png'},
]


def ensure_default_score_rank_tiers(reset=False):
    """สร้างหรือรีเซ็ตระดับถ้วยรางวัลเริ่มต้นทั้ง 7 ระดับ (Member, Bronze, Silver, Gold, Platinum, Diamond, Crown)"""
    if not reset and ScoreRankTier.objects.exists():
        return list(ScoreRankTier.objects.order_by('order_no', 'min_percent', 'id'))
    tiers = []
    for item in DEFAULT_SCORE_RANK_TIERS:
        obj, created = ScoreRankTier.objects.get_or_create(code=item['code'], defaults=item)
        if reset and not created:
            for k, v in item.items():
                setattr(obj, k, v)
            if obj.custom_icon:
                obj.custom_icon.delete(save=False)
                obj.custom_icon = None
            obj.save()
        tiers.append(obj)
    return list(ScoreRankTier.objects.order_by('order_no', 'min_percent', 'id'))


def resolve_score_rank(percent_val, tiers=None):
    """คืน ScoreRankTier ที่ตรงกับค่าเปอร์เซ็นต์ (ประเมินจากระดับสูงสุดลงมา)"""
    if tiers is None:
        tiers = ensure_default_score_rank_tiers()
    if not tiers:
        return None
    p = max(0.0, min(100.0, float(percent_val or 0.0)))
    ordered_desc = sorted(
        tiers,
        key=lambda t: (float(t.min_percent or 0.0), 1 if t.operator == ScoreRankTier.OP_GT else 0, int(t.order_no or 0)),
        reverse=True,
    )
    for tier in ordered_desc:
        if tier.matches(p):
            return tier
    ordered_asc = sorted(tiers, key=lambda t: (float(t.min_percent or 0.0), int(t.order_no or 0)))
    return ordered_asc[0]


def compute_student_rank_overview(student, periods=None, tiers=None):
    """คำนวณระดับถ้วยรางวัลของนักเรียนโดยรวมทั้ง 2 ช่วงคะแนน (คิดเป็น % เต็ม 100%) และแยกรายช่วง"""
    if tiers is None:
        tiers = ensure_default_score_rank_tiers()
    if periods is None:
        st_yr = (getattr(student, 'academic_year', '') or get_current_academic_year()).strip()
        cur_sem = get_current_semester()
        periods = list(ScorePeriod.objects.filter(academic_year=st_yr, semester=cur_sem).order_by('order_no', 'id'))
    tiers_asc = sorted(tiers, key=lambda t: (float(t.min_percent or 0.0), int(t.order_no or 0)))

    def _find_next_tier(cur_tier):
        if not cur_tier:
            return tiers_asc[0] if tiers_asc else None
        for t in tiers_asc:
            if float(t.min_percent or 0.0) > float(cur_tier.min_percent or 0.0):
                return t
        return None

    period_entries = []
    overall_score = 0.0
    overall_max = 0.0
    for p in periods:
        p_stats = compute_student_period_scores(
            p,
            ScoreLog.objects.filter(student=student, score_period=p),
            student_ids=[student.id],
        ).get(
            student.id, {'raw_activity': 0.0, 'activity': 0.0, 'plus': 0.0, 'minus': 0.0, 'net': 0.0}
        )
        net_pts = float(p_stats['net'] or 0.0)
        p_max = get_effective_period_max_score(p)
        pct = round(max(0.0, min(100.0, (net_pts / p_max) * 100.0)), 2) if p_max > 0 else 0.0
        p_rank = resolve_score_rank(pct, tiers)
        period_entries.append({
            'period': p,
            'raw_activity_pts': round(p_stats['raw_activity'], 2),
            'activity_pts': round(p_stats['activity'], 2),
            'plus_pts': round(p_stats['plus'], 2),
            'minus_pts': round(p_stats['minus'], 2),
            'net_pts': round(net_pts, 2),
            'raw_net_pts': round(float(p_stats.get('raw_net', net_pts)), 2),
            'was_capped': bool(p_stats.get('was_capped')),
            'max_score': p_max,
            'percent': pct,
            'rank': p_rank,
            'next_rank': _find_next_tier(p_rank),
        })
        overall_score += net_pts
        overall_max += p_max

    overall_score = round(overall_score, 2)
    if overall_max > 0:
        overall_percent = round(max(0.0, min(100.0, (overall_score / overall_max) * 100.0)), 2)
    else:
        overall_percent = round(max(0.0, min(100.0, float(student.total_score or 0.0))), 2)

    overall_rank = resolve_score_rank(overall_percent, tiers)
    next_rank = _find_next_tier(overall_rank)
    held_tier_ids = {e['rank'].id for e in period_entries if e.get('rank')}
    if overall_rank:
        held_tier_ids.add(overall_rank.id)

    return {
        'overall_score': overall_score,
        'overall_max': round(overall_max, 2),
        'overall_percent': overall_percent,
        'overall_rank': overall_rank,
        'next_rank': next_rank,
        'period_entries': period_entries,
        'tiers': tiers_asc,
        'held_tier_ids': list(held_tier_ids),
    }


def build_room_period_stats_tabs(student, room_code, periods=None, tiers=None):
    """สร้างข้อมูลสถิติคะแนนแยกตามช่วงคะแนน เรียงจากคะแนนมากไปน้อย โดยไม่เปิดเผยชื่อของเพื่อนร่วมห้อง"""
    if tiers is None:
        tiers = ensure_default_score_rank_tiers()
    st_yr = (getattr(student, 'academic_year', '') or get_current_academic_year()).strip()
    if periods is None:
        periods = list(ScorePeriod.objects.filter(academic_year=st_yr, semester=get_current_semester()).order_by('order_no', 'id'))

    students = list(User.objects.filter(role=User.ROLE_STUDENT, academic_year=st_yr, room_code=room_code, is_active=True))
    student_id_list = [st.id for st in students]
    tabs = []
    for p in periods:
        p_map = compute_student_period_scores(
            p,
            ScoreLog.objects.filter(score_period=p, student__room_code=room_code),
            student_ids=student_id_list,
        )
        p_max = get_effective_period_max_score(p)
        raw_rows = []
        for st in students:
            st_stats = p_map.get(st.id, {'activity': 0.0, 'plus': 0.0, 'minus': 0.0, 'net': 0.0})
            net_pts = round(float(st_stats.get('net') or 0.0), 2)
            pct = round(max(0.0, min(100.0, (net_pts / p_max) * 100.0)), 2) if p_max > 0 else 0.0
            rank_tier = resolve_score_rank(pct, tiers)
            raw_rows.append({
                'student': st,
                'is_me': (st.id == student.id),
                'activity_pts': round(float(st_stats.get('activity') or 0.0), 2),
                'plus_pts': round(float(st_stats.get('plus') or 0.0), 2),
                'minus_pts': round(float(st_stats.get('minus') or 0.0), 2),
                'net_pts': net_pts,
                'percent': pct,
                'rank': rank_tier,
                'class_number': st.class_number or 9999,
                'student_id': st.student_id or '',
            })

        raw_rows.sort(key=lambda r: (-r['net_pts'], r['class_number'], r['student_id']))
        prev_score = None
        cur_rank = 0
        my_row = None
        for idx, row in enumerate(raw_rows, start=1):
            if prev_score is None or abs(row['net_pts'] - prev_score) > 1e-6:
                cur_rank = idx
                prev_score = row['net_pts']
            row['rank_no'] = cur_rank
            if row['is_me']:
                my_row = row

        period_logs = list(student.score_logs.filter(score_period=p).select_related('rule', 'score_period'))
        tabs.append({
            'period': p,
            'max_score': p_max,
            'rows': raw_rows,
            'my_row': my_row,
            'total_students': len(raw_rows),
            'period_logs': period_logs,
        })
    return tabs


def get_user_ui_preferences(user):
    """ดึงการตั้งค่าการใช้งานล่าสุดของผู้ใช้จาก UserProfile (บันทึกถาวรในฐานข้อมูล)"""
    if not user or not getattr(user, 'is_authenticated', False):
        return {'sidebar_open': {}}
    profile = getattr(user, 'profile_record', None)
    if profile is None:
        profile, _ = UserProfile.objects.get_or_create(user=user)
    return profile.get_ui_preferences()


def save_user_ui_preferences(user, updates):
    """อัปเดตและบันทึกการตั้งค่าการใช้งานล่าสุดของผู้ใช้ลง UserProfile"""
    if not user or not getattr(user, 'is_authenticated', False):
        return {'sidebar_open': {}}
    profile, _ = UserProfile.objects.get_or_create(user=user)
    return profile.update_ui_preferences(updates)


# =============================================================================
# 14. ระบบปีการศึกษา, การคัดลอกขึ้นปีใหม่, รีเซ็ตเกม, การตรวจสอบ/อัปโหลด Google Drive และเมนูไฟล์ข้อมูล
# =============================================================================
def get_current_academic_year():
    """คืนค่าปีการศึกษาปัจจุบันจาก SystemSetting"""
    return (SystemSetting.get().current_academic_year or '2569').strip() or '2569'


def get_current_semester():
    """คืนค่าภาคเรียนปัจจุบัน ('1' = CLANG, '2' = COMSC4)"""
    sem = (SystemSetting.get().current_semester or '2').strip()
    return sem if sem in ('1', '2') else '2'


def is_student_allowed_in_current_semester(student):
    """ตรวจสอบว่าห้องเรียนของนักเรียนได้รับอนุญาตให้เข้าใช้งานในภาคเรียนปัจจุบันหรือไม่"""
    setting = SystemSetting.get()
    cur_sem = (setting.current_semester or '2').strip() or '2'
    rc = getattr(student, 'room_code', '') or ''
    if setting.is_room_allowed_for_semester(rc, semester=cur_sem):
        return True, ''
    course = setting.get_effective_course_name(cur_sem)
    return False, (
        f'ห้องเรียนของคุณ ({student.room_display}) ไม่ได้เปิดให้เข้าใช้งานในภาคเรียนที่ {cur_sem} ({course}) '
        f'กรุณาติดต่อผู้ดูแลระบบหรือครูผู้สอน'
    )


def ensure_academic_year_exists(year=None, make_current=False, created_by=None):
    """รับรองว่ามีข้อมูล AcademicYear สำหรับปีการศึกษานี้ในฐานข้อมูล"""
    yr = (year or get_current_academic_year()).strip() or '2569'
    ay, created = AcademicYear.objects.get_or_create(
        year=yr,
        defaults={
            'title': f'ปีการศึกษา {yr}',
            'is_current': bool(make_current or (yr == get_current_academic_year())),
            'created_by': created_by,
        },
    )
    if make_current:
        AcademicYear.objects.exclude(pk=ay.pk).update(is_current=False)
        if not ay.is_current:
            ay.is_current = True
            ay.save(update_fields=['is_current'])
    return ay


def get_active_students_qs(academic_year=None, **extra_filters):
    """คืน QuerySet นักเรียนที่กำลังใช้งานในปีการศึกษาที่ระบุ (ค่าเริ่มต้นคือปีการศึกษาปัจจุบัน)"""
    yr = (academic_year or get_current_academic_year()).strip()
    return User.objects.filter(
        role=User.ROLE_STUDENT,
        academic_year=yr,
        is_active=True,
        **extra_filters,
    )


def generate_unique_student_username(student_id, academic_year):
    """สร้าง username ที่ไม่ซ้ำกัน แม้เลขประจำตัวนักเรียนจะซ้ำกับปีการศึกษาที่ผ่านมา"""
    sid = re.sub(r'[^0-9A-Za-z_]', '', str(student_id or '').strip())
    yr = re.sub(r'[^0-9A-Za-z_]', '', str(academic_year or '').strip())
    base = f's{sid}' if not User.objects.filter(username=f's{sid}').exists() else f's{sid}_{yr}'
    cand = base[:100]
    idx = 2
    while User.objects.filter(username=cand).exists():
        suffix = f'_{idx}'
        cand = f'{base[:100 - len(suffix)]}{suffix}'
        idx += 1
    return cand


def _clone_field_file(field_file):
    """คัดลอกไฟล์แนบจาก model เดิมเป็น ContentFile อิสระ (ไม่ผูกพาธเดียวกัน)"""
    if not field_file or not getattr(field_file, 'name', ''):
        return None, None
    try:
        field_file.open('rb')
        data = field_file.read()
        field_file.close()
        return os.path.basename(field_file.name) or 'copied_file', ContentFile(data)
    except Exception:
        return None, None


def reset_all_games_for_academic_year(target_year, deactivate_previous=True, created_by=None):
    """
    รีเซ็ตเกมทั้งหมด (DSBasicSorting, Bingo, ID LOTTO) สำหรับปีการศึกษาใหม่:
    - ปิด/ยุติเกมจากปีก่อนหน้า (คงสถิติประวัติปีเดิมไว้ในฐานข้อมูล)
    - ล้างรอบเกม/สถิติค้างของปีเป้าหมาย และสร้างกิจกรรมฝึกเรียงลำดับเริ่มต้นที่สะอาดให้ทันที
    """
    yr = (target_year or get_current_academic_year()).strip()
    if not yr:
        raise ValueError('กรุณาระบุปีการศึกษา')

    with transaction.atomic():
        if deactivate_previous:
            SortingActivity.objects.exclude(academic_year=yr).update(is_active=False, is_exam_mode=False)
            BingoRoom.objects.exclude(academic_year=yr).update(
                status=BingoRoom.STATUS_CLOSED,
                active_picker_student=None,
                active_picker_room_code='',
                active_picker_accepted=False,
            )
            LottoSession.objects.exclude(academic_year=yr).update(is_open=False)

        SortingActivity.objects.filter(academic_year=yr).delete()
        BingoRoom.objects.filter(academic_year=yr).delete()
        LottoSession.objects.filter(academic_year=yr).delete()

        SortingActivity.objects.create(
            title=f'DSBasicSorting — กิจกรรมฝึกเรียงลำดับข้อมูล (ปีการศึกษา {yr})',
            academic_year=yr,
            dataset='12, 5, 9, 1, 15, 8, 3',
            unit_count=7,
            mode=SortingActivity.MODE_BUBBLE_ASC,
            time_limit=180,
            is_active=True,
            is_exam_mode=False,
            top_x_reward=5,
            session_no=1,
            broadcast_seq=0,
            created_by=created_by,
        )
        AcademicYear.objects.filter(year=yr).update(games_reset_at=timezone.now())


@transaction.atomic
def create_new_academic_year(new_year, source_year='', title='', created_by=None):
    """
    สร้างปีการศึกษาใหม่อย่างเป็นทางการ:
    - ห้ามซ้ำกับปีที่สร้างไว้แล้ว
    - พักบัญชีนักเรียนปีเก่า (คงประวัติคะแนน/ผลงานเก่าไว้ทั้งหมด เพื่อรองรับอัปโหลดรายชื่อใหม่ที่รหัสอาจซ้ำกับปีเก่า)
    - เตรียมช่วงคะแนนใหม่ที่ยังไม่สรุปล็อก และรีเซ็ตเกมทั้งหมด
    """
    yr = (new_year or '').strip()[:20]
    if not yr:
        raise ValueError('กรุณาระบุปีการศึกษาใหม่ (เช่น 2570)')
    if AcademicYear.objects.filter(year=yr).exists():
        raise ValueError(f'ปีการศึกษา {yr} ถูกสร้างไว้ในระบบแล้ว กรุณาสลับไปใช้งานหรือระบุปีการศึกษาอื่น')

    prev_yr = (source_year or get_current_academic_year()).strip()[:20]
    if prev_yr and prev_yr != yr:
        ensure_academic_year_exists(prev_yr)

    # พักสถานะ active ของนักเรียนปีก่อนหน้า เพื่อให้ปีใหม่เริ่มจากรายชื่อที่อัปโหลดเข้ามาใหม่
    User.objects.filter(role=User.ROLE_STUDENT).exclude(academic_year=yr).update(
        is_active=False, current_session_key='', current_device_info=''
    )
    UserSession.objects.filter(user__role=User.ROLE_STUDENT, is_active=True).exclude(
        user__academic_year=yr
    ).update(is_active=False)

    AcademicYear.objects.update(is_current=False)
    ay = AcademicYear.objects.create(
        year=yr,
        title=(title or f'ปีการศึกษา {yr}').strip()[:120],
        is_current=True,
        copied_from_year=prev_yr if prev_yr != yr else '',
        games_reset_at=timezone.now(),
        created_by=created_by,
    )

    setting = SystemSetting.get()
    setting.current_academic_year = yr
    setting.save(update_fields=['current_academic_year', 'updated_at'])

    # เตรียมช่วงคะแนนใหม่ของปีนี้ (อ้างอิงโครงสร้างชื่อและคะแนนเต็มจากปีที่ผ่านมา หรือสร้าง 2 ช่วงมาตรฐาน)
    src_periods = list(ScorePeriod.objects.filter(academic_year=prev_yr).order_by('semester', 'order_no', 'id')) if prev_yr else []
    if src_periods:
        for sp in src_periods:
            ScorePeriod.objects.create(
                name=sp.name,
                academic_year=yr,
                semester=(sp.semester or '2'),
                order_no=sp.order_no,
                max_score=sp.max_score,
                score_calc_mode=sp.score_calc_mode,
                note=sp.note,
                is_finalized=False,
            )
    else:
        cur_sem_new = get_current_semester()
        ScorePeriod.objects.create(
            name='ช่วงคะแนนที่ 1 (ก่อนกลางภาค)',
            academic_year=yr,
            semester=cur_sem_new,
            order_no=1,
            max_score=20.0,
            is_finalized=False,
        )
        ScorePeriod.objects.create(
            name='ช่วงคะแนนที่ 2 (หลังกลางภาค)',
            academic_year=yr,
            semester=cur_sem_new,
            order_no=2,
            max_score=20.0,
            is_finalized=False,
        )

    reset_all_games_for_academic_year(yr, deactivate_previous=True, created_by=created_by)
    return ay


@transaction.atomic
def copy_lessons_and_activities_to_academic_year(
    source_year,
    target_year,
    lesson_ids=None,
    activity_ids=None,
    target_period_id=None,
    allow_duplicate=False,
    created_by=None,
):
    """คัดลอกบทเรียนและกิจกรรมจากปีการศึกษาที่ผ่านมาเข้าสู่ปีการศึกษาเป้าหมาย (ไม่คัดลอกผลงาน/คะแนนนักเรียน)"""
    src_yr = (source_year or '').strip()
    tgt_yr = (target_year or '').strip()
    if not src_yr or not tgt_yr:
        raise ValueError('กรุณาระบุปีการศึกษาต้นทางและปลายทางให้ครบถ้วน')
    if src_yr == tgt_yr:
        raise ValueError('ปีการศึกษาต้นทางและปลายทางต้องเป็นคนละปีกัน')
    if not AcademicYear.objects.filter(year=tgt_yr).exists():
        raise ValueError(f'ไม่พบปีการศึกษา {tgt_yr} กรุณากดสร้างปีการศึกษาใหม่ก่อน')

    lessons_copied = 0
    lessons_skipped = 0
    activities_copied = 0
    activities_skipped = 0
    created_lesson_ids = []
    created_activity_ids = []

    if lesson_ids is None:
        lessons_qs = LessonContent.objects.filter(academic_year=src_yr).order_by('unit_number', 'id')
    else:
        clean_lids = [int(x) for x in lesson_ids if str(x).isdigit()]
        lessons_qs = (
            LessonContent.objects.filter(academic_year=src_yr, pk__in=clean_lids).order_by('unit_number', 'id')
            if clean_lids else LessonContent.objects.none()
        )

    lesson_map = {
        existing_l.copied_from_id: existing_l
        for existing_l in LessonContent.objects.filter(academic_year=tgt_yr, copied_from__isnull=False)
    }

    for orig in lessons_qs:
        if not allow_duplicate and LessonContent.objects.filter(academic_year=tgt_yr, copied_from=orig).exists():
            lessons_skipped += 1
            continue
        new_lesson = LessonContent(
            title=orig.title,
            academic_year=tgt_yr,
            semester=getattr(orig, 'semester', '') or get_current_semester(),
            unit_number=orig.unit_number,
            summary=orig.summary,
            content_html=orig.content_html,
            interactive_module=orig.interactive_module,
            pdf_display_mode=orig.pdf_display_mode,
            video_url=orig.video_url,
            is_published=orig.is_published,
            copied_from=orig,
            created_by=created_by or orig.created_by,
        )
        att_name, att_cf = _clone_field_file(orig.attachment)
        if att_name and att_cf:
            new_lesson.attachment.save(att_name, att_cf, save=False)
        pdf_name, pdf_cf = _clone_field_file(orig.document_pdf)
        if pdf_name and pdf_cf:
            new_lesson.document_pdf.save(pdf_name, pdf_cf, save=False)
        new_lesson.save()
        lesson_map[orig.id] = new_lesson
        lessons_copied += 1
        created_lesson_ids.append(new_lesson.id)

    if created_lesson_ids:
        for sem_val in ('1', '2'):
            renumber_lessons_units(tgt_yr, semester=sem_val)

    cur_sem = get_current_semester()
    all_tgt_periods = list(ScorePeriod.objects.filter(academic_year=tgt_yr).order_by('semester', 'order_no', 'id'))
    periods_by_sem_order = {}
    periods_by_sem_name = {}
    first_period_by_sem = {}
    for p in all_tgt_periods:
        p_sem = (p.semester or '').strip() or cur_sem
        periods_by_sem_order.setdefault((p_sem, p.order_no), p)
        periods_by_sem_name.setdefault((p_sem, p.name), p)
        first_period_by_sem.setdefault(p_sem, p)
    explicit_period = None
    if target_period_id and str(target_period_id).isdigit():
        explicit_period = ScorePeriod.objects.filter(pk=int(target_period_id), academic_year=tgt_yr).first()

    if activity_ids is None:
        acts_qs = LearningActivity.objects.filter(academic_year=src_yr).select_related('score_period').order_by('order_no', 'id')
    else:
        clean_aids = [int(x) for x in activity_ids if str(x).isdigit()]
        acts_qs = (
            LearningActivity.objects.filter(academic_year=src_yr, pk__in=clean_aids)
            .select_related('score_period')
            .order_by('order_no', 'id')
            if clean_aids else LearningActivity.objects.none()
        )

    for orig_act in acts_qs:
        if not allow_duplicate and LearningActivity.objects.filter(academic_year=tgt_yr, copied_from=orig_act).exists():
            activities_skipped += 1
            continue
        orig_sem = (getattr(orig_act, 'semester', '') or '').strip() or (
            getattr(orig_act.score_period, 'semester', '') if orig_act.score_period else cur_sem
        ) or cur_sem
        if explicit_period:
            mapped_period = explicit_period
            next_ord = (
                LearningActivity.objects.filter(academic_year=tgt_yr, score_period=mapped_period).aggregate(m=Max('order_no'))['m'] or 0
            ) + 1
        else:
            mapped_period = None
            if orig_act.score_period:
                mapped_period = (
                    periods_by_sem_order.get((orig_sem, orig_act.score_period.order_no))
                    or periods_by_sem_name.get((orig_sem, orig_act.score_period.name))
                )
            if mapped_period is None:
                mapped_period = first_period_by_sem.get(orig_sem) or get_active_score_period(tgt_yr, semester=orig_sem)
            next_ord = orig_act.order_no
        mapped_lesson = lesson_map.get(orig_act.lesson_id) if orig_act.lesson_id else None
        new_act = LearningActivity(
            title=orig_act.title,
            order_no=next_ord,
            lesson=mapped_lesson,
            require_prev_activity=bool(getattr(orig_act, 'require_prev_activity', False)),
            description=orig_act.description,
            content_html=orig_act.content_html,
            pdf_display_mode=orig_act.pdf_display_mode,
            activity_type=orig_act.activity_type,
            interactive_worksheet=orig_act.interactive_worksheet,
            academic_year=tgt_yr,
            semester=getattr(mapped_period, 'semester', '') or orig_sem,
            allowed_file_extensions=orig_act.allowed_file_extensions,
            storage_destination=orig_act.storage_destination,
            gdrive_folder_url=orig_act.gdrive_folder_url,
            gdrive_folder_id=orig_act.gdrive_folder_id,
            gdrive_verified=orig_act.gdrive_verified,
            gdrive_verified_at=orig_act.gdrive_verified_at,
            gdrive_verify_message=orig_act.gdrive_verify_message,
            score_period=mapped_period,
            max_score=orig_act.max_score,
            due_date=None,
            is_active=orig_act.is_active,
            is_group_activity=orig_act.is_group_activity,
            group_count=orig_act.group_count,
            max_group_size=orig_act.max_group_size,
            group_selection_open=orig_act.group_selection_open,
            target_rooms_json=orig_act.target_rooms_json,
            require_group_complete=False,
            require_material_check=False,
            group_source_activity=None,
            copied_from=orig_act,
            created_by=created_by or orig_act.created_by,
        )
        ws_name, ws_cf = _clone_field_file(orig_act.worksheet_pdf)
        if ws_name and ws_cf:
            new_act.worksheet_pdf.save(ws_name, ws_cf, save=False)
        new_act.save()
        created_activity_ids.append(new_act.id)

        for ans in orig_act.answer_key_items.order_by('order_no', 'id'):
            new_ans = ActivityAnswerKeyItem(
                activity=new_act,
                order_no=ans.order_no,
                title=ans.title,
                content_html=ans.content_html,
                pdf_display_mode=ans.pdf_display_mode,
                is_revealed=False,
                revealed_at=None,
            )
            ans_name, ans_cf = _clone_field_file(ans.pdf_file)
            if ans_name and ans_cf:
                new_ans.pdf_file.save(ans_name, ans_cf, save=False)
            new_ans.save()

        tiers = list(orig_act.grading_tiers.order_by('round_no', 'id'))
        if tiers:
            for t in tiers:
                ActivityGradingTier.objects.create(
                    activity=new_act,
                    round_no=t.round_no,
                    score=t.score,
                    label=t.label,
                )
        else:
            ensure_activity_default_grading_tiers(new_act)

        activities_copied += 1

    AcademicYear.objects.filter(year=tgt_yr).update(
        lessons_copied_count=LessonContent.objects.filter(academic_year=tgt_yr, copied_from__isnull=False).count(),
        activities_copied_count=LearningActivity.objects.filter(academic_year=tgt_yr, copied_from__isnull=False).count(),
    )
    return {
        'lessons_copied': lessons_copied,
        'lessons_skipped': lessons_skipped,
        'activities_copied': activities_copied,
        'activities_skipped': activities_skipped,
        'created_lesson_ids': created_lesson_ids,
        'created_activity_ids': created_activity_ids,
    }


@transaction.atomic
def update_academic_year_info(target_year, new_title='', new_year_code=''):
    """แก้ไขข้อมูลปีการศึกษา (ชื่อคำอธิบาย และ/หรือ รหัสปีการศึกษา พร้อมอัปเดตตารางที่อ้างอิง)"""
    old_yr = (target_year or '').strip()[:20]
    ay = AcademicYear.objects.filter(year=old_yr).first()
    if not ay:
        raise ValueError(f'ไม่พบปีการศึกษา "{old_yr}" ในระบบ')

    clean_title = (new_title or '').strip()[:120]
    clean_code = (new_year_code or '').strip()[:20]

    if clean_code and clean_code != old_yr:
        if AcademicYear.objects.filter(year=clean_code).exclude(pk=ay.pk).exists():
            raise ValueError(f'ปีการศึกษา "{clean_code}" มีอยู่ในระบบแล้ว')
        ay.year = clean_code
        AcademicYear.objects.filter(copied_from_year=old_yr).update(copied_from_year=clean_code)
        setting = SystemSetting.get()
        if (setting.current_academic_year or '').strip() == old_yr:
            setting.current_academic_year = clean_code
            setting.save(update_fields=['current_academic_year', 'updated_at'])
        User.objects.filter(role=User.ROLE_STUDENT, academic_year=old_yr).update(academic_year=clean_code)
        for model_cls in (
            LessonContent,
            AIQuiz,
            LearningActivity,
            ActivitySubmission,
            AttendanceSession,
            ScorePeriod,
            ScoreLog,
            SortingActivity,
            BingoRoom,
            LottoSession,
            StudentMaterialCheck,
        ):
            model_cls.objects.filter(academic_year=old_yr).update(academic_year=clean_code)

    if clean_title:
        ay.title = clean_title
    ay.save()
    return ay


@transaction.atomic
def delete_students_queryset(qs):
    """ลบรายชื่อนักเรียนตาม QuerySet พร้อมลบไฟล์รูปโปรไฟล์อย่างปลอดภัย"""
    target_qs = qs.filter(role=User.ROLE_STUDENT)
    ids = []
    for stu in target_qs:
        _delete_field_file_safely(stu, 'profile_photo')
        ids.append(stu.id)
    if not ids:
        return 0
    User.objects.filter(pk__in=ids, role=User.ROLE_STUDENT).delete()
    return len(ids)


@transaction.atomic
def switch_current_academic_year(target_year):
    """สลับปีการศึกษาปัจจุบันไปยังปีที่ถูกสร้างไว้แล้ว พร้อมสลับสถานะ active ของนักเรียนตามปีนั้น"""
    yr = (target_year or '').strip()
    ay = AcademicYear.objects.filter(year=yr).first()
    if not ay:
        raise ValueError(f'ไม่พบปีการศึกษา "{yr}" ในระบบ กรุณากดปุ่ม "ขึ้นปีการศึกษาใหม่" เพื่อสร้างก่อน')

    AcademicYear.objects.exclude(pk=ay.pk).update(is_current=False)
    if not ay.is_current:
        ay.is_current = True
        ay.save(update_fields=['is_current'])

    setting = SystemSetting.get()
    setting.current_academic_year = yr
    setting.save(update_fields=['current_academic_year', 'updated_at'])

    User.objects.filter(role=User.ROLE_STUDENT, academic_year=yr).update(is_active=True)
    User.objects.filter(role=User.ROLE_STUDENT).exclude(academic_year=yr).update(
        is_active=False, current_session_key='', current_device_info=''
    )
    UserSession.objects.filter(user__role=User.ROLE_STUDENT, is_active=True).exclude(
        user__academic_year=yr
    ).update(is_active=False)
    return ay


def format_bytes_human(num_bytes):
    sz = int(num_bytes or 0)
    if sz <= 0:
        return '0 B'
    if sz < 1024:
        return f'{sz} B'
    if sz < 1024 * 1024:
        return f'{sz / 1024:.1f} KB'
    if sz < 1024 * 1024 * 1024:
        return f'{sz / (1024 * 1024):.2f} MB'
    return f'{sz / (1024 * 1024 * 1024):.2f} GB'


def parse_gdrive_folder_id(raw_url_or_id):
    """แยก Google Drive Folder ID จาก URL หรือ Folder ID โดยตรง"""
    s = (raw_url_or_id or '').strip()
    if not s:
        return ''
    m = re.search(r'drive\.google\.com/(?:drive(?:/u/\d+)?/)?folders/([A-Za-z0-9_-]{10,120})', s)
    if m:
        return m.group(1)
    m2 = re.search(r'drive\.google\.com/open\?(?:[^#]*&)?id=([A-Za-z0-9_-]{10,120})', s)
    if m2:
        return m2.group(1)
    if not s.lower().startswith('http') and re.match(r'^[A-Za-z0-9_-]{15,120}$', s):
        return s
    return ''


def _b64url_encode(data_bytes):
    return base64.urlsafe_b64encode(data_bytes).rstrip(b'=').decode('ascii')


def get_gdrive_access_token_from_service_account(sa_json_str, http_opener=None):
    """สร้าง OAuth2 Access Token จาก Google Service Account JSON (ใช้ cryptography RS256 JWT)"""
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding

    info = json.loads(sa_json_str)
    client_email = (info.get('client_email') or '').strip()
    private_key_pem = info.get('private_key') or ''
    token_uri = (info.get('token_uri') or 'https://oauth2.googleapis.com/token').strip()
    if not client_email or not private_key_pem:
        raise ValueError('Service Account JSON ไม่สมบูรณ์ (ขาด client_email หรือ private_key)')

    now_ts = int(py_time.time())
    header = {'alg': 'RS256', 'typ': 'JWT'}
    claim = {
        'iss': client_email,
        'scope': 'https://www.googleapis.com/auth/drive',
        'aud': token_uri,
        'exp': now_ts + 3600,
        'iat': now_ts,
    }
    signing_input = (
        _b64url_encode(json.dumps(header, separators=(',', ':')).encode('utf-8'))
        + '.'
        + _b64url_encode(json.dumps(claim, separators=(',', ':')).encode('utf-8'))
    ).encode('ascii')

    private_key = serialization.load_pem_private_key(private_key_pem.encode('utf-8'), password=None)
    signature = private_key.sign(signing_input, padding.PKCS1v15(), hashes.SHA256())
    assertion = signing_input.decode('ascii') + '.' + _b64url_encode(signature)

    form_bytes = urllib.parse.urlencode({
        'grant_type': 'urn:ietf:params:oauth:grant-type:jwt-bearer',
        'assertion': assertion,
    }).encode('utf-8')
    req = urllib.request.Request(
        token_uri,
        data=form_bytes,
        headers={'Content-Type': 'application/x-www-form-urlencoded'},
        method='POST',
    )
    opener = http_opener or urllib.request.urlopen
    with opener(req, timeout=12) as resp:
        token_data = json.loads(resp.read().decode('utf-8', errors='ignore'))
    access_token = (token_data.get('access_token') or '').strip()
    if not access_token:
        raise ValueError('ไม่สามารถขอ Access Token จาก Google OAuth ได้')
    return access_token, client_email


def verify_gdrive_folder_access(raw_url_or_id, setting=None, http_opener=None):
    """
    ตรวจสอบว่า Google Drive Folder ที่ระบุสามารถเข้าถึง/ใช้งานได้จริงก่อนอนุมัติ
    - ถ้าตั้งค่า Service Account JSON: เรียก Drive API v3 ตรวจสิทธิ์โฟลเดอร์และ canAddChildren
    - ถ้าใช้ลิงก์โฟลเดอร์แชร์ทั่วไป: ตรวจ HTTP GET ว่าเข้าถึงได้จริง ไม่ติด 404/Login/ขอสิทธิ์
    """
    folder_id = parse_gdrive_folder_id(raw_url_or_id)
    if not folder_id:
        return {
            'ok': False,
            'folder_id': '',
            'folder_url': (raw_url_or_id or '').strip(),
            'folder_name': '',
            'mode': 'invalid',
            'message': 'รูปแบบลิงก์หรือ Google Drive Folder ID ไม่ถูกต้อง (ต้องเป็น https://drive.google.com/drive/folders/... หรือ Folder ID)',
        }

    folder_url = f'https://drive.google.com/drive/folders/{folder_id}'
    if setting is None:
        setting = SystemSetting.get()
    opener = http_opener or urllib.request.urlopen
    sa_json = (getattr(setting, 'gdrive_service_account_json', '') or '').strip()

    try:
        if sa_json:
            access_token, client_email = get_gdrive_access_token_from_service_account(sa_json, http_opener=opener)
            api_url = (
                f'https://www.googleapis.com/drive/v3/files/{folder_id}'
                f'?fields=id,name,mimeType,trashed,capabilities(canAddChildren)&supportsAllDrives=true'
            )
            req = urllib.request.Request(
                api_url,
                headers={'Authorization': f'Bearer {access_token}'},
                method='GET',
            )
            with opener(req, timeout=12) as resp:
                status_code = getattr(resp, 'status', 200)
                meta = json.loads(resp.read().decode('utf-8', errors='ignore'))
            if status_code != 200:
                return {
                    'ok': False, 'folder_id': folder_id, 'folder_url': folder_url, 'folder_name': '',
                    'mode': 'service_account',
                    'message': f'Google Drive API ตอบกลับสถานะ {status_code} ไม่สามารถใช้งานโฟลเดอร์นี้ได้',
                }
            if meta.get('mimeType') != 'application/vnd.google-apps.folder':
                return {
                    'ok': False, 'folder_id': folder_id, 'folder_url': folder_url, 'folder_name': meta.get('name', ''),
                    'mode': 'service_account',
                    'message': 'ID ที่ระบุไม่ใช่โฟลเดอร์ของ Google Drive',
                }
            if meta.get('trashed'):
                return {
                    'ok': False, 'folder_id': folder_id, 'folder_url': folder_url, 'folder_name': meta.get('name', ''),
                    'mode': 'service_account',
                    'message': 'โฟลเดอร์นี้อยู่ในถังขยะ (Trashed) ไม่สามารถใช้งานได้',
                }
            caps = meta.get('capabilities') or {}
            if not caps.get('canAddChildren'):
                return {
                    'ok': False, 'folder_id': folder_id, 'folder_url': folder_url, 'folder_name': meta.get('name', ''),
                    'mode': 'service_account',
                    'message': f'บัญชี {client_email} ไม่มีสิทธิ์เพิ่มไฟล์ในโฟลเดอร์ "{meta.get("name", folder_id)}" (ต้องแชร์สิทธิ์ Editor)',
                }
            fname = meta.get('name') or folder_id
            return {
                'ok': True,
                'folder_id': folder_id,
                'folder_url': folder_url,
                'folder_name': fname,
                'mode': 'service_account',
                'message': f'ตรวจสอบผ่าน: โฟลเดอร์ "{fname}" พร้อมอัปโหลดไฟล์อัตโนมัติผ่าน Service Account ({client_email})',
            }

        req = urllib.request.Request(
            folder_url,
            headers={'User-Agent': 'Mozilla/5.0 (compatible; COMSC4-DriveChecker/1.0)'},
            method='GET',
        )
        with opener(req, timeout=12) as resp:
            status_code = getattr(resp, 'status', 200)
            final_url = (resp.geturl() or '') if hasattr(resp, 'geturl') else folder_url
            body = resp.read().decode('utf-8', errors='ignore')

        if status_code != 200:
            return {
                'ok': False, 'folder_id': folder_id, 'folder_url': folder_url, 'folder_name': '',
                'mode': 'shared_folder',
                'message': f'ไม่สามารถเข้าถึง Google Drive Folder ได้ (HTTP {status_code})',
            }
        if 'accounts.google.com' in final_url.lower() or 'servicelogin' in final_url.lower():
            return {
                'ok': False, 'folder_id': folder_id, 'folder_url': folder_url, 'folder_name': '',
                'mode': 'shared_folder',
                'message': 'โฟลเดอร์นี้จำกัดสิทธิ์และบังคับเข้าสู่ระบบ กรุณาตั้งค่าแชร์เป็น "ทุกคนที่มีลิงก์" หรือตั้งค่า Service Account',
            }
        lowered = body.lower()
        for err_marker in ('error 404 (not found)', 'the requested url was not found', 'you need access', 'ขอสิทธิ์เข้าถึง'):
            if err_marker in lowered:
                return {
                    'ok': False, 'folder_id': folder_id, 'folder_url': folder_url, 'folder_name': '',
                    'mode': 'shared_folder',
                    'message': 'ไม่พบโฟลเดอร์หรือยังไม่ได้เปิดสิทธิ์การเข้าถึงบน Google Drive',
                }
        m_title = re.search(r'<title>(.*?)</title>', body, re.IGNORECASE | re.DOTALL)
        raw_title = strip_tags(m_title.group(1)).strip() if m_title else ''
        fname = re.sub(r'\s*-\s*Google Drive\s*$', '', raw_title, flags=re.IGNORECASE).strip() or folder_id
        return {
            'ok': True,
            'folder_id': folder_id,
            'folder_url': folder_url,
            'folder_name': fname,
            'mode': 'shared_folder',
            'message': f'ตรวจสอบผ่าน: โฟลเดอร์ Google Drive "{fname}" สามารถเข้าถึงและใช้งานได้ (อนุมัติใช้งานแล้ว)',
        }
    except urllib.error.HTTPError as ex:
        return {
            'ok': False, 'folder_id': folder_id, 'folder_url': folder_url, 'folder_name': '',
            'mode': 'service_account' if sa_json else 'shared_folder',
            'message': f'ไม่สามารถเข้าถึง Google Drive Folder ได้ (HTTP {ex.code})',
        }
    except Exception as ex:
        return {
            'ok': False, 'folder_id': folder_id, 'folder_url': folder_url, 'folder_name': '',
            'mode': 'service_account' if sa_json else 'shared_folder',
            'message': f'ตรวจสอบ Google Drive Folder ไม่ผ่าน: {ex}',
        }


def upload_file_to_gdrive(uploaded_file, folder_id, setting=None, http_opener=None):
    """อัปโหลดไฟล์นักเรียนไปยัง Google Drive Folder ที่ผ่านการตรวจสอบแล้ว (และคืน cursor ไฟล์เดิมไว้ให้ Django)"""
    if not uploaded_file or not folder_id:
        return {'ok': False, 'file_id': '', 'file_url': '', 'error': 'ไม่พบไฟล์หรือ Google Drive Folder ID'}

    if setting is None:
        setting = SystemSetting.get()
    sa_json = (getattr(setting, 'gdrive_service_account_json', '') or '').strip()
    opener = http_opener or urllib.request.urlopen

    try:
        uploaded_file.seek(0)
        file_bytes = uploaded_file.read()
        uploaded_file.seek(0)
    except Exception:
        file_bytes = b''

    if not sa_json:
        return {
            'ok': True,
            'file_id': '',
            'file_url': f'https://drive.google.com/drive/folders/{folder_id}',
            'mode': 'shared_folder',
        }

    try:
        access_token, _ = get_gdrive_access_token_from_service_account(sa_json, http_opener=opener)
        boundary = f'comsc4boundary{int(py_time.time() * 1000)}'
        fname = os.path.basename(getattr(uploaded_file, 'name', '') or 'submission_file')
        ctype = getattr(uploaded_file, 'content_type', None) or 'application/octet-stream'
        meta_json = json.dumps({'name': fname, 'parents': [folder_id]}, ensure_ascii=False).encode('utf-8')
        body = (
            f'--{boundary}\r\n'
            f'Content-Type: application/json; charset=UTF-8\r\n\r\n'
        ).encode('utf-8') + meta_json + (
            f'\r\n--{boundary}\r\n'
            f'Content-Type: {ctype}\r\n\r\n'
        ).encode('utf-8') + file_bytes + f'\r\n--{boundary}--\r\n'.encode('utf-8')

        upload_url = 'https://www.googleapis.com/upload/drive/v3/files?uploadType=multipart&supportsAllDrives=true&fields=id,webViewLink'
        req = urllib.request.Request(
            upload_url,
            data=body,
            headers={
                'Authorization': f'Bearer {access_token}',
                'Content-Type': f'multipart/related; boundary={boundary}',
            },
            method='POST',
        )
        with opener(req, timeout=25) as resp:
            res_data = json.loads(resp.read().decode('utf-8', errors='ignore'))
        fid = (res_data.get('id') or '').strip()
        furl = (res_data.get('webViewLink') or '').strip() or (
            f'https://drive.google.com/file/d/{fid}/view' if fid else f'https://drive.google.com/drive/folders/{folder_id}'
        )
        return {'ok': True, 'file_id': fid, 'file_url': furl, 'mode': 'service_account'}
    except Exception as ex:
        return {
            'ok': False,
            'file_id': '',
            'file_url': f'https://drive.google.com/drive/folders/{folder_id}',
            'error': str(ex),
        }


def verify_admin_latest_password(admin_user, raw_password):
    """ตรวจสอบรหัสผ่านล่าสุดของบัญชี Admin จากฐานข้อมูลโดยตรง"""
    if not admin_user or not getattr(admin_user, 'pk', None) or not raw_password:
        return False
    fresh = User.objects.filter(pk=admin_user.pk).first()
    if not fresh or not fresh.is_admin_role:
        return False
    return bool(fresh.check_password(raw_password))


def _delete_field_file_safely(instance, field_name):
    f = getattr(instance, field_name, None)
    if not f:
        return 0
    size_bytes = 0
    try:
        file_path = Path(f.path).resolve()
        media_root = Path(settings.MEDIA_ROOT).resolve()
        if str(file_path).startswith(str(media_root)) and file_path.is_file():
            size_bytes = file_path.stat().st_size
            file_path.unlink()
    except Exception:
        pass
    setattr(instance, field_name, None)
    return size_bytes


def build_academic_year_files_summary(selected_year=''):
    """รวบรวมข้อมูลและไฟล์สะสมจากการทำกิจกรรมแยกตามปีการศึกษา"""
    cur_year = get_current_academic_year()
    ensure_academic_year_exists(cur_year)
    years = {cur_year}
    for ay in AcademicYear.objects.values_list('year', flat=True):
        ys = (ay or '').strip()
        if ys:
            years.add(ys)
    for model_cls in (
        LessonContent, AIQuiz, LearningActivity, ActivitySubmission, ScorePeriod, ScoreLog,
        AttendanceSession, StudentMaterialCheck, SortingActivity, BingoRoom, LottoSession,
    ):
        for y in model_cls.objects.values_list('academic_year', flat=True).distinct():
            ys = (y or '').strip()
            if ys:
                years.add(ys)
    for y in User.objects.filter(role=User.ROLE_STUDENT).values_list('academic_year', flat=True).distinct():
        ys = (y or '').strip()
        if ys:
            years.add(ys)
    sorted_years = sorted(years, reverse=True)
    ay_map = {ay.year: ay for ay in AcademicYear.objects.all()}

    year_summaries = []
    for y in sorted_years:
        subs_q = ActivitySubmission.objects.filter(Q(academic_year=y) | Q(activity__academic_year=y)).distinct()
        sub_files_q = subs_q.exclude(work_file='').exclude(work_file__isnull=True)
        acts_q = LearningActivity.objects.filter(academic_year=y)
        act_pdfs_q = acts_q.exclude(worksheet_pdf='').exclude(worksheet_pdf__isnull=True)
        ans_pdfs_q = ActivityAnswerKeyItem.objects.filter(activity__academic_year=y).exclude(pdf_file='').exclude(pdf_file__isnull=True)
        lessons_q = LessonContent.objects.filter(academic_year=y)
        lesson_files_q = lessons_q.exclude(attachment='').exclude(attachment__isnull=True)

        total_bytes = 0
        files_cnt = 0
        for s in sub_files_q:
            files_cnt += 1
            sz = int(s.work_file_size or 0)
            if not sz and s.work_file:
                try:
                    sz = int(s.work_file.size or 0)
                except Exception:
                    sz = 0
            total_bytes += sz
        for a in act_pdfs_q:
            files_cnt += 1
            try:
                total_bytes += int(a.worksheet_pdf.size or 0)
            except Exception:
                pass
        for ans in ans_pdfs_q:
            files_cnt += 1
            try:
                total_bytes += int(ans.pdf_file.size or 0)
            except Exception:
                pass
        for l_obj in lesson_files_q:
            files_cnt += 1
            try:
                total_bytes += int(l_obj.attachment.size or 0)
            except Exception:
                pass

        ay_obj = ay_map.get(y)
        year_summaries.append({
            'year': y,
            'is_current': (y == cur_year),
            'ay_record': ay_obj,
            'students_count': User.objects.filter(role=User.ROLE_STUDENT, academic_year=y).count(),
            'lessons_count': lessons_q.count(),
            'activities_count': acts_q.count(),
            'submissions_count': subs_q.count(),
            'files_count': files_cnt,
            'files_bytes': total_bytes,
            'files_size_display': format_bytes_human(total_bytes),
            'attendance_count': AttendanceSession.objects.filter(academic_year=y).count(),
            'score_logs_count': ScoreLog.objects.filter(academic_year=y).count(),
            'periods_count': ScorePeriod.objects.filter(academic_year=y).count(),
            'sorting_count': SortingActivity.objects.filter(academic_year=y).count(),
            'bingo_count': BingoRoom.objects.filter(academic_year=y).count(),
            'lotto_count': LottoSession.objects.filter(academic_year=y).count(),
        })

    file_rows = []
    tracked_rel_paths = set()
    sub_qs = ActivitySubmission.objects.select_related('activity', 'student').filter(
        Q(gdrive_file_url__gt='') | (~Q(work_file='') & Q(work_file__isnull=False))
    )
    if selected_year:
        sub_qs = sub_qs.filter(Q(academic_year=selected_year) | Q(activity__academic_year=selected_year))
    for s in sub_qs.order_by('-submitted_at'):
        sz = int(s.work_file_size or 0)
        if s.work_file:
            tracked_rel_paths.add(s.work_file.name.replace('\\', '/'))
            if not sz:
                try:
                    sz = int(s.work_file.size or 0)
                except Exception:
                    sz = 0
        file_rows.append({
            'target': f'sub:{s.id}',
            'academic_year': s.academic_year or s.activity.academic_year,
            'category': 'ไฟล์ส่งงานนักเรียน',
            'activity_title': s.activity.title,
            'owner_label': f'{s.student.room_display} เลขที่ {s.student.class_number} {s.student.get_full_name()}',
            'file_name': s.effective_file_label or 'ไฟล์ผลงาน',
            'file_url': s.effective_file_url,
            'gdrive_url': s.gdrive_file_url,
            'size_bytes': sz,
            'size_display': format_bytes_human(sz) if sz else '-',
            'created_at': s.submitted_at,
        })

    act_qs = LearningActivity.objects.exclude(worksheet_pdf='').exclude(worksheet_pdf__isnull=True)
    if selected_year:
        act_qs = act_qs.filter(academic_year=selected_year)
    for a in act_qs.order_by('-created_at'):
        tracked_rel_paths.add(a.worksheet_pdf.name.replace('\\', '/'))
        try:
            sz = int(a.worksheet_pdf.size or 0)
        except Exception:
            sz = 0
        file_rows.append({
            'target': f'pdf:{a.id}',
            'academic_year': a.academic_year,
            'category': 'PDF ใบงานครู',
            'activity_title': a.title,
            'owner_label': 'ครูผู้สอน',
            'file_name': os.path.basename(a.worksheet_pdf.name),
            'file_url': a.worksheet_pdf.url,
            'gdrive_url': '',
            'size_bytes': sz,
            'size_display': format_bytes_human(sz),
            'created_at': a.created_at,
        })

    ans_qs = ActivityAnswerKeyItem.objects.select_related('activity').exclude(pdf_file='').exclude(pdf_file__isnull=True)
    if selected_year:
        ans_qs = ans_qs.filter(activity__academic_year=selected_year)
    for ans in ans_qs.order_by('-id'):
        tracked_rel_paths.add(ans.pdf_file.name.replace('\\', '/'))
        try:
            sz = int(ans.pdf_file.size or 0)
        except Exception:
            sz = 0
        file_rows.append({
            'target': f'ans:{ans.id}',
            'academic_year': ans.activity.academic_year,
            'category': 'PDF เฉลยใบงาน',
            'activity_title': f'{ans.activity.title} ({ans.title})',
            'owner_label': 'ครูผู้สอน',
            'file_name': os.path.basename(ans.pdf_file.name),
            'file_url': ans.pdf_file.url,
            'gdrive_url': '',
            'size_bytes': sz,
            'size_display': format_bytes_human(sz),
            'created_at': ans.activity.created_at,
        })

    les_qs = LessonContent.objects.exclude(attachment='').exclude(attachment__isnull=True)
    if selected_year:
        les_qs = les_qs.filter(academic_year=selected_year)
    for l_obj in les_qs.order_by('-created_at'):
        tracked_rel_paths.add(l_obj.attachment.name.replace('\\', '/'))
        try:
            sz = int(l_obj.attachment.size or 0)
        except Exception:
            sz = 0
        file_rows.append({
            'target': f'lesson:{l_obj.id}',
            'academic_year': l_obj.academic_year,
            'category': 'ไฟล์สื่อบทเรียน',
            'activity_title': f'หน่วยที่ {l_obj.unit_number}: {l_obj.title}',
            'owner_label': 'ครูผู้สอน',
            'file_name': os.path.basename(l_obj.attachment.name),
            'file_url': l_obj.attachment.url,
            'gdrive_url': '',
            'size_bytes': sz,
            'size_display': format_bytes_human(sz),
            'created_at': l_obj.created_at,
        })

    # สแกนไฟล์ตกค้างใน media/activities/ เมื่อแสดงทั้งหมด
    if not selected_year:
        all_sub_paths = {p.replace('\\', '/') for p in ActivitySubmission.objects.exclude(work_file='').values_list('work_file', flat=True)}
        all_pdf_paths = {p.replace('\\', '/') for p in LearningActivity.objects.exclude(worksheet_pdf='').values_list('worksheet_pdf', flat=True)}
        all_ans_paths = {p.replace('\\', '/') for p in ActivityAnswerKeyItem.objects.exclude(pdf_file='').values_list('pdf_file', flat=True)}
        all_les_paths = {p.replace('\\', '/') for p in LessonContent.objects.exclude(attachment='').values_list('attachment', flat=True)}
        known = all_sub_paths | all_pdf_paths | all_ans_paths | all_les_paths
        act_dir = Path(settings.MEDIA_ROOT) / 'activities'
        if act_dir.exists():
            media_root = Path(settings.MEDIA_ROOT).resolve()
            for fpath in act_dir.rglob('*'):
                if not fpath.is_file():
                    continue
                rel = fpath.resolve().relative_to(media_root).as_posix()
                if rel not in known and not rel.startswith('activities/fruits/'):
                    sz = fpath.stat().st_size
                    file_rows.append({
                        'target': f'disk:{rel}',
                        'academic_year': 'ค้างบนดิสก์',
                        'category': 'ไฟล์สื่อ/รูปภาพกิจกรรม',
                        'activity_title': '-',
                        'owner_label': 'ระบบ / Editor',
                        'file_name': rel,
                        'file_url': f'{settings.MEDIA_URL}{rel}',
                        'gdrive_url': '',
                        'size_bytes': sz,
                        'size_display': format_bytes_human(sz),
                        'created_at': timezone.now(),
                    })

    return {
        'current_academic_year': cur_year,
        'years': sorted_years,
        'year_summaries': year_summaries,
        'file_rows': file_rows,
        'total_listed_bytes': sum(int(r['size_bytes'] or 0) for r in file_rows),
        'total_listed_display': format_bytes_human(sum(int(r['size_bytes'] or 0) for r in file_rows)),
    }


def delete_activity_files_for_year(academic_year='', file_target=None):
    """ลบไฟล์กิจกรรมสะสมตามปีการศึกษา หรือเฉพาะไฟล์เป้าหมายที่ระบุ"""
    deleted_count = 0
    freed_bytes = 0

    if file_target:
        if file_target.startswith('sub:'):
            sid = file_target.split(':', 1)[1]
            sub = ActivitySubmission.objects.filter(pk=sid).first() if sid.isdigit() else None
            if sub:
                freed_bytes += _delete_field_file_safely(sub, 'work_file')
                sub.work_file_name = ''
                sub.work_file_size = 0
                sub.gdrive_file_id = ''
                sub.gdrive_file_url = ''
                sub.save(update_fields=['work_file', 'work_file_name', 'work_file_size', 'gdrive_file_id', 'gdrive_file_url'])
                deleted_count += 1
        elif file_target.startswith('pdf:'):
            aid = file_target.split(':', 1)[1]
            act = LearningActivity.objects.filter(pk=aid).first() if aid.isdigit() else None
            if act:
                freed_bytes += _delete_field_file_safely(act, 'worksheet_pdf')
                act.save(update_fields=['worksheet_pdf'])
                deleted_count += 1
        elif file_target.startswith('ans:'):
            ans_id = file_target.split(':', 1)[1]
            ans = ActivityAnswerKeyItem.objects.filter(pk=ans_id).first() if ans_id.isdigit() else None
            if ans:
                freed_bytes += _delete_field_file_safely(ans, 'pdf_file')
                ans.save(update_fields=['pdf_file'])
                deleted_count += 1
        elif file_target.startswith('lesson:'):
            lid = file_target.split(':', 1)[1]
            l_obj = LessonContent.objects.filter(pk=lid).first() if lid.isdigit() else None
            if l_obj:
                freed_bytes += _delete_field_file_safely(l_obj, 'attachment')
                l_obj.save(update_fields=['attachment'])
                deleted_count += 1
        elif file_target.startswith('disk:'):
            rel = file_target.split(':', 1)[1].lstrip('/').replace('\\', '/')
            act_root = (Path(settings.MEDIA_ROOT) / 'activities').resolve()
            candidate = (Path(settings.MEDIA_ROOT) / rel).resolve()
            if str(candidate).startswith(str(act_root)) and candidate.is_file():
                freed_bytes += candidate.stat().st_size
                candidate.unlink()
                deleted_count += 1
        return deleted_count, freed_bytes

    yr = (academic_year or '').strip()
    if not yr:
        return 0, 0

    subs_qs = ActivitySubmission.objects.filter(Q(academic_year=yr) | Q(activity__academic_year=yr)).distinct()
    for sub in subs_qs:
        had_any = bool(sub.work_file or sub.gdrive_file_url)
        freed_bytes += _delete_field_file_safely(sub, 'work_file')
        if had_any:
            sub.work_file_name = ''
            sub.work_file_size = 0
            sub.gdrive_file_id = ''
            sub.gdrive_file_url = ''
            sub.save(update_fields=['work_file', 'work_file_name', 'work_file_size', 'gdrive_file_id', 'gdrive_file_url'])
            deleted_count += 1

    for act in LearningActivity.objects.filter(academic_year=yr).exclude(worksheet_pdf='').exclude(worksheet_pdf__isnull=True):
        freed_bytes += _delete_field_file_safely(act, 'worksheet_pdf')
        act.save(update_fields=['worksheet_pdf'])
        deleted_count += 1

    for ans in ActivityAnswerKeyItem.objects.filter(activity__academic_year=yr).exclude(pdf_file='').exclude(pdf_file__isnull=True):
        freed_bytes += _delete_field_file_safely(ans, 'pdf_file')
        ans.save(update_fields=['pdf_file'])
        deleted_count += 1

    for l_obj in LessonContent.objects.filter(academic_year=yr).exclude(attachment='').exclude(attachment__isnull=True):
        freed_bytes += _delete_field_file_safely(l_obj, 'attachment')
        l_obj.save(update_fields=['attachment'])
        deleted_count += 1

    return deleted_count, freed_bytes


def delete_all_data_for_academic_year(academic_year):
    """ลบข้อมูลกิจกรรม บทเรียน ไฟล์สะสม เช็คชื่อ คะแนน และเกมทั้งหมดของปีการศึกษาที่ระบุ (และลบนักเรียนปีเก่าที่ไม่ใช่ปีปัจจุบัน)"""
    yr = (academic_year or '').strip()
    if not yr:
        return {'deleted_files': 0, 'freed_bytes': 0, 'deleted_records': 0}

    cur_yr = get_current_academic_year()
    deleted_files, freed_bytes = delete_activity_files_for_year(yr)
    deleted_records = 0
    with transaction.atomic():
        for qs in (
            ScoreLog.objects.filter(Q(academic_year=yr) | Q(score_period__academic_year=yr)),
            ActivityPresentationDraw.objects.filter(activity__academic_year=yr),
            ActivityBulkGradeBatch.objects.filter(activity__academic_year=yr),
            ActivitySubmission.objects.filter(Q(academic_year=yr) | Q(activity__academic_year=yr)),
            ActivityGroup.objects.filter(activity__academic_year=yr),
            ActivityExtensionRequest.objects.filter(activity__academic_year=yr),
            ActivityAnswerKeyItem.objects.filter(activity__academic_year=yr),
            ActivityGradingTier.objects.filter(activity__academic_year=yr),
            LearningActivity.objects.filter(academic_year=yr),
            AIQuiz.objects.filter(Q(academic_year=yr) | Q(lesson__academic_year=yr)),
            LessonContent.objects.filter(academic_year=yr),
            StudentMaterialCheck.objects.filter(Q(academic_year=yr) | Q(session__academic_year=yr)),
            AttendanceSession.objects.filter(academic_year=yr),
            ScorePeriod.objects.filter(academic_year=yr),
            SortingActivity.objects.filter(academic_year=yr),
            BingoRoom.objects.filter(academic_year=yr),
            LottoSession.objects.filter(academic_year=yr),
        ):
            cnt, _ = qs.delete()
            deleted_records += int(cnt or 0)

        if yr != cur_yr:
            cnt_u, _ = User.objects.filter(role=User.ROLE_STUDENT, academic_year=yr).delete()
            deleted_records += int(cnt_u or 0)
            AcademicYear.objects.filter(year=yr, is_current=False).delete()

        for st in User.objects.filter(role=User.ROLE_STUDENT, academic_year=cur_yr, is_active=True):
            st.recalculate_total_score()

    return {
        'deleted_files': deleted_files,
        'freed_bytes': freed_bytes,
        'freed_display': format_bytes_human(freed_bytes),
        'deleted_records': deleted_records,
    }


def clear_semester_scores_and_submissions(academic_year, semester):
    """
    เคลียร์เฉพาะคะแนน การส่งงาน ประวัติเช็คชื่อ/หนังสือ และผลการเล่นเกมของ (academic_year, semester) ที่ระบุ
    โดยเก็บบทเรียน ใบงาน ช่วงคะแนน ตารางกฎคะแนน รายชื่อนักเรียน และข้อมูลอีกภาคเรียนไว้ครบ 100%
    """
    yr = (academic_year or '').strip()
    sem = (semester or '').strip()
    if not yr or sem not in ('1', '2'):
        raise ValueError('กรุณาระบุปีการศึกษาและภาคเรียน (1 หรือ 2) ให้ถูกต้อง')

    deleted_records = 0
    deleted_files = 0
    with transaction.atomic():
        sub_qs = ActivitySubmission.objects.filter(activity__academic_year=yr, activity__semester=sem)
        for sub in sub_qs.exclude(work_file='').exclude(work_file__isnull=True):
            try:
                if sub.work_file and sub.work_file.name:
                    sub.work_file.delete(save=False)
                    deleted_files += 1
            except Exception:
                pass

        for qs in (
            ScoreLog.objects.filter(academic_year=yr).filter(
                Q(score_period__semester=sem)
                | Q(score_period__isnull=True, semester=sem)
                | Q(activity__semester=sem)
            ),
            ActivityPresentationDraw.objects.filter(activity__academic_year=yr, activity__semester=sem),
            ActivityBulkGradeBatch.objects.filter(activity__academic_year=yr, activity__semester=sem),
            ActivityExtensionRequest.objects.filter(activity__academic_year=yr, activity__semester=sem),
            ActivityInteractiveState.objects.filter(activity__academic_year=yr, activity__semester=sem),
            ActivitySubmission.objects.filter(activity__academic_year=yr, activity__semester=sem),
            LessonAccessLog.objects.filter(lesson__academic_year=yr, lesson__semester=sem),
            AIQuizAttempt.objects.filter(quiz__academic_year=yr, quiz__semester=sem),
            StudentMaterialCheck.objects.filter(academic_year=yr, semester=sem),
            AttendanceRecord.objects.filter(session__academic_year=yr, session__semester=sem),
            AttendanceSession.objects.filter(academic_year=yr, semester=sem),
            SortingScore.objects.filter(activity__academic_year=yr, activity__semester=sem),
            SortingExamRecord.objects.filter(activity__academic_year=yr, activity__semester=sem),
            BingoWinner.objects.filter(room__academic_year=yr, room__semester=sem),
            BingoCard.objects.filter(room__academic_year=yr, room__semester=sem),
            BingoDrawnNumber.objects.filter(room__academic_year=yr, room__semester=sem),
            LottoResult.objects.filter(session__academic_year=yr, session__semester=sem),
        ):
            cnt, _ = qs.delete()
            deleted_records += int(cnt or 0)

        ScorePeriod.objects.filter(academic_year=yr, semester=sem, is_finalized=True).update(
            is_finalized=False, finalized_at=None, finalized_by=None
        )
        recalculate_all_students_total_scores(academic_year=yr)

    return {
        'deleted_records': deleted_records,
        'deleted_files': deleted_files,
        'semester': sem,
        'academic_year': yr,
    }


# =============================================================================
# 14. ชุดจำลองอัลกอริทึม 6 หัวข้อ + ระบบจัดลำดับบทเรียนและใบงาน
# =============================================================================
DEFAULT_UNIT1_SORTING_OVERVIEW_HTML = (
    '<div class="alert alert-primary py-2 px-3 mb-3">'
    '<strong>เป้าหมายการเรียนรู้:</strong> เข้าใจหลักการทำงาน ความแตกต่าง และวิธีไล่ลำดับทีละรอบด้วยมือของวิธีการจัดเรียงข้อมูลทั้ง 3 รูปแบบ '
    '(แบบฟอง แบบเลือก และแบบแทรก) สำหรับชุดข้อมูลจำนวน <b>N</b> ตัว'
    '</div>'
    '<h5>1. ความหมายและทิศทางของการจัดเรียงข้อมูล</h5>'
    '<p>การจัดเรียงข้อมูล คือ การนำตัวเลขหรือข้อมูลในชุดหนึ่งมาจัดลำดับใหม่ให้เป็นระเบียบตามที่ต้องการ เพื่อให้ค้นหาและนำไปใช้งานต่อได้ง่าย โดยมี 2 รูปแบบหลัก คือ</p>'
    '<ul>'
    '<li><b>เรียงจากน้อยไปมาก:</b> ตัวเลขค่าน้อยอยู่ด้านหน้า ค่ามากอยู่ด้านหลัง เช่น 5, 12, 18, 25, 31</li>'
    '<li><b>เรียงจากมากไปน้อย:</b> ตัวเลขค่ามากอยู่ด้านหน้า ค่าน้อยอยู่ด้านหลัง เช่น 31, 25, 18, 12, 5</li>'
    '</ul>'
    '<div class="alert alert-info py-2 px-3 mb-3">'
    '<i class="bi bi-info-circle-fill me-1"></i><b>ข้อตกลงสำคัญในการไล่ขั้นตอน:</b> '
    'ในการเรียนและการฝึกปฏิบัติทั้งหมด จะนับตำแหน่ง <b>index เริ่มต้นที่ 1</b> เสมอ '
    'หมายความว่าข้อมูลตัวแรกอยู่ที่ลำดับที่ 1 และข้อมูลตัวสุดท้ายอยู่ที่ลำดับที่ N'
    '</div>'
    '<h5>2. สรุปกระบวนการทำงานของทั้ง 3 วิธี (ทำตามได้ทีละขั้น)</h5>'
    '<div class="mb-3">'
    '<h6>ก. การเรียงลำดับแบบฟอง (Bubble Sort)</h6>'
    '<p>นำข้อมูล<b>คู่ที่อยู่ติดกัน</b>มาเปรียบเทียบทีละคู่ ตั้งแต่คู่ลำดับที่ 1 กับ 2 ไปจนถึงคู่สุดท้าย หากคู่ใดอยู่ผิดลำดับให้สลับที่กันทันที '
    '<b>ข้อสำคัญ:</b> แม้ข้อมูลจะเรียงลำดับถูกต้องแล้วระหว่างทาง ก็ยังคงต้องทำรอบถัดไปและเปรียบเทียบต่อทีละคู่จน<b>ครบ N รอบ</b></p>'
    '<h6>ข. การเรียงลำดับแบบเลือก (Selection Sort)</h6>'
    '<p>ในรอบที่ 1 ให้มองหาค่าที่<b>น้อยที่สุด</b> (ถ้าเรียงน้อยไปมาก) หรือค่าที่<b>มากที่สุด</b> (ถ้าเรียงมากไปน้อย) จากข้อมูลทั้งหมด '
    'แล้วนำมา<b>สลับกับตัวลำดับที่ 1</b> จากนั้นในรอบถัดไปก็หาค่าสุดขั้วของส่วนที่เหลือมาสลับกับตัวลำดับที่ 2, 3, ... ทำเช่นนี้จน<b>ครบ N รอบ</b></p>'
    '<h6>ค. การเรียงลำดับแบบแทรก (Insertion Sort)</h6>'
    '<p>สมมติให้ข้อมูลตัวแรก (ลำดับที่ 1) เรียงถูกต้องอยู่แล้ว จากนั้นหยิบข้อมูลตัวถัดไปขึ้นมาเทียบกับข้อมูลด้านซ้าย '
    'เลื่อนตัวที่อยู่ผิดลำดับไปทางขวาเพื่อเปิดช่องว่าง แล้วนำตัวที่หยิบมานั้นเสียบแทรกลงในตำแหน่งที่ถูกต้อง ทำซ้ำจนครบทุกตัว</p>'
    '</div>'
    '<h5>3. ตารางเปรียบเทียบภาพรวมทั้ง 3 วิธี</h5>'
    '<div class="table-responsive">'
    '<table class="table table-sm table-bordered align-middle mb-0">'
    '<thead class="table-light"><tr><th>หัวข้อเปรียบเทียบ</th><th>แบบฟอง (Bubble)</th><th>แบบเลือก (Selection)</th><th>แบบแทรก (Insertion)</th></tr></thead>'
    '<tbody>'
    '<tr><td><b>วิธีทำงานหลัก</b></td><td>เทียบคู่ติดกันทีละคู่แล้วสลับเมื่อผิดลำดับ</td><td>เลือกค่าน้อยสุดหรือมากสุดมาสลับกับตัวลำดับหน้าสุดของรอบ</td><td>หยิบตัวถัดไปมาแทรกในส่วนหน้าที่เรียงไว้แล้ว</td></tr>'
    '<tr><td><b>จำนวนรอบที่ทำ</b></td><td>ทำจน<b>ครบ N รอบ</b> (แม้เรียงแล้วก็เทียบต่อ)</td><td>ทำจน<b>ครบ N รอบ</b></td><td>หยิบมาแทรกตั้งแต่ตัวที่ 2 จนถึงตัวที่ N</td></tr>'
    '<tr><td><b>การสลับ/ย้ายข้อมูล</b></td><td>สลับบ่อยเมื่อข้อมูลสลับที่กันมาก</td><td>สลับน้อยที่สุด (รอบละไม่เกิน 1 ครั้ง)</td><td>เลื่อนข้อมูลด้านซ้ายไปทางขวาเฉพาะตัวที่ต้องหลบทาง</td></tr>'
    '<tr><td><b>เหมาะกับสถานการณ์ใด</b></td><td>ฝึกทำความเข้าใจการเปรียบเทียบเป็นคู่ๆ</td><td>ต้องการลดจำนวนครั้งของการสลับข้อมูล</td><td>ข้อมูลเกือบเรียงลำดับอยู่แล้ว จะทำได้เร็วมาก</td></tr>'
    '</tbody></table></div>'
)

ALGO_MODULES_META = [
    {
        'key': LessonContent.INTERACTIVE_LINEAR_SEARCH,
        'slug': 'linear-search',
        'title': 'การค้นหาข้อมูลแบบเรียงลำดับ',
        'icon': 'bi-search',
        'is_game_menu': True,
        'setting_field': 'linear_search_menu_open',
        'summary': 'เรียนรู้ขั้นตอนการค้นหาข้อมูลทีละตำแหน่งตั้งแต่ index 1 จนถึงตัวสุดท้าย พร้อมตัวอย่างตารางไล่ลำดับทีละขั้น',
        'default_lesson_html': (
            '<div class="alert alert-primary py-2 px-3 mb-3">'
            '<strong>เป้าหมายการเรียนรู้:</strong> เข้าใจหลักการค้นหาข้อมูลแบบเรียงลำดับทีละตัว โดยเริ่มจากตำแหน่งแรกคือ <b>index 1</b> '
            'และสามารถไล่ตรวจสอบเพื่อระบุตำแหน่งที่พบหรือสรุปผลเมื่อไม่พบข้อมูลได้ด้วยตนเอง'
            '</div>'
            '<h5>1. หลักการทำงานของการค้นหาแบบเรียงลำดับ</h5>'
            '<p>การค้นหาข้อมูลแบบเรียงลำดับ คือ การเปิดตรวจดูข้อมูลทีละช่องตามลำดับจากซ้ายไปขวา เหมือนการไล่เปิดดูรายชื่อทีละบรรทัดตั้งแต่บรรทัดแรกจนกว่าจะเจอชื่อที่ต้องการ</p>'
            '<ul>'
            '<li>ใช้ค้นหาได้กับชุดข้อมูล<b>ทุกแบบ</b> ไม่จำเป็นต้องเรียงลำดับตัวเลขมาก่อน</li>'
            '<li>เริ่มตรวจจากตำแหน่งแรกสุดคือ <b>index 1</b> (ลำดับที่ 1) แล้วเลื่อนไป 2, 3, ... จนถึงตัวสุดท้าย</li>'
            '</ul>'
            '<h5>2. ขั้นตอนการปฏิบัติทีละขั้น</h5>'
            '<ol>'
            '<li>กำหนดค่าเป้าหมายที่ต้องการค้นหา และเริ่มต้นที่ตำแหน่ง <b>index 1</b></li>'
            '<li>อ่านค่าในตำแหน่งปัจจุบัน แล้วนำมาเปรียบเทียบกับค่าเป้าหมาย</li>'
            '<li><b>ถ้าค่าตรงกัน:</b> ให้หยุดค้นหาทันที และตอบตำแหน่ง index ปัจจุบันว่าเป็นตำแหน่งที่พบข้อมูล</li>'
            '<li><b>ถ้าค่าไม่ตรงกัน:</b> ให้เลื่อนไปตรวจตำแหน่งถัดไปทางขวา หากตรวจจนถึงตัวสุดท้ายแล้วยังไม่ตรงกัน ให้สรุปว่า<b>ไม่พบข้อมูล</b></li>'
            '</ol>'
            '<h5>3. ตัวอย่างการไล่ขั้นตอนทีละลำดับ</h5>'
            '<p class="mb-1">กำหนดชุดข้อมูล <b>[14, 7, 25, 9, 31, 18]</b> (มี 6 ตัว นับตำแหน่งเป็น index 1 ถึง 6) ต้องการค้นหาค่าเป้าหมาย <b>9</b>:</p>'
            '<div class="table-responsive mb-3">'
            '<table class="table table-sm table-bordered align-middle mb-0">'
            '<thead class="table-light"><tr><th>ครั้งที่</th><th>ตำแหน่งที่ตรวจ</th><th>ค่าในตำแหน่งนั้น</th><th>เปรียบเทียบกับค่าเป้าหมาย (9)</th><th>การดำเนินการต่อ</th></tr></thead>'
            '<tbody>'
            '<tr><td>1</td><td>index 1</td><td>14</td><td>14 ไม่เท่ากับ 9</td><td>เลื่อนไปตรวจ index 2</td></tr>'
            '<tr><td>2</td><td>index 2</td><td>7</td><td>7 ไม่เท่ากับ 9</td><td>เลื่อนไปตรวจ index 3</td></tr>'
            '<tr><td>3</td><td>index 3</td><td>25</td><td>25 ไม่เท่ากับ 9</td><td>เลื่อนไปตรวจ index 4</td></tr>'
            '<tr class="table-success"><td>4</td><td><b>index 4</b></td><td><b>9</b></td><td><b>9 เท่ากับ 9 (ตรงกัน)</b></td><td><b>พบข้อมูลที่ index 4 และหยุดค้นหา (ตรวจ 4 ครั้ง)</b></td></tr>'
            '</tbody></table></div>'
            '<h5>4. ข้อสังเกตและจำนวนครั้งในการตรวจสอบ</h5>'
            '<ul>'
            '<li><b>กรณีเร็วที่สุด:</b> ค่าเป้าหมายอยู่ที่ตำแหน่งแรก (index 1) จะตรวจเพียง <b>1 ครั้ง</b> ก็พบทันที</li>'
            '<li><b>กรณีช้าที่สุด:</b> ค่าเป้าหมายอยู่ที่ตำแหน่งสุดท้าย หรือไม่มีอยู่ในชุดข้อมูลเลย (เช่น ค้นหา 50) จะต้องตรวจครบทั้ง <b>N ครั้ง</b></li>'
            '</ul>'
        ),
    },
    {
        'key': LessonContent.INTERACTIVE_BINARY_SEARCH,
        'slug': 'binary-search',
        'title': 'การค้นหาข้อมูลแบบเรียงทวิภาค',
        'icon': 'bi-diagram-2-fill',
        'is_game_menu': True,
        'setting_field': 'binary_search_menu_open',
        'summary': 'เรียนรู้การเรียงข้อมูลก่อนค้นหา กำหนดขอบเขต left (L) และ right (R) คิดค่ากลาง [ (L+R)/2 ] แบบปัดทศนิยมขึ้นหรือลง แล้วตัดครึ่งทีละรอบ',
        'default_lesson_html': (
            '<div class="alert alert-primary py-2 px-3 mb-3">'
            '<strong>เป้าหมายการเรียนรู้:</strong> เข้าใจขั้นตอนการเตรียมข้อมูลให้เรียงลำดับ การกำหนดขอบเขต <b>left (L)</b> และ <b>right (R)</b> '
            'วิธีคำนวณตำแหน่งกึ่งกลางด้วยสูตร <b>[ (L+R)/2 ]</b> (เลือกปัดทศนิยมขึ้นหรือลง) และการเปรียบเทียบเพื่อตัดครึ่งช่วงค้นหาทีละรอบ'
            '</div>'
            '<h5>1. ขั้นเตรียมข้อมูล (กรณีเลขเริ่มต้นยังไม่เรียงลำดับ)</h5>'
            '<div class="alert alert-warning py-2 px-3 mb-2">'
            '<i class="bi bi-exclamation-triangle-fill me-1"></i><b>ข้อกำหนดสำคัญ:</b> การค้นหาแบบเรียงทวิภาคใช้ได้กับข้อมูลที่<b>เรียงจากน้อยไปมากแล้วเท่านั้น</b> '
            'หากชุดข้อมูลตั้งต้นยังไม่เรียงลำดับ จะต้องนำมา<b>เรียงลำดับจากน้อยไปมากก่อน</b> จึงจะเริ่มค้นหาได้'
            '</div>'
            '<p class="mb-1">ตัวอย่างชุดข้อมูลเริ่มต้นที่<b>ยังไม่เรียงลำดับ</b> (มี 8 ตัว นับตารางลำดับที่ 1 ถึง 8):</p>'
            '<div class="table-responsive mb-2">'
            '<table class="table table-sm table-bordered text-center align-middle mb-0">'
            '<thead class="table-light"><tr><th>ตารางลำดับที่</th><th>1</th><th>2</th><th>3</th><th>4</th><th>5</th><th>6</th><th>7</th><th>8</th></tr></thead>'
            '<tbody><tr><td><b>ค่าข้อมูล (ยังไม่เรียง)</b></td><td>34</td><td>12</td><td>56</td><td>6</td><td>41</td><td>18</td><td>20</td><td>9</td></tr></tbody>'
            '</table></div>'
            '<p class="mb-1"><b>ขั้นที่ 1:</b> นำชุดข้อมูลด้านบนมาเรียงจากน้อยไปมากก่อน จะได้ตารางที่พร้อมค้นหาดังนี้:</p>'
            '<div class="table-responsive mb-3">'
            '<table class="table table-sm table-bordered text-center align-middle mb-0">'
            '<thead class="table-success"><tr><th>ตารางลำดับที่</th><th>1</th><th>2</th><th>3</th><th>4</th><th>5</th><th>6</th><th>7</th><th>8</th></tr></thead>'
            '<tbody><tr><td><b>ค่าข้อมูล (เรียงแล้ว)</b></td><td>6</td><td>9</td><td>12</td><td>18</td><td>20</td><td>34</td><td>41</td><td>56</td></tr></tbody>'
            '</table></div>'
            '<h5>2. การกำหนดขอบเขต และการคิดตำแหน่งกลาง (mid)</h5>'
            '<ol>'
            '<li>กำหนดขอบเขตเริ่มต้น: ขอบซ้าย <b>left (L) = 1</b> (ตารางลำดับที่ 1) และขอบขวา <b>right (R) = N</b> (ตารางลำดับสุดท้าย)</li>'
            '<li>คำนวณหาตำแหน่งกึ่งกลาง <b>mid</b> ด้วยสูตร <b>[ (L+R)/2 ]</b> โดยเมื่อได้ผลหารลงท้ายด้วย .5 สามารถเลือกใช้ได้ 2 แบบ:'
            '<ul>'
            '<li><b>ปัดทศนิยมขึ้น (ค่าเริ่มต้นที่ใช้ในบทเรียนและใบงาน):</b> เช่น 4.5 ปัดทศนิยมขึ้น = <b>5</b></li>'
            '<li><b>ปัดทศนิยมลง:</b> เช่น 4.5 ปัดทศนิยมลง = <b>4</b> (สามารถสลับทดลองเทียบผลได้ในชุดจำลองด้านล่าง)</li>'
            '</ul></li>'
            '<li>นำค่าเป้าหมายมาเทียบกับค่าใน <b>ตารางลำดับที่ mid</b>:'
            '<ul>'
            '<li><b>ถ้าเป้าหมาย = ตารางลำดับที่ mid:</b> ตอบว่า <b>ใช่!</b> พบข้อมูลที่ตารางลำดับที่ mid แล้วจบการค้นหา</li>'
            '<li><b>ถ้าไม่ใช่ และ เป้าหมาย &lt; ตารางลำดับที่ mid:</b> ค่าเป้าหมายต้องอยู่ฝั่งซ้าย ให้ปรับ <b>right = ตารางลำดับที่ mid - 1</b></li>'
            '<li><b>ถ้าไม่ใช่ และ เป้าหมาย &gt; ตารางลำดับที่ mid:</b> ค่าเป้าหมายต้องอยู่ฝั่งขวา ให้ปรับ <b>left = ตารางลำดับที่ mid + 1</b></li>'
            '</ul></li>'
            '<li>ทำซ้ำข้อ 2–3 ไปเรื่อยๆ หากขอบซ้ายเลยขอบขวา (left มากกว่า right) แปลว่าไม่มีข้อมูลเหลือให้ค้นหาแล้ว ให้สรุปว่า<b>ไม่พบข้อมูล</b></li>'
            '</ol>'
            '<h5>3. ตัวอย่างการไล่ขั้นตอนแบบละเอียด (เป้าหมาย = 34, ปัดทศนิยมขึ้น)</h5>'
            '<p class="mb-2">ใช้ตารางที่เรียงแล้ว [6, 9, 12, 18, 20, 34, 41, 56] (L = 1, R = 8) เพื่อค้นหา <b>เป้าหมาย (34)</b>:</p>'
            '<div class="table-responsive mb-3">'
            '<table class="table table-sm table-bordered align-middle mb-0">'
            '<thead class="table-light"><tr><th>รอบที่</th><th>ขอบเขต L, R</th><th>วิธีคิดตำแหน่งกลาง (mid)</th><th>การเปรียบเทียบกับตารางลำดับที่ mid</th><th>การปรับขอบเขต</th></tr></thead>'
            '<tbody>'
            '<tr><td><b>รอบที่ 1</b></td><td>L = 1, R = 8</td><td>[ (L+R)/2 ] = [ (1+8)/2 ] = 4.5<br>ปัดทศนิยมขึ้น = <b>5</b></td><td>เป้าหมาย (34) = ตารางลำดับที่ 5 (20) &rarr; <b>ไม่ใช่</b></td><td>เป้าหมาย (34) &gt; ตารางลำดับที่ 5 (20)<br>ปรับ <b>left = ตารางลำดับที่ 5 + 1 = 6</b></td></tr>'
            '<tr><td><b>รอบที่ 2</b></td><td>L = 6, R = 8</td><td>[ (L+R)/2 ] = [ (6+8)/2 ] = <b>7</b></td><td>เป้าหมาย (34) = ตารางลำดับที่ 7 (41) &rarr; <b>ไม่ใช่</b></td><td>เป้าหมาย (34) &lt; ตารางลำดับที่ 7 (41)<br>ปรับ <b>right = ตารางลำดับที่ 7 - 1 = 6</b></td></tr>'
            '<tr class="table-success"><td><b>รอบที่ 3</b></td><td>L = 6, R = 6</td><td>[ (L+R)/2 ] = [ (6+6)/2 ] = <b>6</b></td><td>เป้าหมาย (34) = ตารางลำดับที่ 6 (34) &rarr; <b>ใช่!</b></td><td><b>พบข้อมูลที่ตารางลำดับที่ 6 (ใช้ 3 รอบ)</b></td></tr>'
            '</tbody></table></div>'
            '<h5>4. ทำไมวิธีนี้จึงเร็วกว่าการค้นหาแบบเรียงลำดับ?</h5>'
            '<p class="mb-0">เพราะทุกครั้งที่เปรียบเทียบไม่พบ ข้อมูลช่วงที่ต้องค้นหาจะ<b>ถูกตัดทิ้งไปครึ่งหนึ่งทันที</b> เช่น หากมีข้อมูล 1,000 ตัว การค้นหาแบบเรียงลำดับอาจต้องตรวจถึง 1,000 ครั้ง '
            'แต่การค้นหาแบบทวิภาคใช้การตรวจไม่เกิน <b>10 รอบ</b> เท่านั้น</p>'
        ),
    },
    {
        'key': LessonContent.INTERACTIVE_LEAP_YEAR,
        'slug': 'leap-year',
        'title': 'ปีอธิกสุรทิน',
        'icon': 'bi-calendar-check-fill',
        'is_game_menu': True,
        'setting_field': 'leap_year_menu_open',
        'summary': 'เรียนรู้ที่มา ผังงาน (Flowchart) และลำดับขั้นตอนการตรวจสอบปีอธิกสุรทิน ทั้งปี พ.ศ. และ ค.ศ. ทีละขั้น',
        'default_lesson_html': (
            '<div class="alert alert-primary py-2 px-3 mb-3">'
            '<strong>เป้าหมายการเรียนรู้:</strong> เข้าใจเหตุผลของการมีปีอธิกสุรทิน อ่านผังงาน (Flowchart) เงื่อนไขการตรวจสอบได้ถูกต้อง '
            'และสามารถคำนวณตัดสินได้ทั้งปีพุทธศักราช (พ.ศ.) และคริสต์ศักราช (ค.ศ.)'
            '</div>'
            '<h5>1. ทำไมต้องมีปีอธิกสุรทิน?</h5>'
            '<p>โลกโคจรรอบดวงอาทิตย์ครบ 1 รอบใช้เวลาประมาณ <b>365.2422 วัน</b> ซึ่งเกิน 365 วันอยู่เกือบ 6 ชั่วโมงทุกปี '
            'จึงต้องชดเชยด้วยการเพิ่มวันที่ <b>29 กุมภาพันธ์</b> เข้าไปในบางปี (รวมทั้งปีมี 366 วัน เรียกว่า <b>ปีอธิกสุรทิน</b>) เพื่อให้ปฏิทินตรงกับฤดูกาลอยู่เสมอ</p>'
            '<h5>2. ผังงาน (Flowchart) เงื่อนไขการคำนวณปีอธิกสุรทิน</h5>'
            '<p class="small text-muted mb-2">ไล่ตามลูกศรจากจุดเริ่มต้น: ตรวจสอบก่อนว่าปีที่รับมาเป็น <b>พ.ศ.</b> หรือ <b>ค.ศ.</b> หากเป็น พ.ศ. ให้แปลงเป็น ค.ศ. ก่อน แล้วตรวจหารด้วย 4, 100 และ 400 ตามลำดับ</p>'
            '<div class="lesson-flowchart-wrap my-3 text-center">'
            '<svg viewBox="0 0 760 760" width="760" height="760" style="max-width:100%;height:auto;" role="img" aria-label="ผังงานการตรวจสอบปีอธิกสุรทิน">'
            '<defs>'
            '<marker id="lyArrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
            '<path d="M 0 1 L 10 5 L 0 9 z" fill="#334155"></path>'
            '</marker>'
            '</defs>'
            '<rect x="160" y="15" width="200" height="40" rx="20" fill="#dbeafe" stroke="#1d4ed8" stroke-width="2"></rect>'
            '<text x="260" y="40" text-anchor="middle" font-size="15" font-weight="700" fill="#1e3a8a">เริ่มต้น / รับค่าปี</text>'
            '<line x1="260" y1="55" x2="260" y2="80" stroke="#334155" stroke-width="2" marker-end="url(#lyArrow)"></line>'
            '<polygon points="260,82 385,125 260,168 135,125" fill="#fef9c3" stroke="#ca8a04" stroke-width="2"></polygon>'
            '<text x="260" y="129" text-anchor="middle" font-size="14" font-weight="700" fill="#713f12">เป็นปี พ.ศ. หรือ ค.ศ. ?</text>'
            '<line x1="385" y1="125" x2="468" y2="125" stroke="#334155" stroke-width="2" marker-end="url(#lyArrow)"></line>'
            '<text x="426" y="116" text-anchor="middle" font-size="13" font-weight="700" fill="#b45309">พ.ศ.</text>'
            '<rect x="470" y="97" width="240" height="56" rx="8" fill="#e0f2fe" stroke="#0284c7" stroke-width="2"></rect>'
            '<text x="590" y="121" text-anchor="middle" font-size="14" font-weight="700" fill="#0c4a6e">แปลงเป็นปี ค.ศ.</text>'
            '<text x="590" y="141" text-anchor="middle" font-size="13" fill="#0369a1">(นำปี พ.ศ. ลบด้วย 543)</text>'
            '<path d="M 590 153 L 590 190 L 263 190" fill="none" stroke="#334155" stroke-width="2" marker-end="url(#lyArrow)"></path>'
            '<line x1="260" y1="168" x2="260" y2="210" stroke="#334155" stroke-width="2" marker-end="url(#lyArrow)"></line>'
            '<text x="240" y="186" text-anchor="end" font-size="13" font-weight="700" fill="#15803d">ค.ศ.</text>'
            '<polygon points="260,212 385,255 260,298 135,255" fill="#fef9c3" stroke="#ca8a04" stroke-width="2"></polygon>'
            '<text x="260" y="259" text-anchor="middle" font-size="14" font-weight="700" fill="#713f12">ปี ค.ศ. หารด้วย 4 ลงตัว ?</text>'
            '<line x1="385" y1="255" x2="468" y2="255" stroke="#334155" stroke-width="2" marker-end="url(#lyArrow)"></line>'
            '<text x="426" y="246" text-anchor="middle" font-size="13" font-weight="700" fill="#dc2626">ไม่ใช่</text>'
            '<rect x="470" y="229" width="240" height="52" rx="10" fill="#f1f5f9" stroke="#64748b" stroke-width="2"></rect>'
            '<text x="590" y="252" text-anchor="middle" font-size="14" font-weight="700" fill="#1e293b">เป็นปีปกติ</text>'
            '<text x="590" y="271" text-anchor="middle" font-size="13" fill="#475569">(เดือนกุมภาพันธ์มี 28 วัน)</text>'
            '<line x1="260" y1="298" x2="260" y2="340" stroke="#334155" stroke-width="2" marker-end="url(#lyArrow)"></line>'
            '<text x="242" y="324" text-anchor="end" font-size="13" font-weight="700" fill="#15803d">ใช่</text>'
            '<polygon points="260,342 385,385 260,428 135,385" fill="#fef9c3" stroke="#ca8a04" stroke-width="2"></polygon>'
            '<text x="260" y="389" text-anchor="middle" font-size="14" font-weight="700" fill="#713f12">ปี ค.ศ. หารด้วย 100 ลงตัว ?</text>'
            '<line x1="385" y1="385" x2="468" y2="385" stroke="#334155" stroke-width="2" marker-end="url(#lyArrow)"></line>'
            '<text x="426" y="376" text-anchor="middle" font-size="13" font-weight="700" fill="#dc2626">ไม่ใช่</text>'
            '<rect x="470" y="359" width="240" height="52" rx="10" fill="#dcfce7" stroke="#16a34a" stroke-width="2"></rect>'
            '<text x="590" y="382" text-anchor="middle" font-size="14" font-weight="700" fill="#14532d">เป็นปีอธิกสุรทิน</text>'
            '<text x="590" y="401" text-anchor="middle" font-size="13" fill="#166534">(เดือนกุมภาพันธ์มี 29 วัน)</text>'
            '<line x1="260" y1="428" x2="260" y2="470" stroke="#334155" stroke-width="2" marker-end="url(#lyArrow)"></line>'
            '<text x="242" y="454" text-anchor="end" font-size="13" font-weight="700" fill="#15803d">ใช่</text>'
            '<polygon points="260,472 385,515 260,558 135,515" fill="#fef9c3" stroke="#ca8a04" stroke-width="2"></polygon>'
            '<text x="260" y="519" text-anchor="middle" font-size="14" font-weight="700" fill="#713f12">ปี ค.ศ. หารด้วย 400 ลงตัว ?</text>'
            '<line x1="385" y1="515" x2="468" y2="515" stroke="#334155" stroke-width="2" marker-end="url(#lyArrow)"></line>'
            '<text x="426" y="506" text-anchor="middle" font-size="13" font-weight="700" fill="#dc2626">ไม่ใช่</text>'
            '<rect x="470" y="489" width="240" height="52" rx="10" fill="#f1f5f9" stroke="#64748b" stroke-width="2"></rect>'
            '<text x="590" y="512" text-anchor="middle" font-size="14" font-weight="700" fill="#1e293b">เป็นปีปกติ</text>'
            '<text x="590" y="531" text-anchor="middle" font-size="13" fill="#475569">(เดือนกุมภาพันธ์มี 28 วัน)</text>'
            '<line x1="260" y1="558" x2="260" y2="600" stroke="#334155" stroke-width="2" marker-end="url(#lyArrow)"></line>'
            '<text x="242" y="584" text-anchor="end" font-size="13" font-weight="700" fill="#15803d">ใช่</text>'
            '<rect x="140" y="602" width="240" height="52" rx="10" fill="#dcfce7" stroke="#16a34a" stroke-width="2"></rect>'
            '<text x="260" y="625" text-anchor="middle" font-size="14" font-weight="700" fill="#14532d">เป็นปีอธิกสุรทิน</text>'
            '<text x="260" y="644" text-anchor="middle" font-size="13" fill="#166534">(เดือนกุมภาพันธ์มี 29 วัน)</text>'
            '<line x1="710" y1="255" x2="732" y2="255" stroke="#334155" stroke-width="2"></line>'
            '<line x1="710" y1="385" x2="732" y2="385" stroke="#334155" stroke-width="2"></line>'
            '<line x1="710" y1="515" x2="732" y2="515" stroke="#334155" stroke-width="2"></line>'
            '<path d="M 732 255 L 732 716 L 362 716" fill="none" stroke="#334155" stroke-width="2" marker-end="url(#lyArrow)"></path>'
            '<line x1="260" y1="654" x2="260" y2="694" stroke="#334155" stroke-width="2" marker-end="url(#lyArrow)"></line>'
            '<rect x="160" y="696" width="200" height="40" rx="20" fill="#dbeafe" stroke="#1d4ed8" stroke-width="2"></rect>'
            '<text x="260" y="721" text-anchor="middle" font-size="15" font-weight="700" fill="#1e3a8a">จบการทำงาน</text>'
            '</svg>'
            '</div>'
            '<h5>3. ขั้นตอนการตรวจสอบตามผังงานทีละข้อ</h5>'
            '<ol>'
            '<li><b>ขั้นที่ 1 ตรวจชนิดของปี:</b> ถ้าเป็นปี <b>พ.ศ.</b> ให้ลบด้วย <b>543</b> ก่อนเพื่อให้ได้ปี <b>ค.ศ.</b> แต่ถ้าเป็น <b>ค.ศ.</b> อยู่แล้วให้ใช้ค่านั้นได้เลย</li>'
            '<li><b>ขั้นที่ 2 ตรวจหารด้วย 4:</b> นำปี ค.ศ. หารด้วย 4 ถ้า<b>หารไม่ลงตัว</b> (มีเศษเหลือ) ให้ตอบทันทีว่าเป็น<b>ปีปกติ (กุมภาพันธ์มี 28 วัน)</b></li>'
            '<li><b>ขั้นที่ 3 ตรวจหารด้วย 100:</b> ถ้าหาร 4 ลงตัว ให้นำไปหารด้วย 100 ต่อ ถ้า<b>หาร 100 ไม่ลงตัว</b> ให้ตอบว่าเป็น<b>ปีอธิกสุรทิน (กุมภาพันธ์มี 29 วัน)</b></li>'
            '<li><b>ขั้นที่ 4 ตรวจหารด้วย 400:</b> เฉพาะปีที่หาร 100 ลงตัว (ลงท้ายด้วย 00) ให้นำไปหารด้วย 400 ถ้า<b>หารลงตัว</b> เป็น<b>ปีอธิกสุรทิน (29 วัน)</b> ถ้าไม่ลงตัวเป็น<b>ปีปกติ (28 วัน)</b></li>'
            '</ol>'
            '<h5>4. ตารางตัวอย่างครบทั้ง 4 กรณี</h5>'
            '<div class="table-responsive">'
            '<table class="table table-sm table-bordered align-middle mb-0">'
            '<thead class="table-light"><tr><th>ปีตัวอย่าง</th><th>หารด้วย 4</th><th>หารด้วย 100</th><th>หารด้วย 400</th><th>ผลสรุป</th></tr></thead>'
            '<tbody>'
            '<tr><td>ค.ศ. 2023 (พ.ศ. 2566)</td><td>ไม่ลงตัว (เศษ 3)</td><td>ไม่ต้องตรวจต่อ</td><td>ไม่ต้องตรวจต่อ</td><td><span class="badge bg-secondary">ปีปกติ (28 วัน)</span></td></tr>'
            '<tr class="table-success"><td>ค.ศ. 2024 (พ.ศ. 2567)</td><td>ลงตัว (เศษ 0)</td><td>ไม่ลงตัว (เศษ 24)</td><td>ไม่ต้องตรวจต่อ</td><td><span class="badge bg-success">อธิกสุรทิน (29 วัน)</span></td></tr>'
            '<tr><td>ค.ศ. 1900 (พ.ศ. 2443)</td><td>ลงตัว (เศษ 0)</td><td>ลงตัว (เศษ 0)</td><td>ไม่ลงตัว (เศษ 300)</td><td><span class="badge bg-secondary">ปีปกติ (28 วัน)</span></td></tr>'
            '<tr class="table-success"><td>ค.ศ. 2000 (พ.ศ. 2543)</td><td>ลงตัว (เศษ 0)</td><td>ลงตัว (เศษ 0)</td><td>ลงตัว (เศษ 0)</td><td><span class="badge bg-success">อธิกสุรทิน (29 วัน)</span></td></tr>'
            '</tbody></table></div>'
        ),
    },
    {
        'key': LessonContent.INTERACTIVE_BUBBLE_SORT,
        'slug': 'bubble-sort',
        'title': 'การเรียงลำดับแบบฟอง',
        'icon': 'bi-arrow-left-right',
        'is_game_menu': False,
        'setting_field': '',
        'summary': 'เปรียบเทียบคู่ที่อยู่ติดกันทีละคู่ตั้งแต่ index 1 แล้วสลับเมื่อผิดลำดับ และทำงานเปรียบเทียบต่อจนครบ N รอบ',
        'default_lesson_html': (
            '<div class="alert alert-primary py-2 px-3 mb-3">'
            '<strong>เป้าหมายการเรียนรู้:</strong> เข้าใจขั้นตอนการเปรียบเทียบและสลับคู่ติดกันของการเรียงลำดับแบบฟอง (นับตำแหน่งจาก index 1) '
            'และสามารถไล่ผลลัพธ์ทีละรอบจนครบทั้ง <b>N รอบ</b> ได้ด้วยตนเอง'
            '</div>'
            '<h5>1. หลักการทำงานของการเรียงลำดับแบบฟอง</h5>'
            '<p>การเรียงลำดับแบบฟองทำงานโดยไล่เปรียบเทียบตัวเลข<b>คู่ที่อยู่ติดกัน</b>ทีละคู่ จากซ้ายไปขวา (เริ่มจากคู่ลำดับที่ 1 กับ 2 ไปจนถึงคู่สุดท้าย):</p>'
            '<ul>'
            '<li><b>ถ้าต้องการเรียงจากน้อยไปมาก:</b> เมื่อตัวซ้าย มากกว่า ตัวขวา ให้สลับที่กันทันที (ตัวเลขที่มากกว่าจะค่อยๆ เลื่อนไปด้านขวาเหมือนฟองอากาศที่ลอยขึ้น)</li>'
            '<li><b>ถ้าต้องการเรียงจากมากไปน้อย:</b> เมื่อตัวซ้าย น้อยกว่า ตัวขวา ให้สลับที่กันทันที</li>'
            '</ul>'
            '<div class="alert alert-warning py-2 px-3 mb-3">'
            '<i class="bi bi-exclamation-circle-fill me-1"></i><b>กฎสำคัญที่ต้องจำ (ทำจนครบ N รอบ):</b> '
            'หากข้อมูลเรียงลำดับถูกต้องแล้วตั้งแต่รอบกลางๆ <b>ก็ยังต้องทำงานต่อและเปรียบเทียบทีละคู่ต่อไปจนครบ N รอบ</b> '
            'จะไม่หยุดกลางคัน'
            '</div>'
            '<h5>2. ขั้นตอนการทำตามทีละขั้น</h5>'
            '<ol>'
            '<li>นับจำนวนตัวเลขทั้งหมดว่ามีกี่ตัว (ให้เท่ากับ <b>N</b> ตัว)</li>'
            '<li>ในแต่ละรอบ ให้ไล่เทียบคู่ติดกันทีละคู่ ตั้งแต่คู่ (ลำดับที่ 1 กับ 2), (ลำดับที่ 2 กับ 3), ... ไปจนถึงคู่สุดท้าย</li>'
            '<li>ถ้าลำดับของคู่นั้นยังไม่ตรงตามทิศทางที่ต้องการ ให้สลับตัวเลขสองตัวนั้นทันที ถ้าถูกต้องแล้วไม่ต้องสลับ</li>'
            '<li>เมื่อจบ 1 รอบ ให้เริ่มรอบใหม่ตั้งแต่คู่ (ลำดับที่ 1 กับ 2) อีกครั้ง และทำซ้ำเช่นนี้ไปเรื่อยๆ จน<b>ครบ N รอบ</b></li>'
            '</ol>'
            '<h5>3. ตัวอย่างการไล่ขั้นตอน (เรียงน้อยไปมาก, ข้อมูล 5 ตัว)</h5>'
            '<p class="mb-1">ข้อมูลเริ่มต้น: <b>[14, 7, 25, 9, 18]</b> (N = 5 ตัว จึงต้องทำงานทั้งหมด 5 รอบ)</p>'
            '<div class="table-responsive mb-3">'
            '<table class="table table-sm table-bordered align-middle mb-0">'
            '<thead class="table-light"><tr><th>รอบที่</th><th>การเปรียบเทียบและสลับทีละคู่</th><th>ผลลัพธ์หลังจบรอบ</th><th>จำนวนการสลับ</th></tr></thead>'
            '<tbody>'
            '<tr><td>รอบ 1</td><td>(14, 7) สลับ &rarr; 7, 14 | (14, 25) ไม่สลับ | (25, 9) สลับ &rarr; 9, 25 | (25, 18) สลับ &rarr; 18, 25</td><td><b>[7, 14, 9, 18, 25]</b></td><td>3 ครั้ง</td></tr>'
            '<tr><td>รอบ 2</td><td>(7, 14) ไม่สลับ | (14, 9) สลับ &rarr; 9, 14 | (14, 18) ไม่สลับ | (18, 25) ไม่สลับ</td><td><b>[7, 9, 14, 18, 25]</b></td><td>1 ครั้ง</td></tr>'
            '<tr><td>รอบ 3</td><td>เทียบทุกคู่ (7, 9), (9, 14), (14, 18), (18, 25) — ข้อมูลเรียงแล้วแต่<b>ยังทำงานเปรียบเทียบต่อ</b></td><td><b>[7, 9, 14, 18, 25]</b></td><td>0 ครั้ง</td></tr>'
            '<tr><td>รอบ 4</td><td>เทียบทุกคู่ (7, 9), (9, 14), (14, 18), (18, 25) — ทำงานเปรียบเทียบต่อ</td><td><b>[7, 9, 14, 18, 25]</b></td><td>0 ครั้ง</td></tr>'
            '<tr class="table-success"><td>รอบ 5</td><td>เทียบทุกคู่ (7, 9), (9, 14), (14, 18), (18, 25) — <b>ครบ N = 5 รอบแล้ว</b></td><td><b>[7, 9, 14, 18, 25]</b></td><td>0 ครั้ง</td></tr>'
            '</tbody></table></div>'
            '<h5>4. สรุปภาพรวม</h5>'
            '<p class="mb-0">สำหรับข้อมูล N ตัว จะทำทั้งหมด <b>N รอบ</b> และในแต่ละรอบจะเปรียบเทียบ <b>N - 1 คู่</b> รวมมีการเปรียบเทียบทั้งหมดเท่ากับ N &times; (N - 1) ครั้ง</p>'
        ),
    },
    {
        'key': LessonContent.INTERACTIVE_SELECTION_SORT,
        'slug': 'selection-sort',
        'title': 'การเรียงลำดับแบบเลือก',
        'icon': 'bi-check2-circle',
        'is_game_menu': False,
        'setting_field': '',
        'summary': 'ในรอบที่ 1 หาตัวที่น้อยสุดหรือมากสุดมาสลับกับตัวลำดับที่ 1 และทำต่อทีละตำแหน่งจนครบ N รอบ',
        'default_lesson_html': (
            '<div class="alert alert-primary py-2 px-3 mb-3">'
            '<strong>เป้าหมายการเรียนรู้:</strong> เข้าใจหลักการเลือกตัวเลขที่น้อยที่สุดหรือมากที่สุดของแต่ละรอบ แล้วนำมาสลับเข้าตำแหน่งที่ถูกต้องทีละรอบ '
            'จนครบทั้ง <b>N รอบ</b> (index เริ่มที่ 1)'
            '</div>'
            '<h5>1. หลักการทำงานของการเรียงลำดับแบบเลือก</h5>'
            '<p>การเรียงลำดับแบบเลือกจะแบ่งกลุ่มตัวเลขออกเป็น 2 ส่วน คือ <b>ส่วนหน้าที่เรียงลำดับแล้ว</b> และ<b>ส่วนหลังที่ยังไม่เรียง</b> โดยมีหลักการดังนี้:</p>'
            '<ul>'
            '<li><b>ถ้าเรียงจากน้อยไปมาก:</b> ในแต่ละรอบให้มองหาตัวที่มีค่า<b>น้อยที่สุด</b>ในส่วนที่ยังไม่เรียง</li>'
            '<li><b>ถ้าเรียงจากมากไปน้อย:</b> ในแต่ละรอบให้มองหาตัวที่มีค่า<b>มากที่สุด</b>ในส่วนที่ยังไม่เรียง</li>'
            '<li><b>ในรอบที่ 1</b> ให้นำตัวที่เลือกได้มา<b>สลับกับตัวลำดับที่ 1</b> (index 1)</li>'
            '<li>ในรอบที่ 2 นำตัวที่เลือกได้จากส่วนที่เหลือมาสลับกับตัวลำดับที่ 2 ทำต่อแบบเดียวกันไปเรื่อยๆ <b>จนครบ N รอบ</b></li>'
            '</ul>'
            '<h5>2. ขั้นตอนการทำตามทีละขั้น</h5>'
            '<ol>'
            '<li><b>รอบที่ 1:</b> ดูข้อมูลทั้งหมดตั้งแต่ลำดับที่ 1 ถึง N หาตัวที่น้อยที่สุด (หรือมากที่สุดตามทิศทางที่เรียง) แล้วสลับกับตัวลำดับที่ 1</li>'
            '<li><b>รอบที่ 2:</b> ปล่อยลำดับที่ 1 ไว้ (เรียงแล้ว) จากนั้นดูช่วงลำดับที่ 2 ถึง N หาตัวที่น้อยที่สุด (หรือมากที่สุด) มาสลับกับตัวลำดับที่ 2</li>'
            '<li><b>รอบถัดไป (รอบที่ i):</b> หาตัวสุดขั้วในช่วงลำดับที่ i ถึง N แล้วสลับกับตัวลำดับที่ i (ถ้าตัวนั้นอยู่ที่ตำแหน่ง i อยู่แล้ว ก็สลับกับตัวเองคือไม่เปลี่ยนแปลง)</li>'
            '<li>ทำต่อเนื่องจน<b>ครบ N รอบ</b> (ในรอบที่ N เหลือตัวสุดท้ายเพียงตัวเดียว จึงสลับกับตัวเองเป็นอันเสร็จสมบูรณ์)</li>'
            '</ol>'
            '<h5>3. ตัวอย่างการไล่ขั้นตอน (เรียงน้อยไปมาก, ข้อมูล 5 ตัว)</h5>'
            '<p class="mb-1">ข้อมูลเริ่มต้น: <b>[14, 7, 25, 9, 18]</b> (N = 5 ตัว, index 1 ถึง 5)</p>'
            '<div class="table-responsive mb-3">'
            '<table class="table table-sm table-bordered align-middle mb-0">'
            '<thead class="table-light"><tr><th>รอบที่</th><th>ช่วงที่พิจารณาหาค่า</th><th>ค่าที่น้อยที่สุดที่เลือกได้</th><th>การสลับตำแหน่ง</th><th>ผลลัพธ์หลังจบรอบ</th></tr></thead>'
            '<tbody>'
            '<tr><td>รอบ 1</td><td>ลำดับ 1..5: [14, 7, 25, 9, 18]</td><td>7 (อยู่ที่ลำดับ 2)</td><td>สลับลำดับ 1 กับ ลำดับ 2</td><td><b>[7, 14, 25, 9, 18]</b></td></tr>'
            '<tr><td>รอบ 2</td><td>ลำดับ 2..5: [14, 25, 9, 18]</td><td>9 (อยู่ที่ลำดับ 4)</td><td>สลับลำดับ 2 กับ ลำดับ 4</td><td><b>[7, 9, 25, 14, 18]</b></td></tr>'
            '<tr><td>รอบ 3</td><td>ลำดับ 3..5: [25, 14, 18]</td><td>14 (อยู่ที่ลำดับ 4)</td><td>สลับลำดับ 3 กับ ลำดับ 4</td><td><b>[7, 9, 14, 25, 18]</b></td></tr>'
            '<tr><td>รอบ 4</td><td>ลำดับ 4..5: [25, 18]</td><td>18 (อยู่ที่ลำดับ 5)</td><td>สลับลำดับ 4 กับ ลำดับ 5</td><td><b>[7, 9, 14, 18, 25]</b></td></tr>'
            '<tr class="table-success"><td>รอบ 5</td><td>ลำดับ 5..5: [25]</td><td>25 (อยู่ที่ลำดับ 5)</td><td>สลับกับตัวเอง (ครบ N รอบ)</td><td><b>[7, 9, 14, 18, 25]</b></td></tr>'
            '</tbody></table></div>'
            '<p class="small text-muted mb-2"><i>ตัวอย่างแบบเรียงมากไปน้อย:</i> จากชุดข้อมูลเดียวกัน [14, 7, 25, 9, 18] ใน<b>รอบที่ 1</b> จะเลือกค่าที่<b>มากที่สุด</b>คือ <b>25</b> (ลำดับ 3) มา<b>สลับกับตัวลำดับที่ 1</b> (14) ได้เป็น [25, 7, 14, 9, 18] แล้วทำต่อจนครบ 5 รอบ</p>'
            '<h5>4. จุดเด่นของการเรียงลำดับแบบเลือก</h5>'
            '<p class="mb-0">ในแต่ละรอบจะมีการสลับตำแหน่ง<b>ไม่เกิน 1 ครั้ง</b> จึงเหมาะกับงานที่ต้องการย้ายข้อมูลให้น้อยครั้งที่สุด</p>'
        ),
    },
    {
        'key': LessonContent.INTERACTIVE_INSERTION_SORT,
        'slug': 'insertion-sort',
        'title': 'การเรียงลำดับแบบแทรก',
        'icon': 'bi-box-arrow-in-down',
        'is_game_menu': False,
        'setting_field': '',
        'summary': 'ถือว่าลำดับที่ 1 เรียงแล้ว แล้วหยิบตัวถัดไปมาเทียบและเลื่อนตัวด้านซ้ายเพื่อแทรกลงในตำแหน่งที่ถูกต้อง',
        'default_lesson_html': (
            '<div class="alert alert-primary py-2 px-3 mb-3">'
            '<strong>เป้าหมายการเรียนรู้:</strong> เข้าใจวิธีคิดแบบการจัดเรียงไพ่ในมือของการเรียงลำดับแบบแทรก (นับตำแหน่งเริ่มที่ index 1) '
            'และสามารถไล่การเลื่อนและการแทรกข้อมูลทีละตัวได้ถูกต้อง'
            '</div>'
            '<h5>1. หลักการทำงานของการเรียงลำดับแบบแทรก</h5>'
            '<p>การเรียงลำดับแบบแทรกมีลักษณะเหมือนเวลาเราหยิบไพ่ขึ้นมาทีละใบแล้วเสียบแทรกเข้าไปในกลุ่มไพ่บนมือที่เรียงไว้แล้ว โดยเริ่มจากถือว่าตัวเลข<b>ลำดับที่ 1</b> เรียงลำดับถูกต้องอยู่แล้ว</p>'
            '<h5>2. ขั้นตอนการทำตามทีละขั้น</h5>'
            '<ol>'
            '<li><b>เริ่มต้น:</b> ถือว่าข้อมูลลำดับที่ 1 อยู่ในกลุ่มที่เรียงแล้ว</li>'
            '<li><b>หยิบข้อมูลตัวถัดไป</b> (ตั้งแต่ลำดับที่ 2, 3, ... จนถึงตัวสุดท้าย) ขึ้นมาพักไว้ เรียกค่านี้ว่า <b>ค่าที่ต้องการแทรก (key)</b> ทำให้ช่องเดิมกลายเป็นช่องว่าง</li>'
            '<li><b>เปรียบเทียบกับตัวด้านซ้ายทีละตัว</b> (ไล่ถอยหลังจากขวาไปซ้าย):'
            '<ul>'
            '<li><b>ถ้าเรียงน้อยไปมาก:</b> ตัวด้านซ้ายใดที่<b>มากกว่า</b>ค่าที่หยิบมา ให้เลื่อนตัวนั้นขยับไปทางขวา 1 ช่อง</li>'
            '<li><b>ถ้าเรียงมากไปน้อย:</b> ตัวด้านซ้ายใดที่<b>น้อยกว่า</b>ค่าที่หยิบมา ให้เลื่อนตัวนั้นขยับไปทางขวา 1 ช่อง</li>'
            '</ul></li>'
            '<li><b>เสียบแทรก:</b> เมื่อเจอตัวด้านซ้ายที่ไม่ต้องเลื่อนแล้ว (หรือเลื่อนจนถึงหัวแถวลำดับที่ 1 แล้ว) ให้นำค่าที่หยิบมาเสียบลงในช่องว่างทันที</li>'
            '<li>ทำซ้ำข้อ 2–4 จนครบทุกตัว ข้อมูลทั้งหมดจะเรียงลำดับสมบูรณ์</li>'
            '</ol>'
            '<h5>3. ตัวอย่างการไล่ขั้นตอนทีละรอบ (เรียงน้อยไปมาก, ข้อมูล 5 ตัว)</h5>'
            '<p class="mb-1">ข้อมูลเริ่มต้น: <b>[14, 7, 25, 9, 18]</b> (ถือว่าลำดับที่ 1 คือ 14 เรียงแล้ว)</p>'
            '<div class="table-responsive mb-3">'
            '<table class="table table-sm table-bordered align-middle mb-0">'
            '<thead class="table-light"><tr><th>รอบที่</th><th>หยิบค่าที่ต้องการแทรก</th><th>การเทียบและเลื่อนตัวด้านซ้าย</th><th>ตำแหน่งที่แทรก</th><th>ผลลัพธ์หลังแทรก</th></tr></thead>'
            '<tbody>'
            '<tr><td>1 (ตัวที่ 2)</td><td>หยิบ <b>7</b></td><td>14 มากกว่า 7 &rarr; เลื่อน 14 ไปลำดับที่ 2</td><td>แทรกที่ index 1</td><td><b>[7, 14, 25, 9, 18]</b></td></tr>'
            '<tr><td>2 (ตัวที่ 3)</td><td>หยิบ <b>25</b></td><td>14 ไม่มากกว่า 25 &rarr; หยุด (ไม่ต้องเลื่อน)</td><td>แทรกที่ index 3</td><td><b>[7, 14, 25, 9, 18]</b></td></tr>'
            '<tr><td>3 (ตัวที่ 4)</td><td>หยิบ <b>9</b></td><td>25 มากกว่า 9 (เลื่อนไป 4), 14 มากกว่า 9 (เลื่อนไป 3), หยุดที่ 7</td><td>แทรกที่ index 2</td><td><b>[7, 9, 14, 25, 18]</b></td></tr>'
            '<tr class="table-success"><td>4 (ตัวที่ 5)</td><td>หยิบ <b>18</b></td><td>25 มากกว่า 18 (เลื่อนไป 5), หยุดที่ 14</td><td>แทรกที่ index 4</td><td><b>[7, 9, 14, 18, 25]</b></td></tr>'
            '</tbody></table></div>'
            '<h5>4. จุดเด่นของการเรียงลำดับแบบแทรก</h5>'
            '<p class="mb-0">หากชุดข้อมูลตั้งต้นเกือบจะเรียงลำดับอยู่แล้ว วิธีนี้จะทำงานได้<b>เร็วมาก</b>เพราะแทบไม่ต้องเลื่อนตัวเลขด้านซ้ายเลย</p>'
        ),
    },
]

_ALGO_META_BY_KEY = {m['key']: m for m in ALGO_MODULES_META}
_ALGO_META_BY_SLUG = {m['slug']: m for m in ALGO_MODULES_META}


def get_algo_module_meta(slug_or_key):
    raw = (slug_or_key or '').strip().lower()
    return _ALGO_META_BY_SLUG.get(raw) or _ALGO_META_BY_KEY.get(raw.replace('-', '_'))


def renumber_lessons_units(academic_year=None, semester=None):
    """จัดลำดับ unit_number ของบทเรียนในปีการศึกษาและภาคเรียนให้ต่อเนื่อง 1, 2, 3, ... ตามลำดับปัจจุบัน"""
    yr = (academic_year or get_current_academic_year()).strip()
    sem = (semester or get_current_semester()).strip() or '2'
    lessons = list(LessonContent.objects.filter(academic_year=yr, semester=sem).order_by('unit_number', 'id'))
    changed = []
    for idx, lesson in enumerate(lessons, start=1):
        if lesson.unit_number != idx:
            lesson.unit_number = idx
            LessonContent.objects.filter(pk=lesson.pk).update(unit_number=idx)
            changed.append(lesson.id)
    return [{'id': l.id, 'unit_number': l.unit_number} for l in lessons]


@transaction.atomic
def move_lesson_order(lesson, direction):
    """เลื่อนบทเรียนขึ้นหรือลง 1 ตำแหน่ง แล้วปรับ unit_number (หน่วยที่ X) ใหม่ทั้งหมด"""
    yr = lesson.academic_year or get_current_academic_year()
    sem = getattr(lesson, 'semester', '') or get_current_semester()
    lessons = list(LessonContent.objects.filter(academic_year=yr, semester=sem).order_by('unit_number', 'id'))
    pos = next((i for i, item in enumerate(lessons) if item.id == lesson.id), None)
    if pos is None:
        return []
    dir_clean = (direction or '').strip().lower()
    if dir_clean == 'up' and pos > 0:
        lessons[pos - 1], lessons[pos] = lessons[pos], lessons[pos - 1]
    elif dir_clean == 'down' and pos < len(lessons) - 1:
        lessons[pos + 1], lessons[pos] = lessons[pos], lessons[pos + 1]
    for idx, item in enumerate(lessons, start=1):
        if item.unit_number != idx:
            item.unit_number = idx
            LessonContent.objects.filter(pk=item.pk).update(unit_number=idx)
    return [{'id': item.id, 'unit_number': item.unit_number} for item in lessons]


def renumber_activities_order(academic_year=None, score_period_id=None, semester=None):
    """จัดลำดับ order_no ของใบงานในช่วงคะแนนที่กำหนดให้ต่อเนื่อง 1, 2, 3, ..."""
    yr = (academic_year or get_current_academic_year()).strip()
    sem = (semester or get_current_semester()).strip() or '2'
    qs = LearningActivity.objects.filter(academic_year=yr, semester=sem)
    if score_period_id is None:
        qs = qs.filter(score_period__isnull=True)
    else:
        qs = qs.filter(score_period_id=score_period_id)
    acts = list(qs.order_by('order_no', 'id'))
    for idx, act in enumerate(acts, start=1):
        if act.order_no != idx:
            act.order_no = idx
            LearningActivity.objects.filter(pk=act.pk).update(order_no=idx)
    return [{'id': act.id, 'order_no': act.order_no} for act in acts]


@transaction.atomic
def move_activity_order(activity, direction):
    """เลื่อนใบงานขึ้นหรือลง 1 ตำแหน่ง แล้วปรับ order_no (หน่วยที่ X) ของช่วงคะแนนนั้น"""
    yr = activity.academic_year or get_current_academic_year()
    sem = getattr(activity, 'semester', '') or get_current_semester()
    qs = LearningActivity.objects.filter(academic_year=yr, semester=sem)
    if activity.score_period_id is None:
        qs = qs.filter(score_period__isnull=True)
    else:
        qs = qs.filter(score_period_id=activity.score_period_id)
    acts = list(qs.order_by('order_no', 'id'))
    pos = next((i for i, item in enumerate(acts) if item.id == activity.id), None)
    if pos is None:
        return []
    dir_clean = (direction or '').strip().lower()
    if dir_clean == 'up' and pos > 0:
        acts[pos - 1], acts[pos] = acts[pos], acts[pos - 1]
    elif dir_clean == 'down' and pos < len(acts) - 1:
        acts[pos + 1], acts[pos] = acts[pos], acts[pos + 1]
    for idx, item in enumerate(acts, start=1):
        if item.order_no != idx:
            item.order_no = idx
            LearningActivity.objects.filter(pk=item.pk).update(order_no=idx)
    return [{'id': item.id, 'order_no': item.order_no} for item in acts]


DEFAULT_CLANG_LESSONS_META = [
    ('100 ภาษาคอมพิวเตอร์', 'https://youtu.be/ZsUw-7bJFzI?si=SZMLJuhEPVRUoYZq', 'ทำความรู้จักภาษาคอมพิวเตอร์ ระดับของภาษา และการแปลภาษาโปรแกรม'),
    ('101 ขั้นตอนการพัฒนาโปรแกรม', 'https://youtu.be/Rn_dt9MZYtg?si=WOe2frM-aNkXnfnc', 'ขั้นตอนการวิเคราะห์ปัญหา ออกแบบ เขียนโปรแกรม ทดสอบ และจัดทำเอกสาร'),
    ('110 ประวัติภาษาซี', 'https://youtu.be/jyc3thtmGQE?si=IWJlGrxoRWL1pnye', 'ความเป็นมา จุดเด่น และวิวัฒนาการของภาษาซีในการพัฒนาซอฟต์แวร์'),
    ('111 ส่วนประกอบภาษาซี', 'https://youtu.be/mB0mUGYmM1c?si=GrE-i9JKE0_ovbdD', 'โครงสร้างหลักของโปรแกรมภาษาซี Header File, main() และคำสั่งพื้นฐาน'),
    ('200 printf', 'https://youtu.be/6jjU4GsFjdk?si=nUK_CuxPaj7OWOW3', 'การแสดงผลข้อมูลออกทางหน้าจอด้วยฟังก์ชัน printf() และรหัสควบคุมรูปแบบ'),
    ('210 ตัวแปร', 'https://youtu.be/vA9pc508GF8?si=eqsusveetJDJ6GFi', 'หลักการตั้งชื่อ ชนิดข้อมูล และการประกาศตัวแปรในภาษาซี'),
    ('300 ตัวแปรกับการคำนวณ', 'https://youtu.be/_0qkIEiPVaY?si=FoWwQSofeg_n4LAA', 'ตัวดำเนินการทางคณิตศาสตร์ ลำดับความสำคัญ และการคำนวณค่าตัวแปร'),
    ('301 ตัวแปรกับรูปแบบย่อ', 'https://youtu.be/gt0_TpnEMCg?si=ip8SBs4WIgEJXyuO', 'ตัวดำเนินการแบบย่อ (+=, -=, *=, /=, ++, --) และการประยุกต์ใช้'),
    ('310 scanf', 'https://youtu.be/F3BF5FQYq4A?si=hVu0Y_ybnT4qkOAY', 'การรับข้อมูลจากผู้ใช้ทางแป้นพิมพ์ด้วยฟังก์ชัน scanf() และรหัส Format Specifier'),
    ('410 if', 'https://youtu.be/ngSlVlVQgI0?si=l94GNV0BhJVik06a', 'โครงสร้างควบคุมแบบทางเลือกเดี่ยวด้วยคำสั่ง if และตัวดำเนินการเปรียบเทียบ'),
    ('420 if else 1', 'https://youtu.be/Lgcef2ZkaAc?si=9ASKWRxOAdkA8_aG', 'โครงสร้างควบคุมแบบ 2 ทางเลือกด้วย if...else พื้นฐาน'),
    ('421 if else 2', 'https://youtu.be/6OJ9VAhjqwk?si=NpNT58l4vWrIxBop', 'โครงสร้างควบคุมแบบหลายทางเลือก if...else if...else และการซ้อนเงื่อนไข'),
    ('411 ตัวเชื่อมประโยค', 'https://youtu.be/2F5ieOh4lqc?si=PX9B9X8rf4wD1ZL4', 'ตัวดำเนินการทางตรรกศาสตร์ (&&, ||, !) เพื่อเชื่อมเงื่อนไขหลายเงื่อนไข'),
    ('510 while statement', 'https://youtu.be/5uftQYazfcw?si=4HEYXNlfkU8cCap2', 'การทำซ้ำแบบตรวจสอบเงื่อนไขก่อนทำงานด้วยคำสั่ง while'),
    ('520 do while statement', 'https://youtu.be/orTDVsQTSRA?si=Pr1pVmI1y-4LPWmF', 'การทำซ้ำแบบทำก่อนแล้วค่อยตรวจสอบเงื่อนไขด้วยคำสั่ง do...while'),
    ('521 break continue', 'https://youtu.be/9a9ZP2-_HU4?si=Y3F0ZwmNe-Lb56l7', 'การควบคุมลูปด้วยคำสั่ง break เพื่อหยุดลูปและ continue เพื่อข้ามรอบ'),
    ('530 for statement', 'https://youtu.be/Rt0jaWeuEy0?si=mXfujzZ1sYz9KpHA', 'การทำซ้ำแบบกำหนดจำนวนรอบที่แน่นอนด้วยคำสั่ง for'),
    ('531 nested statement', 'https://youtu.be/0ttfo6kfKjI?si=yNrUcWus6iyPebUK', 'โครงสร้างคำสั่งทำซ้ำแบบซ้อนลูป (Nested Loop) และการสร้างรูปแบบตาราง'),
]


def ensure_default_clang_lessons(academic_year=None, created_by=None):
    """สร้างบทเรียนภาคเรียนที่ 1 (CLANG - การเขียนโปรแกรมภาษาซี) พร้อมวิดีโอ YouTube ทั้ง 18 บท"""
    yr = (academic_year or get_current_academic_year()).strip()
    existing_titles = set(
        LessonContent.objects.filter(academic_year=yr, semester='1').values_list('title', flat=True)
    )
    max_unit = LessonContent.objects.filter(academic_year=yr, semester='1').aggregate(m=Max('unit_number'))['m'] or 0
    created = []
    for title, v_url, summary in DEFAULT_CLANG_LESSONS_META:
        if title in existing_titles:
            continue
        max_unit += 1
        html = (
            f'<div class="alert alert-primary py-2 px-3 mb-3">'
            f'<strong>บทเรียนวิชา CLANG:</strong> {title}'
            f'</div>'
            f'<p>{summary}</p>'
            f'<p class="small text-muted mb-0">รับชมวิดีโอประกอบการเรียนรู้ด้านล่างและสรุปสาระสำคัญตามขั้นตอน</p>'
        )
        lesson = LessonContent.objects.create(
            academic_year=yr,
            semester='1',
            unit_number=max_unit,
            title=title,
            summary=summary,
            content_html=html,
            video_url=v_url,
            is_published=True,
            created_by=created_by,
        )
        created.append(lesson)
    return created


CLANG_VIDEO_WORKSHEET_QUESTIONS = {
    '100 ภาษาคอมพิวเตอร์': [
        'สรุปความแตกต่างของภาษาเครื่อง ภาษาระดับต่ำ และภาษาระดับสูง พร้อมยกตัวอย่างภาษาที่รู้จัก',
        'อธิบายความแตกต่างระหว่าง Compiler และ Interpreter ว่ามีขั้นตอนการทำงานต่างกันอย่างไร',
        'เหตุใดภาษาซี (C) จึงยังคงถูกนำมาใช้เป็นพื้นฐานในการเรียนการสอนวิทยาการคำนวณจนถึงปัจจุบัน',
    ],
    '101 ขั้นตอนการพัฒนาโปรแกรม': [
        'เรียงลำดับขั้นตอนการพัฒนาโปรแกรมทั้ง 5–6 ขั้นตอนจากวิดีโอ พร้อมอธิบายสั้นๆ ในแต่ละขั้น',
        'หากเขียนโค้ดโดยไม่วิเคราะห์ปัญหาและออกแบบอัลกอริทึมก่อน จะเกิดผลเสียอย่างไรบ้าง',
        'ยกตัวอย่างการแบ่งส่วน Input - Process - Output จากโจทย์คำนวณพื้นที่สี่เหลี่ยมผืนผ้า',
    ],
    '110 ประวัติภาษาซี': [
        'ภาษาซีถูกพัฒนาขึ้นโดยใคร ที่ห้องปฏิบัติการใด และพัฒนาขึ้นเพื่อใช้กับระบบปฏิบัติการใด',
        'จุดเด่นสำคัญของภาษาซีที่ทำให้ได้รับความนิยมทั่วโลกมีอะไรบ้าง (ระบุอย่างน้อย 3 ข้อ)',
        'บอกความสัมพันธ์ระหว่างภาษา B, ภาษา C และภาษา C++ โดยย่อจากวิดีโอ',
    ],
    '111 ส่วนประกอบภาษาซี': [
        'ส่วนหัว `#include <stdio.h>` มีหน้าที่อะไร และเหตุใดทุกโปรแกรมภาษาซีต้องมีฟังก์ชัน `main()`',
        'อธิบายหน้าที่ของเครื่องหมาย `{ }` และ `;` (Semicolon) รวมถึงการใส่ Comment ในภาษาซี',
        'เขียนโครงสร้างโปรแกรมภาษาซีขั้นพื้นฐานที่สมบูรณ์และคอมไพล์ผ่านได้ 1 โปรแกรม',
    ],
    '200 printf': [
        'คำสั่ง `printf()` ใช้ทำหน้าที่อะไร และรหัสควบคุม `\\n` กับ `\\t` แสดงผลต่างกันอย่างไร',
        'ระบุ Format Specifier สำหรับแสดงผลตัวแปรชนิด `int`, `float` (ทศนิยม 2 ตำแหน่ง) และ `char`',
        'เขียนคำสั่ง `printf()` เพื่อแสดงชื่อ-นามสกุล เลขที่ และชั้นเรียนของตนเองคนละบรรทัด',
    ],
    '210 ตัวแปร': [
        'กฎการตั้งชื่อตัวแปร (Identifier) ในภาษาซีมีข้อกำหนดและข้อห้ามอะไรบ้าง',
        'เปรียบเทียบชนิดข้อมูล `int`, `float`, `double` และ `char` ว่าต่างกันในด้านค่าที่เก็บและขนาดหน่วยความจำอย่างไร',
        'จงประกาศตัวแปรเก็บ อายุ ส่วนสูง เกรดเฉลี่ย และตัวอักษรย่อชื่อเล่น ให้เหมาะสมกับชนิดข้อมูล',
    ],
    '300 ตัวแปรกับการคำนวณ': [
        'ตัวดำเนินการ `%` (Modulo) ใช้ทำอะไร และทำงานกับชนิดข้อมูลใดได้บ้าง พร้อมยกตัวอย่างผลลัพธ์',
        'อธิบายลำดับความสำคัญของตัวดำเนินการทางคณิตศาสตร์ (`()`, `* / %`, `+ -`) พร้อมคำนวณค่าของ `5 + 3 * 2 % 4`',
        'เขียนโปรแกรมคำนวณค่าเฉลี่ยของคะแนนสอบ 3 วิชา โดยแสดงผลเป็นทศนิยม 2 ตำแหน่ง',
    ],
    '301 ตัวแปรกับรูปแบบย่อ': [
        'จงแปลงนิพจน์ `x = x + 10`, `y = y * 2`, และ `z = z % 3` ให้อยู่ในรูป Assignment แบบย่อ (`+=`, `*=`, `%=`)',
        'อธิบายความแตกต่างระหว่าง `++a` (Prefix) และ `a++` (Postfix) เมื่อนำไปใช้งานในคำสั่งกำหนดค่า',
        'กำหนด `int a = 5, b = a++;` และ `int c = 5, d = ++c;` หลังรันคำสั่ง ค่าของ `a, b, c, d` เป็นเท่าใดบ้าง',
    ],
    '310 scanf': [
        'เหตุใดในคำสั่ง `scanf("%d", &num);` จึงต้องใส่เครื่องหมาย `&` หน้าตัวแปร',
        'เขียนคำสั่งรับค่าจำนวนเต็ม 2 จำนวนจากแป้นพิมพ์ แล้วนำมาบวก ลบ คูณ และแสดงผลออกทางหน้าจอ',
        'ถ้าผู้ใช้พิมพ์ตัวอักษรลงในช่องที่ `scanf` รอรับ `%d` จะเกิดผลอย่างไร',
    ],
    '410 if': [
        'โครงสร้างคำสั่ง `if` (ทางเลือกเดียว) มีรูปแบบการเขียนและหลักการทำงานอย่างไร',
        'เขียนรายการตัวดำเนินการเปรียบเทียบ (`==`, `!=`, `>`, `<`, `>=`, `<=`) พร้อมตัวอย่างการใช้ในเงื่อนไข `if`',
        'เขียนโปรแกรมรับคะแนนสอบ หากคะแนนมากกว่าหรือเท่ากับ 50 ให้พิมพ์คำว่า `PASS`',
    ],
    '420 if else 1': [
        'คำสั่ง `if ... else` ต่างจาก `if` เดี่ยวอย่างไร และเมื่อใดจึงควรเลือกใช้ `if ... else`',
        'จงเขียนโปรแกรมรับจำนวนเต็ม 1 จำนวน แล้วตรวจสอบว่าเป็น **เลขคู่** หรือ **เลขคี่** ด้วย `if ... else`',
        'อธิบายข้อผิดพลาดที่พบบ่อยหากเผลอใส่ `;` ปิดท้ายหลังวงเล็บของ `if (...)`',
    ],
    '421 if else 2': [
        'เมื่อต้องตรวจสอบเงื่อนไขหลายทางเลือก (เช่น ตัดเกรด A, B, C, D, F) โครงสร้าง `if ... else if ... else` ทำงานอย่างไร',
        'เหตุใดการเรียงลำดับเงื่อนไขจากมากไปน้อยหรือน้อยไปมากใน `else if` จึงมีความสำคัญ',
        'เขียนผังงานหรือโค้ดตัดเกรดเบื้องต้นจากคะแนน 0–100 ออกเป็น 5 ระดับด้วย `if ... else if ... else`',
    ],
    '411 ตัวเชื่อมประโยค': [
        'อธิบายความหมายและตารางค่าความจริงเบื้องต้นของ `&&` (AND), `||` (OR) และ `!` (NOT)',
        'เขียนเงื่อนไข `if` เพื่อตรวจสอบว่าตัวแปร `score` อยู่ระหว่าง 50 ถึง 79 (รวมขอบเขต)',
        'ยกตัวอย่างสถานการณ์จริงที่ต้องใช้ตัวเชื่อม `||` (OR) ในการตัดสินใจ 1 ตัวอย่างพร้อมเขียนเป็นโค้ดภาษาซี',
    ],
    '510 while statement': [
        'อธิบายหลักการทำงานของคำสั่งทำซ้ำ `while` และองค์ประกอบ 3 ส่วนที่สำคัญของการวนซ้ำ (ค่าเริ่มต้น, เงื่อนไข, ปรับค่า)',
        'จะเกิดอะไรขึ้นหากลืมปรับค่าตัวแปรนับรอบภายในลูป `while` (Infinite Loop) และแก้ไขอย่างไร',
        'เขียนโปรแกรมใช้คำสั่ง `while` แสดงเลขคี่ตั้งแต่ 1 ถึง 19 ออกทางหน้าจอ',
    ],
    '520 do while statement': [
        'ความแตกต่างที่สำคัญที่สุดระหว่างลูป `while` และ `do ... while` คืออะไร',
        'สถานการณ์แบบใดที่เหมาะกับการใช้ `do ... while` มากกว่า `while` (ยกตัวอย่างเช่น การรับรหัสผ่าน/เมนู)',
        'สังเกตโครงสร้าง `do { ... } while (เงื่อนไข);` ว่ามีจุดที่ต้องระวังเป็นพิเศษตรงไหน',
    ],
    '521 break continue': [
        'คำสั่ง `break` และ `continue` แตกต่างกันอย่างไรเมื่ออยู่ในลูป',
        'หากรันลูป `for (i = 1; i <= 10; i++)` แล้วมี `if (i == 4) continue; if (i == 7) break;` หน้าจอจะแสดงเลขใดบ้าง',
        'ยกตัวอย่างการใช้ `break` เพื่อหยุดลูปเมื่อผู้ใช้พิมพ์เลข 0 เพื่อออกจากโปรแกรม',
    ],
    '530 for statement': [
        'ระบุองค์ประกอบทั้ง 3 ส่วนภายในวงเล็บของ `for (ส่วนที่ 1; ส่วนที่ 2; ส่วนที่ 3)` และลำดับการทำงานในแต่ละรอบ',
        'เขียนโปรแกรมแสดงแม่สูตรคูณของจำนวนที่รับมาจากแป้นพิมพ์ ตั้งแต่คูณ 1 ถึงคูณ 12 ด้วยคำสั่ง `for`',
        'เปรียบเทียบข้อดีของการใช้ `for` กับ `while` ในกรณีที่ทราบจำนวนรอบแน่นอน',
    ],
    '531 nested statement': [
        'Nested Loop (ลูปซ้อนลูป) ทำงานอย่างไรระหว่างลูปนอก (Outer Loop) และลูปใน (Inner Loop)',
        'หากลูปนอกวน 4 รอบ และลูปในวน 5 รอบ คำสั่งภายในลูปในจะถูกทำงานทั้งหมดกี่ครั้ง',
        'เขียนโค้ดภาษาซีที่ใช้ลูป `for` ซ้อนกันเพื่อแสดงรูปสามเหลี่ยมดาว `*` สูง 5 แถว',
    ],
}


def _ensure_semester1_two_periods(academic_year):
    """สร้างช่วงคะแนนที่ 1 และ 2 ของภาคเรียนที่ 1 (หน่วย 1-9 = ช่วงที่ 1, หน่วย 10-18 = ช่วงที่ 2)"""
    yr = (academic_year or get_current_academic_year()).strip()
    p1 = ScorePeriod.objects.filter(academic_year=yr, semester='1', order_no=1).order_by('id').first()
    if p1 is None:
        p1 = ScorePeriod.objects.create(
            academic_year=yr,
            semester='1',
            order_no=1,
            name='ช่วงคะแนนที่ 1 (ก่อนกลางภาค)',
            max_score=20.0,
            is_finalized=False,
        )
    p2 = ScorePeriod.objects.filter(academic_year=yr, semester='1', order_no=2).order_by('id').first()
    if p2 is None:
        p2 = ScorePeriod.objects.create(
            academic_year=yr,
            semester='1',
            order_no=2,
            name='ช่วงคะแนนที่ 2 (หลังกลางภาค)',
            max_score=20.0,
            is_finalized=False,
        )
    return p1, p2


def sync_semester1_video_worksheet_periods(academic_year=None):
    """จัดใบงานภาคเรียนที่ 1 ให้หน่วย 1-9 อยู่ช่วงที่ 1 และหน่วย 10-18 อยู่ช่วงที่ 2"""
    yr = (academic_year or get_current_academic_year()).strip()
    p1, p2 = _ensure_semester1_two_periods(yr)
    moved_to_p2 = 0
    kept_in_p1 = 0
    for act in LearningActivity.objects.filter(academic_year=yr, semester='1').order_by('order_no', 'id'):
        unit_no = int(act.order_no or 0)
        if unit_no <= 0:
            m = re.search(r'ใบงานที่\s*(\d+)', act.title or '')
            if m:
                unit_no = int(m.group(1))
        if unit_no >= 10:
            if act.score_period_id != p2.id:
                act.score_period = p2
                act.save(update_fields=['score_period'])
                moved_to_p2 += 1
        elif 1 <= unit_no <= 9:
            if act.score_period_id != p1.id:
                act.score_period = p1
                act.save(update_fields=['score_period'])
            kept_in_p1 += 1
    return {
        'period1_id': p1.id,
        'period2_id': p2.id,
        'moved_to_p2': moved_to_p2,
        'kept_in_p1': kept_in_p1,
    }


def ensure_video_worksheets_from_lessons(academic_year=None, semester=None, created_by=None, score_period=None):
    """สร้างกิจกรรมใบงานศึกษาจากวิดีโอสำหรับทุกบทเรียนที่เผยแพร่ (ไม่สร้างซ้ำหากมีอยู่แล้ว)"""
    yr = (academic_year or get_current_academic_year()).strip()
    sem = (semester or get_current_semester()).strip() or '1'
    lessons = list(
        LessonContent.objects.filter(academic_year=yr, semester=sem, is_published=True)
        .order_by('unit_number', 'id')
    )
    if not lessons:
        return {'created': [], 'skipped': 0, 'total_lessons': 0}

    period2_sem1 = None
    if sem == '1' and score_period is None:
        period, period2_sem1 = _ensure_semester1_two_periods(yr)
    else:
        period = score_period or get_active_score_period(yr, semester=sem)
    existing_titles = set(
        LearningActivity.objects.filter(academic_year=yr, semester=sem).values_list('title', flat=True)
    )
    created = []
    skipped = 0

    for lesson in lessons:
        act_title = f'ใบงานที่ {lesson.unit_number}: {lesson.title} (ศึกษาจากวิดีโอ)'
        if act_title in existing_titles or any(
            (lesson.title in t and 'ศึกษาจากวิดีโอ' in t) for t in existing_titles
        ):
            skipped += 1
            continue

        questions = CLANG_VIDEO_WORKSHEET_QUESTIONS.get(lesson.title)
        if not questions:
            questions = [
                f'สรุปสาระสำคัญที่ได้จากการศึกษาบทเรียน "{lesson.title}" ออกเป็นข้อๆ (อย่างน้อย 3 ข้อ)',
                'ยกตัวอย่างการประยุกต์ใช้ความรู้จากบทเรียนนี้ในการแก้ปัญหาหรือเขียนโปรแกรมจริง 1 ตัวอย่าง',
                'จุดสำคัญที่ต้องระวังหรือข้อสงสัยเพิ่มเติมจากบทเรียนนี้มีอะไรบ้าง',
            ]

        embed_url = lesson.youtube_embed_url
        video_block = ''
        if embed_url:
            video_block = (
                f'<div class="ratio ratio-16x9 mb-3 border rounded overflow-hidden shadow-sm">'
                f'<iframe src="{embed_url}" title="{lesson.title}" '
                f'allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share" '
                f'referrerpolicy="strict-origin-when-cross-origin" '
                f'allowfullscreen></iframe>'
                f'</div>'
                f'<div class="mb-3 small">'
                f'<a href="{lesson.video_url}" target="_blank" rel="noopener" class="btn btn-sm btn-outline-danger">'
                f'<i class="bi bi-youtube me-1"></i>เปิดดูวิดีโอบน YouTube ({lesson.title})'
                f'</a>'
                f'</div>'
            )
        elif lesson.video_url:
            video_block = (
                f'<div class="alert alert-info py-2 px-3 mb-3">'
                f'<b>ลิงก์วิดีโอประกอบบทเรียน:</b> '
                f'<a href="{lesson.video_url}" target="_blank" rel="noopener">{lesson.video_url}</a>'
                f'</div>'
            )

        q_items_html = ''.join(f'<li class="mb-1">{q}</li>' for q in questions)
        content_html = (
            f'<div class="alert alert-primary py-2 px-3 mb-3">'
            f'<strong>คำชี้แจงใบงานศึกษาจากวิดีโอ (บทที่ {lesson.unit_number}: {lesson.title})</strong><br>'
            f'<span class="small">{lesson.summary or "ให้นักเรียนรับชมวิดีโอประกอบบทเรียนให้เข้าใจ แล้วสรุปความรู้และตอบคำถามด้านล่างส่งในระบบ"}</span>'
            f'</div>'
            f'{video_block}'
            f'<div class="border rounded p-3 bg-white">'
            f'<h6 class="fw-bold text-primary mb-2">คำถามและภารกิจท้ายวิดีโอ</h6>'
            f'<ol class="mb-0 ps-3">{q_items_html}</ol>'
            f'</div>'
        )
        desc_text = (
            f'ให้นักเรียนศึกษาจากวิดีโอบทเรียน "{lesson.title}" แล้วตอบคำถามครบทั้ง {len(questions)} ข้อ:\n'
            + '\n'.join(f'{i}. {q}' for i, q in enumerate(questions, start=1))
        )

        qa_items_json = [
            {
                'no': idx_q,
                'question': q_txt,
                'model_answer': '',
                'max_points': round(5.0 / len(questions), 2) if questions else 5.0,
            }
            for idx_q, q_txt in enumerate(questions, start=1)
        ]
        target_period = period2_sem1 if (sem == '1' and score_period is None and int(lesson.unit_number or 0) >= 10 and period2_sem1 is not None) else period
        act = LearningActivity.objects.create(
            title=act_title[:200],
            order_no=lesson.unit_number,
            lesson=lesson,
            require_prev_activity=(sem == '1'),
            description=desc_text,
            content_html=content_html,
            qa_questions_json=json.dumps(qa_items_json, ensure_ascii=False),
            activity_type=LearningActivity.TYPE_QA,
            academic_year=yr,
            semester=sem,
            score_period=target_period,
            max_score=5.0,
            is_active=True,
            created_by=created_by,
        )
        existing_titles.add(act_title)
        created.append(act)

    if created:
        from .ai_answer_keys import ensure_ai_answer_keys_for_all_activities
        ensure_ai_answer_keys_for_all_activities(activities=created)

    return {'created': created, 'skipped': skipped, 'total_lessons': len(lessons)}


def fix_youtube_iframes_html(html_text):
    """แก้ไขแท็ก YouTube iframe ให้ส่ง Referrer (strict-origin-when-cross-origin) ป้องกัน Error 153"""
    raw = html_text or ''
    if 'youtube' not in raw.lower() or '<iframe' not in raw.lower():
        return raw

    def _patch_iframe(match):
        tag = match.group(0)
        if 'youtube.com/embed/' not in tag.lower() and 'youtube-nocookie.com/embed/' not in tag.lower():
            return tag
        if 'referrerpolicy=' not in tag.lower():
            tag = tag[:-1] + ' referrerpolicy="strict-origin-when-cross-origin">'
        else:
            tag = re.sub(
                r'referrerpolicy\s*=\s*["\'][^"\']*["\']',
                'referrerpolicy="strict-origin-when-cross-origin"',
                tag,
                flags=re.IGNORECASE,
            )
        if 'allow=' in tag.lower() and 'web-share' not in tag.lower():
            tag = re.sub(
                r'allow\s*=\s*(["\'])([^"\']*)\1',
                lambda m: f'allow={m.group(1)}{m.group(2)}; web-share{m.group(1)}',
                tag,
                count=1,
                flags=re.IGNORECASE,
            )
        return tag

    return re.sub(r'<iframe\b[^>]*>', _patch_iframe, raw, flags=re.IGNORECASE)


def normalize_existing_youtube_and_qa_worksheets():
    """อัปเดต YouTube iframe (ป้องกัน Error 153) และเติมคำถามรายข้อในใบงานเดิมทั้งหมด"""
    yt_updated = 0
    qa_updated = 0

    for l in LessonContent.objects.exclude(content_html=''):
        fixed = fix_youtube_iframes_html(l.content_html)
        if fixed != l.content_html:
            l.content_html = fixed
            l.save(update_fields=['content_html'])
            yt_updated += 1

    for ak in ActivityAnswerKeyItem.objects.exclude(content_html=''):
        fixed = fix_youtube_iframes_html(ak.content_html)
        if fixed != ak.content_html:
            ak.content_html = fixed
            ak.save(update_fields=['content_html'])
            yt_updated += 1

    for act in LearningActivity.objects.all():
        changed_fields = []
        fixed = fix_youtube_iframes_html(act.content_html)
        if fixed != act.content_html:
            act.content_html = fixed
            changed_fields.append('content_html')
            yt_updated += 1
        if act.activity_type == LearningActivity.TYPE_QA and not (act.interactive_worksheet or '').strip():
            try:
                cur_q = json.loads(act.qa_questions_json or '[]')
            except Exception:
                cur_q = []
            if not cur_q:
                extracted = act.get_qa_questions_list()
                if extracted:
                    act.qa_questions_json = json.dumps(extracted, ensure_ascii=False)
                    changed_fields.append('qa_questions_json')
                    qa_updated += 1
        if changed_fields:
            act.save(update_fields=changed_fields)

    return {'yt_updated': yt_updated, 'qa_updated': qa_updated}


def ensure_default_algorithm_lessons(academic_year=None, created_by=None, semester=None):
    """สร้างบทเรียนมาตรฐานตามภาคเรียน (ภาคเรียนที่ 1 = CLANG 18 บท, ภาคเรียนที่ 2 = COMSC4 อัลกอริทึม)"""
    yr = (academic_year or get_current_academic_year()).strip()
    sem = (semester or get_current_semester()).strip() or '2'
    if sem == '1':
        return ensure_default_clang_lessons(academic_year=yr, created_by=created_by)
    existing_keys = set(
        LessonContent.objects.filter(academic_year=yr, semester='2')
        .exclude(interactive_module='')
        .values_list('interactive_module', flat=True)
    )
    max_unit = LessonContent.objects.filter(academic_year=yr, semester='2').aggregate(m=Max('unit_number'))['m'] or 0
    created = []
    for meta in ALGO_MODULES_META:
        if meta['key'] in existing_keys:
            continue
        max_unit += 1
        lesson = LessonContent.objects.create(
            academic_year=yr,
            semester='2',
            unit_number=max_unit,
            title=meta['title'],
            summary=meta['summary'],
            content_html=meta['default_lesson_html'],
            interactive_module=meta['key'],
            is_published=True,
            created_by=created_by,
        )
        created.append(lesson)
    return created


def upgrade_default_lessons_content(lesson_model=None, force_defaults=False):
    """อัปเดตเนื้อหาบทเรียนเริ่มต้นทั้ง 7 หน่วย เฉพาะรายการที่ยังเป็นเนื้อหาเดิมหรือสร้างจากค่าเริ่มต้นของระบบ"""
    Model = lesson_model or LessonContent
    meta_by_key = {m['key']: m for m in ALGO_MODULES_META}
    updated = 0
    for lesson in Model.objects.all():
        cur_html = (lesson.content_html or '').strip()
        is_seeded_default = (
            len(cur_html) < 600
            or (force_defaults and 'เป้าหมายการเรียนรู้:' in cur_html)
        )
        if not is_seeded_default:
            continue
        if lesson.interactive_module in meta_by_key:
            meta = meta_by_key[lesson.interactive_module]
            lesson.summary = meta['summary']
            lesson.content_html = meta['default_lesson_html']
            lesson.save(update_fields=['summary', 'content_html'])
            updated += 1
        elif (
            not lesson.interactive_module
            and 'อัลกอริทึมการจัดเรียงข้อมูล' in (lesson.title or '')
        ):
            lesson.summary = (
                'เรียนรู้หลักการและขั้นตอนการจัดเรียงข้อมูลพื้นฐานทั้ง 3 รูปแบบ (นับลำดับเริ่มที่ 1) '
                'พร้อมตารางเปรียบเทียบแบบเข้าใจง่าย'
            )
            lesson.content_html = DEFAULT_UNIT1_SORTING_OVERVIEW_HTML
            lesson.save(update_fields=['summary', 'content_html'])
            updated += 1
    return updated


# =============================================================================
# 15. ใบงานสุ่มโจทย์อัตโนมัติ (ช่วงคะแนนที่ 2): เรียงลำดับ 3 แบบ, ปีอธิกสุรทิน, ค้นหา 2 แบบ
# =============================================================================
LEAP_YEAR_REASON_CHOICES = [
    ('not_div_4', 'หารด้วย 4 ไม่ลงตัว'),
    ('div_4_not_100', 'หารด้วย 4 ลงตัว และหารด้วย 100 ไม่ลงตัว'),
    ('div_100_not_400', 'หารด้วย 4 ลงตัว, หารด้วย 100 ลงตัว แต่หารด้วย 400 ไม่ลงตัว'),
    ('div_400', 'หารด้วย 4 ลงตัว, หารด้วย 100 ลงตัว และหารด้วย 400 ลงตัว'),
]
_LEAP_REASON_LABELS = dict(LEAP_YEAR_REASON_CHOICES)


def _to_int_or_none(val):
    if val is None or isinstance(val, bool):
        return None
    s = str(val).strip()
    if not s:
        return None
    try:
        f = float(s)
        if not math.isfinite(f) or not f.is_integer():
            return None
        return int(f)
    except (TypeError, ValueError):
        return None


def compute_leap_year_solution(era, display_year):
    """คำนวณปี ค.ศ., ผลลัพธ์ปีอธิกสุรทิน (True/False) และรหัสเหตุผลตามผังงาน"""
    y = int(display_year)
    ce = (y - 543) if str(era).upper() == 'BE' else y
    if ce % 4 != 0:
        return ce, False, 'not_div_4'
    if ce % 100 != 0:
        return ce, True, 'div_4_not_100'
    if ce % 400 != 0:
        return ce, False, 'div_100_not_400'
    return ce, True, 'div_400'


def compute_binary_search_trace_1based(sorted_nums, target, round_mode='ceil'):
    """คำนวณขั้นตอน Binary Search แบบ index 1..N (left, right, mid, ค่าลำดับที่ mid, action) รองรับปัดขึ้น/ปัดลง"""
    n = len(sorted_nums)
    left = 1
    right = n
    rounds = []
    found_idx = None
    round_no = 1
    while left <= right:
        mid = ((left + right) // 2) if round_mode == 'floor' else ((left + right + 1) // 2)
        mid_val = int(sorted_nums[mid - 1])
        if mid_val == int(target):
            action = 'found'
        elif int(target) < mid_val:
            action = 'left'
        else:
            action = 'right'
        rounds.append({
            'round': round_no,
            'left': left,
            'right': right,
            'mid': mid,
            'mid_val': mid_val,
            'action': action,
        })
        if action == 'found':
            found_idx = mid
            break
        if action == 'left':
            right = mid - 1
        else:
            left = mid + 1
        round_no += 1
    return {
        'rounds': rounds,
        'found': found_idx is not None,
        'found_idx': found_idx,
    }


def _gen_unsorted_unique_8(exclude_tuple=None):
    for _ in range(80):
        nums = random.sample(range(1, 100), 8)
        if nums == sorted(nums) or nums == sorted(nums, reverse=True):
            continue
        if exclude_tuple is not None and tuple(nums) == tuple(exclude_tuple):
            continue
        return nums
    nums = random.sample(range(1, 100), 8)
    if nums == sorted(nums) or nums == sorted(nums, reverse=True):
        nums[0], nums[1] = nums[1], nums[0]
    return nums


def generate_interactive_worksheet_challenge(ws_type, student=None, activity=None, prev_challenge=None):
    """สร้างชุดโจทย์สุ่มใหม่สำหรับใบงานอัตโนมัติ (ไม่ใส่เฉลยลงใน challenge สำหรับภาค 2; ภาค 1 sanitize ก่อนส่ง client)"""
    from .clang_worksheets import is_multipart_worksheet, generate_clang_challenge
    if is_multipart_worksheet(ws_type):
        return generate_clang_challenge(
            ws_type, student=student, activity=activity, prev_challenge=prev_challenge
        )
    if ws_type in (
        LearningActivity.WS_SORTING_BUBBLE,
        LearningActivity.WS_SORTING_SELECTION,
        LearningActivity.WS_SORTING_INSERTION,
    ):
        algo = ws_type.replace('sorting_', '')
        q1_nums = _gen_unsorted_unique_8()
        q2_nums = _gen_unsorted_unique_8(exclude_tuple=q1_nums)
        return {
            'type': ws_type,
            'algo': algo,
            'questions': [
                {
                    'id': 'q1',
                    'label': 'ข้อที่ 1: เรียงลำดับจากน้อยไปมาก',
                    'direction': 'asc',
                    'mode': f'{algo}_asc',
                    'numbers': q1_nums,
                    'rounds': 8,
                },
                {
                    'id': 'q2',
                    'label': 'ข้อที่ 2: เรียงลำดับจากมากไปน้อย',
                    'direction': 'desc',
                    'mode': f'{algo}_desc',
                    'numbers': q2_nums,
                    'rounds': 8,
                },
            ],
        }

    if ws_type == LearningActivity.WS_LEAP_YEAR:
        pool_not_4 = [y for y in range(1981, 2045) if y % 4 != 0]
        pool_div_4 = [y for y in range(1980, 2048) if y % 4 == 0 and y % 100 != 0]
        pool_div_100 = [1700, 1800, 1900, 2100, 2200, 2300]
        pool_div_400 = [1600, 2000, 2400]
        chosen_ce = [
            random.choice(pool_not_4),
            random.choice(pool_div_4),
            random.choice(pool_div_100),
            random.choice(pool_div_400),
        ]
        random.shuffle(chosen_ce)
        eras = ['BE', 'BE', 'CE', 'CE']
        questions = []
        for idx, (ce, era) in enumerate(zip(chosen_ce, eras), start=1):
            disp_y = (ce + 543) if era == 'BE' else ce
            era_lbl = 'พ.ศ.' if era == 'BE' else 'ค.ศ.'
            questions.append({
                'id': f'q{idx}',
                'no': idx,
                'era': era,
                'era_label': era_lbl,
                'display_year': disp_y,
            })
        return {
            'type': ws_type,
            'questions': questions,
            'reason_choices': [{'code': c, 'label': lbl} for c, lbl in LEAP_YEAR_REASON_CHOICES],
        }

    if ws_type == LearningActivity.WS_LINEAR_SEARCH:
        nums = random.sample(range(1, 100), 12)
        if nums == sorted(nums) or nums == sorted(nums, reverse=True):
            nums[0], nums[-1] = nums[-1], nums[0]
        in_targets = random.sample(nums, 6)
        absent_pool = [x for x in range(1, 100) if x not in nums]
        out_targets = random.sample(absent_pool, 2)
        all_targets = in_targets + out_targets
        random.shuffle(all_targets)
        questions = [{'id': f'q{i}', 'no': i, 'target': t} for i, t in enumerate(all_targets, start=1)]
        return {
            'type': ws_type,
            'numbers': nums,
            'questions': questions,
        }

    if ws_type == LearningActivity.WS_BINARY_SEARCH:
        def _make_bs_item(want_found):
            for _ in range(100):
                s_nums = sorted(random.sample(range(2, 98), 12))
                if want_found:
                    t = random.choice(s_nums)
                    tr = compute_binary_search_trace_1based(s_nums, t, round_mode='ceil')
                    if 2 <= len(tr['rounds']) <= 4:
                        return s_nums, t, len(tr['rounds'])
                else:
                    absent = [x for x in range(1, 99) if x not in s_nums]
                    t = random.choice(absent)
                    tr = compute_binary_search_trace_1based(s_nums, t, round_mode='ceil')
                    if 3 <= len(tr['rounds']) <= 4:
                        return s_nums, t, len(tr['rounds'])
            s_nums = sorted(random.sample(range(2, 98), 12))
            t = s_nums[2] if want_found else 1
            tr = compute_binary_search_trace_1based(s_nums, t, round_mode='ceil')
            return s_nums, t, len(tr['rounds'])

        items = [_make_bs_item(True), _make_bs_item(False)]
        random.shuffle(items)
        questions = []
        for idx, (s_nums, t, r_cnt) in enumerate(items, start=1):
            questions.append({
                'id': f'q{idx}',
                'no': idx,
                'numbers': s_nums,
                'target': t,
                'round_count': r_cnt,
            })
        return {
            'type': ws_type,
            'round_mode': 'ceil',
            'questions': questions,
        }

    return {'type': ws_type}


def validate_interactive_worksheet_submission(challenge, payload):
    """ตรวจสอบคำตอบจากนักเรียนบนเซิร์ฟเวอร์ (ต้องกรอกครบและถูกต้อง 100%)"""
    ws_type = (challenge or {}).get('type') or ''
    if ws_type == 'clang_multi':
        from .clang_worksheets import validate_clang_challenge
        return validate_clang_challenge(challenge, payload)
    payload = payload if isinstance(payload, dict) else {}

    if ws_type in (
        LearningActivity.WS_SORTING_BUBBLE,
        LearningActivity.WS_SORTING_SELECTION,
        LearningActivity.WS_SORTING_INSERTION,
    ):
        questions = challenge.get('questions') or []
        ans_map = payload.get('answers') if isinstance(payload.get('answers'), dict) else payload
        summary_lines = []
        wrong_qs = []
        for q in questions:
            qid = q['id']
            n_items = len(q['numbers'])
            n_rounds = int(q.get('rounds') or n_items)
            user_rows = ans_map.get(qid)
            if not isinstance(user_rows, list) or len(user_rows) != n_rounds:
                return {'complete': False, 'passed': False, 'error_message': 'กรุณากรอกตัวเลขให้ครบทั้ง 8 รอบในทุกข้อก่อนส่งงาน', 'summary_text': ''}
            parsed_rows = []
            for r in user_rows:
                if not isinstance(r, list) or len(r) != n_items:
                    return {'complete': False, 'passed': False, 'error_message': 'กรุณากรอกตัวเลขให้ครบทุกช่องในทุกแถวก่อนส่งงาน', 'summary_text': ''}
                row_ints = []
                for cell in r:
                    iv = _to_int_or_none(cell)
                    if iv is None:
                        return {'complete': False, 'passed': False, 'error_message': 'กรุณากรอกตัวเลขให้ครบทั้ง 128 ช่องก่อนส่งงาน', 'summary_text': ''}
                    row_ints.append(iv)
                parsed_rows.append(row_ints)

            expected_rows = build_sorting_steps(q['numbers'], q['mode'])
            if parsed_rows != expected_rows:
                wrong_qs.append(q['label'])
            else:
                summary_lines.append(f"{q['label']} | ตั้งต้น {q['numbers']} -> รอบที่ 8: {expected_rows[-1]}")

        if wrong_qs:
            return {
                'complete': True,
                'passed': False,
                'error_message': f"คำตอบยังไม่ถูกต้องใน {' และ '.join(wrong_qs)} — ระบบสุ่มชุดตัวเลขใหม่และล้างตารางให้ทำใหม่แล้ว",
                'summary_text': '',
            }
        return {
            'complete': True,
            'passed': True,
            'error_message': '',
            'summary_text': 'ผ่าน 100% ครบ 8 รอบทั้ง 2 ข้อ\n' + '\n'.join(summary_lines),
        }

    if ws_type == LearningActivity.WS_LEAP_YEAR:
        questions = challenge.get('questions') or []
        ans_map = payload.get('answers') if isinstance(payload.get('answers'), dict) else payload
        wrong_nos = []
        summary_lines = []
        for q in questions:
            qid = q['id']
            item = ans_map.get(qid)
            if not isinstance(item, dict):
                return {'complete': False, 'passed': False, 'error_message': 'กรุณาเลือกคำตอบและเหตุผลให้ครบทั้ง 4 ข้อก่อนส่งงาน', 'summary_text': ''}
            is_leap_ans = str(item.get('is_leap') or '').strip().lower()
            reason_ans = str(item.get('reason') or '').strip()
            if is_leap_ans not in ('yes', 'no') or reason_ans not in _LEAP_REASON_LABELS:
                return {'complete': False, 'passed': False, 'error_message': 'กรุณาเลือกคำตอบและเหตุผลให้ครบทั้ง 4 ข้อก่อนส่งงาน', 'summary_text': ''}
            ce_year, expected_leap, expected_reason = compute_leap_year_solution(q['era'], q['display_year'])
            if (is_leap_ans == 'yes') != expected_leap or reason_ans != expected_reason:
                wrong_nos.append(str(q['no']))
            else:
                res_txt = 'เป็นปีอธิกสุรทิน' if expected_leap else 'ไม่เป็นปีอธิกสุรทิน'
                summary_lines.append(
                    f"ข้อ {q['no']}: {q['era_label']} {q['display_year']} (ค.ศ. {ce_year}) -> {res_txt} ({_LEAP_REASON_LABELS[expected_reason]})"
                )
        if wrong_nos:
            return {
                'complete': True,
                'passed': False,
                'error_message': f"คำตอบหรือเหตุผลยังไม่ถูกต้องในข้อที่ {', '.join(wrong_nos)} — ระบบสุ่มปีใหม่ทั้งหมดแล้ว กรุณาลองใหม่อีกครั้ง",
                'summary_text': '',
            }
        return {
            'complete': True,
            'passed': True,
            'error_message': '',
            'summary_text': 'ผ่าน 100% ครบทั้ง 4 ข้อ (พ.ศ. 2 ข้อ + ค.ศ. 2 ข้อ)\n' + '\n'.join(summary_lines),
        }

    if ws_type == LearningActivity.WS_LINEAR_SEARCH:
        nums = challenge.get('numbers') or []
        questions = challenge.get('questions') or []
        ans_map = payload.get('answers') if isinstance(payload.get('answers'), dict) else payload
        wrong_nos = []
        summary_lines = [f'ชุดข้อมูล 12 ตัว: {nums}']
        for q in questions:
            qid = q['id']
            item = ans_map.get(qid)
            if not isinstance(item, dict):
                return {'complete': False, 'passed': False, 'error_message': 'กรุณากรอกคำตอบให้ครบทั้ง 8 ข้อก่อนส่งงาน', 'summary_text': ''}
            status_ans = str(item.get('status') or '').strip()
            comp_ans = _to_int_or_none(item.get('comparisons'))
            if status_ans not in ('found', 'not_found') or comp_ans is None:
                return {'complete': False, 'passed': False, 'error_message': 'กรุณากรอกคำตอบและจำนวนครั้งที่เปรียบเทียบให้ครบทั้ง 8 ข้อก่อนส่งงาน', 'summary_text': ''}
            idx_ans = _to_int_or_none(item.get('found_idx'))
            if status_ans == 'found' and idx_ans is None:
                return {'complete': False, 'passed': False, 'error_message': f"ข้อที่ {q['no']}: กรุณาระบุตำแหน่ง index (1-12) ที่พบข้อมูล", 'summary_text': ''}

            target = int(q['target'])
            if target in nums:
                exp_idx = nums.index(target) + 1
                exp_comp = exp_idx
                ok = (status_ans == 'found' and idx_ans == exp_idx and comp_ans == exp_comp)
                txt = f'พบที่ index {exp_idx} (เทียบ {exp_comp} ครั้ง)'
            else:
                exp_comp = len(nums)
                ok = (status_ans == 'not_found' and comp_ans == exp_comp)
                txt = f'ไม่พบข้อมูล (เทียบ {exp_comp} ครั้ง)'
            if not ok:
                wrong_nos.append(str(q['no']))
            else:
                summary_lines.append(f"ข้อ {q['no']} (หา {target}): {txt}")
        if wrong_nos:
            return {
                'complete': True,
                'passed': False,
                'error_message': f"คำตอบยังไม่ถูกต้องในข้อที่ {', '.join(wrong_nos)} — ระบบสุ่มชุดข้อมูลและคำถามใหม่แล้ว กรุณาลองใหม่อีกครั้ง",
                'summary_text': '',
            }
        return {
            'complete': True,
            'passed': True,
            'error_message': '',
            'summary_text': 'ผ่าน 100% ครบทั้ง 8 ข้อ\n' + '\n'.join(summary_lines),
        }

    if ws_type == LearningActivity.WS_BINARY_SEARCH:
        questions = challenge.get('questions') or []
        round_mode = challenge.get('round_mode') or 'ceil'
        ans_map = payload.get('answers') if isinstance(payload.get('answers'), dict) else payload
        wrong_nos = []
        summary_lines = []
        for q in questions:
            qid = q['id']
            item = ans_map.get(qid)
            if not isinstance(item, dict):
                return {'complete': False, 'passed': False, 'error_message': 'กรุณากรอกตารางการทำงานและสรุปผลให้ครบทั้ง 2 ข้อก่อนส่งงาน', 'summary_text': ''}
            trace = compute_binary_search_trace_1based(q['numbers'], q['target'], round_mode=round_mode)
            exp_rounds = trace['rounds']
            user_rounds = item.get('rounds')
            if not isinstance(user_rounds, list) or len(user_rounds) != len(exp_rounds):
                return {'complete': False, 'passed': False, 'error_message': f"ข้อที่ {q['no']}: กรุณากรอกตารางรอบการทำงานให้ครบทั้ง {len(exp_rounds)} รอบ", 'summary_text': ''}
            status_ans = str(item.get('status') or '').strip()
            if status_ans not in ('found', 'not_found'):
                return {'complete': False, 'passed': False, 'error_message': f"ข้อที่ {q['no']}: กรุณาเลือกผลสรุป (พบหรือไม่พบข้อมูล)", 'summary_text': ''}
            found_idx_ans = _to_int_or_none(item.get('found_idx'))
            if status_ans == 'found' and found_idx_ans is None:
                return {'complete': False, 'passed': False, 'error_message': f"ข้อที่ {q['no']}: กรุณาระบุตำแหน่งตารางลำดับที่พบข้อมูล", 'summary_text': ''}

            parsed_rounds = []
            for ur in user_rounds:
                if not isinstance(ur, dict):
                    return {'complete': False, 'passed': False, 'error_message': f"ข้อที่ {q['no']}: กรุณากรอกข้อมูลในตารางให้ครบทุกช่อง", 'summary_text': ''}
                lf = _to_int_or_none(ur.get('left') if ur.get('left') is not None else ur.get('low'))
                rt = _to_int_or_none(ur.get('right') if ur.get('right') is not None else ur.get('high'))
                mi = _to_int_or_none(ur.get('mid'))
                mv = _to_int_or_none(ur.get('mid_val'))
                ac = str(ur.get('action') or '').strip()
                if None in (lf, rt, mi, mv) or ac not in ('found', 'left', 'right'):
                    return {'complete': False, 'passed': False, 'error_message': f"ข้อที่ {q['no']}: กรุณากรอกข้อมูลในตารางให้ครบทุกช่อง", 'summary_text': ''}
                parsed_rounds.append({'left': lf, 'right': rt, 'mid': mi, 'mid_val': mv, 'action': ac})

            rounds_ok = all(
                pr['left'] == er['left']
                and pr['right'] == er['right']
                and pr['mid'] == er['mid']
                and pr['mid_val'] == er['mid_val']
                and pr['action'] == er['action']
                for pr, er in zip(parsed_rounds, exp_rounds)
            )
            final_ok = (
                (status_ans == 'found' and trace['found'] and found_idx_ans == trace['found_idx'])
                or (status_ans == 'not_found' and not trace['found'])
            )
            if not (rounds_ok and final_ok):
                wrong_nos.append(str(q['no']))
            else:
                res_txt = f"พบที่ตารางลำดับที่ {trace['found_idx']}" if trace['found'] else 'ไม่พบข้อมูล'
                summary_lines.append(f"ข้อ {q['no']} (หา {q['target']} ใน {q['numbers']}): {res_txt} ({len(exp_rounds)} รอบ)")
        if wrong_nos:
            return {
                'complete': True,
                'passed': False,
                'error_message': f"คำตอบยังไม่ถูกต้องในข้อที่ {', '.join(wrong_nos)} — ระบบสุ่มชุดข้อมูลใหม่ให้แล้ว กรุณาทำใหม่อีกครั้ง",
                'summary_text': '',
            }
        return {
            'complete': True,
            'passed': True,
            'error_message': '',
            'summary_text': 'ผ่าน 100% ครบทั้ง 2 ข้อ\n' + '\n'.join(summary_lines),
        }

    return {'complete': False, 'passed': False, 'error_message': 'ไม่พบรูปแบบใบงานอัตโนมัติ', 'summary_text': ''}


PERIOD2_INTERACTIVE_WORKSHEETS_META = [
    {
        'ws_type': LearningActivity.WS_SORTING_BUBBLE,
        'title': 'ใบงานที่ 1: การเรียงลำดับแบบฟอง (Bubble Sort)',
        'description': 'สุ่มตัวเลขไม่ซ้ำ 8 ตัว ทำครบ 8 รอบการทำงาน จำนวน 2 ข้อ (เรียงน้อยไปมาก และ มากไปน้อย) ผ่านครบทุกข้อระบบจึงจะบันทึกส่งงาน',
        'content_html': (
            '<p><b>คำชี้แจง:</b> ให้นักเรียนฝึกเรียงลำดับแบบฟองจากชุดตัวเลขสุ่มไม่ซ้ำ <b>8 ตัว</b> ทำงานจนครบ <b>8 รอบ</b> ทั้ง 2 ข้อ '
            '(ข้อที่ 1 เรียงจากน้อยไปมาก และ ข้อที่ 2 เรียงจากมากไปน้อย) สามารถพิมพ์ตัวเลขหรือคลิก/ลากตัวเลขจากแถบด้านบนมาวางในช่องได้ '
            'หากตอบผิดแม้แต่ช่องเดียว ระบบจะล้างตารางและสุ่มชุดตัวเลขใหม่ทั้ง 2 ข้อ</p>'
        ),
    },
    {
        'ws_type': LearningActivity.WS_SORTING_SELECTION,
        'title': 'ใบงานที่ 2: การเรียงลำดับแบบเลือก (Selection Sort)',
        'description': 'สุ่มตัวเลขไม่ซ้ำ 8 ตัว ทำครบ 8 รอบการทำงาน จำนวน 2 ข้อ (เรียงน้อยไปมาก และ มากไปน้อย) ผ่านครบทุกข้อระบบจึงจะบันทึกส่งงาน',
        'content_html': (
            '<p><b>คำชี้แจง:</b> ให้นักเรียนฝึกเรียงลำดับแบบเลือกจากชุดตัวเลขสุ่มไม่ซ้ำ <b>8 ตัว</b> ทำงานจนครบ <b>8 รอบ</b> ทั้ง 2 ข้อ '
            '(รอบที่ 1 หาตัวที่น้อยสุดหรือมากสุดมาสลับกับลำดับที่ 1 จนครบ 8 รอบ) สามารถพิมพ์ตัวเลขหรือคลิก/ลากตัวเลขมาวางในช่องได้ '
            'หากตอบผิด ระบบจะล้างตารางและสุ่มชุดตัวเลขใหม่ทั้ง 2 ข้อ</p>'
        ),
    },
    {
        'ws_type': LearningActivity.WS_SORTING_INSERTION,
        'title': 'ใบงานที่ 3: การเรียงลำดับแบบแทรก (Insertion Sort)',
        'description': 'สุ่มตัวเลขไม่ซ้ำ 8 ตัว ทำครบ 8 รอบการทำงาน จำนวน 2 ข้อ (เรียงน้อยไปมาก และ มากไปน้อย) ผ่านครบทุกข้อระบบจึงจะบันทึกส่งงาน',
        'content_html': (
            '<p><b>คำชี้แจง:</b> ให้นักเรียนฝึกเรียงลำดับแบบแทรกจากชุดตัวเลขสุ่มไม่ซ้ำ <b>8 ตัว</b> ทำงานจนครบ <b>8 รอบ</b> ทั้ง 2 ข้อ '
            '(รอบที่ 1 คงลำดับเดิม รอบที่ 2–8 หยิบตัวถัดไปแทรกในส่วนหน้าที่เรียงแล้ว) สามารถพิมพ์ตัวเลขหรือคลิก/ลากตัวเลขมาวางในช่องได้ '
            'หากตอบผิด ระบบจะล้างตารางและสุ่มชุดตัวเลขใหม่ทั้ง 2 ข้อ</p>'
        ),
    },
    {
        'ws_type': LearningActivity.WS_LEAP_YEAR,
        'title': 'ใบงานที่ 4: ปีอธิกสุรทิน (พ.ศ. และ ค.ศ.)',
        'description': 'สุ่มเลขปี พ.ศ. 2 ข้อ และ ค.ศ. 2 ข้อ ตอบว่าเป็นปีอธิกสุรทินหรือไม่ พร้อมเลือกเหตุผลที่ถูกต้องตามเงื่อนไขหาร 4, 100, 400',
        'content_html': (
            '<p><b>คำชี้แจง:</b> ให้นักเรียนตรวจสอบปีที่สุ่มให้ทั้งหมด <b>4 ข้อ</b> (ปี พ.ศ. 2 ข้อ และปี ค.ศ. 2 ข้อ) '
            'โดยเลือกคำตอบว่า <b>เป็นปีอธิกสุรทินหรือไม่</b> พร้อมระบุ<b>เหตุผลที่ถูกต้อง</b>ตามผังงานเงื่อนไข '
            'หากมีข้อใดผิด ระบบจะสุ่มชุดปีใหม่ทั้งหมดเพื่อให้นักเรียนฝึกทำใหม่</p>'
        ),
    },
    {
        'ws_type': LearningActivity.WS_LINEAR_SEARCH,
        'title': 'ใบงานที่ 5: การค้นหาข้อมูลแบบเรียงลำดับ (Linear Search)',
        'description': 'ค้นหาข้อมูลจากชุดตัวเลขสุ่ม 12 ข้อมูล (index 1-12) ตอบคำถาม 8 ข้อ ครอบคลุมทั้งกรณีพบข้อมูลและไม่พบข้อมูล',
        'content_html': (
            '<p><b>คำชี้แจง:</b> ระบบสุ่มชุดตัวเลข <b>12 ข้อมูล</b> (นับตำแหน่ง index 1 ถึง 12) และกำหนดคำถาม <b>8 ข้อ</b> '
            '(มีทั้งกรณีที่พบข้อมูลและไม่พบข้อมูล) ให้นักเรียนระบุว่าพบหรือไม่พบ ตำแหน่ง index ที่พบ และจำนวนครั้งที่เปรียบเทียบ '
            'หากไม่ถูกต้อง ระบบจะสุ่มชุดข้อมูลและคำถามใหม่</p>'
        ),
    },
    {
        'ws_type': LearningActivity.WS_BINARY_SEARCH,
        'title': 'ใบงานที่ 6: การค้นหาข้อมูลแบบเรียงทวิภาค (Binary Search)',
        'description': 'ค้นหาแบบทวิภาคจากชุดข้อมูลที่เรียงแล้ว 12 ข้อมูล จำนวน 2 ข้อ (พบข้อมูลและไม่พบข้อมูล) ใช้ left (L), right (R) และ [ (L+R)/2 ] ปัดทศนิยมขึ้น',
        'content_html': (
            '<p><b>คำชี้แจง:</b> ให้นักเรียนแก้โจทย์การค้นหาข้อมูลแบบเรียงทวิภาคบนข้อมูลที่เรียงลำดับแล้ว <b>12 ข้อมูล</b> (ตารางลำดับที่ 1 ถึง 12) '
            'จำนวน <b>2 ข้อ</b> (ครอบคลุมทั้งกรณีพบข้อมูลและไม่พบข้อมูล) โดยกรอกค่า <b>left (L)</b>, <b>right (R)</b>, <b>mid</b> (คำนวณจาก <b>[ (L+R)/2 ]</b> โดยหากได้ .5 ให้<b>ปัดทศนิยมขึ้น</b>), '
            'ค่าในตารางลำดับที่ mid และการตัดช่วงในแต่ละรอบ พร้อมสรุปผล หากไม่ถูกต้อง ระบบจะสุ่มโจทย์ใหม่</p>'
        ),
    },
]


def ensure_period2_interactive_worksheets(academic_year=None, created_by=None):
    """สร้างใบงานสุ่มโจทย์อัตโนมัติทั้ง 6 ใบงานลงในช่วงคะแนนที่ 2 (order_no=2, semester='2') หากยังไม่มี"""
    yr = (academic_year or get_current_academic_year()).strip()
    p2 = ScorePeriod.objects.filter(academic_year=yr, semester='2', order_no=2).order_by('id').first()
    if not p2:
        return []
    existing_ws = set(
        LearningActivity.objects.filter(academic_year=yr, semester='2', score_period=p2)
        .exclude(interactive_worksheet='')
        .values_list('interactive_worksheet', flat=True)
    )
    max_ord = (
        LearningActivity.objects.filter(academic_year=yr, semester='2', score_period=p2).aggregate(m=Max('order_no'))['m'] or 0
    )
    _UPGRADED_EQUIV = {
        LearningActivity.WS_LEAP_YEAR: LearningActivity.WS_SEM2_LEAP_YEAR,
        LearningActivity.WS_LINEAR_SEARCH: LearningActivity.WS_SEM2_LINEAR_SEARCH,
        LearningActivity.WS_BINARY_SEARCH: LearningActivity.WS_SEM2_BINARY_SEARCH,
    }
    created = []
    for meta in PERIOD2_INTERACTIVE_WORKSHEETS_META:
        ws_code = meta['ws_type']
        if ws_code in existing_ws or _UPGRADED_EQUIV.get(ws_code) in existing_ws:
            continue
        max_ord += 1
        act = LearningActivity.objects.create(
            title=meta['title'],
            order_no=max_ord,
            description=meta['description'],
            content_html=meta['content_html'],
            activity_type=LearningActivity.TYPE_QA,
            interactive_worksheet=meta['ws_type'],
            academic_year=yr,
            semester='2',
            score_period=p2,
            max_score=5.0,
            is_active=True,
            created_by=created_by,
        )
        ensure_activity_default_grading_tiers(act)
        created.append(act)
    return created


# =============================================================================
# 16. ระบบยืนยันตัวตน Google OAuth 2.0 + OIDC + PKCE (Env Var Priority)
# =============================================================================
def generate_pkce_pair():
    """สร้างคู่ PKCE code_verifier และ code_challenge (S256) ตามมาตรฐาน RFC 7636"""
    code_verifier = secrets.token_urlsafe(64)
    digest = hashlib.sha256(code_verifier.encode('ascii')).digest()
    code_challenge = base64.urlsafe_b64encode(digest).rstrip(b'=').decode('ascii')
    return code_verifier, code_challenge


def _decode_jwt_segment(segment):
    """ถอดรหัส Base64URL ของส่วนย่อย JWT (header / payload) เป็น dict"""
    if not segment:
        raise ValueError('รูปแบบ Google ID Token ไม่ถูกต้อง')
    padded = segment + ('=' * (-len(segment) % 4))
    raw = base64.urlsafe_b64decode(padded.encode('ascii'))
    data = json.loads(raw.decode('utf-8'))
    if not isinstance(data, dict):
        raise ValueError('โครงสร้าง JSON ภายใน Google ID Token ไม่ถูกต้อง')
    return data


def _decode_jwt_unverified(id_token):
    """แยก header และ claims จาก JWT ID Token ที่ได้รับโดยตรงจาก Google Token Endpoint (HTTPS)"""
    parts = str(id_token or '').strip().split('.')
    if len(parts) != 3 or not all(parts):
        raise ValueError('Google ID Token ไม่ได้อยู่ในรูปแบบ JWT 3 ส่วนที่ถูกต้อง')
    header = _decode_jwt_segment(parts[0])
    claims = _decode_jwt_segment(parts[1])
    return header, claims


def get_google_oauth_config(setting=None):
    """อ่านค่าการตั้งค่า Google OAuth 2.0 โดยให้ Environment Variable มีลำดับความสำคัญสูงสุด"""
    setting = setting or SystemSetting.get()
    env_client_id = (
        os.environ.get('GOOGLE_OAUTH_CLIENT_ID')
        or os.environ.get('GOOGLE_CLIENT_ID')
        or getattr(settings, 'GOOGLE_OAUTH_CLIENT_ID', '')
        or ''
    ).strip()
    env_client_secret = (
        os.environ.get('GOOGLE_OAUTH_CLIENT_SECRET')
        or os.environ.get('GOOGLE_CLIENT_SECRET')
        or getattr(settings, 'GOOGLE_OAUTH_CLIENT_SECRET', '')
        or ''
    ).strip()
    env_redirect_uri = (
        os.environ.get('GOOGLE_OAUTH_REDIRECT_URI')
        or os.environ.get('GOOGLE_REDIRECT_URI')
        or getattr(settings, 'GOOGLE_OAUTH_REDIRECT_URI', '')
        or ''
    ).strip()
    env_allowed_domain = (
        os.environ.get('GOOGLE_OAUTH_ALLOWED_DOMAIN')
        or getattr(settings, 'GOOGLE_OAUTH_ALLOWED_DOMAIN', '')
        or ''
    ).strip().lower().lstrip('@')

    client_id = env_client_id or (setting.google_client_id or '').strip()
    client_secret = env_client_secret or (setting.google_client_secret or '').strip()
    allowed_domain = (
        env_allowed_domain
        or (setting.allowed_oauth_domain or 'debsirin.ac.th').strip().lower().lstrip('@')
        or 'debsirin.ac.th'
    )
    return {
        'client_id': client_id,
        'client_secret': client_secret,
        'redirect_uri': env_redirect_uri,
        'allowed_domain': allowed_domain,
        'client_id_source': 'env' if env_client_id else ('db' if client_id else ''),
        'client_secret_source': 'env' if env_client_secret else ('db' if client_secret else ''),
        'redirect_uri_source': 'env' if env_redirect_uri else 'auto',
        'is_configured': bool(client_id and client_secret),
    }


def build_google_oauth_redirect_uri(request):
    """สร้าง Redirect URI สำหรับ callback ของ Google OAuth 2.0 (Env Var สำคัญกว่าค่าอัตโนมัติ)"""
    override = (
        os.environ.get('GOOGLE_OAUTH_REDIRECT_URI')
        or os.environ.get('GOOGLE_REDIRECT_URI')
        or getattr(settings, 'GOOGLE_OAUTH_REDIRECT_URI', '')
        or ''
    ).strip()
    if override:
        return override
    from django.urls import reverse
    return request.build_absolute_uri(reverse('core:google_oauth_callback'))


def build_google_oauth_authorize_url(
    client_id,
    redirect_uri,
    state,
    nonce,
    allowed_domain='debsirin.ac.th',
    code_challenge='',
):
    """สร้าง URL สำหรับส่งผู้ใช้ไปยืนยันตัวตนกับ Google Accounts (OAuth 2.0 + OIDC + PKCE)"""
    params = {
        'client_id': client_id,
        'redirect_uri': redirect_uri,
        'response_type': 'code',
        'scope': 'openid email profile',
        'state': state,
        'nonce': nonce,
        'access_type': 'online',
        'prompt': 'select_account',
    }
    if code_challenge:
        params['code_challenge'] = code_challenge
        params['code_challenge_method'] = 'S256'
    if allowed_domain:
        params['hd'] = allowed_domain
    return 'https://accounts.google.com/o/oauth2/v2/auth?' + urllib.parse.urlencode(params)


def verify_google_oauth_code_and_fetch_identity(
    code,
    redirect_uri,
    client_id,
    client_secret,
    expected_nonce='',
    code_verifier='',
):
    """แลก Authorization Code (พร้อม PKCE code_verifier) และตรวจสอบ ID Token + OIDC UserInfo จาก Google"""
    if not code:
        raise ValueError('ไม่พบรหัสยืนยันตัวตน (authorization code) จาก Google')

    token_params = {
        'code': code,
        'client_id': client_id,
        'client_secret': client_secret,
        'redirect_uri': redirect_uri,
        'grant_type': 'authorization_code',
    }
    if code_verifier:
        token_params['code_verifier'] = code_verifier

    token_payload = urllib.parse.urlencode(token_params).encode('utf-8')
    token_req = urllib.request.Request(
        'https://oauth2.googleapis.com/token',
        data=token_payload,
        headers={
            'Content-Type': 'application/x-www-form-urlencoded',
            'Accept': 'application/json',
        },
        method='POST',
    )
    try:
        with urllib.request.urlopen(token_req, timeout=12) as resp:
            token_data = json.loads(resp.read().decode('utf-8'))
    except urllib.error.HTTPError as ex:
        err_body = ''
        try:
            err_body = ex.read().decode('utf-8', errors='ignore')
        except Exception:
            pass
        raise ValueError(f'ไม่สามารถแลก Token กับ Google ได้ ({ex.code}): {err_body[:200]}')
    except Exception as ex:
        raise ValueError(f'เชื่อมต่อ Google OAuth Token Endpoint ไม่สำเร็จ: {ex}')

    id_token = (token_data.get('id_token') or '').strip()
    if not id_token:
        raise ValueError('Google ไม่ได้ส่ง ID Token กลับมา')

    # ตรวจสอบ Claims ตามมาตรฐาน OpenID Connect Core 1.0 §3.1.3.7 (ได้รับ ID Token โดยตรงผ่าน TLS จาก Google)
    _, claims = _decode_jwt_unverified(id_token)

    iss = str(claims.get('iss') or '').strip()
    if iss not in ('accounts.google.com', 'https://accounts.google.com'):
        raise ValueError('Google ID Token issuer ไม่ถูกต้อง')

    aud = claims.get('aud')
    if isinstance(aud, list):
        if client_id not in aud or str(claims.get('azp') or '').strip() != client_id:
            raise ValueError('Google ID Token aud/azp ไม่ตรงกับ Client ID ของระบบ')
    elif str(aud or '').strip() != client_id:
        raise ValueError('Google ID Token aud ไม่ตรงกับ Client ID ของระบบ')

    sub = str(claims.get('sub') or '').strip()
    if not sub:
        raise ValueError('ไม่พบรหัสประจำตัวบัญชี (sub) ใน Google ID Token')

    now_ts = int(py_time.time())
    raw_exp = claims.get('exp')
    if raw_exp is None:
        raise ValueError('ไม่พบเวลาหมดอายุ (exp) ใน Google ID Token')
    try:
        if int(raw_exp) <= now_ts - 30:
            raise ValueError('Google ID Token หมดอายุแล้ว')
    except (TypeError, ValueError) as ex:
        if 'หมดอายุ' in str(ex):
            raise
        raise ValueError('รูปแบบเวลาหมดอายุ (exp) ใน Google ID Token ไม่ถูกต้อง')

    raw_iat = claims.get('iat')
    if raw_iat is not None:
        try:
            if int(raw_iat) > now_ts + 300:
                raise ValueError('เวลาออกบัตร (iat) ของ Google ID Token ไม่ถูกต้อง')
        except (TypeError, ValueError) as ex:
            if 'เวลาออกบัตร' in str(ex):
                raise
            raise ValueError('รูปแบบเวลาออกบัตร (iat) ใน Google ID Token ไม่ถูกต้อง')

    if expected_nonce:
        token_nonce = str(claims.get('nonce') or '').strip()
        if not token_nonce or not secrets.compare_digest(token_nonce, expected_nonce):
            raise ValueError('Google ID Token nonce ไม่ตรงกัน')

    email_verified = str(claims.get('email_verified', '')).lower() == 'true'
    if not email_verified:
        raise ValueError('อีเมล Google นี้ยังไม่ได้ยืนยันตัวตน (email_verified)')

    email = str(claims.get('email') or '').strip().lower()
    hd = str(claims.get('hd') or '').strip().lower()
    full_name = str(claims.get('name') or '').strip()
    picture = str(claims.get('picture') or '').strip()

    # เรียก OIDC UserInfo Endpoint ด้วย Bearer Access Token และเทียบ sub Binding
    access_token = str(token_data.get('access_token') or '').strip()
    if access_token:
        userinfo_req = urllib.request.Request(
            'https://openidconnect.googleapis.com/v1/userinfo',
            headers={
                'Authorization': f'Bearer {access_token}',
                'Accept': 'application/json',
            },
            method='GET',
        )
        try:
            with urllib.request.urlopen(userinfo_req, timeout=12) as ui_resp:
                userinfo = json.loads(ui_resp.read().decode('utf-8'))
        except urllib.error.HTTPError as ex:
            raise ValueError(f'ไม่สามารถดึงข้อมูลผู้ใช้จาก Google UserInfo Endpoint ({ex.code})')
        except Exception as ex:
            raise ValueError(f'เชื่อมต่อ Google OIDC UserInfo Endpoint ไม่สำเร็จ: {ex}')

        ui_sub = str(userinfo.get('sub') or '').strip()
        if not ui_sub or not secrets.compare_digest(ui_sub, sub):
            raise ValueError('รหัสผู้ใช้ (sub) จาก Google UserInfo ไม่ตรงกับ ID Token')
        if str(userinfo.get('email_verified', '')).lower() != 'true':
            raise ValueError('อีเมลจาก Google UserInfo ยังไม่ได้ยืนยันตัวตน')
        ui_email = str(userinfo.get('email') or '').strip().lower()
        if ui_email and email and ui_email != email:
            raise ValueError('อีเมลจาก Google UserInfo ไม่ตรงกับ ID Token')
        email = ui_email or email
        hd = str(userinfo.get('hd') or hd or '').strip().lower()
        full_name = str(userinfo.get('name') or full_name or '').strip()
        picture = str(userinfo.get('picture') or picture or '').strip()

    if not email or '@' not in email:
        raise ValueError('ไม่พบข้อมูลอีเมลที่ยืนยันแล้วจาก Google')

    return {
        'email': email,
        'email_verified': True,
        'hd': hd,
        'sub': sub,
        'name': full_name,
        'picture': picture,
    }


