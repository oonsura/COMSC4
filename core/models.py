"""
Models ของระบบ COMSC4 (ครบทุกส่วนงานและตารางตามสเปกข้อ 5)
- User (รองรับ 3 บทบาท: admin, teacher, student)
- UserProfile (ตาราง user_profiles: user_id, profile_image_url, updated_at)
- UserSession (ตาราง user_sessions: user_id, session_token, device_info, created_at, last_active)
- SystemSetting (ตั้งค่า Google OAuth @debsirin.ac.th, 1-Session limit, AI API Keys, การเปิด/ปิดเมนูเกมหลัก)
- Classroom (ห้องเรียน 01-14 และแผนผังที่นั่ง)
- LessonContent & AIQuiz & AIQuizQuestion & AIQuizAttempt (เนื้อหาและแบบทดสอบ AI)
- LearningActivity & ActivitySubmission (กิจกรรมการเรียนรู้และสุ่มนำเสนอผลงานพร้อมรูปประจำตัว)
- AttendanceSession & AttendanceRecord & StudentMaterialCheck (เช็คชื่อด้วยโค้ด + ตรวจ IP + แผนผังที่นั่ง + เช็คหนังสือ/สมุด)
- ScoreRule & ScoreLog (กฎคะแนนและประวัติการบวก/ลบคะแนนอัตโนมัติ)
- SortingActivity & SortingScore (ตาราง sorting_activities, sorting_scores สำหรับ dsbasicsorting)
- BingoRoom, BingoCard, BingoDrawnNumber, BingoWinner (ตาราง bingo_rooms, bingo_cards, bingo_drawn_numbers, bingo_winners)
- LottoSession, LottoResult (ตาราง lotto_sessions, lotto_results สำหรับ Debsirin Lotto)
"""
import html
import json
import re
from datetime import timedelta
from django.conf import settings
from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.core.cache import cache
from django.db import models
from django.db.models import Max, Q, Sum
from django.utils import timezone
from django.utils.html import strip_tags


STUDENT_EMAIL_REGEX = re.compile(r'^s(\d{5})@([a-zA-Z0-9.-]+)$', re.IGNORECASE)


class UserManager(BaseUserManager):
    use_in_migrations = True

    def create_user(self, username, password=None, **extra_fields):
        if not username:
            raise ValueError('ต้องระบุ username หรือรหัสประจำตัว')
        username = str(username).strip()
        user = self.model(username=username, **extra_fields)
        if password:
            user.set_password(password)
        else:
            user.set_unusable_password()
        user.save(using=self._db)
        return user

    def create_superuser(self, username, password=None, **extra_fields):
        extra_fields.setdefault('role', User.ROLE_ADMIN)
        extra_fields.setdefault('is_superuser', True)
        return self.create_user(username, password or settings.DEFAULT_ADMIN_PASSWORD, **extra_fields)


class User(AbstractBaseUser, PermissionsMixin):
    ROLE_ADMIN = 'admin'
    ROLE_TEACHER = 'teacher'
    ROLE_STUDENT = 'student'
    ROLE_CHOICES = [
        (ROLE_ADMIN, 'Admin (ผู้ดูแลระบบสูงสุด)'),
        (ROLE_TEACHER, 'ผู้ดูแล / ครูผู้สอน'),
        (ROLE_STUDENT, 'นักเรียน'),
    ]

    username = models.CharField('ชื่อผู้ใช้ / รหัสอ้างอิง', max_length=100, unique=True)
    student_id = models.CharField('เลขประจำตัวนักเรียน (5 หลัก)', max_length=15, null=True, blank=True, db_index=True)
    email = models.EmailField('อีเมลโรงเรียน (@debsirin.ac.th)', max_length=150, blank=True, db_index=True)
    title_prefix = models.CharField('คำนำหน้า', max_length=30, blank=True)
    first_name = models.CharField('ชื่อ', max_length=150, blank=True)
    last_name = models.CharField('นามสกุล', max_length=150, blank=True)
    classroom = models.ForeignKey(
        'Classroom', null=True, blank=True, on_delete=models.SET_NULL,
        related_name='students', verbose_name='ชั้น/ห้อง'
    )
    room_code = models.CharField('รหัสห้อง (เช่น 01-14)', max_length=20, blank=True, db_index=True)
    class_number = models.PositiveIntegerField('เลขที่', default=0, db_index=True)
    group_name = models.CharField('กลุ่มเรียน/กลุ่มย่อย', max_length=50, blank=True, default='A')
    role = models.CharField('บทบาท', max_length=15, choices=ROLE_CHOICES, default=ROLE_STUDENT, db_index=True)
    academic_year = models.CharField('ปีการศึกษา', max_length=20, blank=True, default='2569', db_index=True)
    profile_photo = models.ImageField('รูปประจำตัว', upload_to='profiles/', null=True, blank=True)
    total_score = models.FloatField('คะแนนรวม', default=0.0, db_index=True)
    allow_google_oauth = models.BooleanField('อนุญาตล็อกอินด้วย Google OAuth', default=True)
    allow_password_login = models.BooleanField('อนุญาตล็อกอินด้วยรหัสผ่าน (กรณีพิเศษ)', default=False)
    current_session_key = models.CharField('Session ปัจจุบัน', max_length=100, blank=True)
    current_device_info = models.CharField('อุปกรณ์ปัจจุบัน', max_length=255, blank=True)
    is_active = models.BooleanField('เปิดใช้งาน', default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = UserManager()

    USERNAME_FIELD = 'username'
    REQUIRED_FIELDS = []

    class Meta:
        verbose_name = 'ผู้ใช้'
        verbose_name_plural = 'ผู้ใช้'
        ordering = ['room_code', 'class_number', 'student_id', 'username']
        constraints = [
            models.UniqueConstraint(
                fields=['student_id', 'academic_year'],
                condition=Q(role='student', student_id__isnull=False) & ~Q(student_id=''),
                name='uniq_student_id_per_academic_year',
            ),
        ]

    def __str__(self):
        if self.role == self.ROLE_STUDENT and self.student_id:
            return f'{self.student_id} {self.get_full_name()} ({self.room_display})'
        return f'{self.username} ({self.get_role_display()})'

    def get_full_name(self):
        parts = [self.title_prefix, self.first_name, self.last_name]
        name = ' '.join(p.strip() for p in parts if p and p.strip())
        return name or self.username

    def get_short_name(self):
        return self.first_name or self.username

    @property
    def room_display(self):
        if self.classroom:
            return self.classroom.name
        if self.room_code:
            if self.room_code.isdigit():
                return f'ม.4/{int(self.room_code)}'
            if '-' in self.room_code:
                g_part, r_part = self.room_code.split('-', 1)
                if g_part.isdigit() and r_part.isdigit():
                    return f'ม.{int(g_part)}/{int(r_part)}'
            return self.room_code
        return '-'

    @property
    def is_staff(self):
        return self.role in (self.ROLE_ADMIN, self.ROLE_TEACHER) and self.is_active

    @property
    def is_admin_role(self):
        return self.role == self.ROLE_ADMIN

    @property
    def is_teacher_role(self):
        return self.role in (self.ROLE_ADMIN, self.ROLE_TEACHER)

    @property
    def is_student_role(self):
        return self.role == self.ROLE_STUDENT

    @property
    def avatar_url(self):
        if self.profile_photo:
            try:
                return self.profile_photo.url
            except Exception:
                pass
        if hasattr(self, 'profile_record') and self.profile_record.profile_image_url:
            return self.profile_record.profile_image_url
        return ''

    @property
    def avatar_initial(self):
        if self.first_name:
            return self.first_name[0].upper()
        if self.username:
            return self.username[0].upper()
        return 'S'

    def recalculate_total_score(self):
        cur_sem = (SystemSetting.objects.values_list('current_semester', flat=True).first() or '2').strip() or '2'
        per_period_raw = {}
        period_ids = set()
        seen_sub_ids = set()
        seen_act_ids = set()
        legacy_act_reasons = set()

        for pid, src, pts, reason, act_id, act_pid, sub_id in (
            self.score_logs.filter(Q(score_period__semester=cur_sem) | Q(score_period__isnull=True, semester=cur_sem))
            .values_list(
                'score_period_id',
                'source_module',
                'points',
                'reason',
                'activity_id',
                'activity__score_period_id',
                'activity_submission_id',
            )
        ):
            val = float(pts or 0.0)
            r_txt = reason or ''
            is_consider = '[CONSIDER:' in r_txt
            is_worksheet_log = (src == 'activity' and not is_consider and val >= 0)
            if act_id is not None:
                eff_pid = act_pid
                if eff_pid is None:
                    continue
            else:
                eff_pid = pid

            bucket = per_period_raw.setdefault(eff_pid, {'activity': 0.0, 'other': 0.0})
            if is_worksheet_log:
                bucket['activity'] += val
                if sub_id:
                    seen_sub_ids.add(sub_id)
                if act_id:
                    seen_act_ids.add(act_id)
                legacy_act_reasons.add((eff_pid, r_txt))
            else:
                bucket['other'] += val
            if eff_pid:
                period_ids.add(eff_pid)

        for sub_id, act_id, act_title, act_pid, sub_score in (
            ActivitySubmission.objects.filter(
                student=self,
                activity__semester=cur_sem,
                activity__score_period__isnull=False,
                score_awarded__isnull=False,
            ).values_list('id', 'activity_id', 'activity__title', 'activity__score_period_id', 'score_awarded')
        ):
            if sub_id in seen_sub_ids or act_id in seen_act_ids:
                continue
            title_token = f'"{act_title}"'
            already_legacy = any(
                (p_id == act_pid and (title_token in r_str or f'คะแนน {act_title}' in r_str))
                for p_id, r_str in legacy_act_reasons
            )
            if already_legacy:
                continue
            bucket = per_period_raw.setdefault(act_pid, {'activity': 0.0, 'other': 0.0})
            bucket['activity'] += float(sub_score or 0.0)
            period_ids.add(act_pid)

        period_map = (
            {p.id: p for p in ScorePeriod.objects.filter(pk__in=period_ids)}
            if period_ids else {}
        )
        prop_pids = [pid for pid, p in period_map.items() if p.score_calc_mode == ScorePeriod.CALC_PROPORTIONAL]
        act_max_map = {}
        if prop_pids:
            for row in (
                LearningActivity.objects.filter(score_period_id__in=prop_pids)
                .values('score_period_id')
                .annotate(total_max=Sum('max_score'))
            ):
                act_max_map[row['score_period_id']] = float(row['total_max'] or 0.0)

        new_total = 0.0
        for pid, b in per_period_raw.items():
            act_pts = b['activity']
            if pid and pid in period_map and period_map[pid].score_calc_mode == ScorePeriod.CALC_PROPORTIONAL:
                raw_max_sum = act_max_map.get(pid, 0.0)
                if raw_max_sum > 0:
                    eff_act = round(act_pts * float(period_map[pid].max_score or 0.0) / raw_max_sum, 2)
                else:
                    eff_act = act_pts
                period_net = eff_act + b['other']
            else:
                eff_act = act_pts
                period_net = eff_act + b['other']
                if pid and pid in period_map:
                    p_cap = float(period_map[pid].max_score or 0.0)
                    if p_cap > 0 and period_net > p_cap:
                        period_net = p_cap
            new_total += period_net

        new_total = round(new_total, 2)
        if self.total_score != new_total:
            self.total_score = new_total
            User.objects.filter(pk=self.pk).update(total_score=self.total_score)
        return self.total_score

    def save(self, *args, **kwargs):
        if self.role in (self.ROLE_ADMIN, self.ROLE_TEACHER):
            self.academic_year = ''
        else:
            if not (self.academic_year or '').strip():
                self.academic_year = (
                    SystemSetting.objects.values_list('current_academic_year', flat=True).first() or '2569'
                )
            if self.student_id and not self.email:
                self.email = f's{self.student_id}@debsirin.ac.th'
        super().save(*args, **kwargs)


class UserProfile(models.Model):
    """ตาราง user_profiles ตามข้อ 5 ในสเปก"""
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='profile_record')
    profile_image_url = models.CharField('URL รูปประจำตัว', max_length=500, blank=True)
    bio = models.CharField('ข้อความแนะนำตัว', max_length=255, blank=True)
    phone = models.CharField('เบอร์ติดต่อ', max_length=30, blank=True)
    ui_preferences_json = models.TextField('การตั้งค่าการใช้งานล่าสุด (JSON)', blank=True, default='{}')
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'user_profiles'
        verbose_name = 'โปรไฟล์ผู้ใช้'
        verbose_name_plural = 'โปรไฟล์ผู้ใช้'

    def __str__(self):
        return f'Profile of {self.user.username}'

    def get_ui_preferences(self):
        raw = self.ui_preferences_json or '{}'
        try:
            data = json.loads(raw)
        except Exception:
            data = {}
        if not isinstance(data, dict):
            data = {}
        sidebar_open = data.get('sidebar_open')
        if not isinstance(sidebar_open, dict):
            data['sidebar_open'] = {}
        return data

    def update_ui_preferences(self, updates):
        data = self.get_ui_preferences()
        if not isinstance(updates, dict):
            return data
        for key, val in updates.items():
            if key == 'sidebar_open' and isinstance(val, dict):
                sb = dict(data.get('sidebar_open') or {})
                for nav_id, flag in val.items():
                    sb[str(nav_id)] = bool(flag)
                data['sidebar_open'] = sb
            else:
                data[key] = val
        self.ui_preferences_json = json.dumps(data, ensure_ascii=False)
        self.save(update_fields=['ui_preferences_json', 'updated_at'])
        return data


class UserSession(models.Model):
    """ตาราง user_sessions ตามข้อ 5 ในสเปก สำหรับควบคุม 1 Session ต่อบัญชีนักเรียน"""
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='user_sessions')
    session_token = models.CharField('Session Token', max_length=120, db_index=True)
    device_info = models.CharField('ข้อมูลอุปกรณ์/เบราว์เซอร์', max_length=300, blank=True)
    ip_address = models.CharField('IP Address', max_length=64, blank=True)
    is_active = models.BooleanField('ใช้งานอยู่', default=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    last_active = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'user_sessions'
        ordering = ['-last_active']
        verbose_name = 'เซสชันผู้ใช้'
        verbose_name_plural = 'เซสชันผู้ใช้'

    def __str__(self):
        return f'{self.user.username} @ {self.device_info} ({self.session_token[:8]})'


class SystemSetting(models.Model):
    """ตั้งค่าระบบส่วนกลางสำหรับ Admin และครูผู้สอน"""
    SEMESTER_1 = '1'
    SEMESTER_2 = '2'
    SEMESTER_CHOICES = [
        (SEMESTER_1, 'ภาคเรียนที่ 1 (CLANG)'),
        (SEMESTER_2, 'ภาคเรียนที่ 2 (COMSC4)'),
    ]

    site_title = models.CharField('ชื่อระบบหลัก', max_length=150, default='COMSC4 DEBSIRIN')
    site_subtitle = models.CharField('คำอธิบายระบบ', max_length=200, default='ระบบจัดการการเรียนการสอนวิทยาการคำนวณ โรงเรียนเทพศิรินทร์')
    current_semester = models.CharField('ภาคเรียนปัจจุบัน', max_length=5, choices=SEMESTER_CHOICES, default=SEMESTER_2)
    semester1_rooms_json = models.TextField('ห้องเรียนที่อนุญาตภาคเรียนที่ 1 (JSON)', blank=True, default='[]')
    semester2_rooms_json = models.TextField('ห้องเรียนที่อนุญาตภาคเรียนที่ 2 (JSON)', blank=True, default='[]')
    homeroom_class_code = models.CharField('ชั้น/ห้อง ประจำชั้น (เปิดเมนู ห้องของฉัน)', max_length=20, blank=True, default='')
    homeroom_duty_slots_per_day = models.PositiveSmallIntegerField('จำนวนนักเรียนเวรประจำวันต่อวัน', default=2)
    homeroom_duty_group_open = models.BooleanField('เปิดให้นักเรียนเลือก/ลากกลุ่มเวรเอง', default=True)
    homeroom_contact_teachers = models.CharField('ข้อมูลครูที่ปรึกษาหัวตารางติดต่อ', max_length=255, blank=True, default='')
    homeroom_photo_strict_waitlist = models.BooleanField('รูปไม่ผ่านเกณฑ์ส่งเข้าว่าที่ทันที', default=True)
    homeroom_profile_open = models.BooleanField('เปิดเมนูแบบกรอกรายละเอียดส่วนตัวให้นักเรียน', default=True)
    allowed_oauth_domain = models.CharField('โดเมน Google OAuth ที่อนุญาต', max_length=100, default='debsirin.ac.th')
    google_client_id = models.CharField('Google OAuth Client ID', max_length=255, blank=True)
    google_client_secret = models.CharField('Google OAuth Client Secret', max_length=255, blank=True)
    enforce_single_session_student = models.BooleanField('บังคับนักเรียนใช้ได้ 1 Session ต่อบัญชี', default=True)
    enforce_single_session_staff = models.BooleanField('บังคับครู/Admin ใช้ได้ 1 Session ต่อบัญชี', default=False)
    # AI API Setting (Module B)
    ai_provider = models.CharField(
        'ผู้ให้บริการ AI สร้างข้อสอบ', max_length=20,
        choices=[('gemini', 'Google Gemini API'), ('claude', 'Anthropic Claude API')],
        default='gemini'
    )
    gemini_api_key = models.CharField('Gemini API Key', max_length=255, blank=True)
    claude_api_key = models.CharField('Claude API Key', max_length=255, blank=True)
    # เปิด/ปิดเมนูเกมหลักสำหรับนักเรียน
    sorting_menu_open = models.BooleanField('เปิดเมนูกิจกรรมเรียงลำดับ (DSBasicSorting)', default=True)
    bingo_menu_open = models.BooleanField('เปิดเมนูเกม Bingo', default=True)
    lotto_menu_open = models.BooleanField('เปิดเมนูระบบสุ่ม Debsirin Lotto', default=True)
    linear_search_menu_open = models.BooleanField('เปิดเมนูเกมการค้นหาข้อมูลแบบเรียงลำดับ', default=True)
    binary_search_menu_open = models.BooleanField('เปิดเมนูเกมการค้นหาข้อมูลแบบเรียงทวิภาค', default=True)
    leap_year_menu_open = models.BooleanField('เปิดเมนูเกมปีอธิกสุรทิน', default=True)
    # ตรวจสอบ IP ห้องเรียนเมื่อเช็คชื่อ
    attendance_check_ip_prefix = models.CharField(
        'Prefix IP ที่อนุญาตให้เช็คชื่อ (คั่นด้วยจุลภาค, เว้นว่าง=ทุก IP)',
        max_length=200, blank=True, default=''
    )
    allow_multi_room_attendance = models.BooleanField(
        'อนุญาตเปิดรอบเช็คชื่อพร้อมกันหลายห้อง',
        default=False
    )
    theme_colors_json = models.TextField('ตั้งค่าสีธีมระบบ (JSON)', default='{}', blank=True)
    semester1_theme_colors_json = models.TextField('ตั้งค่าสีธีมภาคเรียนที่ 1 (CLANG) (JSON)', default='{}', blank=True)
    sidebar_heading_size_px = models.PositiveSmallIntegerField('ขนาดตัวอักษรหัวข้อใหญ่เมนูข้าง (px)', default=14)
    last_activity_max_score = models.FloatField('คะแนนกิจกรรมล่าสุด', default=5.0)
    current_academic_year = models.CharField('ปีการศึกษาปัจจุบัน (พ.ศ.)', max_length=20, default='2569')
    gdrive_service_account_json = models.TextField(
        'Google Drive Service Account JSON (สำหรับอัปโหลดอัตโนมัติ)',
        blank=True, default=''
    )
    gdrive_default_folder_url = models.CharField('Google Drive Folder เริ่มต้น', max_length=500, blank=True, default='')
    gdrive_default_folder_verified = models.BooleanField('ตรวจสอบ Google Drive Folder เริ่มต้นผ่านแล้ว', default=False)
    updated_at = models.DateTimeField(auto_now=True)

    DEFAULT_THEME_COLORS = {
        'teacher_sidebar_bg_1': '#e0f2fe',
        'teacher_sidebar_bg_2': '#fef9c3',
        'teacher_primary': '#0284c7',
        'teacher_accent': '#111827',
        'teacher_topbar_bg': '#fff7ed',
        'teacher_topbar_text': '#111827',
        'teacher_body_bg': '#f8fbff',
        'teacher_card_bg': '#ffffff',
        'teacher_card_header_bg': '#ffedd5',
        'teacher_checkin_bg': '#fef9c3',
        'student_sidebar_bg_1': '#dcfce7',
        'student_sidebar_bg_2': '#fef9c3',
        'student_primary': '#15803d',
        'student_accent': '#db2777',
        'student_topbar_bg': '#ffffff',
        'student_topbar_text': '#14532d',
        'student_body_bg': '#f8fdf9',
        'student_card_bg': '#ffffff',
        'student_card_header_bg': '#fce7f3',
        'student_checkin_bg': '#fef9c3',
        'seat_default_bg': '#ffffff',
        'seat_online_bg_1': '#bbf7d0',
        'seat_online_bg_2': '#86efac',
        'seat_online_border': '#15803d',
        'seat_checked_bg': '#dcfce7',
        'group_activity_bg': '#fce7f3',
        'group_activity_border': '#f9a8d4',
        'bingo_all_color': '#16a34a',
        'bingo_room_color': '#0284c7',
    }

    SEMESTER_1_DEFAULT_THEME_COLORS = {
        'teacher_sidebar_bg_1': '#fef9c3',
        'teacher_sidebar_bg_2': '#ffedd5',
        'teacher_primary': '#0284c7',
        'teacher_accent': '#111827',
        'teacher_topbar_bg': '#fffbeb',
        'teacher_topbar_text': '#111827',
        'teacher_body_bg': '#fffdf5',
        'teacher_card_bg': '#ffffff',
        'teacher_card_header_bg': '#ffedd5',
        'teacher_checkin_bg': '#e0f2fe',
        'student_sidebar_bg_1': '#fce7f3',
        'student_sidebar_bg_2': '#fef9c3',
        'student_primary': '#16a34a',
        'student_accent': '#be185d',
        'student_topbar_bg': '#ffffff',
        'student_topbar_text': '#14532d',
        'student_body_bg': '#fffdf5',
        'student_card_bg': '#ffffff',
        'student_card_header_bg': '#fef9c3',
        'student_checkin_bg': '#dcfce7',
        'seat_default_bg': '#ffffff',
        'seat_online_bg_1': '#fef08a',
        'seat_online_bg_2': '#fde68a',
        'seat_online_border': '#0284c7',
        'seat_checked_bg': '#dcfce7',
        'group_activity_bg': '#ffedd5',
        'group_activity_border': '#fdba74',
        'bingo_all_color': '#16a34a',
        'bingo_room_color': '#0284c7',
    }

    class Meta:
        verbose_name = 'ตั้งค่าระบบ'
        verbose_name_plural = 'ตั้งค่าระบบ'

    SETTING_CACHE_KEY = 'comsc4_system_setting_singleton'

    @classmethod
    def invalidate_cache(cls):
        cache.delete(cls.SETTING_CACHE_KEY)

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)
        cache.set(self.SETTING_CACHE_KEY, self, 30)

    def delete(self, *args, **kwargs):
        self.invalidate_cache()
        return super().delete(*args, **kwargs)

    def get_theme_colors(self, semester=None):
        sem = (semester or self.current_semester or self.SEMESTER_2).strip()
        if sem == self.SEMESTER_1:
            colors = dict(self.SEMESTER_1_DEFAULT_THEME_COLORS)
            raw_json = self.semester1_theme_colors_json or '{}'
        else:
            colors = dict(self.DEFAULT_THEME_COLORS)
            raw_json = self.theme_colors_json or '{}'
        try:
            parsed = json.loads(raw_json)
            if isinstance(parsed, dict):
                for k, v in parsed.items():
                    if k in colors and isinstance(v, str) and re.match(r'^#[0-9a-fA-F]{6}$', v.strip()):
                        colors[k] = v.strip()
        except Exception:
            pass
        return colors

    def is_games_enabled(self, semester=None):
        sem = (semester or self.current_semester or self.SEMESTER_2).strip()
        return sem != self.SEMESTER_1

    def get_semester_rooms(self, semester=None):
        sem = (semester or self.current_semester or self.SEMESTER_2).strip()
        raw = self.semester1_rooms_json if sem == self.SEMESTER_1 else self.semester2_rooms_json
        try:
            data = json.loads(raw or '[]')
            if isinstance(data, list):
                out = []
                for x in data:
                    s = str(x or '').strip()
                    if s:
                        s_norm = s.zfill(2) if s.isdigit() and len(s) < 2 else s
                        if s_norm not in out:
                            out.append(s_norm)
                return out
        except Exception:
            pass
        return []

    def set_semester_rooms(self, semester, room_codes):
        sem = (semester or self.SEMESTER_2).strip()
        cleaned = []
        for x in (room_codes or []):
            s = str(x or '').strip()
            if s:
                s_norm = s.zfill(2) if s.isdigit() and len(s) < 2 else s
                if s_norm not in cleaned:
                    cleaned.append(s_norm)
        cleaned.sort()
        val = json.dumps(cleaned, ensure_ascii=False)
        if sem == self.SEMESTER_1:
            self.semester1_rooms_json = val
        else:
            self.semester2_rooms_json = val

    def is_room_allowed_for_semester(self, room_code, semester=None):
        allowed = self.get_semester_rooms(semester=semester)
        if not allowed:
            return True
        rc = str(room_code or '').strip()
        rc_norm = rc.zfill(2) if rc.isdigit() and len(rc) < 2 else rc
        return rc_norm in allowed

    def get_effective_course_name(self, semester=None):
        return self.get_effective_site_title()

    def get_effective_site_title(self):
        return (self.site_title or 'COMSC4 DEBSIRIN').strip()

    def get_effective_site_subtitle(self):
        return (self.site_subtitle or '').strip()

    def get_homeroom_code(self):
        rc = (self.homeroom_class_code or '').strip()
        if rc.isdigit() and len(rc) < 2:
            return rc.zfill(2)
        return rc

    def get_homeroom_classroom(self):
        rc = self.get_homeroom_code()
        if not rc:
            return None
        return Classroom.objects.filter(code=rc).first()

    def is_homeroom_student(self, user):
        if not user or not getattr(user, 'is_authenticated', False) or getattr(user, 'role', '') != User.ROLE_STUDENT:
            return False
        target = self.get_homeroom_code()
        if not target:
            return False
        u_rc = str(getattr(user, 'room_code', '') or '').strip()
        if u_rc.isdigit() and len(u_rc) < 2:
            u_rc = u_rc.zfill(2)
        return bool(u_rc and u_rc == target)

    @classmethod
    def get(cls):
        cached = cache.get(cls.SETTING_CACHE_KEY)
        if cached is not None:
            return cached
        obj, _ = cls.objects.get_or_create(pk=1)
        cache.set(cls.SETTING_CACHE_KEY, obj, 30)
        return obj


