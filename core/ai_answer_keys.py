"""AI Answer Key Generator (Per-Item & All Lessons) & Itemized Student Process Analysis."""
import html
import json
import re
import urllib.request

from django.utils.html import strip_tags

from .models import ActivityAnswerKeyItem, LearningActivity, SystemSetting


# เฉลยมาตรฐานพร้อมคำอธิบายและตัวอย่างโค้ดภาษาซี ครบทั้ง 18 บทเรียน CLANG (บทละ 3 ข้อ = 54 ข้อ)
CLANG_VIDEO_MODEL_ANSWERS = {
    '100 ภาษาคอมพิวเตอร์': [
        (
            '<ul>'
            '<li><b>ภาษาเครื่อง (Machine Language):</b> ใช้เลขฐานสอง (0 และ 1) คอมพิวเตอร์เข้าใจได้โดยตรง แต่เขียนและแก้ไขยาก</li>'
            '<li><b>ภาษาระดับต่ำ (Low-level Language):</b> เช่น ภาษา Assembly ใช้รหัสย่อ (Mnemonic) แทนคำสั่งเครื่อง อ้างอิงฮาร์ดแวร์โดยตรง</li>'
            '<li><b>ภาษาระดับสูง (High-level Language):</b> ใกล้เคียงภาษามนุษย์ อ่านง่าย เขียนง่าย และนำไปใช้ได้หลายเครื่อง เช่น ภาษา C, Python, Java</li>'
            '</ul>'
        ),
        (
            '<p><b>Compiler</b> แปลโค้ดต้นฉบับทั้งหมดทั้งไฟล์ให้เป็นภาษาเครื่อง (.exe) ก่อนแล้วจึงรัน ทำให้ทำงานเร็วและตรวจจับไวยากรณ์ทั้งโปรแกรมในครั้งเดียว '
            'ส่วน <b>Interpreter</b> จะแปลและสั่งทำงานทีละบรรทัด เหมาะกับการทดลองโค้ดแต่ทำงานช้ากว่า</p>'
        ),
        (
            '<p>ภาษาซี (C) ทำงานรวดเร็ว เข้าถึงหน่วยความจำและฮาร์ดแวร์ได้ละเอียด เป็นพื้นฐานของระบบปฏิบัติการ (เช่น UNIX/Linux) '
            'และเป็นต้นแบบไวยากรณ์ของภาษาสมัยใหม่หลายภาษา เช่น C++, Java, C#, JavaScript จึงเหมาะสำหรับการปูพื้นฐานวิทยาการคำนวณ</p>'
        ),
    ],
    '101 ขั้นตอนการพัฒนาโปรแกรม': [
        (
            '<ol>'
            '<li><b>วิเคราะห์และกำหนดปัญหา:</b> ระบุ Input, Process และ Output ที่ต้องการ</li>'
            '<li><b>ออกแบบอัลกอริทึม:</b> วางลำดับขั้นตอนด้วยรหัสเทียม (Pseudocode) หรือผังงาน (Flowchart)</li>'
            '<li><b>เขียนโปรแกรม (Coding):</b> แปลงอัลกอริทึมเป็นภาษาคอมพิวเตอร์</li>'
            '<li><b>ทดสอบและแก้ไขข้อผิดพลาด (Testing &amp; Debugging):</b> ตรวจหา Syntax Error และ Logic Error</li>'
            '<li><b>จัดทำเอกสารและบำรุงรักษา:</b> เขียนคู่มือและปรับปรุงระบบตามการใช้งานจริง</li>'
            '</ol>'
        ),
        (
            '<p>หากข้ามขั้นวิเคราะห์และออกแบบอัลกอริทึม โครงสร้างโปรแกรมจะสับสน เกิดข้อผิดพลาดทางตรรกะ (Logic Error) ได้ง่าย '
            'แก้บั๊กยาก ใช้เวลาพัฒนานานขึ้น และอาจได้ผลลัพธ์ไม่ตรงตามโจทย์ที่ต้องการ</p>'
        ),
        (
            '<ul>'
            '<li><b>Input:</b> ความกว้าง (width) และความยาว (height) ของสี่เหลี่ยมผืนผ้า</li>'
            '<li><b>Process:</b> คำนวณพื้นที่ <code>area = width * height</code></li>'
            '<li><b>Output:</b> แสดงค่าพื้นที่ <code>area</code> ออกทางหน้าจอ</li>'
            '</ul>'
        ),
    ],
    '110 ประวัติภาษาซี': [
        (
            '<p>ภาษาซีถูกพัฒนาขึ้นโดย <b>Dennis Ritchie</b> ที่ห้องปฏิบัติการ <b>Bell Telephone Laboratories (Bell Labs)</b> ช่วงปี ค.ศ. 1972 '
            'เพื่อใช้พัฒนาระบบปฏิบัติการ <b>UNIX</b> ให้ทำงานข้ามแพลตฟอร์มได้</p>'
        ),
        (
            '<ul>'
            '<li>ประมวลผลรวดเร็วและมีประสิทธิภาพสูงใกล้เคียงภาษา Assembly</li>'
            '<li>สามารถย้ายไปรันบนเครื่องต่างสถาปัตยกรรมได้ (Portability)</li>'
            '<li>เป็นภาษาเชิงโครงสร้าง (Structured Programming) แบ่งฟังก์ชันเป็นสัดส่วน</li>'
            '<li>จัดการหน่วยความจำได้ละเอียดด้วย Pointer</li>'
            '</ul>'
        ),
        (
            '<p><b>ภาษา B</b> (พัฒนาโดย Ken Thompson) เป็นต้นแบบที่ Dennis Ritchie นำมาต่อยอดปรับปรุงชนิดข้อมูลและความสามารถจนกลายเป็น<b>ภาษา C</b> '
            'ต่อมา Bjarne Stroustrup ได้นำภาษา C มาขยายความสามารถด้านเชิงวัตถุ (OOP) เกิดเป็น<b>ภาษา C++</b></p>'
        ),
    ],
    '111 ส่วนประกอบภาษาซี': [
        (
            '<p><code>#include &lt;stdio.h&gt;</code> เป็น Preprocessor Directive เพื่อนำเข้าไฟล์ Header มาตรฐานด้าน Input/Output เช่น <code>printf()</code> และ <code>scanf()</code> '
            'ส่วนฟังก์ชัน <code>main()</code> คือจุดเริ่มต้นแรกที่โปรแกรมภาษาซีทุกโปรแกรมต้องเรียกทำงานเสมอ</p>'
        ),
        (
            '<ul>'
            '<li><code>{ }</code> (ปีกกา): กำหนดขอบเขตเริ่มต้นและสิ้นสุดของบล็อกคำสั่งหรือฟังก์ชัน</li>'
            '<li><code>;</code> (Semicolon): ปิดท้ายคำสั่งในภาษาซีทุกคำสั่ง</li>'
            '<li><code>// ...</code> หรือ <code>/* ... */</code> (Comment): ใส่คำอธิบายโค้ดโดยไม่ถูกคอมไพล์</li>'
            '</ul>'
        ),
        (
            '<pre>#include &lt;stdio.h&gt;\nint main() {\n    printf("Hello Debsirin!\\n");\n    return 0;\n}</pre>'
        ),
    ],
    '200 printf': [
        (
            '<p><code>printf()</code> ใช้แสดงข้อความหรือค่าตัวแปรออกทางหน้าจอ '
            'โดย <code>\\n</code> ใช้ขึ้นบรรทัดใหม่ ส่วน <code>\\t</code> ใช้เว้นวรรคแบบแท็บ (Tab)</p>'
        ),
        (
            '<ul>'
            '<li><code>int</code>: ใช้ <code>%d</code></li>'
            '<li><code>float</code> (ทศนิยม 2 ตำแหน่ง): ใช้ <code>%.2f</code></li>'
            '<li><code>char</code>: ใช้ <code>%c</code></li>'
            '</ul>'
        ),
        (
            '<pre>printf("ชื่อ-นามสกุล: นายตัวอย่าง เทพศิรินทร์\\n");\n'
            'printf("เลขที่: 1\\n");\n'
            'printf("ชั้น: ม.4/11\\n");</pre>'
        ),
    ],
    '210 ตัวแปร': [
        (
            '<ul>'
            '<li>ขึ้นต้นด้วยตัวอักษรภาษาอังกฤษ (A-Z, a-z) หรือ <code>_</code> เท่านั้น ห้ามขึ้นต้นด้วยตัวเลข</li>'
            '<li>ประกอบด้วยตัวอักษร ตัวเลข และ <code>_</code> เท่านั้น ห้ามมีเว้นวรรคหรือสัญลักษณ์พิเศษ</li>'
            '<li>ห้ามซ้ำกับคำสงวน (Keyword) เช่น <code>int</code>, <code>if</code>, <code>return</code> และตัวพิมพ์ใหญ่-เล็กถือเป็นคนละตัว (Case-sensitive)</li>'
            '</ul>'
        ),
        (
            '<ul>'
            '<li><code>int</code>: เก็บจำนวนเต็ม (4 bytes)</li>'
            '<li><code>float</code>: เก็บเลขทศนิยมความละเอียดปกติ (~6-7 หลัก, 4 bytes)</li>'
            '<li><code>double</code>: เก็บเลขทศนิยมความละเอียดสูง (~15 หลัก, 8 bytes)</li>'
            '<li><code>char</code>: เก็บอักขระ 1 ตัว (1 byte)</li>'
            '</ul>'
        ),
        (
            '<pre>int age = 16;\nfloat height = 172.5;\ndouble gpax = 3.85;\nchar nick_init = \'T\';</pre>'
        ),
    ],
    '300 ตัวแปรกับการคำนวณ': [
        (
            '<p>ตัวดำเนินการ <code>%</code> (Modulo) ใช้หา<b>เศษจากการหาร</b> ทำงานกับชนิดข้อมูล<b>จำนวนเต็ม (int)</b> เท่านั้น '
            'เช่น <code>10 % 3</code> ได้ผลลัพธ์ <code>1</code></p>'
        ),
        (
            '<p>ลำดับความสำคัญ: ทำในวงเล็บ <code>()</code> ก่อน → คูณ หาร มอดูโล (<code>* / %</code>) จากซ้ายไปขวา → บวก ลบ (<code>+ -</code>) จากซ้ายไปขวา<br>'
            'ตัวอย่าง <code>5 + 3 * 2 % 4</code> = <code>5 + (6 % 4)</code> = <code>5 + 2</code> = <b>7</b></p>'
        ),
        (
            '<pre>#include &lt;stdio.h&gt;\nint main() {\n    float a = 80, b = 85, c = 90;\n'
            '    float avg = (a + b + c) / 3.0;\n    printf("Avg = %.2f\\n", avg);\n    return 0;\n}</pre>'
        ),
    ],
    '301 ตัวแปรกับรูปแบบย่อ': [
        (
            '<ul>'
            '<li><code>x = x + 10;</code> → <code>x += 10;</code></li>'
            '<li><code>y = y * 2;</code> → <code>y *= 2;</code></li>'
            '<li><code>z = z % 3;</code> → <code>z %= 3;</code></li>'
            '</ul>'
        ),
        (
            '<p><code>++a</code> (Prefix) จะ<b>เพิ่มค่าให้ตัวแปรก่อน</b>แล้วจึงนำค่านั้นไปใช้งานในนิพจน์ '
            'ส่วน <code>a++</code> (Postfix) จะ<b>นำค่าเดิมไปใช้งานก่อน</b>แล้วจึงค่อยเพิ่มค่าให้ตัวแปรในภายหลัง</p>'
        ),
        (
            '<p>หลังรันคำสั่ง: <b>a = 6, b = 5, c = 6, d = 6</b> (เพราะ b ได้ค่าก่อนเพิ่ม ส่วน d ได้ค่าหลังเพิ่มแล้ว)</p>'
        ),
    ],
    '310 scanf': [
        (
            '<p>เครื่องหมาย <code>&amp;</code> (Address-of Operator) ใช้ส่ง<b>ตำแหน่งที่อยู่ (Address) ในหน่วยความจำ</b>ของตัวแปรให้ฟังก์ชัน <code>scanf()</code> '
            'สามารถนำค่าที่รับจากแป้นพิมพ์ไปเขียนเก็บลงในตัวแปรนั้นได้ถูกต้อง</p>'
        ),
        (
            '<pre>int a, b;\nscanf("%d %d", &amp;a, &amp;b);\n'
            'printf("บวก=%d ลบ=%d คูณ=%d\\n", a + b, a - b, a * b);</pre>'
        ),
        (
            '<p><code>scanf("%d", ...)</code> จะอ่านค่าไม่สำเร็จและหยุดอ่านข้อมูล ตัวอักษรจะค้างอยู่ใน Input Buffer ทำให้ตัวแปรไม่ได้รับค่าที่ถูกต้อง (ค่าค้างเดิมหรือขยะ)</p>'
        ),
    ],
    '410 if': [
        (
            '<p><code>if (เงื่อนไข) { คำสั่ง; }</code> เป็นโครงสร้างทางเลือกเดียว จะทำงานชุดคำสั่งภายในปีกกา <code>{ }</code> เฉพาะเมื่อเงื่อนไขเป็นจริง (True / ไม่เท่ากับ 0) เท่านั้น</p>'
        ),
        (
            '<ul>'
            '<li><code>==</code> เท่ากับ (เช่น <code>if (a == 10)</code>)</li>'
            '<li><code>!=</code> ไม่เท่ากับ (เช่น <code>if (a != 0)</code>)</li>'
            '<li><code>&gt;</code> มากกว่า, <code>&lt;</code> น้อยกว่า, <code>&gt;=</code> มากกว่าหรือเท่ากับ, <code>&lt;=</code> น้อยกว่าหรือเท่ากับ</li>'
            '</ul>'
        ),
        (
            '<pre>int score;\nscanf("%d", &amp;score);\nif (score &gt;= 50) {\n    printf("PASS\\n");\n}</pre>'
        ),
    ],
    '420 if else 1': [
        (
            '<p><code>if ... else</code> มี 2 ทางเลือกชัดเจน (ทำบล็อก if เมื่อเป็นจริง หรือทำบล็อก else เมื่อเป็นเท็จ) '
            'ต่างจาก <code>if</code> เดี่ยวที่ข้ามเลยเมื่อเป็นเท็จ ควรใช้เมื่อทุกกรณีต้องเลือกทำอย่างใดอย่างหนึ่งเสมอ</p>'
        ),
        (
            '<pre>int n;\nscanf("%d", &amp;n);\nif (n % 2 == 0) {\n    printf("เลขคู่\\n");\n} else {\n    printf("เลขคี่\\n");\n}</pre>'
        ),
        (
            '<p>การใส่ <code>;</code> หลัง <code>if (เงื่อนไข);</code> ทำให้ภาษาซีมองว่าคำสั่ง <code>if</code> จบลงทันทีที่เซมิโคลอน '
            'คำสั่งใน <code>{ }</code> ถัดมาจะถูกรันเสมอโดยไม่สนใจเงื่อนไข และจะเกิด Error เมื่อมี <code>else</code> ตามมา</p>'
        ),
    ],
    '421 if else 2': [
        (
            '<p><code>if ... else if ... else</code> จะตรวจสอบเงื่อนไขไล่จากบนลงล่าง เมื่อพบเงื่อนไขแรกที่เป็นจริงจะทำงานในบล็อกนั้นแล้วข้ามบล็อกที่เหลือทั้งหมด '
            'หากไม่ตรงเลยจะทำบล็อก <code>else</code> สุดท้าย</p>'
        ),
        (
            '<p>สำคัญมาก เพราะโปรแกรมจะหยุดที่เงื่อนไขแรกที่เป็นจริง หากเรียงผิดลำดับ (เช่น ตรวจ &gt;= 50 ก่อน &gt;= 80) คะแนน 90 จะตกไปเข้าเงื่อนไข &gt;= 50 ทันที</p>'
        ),
        (
            '<pre>if (score &gt;= 80) printf("A");\n'
            'else if (score &gt;= 70) printf("B");\n'
            'else if (score &gt;= 60) printf("C");\n'
            'else if (score &gt;= 50) printf("D");\n'
            'else printf("F");</pre>'
        ),
    ],
    '411 ตัวเชื่อมประโยค': [
        (
            '<ul>'
            '<li><code>&amp;&amp;</code> (AND): เป็นจริงเมื่อทุกเงื่อนไขเป็นจริงทั้งหมด</li>'
            '<li><code>||</code> (OR): เป็นจริงเมื่อมีเงื่อนไขใดเงื่อนไขหนึ่งเป็นจริงอย่างน้อย 1 ข้อ</li>'
            '<li><code>!</code> (NOT): กลับค่าความจริง (จริงเป็นเท็จ, เท็จเป็นจริง)</li>'
            '</ul>'
        ),
        (
            '<p><code>if (score &gt;= 50 &amp;&amp; score &lt;= 79)</code></p>'
        ),
        (
            '<p>เช่น ให้สิทธิ์เข้าสอบซ่อมเมื่อขาดเรียนไม่เกินเกณฑ์<b>หรือ</b>มีใบรับรองแพทย์: '
            '<code>if (absences &lt;= 2 || has_medical_cert == 1) { printf("มีสิทธิ์สอบ"); }</code></p>'
        ),
    ],
    '510 while statement': [
        (
            '<p>ลูป <code>while (เงื่อนไข)</code> จะตรวจสอบเงื่อนไขก่อนเข้าทำงานทุกครั้ง ประกอบด้วย 3 ส่วนสำคัญ: '
            '1) กำหนดค่าเริ่มต้นก่อนลูป 2) เงื่อนไขตรวจซ้ำ 3) ปรับปรุงค่าตัวนับภายในลูป</p>'
        ),
        (
            '<p>หากลืมปรับค่าตัวนับ เงื่อนไขจะยังคงเป็นจริงตลอดไปเกิด <b>Infinite Loop</b> (โปรแกรมค้างไม่จบ) '
            'แก้ไขโดยเพิ่มคำสั่งปรับค่าเช่น <code>i++;</code> หรือมีเงื่อนไข <code>break;</code> ที่ชัดเจน</p>'
        ),
        (
            '<pre>int i = 1;\nwhile (i &lt;= 19) {\n    printf("%d ", i);\n    i += 2;\n}</pre>'
        ),
    ],
    '520 do while statement': [
        (
            '<p>ลูป <code>while</code> ตรวจเงื่อนไข<b>ก่อน</b>ทำงาน (อาจไม่ทำเลย 0 รอบ) '
            'ส่วน <code>do ... while</code> จะทำงานชุดคำสั่งก่อน 1 รอบแล้วค่อยตรวจเงื่อนไข<b>ทีหลัง</b> (ทำงานอย่างน้อย 1 รอบเสมอ)</p>'
        ),
        (
            '<p>เหมาะกับงานที่ต้องรับข้อมูลจากผู้ใช้หรือแสดงเมนูคำสั่งอย่างน้อย 1 ครั้งก่อนแล้วค่อยเช็กว่าจะทำซ้ำอีกหรือไม่ เช่น เมนูหลัก หรือการตรวจสอบรหัสผ่านซ้ำจนกว่าจะถูก</p>'
        ),
        (
            '<p>ต้องระวังใส่เครื่องหมาย <code>;</code> ปิดท้ายหลังวงเล็บ <code>while (เงื่อนไข);</code> เสมอ มิฉะนั้นจะเกิด Syntax Error</p>'
        ),
    ],
    '521 break continue': [
        (
            '<p><code>break</code> ใช้<b>หยุดและออกจากลูปทันที</b> ไม่ทำรอบที่เหลืออีก '
            'ส่วน <code>continue</code> ใช้<b>ข้ามรอบปัจจุบัน</b>ไปเริ่มตรวจสอบเงื่อนไขรอบถัดไปของลูปทันที</p>'
        ),
        (
            '<p>หน้าจอจะแสดงเลข: <b>1 2 3 5 6</b> (ข้ามเลข 4 ด้วย <code>continue</code> และหยุดออกจากลูปทันทีเมื่อ <code>i == 7</code>)</p>'
        ),
        (
            '<pre>int num;\nwhile (1) {\n    scanf("%d", &amp;num);\n    if (num == 0) break;\n    printf("คุณพิมพ์: %d\\n", num);\n}</pre>'
        ),
    ],
    '530 for statement': [
        (
            '<ul>'
            '<li><b>ส่วนที่ 1 (Initialization):</b> กำหนดค่าเริ่มต้น (ทำครั้งเดียวก่อนเริ่มลูป)</li>'
            '<li><b>ส่วนที่ 2 (Condition):</b> เงื่อนไขตรวจสอบก่อนเข้าทำคำสั่งในทุกรอบ</li>'
            '<li><b>ส่วนที่ 3 (Update):</b> ปรับค่าตัวแปรนับหลังจบรอบแต่ละรอบ</li>'
            '</ul>'
        ),
        (
            '<pre>int n, i;\nscanf("%d", &amp;n);\nfor (i = 1; i &lt;= 12; i++) {\n    printf("%d x %d = %d\\n", n, i, n * i);\n}</pre>'
        ),
        (
            '<p>เมื่อทราบจำนวนรอบแน่นอน <code>for</code> จะกระชับกว่าเพราะรวมค่าเริ่มต้น เงื่อนไข และตัวปรับค่าไว้ในบรรทัดเดียวกัน อ่านง่ายและโอกาสลืมเพิ่มตัวนับ (Infinite Loop) น้อยกว่า <code>while</code></p>'
        ),
    ],
    '531 nested statement': [
        (
            '<p><b>Nested Loop</b> คือลูปซ้อนลูป โดยเมื่อลูปนอก (Outer Loop) ทำงาน 1 รอบ ลูปใน (Inner Loop) จะวนทำงานจนครบทุกรอบของตัวเองก่อน แล้วจึงกลับมาเพิ่มรอบของลูปนอก</p>'
        ),
        (
            '<p>ทำงานทั้งหมด <b>4 × 5 = 20 ครั้ง</b></p>'
        ),
        (
            '<pre>for (int i = 1; i &lt;= 5; i++) {\n    for (int j = 1; j &lt;= i; j++) {\n        printf("*");\n    }\n    printf("\\n");\n}</pre>'
        ),
    ],
}


