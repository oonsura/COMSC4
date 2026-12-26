"""Shared view helpers and constants for Homeroom views."""
import json
import re
from functools import wraps

from django.contrib import messages
from django.shortcuts import redirect
from django.utils import timezone

from ..models import (
    HomeroomAdvisor,
    HomeroomAuditLog,
    HomeroomHolidayType,
    HomeroomPositionHolder,
    HomeroomProfileField,
    HomeroomStudentProfile,
    HomeroomWaitlistDuty,
    HomeroomWaitlistEntry,
    SystemSetting,
)
from ..services import get_active_students_qs, get_current_academic_year


THAI_MONTHS = [
    '', 'มกราคม', 'กุมภาพันธ์', 'มีนาคม', 'เมษายน', 'พฤษภาคม', 'มิถุนายน',
    'กรกฎาคม', 'สิงหาคม', 'กันยายน', 'ตุลาคม', 'พฤศจิกายน', 'ธันวาคม',
]


def _teacher_required(view_func):
    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect('core:login')
        if not request.user.is_teacher_role:
            messages.error(request, 'เฉพาะผู้ดูแลระบบหรือครูผู้สอนเท่านั้น')
            return redirect('core:student_dashboard')
        return view_func(request, *args, **kwargs)
    return _wrapped


def _homeroom_student_required(view_func):
    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect('core:login')
        if request.user.is_teacher_role:
            return redirect('core:homeroom_dashboard')
        setting = SystemSetting.get()
        if not setting.is_homeroom_student(request.user):
            messages.error(request, 'เมนู "ห้องของฉัน" เปิดใช้งานเฉพาะนักเรียนในชั้น/ห้องประจำชั้นที่ตั้งค่าไว้เท่านั้น')
            return redirect('core:student_dashboard')
        return view_func(request, *args, **kwargs)
    return _wrapped


_M_ROOM_OPTIONS = [str(i) for i in range(1, 15)] + ['เด็กใหม่']