class AcademicYear(models.Model):
    """ปีการศึกษาที่ Admin กดสร้างอย่างเป็นทางการ (ใช้แยกนักเรียน กิจกรรม บทเรียน คะแนน และรีเซ็ตเกม)"""
    year = models.CharField('ปีการศึกษา (พ.ศ.)', max_length=20, unique=True, db_index=True)
    title = models.CharField('คำอธิบายปีการศึกษา', max_length=120, blank=True, default='')
    is_current = models.BooleanField('ปีการศึกษาปัจจุบัน', default=False, db_index=True)
    copied_from_year = models.CharField('คัดลอกจากปีการศึกษา', max_length=20, blank=True, default='')
    lessons_copied_count = models.PositiveIntegerField('จำนวนบทเรียนที่คัดลอกมา', default=0)
    activities_copied_count = models.PositiveIntegerField('จำนวนกิจกรรมที่คัดลอกมา', default=0)
    games_reset_at = models.DateTimeField('เวลาที่รีเซ็ตเกมทั้งหมด', null=True, blank=True)
    created_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-year', '-created_at']
        verbose_name = 'ปีการศึกษา'
        verbose_name_plural = 'ปีการศึกษา'

    def __str__(self):
        return f'ปีการศึกษา {self.year}'


class LabRoomLayout(models.Model):
    """แผนผังห้องเรียนคอมพิวเตอร์กลาง (เช่น ห้อง 134, 135, 136) ที่ทุกห้องเรียนเลือกใช้งานร่วมกันได้"""
    BOARD_BOTTOM = 'bottom'
    BOARD_TOP = 'top'
    BOARD_CHOICES = [
        (BOARD_BOTTOM, 'กระดานดำ / หน้าชั้นเรียนอยู่ด้านล่างสุด (มุมมองจากหลังห้องไปหน้าห้อง)'),
        (BOARD_TOP, 'กระดานดำ / หน้าชั้นเรียนอยู่ด้านบนสุด'),
    ]
    name = models.CharField('ชื่อแผนผังห้อง (เช่น ห้อง 134)', max_length=100, unique=True)
    seat_rows = models.PositiveSmallIntegerField('จำนวนแถวแนวนอน', default=6)
    seat_cols = models.PositiveSmallIntegerField('จำนวนแถวแนวตั้ง', default=7)
    board_position = models.CharField(
        'ตำแหน่งกระดานดำ', max_length=15, choices=BOARD_CHOICES, default=BOARD_BOTTOM
    )
    layout_config = models.TextField('การตั้งค่าผังห้อง (JSON)', blank=True, default='{}')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['name']
        verbose_name = 'แผนผังห้องเรียน'
        verbose_name_plural = 'แผนผังห้องเรียน'

    def __str__(self):
        return f'{self.name} ({self.seat_rows}×{self.seat_cols})'

    def get_layout_dict(self):
        try:
            d = json.loads(self.layout_config or '{}')
            if isinstance(d, dict):
                return d
        except Exception:
            pass
        return {}

    def get_disabled_seats_set(self):
        d = self.get_layout_dict()
        disabled = d.get('disabled_seats', [])
        return set(str(x) for x in disabled)

    def get_row_order(self):
        d = self.get_layout_dict()
        default_order = 'bottom_to_top' if self.board_position == self.BOARD_BOTTOM else 'top_to_bottom'
        order = d.get('row_order', default_order)
        return order if order in ('bottom_to_top', 'top_to_bottom') else default_order

    def get_rows_sequence(self):
        if self.get_row_order() == 'bottom_to_top':
            return list(range(self.seat_rows, 0, -1))
        return list(range(1, self.seat_rows + 1))

    def get_machine_labels_dict(self):
        d = self.get_layout_dict()
        labels = d.get('machine_labels')
        if not isinstance(labels, dict):
            labels = d.get('custom_labels', {})
        return labels if isinstance(labels, dict) else {}

    def get_default_seat_numbers_dict(self, valid_class_numbers=None):
        """คำนวณเลขที่นักเรียนเริ่มต้นตามเลขเครื่องของห้องนี้ (ถ้าเลขเครื่องตรงกับเลขที่นักเรียน)"""
        disabled = self.get_disabled_seats_set()
        labels = self.get_machine_labels_dict()
        result = {}
        for key, raw_lbl in labels.items():
            skey = str(key)
            if skey in disabled or '_' not in skey:
                continue
            r_str, c_str = skey.split('_', 1)
            if not (r_str.isdigit() and c_str.isdigit()):
                continue
            r, c = int(r_str), int(c_str)
            if not (1 <= r <= self.seat_rows and 1 <= c <= self.seat_cols):
                continue
            s = str(raw_lbl or '').strip()
            if not s:
                continue
            if s.isdigit():
                num = int(s)
            else:
                m = re.search(r'(\d+)', s)
                num = int(m.group(1)) if m else 0
            if num > 0 and (valid_class_numbers is None or num in valid_class_numbers):
                result[skey] = num
        return result

    def sync_linked_classrooms(self):
        self.classrooms.update(
            seat_rows=self.seat_rows,
            seat_cols=self.seat_cols,
            board_position=self.board_position,
        )


class Classroom(models.Model):
    """ห้องเรียน (เช่น ห้อง 01 ถึง 14) พร้อมขนาดแผนผังที่นั่งและตำแหน่งกระดานดำที่ปรับแก้ไขได้"""
    BOARD_BOTTOM = 'bottom'
    BOARD_TOP = 'top'
    BOARD_CHOICES = [
        (BOARD_BOTTOM, 'กระดานดำ / หน้าชั้นเรียนอยู่ด้านล่างสุด (มุมมองจากหลังห้องไปหน้าห้อง)'),
        (BOARD_TOP, 'กระดานดำ / หน้าชั้นเรียนอยู่ด้านบนสุด'),
    ]
    code = models.CharField('รหัสห้อง (เช่น 01)', max_length=10, unique=True)
    name = models.CharField('ชื่อห้องเรียน (เช่น ม.4/1)', max_length=100)
    grade_level = models.CharField('ระดับชั้น', max_length=20, default='4')
    lab_room = models.ForeignKey(
        LabRoomLayout, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='classrooms', verbose_name='แผนผังห้องที่ใช้เรียน'
    )
    seat_rows = models.PositiveSmallIntegerField('จำนวนแถวที่นั่ง', default=6)
    seat_cols = models.PositiveSmallIntegerField('จำนวนคอลัมน์ที่นั่ง', default=7)
    board_position = models.CharField(
        'ตำแหน่งกระดานดำ', max_length=15, choices=BOARD_CHOICES, default=BOARD_BOTTOM
    )
    layout_config = models.TextField(
        'การตั้งค่าผังที่นั่งเพิ่มเติม (JSON: disabled_seats, custom_labels, aisle_cols)',
        blank=True, default='{}'
    )
    self_seat_mode = models.BooleanField('นักเรียนระบุที่นั่งเอง', default=False)
    is_active = models.BooleanField('เปิดใช้งาน', default=True)

    class Meta:
        ordering = ['code']
        verbose_name = 'ห้องเรียน'
        verbose_name_plural = 'ห้องเรียน'

    def __str__(self):
        return f'{self.name} (ห้อง {self.code})'

    def get_layout_dict(self):
        try:
            d = json.loads(self.layout_config or '{}')
            if isinstance(d, dict):
                return d
        except Exception:
            pass
        return {}

    def get_effective_rows(self):
        if self.lab_room_id:
            return int(self.lab_room.seat_rows or 6)
        return int(self.seat_rows or 6)

    def get_effective_cols(self):
        if self.lab_room_id:
            return int(self.lab_room.seat_cols or 7)
        return int(self.seat_cols or 7)

    def get_effective_board_position(self):
        if self.lab_room_id:
            return self.lab_room.board_position or self.BOARD_BOTTOM
        return self.board_position or self.BOARD_BOTTOM

    def get_disabled_seats_set(self):
        if self.lab_room_id:
            return self.lab_room.get_disabled_seats_set()
        d = self.get_layout_dict()
        disabled = d.get('disabled_seats', [])
        return set(str(x) for x in disabled)

    def get_row_order(self):
        if self.lab_room_id:
            return self.lab_room.get_row_order()
        d = self.get_layout_dict()
        default_order = 'bottom_to_top' if self.board_position == self.BOARD_BOTTOM else 'top_to_bottom'
        order = d.get('row_order', default_order)
        return order if order in ('bottom_to_top', 'top_to_bottom') else default_order

    def get_custom_labels_dict(self):
        if self.lab_room_id:
            return self.lab_room.get_machine_labels_dict()
        d = self.get_layout_dict()
        labels = d.get('custom_labels', {})
        return labels if isinstance(labels, dict) else {}

    def get_rows_sequence(self):
        rows = self.get_effective_rows()
        if self.get_row_order() == 'bottom_to_top':
            return list(range(rows, 0, -1))
        return list(range(1, rows + 1))

    def has_custom_seat_override(self):
        if not self.lab_room_id:
            return False
        overrides = self.get_layout_dict().get('seat_overrides_by_lab') or {}
        return isinstance(overrides, dict) and str(self.lab_room_id) in overrides

    def get_seat_numbers_dict(self, valid_class_numbers=None):
        """คืน mapping {'row_col': class_number} โดยใช้ผังปรับเฉพาะห้อง (ถ้ามี) หรือค่าเริ่มต้นตามเลขเครื่องของ LabRoomLayout"""
        d = self.get_layout_dict()
        if self.lab_room_id:
            overrides = d.get('seat_overrides_by_lab') or {}
            lab_key = str(self.lab_room_id)
            if isinstance(overrides, dict) and lab_key in overrides:
                raw = overrides.get(lab_key) or {}
                disabled = self.lab_room.get_disabled_seats_set()
                max_r = self.lab_room.seat_rows
                max_c = self.lab_room.seat_cols
                result = {}
                if isinstance(raw, dict):
                    for k, v in raw.items():
                        skey = str(k)
                        if skey in disabled or '_' not in skey:
                            continue
                        r_str, c_str = skey.split('_', 1)
                        if not (r_str.isdigit() and c_str.isdigit()):
                            continue
                        if not (1 <= int(r_str) <= max_r and 1 <= int(c_str) <= max_c):
                            continue
                        try:
                            num = int(v)
                            if num > 0:
                                result[skey] = num
                        except (TypeError, ValueError):
                            pass
                return result
            return self.lab_room.get_default_seat_numbers_dict(valid_class_numbers=valid_class_numbers)

        raw = d.get('seat_numbers', {})
        result = {}
        if isinstance(raw, dict):
            for k, v in raw.items():
                try:
                    num = int(v)
                    if num > 0:
                        result[str(k)] = num
                except (TypeError, ValueError):
                    pass
        return result

    def get_seat_for_class_number(self, class_number):
        """ค้นหา (row, col) ที่กำหนดให้กับเลขที่นักเรียนนี้ (ถ้าไม่ได้ระบุคืน None)"""
        try:
            target = int(class_number)
        except (TypeError, ValueError):
            return None
        if target <= 0:
            return None
        for key, num in self.get_seat_numbers_dict().items():
            if num == target and '_' in key:
                parts = key.split('_', 1)
                if parts[0].isdigit() and parts[1].isdigit():
                    return int(parts[0]), int(parts[1])
        return None


# =============================================================================
# ระบบเนื้อหาและแบบทดสอบ AI
# =============================================================================
class LessonContent(models.Model):
    INTERACTIVE_NONE = ''
    INTERACTIVE_LINEAR_SEARCH = 'linear_search'
    INTERACTIVE_BINARY_SEARCH = 'binary_search'
    INTERACTIVE_LEAP_YEAR = 'leap_year'
    INTERACTIVE_BUBBLE_SORT = 'bubble_sort'
    INTERACTIVE_SELECTION_SORT = 'selection_sort'
    INTERACTIVE_INSERTION_SORT = 'insertion_sort'
    INTERACTIVE_CLANG_VAR_CALC = 'clang_var_calc'
    INTERACTIVE_CLANG_VAR_SHORTHAND = 'clang_var_shorthand'
    INTERACTIVE_CLANG_IF = 'clang_if'
    INTERACTIVE_CLANG_IF_ELSE = 'clang_if_else'
    INTERACTIVE_CLANG_IF_ELSEIF = 'clang_if_elseif'
    INTERACTIVE_CLANG_LOGIC = 'clang_logic'
    INTERACTIVE_CLANG_WHILE = 'clang_while'
    INTERACTIVE_CLANG_DO_WHILE = 'clang_do_while'
    INTERACTIVE_CLANG_BREAK_CONTINUE = 'clang_break_continue'
    INTERACTIVE_CLANG_FOR = 'clang_for'
    INTERACTIVE_CLANG_NESTED = 'clang_nested'
    INTERACTIVE_MODULE_CHOICES = [
        (INTERACTIVE_NONE, 'ไม่มีชุดจำลองอัลกอริทึม'),
        (INTERACTIVE_LINEAR_SEARCH, 'การค้นหาข้อมูลแบบเรียงลำดับ'),
        (INTERACTIVE_BINARY_SEARCH, 'การค้นหาข้อมูลแบบเรียงทวิภาค'),
        (INTERACTIVE_LEAP_YEAR, 'ปีอธิกสุรทิน'),
        (INTERACTIVE_BUBBLE_SORT, 'การเรียงลำดับแบบฟอง'),
        (INTERACTIVE_SELECTION_SORT, 'การเรียงลำดับแบบเลือก'),
        (INTERACTIVE_INSERTION_SORT, 'การเรียงลำดับแบบแทรก'),
        (INTERACTIVE_CLANG_VAR_CALC, 'จำลองตัวแปรและการคำนวณ (ภาษาซี)'),
        (INTERACTIVE_CLANG_VAR_SHORTHAND, 'จำลองตัวแปรกับรูปแบบย่อ (ภาษาซี)'),
        (INTERACTIVE_CLANG_IF, 'จำลองเงื่อนไข if (ภาษาซี)'),
        (INTERACTIVE_CLANG_IF_ELSE, 'จำลองเงื่อนไข if...else (ภาษาซี)'),
        (INTERACTIVE_CLANG_IF_ELSEIF, 'จำลองเงื่อนไข if...else if...else (ภาษาซี)'),
        (INTERACTIVE_CLANG_LOGIC, 'จำลองตัวเชื่อมเงื่อนไข && || ! (ภาษาซี)'),
        (INTERACTIVE_CLANG_WHILE, 'จำลองการวนซ้ำ while (ภาษาซี)'),
        (INTERACTIVE_CLANG_DO_WHILE, 'จำลองการวนซ้ำ do...while (ภาษาซี)'),
        (INTERACTIVE_CLANG_BREAK_CONTINUE, 'จำลอง break & continue (ภาษาซี)'),
        (INTERACTIVE_CLANG_FOR, 'จำลองการวนซ้ำ for (ภาษาซี)'),
        (INTERACTIVE_CLANG_NESTED, 'จำลองลูปซ้อนลูป Nested Loop (ภาษาซี)'),
    ]
    PDF_EMBED = 'embed'
    PDF_DOWNLOAD = 'download'
    PDF_DISPLAY_CHOICES = [
        (PDF_EMBED, 'แสดง PDF ในหน้าบทเรียน + ดาวน์โหลดได้'),
        (PDF_DOWNLOAD, 'แสดงปุ่มดาวน์โหลดอย่างเดียว'),
    ]

    title = models.CharField('หัวข้อบทเรียน', max_length=200)
    academic_year = models.CharField('ปีการศึกษา', max_length=20, default='2569', db_index=True)
    semester = models.CharField('ภาคเรียน', max_length=5, default='2', db_index=True)
    unit_number = models.PositiveSmallIntegerField('หน่วยการเรียนรู้ที่', default=1)
    summary = models.TextField('สรุปเนื้อหา / คำอธิบาย', blank=True)
    content_html = models.TextField('เนื้อหาบทเรียน', blank=True)
    interactive_module = models.CharField(
        'ชุดจำลอง Animation ประจำบทเรียน', max_length=40,
        choices=INTERACTIVE_MODULE_CHOICES, blank=True, default=''
    )
    document_pdf = models.FileField('ไฟล์เอกสาร PDF ประกอบบทเรียน', upload_to='lessons/pdfs/', null=True, blank=True)
    pdf_display_mode = models.CharField('รูปแบบการแสดง PDF', max_length=20, choices=PDF_DISPLAY_CHOICES, default=PDF_EMBED)
    attachment = models.FileField('ไฟล์สื่อประกอบ', upload_to='activities/', null=True, blank=True)
    video_url = models.URLField('ลิงก์วิดีโอ/สื่อภายนอก', blank=True)
    is_published = models.BooleanField('เผยแพร่ให้นักเรียนเห็น', default=True)
    copied_from = models.ForeignKey(
        'self', null=True, blank=True, on_delete=models.SET_NULL,
        related_name='copied_children', verbose_name='คัดลอกจากบทเรียน'
    )
    created_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name='created_lessons')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['unit_number', 'id']
        verbose_name = 'เนื้อหาบทเรียน'
        verbose_name_plural = 'เนื้อหาบทเรียน'

    def __str__(self):
        return f'หน่วยที่ {self.unit_number}: {self.title}'

    @property
    def youtube_embed_url(self):
        raw = (self.video_url or '').strip()
        if not raw:
            return ''
        m = re.search(
            r'(?:youtu\.be/|youtube\.com/(?:watch\?(?:.*&)?v=|embed/|shorts/))([A-Za-z0-9_-]{11})',
            raw,
        )
        if m:
            return f'https://www.youtube.com/embed/{m.group(1)}?rel=0&enablejsapi=1'
        return ''


