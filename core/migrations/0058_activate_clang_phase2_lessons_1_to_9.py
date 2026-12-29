from django.db import migrations


PHASE2_DESCRIPTIONS = {
    1: 'กิจกรรมโต้ตอบ 3 ชุดสุ่ม (ชุด A/B/C ตามเลขที่): คำถามจากวิดีโอ + จัดหมวดหมู่/เรียงลำดับภาษาคอมพิวเตอร์ และแยกคุณสมบัติ Compiler vs Interpreter (ตอบผิดสุ่มโจทย์ใหม่)',
    2: 'กิจกรรมโต้ตอบ 3 ชุดสุ่ม (ชุด A/B/C ตามเลขที่): คำถามจากวิดีโอ + เรียงขั้นตอนการพัฒนาโปรแกรม / แยก IPO / เติมคำสำคัญ (ตอบผิดสุ่มโจทย์ใหม่)',
    3: 'กิจกรรมโต้ตอบ 3 ชุดสุ่ม (ชุด A/B/C ตามเลขที่): คำถามจากวิดีโอ + เรียงไทม์ไลน์ประวัติภาษาซี / เติมคำสำคัญ / แยกจุดเด่นภาษาซี (ตอบผิดสุ่มโจทย์ใหม่)',
    4: 'กิจกรรมโต้ตอบ 3 ชุดสุ่ม (ชุด A/B/C ตามเลขที่): คำถามจากวิดีโอ + ฝึกพิมพ์ #include <stdio.h> และ int main() 20 ครั้ง (ห้าม Copy) / เรียงโค้ด / ล่าบั๊กโครงสร้าง (ตอบผิดสุ่มโจทย์ใหม่)',
    5: 'กิจกรรมโต้ตอบ 3 ชุดสุ่ม (ชุด A/B/C ตามเลขที่): คำถามจากวิดีโอ + ฝึกพิมพ์ printf 20 ครั้ง (ห้าม Copy) / เติม Format Specifier / ล่าบั๊กและทายผลลัพธ์ (ตอบผิดสุ่มโจทย์ใหม่)',
    6: 'กิจกรรมโต้ตอบ 3 ชุดสุ่ม (ชุด A/B/C ตามเลขที่): คำถามจากวิดีโอ + จัดหมวดหมู่ชื่อตัวแปร / เลือกชนิดข้อมูล / ล่าบั๊กการประกาศตัวแปร (ตอบผิดสุ่มโจทย์ใหม่)',
    7: 'กิจกรรมโต้ตอบ 3 ชุดสุ่ม (ชุด A/B/C ตามเลขที่): คำถามจากวิดีโอ + ติดตามกล่องตัวแปร / คำนวณตามลำดับความสำคัญ / เติมตัวดำเนินการและแก้บั๊ก (ตอบผิดสุ่มโจทย์ใหม่)',
    8: 'กิจกรรมโต้ตอบ 3 ชุดสุ่ม (ชุด A/B/C ตามเลขที่): คำถามจากวิดีโอ + แปลงรูปแบบย่อ / ติดตามกล่องตัวแปร / เปรียบเทียบ a++ กับ ++c (ตอบผิดสุ่มโจทย์ใหม่)',
    9: 'กิจกรรมโต้ตอบ 3 ชุดสุ่ม (ชุด A/B/C ตามเลขที่): คำถามจากวิดีโอ + ฝึกพิมพ์ scanf 20 ครั้ง (ห้าม Copy) / เติมคำสั่งรับค่า / ล่าบั๊ก scanf และ printf (ตอบผิดสุ่มโจทย์ใหม่)',
}


def activate_clang_phase2(apps, schema_editor):
    LessonContent = apps.get_model('core', 'LessonContent')
    LearningActivity = apps.get_model('core', 'LearningActivity')
    ActivityInteractiveState = apps.get_model('core', 'ActivityInteractiveState')

    # 1. Activate variable/calculation interactive animations on Lessons 6–8
    for lesson in LessonContent.objects.filter(semester='1'):
        if lesson.unit_number in (6, 7):
            lesson.interactive_module = 'clang_var_calc'
            lesson.save(update_fields=['interactive_module'])
        elif lesson.unit_number == 8:
            lesson.interactive_module = 'clang_var_shorthand'
            lesson.save(update_fields=['interactive_module'])

    # 2. Activate multi-part interactive worksheets on Activities 1–9
    acts = LearningActivity.objects.filter(semester='1', order_no__in=list(range(1, 10))).select_related('lesson')
    for act in acts:
        ord_no = int(act.order_no or 0)
        ws_code = f'clang_{ord_no:02d}'
        desc = PHASE2_DESCRIPTIONS.get(ord_no, act.description)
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
        ('core', '0057_lesson_activity_link_and_clang_worksheets'),
    ]

    operations = [
        migrations.RunPython(activate_clang_phase2, migrations.RunPython.noop),
    ]