STANDARD_HOMEROOM_PROFILE_FIELDS = [
    # หมวด 1: ข้อมูลส่วนตัวและสุขภาพ (14 หัวข้อ)
    (1, 'หมวด 1: ข้อมูลส่วนตัวและสุขภาพ', 'nickname', 'ชื่อเล่น', HomeroomProfileField.TYPE_TEXT, [], 'เช่น ลีโอ, เหมือง', True, ['ชื่อเล่น']),
    (2, 'หมวด 1: ข้อมูลส่วนตัวและสุขภาพ', 'phone', 'เบอร์โทร (รูปแบบ 099-999-9999)', HomeroomProfileField.TYPE_TEXT, [], '099-999-9999', True, ['เบอร์โทร (รูปแบบการกรอก', 'เบอร์โทรศัพท์นักเรียน', 'เบอร์โทร']),
    (3, 'หมวด 1: ข้อมูลส่วนตัวและสุขภาพ', 'height_cm', 'ส่วนสูง (ซม.)', HomeroomProfileField.TYPE_TEXT, [], 'เช่น 170', True, ['ส่วนสูง']),
    (4, 'หมวด 1: ข้อมูลส่วนตัวและสุขภาพ', 'weight_kg', 'น้ำหนัก (กก.)', HomeroomProfileField.TYPE_TEXT, [], 'เช่น 55', True, ['น้ำหนัก']),
    (5, 'หมวด 1: ข้อมูลส่วนตัวและสุขภาพ', 'national_id', 'เลขบัตรประชาชน 13 หลัก (1-4444-55555-22-1)', HomeroomProfileField.TYPE_TEXT, [], '1-4444-55555-22-1', True, ['เลขบัตรประชาชน']),
    (6, 'หมวด 1: ข้อมูลส่วนตัวและสุขภาพ', 'birth_date', 'วันเกิด (ปี ค.ศ. เช่น 2011-04-11)', HomeroomProfileField.TYPE_TEXT, [], 'YYYY-MM-DD เช่น 2011-04-11', True, ['วันเกิด']),
    (7, 'หมวด 1: ข้อมูลส่วนตัวและสุขภาพ', 'height_weight', 'ส่วนสูง(cm.) / น้ำหนัก(kg.) (เช่น 178/58)', HomeroomProfileField.TYPE_TEXT, [], '178/58', False, ['ส่วนสูง(cm.) / น้ำหนัก']),
    (8, 'หมวด 1: ข้อมูลส่วนตัวและสุขภาพ', 'chronic_disease', 'โรคประจำตัว (ไม่มีให้ใส่ -)', HomeroomProfileField.TYPE_TEXT, [], 'ไม่มีให้ใส่ -', True, ['โรคประจำตัว']),
    (9, 'หมวด 1: ข้อมูลส่วนตัวและสุขภาพ', 'food_allergy', 'แพ้อาหาร (ไม่มีให้ใส่ -)', HomeroomProfileField.TYPE_TEXT, [], 'ไม่มีให้ใส่ -', True, ['แพ้อาหาร']),
    (10, 'หมวด 1: ข้อมูลส่วนตัวและสุขภาพ', 'line_id', 'LINE ID ที่แสดงในกลุ่ม', HomeroomProfileField.TYPE_TEXT, [], 'LINE ID ที่ใช้ในกลุ่มห้อง', True, ['LINE ID']),
    (11, 'หมวด 1: ข้อมูลส่วนตัวและสุขภาพ', 'current_address', 'ที่อยู่ปัจจุบัน (แขวง เขต จังหวัด)', HomeroomProfileField.TYPE_TEXTAREA, [], 'แขวง เขต จังหวัด', True, ['ที่อยู่ปัจจุบัน']),
    (12, 'หมวด 1: ข้อมูลส่วนตัวและสุขภาพ', 'hometown_province', 'จังหวัดบ้านเกิด', HomeroomProfileField.TYPE_TEXT, [], 'เช่น กรุงเทพมหานคร', True, ['จังหวัดบ้านเกิด']),
    (13, 'หมวด 1: ข้อมูลส่วนตัวและสุขภาพ', 'hometown_other_province', 'เฉพาะอื่นๆ ระบุจังหวัด', HomeroomProfileField.TYPE_TEXT, [], 'ระบุถ้ามี หรือเว้นว่าง', False, ['เฉพาะอื่นๆ ระบุจังหวัด']),
    (14, 'หมวด 1: ข้อมูลส่วนตัวและสุขภาพ', 'religion', 'ศาสนา', HomeroomProfileField.TYPE_SELECT, ['พุทธ', 'อิสลาม', 'คริสต์', 'อื่นๆ'], '', True, ['ศาสนา']),
    # หมวด 2: ประวัติการเรียน ม.ต้น และแผนการเรียน (6 หัวข้อ)
    (15, 'หมวด 2: ประวัติการเรียน ม.ต้น และแผนการเรียน', 'm1_room', 'ระดับ ม.1 อยู่ห้อง', HomeroomProfileField.TYPE_SELECT, _M_ROOM_OPTIONS, '', True, ['ระดับ ม.1']),
    (16, 'หมวด 2: ประวัติการเรียน ม.ต้น และแผนการเรียน', 'm2_room', 'ระดับ ม.2 อยู่ห้อง', HomeroomProfileField.TYPE_SELECT, _M_ROOM_OPTIONS, '', True, ['ระดับ ม.2']),
    (17, 'หมวด 2: ประวัติการเรียน ม.ต้น และแผนการเรียน', 'm3_room', 'ระดับ ม.3 อยู่ห้อง', HomeroomProfileField.TYPE_SELECT, _M_ROOM_OPTIONS, '', True, ['ระดับ ม.3']),
    (18, 'หมวด 2: ประวัติการเรียน ม.ต้น และแผนการเรียน', 'm_ton_gpax', 'เกรดเฉลี่ยรวม ม.ต้น (6 ภาคเรียน)', HomeroomProfileField.TYPE_TEXT, [], 'เช่น 3.75', True, ['เกรดเฉลี่ยรวม']),
    (19, 'หมวด 2: ประวัติการเรียน ม.ต้น และแผนการเรียน', 'prev_school', 'ชื่อโรงเรียนเดิมและจังหวัด (เด็กเก่า กรอก -)', HomeroomProfileField.TYPE_TEXT, [], 'เด็กเก่า กรอก -', True, ['ชื่อโรงเรียนเดิม', 'เด็กใหม่กรอก']),
    (20, 'หมวด 2: ประวัติการเรียน ม.ต้น และแผนการเรียน', 'study_plan', 'แผนการเรียน ที่ต้องการเลือก', HomeroomProfileField.TYPE_SELECT, ['แพทย์', 'วิศวะ', 'สถาปัตย์', 'เทคโนโลยี', 'อื่นๆ'], '', True, ['แผนการเรียน']),
    # หมวด 3: ข้อมูลบิดา มารดา และผู้ปกครอง (12 หัวข้อ)
    (21, 'หมวด 3: ข้อมูลบิดา มารดา และผู้ปกครอง', 'father_name', 'บิดา (ชื่อ นามสกุล กรอกคำนำหน้าด้วย)', HomeroomProfileField.TYPE_TEXT, [], 'เช่น นายสมชาย ใจดี', True, ['บิดา (ชื่อ นามสกุล']),
    (22, 'หมวด 3: ข้อมูลบิดา มารดา และผู้ปกครอง', 'father_phone', 'เบอร์โทร บิดา (ไม่มีให้ใส่ -)', HomeroomProfileField.TYPE_TEXT, [], '099-999-9999 หรือ -', True, ['เบอร์โทร บิดา']),
    (23, 'หมวด 3: ข้อมูลบิดา มารดา และผู้ปกครอง', 'father_occupation', 'บิดา (อาชีพ) (ไม่มีให้ใส่ -)', HomeroomProfileField.TYPE_TEXT, [], 'อาชีพ หรือ -', True, ['บิดา (อาชีพ)']),
    (24, 'หมวด 3: ข้อมูลบิดา มารดา และผู้ปกครอง', 'father_award', 'บิดาเคยได้รับผู้ปกครองดีเด่น / ตัวอย่าง', HomeroomProfileField.TYPE_SELECT, ['ไม่เคยได้รับ', 'เคยได้รับ ผู้ปกครองดีเด่น', 'เคยได้รับ ผู้ปกครองตัวอย่าง'], '', True, ['บิดาเคยได้รับ']),
    (25, 'หมวด 3: ข้อมูลบิดา มารดา และผู้ปกครอง', 'mother_name', 'มารดา (ชื่อ นามสกุล กรอกคำนำหน้าด้วย)', HomeroomProfileField.TYPE_TEXT, [], 'เช่น นางสมหญิง ใจดี', True, ['มารดา (ชื่อ นามสกุล']),
    (26, 'หมวด 3: ข้อมูลบิดา มารดา และผู้ปกครอง', 'mother_phone', 'เบอร์โทร มารดา (ไม่มีให้ใส่ -)', HomeroomProfileField.TYPE_TEXT, [], '099-999-9999 หรือ -', True, ['เบอร์โทร มารดา']),
    (27, 'หมวด 3: ข้อมูลบิดา มารดา และผู้ปกครอง', 'mother_occupation', 'มารดา (อาชีพ) (ไม่มีให้ใส่ -)', HomeroomProfileField.TYPE_TEXT, [], 'อาชีพ หรือ -', True, ['มารดา (อาชีพ)']),
    (28, 'หมวด 3: ข้อมูลบิดา มารดา และผู้ปกครอง', 'mother_award', 'มารดาเคยได้รับผู้ปกครองดีเด่น / ตัวอย่าง', HomeroomProfileField.TYPE_SELECT, ['ไม่เคยได้รับ', 'เคยได้รับ ผู้ปกครองดีเด่น', 'เคยได้รับ ผู้ปกครองตัวอย่าง'], '', True, ['มารดาเคยได้รับ']),
    (29, 'หมวด 3: ข้อมูลบิดา มารดา และผู้ปกครอง', 'guardian_who', 'ผู้ปกครอง คือ', HomeroomProfileField.TYPE_TEXT, [], 'เช่น คุณพ่อ, คุณแม่, คุณย่า', True, ['ผู้ปกครอง คือ']),
    (30, 'หมวด 3: ข้อมูลบิดา มารดา และผู้ปกครอง', 'guardian_other_info', 'ข้อมูลผู้ปกครองเพิ่มเติม (ถ้าเป็นบิดาหรือมารดา ให้ใส่ -)', HomeroomProfileField.TYPE_TEXT, [], 'ถ้าเป็นบิดาหรือมารดา ให้ใส่ -', True, ['ถ้าผู้ปกครองเป็นบิดา', 'ข้อมูลผู้ปกครองเพิ่มเติม']),
    (31, 'หมวด 3: ข้อมูลบิดา มารดา และผู้ปกครอง', 'living_with', 'พักอาศัยกับ', HomeroomProfileField.TYPE_SELECT, ['บิดา มารดา', 'บิดา', 'มารดา', 'พี่น้อง', 'ครอบครัวใหญ่', 'วัด', 'อื่นๆ'], '', True, ['พักอาศัยกับ']),
    (32, 'หมวด 3: ข้อมูลบิดา มารดา และผู้ปกครอง', 'parents_status', 'สถานะภาพบิดา มารดา', HomeroomProfileField.TYPE_SELECT, ['ปกติ', 'แยกกันอยู่', 'หย่าร้าง', 'บิดาเลี้ยงเดี่ยว / มารดาเลี้ยงเดี่ยว', 'อื่นๆ'], '', True, ['สถานะภาพบิดา']),
    # หมวด 4: ทุนการศึกษา และ รด. (2 หัวข้อ)
    (33, 'หมวด 4: ทุนการศึกษา และ รด.', 'scholarship_request', 'ต้องการขอทุนการศึกษา (ไม่ต้องการพิมพ์ "-" ต้องการระบุเหตุผล)', HomeroomProfileField.TYPE_TEXTAREA, [], 'ไม่ต้องการใส่ - / ต้องการโปรดระบุเหตุผล', True, ['ต้องการขอทุนการศึกษา']),
    (34, 'หมวด 4: ทุนการศึกษา และ รด.', 'rd_military', 'ต้องการเรียน รด. (นักศึกษาวิชาทหาร)', HomeroomProfileField.TYPE_SELECT, ['เรียน', 'ไม่เรียน'], '', True, ['ต้องการเรียน รด.']),
    # หมวด 5: ความสามารถพิเศษและทักษะ (11 หัวข้อ)
    (35, 'หมวด 5: ความสามารถพิเศษและทักษะ', 'talent_music', 'ด้านดนตรี', HomeroomProfileField.TYPE_TEXT, [], 'ระบุความสามารถ หรือ -', True, ['ด้านดนตรี']),
    (36, 'หมวด 5: ความสามารถพิเศษและทักษะ', 'talent_art', 'ด้านศิลปะ', HomeroomProfileField.TYPE_TEXT, [], 'ระบุความสามารถ หรือ -', True, ['ด้านศิลปะ']),
    (37, 'หมวด 5: ความสามารถพิเศษและทักษะ', 'talent_sport', 'ด้านกีฬา', HomeroomProfileField.TYPE_TEXT, [], 'ระบุความสามารถ หรือ -', True, ['ด้านกีฬา']),
    (38, 'หมวด 5: ความสามารถพิเศษและทักษะ', 'want_football', 'อยากลงเล่น ฟุตบอล/ฟุตซอล ห้อง', HomeroomProfileField.TYPE_SELECT, ['อยากลงเล่น', 'ไม่ลงครับ'], '', True, ['อยากลงเล่น ฟุตบอล']),
    (39, 'หมวด 5: ความสามารถพิเศษและทักษะ', 'talent_language', 'ด้านภาษา', HomeroomProfileField.TYPE_TEXT, [], 'ระบุความสามารถ หรือ -', True, ['ด้านภาษา']),
    (40, 'หมวด 5: ความสามารถพิเศษและทักษะ', 'skill_photo_edit', 'โปรแกรมตบแต่งรูปภาพ', HomeroomProfileField.TYPE_TEXT, [], 'ระดับความถนัด หรือ -', True, ['โปรแกรมตบแต่งรูปภาพ']),
    (41, 'หมวด 5: ความสามารถพิเศษและทักษะ', 'skill_video_edit', 'โปรแกรมตัดต่อวีดีโอ', HomeroomProfileField.TYPE_TEXT, [], 'ระดับความถนัด หรือ -', True, ['โปรแกรมตัดต่อวีดีโอ']),
    (42, 'หมวด 5: ความสามารถพิเศษและทักษะ', 'skill_programming', 'การเขียนโปรแกรม', HomeroomProfileField.TYPE_TEXT, [], 'ระดับความถนัด หรือ -', True, ['การเขียนโปรแกรม']),
    (43, 'หมวด 5: ความสามารถพิเศษและทักษะ', 'skill_other_software', 'โปรแกรมอื่นๆ ระบุ', HomeroomProfileField.TYPE_TEXT, [], 'ระบุโปรแกรม หรือ -', True, ['โปรแกรมอื่นๆ ระบุ']),
    (44, 'หมวด 5: ความสามารถพิเศษและทักษะ', 'talent_esport', 'ด้านเกม/E-Sport', HomeroomProfileField.TYPE_TEXT, [], 'เกมที่ถนัด หรือ -', True, ['ด้านเกม/E-Sport']),
    (45, 'หมวด 5: ความสามารถพิเศษและทักษะ', 'talent_other', 'ความสามารถด้านอื่นๆ ระบุ', HomeroomProfileField.TYPE_TEXT, [], 'ระบุเพิ่มเติม หรือ -', True, ['ความสามารถด้านอื่นๆ']),
    # หมวด 6: เป้าหมายการเรียน ระเบียบ และบทบาทในห้องเรียน (5 หัวข้อ)
    (46, 'หมวด 6: เป้าหมายการเรียน ระเบียบ และบทบาทในห้องเรียน', 'reason_sci_math', 'เหตุผลของการเลือกเรียนสายวิทย์-คณิต', HomeroomProfileField.TYPE_TEXT, [], 'เหตุผลในการเลือกสายการเรียน', True, ['เหตุผลของการเลือกเรียน']),
    (47, 'หมวด 6: เป้าหมายการเรียน ระเบียบ และบทบาทในห้องเรียน', 'target_faculty', 'คณะที่ต้องการไปศึกษาต่อ', HomeroomProfileField.TYPE_TEXT, [], 'คณะ/สาขาเป้าหมาย', True, ['คณะที่ต้องการไปศึกษาต่อ']),
    (48, 'หมวด 6: เป้าหมายการเรียน ระเบียบ และบทบาทในห้องเรียน', 'm_ton_discipline', 'ระดับ ม.ต้น นักเรียนเคยทำความผิดระเบียบโรงเรียนอะไรมาบ้าง', HomeroomProfileField.TYPE_TEXTAREA, [], 'ไม่มีให้ใส่ -', True, ['ระดับ ม.ต้น นักเรียนเคยทำความผิด']),
    (49, 'หมวด 6: เป้าหมายการเรียน ระเบียบ และบทบาทในห้องเรียน', 'class_positions', 'ตำแหน่งงาน ในห้อง เลือก 3 ตำแหน่งขึ้นไป', HomeroomProfileField.TYPE_CHECKBOX, [
        'หัวหน้าห้อง', 'รองหัวหน้าห้อง', 'ผู้ดูแลสมุดการเข้าสอนของครู(เล่มน้ำตาล)',
        'ผู้เช็คชื่อตอนเช้า ตอนเข้าแถว', 'ปกติ - รอรับคำสั่งจากหัวหน้า',
        'ทีมรายงานไลน์กลุ่ม', 'เหรัญญิกห้อง', 'หัวหน้ากลุ่มวิชาการ',
    ], '', True, ['ตำแหน่งงาน ในห้อง']),
    (50, 'หมวด 6: เป้าหมายการเรียน ระเบียบ และบทบาทในห้องเรียน', 'integrated_project_exp', 'จาก 3 ปี ที่ผ่านมา เคยทำบูรณาการ งานใด เลือกได้มากกว่า 1 รายการ', HomeroomProfileField.TYPE_CHECKBOX, [
        'ทำเล่มบูรณาการ', 'ทำไวนิล', 'ทำหน้าปกเล่ม', 'หาข้อมูลให้เพื่อน',
        'ช่วยเพื่อนบ้าง ตามเพื่อนสั่ง', 'ช่วยคิด เสนอ ช่วยงานเท่าที่ทำได้',
        'สร้างนวัตกรรม', 'ขายของ', 'ไม่เคยทำ เป็นเด็กใหม่',
    ], '', True, ['จาก 3 ปี ที่ผ่านมา เคยทำบูรณาการ']),
]