class LessonAccessLog(models.Model):
    """บันทึกการเข้าใช้งานบทเรียนของนักเรียน (เปิดบทเรียน / ทดลองชุดจำลอง / ฝึกทีละขั้น)"""
    student = models.ForeignKey(User, on_delete=models.CASCADE, related_name='lesson_access_logs')
    lesson = models.ForeignKey(LessonContent, on_delete=models.CASCADE, related_name='access_logs')
    view_count = models.PositiveIntegerField('จำนวนครั้งที่เปิดบทเรียน', default=0)
    first_viewed_at = models.DateTimeField('เปิดบทเรียนครั้งแรก', null=True, blank=True)
    last_viewed_at = models.DateTimeField('เปิดบทเรียนล่าสุด', null=True, blank=True)
    lab_anim_count = models.PositiveIntegerField('จำนวนครั้งที่ทดลอง Animation', default=0)
    lab_practice_count = models.PositiveIntegerField('จำนวนขั้นที่ฝึกตอบถูก', default=0)
    lab_practice_done_count = models.PositiveIntegerField('จำนวนครั้งที่ฝึกครบทุกขั้น', default=0)
    video_watch_seconds = models.PositiveIntegerField('เวลาดูวิดีโอสะสม (วินาที)', default=0)
    video_max_pct = models.PositiveSmallIntegerField('ความคืบหน้าวิดีโอสูงสุด (%)', default=0)
    first_lab_at = models.DateTimeField('ทดลองครั้งแรก', null=True, blank=True)
    last_lab_at = models.DateTimeField('ทดลองล่าสุด', null=True, blank=True)

    class Meta:
        unique_together = [('student', 'lesson')]
        ordering = ['lesson__unit_number', 'student__room_code', 'student__class_number']
        verbose_name = 'การเข้าใช้งานบทเรียน'
        verbose_name_plural = 'การเข้าใช้งานบทเรียน'

    def __str__(self):
        return f'{self.student} - {self.lesson}'

    @property
    def has_lab_activity(self):
        return bool(self.lab_anim_count or self.lab_practice_count or self.lab_practice_done_count)


class AIQuiz(models.Model):
    lesson = models.ForeignKey(LessonContent, null=True, blank=True, on_delete=models.SET_NULL, related_name='quizzes')
    academic_year = models.CharField('ปีการศึกษา', max_length=20, default='2569', db_index=True)
    semester = models.CharField('ภาคเรียน', max_length=5, default='2', db_index=True)
    title = models.CharField('ชื่อแบบทดสอบ', max_length=200)
    topic_prompt = models.TextField('หัวข้อ/คำสั่งที่ใช้ให้ AI สร้างข้อสอบ', blank=True)
    ai_engine_used = models.CharField('สร้างโดย AI', max_length=50, default='Gemini / Smart CS Generator')
    time_limit_minutes = models.PositiveSmallIntegerField('เวลาทำข้อสอบ (นาที)', default=15)
    points_per_question = models.FloatField('คะแนนต่อข้อ', default=1.0)
    sync_to_total_score = models.BooleanField('นำคะแนนเข้าสู่ระบบคะแนนรวมอัตโนมัติ', default=True)
    is_active = models.BooleanField('เปิดให้นักเรียนทำ', default=True)
    created_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name='created_quizzes')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'แบบทดสอบ AI'
        verbose_name_plural = 'แบบทดสอบ AI'

    def __str__(self):
        return self.title


class AIQuizQuestion(models.Model):
    quiz = models.ForeignKey(AIQuiz, on_delete=models.CASCADE, related_name='questions')
    order_no = models.PositiveSmallIntegerField('ข้อที่', default=1)
    question_text = models.TextField('โจทย์คำถาม')
    choice_a = models.CharField('ตัวเลือก ก', max_length=300)
    choice_b = models.CharField('ตัวเลือก ข', max_length=300)
    choice_c = models.CharField('ตัวเลือก ค', max_length=300)
    choice_d = models.CharField('ตัวเลือก ง', max_length=300)
    correct_choice = models.CharField('ข้อที่ถูก (A/B/C/D)', max_length=1, default='A')
    explanation = models.TextField('คำอธิบายเฉลยจาก AI', blank=True)

    class Meta:
        ordering = ['order_no', 'id']

    def __str__(self):
        return f'{self.quiz.title} - ข้อ {self.order_no}'


class AIQuizAttempt(models.Model):
    quiz = models.ForeignKey(AIQuiz, on_delete=models.CASCADE, related_name='attempts')
    student = models.ForeignKey(User, on_delete=models.CASCADE, related_name='quiz_attempts')
    score = models.FloatField('คะแนนที่ได้', default=0)
    max_score = models.FloatField('คะแนนเต็ม', default=0)
    correct_count = models.PositiveSmallIntegerField('จำนวนข้อที่ถูก', default=0)
    total_questions = models.PositiveSmallIntegerField('จำนวนข้อทั้งหมด', default=0)
    answers_json = models.TextField('คำตอบที่เลือก (JSON)', default='{}')
    time_spent_seconds = models.PositiveIntegerField('เวลาที่ใช้ (วินาที)', default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']


# =============================================================================
# กิจกรรมการเรียนรู้ & สุ่มนำเสนอผลงานพร้อมรูปประจำตัว
# =============================================================================
class LearningActivity(models.Model):
    TYPE_QA = 'qa'
    TYPE_IMAGE = 'image'
    TYPE_OTHER_FILE = 'other_file'
    TYPE_GENERAL = 'general'
    TYPE_CHOICES = [
        (TYPE_QA, 'ถาม-ตอบ (ข้อความ)'),
        (TYPE_IMAGE, 'แนบรูปภาพผลงาน'),
        (TYPE_OTHER_FILE, 'อัปโหลดไฟล์อื่นๆ (PDF, DOCX, ZIP, PY ฯลฯ)'),
        (TYPE_GENERAL, 'ทั่วไป (ข้อความ/ไฟล์)'),
    ]

    STORAGE_LOCAL = 'local'
    STORAGE_GDRIVE = 'gdrive'
    STORAGE_CHOICES = [
        (STORAGE_LOCAL, 'จัดเก็บในเครื่องเซิร์ฟเวอร์ (Local Media)'),
        (STORAGE_GDRIVE, 'จัดเก็บใน Google Drive Folder (ต้องตรวจสอบผ่านก่อนอนุมัติ)'),
    ]

    PDF_EMBED = 'embed'
    PDF_DOWNLOAD = 'download'
    PDF_DISPLAY_CHOICES = [
        (PDF_EMBED, 'แสดง PDF ผ่านหน้าใบงาน + ดาวน์โหลดได้'),
        (PDF_DOWNLOAD, 'แสดงลิงก์ดาวน์โหลด PDF อย่างเดียว'),
    ]

    WS_NONE = ''
    WS_SORTING_BUBBLE = 'sorting_bubble'
    WS_SORTING_SELECTION = 'sorting_selection'
    WS_SORTING_INSERTION = 'sorting_insertion'
    WS_LEAP_YEAR = 'leap_year'
    WS_LINEAR_SEARCH = 'linear_search'
    WS_BINARY_SEARCH = 'binary_search'
    WS_CLANG_01 = 'clang_01'
    WS_CLANG_02 = 'clang_02'
    WS_CLANG_03 = 'clang_03'
    WS_CLANG_04 = 'clang_04'
    WS_CLANG_05 = 'clang_05'
    WS_CLANG_06 = 'clang_06'
    WS_CLANG_07 = 'clang_07'
    WS_CLANG_08 = 'clang_08'
    WS_CLANG_09 = 'clang_09'
    WS_CLANG_10 = 'clang_10'
    WS_CLANG_11 = 'clang_11'
    WS_CLANG_12 = 'clang_12'
    WS_CLANG_13 = 'clang_13'
    WS_CLANG_14 = 'clang_14'
    WS_CLANG_15 = 'clang_15'
    WS_CLANG_16 = 'clang_16'
    WS_CLANG_17 = 'clang_17'
    WS_CLANG_18 = 'clang_18'
    WS_SEM2_LEAP_YEAR = 'sem2_leap_year'
    WS_SEM2_LINEAR_SEARCH = 'sem2_linear_search'
    WS_SEM2_BINARY_SEARCH = 'sem2_binary_search'
    INTERACTIVE_WORKSHEET_CHOICES = [
        (WS_NONE, 'ใบงานทั่วไป (พิมพ์คำตอบ / แนบไฟล์)'),
        (WS_SORTING_BUBBLE, 'ใบงานสุ่มโจทย์: การเรียงลำดับแบบฟอง (8 ตัว · 8 รอบ · 2 ข้อ)'),
        (WS_SORTING_SELECTION, 'ใบงานสุ่มโจทย์: การเรียงลำดับแบบเลือก (8 ตัว · 8 รอบ · 2 ข้อ)'),
        (WS_SORTING_INSERTION, 'ใบงานสุ่มโจทย์: การเรียงลำดับแบบแทรก (8 ตัว · 8 รอบ · 2 ข้อ)'),
        (WS_LEAP_YEAR, 'ใบงานสุ่มโจทย์: ปีอธิกสุรทิน (พ.ศ. 2 ข้อ + ค.ศ. 2 ข้อ)'),
        (WS_LINEAR_SEARCH, 'ใบงานสุ่มโจทย์: การค้นหาแบบเรียงลำดับ (12 ข้อมูล · 8 ข้อ)'),
        (WS_BINARY_SEARCH, 'ใบงานสุ่มโจทย์: การค้นหาแบบทวิภาค (12 ข้อมูล · 2 ข้อ)'),
        (WS_CLANG_01, 'CLANG บทที่ 1: 100 ภาษาคอมพิวเตอร์ (3 ชุดสุ่ม)'),
        (WS_CLANG_02, 'CLANG บทที่ 2: 101 ขั้นตอนการพัฒนาโปรแกรม (3 ชุดสุ่ม)'),
        (WS_CLANG_03, 'CLANG บทที่ 3: 110 ประวัติภาษาซี (3 ชุดสุ่ม)'),
        (WS_CLANG_04, 'CLANG บทที่ 4: 111 ส่วนประกอบภาษาซี (3 ชุดสุ่ม)'),
        (WS_CLANG_05, 'CLANG บทที่ 5: 200 printf (3 ชุดสุ่ม)'),
        (WS_CLANG_06, 'CLANG บทที่ 6: 210 ตัวแปร (3 ชุดสุ่ม)'),
        (WS_CLANG_07, 'CLANG บทที่ 7: 300 ตัวแปรกับการคำนวณ (3 ชุดสุ่ม)'),
        (WS_CLANG_08, 'CLANG บทที่ 8: 301 ตัวแปรกับรูปแบบย่อ (3 ชุดสุ่ม)'),
        (WS_CLANG_09, 'CLANG บทที่ 9: 310 scanf (3 ชุดสุ่ม)'),
        (WS_CLANG_10, 'CLANG บทที่ 10: 410 if (3 ชุดสุ่ม)'),
        (WS_CLANG_11, 'CLANG บทที่ 11: 420 if else 1 (3 ชุดสุ่ม)'),
        (WS_CLANG_12, 'CLANG บทที่ 12: 421 if else 2 (3 ชุดสุ่ม)'),
        (WS_CLANG_13, 'CLANG บทที่ 13: 411 ตัวเชื่อมประโยค (3 ชุดสุ่ม)'),
        (WS_CLANG_14, 'CLANG บทที่ 14: 510 while statement (3 ชุดสุ่ม)'),
        (WS_CLANG_15, 'CLANG บทที่ 15: 520 do while statement (3 ชุดสุ่ม)'),
        (WS_CLANG_16, 'CLANG บทที่ 16: 521 break continue (3 ชุดสุ่ม)'),
        (WS_CLANG_17, 'CLANG บทที่ 17: 530 for statement (3 ชุดสุ่ม)'),
        (WS_CLANG_18, 'CLANG บทที่ 18: 531 nested statement (3 ชุดสุ่ม)'),
        (WS_SEM2_LEAP_YEAR, 'ภาค 2 อัปเกรด: ปีอธิกสุรทิน พ.ศ./ค.ศ. (3 ชุดสุ่มหลากรูปแบบ)'),
        (WS_SEM2_LINEAR_SEARCH, 'ภาค 2 อัปเกรด: การค้นหาแบบเรียงลำดับ Linear Search (3 ชุดสุ่มหลากรูปแบบ)'),
        (WS_SEM2_BINARY_SEARCH, 'ภาค 2 อัปเกรด: การค้นหาแบบทวิภาค Binary Search (3 ชุดสุ่มหลากรูปแบบ)'),
    ]

    title = models.CharField('ชื่อใบงาน/กิจกรรม', max_length=200)
    order_no = models.PositiveIntegerField('ลำดับหน่วยใบงาน', default=1, db_index=True)
    lesson = models.ForeignKey(
        LessonContent, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='activities', verbose_name='บทเรียนที่เชื่อมโยง'
    )
    require_prev_activity = models.BooleanField(
        'ต้องส่งกิจกรรมก่อนหน้าก่อนจึงทำได้', default=False
    )
    description = models.TextField('คำชี้แจงกิจกรรม', blank=True)
    content_html = models.TextField('เนื้อหาใบงานแบบตบแต่ง (Rich HTML)', blank=True)
    qa_questions_json = models.TextField('รายการคำถามรายข้อ (JSON)', blank=True, default='[]')
    worksheet_pdf = models.FileField('ไฟล์ PDF ประกอบใบงาน', upload_to='activities/pdfs/', null=True, blank=True)
    pdf_display_mode = models.CharField('รูปแบบการแสดง PDF', max_length=20, choices=PDF_DISPLAY_CHOICES, default=PDF_EMBED)
    activity_type = models.CharField('ประเภทกิจกรรม', max_length=20, choices=TYPE_CHOICES, default=TYPE_GENERAL)
    interactive_worksheet = models.CharField(
        'ประเภทใบงานแบบสุ่มโจทย์อัตโนมัติ',
        max_length=30,
        choices=INTERACTIVE_WORKSHEET_CHOICES,
        blank=True,
        default='',
    )
    academic_year = models.CharField('ปีการศึกษา', max_length=20, default='2569', db_index=True)
    semester = models.CharField('ภาคเรียน', max_length=5, default='2', db_index=True)
    allowed_file_extensions = models.CharField(
        'นามสกุลไฟล์ที่อนุญาต (คั่นด้วยจุลภาค, เว้นว่าง=ทุกไฟล์)',
        max_length=255, blank=True, default=''
    )
    storage_destination = models.CharField('แหล่งเก็บไฟล์ผลงาน', max_length=20, choices=STORAGE_CHOICES, default=STORAGE_LOCAL)
    gdrive_folder_url = models.CharField('ลิงก์ / Folder ID ของ Google Drive', max_length=500, blank=True, default='')
    gdrive_folder_id = models.CharField('Google Drive Folder ID', max_length=120, blank=True, default='')
    gdrive_verified = models.BooleanField('ตรวจสอบ Google Drive ผ่านและอนุมัติใช้งานแล้ว', default=False)
    gdrive_verified_at = models.DateTimeField('เวลาตรวจสอบ Google Drive ล่าสุด', null=True, blank=True)
    gdrive_verify_message = models.CharField('ผลการตรวจสอบ Google Drive', max_length=300, blank=True, default='')
    score_period = models.ForeignKey(
        'ScorePeriod', null=True, blank=True, on_delete=models.SET_NULL,
        related_name='activities', verbose_name='ช่วงคะแนน'
    )
    max_score = models.FloatField('คะแนนเต็ม', default=5.0)
    due_date = models.DateTimeField('กำหนดส่ง', null=True, blank=True)
    is_active = models.BooleanField('เปิดรับงาน', default=True)
    is_group_activity = models.BooleanField('เป็นกิจกรรมกลุ่ม', default=False)
    group_count = models.PositiveSmallIntegerField('แบ่งเป็นจำนวนกลุ่ม', default=0)
    max_group_size = models.PositiveSmallIntegerField('จำนวนสมาชิกสูงสุดต่อกลุ่ม', default=4)
    group_selection_open = models.BooleanField('เปิดให้นักเรียนเลือก/ย้ายกลุ่มได้', default=True)
    target_rooms_json = models.TextField('ห้องเรียนที่กำหนดให้ทำใบงาน (JSON, ว่าง=ทุกห้อง)', default='[]', blank=True)
    require_group_complete = models.BooleanField('พิจารณาแบบกลุ่ม (ต้องส่งครบทั้งกลุ่ม)', default=False)
    require_material_check = models.BooleanField('พิจารณาตรวจสอบ (ต้องถูกกดตรวจสอบสมุด/หนังสือ)', default=False)
    group_source_activity = models.ForeignKey(
        'self', null=True, blank=True, on_delete=models.SET_NULL,
        related_name='+', verbose_name='กิจกรรมกลุ่มที่ใช้อ้างอิงสมาชิก'
    )
    copied_from = models.ForeignKey(
        'self', null=True, blank=True, on_delete=models.SET_NULL,
        related_name='copied_children', verbose_name='คัดลอกจากกิจกรรม'
    )
    created_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name='created_activities')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['order_no', 'id']

    def __str__(self):
        return self.title

    @property
    def has_revealed_answers(self):
        return self.answer_key_items.filter(is_revealed=True).exists()

    def get_qa_questions_list(self):
        """คืนรายการคำถามรายข้อ [{"no": 1, "question": "...", "model_answer": "...", "max_points": ...}]"""
        if (self.interactive_worksheet or '').strip():
            return []
        raw_items = []
        try:
            parsed = json.loads(self.qa_questions_json or '[]')
            if isinstance(parsed, list):
                for item in parsed:
                    if not isinstance(item, dict):
                        continue
                    q_txt = str(item.get('question') or '').strip()
                    if not q_txt:
                        continue
                    raw_items.append({
                        'no': int(item.get('no') or (len(raw_items) + 1)),
                        'question': q_txt,
                        'model_answer': str(item.get('model_answer') or '').strip(),
                        'max_points': float(item.get('max_points') or 0),
                    })
        except Exception:
            raw_items = []

        if not raw_items and self.activity_type == self.TYPE_QA:
            extracted = []
            c_html = self.content_html or ''
            for ol_m in re.finditer(r'<ol[^>]*>(.*?)</ol>', c_html, re.IGNORECASE | re.DOTALL):
                for li_m in re.finditer(r'<li[^>]*>(.*?)</li>', ol_m.group(1), re.IGNORECASE | re.DOTALL):
                    txt = html.unescape(strip_tags(li_m.group(1))).strip()
                    txt = re.sub(r'\s+', ' ', txt)
                    if txt:
                        extracted.append(txt)
            if not extracted:
                for src_text in (self.description or '', html.unescape(strip_tags(c_html))):
                    for line in src_text.splitlines():
                        m = re.match(r'^\s*(\d+)[\.\)]\s+(.+)$', line.strip())
                        if m:
                            q_line = m.group(2).strip()
                            if q_line:
                                extracted.append(q_line)
                    if extracted:
                        break
            for idx, q_txt in enumerate(extracted, start=1):
                raw_items.append({'no': idx, 'question': q_txt, 'model_answer': '', 'max_points': 0.0})

        if not raw_items:
            return []

        ak_map = {}
        try:
            for ak in self.answer_key_items.all().order_by('order_no', 'id'):
                ak_txt = html.unescape(strip_tags(ak.content_html or '')).strip()
                if not ak_txt and ak.title:
                    ak_txt = ak.title.strip()
                ak_map[int(ak.order_no or 1)] = ak_txt
        except Exception:
            ak_map = {}

        n_items = len(raw_items)
        total_max = float(self.max_score or 5.0)
        default_pt = round(total_max / n_items, 2) if n_items else total_max
        out = []
        for idx, item in enumerate(raw_items, start=1):
            no = idx
            mp = float(item.get('max_points') or 0)
            if mp <= 0:
                mp = default_pt
            ma = (item.get('model_answer') or '').strip() or ak_map.get(no, '')
            out.append({
                'no': no,
                'question': item['question'],
                'model_answer': ma,
                'max_points': mp,
            })
        return out

    def get_allowed_extensions_list(self):
        raw = (self.allowed_file_extensions or '').strip()
        if not raw:
            return []
        exts = []
        for part in re.split(r'[,;\s]+', raw):
            p = part.strip().lower().lstrip('*')
            if not p:
                continue
            if not p.startswith('.'):
                p = '.' + p
            if p not in exts:
                exts.append(p)
        return exts

    def get_target_rooms_list(self):
        try:
            raw = json.loads(self.target_rooms_json or '[]')
        except Exception:
            raw = []
        if not isinstance(raw, list):
            return []
        codes = []
        for item in raw:
            s = str(item or '').strip()
            if not s or s.lower() == 'all':
                continue
            if s.isdigit():
                s = s.zfill(2)
            codes.append(s)
        return sorted(set(codes))

    def applies_to_room(self, room_code):
        targets = self.get_target_rooms_list()
        if not targets:
            return True
        rc = str(room_code or '').strip()
        if not rc:
            return True
        if rc.isdigit():
            rc = rc.zfill(2)
        return rc in targets

    def get_target_rooms_display(self):
        targets = self.get_target_rooms_list()
        if not targets:
            return 'ทุกชั้น/ทุกห้อง'
        target_set = set(targets)
        all_rooms = list(Classroom.objects.all().order_by('code'))
        if all_rooms and target_set >= {c.code for c in all_rooms}:
            return 'ทุกชั้น/ทุกห้อง'
        grade_map = {}
        name_map = {}
        for c in all_rooms:
            name_map[c.code] = c.name
            if c.grade_level:
                grade_map.setdefault(c.grade_level, set()).add(c.code)
        full_grades = [f'ม.{g}' for g, rset in sorted(grade_map.items()) if rset and target_set == rset]
        if full_grades:
            return f'ระดับชั้น {" / ".join(full_grades)} ทั้งหมด'
        names = [name_map.get(c, c) for c in targets]
        if len(names) <= 4:
            return ', '.join(names)
        return ', '.join(names[:4]) + f' (+{len(names) - 4} ห้อง)'