def _match_clang_model_answer(activity_title, order_no):
    t_low = (activity_title or '').lower()
    for lesson_key, ans_list in CLANG_VIDEO_MODEL_ANSWERS.items():
        if lesson_key.lower() in t_low:
            idx = max(0, int(order_no) - 1)
            if idx < len(ans_list):
                return ans_list[idx]
    return ''


def generate_ai_answer_for_question(activity, question_text='', order_no=1):
    """สร้างเฉลยคำตอบจาก AI (Gemini/Claude หากมี API Key หรือ Smart CS Answer Engine) สำหรับข้อที่ระบุ"""
    q_txt = (question_text or '').strip()
    if not q_txt and activity is not None:
        for q in activity.get_qa_questions_list():
            if int(q.get('no') or 0) == int(order_no):
                q_txt = str(q.get('question') or '').strip()
                break

    act_title = activity.title if activity else 'บทเรียนวิทยาการคำนวณ'
    setting = SystemSetting.get()
    engine_name = 'Smart AI Answer Generator'
    content_html = ''

    # 1. ลองใช้ภายนอก Gemini / Claude ถ้าตั้งค่า API Key ไว้
    if q_txt and setting.ai_provider == 'gemini' and (setting.gemini_api_key or '').strip():
        try:
            prompt = (
                f'สร้างเฉลยสั้น กระชับ ชัดเจน เป็นภาษาไทยสำหรับนักเรียน ม.ปลาย:\n'
                f'กิจกรรม: {act_title}\nคำถามข้อ {order_no}: {q_txt}\n'
                f'ตอบกลับเป็น HTML สั้นๆ (ใช้ <p>, <ul>, <code>, <pre> ได้) ไม่ต้องใส่ ```'
            )
            url = f'https://generativelanguage.googleapis.com/v1beta/models/gemini-1.5-flash:generateContent?key={setting.gemini_api_key.strip()}'
            payload = json.dumps({'contents': [{'parts': [{'text': prompt}]}]}).encode('utf-8')
            req = urllib.request.Request(url, data=payload, headers={'Content-Type': 'application/json'})
            with urllib.request.urlopen(req, timeout=8) as resp:
                data = json.loads(resp.read().decode('utf-8'))
                raw_out = data['candidates'][0]['content']['parts'][0]['text'].strip()
                raw_out = re.sub(r'^```html\s*|```$', '', raw_out, flags=re.IGNORECASE | re.MULTILINE).strip()
                if raw_out:
                    content_html = raw_out
                    engine_name = 'Google Gemini AI'
        except Exception:
            content_html = ''
    elif q_txt and setting.ai_provider == 'claude' and (setting.claude_api_key or '').strip():
        try:
            prompt = (
                f'สร้างเฉลยสั้น กระชับ ชัดเจน เป็นภาษาไทยสำหรับนักเรียน ม.ปลาย:\n'
                f'กิจกรรม: {act_title}\nคำถามข้อ {order_no}: {q_txt}\n'
                f'ตอบกลับเป็น HTML สั้นๆ (ใช้ <p>, <ul>, <code>, <pre> ได้) ไม่ต้องใส่ ```'
            )
            payload = json.dumps({
                'model': 'claude-3-haiku-20240307',
                'max_tokens': 450,
                'messages': [{'role': 'user', 'content': prompt}],
            }).encode('utf-8')
            req = urllib.request.Request('https://api.anthropic.com/v1/messages', data=payload, headers={
                'Content-Type': 'application/json',
                'x-api-key': setting.claude_api_key.strip(),
                'anthropic-version': '2023-06-01',
            })
            with urllib.request.urlopen(req, timeout=8) as resp:
                data = json.loads(resp.read().decode('utf-8'))
                raw_out = data['content'][0]['text'].strip()
                raw_out = re.sub(r'^```html\s*|```$', '', raw_out, flags=re.IGNORECASE | re.MULTILINE).strip()
                if raw_out:
                    content_html = raw_out
                    engine_name = 'Anthropic Claude AI'
        except Exception:
            content_html = ''

    # 2. คลังเฉลยอัจฉริยะในตัว (CLANG 18 บท 54 ข้อ + กฎทั่วไปวิทยาการคำนวณ)
    if not content_html:
        content_html = _match_clang_model_answer(act_title, order_no)

    if not content_html:
        ql = q_txt.lower()
        if any(k in ql for k in ('แตกต่าง', 'เปรียบเทียบ', 'ต่างกัน')):
            content_html = (
                f'<p><b>แนวเฉลยข้อที่ {order_no}:</b> สรุปจุดเหมือนและจุดต่างหลักของประเด็นใน "{q_txt}" '
                f'โดยเปรียบเทียบหน้าที่ การทำงาน และยกตัวอย่างสถานการณ์ที่เหมาะสมอย่างชัดเจน</p>'
            )
        elif any(k in ql for k in ('โค้ด', 'เขียนโปรแกรม', 'คำสั่ง', 'printf', 'scanf', 'for', 'while', 'if')):
            content_html = (
                f'<p><b>แนวเฉลยข้อที่ {order_no}:</b> เขียนโครงสร้างคำสั่งให้ถูกต้องตามไวยากรณ์ (Syntax) ครบทั้งส่วนประกาศตัวแปร '
                f'เงื่อนไข/การคำนวณ และคำสั่งแสดงผลลัพธ์ โดยใส่เซมิโคลอน <code>;</code> และปีกกา <code>{{ }}</code> ให้ครบถ้วน</p>'
            )
        else:
            content_html = (
                f'<p><b>แนวเฉลยข้อที่ {order_no} ({act_title}):</b> อธิบายหลักการสำคัญของ "{q_txt or act_title}" '
                f'เป็นขั้นตอนชัดเจน พร้อมเหตุผลหรือตัวอย่างประกอบที่ตรวจสอบผลลัพธ์ได้จริง</p>'
            )

    plain = re.sub(r'\s+', ' ', html.unescape(strip_tags(content_html))).strip()
    short_title = f'ข้อที่ {order_no}: {(q_txt[:110] if q_txt else act_title[:110])}'
    return {
        'ok': True,
        'order_no': int(order_no),
        'title': short_title[:200],
        'content_html': content_html,
        'plain_summary': plain[:500],
        'engine': engine_name,
    }