_LEGACY_PLACEHOLDER_KEYS = {'parent_name', 'parent_phone', 'address', 'health_note', 'hobby_talent'}


def _clean_csv_cell(val):
    s = str(val or '')
    for ch in ('\ufeff', '\u200b', '\u200c', '\u200d'):
        s = s.replace(ch, '')
    return s.strip()


def seed_standard_homeroom_profile_fields(replace_legacy_defaults=False):
    """สร้างหรืออัปเดตหัวข้อรายละเอียดส่วนตัวมาตรฐาน 50 หัวข้อ (6 หมวด)"""
    if replace_legacy_defaults:
        HomeroomProfileField.objects.filter(field_key__in=_LEGACY_PLACEHOLDER_KEYS).delete()
    for order_no, sec, fkey, lbl, ftype, opts, ph, req_flag, _ in STANDARD_HOMEROOM_PROFILE_FIELDS:
        HomeroomProfileField.objects.update_or_create(
            field_key=fkey,
            defaults={
                'order_no': order_no,
                'section_name': sec,
                'label': lbl,
                'field_type': ftype,
                'options_json': json.dumps(opts, ensure_ascii=False),
                'placeholder': ph,
                'is_required': req_flag,
                'is_active': True,
            },
        )


def ensure_homeroom_defaults():
    """สร้างค่าเริ่มต้นของระบบห้องของฉัน (ประเภทวันหยุด หน้าที่ในว่าที่ และแบบกรอกรายละเอียดส่วนตัว 50 หัวข้อ)"""
    default_holidays = [
        ('สอบกลางภาค', '#ef4444', '#fee2e2'),
        ('สอบปลายภาค', '#dc2626', '#fecaca'),
        ('หยุด', '#64748b', '#e2e8f0'),
        ('เรียนรด.', '#16a34a', '#dcfce7'),
    ]
    for idx, (name, color_hex, bg_hex) in enumerate(default_holidays, start=1):
        HomeroomHolidayType.objects.get_or_create(
            name=name,
            defaults={'order_no': idx, 'color_hex': color_hex, 'bg_color_hex': bg_hex, 'is_default': True},
        )

    if not HomeroomWaitlistDuty.objects.exists():
        default_duties = [
            ('ทำความสะอาดห้องเรียน', 'กวาด-ถูพื้น และจัดโต๊ะเก้าอี้ให้เรียบร้อย'),
            ('จัดเตรียมเอกสารและสื่อ', 'ช่วยครูแจกเอกสารและเตรียมสื่อการเรียน'),
            ('ดูแลความเรียบร้อยหน้าห้อง', 'ตรวจความสะอาดหน้าห้องและปิดไฟ-แอร์หลังเลิกเรียน'),
            ('ลบกระดานและจัดระเบียบ', 'ดูแลความสะอาดกระดานและอุปกรณ์หน้าชั้น'),
            ('ช่วยงานครูประจำชั้น', 'ช่วยบันทึกและติดตามงานตามที่ครูมอบหมาย'),
        ]
        for idx, (name, desc) in enumerate(default_duties, start=1):
            HomeroomWaitlistDuty.objects.create(order_no=idx, name=name, description=desc, is_active=True)

    if not HomeroomProfileField.objects.exists():
        seed_standard_homeroom_profile_fields()