class ActivityAnswerKeyItem(models.Model):
    """เฉลยใบงานแต่ละข้อ (ตบแต่ง Rich HTML / แนบรูปภาพ / PDF และเปิด-ปิดเฉลยรายข้อในเมนูนำเสนอใบงาน)"""
    activity = models.ForeignKey(LearningActivity, on_delete=models.CASCADE, related_name='answer_key_items')
    order_no = models.PositiveSmallIntegerField('ข้อที่', default=1)
    title = models.CharField('หัวข้อ / ชื่อข้อเฉลย', max_length=200, default='ข้อที่ 1')
    content_html = models.TextField('เนื้อหาเฉลย (Rich HTML / รูปภาพ)', blank=True)
    pdf_file = models.FileField('ไฟล์ PDF เฉลย (ถ้ามี)', upload_to='activities/answer_pdfs/', null=True, blank=True)
    pdf_display_mode = models.CharField(
        'รูปแบบแสดง PDF เฉลย', max_length=20, choices=LearningActivity.PDF_DISPLAY_CHOICES, default=LearningActivity.PDF_EMBED
    )
    is_revealed = models.BooleanField('เปิดเฉลยให้นักเรียนเห็นแล้ว', default=False, db_index=True)
    revealed_at = models.DateTimeField('เวลาที่เปิดเฉลย', null=True, blank=True)

    class Meta:
        db_table = 'activity_answer_key_items'
        ordering = ['order_no', 'id']

    def __str__(self):
        return f'{self.activity.title} - ข้อ {self.order_no}: {self.title}'


class ActivityGradingTier(models.Model):
    """ตารางกำหนดคะแนนแต่ละครั้งที่ตรวจของกิจกรรม (ครั้งที่ 1, ครั้งที่ 2, ...)"""
    activity = models.ForeignKey(LearningActivity, on_delete=models.CASCADE, related_name='grading_tiers')
    round_no = models.PositiveSmallIntegerField('ครั้งที่ตรวจ', default=1)
    score = models.FloatField('คะแนนที่ได้รับ')
    label = models.CharField('คำอธิบายรอบตรวจ', max_length=150, blank=True)

    class Meta:
        db_table = 'activity_grading_tiers'
        unique_together = [('activity', 'round_no')]
        ordering = ['round_no', 'id']

    def __str__(self):
        return f'{self.activity.title} - ครั้งที่ {self.round_no}: {self.score:g} คะแนน'