def ensure_ai_answer_keys_for_all_activities(academic_year=None, semester=None, overwrite=False, activities=None):
    """สร้างเฉลยจาก AI ครบทุกบทเรียน/ใบงาน และซิงค์แนวคำตอบเข้าคำถามรายข้อ"""
    if activities is None:
        qs = LearningActivity.objects.all().order_by('order_no', 'id')
        if academic_year:
            qs = qs.filter(academic_year=academic_year)
        if semester:
            qs = qs.filter(semester=semester)
        activities = list(qs)

    activities_processed = 0
    items_created = 0
    items_updated = 0

    for act in activities:
        qa_list = act.get_qa_questions_list()
        if not qa_list:
            continue
        activities_processed += 1
        existing_by_no = {int(a.order_no or 1): a for a in act.answer_key_items.all()}
        updated_qa = []
        qa_changed = False

        for q in qa_list:
            q_no = int(q['no'])
            gen = generate_ai_answer_for_question(act, q.get('question', ''), order_no=q_no)
            ak = existing_by_no.get(q_no)
            if ak is None:
                ActivityAnswerKeyItem.objects.create(
                    activity=act,
                    order_no=q_no,
                    title=gen['title'],
                    content_html=gen['content_html'],
                    is_revealed=False,
                )
                items_created += 1
            elif overwrite or not (ak.content_html or '').strip():
                ak.title = gen['title']
                ak.content_html = gen['content_html']
                ak.save(update_fields=['title', 'content_html'])
                items_updated += 1

            cur_model = (q.get('model_answer') or '').strip()
            if overwrite or not cur_model:
                q_copy = dict(q)
                q_copy['model_answer'] = gen['plain_summary']
                updated_qa.append(q_copy)
                qa_changed = True
            else:
                updated_qa.append(q)

        if qa_changed:
            act.qa_questions_json = json.dumps(updated_qa, ensure_ascii=False)
            act.save(update_fields=['qa_questions_json'])

    return {
        'activities_processed': activities_processed,
        'items_created': items_created,
        'items_updated': items_updated,
    }