def get_homeroom_context_base():
    """คืน (setting, cur_yr, homeroom_cls, homeroom_code, students_list)"""
    ensure_homeroom_defaults()
    setting = SystemSetting.get()
    cur_yr = get_current_academic_year()
    hr_code = setting.get_homeroom_code()
    hr_cls = setting.get_homeroom_classroom()
    if hr_code:
        students = list(
            get_active_students_qs(cur_yr, room_code=hr_code)
            .select_related('classroom', 'homeroom_profile')
            .order_by('class_number', 'student_id')
        )
    else:
        students = []
    return setting, cur_yr, hr_cls, hr_code, students


def add_students_to_waitlist(
    students_iter,
    reason,
    source_type,
    room_code,
    academic_year,
    actor=None,
    source_ref='',
):
    """เพิ่มนักเรียนเข้าตารางว่าที่ พร้อมเก็บเหตุผล (ไม่ซ้ำกรณีแหล่งที่มาเดียวกันที่ยังไม่เคลียร์)"""
    clean_reason = (reason or '').strip()[:300] or 'ครูประจำชั้นเพิ่มเข้าว่าที่'
    added = 0
    for st in students_iter:
        if not st:
            continue
        if source_ref:
            exists = HomeroomWaitlistEntry.objects.filter(
                academic_year=academic_year,
                room_code=room_code,
                student=st,
                source_type=source_type,
                source_ref=source_ref,
                is_resolved=False,
            ).exists()
            if exists:
                continue
        HomeroomWaitlistEntry.objects.create(
            academic_year=academic_year,
            room_code=room_code,
            student=st,
            reason=clean_reason,
            source_type=source_type,
            source_ref=source_ref[:120],
            created_by=actor,
        )
        added += 1
    return added


