from django.db import migrations


PHASE34_MODULES = {
    10: 'clang_if',
    11: 'clang_if_else',
    12: 'clang_if_elseif',
    13: 'clang_logic',
    14: 'clang_while',
    15: 'clang_do_while',
    16: 'clang_break_continue',
    17: 'clang_for',
    18: 'clang_nested',
}

PHASE34_DESCRIPTIONS = {
    10: 'กิจกรรมโต้ตอบ 3 ชุดสุ่ม (ชุด A/B/C ตามเลขที่): คำถามจากวิดีโอ + ทายเส้นทาง if / เติมตัวดำเนินการเปรียบเทียบ / ล่าบั๊ก if (ตอบผิดสุ่มโจทย์ใหม่)',
    11: 'กิจกรรมโต้ตอบ 3 ชุดสุ่ม (ชุด A/B/C ตามเลขที่): คำถามจากวิดีโอ + เรียงโค้ด if...else / ทายเส้นทาง / เติมคำสั่งและแก้บั๊ก (ตอบผิดสุ่มโจทย์ใหม่)',
    12: 'กิจกรรมโต้ตอบ 3 ชุดสุ่ม (ชุด A/B/C ตามเลขที่): คำถามจากวิดีโอ + ไล่คะแนนตัดเกรด / เรียงลำดับ else if / เติมช่วงคะแนน (ตอบผิดสุ่มโจทย์ใหม่)',
    13: 'กิจกรรมโต้ตอบ 3 ชุดสุ่ม (ชุด A/B/C ตามเลขที่): คำถามจากวิดีโอ + ประเมินค่าความจริง && || ! / เติมตัวเชื่อม / ล่าบั๊กเงื่อนไขเชื่อม (ตอบผิดสุ่มโจทย์ใหม่)',
    14: 'กิจกรรมโต้ตอบ 3 ชุดสุ่ม (ชุด A/B/C ตามเลขที่): คำถามจากวิดีโอ + ตารางไล่ลูป while / เรียงโค้ด while / ล่าบั๊กลูปไม่รู้จบ (ตอบผิดสุ่มโจทย์ใหม่)',
    15: 'กิจกรรมโต้ตอบ 3 ชุดสุ่ม (ชุด A/B/C ตามเลขที่): คำถามจากวิดีโอ + เทียบ while กับ do...while / เรียงโค้ด / ล่าบั๊ก do...while (ตอบผิดสุ่มโจทย์ใหม่)',
    16: 'กิจกรรมโต้ตอบ 3 ชุดสุ่ม (ชุด A/B/C ตามเลขที่): คำถามจากวิดีโอ + ทายผล continue & break / เติมคำสั่ง / จัดหมวดหมู่สถานะรอบ (ตอบผิดสุ่มโจทย์ใหม่)',
    17: 'กิจกรรมโต้ตอบ 3 ชุดสุ่ม (ชุด A/B/C ตามเลขที่): คำถามจากวิดีโอ + เติม 3 ส่วนของ for / ตารางไล่ลูป for / ล่าบั๊ก for (ตอบผิดสุ่มโจทย์ใหม่)',
    18: 'กิจกรรมโต้ตอบ 3 ชุดสุ่ม (ชุด A/B/C ตามเลขที่): คำถามจากวิดีโอ + คลิกวาดตารางดาว * / เติมขอบเขตลูปซ้อน / คำนวณจำนวนรอบรวม (ตอบผิดสุ่มโจทย์ใหม่)',
}


def activate_clang_phases_3_and_4(apps, schema_editor):
    LessonContent = apps.get_model('core', 'LessonContent')
    LearningActivity = apps.get_model('core', 'LearningActivity')
    ActivityInteractiveState = apps.get_model('core', 'ActivityInteractiveState')

    for lesson in LessonContent.objects.filter(semester='1', unit_number__in=list(PHASE34_MODULES.keys())):
        mod = PHASE34_MODULES.get(int(lesson.unit_number))
        if mod:
            lesson.interactive_module = mod
            lesson.save(update_fields=['interactive_module'])

    acts = LearningActivity.objects.filter(semester='1', order_no__in=list(PHASE34_MODULES.keys())).select_related('lesson')
    for act in acts:
        ord_no = int(act.order_no or 0)
        ws_code = f'clang_{ord_no:02d}'
        desc = PHASE34_DESCRIPTIONS.get(ord_no, act.description)
        video_btn = ''
        if act.lesson and act.lesson.video_url:
            video_btn = (
                f'<div class="mt-2">'
                f'<a href="{act.lesson.video_url}" target="_blank" rel="noopener" class="btn btn-sm btn-outline-danger fw-bold">'
                f'<i class="bi bi-youtube me-1"></i>เปิดดูวิดีโอบทเรียนก่อนทำกิจกรรม'
                f'</a>'
                f'</div>'
            )
        content_html = (
            f'<div class="alert alert-primary py-2 px-3 mb-2">'
            f'<strong>คำชี้แจงกิจกรรมโต้ตอบ (คะแนนเต็ม 5 คะแนน):</strong> {desc}'
            f'{video_btn}'
            f'</div>'
            f'<div class="small text-muted">'
            f'<i class="bi bi-shuffle me-1"></i>ระบบสุ่มชุดกิจกรรม A/B/C ตามเลขที่ (เลขที่ติดกันจะได้ชุดต่างกัน) '
            f'และต้องตอบถูกครบทุกส่วน 100% จึงจะบันทึกส่งงานและปลดล็อกกิจกรรมถัดไป'
            f'</div>'
        )
        act.interactive_worksheet = ws_code
        act.max_score = 5.0
        act.require_prev_activity = True
        act.description = desc
        act.content_html = content_html
        act.save(update_fields=['interactive_worksheet', 'max_score', 'require_prev_activity', 'description', 'content_html'])
        ActivityInteractiveState.objects.filter(activity_id=act.id, is_passed=False).delete()


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0058_activate_clang_phase2_lessons_1_to_9'),
    ]

    operations = [
        migrations.RunPython(activate_clang_phases_3_and_4, migrations.RunPython.noop),
    ]