def build_itemized_process_analysis(q_item, ans_text, status, earned, max_pts):
    """วิเคราะห์กระบวนการตอบของนักเรียนรายข้อ (รูปแบบการคิด จุดเด่น จุดควรเสริม และเฉลยอ้างอิง)"""
    ans = (ans_text or '').strip()
    q_txt = str(q_item.get('question') or '').strip()
    model_ans = str(q_item.get('model_answer') or '').strip()
    has_code = bool(re.search(r'(#include|printf|scanf|int\s+|float\s+|if\s*\(|for\s*\(|while\s*\(|[;{}=%])', ans, re.IGNORECASE))
    has_digit = bool(re.search(r'\d', ans))
    has_steps = bool(re.search(r'(เช่น|เพราะ|ดังนั้น|1\.|2\.|→|คือ|ประกอบด้วย|ก่อน|หลัง)', ans))

    if status == 'empty' or not ans:
        thinking = 'ยังไม่ได้บันทึกคำตอบในข้อนี้ จึงยังไม่สามารถประเมินกระบวนการคิดได้'
        strengths = '-'
        missing = 'กรุณาศึกษาแนวเฉลยและทดลองเรียบเรียงคำตอบตามประเด็นคำถาม'
    elif status == 'warning':
        thinking = 'ตอบแบบสั้นหรือยังไม่ตรงกรอบแนวคิดหลักของคำถาม ยังไม่แสดงเหตุผลหรือขั้นตอนรองรับ'
        strengths = 'มีการส่งคำตอบเข้าสู่ระบบแล้ว'
        missing = 'ควรอธิบายความหมาย ขั้นตอน หรือยกตัวอย่างโค้ด/ผลลัพธ์ให้สอดคล้องกับโจทย์มากขึ้น'
    elif status == 'partial':
        thinking = 'จับประเด็นสำคัญได้ในระดับเบื้องต้น แต่ยังขาดการเชื่อมโยงเหตุผลหรือรายละเอียดเชิงลึก'
        s_parts = ['ระบุคำสำคัญเบื้องต้นได้ตรงประเด็น']
        if has_code:
            s_parts.append('มีการเขียนคำสั่ง/สัญลักษณ์ภาษาซีประกอบ')
        if has_digit:
            s_parts.append('มีตัวเลข/ผลลัพธ์ประกอบคำตอบ')
        strengths = ' · '.join(s_parts)
        missing = 'แนะนำให้เพิ่มคำอธิบายเหตุผล ตัวอย่างประกอบ หรือเทียบรายละเอียดกับแนวเฉลยให้ครบทุกประเด็น'
    else:
        s_parts = ['ตอบตรงประเด็นคำถาม']
        if has_code:
            s_parts.append('ใช้ไวยากรณ์/โค้ดประกอบชัดเจน')
        if has_steps:
            s_parts.append('เรียบเรียงเป็นเหตุเป็นผล/เป็นลำดับขั้น')
        if has_digit:
            s_parts.append('ระบุตัวเลขผลลัพธ์ถูกต้องสอดคล้อง')
        thinking = (
            'วิเคราะห์คำถามได้ตรงจุด อธิบายเชื่อมโยงหลักการและเหตุผลได้ครบถ้วน'
            if (has_steps or has_code) else
            'เข้าใจแก่นของคำถามและสื่อสารคำตอบได้ชัดเจนตรงประเด็น'
        )
        strengths = ' · '.join(s_parts)
        missing = 'ครบถ้วนดีมาก รักษามาตรฐานการอธิบายอย่างเป็นระบบต่อไป'

    return {
        'thinking_process': thinking,
        'strengths': strengths,
        'missing_points': missing,
        'model_hint': model_ans[:360] if model_ans else '',
    }