def get_homeroom_positions_summary(academic_year, room_code):
    """คืนรายการหน้าที่/ตำแหน่งทั้งหมดพร้อมผู้ดำรงตำแหน่งล่าสุดในปัจจุบัน"""
    duties = list(HomeroomWaitlistDuty.objects.filter(is_active=True).order_by('order_no', 'id'))
    holders_by_duty = {}
    if room_code:
        for h in (
            HomeroomPositionHolder.objects.filter(
                academic_year=academic_year,
                room_code=room_code,
                is_active=True,
            )
            .select_related('student', 'student__homeroom_profile', 'duty')
            .order_by('assigned_at', 'id')
        ):
            holders_by_duty.setdefault(h.duty_id, []).append(h)
    return [{'duty': d, 'holders': holders_by_duty.get(d.id, [])} for d in duties]


def _parse_year_month(request):
    today = timezone.localdate()
    try:
        yr = int(request.GET.get('year') or request.POST.get('year') or today.year)
        if not (2020 <= yr <= 2100):
            yr = today.year
    except (TypeError, ValueError):
        yr = today.year
    try:
        mo = int(request.GET.get('month') or request.POST.get('month') or today.month)
        if not (1 <= mo <= 12):
            mo = today.month
    except (TypeError, ValueError):
        mo = today.month
    return yr, mo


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