class ActivityExtensionRequest(models.Model):
    """คำร้องขอส่งงานล่าช้าเฉพาะรายนักเรียน (อนุมัติแล้วเปิดให้ส่งภายใน 2 วันหรือตามกำหนด)"""
    STATUS_PENDING = 'pending'
    STATUS_APPROVED = 'approved'
    STATUS_REJECTED = 'rejected'
    STATUS_CHOICES = [
        (STATUS_PENDING, 'รอครูอนุมัติ'),
        (STATUS_APPROVED, 'อนุมัติให้ส่งเพิ่ม'),
        (STATUS_REJECTED, 'ไม่อนุมัติ'),
    ]

    activity = models.ForeignKey(LearningActivity, on_delete=models.CASCADE, related_name='extension_requests')
    student = models.ForeignKey(User, on_delete=models.CASCADE, related_name='activity_extension_requests')
    reason = models.TextField('เหตุผลที่ขอส่งงานล่าช้า', blank=True)
    status = models.CharField('สถานะคำร้อง', max_length=20, choices=STATUS_CHOICES, default=STATUS_PENDING, db_index=True)
    approved_until = models.DateTimeField('ส่งได้ถึงวันที่/เวลา', null=True, blank=True)
    teacher_note = models.CharField('หมายเหตุจากครู', max_length=255, blank=True)
    reviewed_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name='reviewed_extension_requests')
    reviewed_at = models.DateTimeField('เวลาที่พิจารณา', null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'activity_extension_requests'
        ordering = ['-created_at', '-id']

    def __str__(self):
        return f'{self.student.student_id} -> {self.activity.title} ({self.get_status_display()})'


class ActivityGroup(models.Model):
    """กลุ่มย่อยสำหรับใบงาน/กิจกรรมกลุ่ม (แยกตามห้องเรียน เรียงสมาชิกตามเลขที่)"""
    activity = models.ForeignKey(LearningActivity, on_delete=models.CASCADE, related_name='groups')
    room_code = models.CharField('รหัสห้อง (01-14)', max_length=20, db_index=True)
    group_no = models.PositiveSmallIntegerField('กลุ่มที่', default=1)
    name = models.CharField('ชื่อกลุ่ม', max_length=120, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'activity_groups'
        unique_together = [('activity', 'room_code', 'group_no')]
        ordering = ['room_code', 'group_no', 'id']

    def save(self, *args, **kwargs):
        if not (self.name or '').strip():
            self.name = f'กลุ่มที่ {self.group_no}'
        super().save(*args, **kwargs)

    def __str__(self):
        return f'{self.activity.title} ({self.room_code}) - {self.name}'


class ActivityGroupMember(models.Model):
    """สมาชิกนักเรียนในกลุ่มกิจกรรม (คนละไม่เกิน 1 กลุ่มต่อกิจกรรม)"""
    group = models.ForeignKey(ActivityGroup, on_delete=models.CASCADE, related_name='members')
    activity = models.ForeignKey(LearningActivity, on_delete=models.CASCADE, related_name='group_members')
    student = models.ForeignKey(User, on_delete=models.CASCADE, related_name='activity_group_memberships')
    joined_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'activity_group_members'
        unique_together = [('activity', 'student')]
        ordering = ['student__class_number', 'student__student_id', 'id']

    def __str__(self):
        return f'{self.group.name}: {self.student.class_number} {self.student.get_full_name()}'


class ActivitySubmission(models.Model):
    activity = models.ForeignKey(LearningActivity, on_delete=models.CASCADE, related_name='submissions')
    student = models.ForeignKey(User, on_delete=models.CASCADE, related_name='activity_submissions')
    group = models.ForeignKey(ActivityGroup, null=True, blank=True, on_delete=models.SET_NULL, related_name='submissions')
    work_title = models.CharField('หัวข้อผลงาน', max_length=200, blank=True)
    work_text = models.TextField('รายละเอียด / โค้ด / ลิงก์ผลงาน', blank=True)
    qa_answers_json = models.TextField('คำตอบรายข้อของนักเรียน (JSON)', blank=True, default='[]')
    work_file = models.FileField('ไฟล์ผลงานแนบ', upload_to='activities/', null=True, blank=True)
    academic_year = models.CharField('ปีการศึกษา', max_length=20, default='2569', db_index=True)
    work_file_name = models.CharField('ชื่อไฟล์เดิมที่อัปโหลด', max_length=255, blank=True, default='')
    work_file_size = models.BigIntegerField('ขนาดไฟล์ (bytes)', default=0)
    gdrive_file_id = models.CharField('Google Drive File ID', max_length=120, blank=True, default='')
    gdrive_file_url = models.CharField('ลิงก์ไฟล์บน Google Drive', max_length=500, blank=True, default='')
    prelim_score = models.FloatField('คะแนนประเมินเบื้องต้น (รอครูยืนยัน)', null=True, blank=True)
    prelim_detail_json = models.TextField('ผลตรวจรายข้อเบื้องต้น (JSON)', blank=True, default='[]')
    prelim_checked_at = models.DateTimeField('เวลาตรวจเบื้องต้นล่าสุด', null=True, blank=True)
    score_awarded = models.FloatField('คะแนนที่ได้', null=True, blank=True)
    graded_round_no = models.PositiveSmallIntegerField('ครั้งที่ตรวจ', null=True, blank=True)
    feedback = models.CharField('ความคิดเห็นครูผู้สอน', max_length=300, blank=True)
    is_presented = models.BooleanField('สุ่มนำเสนอแล้ว', default=False)
    ai_review_status = models.CharField('สถานะตรวจด้วย AI', max_length=20, blank=True, default='')
    ai_review_feedback = models.TextField('คำแนะนำจาก AI', blank=True, default='')
    similarity_warning = models.CharField('คำเตือนคำตอบคล้ายเพื่อน', max_length=255, blank=True, default='')
    similarity_score = models.FloatField('ความคล้ายคลึงสูงสุด', default=0.0)
    submitted_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = [('activity', 'student')]
        ordering = ['-submitted_at']

    @property
    def is_image_file(self):
        raw = (self.work_file_name or (self.work_file.name if self.work_file else '') or '').lower()
        ext = '.' + raw.rsplit('.', 1)[-1] if '.' in raw else ''
        return ext in ('.png', '.jpg', '.jpeg', '.gif', '.webp', '.bmp', '.svg')

    @property
    def effective_file_url(self):
        if self.work_file:
            try:
                return self.work_file.url
            except Exception:
                pass
        return self.gdrive_file_url or ''

    @property
    def effective_file_label(self):
        if self.work_file_name:
            return self.work_file_name
        if self.work_file:
            return (self.work_file.name or '').rsplit('/', 1)[-1]
        if self.gdrive_file_url:
            return 'ไฟล์บน Google Drive'
        return ''

    @property
    def file_size_display(self):
        sz = int(self.work_file_size or 0)
        if not sz and self.work_file:
            try:
                sz = int(self.work_file.size or 0)
            except Exception:
                sz = 0
        if sz <= 0:
            return ''
        if sz < 1024:
            return f'{sz} B'
        if sz < 1024 * 1024:
            return f'{sz / 1024:.1f} KB'
        return f'{sz / (1024 * 1024):.2f} MB'

    def get_qa_answers_map(self):
        out = {}
        try:
            parsed = json.loads(self.qa_answers_json or '[]')
            if isinstance(parsed, list):
                for item in parsed:
                    if isinstance(item, dict) and item.get('no'):
                        out[int(item['no'])] = str(item.get('answer') or '')
        except Exception:
            pass
        return out

    def get_prelim_details_list(self):
        try:
            parsed = json.loads(self.prelim_detail_json or '[]')
            if isinstance(parsed, list):
                return [x for x in parsed if isinstance(x, dict)]
        except Exception:
            pass
        return []


class ActivityInteractiveState(models.Model):
    """เก็บชุดโจทย์สุ่มและสถิติการทำใบงานอัตโนมัติรายนักเรียน (ผิดสุ่มใหม่จนกว่าจะถูกครบ)"""
    activity = models.ForeignKey(LearningActivity, on_delete=models.CASCADE, related_name='interactive_states')
    student = models.ForeignKey(User, on_delete=models.CASCADE, related_name='interactive_activity_states')
    challenge_json = models.TextField('ชุดโจทย์สุ่มปัจจุบัน (JSON)', default='{}')
    attempt_count = models.PositiveIntegerField('จำนวนครั้งที่กดส่ง', default=0)
    wrong_count = models.PositiveIntegerField('จำนวนครั้งที่ตอบผิดแล้วสุ่มใหม่', default=0)
    is_passed = models.BooleanField('ผ่านครบทุกข้อแล้ว', default=False)
    passed_at = models.DateTimeField('เวลาที่ผ่าน', null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = [('activity', 'student')]
        verbose_name = 'สถานะใบงานแบบสุ่มโจทย์'
        verbose_name_plural = 'สถานะใบงานแบบสุ่มโจทย์'

    def __str__(self):
        return f'{self.activity.title} - {self.student}'


class ActivityPresentationDraw(models.Model):
    """รายการสุ่มนักเรียนนำเสนอผลงาน (แยกตามรอบการสุ่ม แสดงใน List ตรวจสอบก่อนให้คะแนน และนำออกได้)"""
    activity = models.ForeignKey(LearningActivity, on_delete=models.CASCADE, related_name='presentation_draws')
    submission = models.ForeignKey(ActivitySubmission, null=True, blank=True, on_delete=models.SET_NULL, related_name='presentation_draws')
    student = models.ForeignKey(User, on_delete=models.CASCADE, related_name='presentation_draws')
    classroom = models.ForeignKey(Classroom, null=True, blank=True, on_delete=models.SET_NULL)
    draw_date = models.DateField('วันที่สุ่ม', default=timezone.localdate, db_index=True)
    round_no = models.PositiveIntegerField('รอบการสุ่ม', default=1, db_index=True)
    order_index = models.PositiveSmallIntegerField('ลำดับที่สุ่ม', default=1)
    is_removed = models.BooleanField('นำรายชื่อออกแล้ว', default=False, db_index=True)
    removed_reason = models.CharField('เหตุผลที่นำออก', max_length=255, blank=True)
    is_graded = models.BooleanField('ให้คะแนนแล้ว', default=False)
    score_awarded = models.FloatField('คะแนนที่ให้', null=True, blank=True)
    feedback = models.CharField('ข้อเสนอแนะ', max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'activity_presentation_draws'
        ordering = ['order_index', 'id']


class ActivityBulkGradeBatch(models.Model):
    """ประวัติการให้คะแนนทั้งหมดรายกิจกรรม/ห้อง (ครั้งแรกเต็ม ครั้งถัดไปลดทีละ 1 จนต่ำสุด 1 คะแนน)"""
    activity = models.ForeignKey(LearningActivity, on_delete=models.CASCADE, related_name='bulk_grade_batches')
    room_code = models.CharField('รหัสห้อง (01-14 หรือ all)', max_length=20, default='all', db_index=True)
    batch_no = models.PositiveSmallIntegerField('ครั้งที่ให้คะแนน', default=1)
    score_given = models.FloatField('คะแนนที่ให้ในครั้งนี้')
    graded_count = models.PositiveIntegerField('จำนวนนักเรียนที่ได้รับคะแนนครั้งนี้', default=0)
    score_period = models.ForeignKey('ScorePeriod', null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    awarded_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'activity_bulk_grade_batches'
        ordering = ['-created_at', '-id']


# =============================================================================
# เช็คชื่อด้วยโค้ด + ตรวจ IP + ผูกแผนผังที่นั่งห้องเรียน
# =============================================================================
class AttendanceSession(models.Model):
    classroom = models.ForeignKey(Classroom, on_delete=models.CASCADE, related_name='attendance_sessions')
    title = models.CharField('หัวข้อคาบเรียน', max_length=150, default='คาบเรียนวิทยาการคำนวณ')
    check_in_code = models.CharField('รหัสเช็คชื่อ 6 หลัก', max_length=12, db_index=True)
    allowed_ip_prefix = models.CharField('ล็อก IP ห้องเรียน (เว้นว่าง=ไม่จำกัด)', max_length=100, blank=True)
    attendance_points = models.FloatField('คะแนนเข้าเรียน', default=1.0)
    is_open = models.BooleanField('เปิดให้เช็คชื่ออยู่', default=True)
    self_seat_mode = models.BooleanField('นักเรียนระบุที่นั่งเอง', default=False)
    opened_at = models.DateTimeField('เวลาที่เปิดเช็คชื่อล่าสุด', null=True, blank=True)
    auto_close_minutes = models.PositiveSmallIntegerField('ปิดอัตโนมัติ (นาที)', default=25)
    is_summarized = models.BooleanField('สรุปการเช็คชื่อแล้ว', default=False, db_index=True)
    summarized_at = models.DateTimeField('เวลาที่สรุปการเช็คชื่อ', null=True, blank=True)
    registered_count_snapshot = models.PositiveSmallIntegerField('จำนวนคนลงทะเบียนตอนสรุป', default=0)
    absent_count_snapshot = models.PositiveSmallIntegerField('จำนวนคนขาดตอนสรุป', default=0)
    total_students_snapshot = models.PositiveSmallIntegerField('จำนวนคนทั้งหมดตอนสรุป', default=0)
    academic_year = models.CharField('ปีการศึกษา', max_length=20, default='2569', db_index=True)
    semester = models.CharField('ภาคเรียน', max_length=5, default='2', db_index=True)
    created_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)

    @property
    def expires_at(self):
        base_dt = self.opened_at or self.created_at or timezone.now()
        mins = int(self.auto_close_minutes or 25)
        return base_dt + timedelta(minutes=mins)

    @property
    def remaining_seconds(self):
        if not self.is_open:
            return 0
        return max(0, int((self.expires_at - timezone.now()).total_seconds()))

    @property
    def elapsed_seconds(self):
        if not self.is_open:
            return 0
        base_dt = self.opened_at or self.created_at or timezone.now()
        return max(0, int((timezone.now() - base_dt).total_seconds()))

    @property
    def is_expired(self):
        if not self.is_open or int(self.auto_close_minutes or 0) <= 0:
            return False
        return bool(timezone.now() >= self.expires_at)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.classroom.name} - {self.title} (Code: {self.check_in_code})'


class AttendanceRecord(models.Model):
    STATUS_PRESENT = 'present'
    STATUS_LATE = 'late'
    STATUS_ABSENT = 'absent'
    STATUS_CHOICES = [
        (STATUS_PRESENT, 'มาเรียน'),
        (STATUS_LATE, 'มาสาย'),
        (STATUS_ABSENT, 'ขาดเรียน'),
    ]
    session = models.ForeignKey(AttendanceSession, on_delete=models.CASCADE, related_name='records')
    student = models.ForeignKey(User, on_delete=models.CASCADE, related_name='attendance_records')
    seat_row = models.PositiveSmallIntegerField('แถวที่นั่ง', default=1)
    seat_col = models.PositiveSmallIntegerField('คอลัมน์ที่นั่ง', default=1)
    ip_address = models.CharField('IP ที่เช็คชื่อ', max_length=64, blank=True)
    status = models.CharField('สถานะ', max_length=15, choices=STATUS_CHOICES, default=STATUS_PRESENT)
    self_seat_label = models.CharField('เลขเครื่องที่นักเรียนระบุ', max_length=30, blank=True)
    first_seat_label = models.CharField('เลขเครื่องที่ระบุครั้งแรก', max_length=30, blank=True)
    first_checked_at = models.DateTimeField('เวลาลงทะเบียนครั้งแรก', null=True, blank=True)
    seat_conflict = models.BooleanField('ระบุที่นั่งซ้ำกัน', default=False)
    checked_at = models.DateTimeField(default=timezone.now)

    class Meta:
        unique_together = [('session', 'student')]
        ordering = ['seat_row', 'seat_col']

    @property
    def seat_code(self):
        row_letter = chr(64 + max(1, min(26, int(self.seat_row or 1))))
        return f'{row_letter}{self.seat_col}'


class StudentMaterialCheck(models.Model):
    """บันทึกการเช็คหนังสือ/สมุดของนักเรียนตามแผนผังที่นั่งพร้อมเชื่อมระบบคะแนนอัตโนมัติ"""
    classroom = models.ForeignKey(Classroom, on_delete=models.CASCADE, related_name='material_checks')
    student = models.ForeignKey(User, on_delete=models.CASCADE, related_name='material_checks')
    academic_year = models.CharField('ปีการศึกษา', max_length=20, default='2569', db_index=True)
    semester = models.CharField('ภาคเรียน', max_length=5, default='2', db_index=True)
    check_date = models.DateField('วันที่เช็ค', default=timezone.localdate, db_index=True)
    session = models.ForeignKey(AttendanceSession, null=True, blank=True, on_delete=models.SET_NULL, related_name='material_checks')
    is_summarized = models.BooleanField('สรุปการเช็คแล้ว', default=False, db_index=True)
    seat_row = models.PositiveSmallIntegerField('แถวที่นั่ง', default=0)
    seat_col = models.PositiveSmallIntegerField('คอลัมน์ที่นั่ง', default=0)
    has_book = models.BooleanField('นำหนังสือมา', default=False)
    has_notebook = models.BooleanField('นำสมุดมา', default=False)
    book_score_log = models.ForeignKey('ScoreLog', null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    notebook_score_log = models.ForeignKey('ScoreLog', null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    note = models.CharField('หมายเหตุ', max_length=200, blank=True)
    checked_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'student_material_checks'
        ordering = ['-check_date', 'student__class_number']

    def __str__(self):
        return f'{self.classroom.name} {self.student.get_full_name()} ({self.check_date})'


# =============================================================================
# ระบบคะแนน ช่วงคะแนน และกฎคะแนน
# =============================================================================
class ScorePeriod(models.Model):
    """ช่วงคะแนนของรายวิชา (ทุกช่วงมีกิจกรรม + คะแนนบวก/ลบ + เลือกรวมตรงหรือเฉลี่ยสัดส่วนได้ และล็อกเมื่อกดสรุปคะแนน)"""
    CALC_DIRECT = 'direct'
    CALC_PROPORTIONAL = 'proportional'
    CALC_MODE_CHOICES = [
        (CALC_DIRECT, 'ไม่เฉลี่ย (รวมตรงไม่หาร · ได้ตามจริงไม่เกินเต็มช่วง)'),
        (CALC_PROPORTIONAL, 'เฉลี่ยสัดส่วน (รวมแบบเฉลี่ยสัดส่วนเข้าเต็มช่วง)'),
    ]

    name = models.CharField('ชื่อช่วงคะแนน', max_length=150)
    academic_year = models.CharField('ปีการศึกษา', max_length=20, default='2569', db_index=True)
    semester = models.CharField('ภาคเรียน', max_length=5, default='2', db_index=True)
    order_no = models.PositiveSmallIntegerField('ลำดับช่วงที่', default=1, db_index=True)
    max_score = models.FloatField('คะแนนเต็มของช่วงนี้', default=20.0)
    score_calc_mode = models.CharField(
        'วิธีรวมคะแนนกิจกรรมในช่วงนี้',
        max_length=20,
        choices=CALC_MODE_CHOICES,
        default=CALC_DIRECT,
    )
    is_finalized = models.BooleanField('สรุปคะแนนแล้ว (ล็อกห้ามบวก/ลบ)', default=False, db_index=True)
    finalized_at = models.DateTimeField('เวลาที่สรุปคะแนน', null=True, blank=True)
    finalized_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    note = models.CharField('หมายเหตุ', max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'score_periods'
        ordering = ['order_no', 'id']
        verbose_name = 'ช่วงคะแนน'
        verbose_name_plural = 'ช่วงคะแนน'

    def __str__(self):
        status = 'สรุปแล้ว' if self.is_finalized else 'เปิดใช้งาน'
        return f'ช่วงที่ {self.order_no}: {self.name} ({status})'


class ScoreRule(models.Model):
    TYPE_PLUS = 'plus'
    TYPE_MINUS = 'minus'
    TYPE_CHOICES = [
        (TYPE_PLUS, 'บวก (+)'),
        (TYPE_MINUS, 'ลบ (-)'),
    ]
    code = models.CharField('รหัสกฎอ้างอิงระบบ', max_length=50, db_index=True)
    semester = models.CharField('ภาคเรียน', max_length=5, default='2', db_index=True)
    name = models.CharField('ชื่อกฎคะแนน', max_length=200)
    rule_type = models.CharField('ประเภท', max_length=10, choices=TYPE_CHOICES, default=TYPE_PLUS)
    points = models.FloatField('ค่าคะแนน (เช่น 1, 2, 5)', default=1.0)
    note = models.CharField('หมายเหตุ', max_length=255, blank=True)
    is_auto = models.BooleanField('ระบบให้อัตโนมัติ', default=False)
    is_active = models.BooleanField('เปิดใช้งาน', default=True)

    class Meta:
        ordering = ['id']
        verbose_name = 'กฎคะแนน'
        verbose_name_plural = 'กฎคะแนน'
        constraints = [
            models.UniqueConstraint(fields=['code', 'semester'], name='uniq_scorerule_code_semester'),
        ]

    def __str__(self):
        sign = '+' if self.rule_type == self.TYPE_PLUS else '-'
        return f'[{sign}{abs(self.points):g}] {self.name}'

    @property
    def signed_points(self):
        val = abs(float(self.points))
        return val if self.rule_type == self.TYPE_PLUS else -val


class ScoreLog(models.Model):
    student = models.ForeignKey(User, on_delete=models.CASCADE, related_name='score_logs')
    rule = models.ForeignKey(ScoreRule, null=True, blank=True, on_delete=models.SET_NULL, related_name='logs')
    score_period = models.ForeignKey(
        'ScorePeriod', null=True, blank=True, on_delete=models.SET_NULL,
        related_name='score_logs', verbose_name='ช่วงคะแนน'
    )
    activity = models.ForeignKey(
        'LearningActivity', null=True, blank=True, on_delete=models.CASCADE,
        related_name='score_logs', verbose_name='ใบงาน/กิจกรรม'
    )
    activity_submission = models.ForeignKey(
        'ActivitySubmission', null=True, blank=True, on_delete=models.CASCADE,
        related_name='score_logs', verbose_name='การส่งใบงาน'
    )
    attendance_session = models.ForeignKey(
        'AttendanceSession', null=True, blank=True, on_delete=models.SET_NULL,
        related_name='score_logs', verbose_name='รอบเช็คชื่อ'
    )
    academic_year = models.CharField('ปีการศึกษา', max_length=20, default='2569', db_index=True)
    semester = models.CharField('ภาคเรียน', max_length=5, blank=True, default='', db_index=True)
    points = models.FloatField('คะแนนที่ได้รับ (+ หรือ -)')
    reason = models.CharField('รายละเอียด/ที่มาของคะแนน', max_length=255)
    source_module = models.CharField(
        'ที่มาของคะแนน', max_length=30,
        choices=[
            ('manual', 'ครูให้คะแนน'),
            ('material', 'เช็คหนังสือ/สมุด'),
            ('sorting', 'กิจกรรมเรียงลำดับ (Sorting)'),
            ('bingo', 'เกม Bingo'),
            ('lotto', 'ระบบสุ่ม Lotto'),
            ('quiz', 'แบบทดสอบ AI'),
            ('activity', 'กิจกรรมการเรียนรู้'),
            ('attendance', 'เช็คชื่อเข้าเรียน'),
        ],
        default='manual', db_index=True
    )
    awarded_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name='awarded_score_logs')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def save(self, *args, **kwargs):
        if self.score_period_id:
            p_obj = ScorePeriod.objects.filter(pk=self.score_period_id).values('is_finalized', 'academic_year', 'semester').first()
            if p_obj and p_obj['is_finalized']:
                raise ValueError('ช่วงคะแนนนี้ถูกสรุปคะแนนและล็อกไว้แล้ว ไม่สามารถบวกหรือลบคะแนนในส่วนนี้ได้ กรุณาไปดำเนินการในช่วงคะแนนถัดไป')
            if p_obj:
                if p_obj['semester']:
                    self.semester = p_obj['semester']
                if p_obj['academic_year']:
                    self.academic_year = p_obj['academic_year']
        elif self.pk is None:
            st_cfg = SystemSetting.get()
            target_sem = (self.semester or '').strip()
            if not target_sem and self.activity_id:
                target_sem = (LearningActivity.objects.filter(pk=self.activity_id).values_list('semester', flat=True).first() or '').strip()
            if not target_sem and self.attendance_session_id:
                target_sem = (AttendanceSession.objects.filter(pk=self.attendance_session_id).values_list('semester', flat=True).first() or '').strip()
            if not target_sem and self.rule_id:
                target_sem = (ScoreRule.objects.filter(pk=self.rule_id).values_list('semester', flat=True).first() or '').strip()
            target_sem = target_sem or (st_cfg.current_semester or '2').strip() or '2'

            target_yr = (self.academic_year or '').strip()
            if not target_yr and self.activity_id:
                target_yr = (LearningActivity.objects.filter(pk=self.activity_id).values_list('academic_year', flat=True).first() or '').strip()
            if not target_yr and self.attendance_session_id:
                target_yr = (AttendanceSession.objects.filter(pk=self.attendance_session_id).values_list('academic_year', flat=True).first() or '').strip()
            target_yr = target_yr or (st_cfg.current_academic_year or '2569').strip() or '2569'

            self.academic_year = target_yr
            self.semester = target_sem
            open_period = (
                ScorePeriod.objects.filter(academic_year=target_yr, semester=target_sem, is_finalized=False)
                .order_by('order_no', 'id')
                .first()
            )
            if not open_period:
                max_ord = ScorePeriod.objects.filter(academic_year=target_yr, semester=target_sem).aggregate(m=Max('order_no'))['m'] or 0
                open_period = ScorePeriod.objects.create(
                    name=f'ช่วงคะแนนที่ {max_ord + 1}',
                    academic_year=target_yr,
                    semester=target_sem,
                    order_no=max_ord + 1,
                    max_score=20.0,
                )
            self.score_period = open_period
        super().save(*args, **kwargs)
        self.student.recalculate_total_score()

    def delete(self, *args, **kwargs):
        if self.score_period_id and ScorePeriod.objects.filter(pk=self.score_period_id, is_finalized=True).exists():
            raise ValueError('ไม่สามารถลบหรือแก้ไขคะแนนในช่วงคะแนนที่สรุปและล็อกไว้แล้ว')
        st = self.student
        super().delete(*args, **kwargs)
        st.recalculate_total_score()


# =============================================================================
# ระบบกิจกรรมเรียงลำดับ (dsbasicsorting)
# ตาราง sorting_activities และ sorting_scores ตามสเปกข้อ 5
# =============================================================================
class SortingActivity(models.Model):
    MODE_ASC = 'asc'
    MODE_DESC = 'desc'
    MODE_BUBBLE_ASC = 'bubble_asc'
    MODE_BUBBLE_DESC = 'bubble_desc'
    MODE_SELECTION_ASC = 'selection_asc'
    MODE_SELECTION_DESC = 'selection_desc'
    MODE_INSERTION_ASC = 'insertion_asc'
    MODE_INSERTION_DESC = 'insertion_desc'
    MODE_CHOICES = [
        (MODE_ASC, 'ลาก/คลิกเรียงลำดับ น้อยไปมาก (Ascending)'),
        (MODE_DESC, 'ลาก/คลิกเรียงลำดับ มากไปน้อย (Descending)'),
        (MODE_BUBBLE_ASC, 'Bubble Sort การเรียงแบบฟองสบู่ (น้อยไปมาก)'),
        (MODE_BUBBLE_DESC, 'Bubble Sort การเรียงแบบฟองสบู่ (มากไปน้อย)'),
        (MODE_SELECTION_ASC, 'Selection Sort การเรียงแบบเลือก (น้อยไปมาก)'),
        (MODE_SELECTION_DESC, 'Selection Sort การเรียงแบบเลือก (มากไปน้อย)'),
        (MODE_INSERTION_ASC, 'Insertion Sort การเรียงแบบแทรก (น้อยไปมาก)'),
        (MODE_INSERTION_DESC, 'Insertion Sort การเรียงแบบแทรก (มากไปน้อย)'),
    ]

    title = models.CharField('ชื่อรอบ/กิจกรรมเรียงลำดับ', max_length=200)
    academic_year = models.CharField('ปีการศึกษา', max_length=20, default='2569', db_index=True)
    semester = models.CharField('ภาคเรียน', max_length=5, default='2', db_index=True)
    dataset = models.CharField(
        'ชุดข้อมูล (คั่นด้วยจุลภาค เช่น 12, 5, 9, 1, 15 หรือเว้นว่างเพื่อสุ่มอัตโนมัติ)',
        max_length=500, blank=True, default=''
    )
    unit_count = models.PositiveSmallIntegerField('จำนวนตัวเลขที่เรียง (5-10 ตัว)', default=7)
    mode = models.CharField('รูปแบบการเรียง', max_length=30, choices=MODE_CHOICES, default=MODE_BUBBLE_ASC)
    time_limit = models.PositiveIntegerField('จำกัดเวลาต่อรอบ (วินาที)', default=180)
    is_active = models.BooleanField('เปิดให้นักเรียนทำกิจกรรม', default=True, db_index=True)
    is_exam_mode = models.BooleanField('เปิดโหมดสอบ (Exam Mode)', default=False, db_index=True)
    top_x_reward = models.PositiveSmallIntegerField('จำนวนผู้ได้คะแนนสูงสุดที่จะได้รับคะแนนบวก (X คน)', default=5)
    exam_closed_rewarded = models.BooleanField('แจกคะแนนโหมดสอบรอบนี้แล้ว', default=False)
    session_no = models.PositiveIntegerField('หมายเลขเซสชันสด', default=1)
    broadcast_seq = models.PositiveIntegerField('ลำดับคำสั่ง PLAY จากผู้ดูแล', default=0)
    broadcast_sort = models.CharField('อัลกอริทึมที่ครูสั่ง (bubble/selection/insertion)', max_length=20, default='bubble')
    broadcast_order = models.CharField('ทิศทางที่ครูสั่ง (asc/desc)', max_length=10, default='asc')
    broadcast_unit = models.PositiveSmallIntegerField('จำนวนตัวเลขที่ครูสั่ง (4=สุ่ม5-9, 5-10)', default=7)
    broadcast_room_code = models.CharField('เฉพาะห้องที่ครูสั่ง PLAY (เว้นว่าง=ทุกห้อง)', max_length=200, blank=True, default='')
    classroom = models.ForeignKey(Classroom, null=True, blank=True, on_delete=models.SET_NULL, verbose_name='เฉพาะห้องเรียน (เว้นว่าง=ทุกห้อง)')
    created_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name='created_sorting_activities')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'sorting_activities'
        ordering = ['-created_at']
        verbose_name = 'กิจกรรมเรียงลำดับ'
        verbose_name_plural = 'กิจกรรมเรียงลำดับ'

    def __str__(self):
        return f'{self.title} ({self.get_mode_display()})'

    def get_numbers_list(self):
        if self.dataset and self.dataset.strip():
            nums = []
            for part in re.split(r'[,\s]+', self.dataset.strip()):
                if part:
                    try:
                        nums.append(int(part))
                    except ValueError:
                        pass
            if len(nums) >= 3:
                return nums[:10]
        import random
        cnt = max(4, min(10, int(self.unit_count or 7)))
        return random.sample(range(1, 16), cnt)


class SortingScore(models.Model):
    """ตาราง sorting_scores ตามสเปกข้อ 5 + ข้อมูลความคืบหน้าสด Real-time"""
    activity = models.ForeignKey(SortingActivity, on_delete=models.CASCADE, related_name='scores')
    student = models.ForeignKey(User, on_delete=models.CASCADE, related_name='sorting_scores')
    session_no = models.PositiveIntegerField('เซสชันที่', default=1, db_index=True)
    play_round_no = models.PositiveSmallIntegerField('ครั้งที่เล่น (re)', default=1)
    score = models.FloatField('คะแนนที่ได้', default=0.0, db_index=True)
    cumulative_score = models.FloatField('คะแนนสะสมรวม', default=0.0)
    time_used = models.FloatField('เวลาที่ใช้ (วินาที)', default=0.0)
    attempts = models.PositiveIntegerField('จำนวนครั้งที่ลอง/ผิด', default=0)
    right_rounds = models.PositiveSmallIntegerField('จำนวนรอบที่ถูก', default=0)
    current_round = models.PositiveSmallIntegerField('รอบปัจจุบัน (Real-time)', default=1)
    total_rounds = models.PositiveSmallIntegerField('จำนวนรอบทั้งหมด', default=7)
    status = models.CharField(
        'สถานะ', max_length=20,
        choices=[('online', 'ออนไลน์ (พร้อมเล่น)'), ('playing', 'กำลังทำ'), ('completed', 'เสร็จแล้ว')],
        default='completed'
    )
    algorithm_detail = models.CharField('รายละเอียดอัลกอริทึม (เช่น BUB 7 L)', max_length=100, blank=True)
    is_exam_mode = models.BooleanField('ทำในโหมดสอบ', default=False, db_index=True)
    is_top_rewarded = models.BooleanField('ได้รับคะแนนบวก Top X แล้ว', default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'sorting_scores'
        ordering = ['-score', 'time_used', 'attempts']
        verbose_name = 'คะแนนกิจกรรมเรียงลำดับ'
        verbose_name_plural = 'คะแนนกิจกรรมเรียงลำดับ'

    def save(self, *args, **kwargs):
        if self.status == 'completed' and self.cumulative_score == 0.0 and self.score != 0.0 and self.play_round_no == 1:
            self.cumulative_score = self.score
        super().save(*args, **kwargs)


class SortingExamRecord(models.Model):
    """สถิติรอบการสอบเรียงลำดับ (เปิดสอบเมื่อกด PLAY, จบการสอบเก็บสถิติ, ปิด/เปิดสอบซ้ำ, หรือลบได้)"""
    STATUS_ACTIVE = 'active'
    STATUS_PAUSED = 'paused'
    STATUS_FINISHED = 'finished'
    STATUS_CHOICES = [
        (STATUS_ACTIVE, 'กำลังสอบ'),
        (STATUS_PAUSED, 'ปิดรับชั่วคราว'),
        (STATUS_FINISHED, 'จบการสอบแล้ว'),
    ]

    activity = models.ForeignKey(SortingActivity, on_delete=models.CASCADE, related_name='exam_records')
    session_no = models.PositiveIntegerField('รอบสอบที่', default=1, db_index=True)
    title = models.CharField('ชื่อรอบการสอบ', max_length=200)
    room_filter = models.CharField('ห้องที่สอบ', max_length=200, blank=True, default='')
    room_label = models.CharField('ชื่อห้องที่สอบ', max_length=200, blank=True, default='')
    sort_type = models.CharField('รูปแบบการเรียง', max_length=30, default='bubble')
    sort_order = models.CharField('ทิศทาง', max_length=10, default='asc')
    unit_count = models.PositiveSmallIntegerField('จำนวนตัวเลข', default=7)
    status = models.CharField('สถานะรอบสอบ', max_length=20, choices=STATUS_CHOICES, default=STATUS_ACTIVE, db_index=True)
    participant_count = models.PositiveIntegerField('จำนวนผู้เข้าสอบ', default=0)
    avg_score = models.FloatField('คะแนนเฉลี่ย', default=0.0)
    max_score = models.FloatField('คะแนนสูงสุด', default=0.0)
    stats_json = models.TextField('รายละเอียดสถิติและอันดับ (JSON)', default='[]', blank=True)
    started_at = models.DateTimeField(auto_now_add=True)
    ended_at = models.DateTimeField('เวลาจบการสอบ', null=True, blank=True)
    created_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')

    class Meta:
        db_table = 'sorting_exam_records'
        ordering = ['-started_at', '-id']

    def get_stats_list(self):
        try:
            data = json.loads(self.stats_json or '[]')
            return data if isinstance(data, list) else []
        except Exception:
            return []

    def __str__(self):
        return f'{self.title} (รอบ #{self.session_no} - {self.room_label or "ทุกห้อง"})'


# =============================================================================
# ระบบเกม Bingo
# ตาราง bingo_rooms, bingo_cards, bingo_drawn_numbers, bingo_winners ตามสเปกข้อ 5
# =============================================================================
class BingoRoom(models.Model):
    STATUS_WAITING = 'waiting'
    STATUS_OPEN = 'open'
    STATUS_PLAYING = 'playing'
    STATUS_FINISHED = 'finished'
    STATUS_CLOSED = 'closed'
    STATUS_CHOICES = [
        (STATUS_OPEN, 'เปิดให้นักเรียนจัดตาราง & เล่นเกม'),
        (STATUS_PLAYING, 'กำลังออกเลข Bingo'),
        (STATUS_FINISHED, 'มีผู้ชนะแล้ว / จบรอบ'),
        (STATUS_CLOSED, 'ปิดห้อง'),
    ]

    title = models.CharField('ชื่อห้อง/รอบ Bingo', max_length=200)
    academic_year = models.CharField('ปีการศึกษา', max_length=20, default='2569', db_index=True)
    semester = models.CharField('ภาคเรียน', max_length=5, default='2', db_index=True)
    classroom = models.ForeignKey(Classroom, null=True, blank=True, on_delete=models.SET_NULL, related_name='bingo_rooms', verbose_name='เฉพาะห้องเรียน (เว้นว่าง=เล่นพร้อมกันทั้งระดับสายชั้น)')
    is_grade_wide = models.BooleanField('เล่นพร้อมกันทั้งระดับสายชั้น (ทุกห้อง)', default=True)
    continuous_play = models.BooleanField('หาผู้ชนะแต่ละห้องไปเรื่อยๆ ไม่หยุดเล่นจนกว่าจะกดเริ่มใหม่', default=True)
    group_filter = models.CharField('กลุ่มเรียน (เว้นว่าง=ทุกกลุ่ม)', max_length=50, blank=True)
    size = models.PositiveSmallIntegerField('ขนาดตาราง N×N (กำหนดเองได้ เช่น 3 ถึง 10)', default=5)
    number_range = models.CharField('ช่วงตัวเลข (เช่น 1-36 หรือ 1-50)', max_length=30, default='1-36')
    win_patterns = models.CharField(
        'รูปแบบการชนะ (horizontal,vertical,diagonal,all,four_corners)',
        max_length=120, default='all'
    )
    special_corner_center_rule = models.CharField(
        'เงื่อนไขพิเศษตำแหน่งมุมและตรงกลาง', max_length=30,
        choices=[
            ('system_auto', 'ระบบสุ่ม/ล็อกเลขตำแหน่งมุมและตรงกลางให้อัตโนมัติ'),
            ('even_corners_odd_center', 'มุมต้องเป็นเลขคู่ ตรงกลางต้องเป็นเลขคี่'),
            ('student_fill_protected', 'นักเรียนเลือกใส่เองได้ แต่ห้ามโหวตเลือกออกเลขในโหมดนักเรียนเลือก'),
        ],
        default='system_auto'
    )
    draw_condition = models.CharField(
        'เงื่อนไขการสุ่มมีเงื่อนไข', max_length=40,
        choices=[
            ('normal', 'สุ่มปกติทุกตัวเลขในช่วง'),
            ('no_even', 'ไม่ออกเลขคู่ (ออกเฉพาะเลขคี่)'),
            ('no_odd', 'ไม่ออกเลขคี่ (ออกเฉพาะเลขคู่)'),
            ('only_low_half', 'ออกเฉพาะครึ่งแรกของช่วงตัวเลข'),
            ('only_high_half', 'ออกเฉพาะครึ่งหลังของช่วงตัวเลข'),
        ],
        default='normal'
    )
    allow_student_pick = models.BooleanField('เปิดโหมดให้นักเรียนกดเลือกตัวเลขได้ (พร้อม Guard ตรวจสอบ)', default=True)
    active_picker_student = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='active_bingo_picker_rooms', verbose_name='นักเรียนที่ได้รับสิทธิ์ออกเลข'
    )
    active_picker_room_code = models.CharField('ห้องของนักเรียนที่ได้รับสิทธิ์ออกเลข', max_length=20, blank=True, default='')
    active_picker_granted_at = models.DateTimeField('เวลาที่ครูให้สิทธิ์ออกเลข', null=True, blank=True)
    active_picker_accepted = models.BooleanField('นักเรียนกดรับสิทธิ์ออกเลขแล้ว', default=False)
    last_picker_event = models.CharField('สถานะการเลือก/สละสิทธิ์ล่าสุด', max_length=255, blank=True, default='')
    status = models.CharField('สถานะห้อง', max_length=20, choices=STATUS_CHOICES, default=STATUS_OPEN, db_index=True)
    created_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name='created_bingo_rooms')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'bingo_rooms'
        ordering = ['-created_at']
        verbose_name = 'ห้องเกม Bingo'
        verbose_name_plural = 'ห้องเกม Bingo'

    def __str__(self):
        return f'{self.title} ({self.size}x{self.size}, ช่วง {self.number_range})'

    def get_min_max_range(self):
        try:
            parts = self.number_range.replace('–', '-').split('-')
            mn = int(parts[0].strip())
            mx = int(parts[1].strip())
            if mx < mn + (self.size * self.size) - 1:
                mx = mn + (self.size * self.size) + 5
            return mn, mx
        except Exception:
            return 1, max(36, self.size * self.size + 5)

    def get_corner_and_center_indices(self):
        """คืนชุด index (0..N*N-1) ที่เป็นตำแหน่งมุมทั้ง 4 และตำแหน่งตรงกลาง"""
        n = int(self.size or 5)
        corners = {0, n - 1, n * (n - 1), n * n - 1}
        centers = set()
        if n % 2 == 1:
            mid = n // 2
            centers.add(mid * n + mid)
        else:
            m1, m2 = (n // 2) - 1, (n // 2)
            for r in (m1, m2):
                for c in (m1, m2):
                    centers.add(r * n + c)
        return corners, centers, (corners | centers)


class BingoCard(models.Model):
    """ตาราง bingo_cards ตามสเปกข้อ 5"""
    room = models.ForeignKey(BingoRoom, on_delete=models.CASCADE, related_name='cards')
    student = models.ForeignKey(User, on_delete=models.CASCADE, related_name='bingo_cards')
    card_data = models.TextField('ข้อมูลตัวเลขในตาราง (JSON Array ขนาด N*N)')
    is_locked = models.BooleanField('ยืนยันตารางแล้ว', default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'bingo_cards'
        unique_together = [('room', 'student')]
        ordering = ['created_at']

    def get_grid_list(self):
        try:
            data = json.loads(self.card_data)
            if isinstance(data, list):
                return [int(x) for x in data]
        except Exception:
            pass
        return []


class BingoDrawnNumber(models.Model):
    """ตาราง bingo_drawn_numbers ตามสเปกข้อ 5"""
    MODE_NORMAL = 'normal'
    MODE_CONDITIONAL = 'conditional'
    MODE_STUDENT = 'student_pick'
    MODE_MANUAL = 'teacher_manual'
    MODE_CHOICES = [
        (MODE_NORMAL, 'สุ่มแบบปกติ'),
        (MODE_CONDITIONAL, 'สุ่มแบบมีเงื่อนไข'),
        (MODE_STUDENT, 'นักเรียนเลือกตัวเลข'),
        (MODE_MANUAL, 'ผู้ดูแลระบุตัวเลข'),
    ]

    room = models.ForeignKey(BingoRoom, on_delete=models.CASCADE, related_name='drawn_numbers')
    target_room_code = models.CharField('ห้องที่ออกเลข (all=ทั้งระดับ, 01-14=รายห้อง)', max_length=20, default='all', db_index=True)
    number = models.IntegerField('ตัวเลขที่ออก', db_index=True)
    drawn_by_mode = models.CharField('รูปแบบการออกเลข', max_length=25, choices=MODE_CHOICES, default=MODE_NORMAL)
    drawn_by_student = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='picked_bingo_numbers', verbose_name='นักเรียนที่เลือก'
    )
    hit_count = models.PositiveIntegerField('จำนวนนักเรียนที่ได้รับเลขนี้', default=0)
    eligible_cards_count = models.PositiveIntegerField('จำนวนตารางในห้องที่เลือกตอนออกเลข', default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'bingo_drawn_numbers'
        ordering = ['created_at', 'id']
        unique_together = [('room', 'target_room_code', 'number')]


class BingoWinner(models.Model):
    """ตาราง bingo_winners ตามสเปกข้อ 5"""
    room = models.ForeignKey(BingoRoom, on_delete=models.CASCADE, related_name='winners')
    student = models.ForeignKey(User, on_delete=models.CASCADE, related_name='bingo_wins')
    room_code = models.CharField('รหัสห้องตอนชนะ', max_length=20, blank=True, db_index=True)
    room_rank_order = models.PositiveSmallIntegerField('อันดับที่ชนะในห้อง', default=1)
    win_pattern = models.CharField('รูปแบบที่ชนะ (เช่น แนวนอนแถวที่ 1, แนวทแยง)', max_length=120)
    winning_number = models.IntegerField('เลขที่ทำให้ชนะ', default=0)
    rank_order = models.PositiveSmallIntegerField('อันดับที่ชนะ', default=1)
    score_awarded = models.FloatField('คะแนนบวกที่ได้รับ', default=2.0)
    won_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'bingo_winners'
        unique_together = [('room', 'student')]
        ordering = ['won_at', 'rank_order']


# =============================================================================
# ระบบ Debsirin Lotto
# ตาราง lotto_sessions และ lotto_results ตามสเปกข้อ 5
# =============================================================================
class LottoSession(models.Model):
    title = models.CharField('ชื่อรอบการสุ่ม Lotto', max_length=200, default='ID LOTTO')
    academic_year = models.CharField('ปีการศึกษา', max_length=20, default='2569', db_index=True)
    semester = models.CharField('ภาคเรียน', max_length=5, default='2', db_index=True)
    classroom = models.ForeignKey(
        Classroom, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='lotto_sessions', verbose_name='เลือกห้องเรียน (เว้นว่าง=ทุกห้อง)'
    )
    group_filter = models.CharField('กรองเฉพาะกลุ่ม (เว้นว่าง=ทุกกลุ่ม)', max_length=50, blank=True)
    winner_count = models.PositiveSmallIntegerField('จำนวนผู้โชคดีที่ต้องการสุ่ม', default=5)
    only_never_picked_in_session = models.BooleanField('สุ่มเฉพาะคนที่ยังไม่เคยถูกสุ่มในรอบ/คาบนี้', default=True)
    bonus_points = models.FloatField('คะแนนบวกเมื่อถูกสุ่ม', default=1.0)
    filter_submitted_activity = models.BooleanField('เฉพาะคนที่ส่งงานกิจกรรม', default=False)
    filter_activity = models.ForeignKey(
        LearningActivity, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='+', verbose_name='กิจกรรมที่ใช้กรอง'
    )
    filter_exclude_last_x = models.BooleanField('เฉพาะคนที่ไม่ได้เป็น X คนสุดท้าย', default=False)
    filter_last_x_count = models.PositiveSmallIntegerField('จำนวน X คนสุดท้ายที่ยกเว้น', default=5)
    filter_material_checked = models.BooleanField('เฉพาะคนที่ตรวจสอบแล้ว', default=False)
    filter_presented_activity = models.BooleanField('เฉพาะคนที่ได้นำเสนอกิจกรรม', default=False)
    filter_check_date = models.DateField('วันที่อ้างอิงการตรวจสอบ/เข้าสาย', null=True, blank=True)
    is_open = models.BooleanField('เปิดแสดงผลให้นักเรียนดูสด', default=True)
    is_finalized = models.BooleanField('สรุปคะแนนรอบนี้แล้ว', default=False)
    finalized_at = models.DateTimeField('เวลาสรุปคะแนนล่าสุด', null=True, blank=True)
    created_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name='created_lotto_sessions')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'lotto_sessions'
        ordering = ['-created_at']
        verbose_name = 'รอบการสุ่ม Lotto'
        verbose_name_plural = 'รอบการสุ่ม Lotto'

    def __str__(self):
        room_str = self.classroom.name if self.classroom else 'ทุกห้อง'
        return f'{self.title} ({room_str})'


class LottoResult(models.Model):
    """ตาราง lotto_results ตามสเปกข้อ 5"""
    session = models.ForeignKey(LottoSession, on_delete=models.CASCADE, related_name='results')
    student = models.ForeignKey(User, on_delete=models.CASCADE, related_name='lotto_results')
    order_index = models.PositiveSmallIntegerField('ลำดับที่ถูกสุ่ม', default=1)
    removed = models.BooleanField('ถูกลบออกจากรายการสุ่ม', default=False, db_index=True)
    removed_reason = models.CharField('เหตุผลที่ลบออก (เช่น ไม่อยู่ในห้อง / ลาป่วย)', max_length=255, blank=True)
    points_awarded = models.FloatField('คะแนนบวกที่ได้รับ', default=0.0)
    is_awarded = models.BooleanField('สรุปให้คะแนนแล้ว', default=False, db_index=True)
    awarded_at = models.DateTimeField('เวลาที่สรุปให้คะแนน', null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'lotto_results'
        ordering = ['-created_at', '-order_index']
        verbose_name = 'ผลการสุ่ม Lotto'
        verbose_name_plural = 'ผลการสุ่ม Lotto'


class ScoreRankTier(models.Model):
    """ระดับถ้วยรางวัลตามช่วงคะแนนรวมทั้ง 2 ช่วง คิดเป็น % เต็ม 100% (แก้ไขเกณฑ์ % และอัปโหลดรูปถ้วยรางวัลเองได้)"""
    OP_GTE = 'gte'
    OP_GT = 'gt'
    OP_CHOICES = [
        (OP_GTE, '>='),
        (OP_GT, '>'),
    ]

    order_no = models.PositiveSmallIntegerField('ลำดับระดับ', default=1, db_index=True)
    code = models.CharField('รหัสระดับ', max_length=30, unique=True)
    name = models.CharField('ชื่อระดับ', max_length=60)
    operator = models.CharField('เงื่อนไขเปรียบเทียบ', max_length=10, choices=OP_CHOICES, default=OP_GT)
    min_percent = models.FloatField('เกณฑ์เปอร์เซ็นต์ขั้นต่ำ (%)', default=0.0)
    color_hex = models.CharField('สีประจำระดับ', max_length=20, default='#64748b')
    default_icon_path = models.CharField('พาธรูปถ้วยรางวัลเริ่มต้น', max_length=200, default='/static/ranks/trophy_member.png')
    custom_icon = models.ImageField('อัปโหลดรูปถ้วยรางวัลแทน', upload_to='rank_trophies/', null=True, blank=True)

    class Meta:
        db_table = 'score_rank_tiers'
        ordering = ['order_no', 'min_percent', 'id']
        verbose_name = 'ระดับตามช่วงคะแนน'
        verbose_name_plural = 'ระดับตามช่วงคะแนน'

    def __str__(self):
        return f'{self.name} ({self.condition_display})'

    @property
    def operator_symbol(self):
        return '>=' if self.operator == self.OP_GTE else '>'

    @property
    def condition_display(self):
        val_txt = f'{self.min_percent:g}'
        return f'{self.operator_symbol} {val_txt}%'

    @property
    def icon_url(self):
        if self.custom_icon:
            try:
                return self.custom_icon.url
            except Exception:
                pass
        return self.default_icon_path or '/static/ranks/trophy_member.png'

    def matches(self, percent_val):
        p = float(percent_val or 0.0)
        thr = float(self.min_percent or 0.0)
        if self.operator == self.OP_GTE:
            return p >= thr - 1e-9
        return p > thr + 1e-9


# =============================================================================
# ระบบงานครู/Admin: สร้างสรุปการลงคะแนนจาก Google Form & Sheet
# =============================================================================
class VoteSummaryReport(models.Model):
    title = models.CharField('ชื่อรายงานผลการประเมิน/ลงคะแนน', max_length=250)
    subtitle = models.CharField('คำอธิบายเพิ่มเติม / ชื่อโครงการย่อย', max_length=250, blank=True, default='')
    event_date_text = models.CharField('วันที่จัดกิจกรรม / ช่วงเวลา', max_length=150, blank=True, default='')
    organization_name = models.CharField('หน่วยงาน / โรงเรียน', max_length=200, blank=True, default='โรงเรียนเทพศิรินทร์')
    prepared_by = models.CharField('จัดทำโดย', max_length=200, blank=True, default='ศูนย์คอมพิวเตอร์โรงเรียนเทพศิรินทร์')
    academic_year = models.CharField('ปีการศึกษาอ้างอิงในระบบ (เช็ครายชื่อ)', max_length=20, default='2569', db_index=True)
    semester = models.CharField('ภาคเรียน', max_length=5, default='2', db_index=True)
    google_form_url = models.URLField('ลิงก์ Google Form', max_length=500, blank=True, default='')
    google_sheet_url = models.URLField('ลิงก์ Google Sheet สรุปผล', max_length=500, blank=True, default='')
    uploaded_data_file = models.FileField('ไฟล์ผลตอบรับสำรอง (CSV / Excel)', upload_to='vote_summaries/data/', null=True, blank=True)
    logo_image = models.ImageField('โลโก้หน่วยงานหน้าปก', upload_to='vote_summaries/logos/', null=True, blank=True)
    chart_color_hex = models.CharField('สีหลักของกราฟแท่ง', max_length=20, default='#b45349')
    id_column_name = models.CharField('คอลัมน์รหัสประจำตัวนักเรียน', max_length=200, blank=True, default='')
    room_column_name = models.CharField('คอลัมน์ห้องเรียน', max_length=200, blank=True, default='')
    number_column_name = models.CharField('คอลัมน์เลขที่', max_length=200, blank=True, default='')
    email_column_name = models.CharField('คอลัมน์อีเมลโรงเรียน', max_length=200, blank=True, default='')
    qualitative_summary_text = models.TextField('สรุปคำชื่นชม ข้อเสนอแนะ อุปสรรค และปัญหา', blank=True, default='')
    cached_headers_json = models.TextField('หัวคอลัมน์จาก Sheet ล่าสุด (JSON)', blank=True, default='[]')
    cached_rows_json = models.TextField('ข้อมูลแถวจาก Sheet ล่าสุด (JSON)', blank=True, default='[]')
    last_synced_at = models.DateTimeField('เวลาดึงข้อมูลล่าสุด', null=True, blank=True)
    created_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name='vote_summary_reports')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-updated_at', '-id']
        verbose_name = 'รายงานสรุปการลงคะแนน'
        verbose_name_plural = 'รายงานสรุปการลงคะแนน'

    def __str__(self):
        return self.title

    def get_cached_headers(self):
        try:
            data = json.loads(self.cached_headers_json or '[]')
            if isinstance(data, list):
                return [str(h) for h in data]
        except Exception:
            pass
        return []

    def get_cached_rows(self):
        try:
            data = json.loads(self.cached_rows_json or '[]')
            if isinstance(data, list):
                return data
        except Exception:
            pass
        return []


class VoteSummaryQuestion(models.Model):
    TYPE_RATING = 'rating'
    TYPE_RADIO = 'radio'
    TYPE_DROPDOWN = 'dropdown'
    TYPE_CHECKBOX = 'checkbox'
    TYPE_MC_GRID = 'mc_grid'
    TYPE_CB_GRID = 'cb_grid'
    TYPE_DATE = 'date'
    TYPE_TIME = 'time'
    TYPE_TEXT = 'text'
    TYPE_CHOICES = [
        (TYPE_RATING, 'สเกลเชิงเส้น / Rating Scale (เช่น 1-5, 1-10, Likert)'),
        (TYPE_RADIO, 'หลายตัวเลือก / Multiple Choice (แผนภูมิวงกลม)'),
        (TYPE_DROPDOWN, 'เลื่อนลง / Dropdown (แผนภูมิแท่งแนวนอน)'),
        (TYPE_CHECKBOX, 'ช่องทำเครื่องหมาย / Checkboxes (แผนภูมิแท่งแนวนอน)'),
        (TYPE_MC_GRID, 'ตารางตัวเลือกหลายข้อ / Multiple Choice Grid'),
        (TYPE_CB_GRID, 'ตารางช่องทำเครื่องหมาย / Checkbox Grid'),
        (TYPE_DATE, 'วันที่ / Date'),
        (TYPE_TIME, 'เวลา / Time'),
        (TYPE_TEXT, 'คำตอบสั้น / ย่อหน้า / ข้อเสนอแนะ (Text Summary)'),
    ]

    report = models.ForeignKey(VoteSummaryReport, on_delete=models.CASCADE, related_name='questions')
    order_no = models.PositiveSmallIntegerField('ลำดับข้อ', default=1)
    title = models.CharField('หัวข้อคำถาม', max_length=300)
    sheet_column_name = models.CharField('ชื่อคอลัมน์ใน Sheet', max_length=250, blank=True, default='')
    question_type = models.CharField('รูปแบบคำถาม', max_length=20, choices=TYPE_CHOICES, default=TYPE_RATING)
    options_json = models.TextField('ตัวเลือกกำหนดเอง (JSON Array)', blank=True, default='[]')
    include_in_report = models.BooleanField('รวมในรายงาน Word / PDF', default=True)

    class Meta:
        ordering = ['order_no', 'id']
        verbose_name = 'หัวข้อสรุปการลงคะแนน'
        verbose_name_plural = 'หัวข้อสรุปการลงคะแนน'

    def __str__(self):
        return f'{self.order_no}. {self.title}'

    def get_options_list(self):
        try:
            data = json.loads(self.options_json or '[]')
            if isinstance(data, list):
                return [str(x).strip() for x in data if str(x).strip()]
        except Exception:
            pass
        return []


class VoteSummaryCoverImage(models.Model):
    report = models.ForeignKey(VoteSummaryReport, on_delete=models.CASCADE, related_name='cover_images')
    image = models.ImageField('รูปภาพประกอบหน้าปก', upload_to='vote_summaries/covers/')
    caption = models.CharField('คำบรรยายภาพ', max_length=200, blank=True, default='')
    order_no = models.PositiveSmallIntegerField('ลำดับภาพ', default=1)

    class Meta:
        ordering = ['order_no', 'id']
        verbose_name = 'ภาพหน้าปกสรุปการลงคะแนน'
        verbose_name_plural = 'ภาพหน้าปกสรุปการลงคะแนน'


# =============================================================================
# ระบบห้องประจำชั้น ("ห้องของฉัน") สำหรับ Admin/ครูที่ปรึกษา และนักเรียนประจำชั้น
# =============================================================================
class HomeroomProfileField(models.Model):
    TYPE_TEXT = 'text'
    TYPE_TEXTAREA = 'textarea'
    TYPE_NUMBER = 'number'
    TYPE_SELECT = 'select'
    TYPE_CHECKBOX = 'checkbox'
    TYPE_DATE = 'date'
    TYPE_CHOICES = [
        (TYPE_TEXT, 'ข้อความสั้น'),
        (TYPE_TEXTAREA, 'ข้อความหลายบรรทัด'),
        (TYPE_NUMBER, 'ตัวเลข'),
        (TYPE_SELECT, 'ตัวเลือก (Select)'),
        (TYPE_CHECKBOX, 'เลือกได้หลายข้อ (Checkbox)'),
        (TYPE_DATE, 'วันที่'),
    ]

    order_no = models.PositiveSmallIntegerField('ลำดับที่', default=1)
    section_name = models.CharField('หมวดหมู่ข้อมูล', max_length=120, blank=True, default='ข้อมูลทั่วไป')
    field_key = models.CharField('คีย์ฟิลด์', max_length=80, unique=True)
    label = models.CharField('หัวข้อข้อมูลส่วนตัว', max_length=150)
    field_type = models.CharField('ประเภทช่องกรอก', max_length=20, choices=TYPE_CHOICES, default=TYPE_TEXT)
    options_json = models.TextField('ตัวเลือก (JSON)', blank=True, default='[]')
    placeholder = models.CharField('คำแนะนำช่องกรอก', max_length=150, blank=True, default='')
    is_required = models.BooleanField('บังคับกรอก', default=True)
    is_active = models.BooleanField('เปิดใช้งาน', default=True)

    class Meta:
        ordering = ['order_no', 'id']
        verbose_name = 'หัวข้อรายละเอียดส่วนตัว (ห้องของฉัน)'
        verbose_name_plural = 'หัวข้อรายละเอียดส่วนตัว (ห้องของฉัน)'

    def __str__(self):
        return f'{self.order_no}. {self.label}'

    def get_options_list(self):
        try:
            data = json.loads(self.options_json or '[]')
            if isinstance(data, list):
                return [str(x).strip() for x in data if str(x).strip()]
        except Exception:
            pass
        return []


class HomeroomStudentProfile(models.Model):
    student = models.OneToOneField(User, on_delete=models.CASCADE, related_name='homeroom_profile')
    nickname = models.CharField('ชื่อเล่น', max_length=80, blank=True, default='')
    answers_json = models.TextField('คำตอบรายละเอียดส่วนตัว (JSON)', blank=True, default='{}')
    waitlist_order = models.PositiveIntegerField('ลำดับแสดงในตารางว่าที่', default=0)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'รายละเอียดส่วนตัวนักเรียน (ห้องของฉัน)'
        verbose_name_plural = 'รายละเอียดส่วนตัวนักเรียน (ห้องของฉัน)'

    def get_answers_dict(self):
        try:
            data = json.loads(self.answers_json or '{}')
            if isinstance(data, dict):
                return data
        except Exception:
            pass
        return {}

    def is_completed(self, required_fields=None):
        ans = self.get_answers_dict()
        if required_fields is None:
            required_fields = list(HomeroomProfileField.objects.filter(is_active=True, is_required=True))
        if not required_fields:
            return bool((self.nickname or '').strip() or any(str(v).strip() for v in ans.values()))
        for f in required_fields:
            val = (self.nickname if f.field_key == 'nickname' else ans.get(f.field_key, ''))
            if not str(val or '').strip():
                return False
        return True


class HomeroomWaitlistDuty(models.Model):
    order_no = models.PositiveSmallIntegerField('ลำดับที่', default=1)
    name = models.CharField('ชื่อหน้าที่ในว่าที่', max_length=150)
    description = models.CharField('รายละเอียดเพิ่มเติม', max_length=300, blank=True, default='')
    waitlist_cost = models.PositiveSmallIntegerField('ใช้กี่ว่าที่', default=1)
    is_active = models.BooleanField('เปิดใช้งาน', default=True)

    class Meta:
        ordering = ['order_no', 'id']
        verbose_name = 'หน้าที่ในว่าที่ (ห้องของฉัน)'
        verbose_name_plural = 'หน้าที่ในว่าที่ (ห้องของฉัน)'

    def __str__(self):
        return self.name


class HomeroomWaitlistEntry(models.Model):
    SOURCE_PHOTO = 'dashboard_photo'
    SOURCE_PROFILE = 'dashboard_profile'
    SOURCE_POLL = 'poll'
    SOURCE_DUTY = 'duty'
    SOURCE_GROUP = 'group'
    SOURCE_MANUAL = 'manual'
    SOURCE_CHOICES = [
        (SOURCE_PHOTO, 'แดชบอร์ด: รูปประจำตัว'),
        (SOURCE_PROFILE, 'แดชบอร์ด: รายละเอียดส่วนตัว'),
        (SOURCE_POLL, 'ลงคะแนนเสียง'),
        (SOURCE_DUTY, 'เวรประจำวัน / หน้าที่รับผิดชอบ'),
        (SOURCE_GROUP, 'กลุ่มงาน'),
        (SOURCE_MANUAL, 'ครูเพิ่มโดยตรง'),
    ]

    academic_year = models.CharField('ปีการศึกษา', max_length=20, default='2569', db_index=True)
    room_code = models.CharField('รหัสห้อง', max_length=20, db_index=True)
    student = models.ForeignKey(User, on_delete=models.CASCADE, related_name='homeroom_waitlist_entries')
    reason = models.CharField('เหตุผลที่เข้าว่าที่', max_length=300)
    source_type = models.CharField('แหล่งที่มา', max_length=30, choices=SOURCE_CHOICES, default=SOURCE_MANUAL)
    source_ref = models.CharField('รหัสอ้างอิงที่มา', max_length=120, blank=True, default='')
    assigned_duty = models.ForeignKey(
        HomeroomWaitlistDuty, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='waitlist_entries', verbose_name='หน้าที่ที่ได้รับมอบหมาย',
    )
    position_holder = models.ForeignKey(
        'HomeroomPositionHolder', null=True, blank=True, on_delete=models.SET_NULL,
        related_name='resolved_entries', verbose_name='ตำแหน่งที่มอบหมาย (อ้างอิง)',
    )
    assigned_duty_note = models.CharField('รายละเอียดงานเพิ่มเติม', max_length=300, blank=True, default='')
    assigned_at = models.DateTimeField('เวลาที่กำหนดหน้าที่', null=True, blank=True)
    is_resolved = models.BooleanField('มอบหมายหน้าที่/ดำเนินการแล้ว', default=False, db_index=True)
    created_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at', '-id']
        verbose_name = 'รายการเข้าว่าที่ (ห้องของฉัน)'
        verbose_name_plural = 'รายการเข้าว่าที่ (ห้องของฉัน)'


class HomeroomPositionHolder(models.Model):
    academic_year = models.CharField('ปีการศึกษา', max_length=20, default='2569', db_index=True)
    room_code = models.CharField('รหัสห้อง', max_length=20, db_index=True)
    duty = models.ForeignKey(
        HomeroomWaitlistDuty, on_delete=models.CASCADE,
        related_name='position_holders', verbose_name='หน้าที่ / ตำแหน่ง',
    )
    student = models.ForeignKey(
        User, on_delete=models.CASCADE,
        related_name='homeroom_positions', verbose_name='นักเรียนที่ดำรงตำแหน่ง',
    )
    note = models.CharField('หมายเหตุเพิ่มเติม', max_length=300, blank=True, default='')
    waitlist_deducted = models.PositiveSmallIntegerField('จำนวนว่าที่ที่ลดลง', default=0)
    is_active = models.BooleanField('ตำแหน่งล่าสุด (ปัจจุบัน)', default=True, db_index=True)
    assigned_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    assigned_at = models.DateTimeField('เวลาที่ได้รับตำแหน่ง', default=timezone.now)

    class Meta:
        ordering = ['duty__order_no', 'duty__id', '-is_active', '-assigned_at', '-id']
        verbose_name = 'ผู้ดำรงตำแหน่งประจำห้อง (ห้องของฉัน)'
        verbose_name_plural = 'ผู้ดำรงตำแหน่งประจำห้อง (ห้องของฉัน)'

    def __str__(self):
        return f'{self.duty.name}: {self.student.get_full_name()}'


class HomeroomPoll(models.Model):
    academic_year = models.CharField('ปีการศึกษา', max_length=20, default='2569', db_index=True)
    room_code = models.CharField('รหัสห้อง', max_length=20, db_index=True)
    title = models.CharField('หัวข้อการลงคะแนนเสียง', max_length=250)
    description = models.TextField('คำอธิบายเพิ่มเติม', blank=True, default='')
    image = models.ImageField('รูปภาพประกอบหัวข้อ', upload_to='homeroom/polls/', null=True, blank=True)
    allow_multiple = models.BooleanField('เลือกได้หลายตัวเลือก', default=False)
    is_open = models.BooleanField('เปิดรับลงคะแนนเสียง', default=True)
    created_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at', '-id']
        verbose_name = 'แบบลงคะแนนเสียงห้องของฉัน'
        verbose_name_plural = 'แบบลงคะแนนเสียงห้องของฉัน'


class HomeroomPollOption(models.Model):
    poll = models.ForeignKey(HomeroomPoll, on_delete=models.CASCADE, related_name='options')
    order_no = models.PositiveSmallIntegerField('ลำดับ', default=1)
    text = models.CharField('ตัวเลือก', max_length=250)
    image = models.ImageField('รูปภาพตัวเลือก', upload_to='homeroom/poll_options/', null=True, blank=True)

    class Meta:
        ordering = ['order_no', 'id']
        verbose_name = 'ตัวเลือกลงคะแนนเสียงห้องของฉัน'
        verbose_name_plural = 'ตัวเลือกลงคะแนนเสียงห้องของฉัน'


class HomeroomPollVote(models.Model):
    poll = models.ForeignKey(HomeroomPoll, on_delete=models.CASCADE, related_name='votes')
    option = models.ForeignKey(HomeroomPollOption, on_delete=models.CASCADE, related_name='votes')
    student = models.ForeignKey(User, on_delete=models.CASCADE, related_name='homeroom_poll_votes')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = [('poll', 'option', 'student')]
        verbose_name = 'ผลโหวตห้องของฉัน'
        verbose_name_plural = 'ผลโหวตห้องของฉัน'


class HomeroomHolidayType(models.Model):
    order_no = models.PositiveSmallIntegerField('ลำดับ', default=1)
    name = models.CharField('ประเภทวันหยุด', max_length=100, unique=True)
    color_hex = models.CharField('สีแถบปฏิทิน', max_length=20, default='#f59e0b')
    bg_color_hex = models.CharField('สีพื้นหลังช่องปฏิทิน', max_length=20, default='#fff7ed')
    is_default = models.BooleanField('ค่าเริ่มต้นระบบ', default=False)

    class Meta:
        ordering = ['order_no', 'id']
        verbose_name = 'ประเภทวันหยุด (ห้องของฉัน)'
        verbose_name_plural = 'ประเภทวันหยุด (ห้องของฉัน)'

    def __str__(self):
        return self.name


class HomeroomHoliday(models.Model):
    academic_year = models.CharField('ปีการศึกษา', max_length=20, default='2569', db_index=True)
    room_code = models.CharField('รหัสห้อง', max_length=20, db_index=True)
    holiday_type = models.ForeignKey(
        HomeroomHolidayType, null=True, blank=True, on_delete=models.SET_NULL, related_name='holidays'
    )
    title = models.CharField('ชื่อวันหยุด / หมายเหตุ', max_length=200)
    holiday_date = models.DateField('วันที่หยุด', db_index=True)
    note = models.CharField('หมายเหตุเพิ่มเติม', max_length=250, blank=True, default='')

    class Meta:
        ordering = ['holiday_date', 'id']
        unique_together = [('academic_year', 'room_code', 'holiday_date')]
        verbose_name = 'วันหยุดเวรประจำวัน (ห้องของฉัน)'
        verbose_name_plural = 'วันหยุดเวรประจำวัน (ห้องของฉัน)'


class HomeroomWorkingWeekend(models.Model):
    """บันทึกวันเสาร์-อาทิตย์ที่ครูยกเลิกวันหยุดเพื่อเปิดเป็นวันทำการ/จัดเวรได้"""
    academic_year = models.CharField('ปีการศึกษา', max_length=20, default='2569', db_index=True)
    room_code = models.CharField('รหัสห้อง', max_length=20, db_index=True)
    work_date = models.DateField('วันที่ยกเลิกวันหยุด (เสาร์-อาทิตย์)', db_index=True)
    created_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['work_date', 'id']
        unique_together = [('academic_year', 'room_code', 'work_date')]
        verbose_name = 'ยกเลิกวันหยุดเสาร์-อาทิตย์ (ห้องของฉัน)'
        verbose_name_plural = 'ยกเลิกวันหยุดเสาร์-อาทิตย์ (ห้องของฉัน)'


class HomeroomDutyGroup(models.Model):
    academic_year = models.CharField('ปีการศึกษา', max_length=20, default='2569', db_index=True)
    room_code = models.CharField('รหัสห้อง', max_length=20, db_index=True)
    group_no = models.PositiveSmallIntegerField('เลขกลุ่มเวร', default=1)
    name = models.CharField('ชื่อกลุ่มเวร', max_length=100, blank=True, default='')

    class Meta:
        ordering = ['group_no', 'id']
        unique_together = [('academic_year', 'room_code', 'group_no')]
        verbose_name = 'กลุ่มเวรประจำวัน (ห้องของฉัน)'
        verbose_name_plural = 'กลุ่มเวรประจำวัน (ห้องของฉัน)'

    def __str__(self):
        return self.name or f'กลุ่มที่ {self.group_no}'


class HomeroomDutyGroupMember(models.Model):
    group = models.ForeignKey(HomeroomDutyGroup, on_delete=models.CASCADE, related_name='members')
    student = models.ForeignKey(User, on_delete=models.CASCADE, related_name='homeroom_duty_group_memberships')
    order_no = models.PositiveSmallIntegerField('ลำดับในกลุ่ม', default=1)

    class Meta:
        ordering = ['order_no', 'student__class_number', 'id']
        unique_together = [('group', 'student')]
        verbose_name = 'สมาชิกกลุ่มเวรประจำวัน (ห้องของฉัน)'
        verbose_name_plural = 'สมาชิกกลุ่มเวรประจำวัน (ห้องของฉัน)'


class HomeroomDutyMonthConfig(models.Model):
    academic_year = models.CharField('ปีการศึกษา', max_length=20, default='2569', db_index=True)
    room_code = models.CharField('รหัสห้อง', max_length=20, db_index=True)
    year = models.PositiveSmallIntegerField('ปี ค.ศ.')
    month = models.PositiveSmallIntegerField('เดือน')
    start_group_no = models.PositiveSmallIntegerField('เริ่มรันจากกลุ่มที่', default=1)
    is_published = models.BooleanField('แสดงผลให้นักเรียนเห็นเวรตนเอง', default=False)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = [('academic_year', 'room_code', 'year', 'month')]
        verbose_name = 'ตั้งค่าปฏิทินเวรรายเดือน (ห้องของฉัน)'
        verbose_name_plural = 'ตั้งค่าปฏิทินเวรรายเดือน (ห้องของฉัน)'


class HomeroomDutyAssignment(models.Model):
    STATUS_PENDING = 'pending'
    STATUS_DONE = 'done'
    STATUS_NOT_DONE = 'not_done'
    STATUS_DEFER_NEXT = 'defer_next'
    STATUS_CHOICES = [
        (STATUS_PENDING, 'รอตรวจ'),
        (STATUS_DONE, 'ทำเรียบร้อย'),
        (STATUS_NOT_DONE, 'ไม่ทำ'),
        (STATUS_DEFER_NEXT, 'ไปทำครั้งต่อไป'),
    ]

    academic_year = models.CharField('ปีการศึกษา', max_length=20, default='2569', db_index=True)
    room_code = models.CharField('รหัสห้อง', max_length=20, db_index=True)
    duty_date = models.DateField('วันที่ปฏิบัติเวร', db_index=True)
    student = models.ForeignKey(User, on_delete=models.CASCADE, related_name='homeroom_duties')
    duty_group = models.ForeignKey(
        HomeroomDutyGroup, null=True, blank=True, on_delete=models.SET_NULL, related_name='assignments'
    )
    group_no = models.PositiveSmallIntegerField('เลขกลุ่มเวร', default=0)
    slot_no = models.PositiveSmallIntegerField('ลำดับเวรประจำวัน', default=1)
    note = models.CharField('หมายเหตุ', max_length=200, blank=True, default='')
    status = models.CharField('สถานะเวร', max_length=20, choices=STATUS_CHOICES, default=STATUS_PENDING, db_index=True)
    is_completed = models.BooleanField('ปฏิบัติเวรเรียบร้อยแล้ว', default=False)
    sent_to_waitlist = models.BooleanField('ถูกส่งเข้าว่าที่แล้ว', default=False)
    carryover_pending = models.BooleanField('ค้างในรายการจัดทำครั้งต่อไป', default=False, db_index=True)
    rescheduled_to_date = models.DateField('จัดไปทำใหม่วันที่', null=True, blank=True)
    created_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['duty_date', 'slot_no', 'student__class_number', 'id']
        unique_together = [('academic_year', 'room_code', 'duty_date', 'student')]
        verbose_name = 'เวรประจำวัน (ห้องของฉัน)'
        verbose_name_plural = 'เวรประจำวัน (ห้องของฉัน)'


class HomeroomWorkGroupSet(models.Model):
    academic_year = models.CharField('ปีการศึกษา', max_length=20, default='2569', db_index=True)
    room_code = models.CharField('รหัสห้อง', max_length=20, db_index=True)
    title = models.CharField('ชื่อชุดกลุ่มงาน', max_length=200)
    description = models.TextField('คำอธิบาย', blank=True, default='')
    group_count = models.PositiveSmallIntegerField('จำนวนกลุ่ม', default=6)
    max_members = models.PositiveSmallIntegerField('สมาชิกสูงสุดต่อกลุ่ม', default=6)
    selection_open = models.BooleanField('เปิดให้นักเรียนเลือกกลุ่มเอง', default=True)
    is_set = models.BooleanField('ยืนยันจัดกลุ่มแล้ว (SET)', default=False)
    created_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at', '-id']
        verbose_name = 'ชุดกลุ่มงาน (ห้องของฉัน)'
        verbose_name_plural = 'ชุดกลุ่มงาน (ห้องของฉัน)'


class HomeroomWorkGroup(models.Model):
    group_set = models.ForeignKey(HomeroomWorkGroupSet, on_delete=models.CASCADE, related_name='groups')
    group_no = models.PositiveSmallIntegerField('กลุ่มที่', default=1)
    name = models.CharField('ชื่อกลุ่ม', max_length=120)
    max_members = models.PositiveSmallIntegerField('สมาชิกสูงสุดในกลุ่มนี้', null=True, blank=True)
    bg_color = models.CharField('สีพื้นหลังกลุ่ม', max_length=20, blank=True, default='')

    class Meta:
        ordering = ['group_no', 'id']
        verbose_name = 'กลุ่มงานย่อย (ห้องของฉัน)'
        verbose_name_plural = 'กลุ่มงานย่อย (ห้องของฉัน)'

    def get_max_members(self):
        return self.max_members if self.max_members is not None else self.group_set.max_members


class HomeroomWorkGroupMember(models.Model):
    group = models.ForeignKey(HomeroomWorkGroup, on_delete=models.CASCADE, related_name='members')
    student = models.ForeignKey(User, on_delete=models.CASCADE, related_name='homeroom_group_memberships')
    joined_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = [('group', 'student')]
        ordering = ['student__class_number', 'student__student_id']
        verbose_name = 'สมาชิกกลุ่มงาน (ห้องของฉัน)'
        verbose_name_plural = 'สมาชิกกลุ่มงาน (ห้องของฉัน)'


class HomeroomBankAccount(models.Model):
    TYPE_ADVANCE = 'advance'
    TYPE_DEPOSIT = 'deposit'
    ACCOUNT_TYPE_CHOICES = [
        (TYPE_ADVANCE, 'บัญชีเงินสำรองจ่าย'),
        (TYPE_DEPOSIT, 'บัญชีเงินฝาก'),
    ]

    academic_year = models.CharField('ปีการศึกษา', max_length=20, default='2569', db_index=True)
    room_code = models.CharField('รหัสห้อง', max_length=20, db_index=True)
    account_type = models.CharField('ประเภทบัญชี', max_length=20, choices=ACCOUNT_TYPE_CHOICES)
    bank_name = models.CharField('ธนาคาร', max_length=120, blank=True, default='')
    account_number = models.CharField('เลขที่บัญชี', max_length=60, blank=True, default='')
    account_holder = models.CharField('ชื่อเจ้าของบัญชี', max_length=200, blank=True, default='')
    note = models.CharField('หมายเหตุบัญชี', max_length=300, blank=True, default='')
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = [('academic_year', 'room_code', 'account_type')]
        ordering = ['account_type', 'id']
        verbose_name = 'บัญชีธนาคารห้อง (ห้องของฉัน)'
        verbose_name_plural = 'บัญชีธนาคารห้อง (ห้องของฉัน)'

    def __str__(self):
        return f'{self.get_account_type_display()} ({self.room_code})'

    def build_copy_text(self, room_label=''):
        title = self.get_account_type_display()
        if room_label:
            title = f'{title} ({room_label})'
        lines = [
            title,
            f'ธนาคาร: {self.bank_name or "-"}',
            f'เลขที่บัญชี: {self.account_number or "-"}',
            f'ชื่อเจ้าของบัญชี: {self.account_holder or "-"}',
        ]
        if self.note:
            lines.append(f'หมายเหตุ: {self.note}')
        return '\n'.join(lines)


class HomeroomFinanceEntry(models.Model):
    account = models.ForeignKey(HomeroomBankAccount, on_delete=models.CASCADE, related_name='entries')
    entry_date = models.DateField('วันที่', default=timezone.localdate, db_index=True)
    description = models.CharField('รายการ', max_length=300)
    income = models.DecimalField('รับ (บาท)', max_digits=12, decimal_places=2, default=0)
    expense = models.DecimalField('จ่าย (บาท)', max_digits=12, decimal_places=2, default=0)
    note = models.CharField('หมายเหตุ', max_length=300, blank=True, default='')
    receipt_image = models.ImageField('รูปสลิป/ใบเสร็จ', upload_to='homeroom_receipts/', blank=True, null=True)
    created_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['entry_date', 'id']
        verbose_name = 'รายการบัญชีห้อง (ห้องของฉัน)'
        verbose_name_plural = 'รายการบัญชีห้อง (ห้องของฉัน)'

    def __str__(self):
        return f'{self.entry_date} {self.description}'


class HomeroomTask(models.Model):
    academic_year = models.CharField('ปีการศึกษา', max_length=20, default='2569', db_index=True)
    room_code = models.CharField('รหัสห้อง', max_length=20, db_index=True)
    title = models.CharField('หัวข้องาน/กิจกรรม', max_length=200)
    category = models.CharField('หมวดหมู่', max_length=50, blank=True, default='งานห้อง')
    description = models.TextField('รายละเอียดเพิ่มเติม', blank=True, default='')
    due_date = models.DateField('กำหนดส่ง/วันที่', null=True, blank=True)
    created_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at', '-id']
        verbose_name = 'งาน/ภารกิจสมาชิกห้อง (ห้องของฉัน)'
        verbose_name_plural = 'งาน/ภารกิจสมาชิกห้อง (ห้องของฉัน)'

    def __str__(self):
        return f'{self.room_code}: {self.title}'


class HomeroomTaskStatus(models.Model):
    task = models.ForeignKey(HomeroomTask, on_delete=models.CASCADE, related_name='statuses')
    student = models.ForeignKey(User, on_delete=models.CASCADE, related_name='homeroom_task_statuses')
    is_done = models.BooleanField('ดำเนินการเสร็จแล้ว', default=False)
    note = models.CharField('หมายเหตุรายบุคคล', max_length=250, blank=True, default='')
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = [('task', 'student')]
        ordering = ['student__class_number', 'student__student_id']
        verbose_name = 'สถานะงานรายบุคคล (ห้องของฉัน)'
        verbose_name_plural = 'สถานะงานรายบุคคล (ห้องของฉัน)'

    def __str__(self):
        return f'{self.task.title} - {self.student_id}: {self.is_done}'


class HomeroomAdvisor(models.Model):
    academic_year = models.CharField('ปีการศึกษา', max_length=20, default='2569', db_index=True)
    room_code = models.CharField('รหัสห้อง', max_length=20, db_index=True)
    order_no = models.PositiveSmallIntegerField('ลำดับ', default=1)
    full_name = models.CharField('ชื่อ-นามสกุล', max_length=150, blank=True, default='')
    phone = models.CharField('เบอร์โทร', max_length=40, blank=True, default='')
    office_room = models.CharField('ห้องพักครู', max_length=100, blank=True, default='')

    class Meta:
        ordering = ['order_no', 'id']
        verbose_name = 'ครูที่ปรึกษาประจำห้อง (ห้องของฉัน)'
        verbose_name_plural = 'ครูที่ปรึกษาประจำห้อง (ห้องของฉัน)'

    def __str__(self):
        return f'{self.room_code}: {self.full_name or "-"}'


class HomeroomFeeCollection(models.Model):
    academic_year = models.CharField('ปีการศึกษา', max_length=20, default='2569', db_index=True)
    room_code = models.CharField('รหัสห้อง', max_length=20, db_index=True)
    title = models.CharField('ชื่อรายการเก็บเงินห้อง', max_length=200)
    amount_per_student = models.DecimalField('ยอดเงินต่อคน (บาท)', max_digits=10, decimal_places=2, default=0)
    due_date = models.DateField('กำหนดชำระ', null=True, blank=True)
    note = models.CharField('หมายเหตุ', max_length=300, blank=True, default='')
    deposited_entry = models.ForeignKey(
        HomeroomFinanceEntry, null=True, blank=True, on_delete=models.SET_NULL, related_name='+'
    )
    deposited_amount = models.DecimalField('ยอดที่นำเข้าบัญชีห้องแล้ว', max_digits=12, decimal_places=2, default=0)
    created_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at', '-id']
        verbose_name = 'รอบเก็บเงินห้อง (ห้องของฉัน)'
        verbose_name_plural = 'รอบเก็บเงินห้อง (ห้องของฉัน)'

    def __str__(self):
        return f'{self.room_code}: {self.title}'


class HomeroomFeePayment(models.Model):
    collection = models.ForeignKey(HomeroomFeeCollection, on_delete=models.CASCADE, related_name='payments')
    student = models.ForeignKey(User, on_delete=models.CASCADE, related_name='homeroom_fee_payments')
    is_paid = models.BooleanField('ชำระแล้ว', default=False)
    paid_amount = models.DecimalField('ยอดชำระจริง', max_digits=10, decimal_places=2, default=0)
    paid_at = models.DateTimeField('วันที่ชำระ', null=True, blank=True)
    note = models.CharField('หมายเหตุ', max_length=200, blank=True, default='')
    updated_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = [('collection', 'student')]
        ordering = ['student__class_number', 'student__student_id']
        verbose_name = 'สถานะการจ่ายเงินห้องรายคน'
        verbose_name_plural = 'สถานะการจ่ายเงินห้องรายคน'


class HomeroomAuditLog(models.Model):
    MODULE_FINANCE = 'finance'
    MODULE_WAITLIST = 'waitlist'
    MODULE_DUTY = 'duty'
    MODULE_GROUPS = 'groups'
    MODULE_PHOTO = 'photo'
    MODULE_SETTINGS = 'settings'
    MODULE_CHOICES = [
        (MODULE_FINANCE, 'บัญชีห้อง'),
        (MODULE_WAITLIST, 'ตารางว่าที่'),
        (MODULE_DUTY, 'เวรประจำวัน'),
        (MODULE_GROUPS, 'กลุ่มงาน'),
        (MODULE_PHOTO, 'ตรวจสอบรูปภาพ'),
        (MODULE_SETTINGS, 'ตั้งค่าห้อง'),
    ]

    academic_year = models.CharField('ปีการศึกษา', max_length=20, default='2569', db_index=True)
    room_code = models.CharField('รหัสห้อง', max_length=20, db_index=True)
    module = models.CharField('หมวดงาน', max_length=30, choices=MODULE_CHOICES, db_index=True)
    action = models.CharField('การดำเนินการ', max_length=60)
    summary = models.CharField('สรุปรายการ', max_length=300)
    detail = models.TextField('รายละเอียดเพิ่มเติม', blank=True, default='')
    actor = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    created_at = models.DateTimeField('เวลาที่บันทึก', auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['-created_at', '-id']
        verbose_name = 'ประวัติการแก้ไขห้องของฉัน'
        verbose_name_plural = 'ประวัติการแก้ไขห้องของฉัน'


class HomeroomPhotoSubmission(models.Model):
    STATUS_REJECTED = 'rejected'
    STATUS_APPROVED = 'approved_override'
    STATUS_DISMISSED = 'dismissed'
    STATUS_CHOICES = [
        (STATUS_REJECTED, 'รอครูตรวจสอบ'),
        (STATUS_APPROVED, 'ครูอนุมัติแล้ว'),
        (STATUS_DISMISSED, 'ปิดรายการแล้ว'),
    ]

    academic_year = models.CharField('ปีการศึกษา', max_length=20, default='2569', db_index=True)
    room_code = models.CharField('รหัสห้อง', max_length=20, db_index=True)
    student = models.ForeignKey(User, on_delete=models.CASCADE, related_name='homeroom_photo_submissions')
    original_image = models.ImageField('รูปต้นฉบับที่อัปโหลด', upload_to='homeroom_photo_review/')
    status = models.CharField('สถานะ', max_length=30, choices=STATUS_CHOICES, default=STATUS_REJECTED, db_index=True)
    reason = models.CharField('เหตุผลจากระบบตรวจรูป', max_length=500, blank=True, default='')
    reviewed_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    reviewed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at', '-id']
        verbose_name = 'คิวตรวจสอบรูปนักเรียน (ห้องของฉัน)'
        verbose_name_plural = 'คิวตรวจสอบรูปนักเรียน (ห้องของฉัน)'


class HomeroomAnnouncement(models.Model):
    BADGE_PRIMARY = 'primary'
    BADGE_WARNING = 'warning'
    BADGE_DANGER = 'danger'
    BADGE_SUCCESS = 'success'
    BADGE_CHOICES = [
        (BADGE_PRIMARY, 'ประกาศทั่วไป'),
        (BADGE_WARNING, 'สำคัญ'),
        (BADGE_DANGER, 'ด่วนมาก'),
        (BADGE_SUCCESS, 'แจ้งเพื่อทราบ'),
    ]

    academic_year = models.CharField('ปีการศึกษา', max_length=20, default='2569', db_index=True)
    room_code = models.CharField('รหัสห้อง', max_length=20, db_index=True)
    title = models.CharField('หัวข้อประกาศ', max_length=200)
    body = models.TextField('รายละเอียดประกาศ', blank=True, default='')
    badge_color = models.CharField('ระดับความสำคัญ', max_length=20, choices=BADGE_CHOICES, default=BADGE_PRIMARY)
    is_pinned = models.BooleanField('ปักหมุดด้านบน', default=True, db_index=True)
    is_active = models.BooleanField('เปิดแสดงผล', default=True, db_index=True)
    expires_at = models.DateField('แสดงถึงวันที่', null=True, blank=True)
    created_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    created_at = models.DateTimeField('วันที่ประกาศ', auto_now_add=True)

    class Meta:
        ordering = ['-is_pinned', '-created_at', '-id']
        verbose_name = 'ประกาศประจำห้อง (ห้องของฉัน)'
        verbose_name_plural = 'ประกาศประจำห้อง (ห้องของฉัน)'

    def __str__(self):
        return f'{self.room_code}: {self.title}'


class HomeroomGradeConfig(models.Model):
    academic_year = models.CharField('ปีการศึกษา', max_length=20, default='2569', db_index=True)
    room_code = models.CharField('รหัสห้อง', max_length=20, db_index=True)
    term1_input_open = models.BooleanField('เปิดให้นักเรียนกรอกคะแนน ภาคเรียนที่ 1', default=True)
    term2_input_open = models.BooleanField('เปิดให้นักเรียนกรอกคะแนน ภาคเรียนที่ 2', default=False)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = [('academic_year', 'room_code')]
        verbose_name = 'ตั้งค่ากรอกคะแนนผลการเรียน (ห้องของฉัน)'
        verbose_name_plural = 'ตั้งค่ากรอกคะแนนผลการเรียน (ห้องของฉัน)'


class HomeroomGradeSubject(models.Model):
    SEMESTER_1 = '1'
    SEMESTER_2 = '2'
    SEMESTER_CHOICES = [
        (SEMESTER_1, 'ภาคเรียนที่ 1'),
        (SEMESTER_2, 'ภาคเรียนที่ 2'),
    ]

    academic_year = models.CharField('ปีการศึกษา', max_length=20, default='2569', db_index=True)
    room_code = models.CharField('รหัสห้อง', max_length=20, db_index=True)
    semester = models.CharField('ภาคเรียน', max_length=5, choices=SEMESTER_CHOICES, default=SEMESTER_1, db_index=True)
    order_no = models.PositiveSmallIntegerField('ลำดับวิชา', default=1)
    subject_code = models.CharField('รหัสวิชา', max_length=30, blank=True, default='')
    name = models.CharField('ชื่อรายวิชา', max_length=150)
    credits = models.DecimalField('หน่วยกิต', max_digits=4, decimal_places=2, default=1.00)
    pre_midterm_max = models.FloatField('คะแนนเก็บก่อนกลางภาค', default=20.0)
    midterm_max = models.FloatField('สอบกลางภาค', default=20.0)
    post_midterm_max = models.FloatField('คะแนนเก็บหลังกลางภาค', default=30.0)
    final_max = models.FloatField('สอบปลายภาค', default=30.0)
    is_active = models.BooleanField('เปิดใช้งาน', default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['semester', 'order_no', 'id']
        verbose_name = 'รายวิชาผลการเรียน (ห้องของฉัน)'
        verbose_name_plural = 'รายวิชาผลการเรียน (ห้องของฉัน)'

    def __str__(self):
        return f'{self.room_code} (เทอม {self.semester}): {self.name}'

    @property
    def total_max(self):
        return (self.pre_midterm_max or 0) + (self.midterm_max or 0) + (self.post_midterm_max or 0) + (self.final_max or 0)


class HomeroomStudentSubjectScore(models.Model):
    subject = models.ForeignKey(HomeroomGradeSubject, on_delete=models.CASCADE, related_name='student_scores')
    student = models.ForeignKey(User, on_delete=models.CASCADE, related_name='homeroom_subject_scores')
    pre_midterm_score = models.FloatField('คะแนนเก็บก่อนกลางภาค', null=True, blank=True)
    midterm_score = models.FloatField('สอบกลางภาค', null=True, blank=True)
    post_midterm_score = models.FloatField('คะแนนเก็บหลังกลางภาค (คาดการณ์/จริง)', null=True, blank=True)
    final_score = models.FloatField('สอบปลายภาค (คาดการณ์/จริง)', null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = [('subject', 'student')]
        ordering = ['student__class_number', 'student__student_id']
        verbose_name = 'คะแนนรายวิชาของนักเรียน (ห้องของฉัน)'
        verbose_name_plural = 'คะแนนรายวิชาของนักเรียน (ห้องของฉัน)'


class HomeroomStudentTermGPA(models.Model):
    academic_year = models.CharField('ปีการศึกษา', max_length=20, default='2569', db_index=True)
    room_code = models.CharField('รหัสห้อง', max_length=20, db_index=True)
    student = models.ForeignKey(User, on_delete=models.CASCADE, related_name='homeroom_term_gpas')
    semester = models.CharField('ภาคเรียน', max_length=5, choices=HomeroomGradeSubject.SEMESTER_CHOICES, db_index=True)
    gpa = models.DecimalField('เกรดเฉลี่ย (GPA)', max_digits=4, decimal_places=2)
    note = models.CharField('หมายเหตุ', max_length=200, blank=True, default='')
    updated_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = [('academic_year', 'room_code', 'student', 'semester')]
        ordering = ['semester', 'student__class_number', 'student__student_id']
        verbose_name = 'เกรดเฉลี่ยรายภาคเรียน (ห้องของฉัน)'
        verbose_name_plural = 'เกรดเฉลี่ยรายภาคเรียน (ห้องของฉัน)'


class HomeroomPersonalityConfig(models.Model):
    academic_year = models.CharField('ปีการศึกษา', max_length=20, default='2569', db_index=True)
    room_code = models.CharField('รหัสห้อง', max_length=20, db_index=True)
    is_open = models.BooleanField('เปิดให้นักเรียนทำแบบวิเคราะห์ลักษณะ', default=True)
    allow_retake = models.BooleanField('อนุญาตให้นักเรียนทำซ้ำ/ปรับปรุงคำตอบได้', default=True)
    show_result_to_student = models.BooleanField('แสดงผลวิเคราะห์ให้นักเรียนเห็นทันทีหลังส่ง', default=True)
    instructions = models.TextField('คำชี้แจงเพิ่มเติม', blank=True, default='')
    custom_questions_json = models.TextField('คำถามที่ปรับแต่ง (JSON)', blank=True, default='[]')
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = [('academic_year', 'room_code')]
        verbose_name = 'ตั้งค่าแบบวิเคราะห์ลักษณะ (ห้องของฉัน)'
        verbose_name_plural = 'ตั้งค่าแบบวิเคราะห์ลักษณะ (ห้องของฉัน)'

    def __str__(self):
        return f'{self.room_code} ({self.academic_year})'


class HomeroomPersonalityResponse(models.Model):
    academic_year = models.CharField('ปีการศึกษา', max_length=20, default='2569', db_index=True)
    room_code = models.CharField('รหัสห้อง', max_length=20, db_index=True)
    student = models.ForeignKey(User, on_delete=models.CASCADE, related_name='homeroom_personality_responses')
    answers_json = models.TextField('คำตอบ 44 ข้อ (JSON)', default='{}')
    result_json = models.TextField('ผลวิเคราะห์ลักษณะ (JSON)', default='{}')
    big5_o = models.FloatField('Openness (O)', default=0.0)
    big5_c = models.FloatField('Conscientiousness (C)', default=0.0)
    big5_e = models.FloatField('Extraversion (E)', default=0.0)
    big5_a = models.FloatField('Agreeableness (A)', default=0.0)
    big5_n = models.FloatField('Neuroticism (N)', default=0.0)
    mbti_type = models.CharField('รหัส MBTI', max_length=8, blank=True, default='', db_index=True)
    grit_ci = models.FloatField('Consistency of Interest (CI)', default=0.0)
    grit_pe = models.FloatField('Perseverance of Effort (PE)', default=0.0)
    grit_score = models.FloatField('คะแนน Grit รวม', default=0.0)
    completed_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = [('academic_year', 'room_code', 'student')]
        ordering = ['student__class_number', 'student__student_id']
        verbose_name = 'ผลวิเคราะห์ลักษณะ 44 ข้อ (ห้องของฉัน)'
        verbose_name_plural = 'ผลวิเคราะห์ลักษณะ 44 ข้อ (ห้องของฉัน)'

    def __str__(self):
        return f'{self.student.student_id}: {self.mbti_type or "-"} (Grit {self.grit_score:.2f})'

    def get_answers_dict(self):
        try:
            d = json.loads(self.answers_json or '{}')
            return d if isinstance(d, dict) else {}
        except Exception:
            return {}

    def get_result_dict(self):
        try:
            d = json.loads(self.result_json or '{}')
            return d if isinstance(d, dict) else {}
        except Exception:
            return {}


