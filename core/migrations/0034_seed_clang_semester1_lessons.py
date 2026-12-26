from django.db import migrations


DEFAULT_CLANG_18 = [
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


def seed_clang_lessons(apps, schema_editor):
    LessonContent = apps.get_model('core', 'LessonContent')
    SystemSetting = apps.get_model('core', 'SystemSetting')
    setting = SystemSetting.objects.first()
    yr = (getattr(setting, 'current_academic_year', '') or '2569').strip() or '2569'
    existing = set(
        LessonContent.objects.filter(academic_year=yr, semester='1').values_list('title', flat=True)
    )
    unit_no = LessonContent.objects.filter(academic_year=yr, semester='1').count()
    for title, v_url, summary in DEFAULT_CLANG_18:
        if title in existing:
            continue
        unit_no += 1
        html = (
            f'<div class="alert alert-primary py-2 px-3 mb-3">'
            f'<strong>บทเรียนวิชา CLANG:</strong> {title}'
            f'</div>'
            f'<p>{summary}</p>'
            f'<p class="small text-muted mb-0">รับชมวิดีโอประกอบการเรียนรู้ด้านล่างและสรุปสาระสำคัญตามขั้นตอน</p>'
        )
        LessonContent.objects.create(
            academic_year=yr,
            semester='1',
            unit_number=unit_no,
            title=title,
            summary=summary,
            content_html=html,
            video_url=v_url,
            is_published=True,
        )


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0033_semester_and_vote_summary'),
    ]

    operations = [
        migrations.RunPython(seed_clang_lessons, migrations.RunPython.noop),
    ]