def _get_student_profiles_and_fields(students):
    active_fields = list(HomeroomProfileField.objects.filter(is_active=True).order_by('order_no', 'id'))
    required_fields = [f for f in active_fields if f.is_required]
    prof_map = {}
    for st in students:
        prof = getattr(st, 'homeroom_profile', None)
        if not prof:
            prof, _ = HomeroomStudentProfile.objects.get_or_create(student=st)
        prof_map[st.id] = prof
    return active_fields, required_fields, prof_map


def _format_room_short(hr_cls, hr_code):
    name = (hr_cls.name or '').strip() if hr_cls else ''
    if name:
        return re.sub(r'^ม\.\s*', '', name)
    return (hr_code or '-').strip()


def _format_thai_phone(raw):
    s = str(raw or '').strip()
    if not s or s == '-':
        return '-'
    digits = re.sub(r'\D', '', s)
    if len(digits) == 10 and digits.startswith('0'):
        return f'{digits[:3]}-{digits[3:6]}-{digits[6:]}'
    if len(digits) == 9 and digits.startswith('0'):
        return f'{digits[:2]}-{digits[2:5]}-{digits[5:]}'
    return s


def _format_thai_short_date(d):
    if not d:
        return '-'
    return f'{d.day:02d}/{d.month:02d}/{d.year + 543}'


def _get_homeroom_advisors(cur_yr, hr_code, ensure_min_two=False):
    if not hr_code:
        return []
    advisors = list(HomeroomAdvisor.objects.filter(academic_year=cur_yr, room_code=hr_code).order_by('order_no', 'id'))
    if ensure_min_two and len(advisors) < 2:
        next_ord = (max((a.order_no for a in advisors), default=0)) + 1
        while len(advisors) < 2:
            advisors.append(
                HomeroomAdvisor.objects.create(academic_year=cur_yr, room_code=hr_code, order_no=next_ord)
            )
            next_ord += 1
    return advisors


def _format_advisors_line(advisors, fallback_text=''):
    parts = []
    for adv in (advisors or []):
        name = (adv.full_name or '').strip()
        phone = _format_thai_phone(adv.phone) if (adv.phone or '').strip() else ''
        office = (adv.office_room or '').strip()
        if not name and not phone and not office:
            continue
        meta = []
        if phone and phone != '-':
            meta.append(f'โทร {phone}')
        if office:
            meta.append(f'ห้องพัก {office}')
        if meta:
            parts.append(f'{name or "ครูที่ปรึกษา"} ({" · ".join(meta)})')
        else:
            parts.append(name)
    if parts:
        return '   |   '.join(parts)
    return (fallback_text or '').strip()
