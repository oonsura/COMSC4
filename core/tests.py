"""
ชุดทดสอบอัตโนมัติ (Automated Test Suite) สำหรับระบบ COMSC4
ครอบคลุมการตรวจสอบทุกเงื่อนไขตามสเปก:
1. นักเรียนล็อกอินด้วย Google OAuth รูปแบบ s[เลขประจำตัว 5 หลัก]@debsirin.ac.th, ปฏิเสธโดเมนอื่น, 1-Session Guard (เลือกใช้งานต่อที่อุปกรณ์ใหม่หรือคงอุปกรณ์เดิม), และการหมุน/Crop รูปโปรไฟล์
2. , C, D, E: บทเรียน, แบบทดสอบ AI, กิจกรรมการเรียนรู้, เช็คชื่อด้วยโค้ด + แผนผังที่นั่ง, และระบบกฎคะแนนอัตโนมัติ
3. (DSBasicSorting) เรียงลำดับข้อมูล, คำนวณคะแนน, และโหมดสอบแจกคะแนนบวกให้ผู้เล่นสูงสุด Top X คนแรก
4. (Bingo) สร้างตาราง Bingo, Guard ตรวจสอบการเลือกเลขของนักเรียน (ห้ามเลือกเลขมุม/ตรงกลาง และ Simulation Guard ห้ามเลือกเลขที่ทำให้ตัวเอง Bingo ทันที), และการแจกคะแนนผู้ชนะ
5. (Debsirin Lotto) สุ่มนักเรียนด้วยเลขประจำตัว 5 หลัก + บวกคะแนนอัตโนมัติ + ลบออกจากรายการสุ่มพร้อมบันทึกเหตุผล
"""
import base64
import io
import json
import shutil
import tempfile
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch
import openpyxl
from PIL import Image
from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .excel_import import import_students_from_preview, preview_students
from .models import (
    AcademicYear,
    AIQuiz, ActivityAnswerKeyItem, ActivityBulkGradeBatch, ActivityExtensionRequest,
    ActivityGradingTier, ActivityGroup, ActivityGroupMember,
    ActivityPresentationDraw, ActivitySubmission,
    AttendanceRecord, AttendanceSession,
    BingoCard, BingoDrawnNumber, BingoRoom, BingoWinner,
    Classroom, LabRoomLayout, LearningActivity, LessonContent, LottoResult, LottoSession,
    ScoreLog, ScorePeriod, ScoreRankTier, ScoreRule, SortingActivity, SortingExamRecord, SortingScore,
    StudentMaterialCheck, SystemSetting, User, UserSession,
)
from .services import (
    auto_close_expired_attendance_sessions,
    award_points_by_rule,
    build_auto_seat_numbers,
    compute_group_max_size,
    compute_student_period_scores,
    compute_student_rank_overview,
    draw_next_bingo_number,
    ensure_default_score_rank_tiers,
    get_effective_drawn_list_and_set,
    get_next_activity_bulk_grade_info,
    get_student_activity_access,
    resolve_score_rank,
    seed_initial_comsc4_data,
    seed_sample_activities_room01,
    validate_student_bingo_pick,
)


def _perform_mock_google_oauth(client, email, hd=None, email_verified=True, follow=False):
    """จำลอง Google OAuth 2.0 Authorization Code Flow จริง (start -> session state -> callback)"""
    setting = SystemSetting.get()
    if not setting.google_client_id:
        setting.google_client_id = 'test-client-id.apps.googleusercontent.com'
    if not setting.google_client_secret:
        setting.google_client_secret = 'test-client-secret'
    setting.save()

    client.get(reverse('core:google_oauth_login'))
    state = client.session.get('google_oauth_state', '')
    domain_hd = (email.split('@', 1)[1].lower() if (hd is None and '@' in email and email.lower().endswith('@debsirin.ac.th')) else (hd or ''))
    mocked_identity = {
        'email': email.lower(),
        'email_verified': email_verified,
        'hd': domain_hd,
        'sub': f'sub-{email.lower()}',
        'name': 'Google Verified User',
        'picture': '',
    }
    with patch('core.views.verify_google_oauth_code_and_fetch_identity', return_value=mocked_identity):
        return client.get(
            reverse('core:google_oauth_callback'),
            {'code': 'test_auth_code', 'state': state},
            follow=follow,
        )


class Comsc4FullSystemTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        seed_initial_comsc4_data()

    def setUp(self):
        from django.core.cache import cache
        cache.clear()

    def tearDown(self):
        from django.core.cache import cache
        cache.clear()
        super().tearDown()

    def test_module_a_google_oauth_and_single_session_choice(self):
        c1 = Client()
        # 1. ทดสอบปฏิเสธโดเมนที่ไม่ใช่ @debsirin.ac.th (หลังยืนยันกับ Google แล้ว)
        resp_bad = _perform_mock_google_oauth(c1, 's51443@gmail.com', hd='', follow=True)
        self.assertContains(resp_bad, 'ต้องใช้อีเมลโรงเรียนโดเมน @debsirin.ac.th เท่านั้น')

        # 2. ทดสอบล็อกอินสำเร็จด้วย s51443@debsirin.ac.th (นักเรียนจริงใน Room 01)
        resp_ok = _perform_mock_google_oauth(c1, 's51443@debsirin.ac.th', follow=True)
        self.assertEqual(resp_ok.status_code, 200)
        st = User.objects.get(student_id='51443')
        self.assertTrue(st.current_session_key)

        # 3. ทดสอบล็อกอินซ้ำจากอุปกรณ์ที่ 2 (c2) -> ระบบต้องพาไปหน้าเลือกอุปกรณ์ (session_conflict)
        c2 = Client()
        resp_conflict = _perform_mock_google_oauth(c2, 's51443@debsirin.ac.th', follow=False)
        self.assertRedirects(resp_conflict, reverse('core:session_conflict'))

        # 4. อุปกรณ์ที่ 2 เลือก "ใช้งานต่อที่อุปกรณ์ใหม่ (new_device)"
        resp_takeover = c2.post(reverse('core:session_conflict'), {'choice': 'new_device'}, follow=True)
        self.assertEqual(resp_takeover.status_code, 200)

        # 5. อุปกรณ์เดิม (c1) เมื่อเปิดหน้าแดชบอร์ดจะถูกเตะออกทันที
        resp_kicked = c1.get(reverse('core:student_dashboard'))
        self.assertRedirects(resp_kicked, reverse('core:login'))

    def test_module_a4_avatar_rotate_and_crop(self):
        c = Client()
        st = User.objects.get(student_id='51443')
        c.force_login(st)

        img = Image.new('RGB', (300, 200), color=(22, 163, 74))
        buf = io.BytesIO()
        img.save(buf, format='JPEG')
        b64_str = 'data:image/jpeg;base64,' + base64.b64encode(buf.getvalue()).decode('ascii')

        resp = c.post(reverse('core:student_profile'), {
            'action': 'upload_cropped_avatar',
            'cropped_image_data': b64_str,
            'rotate_deg': '90',
        }, follow=True)
        self.assertEqual(resp.status_code, 200)
        st.refresh_from_db()
        self.assertTrue(bool(st.profile_photo))

    def test_module_f_sorting_and_exam_top_x_reward(self):
        act = SortingActivity.objects.first()
        act.is_exam_mode = True
        act.top_x_reward = 2
        act.save()

        st1 = User.objects.get(student_id='51443')
        st2 = User.objects.exclude(student_id='51443').filter(role=User.ROLE_STUDENT).first()
        teacher = User.objects.filter(role=User.ROLE_TEACHER).first()

        c1 = Client()
        c1.force_login(st1)
        res = c1.post(reverse('core:api_sorting_submit', args=[act.id]), {
            'right_rounds': 7, 'attempts': 0, 'time_used': 14.0, 'unit_count': 7
        }).json()
        self.assertTrue(res['ok'])
        self.assertEqual(res['score'], 68.0)

        SortingScore.objects.create(
            activity=act, student=st2, score=55.0, time_used=25.0, attempts=1, status='completed', is_exam_mode=True)

        # ครูกดปิดโหมดสอบและแจกคะแนน Top X
        ct = Client()
        ct.force_login(teacher)
        ct.post(reverse('core:teacher_sorting_summary', args=[act.id]), {
            'action': 'reward_top_x', 'top_x_reward': 2
        })
        st1.refresh_from_db()
        self.assertGreater(st1.total_score, 0)

    def test_module_g_bingo_student_pick_guards_and_winner(self):
        room = BingoRoom.objects.first()
        room.size = 3
        room.number_range = '1-20'
        room.win_patterns = 'horizontal'
        room.allow_student_pick = True
        room.save()

        st = User.objects.get(student_id='51443')
        # ตาราง 3x3:
        # [ 1(มุม),  2,      3(มุม) ]
        # [ 4,       5(กลาง), 6      ]
        # [ 7(มุม),  8,      9(มุม) ]
        grid = [1, 2, 3, 4, 5, 6, 7, 8, 9]
        BingoCard.objects.update_or_create(
            room=room, student=st,
            defaults={'card_data': json.dumps(grid), 'is_locked': True})

        # 1) ทดสอบเลือกเลขที่ไม่อยู่ในตารางของตนเอง (15) -> ต้องถูกปฏิเสธ
        ok, msg = validate_student_bingo_pick(room, st, 15)
        self.assertFalse(ok)
        self.assertIn('ไม่ได้อยู่ในตาราง', msg)

        # 2) ทดสอบเลือกเลขตำแหน่งมุมตาราง (1) -> ต้องถูกปฏิเสธ
        ok, msg = validate_student_bingo_pick(room, st, 1)
        self.assertFalse(ok)
        self.assertIn('มุมตาราง', msg)

        # 3) ทดสอบเลือกเลขตำแหน่งกลางตาราง (5) -> ต้องถูกปฏิเสธ
        ok, msg = validate_student_bingo_pick(room, st, 5)
        self.assertFalse(ok)
        self.assertIn('กลางตาราง', msg)

        # 4) ทดสอบเลือกเลขปกติที่ไม่ใช่มุม/กลาง และยังไม่ทำให้ Bingo ทันที (เลข 4) -> ต้องผ่าน!
        ok, msg = validate_student_bingo_pick(room, st, 4)
        self.assertTrue(ok)

        # 5) ทดสอบ Simulation Guard: สมมติว่าเลข 4 และ 5 ถูกเปิดไปแล้วในแถวกลาง [4, 5, 6]
        # หากนักเรียนพยายามเลือกเลข 6 ซึ่งจะทำให้แถว [4, 5, 6] ชนะ Bingo ทันที -> ระบบต้องปฏิเสธ!
        BingoDrawnNumber.objects.create(room=room, number=4, drawn_by_mode='normal')
        BingoDrawnNumber.objects.create(room=room, number=5, drawn_by_mode='normal')
        ok_win, msg_win = validate_student_bingo_pick(room, st, 6)
        self.assertFalse(ok_win)
        self.assertIn('Simulation Guard', msg_win)

    def test_module_h_debsirin_lotto_draw_and_remove_reason(self):
        sess = LottoSession.objects.first()
        teacher = User.objects.filter(role=User.ROLE_TEACHER).first()
        ct = Client()
        ct.force_login(teacher)

        draw_res = ct.post(reverse('core:api_lotto_draw', args=[sess.id])).json()
        self.assertTrue(draw_res['ok'])
        self.assertEqual(len(draw_res['student_id']), 5)

        res_id = draw_res['result_id']
        rm_res = ct.post(reverse('core:api_lotto_remove_result', args=[sess.id]), {
            'result_id': res_id,
            'reason': 'นักเรียนลาป่วยไม่อยู่ในห้อง',
        }).json()
        self.assertTrue(rm_res['ok'])
        lotto_obj = LottoResult.objects.get(pk=res_id)
        self.assertTrue(lotto_obj.removed)
        self.assertEqual(lotto_obj.removed_reason, 'นักเรียนลาป่วยไม่อยู่ในห้อง')

    def test_csv_import_dscomposn_workflow(self):
        csv_path = Path(settings.BASE_DIR) / 'students_data.csv'
        self.assertTrue(csv_path.exists())

        with open(csv_path, 'rb') as fp:
            pdata = preview_students(fp)

        self.assertEqual(pdata['total'], 506)
        self.assertEqual(pdata['valid_count'], 506)
        self.assertEqual(pdata['invalid_count'], 0)
        res = import_students_from_preview(pdata)
        self.assertEqual(res['total'], 506)
        self.assertEqual(len(res['errors']), 0)

        teacher = User.objects.filter(role=User.ROLE_TEACHER).first()
        ct = Client()
        ct.force_login(teacher)
        with open(csv_path, 'rb') as fp:
            resp_prev = ct.post(reverse('core:teacher_import_students'), {'action': 'preview', 'file': fp})
            self.assertEqual(resp_prev.status_code, 200)
            self.assertContains(resp_prev, 'ตรวจสอบผลการอ่านข้อมูล (506 แถว)')
        resp_conf = ct.post(reverse('core:teacher_import_students'), {'action': 'confirm_import'}, follow=True)
        self.assertEqual(resp_conf.status_code, 200)
        self.assertContains(resp_conf, 'Import สำเร็จ')

    def test_bingo_custom_size_grade_wide_continuous_per_room(self):
        teacher = User.objects.filter(role=User.ROLE_TEACHER).first()
        ct = Client()
        ct.force_login(teacher)

        # สร้างห้อง Bingo ขนาดกำหนดเอง 6x6 เล่นพร้อมกันทั้งระดับ ต่อเนื่องไม่หยุด
        resp = ct.post(reverse('core:teacher_bingo_manage'), {
            'action': 'create_room',
            'title': 'Bingo 6x6 ทั้งระดับ ม.4',
            'is_grade_wide': '1',
            'continuous_play': '1',
            'size': '6',
            'number_range': '1-50',
            'win_patterns': ['horizontal'],
            'allow_student_pick': '1',
        })
        self.assertEqual(resp.status_code, 302)
        room = BingoRoom.objects.get(title='Bingo 6x6 ทั้งระดับ ม.4')
        self.assertEqual(room.size, 6)
        self.assertTrue(room.is_grade_wide)
        self.assertTrue(room.continuous_play)

        st_r1 = User.objects.filter(role=User.ROLE_STUDENT, room_code='01').first()
        st_r2 = User.objects.filter(role=User.ROLE_STUDENT, room_code='02').first()
        self.assertIsNotNone(st_r1)
        self.assertIsNotNone(st_r2)

        # ตาราง 6x6: แถวแรกของห้อง 01 คือ 1..6, แถวแรกของห้อง 02 คือ 7..12
        grid_r1 = list(range(1, 37))
        grid_r2 = list(range(7, 43))
        BingoCard.objects.create(room=room, student=st_r1, card_data=json.dumps(grid_r1), is_locked=True)
        BingoCard.objects.create(room=room, student=st_r2, card_data=json.dumps(grid_r2), is_locked=True)

        # ออกเลข 1..6 ให้ห้อง 01 ชนะก่อน -> เกมต้องยังเล่นต่อได้ (status == playing)
        for num in range(1, 7):
            draw_next_bingo_number(room, mode=BingoDrawnNumber.MODE_MANUAL, chosen_number=num, teacher=teacher)

        room.refresh_from_db()
        self.assertEqual(room.status, BingoRoom.STATUS_PLAYING)
        w1 = BingoWinner.objects.get(room=room, student=st_r1)
        self.assertEqual(w1.room_code, '01')
        self.assertEqual(w1.room_rank_order, 1)

        # ออกเลข 7..12 ต่อเนื่องเพื่อหาผู้ชนะของห้อง 02
        for num in range(7, 13):
            draw_next_bingo_number(room, mode=BingoDrawnNumber.MODE_MANUAL, chosen_number=num, teacher=teacher)

        room.refresh_from_db()
        self.assertEqual(room.status, BingoRoom.STATUS_PLAYING)
        w2 = BingoWinner.objects.get(room=room, student=st_r2)
        self.assertEqual(w2.room_code, '02')
        self.assertEqual(w2.room_rank_order, 1)

        # ครูกดเริ่มรอบใหม่ -> เลขที่ออกและผู้ชนะถูกล้างพร้อมเล่นรอบถัดไป
        ct.post(reverse('core:teacher_bingo_control', args=[room.id]), {'action': 'reset_drawn', 'confirm_password': '1234'})
        room.refresh_from_db()
        self.assertEqual(room.status, BingoRoom.STATUS_OPEN)
        self.assertEqual(room.drawn_numbers.count(), 0)
        self.assertEqual(room.winners.count(), 0)

    def test_classroom_seating_layout_customization(self):
        room = Classroom.objects.get(code='01')
        self.assertEqual(room.board_position, Classroom.BOARD_BOTTOM)
        self.assertEqual(room.get_row_order(), 'bottom_to_top')
        self.assertEqual(room.get_rows_sequence()[0], room.seat_rows)

        teacher = User.objects.filter(role=User.ROLE_TEACHER).first()
        ct = Client()
        ct.force_login(teacher)

        # สลับกระดานดำไปด้านบนแล้วกลับมาด้านล่าง
        ct.post(reverse('core:teacher_attendance'), {'action': 'quick_toggle_board', 'classroom_id': room.id})
        room.refresh_from_db()
        self.assertEqual(room.board_position, Classroom.BOARD_TOP)
        self.assertEqual(room.get_row_order(), 'top_to_bottom')

        ct.post(reverse('core:teacher_attendance'), {'action': 'quick_toggle_board', 'classroom_id': room.id})
        room.refresh_from_db()
        self.assertEqual(room.board_position, Classroom.BOARD_BOTTOM)
        self.assertEqual(room.get_row_order(), 'bottom_to_top')

        # ปรับขนาดผังเป็น 5x8, ตั้งป้ายชื่อ PC-01 ที่ 1_1, ปิดที่นั่ง 1_4 เป็นทางเดิน
        ct.post(reverse('core:teacher_attendance'), {
            'action': 'update_classroom_layout',
            'classroom_id': room.id,
            'seat_rows': '5',
            'seat_cols': '8',
            'board_position': 'bottom',
            'row_order': 'bottom_to_top',
            'disabled_seats_csv': '',
        })
        ct.post(reverse('core:teacher_attendance'), {
            'action': 'set_seat_label',
            'classroom_id': room.id,
            'seat_key': '1_1',
            'seat_label': 'PC-01',
        })
        ct.post(reverse('core:teacher_attendance'), {
            'action': 'toggle_single_seat',
            'classroom_id': room.id,
            'seat_key': '1_4',
        })

        room.refresh_from_db()
        self.assertEqual(room.seat_rows, 5)
        self.assertEqual(room.seat_cols, 8)
        self.assertEqual(room.get_custom_labels_dict().get('1_1'), 'PC-01')
        self.assertIn('1_4', room.get_disabled_seats_set())

        # นักเรียนเช็คชื่อ: ที่นั่งทางเดิน (1_4) ต้องถูกปฏิเสธ, ที่นั่งปกติ (1_1) ต้องสำเร็จ
        sess = AttendanceSession.objects.create(
            classroom=room, title='ทดสอบผังที่นั่ง', check_in_code='TEST99', is_open=True, created_by=teacher)
        st = User.objects.filter(role=User.ROLE_STUDENT, room_code='01').first()
        cs = Client()
        cs.force_login(st)

        resp_disabled = cs.post(reverse('core:student_attendance'), {
            'check_in_code': 'TEST99', 'seat_row': 1, 'seat_col': 4
        }, follow=True)
        self.assertContains(resp_disabled, 'ทางเดินหรือที่นั่งที่ปิดใช้งาน')
        self.assertFalse(AttendanceRecord.objects.filter(session=sess, student=st).exists())

        resp_ok = cs.post(reverse('core:student_attendance'), {
            'check_in_code': 'TEST99', 'seat_row': 1, 'seat_col': 1
        }, follow=True)
        self.assertContains(resp_ok, 'เช็คชื่อสำเร็จ')
        self.assertTrue(AttendanceRecord.objects.filter(session=sess, student=st, seat_row=1, seat_col=1).exists())

    def test_special_student_99999_login_and_last_class_number(self):
        st99 = User.objects.get(student_id='99999')
        self.assertEqual(st99.username, '99999')
        self.assertEqual(st99.title_prefix, 'นาย')
        self.assertEqual(st99.first_name, 'สมชาย')
        self.assertEqual(st99.last_name, 'ใจดี')
        self.assertEqual(st99.room_code, '01')
        self.assertTrue(st99.allow_password_login)

        room01_students = User.objects.filter(role=User.ROLE_STUDENT, room_code='01').order_by('class_number')
        self.assertEqual(room01_students.count(), 30)
        self.assertEqual(room01_students.last().student_id, '99999')
        self.assertEqual(st99.class_number, 30)

        # ล็อกอินกรณีพิเศษด้วย username=99999, password=1234
        c = Client()
        resp = c.post(reverse('core:login'), {
            'login_mode': 'staff', 'username': '99999', 'password': '1234'
        }, follow=True)
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'สมชาย ใจดี')

        # นักเรียนปกติที่ไม่มีสิทธิ์ allow_password_login ห้ามล็อกอินด้วยรหัสผ่าน
        normal_st = User.objects.get(student_id='51443')
        normal_st.set_password('1234')
        normal_st.save()
        c_norm = Client()
        resp_norm = c_norm.post(reverse('core:login'), {
            'login_mode': 'staff', 'username': 's51443', 'password': '1234'
        }, follow=True)
        self.assertContains(resp_norm, 'เฉพาะผู้ดูแลหรือบัญชีกรณีพิเศษเท่านั้น')

    def test_dsbasicsorting_form1_form2_parity_and_no_numericupdown(self):
        act = SortingActivity.objects.first()
        st99 = User.objects.get(student_id='99999')
        teacher = User.objects.filter(role=User.ROLE_TEACHER).first()

        cs = Client()
        cs.force_login(st99)
        ct = Client()
        ct.force_login(teacher)

        # 1. ตรวจสอบว่าไม่มี <input type="number"> (numericUpDown) ในหน้าเกม Sorting ทั้งฝั่งนักเรียนและครู
        for html_resp in [
            cs.get(reverse('core:student_sorting')),
            ct.get(reverse('core:teacher_sorting_manage')),
            ct.get(reverse('core:teacher_sorting_summary', args=[act.id])),
        ]:
            self.assertEqual(html_resp.status_code, 200)
            body_text = html_resp.content.decode('utf-8')
            self.assertNotIn('type="number"', body_text)
            self.assertNotIn("type='number'", body_text)

        # 2. นักเรียนส่ง heartbeat ออนไลน์ -> ครูเห็นใน listBox1 (players)
        hb1 = cs.post(reverse('core:api_sorting_heartbeat', args=[act.id])).json()
        self.assertTrue(hb1['ok'])
        board1 = ct.get(reverse('core:api_sorting_live_board', args=[act.id])).json()
        self.assertEqual(board1['online_count'], 1)
        self.assertEqual(board1['players'][0]['student_id'], '99999')
        self.assertEqual(board1['players'][0]['state'], 'online')

        # 3. ครูกด PLAY สั่งเริ่มพร้อมกัน (สุ่ม 5-9 ตัว = 4, Bubble, น้อย>>มาก)
        play_res = ct.post(reverse('core:api_sorting_broadcast_play', args=[act.id]), {
            'sort_type': 'bubble', 'sort_order': 'asc', 'unit_count': 4, 'room_code': ''
        }).json()
        self.assertTrue(play_res['ok'])
        hb2 = cs.post(reverse('core:api_sorting_heartbeat', args=[act.id])).json()
        self.assertEqual(hb2['broadcast_seq'], play_res['broadcast_seq'])
        self.assertEqual(hb2['session_no'], play_res['session_no'])

        # 4. นักเรียนเริ่มทำและส่ง Progress -> ครูเห็นกำลังทำรอบ
        cs.post(reverse('core:api_sorting_progress', args=[act.id]), {
            'current_round': 3, 'total_rounds': 7, 'attempts': 1, 'time_used': 8
        })
        board2 = ct.get(reverse('core:api_sorting_live_board', args=[act.id])).json()
        self.assertEqual(board2['players'][0]['state'], 'playing')
        self.assertIn('กำลังทำรอบ 3/7', board2['players'][0]['status_text'])

        # 5. นักเรียนส่งคะแนน 2 รอบติดกัน -> คะแนนสะสมต้องรวมกัน และ listBox2 มี 1 แถว ส่วน listBox3 มีครบ 2 รอบ
        sub1 = cs.post(reverse('core:api_sorting_submit', args=[act.id]), {
            'right_rounds': 7, 'attempts': 0, 'time_used': 14.0, 'unit_count': 7,
            'sort_type': 'bubble', 'sort_order': 'asc', 'session_no': play_res['session_no']
        }).json()
        self.assertEqual(sub1['score'], 68.0)
        self.assertEqual(sub1['cumulative_score'], 68.0)

        sub2 = cs.post(reverse('core:api_sorting_submit', args=[act.id]), {
            'right_rounds': 5, 'attempts': 1, 'time_used': 10.0, 'unit_count': 5,
            'sort_type': 'selection', 'sort_order': 'desc', 'session_no': play_res['session_no']
        }).json()
        self.assertEqual(sub2['score'], 46.0)
        self.assertEqual(sub2['cumulative_score'], 114.0)
        self.assertEqual(sub2['play_round_no'], 2)

        board3 = ct.get(reverse('core:api_sorting_live_board', args=[act.id])).json()
        self.assertEqual(len(board3['leaderboard']), 1)
        self.assertEqual(board3['leaderboard'][0]['cumulative_score'], 114.0)

        hist_res = ct.get(reverse('core:api_sorting_student_history', args=[act.id, st99.pk])).json()
        self.assertEqual(len(hist_res['rounds']), 2)
        self.assertEqual(hist_res['cumulative_score'], 114.0)

        # 6. Export CSV
        csv_resp = ct.get(reverse('core:teacher_sorting_export_csv', args=[act.id]))
        self.assertEqual(csv_resp.status_code, 200)
        csv_text = csv_resp.content.decode('utf-8-sig')
        self.assertIn('สมชาย ใจดี', csv_text)
        self.assertIn('114.0', csv_text)

    def test_bingo_per_room_draw_filter_and_hit_statistics(self):
        teacher = User.objects.filter(role=User.ROLE_TEACHER).first()
        ct = Client()
        ct.force_login(teacher)

        room = BingoRoom.objects.create(
            title='Bingo แยกออกเลขรายห้อง & สถิติ',
            is_grade_wide=True,
            continuous_play=True,
            size=3,
            number_range='1-20',
            win_patterns='horizontal',
            status=BingoRoom.STATUS_OPEN,
            created_by=teacher,)

        r1_students = list(User.objects.filter(role=User.ROLE_STUDENT, room_code='01').order_by('class_number')[:2])
        r2_student = User.objects.filter(role=User.ROLE_STUDENT, room_code='02').order_by('class_number').first()
        BingoCard.objects.create(room=room, student=r1_students[0], card_data=json.dumps([1, 2, 3, 4, 5, 6, 7, 8, 9]), is_locked=True)
        BingoCard.objects.create(room=room, student=r1_students[1], card_data=json.dumps([10, 11, 12, 13, 14, 15, 16, 17, 18]), is_locked=True)
        BingoCard.objects.create(room=room, student=r2_student, card_data=json.dumps([1, 10, 11, 12, 13, 14, 15, 16, 17]), is_locked=True)

        # 1. ออกเลข 1 เฉพาะห้อง 01 -> ต้องนับคนได้รับเลขเฉพาะห้อง 01 (1 จาก 2 คน = 50%)
        d1 = ct.post(reverse('core:api_bingo_draw', args=[room.id]), {
            'mode': BingoDrawnNumber.MODE_MANUAL, 'number': 1, 'target_room_code': '01'
        }).json()
        self.assertTrue(d1['ok'])
        self.assertEqual(d1['hit_stats']['hit_count'], 1)
        self.assertEqual(d1['hit_stats']['eligible_cards_count'], 2)
        self.assertEqual(d1['hit_stats']['hit_percent'], 50.0)

        # ห้อง 01 เห็นเลข 1 แต่ห้อง 02 ยังไม่เห็นเลข 1
        state_r1 = ct.get(reverse('core:api_bingo_state', args=[room.id]) + '?room_filter=01').json()
        state_r2 = ct.get(reverse('core:api_bingo_state', args=[room.id]) + '?room_filter=02').json()
        self.assertIn(1, state_r1['drawn_numbers'])
        self.assertNotIn(1, state_r2['drawn_numbers'])

        # 2. ห้อง 02 ออกเลข 1 แยกต่างหากได้ และสถิติของห้อง 02 คือ 1 จาก 1 คน = 100%
        d2 = ct.post(reverse('core:api_bingo_draw', args=[room.id]), {
            'mode': BingoDrawnNumber.MODE_MANUAL, 'number': 1, 'target_room_code': '02'
        }).json()
        self.assertTrue(d2['ok'])
        self.assertEqual(d2['hit_stats']['hit_count'], 1)
        self.assertEqual(d2['hit_stats']['eligible_cards_count'], 1)
        self.assertEqual(d2['hit_stats']['hit_percent'], 100.0)

        # 3. ออกเลข 10 แบบทั้งระดับ ('all') -> มีผู้ได้รับ 2 จาก 3 ตาราง และทุกห้องเห็นเลข 10
        d3 = ct.post(reverse('core:api_bingo_draw', args=[room.id]), {
            'mode': BingoDrawnNumber.MODE_MANUAL, 'number': 10, 'target_room_code': 'all'
        }).json()
        self.assertTrue(d3['ok'])
        self.assertEqual(d3['hit_stats']['hit_count'], 2)
        self.assertEqual(d3['hit_stats']['eligible_cards_count'], 3)

        eff_r1, _ = get_effective_drawn_list_and_set(room, '01')
        eff_r2, _ = get_effective_drawn_list_and_set(room, '02')
        self.assertEqual(eff_r1, [1, 10])
        self.assertEqual(eff_r2, [1, 10])

        # 4. ล้างเฉพาะเลขของห้อง 01 -> เลข 1 ของห้อง 01 หายไป แต่เลข 1 ของห้อง 02 และเลข 10 ทั้งระดับยังอยู่
        ct.post(reverse('core:teacher_bingo_control', args=[room.id]), {
            'action': 'reset_drawn', 'reset_scope': '01', 'room_filter': '01', 'confirm_password': '1234',
        })
        eff_r1_after, _ = get_effective_drawn_list_and_set(room, '01')
        eff_r2_after, _ = get_effective_drawn_list_and_set(room, '02')
        self.assertEqual(eff_r1_after, [10])
        self.assertEqual(eff_r2_after, [1, 10])

    def test_no_module_word_and_thai_sorting_names(self):
        # 1. ต้องไม่มีคำว่า "โมดูล" ในเทมเพลตใดๆ เลย
        tpl_root = Path(settings.BASE_DIR) / 'templates'
        for p in tpl_root.rglob('*.html'):
            content = p.read_text(encoding='utf-8')
            self.assertNotIn('โมดูล', content, f'Found โมดูล in template: {p}')

        # 2. ชื่อเรียงลำดับต้องมีภาษาไทยทั้งหน้า Sorting ของนักเรียนและผู้ดูแล
        st99 = User.objects.get(student_id='99999')
        teacher = User.objects.filter(role=User.ROLE_TEACHER).first()
        cs = Client()
        cs.force_login(st99)
        ct = Client()
        ct.force_login(teacher)

        for resp in [
            cs.get(reverse('core:student_sorting')),
            ct.get(reverse('core:teacher_sorting_manage')),
        ]:
            self.assertEqual(resp.status_code, 200)
            body = resp.content.decode('utf-8')
            self.assertNotIn('โมดูล', body)
            self.assertIn('ฟองสบู่', body)
            self.assertIn('แบบเลือก', body)
            self.assertIn('แบบแทรก', body)

    def test_seating_designer_seat_numbers_optional_and_live_login(self):
        room01 = Classroom.objects.get(code='01')
        teacher = User.objects.filter(role=User.ROLE_TEACHER).first()
        ct = Client()
        ct.force_login(teacher)

        # ออกแบบแผนผังใหม่: ระบุ 1_1 ให้เลขที่ 30 (นายสมชาย 99999), ส่วน 1_2 ไม่ระบุเลขที่ (เว้นว่าง), ปิด 1_3
        resp = ct.post(reverse('core:teacher_attendance'), {
            'action': 'save_seat_design_bulk',
            'classroom_id': room01.id,
            'seat_num_1_1': '30',
            'seat_lbl_1_1': 'PC-SPECIAL',
            'seat_num_1_2': '',
            'seat_lbl_1_2': 'เครื่องสำรอง',
            'seat_dis_1_3': '1',
        }, follow=True)
        self.assertEqual(resp.status_code, 200)

        room01.refresh_from_db()
        s_nums = room01.get_seat_numbers_dict()
        self.assertEqual(s_nums.get('1_1'), 30)
        self.assertNotIn('1_2', s_nums)
        self.assertIn('1_3', room01.get_disabled_seats_set())

        # นักเรียน 99999 ล็อกอินเข้ามา -> ผู้ดูแลต้องเห็นในแผนผังและรายชื่อ Login สดทันที
        cs = Client()
        login_resp = cs.post(reverse('core:login'), {
            'login_mode': 'staff', 'username': '99999', 'password': '1234'
        }, follow=True)
        self.assertEqual(login_resp.status_code, 200)

        snap = ct.get(reverse('core:api_classroom_seating_live', args=[room01.id])).json()
        self.assertTrue(snap['ok'])
        self.assertGreaterEqual(snap['summary']['online_count'], 1)
        seat_1_1 = snap['seats']['1_1']
        self.assertIsNotNone(seat_1_1['student'])
        self.assertEqual(seat_1_1['student']['student_id'], '99999')
        self.assertTrue(seat_1_1['student']['is_online'])
        self.assertIsNone(snap['seats']['1_2']['assigned_number'])

    def test_seat_click_book_notebook_check_awards_and_toggles_points(self):
        room01 = Classroom.objects.get(code='01')
        teacher = User.objects.filter(role=User.ROLE_TEACHER).first()
        st99 = User.objects.get(student_id='99999')
        start_score = float(st99.total_score or 0.0)

        ct = Client()
        ct.force_login(teacher)

        # กำหนดให้ 1_1 เป็นเลขที่ 30 (99999)
        ct.post(reverse('core:teacher_attendance'), {
            'action': 'save_seat_design_bulk',
            'classroom_id': room01.id,
            'seat_num_1_1': '30',
        })

        # 1. คลิกเช็ค "หนังสือ" ที่ตำแหน่ง 1_1 -> +1 คะแนน
        r1 = ct.post(reverse('core:api_classroom_seat_check', args=[room01.id]), {
            'seat_row': 1, 'seat_col': 1, 'check_type': 'toggle_book'
        }).json()
        self.assertTrue(r1['ok'])
        self.assertTrue(r1['has_book'])
        self.assertFalse(r1['has_notebook'])
        st99.refresh_from_db()
        self.assertEqual(st99.total_score, start_score + 1.0)

        # 2. คลิกเช็ค "สมุด" เพิ่ม -> +1 คะแนน (รวม +2)
        r2 = ct.post(reverse('core:api_classroom_seat_check', args=[room01.id]), {
            'seat_row': 1, 'seat_col': 1, 'check_type': 'toggle_notebook'
        }).json()
        self.assertTrue(r2['ok'])
        self.assertTrue(r2['has_book'])
        self.assertTrue(r2['has_notebook'])
        st99.refresh_from_db()
        self.assertEqual(st99.total_score, start_score + 2.0)

        # 3. คลิกยกเลิก "หนังสือ" -> คะแนนหนังสือลดกลับลงมา +1.0
        r3 = ct.post(reverse('core:api_classroom_seat_check', args=[room01.id]), {
            'seat_row': 1, 'seat_col': 1, 'check_type': 'toggle_book'
        }).json()
        self.assertTrue(r3['ok'])
        self.assertFalse(r3['has_book'])
        self.assertTrue(r3['has_notebook'])
        st99.refresh_from_db()
        self.assertEqual(st99.total_score, start_score + 1.0)
        self.assertTrue(StudentMaterialCheck.objects.filter(classroom=room01, student=st99, has_notebook=True, has_book=False).exists())

    def test_score_rule_full_crud_including_auto_rules(self):
        teacher = User.objects.filter(role=User.ROLE_TEACHER).first()
        ct = Client()
        ct.force_login(teacher)

        # 1. สร้างกฎคะแนนใหม่
        resp_c = ct.post(reverse('core:teacher_scores'), {
            'action': 'create_rule',
            'name': 'ช่วยงานพิเศษครู',
            'rule_type': ScoreRule.TYPE_PLUS,
            'points': '3.5',
            'note': 'กฎทดสอบ',
        }, follow=True)
        self.assertEqual(resp_c.status_code, 200)
        new_rule = ScoreRule.objects.get(name='ช่วยงานพิเศษครู')
        self.assertEqual(new_rule.points, 3.5)

        # 2. แก้ไขกฎคะแนนเดิม (รวมกฎอัตโนมัติจากระบบเกมเช่น bingo_winner)
        bingo_rule = ScoreRule.objects.get(code='bingo_winner')
        ct.post(reverse('core:teacher_scores'), {
            'action': 'update_rule',
            'rule_id': bingo_rule.id,
            'name': 'ชนะเกม Bingo (ปรับแล้ว)',
            'rule_type': ScoreRule.TYPE_PLUS,
            'points': '4.0',
            'note': 'แก้จากหน้าเว็บ',
            'is_auto': '1',
            'is_active': '1',
        })
        bingo_rule.refresh_from_db()
        self.assertEqual(bingo_rule.name, 'ชนะเกม Bingo (ปรับแล้ว)')
        self.assertEqual(bingo_rule.points, 4.0)

        # 3. ลบกฎคะแนน
        ct.post(reverse('core:teacher_scores'), {
            'action': 'delete_rule',
            'rule_id': new_rule.id,
        })
        self.assertFalse(ScoreRule.objects.filter(pk=new_rule.id).exists())

    def test_score_periods_plus_minus_finalize_lock_and_multi_activity_move(self):
        teacher = User.objects.filter(role=User.ROLE_TEACHER).first()
        st99 = User.objects.get(student_id='99999')
        ct = Client()
        ct.force_login(teacher)

        p1 = ScorePeriod.objects.get(order_no=1)
        p2 = ScorePeriod.objects.get(order_no=2)
        act1 = LearningActivity.objects.get(title__startswith='กิจกรรมที่ 1:')
        act2 = LearningActivity.objects.get(title__startswith='กิจกรรมที่ 2:')

        # 1. ช่วงที่ 1 มี >1 กิจกรรม และย้าย act2 ไป-มาระหว่างช่วงที่ 1 กับช่วงที่ 2 ได้
        self.assertEqual(act1.score_period_id, p1.id)
        self.assertEqual(act2.score_period_id, p1.id)
        ct.post(reverse('core:teacher_scores'), {
            'action': 'assign_period_activities',
            'target_period_id': p2.id,
            'activity_ids': [act2.id],
        })
        act2.refresh_from_db()
        self.assertEqual(act2.score_period_id, p2.id)

        # ย้าย act2 กลับมาช่วงที่ 1
        ct.post(reverse('core:teacher_activities'), {
            'action': 'update_activity_period',
            'target_activity_id': act2.id,
            'score_period_id': p1.id,
        })
        act2.refresh_from_db()
        self.assertEqual(act2.score_period_id, p1.id)

        # 2. บวก/ลบคะแนนในช่วงที่ 1
        ct.post(reverse('core:teacher_scores'), {
            'action': 'award_student', 'student_id': st99.id, 'target_period_id': p1.id,
            'custom_points': '2', 'custom_type': 'plus', 'custom_reason': 'บวกช่วง 1'
        })
        ct.post(reverse('core:teacher_scores'), {
            'action': 'award_student', 'student_id': st99.id, 'target_period_id': p1.id,
            'custom_points': '1', 'custom_type': 'minus', 'custom_reason': 'ลบช่วง 1'
        })

        # 3. กดสรุปคะแนนช่วงที่ 1 -> ล็อกทันที ห้ามบวก/ลบในส่วนนี้ได้อีก!
        ct.post(reverse('core:teacher_scores'), {
            'action': 'finalize_period', 'target_period_id': p1.id,
        })
        p1.refresh_from_db()
        self.assertTrue(p1.is_finalized)

        logs_before = ScoreLog.objects.filter(student=st99, score_period=p1).count()
        resp_blocked = ct.post(reverse('core:teacher_scores'), {
            'action': 'award_student', 'student_id': st99.id, 'target_period_id': p1.id,
            'custom_points': '5', 'custom_type': 'plus', 'custom_reason': 'ห้ามเข้าช่วง 1'
        }, follow=True)
        self.assertContains(resp_blocked, 'สรุปคะแนนและล็อกไว้แล้ว')
        self.assertEqual(ScoreLog.objects.filter(student=st99, score_period=p1).count(), logs_before)

        with self.assertRaises(ValueError):
            ScoreLog.objects.create(student=st99, score_period=p1, points=1.0, reason='blocked')

        # 4. ต้องไปบวก/ลบในช่วงถัดไป (p2)
        ct.post(reverse('core:teacher_scores'), {
            'action': 'award_student', 'student_id': st99.id, 'target_period_id': p2.id,
            'custom_points': '3', 'custom_type': 'plus', 'custom_reason': 'บวกช่วง 2'
        })
        self.assertTrue(ScoreLog.objects.filter(student=st99, score_period=p2, points=3.0).exists())

        # การให้คะแนนอัตโนมัติ (ไม่ระบุ period) ต้องเข้าช่วงที่ 2 อัตโนมัติด้วย
        log_auto = award_points_by_rule(st99, 'active_answer', 'ตอบคำถาม', 1.0, 'manual')
        self.assertEqual(log_auto.score_period_id, p2.id)

    def test_presentation_randomizer_counts_same_day_no_repeat_inspect_remove_grade(self):
        teacher = User.objects.filter(role=User.ROLE_TEACHER).first()
        ct = Client()
        ct.force_login(teacher)

        act1 = LearningActivity.objects.get(title__startswith='กิจกรรมที่ 1:')
        act2 = LearningActivity.objects.get(title__startswith='กิจกรรมที่ 2:')

        # 1. ตรวจสอบจำนวนผู้ส่งตัวอย่างของห้อง 4/1: กิจกรรมที่ 1 = 28/30, กิจกรรมที่ 2 = 30/30 (มีรูปผลไม้จริง)
        r01_total = User.objects.filter(role=User.ROLE_STUDENT, room_code='01').count()
        self.assertEqual(r01_total, 30)
        self.assertEqual(ActivitySubmission.objects.filter(activity=act1, student__room_code='01').count(), 28)
        self.assertEqual(ActivitySubmission.objects.filter(activity=act2, student__room_code='01').count(), 30)
        sample_img_sub = ActivitySubmission.objects.filter(activity=act2, student__room_code='01').first()
        self.assertTrue(bool(sample_img_sub.work_file))

        # หน้าเว็บแสดงจำนวนผู้ส่งแล้ว 28 / 30 คน บนเมนูนำเสนอใบงาน
        page1 = ct.get(reverse('core:teacher_presentations') + f'?room=01&activity_id={act1.id}')
        self.assertEqual(page1.status_code, 200)
        self.assertContains(page1, '28 / 30 คน')

        # 2. สุ่ม 3 คนแรกเข้า List ตรวจสอบก่อนให้คะแนน
        ct.post(reverse('core:teacher_presentations'), {
            'action': 'random_present',
            'room': '01',
            'activity_id': act1.id,
            'draw_count': 3,
            'draw_mode': 'continue',
        })
        draws_1 = list(ActivityPresentationDraw.objects.filter(activity=act1, is_removed=False))
        self.assertEqual(len(draws_1), 3)
        self.assertEqual(len({d.student_id for d in draws_1}), 3)
        self.assertTrue(all(not d.is_graded for d in draws_1))  # ยังไม่ให้คะแนนทันที จนกว่าครูจะตรวจสอบและกดให้คะแนน

        # 3. นำรายชื่อ 1 คนออกจาก List ตรวจสอบ
        removed_target = draws_1[0]
        ct.post(reverse('core:teacher_presentations'), {
            'action': 'remove_draw',
            'room': '01',
            'activity_id': act1.id,
            'draw_id': removed_target.id,
            'removed_reason': 'ไม่อยู่ในห้อง',
        })
        removed_target.refresh_from_db()
        self.assertTrue(removed_target.is_removed)

        # 4. สุ่มต่อในกิจกรรมที่ 2 ในรอบเดียวกัน -> ต้องไม่ซ้ำกับทั้ง 3 คนที่สุ่มไปแล้ว!
        ct.post(reverse('core:teacher_presentations'), {
            'action': 'random_present',
            'room': '01',
            'activity_id': act2.id,
            'draw_count': 3,
            'draw_mode': 'continue',
        })
        draws_2 = list(ActivityPresentationDraw.objects.filter(activity=act2, is_removed=False))
        self.assertEqual(len(draws_2), 3)
        ids_1 = {d.student_id for d in draws_1}
        ids_2 = {d.student_id for d in draws_2}
        self.assertTrue(ids_1.isdisjoint(ids_2))

        # 5. กดให้คะแนนคนที่ตรวจสอบแล้วใน List
        graded_target = draws_1[1]
        old_score = float(graded_target.student.total_score or 0.0)
        ct.post(reverse('core:teacher_presentations'), {
            'action': 'grade_draw',
            'room': '01',
            'activity_id': act1.id,
            'draw_id': graded_target.id,
            'score_awarded': '5',
            'feedback': 'ตอบดีมาก',
        })
        graded_target.refresh_from_db()
        graded_target.student.refresh_from_db()
        self.assertTrue(graded_target.is_graded)
        self.assertEqual(graded_target.score_awarded, 5.0)
        self.assertEqual(graded_target.student.total_score, old_score + 5.0)

    def test_build_auto_seat_numbers_vertical_variants_and_even_split(self):
        # 1. Default vertical front->back skipping disabled seat
        res_v = build_auto_seat_numbers(
            4, 3, [1, 2, 3, 4, 5],
            disabled_seats={'2_1'},
            direction='col_front_to_back',
        )
        self.assertEqual(res_v, {'1_1': 1, '3_1': 2, '4_1': 3, '1_2': 4, '2_2': 5})

        # 2. Back->front vertical
        res_b2f = build_auto_seat_numbers(3, 2, [1, 2, 3, 4], direction='col_back_to_front')
        self.assertEqual(res_b2f, {'3_1': 1, '2_1': 2, '1_1': 3, '3_2': 4})

        # 3. RTL front->back vertical
        res_rtl = build_auto_seat_numbers(3, 2, [1, 2, 3, 4], direction='col_front_to_back_rtl')
        self.assertEqual(res_rtl, {'1_2': 1, '2_2': 2, '3_2': 3, '1_1': 4})

        # 4. RTL back->front vertical
        res_rtl_b2f = build_auto_seat_numbers(3, 2, [1, 2, 3, 4], direction='col_back_to_front_rtl')
        self.assertEqual(res_rtl_b2f, {'3_2': 1, '2_2': 2, '1_2': 3, '3_1': 4})

        # 5. Snake vertical with per_col=2 cap (2nd col reverses within first 2 front seats)
        res_snake = build_auto_seat_numbers(4, 2, [1, 2, 3, 4], direction='col_snake', per_col=2)
        self.assertEqual(res_snake, {'1_1': 1, '2_1': 2, '2_2': 3, '1_2': 4})

        # 6. Horizontal fallback
        res_row = build_auto_seat_numbers(2, 3, [1, 2, 3, 4], direction='row_front_to_back')
        self.assertEqual(res_row, {'1_1': 1, '1_2': 2, '1_3': 3, '2_1': 4})

        # 7. Fixed per_col=5 on 10x6 room for 30 students -> 5 per column
        res_p5 = build_auto_seat_numbers(10, 6, list(range(1, 31)), direction='col_front_to_back', per_col=5)
        self.assertEqual(len(res_p5), 30)
        self.assertEqual(res_p5['1_1'], 1)
        self.assertEqual(res_p5['5_1'], 5)
        self.assertNotIn('6_1', res_p5)
        self.assertEqual(res_p5['1_2'], 6)
        self.assertEqual(res_p5['5_6'], 30)

        # 8. Even split with carryover when col 1 has fewer enabled seats
        res_even = build_auto_seat_numbers(
            4, 3, list(range(1, 10)),
            disabled_seats={'3_1', '4_1'},  # col 1 has only 2 enabled seats, cols 2 & 3 have 4 each
            direction='col_front_to_back',
            per_col='even',
        )
        self.assertEqual(len(res_even), 9)
        self.assertEqual(res_even['1_1'], 1)
        self.assertEqual(res_even['2_1'], 2)
        self.assertEqual(res_even['4_2'], 6)
        self.assertEqual(res_even['3_3'], 9)

    def test_teacher_vertical_auto_assign_copy_layout_and_compact_views(self):
        room01 = Classroom.objects.get(code='01')
        room02 = Classroom.objects.get(code='02')
        teacher = User.objects.filter(role=User.ROLE_TEACHER).first()
        ct = Client()
        ct.force_login(teacher)

        # Make room01 a 10x6 classroom with no disabled seats first
        ct.post(reverse('core:teacher_attendance'), {
            'action': 'update_classroom_layout',
            'classroom_id': room01.id,
            'seat_rows': '10',
            'seat_cols': '6',
            'board_position': 'bottom',
            'row_order': 'bottom_to_top',
            'disabled_seats_csv': '',
        })

        # Default vertical auto_assign_seat_numbers (1_1=1, 2_1=2, ..., 10_1=10, 1_2=11)
        ct.post(reverse('core:teacher_attendance'), {
            'action': 'auto_assign_seat_numbers',
            'classroom_id': room01.id,
        })
        room01.refresh_from_db()
        nums = room01.get_seat_numbers_dict()
        self.assertEqual(nums.get('1_1'), 1)
        self.assertEqual(nums.get('2_1'), 2)
        self.assertEqual(nums.get('10_1'), 10)
        self.assertEqual(nums.get('1_2'), 11)

        # Custom direction & per_col=5 + disabled seat + custom 2-digit numbers & machine labels via bulk save
        ct.post(reverse('core:teacher_attendance'), {
            'action': 'save_seat_design_bulk',
            'classroom_id': room01.id,
            'seat_num_1_1': '01',
            'seat_lbl_1_1': '01',
            'seat_num_2_1': '09',
            'seat_lbl_2_1': '02',
            'seat_num_3_1': '30',
            'seat_dis_1_3': '1',
        })
        room01.refresh_from_db()
        self.assertEqual(room01.get_seat_numbers_dict().get('1_1'), 1)
        self.assertEqual(room01.get_seat_numbers_dict().get('2_1'), 9)
        self.assertEqual(room01.get_seat_numbers_dict().get('3_1'), 30)
        self.assertEqual(room01.get_custom_labels_dict().get('1_1'), '01')
        self.assertEqual(room01.get_custom_labels_dict().get('2_1'), '02')

        # api_classroom_seating_live returns custom_label
        snap_live = ct.get(reverse('core:api_classroom_seating_live', args=[room01.id])).json()
        self.assertEqual(snap_live['seats']['1_1']['custom_label'], '01')
        self.assertEqual(snap_live['seats']['2_1']['custom_label'], '02')

        ct.post(reverse('core:teacher_attendance'), {
            'action': 'auto_assign_seat_numbers',
            'classroom_id': room01.id,
            'direction': 'col_front_to_back',
            'per_col': '5',
        })
        room01.refresh_from_db()
        nums_p5 = room01.get_seat_numbers_dict()
        self.assertEqual(nums_p5.get('1_1'), 1)
        self.assertEqual(nums_p5.get('5_1'), 5)
        self.assertIsNone(nums_p5.get('6_1'))
        self.assertNotIn('1_3', nums_p5)
        self.assertEqual(nums_p5.get('2_3'), 11)

        # api_classroom_seat_check returns seats + online_students for 1-round-trip update
        chk_resp = ct.post(reverse('core:api_classroom_seat_check', args=[room01.id]), {
            'seat_row': 1, 'seat_col': 1, 'check_type': 'toggle_book'
        }).json()
        self.assertTrue(chk_resp['ok'])
        self.assertIn('seats', chk_resp)
        self.assertIn('online_students', chk_resp)
        self.assertTrue(chk_resp['seats']['1_1']['student']['has_book'])

        # check_type='toggle_both' toggles book + notebook together
        both_on_resp = ct.post(reverse('core:api_classroom_seat_check', args=[room01.id]), {
            'seat_row': 2, 'seat_col': 1, 'check_type': 'toggle_both'
        }).json()
        self.assertTrue(both_on_resp['ok'])
        self.assertTrue(both_on_resp['seats']['2_1']['student']['has_book'])
        self.assertTrue(both_on_resp['seats']['2_1']['student']['has_notebook'])

        both_off_resp = ct.post(reverse('core:api_classroom_seat_check', args=[room01.id]), {
            'seat_row': 2, 'seat_col': 1, 'check_type': 'toggle_both'
        }).json()
        self.assertTrue(both_off_resp['ok'])
        self.assertFalse(both_off_resp['seats']['2_1']['student']['has_book'])
        self.assertFalse(both_off_resp['seats']['2_1']['student']['has_notebook'])

        # GET teacher_attendance (live, design, lab) on 10x6 room renders compact grid markup & single big ตรวจสอบ button
        live_page = ct.get(reverse('core:teacher_attendance') + f'?classroom_id={room01.id}')
        self.assertEqual(live_page.status_code, 200)
        self.assertContains(live_page, 'liveGridMatrix')
        self.assertContains(live_page, 'seat-chk-btn')
        self.assertContains(live_page, 'ตรวจสอบ')
        self.assertContains(live_page, "'toggle_both'")
        self.assertNotContains(live_page, 'is-book-on')
        self.assertNotContains(live_page, 'is-nb-on')
        self.assertNotContains(live_page, '>นส')
        self.assertContains(live_page, '>C1<')
        self.assertContains(live_page, 'id="liveSeatCell_1_1"')
        self.assertContains(live_page, 'id="liveSeatCell_10_6"')
        self.assertNotContains(live_page, 'id="liveSeatCell_"')
        self.assertNotContains(live_page, 'quickCopySrcSelect')

        design_page = ct.get(reverse('core:teacher_attendance') + f'?classroom_id={room01.id}&tab=design')
        self.assertEqual(design_page.status_code, 200)
        self.assertContains(design_page, 'designGridMatrix')
        self.assertContains(design_page, 'C1')
        self.assertNotContains(design_page, 'แบ่งเท่ากัน')
        self.assertNotContains(design_page, 'quickCopySrcSelect')
        self.assertNotContains(design_page, 'fillEndInput')
        for marker in [
            'fillStartInput', 'fillSkipInput',
            'fillDirSelect', 'runAutoFill()',
            'id="designNum_1_1"', 'name="seat_num_1_1"',
            'id="designNum_10_6"',
        ]:
            self.assertContains(design_page, marker)
        self.assertNotContains(design_page, 'id="designNum_"')
        self.assertNotContains(design_page, 'name="seat_num_"')

        lab_page = ct.get(reverse('core:teacher_attendance') + f'?classroom_id={room01.id}&tab=lab')
        self.assertEqual(lab_page.status_code, 200)
        self.assertNotContains(lab_page, 'quickCopySrcSelect')
        self.assertNotContains(lab_page, 'labFillEndInput')
        for marker in [
            'id="labLbl_1_1"', 'name="seat_lbl_1_1"',
            'id="labDis_1_1"', 'id="labLbl_10_6"',
        ]:
            self.assertContains(lab_page, marker)
        self.assertNotContains(lab_page, 'id="labLbl_"')

        # GET student_attendance renders compact CSS Grid with C1 header
        AttendanceSession.objects.create(
            classroom=room01, title='คาบ 10x6', check_in_code='GRID10', is_open=True, created_by=teacher
        )
        st01 = User.objects.filter(role=User.ROLE_STUDENT, room_code='01').first()
        cs = Client()
        cs.force_login(st01)
        st_page = cs.get(reverse('core:student_attendance'))
        self.assertEqual(st_page.status_code, 200)
        self.assertContains(st_page, 'student-seat-grid')
        self.assertContains(st_page, 'C1')
        self.assertContains(st_page, 'id="studentSeatCell_1_1"')
        self.assertNotContains(st_page, 'id="studentSeatCell_"')

    def test_lab_room_layouts_134_135_136_default_by_machine_and_per_class_override(self):
        room01 = Classroom.objects.get(code='01')
        room02 = Classroom.objects.get(code='02')
        teacher = User.objects.filter(role=User.ROLE_TEACHER).first()
        ct = Client()
        ct.force_login(teacher)

        # Default lab rooms 134, 135, 136 exist
        for name in ('ห้อง 134', 'ห้อง 135', 'ห้อง 136'):
            self.assertTrue(LabRoomLayout.objects.filter(name=name).exists(), f'Missing default lab room {name}')

        lab_tab = ct.get(reverse('core:teacher_attendance') + f'?classroom_id={room01.id}&tab=lab')
        self.assertEqual(lab_tab.status_code, 200)
        self.assertContains(lab_tab, '3. แผนผังห้อง')
        self.assertNotContains(lab_tab, '3. แผนผังห้อง (134/135/136)')
        self.assertContains(lab_tab, 'id="labSelectorSelect"')
        self.assertContains(lab_tab, '+ เพิ่มห้อง')
        self.assertContains(lab_tab, 'data-bs-target="#createLabRoomModal"')
        self.assertContains(lab_tab, '<input type="hidden" name="lab_name"')
        self.assertNotContains(lab_tab, 'oninput="markLabDirty(true)"')
        self.assertContains(lab_tab, 'id="labToggleBtn_1_1"')
        self.assertContains(lab_tab, 'toggleLabSeatDisabled')
        self.assertContains(lab_tab, 'mapClassroomsLabModal')
        self.assertContains(lab_tab, 'bulk_assign_classroom_lab_rooms')
        self.assertNotContains(lab_tab, 'fillEndInput')
        self.assertNotContains(lab_tab, 'labFillEndInput')
        self.assertNotContains(lab_tab, 'toggleLabAisleMode')
        for name in ('ห้อง 134', 'ห้อง 135', 'ห้อง 136'):
            self.assertContains(lab_tab, name)

        # Create ห้อง 137 (10x6)
        ct.post(reverse('core:teacher_attendance'), {
            'action': 'create_lab_room',
            'classroom_id': room01.id,
            'lab_name': 'ห้อง 137',
            'seat_rows': '10',
            'seat_cols': '6',
            'board_position': 'bottom',
            'row_order': 'bottom_to_top',
        })
        lab137 = LabRoomLayout.objects.get(name='ห้อง 137')
        self.assertEqual(lab137.seat_rows, 10)
        self.assertEqual(lab137.seat_cols, 6)

        # Edit machine numbers & remove machine 1_3 (preserve label '13' via readonly input, no re-numbering)
        ct.post(reverse('core:teacher_attendance'), {
            'action': 'save_lab_room_design',
            'classroom_id': room01.id,
            'lab_room_id': lab137.id,
            'lab_name': 'ห้อง 137',
            'seat_rows': '10',
            'seat_cols': '6',
            'board_position': 'bottom',
            'row_order': 'bottom_to_top',
            'seat_lbl_1_1': '01',
            'seat_lbl_2_1': '15',
            'seat_lbl_1_3': '13',
            'seat_dis_1_3': '1',
        })
        lab137.refresh_from_db()
        self.assertIn('1_3', lab137.get_disabled_seats_set())
        self.assertEqual(lab137.get_machine_labels_dict().get('1_1'), '01')
        self.assertEqual(lab137.get_machine_labels_dict().get('2_1'), '15')
        self.assertEqual(lab137.get_machine_labels_dict().get('1_3'), '13')

        # Assign 4/1 and 4/2 to ห้อง 137 -> both inherit 10x6, disabled 1_3, and default seating by machine number
        for rm in (room01, room02):
            ct.post(reverse('core:teacher_attendance'), {
                'action': 'assign_classroom_lab_room',
                'classroom_id': rm.id,
                'lab_room_id': lab137.id,
            })
        room01.refresh_from_db()
        room02.refresh_from_db()
        self.assertEqual(room01.lab_room_id, lab137.id)
        self.assertEqual(room02.lab_room_id, lab137.id)
        self.assertEqual(room01.get_effective_rows(), 10)
        self.assertEqual(room01.get_effective_cols(), 6)
        self.assertIn('1_3', room01.get_disabled_seats_set())
        self.assertEqual(room02.get_effective_rows(), 10)
        self.assertIn('1_3', room02.get_disabled_seats_set())
        self.assertEqual(room01.get_seat_numbers_dict().get('1_1'), 1)
        self.assertEqual(room01.get_seat_numbers_dict().get('2_1'), 15)
        self.assertNotIn('1_3', room01.get_seat_numbers_dict())
        self.assertEqual(room02.get_seat_numbers_dict().get('1_1'), 1)
        self.assertEqual(room02.get_seat_numbers_dict().get('2_1'), 15)
        self.assertNotIn('1_3', room02.get_seat_numbers_dict())

        # Tab 2 renders unassigned students interactive bar & easy direct-overwrite input hooks while 1_3 is disabled
        design_tab = ct.get(reverse('core:teacher_attendance') + f'?classroom_id={room01.id}&tab=design')
        self.assertEqual(design_tab.status_code, 200)
        for marker in (
            'id="classroomSelectorSelect"',
            'classroom-select-status is-seat-incomplete',
            'color:#dc2626',
            'this.value.length>0&&this.selectionStart===0',
            'id="designUnassignedBar"',
            'id="designUnassignedChips"',
            'autoPlaceMissingStudents()',
            'onStudentNumFocus(this,',
            'onDesignInputClick(this,',
        ):
            self.assertContains(design_tab, marker)

        # Save unassigned student #13 into active empty seat 3_1 while 1_3 remains disabled
        ct.post(reverse('core:teacher_attendance'), {
            'action': 'save_seat_design_bulk',
            'classroom_id': room01.id,
            'seat_num_1_1': '01',
            'seat_num_2_1': '15',
            'seat_num_3_1': '13',
        })
        room01.refresh_from_db()
        self.assertEqual(room01.get_seat_numbers_dict().get('3_1'), 13)
        self.assertNotIn('1_3', room01.get_seat_numbers_dict())

        # Reset 4/1 back to lab default before testing restore of machine 1_3
        ct.post(reverse('core:teacher_attendance'), {
            'action': 'reset_class_seats_to_lab_default',
            'classroom_id': room01.id,
        })
        room01.refresh_from_db()

        # Restore machine 1_3 (seat_dis_1_3='0') -> returns to seat_numbers with original label '13' without re-numbering others
        ct.post(reverse('core:teacher_attendance'), {
            'action': 'save_lab_room_design',
            'classroom_id': room01.id,
            'lab_room_id': lab137.id,
            'lab_name': 'ห้อง 137',
            'seat_rows': '10',
            'seat_cols': '6',
            'board_position': 'bottom',
            'row_order': 'bottom_to_top',
            'seat_lbl_1_1': '01',
            'seat_lbl_2_1': '15',
            'seat_lbl_1_3': '13',
            'seat_dis_1_3': '0',
        })
        lab137.refresh_from_db()
        room01.refresh_from_db()
        room02.refresh_from_db()
        self.assertNotIn('1_3', lab137.get_disabled_seats_set())
        self.assertEqual(room01.get_seat_numbers_dict().get('1_3'), 13)
        self.assertEqual(room01.get_seat_numbers_dict().get('1_1'), 1)
        self.assertEqual(room01.get_seat_numbers_dict().get('2_1'), 15)

        # Override ONLY 4/1 student seating via save_seat_design_bulk (sending only seat_num_*)
        ct.post(reverse('core:teacher_attendance'), {
            'action': 'save_seat_design_bulk',
            'classroom_id': room01.id,
            'seat_num_1_1': '05',
            'seat_num_2_1': '08',
        })
        room01.refresh_from_db()
        room02.refresh_from_db()
        lab137.refresh_from_db()
        self.assertTrue(room01.has_custom_seat_override())
        self.assertEqual(room01.get_seat_numbers_dict().get('1_1'), 5)
        self.assertEqual(room01.get_seat_numbers_dict().get('2_1'), 8)
        # Machine labels on ห้อง 137 and seating for 4/2 remain untouched
        self.assertEqual(lab137.get_machine_labels_dict().get('1_1'), '01')
        self.assertEqual(lab137.get_machine_labels_dict().get('2_1'), '15')
        self.assertEqual(room02.get_seat_numbers_dict().get('1_1'), 1)
        self.assertEqual(room02.get_seat_numbers_dict().get('2_1'), 15)

        # Reset 4/1 back to sitting by ห้อง 137 machine numbers
        ct.post(reverse('core:teacher_attendance'), {
            'action': 'reset_class_seats_to_lab_default',
            'classroom_id': room01.id,
        })
        room01.refresh_from_db()
        self.assertFalse(room01.has_custom_seat_override())
        self.assertEqual(room01.get_seat_numbers_dict().get('1_1'), 1)
        self.assertEqual(room01.get_seat_numbers_dict().get('2_1'), 15)

        # Bulk map multiple classrooms to different lab rooms in one POST
        lab135 = LabRoomLayout.objects.get(name='ห้อง 135')
        lab136 = LabRoomLayout.objects.get(name='ห้อง 136')
        ct.post(reverse('core:teacher_attendance'), {
            'action': 'bulk_assign_classroom_lab_rooms',
            'classroom_id': room01.id,
            f'class_lab_{room01.id}': str(lab135.id),
            f'class_lab_{room02.id}': str(lab136.id),
        })
        room01.refresh_from_db()
        room02.refresh_from_db()
        self.assertEqual(room01.lab_room_id, lab135.id)
        self.assertEqual(room02.lab_room_id, lab136.id)

        complete_page = ct.get(reverse('core:teacher_attendance') + f'?classroom_id={room01.id}&tab=design')
        self.assertEqual(complete_page.status_code, 200)
        self.assertContains(complete_page, 'classroom-select-status is-seat-complete')
        self.assertContains(complete_page, 'color:#0f172a')
        self.assertNotContains(complete_page, 'classroom-select-status is-seat-incomplete')

    def test_live_check_absent_list_last_x_summary_and_cancel_score(self):
        room01 = Classroom.objects.get(code='01')
        teacher = User.objects.filter(role=User.ROLE_TEACHER).first()
        students = list(User.objects.filter(role=User.ROLE_STUDENT, room_code='01').order_by('class_number')[:4])
        self.assertGreaterEqual(len(students), 4)
        st1, st2, st3, st4 = students[0], students[1], students[2], students[3]

        sess = AttendanceSession.objects.create(
            classroom=room01, title='ทดสอบเช็คชื่อ-สรุปสาย', check_in_code='LATE01', is_open=True, created_by=teacher
        )
        now = timezone.now()
        r1 = AttendanceRecord.objects.create(session=sess, student=st1, seat_row=1, seat_col=1, status=AttendanceRecord.STATUS_PRESENT)
        r2 = AttendanceRecord.objects.create(session=sess, student=st2, seat_row=2, seat_col=1, status=AttendanceRecord.STATUS_PRESENT)
        r3 = AttendanceRecord.objects.create(session=sess, student=st3, seat_row=3, seat_col=1, status=AttendanceRecord.STATUS_PRESENT)
        AttendanceRecord.objects.filter(pk=r1.pk).update(checked_at=now - timedelta(minutes=10))
        AttendanceRecord.objects.filter(pk=r2.pk).update(checked_at=now - timedelta(minutes=5))
        AttendanceRecord.objects.filter(pk=r3.pk).update(checked_at=now - timedelta(minutes=1))

        ct = Client()
        ct.force_login(teacher)

        live_page = ct.get(reverse('core:teacher_attendance') + f'?classroom_id={room01.id}&session_id={sess.id}')
        self.assertEqual(live_page.status_code, 200)
        for marker in (
            'id="liveSidePanel"',
            'id="sidePaneConsider"',
            'id="sidePaneStudents"',
            'id="sidePaneHistory"',
            'id="studentStatusFilter"',
            'id="btnToggleCheckAllRegistered"',
            'id="lastXCountInput"',
            'id="btnSummarizeSession"',
            'id="btnSaveLastXScore"',
        ):
            self.assertContains(live_page, marker)
        self.assertNotContains(live_page, 'id="quickCheckBothToggle"')
        self.assertNotContains(live_page, 'id="recentScoreBatchesCard"')

        live_snap = ct.get(reverse('core:api_classroom_seating_live', args=[room01.id]) + f'?session_id={sess.id}').json()
        self.assertTrue(live_snap['ok'])
        reg_ids = [s['id'] for s in live_snap['registered_students']]
        abs_ids = {s['id'] for s in live_snap['absent_students']}
        self.assertEqual(reg_ids, [st1.id, st2.id, st3.id])
        self.assertNotIn(st1.id, abs_ids)
        self.assertNotIn(st2.id, abs_ids)
        self.assertNotIn(st3.id, abs_ids)
        self.assertIn(st4.id, abs_ids)

        st2_before = float(st2.total_score or 0.0)
        st3_before = float(st3.total_score or 0.0)

        # Award -1 score to last 2 registered students (st2, st3)
        award_resp = ct.post(reverse('core:api_classroom_attendance_batch_score', args=[room01.id]), {
            'action': 'award',
            'session_id': sess.id,
            'student_ids': [str(st2.id), str(st3.id)],
            'points': '-1',
            'reason': 'มาสาย 2 คนสุดท้าย',
            'apply_to_group': '0',
        }).json()
        self.assertTrue(award_resp['ok'])
        self.assertEqual(award_resp['affected_count'], 2)
        batch_id = award_resp['batch_id']
        st2.refresh_from_db()
        st3.refresh_from_db()
        self.assertAlmostEqual(float(st2.total_score), st2_before - 1.0, places=2)
        self.assertAlmostEqual(float(st3.total_score), st3_before - 1.0, places=2)
        batch_ids = [b['batch_id'] for b in award_resp['recent_score_batches']]
        self.assertIn(batch_id, batch_ids)

        # Cancel that batch -> scores revert and batch disappears from recent_score_batches
        cancel_resp = ct.post(reverse('core:api_classroom_attendance_batch_score', args=[room01.id]), {
            'action': 'cancel',
            'session_id': sess.id,
            'batch_id': batch_id,
        }).json()
        self.assertTrue(cancel_resp['ok'])
        self.assertEqual(cancel_resp['cancelled_count'], 2)
        st2.refresh_from_db()
        st3.refresh_from_db()
        self.assertAlmostEqual(float(st2.total_score), st2_before, places=2)
        self.assertAlmostEqual(float(st3.total_score), st3_before, places=2)
        remaining_ids = [b['batch_id'] for b in cancel_resp['recent_score_batches']]
        self.assertNotIn(batch_id, remaining_ids)

    def test_copy_layout_to_multiple_rooms_and_copy_lab_room(self):
        teacher = User.objects.filter(role=User.ROLE_TEACHER).first()
        room01 = Classroom.objects.get(code='01')
        room02 = Classroom.objects.get(code='02')
        room03 = Classroom.objects.get(code='03')
        ct = Client()
        ct.force_login(teacher)

        # ตั้งห้อง 01 เป็นแบบกำหนดเองขนาด 4x5 พร้อมเลขที่ และทดสอบคัดลอกไปยังหลายห้องพร้อมกัน
        room01.lab_room = None
        room01.seat_rows = 4
        room01.seat_cols = 5
        room01.board_position = Classroom.BOARD_TOP
        room01.layout_config = '{"row_order": "top_to_bottom", "disabled_seats": ["1_3"], "custom_labels": {"1_1": "PC01"}, "seat_numbers": {"1_1": 1, "1_2": 2}, "auto_direction": "col_front_to_back"}'
        room01.save()

        resp_multi = ct.post(reverse('core:teacher_attendance'), {
            'action': 'copy_layout_to_rooms',
            'classroom_id': room01.id,
            'target_classroom_ids': [str(room02.id), str(room03.id)],
            'copy_numbers_mode': 'auto_vertical',
            'tab': 'design',
        })
        self.assertEqual(resp_multi.status_code, 302)
        room02.refresh_from_db()
        room03.refresh_from_db()
        self.assertEqual((room02.seat_rows, room02.seat_cols, room02.board_position), (4, 5, Classroom.BOARD_TOP))
        self.assertEqual((room03.seat_rows, room03.seat_cols, room03.board_position), (4, 5, Classroom.BOARD_TOP))
        self.assertIn('1_3', room02.get_disabled_seats_set())
        self.assertNotIn('1_3', room03.get_seat_numbers_dict())

        # ทดสอบคัดลอกแผนผัง Lab Room จากห้องแรกไปอีกห้อง
        lab1, lab2 = list(LabRoomLayout.objects.order_by('id')[:2])
        resp_lab = ct.post(reverse('core:teacher_attendance'), {
            'action': 'copy_lab_room_layout',
            'classroom_id': room01.id,
            'lab_room_id': lab2.id,
            'source_lab_room_id': lab1.id,
            'tab': 'lab',
        })
        self.assertEqual(resp_lab.status_code, 302)
        lab2.refresh_from_db()
        self.assertEqual((lab2.seat_rows, lab2.seat_cols, lab2.board_position), (lab1.seat_rows, lab1.seat_cols, lab1.board_position))
        self.assertEqual(lab2.get_machine_labels_dict(), lab1.get_machine_labels_dict())

        att_page = ct.get(reverse('core:teacher_attendance') + f'?classroom_id={room01.id}&tab=design')
        self.assertEqual(att_page.status_code, 200)
        for marker in ('copyClassroomLayoutModal', 'copyLabRoomModal', 'labFillPrefixInput', 'labAutoReflowChk'):
            self.assertContains(att_page, marker)

    def test_room01_sample_activities_prompts_and_student_showcase(self):
        teacher = User.objects.filter(role=User.ROLE_TEACHER).first()
        st99 = User.objects.get(student_id='99999')
        ct = Client()

        # Teacher hits seed_room01_samples & loads teacher activities page
        ct.force_login(teacher)
        seed_resp = ct.post(reverse('core:teacher_activities'), {
            'action': 'seed_room01_samples',
            'room': '01',
        })
        self.assertEqual(seed_resp.status_code, 302)

        t_act1 = LearningActivity.objects.filter(title__startswith='กิจกรรมที่ 1:').first()
        t_act2 = LearningActivity.objects.filter(title__startswith='กิจกรรมที่ 2:').first()
        self.assertIsNotNone(t_act1)
        self.assertIsNotNone(t_act2)
        self.assertEqual(t_act1.activity_type, LearningActivity.TYPE_QA)
        self.assertEqual(t_act2.activity_type, LearningActivity.TYPE_IMAGE)
        self.assertEqual(ActivitySubmission.objects.filter(activity=t_act1, student__room_code='01').count(), 28)
        self.assertEqual(ActivitySubmission.objects.filter(activity=t_act2, student__room_code='01').count(), 30)

        t_page = ct.get(reverse('core:teacher_presentations') + f'?room=01&activity_id={t_act2.id}')
        self.assertEqual(t_page.status_code, 200)
        self.assertContains(t_page, 'มีผู้ส่งผลงานแล้ว 30 / 30 คน')

        # Special student 99999 views student activities (แยกหน้าทีละใบงาน)
        ct.force_login(st99)
        s_page1 = ct.get(reverse('core:student_activities') + f'?activity_id={t_act1.id}')
        self.assertEqual(s_page1.status_code, 200)
        self.assertContains(s_page1, '1 + 1')
        self.assertContains(s_page1, '28/30')

        s_page = ct.get(reverse('core:student_activities') + f'?activity_id={t_act2.id}')
        self.assertEqual(s_page.status_code, 200)
        self.assertContains(s_page, '30/30')
        self.assertContains(s_page, 'studentImgModal')

        # Fruit PNGs generated properly (300x300)
        fruit_path = settings.MEDIA_ROOT / 'activities' / 'fruits' / 'watermelon.png'
        self.assertTrue(fruit_path.exists())
        with Image.open(fruit_path) as im:
            self.assertEqual(im.size, (300, 300))

    def test_sorting_room_filter_isolates_scores_reward_clear_and_csv(self):
        act = SortingActivity.objects.first()
        act.session_no = (act.session_no or 1) + 1
        act.is_exam_mode = True
        act.top_x_reward = 1
        act.save()

        st_r01 = User.objects.filter(role=User.ROLE_STUDENT, room_code='01').first()
        st_r02 = User.objects.filter(role=User.ROLE_STUDENT, room_code='02').first()
        teacher = User.objects.filter(role=User.ROLE_TEACHER).first()

        r01_before = float(st_r01.total_score or 0.0)
        r02_before = float(st_r02.total_score or 0.0)

        # ห้อง 02 ได้คะแนนสูงกว่าห้อง 01
        SortingScore.objects.create(
            activity=act, student=st_r01, session_no=act.session_no,
            score=50.0, cumulative_score=50.0, time_used=12.0, attempts=0, status='completed', is_exam_mode=True
        )
        SortingScore.objects.create(
            activity=act, student=st_r02, session_no=act.session_no,
            score=95.0, cumulative_score=95.0, time_used=5.0, attempts=0, status='completed', is_exam_mode=True
        )

        ct = Client()
        ct.force_login(teacher)

        # กรองเฉพาะห้อง 01 -> ไม่รวมห้อง 02 และไม่มี type="number"
        for url in (
            reverse('core:teacher_sorting_manage') + f'?activity_id={act.id}&room=01',
            reverse('core:teacher_sorting_summary', args=[act.id]) + '?room=01',
        ):
            pg = ct.get(url)
            self.assertEqual(pg.status_code, 200)
            html = pg.content.decode('utf-8')
            self.assertNotIn('type="number"', html)
            self.assertNotIn("type='number'", html)

        board_01 = ct.get(reverse('core:api_sorting_live_board', args=[act.id]) + '?room=01').json()
        self.assertEqual([p['student_id'] for p in board_01['leaderboard']], [st_r01.student_id])

        board_grade4 = ct.get(reverse('core:api_sorting_live_board', args=[act.id]) + '?room=grade:4').json()
        self.assertEqual(len(board_grade4['leaderboard']), 2)

        csv_01 = ct.get(reverse('core:teacher_sorting_export_csv', args=[act.id]) + '?room=01').content.decode('utf-8-sig')
        self.assertIn(st_r01.student_id, csv_01)
        self.assertNotIn(st_r02.student_id, csv_01)

        # กดให้คะแนน Top X โดยเลือก room=01 -> ห้อง 01 ต้องได้คะแนน, ห้อง 02 ต้องไม่ได้
        ct.post(reverse('core:teacher_sorting_manage'), {
            'action': 'reward_top_x',
            'activity_id': act.id,
            'room': '01',
            'top_x_reward': 1,
        })
        st_r01.refresh_from_db()
        st_r02.refresh_from_db()
        self.assertGreater(float(st_r01.total_score), r01_before)
        self.assertEqual(float(st_r02.total_score), r02_before)

        # ล้างรายการเฉพาะห้อง 01 -> ห้อง 02 ยังอยู่ครบ
        ct.post(reverse('core:teacher_sorting_manage'), {
            'action': 'clear_list',
            'activity_id': act.id,
            'room': '01',
        })
        self.assertEqual(SortingScore.objects.filter(activity=act, session_no=act.session_no, student__room_code='01').count(), 0)
        self.assertEqual(SortingScore.objects.filter(activity=act, session_no=act.session_no, student__room_code='02').count(), 1)

    def test_lotto_finalize_awards_only_non_removed_and_idempotent(self):
        teacher = User.objects.filter(role=User.ROLE_TEACHER).first()
        room01 = Classroom.objects.get(code='01')
        sess = LottoSession.objects.create(
            title='ทดสอบสรุปคะแนน Lotto เฉพาะคนไม่ถูกลบ',
            classroom=room01,
            bonus_points=1.0,
            is_open=True,
            created_by=teacher,
        )
        ct = Client()
        ct.force_login(teacher)

        lotto_page = ct.get(reverse('core:teacher_lotto_manage') + f'?session_id={sess.id}')
        self.assertContains(lotto_page, 'สรุปเพื่อให้คะแนน')

        picks = [ct.post(reverse('core:api_lotto_draw', args=[sess.id])).json() for _ in range(3)]
        self.assertTrue(all(p['ok'] and p['is_awarded'] is False for p in picks))

        students = [User.objects.get(student_id=p['student_id']) for p in picks]
        scores_before = [float(s.total_score or 0.0) for s in students]

        # หลังสุ่มทันที คะแนนยังไม่บวก (รอสรุป)
        for s, old_sc in zip(students, scores_before):
            s.refresh_from_db()
            self.assertEqual(float(s.total_score or 0.0), old_sc)

        # ลบคนที่ 2 ออก
        rm_res = ct.post(reverse('core:api_lotto_remove_result', args=[sess.id]), {
            'result_id': picks[1]['result_id'],
            'reason': 'ไม่อยู่ในห้อง',
        }).json()
        self.assertTrue(rm_res['ok'])
        self.assertEqual(rm_res['pending_count'], 2)

        # กดสรุปเพื่อให้คะแนน -> เฉพาะคนที่ 1 และ 3 ได้คะแนน, คนที่ 2 ไม่ได้
        fin_res = ct.post(reverse('core:api_lotto_finalize', args=[sess.id])).json()
        self.assertTrue(fin_res['ok'])
        self.assertEqual(fin_res['awarded_count'], 2)

        for s in students:
            s.refresh_from_db()
        self.assertEqual(float(students[0].total_score), scores_before[0] + fin_res['points_each'])
        self.assertEqual(float(students[1].total_score or 0.0), scores_before[1])
        self.assertEqual(float(students[2].total_score), scores_before[2] + fin_res['points_each'])

        # กดสรุปซ้ำอีกครั้งต้องไม่บวกซ้ำ
        fin_again = ct.post(reverse('core:api_lotto_finalize', args=[sess.id])).json()
        self.assertEqual(fin_again['awarded_count'], 0)
        students[0].refresh_from_db()
        self.assertEqual(float(students[0].total_score), scores_before[0] + fin_res['points_each'])

    def test_presentations_menu_continue_vs_reset_custom_count_and_descending_bulk_grade(self):
        teacher = User.objects.filter(role=User.ROLE_TEACHER).first()
        act1 = LearningActivity.objects.get(title__startswith='กิจกรรมที่ 1:')
        act2 = LearningActivity.objects.get(title__startswith='กิจกรรมที่ 2:')
        room01_students = list(User.objects.filter(role=User.ROLE_STUDENT, room_code='01').order_by('class_number'))

        ct = Client()
        ct.force_login(teacher)

        # 1. หน้าเมนู "นำเสนอใบงาน" พร้อม zoom controls
        pres_pg = ct.get(reverse('core:teacher_presentations') + f'?room=01&activity_id={act1.id}')
        self.assertEqual(pres_pg.status_code, 200)
        for marker in ('นำเสนอใบงาน', 'workZoomViewport', 'workZoomCanvas', 'grade_all_submitted'):
            self.assertContains(pres_pg, marker)

        # 2. กรอกเลขเกินจำนวนผู้ส่งจริง (99 > 28) ต้องปฏิเสธและไม่สร้าง draw
        ct.post(reverse('core:teacher_presentations'), {
            'action': 'random_present',
            'room': '01',
            'activity_id': act1.id,
            'draw_mode': 'continue',
            'draw_count': 99,
        })
        self.assertEqual(ActivityPresentationDraw.objects.filter(activity=act1).count(), 0)

        # 3. สุ่ม 4 คนในกิจกรรมที่ 1 -> แล้วเปลี่ยนเป็นกิจกรรมที่ 2 แบบ "สุ่มต่อจากเดิม" 5 คน -> ต้องไม่ซ้ำ
        ct.post(reverse('core:teacher_presentations'), {
            'action': 'random_present',
            'room': '01',
            'activity_id': act1.id,
            'draw_mode': 'continue',
            'draw_count': 4,
        })
        d1_ids = set(ActivityPresentationDraw.objects.filter(activity=act1, round_no=1).values_list('student_id', flat=True))
        self.assertEqual(len(d1_ids), 4)

        ct.post(reverse('core:teacher_presentations'), {
            'action': 'random_present',
            'room': '01',
            'activity_id': act2.id,
            'draw_mode': 'continue',
            'draw_count': 5,
        })
        d2_ids = set(ActivityPresentationDraw.objects.filter(activity=act2, round_no=1).values_list('student_id', flat=True))
        self.assertEqual(len(d2_ids), 5)
        self.assertTrue(d1_ids.isdisjoint(d2_ids))

        # 4. เลือก "เริ่มสุ่มใหม่" บนกิจกรรมที่ 2 ด้วยจำนวน 6 คน -> ขึ้นรอบที่ 2
        ct.post(reverse('core:teacher_presentations'), {
            'action': 'random_present',
            'room': '01',
            'activity_id': act2.id,
            'draw_mode': 'reset',
            'draw_count': 6,
        })
        self.assertEqual(ActivityPresentationDraw.objects.filter(activity=act2, round_no=2).count(), 6)

        # 5. ปุ่ม "ให้คะแนนทั้งหมด" ครั้งที่ 1 เต็ม (5) -> ส่งทีหลังกดอีกครั้ง (-1 -> 4) -> ส่งอีกคน (-1 -> 3) -> ทดสอบ max_score=2 ต่ำสุด 1
        submitted_1_ids = set(ActivitySubmission.objects.filter(activity=act1, student__room_code='01').values_list('student_id', flat=True))
        unsubmitted_r01 = [s for s in room01_students if s.id not in submitted_1_ids]
        self.assertEqual(len(unsubmitted_r01), 2)

        sample_first_sub = User.objects.get(pk=next(iter(submitted_1_ids)))
        first_before = float(sample_first_sub.total_score or 0.0)

        # ครั้งที่ 1 -> 28 คนได้ +5
        ct.post(reverse('core:teacher_presentations'), {
            'action': 'grade_all_submitted',
            'room': '01',
            'activity_id': act1.id,
        })
        b1 = ActivityBulkGradeBatch.objects.filter(activity=act1, room_code='01', batch_no=1).first()
        self.assertIsNotNone(b1)
        self.assertEqual((b1.score_given, b1.graded_count), (5.0, 28))
        sample_first_sub.refresh_from_db()
        self.assertEqual(float(sample_first_sub.total_score), first_before + 5.0)

        # กดซ้ำตอนยังไม่มีผู้ส่งใหม่ -> ไม่สร้าง batch ที่ 2
        ct.post(reverse('core:teacher_presentations'), {
            'action': 'grade_all_submitted',
            'room': '01',
            'activity_id': act1.id,
        })
        self.assertEqual(ActivityBulkGradeBatch.objects.filter(activity=act1, room_code='01').count(), 1)

        # นักเรียนส่งช้าคนที่ 1 -> ครั้งที่ 2 ได้ 4 คะแนน
        late1 = unsubmitted_r01[0]
        late1_before = float(late1.total_score or 0.0)
        ActivitySubmission.objects.create(activity=act1, student=late1, work_title='ส่งทีหลัง 1', work_text='2')
        ct.post(reverse('core:teacher_presentations'), {
            'action': 'grade_all_submitted',
            'room': '01',
            'activity_id': act1.id,
        })
        b2 = ActivityBulkGradeBatch.objects.filter(activity=act1, room_code='01', batch_no=2).first()
        self.assertIsNotNone(b2)
        self.assertEqual((b2.score_given, b2.graded_count), (4.0, 1))
        late1.refresh_from_db()
        self.assertEqual(float(late1.total_score), late1_before + 4.0)

        # นักเรียนส่งช้าคนที่ 2 -> ครั้งที่ 3 ได้ 3 คะแนน
        late2 = unsubmitted_r01[1]
        late2_before = float(late2.total_score or 0.0)
        ActivitySubmission.objects.create(activity=act1, student=late2, work_title='ส่งทีหลัง 2', work_text='2')
        ct.post(reverse('core:teacher_presentations'), {
            'action': 'grade_all_submitted',
            'room': '01',
            'activity_id': act1.id,
        })
        b3 = ActivityBulkGradeBatch.objects.filter(activity=act1, room_code='01', batch_no=3).first()
        self.assertIsNotNone(b3)
        self.assertEqual((b3.score_given, b3.graded_count), (3.0, 1))
        late2.refresh_from_db()
        self.assertEqual(float(late2.total_score), late2_before + 3.0)

        # ทดสอบเพดานต่ำสุด 1 คะแนนกับกิจกรรม max_score=2
        period = act1.score_period
        mini_act = LearningActivity.objects.create(
            title='กิจกรรมย่อย 2 คะแนน', activity_type=LearningActivity.TYPE_QA, score_period=period, max_score=2.0, created_by=teacher
        )
        for st_idx, expected_pts in enumerate((2.0, 1.0, 1.0), start=1):
            st_m = room01_students[st_idx]
            ActivitySubmission.objects.create(activity=mini_act, student=st_m, work_title='ตอบ', work_text='ok')
            ct.post(reverse('core:teacher_presentations'), {
                'action': 'grade_all_submitted',
                'room': '01',
                'activity_id': mini_act.id,
            })
            b_m = ActivityBulkGradeBatch.objects.filter(activity=mini_act, room_code='01', batch_no=st_idx).first()
            self.assertEqual(b_m.score_given, expected_pts)

    def test_presentations_clean_answer_only_single_line_queue_and_viewed_green(self):
        teacher = User.objects.filter(role=User.ROLE_TEACHER).first()
        act1 = LearningActivity.objects.get(title__startswith='กิจกรรมที่ 1:')
        st99 = User.objects.get(student_id='99999')
        sub99 = ActivitySubmission.objects.get(activity=act1, student=st99)
        sub99.work_title = 'หัวข้อที่ไม่ควรไปโผล่ซ้ำ'
        sub99.work_text = 'คำตอบเฉพาะนักเรียน 42'
        sub99.save()

        draw = ActivityPresentationDraw.objects.create(
            activity=act1,
            submission=sub99,
            student=st99,
            classroom=st99.classroom,
            round_no=1,
            order_index=1,
        )

        ct = Client()
        ct.force_login(teacher)
        resp = ct.get(
            reverse('core:teacher_presentations') + f'?room=01&activity_id={act1.id}&selected_draw_id={draw.id}'
        )
        self.assertEqual(resp.status_code, 200)
        html = resp.content.decode('utf-8')

        # 1. Stage shows ONLY student's answer text (not work_title, not question description, not duplicate caption bar)
        self.assertContains(resp, '<div class="pres-qa-answer">คำตอบเฉพาะนักเรียน 42</div>', html=False)
        self.assertNotIn('id="stageWorkCaption"', html)
        self.assertNotIn('หัวข้อที่ไม่ควรไปโผล่ซ้ำ', html)

        # 2. Right queue renders strict 1-line row: ชื่อ นามสกุล (เลขที่) กิจกรรมที่ 1 and green viewed styles
        expected_line = f'{st99.first_name} {st99.last_name} ({st99.class_number}) กิจกรรมที่ 1'
        self.assertIn(f'<div class="pres-queue-line">{expected_line}</div>', html)
        self.assertIn('#dcfce7', html)
        self.assertIn('is-viewed', html)

    def test_activities_page_no_students_and_period_direct_vs_proportional_scoring(self):
        teacher = User.objects.filter(role=User.ROLE_TEACHER).first()
        st99 = User.objects.get(student_id='99999')
        ct = Client()
        ct.force_login(teacher)

        # 1. หน้า /teacher/activities/ ต้องไม่มีรายชื่อนักเรียนและไม่มีตัวสุ่ม แต่มีโครงสร้างคะแนนช่วง
        act_page = ct.get(reverse('core:teacher_activities'))
        self.assertEqual(act_page.status_code, 200)
        act_html = act_page.content.decode('utf-8')
        self.assertNotIn('random_present', act_html)
        self.assertNotIn('99999', act_html)
        self.assertNotIn('สมชาย', act_html)
        self.assertNotIn('createPeriodModal', act_html)
        scores_html = ct.get(reverse('core:teacher_scores')).content.decode('utf-8')
        self.assertIn('รวมตรงไม่หาร', scores_html)
        self.assertIn('รวมแบบเฉลี่ยสัดส่วน', scores_html)

        # 2. สร้างช่วงคะแนนใหม่แบบ default (direct: รวมตรงไม่หาร) มี 2 กิจกรรม (5 + 10 = 15) แต่กำหนดเต็มช่วง 20
        ct.post(reverse('core:teacher_activities'), {
            'action': 'create_period',
            'name': 'ช่วงทดสอบโครงสร้าง',
            'order_no': 9,
            'max_score': 20,
            'score_calc_mode': ScorePeriod.CALC_DIRECT,
        })
        tp = ScorePeriod.objects.get(order_no=9)
        self.assertEqual(tp.score_calc_mode, ScorePeriod.CALC_DIRECT)

        a1 = LearningActivity.objects.create(
            title='ใบงาน A', activity_type=LearningActivity.TYPE_QA, score_period=tp, max_score=5.0, created_by=teacher
        )
        a2 = LearningActivity.objects.create(
            title='ใบงาน B', activity_type=LearningActivity.TYPE_QA, score_period=tp, max_score=10.0, created_by=teacher
        )

        # นักเรียนได้ 5 จาก a1 และ 7 จาก a2 -> ดิบ = 12.0, คะแนนบวก 1.5 -> รวม 13.5
        ScoreLog.objects.filter(student=st99).delete()
        st99.recalculate_total_score()
        ScoreLog.objects.create(student=st99, score_period=tp, points=5.0, reason=f'คะแนน {a1.title}', source_module='activity')
        ScoreLog.objects.create(student=st99, score_period=tp, points=7.0, reason=f'คะแนน {a2.title}', source_module='activity')
        ScoreLog.objects.create(student=st99, score_period=tp, points=1.5, reason='บวกพิเศษ', source_module='manual')

        st99.refresh_from_db()
        self.assertEqual(float(st99.total_score), 13.5)

        # 3. สลับช่วงนี้เป็น "เฉลี่ยสัดส่วน" (เข้าเต็ม 20 จากดิบ 15 -> 12 * 20 / 15 = 16.0; รวมบวก = 17.5)
        ct.post(reverse('core:teacher_activities'), {
            'action': 'update_period_config',
            'target_period_id': tp.id,
            'name': tp.name,
            'order_no': tp.order_no,
            'max_score': 20,
            'score_calc_mode': ScorePeriod.CALC_PROPORTIONAL,
        })
        tp.refresh_from_db()
        st99.refresh_from_db()
        self.assertEqual(tp.score_calc_mode, ScorePeriod.CALC_PROPORTIONAL)
        self.assertEqual(float(st99.total_score), 17.5)

        stats_prop = compute_student_period_scores(tp, ScoreLog.objects.filter(score_period=tp, student=st99))[st99.id]
        self.assertEqual(stats_prop['raw_activity'], 12.0)
        self.assertEqual(stats_prop['activity'], 16.0)
        self.assertEqual(stats_prop['net'], 17.5)

        # ตรวจสอบการแสดงผลบนหน้าครู/นักเรียน
        ts_page = ct.get(reverse('core:teacher_scores') + f'?room=01&period_id={tp.id}')
        self.assertContains(ts_page, '16.00')
        ct.force_login(st99)
        ss_page = ct.get(reverse('core:student_scores'))
        self.assertContains(ss_page, '16.00')

        # 4. สลับกลับเป็น direct -> คะแนนรวมกลับมา 13.5 โดยไม่หาร
        ct.force_login(teacher)
        ct.post(reverse('core:teacher_activities'), {
            'action': 'update_period_config',
            'target_period_id': tp.id,
            'name': tp.name,
            'order_no': tp.order_no,
            'max_score': 20,
            'score_calc_mode': ScorePeriod.CALC_DIRECT,
        })
        st99.refresh_from_db()
        self.assertEqual(float(st99.total_score), 13.5)

    def test_activity_editor_rich_html_pdf_answer_keys_and_custom_grading_tiers(self):
        """สร้าง/แก้ไขใบงานแบบ Rich Word, แนบ Image/PDF (embed/download), เฉลยรายข้อ และกำหนดคะแนนแต่ละรอบ"""
        teacher = User.objects.get(username='admin')
        period = ScorePeriod.objects.order_by('order_no', 'id').first()
        ct = Client()
        ct.force_login(teacher)

        # 1. ทดสอบอัปโหลดรูปภาพและ PDF ผ่าน api_activity_upload_media
        buf = io.BytesIO()
        Image.new('RGB', (20, 20), color=(34, 197, 94)).save(buf, format='PNG')
        buf.seek(0)
        up_img = SimpleUploadedFile('diagram.png', buf.getvalue(), content_type='image/png')
        resp_img = ct.post(reverse('core:api_activity_upload_media'), {'file': up_img, 'kind': 'image'})
        self.assertEqual(resp_img.status_code, 200)
        data_img = resp_img.json()
        self.assertTrue(data_img['ok'])
        self.assertIn('activities/editor/', data_img['url'])

        up_pdf = SimpleUploadedFile('handout.pdf', b'%PDF-1.4 fake pdf', content_type='application/pdf')
        resp_pdf = ct.post(reverse('core:api_activity_upload_media'), {'file': up_pdf, 'kind': 'pdf'})
        self.assertEqual(resp_pdf.status_code, 200)
        self.assertIn('activities/pdfs/', resp_pdf.json()['url'])

        bad_file = SimpleUploadedFile('bad.txt', b'not-an-image', content_type='text/plain')
        resp_bad = ct.post(reverse('core:api_activity_upload_media'), {'file': bad_file, 'kind': 'image'})
        self.assertEqual(resp_bad.status_code, 400)

        # 2. เปิดหน้าสร้างใบงาน + บันทึกข้อมูลทั้ง 3 แท็บ
        resp_get_new = ct.get(reverse('core:teacher_activity_create'))
        self.assertEqual(resp_get_new.status_code, 200)

        ws_pdf = SimpleUploadedFile('worksheet_main.pdf', b'%PDF-1.4 worksheet', content_type='application/pdf')
        ans2_pdf = SimpleUploadedFile('ans_item2.pdf', b'%PDF-1.4 ans2', content_type='application/pdf')
        resp_create = ct.post(reverse('core:teacher_activity_create'), {
            'title': 'ใบงานสร้างแบบ Word และกำหนดเกณฑ์คะแนน',
            'description': 'คำอธิบายใบงานแบบย่อ',
            'content_html': f'<h3>โจทย์ทดลอง</h3><p><img src="{data_img["url"]}" alt="img"></p>',
            'activity_type': LearningActivity.TYPE_QA,
            'score_period_id': period.id,
            'max_score': '10',
            'is_active': '1',
            'pdf_display_mode': LearningActivity.PDF_EMBED,
            'worksheet_pdf': ws_pdf,
            'ans_form_present': '1',
            'ans_slot': ['1', '2'],
            'ans_order_1': '1',
            'ans_title_1': 'เฉลยข้อที่ 1',
            'ans_html_1': '<p>ตอบ 2 เพราะ 1+1=2</p>',
            'ans_pdf_mode_1': LearningActivity.PDF_EMBED,
            'ans_order_2': '2',
            'ans_title_2': 'เฉลยข้อที่ 2 แนบ PDF',
            'ans_html_2': '<p>ดูรายละเอียดใน PDF</p>',
            'ans_pdf_mode_2': LearningActivity.PDF_DOWNLOAD,
            'ans_pdf_file_2': ans2_pdf,
            'tiers_form_present': '1',
            'tier_round': ['1', '2', '3'],
            'tier_score': ['10', '8', '5.5'],
            'tier_label': ['ครั้งที่ 1 เต็ม', 'ส่งช้ารอบ 2', 'ส่งช้ารอบ 3'],
        })
        self.assertEqual(resp_create.status_code, 302)

        act = LearningActivity.objects.get(title='ใบงานสร้างแบบ Word และกำหนดเกณฑ์คะแนน')
        self.assertIn('<img src=', act.content_html)
        self.assertTrue(bool(act.worksheet_pdf))
        self.assertEqual(act.pdf_display_mode, LearningActivity.PDF_EMBED)
        self.assertEqual(act.answer_key_items.count(), 2)
        item2 = act.answer_key_items.get(order_no=2)
        self.assertEqual(item2.pdf_display_mode, LearningActivity.PDF_DOWNLOAD)
        self.assertTrue(bool(item2.pdf_file))
        tiers = list(act.grading_tiers.order_by('round_no').values_list('score', flat=True))
        self.assertEqual(tiers, [10.0, 8.0, 5.5])

        # 3. ตรวจสอบหน้าแก้ไข + ทดสอบว่า grade_all_submitted ใช้เกณฑ์รอบตรวจที่กำหนดไว้
        resp_edit_get = ct.get(reverse('core:teacher_activity_edit', args=[act.id]))
        self.assertEqual(resp_edit_get.status_code, 200)
        r01_students = list(User.objects.filter(role=User.ROLE_STUDENT, room_code='01', is_active=True).order_by('class_number')[:3])
        self.assertEqual(len(r01_students), 3)

        for idx, expected_score in enumerate((10.0, 8.0, 5.5), start=1):
            info = get_next_activity_bulk_grade_info(act, '01')
            self.assertEqual((info['batch_no'], info['next_score'], info['has_custom_tiers']), (idx, expected_score, True))
            st_cur = r01_students[idx - 1]
            ActivitySubmission.objects.create(activity=act, student=st_cur, work_title=f'ส่งรอบ {idx}', work_text='ok')
            ct.post(reverse('core:teacher_presentations'), {
                'action': 'grade_all_submitted',
                'room': '01',
                'activity_id': act.id,
            })
            sub_cur = ActivitySubmission.objects.get(activity=act, student=st_cur)
            self.assertEqual(sub_cur.score_awarded, expected_score)

    def test_presentation_keyboard_shortcuts_and_per_item_answer_reveal_locks_student(self):
        """นำเสนอใบงานรองรับลูกศรซ้าย/ขวา และเปิดเฉลยรายข้อทำให้ฝั่งนักเรียนเห็นปุ่มเฉลย + ถูกล็อกไม่ให้แก้ไขงาน"""
        teacher = User.objects.get(username='admin')
        st99 = User.objects.get(username='99999')
        period = ScorePeriod.objects.order_by('order_no', 'id').first()
        act = LearningActivity.objects.create(
            title='ใบงานทดสอบเฉลยและล็อกการส่ง',
            activity_type=LearningActivity.TYPE_QA,
            score_period=period,
            max_score=5.0,
            is_active=True,
            created_by=teacher,
        )
        ans1 = ActivityAnswerKeyItem.objects.create(
            activity=act, order_no=1, title='เฉลยข้อ 1 เปิดดูได้', content_html='<p>คำตอบที่ถูกต้องคือ 42</p>', is_revealed=False
        )
        ans2 = ActivityAnswerKeyItem.objects.create(
            activity=act, order_no=2, title='เฉลยข้อ 2 ซ่อนลับเฉพาะครู', content_html='<p>ลับเฉพาะครู</p>', is_revealed=False
        )
        sub = ActivitySubmission.objects.create(activity=act, student=st99, work_title='ส่งก่อนเปิดเฉลย', work_text='คำตอบเดิม')

        ct = Client()
        ct.force_login(teacher)
        resp_pres = ct.get(f"{reverse('core:teacher_presentations')}?room=01&activity_id={act.id}")
        self.assertEqual(resp_pres.status_code, 200)
        html_pres = resp_pres.content.decode('utf-8')
        self.assertIn('ArrowLeft', html_pres)
        self.assertIn('ArrowRight', html_pres)
        self.assertIn('answerKeyControlModal', html_pres)

        # เปิดเฉลยเฉพาะข้อที่ 1 ผ่าน API
        resp_tog = ct.post(reverse('core:api_activity_toggle_answer_item', args=[act.id]), {
            'mode': 'single',
            'item_id': ans1.id,
        })
        self.assertEqual(resp_tog.status_code, 200)
        self.assertEqual(resp_tog.json()['revealed_count'], 1)
        ans1.refresh_from_db()
        ans2.refresh_from_db()
        self.assertTrue(ans1.is_revealed)
        self.assertFalse(ans2.is_revealed)

        # นักเรียนดูหน้ากิจกรรม -> เห็นเฉลยข้อ 1, ไม่เห็นข้อ 2, และแก้คำตอบไม่ได้
        cs = Client()
        cs.force_login(st99)
        resp_st = cs.get(reverse('core:student_activities') + f'?activity_id={act.id}')
        self.assertEqual(resp_st.status_code, 200)
        html_st = resp_st.content.decode('utf-8')
        self.assertIn('ดูเฉลยใบงาน', html_st)
        self.assertIn('เฉลยข้อ 1 เปิดดูได้', html_st)
        self.assertNotIn('เฉลยข้อ 2 ซ่อนลับเฉพาะครู', html_st)
        self.assertIn('request_extension', html_st)

        cs.post(reverse('core:student_activities'), {
            'action': 'submit_work',
            'activity_id': act.id,
            'work_text': 'แอบแก้ไขหลังเปิดเฉลย',
        })
        sub.refresh_from_db()
        self.assertEqual(sub.work_text, 'คำตอบเดิม')

        # ครูซ่อนเฉลยทั้งหมดจากหน้า นำเสนอใบงาน -> นักเรียนกลับมาแก้ไขงานได้อีกครั้ง
        ct.post(reverse('core:teacher_presentations'), {
            'action': 'hide_all_answers',
            'room': '01',
            'activity_id': act.id,
        })
        act.refresh_from_db()
        self.assertFalse(act.has_revealed_answers)
        cs.post(reverse('core:student_activities'), {
            'action': 'submit_work',
            'activity_id': act.id,
            'work_text': 'คำตอบใหม่หลังครูซ่อนเฉลย',
        })
        sub.refresh_from_db()
        self.assertEqual(sub.work_text, 'คำตอบใหม่หลังครูซ่อนเฉลย')

    def test_student_extension_request_and_teacher_two_day_approval_per_student(self):
        """นักเรียนยื่นคำร้องขอส่งงานเลยกำหนด -> ครูอนุมัติ (ค่าเริ่มต้นปิดภายใน 2 วัน) เปิดสิทธิ์เฉพาะนักเรียนคนนั้น"""
        teacher = User.objects.get(username='admin')
        st99 = User.objects.get(username='99999')
        other_st = User.objects.filter(role=User.ROLE_STUDENT, room_code='01', is_active=True).exclude(pk=st99.id).first()
        period = ScorePeriod.objects.order_by('order_no', 'id').first()
        now = timezone.now()
        act_over = LearningActivity.objects.create(
            title='ใบงานเลยกำหนดส่งแล้ว',
            activity_type=LearningActivity.TYPE_QA,
            score_period=period,
            max_score=5.0,
            due_date=now - timedelta(hours=3),
            is_active=True,
            created_by=teacher,
        )

        cs = Client()
        cs.force_login(st99)
        self.assertTrue(get_student_activity_access(act_over, st99)['is_locked'])
        cs.post(reverse('core:student_activities'), {
            'action': 'submit_work',
            'activity_id': act_over.id,
            'work_text': 'ลองส่งตอนเลยกำหนด',
        })
        self.assertFalse(ActivitySubmission.objects.filter(activity=act_over, student=st99).exists())

        # ยื่นคำร้องขอส่งงานล่าช้า
        cs.post(reverse('core:student_activities'), {
            'action': 'request_extension',
            'activity_id': act_over.id,
            'reason': 'ติดภารกิจแข่งขันกีฬาโรงเรียน',
        })
        ext_req = ActivityExtensionRequest.objects.get(activity=act_over, student=st99)
        self.assertEqual(ext_req.status, ActivityExtensionRequest.STATUS_PENDING)

        # ครูเห็นคำร้องในหน้า ตรวจสอบการส่งงาน และอนุมัติโดยเว้นวันปิด (ค่าเริ่มต้น 2 วัน)
        ct = Client()
        ct.force_login(teacher)
        resp_sub_page = ct.get(f"{reverse('core:teacher_submissions')}?room=01&activity_id={act_over.id}")
        self.assertEqual(resp_sub_page.status_code, 200)
        self.assertIn('ติดภารกิจแข่งขันกีฬาโรงเรียน', resp_sub_page.content.decode('utf-8'))

        ct.post(reverse('core:teacher_submissions'), {
            'action': 'approve_extension',
            'request_id': ext_req.id,
            'approved_until': '',
            'teacher_note': 'อนุญาตให้ส่งภายใน 2 วัน',
        })
        ext_req.refresh_from_db()
        self.assertEqual(ext_req.status, ActivityExtensionRequest.STATUS_APPROVED)
        self.assertIsNotNone(ext_req.approved_until)
        diff_hours = (ext_req.approved_until - timezone.now()).total_seconds() / 3600.0
        self.assertGreaterEqual(diff_hours, 47.5)
        self.assertLessEqual(diff_hours, 48.5)

        # st99 ส่งได้แล้ว ส่วนนักเรียนคนอื่นในห้องเดียวกันยังถูกล็อก
        cs.post(reverse('core:student_activities'), {
            'action': 'submit_work',
            'activity_id': act_over.id,
            'work_text': 'ส่งงานหลังได้รับอนุมัติ 2 วัน',
        })
        self.assertTrue(ActivitySubmission.objects.filter(activity=act_over, student=st99, work_text='ส่งงานหลังได้รับอนุมัติ 2 วัน').exists())

        co = Client()
        co.force_login(other_st)
        self.assertTrue(get_student_activity_access(act_over, other_st)['is_locked'])
        co.post(reverse('core:student_activities'), {
            'action': 'submit_work',
            'activity_id': act_over.id,
            'work_text': 'คนอื่นแอบส่งตาม',
        })
        self.assertFalse(ActivitySubmission.objects.filter(activity=act_over, student=other_st).exists())

        # นักเรียนคนอื่นส่งคำร้องและครูปฏิเสธ -> ยังถูกล็อก
        co.post(reverse('core:student_activities'), {
            'action': 'request_extension',
            'activity_id': act_over.id,
            'reason': 'ขอส่งด้วยคน',
        })
        ext_other = ActivityExtensionRequest.objects.get(activity=act_over, student=other_st)
        ct.post(reverse('core:teacher_submissions'), {
            'action': 'reject_extension',
            'request_id': ext_other.id,
            'teacher_note': 'ไม่ผ่านเกณฑ์',
        })
        ext_other.refresh_from_db()
        self.assertEqual(ext_other.status, ActivityExtensionRequest.STATUS_REJECTED)
        self.assertTrue(get_student_activity_access(act_over, other_st)['is_locked'])

    def test_submissions_menu_filters_proportional_ungraded_scoring_and_exports(self):
        """ตรวจสอบการส่งงาน: กรองห้อง/ระดับ/สถานะ, ให้คะแนนที่ยังไม่ตรวจลดสัดส่วน % และ Export Excel/CSV"""
        teacher = User.objects.get(username='admin')
        period = ScorePeriod.objects.order_by('order_no', 'id').first()
        r01 = list(User.objects.filter(role=User.ROLE_STUDENT, room_code='01', is_active=True).order_by('class_number')[:3])
        r02_st = User.objects.filter(role=User.ROLE_STUDENT, room_code='02', is_active=True).first()
        self.assertEqual(len(r01), 3)
        self.assertIsNotNone(r02_st)

        act = LearningActivity.objects.create(
            title='ใบงานทดสอบตรวจรวมและ Export',
            activity_type=LearningActivity.TYPE_QA,
            score_period=period,
            max_score=10.0,
            is_active=True,
            created_by=teacher,
        )
        # r01[0] ตรวจแล้ว 10, r01[1] ส่งแล้วยังไม่ตรวจ, r01[2] ยังไม่ส่ง, r02_st ส่งแล้วยังไม่ตรวจ
        sub_graded = ActivitySubmission.objects.create(activity=act, student=r01[0], work_title='ตอบ 1', score_awarded=10.0)
        sub_ungraded = ActivitySubmission.objects.create(activity=act, student=r01[1], work_title='ตอบ 2', score_awarded=None)
        sub_r02 = ActivitySubmission.objects.create(activity=act, student=r02_st, work_title='ตอบห้อง 2', score_awarded=None)

        ct = Client()
        ct.force_login(teacher)

        # กรองเฉพาะยังไม่ตรวจของห้อง 01
        resp_ungraded = ct.get(f"{reverse('core:teacher_submissions')}?room=01&activity_id={act.id}&status=ungraded")
        self.assertEqual(resp_ungraded.status_code, 200)
        html_u = resp_ungraded.content.decode('utf-8')
        self.assertIn(r01[1].first_name, html_u)
        self.assertNotIn(r01[2].student_id, html_u)
        self.assertNotIn(r02_st.student_id, html_u)

        # กรองเฉพาะยังไม่ส่งของห้อง 01
        resp_missing = ct.get(f"{reverse('core:teacher_submissions')}?room=01&activity_id={act.id}&status=missing")
        self.assertEqual(resp_missing.status_code, 200)
        self.assertIn(r01[2].student_id, resp_missing.content.decode('utf-8'))

        # ให้คะแนนทั้งหมดที่ยังไม่ตรวจของห้อง 01 แบบลดสัดส่วน 80% -> เฉพาะ r01[1] ได้ 8.0
        ct.post(reverse('core:teacher_submissions'), {
            'action': 'grade_all_ungraded',
            'room': '01',
            'activity_id': act.id,
            'status': 'all',
            'grade_mode': 'percent',
            'percent_value': '80',
        })
        sub_ungraded.refresh_from_db()
        sub_graded.refresh_from_db()
        sub_r02.refresh_from_db()
        self.assertEqual(sub_ungraded.score_awarded, 8.0)
        self.assertEqual(sub_graded.score_awarded, 10.0)
        self.assertIsNone(sub_r02.score_awarded)

        # Export Excel ห้อง 01 (1 ชีต)
        resp_xlsx_01 = ct.get(f"{reverse('core:teacher_submissions_export')}?room=01&activity_id={act.id}&fmt=xlsx")
        self.assertEqual(resp_xlsx_01.status_code, 200)
        wb01 = openpyxl.load_workbook(io.BytesIO(resp_xlsx_01.content))
        self.assertEqual(len(wb01.sheetnames), 1)
        ws01 = wb01.active
        self.assertEqual(ws01.cell(row=1, column=1).value, 'ห้อง')

        # Export Excel ทั้งหมด (ชีตสรุปรวม + ชีตแยกห้อง)
        resp_xlsx_all = ct.get(f"{reverse('core:teacher_submissions_export')}?room=all&activity_id={act.id}&fmt=xlsx")
        self.assertEqual(resp_xlsx_all.status_code, 200)
        wb_all = openpyxl.load_workbook(io.BytesIO(resp_xlsx_all.content))
        self.assertIn('สรุปรวมทั้งหมด', wb_all.sheetnames)
        self.assertGreaterEqual(len(wb_all.sheetnames), 3)

        # Export CSV
        resp_csv = ct.get(f"{reverse('core:teacher_submissions_export')}?room=01&activity_id={act.id}&fmt=csv")
        self.assertEqual(resp_csv.status_code, 200)
        csv_text = resp_csv.content.decode('utf-8-sig')
        self.assertIn(r01[1].student_id, csv_text)

    def test_default_three_grading_tiers_and_last_tier_floor_plus_submissions_round_display(self):
        """สร้างกิจกรรมแล้วสร้างเกณฑ์ 3 รอบอัตโนมัติ และตรวจรอบที่ x เป็นต้นไปได้คะแนนรอบสุดท้าย + แสดงครั้งที่ตรวจในหน้าตรวจสอบการส่งงาน"""
        teacher = User.objects.get(username='admin')
        period = ScorePeriod.objects.order_by('order_no', 'id').first()
        r01 = list(User.objects.filter(role=User.ROLE_STUDENT, room_code='01', is_active=True).order_by('class_number')[:5])
        self.assertEqual(len(r01), 5)

        ct = Client()
        ct.force_login(teacher)

        # หน้าสร้างใบงานต้องแสดงเกณฑ์ 3 รอบอัตโนมัติทันที
        resp_new = ct.get(reverse('core:teacher_activity_create'))
        self.assertEqual(resp_new.status_code, 200)
        html_new = resp_new.content.decode('utf-8')
        self.assertIn('ตรวจครั้งที่ 1 (คะแนนเต็ม)', html_new)
        self.assertIn('ตรวจครั้งที่ 3 เป็นต้นไป', html_new)

        # สร้างใบงานโดยไม่ส่ง tiers_form_present -> ระบบสร้าง 3 รอบให้อัตโนมัติ (10, 9, 8)
        ct.post(reverse('core:teacher_activity_create'), {
            'title': 'ใบงานทดสอบเกณฑ์อัตโนมัติ 3 รอบ',
            'content_html': '<p>ทดสอบเกณฑ์คะแนน</p>',
            'activity_type': LearningActivity.TYPE_QA,
            'score_period_id': period.id,
            'max_score': '10',
            'is_active': '1',
        })
        act = LearningActivity.objects.get(title='ใบงานทดสอบเกณฑ์อัตโนมัติ 3 รอบ')
        tiers = list(act.grading_tiers.order_by('round_no').values_list('round_no', 'score'))
        self.assertEqual(tiers, [(1, 10.0), (2, 9.0), (3, 8.0)])

        # ตรวจรอบที่ 1..5 -> รอบที่ 3, 4, 5 ต้องได้คะแนนรอบสุดท้าย (8.0) เสมอ
        for idx, expected_sc in enumerate((10.0, 9.0, 8.0, 8.0, 8.0), start=1):
            info = get_next_activity_bulk_grade_info(act, '01')
            self.assertEqual((info['batch_no'], info['next_score']), (idx, expected_sc))
            ActivitySubmission.objects.create(activity=act, student=r01[idx - 1], work_title=f'รอบ {idx}', work_text='done')
            ct.post(reverse('core:teacher_presentations'), {
                'action': 'grade_all_submitted',
                'room': '01',
                'activity_id': act.id,
            })
            sub = ActivitySubmission.objects.get(activity=act, student=r01[idx - 1])
            self.assertEqual((sub.score_awarded, sub.graded_round_no), (expected_sc, idx))

        # หน้าตรวจสอบการส่งงานแสดงครั้งที่การตรวจของกิจกรรมและรายบุคคล
        resp_subs = ct.get(f"{reverse('core:teacher_submissions')}?room=01&activity_id={act.id}")
        self.assertEqual(resp_subs.status_code, 200)
        html_subs = resp_subs.content.decode('utf-8')
        self.assertIn('ครั้งที่การตรวจของกิจกรรม', html_subs)
        self.assertIn('ครั้งที่ 1', html_subs)
        self.assertIn('ครั้งที่ 5', html_subs)

        # Export Excel ต้องมีคอลัมน์ ครั้งที่ตรวจ
        resp_xlsx = ct.get(f"{reverse('core:teacher_submissions_export')}?room=01&activity_id={act.id}&fmt=xlsx")
        wb = openpyxl.load_workbook(io.BytesIO(resp_xlsx.content))
        headers = [c.value for c in wb.active[1]]
        self.assertIn('ครั้งที่ตรวจ', headers)

    def test_one_click_student_attendance_and_soft_green_box(self):
        """นักเรียนกดปุ่ม ยืนยันการเข้าเรียน ปุ่มเดียวได้เลย + กล่องเช็คชื่อครู/นักเรียนพื้นหลังสีเขียวอ่อน"""
        teacher = User.objects.get(username='admin')
        room01 = Classroom.objects.get(code='01')
        st99 = User.objects.get(student_id='99999')
        sess = AttendanceSession.objects.create(
            classroom=room01,
            title='คาบทดสอบ 1 คลิก',
            check_in_code='AUTO99',
            attendance_points=1.0,
            is_open=True,
            created_by=teacher,
        )

        cs = Client()
        cs.force_login(st99)
        resp_st = cs.get(reverse('core:student_attendance'))
        self.assertEqual(resp_st.status_code, 200)
        html_st = resp_st.content.decode('utf-8')
        self.assertIn('ยืนยันการเข้าเรียน', html_st)
        self.assertIn('attendance-checkin-box', html_st)
        self.assertNotIn('name="check_in_code"', html_st)

        # POST โดยไม่ต้องส่ง check_in_code และไม่ต้องส่ง seat_row/seat_col
        before_pts = float(st99.total_score or 0.0)
        resp_post = cs.post(reverse('core:student_attendance'), {}, follow=True)
        self.assertEqual(resp_post.status_code, 200)
        self.assertTrue(AttendanceRecord.objects.filter(session=sess, student=st99).exists())
        st99.refresh_from_db()
        self.assertEqual(float(st99.total_score), before_pts + 1.0)

        # ฝั่งครูมีพื้นหลังเช็คชื่อสีเขียวอ่อน
        ct = Client()
        ct.force_login(teacher)
        resp_t = ct.get(f"{reverse('core:teacher_attendance')}?classroom_id={room01.id}&session_id={sess.id}")
        self.assertEqual(resp_t.status_code, 200)
        html_t = resp_t.content.decode('utf-8')
        self.assertIn('--checkin-box-bg', html_t)
        self.assertIn('#dcfce7', html_t)

    def test_sidebar_reorganization_lesson_dropdown_and_quizzes_inside_lessons(self):
        """ตรวจสอบเมนูใหม่ทั้งฝั่งนักเรียน (แยกบรรทัดชั้น/เลขที่, ข้อมูลส่วนตัว, บทเรียน dropdown, กิจกรรม dropdown) และฝั่งครู/Admin"""
        admin = User.objects.get(username='admin')
        st99 = User.objects.get(student_id='99999')
        cur_sem = SystemSetting.get().current_semester
        cs = Client()
        cs.force_login(st99)
        cs.get(reverse('core:student_lessons'))
        lesson1 = LessonContent.objects.filter(
            academic_year=st99.academic_year, semester=cur_sem, is_published=True
        ).order_by('unit_number', 'id').first()
        if not lesson1:
            lesson1 = LessonContent.objects.create(
                academic_year=st99.academic_year, semester=cur_sem,
                unit_number=1, title='บทที่ 1 ทดสอบ', content_html='<p>เนื้อหา</p>', is_published=True, created_by=admin
            )
        AIQuiz.objects.create(
            lesson=lesson1, academic_year=st99.academic_year, semester=cur_sem,
            title='แบบสอบถามท้ายบททดสอบ', is_active=True, created_by=admin
        )

        # ฝั่งนักเรียน
        r_dash = cs.get(reverse('core:student_dashboard'))
        html_s = r_dash.content.decode('utf-8')
        self.assertIn('ข้อมูลส่วนตัว', html_s)
        self.assertIn('เช็คชื่อเข้าเรียน', html_s)
        self.assertIn('#studentLessonsNav', html_s)
        self.assertIn('#studentActivitiesNav', html_s)
        self.assertNotIn('ส่งผลงาน &amp; สุ่มนำเสนอ', html_s)
        self.assertNotIn('โปรไฟล์ &amp; หมุน/Crop รูป', html_s)
        self.assertIn(f'{st99.room_display} · เลขที่ {st99.class_number}', html_s)

        r_less = cs.get(reverse('core:student_lessons') + f'?lesson_id={lesson1.id}')
        html_less = r_less.content.decode('utf-8')
        self.assertNotIn('แบบทดสอบประจำบทเรียน', html_less)
        self.assertNotIn('แบบทดสอบ AI', html_less)
        self.assertNotIn('ผู้ทำแบบทดสอบล่าสุด', html_less)

        # ฝั่ง Admin / ครู
        ca = Client()
        ca.force_login(admin)
        r_t = ca.get(reverse('core:teacher_dashboard'))
        html_t = r_t.content.decode('utf-8')
        self.assertIn('จัดการนักเรียน', html_t)
        self.assertNotIn('จัดการโปรไฟล์นักเรียน', html_t)
        self.assertNotIn('เนื้อหา &amp; สร้างข้อสอบ AI', html_t)
        self.assertIn('<div class="sidebar-section">ระบบเกม</div>', html_t)
        self.assertIn('<div class="sidebar-section">ตั้งค่าระบบ</div>', html_t)
        self.assertIn('ระบบคะแนน &amp; กฎคะแนน', html_t)

    def test_student_activities_privacy_pending_alert_and_group_drag_drop_sorted(self):
        """นักเรียนไม่เห็นผลงานคนอื่น มีแจ้งเตือนงานค้าง และกิจกรรมกลุ่มลากย้ายกลุ่มได้ เรียงตามเลขที่ จนกว่าครูปิดระบบ"""
        teacher = User.objects.get(username='admin')
        period = ScorePeriod.objects.order_by('order_no', 'id').first()
        r01 = list(User.objects.filter(role=User.ROLE_STUDENT, room_code='01', is_active=True).order_by('class_number'))
        st_low = r01[0]
        st_high = r01[-1]  # เช่น 99999 เลขที่ 30
        other_st = r01[1]

        act_solo = LearningActivity.objects.create(
            title='กิจกรรมเดี่ยวค้างส่ง', activity_type=LearningActivity.TYPE_QA, score_period=period, max_score=5.0, is_active=True, created_by=teacher
        )
        ActivitySubmission.objects.create(
            activity=act_solo, student=other_st, work_title='ลับของเพื่อน', work_text='SECRET_PEER_WORK_98765'
        )
        act_grp = LearningActivity.objects.create(
            title='กิจกรรมกลุ่มทดลอง',
            activity_type=LearningActivity.TYPE_GENERAL,
            score_period=period,
            max_score=10.0,
            is_active=True,
            is_group_activity=True,
            max_group_size=2,
            group_selection_open=True,
            created_by=teacher,
        )

        # st_high (เลขที่ 30) เข้าดูหน้ากิจกรรม -> ไม่เห็น SECRET_PEER_WORK_98765 และเห็นแจ้งเตือนงานค้าง
        c_high = Client()
        c_high.force_login(st_high)
        r_view = c_high.get(reverse('core:student_activities'))
        html = r_view.content.decode('utf-8')
        self.assertNotIn('SECRET_PEER_WORK_98765', html)
        self.assertIn('แจ้งเตือนงานค้างของคุณ', html)
        r_act_page = c_high.get(reverse('core:student_activities') + f'?activity_id={act_grp.id}')
        html_act = r_act_page.content.decode('utf-8')
        self.assertNotIn('SECRET_PEER_WORK_98765', html_act)
        self.assertIn('my-student-drag-box', html_act)

        # st_high เข้ากลุ่มที่ 1 ก่อน จากนั้น st_low (เลขที่ 1) เข้ากลุ่มที่ 1 ตาม -> สมาชิกต้องเรียงตามเลขที่ (1 ก่อน 30)
        groups = list(ActivityGroup.objects.filter(activity=act_grp, room_code='01').order_by('group_no'))
        self.assertGreaterEqual(len(groups), 4)
        g1, g2 = groups[0], groups[1]

        r_mv1 = c_high.post(reverse('core:api_activity_group_move', args=[act_grp.id]), {'group_id': g1.id})
        self.assertEqual(r_mv1.status_code, 200)
        self.assertTrue(r_mv1.json()['ok'])

        c_low = Client()
        c_low.force_login(st_low)
        r_mv2 = c_low.post(reverse('core:api_activity_group_move', args=[act_grp.id]), {'group_id': g1.id})
        self.assertEqual(r_mv2.status_code, 200)
        members_g1 = r_mv2.json()['groups'][0]['members']
        self.assertEqual([m['class_number'] for m in members_g1], [st_low.class_number, st_high.class_number])

        # กลุ่มที่ 1 เต็ม (max_group_size=2) -> other_st เข้ากลุ่มที่ 1 ไม่ได้ (400)
        c_oth = Client()
        c_oth.force_login(other_st)
        r_full = c_oth.post(reverse('core:api_activity_group_move', args=[act_grp.id]), {'group_id': g1.id})
        self.assertEqual(r_full.status_code, 400)

        # ย้ายกลุ่มได้ตราบเท่าที่ยังไม่ปิดระบบจับกลุ่ม
        r_move_g2 = c_high.post(reverse('core:api_activity_group_move', args=[act_grp.id]), {'group_id': g2.id})
        self.assertEqual(r_move_g2.status_code, 200)
        self.assertEqual(r_move_g2.json()['my_group_id'], g2.id)

        # ย้ายกลับมากลุ่มที่ 1 เพื่อส่งงานกลุ่ม -> ต้องสร้าง submission ให้ทั้ง st_low และ st_high
        c_high.post(reverse('core:api_activity_group_move', args=[act_grp.id]), {'group_id': g1.id})
        c_low.post(reverse('core:student_activities'), {
            'action': 'submit_work',
            'activity_id': act_grp.id,
            'work_title': 'โครงงานกลุ่ม 1',
            'work_text': 'ผลลัพธ์กลุ่ม 1',
        })
        self.assertTrue(ActivitySubmission.objects.filter(activity=act_grp, student=st_low, group=g1).exists())
        self.assertTrue(ActivitySubmission.objects.filter(activity=act_grp, student=st_high, group=g1).exists())

        # ครูสั่งปิดระบบจับกลุ่ม -> ย้ายกลุ่มไม่ได้อีกต่อไป (400)
        ct = Client()
        ct.force_login(teacher)
        ct.post(reverse('core:teacher_activities'), {
            'action': 'toggle_group_selection',
            'target_activity_id': act_grp.id,
        })
        act_grp.refresh_from_db()
        self.assertFalse(act_grp.group_selection_open)
        r_locked = c_high.post(reverse('core:api_activity_group_move', args=[act_grp.id]), {'group_id': g2.id})
        self.assertEqual(r_locked.status_code, 400)

    def test_admin_theme_color_customization_and_bingo_drag_purple_red_circle(self):
        """Admin ปรับแต่งสีธีมผู้ดูแล/นักเรียนได้ และ Bingo ใช้ drag ใส่ตาราง + กรอบม่วงมุม/กลาง + วงกลมแดงหนาเมื่อออกเลข"""
        admin = User.objects.get(username='admin')
        st99 = User.objects.get(student_id='99999')

        ca = Client()
        ca.force_login(admin)
        resp_save = ca.post(reverse('core:admin_oauth_settings'), {
            'action': 'save_all',
            'allowed_oauth_domain': 'debsirin.ac.th',
            'ai_provider': 'gemini',
            'theme_teacher_sidebar_bg_1': '#123456',
            'theme_teacher_sidebar_bg_2': '#234567',
            'theme_teacher_primary': '#345678',
            'theme_teacher_accent': '#fedcba',
            'theme_teacher_topbar_bg': '#f8f9fa',
            'theme_teacher_body_bg': '#edf2f7',
            'theme_teacher_checkin_bg': '#dcfce7',
            'theme_student_sidebar_bg_1': '#064e3b',
            'theme_student_sidebar_bg_2': '#065f46',
            'theme_student_primary': '#047857',
            'theme_student_accent': '#fbbf24',
            'theme_student_topbar_bg': '#ffffff',
            'theme_student_body_bg': '#f0fdf4',
            'theme_student_checkin_bg': '#d1fae5',
        }, follow=True)
        self.assertEqual(resp_save.status_code, 200)

        html_admin = ca.get(reverse('core:teacher_dashboard')).content.decode('utf-8')
        self.assertIn('#123456', html_admin)
        self.assertIn('#dcfce7', html_admin)

        cs = Client()
        cs.force_login(st99)
        html_st = cs.get(reverse('core:student_dashboard')).content.decode('utf-8')
        self.assertIn('#064e3b', html_st)
        self.assertIn('#f0fdf4', html_st)

        # รีเซ็ตกลับเป็นมาตรฐาน
        ca.post(reverse('core:admin_oauth_settings'), {'action': 'reset_theme_colors'})
        self.assertEqual(SystemSetting.get().theme_colors_json, '{}')

        # ตรวจสอบ Bingo: Drag-and-Drop คลังเลข, กรอบม่วง (#7c3aed), ไม่มีคำว่า มุม/กลาง เป็น tag, วงกลมแดงหนา (#dc2626)
        room = BingoRoom.objects.create(
            title='ห้อง Bingo Drag Test',
            size=4,
            number_range='1-20',
            is_grade_wide=True,
            status=BingoRoom.STATUS_OPEN,
            created_by=admin,
        )
        r_bingo = cs.get(reverse('core:student_bingo_play', args=[room.id]))
        self.assertEqual(r_bingo.status_code, 200)
        b_html = r_bingo.content.decode('utf-8')
        self.assertIn('bingoPoolChips', b_html)
        self.assertIn('cell.draggable = true', b_html)
        self.assertIn('#7c3aed', b_html)
        self.assertIn('#dc2626', b_html)
        self.assertNotIn('>มุม<', b_html)
        self.assertNotIn('>กลาง<', b_html)

    def test_presentations_only_registered_checkbox_filters_randomizer(self):
        """นำเสนอใบงาน: checkbox เฉพาะที่ลงทะเบียน ต้องสุ่มเฉพาะนักเรียนที่ส่งงานและลงทะเบียน (Login/เช็คชื่อ) แล้วเท่านั้น"""
        teacher = User.objects.get(username='admin')
        room01 = Classroom.objects.get(code='01')
        period = ScorePeriod.objects.order_by('order_no', 'id').first()
        r01 = list(User.objects.filter(role=User.ROLE_STUDENT, room_code='01', is_active=True).order_by('class_number')[:4])
        self.assertEqual(len(r01), 4)
        st_sess, st_att, st_unreg1, st_unreg2 = r01

        act = LearningActivity.objects.create(
            title='ใบงานทดสอบสุ่มเฉพาะที่ลงทะเบียน',
            activity_type=LearningActivity.TYPE_QA,
            score_period=period,
            max_score=5.0,
            is_active=True,
            created_by=teacher,
        )
        for idx, st in enumerate(r01, start=1):
            ActivitySubmission.objects.create(activity=act, student=st, work_title=f'คำตอบ {idx}', work_text=f'ans-{idx}')

        # ล้าง Session และ Attendance เดิมของห้อง 01 แล้วลงทะเบียนให้เฉพาะ st_sess (Login) และ st_att (เช็คชื่อ)
        UserSession.objects.filter(user__room_code='01').update(is_active=False)
        AttendanceSession.objects.filter(classroom=room01).update(is_open=False)
        AttendanceRecord.objects.filter(student__room_code='01').delete()

        UserSession.objects.create(
            user=st_sess,
            session_token='reg_sess_token_1',
            device_info='Chrome Test',
            is_active=True,
        )
        att_sess = AttendanceSession.objects.create(
            classroom=room01, title='คาบทดสอบลงทะเบียน', check_in_code='REG01', is_open=True, created_by=teacher
        )
        AttendanceRecord.objects.create(session=att_sess, student=st_att, seat_row=1, seat_col=2)

        ct = Client()
        ct.force_login(teacher)
        resp_get = ct.get(f"{reverse('core:teacher_presentations')}?room=01&activity_id={act.id}")
        self.assertEqual(resp_get.status_code, 200)
        html_get = resp_get.content.decode('utf-8')
        self.assertIn('onlyRegisteredChk', html_get)
        self.assertIn('เฉพาะที่ลงทะเบียน (2)', html_get)

        # ขอสุ่ม 3 คนในโหมด เฉพาะที่ลงทะเบียน -> ต้องถูกปฏิเสธ เพราะส่ง+ลงทะเบียนมีเพียง 2 คน
        ct.post(reverse('core:teacher_presentations'), {
            'action': 'random_present',
            'room': '01',
            'activity_id': act.id,
            'draw_mode': 'continue',
            'only_registered': '1',
            'draw_count': 3,
        })
        self.assertEqual(ActivityPresentationDraw.objects.filter(activity=act).count(), 0)

        # ขอสุ่ม 2 คนในโหมด เฉพาะที่ลงทะเบียน -> ต้องได้เฉพาะ {st_sess, st_att} เท่านั้น
        ct.post(reverse('core:teacher_presentations'), {
            'action': 'random_present',
            'room': '01',
            'activity_id': act.id,
            'draw_mode': 'continue',
            'only_registered': '1',
            'draw_count': 2,
        })
        drawn_ids = set(ActivityPresentationDraw.objects.filter(activity=act).values_list('student_id', flat=True))
        self.assertEqual(drawn_ids, {st_sess.id, st_att.id})
        self.assertNotIn(st_unreg1.id, drawn_ids)
        self.assertNotIn(st_unreg2.id, drawn_ids)

    def test_activity_group_count_yellow_bg_and_room_grade_checkbox_targeting(self):
        """สร้างใบงานกลุ่มสีเหลืองอ่อน แบ่ง X กลุ่ม พร้อมเลือก checkbox ชั้น/ห้องเรียนที่ต้องทำ"""
        teacher = User.objects.get(username='admin')
        period = ScorePeriod.objects.order_by('order_no', 'id').first()
        st_r01 = User.objects.filter(role=User.ROLE_STUDENT, room_code='01', is_active=True).first()
        st_r02 = User.objects.filter(role=User.ROLE_STUDENT, room_code='02', is_active=True).first()
        self.assertIsNotNone(st_r01)
        self.assertIsNotNone(st_r02)

        ct = Client()
        ct.force_login(teacher)
        r_new = ct.get(reverse('core:teacher_activity_create')).content.decode('utf-8')
        self.assertIn('targetAllRoomsChk', r_new)
        self.assertIn('grade-select-all-chk', r_new)
        self.assertIn('แบ่งเป็นกี่กลุ่ม', r_new)

        # สร้างกิจกรรมกลุ่มแบ่ง 10 กลุ่ม เฉพาะห้อง 01 เท่านั้น
        ct.post(reverse('core:teacher_activity_create'), {
            'title': 'ใบงานกลุ่มเฉพาะห้อง ม.4/1',
            'content_html': '<p>ทำงานกลุ่มห้อง 4/1</p>',
            'activity_type': LearningActivity.TYPE_GENERAL,
            'score_period_id': period.id,
            'max_score': '10',
            'is_active': '1',
            'is_group_activity': '1',
            'group_count': '10',
            'group_selection_open': '1',
            'target_rooms_present': '1',
            'target_room_codes': ['01'],
        })
        act = LearningActivity.objects.get(title='ใบงานกลุ่มเฉพาะห้อง ม.4/1')
        self.assertTrue(act.is_group_activity)
        self.assertEqual(act.group_count, 10)
        self.assertEqual(act.get_target_rooms_list(), ['01'])
        self.assertTrue(act.applies_to_room('01'))
        self.assertFalse(act.applies_to_room('02'))

        # ห้อง 01 มี 30 คน แบ่ง 10 กลุ่ม -> สูงสุดกลุ่มละ 3 คน
        self.assertEqual(compute_group_max_size(act, '01', 1), 3)
        self.assertEqual(compute_group_max_size(act, '01', 10), 3)

        # หน้าแก้ไขและหน้าจัดการกิจกรรมต้องแสดงพื้นหลังตามธีมกลุ่ม (ค่าเริ่มต้น #fce7f3)
        grp_bg = SystemSetting.DEFAULT_THEME_COLORS['group_activity_bg']
        r_edit = ct.get(reverse('core:teacher_activity_edit', args=[act.id])).content.decode('utf-8')
        self.assertIn('is-group-mode-yellow', r_edit)
        r_list = ct.get(reverse('core:teacher_activities')).content.decode('utf-8')
        self.assertIn(grp_bg, r_list)
        self.assertIn('แบ่ง 10 กลุ่ม', r_list)

        # ฝั่งนักเรียน: ห้อง 01 เห็นพร้อมพื้นหลังธีมกลุ่มและเห็นจำนวนสูงสุดต่อกลุ่ม; ห้อง 02 ไม่เห็นกิจกรรมนี้เลย
        c1 = Client()
        c1.force_login(st_r01)
        h1 = c1.get(reverse('core:student_activities')).content.decode('utf-8')
        self.assertIn('ใบงานกลุ่มเฉพาะห้อง ม.4/1', h1)
        self.assertIn(grp_bg, h1)
        h1_detail = c1.get(reverse('core:student_activities') + f'?activity_id={act.id}').content.decode('utf-8')
        self.assertIn(grp_bg, h1_detail)
        self.assertIn('ไม่เกิน 3 คน', h1_detail)

        c2 = Client()
        c2.force_login(st_r02)
        h2 = c2.get(reverse('core:student_activities')).content.decode('utf-8')
        self.assertNotIn('ใบงานกลุ่มเฉพาะห้อง ม.4/1', h2)

        # หน้าตรวจสอบการส่งงานกรองห้อง 02 ก็ไม่แสดงกิจกรรมนี้ของห้อง 01
        r_sub_02 = ct.get(f"{reverse('core:teacher_submissions')}?room=02&activity_id={act.id}").content.decode('utf-8')
        self.assertIn('ไม่พบข้อมูลที่ตรงกับตัวกรอง', r_sub_02)

    def test_sample_group_activity_room01_10_groups_20_members_excluding_99999(self):
        """ตัวอย่างกิจกรรมที่ 3 ห้อง 4/1: แบ่ง 10 กลุ่ม เลือกแล้ว 20 คน ยกเว้น 99999 พร้อมให้ 99999 เข้าทดลองเลือกกลุ่มได้"""
        teacher = User.objects.get(username='admin')
        st99 = User.objects.get(student_id='99999')
        res = seed_sample_activities_room01(teacher_user=teacher, force_refresh_samples=True)
        act3 = res['act3']

        self.assertTrue(act3.is_group_activity)
        self.assertEqual(act3.group_count, 10)
        self.assertEqual(act3.get_target_rooms_list(), ['01'])

        groups_r01 = list(ActivityGroup.objects.filter(activity=act3, room_code='01').order_by('group_no'))
        self.assertEqual(len(groups_r01), 10)
        total_members = ActivityGroupMember.objects.filter(activity=act3, group__room_code='01').count()
        self.assertEqual(total_members, 20)
        self.assertFalse(ActivityGroupMember.objects.filter(activity=act3, student=st99).exists())

        # กลุ่มที่ 1 เต็ม 3/3 แล้ว, กลุ่มที่ 10 มี 1/3 (ว่าง 2 ที่) -> 99999 เข้ากลุ่ม 1 ไม่ได้ แต่เข้ากลุ่ม 10 ได้!
        cs = Client()
        cs.force_login(st99)
        r_page = cs.get(f"{reverse('core:student_activities')}?activity_id={act3.id}")
        self.assertEqual(r_page.status_code, 200)
        h_page = r_page.content.decode('utf-8')
        self.assertIn('กิจกรรมที่ 3: กิจกรรมกลุ่ม (แบ่ง 10 กลุ่ม)', h_page)
        self.assertIn('#fefce8', h_page)

        r_full = cs.post(reverse('core:api_activity_group_move', args=[act3.id]), {'group_id': groups_r01[0].id})
        self.assertEqual(r_full.status_code, 400)

        r_ok = cs.post(reverse('core:api_activity_group_move', args=[act3.id]), {'group_id': groups_r01[9].id})
        self.assertEqual(r_ok.status_code, 200)
        self.assertEqual(r_ok.json()['my_group_id'], groups_r01[9].id)

    def test_activity_default_score_5_and_remembers_last_score(self):
        """ค่าเริ่มต้นคะแนนกิจกรรมคือ 5 และจำคะแนนกิจกรรมล่าสุดไว้เป็นค่าเริ่มต้นของกิจกรรมใหม่ทุกครั้ง"""
        teacher = User.objects.filter(role=User.ROLE_TEACHER).first()
        ct = Client()
        ct.force_login(teacher)

        setting = SystemSetting.objects.first()
        self.assertEqual(float(setting.last_activity_max_score), 5.0)

        r_new1 = ct.get(reverse('core:teacher_activity_create'))
        self.assertEqual(r_new1.status_code, 200)
        html_new1 = r_new1.content.decode('utf-8')
        self.assertRegex(html_new1, r'id="editorMaxScoreInput"[^>]*value="5(\.0)?"')

        # สร้างใบงานคะแนนเต็ม 8.5 -> ระบบต้องจำ 8.5 ไว้เป็นค่าเริ่มต้นถัดไป
        r_save = ct.post(reverse('core:teacher_activity_create'), {
            'title': 'ใบงานจำคะแนน 8.5',
            'activity_type': LearningActivity.TYPE_QA,
            'max_score': '8.5',
            'is_active': '1',
        })
        self.assertEqual(r_save.status_code, 302)
        setting.refresh_from_db()
        self.assertEqual(float(setting.last_activity_max_score), 8.5)

        r_new2 = ct.get(reverse('core:teacher_activity_create'))
        self.assertEqual(r_new2.status_code, 200)
        self.assertIn('value="8.5"', r_new2.content.decode('utf-8'))

        r_list = ct.get(reverse('core:teacher_activities'))
        self.assertEqual(r_list.status_code, 200)
        self.assertIn('value="8.5"', r_list.content.decode('utf-8'))

        # สร้างผ่านหน้า /teacher/activities/ ด้วยคะแนน 12 -> จำค่า 12.0
        period = ScorePeriod.objects.first()
        r_modal_create = ct.post(reverse('core:teacher_activities'), {
            'action': 'create_activity',
            'title': 'ใบงานจำคะแนน 12',
            'description': 'ทดสอบ',
            'activity_type': LearningActivity.TYPE_GENERAL,
            'max_score': '12',
            'score_period_id': period.id if period else '',
        })
        self.assertEqual(r_modal_create.status_code, 302)
        setting.refresh_from_db()
        self.assertEqual(float(setting.last_activity_max_score), 12.0)

    def test_student_login_redirects_to_attendance_hides_button_when_closed_and_25min_auto_close(self):
        """นักเรียนเข้าสู่ระบบแล้วเข้าหน้าเช็คชื่อทันที, ซ่อนปุ่มเมื่อปิดเช็คชื่อ และปิดอัตโนมัติใน 25 นาที"""
        teacher = User.objects.filter(role=User.ROLE_TEACHER).first()
        room01 = Classroom.objects.get(code='01')
        st99 = User.objects.get(student_id='99999')
        AttendanceSession.objects.update(is_open=False)

        # 1. นักเรียนล็อกอิน OAuth หรือเข้า core:home -> เด้งเข้าหน้าเช็คชื่อทันที
        cs = Client()
        r_oauth = _perform_mock_google_oauth(cs, 's99999@debsirin.ac.th', follow=True)
        self.assertEqual(r_oauth.status_code, 200)
        self.assertEqual(r_oauth.redirect_chain[-1][0], reverse('core:student_attendance'))

        r_home = cs.get(reverse('core:home'))
        self.assertRedirects(r_home, reverse('core:student_attendance'))

        # 2. กรณีไม่ได้เปิดเช็คชื่อห้อง 01 -> ไม่มีปุ่ม ยืนยันการเข้าเรียน และ POST เช็คชื่อไม่ได้
        r_closed = cs.get(reverse('core:student_attendance'))
        self.assertEqual(r_closed.status_code, 200)
        html_closed = r_closed.content.decode('utf-8')
        self.assertNotIn('id="studentCheckinForm"', html_closed)
        self.assertNotIn('<button type="submit"', html_closed)
        cs.post(reverse('core:student_attendance'), {'seat_row': 1, 'seat_col': 1})
        self.assertEqual(AttendanceRecord.objects.filter(student=st99).count(), 0)

        # 3. ครูเปิดเช็คชื่อ -> ค่าเริ่มต้นปิดด้วยตนเอง (0), และทดสอบตั้ง auto_close_minutes = 25
        ct = Client()
        ct.force_login(teacher)
        ct.post(reverse('core:teacher_attendance'), {
            'action': 'create_session',
            'classroom_id': room01.id,
            'title': 'รอบทดสอบ 25 นาที',
            'check_in_code': 'T25MIN',
            'attendance_points': '1.0',
        })
        sess = AttendanceSession.objects.filter(classroom=room01, check_in_code='T25MIN').first()
        self.assertIsNotNone(sess)
        self.assertTrue(sess.is_open)
        self.assertEqual(sess.auto_close_minutes, 0)
        sess.auto_close_minutes = 25
        sess.save(update_fields=['auto_close_minutes'])
        self.assertIsNotNone(sess.opened_at)
        self.assertGreater(sess.remaining_seconds, 0)

        r_open = cs.get(reverse('core:student_attendance'))
        html_open = r_open.content.decode('utf-8')
        self.assertIn('id="studentCheckinForm"', html_open)
        self.assertIn('ยืนยันการเข้าเรียน', html_open)
        self.assertIn('studentCheckinTimer', html_open)

        # 4. ครบ 25 นาที (ย้อนเวลา opened_at ไป 26 นาที) -> ปิดอัตโนมัติทันที และปุ่มหายไป
        sess.opened_at = timezone.now() - timedelta(minutes=26)
        sess.save(update_fields=['opened_at'])
        r_expired = cs.get(reverse('core:student_attendance'))
        html_expired = r_expired.content.decode('utf-8')
        sess.refresh_from_db()
        self.assertFalse(sess.is_open)
        self.assertNotIn('id="studentCheckinForm"', html_expired)
        self.assertNotIn('<button type="submit"', html_expired)

        # 5. ครูสามารถกดเปิดเช็คชื่อใหม่ (ค่าเริ่มต้นปิดด้วยตนเอง auto_close_minutes=0) หรือปิดเองได้
        ct.post(reverse('core:teacher_attendance'), {
            'action': 'toggle_session',
            'session_id': sess.id,
        })
        sess.refresh_from_db()
        self.assertTrue(sess.is_open)
        self.assertEqual(sess.auto_close_minutes, 0)

        ct.post(reverse('core:teacher_attendance'), {
            'action': 'toggle_session',
            'session_id': sess.id,
        })
        sess.refresh_from_db()
        self.assertFalse(sess.is_open)

    def test_sidebar_dropdowns_for_teacher_and_student(self):
        """เมนูด้านข้างของผู้ดูแลระบบ/ครู และนักเรียนเป็นแบบ dropdown ครบทุกหมวด"""
        teacher = User.objects.filter(role=User.ROLE_ADMIN).first() or User.objects.filter(role=User.ROLE_TEACHER).first()
        st99 = User.objects.get(student_id='99999')

        ct = Client()
        ct.force_login(teacher)
        r_t = ct.get(reverse('core:teacher_dashboard'))
        self.assertEqual(r_t.status_code, 200)
        html_t = r_t.content.decode('utf-8')
        for token in (
            'href="#teacherMainNav"', 'id="teacherMainNav"',
            '<div class="sidebar-section">บทเรียน กิจกรรม</div>',
            'href="#teacherGamesNav"', 'id="teacherGamesNav"',
            'href="#teacherSettingsNav"', 'id="teacherSettingsNav"',
            '<div class="sidebar-section">ระบบเกม</div>',
            '<div class="sidebar-section">ตั้งค่าระบบ</div>',
        ):
            self.assertIn(token, html_t)
        self.assertLess(html_t.index('href="#teacherMainNav"'), html_t.index(reverse('core:teacher_dashboard')))
        self.assertLess(html_t.index('id="teacherSettingsNav"'), html_t.index(reverse('core:teacher_students')))
        self.assertLess(html_t.index(reverse('core:teacher_students')), html_t.index(reverse('core:teacher_scores')))

        cs = Client()
        cs.force_login(st99)
        r_s = cs.get(reverse('core:student_attendance'))
        self.assertEqual(r_s.status_code, 200)
        html_s = r_s.content.decode('utf-8')
        for token in (
            'href="#studentMainNav"', 'id="studentMainNav"',
            'href="#studentGamesNav"', 'id="studentGamesNav"',
            'เช็คชื่อเข้าเรียน',
        ):
            self.assertIn(token, html_s)
        self.assertLess(html_s.index(reverse('core:student_dashboard')), html_s.index('href="#studentMainNav"'))

    def test_sorting_multi_room_default_attendance_play_finish_exam_stats_and_delete(self):
        """Sorting เลือกหลายห้อง, ค่าเริ่มต้นจากห้องที่เช็คชื่อล่าสุดแม้ปิดแล้ว, PLAY, จบการสอบบันทึกสถิติ/เปิดสอบใหม่/ลบ"""
        teacher = User.objects.filter(role=User.ROLE_TEACHER).first()
        room01 = Classroom.objects.get(code='01')
        room02 = Classroom.objects.get(code='02')
        room03, _ = Classroom.objects.get_or_create(code='03', defaults={'name': 'ม.4/3', 'grade_level': '4'})
        st_r01 = User.objects.get(student_id='99999')
        st_r02 = User.objects.filter(role=User.ROLE_STUDENT, room_code='02').first()
        if not st_r02:
            st_r02 = User.objects.create(
                username='test_s02_sort', student_id='99902', email='s99902@debsirin.ac.th',
                role=User.ROLE_STUDENT, classroom=room02, room_code='02', class_number=1,
                first_name='ห้องสอง', last_name='ทดสอบ',
            )
        st_r03, _ = User.objects.get_or_create(
            username='test_s03_sort',
            defaults={
                'student_id': '99903', 'email': 's99903@debsirin.ac.th',
                'role': User.ROLE_STUDENT, 'classroom': room03, 'room_code': '03',
                'class_number': 1, 'first_name': 'ห้องสาม', 'last_name': 'ทดสอบ',
            },
        )

        # ปิดเช็คชื่อทั้งหมด แล้วสร้างประวัติเช็คชื่อห้อง 02 ล่าสุด (แม้ปิดแล้ว ค่าเริ่มต้น Sorting ต้องเป็น 02)
        AttendanceSession.objects.update(is_open=False)
        AttendanceSession.objects.create(
            classroom=room02, title='เช็คชื่อห้อง 2 ล่าสุด', check_in_code='R02DEF',
            is_open=False, created_by=teacher, opened_at=timezone.now(),
        )

        act = SortingActivity.objects.first()
        ct = Client()
        ct.force_login(teacher)

        r_default = ct.get(reverse('core:teacher_sorting_manage'))
        self.assertEqual(r_default.status_code, 200)
        self.assertEqual(r_default.context['selected_room'], '02')
        html_def = r_default.content.decode('utf-8')
        self.assertIn('ฝึกเรียงลำดับข้อมูล', html_def)
        self.assertIn('id="sortingRoomCheckboxMenu"', html_def)
        self.assertNotIn('สร้างรอบกิจกรรมเรียงลำดับใหม่', html_def)
        self.assertNotIn('type="number"', html_def)

        # เลือกหลายห้องพร้อมกัน (01, 02)
        r_multi = ct.get(reverse('core:teacher_sorting_manage') + f'?activity_id={act.id}&rooms=01&rooms=02')
        self.assertEqual(r_multi.status_code, 200)
        self.assertEqual(r_multi.context['selected_room'], '01,02')

        # กด PLAY เฉพาะห้อง 01,02 -> สร้าง SortingExamRecord(status='active') และนักเรียนห้อง 01/02 เข้าโหมดสอบ ส่วน 03 ฝึกอิสระ
        play_res = ct.post(reverse('core:api_sorting_broadcast_play', args=[act.id]), {
            'sort_type': 'bubble', 'sort_order': 'asc', 'unit_count': 7, 'room_code': '01,02',
        }).json()
        self.assertTrue(play_res['ok'])
        rec = SortingExamRecord.objects.filter(activity=act, session_no=play_res['session_no']).first()
        self.assertIsNotNone(rec)
        self.assertEqual(rec.status, SortingExamRecord.STATUS_ACTIVE)
        self.assertEqual(rec.room_filter, '01,02')

        c1, c2, c3 = Client(), Client(), Client()
        c1.force_login(st_r01)
        c2.force_login(st_r02)
        c3.force_login(st_r03)
        self.assertTrue(c1.post(reverse('core:api_sorting_heartbeat', args=[act.id])).json()['student_in_exam'])
        self.assertTrue(c2.post(reverse('core:api_sorting_heartbeat', args=[act.id])).json()['student_in_exam'])
        self.assertFalse(c3.post(reverse('core:api_sorting_heartbeat', args=[act.id])).json()['student_in_exam'])

        # นักเรียนห้อง 01 ส่งคะแนนในรอบสอบนี้
        sub = c1.post(reverse('core:api_sorting_submit', args=[act.id]), {
            'session_no': play_res['session_no'], 'right_rounds': 7, 'attempts': 0,
            'time_used': 15.0, 'unit_count': 7, 'sort_type': 'bubble', 'sort_order': 'asc',
        }).json()
        self.assertTrue(sub['ok'])

        # จบการสอบ & บันทึกสถิติ -> ต้องเก็บสถิติและแสดงในหน้าจัดการ
        r_fin = ct.post(reverse('core:teacher_sorting_manage'), {
            'action': 'finish_exam', 'activity_id': act.id, 'room': '01,02',
        }, follow=True)
        self.assertEqual(r_fin.status_code, 200)
        rec.refresh_from_db()
        self.assertEqual(rec.status, SortingExamRecord.STATUS_FINISHED)
        self.assertGreaterEqual(rec.participant_count, 1)
        self.assertGreater(rec.max_score, 0.0)
        stats = rec.get_stats_list()
        self.assertGreaterEqual(len(stats), 1)
        self.assertEqual(stats[0]['student_id'], st_r01.student_id)
        self.assertIn(f'examStatsModal_{rec.id}', r_fin.content.decode('utf-8'))

        # ปิดระบบสอบชั่วคราว -> นักเรียนฝึกฝนอิสระได้ตลอด
        ct.post(reverse('core:teacher_sorting_manage'), {
            'action': 'pause_exam', 'activity_id': act.id, 'room': '01,02',
        })
        act.refresh_from_db()
        rec.refresh_from_db()
        self.assertFalse(act.is_exam_mode)
        self.assertEqual(rec.status, SortingExamRecord.STATUS_PAUSED)

        # เปิดสอบใหม่จากสถิติรอบนี้ แล้วลบสถิติทิ้ง
        ct.post(reverse('core:teacher_sorting_manage'), {
            'action': 'reopen_exam', 'activity_id': act.id, 'record_id': rec.id, 'room': '01,02',
        })
        act.refresh_from_db()
        rec.refresh_from_db()
        self.assertTrue(act.is_exam_mode)
        self.assertEqual(rec.status, SortingExamRecord.STATUS_ACTIVE)

        ct.post(reverse('core:teacher_sorting_manage'), {
            'action': 'delete_exam_record', 'activity_id': act.id, 'record_id': rec.id, 'room': '01,02',
        })
        self.assertFalse(SortingExamRecord.objects.filter(pk=rec.id).exists())

    def test_group_activity_late_last_x_penalizes_entire_group_and_cancels_cleanly(self):
        """นักเรียนเข้าสาย X คนสุดท้าย -> สมาชิกทุกคนในกลุ่มกิจกรรมเดียวกันถูกหักคะแนนทั้งกลุ่ม และยกเลิกคืนคะแนนครบ"""
        teacher = User.objects.filter(role=User.ROLE_TEACHER).first()
        room01 = Classroom.objects.get(code='01')
        students = list(User.objects.filter(role=User.ROLE_STUDENT, room_code='01').order_by('class_number')[:3])
        st_late, st_mate1, st_other = students[0], students[1], students[2]

        grp_act = LearningActivity.objects.create(
            title='ใบงานกลุ่มลงโทษสายทั้งกลุ่ม', is_group_activity=True, group_count=3,
            max_group_size=4, target_rooms_json=json.dumps(['01']), created_by=teacher,
        )
        g1 = ActivityGroup.objects.create(activity=grp_act, room_code='01', group_no=1, name='กลุ่มที่ 1')
        g2 = ActivityGroup.objects.create(activity=grp_act, room_code='01', group_no=2, name='กลุ่มที่ 2')
        ActivityGroupMember.objects.create(activity=grp_act, group=g1, student=st_late)
        ActivityGroupMember.objects.create(activity=grp_act, group=g1, student=st_mate1)
        ActivityGroupMember.objects.create(activity=grp_act, group=g2, student=st_other)

        sess = AttendanceSession.objects.create(
            classroom=room01, title='คาบทดสอบเข้าสายกลุ่ม', check_in_code='LATEGRP', is_open=True, created_by=teacher,
        )
        AttendanceRecord.objects.create(session=sess, student=st_late, seat_row=1, seat_col=1)
        AttendanceRecord.objects.create(session=sess, student=st_mate1, seat_row=1, seat_col=2)
        AttendanceRecord.objects.create(session=sess, student=st_other, seat_row=1, seat_col=3)

        b_late = float(st_late.total_score or 0.0)
        b_mate = float(st_mate1.total_score or 0.0)
        b_other = float(st_other.total_score or 0.0)

        ct = Client()
        ct.force_login(teacher)
        resp = ct.post(reverse('core:api_classroom_attendance_batch_score', args=[room01.id]), {
            'action': 'award',
            'session_id': sess.id,
            'student_ids': [str(st_late.id)],
            'points': '-1',
            'reason': 'เข้าสาย 1 คนสุดท้าย',
            'apply_to_group': '1',
            'group_activity_id': grp_act.id,
        }).json()
        self.assertTrue(resp['ok'])
        self.assertEqual(resp['direct_count'], 1)
        self.assertEqual(resp['group_penalty_count'], 1)
        self.assertEqual(resp['affected_count'], 2)

        st_late.refresh_from_db()
        st_mate1.refresh_from_db()
        st_other.refresh_from_db()
        self.assertAlmostEqual(float(st_late.total_score), b_late - 1.0, places=2)
        self.assertAlmostEqual(float(st_mate1.total_score), b_mate - 1.0, places=2)
        self.assertAlmostEqual(float(st_other.total_score), b_other, places=2)

        # ยกเลิก batch -> คืนคะแนนทั้งคนมาสายและสมาชิกกลุ่มครบถ้วน
        c_resp = ct.post(reverse('core:api_classroom_attendance_batch_score', args=[room01.id]), {
            'action': 'cancel', 'session_id': sess.id, 'batch_id': resp['batch_id'],
        }).json()
        self.assertTrue(c_resp['ok'])
        self.assertEqual(c_resp['cancelled_count'], 2)
        st_late.refresh_from_db()
        st_mate1.refresh_from_db()
        self.assertAlmostEqual(float(st_late.total_score), b_late, places=2)
        self.assertAlmostEqual(float(st_mate1.total_score), b_mate, places=2)

    def test_individual_activity_group_and_material_check_grading_and_new_submissions_ui(self):
        """กิจกรรมเดี่ยว: ตัวเลือก พิจารณาแบบกลุ่ม + พิจารณาตรวจสอบ + หน้าตรวจสอบการส่งงานเอาลดสัดส่วนออก"""
        teacher = User.objects.filter(role=User.ROLE_TEACHER).first()
        room01 = Classroom.objects.get(code='01')
        period = ScorePeriod.objects.filter(is_finalized=False).first()
        st = list(User.objects.filter(role=User.ROLE_STUDENT, room_code='01').order_by('class_number')[:4])
        # Group A: st[0], st[1] (ทั้งคู่ส่งงาน, เฉพาะ st[0] ถูกกดตรวจสอบ, st[1] ไม่ถูกตรวจสอบ)
        # Group B: st[2], st[3] (st[2] ส่งงาน + ตรวจสอบ, st[3] ไม่ส่งงาน + ตรวจสอบ)
        grp_act = LearningActivity.objects.create(
            title='ใบงานกลุ่มอ้างอิง', is_group_activity=True, group_count=2, score_period=period,
            target_rooms_json=json.dumps(['01']), created_by=teacher,
        )
        g_a = ActivityGroup.objects.create(activity=grp_act, room_code='01', group_no=1, name='กลุ่ม A')
        g_b = ActivityGroup.objects.create(activity=grp_act, room_code='01', group_no=2, name='กลุ่ม B')
        ActivityGroupMember.objects.create(activity=grp_act, group=g_a, student=st[0])
        ActivityGroupMember.objects.create(activity=grp_act, group=g_a, student=st[1])
        ActivityGroupMember.objects.create(activity=grp_act, group=g_b, student=st[2])
        ActivityGroupMember.objects.create(activity=grp_act, group=g_b, student=st[3])

        ind_act = LearningActivity.objects.create(
            title='ใบงานเดี่ยวเช็คกลุ่ม+สมุด', is_group_activity=False, score_period=period,
            max_score=5.0, target_rooms_json=json.dumps(['01']),
            require_group_complete=True, require_material_check=True, group_source_activity=grp_act,
            created_by=teacher,
        )
        today = timezone.localdate()
        StudentMaterialCheck.objects.create(classroom=room01, student=st[0], check_date=today, has_book=True, has_notebook=True)
        StudentMaterialCheck.objects.create(classroom=room01, student=st[2], check_date=today, has_book=True, has_notebook=True)
        StudentMaterialCheck.objects.create(classroom=room01, student=st[3], check_date=today, has_book=True, has_notebook=True)

        sub0 = ActivitySubmission.objects.create(activity=ind_act, student=st[0], work_title='A0')
        sub1 = ActivitySubmission.objects.create(activity=ind_act, student=st[1], work_title='A1')
        sub2 = ActivitySubmission.objects.create(activity=ind_act, student=st[2], work_title='B2')

        ct = Client()
        ct.force_login(teacher)

        # หน้าสร้าง/กำหนดคะแนนกิจกรรม ต้องไม่มีตัวเลือก พิจารณาแบบกลุ่ม และ พิจารณาตรวจสอบ (ใช้เฉพาะตอนตรวจสอบการส่งงานเท่านั้น)
        ed_new_html = ct.get(reverse('core:teacher_activity_create')).content.decode('utf-8')
        ed_edit_html = ct.get(reverse('core:teacher_activity_edit', args=[ind_act.id])).content.decode('utf-8')
        for ed_html in (ed_new_html, ed_edit_html):
            self.assertNotIn('ตัวเลือกการให้คะแนนเพิ่มเติมสำหรับกิจกรรมเดี่ยว', ed_html)
            self.assertNotIn('พิจารณาแบบกลุ่ม', ed_html)
            self.assertNotIn('พิจารณาตรวจสอบ', ed_html)

        # หน้า UI ตรวจสอบการส่งงานต้องไม่มีข้อความเก่า + มี checkbox เงื่อนไขเพิ่มเติม (ค่าเริ่มต้นไม่ถูกติ๊กจากกิจกรรม) + ช่องคะแนนเต็ม/คะแนนที่ได้รับแบบ readonly
        page = ct.get(f"{reverse('core:teacher_submissions')}?room=01&activity_id={ind_act.id}")
        self.assertEqual(page.status_code, 200)
        html = page.content.decode('utf-8')
        self.assertNotIn('ตามเกณฑ์รอบตรวจแต่ละกิจกรรม / ลดทีละ 1', html)
        self.assertNotIn('ลดตามสัดส่วนคงเหลือ', html)
        self.assertIn('พิจารณาแบบกลุ่ม', html)
        self.assertIn('พิจารณาตรวจสอบ', html)
        self.assertIn('id="chkConsiderGroup"', html)
        self.assertIn('id="chkConsiderMaterial"', html)
        self.assertNotRegex(html, r'id="chkConsiderGroup"[^>]*checked')
        self.assertNotRegex(html, r'id="chkConsiderMaterial"[^>]*checked')
        self.assertIn('id="bulkAwardScoreInput"', html)
        self.assertIn('id="btnEnableBulkScoreEdit"', html)

        # ตรวจโดยเปิดทั้ง consider_group + consider_material_check -> ทั้ง Group A (st[1] ไม่ตรวจสมุด) และ Group B (st[3] ไม่ส่งงาน) ไม่ผ่าน
        ct.post(reverse('core:teacher_submissions'), {
            'action': 'grade_all_ungraded',
            'room': '01',
            'activity_id': ind_act.id,
            'consider_group': '1',
            'consider_material_check': '1',
            'group_source_activity_id': grp_act.id,
            'check_date': today.strftime('%Y-%m-%d'),
        })
        sub0.refresh_from_db()
        sub1.refresh_from_db()
        sub2.refresh_from_db()
        self.assertIsNone(sub0.score_awarded)
        self.assertIsNone(sub1.score_awarded)
        self.assertIsNone(sub2.score_awarded)

        # ตรวจเฉพาะ consider_group=1 (ไม่เปิด material) -> Group A ส่งครบทั้งกลุ่ม จึงได้คะแนนทั้ง sub0, sub1! ส่วน Group B ยังขาด sub3
        ct.post(reverse('core:teacher_submissions'), {
            'action': 'grade_all_ungraded',
            'room': '01',
            'activity_id': ind_act.id,
            'consider_group': '1',
            'group_source_activity_id': grp_act.id,
        })
        sub0.refresh_from_db()
        sub1.refresh_from_db()
        sub2.refresh_from_db()
        self.assertEqual(sub0.score_awarded, 5.0)
        self.assertEqual(sub1.score_awarded, 5.0)
        self.assertIsNone(sub2.score_awarded)

        # รีเซ็ตและทดสอบ consider_material_check อย่างเดียว -> sub0 และ sub2 ถูกตรวจสอบ (ได้คะแนนตามรอบ 1 หรือ override=4), sub1 ไม่ถูกตรวจ
        sub0.score_awarded = None; sub0.save(update_fields=['score_awarded'])
        sub1.score_awarded = None; sub1.save(update_fields=['score_awarded'])
        ct.post(reverse('core:teacher_submissions'), {
            'action': 'grade_all_ungraded',
            'room': '01',
            'activity_id': ind_act.id,
            'consider_material_check': '1',
            'use_override_score': '1',
            'override_score': '4',
            'check_date': today.strftime('%Y-%m-%d'),
        })
        sub0.refresh_from_db()
        sub1.refresh_from_db()
        sub2.refresh_from_db()
        self.assertEqual(sub0.score_awarded, 4.0)
        self.assertIsNone(sub1.score_awarded)
        self.assertEqual(sub2.score_awarded, 4.0)

    def test_student_activity_ai_review_and_peer_similarity_warning(self):
        """AI ตรวจคำตอบเบื้องต้นระหว่างส่งว่าเพียงพอ/ตรงคำถามหรือไม่ และเตือนเมื่อคำตอบคล้ายเพื่อน"""
        teacher = User.objects.filter(role=User.ROLE_TEACHER).first()
        st = list(User.objects.filter(role=User.ROLE_STUDENT, room_code='01').order_by('class_number')[:2])
        act = LearningActivity.objects.create(
            title='อธิบายอัลกอริทึม Bubble Sort และหลักการทำงาน',
            description='จงอธิบายขั้นตอนการสลับตำแหน่งใน Bubble Sort โดยละเอียด',
            activity_type=LearningActivity.TYPE_QA,
            max_score=5.0,
            target_rooms_json=json.dumps(['01']),
            created_by=teacher,
        )
        peer_ans = 'Bubble Sort คือการจัดเรียงข้อมูลโดยเปรียบเทียบสมาชิกคู่ที่ติดกันแล้วสลับตำแหน่งไปเรื่อยๆ'
        ActivitySubmission.objects.create(activity=act, student=st[0], work_title='Bubble Sort', work_text=peer_ans)

        cs = Client()
        cs.force_login(st[1])

        # 1. คำตอบสั้นไม่เพียงพอ ("ไม่รู้") -> AI แจ้งเตือน
        r_short = cs.post(reverse('core:api_activity_ai_check', args=[act.id]), {
            'work_title': 'ไม่รู้', 'work_text': 'ไม่รู้',
        }).json()
        self.assertTrue(r_short['ok'])
        self.assertFalse(r_short['is_sufficient'])
        self.assertEqual(r_short['status'], 'warning')

        # 2. คำตอบนอกประเด็น ("กินข้าวเหนียวหมูปิ้งอร่อยมากครับวันนี้") -> AI เตือนว่าไม่ตรงคำถาม
        r_off = cs.post(reverse('core:api_activity_ai_check', args=[act.id]), {
            'work_title': 'บันทึกประจำวัน', 'work_text': 'กินข้าวเหนียวหมูปิ้งอร่อยมากครับวันนี้',
        }).json()
        self.assertTrue(r_off['ok'])
        self.assertFalse(r_off['is_relevant'])

        # 3. คำตอบคล้ายกับของเพื่อน (st[0]) -> แจ้ง similarity_warning ทั้งใน API และเมื่อกดส่งจริง
        r_sim = cs.post(reverse('core:api_activity_ai_check', args=[act.id]), {
            'work_title': 'Bubble Sort', 'work_text': peer_ans,
        }).json()
        self.assertTrue(r_sim['is_similar'])
        self.assertGreaterEqual(r_sim['similarity_percent'], 90.0)
        self.assertIn('คล้ายกับเพื่อน', r_sim['similarity_warning'])

        resp_sub = cs.post(reverse('core:student_activities'), {
            'action': 'submit_work',
            'activity_id': act.id,
            'work_title': 'Bubble Sort',
            'work_text': peer_ans,
        }, follow=True)
        self.assertEqual(resp_sub.status_code, 200)
        sub_saved = ActivitySubmission.objects.get(activity=act, student=st[1])
        self.assertIn('คล้ายกับเพื่อน', sub_saved.similarity_warning)

    def test_game_menu_order_no_parens_and_bingo_stats_integrated(self):
        """เรียงเมนูเกมใหม่ (วงล้อ Bingo -> สุ่ม ID Lotto -> เรียงลำดับ), สถิติ Bingo รวมในหน้าวงล้อ และไม่มีข้อความวงเล็บอธิบาย"""
        admin = User.objects.get(username='admin')
        ct = Client()
        ct.force_login(admin)
        html_t = ct.get(reverse('core:teacher_dashboard')).content.decode('utf-8')
        idx_bingo = html_t.find('วงล้อ Bingo')
        idx_lotto = html_t.find('สุ่ม ID Lotto')
        idx_sort = html_t.find('เรียงลำดับ')
        self.assertGreater(idx_bingo, 0)
        self.assertLess(idx_bingo, idx_lotto)
        self.assertLess(idx_lotto, idx_sort)
        self.assertNotIn('(Sorting)', html_t)
        self.assertNotIn('Debsirin Lotto', html_t)

        # สถิติ Bingo แสดงรวมอยู่ในหน้าจัดการวงล้อ Bingo
        r_stats_tab = ct.get(reverse('core:teacher_bingo_manage') + '?tab=stats')
        self.assertEqual(r_stats_tab.status_code, 200)
        h_stats = r_stats_tab.content.decode('utf-8')
        self.assertIn('ตัวเลขที่ถูกเปิดบ่อย', h_stats)
        self.assertIn('สถิติผู้ชนะ Bingo แยกตามห้องและกลุ่ม', h_stats)

        room = BingoRoom.objects.first()
        r_ctrl = ct.get(reverse('core:teacher_bingo_control', args=[room.id]))
        self.assertEqual(r_ctrl.status_code, 200)
        self.assertIn('ให้นักเรียนเลขที่ X เป็นผู้ออกเลข', r_ctrl.content.decode('utf-8'))
        self.assertIn('ตัวเลขที่ถูกเปิดบ่อย', r_ctrl.content.decode('utf-8'))

    def test_bingo_teacher_grants_picker_class_number_guard_and_forfeit(self):
        """Bingo: นักเรียนต้องรอครูกดให้สิทธิ์เลขที่ X แล้วกด 'กดรับสิทธิ์ออกเลข' ก่อน จึงจะเลือกเลขได้ และกดสละสิทธิ์ได้เมื่อไม่มีเลขที่เลือกได้"""
        teacher = User.objects.filter(role=User.ROLE_TEACHER).first()
        room01 = Classroom.objects.get(code='01')
        st = User.objects.get(student_id='99999')
        room = BingoRoom.objects.create(
            title='Bingo ทดสอบสิทธิ์เลขที่ X', is_grade_wide=True, size=3,
            number_range='1-20', win_patterns='horizontal', allow_student_pick=True, created_by=teacher,
        )
        # 3x3: corners={0,2,6,8}->1,3,7,9; center={4}->5; non-special={1:2, 3:4, 5:6, 7:8}
        BingoCard.objects.create(room=room, student=st, card_data=json.dumps([1, 2, 3, 4, 5, 6, 7, 8, 9]), is_locked=True)

        cs = Client()
        cs.force_login(st)
        ct = Client()
        ct.force_login(teacher)

        # หน้าเล่นฝั่งนักเรียนต้องไม่แสดงข้อความ "คุณยังไม่ได้รับสิทธิ์ออกเลขจากครูผู้สอนในขณะนี้"
        r_play = cs.get(reverse('core:student_bingo_play', args=[room.id]))
        self.assertEqual(r_play.status_code, 200)
        h_play = r_play.content.decode('utf-8')
        self.assertNotIn('คุณยังไม่ได้รับสิทธิ์ออกเลขจากครูผู้สอนในขณะนี้', h_play)
        self.assertNotIn('ยังไม่ได้รับสิทธิ์ออกเลขจากครูผู้สอน', h_play)

        # 1. ยังไม่ได้รับสิทธิ์จากครู -> กดเลือกเลข 2 ต้องถูกปฏิเสธ (403) และกดรับสิทธิ์เองก็ 403
        r_denied = cs.post(reverse('core:api_bingo_student_pick', args=[room.id]), {'number': 2})
        self.assertEqual(r_denied.status_code, 403)
        r_acc_denied = cs.post(reverse('core:api_bingo_student_accept', args=[room.id]))
        self.assertEqual(r_acc_denied.status_code, 403)

        # 2. ครูให้สิทธิ์นักเรียนเลขที่ st.class_number ในห้อง 01 -> ต้องกดรับสิทธิ์ก่อน (ยังออกเลขไม่ได้)
        r_grant = ct.post(reverse('core:api_bingo_grant_picker', args=[room.id]), {
            'action': 'grant', 'room_code': room01.code, 'class_number': st.class_number,
        }).json()
        self.assertTrue(r_grant['ok'])
        self.assertGreater(r_grant['valid_pick_count'], 0)

        r_before_accept = cs.post(reverse('core:api_bingo_student_pick', args=[room.id]), {'number': 2})
        self.assertEqual(r_before_accept.status_code, 403)

        r_accept = cs.post(reverse('core:api_bingo_student_accept', args=[room.id])).json()
        self.assertTrue(r_accept['ok'])
        room.refresh_from_db()
        self.assertTrue(room.active_picker_accepted)

        # 3. เลือกมุม (1) ไม่ได้, เลือกเลข 2 ได้ -> หลังเลือก สิทธิ์ถูกเคลียร์อัตโนมัติและต้องขอสิทธิ์ใหม่
        r_corner = cs.post(reverse('core:api_bingo_student_pick', args=[room.id]), {'number': 1}).json()
        self.assertFalse(r_corner['ok'])
        r_ok = cs.post(reverse('core:api_bingo_student_pick', args=[room.id]), {'number': 2}).json()
        self.assertTrue(r_ok['ok'])
        self.assertEqual(r_ok['number'], 2)
        room.refresh_from_db()
        self.assertFalse(room.active_picker_accepted)

        r_again = cs.post(reverse('core:api_bingo_student_pick', args=[room.id]), {'number': 4})
        self.assertEqual(r_again.status_code, 403)

        # 4. เปิดเลข 4, 5, 6, 8 ออกไปแล้ว -> เหลือแค่มุม 1,3,7,9 ไม่มีเลขที่เลือกได้ตามกติกา -> รับสิทธิ์แล้วกดสละสิทธิ์ได้
        for n in (4, 5, 6, 8):
            BingoDrawnNumber.objects.get_or_create(room=room, target_room_code='01', number=n, defaults={'drawn_by_mode': 'normal'})
        r_grant2 = ct.post(reverse('core:api_bingo_grant_picker', args=[room.id]), {
            'action': 'grant', 'room_code': room01.code, 'class_number': st.class_number,
        }).json()
        self.assertEqual(r_grant2['valid_pick_count'], 0)

        r_acc2 = cs.post(reverse('core:api_bingo_student_accept', args=[room.id])).json()
        self.assertTrue(r_acc2['ok'])
        r_forfeit = cs.post(reverse('core:api_bingo_student_forfeit', args=[room.id])).json()
        self.assertTrue(r_forfeit['ok'])
        room.refresh_from_db()
        self.assertIsNone(room.active_picker_student)
        self.assertFalse(room.active_picker_accepted)
        self.assertIn('สละสิทธิ์', room.last_picker_event)

    def test_id_lotto_rename_and_four_filters(self):
        """ID LOTTO พร้อมตัวกรอง 4 เงื่อนไข: ส่งงานกิจกรรม, ไม่เป็น X คนสุดท้าย, ตรวจสอบแล้ว, ได้นำเสนอกิจกรรม"""
        teacher = User.objects.filter(role=User.ROLE_TEACHER).first()
        room01 = Classroom.objects.get(code='01')
        st = list(User.objects.filter(role=User.ROLE_STUDENT, room_code='01').order_by('class_number')[:3])
        today = timezone.localdate()

        act = LearningActivity.objects.create(title='ใบงานกรอง ID LOTTO', max_score=5.0, created_by=teacher)
        # st[0] และ st[1] ส่งงาน, แต่ st[1] เข้าสาย(-1), st[0] และ st[2] ถูกตรวจสอบสมุดหนังสือ, เฉพาะ st[0] นำเสนอกิจกรรม
        ActivitySubmission.objects.create(activity=act, student=st[0], work_title='ส่ง 0')
        ActivitySubmission.objects.create(activity=act, student=st[1], work_title='ส่ง 1')
        ScoreLog.objects.create(student=st[1], points=-1.0, reason='เข้าสาย 1 คนสุดท้าย', source_module='attendance', awarded_by=teacher)
        StudentMaterialCheck.objects.create(classroom=room01, student=st[0], check_date=today, has_book=True, has_notebook=True)
        StudentMaterialCheck.objects.create(classroom=room01, student=st[2], check_date=today, has_book=True, has_notebook=True)
        ActivityPresentationDraw.objects.create(activity=act, student=st[0], classroom=room01, draw_date=today, is_removed=False)

        sess = LottoSession.objects.create(
            title='ID LOTTO ห้อง 4/1',
            classroom=room01,
            filter_submitted_activity=True,
            filter_activity=act,
            filter_exclude_last_x=True,
            filter_last_x_count=1,
            filter_material_checked=True,
            filter_presented_activity=True,
            filter_check_date=today,
            created_by=teacher,
        )

        ct = Client()
        ct.force_login(teacher)
        r_page = ct.get(reverse('core:teacher_lotto_manage') + f'?session_id={sess.id}')
        self.assertEqual(r_page.status_code, 200)
        h_page = r_page.content.decode('utf-8')
        self.assertIn('ID LOTTO', h_page)
        self.assertNotIn('Debsirin Lotto', h_page)
        for lbl in (
            'เฉพาะคนที่ส่งงานกิจกรรม',
            'เฉพาะคนที่ไม่ได้เป็น',
            'เฉพาะคนที่ตรวจสอบแล้ว',
            'เฉพาะคนที่ได้นำเสนอกิจกรรม',
        ):
            self.assertIn(lbl, h_page)

        draw_res = ct.post(reverse('core:api_lotto_draw', args=[sess.id])).json()
        self.assertTrue(draw_res['ok'])
        self.assertEqual(draw_res['student_id'], (st[0].student_id or '').zfill(5))

    def test_sorting_dropdown_delete_recalculates_score_and_typed_top_x(self):
        """เรียงลำดับ: dropdown กิจกรรมทั้งหมดลบได้พร้อมคำนวณคะแนนใหม่ (บล็อกเมื่อช่วงคะแนนล็อก), และพิมพ์จำนวนคนสูงสุดเอง without type=number"""
        teacher = User.objects.filter(role=User.ROLE_TEACHER).first()
        st = User.objects.get(student_id='99999')
        st.recalculate_total_score()
        base_score = float(st.total_score)

        act = SortingActivity.objects.create(
            title='สอบเรียงลำดับทดสอบลบ', mode='bubble_asc', is_active=True,
            is_exam_mode=True, top_x_reward=5, session_no=1, created_by=teacher,
        )
        SortingScore.objects.create(
            activity=act, student=st, session_no=act.session_no, play_round_no=1,
            score=10.0, cumulative_score=10.0, time_used=8.5, status='completed',
        )

        ct = Client()
        ct.force_login(teacher)

        r_manage = ct.get(reverse('core:teacher_sorting_manage') + f'?activity_id={act.id}')
        r_sum = ct.get(reverse('core:teacher_sorting_summary', args=[act.id]))
        for resp in (r_manage, r_sum):
            self.assertEqual(resp.status_code, 200)
            html = resp.content.decode('utf-8')
            self.assertNotIn('type="number"', html)
            self.assertIn('ให้คะแนน', html)
            self.assertIn('คน สูงสุด', html)
            self.assertIn('name="top_x_reward"', html)
        self.assertIn('sortingAllActivitiesCollapse', r_manage.content.decode('utf-8'))
        self.assertIn('กิจกรรมทั้งหมด', r_manage.content.decode('utf-8'))

        # พิมพ์จำนวนคนสูงสุด = 2 คน แล้วให้คะแนน
        r_reward = ct.post(reverse('core:teacher_sorting_manage') + f'?activity_id={act.id}', {
            'action': 'reward_top_x',
            'activity_id': act.id,
            'top_x_reward': '2',
            'room': 'all',
        }, follow=True)
        self.assertEqual(r_reward.status_code, 200)
        act.refresh_from_db()
        st.refresh_from_db()
        self.assertEqual(act.top_x_reward, 2)
        self.assertGreater(float(st.total_score), base_score)
        linked_logs = ScoreLog.objects.filter(student=st, source_module='sorting', reason__contains=f'[SORT_ACT:{act.id}]')
        self.assertTrue(linked_logs.exists())

        # ทดสอบลบกิจกรรมเมื่ออยู่ในช่วงคะแนนที่ล็อก -> ต้องถูกบล็อก
        final_period = ScorePeriod.objects.create(name='ช่วงล็อกทดสอบ Sorting', order_no=99, max_score=10, is_finalized=True)
        linked_logs.update(score_period=final_period)
        ct.post(reverse('core:teacher_sorting_manage'), {
            'action': 'delete_activity', 'activity_id': act.id,
        })
        self.assertTrue(SortingActivity.objects.filter(pk=act.id).exists())

        # ปลดล็อกช่วงคะแนน แล้วลบกิจกรรม -> ScoreLog ของกิจกรรมหายไปและคะแนนนักเรียนคืนค่าเดิม
        final_period.is_finalized = False
        final_period.save(update_fields=['is_finalized'])
        ct.post(reverse('core:teacher_sorting_manage'), {
            'action': 'delete_activity', 'activity_id': act.id,
        }, follow=True)
        self.assertFalse(SortingActivity.objects.filter(pk=act.id).exists())
        self.assertFalse(ScoreLog.objects.filter(student=st, source_module='sorting', reason__contains=f'[SORT_ACT:{act.id}]').exists())
        st.refresh_from_db()
        self.assertAlmostEqual(float(st.total_score), base_score, places=2)

    def test_bingo_control_back_button_pills_only_scope_colors_and_reset(self):
        """วงล้อ Bingo: ปุ่มกลับหน้าแรก Bingo, ใช้เฉพาะปุ่มห้อง (ไม่มี combobox), แยกสีเขียว(ระดับ)/เหลือง(ห้อง) และรีเซ็ตสถานะรับสิทธิ์"""
        teacher = User.objects.filter(role=User.ROLE_TEACHER).first()
        st = User.objects.get(student_id='99999')
        room = BingoRoom.objects.create(
            title='Bingo ทดสอบสีและปุ่มห้อง', is_grade_wide=True, size=3,
            number_range='1-20', win_patterns='horizontal', allow_student_pick=True,
            active_picker_student=st, active_picker_room_code=st.room_code, active_picker_accepted=True,
            created_by=teacher,
        )
        BingoDrawnNumber.objects.create(room=room, target_room_code='all', number=3, drawn_by_mode='normal')
        BingoDrawnNumber.objects.create(room=room, target_room_code='01', number=7, drawn_by_mode='normal')

        ct = Client()
        ct.force_login(teacher)
        r_ctrl = ct.get(reverse('core:teacher_bingo_control', args=[room.id]) + '?room_filter=01')
        self.assertEqual(r_ctrl.status_code, 200)
        h_ctrl = r_ctrl.content.decode('utf-8')
        self.assertIn(reverse('core:teacher_bingo_manage'), h_ctrl)
        self.assertNotIn('id="roomFilterSelect"', h_ctrl)
        self.assertIn('id="roomFilterPillsBox"', h_ctrl)
        self.assertIn('.num-chip.drawn-all', h_ctrl)
        self.assertIn('.num-chip.drawn-room', h_ctrl)
        self.assertIn('bg-success', h_ctrl)
        self.assertIn('bg-warning', h_ctrl)

        state = ct.get(reverse('core:api_bingo_state', args=[room.id]) + '?room_filter=01').json()
        self.assertTrue(state['ok'])
        self.assertEqual(state['drawn_scope_map'].get('3'), 'all')
        self.assertEqual(state['drawn_scope_map'].get('7'), 'room')
        r01_entry = next((x for x in state['drawn_by_room'] if x['room_code'] == '01'), None)
        self.assertIsNotNone(r01_entry)
        self.assertIn({'number': 3, 'scope': 'all'}, r01_entry['effective_items'])
        self.assertIn({'number': 7, 'scope': 'room'}, r01_entry['effective_items'])

        ct.post(reverse('core:teacher_bingo_control', args=[room.id]), {
            'action': 'reset_drawn', 'reset_scope': 'all', 'room_filter': '01', 'confirm_password': '1234',
        })
        room.refresh_from_db()
        self.assertIsNone(room.active_picker_student)
        self.assertFalse(room.active_picker_accepted)

    def test_student_three_dropdown_sidebar_and_dashboard_lotto_stats(self):
        """เมนูนักเรียน: แบ่ง 3 dropdown (ข้อมูลส่วนตัว, บทเรียน กิจกรรม, กิจกรรมเกม), ไม่มีเมนู ID LOTTO แต่แสดงสถิติ ID LOTTO ในแดชบอร์ด"""
        teacher = User.objects.filter(role=User.ROLE_TEACHER).first()
        st = User.objects.get(student_id='99999')
        lotto_sess = LottoSession.objects.create(title='Lotto ทดสอบสถิติ', created_by=teacher)
        LottoResult.objects.create(session=lotto_sess, student=st, order_index=1, points_awarded=2.0, is_awarded=True)

        cs = Client()
        cs.force_login(st)
        r_dash = cs.get(reverse('core:student_dashboard'))
        self.assertEqual(r_dash.status_code, 200)
        h_dash = r_dash.content.decode('utf-8')
        self.assertIn('id="studentMainNav"', h_dash)
        self.assertIn('id="studentLearnNav"', h_dash)
        self.assertIn('id="studentGamesNav"', h_dash)
        self.assertIn('ข้อมูลส่วนตัว', h_dash)
        self.assertIn('บทเรียน กิจกรรม', h_dash)
        self.assertIn('กิจกรรมเกม', h_dash)
        self.assertNotIn(f'href="{reverse("core:student_lotto")}"', h_dash)
        self.assertIn('สถิติการสุ่ม ID LOTTO ของคุณ', h_dash)
        self.assertIn('1 ครั้ง', h_dash)
        self.assertIn('+2.0', h_dash)

    def test_score_rank_tiers_defaults_boundaries_admin_edit_and_student_scores(self):
        """ระดับตามช่วงคะแนน (% รวม 2 ช่วง): 7 ขั้นมาตรฐาน Member..Crown, แก้ไข/อัปโหลดไอคอนโดย Admin และแสดงผลฝั่งนักเรียน"""
        tiers = ensure_default_score_rank_tiers(reset=True)
        self.assertEqual([t.code for t in tiers], ['member', 'bronze', 'silver', 'gold', 'platinum', 'diamond', 'crown'])

        expected_cases = [
            (0.0, 'member'),
            (20.0, 'member'),
            (20.1, 'bronze'),
            (40.0, 'bronze'),
            (40.1, 'silver'),
            (50.0, 'silver'),
            (50.1, 'gold'),
            (70.0, 'gold'),
            (70.1, 'platinum'),
            (80.0, 'platinum'),
            (80.1, 'diamond'),
            (94.9, 'diamond'),
            (95.0, 'crown'),
            (100.0, 'crown'),
        ]
        for pct, expected_code in expected_cases:
            resolved = resolve_score_rank(pct, tiers)
            self.assertEqual(resolved.code, expected_code, f'percent={pct}')

        # ทดสอบคำนวณ % รวม 2 ช่วงคะแนน (ช่วงละ 50 คะแนน = เต็ม 100 คะแนน, รวมได้ 85 -> 85% -> Diamond)
        st = User.objects.get(student_id='99999')
        teacher = User.objects.filter(role=User.ROLE_TEACHER).first()
        ScoreLog.objects.filter(student=st).delete()
        ScorePeriod.objects.all().delete()
        p1 = ScorePeriod.objects.create(name='กลางภาค (50)', order_no=1, max_score=50.0, score_calc_mode=ScorePeriod.CALC_DIRECT)
        p2 = ScorePeriod.objects.create(name='ปลายภาค (50)', order_no=2, max_score=50.0, score_calc_mode=ScorePeriod.CALC_DIRECT)
        ScoreLog.objects.create(student=st, score_period=p1, points=45.0, reason='คะแนนช่วง 1', source_module='bonus', awarded_by=teacher)
        ScoreLog.objects.create(student=st, score_period=p2, points=40.0, reason='คะแนนช่วง 2', source_module='bonus', awarded_by=teacher)

        overview = compute_student_rank_overview(st)
        self.assertEqual(overview['overall_max'], 100.0)
        self.assertEqual(overview['overall_score'], 85.0)
        self.assertEqual(overview['overall_percent'], 85.0)
        self.assertEqual(overview['overall_rank'].code, 'diamond')

        cs = Client()
        cs.force_login(st)
        r_scores = cs.get(reverse('core:student_scores'))
        self.assertEqual(r_scores.status_code, 200)
        h_scores = r_scores.content.decode('utf-8')
        self.assertIn('Diamond', h_scores)
        self.assertIn('85.0%', h_scores)
        self.assertIn('/static/ranks/trophy_diamond.png', h_scores)
        for t in tiers:
            self.assertTrue(t.icon_url.endswith('.png'))
            png_file = Path(settings.BASE_DIR) / t.icon_url.lstrip('/')
            self.assertTrue(png_file.is_file(), f'Missing trophy icon: {png_file}')

        # ทดสอบ Admin แก้ไขระดับคะแนน + อัปโหลดไอคอน + คืนค่ามาตรฐาน
        admin = User.objects.get(username='admin')
        ca = Client()
        ca.force_login(admin)
        r_get = ca.get(reverse('core:admin_rank_settings'))
        self.assertEqual(r_get.status_code, 200)
        self.assertIn('Member', r_get.content.decode('utf-8'))

        member_tier = ScoreRankTier.objects.get(code='member')
        buf = io.BytesIO()
        Image.new('RGBA', (16, 16), (255, 0, 0, 255)).save(buf, format='PNG')
        upload_png = SimpleUploadedFile('custom_member.png', buf.getvalue(), content_type='image/png')

        post_data = {'action': 'save_ranks', f'custom_icon_{member_tier.id}': upload_png}
        for t in ScoreRankTier.objects.all():
            post_data[f'name_{t.id}'] = 'Newcomer' if t.id == member_tier.id else t.name
            post_data[f'operator_{t.id}'] = t.operator
            post_data[f'min_percent_{t.id}'] = '5' if t.id == member_tier.id else str(t.min_percent)
            post_data[f'color_{t.id}'] = '#123456' if t.id == member_tier.id else t.color_hex
        r_post = ca.post(reverse('core:admin_rank_settings'), post_data, follow=True)
        self.assertEqual(r_post.status_code, 200)
        member_tier.refresh_from_db()
        self.assertEqual(member_tier.name, 'Newcomer')
        self.assertEqual(member_tier.min_percent, 5.0)
        self.assertEqual(member_tier.color_hex, '#123456')
        self.assertTrue(bool(member_tier.custom_icon))

        # คืนค่าระดับเริ่มต้น 7 ระดับ
        r_reset = ca.post(reverse('core:admin_rank_settings'), {'action': 'reset_defaults'}, follow=True)
        self.assertEqual(r_reset.status_code, 200)
        member_tier.refresh_from_db()
        self.assertEqual(member_tier.name, 'Member')
        self.assertEqual(member_tier.min_percent, 0.0)
        self.assertFalse(bool(member_tier.custom_icon))

    def test_student_period_trophy_cards_anonymous_ranked_tabs_and_persistent_prefs(self):
        """ถ้วย 2 ช่วงขนาดใหญ่ + เกณฑ์ 7 ระดับบนสุด + สถิติ 2 Tab เรียงตามคะแนนไม่ระบุชื่อเพื่อน + จดจำการใช้งานข้ามการ Login"""
        teacher = User.objects.filter(role=User.ROLE_TEACHER).first()
        r01_students = list(
            User.objects.filter(role=User.ROLE_STUDENT, room_code='01').order_by('class_number', 'student_id')[:3]
        )
        self.assertEqual(len(r01_students), 3)
        st_low, st_me, st_high = r01_students
        st_other_r02 = User.objects.filter(role=User.ROLE_STUDENT, room_code='02').first()

        ScoreLog.objects.filter(student__in=[st_low, st_me, st_high]).delete()
        ScorePeriod.objects.all().delete()
        p1 = ScorePeriod.objects.create(name='ช่วง 1', order_no=1, max_score=50.0, score_calc_mode=ScorePeriod.CALC_DIRECT)
        p2 = ScorePeriod.objects.create(name='ช่วง 2', order_no=2, max_score=50.0, score_calc_mode=ScorePeriod.CALC_DIRECT)

        # ช่วง 1: st_high(48.0) > st_me(30.0) > st_low(12.0)
        ScoreLog.objects.create(student=st_high, score_period=p1, points=48.0, reason='p1 high', source_module='bonus', awarded_by=teacher)
        ScoreLog.objects.create(student=st_me, score_period=p1, points=30.0, reason='p1 me', source_module='bonus', awarded_by=teacher)
        ScoreLog.objects.create(student=st_low, score_period=p1, points=12.0, reason='p1 low', source_module='bonus', awarded_by=teacher)

        # ช่วง 2: st_low(44.0) > st_me(22.0) > st_high(8.0)
        ScoreLog.objects.create(student=st_low, score_period=p2, points=44.0, reason='p2 low', source_module='bonus', awarded_by=teacher)
        ScoreLog.objects.create(student=st_me, score_period=p2, points=22.0, reason='p2 me', source_module='bonus', awarded_by=teacher)
        ScoreLog.objects.create(student=st_high, score_period=p2, points=8.0, reason='p2 high', source_module='bonus', awarded_by=teacher)
        for st in (st_low, st_me, st_high):
            st.recalculate_total_score()

        cs = Client()
        cs.force_login(st_me)

        # 1. หน้า /student/scores/ -> เกณฑ์ 7 ระดับอยู่บนสุด (58px), การ์ดถ้วย 2 ช่วง (84px), 2 ถ้วยแถบข้าง (36px), สถิติ 2 Tab ไม่เปิดเผยชื่อเพื่อน
        for url in (
            reverse('core:student_scores'),
            reverse('core:student_scores') + '?room=02',
        ):
            r_sc = cs.get(url)
            self.assertEqual(r_sc.status_code, 200)
            h_sc = r_sc.content.decode('utf-8')
            idx_legend = h_sc.find('เกณฑ์ระดับถ้วยรางวัลทั้ง 7 ระดับ')
            idx_p1_card = h_sc.find('ระดับถ้วยรางวัลประจำช่วงคะแนน')
            self.assertGreater(idx_legend, 0)
            self.assertLess(idx_legend, idx_p1_card)
            self.assertIn('calc(0.76rem + 2px)', h_sc)
            nav_end = h_sc.find('</nav>')
            self.assertGreater(nav_end, 0)
            self.assertNotIn('/static/ranks/trophy_', h_sc[:nav_end])
            self.assertIn('width:58px;height:58px', h_sc)
            self.assertIn('width:84px;height:84px', h_sc)
            self.assertIn('width:20px;height:20px', h_sc)
            self.assertNotIn('<select name="room"', h_sc)
            self.assertNotIn(st_high.get_full_name(), h_sc)
            self.assertNotIn(st_low.get_full_name(), h_sc)
            if st_other_r02:
                self.assertNotIn(st_other_r02.get_full_name(), h_sc)

            # ตรวจการเรียงคะแนนแต่ละ Tab (ช่วง 1: 48.0 -> 30.0 -> 12.0, ช่วง 2: 44.0 -> 22.0 -> 8.0)
            idx_t1 = h_sc.find(f'id="scoresTabPane{p1.id}"')
            idx_t2 = h_sc.find(f'id="scoresTabPane{p2.id}"')
            self.assertGreater(idx_t1, 0)
            self.assertGreater(idx_t2, idx_t1)
            pane1_html = h_sc[idx_t1:idx_t2]
            pane2_html = h_sc[idx_t2:]
            self.assertIn(st_me.get_full_name(), pane1_html)
            self.assertLess(pane1_html.find('48.0 คะแนน'), pane1_html.find('30.0 คะแนน'))
            self.assertLess(pane1_html.find('30.0 คะแนน'), pane1_html.find('12.0 คะแนน'))
            self.assertIn(st_me.get_full_name(), pane2_html)
            self.assertLess(pane2_html.find('44.0 คะแนน'), pane2_html.find('22.0 คะแนน'))
            self.assertLess(pane2_html.find('22.0 คะแนน'), pane2_html.find('8.0 คะแนน'))

        # 2. หน้า /student/dashboard/ -> การ์ดถ้วย 2 ช่วง (72px) + สถิติ 2 Tab ไม่แสดงชื่อเพื่อน
        r_dash = cs.get(reverse('core:student_dashboard'))
        self.assertEqual(r_dash.status_code, 200)
        h_dash = r_dash.content.decode('utf-8')
        self.assertIn('width:72px;height:72px', h_dash)
        self.assertNotIn(st_high.get_full_name(), h_dash)
        self.assertNotIn(st_low.get_full_name(), h_dash)
        self.assertIn(f'id="dashTabPane{p1.id}"', h_dash)
        self.assertIn(f'id="dashTabPane{p2.id}"', h_dash)

        # 3. จดจำการใช้งานข้ามการ Logout -> Login ใหม่ (period tabs, lesson, sorting, sidebar open state)
        lesson1 = LessonContent.objects.create(unit_number=81, title='บทเรียนทดสอบจำ 1', content_html='เนื้อหา 1', is_published=True)
        lesson2 = LessonContent.objects.create(unit_number=82, title='บทเรียนทดสอบจำ 2', content_html='เนื้อหา 2', is_published=True)
        sort1 = SortingActivity.objects.create(title='เรียงลำดับทดสอบ 1', mode='bubble_asc', is_active=True, created_by=teacher)
        sort2 = SortingActivity.objects.create(title='เรียงลำดับทดสอบ 2', mode='bubble_asc', is_active=True, created_by=teacher)
        SortingScore.objects.create(
            activity=sort2, student=st_high, session_no=1, play_round_no=1,
            score=88.88, cumulative_score=88.88, time_used=5.0, status='completed',
        )
        SortingScore.objects.create(
            activity=sort2, student=st_me, session_no=1, play_round_no=1,
            score=33.33, cumulative_score=33.33, time_used=6.0, status='completed',
        )

        # บันทึก preferences via API & GET params
        r_pref = cs.post(reverse('core:api_student_ui_pref'), data=json.dumps({
            'scores_period_id': p2.id,
            'dashboard_period_id': p2.id,
            'lessons_lesson_id': lesson2.id,
            'sorting_activity_id': sort2.id,
            'sidebar_nav_id': 'studentGamesNav',
            'sidebar_is_open': True,
        }), content_type='application/json')
        self.assertEqual(r_pref.status_code, 200)
        self.assertTrue(r_pref.json()['ok'])

        # ออกจากระบบและ Login ใหม่ด้วย Client ใหม่ทั้งหมด
        cs.logout()
        cs2 = Client()
        cs2.force_login(st_me)

        h_sc2 = cs2.get(reverse('core:student_scores')).content.decode('utf-8')
        self.assertIn(f'tab-pane fade show active"\n         id="scoresTabPane{p2.id}"', h_sc2)

        h_dash2 = cs2.get(reverse('core:student_dashboard')).content.decode('utf-8')
        self.assertIn(f'tab-pane fade show active"\n         id="dashTabPane{p2.id}"', h_dash2)
        self.assertIn('class="collapse show" id="studentGamesNav"', h_dash2)

        h_less2 = cs2.get(reverse('core:student_lessons')).content.decode('utf-8')
        less_content = h_less2[h_less2.find('<div class="content-area">'):]
        self.assertIn(f'<h5 class="fw-bold mb-0">{lesson2.title}</h5>', less_content)
        self.assertNotIn(f'<h5 class="fw-bold mb-0">{lesson1.title}</h5>', less_content)

        h_sort2 = cs2.get(reverse('core:student_sorting')).content.decode('utf-8')
        self.assertIn('เรียงลำดับทดสอบ 2', h_sort2)
        self.assertIn('33.33', h_sort2)
        self.assertNotIn('88.88', h_sort2)
        self.assertNotIn(st_high.get_full_name(), h_sort2)

    def test_activity_other_file_upload_and_gdrive_verification_approval_gate(self):
        """กิจกรรมอัปโหลดไฟล์อื่นๆ + เก็บใน Google Drive Folder ต้องผ่านการตรวจสอบจากระบบก่อนอนุมัติใช้งาน"""
        from unittest.mock import patch

        teacher = User.objects.filter(role=User.ROLE_TEACHER).first()
        st = User.objects.get(student_id='99999')
        ct = Client()
        ct.force_login(teacher)
        cs = Client()
        cs.force_login(st)

        # 1. Google Drive Folder เข้าถึงไม่ได้ / ติดหน้า Login -> ต้องไม่อนุมัติให้ใช้งาน
        bad_url = 'https://drive.google.com/drive/folders/1AbCdEfGhIjKlMnOpQrStUvWx'
        with patch('core.services.verify_gdrive_folder_access', return_value={
            'ok': False,
            'folder_id': '1AbCdEfGhIjKlMnOpQrStUvWx',
            'folder_url': bad_url,
            'folder_name': '',
            'mode': 'shared_folder',
            'message': 'โฟลเดอร์นี้จำกัดสิทธิ์และบังคับเข้าสู่ระบบ',
        }):
            r_bad_api = ct.post(reverse('core:api_activity_verify_gdrive'), {'gdrive_folder_url': bad_url}).json()
            self.assertFalse(r_bad_api['ok'])

        with patch('core.views.verify_gdrive_folder_access', return_value={
            'ok': False,
            'folder_id': '1AbCdEfGhIjKlMnOpQrStUvWx',
            'folder_url': bad_url,
            'folder_name': '',
            'mode': 'shared_folder',
            'message': 'โฟลเดอร์นี้จำกัดสิทธิ์และบังคับเข้าสู่ระบบ',
        }):
            r_create_fail = ct.post(reverse('core:teacher_activity_create'), {
                'title': 'ใบงานส่งไฟล์ Python',
                'activity_type': LearningActivity.TYPE_OTHER_FILE,
                'academic_year': '2569',
                'allowed_file_extensions': '.py,.pdf',
                'storage_destination': LearningActivity.STORAGE_GDRIVE,
                'gdrive_folder_url': bad_url,
                'max_score': '5',
                'is_active': '1',
                'target_rooms_present': '1',
                'target_all_rooms': '1',
                'ans_form_present': '1',
                'tiers_form_present': '1',
            }, follow=True)
            self.assertEqual(r_create_fail.status_code, 200)
            act = LearningActivity.objects.get(title='ใบงานส่งไฟล์ Python')
            self.assertFalse(act.gdrive_verified)
            self.assertEqual(act.storage_destination, LearningActivity.STORAGE_LOCAL)

        # 2. Google Drive Folder ตรวจสอบผ่านจริง -> อนุมัติให้ใช้งานได้
        class FakeHttpResp:
            status = 200
            def __init__(self, final_url, body_bytes):
                self._url = final_url
                self._body = body_bytes
            def geturl(self):
                return self._url
            def read(self):
                return self._body
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False

        good_html = b'<html><head><title>CS Works 2569 - Google Drive</title></head><body>Folder OK</body></html>'
        with patch('core.services.urllib.request.urlopen', return_value=FakeHttpResp(bad_url, good_html)):
            r_ok_api = ct.post(reverse('core:api_activity_verify_gdrive'), {'gdrive_folder_url': bad_url}).json()
            self.assertTrue(r_ok_api['ok'])
            self.assertEqual(r_ok_api['folder_name'], 'CS Works 2569')

            r_edit_ok = ct.post(reverse('core:teacher_activity_edit', args=[act.id]), {
                'title': 'ใบงานส่งไฟล์ Python',
                'activity_type': LearningActivity.TYPE_OTHER_FILE,
                'academic_year': '2569',
                'allowed_file_extensions': '.py,.pdf',
                'storage_destination': LearningActivity.STORAGE_GDRIVE,
                'gdrive_folder_url': bad_url,
                'max_score': '5',
                'is_active': '1',
                'target_rooms_present': '1',
                'target_all_rooms': '1',
                'ans_form_present': '1',
                'tiers_form_present': '1',
            }, follow=True)
            self.assertEqual(r_edit_ok.status_code, 200)
            act.refresh_from_db()
            self.assertTrue(act.gdrive_verified)
            self.assertEqual(act.storage_destination, LearningActivity.STORAGE_GDRIVE)
            self.assertEqual(act.gdrive_folder_id, '1AbCdEfGhIjKlMnOpQrStUvWx')

        # 3. นักเรียนอัปโหลดไฟล์ต้องห้าม (.exe) -> ปฏิเสธ, อัปโหลดไฟล์ .py -> สำเร็จและแสดงดาวน์โหลด + Google Drive
        bad_file = SimpleUploadedFile('malware.exe', b'MZ', content_type='application/octet-stream')
        r_bad_ext = cs.post(reverse('core:student_activities'), {
            'action': 'submit_work', 'activity_id': act.id, 'work_title': 'ลองส่งผิดสกุล', 'work_file': bad_file,
        }, follow=True)
        self.assertIn('ประเภทไฟล์ไม่ถูกต้อง', r_bad_ext.content.decode('utf-8'))
        self.assertFalse(ActivitySubmission.objects.filter(activity=act, student=st).exists())

        py_file = SimpleUploadedFile('homework.py', b'print("Hello DEBSIRIN")\n', content_type='text/x-python')
        r_ok_sub = cs.post(reverse('core:student_activities'), {
            'action': 'submit_work', 'activity_id': act.id, 'work_title': 'โค้ด Python', 'work_file': py_file,
        }, follow=True)
        self.assertEqual(r_ok_sub.status_code, 200)
        sub = ActivitySubmission.objects.get(activity=act, student=st)
        self.assertEqual(sub.work_file_name, 'homework.py')
        self.assertGreater(sub.work_file_size, 0)
        self.assertIn('1AbCdEfGhIjKlMnOpQrStUvWx', sub.gdrive_file_url)
        self.assertFalse(sub.is_image_file)

        h_st = cs.get(reverse('core:student_activities') + f'?activity_id={act.id}').content.decode('utf-8')
        self.assertIn('homework.py', h_st)
        self.assertIn('เก็บใน Google Drive', h_st)
        self.assertIn('Google Drive', h_st)
        self.assertNotIn('homework.py" class="rounded', h_st)

        h_sub = ct.get(reverse('core:teacher_submissions') + f'?activity_id={act.id}').content.decode('utf-8')
        self.assertIn('homework.py', h_sub)
        self.assertIn('Drive', h_sub)

        from .services import delete_activity_files_for_year
        delete_activity_files_for_year(file_target=f'sub:{sub.id}')

    def test_academic_year_settings_and_admin_data_files_password_protected_delete(self):
        """ตั้งค่าปีการศึกษา + เมนูไฟล์ข้อมูล แยกเก็บทั้งปี + ลบไฟล์/ลบทั้งปีได้เมื่อยืนยันด้วยรหัสผ่าน Admin ล่าสุด + ลบโฟลเดอร์อ้างอิงแล้ว"""
        from .services import delete_activity_files_for_year

        self.assertFalse((Path(settings.BASE_DIR) / 'อ้างอิง').exists())

        admin = User.objects.get(username='admin')
        st = User.objects.get(student_id='99999')
        room01 = Classroom.objects.get(code='01')
        ca = Client()
        ca.force_login(admin)

        # เมนูตั้งค่าระบบต้องมี "ไฟล์ข้อมูล" และไม่อนุญาตให้เปลี่ยนเป็นปีที่ยังไม่ได้กดสร้างใน oauth_settings
        r_menu = ca.get(reverse('core:admin_data_files'))
        self.assertEqual(r_menu.status_code, 200)
        h_menu = r_menu.content.decode('utf-8')
        self.assertIn('ไฟล์ข้อมูล', h_menu)
        self.assertIn(reverse('core:admin_data_files'), h_menu)
        self.assertIn('รหัสผ่าน Admin ล่าสุด', h_menu)

        r_uncreated = ca.post(reverse('core:admin_oauth_settings'), {
            'action': 'save_all',
            'allowed_oauth_domain': 'debsirin.ac.th',
            'ai_provider': 'gemini',
            'current_academic_year': '2570',
        }, follow=True)
        self.assertEqual(SystemSetting.get().current_academic_year, '2569')
        self.assertIn('ขึ้นปีการศึกษาใหม่', r_uncreated.content.decode('utf-8'))

        # สร้างข้อมูลปีการศึกษา 2568 (ทดสอบตอนสรุปล็อกแล้วด้วย) และ 2569 เพื่อทดสอบแยกปี
        p_2568 = ScorePeriod.objects.create(name='เทอมปี 2568', academic_year='2568', order_no=50, max_score=20, is_finalized=False)
        p_2569 = ScorePeriod.objects.create(name='เทอมปี 2569', academic_year='2569', order_no=51, max_score=20, is_finalized=False)
        act_68 = LearningActivity.objects.create(
            title='ใบงานปี 2568', academic_year='2568', score_period=p_2568, max_score=5.0, created_by=admin,
            worksheet_pdf=SimpleUploadedFile('ws68.pdf', b'%PDF-1.4\n%68\n', content_type='application/pdf'),
        )
        act_69 = LearningActivity.objects.create(
            title='ใบงานปี 2569', academic_year='2569', score_period=p_2569, max_score=5.0, created_by=admin,
            worksheet_pdf=SimpleUploadedFile('ws69.pdf', b'%PDF-1.4\n%69\n', content_type='application/pdf'),
        )
        sub_68 = ActivitySubmission.objects.create(
            activity=act_68, student=st, academic_year='2568', work_title='งานปี 68',
            work_file=SimpleUploadedFile('sub68.txt', b'work68', content_type='text/plain'),
            work_file_name='sub68.txt', work_file_size=6,
        )
        sub_69 = ActivitySubmission.objects.create(
            activity=act_69, student=st, academic_year='2569', work_title='งานปี 69',
            work_file=SimpleUploadedFile('sub69.txt', b'work69', content_type='text/plain'),
            work_file_name='sub69.txt', work_file_size=6,
        )
        ScoreLog.objects.create(student=st, score_period=p_2568, academic_year='2568', points=5.0, reason='คะแนนปี 68', source_module='activity', awarded_by=admin)
        p_2568.is_finalized = True
        p_2568.save(update_fields=['is_finalized'])
        ScoreLog.objects.create(student=st, score_period=p_2569, academic_year='2569', points=4.0, reason='คะแนนปี 69', source_module='activity', awarded_by=admin)
        AttendanceSession.objects.create(classroom=room01, title='เช็คชื่อปี 68', academic_year='2568', check_in_code='680001', created_by=admin)
        SortingActivity.objects.create(title='Sorting 68', academic_year='2568', created_by=admin)
        BingoRoom.objects.create(title='Bingo 68', academic_year='2568', created_by=admin)
        LottoSession.objects.create(title='Lotto 68', academic_year='2568', created_by=admin)

        # เปลี่ยนรหัสผ่าน Admin เป็นรหัสล่าสุดใหม่
        admin.set_password('NewLatestPass#2569!')
        admin.save()
        ca.force_login(admin)

        # 1. ใส่รหัสผ่านเก่า/ผิด -> ต้องถูกปฏิเสธ ข้อมูลและไฟล์ปี 2568 ยังอยู่ครบ
        r_wrong = ca.post(reverse('core:admin_data_files'), {
            'action': 'delete_year_files',
            'target_year': '2568',
            'admin_password': 'wrong_or_old_password',
        }, follow=True)
        self.assertIn('รหัสผ่าน Admin ไม่ถูกต้อง', r_wrong.content.decode('utf-8'))
        sub_68.refresh_from_db()
        self.assertTrue(bool(sub_68.work_file))

        # 2. ลบไฟล์เฉพาะปี 2568 ด้วยรหัสผ่านล่าสุด -> ไฟล์ปี 2568 หาย แต่ไฟล์ปี 2569 ยังอยู่
        ca.post(reverse('core:admin_data_files'), {
            'action': 'delete_year_files',
            'target_year': '2568',
            'admin_password': 'NewLatestPass#2569!',
        }, follow=True)
        sub_68.refresh_from_db()
        act_68.refresh_from_db()
        sub_69.refresh_from_db()
        act_69.refresh_from_db()
        self.assertFalse(bool(sub_68.work_file))
        self.assertFalse(bool(act_68.worksheet_pdf))
        self.assertTrue(bool(sub_69.work_file))
        self.assertTrue(bool(act_69.worksheet_pdf))

        # 3. ลบข้อมูลทั้งปีการศึกษา 2568 ด้วยรหัสผ่านล่าสุด -> ลบครบทุกโมดูลของปี 2568 โดยคงปี 2569 และนักเรียนไว้
        ca.post(reverse('core:admin_data_files'), {
            'action': 'delete_year_data',
            'target_year': '2568',
            'confirm_delete_year': '1',
            'admin_password': 'NewLatestPass#2569!',
        }, follow=True)
        self.assertFalse(LearningActivity.objects.filter(academic_year='2568').exists())
        self.assertFalse(ScorePeriod.objects.filter(academic_year='2568').exists())
        self.assertFalse(ScoreLog.objects.filter(academic_year='2568').exists())
        self.assertFalse(AttendanceSession.objects.filter(academic_year='2568').exists())
        self.assertFalse(SortingActivity.objects.filter(academic_year='2568').exists())
        self.assertFalse(BingoRoom.objects.filter(academic_year='2568').exists())
        self.assertFalse(LottoSession.objects.filter(academic_year='2568').exists())

        self.assertTrue(LearningActivity.objects.filter(pk=act_69.id).exists())
        self.assertTrue(ScorePeriod.objects.filter(pk=p_2569.id).exists())
        self.assertTrue(User.objects.filter(pk=st.id).exists())

        # ทำความสะอาดไฟล์ทดสอบปี 2569
        delete_activity_files_for_year('2569')

    def test_expanded_system_settings_theme_colors_and_general_options(self):
        """ตั้งค่าระบบ: ปรับแต่งข้อมูลทั่วไป ขนาดหัวข้อเมนูข้าง เมนูเกมหลัก และสีธีมทุกส่วน (ผู้ดูแล/นักเรียน/ผังที่นั่ง/กลุ่ม/Bingo) พร้อมรีเซ็ตมาตรฐาน"""
        admin = User.objects.get(username='admin')
        st99 = User.objects.get(student_id='99999', academic_year='2569')
        ca = Client()
        ca.force_login(admin)

        r_page = ca.get(reverse('core:admin_oauth_settings'))
        self.assertEqual(r_page.status_code, 200)
        page_html = r_page.content.decode('utf-8')
        self.assertIn('theme_seat_online_bg_1', page_html)
        self.assertIn('theme_group_activity_bg', page_html)
        self.assertIn('theme_bingo_all_color', page_html)
        self.assertIn('sidebar_heading_size_px', page_html)

        resp = ca.post(reverse('core:admin_oauth_settings'), {
            'action': 'save_all',
            'site_title': 'COMSC4 PRO',
            'site_subtitle': 'วิทยาการคำนวณ ม.4 เทพศิรินทร์',
            'sidebar_heading_size_px': '16',
            'last_activity_max_score': '10',
            'game_toggles_present': '1',
            'sorting_menu_open': '1',
            'bingo_menu_open': '0',
            'lotto_menu_open': '1',
            'allowed_oauth_domain': 'debsirin.ac.th',
            'ai_provider': 'gemini',
            'theme_teacher_card_bg': '#f8fafc',
            'theme_teacher_topbar_text': '#111827',
            'theme_seat_default_bg': '#f3f4f6',
            'theme_seat_online_bg_1': '#86efac',
            'theme_seat_online_bg_2': '#22c55e',
            'theme_seat_online_border': '#14532d',
            'theme_group_activity_bg': '#fef3c7',
            'theme_group_activity_border': '#f59e0b',
            'theme_bingo_all_color': '#059669',
            'theme_bingo_room_color': '#d97706',
        }, follow=True)
        self.assertEqual(resp.status_code, 200)

        setting = SystemSetting.get()
        self.assertEqual(setting.site_title, 'COMSC4 PRO')
        self.assertEqual(setting.sidebar_heading_size_px, 16)
        self.assertEqual(setting.last_activity_max_score, 10.0)
        self.assertTrue(setting.sorting_menu_open)
        self.assertFalse(setting.bingo_menu_open)
        self.assertTrue(setting.lotto_menu_open)

        dash_html = ca.get(reverse('core:teacher_dashboard')).content.decode('utf-8')
        self.assertIn('COMSC4 PRO', dash_html)
        self.assertIn('font-size: 16px;', dash_html)
        self.assertIn('--seat-online-bg-1: #86efac', dash_html)
        self.assertIn('--group-activity-bg: #fef3c7', dash_html)
        self.assertIn('--bingo-all-color: #059669', dash_html)
        self.assertIn('--card-bg: #f8fafc', dash_html)

        att_html = ca.get(reverse('core:teacher_attendance')).content.decode('utf-8')
        self.assertIn('var(--seat-online-bg-1', att_html)
        ed_html = ca.get(reverse('core:teacher_activity_create')).content.decode('utf-8')
        self.assertIn('var(--group-activity-bg', ed_html)

        # เมนู Bingo ถูกปิดไว้ -> นักเรียนเข้าหน้า Bingo จะถูกพากลับ dashboard พร้อมเตือน
        cs = Client()
        cs.force_login(st99)
        r_bingo = cs.get(reverse('core:student_bingo_list'))
        self.assertEqual(r_bingo.status_code, 302)

        # รีเซ็ตสีกลับเป็นมาตรฐาน
        ca.post(reverse('core:admin_oauth_settings'), {'action': 'reset_theme_colors'})
        self.assertEqual(SystemSetting.get().theme_colors_json, '{}')

    def test_new_academic_year_create_copy_lessons_activities_duplicate_student_id_and_reset_games(self):
        """ขึ้นปีการศึกษาใหม่: ต้องกดสร้าง, รีเซ็ตเกมทั้งหมด, เลือกคัดลอกบทเรียน/กิจกรรมจากปีเก่า (ค่าเริ่มต้น=ทั้งหมด), และอัปโหลดนักเรียนรหัสซ้ำกับปีเก่าได้"""
        from .services import delete_activity_files_for_year

        admin = User.objects.get(username='admin')
        room01 = Classroom.objects.get(code='01')
        period_69 = ScorePeriod.objects.filter(academic_year='2569').first()
        st99_old = User.objects.get(role=User.ROLE_STUDENT, academic_year='2569', student_id='99999')
        st_51443_old = User.objects.filter(role=User.ROLE_STUDENT, academic_year='2569', student_id='51443').first()
        if not st_51443_old:
            st_51443_old = User.objects.create_user(
                username='s51443', student_id='51443', academic_year='2569',
                first_name='สรวิชญ์', last_name='เก่า', classroom=room01, room_code='01',
                class_number=1, role=User.ROLE_STUDENT, password='51443',
            )

        # สร้างบทเรียน กิจกรรม ผลงาน และข้อมูลเกมทั้ง 3 เกมในปึ 2569
        lesson_69 = LessonContent.objects.create(
            academic_year='2569', unit_number=9, title='บทเรียนปี 2569 สำหรับคัดลอก',
            content_html='<p>เนื้อหาปี 2569</p>', created_by=admin,
            attachment=SimpleUploadedFile('les69.txt', b'lesson-2569-data', content_type='text/plain'),
        )
        act_69 = LearningActivity.objects.create(
            academic_year='2569', title='ใบงานคัดลอกปี 2569', description='รายละเอียด',
            score_period=period_69, max_score=10.0, created_by=admin,
            worksheet_pdf=SimpleUploadedFile('ws69_copy.pdf', b'%PDF-1.4\n%copy\n', content_type='application/pdf'),
        )
        ActivityAnswerKeyItem.objects.create(
            activity=act_69, order_no=1, title='เฉลยข้อ 1', content_html='<p>คำตอบ</p>', is_revealed=True,
        )
        ActivityGradingTier.objects.create(activity=act_69, round_no=1, score=10.0, label='รอบ 1')
        ActivitySubmission.objects.create(
            activity=act_69, student=st99_old, academic_year='2569', work_title='งานเก่าของ 99999',
        )
        ScoreLog.objects.create(
            student=st_51443_old, score_period=period_69, academic_year='2569',
            points=8.0, reason='คะแนนเก่าปี 69', source_module='manual', awarded_by=admin,
        )

        # สร้างข้อมูลเกมปี 2569
        sort_69 = SortingActivity.objects.create(title='Sort 2569', academic_year='2569', is_active=True, is_exam_mode=True, created_by=admin)
        SortingScore.objects.create(activity=sort_69, student=st99_old, status='completed', score=95.0, cumulative_score=95.0)
        SortingExamRecord.objects.create(activity=sort_69, title='สอบ 69', room_label='ทุกห้อง', participant_count=1)
        bingo_69 = BingoRoom.objects.create(title='Bingo 2569', academic_year='2569', status=BingoRoom.STATUS_PLAYING, created_by=admin)
        BingoWinner.objects.create(room=bingo_69, student=st99_old, room_code='01', win_pattern='แนวนอน')
        lotto_69 = LottoSession.objects.create(title='Lotto 2569', academic_year='2569', is_open=True, created_by=admin)
        LottoResult.objects.create(session=lotto_69, student=st99_old, order_index=1)

        ca = Client()
        ca.force_login(admin)

        # 1. กดสร้างปีการศึกษาใหม่ 2570
        r_create = ca.post(reverse('core:admin_data_files'), {
            'action': 'create_academic_year',
            'new_year': '2570',
            'source_year': '2569',
            'title': 'ปีการศึกษา 2570 ทดสอบ',
        }, follow=True)
        self.assertEqual(r_create.status_code, 200)
        self.assertEqual(SystemSetting.get().current_academic_year, '2570')
        self.assertTrue(AcademicYear.objects.filter(year='2570', is_current=True).exists())
        self.assertTrue(AcademicYear.objects.filter(year='2569', is_current=False).exists())

        # ตรวจการรีเซ็ตเกมทั้งหมดเมื่อเริ่มปีการศึกษาใหม่
        sort_69.refresh_from_db()
        bingo_69.refresh_from_db()
        lotto_69.refresh_from_db()
        self.assertFalse(sort_69.is_active)
        self.assertFalse(sort_69.is_exam_mode)
        self.assertEqual(bingo_69.status, BingoRoom.STATUS_CLOSED)
        self.assertFalse(lotto_69.is_open)
        self.assertEqual(SortingActivity.objects.filter(academic_year='2570').count(), 1)
        self.assertEqual(SortingScore.objects.filter(activity__academic_year='2570').count(), 0)
        self.assertEqual(SortingExamRecord.objects.filter(activity__academic_year='2570').count(), 0)
        self.assertEqual(BingoRoom.objects.filter(academic_year='2570').count(), 0)
        self.assertEqual(LottoSession.objects.filter(academic_year='2570').count(), 0)

        # ช่วงคะแนนใหม่ของปี 2570 ต้องถูกสร้างพร้อมใช้งาน (ยังไม่ถูกล็อก) และนักเรียนปีเก่าถูกพักสถานะ
        self.assertGreaterEqual(ScorePeriod.objects.filter(academic_year='2570', is_finalized=False).count(), 1)
        st99_old.refresh_from_db()
        self.assertFalse(st99_old.is_active)
        self.assertEqual(User.objects.filter(role=User.ROLE_STUDENT, academic_year='2570', is_active=True).count(), 0)

        # 2. หน้าคัดลอกบทเรียน/กิจกรรมต้องติ๊กเลือกทั้งหมดเป็นค่าเริ่มต้น
        copy_html = r_create.content.decode('utf-8')
        self.assertIn('id="chkAllLessons" checked', copy_html)
        self.assertIn('id="chkAllActivities" checked', copy_html)
        self.assertRegex(copy_html, rf'name="lesson_ids"\s+value="{lesson_69.id}"[^>]*checked')
        self.assertRegex(copy_html, rf'name="activity_ids"\s+value="{act_69.id}"[^>]*checked')

        # 3. ยืนยันคัดลอกบทเรียน & กิจกรรมที่เลือกเข้าสู่ปี 2570
        ca.post(reverse('core:admin_data_files'), {
            'action': 'copy_from_year',
            'source_year': '2569',
            'target_year': '2570',
            'lesson_ids': [str(lesson_69.id)],
            'activity_ids': [str(act_69.id)],
        }, follow=True)
        lesson_70 = LessonContent.objects.filter(academic_year='2570', copied_from=lesson_69).first()
        act_70 = LearningActivity.objects.filter(academic_year='2570', copied_from=act_69).first()
        self.assertIsNotNone(lesson_70)
        self.assertIsNotNone(act_70)
        self.assertEqual(act_70.score_period.academic_year, '2570')
        self.assertEqual(act_70.answer_key_items.count(), 1)
        self.assertFalse(act_70.answer_key_items.first().is_revealed)
        self.assertEqual(act_70.grading_tiers.count(), 1)
        self.assertEqual(ActivitySubmission.objects.filter(activity=act_70).count(), 0)
        self.assertNotEqual(lesson_70.attachment.name, lesson_69.attachment.name)
        self.assertNotEqual(act_70.worksheet_pdf.name, act_69.worksheet_pdf.name)

        # 4. อัปโหลดรายชื่อนักเรียนใหม่ในปี 2570 ที่มีเลขประจำตัวซ้ำกับปี 2569 (51443 และ 99999)
        csv_content = (
            'ชั้น,ห้อง,เลขที่,เลขประจำตัว,ชื่อ-นามสกุล\n'
            '4,1,1,51443,นายสรวิชญ์ ใหม่ปี70\n'
            '4,1,2,99999,นายสมชาย ปี70\n'
        ).encode('utf-8')
        up_csv = SimpleUploadedFile('students_2570.csv', csv_content, content_type='text/csv')
        prev = preview_students(up_csv, academic_year='2570')
        self.assertEqual(prev['valid_count'], 2)
        self.assertTrue(all(r['from_prev_year'] for r in prev['rows']))
        self.assertTrue(all(not r['is_update'] for r in prev['rows']))

        imp_res = import_students_from_preview(prev, academic_year='2570')
        self.assertEqual(imp_res['created'], 2)
        self.assertEqual(imp_res['errors'], [])

        st_51443_new = User.objects.get(role=User.ROLE_STUDENT, academic_year='2570', student_id='51443')
        st99_new = User.objects.get(role=User.ROLE_STUDENT, academic_year='2570', student_id='99999')
        self.assertNotEqual(st_51443_new.id, st_51443_old.id)
        self.assertEqual(st_51443_new.total_score, 0.0)
        st_51443_old.refresh_from_db()
        self.assertGreater(st_51443_old.total_score, 0.0)

        # นักเรียน 51443 ล็อกอินด้วย Google OAuth ในปี 2570 ต้องเข้าสู่บัญชีปี 2570
        cs_new = Client()
        r_oauth = _perform_mock_google_oauth(cs_new, 's51443@debsirin.ac.th', follow=True)
        self.assertEqual(r_oauth.status_code, 200)
        self.assertEqual(int(cs_new.session['_auth_user_id']), st_51443_new.id)

        # ทำความสะอาดไฟล์และสลับกลับปี 2569 ท้ายเทสต์
        delete_activity_files_for_year('2569')
        delete_activity_files_for_year('2570')

    def test_summarize_attendance_closes_and_clears_screen_and_history_reopen(self):
        """กดสรุปการเช็คชื่อ -> รีเซ็ตทั้งหมดเป็นเริ่มต้น, แท็บประวัติ [ลงทะเบียน][ขาด][ทั้งหมด] และกฎ 40 นาที"""
        admin = User.objects.filter(role=User.ROLE_ADMIN).first() or User.objects.filter(role=User.ROLE_TEACHER).first()
        room01 = Classroom.objects.get(code='01')
        st = User.objects.get(student_id='99999')
        total_room01 = User.objects.filter(role=User.ROLE_STUDENT, academic_year='2569', room_code='01', is_active=True).count()
        score_before = float(st.total_score or 0.0)

        ct = Client()
        ct.force_login(admin)

        # 1. เปิดรอบเช็คชื่อใหม่
        ct.post(reverse('core:teacher_attendance'), {
            'action': 'create_session',
            'classroom_id': room01.id,
            'title': 'คาบทดสอบสรุปเช็คชื่อ',
            'check_in_code': 'SUM001',
            'attendance_points': '1.0',
        })
        sess = AttendanceSession.objects.get(classroom=room01, check_in_code='SUM001')
        self.assertTrue(sess.is_open)

        # นักเรียนล็อกอิน + เช็คชื่อ + ครูเช็คหนังสือ/สมุด
        cs = Client()
        cs.post(reverse('core:login'), {'login_mode': 'staff', 'username': '99999', 'password': '1234'})
        cs.post(reverse('core:student_attendance'), {'seat_row': 1, 'seat_col': 1})
        self.assertEqual(AttendanceRecord.objects.filter(session=sess, student=st).count(), 1)

        ct.post(reverse('core:api_classroom_seat_check', args=[room01.id]), {
            'session_id': sess.id,
            'student_id': st.id,
            'seat_row': 1,
            'seat_col': 1,
            'check_type': 'toggle_both',
        })
        st.refresh_from_db()
        score_after_checks = float(st.total_score or 0.0)
        self.assertGreater(score_after_checks, score_before)

        r_open = ct.get(reverse('core:teacher_attendance') + f'?classroom_id={room01.id}')
        html_open = r_open.content.decode('utf-8')
        self.assertNotIn('โค้ด:', html_open)
        self.assertNotIn('50 นาที', html_open)
        self.assertNotIn('25 นาที', html_open)
        self.assertIn('id="btnSummarizeSession"', html_open)
        self.assertNotIn('กดการ์ด = ตรวจสอบทันที', html_open)
        self.assertNotIn('คะแนนที่บันทึกวันนี้', html_open)
        self.assertIn('id="sideTabBtnConsider"', html_open)
        self.assertIn('id="sideTabBtnStudents"', html_open)
        self.assertIn('id="sidePaneConsider"', html_open)
        self.assertIn('id="sidePaneStudents"', html_open)
        self.assertIn('สถานะนักเรียน', html_open)
        self.assertNotIn('คนสุดท้ายที่ลงทะเบียน (ล่าสุดอยู่บนสุด)', html_open)
        self.assertIn('id="sideTabBtnHistory"', html_open)
        self.assertIn('ประวัติการเช็คชื่อ', html_open)
        self.assertIn('id="topbarLabRoomSelect"', html_open)
        self.assertNotIn('เปิดรอบเช็คชื่อ (25 นาที', html_open)
        self.assertNotIn('เปิดเช็คชื่อ (25 นาที)', html_open)

        # 2. กดสรุปการเช็คชื่อ -> ต้องปิดรอบ บันทึกประวัติ และรีเซ็ตการเช็คทั้งหมดบนหน้าจอเป็นเริ่มต้น (คะแนนนักเรียนไม่หาย)
        r_sum = ct.post(reverse('core:teacher_attendance'), {
            'action': 'summarize_session',
            'classroom_id': room01.id,
            'session_id': sess.id,
        }, follow=False)
        self.assertEqual(r_sum.status_code, 302)
        self.assertNotIn('session_id=', r_sum['Location'])

        sess.refresh_from_db()
        self.assertFalse(sess.is_open)
        self.assertTrue(sess.is_summarized)
        self.assertEqual(sess.registered_count_snapshot, 1)
        self.assertEqual(sess.absent_count_snapshot, total_room01 - 1)
        self.assertEqual(sess.total_students_snapshot, total_room01)

        st.refresh_from_db()
        self.assertAlmostEqual(float(st.total_score or 0.0), score_after_checks, places=2)

        r_cleared = ct.get(reverse('core:teacher_attendance') + f'?classroom_id={room01.id}')
        snap_cleared = r_cleared.context['seating_snapshot']['summary']
        self.assertEqual(snap_cleared['checked_in_count'], 0)
        self.assertEqual(snap_cleared['online_count'], 0)
        self.assertEqual(snap_cleared['registered_count'], 0)
        self.assertEqual(snap_cleared['book_count'], 0)
        self.assertEqual(snap_cleared['notebook_count'], 0)

        html_cleared = r_cleared.content.decode('utf-8')
        self.assertIn('ยังไม่ได้เปิดรอบเช็คชื่อ', html_cleared)
        self.assertIn('id="btnSummarizeSession"', html_cleared)
        self.assertIn('[1]', html_cleared)
        self.assertIn(f'[{total_room01 - 1}]', html_cleared)
        self.assertIn(f'[{total_room01}]', html_cleared)
        local_sum_dt = timezone.localtime(sess.summarized_at)
        expected_be_date = f'{local_sum_dt.day:02d}/{local_sum_dt.month:02d}/{local_sum_dt.year + 543}'
        expected_hms_thai = f'{local_sum_dt.strftime("%H:%M:%S")}น. {room01.name}'
        self.assertIn(f'{expected_be_date} {expected_hms_thai}', html_cleared)

        # 3. เปิดเช็คชื่อซ้ำห้องเดียวกันในวันเดียวกันโดยเวลาห่างกันไม่ถึง 50 นาที (เช่น 45 นาที) -> ต้องนำ record เดิมมาใช้
        past_45m = timezone.now() - timedelta(minutes=45)
        AttendanceSession.objects.filter(pk=sess.pk).update(
            summarized_at=past_45m,
            opened_at=past_45m,
            created_at=past_45m,
        )
        count_before_reopen = AttendanceSession.objects.filter(classroom=room01).count()
        r_reopen_within_50 = ct.post(reverse('core:teacher_attendance'), {
            'action': 'create_session',
            'classroom_id': room01.id,
            'title': 'พยายามเปิดใหม่ใน 45 นาที',
            'check_in_code': 'DUP50M',
        }, follow=False)
        self.assertEqual(r_reopen_within_50.status_code, 302)
        self.assertIn(f'session_id={sess.id}', r_reopen_within_50['Location'])
        self.assertEqual(AttendanceSession.objects.filter(classroom=room01).count(), count_before_reopen)

        # ปิดสรุปอีกครั้งหลังแก้ไข
        ct.post(reverse('core:teacher_attendance'), {
            'action': 'summarize_session',
            'classroom_id': room01.id,
            'session_id': sess.id,
        })

        # 4. เมื่อเวลาห่างกันตั้งแต่ 50 นาทีขึ้นไป (เช่น 55 นาทีก่อนหน้า) -> จึงสร้างเป็นข้อมูลรอบใหม่ได้
        past_55m = timezone.now() - timedelta(minutes=55)
        AttendanceSession.objects.filter(pk=sess.pk).update(
            summarized_at=past_55m,
            opened_at=past_55m,
            created_at=past_55m,
        )
        r_new_after_50 = ct.post(reverse('core:teacher_attendance'), {
            'action': 'create_session',
            'classroom_id': room01.id,
            'title': 'คาบใหม่หลังเกิน 50 นาที',
            'check_in_code': 'NEW55M',
        }, follow=False)
        self.assertEqual(r_new_after_50.status_code, 302)
        sess2 = AttendanceSession.objects.filter(classroom=room01, check_in_code='NEW55M').first()
        self.assertIsNotNone(sess2)
        self.assertNotEqual(sess2.id, sess.id)
        self.assertEqual(AttendanceSession.objects.filter(classroom=room01).count(), count_before_reopen + 1)

    def test_delete_attendance_history_removes_all_related_scores_and_unsummarized_50min_reuse(self):
        """ลบประวัติการเช็คชื่อ -> คะแนนเช็คชื่อ หนังสือ/สมุด คะแนนลงทะเบียนช้า และกฎเพิ่มเติมหายไปทั้งหมด + เช็คกฎ 50 นาทีแม้ยังไม่กดสรุป"""
        admin = User.objects.filter(role=User.ROLE_ADMIN).first() or User.objects.filter(role=User.ROLE_TEACHER).first()
        room01 = Classroom.objects.get(code='01')
        st1 = User.objects.get(student_id='99999')
        st2 = User.objects.filter(role=User.ROLE_STUDENT, academic_year='2569', room_code='01', is_active=True).exclude(pk=st1.pk).first()
        extra_rule = ScoreRule.objects.filter(is_active=True, rule_type=ScoreRule.TYPE_PLUS).first()

        st1_before = float(st1.recalculate_total_score())
        st2_before = float(st2.recalculate_total_score())

        # ย้ายเวลา session เดิมของห้อง 01 (ถ้ามี) ออกไปเกิน 50 นาทีก่อนเริ่มทดสอบ
        old_dt = timezone.now() - timedelta(hours=2)
        AttendanceSession.objects.filter(classroom=room01).update(
            opened_at=old_dt, created_at=old_dt, summarized_at=old_dt, is_open=False
        )

        ct = Client()
        ct.force_login(admin)

        # 1. เปิดรอบเช็คชื่อใหม่ (ยังไม่กดสรุป) แล้วลองเปิดซ้ำทันที (< 50 นาที) -> ต้องได้รอบเดิม ไม่สร้างซ้ำ
        ct.post(reverse('core:teacher_attendance'), {
            'action': 'create_session',
            'classroom_id': room01.id,
            'title': 'คาบทดสอบลบประวัติและคะแนน',
            'check_in_code': 'DEL001',
            'attendance_points': '1.0',
        })
        sess = AttendanceSession.objects.get(classroom=room01, check_in_code='DEL001')
        cnt_after_first_open = AttendanceSession.objects.filter(classroom=room01).count()

        # แม้ปิดเช็คชื่อแล้วแต่ยังไม่สรุป หากเปิดใหม่ใน 30 นาที (< 50 นาที) ต้องนำ record เก่ามาเปิดใช้
        past_30m = timezone.now() - timedelta(minutes=30)
        AttendanceSession.objects.filter(pk=sess.pk).update(is_open=False, opened_at=past_30m, created_at=past_30m)
        r_reuse = ct.post(reverse('core:teacher_attendance'), {
            'action': 'create_session',
            'classroom_id': room01.id,
            'title': 'เปิดซ้ำใน 30 นาที',
            'check_in_code': 'DEL002',
        }, follow=False)
        self.assertEqual(AttendanceSession.objects.filter(classroom=room01).count(), cnt_after_first_open)
        self.assertIn(f'session_id={sess.id}', r_reuse['Location'])
        sess.refresh_from_db()
        self.assertTrue(sess.is_open)

        # 2. นักเรียน st1 เช็คชื่อ (+1) + ครูเช็คหนังสือ/สมุด (+2) + ให้คะแนนกฎเพิ่มเติมจากผังที่นั่ง + หักคะแนนลงทะเบียนช้า st2 (-1)
        cs = Client()
        cs.post(reverse('core:login'), {'login_mode': 'staff', 'username': '99999', 'password': '1234'})
        cs.post(reverse('core:student_attendance'), {'seat_row': 1, 'seat_col': 1})

        ct.post(reverse('core:api_classroom_seat_check', args=[room01.id]), {
            'session_id': sess.id,
            'student_id': st1.id,
            'seat_row': 1,
            'seat_col': 1,
            'check_type': 'toggle_both',
            'extra_rule_id': str(extra_rule.id) if extra_rule else '',
        })
        ct.post(reverse('core:api_classroom_attendance_batch_score', args=[room01.id]), {
            'action': 'award',
            'session_id': sess.id,
            'student_ids': [str(st2.id)],
            'points': '-1.5',
            'reason': 'มาสายทดสอบลบ',
            'apply_to_group': '0',
        })

        st1.refresh_from_db()
        st2.refresh_from_db()
        self.assertGreater(float(st1.total_score), st1_before)
        self.assertAlmostEqual(float(st2.total_score), st2_before - 1.5, places=2)

        # 3. ลบประวัติการเช็คชื่อรอบนี้ -> ประวัติหายไป และคะแนนทั้งหมดของ st1, st2 ต้องกลับเท่าเดิม
        r_del = ct.post(reverse('core:teacher_attendance'), {
            'action': 'delete_session',
            'session_id': sess.id,
            'classroom_id': room01.id,
            'side_tab': 'history',
        }, follow=True)
        self.assertEqual(r_del.status_code, 200)
        self.assertFalse(AttendanceSession.objects.filter(pk=sess.id).exists())
        self.assertEqual(StudentMaterialCheck.objects.filter(session_id=sess.id).count(), 0)
        self.assertEqual(ScoreLog.objects.filter(attendance_session_id=sess.id).count(), 0)

        st1.refresh_from_db()
        st2.refresh_from_db()
        self.assertAlmostEqual(float(st1.total_score), st1_before, places=2)
        self.assertAlmostEqual(float(st2.total_score), st2_before, places=2)


class SystemRefinementTests(TestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._test_media_dir = tempfile.mkdtemp(prefix='comsc4_test_media_')
        cls._media_override = override_settings(MEDIA_ROOT=cls._test_media_dir)
        cls._media_override.enable()

    @classmethod
    def tearDownClass(cls):
        if getattr(cls, '_media_override', None):
            cls._media_override.disable()
        if getattr(cls, '_test_media_dir', None):
            shutil.rmtree(cls._test_media_dir, ignore_errors=True)
        super().tearDownClass()

    def setUp(self):
        from django.core.cache import cache
        cache.clear()
        self.admin = User.objects.create_user(username='admin_ref', password='pw', role='admin')
        self.teacher = User.objects.create_user(username='teacher_ref', password='pw', role='teacher')
        self.room = Classroom.objects.create(code='M401', name='ม.4/1', grade_level=4)
        self.student = User.objects.create_user(
            username='51401',
            password='pw',
            role='student',
            student_id='51401',
            first_name='นักเรียน',
            last_name='ทดสอบ',
            classroom=self.room,
            room_code='M401',
        )

    def tearDown(self):
        from django.core.cache import cache
        cache.clear()
        super().tearDown()

    def test_clean_login_page_has_no_demo_credentials(self):
        resp = self.client.get(reverse('core:login'))
        self.assertEqual(resp.status_code, 200)
        html = resp.content.decode('utf-8')
        self.assertNotIn('admin / 1234', html)
        self.assertNotIn('teacher / 1234', html)
        self.assertNotIn('99999 / 1234', html)
        self.assertNotIn('s51443@', html)
        self.assertNotIn('sample_students', html)

    def test_student_attendance_ip_prefix_enforced_without_code_and_on_loopback(self):
        from core.models import AttendanceSession
        AttendanceSession.objects.create(
            classroom=self.room,
            title='คาบทดสอบ IP',
            is_open=True,
            opened_at=timezone.now(),
            allowed_ip_prefix='10.20.',
            check_in_code='SECRET',
            created_by=self.teacher,
        )
        cs = Client()
        cs.force_login(self.student)

        # GET page should not expose check-in code input or 25 นาที wording
        r_get = cs.get(reverse('core:student_attendance'))
        html_get = r_get.content.decode('utf-8')
        self.assertNotIn('โค้ดเช็คชื่อ', html_get)
        self.assertNotIn('รอบละ 25 นาที', html_get)

        # Loopback 127.0.0.1 must be blocked when allowed_ip_prefix is set to 10.20.
        r_blocked = cs.post(
            reverse('core:student_attendance'),
            {'seat_row': 1, 'seat_col': 1},
            REMOTE_ADDR='127.0.0.1',
            follow=True,
        )
        self.assertFalse(
            self.student.attendance_records.exists(),
            '127.0.0.1 should not bypass allowed_ip_prefix=10.20.',
        )
        self.assertIn('IP', r_blocked.content.decode('utf-8'))

        # Matching IP checks in without needing check_in_code
        r_ok = cs.post(
            reverse('core:student_attendance'),
            {'seat_row': 1, 'seat_col': 1},
            REMOTE_ADDR='10.20.30.40',
            follow=True,
        )
        self.assertEqual(r_ok.status_code, 200)
        self.assertEqual(self.student.attendance_records.count(), 1)

    def test_teacher_lessons_and_quizzes_crud(self):
        from core.models import LessonContent, AIQuiz
        ct = Client()
        ct.force_login(self.teacher)

        # Create lesson
        ct.post(reverse('core:teacher_lessons_quizzes'), {
            'action': 'create_lesson',
            'unit_number': '3',
            'title': 'บทเรียนทดสอบ CRUD',
            'summary': 'สรุปเริ่มต้น',
            'content_html': '<p>เนื้อหา</p>',
            'video_url': 'https://example.com/v',
            'is_published': '1',
        }, follow=True)
        lesson = LessonContent.objects.get(title='บทเรียนทดสอบ CRUD')
        self.assertTrue(lesson.is_published)

        # Update lesson
        ct.post(reverse('core:teacher_lessons_quizzes'), {
            'action': 'update_lesson',
            'lesson_id': lesson.id,
            'unit_number': '4',
            'title': 'บทเรียนแก้ไขแล้ว',
            'summary': 'สรุปใหม่',
            'content_html': '<p>เนื้อหาใหม่</p>',
            'video_url': 'https://example.com/v2',
            'is_published': '1',
        }, follow=True)
        lesson.refresh_from_db()
        self.assertEqual(lesson.title, 'บทเรียนแก้ไขแล้ว')
        self.assertEqual(lesson.unit_number, 4)

        # Toggle publish
        ct.post(reverse('core:teacher_lessons_quizzes'), {
            'action': 'toggle_lesson_publish',
            'lesson_id': lesson.id,
        }, follow=True)
        lesson.refresh_from_db()
        self.assertFalse(lesson.is_published)

        # Quiz edit, toggle active, delete
        quiz = AIQuiz.objects.create(
            lesson=lesson,
            title='Quiz เดิม',
            topic_prompt='Sorting',
            points_per_question=1.0,
            is_active=True,
            created_by=self.teacher,
        )
        ct.post(reverse('core:teacher_lessons_quizzes'), {
            'action': 'update_quiz',
            'quiz_id': quiz.id,
            'title': 'Quiz ใหม่',
            'lesson_id': lesson.id,
            'points_per_question': '2.5',
        }, follow=True)
        quiz.refresh_from_db()
        self.assertEqual(quiz.title, 'Quiz ใหม่')
        self.assertAlmostEqual(float(quiz.points_per_question), 2.5)
        self.assertFalse(quiz.is_active)

        ct.post(reverse('core:teacher_lessons_quizzes'), {
            'action': 'toggle_quiz_active',
            'quiz_id': quiz.id,
        }, follow=True)
        quiz.refresh_from_db()
        self.assertTrue(quiz.is_active)

        ct.post(reverse('core:teacher_lessons_quizzes'), {
            'action': 'delete_quiz',
            'quiz_id': quiz.id,
        }, follow=True)
        self.assertFalse(AIQuiz.objects.filter(pk=quiz.id).exists())

        ct.post(reverse('core:teacher_lessons_quizzes'), {
            'action': 'delete_lesson',
            'lesson_id': lesson.id,
        }, follow=True)
        self.assertFalse(LessonContent.objects.filter(pk=lesson.id).exists())

    def test_bingo_stats_redirect_and_sorting_sidebar_relocation(self):
        ct = Client()
        ct.force_login(self.teacher)

        r_stats = ct.get(reverse('core:teacher_bingo_stats'), follow=False)
        self.assertEqual(r_stats.status_code, 302)
        self.assertEqual(r_stats['Location'], '/teacher/bingo/?tab=stats')

        r_sort = ct.get(reverse('core:teacher_sorting_manage'))
        self.assertEqual(r_sort.status_code, 200)
        html_sort = r_sort.content.decode('utf-8')
        self.assertIn('ทดลองเล่นมุมมองนักเรียน', html_sort)

        # Sidebar on teacher dashboard must not show student sorting test link
        r_dash = ct.get(reverse('core:teacher_dashboard'))
        html_dash = r_dash.content.decode('utf-8')
        self.assertNotIn('ทดลองเล่นมุมมองนักเรียน', html_dash)
        self.assertNotIn('(ม.4/1 – ม.4/14)', html_dash)

    def test_bingo_room_delete_from_manage_and_control_with_score_recalc_and_finalized_guard(self):
        from core.models import BingoRoom, BingoCard, BingoDrawnNumber, BingoWinner, ScoreLog, ScorePeriod, SystemSetting
        from core.services import draw_next_bingo_number, get_current_academic_year

        setting = SystemSetting.get()
        setting.current_semester = '2'
        setting.save(update_fields=['current_semester'])
        cur_yr = get_current_academic_year()

        # Verify manage page renders cleanly with 0 rooms
        ct = Client()
        ct.force_login(self.teacher)
        r_empty = ct.get(reverse('core:teacher_bingo_manage'))
        self.assertEqual(r_empty.status_code, 200)
        self.assertIn('ยังไม่มีห้องเกม Bingo', r_empty.content.decode('utf-8'))

        # Create two rooms with the exact same title
        r1 = BingoRoom.objects.create(
            title='Bingo ทดสอบลบ',
            academic_year=cur_yr,
            semester='2',
            is_grade_wide=True,
            size=2,
            number_range='1-4',
            win_patterns='horizontal',
            created_by=self.teacher,
        )
        r2 = BingoRoom.objects.create(
            title='Bingo ทดสอบลบ',
            academic_year=cur_yr,
            semester='2',
            is_grade_wide=True,
            size=2,
            number_range='1-4',
            win_patterns='horizontal',
            created_by=self.teacher,
        )

        BingoCard.objects.create(room=r1, student=self.student, card_data=json.dumps([1, 2, 3, 4]))
        BingoCard.objects.create(room=r2, student=self.student, card_data=json.dumps([1, 2, 3, 4]))

        # Draw 1 and 2 on both rooms so student wins both rooms (horizontal top row)
        draw_next_bingo_number(r1, mode='teacher_manual', chosen_number=1, teacher=self.teacher, target_room_code='all')
        draw_next_bingo_number(r1, mode='teacher_manual', chosen_number=2, teacher=self.teacher, target_room_code='all')
        draw_next_bingo_number(r2, mode='teacher_manual', chosen_number=1, teacher=self.teacher, target_room_code='all')
        draw_next_bingo_number(r2, mode='teacher_manual', chosen_number=2, teacher=self.teacher, target_room_code='all')

        self.assertEqual(BingoWinner.objects.filter(room=r1).count(), 1)
        self.assertEqual(BingoWinner.objects.filter(room=r2).count(), 1)
        log_r1 = ScoreLog.objects.filter(source_module='bingo', reason__contains=f'[BINGO_ROOM:{r1.id}]').first()
        log_r2 = ScoreLog.objects.filter(source_module='bingo', reason__contains=f'[BINGO_ROOM:{r2.id}]').first()
        self.assertIsNotNone(log_r1)
        self.assertIsNotNone(log_r2)

        self.student.refresh_from_db()
        self.assertAlmostEqual(self.student.total_score, log_r1.points + log_r2.points)

        # Student cannot delete a Bingo room
        cs = Client()
        cs.force_login(self.student)
        r_denied = cs.post(reverse('core:teacher_bingo_manage'), {'action': 'delete_room', 'room_id': r1.id})
        self.assertIn(r_denied.status_code, (302, 403))
        self.assertTrue(BingoRoom.objects.filter(pk=r1.id).exists())

        # Missing / wrong password MUST NOT delete the room
        r_manage = ct.get(reverse('core:teacher_bingo_manage'))
        self.assertIn('name="confirm_password"', r_manage.content.decode('utf-8'))
        ct.post(reverse('core:teacher_bingo_manage'), {'action': 'delete_room', 'room_id': r1.id})
        self.assertTrue(BingoRoom.objects.filter(pk=r1.id).exists())
        ct.post(reverse('core:teacher_bingo_manage'), {'action': 'delete_room', 'room_id': r1.id, 'confirm_password': 'wrong'})
        self.assertTrue(BingoRoom.objects.filter(pk=r1.id).exists())

        # Teacher deletes r1 from manage page; r2 and its ScoreLog MUST stay intact
        r_del1 = ct.post(reverse('core:teacher_bingo_manage'), {'action': 'delete_room', 'room_id': r1.id, 'confirm_password': 'pw'})
        self.assertEqual(r_del1.status_code, 302)
        self.assertFalse(BingoRoom.objects.filter(pk=r1.id).exists())
        self.assertEqual(BingoCard.objects.filter(room_id=r1.id).count(), 0)
        self.assertEqual(BingoDrawnNumber.objects.filter(room_id=r1.id).count(), 0)
        self.assertEqual(BingoWinner.objects.filter(room_id=r1.id).count(), 0)
        self.assertFalse(ScoreLog.objects.filter(pk=log_r1.id).exists())

        self.assertTrue(BingoRoom.objects.filter(pk=r2.id).exists())
        self.assertTrue(ScoreLog.objects.filter(pk=log_r2.id).exists())
        self.student.refresh_from_db()
        self.assertAlmostEqual(self.student.total_score, log_r2.points)

        # Finalized ScorePeriod blocks deletion of r2
        fin_period = ScorePeriod.objects.create(
            name='งวดสรุปแล้วทดสอบ',
            academic_year=cur_yr,
            semester='2',
            is_finalized=True,
        )
        ScoreLog.objects.filter(pk=log_r2.id).update(score_period=fin_period)
        r_blocked = ct.post(reverse('core:teacher_bingo_control', args=[r2.id]), {'action': 'delete_room', 'confirm_password': 'pw'})
        self.assertEqual(r_blocked.status_code, 302)
        self.assertIn(f'/teacher/bingo/{r2.id}/control/', r_blocked['Location'])
        self.assertTrue(BingoRoom.objects.filter(pk=r2.id).exists())
        self.assertTrue(ScoreLog.objects.filter(pk=log_r2.id).exists())

        # Unfinalize and delete r2 directly from control page
        fin_period.is_finalized = False
        fin_period.save(update_fields=['is_finalized'])
        r_del2 = ct.post(reverse('core:teacher_bingo_control', args=[r2.id]), {'action': 'delete_room', 'confirm_password': 'pw'})
        self.assertEqual(r_del2.status_code, 302)
        self.assertEqual(r_del2['Location'], reverse('core:teacher_bingo_manage'))
        self.assertFalse(BingoRoom.objects.filter(pk=r2.id).exists())
        self.assertFalse(ScoreLog.objects.filter(pk=log_r2.id).exists())
        self.student.refresh_from_db()
        self.assertAlmostEqual(self.student.total_score, 0.0)

    def test_bingo_card_readiness_tracking_post_draw_lockout_and_live_draw_condition(self):
        from core.models import BingoRoom, BingoCard, BingoDrawnNumber, SystemSetting, Classroom
        from core.services import get_current_academic_year

        setting = SystemSetting.get()
        setting.current_semester = '2'
        setting.save(update_fields=['current_semester'])
        cur_yr = get_current_academic_year()

        c01 = Classroom.objects.create(code='01', name='ม.4/1', grade_level=4)
        c02 = Classroom.objects.create(code='02', name='ม.4/2', grade_level=4)
        st1 = User.objects.create_user(
            username='60101', password='pw', role='student', student_id='60101',
            first_name='สมชาย', last_name='หนึ่ง', classroom=c01, room_code='01',
            class_number=1, academic_year=cur_yr,
        )
        st2 = User.objects.create_user(
            username='60102', password='pw', role='student', student_id='60102',
            first_name='สมหญิง', last_name='สอง', classroom=c01, room_code='01',
            class_number=2, academic_year=cur_yr,
        )
        st3 = User.objects.create_user(
            username='60201', password='pw', role='student', student_id='60201',
            first_name='สมปอง', last_name='สาม', classroom=c02, room_code='02',
            class_number=1, academic_year=cur_yr,
        )

        room = BingoRoom.objects.create(
            title='Bingo ทดสอบความพร้อมก่อนเล่น',
            academic_year=cur_yr,
            semester='2',
            is_grade_wide=True,
            size=2,
            number_range='1-10',
            win_patterns='horizontal',
            draw_condition='normal',
            created_by=self.teacher,
        )

        ct = Client()
        ct.force_login(self.teacher)
        c_st1 = Client()
        c_st1.force_login(st1)
        c_st2 = Client()
        c_st2.force_login(st2)
        c_st3 = Client()
        c_st3.force_login(st3)

        # Only st1 creates a card in room 01 before draw
        r_card1 = c_st1.post(reverse('core:student_bingo_play', args=[room.id]), {
            'action': 'manual_create_card',
            'cell_num': ['1', '2', '3', '4'],
        })
        self.assertEqual(r_card1.status_code, 302)
        self.assertTrue(BingoCard.objects.filter(room=room, student=st1).exists())

        # Check teacher control UI renders clean unified controls without redundant second button
        r_ctrl = ct.get(reverse('core:teacher_bingo_control', args=[room.id]) + '?room_filter=01')
        self.assertEqual(r_ctrl.status_code, 200)
        h_ctrl = r_ctrl.content.decode('utf-8')
        self.assertIn('id="roomFilterPillsBox"', h_ctrl)
        self.assertIn('id="liveDrawConditionSelect"', h_ctrl)
        self.assertIn('id="wheelReadinessBanner"', h_ctrl)
        self.assertIn('id="tabReadinessPane"', h_ctrl)
        self.assertNotIn('id="btnSpinCond"', h_ctrl)
        self.assertNotIn('id="roomFilterSelect"', h_ctrl)

        # Check readiness API for room 01 before draw
        st_before = ct.get(reverse('core:api_bingo_state', args=[room.id]) + '?room_filter=01').json()
        rd_before = st_before['scope_readiness']
        self.assertEqual(rd_before['total_students'], 2)
        self.assertEqual(rd_before['created_count'], 1)
        self.assertEqual(rd_before['missing_count'], 1)
        self.assertFalse(rd_before['is_complete'])
        self.assertFalse(rd_before['has_drawn'])
        self.assertEqual([x['id'] for x in rd_before['created_students']], [st1.id])
        self.assertEqual([x['id'] for x in rd_before['missing_students']], [st2.id])

        # Teacher draws first number on room 01 with live draw_condition='no_odd' (only even)
        d_resp = ct.post(reverse('core:api_bingo_draw', args=[room.id]), {
            'mode': 'normal',
            'target_room_code': '01',
            'draw_condition': 'no_odd',
        }).json()
        self.assertTrue(d_resp['ok'])
        self.assertEqual(d_resp['number'] % 2, 0)
        self.assertEqual(d_resp['draw_condition'], 'no_odd')
        room.refresh_from_db()
        self.assertEqual(room.draw_condition, 'no_odd')
        drawn_obj = BingoDrawnNumber.objects.get(room=room, target_room_code='01')
        self.assertEqual(drawn_obj.drawn_by_mode, BingoDrawnNumber.MODE_CONDITIONAL)

        # st2 (no card in room 01) sees lockout message and CANNOT create a card anymore
        r_st2_page = c_st2.get(reverse('core:student_bingo_play', args=[room.id]))
        self.assertEqual(r_st2_page.status_code, 200)
        self.assertIn('คุณไม่ได้เข้าร่วมเกม Bingo รอบนี้', r_st2_page.content.decode('utf-8'))
        r_st2_list = c_st2.get(reverse('core:student_bingo_list'))
        self.assertIn('ไม่ได้เข้าร่วม (เริ่มออกเลขแล้ว)', r_st2_list.content.decode('utf-8'))

        c_st2.post(reverse('core:student_bingo_play', args=[room.id]), {
            'action': 'manual_create_card',
            'cell_num': ['2', '4', '6', '8'],
        })
        c_st2.post(reverse('core:student_bingo_play', args=[room.id]), {'action': 'auto_create_card'})
        self.assertFalse(BingoCard.objects.filter(room=room, student=st2).exists())

        # st3 (in room 02 where NO number has been drawn yet) CAN still create a card!
        c_st3.post(reverse('core:student_bingo_play', args=[room.id]), {
            'action': 'manual_create_card',
            'cell_num': ['1', '2', '3', '4'],
        })
        self.assertTrue(BingoCard.objects.filter(room=room, student=st3).exists())

        # Readiness API for room 01 now reports has_drawn=True and st2 still missing
        st_after = ct.get(reverse('core:api_bingo_state', args=[room.id]) + '?room_filter=01').json()
        self.assertTrue(st_after['scope_readiness']['has_drawn'])
        self.assertEqual(st_after['scope_readiness']['missing_count'], 1)

        # After teacher resets drawn numbers for room 01, st2 can create a card again -> 2/2 complete!
        ct.post(reverse('core:teacher_bingo_control', args=[room.id]), {
            'action': 'reset_drawn', 'reset_scope': '01', 'room_filter': '01', 'confirm_password': 'wrong',
        })
        self.assertTrue(BingoDrawnNumber.objects.filter(room=room, target_room_code='01').exists())
        ct.post(reverse('core:teacher_bingo_control', args=[room.id]), {
            'action': 'reset_drawn', 'reset_scope': '01', 'room_filter': '01', 'confirm_password': 'pw',
        })
        c_st2.post(reverse('core:student_bingo_play', args=[room.id]), {
            'action': 'manual_create_card',
            'cell_num': ['2', '4', '6', '8'],
        })
        self.assertTrue(BingoCard.objects.filter(room=room, student=st2).exists())

        st_complete = ct.get(reverse('core:api_bingo_state', args=[room.id]) + '?room_filter=01').json()
        self.assertTrue(st_complete['scope_readiness']['is_complete'])
        self.assertEqual(st_complete['scope_readiness']['created_count'], 2)
        self.assertEqual(st_complete['scope_readiness']['missing_count'], 0)

        # Also verify exhausting draw_condition raises ValueError instead of silently violating it
        for _ in range(4):
            r_more = ct.post(reverse('core:api_bingo_draw', args=[room.id]), {
                'mode': 'normal', 'target_room_code': '01', 'draw_condition': 'no_odd',
            })
            self.assertEqual(r_more.status_code, 200)
        # 1..10 has 5 even numbers (2,4,6,8,10); drawing 5th even succeeds, 6th must fail (400)
        r_5 = ct.post(reverse('core:api_bingo_draw', args=[room.id]), {
            'mode': 'normal', 'target_room_code': '01', 'draw_condition': 'no_odd',
        })
        self.assertEqual(r_5.status_code, 200)
        r_6 = ct.post(reverse('core:api_bingo_draw', args=[room.id]), {
            'mode': 'normal', 'target_room_code': '01', 'draw_condition': 'no_odd',
        })
        self.assertEqual(r_6.status_code, 400)
        self.assertFalse(r_6.json()['ok'])

    def test_score_period_finalize_and_unfinalize_unlocks_scoring_and_edits(self):
        from core.models import ScorePeriod, ScoreLog, SystemSetting
        from core.services import get_current_academic_year

        setting = SystemSetting.get()
        setting.current_semester = '2'
        setting.save(update_fields=['current_semester'])
        cur_yr = get_current_academic_year()

        p = ScorePeriod.objects.create(
            name='ช่วงทดสอบสรุปและยกเลิก',
            academic_year=cur_yr,
            semester='2',
            order_no=1,
            max_score=20.0,
            is_finalized=False,
        )

        ct = Client()
        ct.force_login(self.teacher)
        cs = Client()
        cs.force_login(self.student)

        # 1. Finalize period
        r_fin = ct.post(reverse('core:teacher_scores'), {
            'action': 'finalize_period',
            'room': self.room.code,
            'period_id': p.id,
            'target_period_id': p.id,
        })
        self.assertEqual(r_fin.status_code, 302)
        p.refresh_from_db()
        self.assertTrue(p.is_finalized)
        self.assertIsNotNone(p.finalized_at)
        self.assertEqual(p.finalized_by_id, self.teacher.id)

        # 2. Finalized page renders the unfinalize button
        r_view = ct.get(reverse('core:teacher_scores') + f'?room={self.room.code}&period_id={p.id}')
        self.assertEqual(r_view.status_code, 200)
        html = r_view.content.decode('utf-8')
        self.assertIn('value="unfinalize_period"', html)
        self.assertIn('ยกเลิกการสรุป', html)

        # 3. Awarding points while finalized is blocked
        ct.post(reverse('core:teacher_scores'), {
            'action': 'award_student',
            'room': self.room.code,
            'period_id': p.id,
            'target_period_id': p.id,
            'student_id': self.student.id,
            'custom_points': '2',
            'custom_type': 'plus',
            'custom_reason': 'ทดสอบตอนล็อก',
        })
        self.assertEqual(ScoreLog.objects.filter(score_period=p, student=self.student).count(), 0)

        # 4. Student cannot unfinalize a period
        r_st = cs.post(reverse('core:teacher_scores'), {
            'action': 'unfinalize_period',
            'target_period_id': p.id,
        })
        self.assertIn(r_st.status_code, (302, 403))
        p.refresh_from_db()
        self.assertTrue(p.is_finalized)

        # 5. Teacher unfinalizes period -> unlocked cleanly
        r_unfin = ct.post(reverse('core:teacher_scores'), {
            'action': 'unfinalize_period',
            'room': self.room.code,
            'period_id': p.id,
            'target_period_id': p.id,
        })
        self.assertEqual(r_unfin.status_code, 302)
        self.assertIn(f'period_id={p.id}', r_unfin['Location'])
        p.refresh_from_db()
        self.assertFalse(p.is_finalized)
        self.assertIsNone(p.finalized_at)
        self.assertIsNone(p.finalized_by)

        # 6. Teacher can now edit period and award points again
        ct.post(reverse('core:teacher_scores'), {
            'action': 'update_period',
            'room': self.room.code,
            'period_id': p.id,
            'target_period_id': p.id,
            'name': 'ช่วงทดสอบหลังปลดล็อก',
            'order_no': 1,
            'max_score': 25,
            'score_calc_mode': 'direct',
        })
        p.refresh_from_db()
        self.assertEqual(p.name, 'ช่วงทดสอบหลังปลดล็อก')
        self.assertAlmostEqual(p.max_score, 25.0)

        ct.post(reverse('core:teacher_scores'), {
            'action': 'award_student',
            'room': self.room.code,
            'period_id': p.id,
            'target_period_id': p.id,
            'student_id': self.student.id,
            'custom_points': '3',
            'custom_type': 'plus',
            'custom_reason': 'ทดสอบหลังปลดล็อก',
        })
        self.assertEqual(ScoreLog.objects.filter(score_period=p, student=self.student).count(), 1)
        self.student.refresh_from_db()
        self.assertAlmostEqual(self.student.total_score, 3.0)

    def test_teacher_dropdown_selectors_persist_last_position_and_concise_ui(self):
        from core.models import ScorePeriod, BingoRoom, Classroom, SystemSetting
        from core.services import get_current_academic_year

        setting = SystemSetting.get()
        setting.current_semester = '2'
        setting.save(update_fields=['current_semester'])
        cur_yr = get_current_academic_year()

        c02 = Classroom.objects.create(code='02', name='ม.4/2', grade_level=4)
        p1 = ScorePeriod.objects.create(
            name='ช่วงที่ 1 ทดสอบจำค่า', academic_year=cur_yr, semester='2', order_no=1, max_score=20.0
        )
        p2 = ScorePeriod.objects.create(
            name='ช่วงที่ 2 ทดสอบจำค่า', academic_year=cur_yr, semester='2', order_no=2, max_score=20.0
        )
        bingo = BingoRoom.objects.create(
            title='Bingo จำห้อง', academic_year=cur_yr, semester='2', is_grade_wide=True,
            size=2, number_range='1-10', created_by=self.teacher,
        )

        ct = Client()
        ct.force_login(self.teacher)

        # 1. teacher_scores: dropdown + persists period & room
        r_sc_set = ct.get(reverse('core:teacher_scores') + f'?room={c02.code}&period_id={p2.id}')
        self.assertEqual(r_sc_set.status_code, 200)
        h_sc = r_sc_set.content.decode('utf-8')
        self.assertIn('id="scoresPeriodSelect"', h_sc)
        self.assertIn('<select name="period_id"', h_sc)

        r_sc_reload = ct.get(reverse('core:teacher_scores'))
        self.assertEqual(r_sc_reload.status_code, 200)
        self.assertEqual(r_sc_reload.context['selected_period'].id, p2.id)
        self.assertEqual(r_sc_reload.context['selected_room'], c02.code)

        # 2. teacher_activities: dropdown + persists period filter + no duplicate verbose banner
        r_act_p2 = ct.get(reverse('core:teacher_activities') + f'?period_id={p2.id}')
        self.assertEqual(r_act_p2.status_code, 200)
        h_act = r_act_p2.content.decode('utf-8')
        self.assertIn('id="activitiesPeriodSelect"', h_act)
        self.assertNotIn('ไม่เฉลี่ย · รวมแบบไม่เฉลี่ยสัดส่วน', h_act)
        self.assertIn(p2.name, h_act)
        self.assertEqual([ps['period'].id for ps in r_act_p2.context['visible_period_structures']], [p2.id])

        r_act_reload = ct.get(reverse('core:teacher_activities'))
        self.assertEqual(r_act_reload.status_code, 200)
        self.assertEqual(r_act_reload.context['selected_period_filter'], str(p2.id))
        self.assertEqual([ps['period'].id for ps in r_act_reload.context['visible_period_structures']], [p2.id])

        ct.get(reverse('core:teacher_activities') + '?period_id=all')
        r_act_all = ct.get(reverse('core:teacher_activities'))
        self.assertEqual(r_act_all.context['selected_period_filter'], 'all')
        self.assertEqual(len(r_act_all.context['visible_period_structures']), 2)

        # 3. teacher_submissions: persists room & period
        ct.get(reverse('core:teacher_submissions') + f'?room={c02.code}&period_id={p2.id}')
        r_subm_reload = ct.get(reverse('core:teacher_submissions'))
        self.assertEqual(r_subm_reload.status_code, 200)
        self.assertEqual(r_subm_reload.context['selected_room'], c02.code)
        self.assertEqual(str(r_subm_reload.context['selected_period_id']), str(p2.id))

        # 4. teacher_bingo_control: persists room_filter
        ct.get(reverse('core:teacher_bingo_control', args=[bingo.id]) + '?room_filter=02')
        r_bingo_reload = ct.get(reverse('core:teacher_bingo_control', args=[bingo.id]))
        self.assertEqual(r_bingo_reload.status_code, 200)
        self.assertEqual(r_bingo_reload.context['selected_room_filter'], '02')

    def test_audit_perf_bingo_student_api_lotto_delete_unfinalize_and_bingo_reset_revoke(self):
        from pathlib import Path
        from django.conf import settings
        from core.models import (
            BingoRoom, BingoCard, BingoWinner, LottoSession, LottoResult,
            ScoreLog, ScorePeriod, LearningActivity, SystemSetting,
        )
        from core.services import draw_next_bingo_number, get_current_academic_year

        setting = SystemSetting.get()
        setting.current_semester = '2'
        setting.save(update_fields=['current_semester'])
        cur_yr = get_current_academic_year()

        ct = Client()
        ct.force_login(self.teacher)
        cs = Client()
        cs.force_login(self.student)

        # 1. Student polling api_bingo_state skips heavy readiness/picker queries
        b_room = BingoRoom.objects.create(
            title='Bingo Perf & Revoke', academic_year=cur_yr, semester='2',
            is_grade_wide=True, size=2, number_range='1-4', win_patterns='horizontal',
            created_by=self.teacher,
        )
        BingoCard.objects.create(room=b_room, student=self.student, card_data=json.dumps([1, 2, 3, 4]))
        st_json = cs.get(reverse('core:api_bingo_state', args=[b_room.id])).json()
        self.assertTrue(st_json['ok'])
        self.assertIsNone(st_json['scope_readiness'])
        self.assertEqual(st_json['drawn_by_room'], [])
        self.assertEqual(st_json['picker_candidates'], [])

        t_json = ct.get(reverse('core:api_bingo_state', args=[b_room.id])).json()
        self.assertIsNotNone(t_json['scope_readiness'])
        self.assertTrue(len(t_json['drawn_by_room']) > 0)

        # 2. Bingo reset_all_new_game with revoke_scores=1 deletes winner ScoreLog & recalculates
        draw_next_bingo_number(b_room, mode='teacher_manual', chosen_number=1, teacher=self.teacher, target_room_code='all')
        draw_next_bingo_number(b_room, mode='teacher_manual', chosen_number=2, teacher=self.teacher, target_room_code='all')
        self.assertEqual(BingoWinner.objects.filter(room=b_room).count(), 1)
        self.student.refresh_from_db()
        self.assertGreater(self.student.total_score, 0.0)

        r_ctrl_html = ct.get(reverse('core:teacher_bingo_control', args=[b_room.id])).content.decode('utf-8')
        self.assertIn('id="bingoDangerConfirmModal"', r_ctrl_html)
        self.assertIn('name="confirm_password"', r_ctrl_html)

        # Missing / wrong password MUST NOT reset the game or revoke scores
        ct.post(reverse('core:teacher_bingo_control', args=[b_room.id]), {
            'action': 'reset_all_new_game', 'revoke_scores': '1',
        })
        self.assertEqual(BingoWinner.objects.filter(room=b_room).count(), 1)
        ct.post(reverse('core:teacher_bingo_control', args=[b_room.id]), {
            'action': 'reset_all_new_game', 'revoke_scores': '1', 'confirm_password': 'wrong',
        })
        self.assertEqual(BingoWinner.objects.filter(room=b_room).count(), 1)

        ct.post(reverse('core:teacher_bingo_control', args=[b_room.id]), {
            'action': 'reset_all_new_game', 'revoke_scores': '1', 'confirm_password': 'pw',
        })
        self.assertEqual(BingoWinner.objects.filter(room=b_room).count(), 0)
        self.assertEqual(BingoCard.objects.filter(room=b_room).count(), 0)
        self.assertEqual(ScoreLog.objects.filter(source_module='bingo', student=self.student).count(), 0)
        self.student.refresh_from_db()
        self.assertAlmostEqual(self.student.total_score, 0.0)

        # 3. Lotto finalize -> tagged ScoreLog -> unfinalize (recalculates & resets is_awarded) -> blocked if finalized period -> delete_session
        lotto = LottoSession.objects.create(
            title='Lotto ทดสอบยกเลิก/ลบ', academic_year=cur_yr, semester='2',
            bonus_points=1.5, created_by=self.teacher,
        )
        res = LottoResult.objects.create(session=lotto, student=self.student, order_index=1)
        ct.post(reverse('core:teacher_lotto_manage'), {'action': 'finalize_scores', 'session_id': lotto.id})
        res.refresh_from_db()
        self.assertTrue(res.is_awarded)
        l_log = ScoreLog.objects.filter(source_module='lotto', student=self.student, reason__contains=f'[LOTTO_SESSION:{lotto.id}]').first()
        self.assertIsNotNone(l_log)
        self.student.refresh_from_db()
        self.assertAlmostEqual(self.student.total_score, l_log.points)

        # Blocked when score period is finalized
        p_lock = l_log.score_period
        p_lock.is_finalized = True
        p_lock.save(update_fields=['is_finalized'])
        ct.post(reverse('core:teacher_lotto_manage'), {'action': 'unfinalize_scores', 'session_id': lotto.id})
        res.refresh_from_db()
        self.assertTrue(res.is_awarded)

        # Unfinalize period writes audit log
        audit_file = Path(getattr(settings, 'AUDIT_LOG_DIR', Path(settings.BASE_DIR) / 'audit_logs')) / 'score_period_audit.log'
        ct.post(reverse('core:teacher_scores'), {
            'action': 'unfinalize_period', 'room': self.room.code, 'period_id': p_lock.id, 'target_period_id': p_lock.id,
        })
        p_lock.refresh_from_db()
        self.assertFalse(p_lock.is_finalized)
        self.assertTrue(audit_file.exists())
        self.assertIn(f'period_id={p_lock.id}', audit_file.read_text(encoding='utf-8'))

        # Now unfinalize_scores works
        ct.post(reverse('core:teacher_lotto_manage'), {'action': 'unfinalize_scores', 'session_id': lotto.id})
        res.refresh_from_db()
        lotto.refresh_from_db()
        self.assertFalse(res.is_awarded)
        self.assertFalse(lotto.is_finalized)
        self.student.refresh_from_db()
        self.assertAlmostEqual(self.student.total_score, 0.0)

        # Re-finalize then delete_session removes session & ScoreLog
        ct.post(reverse('core:teacher_lotto_manage'), {'action': 'finalize_scores', 'session_id': lotto.id})
        self.assertEqual(ScoreLog.objects.filter(source_module='lotto', student=self.student).count(), 1)
        ct.post(reverse('core:teacher_lotto_manage'), {'action': 'delete_session', 'session_id': lotto.id})
        self.assertFalse(LottoSession.objects.filter(pk=lotto.id).exists())
        self.assertEqual(ScoreLog.objects.filter(source_module='lotto', student=self.student).count(), 0)
        self.student.refresh_from_db()
        self.assertAlmostEqual(self.student.total_score, 0.0)

        # 4. teacher_scores warns when direct-mode activity sum exceeds period max_score
        p_warn = ScorePeriod.objects.create(
            name='ช่วงเตือนคะแนนเกิน', academic_year=cur_yr, semester='2',
            order_no=10, max_score=20.0, score_calc_mode='direct',
        )
        LearningActivity.objects.create(
            title='ใบงานเกินเพดาน 1', academic_year=cur_yr, semester='2',
            score_period=p_warn, max_score=15.0,
        )
        LearningActivity.objects.create(
            title='ใบงานเกินเพดาน 2', academic_year=cur_yr, semester='2',
            score_period=p_warn, max_score=13.0,
        )
        r_sc = ct.get(reverse('core:teacher_scores') + f'?room={self.room.code}&period_id={p_warn.id}')
        self.assertEqual(r_sc.status_code, 200)
        self.assertIn('ผลรวมกิจกรรม (28.0) เกินคะแนนเต็มช่วง (20.0)', r_sc.content.decode('utf-8'))

    def test_no_ai_quiz_labels_and_no_lesson_quiz_block(self):
        from core.models import LessonContent, AIQuiz, AIQuizQuestion, ScoreRule, SystemSetting
        from core.services import get_current_academic_year, ensure_default_score_rules

        setting = SystemSetting.get()
        setting.current_semester = '2'
        setting.save(update_fields=['current_semester'])
        cur_yr = get_current_academic_year()
        ensure_default_score_rules(semester='2')

        lesson = LessonContent.objects.create(
            academic_year=cur_yr, semester='2', unit_number=1,
            title='บททดสอบไร้แบบทดสอบ', content_html='<p>เนื้อหา</p>', is_published=True, created_by=self.teacher,
        )
        # Linked quiz and orphan quiz must NOT appear on lesson page
        qz = AIQuiz.objects.create(
            lesson=lesson, academic_year=cur_yr, semester='2',
            title='แบบทดสอบบทที่ 1', is_active=True, created_by=self.teacher,
        )
        AIQuizQuestion.objects.create(
            quiz=qz, order_no=1, question_text='1+1=?', choice_a='1', choice_b='2', choice_c='3', choice_d='4',
            correct_choice='B', explanation='1+1 เท่ากับ 2',
        )
        AIQuiz.objects.create(
            lesson=None, academic_year=cur_yr, semester='2',
            title='แบบทดสอบไม่ผูกบท', is_active=True, created_by=self.teacher,
        )

        cs = Client()
        cs.force_login(self.student)
        ct = Client()
        ct.force_login(self.teacher)

        h_sl = cs.get(reverse('core:student_lessons') + f'?lesson_id={lesson.id}').content.decode('utf-8')
        self.assertNotIn('แบบทดสอบประจำบทเรียน', h_sl)
        self.assertNotIn('แบบทดสอบ AI', h_sl)
        self.assertNotIn('แบบทดสอบไม่ผูกบท', h_sl)

        h_tl = ct.get(reverse('core:teacher_lessons_quizzes') + f'?edit={lesson.id}').content.decode('utf-8')
        self.assertNotIn('แบบทดสอบประจำบทเรียน', h_tl)
        self.assertNotIn('สร้างแบบทดสอบด้วย AI', h_tl)

        h_sc = ct.get(reverse('core:teacher_scores')).content.decode('utf-8')
        self.assertNotIn('ทำแบบทดสอบ AI ผ่านเกณฑ์', h_sc)
        self.assertIn('ทำแบบทดสอบผ่านเกณฑ์', h_sc)
        self.assertFalse(ScoreRule.objects.filter(name__contains='แบบทดสอบ AI').exists())

        h_tq = cs.get(reverse('core:student_take_quiz', args=[qz.id])).content.decode('utf-8')
        self.assertNotIn('แบบทดสอบ AI', h_tq)
        r_res = cs.post(reverse('core:student_take_quiz', args=[qz.id]), {f'q_{qz.questions.first().id}': 'B', 'time_spent_seconds': '5'})
        h_res = r_res.content.decode('utf-8')
        self.assertNotIn('แบบทดสอบ AI', h_res)
        self.assertNotIn('คำอธิบาย AI', h_res)

    def test_student_lotto_shows_full_multi_day_and_same_day_history(self):
        from core.models import LottoSession, LottoResult
        now = timezone.now()
        s1 = LottoSession.objects.create(title='สุ่มรอบเช้าวันนี้', created_by=self.teacher, is_finalized=True)
        s2 = LottoSession.objects.create(title='สุ่มรอบบ่ายวันนี้', created_by=self.teacher, is_finalized=True)
        s3 = LottoSession.objects.create(title='สุ่มวันก่อนหน้า', created_by=self.teacher, is_finalized=True)

        LottoResult.objects.create(session=s1, student=self.student, order_index=1, points_awarded=1.0, is_awarded=True)
        LottoResult.objects.create(session=s2, student=self.student, order_index=2, points_awarded=2.0, is_awarded=True)
        old_res = LottoResult.objects.create(session=s3, student=self.student, order_index=1, points_awarded=1.5, is_awarded=True)
        LottoResult.objects.filter(pk=old_res.pk).update(created_at=now - timedelta(days=2))

        cs = Client()
        cs.force_login(self.student)
        r_lotto = cs.get(reverse('core:student_lotto'))
        self.assertEqual(r_lotto.status_code, 200)
        html = r_lotto.content.decode('utf-8')
        self.assertIn('สุ่มรอบเช้าวันนี้', html)
        self.assertIn('สุ่มรอบบ่ายวันนี้', html)
        self.assertIn('สุ่มวันก่อนหน้า', html)
        self.assertNotIn('สล็อต', html)

    def test_teacher_profile_hides_student_only_fields(self):
        ct = Client()
        ct.force_login(self.teacher)
        r = ct.get(reverse('core:student_profile'))
        self.assertEqual(r.status_code, 200)
        html = r.content.decode('utf-8')
        self.assertNotIn('เลขประจำตัวนักเรียน', html)
        self.assertNotIn('ชั้นเรียน / เลขที่', html)
        self.assertIn('ผู้ดูแล / ครูผู้สอน', html)

    def test_presentations_consider_score_single_group_and_saved_prefs(self):
        from core.models import LearningActivity, ActivityGroup, ActivityGroupMember
        st2 = User.objects.create_user(
            username='51402', password='pw', role='student', student_id='51402',
            first_name='เพื่อน', last_name='ร่วมกลุ่ม', class_number=2, classroom=self.room, room_code='M401',
        )
        single_act = LearningActivity.objects.create(
            title='ใบงานเดี่ยวพิจารณา', is_group_activity=False, created_by=self.teacher,
        )
        grp_act = LearningActivity.objects.create(
            title='ใบงานกลุ่มพิจารณา', is_group_activity=True, group_count=2, created_by=self.teacher,
        )
        g1 = ActivityGroup.objects.create(activity=grp_act, room_code='M401', group_no=1, name='กลุ่มที่ 1')
        g2 = ActivityGroup.objects.create(activity=grp_act, room_code='M401', group_no=2, name='กลุ่มที่ 2')
        ActivityGroupMember.objects.create(activity=grp_act, group=g1, student=self.student)
        ActivityGroupMember.objects.create(activity=grp_act, group=g1, student=st2)

        ct = Client()
        ct.force_login(self.teacher)

        # 1. Single activity consider view -> renders 10-per-row grid & awards +1.5
        r_single = ct.get(reverse('core:teacher_presentations') + f'?room=M401&activity_id={single_act.id}&view=consider')
        self.assertEqual(r_single.status_code, 200)
        h_single = r_single.content.decode('utf-8')
        self.assertIn('id="considerSingleGrid"', h_single)
        self.assertIn('51401', h_single)

        b1 = float(self.student.total_score or 0.0)
        ct.post(reverse('core:teacher_presentations'), {
            'action': 'consider_score',
            'room': 'M401',
            'activity_id': single_act.id,
            'student_ids': str(self.student.id),
            'points': '1.5',
            'reason': 'ตอบคำถามดี',
        }, follow=True)
        self.student.refresh_from_db()
        self.assertAlmostEqual(float(self.student.total_score), b1 + 1.5, places=2)

        # 2. Group activity -> teacher sets group_no (swaps 1 <-> 2) and scores entire group
        r_grp = ct.get(reverse('core:teacher_presentations') + f'?room=M401&activity_id={grp_act.id}&view=consider')
        self.assertIn('id="considerGroupGrid"', r_grp.content.decode('utf-8'))

        ct.post(reverse('core:teacher_presentations'), {
            'action': 'set_group_no',
            'room': 'M401',
            'activity_id': grp_act.id,
            'group_id': g1.id,
            'group_no': '2',
        }, follow=True)
        g1.refresh_from_db()
        g2.refresh_from_db()
        self.assertEqual(g1.group_no, 2)
        self.assertEqual(g2.group_no, 1)

        b1 = float(self.student.total_score or 0.0)
        b2 = float(st2.total_score or 0.0)
        ct.post(reverse('core:teacher_presentations'), {
            'action': 'consider_score',
            'room': 'M401',
            'activity_id': grp_act.id,
            'group_id': g1.id,
            'student_ids': f'{self.student.id},{st2.id}',
            'points': '-1',
        }, follow=True)
        self.student.refresh_from_db()
        st2.refresh_from_db()
        self.assertAlmostEqual(float(self.student.total_score), b1 - 1.0, places=2)
        self.assertAlmostEqual(float(st2.total_score), b2 - 1.0, places=2)

        # 3. Subsequent visit without query params restores remembered room, activity, and view='consider'
        r_remembered = ct.get(reverse('core:teacher_presentations'))
        self.assertEqual(r_remembered.context['selected_room'], 'M401')
        self.assertEqual(r_remembered.context['selected_activity'].id, grp_act.id)
        self.assertEqual(r_remembered.context['pres_view'], 'consider')

    def test_attendance_consider_tab_preview_positive_group_and_teacher_prefs(self):
        from core.models import LearningActivity, ActivityGroup, ActivityGroupMember, AttendanceSession
        st2 = User.objects.create_user(
            username='51403', password='pw', role='student', student_id='51403',
            first_name='สมปอง', last_name='ร่วมกลุ่ม', class_number=2, classroom=self.room, room_code='M401',
        )
        grp_act = LearningActivity.objects.create(
            title='กลุ่มทดลองพิจารณา', is_group_activity=True, group_count=2, created_by=self.teacher,
        )
        g1 = ActivityGroup.objects.create(activity=grp_act, room_code='M401', group_no=1, name='กลุ่มที่ 1')
        ActivityGroupMember.objects.create(activity=grp_act, group=g1, student=self.student)
        ActivityGroupMember.objects.create(activity=grp_act, group=g1, student=st2)
        sess = AttendanceSession.objects.create(classroom=self.room, title='คาบพิจารณา', is_open=True, created_by=self.teacher)

        ct = Client()
        ct.force_login(self.teacher)

        # Save teacher UI prefs
        pref_resp = ct.post(
            reverse('core:api_teacher_ui_pref'),
            json.dumps({
                'att_side_tab': 'consider',
                'att_last_x': 3,
                'att_target_mode': 'numbers',
                'att_numbers_text': '1, 2',
                'att_student_filter': 'registered',
                'att_apply_group': True,
                'att_points': 2.0,
            }),
            content_type='application/json',
        ).json()
        self.assertTrue(pref_resp['ok'])

        r_att = ct.get(reverse('core:teacher_attendance') + f'?classroom_id={self.room.id}')
        html_att = r_att.content.decode('utf-8')
        self.assertEqual(r_att.context['active_side_tab'], 'consider')
        self.assertIn('id="sidePaneConsider"', html_att)
        self.assertNotIn('id="modeRadioSummary"', html_att)
        self.assertIn('id="modeRadioNumbers"', html_att)
        self.assertIn('id="modeRadioGroups"', html_att)
        self.assertIn('บันทึกคาบสอน', html_att)
        self.assertIn('id="considerNumbersInput"', html_att)
        self.assertIn('id="considerGroupChipsBox"', html_att)
        self.assertNotIn('id="considerBatchSelect"', html_att)
        self.assertNotIn('id="btnDeleteScoreBatch"', html_att)
        self.assertIn('id="btnPullNextLastX"', html_att)
        self.assertNotIn('id="btnPreviewConsiderScore"', html_att)
        self.assertIn('id="chkConsiderMaterialFail"', html_att)
        self.assertIn('id="chkConsiderLastX"', html_att)
        self.assertIn('id="chkConsiderAbsent"', html_att)
        self.assertIn('สร้างกลุ่มคะแนน', html_att)
        self.assertNotIn('สร้างกลุ่มใหม่', html_att)
        self.assertIn('รายการกลุ่มคะแนน', html_att)
        self.assertIn('<span>คะแนน</span>', html_att)
        self.assertIn('<span>สถานะ</span>', html_att)
        self.assertIn('<span>ประวัติ</span>', html_att)
        self.assertIn('btn-success', html_att)
        from core.models import ScoreRule
        for code in ('attendance_material_fail', 'attendance_last_x', 'attendance_absent'):
            rule = ScoreRule.objects.filter(code=code).first()
            self.assertIsNotNone(rule)
            self.assertEqual(rule.signed_points, -2.0)
            self.assertTrue(rule.is_auto)
        r_scores = ct.get(reverse('core:teacher_scores'))
        html_scores = r_scores.content.decode('utf-8')
        self.assertIn('กฎเชื่อมโยงอัตโนมัติ', html_scores)
        self.assertIn('กฎสร้างใหม่', html_scores)
        self.assertNotIn('(Manual)', html_scores)
        self.assertIn('สถานะนักเรียน', html_att)
        self.assertIn('id="btnToggleCheckAllRegistered"', html_att)
        self.assertNotIn('ผลจากกลุ่ม', html_att)

        # Check toggle_all_registered checks and unchecks registered students
        from core.models import AttendanceRecord
        AttendanceRecord.objects.create(session=sess, student=self.student, seat_row=1, seat_col=1)
        AttendanceRecord.objects.create(session=sess, student=st2, seat_row=1, seat_col=2)
        t_all_on = ct.post(reverse('core:api_classroom_seat_check', args=[self.room.id]), {
            'session_id': sess.id,
            'check_type': 'toggle_all_registered',
        }).json()
        self.assertTrue(t_all_on['ok'])
        self.assertTrue(t_all_on['all_checked'])
        self.assertTrue(all(s['has_book'] and s['has_notebook'] for s in t_all_on['registered_students']))
        t_all_off = ct.post(reverse('core:api_classroom_seat_check', args=[self.room.id]), {
            'session_id': sess.id,
            'check_type': 'toggle_all_registered',
        }).json()
        self.assertTrue(t_all_off['ok'])
        self.assertFalse(t_all_off['all_checked'])
        self.assertTrue(all((not s['has_book']) and (not s['has_notebook']) for s in t_all_off['registered_students']))
        self.assertIn('พิจารณาเป็นกลุ่ม', html_att)
        self.assertNotIn('หักคะแนนทั้งกลุ่มกิจกรรมด้วยหากคะแนนติดลบ', html_att)

        # Preview positive group consideration (+2) -> includes mate without mutating scores
        b1 = float(self.student.total_score or 0.0)
        b2 = float(st2.total_score or 0.0)
        prev_resp = ct.post(reverse('core:api_classroom_attendance_batch_score', args=[self.room.id]), {
            'action': 'preview',
            'session_id': sess.id,
            'student_ids': [str(self.student.id)],
            'points': '2',
            'apply_to_group': '1',
            'group_activity_id': grp_act.id,
        }).json()
        self.assertTrue(prev_resp['ok'])
        self.assertEqual(prev_resp['direct_count'], 1)
        self.assertEqual(prev_resp['group_penalty_count'], 1)
        self.assertEqual(prev_resp['affected_count'], 2)
        self.assertEqual(len(prev_resp['groups']), 1)
        self.student.refresh_from_db()
        st2.refresh_from_db()
        self.assertAlmostEqual(float(self.student.total_score or 0.0), b1, places=2)
        self.assertAlmostEqual(float(st2.total_score or 0.0), b2, places=2)

        # Award +2 with apply_to_group=1 -> both group members gain +2
        award_resp = ct.post(reverse('core:api_classroom_attendance_batch_score', args=[self.room.id]), {
            'action': 'award',
            'session_id': sess.id,
            'student_ids': [str(self.student.id)],
            'points': '2',
            'apply_to_group': '1',
            'group_activity_id': grp_act.id,
        }).json()
        self.assertTrue(award_resp['ok'])
        self.assertEqual(award_resp['affected_count'], 2)
        self.student.refresh_from_db()
        st2.refresh_from_db()
        self.assertAlmostEqual(float(self.student.total_score), b1 + 2.0, places=2)
        self.assertAlmostEqual(float(st2.total_score), b2 + 2.0, places=2)

        # Remove individual student (st2) from batch, then restore them
        batch_id = award_resp['batch_id']
        rm_resp = ct.post(reverse('core:api_classroom_attendance_batch_score', args=[self.room.id]), {
            'action': 'remove_student',
            'session_id': sess.id,
            'batch_id': batch_id,
            'student_id': st2.id,
        }).json()
        self.assertTrue(rm_resp['ok'])
        st2.refresh_from_db()
        self.assertAlmostEqual(float(st2.total_score), b2, places=2)

        rest_student_resp = ct.post(reverse('core:api_classroom_attendance_batch_score', args=[self.room.id]), {
            'action': 'restore',
            'session_id': sess.id,
            'batch_id': batch_id,
            'items_json': json.dumps(rm_resp['removed_item']['items']),
        }).json()
        self.assertTrue(rest_student_resp['ok'])
        self.assertEqual(rest_student_resp['restored_count'], 1)
        st2.refresh_from_db()
        self.assertAlmostEqual(float(st2.total_score), b2 + 2.0, places=2)

        # Remove whole batch, then restore whole batch
        cancel_resp = ct.post(reverse('core:api_classroom_attendance_batch_score', args=[self.room.id]), {
            'action': 'cancel',
            'session_id': sess.id,
            'batch_id': batch_id,
        }).json()
        self.assertTrue(cancel_resp['ok'])
        self.assertEqual(cancel_resp['cancelled_count'], 2)
        self.student.refresh_from_db()
        st2.refresh_from_db()
        self.assertAlmostEqual(float(self.student.total_score), b1, places=2)
        self.assertAlmostEqual(float(st2.total_score), b2, places=2)

        rest_batch_resp = ct.post(reverse('core:api_classroom_attendance_batch_score', args=[self.room.id]), {
            'action': 'restore',
            'session_id': sess.id,
            'batch_id': batch_id,
            'items_json': json.dumps(cancel_resp['removed_batch']['items']),
        }).json()
        self.assertTrue(rest_batch_resp['ok'])
        self.assertEqual(rest_batch_resp['restored_count'], 2)
        self.student.refresh_from_db()
        st2.refresh_from_db()
        self.assertAlmostEqual(float(self.student.total_score), b1 + 2.0, places=2)
        self.assertAlmostEqual(float(st2.total_score), b2 + 2.0, places=2)

    def test_impersonate_student_and_self_seat_collision_rules(self):
        from core.models import AttendanceSession, AttendanceRecord
        from django.utils import timezone
        from datetime import timedelta

        st2 = User.objects.create_user(
            username='51404', password='pw', role='student', student_id='51404',
            first_name='สมหญิง', last_name='ทดลองที่นั่ง', class_number=2, classroom=self.room, room_code='M401',
        )
        ct = Client()
        ct.force_login(self.teacher)

        # 1. Eye icon on teacher_students & impersonation flow
        r_list = ct.get(reverse('core:teacher_students') + f'?room={self.room.code}')
        html_list = r_list.content.decode('utf-8')
        self.assertIn(reverse('core:teacher_impersonate_student', args=[self.student.id]), html_list)
        self.assertIn('bi-eye-fill', html_list)

        # Sidebar order: แดชบอร์ด & เช็คชื่อ at top of บทเรียน กิจกรรม (#teacherMainNav), จัดการนักเรียน inside ตั้งค่าระบบ (#teacherSettingsNav)
        idx_sec = html_list.find('id="teacherMainNav"')
        idx_dash = html_list.find('href="/teacher/dashboard/"')
        idx_att = html_list.find('href="/teacher/attendance/"')
        idx_set_nav = html_list.find('id="teacherSettingsNav"')
        idx_stu = html_list.find('href="/teacher/students/"')
        idx_scores = html_list.find('href="/teacher/scores/"')
        self.assertTrue(0 < idx_sec < idx_dash < idx_att < idx_set_nav < idx_stu < idx_scores)

        # Impersonate student -> student_dashboard shows return button
        r_imp = ct.get(reverse('core:teacher_impersonate_student', args=[self.student.id]), follow=True)
        self.assertIn('กลับสู่บัญชีครู/ผู้ดูแล', r_imp.content.decode('utf-8'))
        r_stop = ct.get(reverse('core:stop_impersonate_student'), follow=True)
        self.assertIn('จัดการนักเรียน', r_stop.content.decode('utf-8'))

        # Open Redirect protection on impersonate back_url
        ct.get(
            reverse('core:teacher_impersonate_student', args=[self.student.id]),
            HTTP_REFERER='https://evil.example.com/phish',
        )
        r_stop_safe = ct.get(reverse('core:stop_impersonate_student'))
        self.assertEqual(r_stop_safe.status_code, 302)
        self.assertEqual(r_stop_safe['Location'], reverse('core:teacher_students'))

        # 2. Teacher enables self_seat_mode -> map is empty
        sess = AttendanceSession.objects.create(classroom=self.room, title='คาบระบุที่นั่ง', is_open=True, created_by=self.teacher)
        ct.post(reverse('core:teacher_attendance'), {
            'action': 'toggle_self_seat_mode',
            'classroom_id': self.room.id,
            'session_id': sess.id,
        })
        self.room.refresh_from_db()
        sess.refresh_from_db()
        self.assertTrue(self.room.self_seat_mode)
        self.assertTrue(sess.self_seat_mode)

        snap_empty = ct.get(reverse('core:api_classroom_seating_live', args=[self.room.id]) + f'?session_id={sess.id}').json()
        self.assertTrue(snap_empty['self_seat_mode'])
        self.assertTrue(all(seat['student'] is None for seat in snap_empty['seats'].values()))

        # Ad-hoc temp_lab_room_id in api_classroom_seating_live
        from core.models import LabRoomLayout
        alt_lab = LabRoomLayout.objects.create(name='ห้องเฉพาะกิจ 999', seat_rows=2, seat_cols=3)
        snap_temp = ct.get(
            reverse('core:api_classroom_seating_live', args=[self.room.id]) + f'?session_id={sess.id}&temp_lab_room_id={alt_lab.id}'
        ).json()
        self.assertEqual(len(snap_temp['seats']), 6)
        self.room.refresh_from_db()
        self.assertNotEqual(self.room.lab_room_id, alt_lab.id)

        # 3. Student 1 enters machine 30 at T0, Student 2 enters machine 30 at T0+2min -> collision!
        cs1 = Client()
        cs1.force_login(self.student)
        cs2 = Client()
        cs2.force_login(st2)

        r1 = cs1.post(reverse('core:api_student_self_seat'), {'seat_label': '30'}).json()
        self.assertTrue(r1['ok'])
        self.assertFalse(r1['is_conflict'])

        t1_orig = timezone.now() - timedelta(minutes=10)
        t2_orig = timezone.now() - timedelta(minutes=8)
        AttendanceRecord.objects.filter(session=sess, student=self.student).update(first_checked_at=t1_orig, checked_at=t1_orig)

        r2 = cs2.post(reverse('core:api_student_self_seat'), {'seat_label': '30'}).json()
        self.assertTrue(r2['ok'])
        self.assertTrue(r2['is_conflict'])
        AttendanceRecord.objects.filter(session=sess, student=st2).update(first_checked_at=t2_orig, checked_at=t2_orig)

        # Both students see needs_seat=True and is_conflict=True
        s1_status = cs1.get(reverse('core:api_student_self_seat')).json()
        s2_status = cs2.get(reverse('core:api_student_self_seat')).json()
        self.assertTrue(s1_status['needs_seat'] and s1_status['is_conflict'])
        self.assertTrue(s2_status['needs_seat'] and s2_status['is_conflict'])

        # Teacher snapshot shows seat_conflicts
        snap_dup = ct.get(reverse('core:api_classroom_seating_live', args=[self.room.id]) + f'?session_id={sess.id}').json()
        self.assertEqual(len(snap_dup['seat_conflicts']), 1)
        self.assertEqual(snap_dup['seat_conflicts'][0]['seat_label'], '30')

        # 4. Student 1 re-enters 30 -> keeps original t1_orig; Student 2 moves to 31 -> gets current time
        cs1.post(reverse('core:api_student_self_seat'), {'seat_label': '30'})
        cs2.post(reverse('core:api_student_self_seat'), {'seat_label': '31'})
        rec1 = AttendanceRecord.objects.get(session=sess, student=self.student)
        rec2 = AttendanceRecord.objects.get(session=sess, student=st2)
        self.assertFalse(rec1.seat_conflict)
        self.assertFalse(rec2.seat_conflict)
        self.assertEqual(rec1.checked_at, t1_orig)
        self.assertGreater(rec2.checked_at, t2_orig + timedelta(minutes=5))

    def test_trophy_rank_percent_from_worksheets_bonus_minus_across_periods(self):
        from core.models import LearningActivity, ActivitySubmission, ScorePeriod, ScoreLog
        from core.services import ensure_default_score_rank_tiers

        ensure_default_score_rank_tiers(reset=True)
        ScoreLog.objects.filter(student=self.student).delete()
        ScorePeriod.objects.all().delete()

        p1 = ScorePeriod.objects.create(
            name='ช่วงที่ 1', academic_year='2569', order_no=1, max_score=20.0, score_calc_mode=ScorePeriod.CALC_DIRECT
        )
        p2 = ScorePeriod.objects.create(
            name='ช่วงที่ 2', academic_year='2569', order_no=2, max_score=20.0, score_calc_mode=ScorePeriod.CALC_DIRECT
        )
        w1 = LearningActivity.objects.create(
            title='ใบงานที่ 1', activity_type=LearningActivity.TYPE_QA, score_period=p1, max_score=10.0, created_by=self.teacher
        )
        w2 = LearningActivity.objects.create(
            title='ใบงานที่ 2', activity_type=LearningActivity.TYPE_QA, score_period=p1, max_score=15.0, created_by=self.teacher
        )
        w3 = LearningActivity.objects.create(
            title='ใบงานที่ 3', activity_type=LearningActivity.TYPE_QA, score_period=p2, max_score=25.0, created_by=self.teacher
        )
        sub1 = ActivitySubmission.objects.create(activity=w1, student=self.student, work_title='ส่ง 1', work_text='ans1')
        sub2 = ActivitySubmission.objects.create(activity=w2, student=self.student, work_title='ส่ง 2', work_text='ans2')
        sub3 = ActivitySubmission.objects.create(activity=w3, student=self.student, work_title='ส่ง 3', work_text='ans3')

        ct = Client()
        ct.force_login(self.teacher)

        # 1. ตรวจใบงาน w1=8 และ w2=10 (โหมดไม่เฉลี่ย: ได้ตามจริงแต่ไม่เกินเต็มช่วง 20.0 -> 18/20 = 90% -> Diamond)
        ct.post(reverse('core:teacher_submissions'), {
            'action': 'grade_single_submission', 'submission_id': sub1.id, 'score_awarded': '8'
        })
        # ตรวจซ้ำ sub1 เดิม ต้องไม่บวก ScoreLog เบิ้ล
        ct.post(reverse('core:teacher_submissions'), {
            'action': 'grade_single_submission', 'submission_id': sub1.id, 'score_awarded': '8'
        })
        ct.post(reverse('core:teacher_submissions'), {
            'action': 'grade_single_submission', 'submission_id': sub2.id, 'score_awarded': '10'
        })
        self.assertEqual(ScoreLog.objects.filter(student=self.student, activity_submission=sub1).count(), 1)

        ov1 = compute_student_rank_overview(self.student)
        e1 = ov1['period_entries'][0]
        self.assertEqual(e1['max_score'], 20.0)
        self.assertEqual(e1['activity_pts'], 18.0)
        self.assertEqual(e1['net_pts'], 18.0)
        self.assertEqual(e1['percent'], 90.0)
        self.assertEqual(e1['rank'].code, 'diamond')

        # 2. ได้คะแนนพิเศษ +4 -> ดิบ 22 ถูกตัดไม่เกินเต็มช่วง 20.0 (100% -> Crown), จากนั้นหัก -5 -> 17/20 = 85% (Diamond)
        ScoreLog.objects.create(
            student=self.student, score_period=p1, points=4.0, reason='คะแนนพิเศษช่วยงาน', source_module='manual', awarded_by=self.teacher
        )
        ov2 = compute_student_rank_overview(self.student)
        self.assertEqual(ov2['period_entries'][0]['raw_net_pts'], 22.0)
        self.assertTrue(ov2['period_entries'][0]['was_capped'])
        self.assertEqual(ov2['period_entries'][0]['net_pts'], 20.0)
        self.assertEqual(ov2['period_entries'][0]['percent'], 100.0)
        self.assertEqual(ov2['period_entries'][0]['rank'].code, 'crown')

        ScoreLog.objects.create(
            student=self.student, score_period=p1, points=-5.0, reason='หักคะแนนไม่ส่งสมุด', source_module='attendance', awarded_by=self.teacher
        )
        ov3 = compute_student_rank_overview(self.student)
        self.assertEqual(ov3['period_entries'][0]['plus_pts'], 4.0)
        self.assertEqual(ov3['period_entries'][0]['minus_pts'], -5.0)
        self.assertEqual(ov3['period_entries'][0]['net_pts'], 17.0)
        self.assertEqual(ov3['period_entries'][0]['percent'], 85.0)
        self.assertEqual(ov3['period_entries'][0]['rank'].code, 'diamond')

        # 3. ช่วงที่ 2: ใบงาน 20 + พิเศษ +4 - ติดลบ -1 = ดิบ 23 ตัดเหลือเต็มช่วง 20.0 (100% -> Crown)
        ct.post(reverse('core:teacher_submissions'), {
            'action': 'grade_single_submission', 'submission_id': sub3.id, 'score_awarded': '20'
        })
        ct.post(reverse('core:teacher_presentations'), {
            'action': 'consider_score',
            'room': 'M401',
            'activity_id': w3.id,
            'student_ids': str(self.student.id),
            'points': '4',
            'reason': 'นำเสนอดีมาก',
        })
        ScoreLog.objects.create(
            student=self.student, score_period=p2, points=-1.0, reason='ติดลบ 1 คะแนน', source_module='manual', awarded_by=self.teacher
        )

        ov4 = compute_student_rank_overview(self.student)
        self.assertEqual(ov4['period_entries'][1]['activity_pts'], 20.0)
        self.assertEqual(ov4['period_entries'][1]['plus_pts'], 4.0)
        self.assertEqual(ov4['period_entries'][1]['minus_pts'], -1.0)
        self.assertEqual(ov4['period_entries'][1]['raw_net_pts'], 23.0)
        self.assertTrue(ov4['period_entries'][1]['was_capped'])
        self.assertEqual(ov4['period_entries'][1]['net_pts'], 20.0)
        self.assertEqual(ov4['period_entries'][1]['percent'], 100.0)
        # รวมตามช่วงคะแนน: (17 + 20) / (20 + 20) = 37 / 40 = 92.5% -> Diamond
        self.assertEqual(ov4['overall_score'], 37.0)
        self.assertEqual(ov4['overall_max'], 40.0)
        self.assertEqual(ov4['overall_percent'], 92.5)
        self.assertEqual(ov4['overall_rank'].code, 'diamond')

        # 4. ได้คะแนนพิเศษเพิ่ม +1 ในช่วงที่ 2 -> ยังถูกจำกัดไม่เกินเต็มช่วง 20.0 (รวม 37/40 = 92.5% Diamond)
        ScoreLog.objects.create(
            student=self.student, score_period=p2, points=1.0, reason='โบนัสตอบคำถาม', source_module='manual', awarded_by=self.teacher
        )
        ov5 = compute_student_rank_overview(self.student)
        self.assertEqual(ov5['overall_score'], 37.0)
        self.assertEqual(ov5['overall_percent'], 92.5)
        self.assertEqual(ov5['overall_rank'].code, 'diamond')

        # 5. ตรวจหน้าฝั่งนักเรียน (/student/scores/ และ /student/dashboard/)
        cs = Client()
        cs.force_login(self.student)
        h_scores = cs.get(reverse('core:student_scores')).content.decode('utf-8')
        self.assertIn('คะแนนใบงาน', h_scores)
        self.assertIn('คะแนนพิเศษ', h_scores)
        self.assertIn('คะแนนติดลบ', h_scores)
        self.assertIn('92.5%', h_scores)
        self.assertIn('Diamond', h_scores)

        h_dash = cs.get(reverse('core:student_dashboard')).content.decode('utf-8')
        self.assertIn('ใบงาน 18.0', h_dash)
        self.assertIn('พิเศษ', h_dash)

        # 6. ย้ายใบงาน w2 (10 คะแนน, เต็ม 15) จากช่วงที่ 1 ไปช่วงที่ 2 -> คะแนนย้ายตาม แต่เต็มช่วงคงที่และโหมดไม่เฉลี่ยจำกัดไม่เกินเต็มช่วง
        ct.post(reverse('core:teacher_scores'), {
            'action': 'assign_period_activities',
            'target_period_id': p2.id,
            'activity_ids': [str(w2.id), str(w3.id)],
        })
        ov_moved = compute_student_rank_overview(self.student)
        self.assertEqual(ov_moved['period_entries'][0]['max_score'], 20.0)
        self.assertEqual(ov_moved['period_entries'][0]['activity_pts'], 8.0)
        self.assertEqual(ov_moved['period_entries'][0]['net_pts'], 7.0)
        self.assertEqual(ov_moved['period_entries'][1]['max_score'], 20.0)
        self.assertEqual(ov_moved['period_entries'][1]['activity_pts'], 30.0)
        self.assertEqual(ov_moved['period_entries'][1]['net_pts'], 20.0)
        self.assertEqual(ov_moved['overall_score'], 27.0)
        self.assertEqual(ov_moved['overall_max'], 40.0)

    def test_algo_games_inline_word_autosave_lessons_and_reordering(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        from core.models import LessonContent, AIQuiz, LearningActivity, ScorePeriod, SystemSetting

        ct = Client()
        ct.force_login(self.teacher)
        cs = Client()
        cs.force_login(self.student)

        # 1. เมนูระบบเกม & กิจกรรมเกม มี 3 เมนูย่อยใหม่ และเข้าใช้งานได้จริงทั้งครูและนักเรียน
        h_tdash = ct.get(reverse('core:teacher_dashboard')).content.decode('utf-8')
        h_sdash = cs.get(reverse('core:student_dashboard')).content.decode('utf-8')
        for slug, label in (
            ('linear-search', 'การค้นหาข้อมูลแบบเรียงลำดับ'),
            ('binary-search', 'การค้นหาข้อมูลแบบเรียงทวิภาค'),
            ('leap-year', 'ปีอธิกสุรทิน'),
        ):
            self.assertIn(label, h_tdash)
            self.assertIn(label, h_sdash)
            rt = ct.get(reverse('core:teacher_algo_game', args=[slug]))
            self.assertEqual(rt.status_code, 200)
            self.assertIn('data-algo-lab', rt.content.decode('utf-8'))
            self.assertIn('algo_interactive_lab.js', rt.content.decode('utf-8'))
            rs = cs.get(reverse('core:student_algo_game', args=[slug]))
            self.assertEqual(rs.status_code, 200)
            self.assertIn('data-algo-lab', rs.content.decode('utf-8'))

        # ครูปิดเมนูฝั่งนักเรียนสำหรับ linear-search -> นักเรียนเข้าแล้วถูก redirect; เปิดกลับ -> เข้าได้
        ct.post(reverse('core:teacher_algo_game', args=['linear-search']), {'action': 'toggle_menu'})
        self.assertFalse(SystemSetting.get().linear_search_menu_open)
        r_blocked = cs.get(reverse('core:student_algo_game', args=['linear-search']))
        self.assertEqual(r_blocked.status_code, 302)
        ct.post(reverse('core:teacher_algo_game', args=['linear-search']), {'action': 'toggle_menu'})
        self.assertTrue(SystemSetting.get().linear_search_menu_open)

        # 2. หน้าบทเรียนแสดงบทเรียนทั้งหมด (ไม่มีหน้าต่างลอย modal) + กดเพิ่มบทเรียนแบบ Word + PDF + Auto-Save + ไม่บังคับสร้างแบบทดสอบ
        r_list = ct.get(reverse('core:teacher_lessons_quizzes'))
        self.assertEqual(r_list.status_code, 200)
        h_list = r_list.content.decode('utf-8')
        self.assertIn('บทเรียนทั้งหมด', h_list)
        self.assertNotIn('class="modal fade"', h_list)

        r_create = ct.get(reverse('core:teacher_lessons_quizzes') + '?create=1')
        self.assertEqual(r_create.status_code, 200)
        h_create = r_create.content.decode('utf-8')
        self.assertIn('id="lessonWordSurface"', h_create)
        self.assertIn('id="autosaveStatusBadge"', h_create)
        self.assertNotIn('class="modal fade"', h_create)

        pdf_file = SimpleUploadedFile('guide.pdf', b'%PDF-1.4\n1 0 obj\n<<>>\nendobj\n', content_type='application/pdf')
        r_auto1 = ct.post(reverse('core:api_lesson_autosave'), {
            'title': 'บทเรียนบันทึกอัตโนมัติ',
            'summary': 'สรุปอัตโนมัติ',
            'content_html': '<h4>หัวข้อ</h4><p>เนื้อหาแบบ Word</p>',
            'interactive_module': 'leap_year',
            'pdf_display_mode': 'embed',
            'document_pdf': pdf_file,
            'is_published': '1',
        }).json()
        self.assertTrue(r_auto1['ok'])
        lid = r_auto1['lesson_id']
        self.assertTrue(lid)

        # Auto-Save ซ้ำด้วย lesson_id เดิม ต้องอัปเดตไม่สร้างซ้ำ
        r_auto2 = ct.post(reverse('core:api_lesson_autosave'), {
            'lesson_id': str(lid),
            'title': 'บทเรียนบันทึกอัตโนมัติ v2',
            'summary': 'สรุปใหม่',
            'content_html': '<h4>หัวข้อ</h4><p>แก้ไขแล้ว</p>',
            'interactive_module': 'leap_year',
            'pdf_display_mode': 'embed',
            'is_published': '1',
        }).json()
        self.assertTrue(r_auto2['ok'])
        self.assertEqual(r_auto2['lesson_id'], lid)
        self.assertEqual(LessonContent.objects.filter(pk=lid, title='บทเรียนบันทึกอัตโนมัติ v2').count(), 1)
        created_lesson = LessonContent.objects.get(pk=lid)
        self.assertTrue(bool(created_lesson.document_pdf))
        self.assertEqual(created_lesson.quizzes.count(), 0)

        # นักเรียนดูหน้าบทเรียน: แยกหน่วยละ 1 หน้า ไม่นำมาต่อเนื่องกัน
        h_all = cs.get(reverse('core:student_lessons') + '?lesson_id=all').content.decode('utf-8')
        self.assertIn('บทเรียนบันทึกอัตโนมัติ v2', h_all)
        self.assertNotIn('data-algo-type="', h_all)

        for mod_key in ('linear_search', 'binary_search', 'leap_year', 'bubble_sort', 'selection_sort', 'insertion_sort'):
            mod_lesson = LessonContent.objects.filter(academic_year='2569', interactive_module=mod_key).first()
            self.assertIsNotNone(mod_lesson)
            h_unit = cs.get(reverse('core:student_lessons') + f'?lesson_id={mod_lesson.id}').content.decode('utf-8')
            self.assertIn(f'data-algo-type="{mod_key}"', h_unit)
            other_mods = [m for m in ('linear_search', 'binary_search', 'leap_year', 'bubble_sort', 'selection_sort', 'insertion_sort') if m != mod_key]
            for om in other_mods:
                self.assertNotIn(f'data-algo-type="{om}"', h_unit)

        r_single_no_quiz = cs.get(reverse('core:student_lessons') + f'?lesson_id={lid}')
        self.assertEqual(r_single_no_quiz.status_code, 200)
        h_single_no_quiz = r_single_no_quiz.content.decode('utf-8')
        self.assertIn('<iframe', h_single_no_quiz)
        self.assertNotIn('แบบทดสอบประจำบทเรียน', h_single_no_quiz)
        # ทดสอบสร้างแบบทดสอบเอง + แก้ไขคำถาม inline (สำหรับ Admin/ครู)
        r_mkq = ct.post(reverse('core:teacher_lessons_quizzes'), {
            'action': 'create_manual_quiz',
            'lesson_id': lid,
            'title': 'แบบทดสอบเสริมท้ายบท',
        }, follow=True)
        self.assertEqual(r_mkq.status_code, 200)
        qz = AIQuiz.objects.get(lesson=created_lesson, title='แบบทดสอบเสริมท้ายบท')
        ct.post(reverse('core:teacher_lessons_quizzes'), {
            'action': 'save_quiz_questions',
            'quiz_id': qz.id,
            'title': 'แบบทดสอบเสริมท้ายบท (อัปเดต)',
            'points_per_question': '2',
            'time_limit_minutes': '10',
            'is_active': '1',
            'q_slot': ['1'],
            'q_text_1': 'ปี ค.ศ. 2024 กุมภาพันธ์มีกี่วัน?',
            'q_a_1': '29 วัน',
            'q_b_1': '28 วัน',
            'q_c_1': '30 วัน',
            'q_d_1': '31 วัน',
            'q_ans_1': 'A',
            'q_exp_1': '2024 หาร 4 ลงตัวและหาร 100 ไม่ลงตัว',
        }, follow=True)
        qz.refresh_from_db()
        self.assertEqual(qz.title, 'แบบทดสอบเสริมท้ายบท (อัปเดต)')
        self.assertEqual(qz.questions.first().question_text, 'ปี ค.ศ. 2024 กุมภาพันธ์มีกี่วัน?')

        # 3. ทดสอบเลื่อนลำดับบทเรียนขึ้น-ลง -> unit_number (หน่วยที่ X) เปลี่ยนตามทันที (ในภาคเรียนปัจจุบัน)
        ordered_lessons = list(LessonContent.objects.filter(academic_year='2569', semester='2').order_by('unit_number', 'id'))
        self.assertGreaterEqual(len(ordered_lessons), 2)
        first_l, second_l = ordered_lessons[0], ordered_lessons[1]
        r_lmove = ct.post(reverse('core:api_lesson_reorder'), {
            'lesson_id': second_l.id,
            'direction': 'up',
        }).json()
        self.assertTrue(r_lmove['ok'])
        first_l.refresh_from_db()
        second_l.refresh_from_db()
        self.assertEqual(second_l.unit_number, 1)
        self.assertEqual(first_l.unit_number, 2)

        # 4. ทดสอบเลื่อนลำดับใบงานขึ้น-ลง -> order_no (หน่วยที่ X) เปลี่ยนตามทั้งหน้าครูและนักเรียน
        p = ScorePeriod.objects.create(name='ช่วงทดสอบลำดับ', academic_year='2569', order_no=3, max_score=20.0)
        a1 = LearningActivity.objects.create(title='ใบงานแรก', score_period=p, order_no=1, created_by=self.teacher)
        a2 = LearningActivity.objects.create(title='ใบงานสอง', score_period=p, order_no=2, created_by=self.teacher)
        r_amove = ct.post(reverse('core:api_activity_reorder'), {
            'activity_id': a2.id,
            'direction': 'up',
        }).json()
        self.assertTrue(r_amove['ok'])
        a1.refresh_from_db()
        a2.refresh_from_db()
        self.assertEqual(a2.order_no, 1)
        self.assertEqual(a1.order_no, 2)

        h_tact = ct.get(reverse('core:teacher_activities')).content.decode('utf-8')
        self.assertIn('หน่วยที่ 1', h_tact)
        self.assertIn('หน่วยที่ 2', h_tact)
        self.assertLess(h_tact.find('ใบงานสอง'), h_tact.find('ใบงานแรก'))

        h_sact = cs.get(reverse('core:student_activities') + '?activity_id=all').content.decode('utf-8')
        self.assertIn('หน่วยที่ 1', h_sact)
        self.assertLess(h_sact.find('ใบงานสอง'), h_sact.find('ใบงานแรก'))

    def test_lesson_one_page_access_tracking_impersonate_and_algo_rules(self):
        from pathlib import Path
        from core.models import LessonContent, LessonAccessLog
        from core.services import ALGO_MODULES_META, DEFAULT_UNIT1_SORTING_OVERVIEW_HTML, ensure_default_algorithm_lessons

        ensure_default_algorithm_lessons(academic_year='2569', created_by=self.teacher)
        lessons = list(LessonContent.objects.filter(academic_year='2569', is_published=True).order_by('unit_number', 'id'))
        self.assertGreaterEqual(len(lessons), 6)
        u1 = lessons[0]
        u2 = lessons[1]

        cs = Client()
        cs.force_login(self.student)

        # 1. แสดงบทเรียนแยกหน่วยละ 1 หน้า + ชื่อหน่วยไม่มีคำว่า "หน่วยที่ "
        r_u2 = cs.get(reverse('core:student_lessons') + f'?lesson_id={u2.id}')
        h_u2 = r_u2.content.decode('utf-8')
        self.assertIn(u2.title, h_u2)
        self.assertNotIn(f'หน่วยที่ {u2.unit_number}:', h_u2)
        self.assertIn(f'{u2.unit_number}: {u2.title[:15]}', h_u2)
        if u1.title != u2.title:
            self.assertNotIn(f'<h5 class="fw-bold mb-0">{u1.title}</h5>', h_u2)

        # 2. บันทึกการเข้าใช้บทเรียน (เปิด + ทดลอง animation/practice)
        log = LessonAccessLog.objects.get(student=self.student, lesson=u2)
        self.assertEqual(log.view_count, 1)
        self.assertFalse(log.has_lab_activity)

        self.assertEqual(cs.post(reverse('core:api_lesson_track', args=[u2.id]), {'action': 'anim'}).status_code, 200)
        self.assertEqual(cs.post(reverse('core:api_lesson_track', args=[u2.id]), {'action': 'practice_step'}).status_code, 200)
        self.assertEqual(cs.post(reverse('core:api_lesson_track', args=[u2.id]), {'action': 'practice_done'}).status_code, 200)
        log.refresh_from_db()
        self.assertEqual(log.lab_anim_count, 1)
        self.assertEqual(log.lab_practice_count, 1)
        self.assertEqual(log.lab_practice_done_count, 1)
        self.assertTrue(log.has_lab_activity)

        # 3. นักเรียนเข้าหน้าตรวจสอบการเข้าใช้งานไม่ได้; ครู/Admin เข้าดูรายงานได้
        self.assertEqual(cs.get(reverse('core:teacher_lesson_access')).status_code, 302)

        ct = Client()
        ct.force_login(self.teacher)
        r_rep = ct.get(reverse('core:teacher_lesson_access') + f'?room={self.student.room_code}')
        self.assertEqual(r_rep.status_code, 200)
        h_rep = r_rep.content.decode('utf-8')
        self.assertIn(self.student.get_full_name(), h_rep)
        self.assertIn('ตรวจสอบการเข้าใช้บทเรียนของนักเรียน', h_rep)

        # 4. โหมดดูมุมมองนักเรียน: ปุ่มกลับสู่บัญชีครู/ผู้ดูแล อยู่ด้านบน ก่อน email นักเรียน ใน topbar และไม่นับ view_count ของนักเรียน
        r_imp = ct.get(reverse('core:teacher_impersonate_student', args=[self.student.id]), follow=True)
        h_imp = r_imp.content.decode('utf-8')
        topbar_start = h_imp.find('<div class="topbar">')
        self.assertGreater(topbar_start, -1)
        topbar_html = h_imp[topbar_start:h_imp.find('<div class="content-area">', topbar_start)]
        btn_pos = topbar_html.find('กลับสู่บัญชีครู/ผู้ดูแล')
        email_pos = topbar_html.find(self.student.email)
        self.assertGreater(btn_pos, -1)
        self.assertGreater(email_pos, -1)
        self.assertLess(btn_pos, email_pos)

        ct.get(reverse('core:student_lessons') + f'?lesson_id={u2.id}')
        ct.post(reverse('core:api_lesson_track', args=[u2.id]), {'action': 'anim'})
        log.refresh_from_db()
        self.assertEqual(log.view_count, 1)
        self.assertEqual(log.lab_anim_count, 1)

        # 5. เนื้อหาบทเรียนละเอียดขึ้น เน้นกระบวนการ ไม่มีโค้ด + กฎ index 1, selection N รอบ, bubble N รอบ + ผังงานปีอธิกสุรทิน
        self.assertGreater(len(DEFAULT_UNIT1_SORTING_OVERVIEW_HTML), 700)
        self.assertIn('index เริ่มต้นที่ 1', DEFAULT_UNIT1_SORTING_OVERVIEW_HTML)
        by_key = {m['key']: m['default_lesson_html'] for m in ALGO_MODULES_META}
        all_lesson_htmls = [DEFAULT_UNIT1_SORTING_OVERVIEW_HTML] + list(by_key.values())
        for html in all_lesson_htmls:
            self.assertGreater(len(html), 700, 'lesson content should be detailed')
            for forbidden in ('<pre>', '<code>', 'FOR ', 'WHILE ', 'RETURN '):
                self.assertNotIn(forbidden, html)
        self.assertIn('index 1', by_key['linear_search'])
        self.assertIn('left (L) = 1', by_key['binary_search'])
        self.assertIn('right (R)', by_key['binary_search'])
        self.assertIn('ยังไม่เรียงลำดับ', by_key['binary_search'])
        self.assertIn('ปัดทศนิยมขึ้น', by_key['binary_search'])
        self.assertIn('ปัดทศนิยมลง', by_key['binary_search'])
        self.assertIn('(L+R)/2', by_key['binary_search'])
        self.assertIn('ตารางลำดับที่', by_key['binary_search'])
        self.assertIn('ครบ N รอบ', by_key['bubble_sort'])
        self.assertIn('สลับกับตัวลำดับที่ 1', by_key['selection_sort'])
        self.assertIn('<svg', by_key['leap_year'])
        self.assertIn('เป็นปี พ.ศ. หรือ ค.ศ.', by_key['leap_year'])
        self.assertIn('หารด้วย 4', by_key['leap_year'])
        self.assertIn('หารด้วย 100', by_key['leap_year'])
        self.assertIn('หารด้วย 400', by_key['leap_year'])

        js_text = Path('static/js/algo_interactive_lab.js').read_text(encoding='utf-8')
        self.assertIn('[${idx + 1}]', js_text)
        self.assertIn('for (let p = 1; p <= n; p++)', js_text)
        self.assertNotIn('if (!swappedInPass) break;', js_text)
        self.assertIn('for (let i0 = 0; i0 < n; i0++)', js_text)
        self.assertIn('trackAnimOnce()', js_text)
        for token in ('Math.ceil', 'Math.floor', 'midRound', 'isUnsortedIntro', 'ปัดทศนิยมขึ้น', 'ปัดทศนิยมลง', 'ตารางลำดับที่'):
            self.assertIn(token, js_text)

    def test_period2_interactive_worksheets_all_six_types(self):
        from core.models import ScorePeriod, LearningActivity, ActivityInteractiveState, ActivitySubmission
        from core.services import (
            build_sorting_steps,
            compute_binary_search_trace_1based,
            compute_leap_year_solution,
            ensure_period2_interactive_worksheets,
        )

        ScorePeriod.objects.get_or_create(
            academic_year='2569',
            order_no=2,
            defaults={'name': 'ช่วงคะแนนที่ 2 (หลังกลางภาค)', 'max_score': 20.0},
        )
        ensure_period2_interactive_worksheets(academic_year='2569', created_by=self.teacher)
        p2 = ScorePeriod.objects.filter(academic_year='2569', order_no=2).first()
        ws_acts = list(
            LearningActivity.objects.filter(academic_year='2569', score_period=p2)
            .exclude(interactive_worksheet='')
            .order_by('order_no', 'id')
        )
        self.assertEqual(len(ws_acts), 6)
        by_type = {a.interactive_worksheet: a for a in ws_acts}

        cs = Client()
        cs.force_login(self.student)

        # 1. Sorting 3 แบบ (Bubble, Selection, Insertion): 8 ตัว, 8 รอบ, 2 ข้อ (น้อย->มาก และ มาก->น้อย)
        for ws_key in ('sorting_bubble', 'sorting_selection', 'sorting_insertion'):
            act = by_type[ws_key]
            st_url = reverse('core:api_activity_ws_state', args=[act.id])
            sub_url = reverse('core:api_activity_ws_submit', args=[act.id])

            ch = cs.get(st_url).json()['challenge']
            self.assertEqual(len(ch['questions']), 2)
            self.assertEqual(ch['questions'][0]['direction'], 'asc')
            self.assertEqual(ch['questions'][1]['direction'], 'desc')
            for q in ch['questions']:
                self.assertEqual(len(q['numbers']), 8)
                self.assertEqual(len(set(q['numbers'])), 8)
                self.assertEqual(q['rounds'], 8)

            # ส่งไม่ครบ -> HTTP 400 และโจทย์ไม่เปลี่ยน
            r_inc = cs.post(
                sub_url,
                data=json.dumps({'answers': {'q1': [[1] * 8] * 8, 'q2': [[None] * 8] * 8}}),
                content_type='application/json',
            )
            self.assertEqual(r_inc.status_code, 400)
            self.assertTrue(r_inc.json()['incomplete'])

            # ส่งครบแต่ผิด -> reset=True และสุ่มเลขใหม่ทั้ง 2 ข้อ + ยังไม่สร้าง ActivitySubmission
            old_q1 = list(ch['questions'][0]['numbers'])
            old_q2 = list(ch['questions'][1]['numbers'])
            r_wrong = cs.post(
                sub_url,
                data=json.dumps({'answers': {'q1': [[1] * 8] * 8, 'q2': [[1] * 8] * 8}}),
                content_type='application/json',
            ).json()
            self.assertFalse(r_wrong['passed'])
            self.assertTrue(r_wrong['reset'])
            self.assertFalse(ActivitySubmission.objects.filter(activity=act, student=self.student).exists())
            new_ch = r_wrong['challenge']
            self.assertNotEqual((old_q1, old_q2), (new_ch['questions'][0]['numbers'], new_ch['questions'][1]['numbers']))

            # ส่งถูกครบทั้ง 8 รอบ ทั้ง 2 ข้อ -> ผ่านและบันทึกส่งงาน
            good_ans = {
                q['id']: build_sorting_steps(q['numbers'], q['mode'])
                for q in new_ch['questions']
            }
            r_ok = cs.post(
                sub_url,
                data=json.dumps({'answers': good_ans}),
                content_type='application/json',
            ).json()
            self.assertTrue(r_ok['passed'])
            self.assertTrue(ActivitySubmission.objects.filter(activity=act, student=self.student).exists())
            st_obj = ActivityInteractiveState.objects.get(activity=act, student=self.student)
            self.assertTrue(st_obj.is_passed)
            self.assertGreaterEqual(st_obj.wrong_count, 1)

        # 2. ปีอธิกสุรทิน: พ.ศ. 2 ข้อ + ค.ศ. 2 ข้อ + เหตุผล
        act_ly = by_type['leap_year']
        ch_ly = cs.get(reverse('core:api_activity_ws_state', args=[act_ly.id])).json()['challenge']
        self.assertEqual(sum(1 for q in ch_ly['questions'] if q['era'] == 'BE'), 2)
        self.assertEqual(sum(1 for q in ch_ly['questions'] if q['era'] == 'CE'), 2)
        self.assertEqual(len(ch_ly['reason_choices']), 4)

        wrong_ly = {}
        for q in ch_ly['questions']:
            _, is_l, r_code = compute_leap_year_solution(q['era'], q['display_year'])
            bad_reason = 'div_400' if r_code != 'div_400' else 'not_div_4'
            wrong_ly[q['id']] = {'is_leap': 'yes' if is_l else 'no', 'reason': bad_reason}
        r_ly_bad = cs.post(
            reverse('core:api_activity_ws_submit', args=[act_ly.id]),
            data=json.dumps({'answers': wrong_ly}),
            content_type='application/json',
        ).json()
        self.assertTrue(r_ly_bad['reset'])
        ch_ly2 = r_ly_bad['challenge']

        good_ly = {}
        for q in ch_ly2['questions']:
            _, is_l, r_code = compute_leap_year_solution(q['era'], q['display_year'])
            good_ly[q['id']] = {'is_leap': 'yes' if is_l else 'no', 'reason': r_code}
        r_ly_ok = cs.post(
            reverse('core:api_activity_ws_submit', args=[act_ly.id]),
            data=json.dumps({'answers': good_ly}),
            content_type='application/json',
        ).json()
        self.assertTrue(r_ly_ok['passed'])
        self.assertTrue(ActivitySubmission.objects.filter(activity=act_ly, student=self.student).exists())

        # 3. ค้นหาแบบเรียงลำดับ: 12 ข้อมูล, 8 ข้อ (มีทั้งพบและไม่พบ)
        act_ls = by_type['linear_search']
        ch_ls = cs.get(reverse('core:api_activity_ws_state', args=[act_ls.id])).json()['challenge']
        self.assertEqual(len(ch_ls['numbers']), 12)
        self.assertEqual(len(ch_ls['questions']), 8)
        self.assertTrue(any(q['target'] not in ch_ls['numbers'] for q in ch_ls['questions']))

        bad_ls = {q['id']: {'status': 'not_found', 'found_idx': None, 'comparisons': 1} for q in ch_ls['questions']}
        r_ls_bad = cs.post(
            reverse('core:api_activity_ws_submit', args=[act_ls.id]),
            data=json.dumps({'answers': bad_ls}),
            content_type='application/json',
        ).json()
        self.assertTrue(r_ls_bad['reset'])
        ch_ls2 = r_ls_bad['challenge']

        good_ls = {}
        for q in ch_ls2['questions']:
            if q['target'] in ch_ls2['numbers']:
                idx1 = ch_ls2['numbers'].index(q['target']) + 1
                good_ls[q['id']] = {'status': 'found', 'found_idx': idx1, 'comparisons': idx1}
            else:
                good_ls[q['id']] = {'status': 'not_found', 'found_idx': None, 'comparisons': 12}
        r_ls_ok = cs.post(
            reverse('core:api_activity_ws_submit', args=[act_ls.id]),
            data=json.dumps({'answers': good_ls}),
            content_type='application/json',
        ).json()
        self.assertTrue(r_ls_ok['passed'])
        self.assertTrue(ActivitySubmission.objects.filter(activity=act_ls, student=self.student).exists())

        # 4. ค้นหาแบบเรียงทวิภาค: 12 ข้อมูล, 2 ข้อ (พบ 1 ข้อ + ไม่พบ 1 ข้อ, ปัดทศนิยมขึ้น, left/right)
        act_bs = by_type['binary_search']
        ch_bs = cs.get(reverse('core:api_activity_ws_state', args=[act_bs.id])).json()['challenge']
        self.assertEqual(ch_bs.get('round_mode'), 'ceil')
        self.assertEqual(len(ch_bs['questions']), 2)
        for q in ch_bs['questions']:
            self.assertEqual(len(q['numbers']), 12)
            self.assertEqual(q['numbers'], sorted(q['numbers']))
        found_flags = [q['target'] in q['numbers'] for q in ch_bs['questions']]
        self.assertEqual(sorted(found_flags), [False, True])

        bad_bs = {
            q['id']: {
                'rounds': [{'left': 1, 'right': 12, 'mid': 6, 'mid_val': 1, 'action': 'left'} for _ in range(q['round_count'])],
                'status': 'not_found',
                'found_idx': None,
            }
            for q in ch_bs['questions']
        }
        r_bs_bad = cs.post(
            reverse('core:api_activity_ws_submit', args=[act_bs.id]),
            data=json.dumps({'answers': bad_bs}),
            content_type='application/json',
        ).json()
        self.assertTrue(r_bs_bad['reset'])
        ch_bs2 = r_bs_bad['challenge']

        good_bs = {}
        for q in ch_bs2['questions']:
            tr = compute_binary_search_trace_1based(q['numbers'], q['target'], round_mode='ceil')
            good_bs[q['id']] = {
                'rounds': tr['rounds'],
                'status': 'found' if tr['found'] else 'not_found',
                'found_idx': tr['found_idx'],
            }
        r_bs_ok = cs.post(
            reverse('core:api_activity_ws_submit', args=[act_bs.id]),
            data=json.dumps({'answers': good_bs}),
            content_type='application/json',
        ).json()
        self.assertTrue(r_bs_ok['passed'])
        self.assertTrue(ActivitySubmission.objects.filter(activity=act_bs, student=self.student).exists())

        # 5. หน้ากิจกรรมนักเรียน & หน้าตรวจงานครูแสดงผลครบถ้วน
        r_sact = cs.get(reverse('core:student_activities') + f'?activity_id={act_bs.id}')
        self.assertEqual(r_sact.status_code, 200)
        h_sact = r_sact.content.decode('utf-8')
        self.assertIn('interactive_worksheets.js', h_sact)
        self.assertIn('ใบงานที่ 1: การเรียงลำดับแบบฟอง', h_sact)

        ct = Client()
        ct.force_login(self.teacher)
        r_tsub = ct.get(reverse('core:teacher_submissions') + f'?activity_id={act_bs.id}&room={self.student.room_code}')
        self.assertEqual(r_tsub.status_code, 200)
        self.assertIn(self.student.get_full_name(), r_tsub.content.decode('utf-8'))

    def test_student_activities_one_page_by_period_year_mgmt_bulk_delete_copy_and_oonsura_admin(self):
        from core.models import AcademicYear, LearningActivity, LessonContent, ScorePeriod, User
        from core.services import create_new_academic_year, seed_initial_comsc4_data

        # 1. admin login ด้วยอีเมล oonsura@debsirin.ac.th (ทั้ง password และ Google OAuth)
        seed_initial_comsc4_data()
        admin_u = User.objects.get(username='admin')
        self.assertEqual(admin_u.email, 'oonsura@debsirin.ac.th')
        self.assertTrue(admin_u.allow_google_oauth)

        c_admin = Client()
        r_login = c_admin.post(reverse('core:login'), {
            'username': 'oonsura@debsirin.ac.th',
            'password': '1234',
        })
        self.assertEqual(r_login.status_code, 302)
        self.assertEqual(c_admin.session.get('_auth_user_id'), str(admin_u.id))

        c_oauth = Client()
        r_oauth = _perform_mock_google_oauth(c_oauth, 'oonsura@debsirin.ac.th', follow=False)
        self.assertEqual(r_oauth.status_code, 302)
        self.assertEqual(c_oauth.session.get('_auth_user_id'), str(admin_u.id))

        # 2. หน้าใบงานนักเรียนแยกเป็นหน้าตามช่วงคะแนน (ScorePeriod) และเมนูซ้ายจัดกลุ่มตามช่วงคะแนน
        p1 = ScorePeriod.objects.create(name='ช่วงคะแนนที่ 1 พื้นฐาน', academic_year='2569', order_no=1, max_score=20)
        p2 = ScorePeriod.objects.create(name='ช่วงคะแนนที่ 2 อัลกอริทึม', academic_year='2569', order_no=2, max_score=30)
        a1 = LearningActivity.objects.create(
            title='ใบงานช่วง1_ก', academic_year='2569', score_period=p1, order_no=1,
            activity_type=LearningActivity.TYPE_QA, created_by=self.teacher,
        )
        a2 = LearningActivity.objects.create(
            title='ใบงานช่วง2_ข', academic_year='2569', score_period=p2, order_no=1,
            activity_type=LearningActivity.TYPE_QA, created_by=self.teacher,
        )
        cs = Client()
        cs.force_login(self.student)
        # หน้าภาพรวม
        r_ov = cs.get(reverse('core:student_activities'))
        h_ov = r_ov.content.decode('utf-8')
        self.assertIn('ช่วงคะแนนที่ 1 พื้นฐาน', h_ov)
        self.assertIn('ช่วงคะแนนที่ 2 อัลกอริทึม', h_ov)
        self.assertIn('ใบงานช่วง1_ก', h_ov)
        self.assertIn('ใบงานช่วง2_ข', h_ov)
        self.assertIn('studentActivitiesNav', h_ov)
        # เปิดหน้าเดียวของ a1 -> ไม่แสดงฟอร์ม/เนื้อหา a2 เป็นหน้าเดียวกัน
        r_p1 = cs.get(reverse('core:student_activities') + f'?activity_id={a1.id}')
        self.assertEqual(r_p1.status_code, 200)
        self.assertEqual(r_p1.context['current_activity'].id, a1.id)
        self.assertEqual(r_p1.context['next_activity'].id, a2.id)
        # กรองตามช่วงคะแนน p2
        r_pf = cs.get(reverse('core:student_activities') + f'?period_id={p2.id}')
        self.assertEqual(r_pf.status_code, 200)
        self.assertEqual(len(r_pf.context['visible_period_groups']), 1)
        self.assertEqual(r_pf.context['visible_period_groups'][0]['period'].id, p2.id)

        # สร้างบทเรียนในปี 2569 สำหรับทดสอบคัดลอก
        old_lesson = LessonContent.objects.create(
            academic_year='2569', unit_number=99, title='บทเรียนพิเศษจาก2569',
            summary='สรุป', content_html='<p>เนื้อหา2569</p>', is_published=True, created_by=self.teacher,
        )

        # 3. ขึ้นปีการศึกษาใหม่ 2570 -> นักเรียนปีเก่าต้องไม่ตามมา (ต้องนำเข้าใหม่)
        ay_2570 = create_new_academic_year('2570', source_year='2569', title='ปีการศึกษา 2570 ทดสอบ', created_by=admin_u)
        self.assertEqual(ay_2570.year, '2570')
        self.assertTrue(ay_2570.is_current)
        self.student.refresh_from_db()
        self.assertEqual(self.student.academic_year, '2569')
        self.assertFalse(self.student.is_active)

        # สร้างนักเรียนใหม่สำหรับปี 2570
        cls01 = self.student.classroom
        st_new_1 = User.objects.create_user(
            username='s70001', student_id='70001', role='student', room_code='01',
            classroom=cls01, academic_year='2570', first_name='ใหม่1', last_name='ทดสอบ',
            class_number=1, is_active=True,
        )
        st_new_2 = User.objects.create_user(
            username='s70002', student_id='70002', role='student', room_code='01',
            classroom=cls01, academic_year='2570', first_name='ใหม่2', last_name='ทดสอบ',
            class_number=2, is_active=True,
        )
        st_new_3 = User.objects.create_user(
            username='s70003', student_id='70003', role='student', room_code='01',
            classroom=cls01, academic_year='2570', first_name='ใหม่3', last_name='ทดสอบ',
            class_number=3, is_active=True,
        )

        # 4. ดูและแก้ไขนักเรียนปี 2569 จากปี 2570
        ct = Client()
        ct.force_login(admin_u)
        r_st_old = ct.get(reverse('core:teacher_students') + '?year=2569&room=all')
        self.assertEqual(r_st_old.status_code, 200)
        self.assertContains(r_st_old, self.student.student_id)
        self.assertNotContains(r_st_old, '70001')

        r_edit_old = ct.post(reverse('core:teacher_student_edit', args=[self.student.id]), {
            'action': 'save_profile',
            'title_prefix': 'นาย',
            'first_name': 'อัปเดตปีเก่า',
            'last_name': 'สำเร็จ',
            'room_code': '01',
            'class_number': 5,
            'group_name': 'กลุ่ม A',
        })
        self.assertEqual(r_edit_old.status_code, 302)
        self.student.refresh_from_db()
        self.assertEqual(self.student.first_name, 'อัปเดตปีเก่า')

        # 5. ลบนักเรียนแบบเลือกหลายคน + ลบทั้งหมด (ต้องใส่รหัสผ่านถูกต้อง)
        r_del_bad = ct.post(reverse('core:teacher_students'), {
            'action': 'delete_selected_students',
            'year': '2570',
            'room': 'all',
            'student_ids': [st_new_1.id, st_new_2.id],
            'confirm_password': 'WRONG_PASSWORD',
        })
        self.assertEqual(r_del_bad.status_code, 302)
        self.assertTrue(User.objects.filter(pk__in=[st_new_1.id, st_new_2.id]).exists())

        r_del_sel = ct.post(reverse('core:teacher_students'), {
            'action': 'delete_selected_students',
            'year': '2570',
            'room': 'all',
            'student_ids': [st_new_1.id, st_new_2.id],
            'confirm_password': '1234',
        })
        self.assertEqual(r_del_sel.status_code, 302)
        self.assertFalse(User.objects.filter(pk=st_new_1.id).exists())
        self.assertFalse(User.objects.filter(pk=st_new_2.id).exists())
        self.assertTrue(User.objects.filter(pk=st_new_3.id).exists())

        r_del_all = ct.post(reverse('core:teacher_students'), {
            'action': 'delete_all_students',
            'year': '2570',
            'room': 'all',
            'confirm_password': '1234',
        })
        self.assertEqual(r_del_all.status_code, 302)
        self.assertEqual(User.objects.filter(role='student', academic_year='2570').count(), 0)

        # 6. คัดลอกบทเรียนและกิจกรรมที่เลือกจากปี 2569 เข้าสู่ปี 2570
        r_copy_l = ct.post(reverse('core:teacher_lessons_quizzes'), {
            'action': 'copy_lessons_from_year',
            'source_year': '2569',
            'lesson_ids': [old_lesson.id],
        })
        self.assertEqual(r_copy_l.status_code, 302)
        self.assertTrue(LessonContent.objects.filter(academic_year='2570', title='บทเรียนพิเศษจาก2569').exists())

        r_copy_a = ct.post(reverse('core:teacher_activities'), {
            'action': 'copy_activities_from_year',
            'source_year': '2569',
            'activity_ids': [a1.id],
        })
        self.assertEqual(r_copy_a.status_code, 302)
        self.assertTrue(LearningActivity.objects.filter(academic_year='2570', title='ใบงานช่วง1_ก').exists())

        # 7. แก้ไขข้อมูลปีการศึกษา 2569 และลบปีการศึกษา 2569 ด้วยรหัสผ่าน
        r_edit_yr = ct.post(reverse('core:admin_data_files'), {
            'action': 'edit_academic_year',
            'target_year': '2569',
            'new_title': 'ปีการศึกษา 2569 ปรับปรุงแล้ว',
            'new_year_code': '2569',
        })
        self.assertEqual(r_edit_yr.status_code, 302)
        self.assertEqual(AcademicYear.objects.get(year='2569').title, 'ปีการศึกษา 2569 ปรับปรุงแล้ว')

        r_del_yr_bad = ct.post(reverse('core:admin_data_files'), {
            'action': 'delete_year_data',
            'target_year': '2569',
            'confirm_delete_year': '1',
            'admin_password': 'WRONG_PASSWORD',
        })
        self.assertEqual(r_del_yr_bad.status_code, 302)
        self.assertTrue(AcademicYear.objects.filter(year='2569').exists())

        r_del_yr = ct.post(reverse('core:admin_data_files'), {
            'action': 'delete_year_data',
            'target_year': '2569',
            'confirm_delete_year': '1',
            'admin_password': '1234',
        })
        self.assertEqual(r_del_yr.status_code, 302)
        self.assertEqual(User.objects.filter(role='student', academic_year='2569').count(), 0)
        self.assertFalse(AcademicYear.objects.filter(year='2569').exists())

    def test_real_google_oauth_security_blocks_spoofing_and_handles_csrf_gracefully(self):
        from core.models import SystemSetting, User
        from core.services import seed_initial_comsc4_data

        seed_initial_comsc4_data()
        admin_u = User.objects.get(username='admin')
        stu_email = f's{self.student.student_id}@debsirin.ac.th'

        # 1. เมื่อยังไม่ได้ตั้งค่า Google OAuth Client ID/Secret -> ปุ่ม Google Login ปิดใช้งานและห้ามล็อกอินด้วยการส่งอีเมลตรง
        s = SystemSetting.get()
        s.google_client_id = ''
        s.google_client_secret = ''
        s.save()

        c = Client()
        r_login_get = c.get(reverse('core:login'))
        self.assertEqual(r_login_get.status_code, 200)
        self.assertIn('no-store', r_login_get.headers.get('Cache-Control', ''))
        h_login = r_login_get.content.decode('utf-8')
        self.assertNotIn('name="google_email"', h_login)
        self.assertIn('ยังไม่ได้ตั้งค่า Google OAuth', h_login)

        r_spoof_admin = c.post(reverse('core:google_oauth_login'), {'google_email': 'oonsura@debsirin.ac.th'})
        self.assertRedirects(r_spoof_admin, reverse('core:login'))
        self.assertNotIn('_auth_user_id', c.session)

        r_spoof_stu = c.post(reverse('core:google_oauth_login'), {'google_email': stu_email})
        self.assertRedirects(r_spoof_stu, reverse('core:login'))
        self.assertNotIn('_auth_user_id', c.session)

        # 2. เมื่อตั้งค่า OAuth แล้ว การยิง POST/GET ไปที่ google_oauth_login ต้อง redirect ไป Google เท่านั้น ไม่ล็อกอินตรง
        s.google_client_id = 'real-client-id.apps.googleusercontent.com'
        s.google_client_secret = 'real-client-secret'
        s.save()

        r_start = c.post(reverse('core:google_oauth_login'), {'google_email': 'oonsura@debsirin.ac.th'})
        self.assertEqual(r_start.status_code, 302)
        self.assertTrue(r_start['Location'].startswith('https://accounts.google.com/o/oauth2/v2/auth?'))
        self.assertNotIn('_auth_user_id', c.session)

        # 3. Callback ที่ state ผิด/ไม่มี -> ปฏิเสธทั้งหมด
        r_bad_state = c.get(reverse('core:google_oauth_callback'), {'code': 'x', 'state': 'INVALID_STATE'})
        self.assertRedirects(r_bad_state, reverse('core:login'))
        self.assertNotIn('_auth_user_id', c.session)

        # 4. Callback ที่ email_verified=False หรือโดเมนไม่ใช่ debsirin.ac.th หรือ hd ไม่ตรง -> ปฏิเสธ
        c_unv = Client()
        r_unv = _perform_mock_google_oauth(c_unv, 'oonsura@debsirin.ac.th', email_verified=False)
        self.assertRedirects(r_unv, reverse('core:login'))
        self.assertNotIn('_auth_user_id', c_unv.session)

        c_bad_hd = Client()
        r_bad_hd = _perform_mock_google_oauth(c_bad_hd, 'oonsura@debsirin.ac.th', hd='evil.com')
        self.assertRedirects(r_bad_hd, reverse('core:login'))
        self.assertNotIn('_auth_user_id', c_bad_hd.session)

        c_unknown = Client()
        r_unknown = _perform_mock_google_oauth(c_unknown, 'stranger@debsirin.ac.th', hd='debsirin.ac.th')
        self.assertRedirects(r_unknown, reverse('core:login'))
        self.assertNotIn('_auth_user_id', c_unknown.session)

        # 5. ยืนยันตัวตนกับ Google ผ่าน -> Admin และนักเรียนเข้าได้ และถ้า admin ปิด allow_google_oauth ก็ต้องห้ามเข้า
        c_stu = Client()
        r_stu_ok = _perform_mock_google_oauth(c_stu, stu_email)
        self.assertEqual(r_stu_ok.status_code, 302)
        self.assertEqual(c_stu.session.get('_auth_user_id'), str(self.student.id))

        admin_u.allow_google_oauth = False
        admin_u.save(update_fields=['allow_google_oauth'])
        c_adm_blocked = Client()
        _perform_mock_google_oauth(c_adm_blocked, 'oonsura@debsirin.ac.th')
        self.assertNotIn('_auth_user_id', c_adm_blocked.session)

        admin_u.allow_google_oauth = True
        admin_u.save(update_fields=['allow_google_oauth'])
        c_adm_ok = Client()
        _perform_mock_google_oauth(c_adm_ok, 'oonsura@debsirin.ac.th')
        self.assertEqual(c_adm_ok.session.get('_auth_user_id'), str(admin_u.id))

        # 6. ทดสอบ CSRF failure บนหน้า login และหน้าอื่นๆ ด้วย enforce_csrf_checks=True
        csrf_client = Client(enforce_csrf_checks=True)
        r_csrf_login = csrf_client.post(reverse('core:login'), {
            'csrfmiddlewaretoken': 'EXPIRED_OR_INVALID_TOKEN',
            'login_mode': 'staff',
            'username': 'admin',
            'password': '1234',
        })
        self.assertRedirects(r_csrf_login, reverse('core:login'))

        csrf_client.force_login(self.teacher)
        r_csrf_other = csrf_client.post(reverse('core:teacher_scores'), {
            'csrfmiddlewaretoken': 'EXPIRED_OR_INVALID_TOKEN',
        })
        self.assertEqual(r_csrf_other.status_code, 403)
        self.assertIn('หน้าฟอร์มหมดอายุ', r_csrf_other.content.decode('utf-8'))

    def test_semester1_clang_youtube_lessons_room_restriction_and_settings_order(self):
        from core.models import Classroom, LearningActivity, LessonContent, SystemSetting, User
        from core.services import DEFAULT_CLANG_LESSONS_META, seed_initial_comsc4_data

        seed_initial_comsc4_data()
        admin_u = User.objects.get(username='admin')
        room02, _ = Classroom.objects.get_or_create(code='02', defaults={'name': 'ม.4/2', 'grade_level': 4})
        st_r02 = User.objects.create_user(
            username='s90002', student_id='90002', role=User.ROLE_STUDENT,
            room_code='02', classroom=room02, academic_year='2569',
            first_name='ห้องสอง', last_name='ทดสอบ', class_number=2,
            allow_password_login=True, allow_google_oauth=True, is_active=True,
        )
        st_r02.set_password('1234')
        st_r02.save()

        # สร้างบทเรียนและใบงานของภาคเรียนที่ 2 (COMSC4) เพื่อตรวจว่าไม่ปนกับภาคเรียนที่ 1
        LearningActivity.objects.create(
            title='ใบงานเฉพาะภาค2_COMSC4', academic_year='2569', semester='2',
            activity_type=LearningActivity.TYPE_QA, created_by=self.teacher,
        )

        ca = Client()
        ca.force_login(admin_u)

        # 1. เมนูข้าง: "ตั้งค่าทั่วไป" ต้องอยู่ก่อน "ระบบคะแนน & กฎคะแนน", ไม่มีเมนู "การทำงาน", และ "สรุปแบบประเมิน" อยู่ในเมนู "ห้องของฉัน"
        r_set = ca.get(reverse('core:admin_oauth_settings'))
        self.assertEqual(r_set.status_code, 200)
        h_set = r_set.content.decode('utf-8')
        self.assertNotIn('id="teacherWorkNav"', h_set)
        self.assertIn('สรุปแบบประเมิน', h_set)
        hr_nav_start = h_set.index('id="teacherHomeroomNav"')
        hr_nav_end = h_set.index('</div>', hr_nav_start)
        self.assertIn('สรุปแบบประเมิน', h_set[hr_nav_start:hr_nav_end])
        self.assertLess(h_set.find('id="teacherSettingsNav"'), hr_nav_start)
        self.assertLess(h_set.find('ตั้งค่าทั่วไป'), h_set.find('ระบบคะแนน &amp; กฎคะแนน'))
        self.assertIn('1. ปีการศึกษา ภาคเรียน (COMSC4 DEBSIRIN)', h_set)

        # 2. สลับเป็นภาคเรียนที่ 1 (CLANG) และจำกัดให้เฉพาะห้อง 01 เข้าใช้งานได้
        r_save = ca.post(reverse('core:admin_oauth_settings'), {
            'action': 'save_all',
            'site_title': 'COMSC4 DEBSIRIN',
            'site_subtitle': 'ระบบจัดการการเรียนการสอนวิทยาการคำนวณ โรงเรียนเทพศิรินทร์',
            'allowed_oauth_domain': 'debsirin.ac.th',
            'current_academic_year': '2569',
            'semester_config_present': '1',
            'current_semester': '1',
            'semester1_rooms': [self.room.code],
            'semester2_rooms': [],
        })
        self.assertEqual(r_save.status_code, 302)
        s = SystemSetting.get()
        self.assertEqual(s.current_semester, '1')
        self.assertEqual(s.get_semester_rooms('1'), [self.room.code])
        self.assertEqual(s.get_effective_site_title(), 'COMSC4 DEBSIRIN')
        self.assertEqual(s.get_effective_site_subtitle(), 'ระบบจัดการการเรียนการสอนวิทยาการคำนวณ โรงเรียนเทพศิรินทร์')

        # 3. ตรวจว่าสร้างบทเรียนภาษาซี (CLANG) ครบทั้ง 18 บทพร้อม YouTube URL แล้ว และไม่ดึงใบงานของภาค 2 มาปน
        clang_lessons = list(LessonContent.objects.filter(academic_year='2569', semester='1').order_by('unit_number', 'id'))
        self.assertEqual(len(clang_lessons), len(DEFAULT_CLANG_LESSONS_META))
        self.assertEqual(clang_lessons[0].title, '100 ภาษาคอมพิวเตอร์')
        self.assertIn('https://www.youtube.com/embed/ZsUw-7bJFzI', clang_lessons[0].youtube_embed_url)
        self.assertEqual(clang_lessons[-1].title, '531 nested statement')
        self.assertIn('https://www.youtube.com/embed/0ttfo6kfKjI', clang_lessons[-1].youtube_embed_url)

        # 4. นักเรียนห้อง 01 เข้าใช้งานภาคเรียนที่ 1 ได้, เห็นหัวข้อ CLANG, เห็นวิดีโอ YouTube embed และไม่เห็นใบงานภาค 2
        cs1 = Client()
        r_ok1 = _perform_mock_google_oauth(cs1, f's{self.student.student_id}@debsirin.ac.th', follow=True)
        self.assertEqual(r_ok1.status_code, 200)
        self.assertEqual(int(cs1.session.get('_auth_user_id', 0)), self.student.id)

        r_less = cs1.get(reverse('core:student_lessons'))
        h_less = r_less.content.decode('utf-8')
        self.assertIn('COMSC4 DEBSIRIN', h_less)
        self.assertIn('100 ภาษาคอมพิวเตอร์', h_less)
        self.assertIn('https://www.youtube.com/embed/ZsUw-7bJFzI', h_less)

        r_sact = cs1.get(reverse('core:student_activities'))
        self.assertNotIn('ใบงานเฉพาะภาค2_COMSC4', r_sact.content.decode('utf-8'))

        # 5. นักเรียนห้อง 02 (ไม่ได้รับอนุญาตในภาค 1) ต้องเข้าสู่ระบบไม่ได้ทั้งรหัสผ่านและ Google OAuth
        cs2_pwd = Client()
        r_blk_pwd = cs2_pwd.post(reverse('core:login'), {'username': st_r02.username, 'password': '1234'})
        self.assertEqual(r_blk_pwd.status_code, 302)
        self.assertNotIn('_auth_user_id', cs2_pwd.session)

        cs2_oauth = Client()
        _perform_mock_google_oauth(cs2_oauth, 's90002@debsirin.ac.th', follow=False)
        self.assertNotIn('_auth_user_id', cs2_oauth.session)

        # 6. สลับกลับมาภาคเรียนที่ 2 (COMSC4) -> ใบงานเดิมกลับมาครบ และห้อง 02 เข้าได้ตามปกติ
        ca.post(reverse('core:admin_oauth_settings'), {
            'action': 'save_all',
            'site_title': 'COMSC4 DEBSIRIN',
            'allowed_oauth_domain': 'debsirin.ac.th',
            'current_academic_year': '2569',
            'semester_config_present': '1',
            'current_semester': '2',
            'semester1_rooms': [self.room.code],
            'semester2_rooms': [],
        })
        cs2_ok = Client()
        _perform_mock_google_oauth(cs2_ok, 's90002@debsirin.ac.th', follow=False)
        self.assertEqual(int(cs2_ok.session.get('_auth_user_id', 0)), st_r02.id)

        r_sact_s2 = cs1.get(reverse('core:student_activities'))
        self.assertIn('ใบงานเฉพาะภาค2_COMSC4', r_sact_s2.content.decode('utf-8'))

    def test_vote_summary_builder_google_sheet_db_matching_and_word_pdf_export(self):
        import zipfile
        from docx import Document
        from core.models import Classroom, User, VoteSummaryReport

        room02, _ = Classroom.objects.get_or_create(code='02', defaults={'name': 'ม.4/2', 'grade_level': 4})
        st_r01_b = User.objects.create_user(
            username='s88002', student_id='88002', role=User.ROLE_STUDENT,
            room_code='01', classroom=self.student.classroom, academic_year='2569',
            first_name='ห้องหนึ่ง', last_name='ยังไม่โหวต', class_number=2, is_active=True,
        )
        st_r02 = User.objects.create_user(
            username='s88003', student_id='88003', role=User.ROLE_STUDENT,
            room_code='02', classroom=room02, academic_year='2569',
            first_name='ห้องสอง', last_name='โหวตแล้ว', class_number=1, is_active=True,
        )

        # สร้างภาพหน้าปกจำลอง 3 ภาพ + โลโก้
        def _mk_png(color, name):
            im = Image.new('RGB', (400, 260), color=color)
            buf = io.BytesIO()
            im.save(buf, format='PNG')
            return SimpleUploadedFile(name, buf.getvalue(), content_type='image/png')

        csv_text = (
            'Timestamp,เลขประจำตัว,ห้องเรียน,เลขที่,สถานะผู้ประเมิน,'
            '1. วัน เวลาที่จัดโครงการ,2. คณะครูผู้ดูแล,'
            '3. กิจกรรมที่ประทับใจ (เลือกได้มากกว่า 1 รายการ),ข้อเสนอแนะเพิ่มเติม\n'
            f'2026-12-09 09:00,{self.student.student_id},ม.4/1,{self.student.class_number},ผู้ปกครอง,5,5,"ฐานทัพเรือพังงา, วัดหลักแก่น",จัดงานดีมาก น่าประทับใจ\n'
            f'2026-12-09 09:05,{st_r02.student_id},ม.4/2,{st_r02.class_number},ครู/บุคลากร,4,5,"วัดหลักแก่น",ควรเพิ่มพัดลมในเต็นท์\n'
        )
        csv_file = SimpleUploadedFile('responses.csv', csv_text.encode('utf-8-sig'), content_type='text/csv')

        ct = Client()
        ct.force_login(self.teacher)

        # 1. สร้างรายงานจากหน้าเมนู การทำงาน -> สร้างสรุปการลงคะแนน
        r_create = ct.post(reverse('core:teacher_vote_summary_list'), {
            'action': 'create_report',
            'title': 'โครงการบรรพชาสามเณร ปีการศึกษา 2569',
            'subtitle': 'ปฐมบท',
            'event_date_text': 'วันที่ 8 – 22 มีนาคม 2569',
            'organization_name': 'โรงเรียนเทพศิรินทร์',
            'prepared_by': 'ศูนย์คอมพิวเตอร์โรงเรียนเทพศิรินทร์',
            'academic_year': '2569',
            'google_form_url': 'https://docs.google.com/forms/d/demo_form_id/viewform',
            'google_sheet_url': 'https://docs.google.com/spreadsheets/d/demo_sheet_id/edit#gid=0',
            'chart_color_hex': '#b45349',
            'logo_image': _mk_png((20, 83, 45), 'logo.png'),
            'cover_images': [
                _mk_png((30, 58, 138), 'cover1.png'),
                _mk_png((180, 83, 9), 'cover2.png'),
                _mk_png((22, 163, 74), 'cover3.png'),
            ],
            'uploaded_data_file': csv_file,
        })
        self.assertEqual(r_create.status_code, 302)
        rep = VoteSummaryReport.objects.get(title='โครงการบรรพชาสามเณร ปีการศึกษา 2569')
        self.assertEqual(rep.cover_images.count(), 3)
        self.assertEqual(rep.id_column_name, 'เลขประจำตัว')
        self.assertGreaterEqual(rep.questions.count(), 5)

        # 2. ตรวจสอบหน้ารายละเอียด + กรองเฉพาะห้อง 01 -> เช็คว่า st_r01_b ยังไม่ลงคะแนน
        r_det_r01 = ct.get(reverse('core:teacher_vote_summary_detail', args=[rep.id]) + '?scope=room&room=01')
        self.assertEqual(r_det_r01.status_code, 200)
        analysis_r01 = r_det_r01.context['analysis']
        self.assertEqual(analysis_r01['voted_count'], 1)
        self.assertIn(st_r01_b, analysis_r01['non_voters'])
        self.assertNotIn(self.student, analysis_r01['non_voters'])

        # 3. ทดสอบเพิ่มหัวข้อคำถามเอง + ดึงข้อมูล Google Sheet (Mock)
        r_add_q = ct.post(reverse('core:teacher_vote_summary_detail', args=[rep.id]), {
            'action': 'add_question',
            'order_no': 6,
            'title': 'หัวข้อโหวตเพิ่มเติม',
            'sheet_column_name': 'หัวข้อโหวตเพิ่มเติม',
            'question_type': 'checkbox',
            'options_text': 'ตัวเลือก ก\nตัวเลือก ข',
        })
        self.assertEqual(r_add_q.status_code, 302)
        self.assertTrue(rep.questions.filter(title='หัวข้อโหวตเพิ่มเติม', question_type='checkbox').exists())

        with patch(
            'core.views.fetch_google_sheet_rows',
            return_value=(
                ['เลขประจำตัว', 'ห้องเรียน', 'เลขที่', '1. วัน เวลาที่จัดโครงการ', 'หัวข้อโหวตเพิ่มเติม'],
                [{'เลขประจำตัว': self.student.student_id, 'ห้องเรียน': 'ม.4/1', 'เลขที่': str(self.student.class_number), '1. วัน เวลาที่จัดโครงการ': '5', 'หัวข้อโหวตเพิ่มเติม': 'ตัวเลือก ก, ตัวเลือก ข'}],
            ),
        ):
            r_sync = ct.post(reverse('core:teacher_vote_summary_detail', args=[rep.id]), {
                'action': 'sync_sheet',
                'google_sheet_url': 'https://docs.google.com/spreadsheets/d/demo_sheet_id/edit',
            })
            self.assertEqual(r_sync.status_code, 302)

        # 4. ส่งออกไฟล์ Word (.docx) และ PDF (.pdf)
        r_docx = ct.get(reverse('core:teacher_vote_summary_export', args=[rep.id, 'docx']) + '?scope=room&room=01')
        self.assertEqual(r_docx.status_code, 200)
        self.assertIn('wordprocessingml', r_docx['Content-Type'])
        docx_bytes = r_docx.content
        doc = Document(io.BytesIO(docx_bytes))
        all_docx_text = '\n'.join(p.text for p in doc.paragraphs)
        for tbl in doc.tables:
            for row in tbl.rows:
                all_docx_text += '\n' + ' '.join(c.text for c in row.cells)
        self.assertIn('โครงการบรรพชาสามเณร', all_docx_text)
        self.assertIn('ค่าเฉลี่ย', all_docx_text)
        self.assertNotIn(st_r01_b.first_name, all_docx_text)
        self.assertNotIn('รายชื่อนักเรียนที่ยังไม่ลงคะแนน', all_docx_text)
        with zipfile.ZipFile(io.BytesIO(docx_bytes)) as zf:
            media_imgs = [n for n in zf.namelist() if n.startswith('word/media/')]
            self.assertGreaterEqual(len(media_imgs), 4)

        r_pdf = ct.get(reverse('core:teacher_vote_summary_export', args=[rep.id, 'pdf']) + '?scope=all')
        self.assertEqual(r_pdf.status_code, 200)
        self.assertEqual(r_pdf['Content-Type'], 'application/pdf')
        self.assertTrue(r_pdf.content.startswith(b'%PDF-'))
        self.assertGreater(len(r_pdf.content), 5000)

    def test_vote_summary_report_layout_all_rooms_cover_pagination_and_no_voter_list(self):
        """ทดสอบโครงสร้างรายงานสรุปผล: ปกตราเทพศิรินทร์ รูป<=40% ครบทุกห้อง หน้าละ 2 กราฟ สรุปอันดับละ 1 บรรทัด ข้อมูลอ้างอิงแยกหน้า ไม่มีรายชื่อผู้ตอบ"""
        import json
        import re
        from docx import Document
        from docx.oxml.ns import qn
        from core.models import User, VoteSummaryCoverImage, VoteSummaryQuestion, VoteSummaryReport
        from core.vote_summary_service import (
            analyze_vote_summary_report,
            auto_detect_vote_schema,
            build_vote_summary_docx,
            build_vote_summary_pdf,
            render_pie_chart_png,
        )

        # 0. ทดสอบ auto_detect_vote_schema รองรับห้องเรียนได้ถึง 20 ห้องโดยยังคงเป็นประเภท radio
        schema_headers = ['Timestamp', 'สถานะผู้ประเมิน']
        schema_rows = [{'Timestamp': f'r{i}', 'สถานะผู้ประเมิน': f'ม.4/{i}'} for i in range(1, 21)]
        detected = auto_detect_vote_schema(schema_headers, schema_rows)
        self.assertEqual(detected['questions'][0]['question_type'], VoteSummaryQuestion.TYPE_RADIO)

        st_unvoted = User.objects.create_user(
            username='s88999', student_id='88999', role=User.ROLE_STUDENT,
            room_code='01', classroom=self.student.classroom, academic_year='2569',
            first_name='สมชายไม่โหวต', last_name='ทดสอบรายงาน', class_number=9, is_active=True,
        )

        rooms_15 = [f'ม.4/{i}' for i in range(1, 16)]
        headers = [
            'Timestamp', 'เลขประจำตัว', 'สถานะผู้ประเมิน',
            '1. ด้านสถานที่', '2. ด้านอาหาร', '3. ด้านพิธีกร', '4. ด้านเนื้อหา', '5. ด้านเวลา',
            'ข้อเสนอแนะเพิ่มเติม',
        ]
        rows = []
        for idx, rm in enumerate(rooms_15):
            rows.append({
                'Timestamp': f'2026-12-10 09:{idx:02d}',
                'เลขประจำตัว': self.student.student_id if idx == 0 else '',
                'สถานะผู้ประเมิน': rm,
                '1. ด้านสถานที่': '5',
                '2. ด้านอาหาร': '4' if idx % 2 == 0 else '5',
                '3. ด้านพิธีกร': '4',
                '4. ด้านเนื้อหา': '3' if idx % 2 == 0 else '4',
                '5. ด้านเวลา': '3',
                'ข้อเสนอแนะเพิ่มเติม': f'ดีมากจาก {rm}' if idx < 3 else '',
            })

        report = VoteSummaryReport.objects.create(
            title='แบบประเมินโครงการค่ายวิชาการ',
            subtitle='ระดับชั้น ม.4',
            event_date_text='วันที่ 10 ธันวาคม 2569',
            organization_name='โรงเรียนเทพศิรินทร์',
            prepared_by='งานคอมพิวเตอร์',
            academic_year='2569',
            id_column_name='เลขประจำตัว',
            cached_headers_json=json.dumps(headers, ensure_ascii=False),
            cached_rows_json=json.dumps(rows, ensure_ascii=False),
            created_by=self.teacher,
        )

        # สร้างภาพหน้าปกขนาดใหญ่ 3 ภาพ (ตรวจว่ารวมสูง <= 40% ของหน้า A4)
        for i, clr in enumerate([(20, 83, 45), (30, 58, 138), (180, 83, 9)], start=1):
            im = Image.new('RGB', (1200, 900), color=clr)
            buf = io.BytesIO()
            im.save(buf, format='PNG')
            VoteSummaryCoverImage.objects.create(
                report=report,
                image=SimpleUploadedFile(f'cov_{i}.png', buf.getvalue(), content_type='image/png'),
                order_no=i,
            )

        VoteSummaryQuestion.objects.create(
            report=report, order_no=1, title='สถานะผู้ประเมิน',
            sheet_column_name='สถานะผู้ประเมิน', question_type=VoteSummaryQuestion.TYPE_RADIO,
            options_json=json.dumps(rooms_15, ensure_ascii=False), include_in_report=True,
        )
        for o_no, col_t in enumerate([
            '1. ด้านสถานที่', '2. ด้านอาหาร', '3. ด้านพิธีกร', '4. ด้านเนื้อหา', '5. ด้านเวลา'
        ], start=2):
            VoteSummaryQuestion.objects.create(
                report=report, order_no=o_no, title=col_t, sheet_column_name=col_t,
                question_type=VoteSummaryQuestion.TYPE_RATING, include_in_report=True,
            )
        VoteSummaryQuestion.objects.create(
            report=report, order_no=7, title='ข้อเสนอแนะเพิ่มเติม', sheet_column_name='ข้อเสนอแนะเพิ่มเติม',
            question_type=VoteSummaryQuestion.TYPE_TEXT, include_in_report=True,
        )

        analysis = analyze_vote_summary_report(report)
        status_q = next(q for q in analysis['questions'] if q['title'] == 'สถานะผู้ประเมิน')
        self.assertEqual(len(status_q['items']), 15)
        pie_png = render_pie_chart_png(status_q['title'], status_q['n'], status_q['items'])
        self.assertGreater(len(pie_png), 1000)

        # ส่งออก Word (.docx) และแยกหน้าตาม <w:br w:type="page"/>
        docx_io = build_vote_summary_docx(report, analysis)
        doc = Document(docx_io)

        def _is_page_break(el):
            for br in el.findall('.//' + qn('w:br')):
                if br.get(qn('w:type')) == 'page':
                    return True
            return False

        pages = [[]]
        for child in doc._body._body:
            if child.tag.endswith('sectPr'):
                continue
            if _is_page_break(child):
                pages.append([])
            else:
                pages[-1].append(child)

        # ควรมีทั้งหมด 7 หน้า:
        # 1: หน้าปก, 2: เกณฑ์+สถานะ(15ห้อง), 3: ข้อ 1-2, 4: ข้อ 3-4, 5: ข้อ 5, 6: สรุป(1อันดับ/บรรทัด)+ข้อเสนอแนะ, 7: ข้อมูลอ้างอิง
        self.assertEqual(len(pages), 7)

        def _page_text(els):
            return '\n'.join(''.join(t.text or '' for t in el.findall('.//' + qn('w:t'))) for el in els)

        def _page_paras(els):
            lines = []
            for el in els:
                if el.tag.endswith('p'):
                    txt = ''.join(t.text or '' for t in el.findall('.//' + qn('w:t'))).strip()
                    if txt:
                        lines.append(txt)
            return lines

        def _page_drawings(els):
            return sum(len(el.findall('.//' + qn('w:drawing'))) for el in els)

        # หน้า 1: ปกมีโลโก้ (ตราเทพศิรินทร์) + รูปปกในตารางสูงรวม <= 40% ของ A4 (<= 4.676 นิ้ว)
        p1_drawings = _page_drawings(pages[0])
        self.assertEqual(p1_drawings, 4)  # โลโก้ 1 + รูปปก 3
        cover_tbl_heights_in = []
        for el in pages[0]:
            if el.tag.endswith('tbl'):
                row_max_cy = 0
                for ext in el.findall('.//' + qn('wp:extent')):
                    row_max_cy = max(row_max_cy, int(ext.get('cy', 0)))
                cover_tbl_heights_in.append(row_max_cy / 914400.0)
        self.assertTrue(cover_tbl_heights_in)
        self.assertLessEqual(sum(cover_tbl_heights_in), 4.67)

        # หน้า 2: เกณฑ์การให้คะแนน + กราฟวงกลมสถานะผู้ประเมิน (1 drawing)
        p2_txt = _page_text(pages[1])
        self.assertIn('เกณฑ์การให้คะแนน', p2_txt)
        self.assertEqual(_page_drawings(pages[1]), 1)
        self.assertNotIn('ค่าเฉลี่ย', p2_txt)

        # หน้า 3-5: หน้าละ 2 ข้อ (2 + 2 + 1)
        self.assertEqual(_page_drawings(pages[2]), 2)
        self.assertEqual(_page_text(pages[2]).count('ค่าเฉลี่ย'), 2)
        self.assertEqual(_page_drawings(pages[3]), 2)
        self.assertEqual(_page_text(pages[3]).count('ค่าเฉลี่ย'), 2)
        self.assertEqual(_page_drawings(pages[4]), 1)
        self.assertEqual(_page_text(pages[4]).count('ค่าเฉลี่ย'), 1)

        # หน้า 6 (N+1): สรุปความพึงพอใจ ลำดับละ 1 บรรทัด + สรุปคำชื่นชม ข้อเสนอแนะ อุปสรรค และปัญหา
        p6_paras = _page_paras(pages[5])
        p6_txt = '\n'.join(p6_paras)
        self.assertIn('สรุปความพึงพอใจดังนี้', p6_txt)
        self.assertIn('สรุป คำชื่นชม ข้อเสนอแนะ อุปสรรค และปัญหา', p6_txt)
        rank1_lines = [ln for ln in p6_paras if ln.startswith('ลำดับที่ 1 ')]
        rank2_lines = [ln for ln in p6_paras if ln.startswith('ลำดับที่ 2 ')]
        rank3_lines = [ln for ln in p6_paras if ln.startswith('ลำดับที่ 3 ')]
        self.assertEqual(len(rank1_lines), 1)
        self.assertEqual(len(rank2_lines), 1)
        self.assertEqual(len(rank3_lines), 1)
        self.assertNotIn('ลำดับที่ 2', rank1_lines[0])
        self.assertNotIn('ข้อมูลอ้างอิง', p6_txt)

        # หน้า 7 (N+2): ข้อมูลอ้างอิงแยกหน้าเฉพาะ
        p7_txt = _page_text(pages[6])
        self.assertIn('ข้อมูลอ้างอิง', p7_txt)
        self.assertIn('ดีมากจาก ม.4/1', p7_txt)

        # ต้องไม่มีรายชื่อผู้ตอบ / ผู้ไม่ลงคะแนนในรายงาน Word
        full_docx_txt = '\n'.join(_page_text(pg) for pg in pages)
        self.assertNotIn(st_unvoted.first_name, full_docx_txt)
        self.assertNotIn(self.student.first_name, full_docx_txt)
        self.assertNotIn('รายชื่อนักเรียนที่ยังไม่ลงคะแนน', full_docx_txt)

        # ส่งออก PDF และตรวจสอบ 7 หน้า + ไม่มีรายชื่อผู้ตอบ
        pdf_io = build_vote_summary_pdf(report, analysis)
        pdf_bytes = pdf_io.getvalue()
        self.assertTrue(pdf_bytes.startswith(b'%PDF-'))
        pdf_pages = re.findall(rb'/Type\s*/Page\b(?!s)', pdf_bytes)
        self.assertEqual(len(pdf_pages), 7)

    def test_vote_summary_google_form_all_types_and_status_ascending_sort(self):
        """ทดสอบรองรับเครื่องมือ Google Forms ทุกรูปแบบ และการเรียงลำดับสถานะผู้ประเมินจากน้อยไปมาก"""
        import json
        from docx import Document
        from core.models import VoteSummaryQuestion, VoteSummaryReport
        from core.vote_summary_service import (
            analyze_vote_summary_report,
            auto_detect_vote_schema,
            build_vote_summary_docx,
            build_vote_summary_pdf,
            render_rating_bar_chart_png,
        )

        headers = [
            'Timestamp',
            'สถานะผู้ประเมิน',
            'ระดับความพึงพอใจโดยรวม (1-10)',
            'ความพึงพอใจ [สถานที่]',
            'ช่วงเวลาที่สะดวก [วันเสาร์]',
            'อุปกรณ์ที่ใช้ [ห้องปฏิบัติการ]',
            'เลื่อนลง กลุ่มสาระที่สังกัด',
            'วันที่สะดวกเข้าร่วม',
            'เวลาที่สะดวก',
            'ข้อเสนอแนะเพิ่มเติม',
        ]
        rows = [
            {
                'Timestamp': '2026-12-12 08:00',
                'สถานะผู้ประเมิน': 'ม.4/10',
                'ระดับความพึงพอใจโดยรวม (1-10)': '9',
                'ความพึงพอใจ [สถานที่]': 'มากที่สุด',
                'ช่วงเวลาที่สะดวก [วันเสาร์]': 'เช้า',
                'อุปกรณ์ที่ใช้ [ห้องปฏิบัติการ]': 'คอมพิวเตอร์, โปรเจคเตอร์',
                'เลื่อนลง กลุ่มสาระที่สังกัด': 'วิทยาศาสตร์',
                'วันที่สะดวกเข้าร่วม': '2026-12-15',
                'เวลาที่สะดวก': '13:30',
                'ข้อเสนอแนะเพิ่มเติม': 'ระบบดีมาก',
            },
            {
                'Timestamp': '2026-12-12 08:05',
                'สถานะผู้ประเมิน': 'ม.4/2',
                'ระดับความพึงพอใจโดยรวม (1-10)': '8',
                'ความพึงพอใจ [สถานที่]': 'มาก',
                'ช่วงเวลาที่สะดวก [วันเสาร์]': 'บ่าย',
                'อุปกรณ์ที่ใช้ [ห้องปฏิบัติการ]': 'คอมพิวเตอร์',
                'เลื่อนลง กลุ่มสาระที่สังกัด': 'คณิตศาสตร์',
                'วันที่สะดวกเข้าร่วม': '2026-12-10',
                'เวลาที่สะดวก': '09:00',
                'ข้อเสนอแนะเพิ่มเติม': 'ควรเพิ่มเวลาทำกิจกรรม',
            },
            {
                'Timestamp': '2026-12-12 08:10',
                'สถานะผู้ประเมิน': 'ม.4/1',
                'ระดับความพึงพอใจโดยรวม (1-10)': '10',
                'ความพึงพอใจ [สถานที่]': 'มากที่สุด',
                'ช่วงเวลาที่สะดวก [วันเสาร์]': 'เช้า',
                'อุปกรณ์ที่ใช้ [ห้องปฏิบัติการ]': 'โปรเจคเตอร์, ไมโครโฟน',
                'เลื่อนลง กลุ่มสาระที่สังกัด': 'วิทยาศาสตร์',
                'วันที่สะดวกเข้าร่วม': '2026-12-12',
                'เวลาที่สะดวก': '10:15',
                'ข้อเสนอแนะเพิ่มเติม': '',
            },
            {
                'Timestamp': '2026-12-12 08:15',
                'สถานะผู้ประเมิน': 'ม.4/15',
                'ระดับความพึงพอใจโดยรวม (1-10)': '7',
                'ความพึงพอใจ [สถานที่]': 'ปานกลาง',
                'ช่วงเวลาที่สะดวก [วันเสาร์]': 'บ่าย',
                'อุปกรณ์ที่ใช้ [ห้องปฏิบัติการ]': 'คอมพิวเตอร์, ไมโครโฟน',
                'เลื่อนลง กลุ่มสาระที่สังกัด': 'ภาษาไทย',
                'วันที่สะดวกเข้าร่วม': '2026-12-10',
                'เวลาที่สะดวก': '09:00',
                'ข้อเสนอแนะเพิ่มเติม': '',
            },
            {
                'Timestamp': '2026-12-12 08:20',
                'สถานะผู้ประเมิน': 'ม.4/3',
                'ระดับความพึงพอใจโดยรวม (1-10)': '8',
                'ความพึงพอใจ [สถานที่]': 'มาก',
                'ช่วงเวลาที่สะดวก [วันเสาร์]': 'เช้า',
                'อุปกรณ์ที่ใช้ [ห้องปฏิบัติการ]': 'คอมพิวเตอร์',
                'เลื่อนลง กลุ่มสาระที่สังกัด': 'วิทยาศาสตร์',
                'วันที่สะดวกเข้าร่วม': '2026-12-15',
                'เวลาที่สะดวก': '13:30',
                'ข้อเสนอแนะเพิ่มเติม': '',
            },
        ]

        schema = auto_detect_vote_schema(headers, rows)
        by_title = {q['title']: q for q in schema['questions']}

        self.assertEqual(by_title['สถานะผู้ประเมิน']['question_type'], VoteSummaryQuestion.TYPE_RADIO)
        self.assertEqual(by_title['สถานะผู้ประเมิน']['options'], ['ม.4/1', 'ม.4/2', 'ม.4/3', 'ม.4/10', 'ม.4/15'])
        self.assertEqual(by_title['ระดับความพึงพอใจโดยรวม (1-10)']['question_type'], VoteSummaryQuestion.TYPE_RATING)
        self.assertEqual(by_title['ความพึงพอใจ [สถานที่]']['question_type'], VoteSummaryQuestion.TYPE_RATING)
        self.assertEqual(by_title['ช่วงเวลาที่สะดวก [วันเสาร์]']['question_type'], VoteSummaryQuestion.TYPE_MC_GRID)
        self.assertEqual(by_title['อุปกรณ์ที่ใช้ [ห้องปฏิบัติการ]']['question_type'], VoteSummaryQuestion.TYPE_CB_GRID)
        self.assertEqual(by_title['เลื่อนลง กลุ่มสาระที่สังกัด']['question_type'], VoteSummaryQuestion.TYPE_DROPDOWN)
        self.assertEqual(by_title['วันที่สะดวกเข้าร่วม']['question_type'], VoteSummaryQuestion.TYPE_DATE)
        self.assertEqual(by_title['เวลาที่สะดวก']['question_type'], VoteSummaryQuestion.TYPE_TIME)
        self.assertEqual(by_title['ข้อเสนอแนะเพิ่มเติม']['question_type'], VoteSummaryQuestion.TYPE_TEXT)

        report = VoteSummaryReport.objects.create(
            title='แบบประเมินเครื่องมือ Google Form ครบทุกประเภท',
            academic_year='2569',
            cached_headers_json=json.dumps(headers, ensure_ascii=False),
            cached_rows_json=json.dumps(rows, ensure_ascii=False),
            created_by=self.teacher,
        )
        for idx, qm in enumerate(schema['questions'], start=1):
            VoteSummaryQuestion.objects.create(
                report=report,
                order_no=idx,
                title=qm['title'],
                sheet_column_name=qm['sheet_column_name'],
                question_type=qm['question_type'],
                options_json=json.dumps(qm['options'], ensure_ascii=False),
                include_in_report=True,
            )

        analysis = analyze_vote_summary_report(report)
        q_res = {q['title']: q for q in analysis['questions']}

        # 1. สถานะผู้ประเมินเรียงจากน้อยไปมาก
        status_labels = [it['label'] for it in q_res['สถานะผู้ประเมิน']['items']]
        self.assertEqual(status_labels, ['ม.4/1', 'ม.4/2', 'ม.4/3', 'ม.4/10', 'ม.4/15'])

        # 2. Linear Scale 1-10
        scale10 = q_res['ระดับความพึงพอใจโดยรวม (1-10)']
        self.assertEqual(scale10['scale_max'], 10)
        self.assertEqual(scale10['mean'], 8.4)
        self.assertEqual(scale10['level_label'], 'มากที่สุด')
        png_10 = render_rating_bar_chart_png(scale10['title'], scale10['n'], scale10['counts'])
        self.assertGreater(len(png_10), 1000)

        # 3. Thai Likert Grid (5,4,5,3,4 -> 4.2)
        likert_q = q_res['ความพึงพอใจ [สถานที่]']
        self.assertEqual(likert_q['mean'], 4.2)
        self.assertEqual(likert_q['level_label'], 'มาก')

        # 4. วันที่ และ เวลา เรียงจากน้อยไปมาก
        date_labels = [it['label'] for it in q_res['วันที่สะดวกเข้าร่วม']['items']]
        self.assertEqual(date_labels, ['2026-12-10', '2026-12-12', '2026-12-15'])
        time_labels = [it['label'] for it in q_res['เวลาที่สะดวก']['items']]
        self.assertEqual(time_labels, ['09:00', '10:15', '13:30'])

        # 5. Export Word และ PDF ได้ครบถ้วนไม่ Error
        docx_io = build_vote_summary_docx(report, analysis)
        doc = Document(docx_io)
        all_docx_txt = '\n'.join(p.text for p in doc.paragraphs)
        self.assertIn('เต็ม 10', all_docx_txt)
        self.assertIn('ข้อมูลอ้างอิง', all_docx_txt)

        pdf_io = build_vote_summary_pdf(report, analysis)
        pdf_bytes = pdf_io.getvalue()
        self.assertTrue(pdf_bytes.startswith(b'%PDF-'))
        self.assertGreater(len(pdf_bytes), 5000)

    def test_google_oauth_pkce_env_vars_and_oidc_protocol_flow(self):
        """ทดสอบ Google Sign-In OAuth 2.0 + OIDC Authorization Code Flow with PKCE และค่าจาก Env Var"""
        import base64
        import hashlib
        import json
        import os
        import time as py_time
        import urllib.parse
        from core.models import SystemSetting
        from core.services import (
            get_google_oauth_config,
            verify_google_oauth_code_and_fetch_identity,
        )

        # ล้างค่าใน DB เพื่อยืนยันว่าสามารถใช้งานจาก Environment Variables ล้วนๆ ได้
        s = SystemSetting.get()
        s.google_client_id = 'db-client-id-should-be-overridden'
        s.google_client_secret = 'db-secret-should-be-overridden'
        s.save()

        def _make_fake_jwt(claims_dict):
            hdr_b64 = base64.urlsafe_b64encode(json.dumps({'alg': 'RS256', 'typ': 'JWT'}).encode('utf-8')).rstrip(b'=').decode('ascii')
            pay_b64 = base64.urlsafe_b64encode(json.dumps(claims_dict).encode('utf-8')).rstrip(b'=').decode('ascii')
            return f'{hdr_b64}.{pay_b64}.sig_placeholder'

        class _FakeUrlResp:
            def __init__(self, payload_dict):
                self._raw = json.dumps(payload_dict).encode('utf-8')

            def read(self):
                return self._raw

            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, tb):
                return False

        # 1. ทดสอบ alias env vars (GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET / GOOGLE_REDIRECT_URI)
        with patch.dict(os.environ, {
            'GOOGLE_OAUTH_CLIENT_ID': '',
            'GOOGLE_OAUTH_CLIENT_SECRET': '',
            'GOOGLE_OAUTH_REDIRECT_URI': '',
            'GOOGLE_CLIENT_ID': 'alias-client.apps.googleusercontent.com',
            'GOOGLE_CLIENT_SECRET': 'alias-secret-123',
            'GOOGLE_REDIRECT_URI': 'https://alias.debsirin.ac.th/login/google-oauth/callback/',
        }):
            alias_cfg = get_google_oauth_config()
            self.assertEqual(alias_cfg['client_id'], 'alias-client.apps.googleusercontent.com')
            self.assertEqual(alias_cfg['client_secret'], 'alias-secret-123')
            self.assertEqual(alias_cfg['redirect_uri'], 'https://alias.debsirin.ac.th/login/google-oauth/callback/')
            self.assertEqual(alias_cfg['client_id_source'], 'env')
            self.assertTrue(alias_cfg['is_configured'])

        # 2. ทดสอบ Env Vars หลักเหนือกว่า DB + ปุ่ม Google Sign-In บนหน้า /login/ + PKCE Redirect URL
        env_vars = {
            'GOOGLE_OAUTH_CLIENT_ID': 'env-client-999.apps.googleusercontent.com',
            'GOOGLE_OAUTH_CLIENT_SECRET': 'env-secret-999',
            'GOOGLE_OAUTH_REDIRECT_URI': 'https://comsc4.debsirin.ac.th/login/google-oauth/callback/',
        }
        stu_email = f's{self.student.student_id}@debsirin.ac.th'
        with patch.dict(os.environ, env_vars):
            c = Client()
            r_login = c.get(reverse('core:login') + '?next=/student/scores/')
            self.assertEqual(r_login.status_code, 200)
            html_login = r_login.content.decode('utf-8')
            self.assertIn('id="googleOAuthSignInBtn"', html_login)
            self.assertIn(reverse('core:google_oauth_login'), html_login)

            # 2a. เริ่ม OAuth -> Redirect ไป Google พร้อม PKCE S256 และ state/nonce
            r_start = c.get(reverse('core:google_oauth_login') + '?next=/student/scores/')
            self.assertEqual(r_start.status_code, 302)
            loc = r_start['Location']
            self.assertTrue(loc.startswith('https://accounts.google.com/o/oauth2/v2/auth?'))
            qs = urllib.parse.parse_qs(urllib.parse.urlparse(loc).query)
            self.assertEqual(qs['response_type'], ['code'])
            self.assertEqual(qs['scope'], ['openid email profile'])
            self.assertEqual(qs['client_id'], ['env-client-999.apps.googleusercontent.com'])
            self.assertEqual(qs['redirect_uri'], ['https://comsc4.debsirin.ac.th/login/google-oauth/callback/'])
            self.assertEqual(qs['code_challenge_method'], ['S256'])
            self.assertEqual(qs['prompt'], ['select_account'])
            self.assertEqual(qs['hd'], ['debsirin.ac.th'])

            state = c.session['google_oauth_state']
            nonce = c.session['google_oauth_nonce']
            verifier = c.session['google_oauth_code_verifier']
            self.assertEqual(qs['state'], [state])
            self.assertEqual(qs['nonce'], [nonce])
            expected_challenge = base64.urlsafe_b64encode(
                hashlib.sha256(verifier.encode('ascii')).digest()
            ).rstrip(b'=').decode('ascii')
            self.assertEqual(qs['code_challenge'], [expected_challenge])

            # 2b. ทดสอบ Callback เชื่อมต่อ Token Endpoint + OIDC UserInfo จริง (mock urlopen) + redirect ไป next ที่ปลอดภัย
            now_ts = int(py_time.time())
            good_claims = {
                'iss': 'https://accounts.google.com',
                'aud': 'env-client-999.apps.googleusercontent.com',
                'sub': 'google-sub-51443',
                'email': stu_email,
                'email_verified': True,
                'hd': 'debsirin.ac.th',
                'nonce': nonce,
                'iat': now_ts - 5,
                'exp': now_ts + 3600,
                'name': 'Student Verified',
            }
            seen_requests = []

            def _mock_urlopen(req, timeout=12):
                url_str = req.full_url if hasattr(req, 'full_url') else str(req)
                seen_requests.append((url_str, req))
                self.assertNotIn('tokeninfo', url_str)
                if url_str == 'https://oauth2.googleapis.com/token':
                    body_qs = urllib.parse.parse_qs(req.data.decode('utf-8'))
                    self.assertEqual(body_qs['code'], ['auth_code_ok'])
                    self.assertEqual(body_qs['code_verifier'], [verifier])
                    self.assertEqual(body_qs['client_id'], ['env-client-999.apps.googleusercontent.com'])
                    self.assertEqual(body_qs['client_secret'], ['env-secret-999'])
                    self.assertEqual(body_qs['redirect_uri'], ['https://comsc4.debsirin.ac.th/login/google-oauth/callback/'])
                    return _FakeUrlResp({
                        'access_token': 'ya29.test_access_token',
                        'id_token': _make_fake_jwt(good_claims),
                        'token_type': 'Bearer',
                        'expires_in': 3600,
                    })
                if url_str == 'https://openidconnect.googleapis.com/v1/userinfo':
                    auth_hdr = req.headers.get('Authorization', '') or req.get_header('Authorization')
                    self.assertEqual(auth_hdr, 'Bearer ya29.test_access_token')
                    return _FakeUrlResp({
                        'sub': 'google-sub-51443',
                        'email': stu_email,
                        'email_verified': True,
                        'hd': 'debsirin.ac.th',
                        'name': 'Student Verified',
                    })
                raise AssertionError(f'Unexpected URL called: {url_str}')

            with patch('urllib.request.urlopen', side_effect=_mock_urlopen):
                r_cb = c.get(reverse('core:google_oauth_callback'), {'code': 'auth_code_ok', 'state': state})
            self.assertRedirects(r_cb, '/student/scores/', fetch_redirect_response=False)
            self.assertEqual(c.session.get('_auth_user_id'), str(self.student.id))
            self.assertEqual(len(seen_requests), 2)

            # 2c. Replay state เดิมซ้ำต้องถูกปฏิเสธ (both same session and fresh client)
            r_replay = c.get(reverse('core:google_oauth_callback'), {'code': 'auth_code_ok', 'state': state})
            self.assertRedirects(r_replay, reverse('core:login'), fetch_redirect_response=False)

            # 2d. ปฏิเสธ external next URL (Open Redirect protection)
            c_ext = Client()
            c_ext.get(reverse('core:google_oauth_login') + '?next=https://evil.com/phish')
            self.assertNotIn('post_login_next_url', c_ext.session)

            # 3. ทดสอบปฏิเสธการปลอมแปลง/ความผิดพลาดของ OIDC Claims และ UserInfo
            def _run_claim_check(claims_override, userinfo_override=None):
                claims = dict(good_claims)
                claims.update(claims_override)
                ui_data = {
                    'sub': claims['sub'],
                    'email': claims['email'],
                    'email_verified': True,
                    'hd': 'debsirin.ac.th',
                }
                if userinfo_override:
                    ui_data.update(userinfo_override)

                def _mock_err_urlopen(req, timeout=12):
                    url_str = req.full_url if hasattr(req, 'full_url') else str(req)
                    if url_str == 'https://oauth2.googleapis.com/token':
                        return _FakeUrlResp({
                            'access_token': 'ya29.x',
                            'id_token': _make_fake_jwt(claims),
                        })
                    return _FakeUrlResp(ui_data)

                with patch('urllib.request.urlopen', side_effect=_mock_err_urlopen):
                    return verify_google_oauth_code_and_fetch_identity(
                        code='c1',
                        redirect_uri='https://comsc4.debsirin.ac.th/login/google-oauth/callback/',
                        client_id='env-client-999.apps.googleusercontent.com',
                        client_secret='env-secret-999',
                        expected_nonce=nonce,
                        code_verifier='v1',
                    )

            with self.assertRaises(ValueError):
                _run_claim_check({'nonce': 'wrong-nonce'})
            with self.assertRaises(ValueError):
                _run_claim_check({'aud': 'other-client-id'})
            with self.assertRaises(ValueError):
                _run_claim_check({'exp': now_ts - 600})
            with self.assertRaises(ValueError):
                _run_claim_check({}, userinfo_override={'sub': 'mismatch-sub'})
            with self.assertRaises(ValueError):
                verify_google_oauth_code_and_fetch_identity(
                    code='',
                    redirect_uri='https://comsc4.debsirin.ac.th/login/google-oauth/callback/',
                    client_id='env-client-999.apps.googleusercontent.com',
                    client_secret='env-secret-999',
                )

    def test_homeroom_module_full_workflow_teacher_and_student(self):
        """ทดสอบระบบห้องของฉันครบทั้งฝั่ง Admin/ครูประจำชั้น และนักเรียนห้องประจำชั้น"""
        from PIL import Image
        from core.models import (
            HomeroomProfileField, HomeroomStudentProfile,
            HomeroomWaitlistDuty, HomeroomWaitlistEntry,
            HomeroomPoll, HomeroomPollOption, HomeroomPollVote,
            HomeroomHolidayType, HomeroomHoliday, HomeroomDutyAssignment,
            HomeroomWorkGroupSet, HomeroomWorkGroup, HomeroomWorkGroupMember,
        )

        # สร้างนักเรียนห้องเดียวกันเพิ่ม 1 คน และนักเรียนต่างห้องอีก 1 คน
        other_room = Classroom.objects.create(code='M402', name='ม.4/2', grade_level='ม.4')
        st2 = User.objects.create_user(
            username='51402', password='pw', role=User.ROLE_STUDENT,
            student_id='51402', first_name='สมหญิง', last_name='ห้องเดียว',
            room_code=self.room.code, class_number=2, email='51402@debsirin.ac.th',
        )
        st_other = User.objects.create_user(
            username='52401', password='pw', role=User.ROLE_STUDENT,
            student_id='52401', first_name='นอกห้อง', last_name='ต่างห้อง',
            room_code=other_room.code, class_number=1, email='52401@debsirin.ac.th',
        )

        ca = Client()
        ca.force_login(self.admin)
        ct = Client()
        ct.force_login(self.teacher)
        cs1 = Client()
        cs1.force_login(self.student)
        cs2 = Client()
        cs2.force_login(st2)
        c_other = Client()
        c_other.force_login(st_other)

        # 1. Admin กำหนด ชั้น/ห้อง ประจำชั้น ในหน้าตั้งค่าระบบ
        r_set = ca.post(reverse('core:admin_oauth_settings'), {
            'action': 'save_all',
            'homeroom_class_code': self.room.code,
        })
        self.assertEqual(r_set.status_code, 302)
        setting = SystemSetting.get()
        self.assertEqual(setting.get_homeroom_code(), self.room.code)

        # ตรวจ Sidebar & Permission: นักเรียนในห้องเห็นเมนูห้องของฉันอยู่ใต้ บทเรียน กิจกรรม และ Admin เห็นอยู่ใต้ ตั้งค่าระบบ ส่วนนักเรียนต่างห้องถูกบล็อก (403)
        r_s1_prof = cs1.get(reverse('core:student_homeroom_profile'))
        self.assertEqual(r_s1_prof.status_code, 200)
        self.assertContains(r_s1_prof, 'ห้องของฉัน')
        s1_html = r_s1_prof.content.decode('utf-8')
        self.assertLess(s1_html.index('id="studentLearnNav"'), s1_html.index('id="studentHomeroomNav"'))
        r_tdash = ct.get(reverse('core:teacher_dashboard'))
        self.assertEqual(r_tdash.status_code, 200)
        tdash_html = r_tdash.content.decode('utf-8')
        self.assertLess(tdash_html.index('id="teacherSettingsNav"'), tdash_html.index('id="teacherHomeroomNav"'))
        r_other_prof = c_other.get(reverse('core:student_homeroom_profile'))
        self.assertIn(r_other_prof.status_code, (302, 403))
        r_other_dash = c_other.get(reverse('core:student_dashboard'))
        self.assertEqual(r_other_dash.status_code, 200)
        self.assertNotContains(r_other_dash, 'id="studentHomeroomNav"')

        # 2. ครูตั้งค่าห้องของฉัน: ตรวจสอบค่าเริ่มต้น สอบกลางภาค, สอบปลายภาค, หยุด, เรียนรด.
        r_hr_set = ct.get(reverse('core:homeroom_settings'))
        self.assertEqual(r_hr_set.status_code, 200)
        for def_hol in ['สอบกลางภาค', 'สอบปลายภาค', 'หยุด', 'เรียนรด.']:
            self.assertTrue(HomeroomHolidayType.objects.filter(name=def_hol).exists())

        # เพิ่มหน้าที่ในว่าที่, วันหยุด, และฟิลด์กรอกรายละเอียดส่วนตัวเพิ่มเติม
        ct.post(reverse('core:homeroom_settings'), {
            'action': 'add_duty',
            'name': 'เช็ดหน้าต่างห้องเรียน',
            'description': 'ห้อง ม.4/1',
        })
        self.assertTrue(HomeroomWaitlistDuty.objects.filter(name='เช็ดหน้าต่างห้องเรียน').exists())

        hol_type = HomeroomHolidayType.objects.filter(name='เรียนรด.').first()
        today = timezone.localdate()
        # หาวันทำงาน (จันทร์-ศุกร์) ที่ไม่ใช่วันนี้ เพื่อกำหนดเป็นวันหยุดทดสอบการข้ามวันหยุด
        future_weekday = today + timedelta(days=1)
        while future_weekday.weekday() in (5, 6):
            future_weekday += timedelta(days=1)
        ct.post(reverse('core:homeroom_settings'), {
            'action': 'add_holiday_range',
            'start_date': future_weekday.isoformat(),
            'end_date': future_weekday.isoformat(),
            'holiday_type_id': hol_type.id,
            'title': 'เรียนรด. ประจำสัปดาห์',
        })
        self.assertTrue(HomeroomHoliday.objects.filter(holiday_date=future_weekday, room_code=self.room.code).exists())

        ct.post(reverse('core:homeroom_settings'), {
            'action': 'add_profile_field',
            'order_no': 9,
            'label': 'กรุ๊ปเลือด',
            'field_type': 'select',
            'options_text': 'A\nB\nO\nAB',
            'is_required': '1',
        })
        blood_field = HomeroomProfileField.objects.filter(label='กรุ๊ปเลือด').first()
        self.assertIsNotNone(blood_field)

        # 3. นักเรียนคนที่ 1 กรอกข้อมูลครบ + อัปโหลดรูป; นักเรียนคนที่ 2 ยังไม่กรอกและไม่มีรูป
        buf = io.BytesIO()
        Image.new('RGB', (32, 32), color='navy').save(buf, format='PNG')
        png_data = buf.getvalue()
        self.student.profile_photo = SimpleUploadedFile('st1.png', png_data, content_type='image/png')
        self.student.save()

        post_prof = {'field_nickname': 'ตี๋น้อย', f'field_{blood_field.field_key}': 'O'}
        for pf in HomeroomProfileField.objects.filter(is_active=True, is_required=True):
            post_prof.setdefault(f'field_{pf.field_key}', 'ข้อมูลครบถ้วน')
        r_save_prof = cs1.post(reverse('core:student_homeroom_profile'), post_prof)
        self.assertEqual(r_save_prof.status_code, 302)
        self.assertTrue(HomeroomStudentProfile.objects.get(student=self.student).is_completed())

        # หน้าสมาชิกแถวละ 5 คน และแสดงชื่อเล่นนักเรียนคนที่ 1
        r_mem = ct.get(reverse('core:homeroom_members'))
        self.assertEqual(r_mem.status_code, 200)
        self.assertContains(r_mem, 'row-cols-lg-5')
        self.assertContains(r_mem, 'ตี๋น้อย')

        # แดชบอร์ดส่งคนที่ไม่ครบเข้าว่าที่ -> ต้องโดนเฉพาะ st2 ไม่โดน self.student
        self.assertEqual(ct.get(reverse('core:homeroom_dashboard')).status_code, 200)
        ct.post(reverse('core:homeroom_dashboard'), {'action': 'push_missing_photo_waitlist'})
        self.assertTrue(HomeroomWaitlistEntry.objects.filter(student=st2, source_type=HomeroomWaitlistEntry.SOURCE_PHOTO).exists())
        self.assertFalse(HomeroomWaitlistEntry.objects.filter(student=self.student, source_type=HomeroomWaitlistEntry.SOURCE_PHOTO).exists())

        # 4. ลงคะแนนเสียง (มีรูปภาพ) + นักเรียนโหวต + ส่งผู้ไม่โหวตเข้าว่าที่ด้วยเลขประจำตัว
        r_poll = ct.post(reverse('core:homeroom_polls'), {
            'action': 'create_poll',
            'title': 'โหวตสีเสื้อกีฬาสีห้อง',
            'description': 'เลือกแบบที่ชอบ',
            'poll_image': SimpleUploadedFile('poll.png', png_data, content_type='image/png'),
            'opt_slot': ['1', '2'],
            'opt_text_1': 'สีน้ำเงินเข้ม',
            'opt_image_1': SimpleUploadedFile('opt1.png', png_data, content_type='image/png'),
            'opt_text_2': 'สีเหลืองทอง',
        })
        self.assertEqual(r_poll.status_code, 302)
        self.assertEqual(ct.get(reverse('core:homeroom_polls')).status_code, 200)
        self.assertEqual(cs1.get(reverse('core:student_homeroom_polls')).status_code, 200)
        poll = HomeroomPoll.objects.get(title='โหวตสีเสื้อกีฬาสีห้อง')
        opt1 = poll.options.get(text='สีน้ำเงินเข้ม')
        self.assertTrue(bool(poll.image))
        self.assertTrue(bool(opt1.image))

        cs1.post(reverse('core:student_homeroom_polls'), {
            'poll_id': poll.id,
            'option_ids': [opt1.id],
        })
        self.assertTrue(HomeroomPollVote.objects.filter(poll=poll, option=opt1, student=self.student).exists())

        ct.post(reverse('core:homeroom_polls'), {
            'action': 'push_single_waitlist',
            'poll_id': poll.id,
            'student_id': st2.student_id,
            'reason': 'ยังไม่ลงคะแนนเสียงเลือกสีเสื้อ',
        })
        self.assertTrue(HomeroomWaitlistEntry.objects.filter(
            student=st2, source_type=HomeroomWaitlistEntry.SOURCE_POLL, reason='ยังไม่ลงคะแนนเสียงเลือกสีเสื้อ'
        ).exists())

        # 5. ตารางว่าที่: จัดลำดับและมอบหมายหน้าที่ โดยยังคงเหตุผลเดิมไว้ครบ
        self.assertEqual(ct.get(reverse('core:homeroom_waitlist')).status_code, 200)
        entry_poll = HomeroomWaitlistEntry.objects.filter(student=st2, source_type=HomeroomWaitlistEntry.SOURCE_POLL).first()
        duty_item = HomeroomWaitlistDuty.objects.get(name='เช็ดหน้าต่างห้องเรียน')
        ct.post(reverse('core:homeroom_waitlist'), {
            'action': 'assign_waitlist_duty',
            'entry_id': entry_poll.id,
            'duty_id': duty_item.id,
            'assigned_duty_note': 'ทำวันศุกร์หลังเลิกเรียน',
        })
        entry_poll.refresh_from_db()
        self.assertTrue(entry_poll.is_resolved)
        self.assertEqual(entry_poll.assigned_duty, duty_item)
        self.assertEqual(entry_poll.reason, 'ยังไม่ลงคะแนนเสียงเลือกสีเสื้อ')

        ct.post(reverse('core:homeroom_waitlist'), {
            'action': 'save_waitlist_orders',
            f'order_{st2.id}': 1,
            f'order_{self.student.id}': 2,
        })
        self.assertEqual(HomeroomStudentProfile.objects.get(student=st2).waitlist_order, 1)

        r_st_wl = cs2.get(reverse('core:student_homeroom_waitlist'))
        self.assertEqual(r_st_wl.status_code, 200)
        self.assertContains(r_st_wl, 'เช็ดหน้าต่างห้องเรียน')

        # 6. เวรประจำวัน: ค่าเริ่มต้น 2 คน/วัน, จัดเวรอัตโนมัติข้ามเสาร์อาทิตย์และวันหยุด, แจ้งเตือนวันนี้, ส่งเข้าว่าที่บุคคลและกลุ่ม
        r_duty = ct.get(reverse('core:homeroom_duty') + f'?year={today.year}&month={today.month}')
        self.assertEqual(r_duty.status_code, 200)
        self.assertEqual(SystemSetting.get().homeroom_duty_slots_per_day, 2)

        ct.post(reverse('core:homeroom_duty'), {
            'action': 'auto_assign_month',
            'year': today.year,
            'month': today.month,
            'clear_existing': '1',
        })
        if future_weekday.month == today.month:
            self.assertFalse(HomeroomDutyAssignment.objects.filter(duty_date=future_weekday, room_code=self.room.code).exists())
        for da in HomeroomDutyAssignment.objects.filter(room_code=self.room.code, duty_date__year=today.year, duty_date__month=today.month):
            self.assertNotIn(da.duty_date.weekday(), (5, 6))

        # มอบหมายเวรวันนี้ให้ self.student และ st2 เพื่อทดสอบแจ้งเตือน (ต้องกดแสดงผลเดือนก่อนนักเรียนจึงจะเห็น)
        ct.post(reverse('core:homeroom_duty'), {
            'action': 'assign_duty',
            'year': today.year,
            'month': today.month,
            'duty_date': today.isoformat(),
            'student_ids': [self.student.id, st2.id],
            'note': 'ดูแลความสะอาดห้อง',
        })
        r_st_duty_hidden = cs1.get(reverse('core:student_homeroom_duty'))
        self.assertEqual(r_st_duty_hidden.status_code, 200)
        self.assertNotContains(r_st_duty_hidden, 'แจ้งเตือนเวรประจำวันวันนี้')

        ct.post(reverse('core:homeroom_duty'), {
            'action': 'toggle_month_publish',
            'year': today.year,
            'month': today.month,
        })
        r_st_duty = cs1.get(reverse('core:student_homeroom_duty'))
        self.assertEqual(r_st_duty.status_code, 200)
        self.assertContains(r_st_duty, 'แจ้งเตือนเวรประจำวันวันนี้')

        ct.post(reverse('core:homeroom_duty'), {
            'action': 'push_duty_day_waitlist',
            'duty_date': today.isoformat(),
            'year': today.year,
            'month': today.month,
        })
        self.assertEqual(
            HomeroomWaitlistEntry.objects.filter(
                source_type=HomeroomWaitlistEntry.SOURCE_DUTY,
                student__in=[self.student, st2],
            ).count(),
            2,
        )

        # 7. กลุ่มงาน: สร้างกลุ่ม -> นักเรียนเลือกกลุ่มเอง -> ครูส่งเข้าว่าที่รายบุคคล/ทั้งกลุ่ม
        ct.post(reverse('core:homeroom_groups'), {
            'action': 'create_group_set',
            'title': 'กลุ่มทำบอร์ดนิทรรศการ',
            'group_count': 2,
            'max_members': 5,
            'selection_open': '1',
        })
        gset = HomeroomWorkGroupSet.objects.get(title='กลุ่มทำบอร์ดนิทรรศการ')
        grp1 = gset.groups.order_by('group_no').first()
        cs1.post(reverse('core:student_homeroom_groups'), {'action': 'join_group', 'group_id': grp1.id})
        cs2.post(reverse('core:student_homeroom_groups'), {'action': 'join_group', 'group_id': grp1.id})
        self.assertEqual(HomeroomWorkGroupMember.objects.filter(group=grp1).count(), 2)
        r_grp_before_set = ct.get(reverse('core:homeroom_groups'))
        self.assertEqual(r_grp_before_set.status_code, 200)
        self.assertContains(r_grp_before_set, 'value="set_group_set"')
        self.assertNotContains(r_grp_before_set, 'value="push_whole_group_waitlist"')
        self.assertEqual(cs1.get(reverse('core:student_homeroom_groups')).status_code, 200)

        # ก่อนกด SET ต้องส่งทั้งกลุ่มเข้าว่าที่ไม่ได้
        ct.post(reverse('core:homeroom_groups'), {
            'action': 'push_whole_group_waitlist',
            'group_id': grp1.id,
        })
        self.assertEqual(
            HomeroomWaitlistEntry.objects.filter(
                source_type=HomeroomWaitlistEntry.SOURCE_GROUP,
                source_ref=f'grp_whole_{grp1.id}',
            ).count(),
            0,
        )

        # กดปุ่ม SET แล้วจึงส่งทั้งกลุ่มเข้าว่าที่ได้
        ct.post(reverse('core:homeroom_groups'), {
            'action': 'set_group_set',
            'group_set_id': gset.id,
        })
        ct.post(reverse('core:homeroom_groups'), {
            'action': 'push_whole_group_waitlist',
            'group_id': grp1.id,
        })
        self.assertEqual(
            HomeroomWaitlistEntry.objects.filter(
                source_type=HomeroomWaitlistEntry.SOURCE_GROUP,
                source_ref=f'grp_whole_{grp1.id}',
            ).count(),
            2,
        )

    def test_semester1_hides_games_and_uses_distinct_themes_per_semester(self):
        """ภาคเรียน 1 ไม่มีระบบเกม และสีธีมทั้งฝั่งครู/นักเรียนของภาค 1 กับภาค 2 แยกกันชัดเจนไม่เหมือนกัน"""
        ca = Client()
        ca.force_login(self.admin)
        ct = Client()
        ct.force_login(self.teacher)
        cs = Client()
        cs.force_login(self.student)

        # 1. ค่าเริ่มต้นเป็นภาคเรียนที่ 2 (COMSC4): เปิดระบบเกม + โทนผู้ดูแล (เหลืองอ่อน/ส้มอ่อน/ดำ/ฟ้า) + โทนนร. (เขียว/ขาว/เหลือง/ชมพู) + ป้ายภาค 30px
        r_td2 = ct.get(reverse('core:teacher_dashboard'))
        h_td2 = r_td2.content.decode('utf-8')
        self.assertIn('id="teacherGamesNav"', h_td2)
        self.assertIn('class="sidebar sidebar-light"', h_td2)
        self.assertIn('font-size:18px', h_td2)
        self.assertIn('ภาคเรียนที่ 2', h_td2)
        self.assertLess(h_td2.find('sidebar-semester-banner'), h_td2.find('avatar-circle avatar-lg'))
        self.assertIn('#e0f2fe', h_td2)
        self.assertIn('#fef9c3', h_td2)
        self.assertIn('#111827', h_td2)
        self.assertIn('#0284c7', h_td2)

        r_sd2 = cs.get(reverse('core:student_dashboard'))
        h_sd2 = r_sd2.content.decode('utf-8')
        self.assertIn('id="studentGamesNav"', h_sd2)
        self.assertIn('class="sidebar sidebar-light"', h_sd2)
        self.assertIn('font-size:18px', h_sd2)
        self.assertIn('ภาคเรียนที่ 2', h_sd2)
        self.assertIn('#dcfce7', h_sd2)
        self.assertIn('#fef9c3', h_sd2)
        self.assertIn('#fce7f3', h_sd2)

        # หน้าตั้งค่าระบบกลาง + หน้าตั้งค่าห้องของฉัน ใช้ Tab และปุ่มบันทึกอยู่ด้านบน
        r_adm_set = ca.get(reverse('core:admin_oauth_settings'))
        h_adm_set = r_adm_set.content.decode('utf-8')
        self.assertIn('id="oauthSettingsTabs"', h_adm_set)
        self.assertIn('form="oauthSettingsMainForm"', h_adm_set)
        self.assertLess(h_adm_set.find('form="oauthSettingsMainForm"'), h_adm_set.find('id="oauthSettingsTabContent"'))
        r_hr_set = ct.get(reverse('core:homeroom_settings'))
        self.assertIn('id="hrSettingsTabs"', r_hr_set.content.decode('utf-8'))

        # 2. สลับเป็นภาคเรียนที่ 1 (CLANG) พร้อมส่งค่าธีมของภาค 2 ที่แสดงค้างอยู่ในฟอร์ม
        # ต้องไม่เขียนทับธีมภาค 1
        ca.post(reverse('core:admin_oauth_settings'), {
            'action': 'save_all',
            'semester_config_present': '1',
            'current_semester': '1',
            'theme_editing_semester': '2',
            'theme_teacher_sidebar_bg_1': '#e0f2fe',
            'theme_student_sidebar_bg_1': '#dcfce7',
        })
        setting = SystemSetting.get()
        self.assertEqual(setting.current_semester, '1')
        self.assertFalse(setting.is_games_enabled())

        # 3. ภาคเรียน 1 ซ่อนเมนูเกม การ์ดเกมในแดชบอร์ด และเปลี่ยนโทนสี + แสดง "ภาคเรียนที่ 1" ขนาด 30px
        r_td1 = ct.get(reverse('core:teacher_dashboard'))
        h_td1 = r_td1.content.decode('utf-8')
        self.assertNotIn('id="teacherGamesNav"', h_td1)
        self.assertNotIn('วงล้อ Bingo', h_td1)
        self.assertIn('บทเรียน COMSC4 DEBSIRIN', h_td1)
        self.assertIn('class="sidebar sidebar-light"', h_td1)
        self.assertIn('ภาคเรียนที่ 1', h_td1)
        self.assertIn('#fef9c3', h_td1)
        self.assertIn('#ffedd5', h_td1)
        self.assertIn('#111827', h_td1)
        self.assertIn('#0284c7', h_td1)
        self.assertNotIn('--sidebar-bg-1: #e0f2fe;', h_td1)

        r_sd1 = cs.get(reverse('core:student_dashboard'))
        h_sd1 = r_sd1.content.decode('utf-8')
        self.assertNotIn('id="studentGamesNav"', h_sd1)
        self.assertNotIn('เข้าทำกิจกรรม Sorting', h_sd1)
        self.assertNotIn('เข้าเล่นเกม Bingo', h_sd1)
        self.assertNotIn('สถิติการสุ่ม ID LOTTO ของคุณ', h_sd1)
        self.assertIn('บทเรียน COMSC4 DEBSIRIN', h_sd1)
        self.assertIn('class="sidebar sidebar-light"', h_sd1)
        self.assertIn('ภาคเรียนที่ 1', h_sd1)
        self.assertIn('#fce7f3', h_sd1)
        self.assertIn('#fef9c3', h_sd1)
        self.assertIn('#16a34a', h_sd1)
        self.assertNotIn('--sidebar-bg-1: #dcfce7;', h_sd1)

        # หน้า Login ก็สะท้อนสีของภาค 1 (เหลืองอ่อน-ชมพูอ่อน)
        r_login1 = Client().get(reverse('core:login'))
        h_login1 = r_login1.content.decode('utf-8')
        self.assertIn('#fef9c3', h_login1)
        self.assertIn('#fce7f3', h_login1)

        # 4. เข้า URL เกมโดยตรงในภาค 1 ต้อง Redirect กลับ Dashboard
        for url_name, kwargs in [
            ('core:student_sorting', {}),
            ('core:student_algo_game', {'algo_slug': 'linear-search'}),
            ('core:student_bingo_list', {}),
            ('core:student_lotto', {}),
        ]:
            resp = cs.get(reverse(url_name, kwargs=kwargs))
            self.assertEqual(resp.status_code, 302, f'Expected 302 for {url_name}')

        for url_name, kwargs in [
            ('core:teacher_sorting_manage', {}),
            ('core:teacher_algo_game', {'algo_slug': 'linear-search'}),
            ('core:teacher_bingo_manage', {}),
            ('core:teacher_lotto_manage', {}),
        ]:
            resp = ct.get(reverse(url_name, kwargs=kwargs))
            self.assertEqual(resp.status_code, 302, f'Expected 302 for {url_name}')

        # 5. แก้ไขธีมของภาค 1 แยกต่างหากเป็นสีเข้ม -> sidebar-light ต้องหายไปโดยอัตโนมัติ และไม่กระทบธีมของภาค 2
        prev_s2_json = setting.theme_colors_json
        ca.post(reverse('core:admin_oauth_settings'), {
            'action': 'save_all',
            'theme_editing_semester': '1',
            'theme_teacher_sidebar_bg_1': '#7c2d12',
            'theme_student_sidebar_bg_1': '#9a3412',
        })
        setting.refresh_from_db()
        self.assertEqual(setting.get_theme_colors('1')['teacher_sidebar_bg_1'], '#7c2d12')
        self.assertEqual(setting.get_theme_colors('1')['student_sidebar_bg_1'], '#9a3412')
        self.assertEqual(setting.theme_colors_json, prev_s2_json)
        self.assertEqual(setting.get_theme_colors('2')['teacher_sidebar_bg_1'], '#e0f2fe')
        self.assertIn('class="sidebar" id="sidebar"', ct.get(reverse('core:teacher_dashboard')).content.decode('utf-8'))

        # รีเซ็ตธีมขณะอยู่ภาค 1 -> รีเซ็ตเฉพาะ semester1_theme_colors_json กลับสู่ค่าเริ่มต้น #fef9c3
        ca.post(reverse('core:admin_oauth_settings'), {
            'action': 'reset_theme_colors',
            'theme_editing_semester': '1',
        })
        setting.refresh_from_db()
        self.assertEqual(setting.semester1_theme_colors_json, '{}')
        self.assertEqual(setting.get_theme_colors('1')['teacher_sidebar_bg_1'], '#fef9c3')

        # สลับกลับเป็นภาคเรียนที่ 2 -> เกมกลับมาเปิดใช้งานและใช้ธีมภาค 2 ตามเดิม
        ca.post(reverse('core:admin_oauth_settings'), {
            'action': 'save_all',
            'semester_config_present': '1',
            'current_semester': '2',
            'theme_editing_semester': '1',
        })
        self.assertIn('id="studentGamesNav"', cs.get(reverse('core:student_dashboard')).content.decode('utf-8'))
        self.assertIn('#e0f2fe', ct.get(reverse('core:teacher_dashboard')).content.decode('utf-8'))

    def test_homeroom_50_profile_fields_checkbox_and_csv_import_export(self):
        """ทดสอบแบบกรอกรายละเอียดส่วนตัวมาตรฐาน 50 หัวข้อ (6 หมวด), checkbox หลายตัวเลือก และการนำเข้า/ส่งออก CSV"""
        import csv
        from core.models import HomeroomProfileField, HomeroomStudentProfile
        from core.homeroom_views import ensure_homeroom_defaults, STANDARD_HOMEROOM_PROFILE_FIELDS

        ca = Client()
        ca.force_login(self.admin)
        ca.post(reverse('core:admin_oauth_settings'), {
            'action': 'save_all',
            'homeroom_class_code': self.room.code,
        })

        ct = Client()
        ct.force_login(self.teacher)
        cs = Client()
        cs.force_login(self.student)

        # 1. ค่าเริ่มต้นสร้างครบ 50 หัวข้อ แบ่งเป็น 6 หมวด และมีฟิลด์ checkbox
        ensure_homeroom_defaults()
        self.assertEqual(len(STANDARD_HOMEROOM_PROFILE_FIELDS), 50)
        self.assertEqual(HomeroomProfileField.objects.count(), 50)
        sections = set(HomeroomProfileField.objects.values_list('section_name', flat=True))
        self.assertEqual(len(sections), 6)
        self.assertEqual(
            HomeroomProfileField.objects.get(field_key='class_positions').field_type,
            HomeroomProfileField.TYPE_CHECKBOX,
        )

        # ปุ่มโหลดแบบฟอร์มมาตรฐาน 50 หัวข้อในหน้าตั้งค่า
        r_load = ct.post(reverse('core:homeroom_settings'), {'action': 'load_standard_profile_fields'})
        self.assertEqual(r_load.status_code, 302)
        self.assertEqual(HomeroomProfileField.objects.count(), 50)

        # 2. นักเรียนบันทึกแบบฟอร์ม (รวมฟิลด์ checkbox หลายตัวเลือก)
        r_prof_get = cs.get(reverse('core:student_homeroom_profile'))
        self.assertEqual(r_prof_get.status_code, 200)
        self.assertContains(r_prof_get, 'หมวด 1: ข้อมูลส่วนตัวและสุขภาพ')
        self.assertContains(r_prof_get, 'หมวด 6: เป้าหมายการเรียน ระเบียบ และบทบาทในห้องเรียน')

        post_data = {}
        for pf in HomeroomProfileField.objects.filter(is_active=True):
            if pf.field_key == 'class_positions':
                post_data[f'field_{pf.field_key}'] = ['หัวหน้าห้อง', 'เหรัญญิกห้อง', 'ทีมรายงานไลน์กลุ่ม']
            elif pf.field_key == 'integrated_project_exp':
                post_data[f'field_{pf.field_key}'] = ['ทำเล่มบูรณาการ', 'หาข้อมูลให้เพื่อน']
            elif pf.field_key == 'nickname':
                post_data[f'field_{pf.field_key}'] = 'ต้นกล้า'
            elif pf.field_type == HomeroomProfileField.TYPE_SELECT and pf.get_options_list():
                post_data[f'field_{pf.field_key}'] = pf.get_options_list()[0]
            else:
                post_data[f'field_{pf.field_key}'] = 'ข้อมูลตัวอย่าง'
        r_prof_post = cs.post(reverse('core:student_homeroom_profile'), post_data)
        self.assertEqual(r_prof_post.status_code, 302)

        prof = HomeroomStudentProfile.objects.get(student=self.student)
        self.assertEqual(prof.nickname, 'ต้นกล้า')
        self.assertTrue(prof.is_completed())
        self.assertIn('หัวหน้าห้อง, เหรัญญิกห้อง, ทีมรายงานไลน์กลุ่ม', prof.get_answers_dict()['class_positions'])

        # 3. ครูนำเข้าข้อมูลจาก CSV / Google Sheet (ข้อมูลจำลอง 53 คอลัมน์ พร้อม zero-width \u200b)
        header_row = ['Column 59', 'เลขประจำตัว', 'ชื่อ นามสกุล (ไม่ใส่คำนำหน้า)'] + [
            spec[3] for spec in STANDARD_HOMEROOM_PROFILE_FIELDS
        ]
        # ปรับชื่อคอลัมน์ให้เหมือนหัวข้อ Google Form ที่มีคำซ้อนกัน
        header_row[4] = 'เบอร์โทร (รูปแบบการกรอก 099-999-9999)'
        header_row[5] = 'ส่วนสูง'
        header_row[6] = 'น้ำหนัก'
        header_row[9] = 'ส่วนสูง(cm.) / น้ำหนัก(kg.) รูปแบบการกรอก 178/58'
        header_row[24] = 'เบอร์โทร บิดา (ไม่มีให้ใส่ -)'
        header_row[28] = 'เบอร์โทร มารดา (ไม่มีให้ใส่ -)'

        sample_vals = []
        for spec in STANDARD_HOMEROOM_PROFILE_FIELDS:
            fk = spec[2]
            if fk == 'nickname':
                sample_vals.append('\u200bพีท')
            elif fk == 'phone':
                sample_vals.append('099-111-2222')
            elif fk == 'height_cm':
                sample_vals.append('172')
            elif fk == 'weight_kg':
                sample_vals.append('60')
            elif fk == 'height_weight':
                sample_vals.append('172/60')
            elif fk == 'father_phone':
                sample_vals.append('088-333-4444')
            elif fk == 'mother_phone':
                sample_vals.append('089-555-6666')
            elif fk == 'study_plan':
                sample_vals.append('วิศวะ')
            elif fk == 'rd_military':
                sample_vals.append('เรียน')
            elif fk == 'class_positions':
                sample_vals.append('รองหัวหน้าห้อง, ทีมรายงานไลน์กลุ่ม, เหรัญญิกห้อง')
            else:
                sample_vals.append(f'ค่า_{fk}')

        buf_csv = io.StringIO()
        w = csv.writer(buf_csv)
        w.writerow(header_row)
        w.writerow(['1', self.student.student_id, 'นักเรียน ทดสอบ'] + sample_vals)
        w.writerow(['2', '99999', 'ไม่มีในระบบ'] + sample_vals)

        r_imp = ct.post(reverse('core:homeroom_settings'), {
            'action': 'import_profile_csv',
            'csv_text': buf_csv.getvalue(),
        }, follow=True)
        self.assertEqual(r_imp.status_code, 200)

        prof.refresh_from_db()
        ans = prof.get_answers_dict()
        self.assertEqual(prof.nickname, 'พีท')
        self.assertEqual(ans['phone'], '099-111-2222')
        self.assertEqual(ans['father_phone'], '088-333-4444')
        self.assertEqual(ans['mother_phone'], '089-555-6666')
        self.assertEqual(ans['height_cm'], '172')
        self.assertEqual(ans['weight_kg'], '60')
        self.assertEqual(ans['height_weight'], '172/60')
        self.assertEqual(ans['study_plan'], 'วิศวะ')
        self.assertTrue(prof.is_completed())

        # หน้าสมาชิกแสดงข้อมูลจัดกลุ่มตามหมวด + ส่งออก CSV ได้สมบูรณ์
        r_mem = ct.get(reverse('core:homeroom_members'))
        self.assertEqual(r_mem.status_code, 200)
        self.assertContains(r_mem, 'detail_sections')
        self.assertContains(r_mem, 'พีท')

        r_exp = ct.get(reverse('core:homeroom_members') + '?export=csv')
        self.assertEqual(r_exp.status_code, 200)
        self.assertIn('text/csv', r_exp['Content-Type'])
        exp_txt = r_exp.content.decode('utf-8-sig')
        self.assertIn('099-111-2222', exp_txt)
        self.assertIn('พีท', exp_txt)

    def test_homeroom_duty_two_tabs_drag_drop_autorun_statuses_carryover_and_publish(self):
        """ทดสอบหน้าที่รับผิดชอบ 2 Tab: กลุ่มเวร Drag&Drop + ปฏิทินรันเลขกลุ่ม + 3 สถานะ + ค้างเวร + แสดงผลรายเดือน + เปลี่ยนเป็นวันหยุด"""
        from datetime import date
        from core.models import (
            HomeroomDutyAssignment, HomeroomDutyGroup, HomeroomDutyGroupMember,
            HomeroomDutyMonthConfig, HomeroomHoliday, HomeroomWaitlistEntry,
        )

        st2 = User.objects.create_user(
            username='51402', password='pw', role=User.ROLE_STUDENT,
            student_id='51402', first_name='เวรสอง', last_name='ห้องเดียว',
            room_code=self.room.code, class_number=2, email='51402@debsirin.ac.th',
        )
        st3 = User.objects.create_user(
            username='51403', password='pw', role=User.ROLE_STUDENT,
            student_id='51403', first_name='เวรสาม', last_name='ห้องเดียว',
            room_code=self.room.code, class_number=3, email='51403@debsirin.ac.th',
        )
        st4 = User.objects.create_user(
            username='51404', password='pw', role=User.ROLE_STUDENT,
            student_id='51404', first_name='เวรสี่', last_name='ห้องเดียว',
            room_code=self.room.code, class_number=4, email='51404@debsirin.ac.th',
        )

        ca = Client()
        ca.force_login(self.admin)
        ca.post(reverse('core:admin_oauth_settings'), {'action': 'save_all', 'homeroom_class_code': self.room.code})

        ct = Client()
        ct.force_login(self.teacher)
        cs1 = Client()
        cs1.force_login(self.student)

        # 0. ชื่อเมนูแก้ไขเป็น "หน้าที่รับผิดชอบ" (ไม่แสดง "/ เวรประจำวัน")
        r_td = ct.get(reverse('core:teacher_dashboard'))
        self.assertContains(r_td, 'หน้าที่รับผิดชอบ')
        self.assertNotContains(r_td, 'หน้าที่รับผิดชอบ / เวรประจำวัน')
        r_sd = cs1.get(reverse('core:student_dashboard'))
        self.assertContains(r_sd, 'หน้าที่รับผิดชอบ')
        self.assertNotContains(r_sd, 'หน้าที่รับผิดชอบ / เวรประจำวัน')

        # 1. TAB 1: ตั้งค่ากลุ่มละ X=2 คน (2 กลุ่ม), นักเรียนลากเข้าได้เฉพาะตนเอง, ครูย้ายได้ทุกคน (AJAX JSON)
        ct.post(reverse('core:homeroom_duty'), {
            'action': 'setup_duty_groups',
            'tab': 'groups',
            'year': 2026, 'month': 7,
            'slots_per_day': 2,
            'group_count': 2,
        })
        grp1 = HomeroomDutyGroup.objects.get(room_code=self.room.code, group_no=1)
        grp2 = HomeroomDutyGroup.objects.get(room_code=self.room.code, group_no=2)

        # นักเรียนย้ายตนเองเข้ากลุ่ม 1
        r_smove = cs1.post(reverse('core:student_homeroom_duty'), {
            'action': 'student_move_duty_group',
            'ajax': '1',
            'student_id': self.student.id,
            'target_group_id': grp1.id,
        })
        self.assertEqual(r_smove.status_code, 200)
        self.assertTrue(r_smove.json()['ok'])
        self.assertTrue(HomeroomDutyGroupMember.objects.filter(group=grp1, student=self.student).exists())

        # นักเรียนพยายามย้ายเพื่อน (st2) -> ต้องถูกบล็อก 403
        r_sblk = cs1.post(reverse('core:student_homeroom_duty'), {
            'action': 'student_move_duty_group',
            'ajax': '1',
            'student_id': st2.id,
            'target_group_id': grp1.id,
        })
        self.assertEqual(r_sblk.status_code, 403)
        self.assertFalse(HomeroomDutyGroupMember.objects.filter(group=grp1, student=st2).exists())

        # ครูจัด st2 เข้ากลุ่ม 1 และ st3, st4 เข้ากลุ่ม 2 ด้วย AJAX Drag & Drop
        for stu_obj, g_target in [(st2, grp1), (st3, grp2), (st4, grp2)]:
            r_tmove = ct.post(reverse('core:homeroom_duty'), {
                'action': 'move_duty_group_member',
                'ajax': '1',
                'student_id': stu_obj.id,
                'target_group_id': g_target.id,
            })
            self.assertEqual(r_tmove.status_code, 200)
            self.assertTrue(r_tmove.json()['ok'])

        # นักเรียนพยายามย้ายเข้ากลุ่ม 2 ที่เต็ม (2/2) -> ต้องปฏิเสธ
        r_full = cs1.post(reverse('core:student_homeroom_duty'), {
            'action': 'student_move_duty_group',
            'ajax': '1',
            'student_id': self.student.id,
            'target_group_id': grp2.id,
        })
        self.assertEqual(r_full.status_code, 400)

        # เช็ค render Tab 1 ทั้งฝั่งครูและนักเรียน
        self.assertEqual(ct.get(reverse('core:homeroom_duty') + '?year=2026&month=7&tab=groups').status_code, 200)
        self.assertEqual(cs1.get(reverse('core:student_homeroom_duty') + '?year=2026&month=7&tab=groups').status_code, 200)

        # 2. TAB 2: รันเลขกลุ่มอัตโนมัติเริ่มจากกลุ่มที่ 2 (กรกฎาคม 2026: 1 ก.ค. เป็นวันพุธ, 2=พฤ, 3=ศ, 6=จ)
        ct.post(reverse('core:homeroom_duty'), {
            'action': 'auto_run_duty_month',
            'tab': 'calendar',
            'year': 2026, 'month': 7,
            'start_group_no': 2,
            'clear_existing': '1',
            'include_carryover': '1',
        })
        d1 = date(2026, 7, 1)
        d2 = date(2026, 7, 2)
        d3 = date(2026, 7, 3)
        d6 = date(2026, 7, 6)
        self.assertEqual(HomeroomDutyAssignment.objects.filter(room_code=self.room.code, duty_date=d1).first().group_no, 2)
        self.assertEqual(HomeroomDutyAssignment.objects.filter(room_code=self.room.code, duty_date=d2).first().group_no, 1)
        self.assertEqual(HomeroomDutyAssignment.objects.filter(room_code=self.room.code, duty_date=d3).first().group_no, 2)

        # 3. ทำเครื่องหมาย 3 สถานะ: ทำเรียบร้อย (d1) / ไม่ทำ (d2 -> เข้าว่าที่+ค้าง) / ไปทำครั้งต่อไป (d3 -> ค้างอย่างเดียว)
        ct.post(reverse('core:homeroom_duty'), {
            'action': 'mark_duty_day_status',
            'year': 2026, 'month': 7,
            'duty_date': d1.isoformat(),
            'new_status': 'done',
        })
        for da in HomeroomDutyAssignment.objects.filter(room_code=self.room.code, duty_date=d1):
            self.assertEqual(da.status, HomeroomDutyAssignment.STATUS_DONE)
            self.assertTrue(da.is_completed)
            self.assertFalse(da.carryover_pending)

        ct.post(reverse('core:homeroom_duty'), {
            'action': 'mark_duty_day_status',
            'year': 2026, 'month': 7,
            'duty_date': d2.isoformat(),
            'new_status': 'not_done',
        })
        # กลุ่ม 1 (self.student, st2) ต้องถูกส่งเข้าว่าที่ และค้างใน list
        self.assertEqual(HomeroomWaitlistEntry.objects.filter(room_code=self.room.code, source_type=HomeroomWaitlistEntry.SOURCE_DUTY).count(), 2)
        for da in HomeroomDutyAssignment.objects.filter(room_code=self.room.code, duty_date=d2):
            self.assertEqual(da.status, HomeroomDutyAssignment.STATUS_NOT_DONE)
            self.assertTrue(da.carryover_pending)

        ct.post(reverse('core:homeroom_duty'), {
            'action': 'mark_duty_day_status',
            'year': 2026, 'month': 7,
            'duty_date': d3.isoformat(),
            'new_status': 'defer_next',
        })
        # กลุ่ม 2 (st3, st4) ค้างใน list แต่ต้องไม่ถูกส่งเข้าว่าที่
        self.assertEqual(HomeroomWaitlistEntry.objects.filter(room_code=self.room.code, source_type=HomeroomWaitlistEntry.SOURCE_DUTY).count(), 2)
        for da in HomeroomDutyAssignment.objects.filter(room_code=self.room.code, duty_date=d3):
            self.assertEqual(da.status, HomeroomDutyAssignment.STATUS_DEFER_NEXT)
            self.assertTrue(da.carryover_pending)

        # รันเดือนถัดไป (สิงหาคม 2026) โดยนำรายการค้างเวรมาจัดก่อน -> ต้องเคลียร์ค้างและใส่ลง 3 ส.ค. / 4 ส.ค. 2026
        ct.post(reverse('core:homeroom_duty'), {
            'action': 'auto_run_duty_month',
            'tab': 'calendar',
            'year': 2026, 'month': 8,
            'start_group_no': 1,
            'clear_existing': '1',
            'include_carryover': '1',
        })
        self.assertEqual(HomeroomDutyAssignment.objects.filter(room_code=self.room.code, carryover_pending=True).count(), 0)
        aug3_das = list(HomeroomDutyAssignment.objects.filter(room_code=self.room.code, duty_date=date(2026, 8, 3)))
        self.assertEqual({d.student_id for d in aug3_das}, {self.student.id, st2.id})

        # 4. แสดงผลรายเดือนให้นักเรียนเห็น: ก่อนเปิด -> ซ่อนปฏิทิน, หลังเปิด -> เห็นปฏิทินและเวรของตน
        r_st_unpub = cs1.get(reverse('core:student_homeroom_duty') + '?year=2026&month=7&tab=calendar')
        self.assertContains(r_st_unpub, 'ยังไม่ได้เปิดแสดงผลปฏิทินเวรประจำวัน')
        ct.post(reverse('core:homeroom_duty'), {'action': 'toggle_month_publish', 'year': 2026, 'month': 7})
        self.assertTrue(HomeroomDutyMonthConfig.objects.get(room_code=self.room.code, year=2026, month=7).is_published)
        r_st_pub = cs1.get(reverse('core:student_homeroom_duty') + '?year=2026&month=7&tab=calendar')
        self.assertContains(r_st_pub, 'กลุ่ม 1')

        # 5. ครูแก้ไขวันธรรมดา (d6) เป็นวันหยุด -> สร้างวันหยุดและล้างเวรวันนั้น, ยกเลิกวันหยุด -> กลับมาเป็นวันธรรมดา
        self.assertTrue(HomeroomDutyAssignment.objects.filter(room_code=self.room.code, duty_date=d6).exists())
        ct.post(reverse('core:homeroom_duty'), {
            'action': 'add_holiday_date',
            'year': 2026, 'month': 7,
            'holiday_date': d6.isoformat(),
            'title': 'วันหยุดพิเศษโรงเรียน',
            'clear_duties': '1',
        })
        hol = HomeroomHoliday.objects.get(room_code=self.room.code, holiday_date=d6)
        self.assertEqual(hol.title, 'วันหยุดพิเศษโรงเรียน')
        self.assertFalse(HomeroomDutyAssignment.objects.filter(room_code=self.room.code, duty_date=d6).exists())

        ct.post(reverse('core:homeroom_duty'), {
            'action': 'remove_holiday_date',
            'year': 2026, 'month': 7,
            'holiday_id': hol.id,
        })
        self.assertFalse(HomeroomHoliday.objects.filter(pk=hol.id).exists())

    def test_homeroom_positions_waitlist_cost_holiday_bg_autoshift_and_carryover_select(self):
        """ทดสอบ: ตำแหน่งล่าสุด/แทนที่-เพิ่ม/ลดว่าที่ตามหน้าที่ + แสดงบนหน้าที่รับผิดชอบ + สีพื้นวันหยุด + เลื่อนวันหยุดอัตโนมัติ + เลือกกลุ่มค้างเวรและรันต่อจากล่าสุด"""
        from datetime import date
        from core.models import (
            HomeroomDutyAssignment, HomeroomDutyGroup, HomeroomDutyGroupMember,
            HomeroomHoliday, HomeroomHolidayType, HomeroomPositionHolder,
            HomeroomWaitlistDuty, HomeroomWaitlistEntry,
        )

        st2 = User.objects.create_user(
            username='51402', password='pw', role=User.ROLE_STUDENT,
            student_id='51402', first_name='สอง', last_name='ห้องเดียว',
            room_code=self.room.code, class_number=2, email='51402@debsirin.ac.th',
        )
        st3 = User.objects.create_user(
            username='51403', password='pw', role=User.ROLE_STUDENT,
            student_id='51403', first_name='สาม', last_name='ห้องเดียว',
            room_code=self.room.code, class_number=3, email='51403@debsirin.ac.th',
        )
        st4 = User.objects.create_user(
            username='51404', password='pw', role=User.ROLE_STUDENT,
            student_id='51404', first_name='สี่', last_name='ห้องเดียว',
            room_code=self.room.code, class_number=4, email='51404@debsirin.ac.th',
        )

        ca = Client()
        ca.force_login(self.admin)
        ca.post(reverse('core:admin_oauth_settings'), {'action': 'save_all', 'homeroom_class_code': self.room.code})

        ct = Client()
        ct.force_login(self.teacher)
        cs1 = Client()
        cs1.force_login(self.student)

        # 1. ตั้งค่าหน้าที่ในว่าที่ + waitlist_cost (เพิ่มและแก้ไข)
        ct.post(reverse('core:homeroom_settings'), {
            'action': 'add_duty',
            'name': 'หัวหน้าห้อง',
            'description': 'ดูแลความเรียบร้อยทั้งห้อง',
            'waitlist_cost': 2,
        })
        ct.post(reverse('core:homeroom_settings'), {
            'action': 'add_duty',
            'name': 'เหรัญญิกห้อง',
            'description': 'ดูแลเงินห้อง',
            'waitlist_cost': 3,
        })
        duty_head = HomeroomWaitlistDuty.objects.get(name='หัวหน้าห้อง')
        duty_treasurer = HomeroomWaitlistDuty.objects.get(name='เหรัญญิกห้อง')
        self.assertEqual(duty_head.waitlist_cost, 2)
        ct.post(reverse('core:homeroom_settings'), {
            'action': 'update_duty',
            'duty_id': duty_treasurer.id,
            'name': 'เหรัญญิกห้อง',
            'description': 'ดูแลบัญชีห้อง',
            'waitlist_cost': 1,
        })
        duty_treasurer.refresh_from_db()
        self.assertEqual(duty_treasurer.waitlist_cost, 1)

        # 2. ส่ง self.student เข้าว่าที่ 3 รายการ -> มอบหมาย "หัวหน้าห้อง" (ใช้ 2 ว่าที่) -> ต้องเหลือค้าง 1 รายการ
        for idx in range(1, 4):
            ct.post(reverse('core:homeroom_waitlist'), {
                'action': 'add_waitlist_entry',
                'student_ids': [self.student.id],
                'reason': f'เหตุผลว่าที่ครั้งที่ {idx}',
            })
        self.assertEqual(
            HomeroomWaitlistEntry.objects.filter(room_code=self.room.code, student=self.student, is_resolved=False).count(),
            3,
        )
        first_entry = HomeroomWaitlistEntry.objects.filter(
            room_code=self.room.code, student=self.student, is_resolved=False
        ).order_by('created_at', 'id').first()
        ct.post(reverse('core:homeroom_waitlist'), {
            'action': 'assign_waitlist_duty',
            'entry_id': first_entry.id,
            'duty_id': duty_head.id,
            'assign_mode': 'replace',
            'assigned_duty_note': 'แต่งตั้งหัวหน้าห้อง',
        })
        self.assertEqual(
            HomeroomWaitlistEntry.objects.filter(room_code=self.room.code, student=self.student, is_resolved=False).count(),
            1,
        )
        # เหตุผลเดิมยังคงอยู่ครบ
        self.assertEqual(
            HomeroomWaitlistEntry.objects.filter(room_code=self.room.code, student=self.student).count(),
            3,
        )
        self.assertTrue(
            HomeroomPositionHolder.objects.filter(
                room_code=self.room.code, duty=duty_head, student=self.student, is_active=True
            ).exists()
        )

        # 3. แทนที่ (replace) ตำแหน่งหัวหน้าห้องให้ st2 -> self.student พ้นตำแหน่งล่าสุด (ว่าที่ยังลดอยู่) และ st2 เป็นตำแหน่งล่าสุดแทน
        ct.post(reverse('core:homeroom_waitlist'), {
            'action': 'assign_position',
            'student_id': st2.id,
            'duty_id': duty_head.id,
            'assign_mode': 'replace',
            'note': 'ผลัดเปลี่ยนหัวหน้าห้อง',
        })
        self.assertFalse(
            HomeroomPositionHolder.objects.filter(
                room_code=self.room.code, duty=duty_head, student=self.student, is_active=True
            ).exists()
        )
        self.assertTrue(
            HomeroomPositionHolder.objects.filter(
                room_code=self.room.code, duty=duty_head, student=st2, is_active=True
            ).exists()
        )
        self.assertEqual(
            HomeroomWaitlistEntry.objects.filter(room_code=self.room.code, student=self.student, is_resolved=False).count(),
            1,
        )

        # เพิ่ม (add) คนเข้าตำแหน่งหัวหน้าห้อง (st3) -> ทั้ง st2 และ st3 ต้องเป็นตำแหน่งล่าสุดพร้อมกัน
        ct.post(reverse('core:homeroom_waitlist'), {
            'action': 'assign_position',
            'student_id': st3.id,
            'duty_id': duty_head.id,
            'assign_mode': 'add',
            'note': 'หัวหน้าห้องร่วม',
        })
        active_head_ids = set(
            HomeroomPositionHolder.objects.filter(
                room_code=self.room.code, duty=duty_head, is_active=True
            ).values_list('student_id', flat=True)
        )
        self.assertEqual(active_head_ids, {st2.id, st3.id})

        # 4. หน้าหน้าที่รับผิดชอบ (ทั้งครูและนักเรียน) แสดงตำแหน่งทั้งหมดด้านบนก่อนเวรประจำวัน (ก่อน nav-tabs)
        r_tduty = ct.get(reverse('core:homeroom_duty') + '?year=2026&month=7&tab=calendar')
        self.assertEqual(r_tduty.status_code, 200)
        t_html = r_tduty.content.decode('utf-8')
        self.assertIn('หัวหน้าห้อง', t_html)
        self.assertIn('เหรัญญิกห้อง', t_html)
        self.assertLess(t_html.index('ตำแหน่งและหน้าที่รับผิดชอบประจำห้อง'), t_html.index('1. กลุ่มเวรประจำวัน'))

        r_sduty = cs1.get(reverse('core:student_homeroom_duty') + '?year=2026&month=7&tab=calendar')
        self.assertEqual(r_sduty.status_code, 200)
        s_html = r_sduty.content.decode('utf-8')
        self.assertIn('หัวหน้าห้อง', s_html)
        self.assertIn('เหรัญญิกห้อง', s_html)
        self.assertLess(s_html.index('ตำแหน่งและหน้าที่รับผิดชอบประจำห้อง'), s_html.index('class="nav nav-tabs'))

        # 5. ตั้งค่าสีพื้นหลังวันหยุด ("เรียนรด.") ทั้งจากหน้าตั้งค่าและหน้าหน้าที่รับผิดชอบ แล้วตรวจว่าแสดงสีพื้นในปฏิทิน
        ht_rd = HomeroomHolidayType.objects.get(name='เรียนรด.')
        ct.post(reverse('core:homeroom_settings'), {
            'action': 'update_holiday_type',
            'type_id': ht_rd.id,
            'color_hex': '#15803d',
            'bg_color_hex': '#bbf7d0',
        })
        ht_rd.refresh_from_db()
        self.assertEqual(ht_rd.bg_color_hex, '#bbf7d0')

        ct.post(reverse('core:homeroom_duty'), {
            'action': 'update_holiday_type_colors',
            'year': 2026, 'month': 7,
            f'color_{ht_rd.id}': '#166534',
            f'bg_color_{ht_rd.id}': '#a7f3d0',
        })
        ht_rd.refresh_from_db()
        self.assertEqual(ht_rd.bg_color_hex, '#a7f3d0')

        # 6. จัดกลุ่มเวร 4 กลุ่ม (คนละ 1 กลุ่ม) แล้วรันเดือน ก.ค. 2026 (ยังไม่กดแสดงผลให้นักเรียนเห็น)
        ct.post(reverse('core:homeroom_duty'), {
            'action': 'setup_duty_groups',
            'tab': 'groups',
            'year': 2026, 'month': 7,
            'slots_per_day': 1,
            'group_count': 4,
        })
        for gno, stu in enumerate([self.student, st2, st3, st4], start=1):
            grp = HomeroomDutyGroup.objects.get(room_code=self.room.code, group_no=gno)
            HomeroomDutyGroupMember.objects.create(group=grp, student=stu, order_no=1)

        ct.post(reverse('core:homeroom_duty'), {
            'action': 'auto_run_duty_month',
            'tab': 'calendar',
            'year': 2026, 'month': 7,
            'start_group_no': 1,
            'clear_existing': '1',
        })
        # ก่อนกำหนดวันหยุด: 1 ก.ค.=G1, 2 ก.ค.=G2, 3 ก.ค.=G3, 6 ก.ค.=G4
        self.assertEqual(HomeroomDutyAssignment.objects.get(room_code=self.room.code, duty_date=date(2026, 7, 1)).group_no, 1)
        self.assertEqual(HomeroomDutyAssignment.objects.get(room_code=self.room.code, duty_date=date(2026, 7, 2)).group_no, 2)
        self.assertEqual(HomeroomDutyAssignment.objects.get(room_code=self.room.code, duty_date=date(2026, 7, 3)).group_no, 3)
        self.assertEqual(HomeroomDutyAssignment.objects.get(room_code=self.room.code, duty_date=date(2026, 7, 6)).group_no, 4)

        # ตั้งวันที่ 2 ก.ค. เป็นวันหยุด "เรียนรด." ขณะที่ยังไม่แสดงผล -> 2 ก.ค. ไม่มีเวร และ G2..G4 เลื่อนไป 3, 6, 7 ก.ค. อัตโนมัติ
        ct.post(reverse('core:homeroom_duty'), {
            'action': 'add_holiday_date',
            'year': 2026, 'month': 7,
            'holiday_date': date(2026, 7, 2).isoformat(),
            'holiday_type_id': ht_rd.id,
            'title': 'เรียนรด.',
        })
        self.assertTrue(HomeroomHoliday.objects.filter(room_code=self.room.code, holiday_date=date(2026, 7, 2)).exists())
        self.assertFalse(HomeroomDutyAssignment.objects.filter(room_code=self.room.code, duty_date=date(2026, 7, 2)).exists())
        self.assertEqual(HomeroomDutyAssignment.objects.get(room_code=self.room.code, duty_date=date(2026, 7, 3)).group_no, 2)
        self.assertEqual(HomeroomDutyAssignment.objects.get(room_code=self.room.code, duty_date=date(2026, 7, 6)).group_no, 3)
        self.assertEqual(HomeroomDutyAssignment.objects.get(room_code=self.room.code, duty_date=date(2026, 7, 7)).group_no, 4)

        # ตรวจว่าสีพื้น #a7f3d0 ปรากฏในปฏิทินครู
        r_tduty_bg = ct.get(reverse('core:homeroom_duty') + '?year=2026&month=7&tab=calendar')
        self.assertContains(r_tduty_bg, 'background-color: #a7f3d0;')

        # 7. ทำเครื่องหมาย 3 ก.ค. (G2) เป็นไม่ทำ และ 6 ก.ค. (G3) เป็นครั้งหน้า เพื่อทดสอบเลือกกลุ่มใน list
        ct.post(reverse('core:homeroom_duty'), {
            'action': 'mark_duty_day_status',
            'year': 2026, 'month': 7,
            'duty_date': date(2026, 7, 3).isoformat(),
            'new_status': 'not_done',
        })
        ct.post(reverse('core:homeroom_duty'), {
            'action': 'mark_duty_day_status',
            'year': 2026, 'month': 7,
            'duty_date': date(2026, 7, 6).isoformat(),
            'new_status': 'defer_next',
        })

        # กดแสดงผล ก.ค. ให้นักเรียนเห็น -> ตรวจสีพื้นในหน้านักเรียน และทดสอบว่าเมื่อแสดงผลแล้วการตั้งวันหยุด 7 ก.ค. จะไม่เลื่อน 8 ก.ค.
        ct.post(reverse('core:homeroom_duty'), {'action': 'toggle_month_publish', 'year': 2026, 'month': 7})
        r_sduty_bg = cs1.get(reverse('core:student_homeroom_duty') + '?year=2026&month=7&tab=calendar')
        self.assertContains(r_sduty_bg, 'background-color: #a7f3d0;')

        jul8_gno_before = HomeroomDutyAssignment.objects.get(room_code=self.room.code, duty_date=date(2026, 7, 8)).group_no
        ct.post(reverse('core:homeroom_duty'), {
            'action': 'add_holiday_date',
            'year': 2026, 'month': 7,
            'holiday_date': date(2026, 7, 7).isoformat(),
            'holiday_type_id': ht_rd.id,
            'title': 'หยุดพิเศษ',
            'clear_duties': '1',
        })
        self.assertFalse(HomeroomDutyAssignment.objects.filter(room_code=self.room.code, duty_date=date(2026, 7, 7)).exists())
        self.assertEqual(
            HomeroomDutyAssignment.objects.get(room_code=self.room.code, duty_date=date(2026, 7, 8)).group_no,
            jul8_gno_before,
        )

        # หาเลขกลุ่มล่าสุดของเดือน ก.ค. 2026 เพื่อตรวจสอบลำดับต่อจากครั้งล่าสุดในเดือน ส.ค. 2026
        last_july_gno = HomeroomDutyAssignment.objects.filter(
            room_code=self.room.code, duty_date__year=2026, duty_date__month=7, group_no__gt=0
        ).order_by('-duty_date', '-id').first().group_no
        expected_next_gno = (last_july_gno % 4) + 1

        r_aug_get = ct.get(reverse('core:homeroom_duty') + '?year=2026&month=8&tab=calendar')
        self.assertEqual(r_aug_get.status_code, 200)
        self.assertContains(r_aug_get, f'ต่อด้วยกลุ่ม {expected_next_gno}')

        # รัน ส.ค. 2026 โดยเลือกจาก list เฉพาะกลุ่ม G3 (6 ก.ค.) ไม่เลือก G2 (3 ก.ค.) และให้ต่อจากครั้งล่าสุดอัตโนมัติ
        ct.post(reverse('core:homeroom_duty'), {
            'action': 'auto_run_duty_month',
            'tab': 'calendar',
            'year': 2026, 'month': 8,
            'clear_existing': '1',
            'carryover_selection_mode': 'explicit',
            'selected_carryover_batches': [f'{date(2026, 7, 6).isoformat()}|3'],
            'use_auto_next_group': '1',
        })
        # 3 ส.ค. (วันทำการแรก) ต้องเป็นกลุ่ม 3 ที่เลือกมาจาก list
        aug3_da = HomeroomDutyAssignment.objects.get(room_code=self.room.code, duty_date=date(2026, 8, 3))
        self.assertEqual(aug3_da.group_no, 3)
        self.assertEqual(aug3_da.student_id, st3.id)
        # 4 ส.ค. (วันทำการที่สอง) ต้องเป็นลำดับต่อจากครั้งล่าสุดในเดือน ก.ค.
        aug4_da = HomeroomDutyAssignment.objects.get(room_code=self.room.code, duty_date=date(2026, 8, 4))
        self.assertEqual(aug4_da.group_no, expected_next_gno)
        # กลุ่ม 2 ที่ไม่ได้ทำเครื่องหมาย ต้องยังคงค้างอยู่ใน list
        self.assertTrue(
            HomeroomDutyAssignment.objects.filter(
                room_code=self.room.code, duty_date=date(2026, 7, 3), carryover_pending=True
            ).exists()
        )

    def test_homeroom_profile_field_edit_and_preview_sandbox_and_teacher_edit(self):
        """ทดสอบ: แก้ไขหัวข้อแบบกรอกรายละเอียดส่วนตัว + เปิดดูและทดลองกรอก (Sandbox) + ครูแก้ไขข้อมูลนักเรียน"""
        from core.models import HomeroomProfileField, HomeroomStudentProfile

        ca = Client()
        ca.force_login(self.admin)
        ca.post(reverse('core:admin_oauth_settings'), {'action': 'save_all', 'homeroom_class_code': self.room.code})

        ct = Client()
        ct.force_login(self.teacher)
        cs = Client()
        cs.force_login(self.student)

        # สร้างหัวข้อเพิ่มเติมเพื่อทดสอบการแก้ไข (update_profile_field)
        ct.post(reverse('core:homeroom_settings'), {
            'action': 'add_profile_field',
            'order_no': 51,
            'section_name': 'หมวด 1: ข้อมูลส่วนตัวและสุขภาพ',
            'label': 'ขนาดเสื้อเดิม',
            'field_type': 'text',
            'placeholder': 'S/M/L',
            'is_required': '1',
        })
        pf = HomeroomProfileField.objects.get(label='ขนาดเสื้อเดิม')

        r_upd = ct.post(reverse('core:homeroom_settings'), {
            'action': 'update_profile_field',
            'field_id': pf.id,
            'order_no': 99,
            'section_name': 'หมวด 6: เป้าหมายการเรียน ระเบียบ และบทบาทในห้องเรียน',
            'label': 'ขนาดเสื้อกิจกรรมห้อง',
            'field_type': 'select',
            'options_text': 'ตัวเลือก A\nตัวเลือก B',
            'placeholder': 'เลือกไซส์',
            'is_required': '0',
            'is_active': '1',
        })
        self.assertEqual(r_upd.status_code, 302)
        pf.refresh_from_db()
        self.assertEqual(pf.label, 'ขนาดเสื้อกิจกรรมห้อง')
        self.assertEqual(pf.field_type, 'select')
        self.assertEqual(pf.get_options_list(), ['ตัวเลือก A', 'ตัวเลือก B'])
        self.assertFalse(pf.is_required)
        self.assertEqual(pf.order_no, 99)

        r_set = ct.get(reverse('core:homeroom_settings'))
        self.assertEqual(r_set.status_code, 200)
        self.assertContains(r_set, 'ดูตัวอย่างฟอร์ม')
        self.assertContains(r_set, 'openEditProfileFieldModal(this)')

        # เปิดดูหน้าทดลองกรอกแบบฟอร์ม (Sandbox)
        r_prev = ct.get(reverse('core:homeroom_profile_preview'))
        self.assertEqual(r_prev.status_code, 200)
        self.assertContains(r_prev, 'ขนาดเสื้อกิจกรรมห้อง')
        self.assertContains(r_prev, 'ตัวเลือก A')

        # ทดลองกรอกใน Sandbox (ต้องเก็บใน session และไม่สร้าง/แก้ HomeroomStudentProfile จริง)
        before_prof_count = HomeroomStudentProfile.objects.count()
        r_test = ct.post(reverse('core:homeroom_profile_preview'), {
            'action': 'test_submit',
            'field_nickname': 'ทดสอบซานด์บ็อกซ์',
            f'field_{pf.field_key}': 'ตัวเลือก B',
        })
        self.assertEqual(r_test.status_code, 302)
        self.assertEqual(HomeroomStudentProfile.objects.count(), before_prof_count)
        self.assertFalse(HomeroomStudentProfile.objects.filter(nickname='ทดสอบซานด์บ็อกซ์').exists())

        r_prev2 = ct.get(reverse('core:homeroom_profile_preview'))
        self.assertContains(r_prev2, 'ทดสอบซานด์บ็อกซ์')
        self.assertContains(r_prev2, 'ล้างค่าที่ทดลองกรอก')

        ct.post(reverse('core:homeroom_profile_preview'), {'action': 'reset_preview'})
        r_prev3 = ct.get(reverse('core:homeroom_profile_preview'))
        self.assertNotContains(r_prev3, 'ทดสอบซานด์บ็อกซ์')

        # ครูแก้ไขรายละเอียดส่วนตัวของนักเรียนจริงผ่านหน้า preview?student_id=...
        r_st_edit = ct.post(reverse('core:homeroom_profile_preview'), {
            'action': 'save_student_profile',
            'student_id': self.student.id,
            'field_nickname': 'พี่เอก',
            f'field_{pf.field_key}': 'ตัวเลือก A',
        })
        self.assertEqual(r_st_edit.status_code, 302)
        prof_st = HomeroomStudentProfile.objects.get(student=self.student)
        self.assertEqual(prof_st.nickname, 'พี่เอก')
        self.assertEqual(prof_st.get_answers_dict().get(pf.field_key), 'ตัวเลือก A')

        # นักเรียนต้องเข้าหน้า preview ของครูไม่ได้
        r_stu_blk = cs.get(reverse('core:homeroom_profile_preview'))
        self.assertEqual(r_stu_blk.status_code, 302)
        self.assertIn(reverse('core:student_dashboard'), r_stu_blk.url)

    def test_homeroom_waitlist_dropdown_edit_and_lock_after_replace(self):
        """ทดสอบ: ตารางว่าที่แบบ Dropdown + มอบหมายแล้วเปลี่ยนเป็นแก้ไข + แทนที่แล้วนำปุ่มแก้ไขออกและล็อก"""
        from core.models import (
            HomeroomPositionHolder, HomeroomStudentProfile,
            HomeroomWaitlistDuty, HomeroomWaitlistEntry,
        )

        st2 = User.objects.create_user(
            username='51402', password='pw', role=User.ROLE_STUDENT,
            student_id='51402', first_name='สอง', last_name='ห้องเดียว',
            room_code=self.room.code, class_number=2, email='51402@debsirin.ac.th',
        )
        HomeroomStudentProfile.objects.create(student=self.student, nickname='ต้น')

        ca = Client()
        ca.force_login(self.admin)
        ca.post(reverse('core:admin_oauth_settings'), {'action': 'save_all', 'homeroom_class_code': self.room.code})

        ct = Client()
        ct.force_login(self.teacher)
        cs = Client()
        cs.force_login(self.student)

        ct.post(reverse('core:homeroom_settings'), {
            'action': 'add_duty',
            'name': 'หัวหน้าห้อง',
            'waitlist_cost': 1,
        })
        ct.post(reverse('core:homeroom_settings'), {
            'action': 'add_duty',
            'name': 'รองหัวหน้าห้อง',
            'waitlist_cost': 2,
        })
        duty_head = HomeroomWaitlistDuty.objects.get(name='หัวหน้าห้อง')
        duty_vice = HomeroomWaitlistDuty.objects.get(name='รองหัวหน้าห้อง')

        # เพิ่ม 2 ว่าที่ให้ self.student
        for i in (1, 2):
            ct.post(reverse('core:homeroom_waitlist'), {
                'action': 'add_waitlist_entry',
                'student_ids': [self.student.id],
                'reason': f'ว่าที่รอบ {i}',
            })
        entries = list(
            HomeroomWaitlistEntry.objects.filter(room_code=self.room.code, student=self.student).order_by('created_at', 'id')
        )
        e1, e2 = entries[0], entries[1]

        # 1. หน้าตารางว่าที่แบบ Dropdown แสดง ชื่อ นามสกุล ชื่อเล่น เลขที่ เลขประจำตัว (จำนวนว่าที่)
        r_wl = ct.get(reverse('core:homeroom_waitlist'))
        self.assertEqual(r_wl.status_code, 200)
        self.assertContains(r_wl, f'wlDetail_{self.student.id}')
        self.assertContains(r_wl, '(ต้น)')
        self.assertContains(r_wl, '(2 ว่าที่)')

        r_st_wl = cs.get(reverse('core:student_homeroom_waitlist'))
        self.assertEqual(r_st_wl.status_code, 200)
        self.assertContains(r_st_wl, f'stWlDetail_{self.student.id}')

        # 2. มอบหมาย e1 เป็นหัวหน้าห้อง (ใช้ 1 ว่าที่) -> ห้ามกดมอบหมายซ้ำได้อีก และเปลี่ยนเป็นปุ่มแก้ไข
        ct.post(reverse('core:homeroom_waitlist'), {
            'action': 'assign_waitlist_duty',
            'entry_id': e1.id,
            'duty_id': duty_head.id,
            'assign_mode': 'replace',
            'assigned_duty_note': 'มอบหมายครั้งแรก',
        })
        e1.refresh_from_db()
        self.assertTrue(e1.is_resolved)
        self.assertIsNotNone(e1.position_holder)
        self.assertTrue(e1.position_holder.is_active)

        # พยายามกดมอบหมายซ้ำบน e1 -> ต้องถูกปฏิเสธ ไม่เปลี่ยน duty
        ct.post(reverse('core:homeroom_waitlist'), {
            'action': 'assign_waitlist_duty',
            'entry_id': e1.id,
            'duty_id': duty_vice.id,
            'assign_mode': 'replace',
        })
        e1.refresh_from_db()
        self.assertEqual(e1.assigned_duty_id, duty_head.id)

        r_wl_after_assign = ct.get(reverse('core:homeroom_waitlist') + f'?open={self.student.id}')
        html_after_assign = r_wl_after_assign.content.decode('utf-8')
        self.assertIn(f'editEntryForm_{e1.id}', html_after_assign)
        self.assertNotIn(f'<input type="hidden" name="action" value="assign_waitlist_duty">\n                    <input type="hidden" name="entry_id" value="{e1.id}">', html_after_assign)

        # 3. กดแก้ไข e1 เปลี่ยนเป็น รองหัวหน้าห้อง (ใช้ 2 ว่าที่) -> ต้องอัปเดตตำแหน่งและลด e2 ไปด้วยอัตโนมัติ (ค้างเหลือ 0)
        ct.post(reverse('core:homeroom_waitlist'), {
            'action': 'edit_waitlist_duty',
            'entry_id': e1.id,
            'duty_id': duty_vice.id,
            'assign_mode': 'replace',
            'assigned_duty_note': 'แก้เป็นรองหัวหน้า',
        })
        e1.refresh_from_db()
        e2.refresh_from_db()
        self.assertEqual(e1.assigned_duty_id, duty_vice.id)
        self.assertTrue(e2.is_resolved)
        self.assertEqual(e2.assigned_duty_id, duty_vice.id)
        self.assertEqual(
            HomeroomWaitlistEntry.objects.filter(room_code=self.room.code, student=self.student, is_resolved=False).count(),
            0,
        )

        # 4. แทนที่ self.student ในตำแหน่งรองหัวหน้าห้องด้วย st2 -> ปุ่มแก้ไขของ e1 ต้องหายไปและถูก Lock ทั้ง UI และ Backend
        ct.post(reverse('core:homeroom_waitlist'), {
            'action': 'assign_position',
            'student_id': st2.id,
            'duty_id': duty_vice.id,
            'assign_mode': 'replace',
            'note': 'ให้ st2 แทนที่',
        })
        holder_old = HomeroomPositionHolder.objects.get(pk=e1.position_holder_id)
        self.assertFalse(holder_old.is_active)

        r_wl_locked = ct.get(reverse('core:homeroom_waitlist') + f'?open={self.student.id}')
        html_locked = r_wl_locked.content.decode('utf-8')
        self.assertNotIn(f'editEntryForm_{e1.id}', html_locked)
        self.assertIn('ทำหน้าที่ไปแล้ว (ถูกแทนที่/พ้นตำแหน่งแล้ว)', html_locked)

        # ยิง POST แก้ไข e1 หลังถูกแทนที่ -> ต้องถูกบล็อก
        ct.post(reverse('core:homeroom_waitlist'), {
            'action': 'edit_waitlist_duty',
            'entry_id': e1.id,
            'duty_id': duty_head.id,
            'assign_mode': 'replace',
        })
        e1.refresh_from_db()
        self.assertEqual(e1.assigned_duty_id, duty_vice.id)
        self.assertFalse(
            HomeroomPositionHolder.objects.filter(
                room_code=self.room.code, student=self.student, duty=duty_head, is_active=True
            ).exists()
        )

        # ถ้าจะกลับมาทำงานใหม่ ต้องมีว่าที่ใหม่แล้วมอบหมายจากว่าที่ใหม่
        ct.post(reverse('core:homeroom_waitlist'), {
            'action': 'add_waitlist_entry',
            'student_ids': [self.student.id],
            'reason': 'ว่าที่ใหม่รอบกลับมา',
        })
        e3 = HomeroomWaitlistEntry.objects.filter(
            room_code=self.room.code, student=self.student, is_resolved=False
        ).first()
        ct.post(reverse('core:homeroom_waitlist'), {
            'action': 'assign_waitlist_duty',
            'entry_id': e3.id,
            'duty_id': duty_head.id,
            'assign_mode': 'replace',
        })
        self.assertTrue(
            HomeroomPositionHolder.objects.filter(
                room_code=self.room.code, student=self.student, duty=duty_head, is_active=True
            ).exists()
        )

    def test_homeroom_waitlist_filters_dropdown_style_and_workgroup_drag_drop(self):
        """ทดสอบ: สีพื้น Dropdown เมื่อเปิด + ตัวกรองหลายเงื่อนไขหน้าว่าที่ + กลุ่มงาน Drag&Drop และเปิด/ปิดเลือกเอง"""
        from core.models import (
            HomeroomStudentProfile, HomeroomWaitlistDuty, HomeroomWaitlistEntry,
            HomeroomWorkGroupMember, HomeroomWorkGroupSet,
        )

        st2 = User.objects.create_user(
            username='51402', password='pw', role=User.ROLE_STUDENT,
            student_id='51402', first_name='สอง', last_name='ห้องเดียว',
            room_code=self.room.code, class_number=2, email='51402@debsirin.ac.th',
        )
        st3 = User.objects.create_user(
            username='51403', password='pw', role=User.ROLE_STUDENT,
            student_id='51403', first_name='สาม', last_name='ห้องเดียว',
            room_code=self.room.code, class_number=3, email='51403@debsirin.ac.th',
        )
        HomeroomStudentProfile.objects.create(student=self.student, nickname='หนึ่งนิก')
        HomeroomStudentProfile.objects.create(student=st2, nickname='สองนิก')
        HomeroomStudentProfile.objects.create(student=st3, nickname='สามนิก')

        ca = Client()
        ca.force_login(self.admin)
        ca.post(reverse('core:admin_oauth_settings'), {'action': 'save_all', 'homeroom_class_code': self.room.code})

        ct = Client()
        ct.force_login(self.teacher)
        cs1 = Client()
        cs1.force_login(self.student)

        ct.post(reverse('core:homeroom_settings'), {'action': 'add_duty', 'name': 'หัวหน้าห้อง', 'waitlist_cost': 1})
        ct.post(reverse('core:homeroom_settings'), {'action': 'add_duty', 'name': 'เหรัญญิก', 'waitlist_cost': 1})
        duty_head = HomeroomWaitlistDuty.objects.get(name='หัวหน้าห้อง')
        duty_treasurer = HomeroomWaitlistDuty.objects.get(name='เหรัญญิก')

        # self.student: 1 entry (poll) -> มอบหมายหัวหน้าห้อง แล้วถูกแทนที่ด้วย st2 (locked_replaced)
        e_s1 = HomeroomWaitlistEntry.objects.create(
            academic_year='2569', room_code=self.room.code, student=self.student,
            reason='ไม่โหวตโพล', source_type=HomeroomWaitlistEntry.SOURCE_POLL,
        )
        ct.post(reverse('core:homeroom_waitlist'), {
            'action': 'assign_waitlist_duty',
            'entry_id': e_s1.id,
            'duty_id': duty_head.id,
            'assign_mode': 'replace',
        })
        # st2: แทนที่หัวหน้าห้อง แล้วค้าง 2 ว่าที่ (duty)
        ct.post(reverse('core:homeroom_waitlist'), {
            'action': 'assign_position',
            'student_id': st2.id,
            'duty_id': duty_head.id,
            'assign_mode': 'replace',
        })
        for idx in (1, 2):
            HomeroomWaitlistEntry.objects.create(
                academic_year='2569', room_code=self.room.code, student=st2,
                reason=f'ไม่ทำเวรครั้งที่ {idx}', source_type=HomeroomWaitlistEntry.SOURCE_DUTY,
            )
        # st3: มอบหมายเหรัญญิก + ค้าง 1 (manual)
        HomeroomWaitlistEntry.objects.create(
            academic_year='2569', room_code=self.room.code, student=st3,
            reason='มาสาย', source_type=HomeroomWaitlistEntry.SOURCE_MANUAL,
        )
        ct.post(reverse('core:homeroom_waitlist'), {
            'action': 'assign_position',
            'student_id': st3.id,
            'duty_id': duty_treasurer.id,
            'assign_mode': 'replace',
        })
        HomeroomWaitlistEntry.objects.create(
            academic_year='2569', room_code=self.room.code, student=st3,
            reason='ค้างเพิ่มเติม', source_type=HomeroomWaitlistEntry.SOURCE_MANUAL,
        )

        # 1. สีพื้น Dropdown เมื่อเปิด ต้องต่างกับพื้นปกติ
        r_wl = ct.get(reverse('core:homeroom_waitlist'))
        self.assertContains(r_wl, '.wl-detail-panel')
        self.assertContains(r_wl, '#eef6ff')
        r_st_wl = cs1.get(reverse('core:student_homeroom_waitlist'))
        self.assertContains(r_st_wl, '.wl-detail-panel')
        self.assertContains(r_st_wl, '#eef6ff')

        # 2. ทดสอบ Filter หลายเงื่อนไขหน้าว่าที่ (ครู)
        # 2.1 ค้นหาจากชื่อเล่น
        r_q = ct.get(reverse('core:homeroom_waitlist') + '?q=สองนิก').content.decode('utf-8')
        self.assertIn('wlRow_' + str(st2.id), r_q)
        self.assertNotIn('wlRow_' + str(self.student.id), r_q)
        self.assertNotIn('wlRow_' + str(st3.id), r_q)

        # 2.2 กรองตามหน้าที่ (เหรัญญิก -> เฉพาะ st3)
        r_duty = ct.get(reverse('core:homeroom_waitlist') + f'?duty_id={duty_treasurer.id}').content.decode('utf-8')
        self.assertIn('wlRow_' + str(st3.id), r_duty)
        self.assertNotIn('wlRow_' + str(st2.id), r_duty)

        # 2.3 กรองมีตำแหน่งล่าสุด vs ยังไม่มีตำแหน่ง
        r_active = ct.get(reverse('core:homeroom_waitlist') + '?duty_id=active_any').content.decode('utf-8')
        self.assertIn('wlRow_' + str(st2.id), r_active)
        self.assertIn('wlRow_' + str(st3.id), r_active)
        self.assertNotIn('wlRow_' + str(self.student.id), r_active)

        r_nopos = ct.get(reverse('core:homeroom_waitlist') + '?duty_id=no_position').content.decode('utf-8')
        self.assertIn('wlRow_' + str(self.student.id), r_nopos)
        self.assertNotIn('wlRow_' + str(st2.id), r_nopos)

        # 2.4 กรองสถานะ (has_pending / locked_replaced) + source_type + min_pending + รวมหลายเงื่อนไข
        r_locked = ct.get(reverse('core:homeroom_waitlist') + '?status_filter=locked_replaced').content.decode('utf-8')
        self.assertIn('wlRow_' + str(self.student.id), r_locked)
        self.assertNotIn('wlRow_' + str(st2.id), r_locked)

        r_combo = ct.get(reverse('core:homeroom_waitlist') + '?status_filter=has_pending&source_type=duty&min_pending=2').content.decode('utf-8')
        self.assertIn('wlRow_' + str(st2.id), r_combo)
        self.assertNotIn('wlRow_' + str(st3.id), r_combo)

        # 2.5 ทดสอบ Filter ฝั่งนักเรียน
        r_s_filt = cs1.get(reverse('core:student_homeroom_waitlist') + f'?duty_id={duty_treasurer.id}&status_filter=has_pending').content.decode('utf-8')
        self.assertIn(f'stWlDetail_{st3.id}', r_s_filt)
        self.assertNotIn(f'stWlDetail_{st2.id}', r_s_filt)

        # 3. กลุ่มงาน: Drag & Drop + เปิด/ปิดให้นักเรียนเลือกเอง
        ct.post(reverse('core:homeroom_groups'), {
            'action': 'create_group_set',
            'title': 'โครงงานกลุ่มย่อย',
            'group_count': 2,
            'max_members': 1,
            'selection_open': '1',
        })
        gset = HomeroomWorkGroupSet.objects.get(title='โครงงานกลุ่มย่อย')
        wg1 = gset.groups.get(group_no=1)
        wg2 = gset.groups.get(group_no=2)

        # นักเรียนลากตัวเองเข้า wg1 (200 OK)
        r_smove = cs1.post(reverse('core:student_homeroom_groups'), {
            'action': 'student_move_work_group',
            'ajax': '1',
            'group_set_id': gset.id,
            'student_id': self.student.id,
            'target_group_id': wg1.id,
        })
        self.assertEqual(r_smove.status_code, 200)
        self.assertTrue(r_smove.json()['ok'])
        self.assertTrue(HomeroomWorkGroupMember.objects.filter(group=wg1, student=self.student).exists())

        # นักเรียนพยายามลากเพื่อน (st2) -> 403 Forbidden
        r_sblk = cs1.post(reverse('core:student_homeroom_groups'), {
            'action': 'student_move_work_group',
            'ajax': '1',
            'group_set_id': gset.id,
            'student_id': st2.id,
            'target_group_id': wg2.id,
        })
        self.assertEqual(r_sblk.status_code, 403)

        # ครูย้าย st2 เข้า wg2 -> 200 OK
        r_tmove = ct.post(reverse('core:homeroom_groups'), {
            'action': 'move_work_group_member',
            'ajax': '1',
            'group_set_id': gset.id,
            'student_id': st2.id,
            'target_group_id': wg2.id,
        })
        self.assertEqual(r_tmove.status_code, 200)

        # นักเรียนพยายามลากเข้า wg2 ที่เต็ม (1/1) -> 400
        r_sfull = cs1.post(reverse('core:student_homeroom_groups'), {
            'action': 'student_move_work_group',
            'ajax': '1',
            'group_set_id': gset.id,
            'student_id': self.student.id,
            'target_group_id': wg2.id,
        })
        self.assertEqual(r_sfull.status_code, 400)

        # นักเรียนลากตัวเองออกจากกลุ่ม (target_group_id=0) -> 200 OK
        r_sleave = cs1.post(reverse('core:student_homeroom_groups'), {
            'action': 'student_move_work_group',
            'ajax': '1',
            'group_set_id': gset.id,
            'student_id': self.student.id,
            'target_group_id': 0,
        })
        self.assertEqual(r_sleave.status_code, 200)
        self.assertFalse(HomeroomWorkGroupMember.objects.filter(group__group_set=gset, student=self.student).exists())

        # ครูปิดไม่ให้นักเรียนเลือกเอง -> นักเรียนย้ายไม่ได้ (403), แต่ครูย้ายให้ได้ (200)
        ct.post(reverse('core:homeroom_groups'), {'action': 'toggle_group_open', 'group_set_id': gset.id})
        gset.refresh_from_db()
        self.assertFalse(gset.selection_open)

        r_sclosed = cs1.post(reverse('core:student_homeroom_groups'), {
            'action': 'student_move_work_group',
            'ajax': '1',
            'group_set_id': gset.id,
            'student_id': self.student.id,
            'target_group_id': wg1.id,
        })
        self.assertEqual(r_sclosed.status_code, 403)

        r_tmove_closed = ct.post(reverse('core:homeroom_groups'), {
            'action': 'move_work_group_member',
            'ajax': '1',
            'group_set_id': gset.id,
            'student_id': self.student.id,
            'target_group_id': wg1.id,
        })
        self.assertEqual(r_tmove_closed.status_code, 200)
        self.assertTrue(HomeroomWorkGroupMember.objects.filter(group=wg1, student=self.student).exists())

    def test_homeroom_profile_tabs_autosave_next_waitlist_14rooms_and_icons(self):
        """ทดสอบ: กรอกรายละเอียดส่วนตัวแบบ Tab + บันทึกอัตโนมัติรายหมวด + กด NEXT ไม่ครบ/ไม่ถูกต้องเข้าว่าที่อัตโนมัติ + ม.1-3 มี 14 ห้องและเด็กใหม่ + ปุ่มไอคอนปากกา/ถังขยะ/Toggle"""
        from core.models import (
            HomeroomPoll, HomeroomProfileField, HomeroomStudentProfile,
            HomeroomWaitlistDuty, HomeroomWaitlistEntry, HomeroomWorkGroupSet,
        )

        ca = Client()
        ca.force_login(self.admin)
        ca.post(reverse('core:admin_oauth_settings'), {'action': 'save_all', 'homeroom_class_code': self.room.code})

        ct = Client()
        ct.force_login(self.teacher)
        cs = Client()
        cs.force_login(self.student)

        # 1. โหลดฟอร์ม 50 ข้อ และตรวจว่า m1_room, m2_room, m3_room เป็น select ที่มี 1..14 + เด็กใหม่
        ct.post(reverse('core:homeroom_settings'), {'action': 'load_standard_profile_fields'})
        expected_rooms = [str(i) for i in range(1, 15)] + ['เด็กใหม่']
        for fkey in ('m1_room', 'm2_room', 'm3_room'):
            pf = HomeroomProfileField.objects.get(field_key=fkey)
            self.assertEqual(pf.field_type, HomeroomProfileField.TYPE_SELECT)
            self.assertEqual(pf.get_options_list(), expected_rooms)

        # 2. หน้านักเรียนแสดงเป็น Tab รายหมวด + ปุ่ม NEXT + ตัวเลือก 14 ห้อง & เด็กใหม่
        r_get = cs.get(reverse('core:student_homeroom_profile'))
        self.assertEqual(r_get.status_code, 200)
        self.assertContains(r_get, 'id="hrProfileSectionTabs"')
        self.assertContains(r_get, 'NEXT &raquo;')
        self.assertContains(r_get, '>14</option>')
        self.assertContains(r_get, '>เด็กใหม่</option>')

        # 3. Auto-save หมวด 1 (section_index=0) แบบกรอกบางส่วน -> ต้องบันทึกและยังไม่ส่งเข้าว่าที่
        r_auto = cs.post(reverse('core:student_homeroom_profile'), {
            'action': 'autosave_section',
            'ajax': '1',
            'section_index': 0,
            'field_nickname': 'ออโต้เซฟ',
            'field_phone': 'abc',
        })
        self.assertEqual(r_auto.status_code, 200)
        j_auto = r_auto.json()
        self.assertTrue(j_auto['ok'])
        self.assertFalse(j_auto['valid'])
        self.assertEqual(HomeroomStudentProfile.objects.get(student=self.student).nickname, 'ออโต้เซฟ')
        self.assertEqual(
            HomeroomWaitlistEntry.objects.filter(
                room_code=self.room.code, student=self.student, source_type=HomeroomWaitlistEntry.SOURCE_PROFILE
            ).count(),
            0,
        )

        # 4. กด NEXT หมวด 1 (section_index=0) ขณะที่กรอกไม่ครบ/เบอร์โทรไม่ถูกต้อง -> ต้องเข้าว่าที่อัตโนมัติ
        r_next_bad = cs.post(reverse('core:student_homeroom_profile'), {
            'action': 'next_section',
            'ajax': '1',
            'section_index': 0,
            'field_nickname': 'ออโต้เซฟ',
            'field_phone': 'abc',
        })
        self.assertEqual(r_next_bad.status_code, 200)
        j_bad = r_next_bad.json()
        self.assertTrue(j_bad['ok'])
        self.assertFalse(j_bad['valid'])
        self.assertTrue(j_bad['waitlisted'])
        self.assertEqual(j_bad['next_index'], 1)
        self.assertEqual(
            HomeroomWaitlistEntry.objects.filter(
                room_code=self.room.code, student=self.student, source_type=HomeroomWaitlistEntry.SOURCE_PROFILE
            ).count(),
            1,
        )

        # 5. กรอกหมวด 2 (section_index=1) ครบถ้วนถูกต้อง (ใช้ห้อง 14 และ เด็กใหม่) แล้วกด NEXT -> ต้องผ่านโดยไม่เข้าว่าที่เพิ่ม
        r_next_ok = cs.post(reverse('core:student_homeroom_profile'), {
            'action': 'next_section',
            'ajax': '1',
            'section_index': 1,
            'field_m1_room': '14',
            'field_m2_room': 'เด็กใหม่',
            'field_m3_room': '1',
            'field_m_ton_gpax': '3.85',
            'field_prev_school': '-',
            'field_study_plan': 'วิศวะ',
        })
        self.assertEqual(r_next_ok.status_code, 200)
        j_ok = r_next_ok.json()
        self.assertTrue(j_ok['ok'])
        self.assertTrue(j_ok['valid'])
        self.assertFalse(j_ok['waitlisted'])
        ans_saved = HomeroomStudentProfile.objects.get(student=self.student).get_answers_dict()
        self.assertEqual(ans_saved.get('m1_room'), '14')
        self.assertEqual(ans_saved.get('m2_room'), 'เด็กใหม่')
        self.assertEqual(
            HomeroomWaitlistEntry.objects.filter(
                room_code=self.room.code, student=self.student, source_type=HomeroomWaitlistEntry.SOURCE_PROFILE
            ).count(),
            1,
        )

        # 6. Sandbox preview กด NEXT ไม่ครบ -> คืน would_waitlist=True โดยไม่เพิ่มว่าที่จริง
        wl_before = HomeroomWaitlistEntry.objects.count()
        r_prev_next = ct.post(reverse('core:homeroom_profile_preview'), {
            'action': 'next_section',
            'ajax': '1',
            'section_index': 0,
            'field_nickname': 'พรีวิว',
        })
        self.assertEqual(r_prev_next.status_code, 200)
        self.assertTrue(r_prev_next.json()['would_waitlist'])
        self.assertEqual(HomeroomWaitlistEntry.objects.count(), wl_before)

        # 7. ตรวจปุ่มไอคอน ปากกา/ถังขยะ และ Toggle switch ในหน้าต่าง ๆ
        r_set = ct.get(reverse('core:homeroom_settings'))
        self.assertContains(r_set, 'bi-pencil-fill')
        self.assertContains(r_set, 'bi-trash-fill')
        self.assertContains(r_set, 'form-switch')

        duty = HomeroomWaitlistDuty.objects.create(name='ตำแหน่งตรวจไอคอน', waitlist_cost=1)
        wl_e = HomeroomWaitlistEntry.objects.filter(room_code=self.room.code, student=self.student).first()
        ct.post(reverse('core:homeroom_waitlist'), {
            'action': 'assign_waitlist_duty',
            'entry_id': wl_e.id,
            'duty_id': duty.id,
            'assign_mode': 'replace',
        })
        r_wl = ct.get(reverse('core:homeroom_waitlist') + f'?open={self.student.id}')
        self.assertContains(r_wl, 'bi-pencil-fill')
        self.assertContains(r_wl, 'bi-trash-fill')

        HomeroomWorkGroupSet.objects.create(academic_year='2569', room_code=self.room.code, title='กลุ่มเช็คไอคอน')
        r_grp = ct.get(reverse('core:homeroom_groups'))
        self.assertContains(r_grp, 'form-switch')
        self.assertContains(r_grp, 'bi-trash-fill')

        HomeroomPoll.objects.create(academic_year='2569', room_code=self.room.code, title='โพลเช็คไอคอน')
        r_poll = ct.get(reverse('core:homeroom_polls'))
        self.assertContains(r_poll, 'form-switch')
        self.assertContains(r_poll, 'bi-trash-fill')

    def test_homeroom_workgroup_capacity_edit_overflow_and_set_edit_toggle(self):
        """ทดสอบ: กลุ่มงานปรับแก้ไขจำนวนคนได้, แสดงยอดรวมที่นั่งเกิน/ขาด/พอดี, ปุ่มว่าที่ในกลุ่มแสดงหลังกด SET เท่านั้น, ปุ่มยังไม่มีกลุ่มมีตลอด, SET เปลี่ยนเป็น EDIT"""
        from core.models import (
            HomeroomWaitlistEntry, HomeroomWorkGroup,
            HomeroomWorkGroupMember, HomeroomWorkGroupSet,
        )

        ca = Client()
        ca.force_login(self.admin)
        ca.post(reverse('core:admin_oauth_settings'), {'action': 'save_all', 'homeroom_class_code': self.room.code})

        st2 = User.objects.create_user(
            username='51402',
            password='pw',
            role='student',
            student_id='51402',
            first_name='คนที่สอง',
            last_name='ทดสอบ',
            classroom=self.room,
            room_code=self.room.code,
            class_number=2,
        )

        ct = Client()
        ct.force_login(self.teacher)
        cs2 = Client()
        cs2.force_login(st2)

        # 1. สร้างชุดกลุ่มงาน 2 กลุ่ม × 2 คน = ที่นั่งรวม 4 คน (นักเรียนมี 2 คน -> เกิน +2 คน)
        ct.post(reverse('core:homeroom_groups'), {
            'action': 'create_group_set',
            'title': 'กลุ่มทดลองปรับจำนวน',
            'group_count': 2,
            'max_members': 2,
            'selection_open': '1',
        })
        gset = HomeroomWorkGroupSet.objects.get(title='กลุ่มทดลองปรับจำนวน')
        grp1 = gset.groups.get(group_no=1)
        grp2 = gset.groups.get(group_no=2)
        self.assertFalse(gset.is_set)

        # จัด self.student เข้า grp1 เพื่อให้เห็นปุ่มสมาชิกในกลุ่มเทียบก่อน/หลัง SET
        ct.post(reverse('core:homeroom_groups'), {
            'action': 'assign_member_to_group',
            'group_id': grp1.id,
            'student_id': self.student.id,
        })

        # ก่อนกด SET: แสดงเกิน +2 คน, แสดงปุ่ม SET, แสดงปุ่มว่าที่ "ยังไม่มีกลุ่ม", ซ่อนปุ่มว่าที่ในกลุ่ม
        r_before = ct.get(reverse('core:homeroom_groups'))
        self.assertEqual(r_before.status_code, 200)
        self.assertContains(r_before, 'เกินจากสมาชิกในห้อง +2 คน')
        self.assertContains(r_before, 'value="set_group_set"')
        self.assertContains(r_before, 'value="push_ungrouped_waitlist"')
        self.assertNotContains(r_before, 'value="push_whole_group_waitlist"')
        self.assertNotContains(r_before, 'value="push_group_member_waitlist"')

        # 2. แก้ไขจำนวนคนรายกลุ่มให้ grp1=1, grp2=1 (รวม 2 = พอดีกับสมาชิกในห้อง)
        ct.post(reverse('core:homeroom_groups'), {
            'action': 'update_group_capacities',
            'group_set_id': gset.id,
            'group_count': 2,
            'max_members': 2,
            f'group_max_{grp1.id}': 1,
            f'group_max_{grp2.id}': 1,
        })
        grp1.refresh_from_db()
        grp2.refresh_from_db()
        self.assertEqual(grp1.get_max_members(), 1)
        self.assertEqual(grp2.get_max_members(), 1)

        r_fit = ct.get(reverse('core:homeroom_groups'))
        self.assertContains(r_fit, 'พอดีกับสมาชิกในห้อง')

        # นักเรียนคนที่ 2 ต้องเข้า grp1 ไม่ได้ เพราะเต็ม 1/1 ตามจำนวนใหม่แล้ว
        cs2.post(reverse('core:student_homeroom_groups'), {'action': 'join_group', 'group_id': grp1.id})
        self.assertFalse(HomeroomWorkGroupMember.objects.filter(group=grp1, student=st2).exists())

        # 3. เพิ่มจำนวนกลุ่มเป็น 3 และปรับทุกกลุ่มเท่ากัน = 2 -> ลบกลับเป็น 2 กลุ่ม
        ct.post(reverse('core:homeroom_groups'), {
            'action': 'apply_uniform_capacity',
            'group_set_id': gset.id,
            'group_count': 3,
            'max_members': 2,
        })
        gset.refresh_from_db()
        self.assertEqual(gset.groups.count(), 3)
        self.assertEqual(gset.groups.get(group_no=1).get_max_members(), 2)

        ct.post(reverse('core:homeroom_groups'), {
            'action': 'update_group_capacities',
            'group_set_id': gset.id,
            'group_count': 2,
            'max_members': 1,
            f'group_max_{grp1.id}': 1,
            f'group_max_{grp2.id}': 1,
        })
        self.assertEqual(gset.groups.count(), 2)

        # 4. ทดสอบเมื่อจำนวนสมาชิกในกลุ่มเกินกำหนดของกลุ่ม (assign st2 เข้า grp1 ที่รับได้ 1 คน)
        ct.post(reverse('core:homeroom_groups'), {
            'action': 'assign_member_to_group',
            'group_id': grp1.id,
            'student_id': st2.id,
        })
        r_over_mem = ct.get(reverse('core:homeroom_groups'))
        self.assertContains(r_over_mem, 'เกิน 1 คน')
        self.assertContains(r_over_mem, 'สมาชิกในกลุ่มเกินกำหนดรวม 1 คน')

        # นำ st2 ออกจาก grp1 เพื่อให้มี ungrouped 1 คนสำหรับทดสอบปุ่มว่าที่ "ยังไม่มีกลุ่ม"
        mem2 = HomeroomWorkGroupMember.objects.get(group=grp1, student=st2)
        ct.post(reverse('core:homeroom_groups'), {
            'action': 'remove_member_from_group',
            'member_id': mem2.id,
        })

        # 5. ก่อนกด SET: "ยังไม่มีกลุ่ม" ส่งเข้าว่าที่ได้ แต่ "ทั้งกลุ่ม" และ "รายบุคคลในกลุ่ม" ถูกบล็อก
        mem1 = HomeroomWorkGroupMember.objects.get(group=grp1, student=self.student)
        ct.post(reverse('core:homeroom_groups'), {'action': 'push_ungrouped_waitlist', 'group_set_id': gset.id})
        self.assertEqual(
            HomeroomWaitlistEntry.objects.filter(source_type=HomeroomWaitlistEntry.SOURCE_GROUP, student=st2).count(),
            1,
        )
        ct.post(reverse('core:homeroom_groups'), {'action': 'push_whole_group_waitlist', 'group_id': grp1.id})
        ct.post(reverse('core:homeroom_groups'), {'action': 'push_group_member_waitlist', 'member_id': mem1.id})
        self.assertEqual(
            HomeroomWaitlistEntry.objects.filter(source_type=HomeroomWaitlistEntry.SOURCE_GROUP, student=self.student).count(),
            0,
        )

        # 6. กดปุ่ม SET (พร้อมปรับ grp2=2) -> is_set=True, ปุ่มเปลี่ยนเป็น EDIT, ปุ่มว่าที่ในกลุ่มแสดง และส่งเข้าว่าที่ได้
        ct.post(reverse('core:homeroom_groups'), {
            'action': 'set_group_set',
            'group_set_id': gset.id,
            'group_count': 2,
            'max_members': 1,
            f'group_max_{grp1.id}': 1,
            f'group_max_{grp2.id}': 2,
        })
        gset.refresh_from_db()
        grp2.refresh_from_db()
        self.assertTrue(gset.is_set)
        self.assertEqual(grp2.get_max_members(), 2)

        r_after_set = ct.get(reverse('core:homeroom_groups'))
        self.assertContains(r_after_set, 'value="edit_group_set"')
        self.assertNotContains(r_after_set, 'value="set_group_set"')
        self.assertContains(r_after_set, 'value="push_whole_group_waitlist"')
        self.assertContains(r_after_set, 'value="push_group_member_waitlist"')
        self.assertContains(r_after_set, 'value="push_ungrouped_waitlist"')
        self.assertContains(r_after_set, 'เกินจากสมาชิกในห้อง +1 คน')

        ct.post(reverse('core:homeroom_groups'), {'action': 'push_group_member_waitlist', 'member_id': mem1.id})
        ct.post(reverse('core:homeroom_groups'), {'action': 'push_whole_group_waitlist', 'group_id': grp1.id})
        self.assertEqual(
            HomeroomWaitlistEntry.objects.filter(source_type=HomeroomWaitlistEntry.SOURCE_GROUP, student=self.student).count(),
            2,
        )

        # 7. กดปุ่ม EDIT -> กลับเข้าโหมดแก้ไข is_set=False, ปุ่มเปลี่ยนกลับเป็น SET และซ่อนปุ่มว่าที่ประจำกลุ่มอีก
        ct.post(reverse('core:homeroom_groups'), {
            'action': 'edit_group_set',
            'group_set_id': gset.id,
        })
        gset.refresh_from_db()
        self.assertFalse(gset.is_set)
        r_after_edit = ct.get(reverse('core:homeroom_groups'))
        self.assertContains(r_after_edit, 'value="set_group_set"')
        self.assertNotContains(r_after_edit, 'value="push_whole_group_waitlist"')
        self.assertNotContains(r_after_edit, 'value="push_group_member_waitlist"')
        self.assertContains(r_after_edit, 'value="push_ungrouped_waitlist"')

    def test_homeroom_finance_contacts_and_members_excel_export(self):
        """ทดสอบ: เมนูบัญชีห้อง (2 บัญชี + Copy ข้อความ + รับ/จ่าย/คงเหลือ/รวมทั้งหมด), ข้อมูลการติดต่อ (Excel แผ่นละ 20 คน 2+ แผ่นใน 1 Sheet), และส่งออกทำเนียบสมาชิก Excel (รูป 8x5)"""
        import io
        from decimal import Decimal
        from PIL import Image
        from openpyxl import load_workbook
        from django.core.files.uploadedfile import SimpleUploadedFile
        from core.models import (
            HomeroomBankAccount, HomeroomFinanceEntry, HomeroomStudentProfile,
        )

        ca = Client()
        ca.force_login(self.admin)
        ca.post(reverse('core:admin_oauth_settings'), {'action': 'save_all', 'homeroom_class_code': self.room.code})

        self.student.class_number = 1
        buf = io.BytesIO()
        Image.new('RGB', (80, 100), color='navy').save(buf, format='PNG')
        self.student.profile_photo = SimpleUploadedFile('st1_roster.png', buf.getvalue(), content_type='image/png')
        self.student.save()

        ct = Client()
        ct.force_login(self.teacher)
        cs = Client()
        cs.force_login(self.student)

        # 1. ตรวจเมนูใน Sidebar ทั้งฝั่งครู (บัญชีห้อง, ข้อมูลการติดต่อ) และฝั่งนักเรียน (ไม่เห็นบัญชีห้อง แต่เห็นสมาชิก/ข้อมูลการติดต่อ)
        r_tdash = ct.get(reverse('core:homeroom_dashboard'))
        self.assertContains(r_tdash, reverse('core:homeroom_finance'))
        self.assertContains(r_tdash, reverse('core:homeroom_contacts'))
        r_sdash = cs.get(reverse('core:student_dashboard'))
        self.assertNotContains(r_sdash, reverse('core:student_homeroom_finance'))
        self.assertContains(r_sdash, reverse('core:student_homeroom_members'))
        self.assertContains(r_sdash, reverse('core:student_homeroom_contacts'))

        # 2. บัญชีห้อง: บันทึกข้อมูลธนาคาร 2 บัญชี + Copy ข้อความ + เพิ่ม/แก้ไข/ลบ รายการรับจ่าย
        ct.post(reverse('core:homeroom_finance'), {
            'action': 'save_account_info',
            'account_type': HomeroomBankAccount.TYPE_ADVANCE,
            'bank_name': 'ธนาคารกสิกรไทย (KBANK)',
            'account_number': '111-2-33333-4',
            'account_holder': 'ครูที่ปรึกษา ห้อง 4/1',
            'note': 'ใช้สำรองจ่ายกิจกรรมห้อง',
        })
        ct.post(reverse('core:homeroom_finance'), {
            'action': 'save_account_info',
            'account_type': HomeroomBankAccount.TYPE_DEPOSIT,
            'bank_name': 'ธนาคารกรุงไทย (KTB)',
            'account_number': '555-6-77777-8',
            'account_holder': 'เหรัญญิก ห้อง 4/1',
        })

        adv_acct = HomeroomBankAccount.objects.get(room_code=self.room.code, account_type=HomeroomBankAccount.TYPE_ADVANCE)
        copy_str = adv_acct.build_copy_text(room_label=self.room.name)
        self.assertIn('ธนาคารกสิกรไทย (KBANK)', copy_str)
        self.assertIn('111-2-33333-4', copy_str)
        self.assertIn('ครูที่ปรึกษา ห้อง 4/1', copy_str)

        ct.post(reverse('core:homeroom_finance'), {
            'action': 'add_entry',
            'account_type': HomeroomBankAccount.TYPE_ADVANCE,
            'entry_date': '2026-05-10',
            'description': 'ยอดยกมาเงินสำรอง',
            'income': '1500.00',
            'expense': '0',
            'note': 'เปิดเทอม',
        })
        ct.post(reverse('core:homeroom_finance'), {
            'action': 'add_entry',
            'account_type': HomeroomBankAccount.TYPE_ADVANCE,
            'entry_date': '2026-05-11',
            'description': 'ซื้อกระดาษทำบอร์ด',
            'income': '0',
            'expense': '300.50',
            'note': 'ใบเสร็จ 01',
        })
        ct.post(reverse('core:homeroom_finance'), {
            'action': 'add_entry',
            'account_type': HomeroomBankAccount.TYPE_DEPOSIT,
            'entry_date': '2026-05-12',
            'description': 'เก็บเงินห้อง',
            'income': '2000.00',
            'expense': '0',
        })

        exp_ent = HomeroomFinanceEntry.objects.get(account=adv_acct, description='ซื้อกระดาษทำบอร์ด')
        ct.post(reverse('core:homeroom_finance'), {
            'action': 'update_entry',
            'entry_id': exp_ent.id,
            'entry_date': '2026-05-11',
            'description': 'ซื้ออุปกรณ์บอร์ดแก้ไขแล้ว',
            'income': '0',
            'expense': '250.00',
            'note': 'ใบเสร็จ 01B',
        })
        # advance = 1500 - 250 = 1,250.00 ; deposit = 2,000.00 ; combined = 3,250.00
        r_fin = ct.get(reverse('core:homeroom_finance'))
        self.assertEqual(r_fin.status_code, 200)
        self.assertContains(r_fin, 'ซื้ออุปกรณ์บอร์ดแก้ไขแล้ว')
        self.assertContains(r_fin, '1,250.00')
        self.assertContains(r_fin, '2,000.00')
        self.assertContains(r_fin, '3,250.00')

        # เพิ่มแล้วลบทดสอบ delete_entry
        ct.post(reverse('core:homeroom_finance'), {
            'action': 'add_entry',
            'account_type': HomeroomBankAccount.TYPE_DEPOSIT,
            'entry_date': '2026-05-15',
            'description': 'รายการทดสอบลบ',
            'income': '0',
            'expense': '100',
        })
        del_ent = HomeroomFinanceEntry.objects.get(description='รายการทดสอบลบ')
        ct.post(reverse('core:homeroom_finance'), {'action': 'delete_entry', 'entry_id': del_ent.id})
        self.assertFalse(HomeroomFinanceEntry.objects.filter(pk=del_ent.id).exists())

        # นักเรียนไม่มีสิทธิ์เข้าหน้าบัญชีห้อง (403 Forbidden)
        r_sfin = cs.get(reverse('core:student_homeroom_finance'))
        self.assertEqual(r_sfin.status_code, 403)

        # 3. ข้อมูลการติดต่อ (22 คน = 2 แผ่น ใน 1 Sheet) + ส่งออก Excel
        p1, _ = HomeroomStudentProfile.objects.get_or_create(student=self.student)
        p1.nickname = 'ลีโอ'
        p1.answers_json = json.dumps({
            'nickname': 'ลีโอ',
            'phone': '0659595118',
            'father_name': 'นายสมคิด ทดสอบ',
            'father_phone': '-',
            'mother_name': 'นางศกุนากร ทดสอบ',
            'mother_phone': '0899224118',
            'guardian_who': 'คุณแม่',
        }, ensure_ascii=False)
        p1.save()

        for idx in range(2, 23):
            sid_str = f'{51400 + idx}'
            st_extra = User.objects.create_user(
                username=sid_str,
                password='pw',
                role='student',
                student_id=sid_str,
                first_name=f'คนที่{idx}',
                last_name='ทดสอบ',
                classroom=self.room,
                room_code=self.room.code,
                class_number=idx,
            )
            HomeroomStudentProfile.objects.create(
                student=st_extra,
                nickname=f'เล่น{idx}',
                answers_json=json.dumps({
                    'nickname': f'เล่น{idx}',
                    'phone': f'08100000{idx:02d}',
                    'father_name': f'นายพ่อ{idx}',
                    'father_phone': f'08200000{idx:02d}',
                    'mother_name': f'นางแม่{idx}',
                    'mother_phone': f'08300000{idx:02d}',
                    'guardian_who': 'คุณพ่อ' if idx % 2 == 0 else 'คุณย่า',
                    'guardian_other_info': '' if idx % 2 == 0 else f'นางย่า{idx} 08400000{idx:02d}',
                }, ensure_ascii=False),
            )

        ct.post(reverse('core:homeroom_contacts'), {
            'action': 'save_contact_header',
            'homeroom_contact_teachers': 'ครูสุรชัย 064-594-5549 ครูสันติ 086-901-6256',
        })
        r_con = ct.get(reverse('core:homeroom_contacts'))
        self.assertEqual(r_con.status_code, 200)
        self.assertContains(r_con, 'แผ่นที่ 1')
        self.assertContains(r_con, 'แผ่นที่ 2')
        self.assertContains(r_con, 'ครูสุรชัย 064-594-5549 ครูสันติ 086-901-6256')
        self.assertContains(r_con, '065-959-5118')

        r_con_xlsx = ct.get(reverse('core:homeroom_contacts') + '?export=xlsx')
        self.assertEqual(r_con_xlsx.status_code, 200)
        self.assertIn('spreadsheetml.sheet', r_con_xlsx['Content-Type'])
        wb_con = load_workbook(io.BytesIO(r_con_xlsx.content))
        self.assertEqual(len(wb_con.sheetnames), 1)
        ws_con = wb_con.active
        self.assertEqual(len(ws_con.row_breaks.brk), 1)
        self.assertIn('หมายเลขโทรศัพท์ ครอบครัว 4/1', str(ws_con['A1'].value))
        self.assertIn('ครูสุรชัย 064-594-5549', str(ws_con['A2'].value))
        self.assertEqual(ws_con['B4'].value, '51401')
        self.assertEqual(ws_con['E4'].value, '065-959-5118')
        self.assertTrue(str(ws_con['E4'].font.color.rgb or '').endswith('1E3A8A'))
        self.assertEqual(ws_con['K4'].value, '089-922-4118')
        self.assertTrue(str(ws_con['K4'].font.color.rgb or '').endswith('15803D'))
        self.assertEqual(ws_con['L4'].value, 'คุณแม่')
        # แผ่นที่ 2 เริ่มแถวหัวตารางที่ row 24, แถวครูที่ row 25, และนักเรียนเลขที่ 21 ที่ row 27
        self.assertIn('หมายเลขโทรศัพท์ ครอบครัว 4/1', str(ws_con['A24'].value))
        self.assertIn('ครูสุรชัย 064-594-5549', str(ws_con['A25'].value))
        self.assertEqual(ws_con['A27'].value, 21)
        self.assertEqual(ws_con['B27'].value, '51421')
        self.assertEqual(ws_con['L27'].value, 'คุณย่า')

        # 4. สมาชิก: ส่งออก Excel (ทำเนียบรูป 8×5 พร้อมรูปภาพ)
        r_mem_xlsx = ct.get(reverse('core:homeroom_members') + '?export=xlsx')
        self.assertEqual(r_mem_xlsx.status_code, 200)
        self.assertIn('spreadsheetml.sheet', r_mem_xlsx['Content-Type'])
        wb_mem = load_workbook(io.BytesIO(r_mem_xlsx.content))
        ws_mem = wb_mem.active
        self.assertIn('โรงเรียนเทพศิรินทร์ มัธยมศึกษาปีที่ 4/1 ปีการศึกษา', str(ws_mem['A1'].value))
        self.assertGreaterEqual(len(ws_mem._images), 1)
        self.assertIn('01 51401 065-959-5118', str(ws_mem['A3'].value))
        self.assertIn('(ลีโอ)', str(ws_mem['A4'].value))
        # นักเรียนคนที่ 9 ขึ้นแถวที่ 2 ของ Grid (row 5=photo, row 6=line1, row 7=line2 -> wait: row 2..4 card row1, row 5..7 card row2 -> A6=line1)
        self.assertIn('09 51409', str(ws_mem['A6'].value))

    def test_homeroom_workgroup_ui_pastel_rename_autosave_and_dashboard_tasks(self):
        """ทดสอบ: สีพาสเทลสุ่มไม่ซ้ำต่อกลุ่ม, นำ combobox และปุ่มบันทึกออก, แก้ไขชื่อกลุ่มอัตโนมัติ, dropdown กลุ่มงาน, และเพิ่ม/ลบงานสมาชิกในแดชบอร์ด"""
        from core.homeroom_views import WORK_GROUP_PASTEL_COLORS
        from core.models import (
            HomeroomDutyAssignment, HomeroomTask, HomeroomTaskStatus,
            HomeroomWaitlistEntry, HomeroomWorkGroupSet,
        )

        ca = Client()
        ca.force_login(self.admin)
        ca.post(reverse('core:admin_oauth_settings'), {'action': 'save_all', 'homeroom_class_code': self.room.code})

        ct = Client()
        ct.force_login(self.teacher)

        # 1. กลุ่มงาน: สร้างชุด 3 กลุ่ม -> ได้สีอ่อนไม่ซ้ำกันทุกกลุ่ม
        ct.post(reverse('core:homeroom_groups'), {
            'action': 'create_group_set',
            'title': 'กลุ่มงานดีไซน์ใหม่',
            'group_count': 3,
            'max_members': 4,
            'selection_open': '1',
        })
        gset = HomeroomWorkGroupSet.objects.get(title='กลุ่มงานดีไซน์ใหม่')
        grps = list(gset.groups.order_by('group_no'))
        colors = [g.bg_color for g in grps]
        self.assertEqual(len(colors), 3)
        for col in colors:
            self.assertIn(col, WORK_GROUP_PASTEL_COLORS)
        self.assertEqual(len(set(colors)), 3)

        r_grp = ct.get(reverse('core:homeroom_groups'))
        self.assertEqual(r_grp.status_code, 200)
        self.assertNotContains(r_grp, '-- เพิ่มนักเรียนเข้ากลุ่ม --')
        self.assertNotContains(r_grp, 'บันทึกจำนวนคน')
        self.assertContains(r_grp, f'id="wgBody_{gset.id}"')
        self.assertContains(r_grp, 'wg-name-input')

        # แก้ไขชื่อกลุ่มและจำนวนคนแบบอัตโนมัติ (AJAX) โดยไม่ต้องกดปุ่มบันทึก
        grp1 = grps[0]
        r_auto = ct.post(reverse('core:homeroom_groups'), {
            'action': 'autosave_work_group_meta',
            'group_set_id': gset.id,
            'group_id': grp1.id,
            'name': 'ทีมกราฟิก',
            'max_members': 5,
        })
        self.assertEqual(r_auto.status_code, 200)
        j_auto = r_auto.json()
        self.assertTrue(j_auto['ok'])
        grp1.refresh_from_db()
        self.assertEqual(grp1.name, 'ทีมกราฟิก')
        self.assertEqual(grp1.get_max_members(), 5)

        r_open = ct.get(reverse('core:homeroom_groups') + f'?open_set={gset.id}')
        self.assertContains(r_open, 'ทีมกราฟิก')
        self.assertContains(r_open, f'class="collapse show" id="wgBody_{gset.id}"')

        # 2. แดชบอร์ด: เพิ่ม/แก้ไข/ลบรายการงาน + เพิ่ม/ลบสถานะรายบุคคล + เพิ่ม/สลับ/ลบเวรวันนี้
        ct.post(reverse('core:homeroom_dashboard'), {
            'action': 'add_homeroom_task',
            'title': 'ส่งใบยินยอมผู้ปกครอง',
            'category': 'เอกสาร',
            'due_date': '2026-06-01',
            'description': 'ส่งภายในวันศุกร์',
        })
        task = HomeroomTask.objects.get(title='ส่งใบยินยอมผู้ปกครอง')

        r_done = ct.post(reverse('core:homeroom_dashboard'), {
            'action': 'toggle_task_member_status',
            'ajax': '1',
            'task_id': task.id,
            'student_id': self.student.id,
            'is_done': '1',
            'note': 'ส่งครบแล้ว',
        })
        self.assertEqual(r_done.status_code, 200)
        self.assertTrue(r_done.json()['is_done'])
        self.assertEqual(r_done.json()['done_count'], 1)
        st_rec = HomeroomTaskStatus.objects.get(task=task, student=self.student)
        self.assertTrue(st_rec.is_done)
        self.assertEqual(st_rec.note, 'ส่งครบแล้ว')

        # ลบสถานะ (uncheck)
        r_undone = ct.post(reverse('core:homeroom_dashboard'), {
            'action': 'toggle_task_member_status',
            'ajax': '1',
            'task_id': task.id,
            'student_id': self.student.id,
            'is_done': '0',
        })
        self.assertEqual(r_undone.status_code, 200)
        self.assertFalse(r_undone.json()['is_done'])
        self.assertEqual(r_undone.json()['done_count'], 0)

        # ส่งคนค้างเข้าว่าที่จากงานในแดชบอร์ด
        ct.post(reverse('core:homeroom_dashboard'), {
            'action': 'push_task_missing_waitlist',
            'task_id': task.id,
        })
        self.assertEqual(
            HomeroomWaitlistEntry.objects.filter(source_ref=f'task_{task.id}', student=self.student).count(),
            1,
        )

        # แก้ไขและลบหัวข้องาน
        ct.post(reverse('core:homeroom_dashboard'), {
            'action': 'update_homeroom_task',
            'task_id': task.id,
            'title': 'ส่งใบยินยอมผู้ปกครอง (ฉบับแก้ไข)',
            'category': 'เอกสารด่วน',
        })
        task.refresh_from_db()
        self.assertEqual(task.title, 'ส่งใบยินยอมผู้ปกครอง (ฉบับแก้ไข)')

        ct.post(reverse('core:homeroom_dashboard'), {'action': 'delete_homeroom_task', 'task_id': task.id})
        self.assertFalse(HomeroomTask.objects.filter(pk=task.id).exists())

        # เพิ่ม / สลับเรียบร้อย / ลบ เวรประจำวันวันนี้จากแดชบอร์ด
        ct.post(reverse('core:homeroom_dashboard'), {
            'action': 'dash_add_today_duty',
            'student_id': self.student.id,
        })
        duty = HomeroomDutyAssignment.objects.get(room_code=self.room.code, student=self.student)
        self.assertFalse(duty.is_completed)

        ct.post(reverse('core:homeroom_dashboard'), {'action': 'dash_toggle_today_duty', 'duty_id': duty.id})
        duty.refresh_from_db()
        self.assertTrue(duty.is_completed)

        ct.post(reverse('core:homeroom_dashboard'), {'action': 'dash_remove_today_duty', 'duty_id': duty.id})
        self.assertFalse(HomeroomDutyAssignment.objects.filter(pk=duty.id).exists())

    def test_homeroom_finance_report_waitlist_validation_student_visibility_advisors_and_photo_check(self):
        """ทดสอบ: รายงานบัญชีห้องตามช่วงวันที่, ตรวจเลขประจำตัวก่อนเข้าว่าที่ (เว้นบรรทัด/ช่องว่าง/แจ้งไม่พบ), แจ้งเตือนฝั่งนักเรียน & การจำกัดสิทธิ์ข้อมูลผู้ปกครอง/บัญชี, ครูที่ปรึกษาตั้งค่าเริ่มต้น 2 คนแสดงทุกหน้า, และตรวจรูปใบหน้า/Auto-Crop/เข้าว่าที่อัตโนมัติ"""
        import io
        from unittest.mock import patch
        from PIL import Image
        from openpyxl import load_workbook
        from django.core.files.uploadedfile import SimpleUploadedFile
        from core.models import (
            HomeroomAdvisor, HomeroomBankAccount, HomeroomPoll, HomeroomPollOption,
            HomeroomStudentProfile, HomeroomWaitlistEntry, HomeroomWorkGroup, HomeroomWorkGroupSet,
        )
        from core.services import validate_and_autocrop_student_photo

        ca = Client()
        ca.force_login(self.admin)
        ca.post(reverse('core:admin_oauth_settings'), {'action': 'save_all', 'homeroom_class_code': self.room.code})

        self.student.class_number = 1
        self.student.save()

        st2 = User.objects.create_user(
            username='51402',
            password='pw',
            role='student',
            student_id='51402',
            first_name='คนที่สอง',
            last_name='ทดสอบ',
            classroom=self.room,
            room_code=self.room.code,
            class_number=2,
        )
        HomeroomStudentProfile.objects.create(
            student=st2,
            nickname='สอง',
            answers_json=json.dumps({
                'nickname': 'สอง',
                'phone': '0891112222',
                'father_name': 'นายลับ พ่อของสอง',
                'father_phone': '0819998888',
                'mother_name': 'นางลับ แม่ของสอง',
                'mother_phone': '0829997777',
                'guardian_who': 'คุณแม่',
            }, ensure_ascii=False),
        )

        ct = Client()
        ct.force_login(self.teacher)
        cs = Client()
        cs.force_login(self.student)

        # 1. รายงานบัญชีห้องตามช่วงวัน/เดือน/ปี (ค่าเริ่มต้น = ทั้งหมด) + ยอดยกมา + Export Excel
        ct.post(reverse('core:homeroom_finance'), {
            'action': 'add_entry',
            'account_type': HomeroomBankAccount.TYPE_ADVANCE,
            'entry_date': '2026-04-01',
            'description': 'ยอดยกเดือนเมษา',
            'income': '1000.00',
            'expense': '0',
        })
        ct.post(reverse('core:homeroom_finance'), {
            'action': 'add_entry',
            'account_type': HomeroomBankAccount.TYPE_ADVANCE,
            'entry_date': '2026-05-10',
            'description': 'ค่าเครื่องเขียนพฤษภา',
            'income': '500.00',
            'expense': '200.00',
        })
        r_all = ct.get(reverse('core:homeroom_finance'))
        self.assertContains(r_all, 'ทั้งหมด')
        self.assertContains(r_all, 'ยอดยกเดือนเมษา')
        self.assertContains(r_all, '1,300.00')

        r_rng = ct.get(reverse('core:homeroom_finance') + '?start_date=2026-05-01&end_date=2026-05-31')
        self.assertContains(r_rng, 'ยอดยกมา (ก่อนช่วงรายงาน)')
        self.assertContains(r_rng, '1,000.00')
        self.assertContains(r_rng, 'ค่าเครื่องเขียนพฤษภา')
        self.assertNotContains(r_rng, 'ยอดยกเดือนเมษา')
        self.assertContains(r_rng, '1,300.00')

        r_rep_xlsx = ct.get(reverse('core:homeroom_finance') + '?start_date=2026-05-01&end_date=2026-05-31&export=xlsx')
        self.assertEqual(r_rep_xlsx.status_code, 200)
        wb_rep = load_workbook(io.BytesIO(r_rep_xlsx.content))
        ws_rep = wb_rep.active
        self.assertIn('รายงานบัญชีห้อง', str(ws_rep['A1'].value))
        self.assertIn('01/05/2569 ถึง 31/05/2569', str(ws_rep['A2'].value))

        # 2. Waitlist: รหัสเว้นบรรทัด/ช่องว่าง + แจ้งรหัสที่ไม่พบก่อนนำเข้า
        r_val = ct.post(reverse('core:homeroom_waitlist'), {
            'action': 'validate_waitlist_student_ids',
            'student_ids_text': '51401\n99999 88888',
        })
        self.assertEqual(r_val.status_code, 200)
        j_val = r_val.json()
        self.assertEqual(len(j_val['matched']), 1)
        self.assertEqual(j_val['missing'], ['99999', '88888'])

        # ยังไม่ confirm_missing -> ต้องยังไม่นำเข้า และแจ้งเตือนรหัสที่ไม่พบ
        ct.post(reverse('core:homeroom_waitlist'), {
            'action': 'add_waitlist_entry',
            'student_ids_text': '51401\n99999',
            'reason': 'ทดสอบแจ้งเตือนก่อนนำเข้า',
        })
        self.assertEqual(HomeroomWaitlistEntry.objects.filter(student=self.student).count(), 0)

        # ยืนยันนำเข้า -> นำเข้าเฉพาะรหัสที่พบ
        ct.post(reverse('core:homeroom_waitlist'), {
            'action': 'add_waitlist_entry',
            'student_ids_text': '51401\n51402\n99999',
            'reason': 'ทดสอบแจ้งเตือนก่อนนำเข้า',
            'confirm_missing': '1',
        })
        self.assertEqual(HomeroomWaitlistEntry.objects.filter(reason='ทดสอบแจ้งเตือนก่อนนำเข้า').count(), 2)

        # 3. ตั้งค่าครูที่ปรึกษา (ค่าเริ่มต้น 2 คน, กดเพิ่มได้เป็น 3 คน) -> แสดงใต้หัวตารางติดต่อทุกหน้า
        r_set = ct.get(reverse('core:homeroom_settings'))
        self.assertEqual(HomeroomAdvisor.objects.filter(room_code=self.room.code).count(), 2)
        self.assertContains(r_set, 'hrSetAdvisors')

        ct.post(reverse('core:homeroom_settings'), {
            'action': 'save_advisors',
            'advisor_name': ['ครูสุรชัย ใจดี', 'ครูสันติ สุขใจ', 'ครูผู้ช่วย เสริม'],
            'advisor_phone': ['0645945549', '0869016256', '0812223333'],
            'advisor_office': ['ห้องพัก 401', 'ห้องพัก 402', 'ห้องพัก 403'],
        })
        self.assertEqual(HomeroomAdvisor.objects.filter(room_code=self.room.code).count(), 3)
        r_con = ct.get(reverse('core:homeroom_contacts'))
        self.assertContains(r_con, 'ครูสุรชัย ใจดี')
        self.assertContains(r_con, 'ห้องพัก 401')
        self.assertContains(r_con, 'ครูผู้ช่วย เสริม')

        wb_con = load_workbook(io.BytesIO(ct.get(reverse('core:homeroom_contacts') + '?export=xlsx').content))
        ws_con = wb_con.active
        self.assertIn('ครูสุรชัย ใจดี', str(ws_con['A2'].value))
        self.assertIn('ห้องพัก 403', str(ws_con['A2'].value))
        self.assertIn('ครูสุรชัย ใจดี', str(ws_con['A25'].value))

        # 4. การแจ้งเตือนฝั่งนักเรียน & การเห็นข้อมูล (ไม่เห็นบัญชีห้อง, ข้อมูลการติดต่อไม่เห็นผู้ปกครอง, เห็นสมาชิกทั้งหมด)
        ct.post(reverse('core:homeroom_settings'), {'action': 'load_standard_profile_fields'})
        poll = HomeroomPoll.objects.create(academic_year='2569', room_code=self.room.code, title='โหวตทดสอบแจ้งเตือน', is_open=True)
        HomeroomPollOption.objects.create(poll=poll, order_no=1, text='เลือก A')
        wgset = HomeroomWorkGroupSet.objects.create(academic_year='2569', room_code=self.room.code, title='กลุ่มทดสอบแจ้งเตือน', selection_open=True)
        HomeroomWorkGroup.objects.create(group_set=wgset, group_no=1, name='กลุ่ม 1')

        r_sdash = cs.get(reverse('core:student_dashboard'))
        self.assertContains(r_sdash, 'แจ้งเตือนภารกิจห้องของฉัน')
        self.assertContains(r_sdash, 'มีลงคะแนนเสียงที่ยังไม่โหวต 1 รายการ')
        self.assertContains(r_sdash, 'ยังกรอกรายละเอียดส่วนตัวไม่ครบถ้วน')
        self.assertContains(r_sdash, 'มีกลุ่มงานเปิดให้เลือกที่ยังไม่เข้ากลุ่ม 1 ชุด')
        self.assertNotContains(r_sdash, reverse('core:student_homeroom_finance'))

        self.assertEqual(cs.get(reverse('core:student_homeroom_finance')).status_code, 403)

        r_scon = cs.get(reverse('core:student_homeroom_contacts'))
        self.assertEqual(r_scon.status_code, 200)
        self.assertContains(r_scon, 'คนที่สอง ทดสอบ')
        self.assertContains(r_scon, '089-111-2222')
        self.assertContains(r_scon, 'ครูสุรชัย ใจดี')
        self.assertNotContains(r_scon, 'นายลับ พ่อของสอง')
        self.assertNotContains(r_scon, '081-999-8888')
        self.assertNotContains(r_scon, 'นางลับ แม่ของสอง')

        r_smem = cs.get(reverse('core:student_homeroom_members'))
        self.assertEqual(r_smem.status_code, 200)
        self.assertContains(r_smem, 'คนที่สอง ทดสอบ')
        self.assertContains(r_smem, self.student.get_full_name())

        # 5. นักเรียน upload รูปตนเองไม่ถูกต้อง (ไม่มีใบหน้า/เบลอ) -> ปฏิเสธการบันทึก และส่งเข้าว่าที่อัตโนมัติ
        blank_buf = io.BytesIO()
        Image.new('RGB', (300, 300), color='white').save(blank_buf, format='JPEG')
        blank_buf.seek(0)
        r_bad_photo = cs.post(reverse('core:student_profile'), {
            'action': 'upload_cropped_avatar',
            'avatar_file': SimpleUploadedFile('blank.jpg', blank_buf.getvalue(), content_type='image/jpeg'),
        }, follow=True)
        self.assertEqual(r_bad_photo.status_code, 200)
        self.student.refresh_from_db()
        self.assertFalse(bool(self.student.profile_photo))
        self.assertTrue(
            HomeroomWaitlistEntry.objects.filter(
                room_code=self.room.code,
                student=self.student,
                source_type=HomeroomWaitlistEntry.SOURCE_PHOTO,
                source_ref__startswith='photo_invalid_',
            ).exists()
        )

        # ทดสอบ Auto-Crop ได้ขนาดมาตรฐาน 480x480 เมื่อรูปผ่านเกณฑ์ตรวจใบหน้า
        raw_img = Image.new('RGB', (800, 600), color=(220, 210, 200))
        with patch('core.services.validate_and_autocrop_student_photo') as m_val:
            m_val.return_value = {
                'valid': True,
                'errors': [],
                'face_box': (250, 120, 200, 200),
                'cropped_img': Image.new('RGB', (480, 480), color=(200, 180, 170)),
            }
            good_buf = io.BytesIO()
            raw_img.save(good_buf, format='JPEG')
            good_buf.seek(0)
            cs.post(reverse('core:student_profile'), {
                'action': 'upload_cropped_avatar',
                'avatar_file': SimpleUploadedFile('good.jpg', good_buf.getvalue(), content_type='image/jpeg'),
            })
            self.student.refresh_from_db()
            self.assertTrue(bool(self.student.profile_photo))
            with self.student.profile_photo.open('rb') as fp:
                saved_im = Image.open(fp)
                self.assertEqual(saved_im.size, (480, 480))
        # ยืนยันว่า validate_and_autocrop_student_photo จับภาพว่างเปล่าว่าไม่ผ่านเกณฑ์จริง
        real_check = validate_and_autocrop_student_photo(Image.new('RGB', (300, 300), color='white'))
        self.assertFalse(real_check['valid'])
        self.assertTrue(len(real_check['errors']) >= 1)

    def test_homeroom_duty_publish_button_tab_style_and_group_reduction(self):
        """ทดสอบ: ปุ่ม แสดงผลที่สมาชิก -> ยกเลิกการแสดงผลที่สมาชิก (สีแดง), สไตล์ TAB ชัดเจนทุกหน้า, และปรับกลุ่มเวรประจำวันลดจำนวนกลุ่ม/คนแล้วนำกลุ่มเกินกับรายชื่อออกเพื่อจัดใหม่ได้จริง"""
        from core.models import HomeroomDutyGroup, HomeroomDutyGroupMember

        ca = Client()
        ca.force_login(self.admin)
        ca.post(reverse('core:admin_oauth_settings'), {'action': 'save_all', 'homeroom_class_code': self.room.code})

        st2 = User.objects.create_user(username='51402', password='pw', role='student', student_id='51402', first_name='คนที่สอง', last_name='ทดสอบ', classroom=self.room, room_code=self.room.code, class_number=2)
        st3 = User.objects.create_user(username='51403', password='pw', role='student', student_id='51403', first_name='คนที่สาม', last_name='ทดสอบ', classroom=self.room, room_code=self.room.code, class_number=3)
        st4 = User.objects.create_user(username='51404', password='pw', role='student', student_id='51404', first_name='คนที่สี่', last_name='ทดสอบ', classroom=self.room, room_code=self.room.code, class_number=4)

        ct = Client()
        ct.force_login(self.teacher)

        # 1. สไตล์ TAB ชัดเจนใน base.html และปุ่ม แสดงผลที่สมาชิก / ยกเลิกการแสดงผลที่สมาชิก (สีแดง)
        r_cal_unpub = ct.get(reverse('core:homeroom_duty') + '?year=2026&month=7&tab=calendar')
        self.assertEqual(r_cal_unpub.status_code, 200)
        self.assertContains(r_cal_unpub, 'Global TAB styling')
        self.assertContains(r_cal_unpub, 'แสดงผลที่สมาชิก')
        self.assertNotContains(r_cal_unpub, 'ยกเลิกการแสดงผลที่สมาชิก')
        self.assertNotContains(r_cal_unpub, 'กดแสดงผลให้นักเรียนเห็นเดือนนี้')

        ct.post(reverse('core:homeroom_duty'), {'action': 'toggle_month_publish', 'year': 2026, 'month': 7})
        r_cal_pub = ct.get(reverse('core:homeroom_duty') + '?year=2026&month=7&tab=calendar')
        self.assertContains(r_cal_pub, 'btn-danger')
        self.assertContains(r_cal_pub, 'ยกเลิกการแสดงผลที่สมาชิก')

        # 2. สร้าง 4 กลุ่ม (กลุ่มละ 2 คน) แล้วจัดสมาชิกทั้ง 4 กลุ่ม
        ct.post(reverse('core:homeroom_duty'), {
            'action': 'setup_duty_groups',
            'tab': 'groups',
            'year': 2026, 'month': 7,
            'slots_per_day': 2,
            'group_count': 4,
        })
        self.assertEqual(HomeroomDutyGroup.objects.filter(room_code=self.room.code).count(), 4)
        for idx, stu in enumerate([self.student, st2, st3, st4], start=1):
            g = HomeroomDutyGroup.objects.get(room_code=self.room.code, group_no=idx)
            HomeroomDutyGroupMember.objects.create(group=g, student=stu, order_no=1)

        # ปรับลดจำนวนกลุ่มจาก 4 เหลือ 2 -> กลุ่มที่ 3 และ 4 ต้องถูกลบออกจริง และ st3, st4 ถูกนำรายชื่อกลับมาเป็นยังไม่มีกลุ่ม
        ct.post(reverse('core:homeroom_duty'), {
            'action': 'setup_duty_groups',
            'tab': 'groups',
            'year': 2026, 'month': 7,
            'slots_per_day': 2,
            'group_count': 2,
        })
        self.assertEqual(HomeroomDutyGroup.objects.filter(room_code=self.room.code).count(), 2)
        self.assertFalse(HomeroomDutyGroup.objects.filter(room_code=self.room.code, group_no__gt=2).exists())
        self.assertFalse(HomeroomDutyGroupMember.objects.filter(group__room_code=self.room.code, student__in=[st3, st4]).exists())
        self.assertTrue(HomeroomDutyGroupMember.objects.filter(group__room_code=self.room.code, student=self.student).exists())

        # เพิ่ม st3 เข้ากลุ่ม 1 ให้ครบ 2 คน แล้วลด slots_per_day จาก 2 เหลือ 1 -> คนที่เกิน (st3) ต้องถูกนำออกจากกลุ่ม 1
        g1 = HomeroomDutyGroup.objects.get(room_code=self.room.code, group_no=1)
        HomeroomDutyGroupMember.objects.create(group=g1, student=st3, order_no=2)
        self.assertEqual(g1.members.count(), 2)
        ct.post(reverse('core:homeroom_duty'), {
            'action': 'setup_duty_groups',
            'tab': 'groups',
            'year': 2026, 'month': 7,
            'slots_per_day': 1,
            'group_count': 2,
        })
        self.assertEqual(g1.members.count(), 1)
        self.assertFalse(HomeroomDutyGroupMember.objects.filter(group=g1, student=st3).exists())
        self.assertTrue(HomeroomDutyGroupMember.objects.filter(group=g1, student=self.student).exists())

    def test_homeroom_workgroup_set_full_lock_even_create_and_inline_group_count(self):
        """ทดสอบ: กด SET ในกลุ่มงานแล้วห้ามแก้ไขใดๆ จนกว่าจะกด EDIT, เลือกแค่จำนวนกลุ่มตอนสร้างแล้วเฉลี่ยเท่ากันอัตโนมัติ, และจำนวนกลุ่มอยู่บรรทัดเดียวกับสรุปที่นั่ง"""
        from core.models import HomeroomWorkGroupMember, HomeroomWorkGroupSet

        ca = Client()
        ca.force_login(self.admin)
        ca.post(reverse('core:admin_oauth_settings'), {'action': 'save_all', 'homeroom_class_code': self.room.code})

        for idx in range(2, 6):
            sid = f'5140{idx}'
            User.objects.create_user(
                username=sid, password='pw', role='student', student_id=sid,
                first_name=f'คนที่{idx}', last_name='ทดสอบ',
                classroom=self.room, room_code=self.room.code, class_number=idx,
            )

        ct = Client()
        ct.force_login(self.teacher)
        cs = Client()
        cs.force_login(self.student)

        # 1. สร้างกลุ่มงานโดยส่งเฉพาะ group_count=2 (ไม่มี max_members) กับนักเรียน 5 คน -> เฉลี่ย 3 และ 2 คนอัตโนมัติ
        ct.post(reverse('core:homeroom_groups'), {
            'action': 'create_group_set',
            'title': 'กลุ่มเฉลี่ยอัตโนมัติ',
            'group_count': 2,
            'selection_open': '1',
        })
        gset = HomeroomWorkGroupSet.objects.get(title='กลุ่มเฉลี่ยอัตโนมัติ')
        g1 = gset.groups.get(group_no=1)
        g2 = gset.groups.get(group_no=2)
        self.assertEqual([g1.get_max_members(), g2.get_max_members()], [3, 2])

        r_grp = ct.get(reverse('core:homeroom_groups') + f'?open_set={gset.id}')
        self.assertNotContains(r_grp, 'id="createWgMaxMembers"')
        html_grp = r_grp.content.decode('utf-8')
        # ช่องจำนวนกลุ่มอยู่ภายใน .wg-summary-bar บรรทัดเดียวกับ นักเรียนในห้อง:
        bar_idx = html_grp.index('wg-summary-bar')
        self.assertIn('name="group_count"', html_grp[bar_idx:bar_idx + 900])
        self.assertIn('นักเรียนในห้อง:', html_grp[bar_idx:bar_idx + 900])
        self.assertContains(r_grp, 'พอดีกับสมาชิกในห้อง')

        # ปรับจำนวนกลุ่มเป็น 3 พร้อม auto_balance=1 -> เฉลี่ย [2, 2, 1]
        ct.post(reverse('core:homeroom_groups'), {
            'action': 'update_group_capacities',
            'group_set_id': gset.id,
            'group_count': 3,
            'auto_balance': '1',
        })
        gset.refresh_from_db()
        caps3 = [g.get_max_members() for g in gset.groups.order_by('group_no')]
        self.assertEqual(caps3, [2, 2, 1])

        # จัด self.student เข้า g1 ก่อนกด SET
        ct.post(reverse('core:homeroom_groups'), {
            'action': 'move_work_group_member',
            'ajax': '1',
            'group_set_id': gset.id,
            'student_id': self.student.id,
            'target_group_id': g1.id,
        })
        mem = HomeroomWorkGroupMember.objects.get(group=g1, student=self.student)

        # 2. กดปุ่ม SET -> ล็อกการแก้ไขทั้งหมด ทั้งฝั่งครูและนักเรียน จนกว่าจะกด EDIT
        ct.post(reverse('core:homeroom_groups'), {'action': 'set_group_set', 'group_set_id': gset.id})
        gset.refresh_from_db()
        self.assertTrue(gset.is_set)

        self.assertEqual(ct.post(reverse('core:homeroom_groups'), {
            'action': 'autosave_work_group_meta',
            'group_set_id': gset.id,
            'group_id': g1.id,
            'name': 'ห้ามเปลี่ยนชื่อ',
            'max_members': 9,
        }).status_code, 403)
        g1.refresh_from_db()
        self.assertNotEqual(g1.name, 'ห้ามเปลี่ยนชื่อ')

        self.assertEqual(ct.post(reverse('core:homeroom_groups'), {
            'action': 'move_work_group_member',
            'ajax': '1',
            'group_set_id': gset.id,
            'student_id': self.student.id,
            'target_group_id': 0,
        }).status_code, 403)
        self.assertTrue(HomeroomWorkGroupMember.objects.filter(pk=mem.id).exists())

        ct.post(reverse('core:homeroom_groups'), {'action': 'remove_member_from_group', 'member_id': mem.id})
        self.assertTrue(HomeroomWorkGroupMember.objects.filter(pk=mem.id).exists())

        ct.post(reverse('core:homeroom_groups'), {'action': 'update_group_capacities', 'group_set_id': gset.id, 'group_count': 2})
        self.assertEqual(gset.groups.count(), 3)

        ct.post(reverse('core:homeroom_groups'), {'action': 'toggle_group_open', 'group_set_id': gset.id})
        gset.refresh_from_db()
        self.assertTrue(gset.selection_open)

        ct.post(reverse('core:homeroom_groups'), {'action': 'delete_group_set', 'group_set_id': gset.id})
        self.assertTrue(HomeroomWorkGroupSet.objects.filter(pk=gset.id).exists())

        # นักเรียนก็ย้ายกลุ่มไม่ได้ขณะล็อก SET
        self.assertEqual(cs.post(reverse('core:student_homeroom_groups'), {
            'action': 'student_move_work_group',
            'ajax': '1',
            'group_set_id': gset.id,
            'student_id': self.student.id,
            'target_group_id': g2.id,
        }).status_code, 403)

        r_locked = ct.get(reverse('core:homeroom_groups') + f'?open_set={gset.id}')
        self.assertNotContains(r_locked, 'value="remove_member_from_group"')
        self.assertNotContains(r_locked, 'value="auto_fill_work_groups"')
        self.assertContains(r_locked, 'value="edit_group_set"')
        self.assertContains(r_locked, 'ล็อกแล้ว (กด EDIT เพื่อแก้ไข)')

        # 3. กดปุ่ม EDIT -> กลับมาแก้ไขได้อีกครั้ง
        ct.post(reverse('core:homeroom_groups'), {'action': 'edit_group_set', 'group_set_id': gset.id})
        gset.refresh_from_db()
        self.assertFalse(gset.is_set)
        self.assertEqual(ct.post(reverse('core:homeroom_groups'), {
            'action': 'autosave_work_group_meta',
            'group_set_id': gset.id,
            'group_id': g1.id,
            'name': 'แก้ไขหลังEDITสำเร็จ',
        }).status_code, 200)
        g1.refresh_from_db()
        self.assertEqual(g1.name, 'แก้ไขหลังEDITสำเร็จ')

    def test_homeroom_workgroup_manual_create_btn_and_single_page_finance_report(self):
        """ทดสอบ: ช่องจำนวนกลุ่มต้องกดปุ่มสร้างก่อนจึงจะทำงาน และรายงานบัญชีห้องหน้าเดียวแสดงบัญชีเงินห้อง->สรุป->บัญชีเงินสำรองจ่าย->สรุป->รวมทั้งหมด"""
        import io
        from openpyxl import load_workbook
        from core.models import HomeroomBankAccount, HomeroomWorkGroupSet

        ca = Client()
        ca.force_login(self.admin)
        ca.post(reverse('core:admin_oauth_settings'), {'action': 'save_all', 'homeroom_class_code': self.room.code})

        for idx in range(2, 6):
            sid = f'5141{idx}'
            User.objects.create_user(
                username=sid, password='pw', role='student', student_id=sid,
                first_name=f'คนที่{idx}', last_name='ทดสอบ',
                classroom=self.room, room_code=self.room.code, class_number=idx,
            )

        ct = Client()
        ct.force_login(self.teacher)

        # 1. กลุ่มงาน: มีปุ่ม "สร้าง" (action=update_group_capacities) ข้างจำนวนกลุ่ม และไม่มี JS auto-submit บน .wg-group-count-input
        ct.post(reverse('core:homeroom_groups'), {
            'action': 'create_group_set',
            'title': 'กลุ่มกดสร้างเอง',
            'group_count': 2,
            'selection_open': '1',
        })
        gset = HomeroomWorkGroupSet.objects.get(title='กลุ่มกดสร้างเอง')
        r_grp = ct.get(reverse('core:homeroom_groups') + f'?open_set={gset.id}')
        html_grp = r_grp.content.decode('utf-8')
        bar_idx = html_grp.index('wg-summary-bar')
        bar_snip = html_grp[bar_idx:bar_idx + 900]
        self.assertIn('name="group_count"', bar_snip)
        self.assertIn('value="update_group_capacities"', bar_snip)
        self.assertIn('>สร้าง</button>', bar_snip)
        self.assertNotIn("document.querySelectorAll('.wg-group-count-input')", html_grp)

        # กดปุ่มสร้าง (POST action=update_group_capacities) -> สร้าง 4 กลุ่มพร้อมเฉลี่ยอัตโนมัติ [2, 1, 1, 1]
        ct.post(reverse('core:homeroom_groups'), {
            'action': 'update_group_capacities',
            'group_set_id': gset.id,
            'group_count': 4,
            'auto_balance': '1',
        })
        gset.refresh_from_db()
        self.assertEqual([g.get_max_members() for g in gset.groups.order_by('group_no')], [2, 1, 1, 1])

        # 2. รายงานบัญชีห้องหน้าเดียว: บัญชีเงินห้อง (ฝาก) + สรุป -> บัญชีเงินสำรองจ่าย + สรุป -> ยอดคงเหลือรวมทั้งหมด
        ct.post(reverse('core:homeroom_finance'), {
            'action': 'save_account_info',
            'account_type': HomeroomBankAccount.TYPE_DEPOSIT,
            'bank_name': 'ธนาคารกรุงไทย (KTB)',
            'account_number': '111-111-1111',
            'account_holder': 'บัญชีเงินห้อง 4/1',
        })
        ct.post(reverse('core:homeroom_finance'), {
            'action': 'save_account_info',
            'account_type': HomeroomBankAccount.TYPE_ADVANCE,
            'bank_name': 'ธนาคารกสิกรไทย (KBANK)',
            'account_number': '222-222-2222',
            'account_holder': 'ครูที่ปรึกษา 4/1',
        })
        ct.post(reverse('core:homeroom_finance'), {
            'action': 'add_entry',
            'account_type': HomeroomBankAccount.TYPE_DEPOSIT,
            'entry_date': '2026-06-01',
            'description': 'เก็บค่าห้องงวดแรก',
            'income': '2000.00',
            'expense': '0',
        })
        ct.post(reverse('core:homeroom_finance'), {
            'action': 'add_entry',
            'account_type': HomeroomBankAccount.TYPE_ADVANCE,
            'entry_date': '2026-06-02',
            'description': 'สำรองจ่ายค่ากระดาน',
            'income': '0',
            'expense': '350.00',
        })

        # หน้า ?tab=report แสดงรายงานหน้าเดียวโดยไม่มีฟอร์มเพิ่มรายการ
        r_rep = ct.get(reverse('core:homeroom_finance') + '?tab=report')
        self.assertEqual(r_rep.status_code, 200)
        html_rep = r_rep.content.decode('utf-8')
        self.assertNotIn('value="add_entry"', html_rep)
        sheet_html = html_rep[html_rep.index('id="finSinglePageReport"'):]

        idx_dep_hdr = sheet_html.index('1. บัญชีเงินห้อง (บัญชีเงินฝาก)')
        idx_dep_row = sheet_html.index('เก็บค่าห้องงวดแรก')
        idx_dep_sum = sheet_html.index('สรุป บัญชีเงินห้อง (บัญชีเงินฝาก)')
        idx_adv_hdr = sheet_html.index('2. บัญชีเงินสำรองจ่าย')
        idx_adv_row = sheet_html.index('สำรองจ่ายค่ากระดาน')
        idx_adv_sum = sheet_html.index('สรุป บัญชีเงินสำรองจ่าย')
        idx_grand = sheet_html.index('สรุปยอดคงเหลือรวมทั้งหมด')
        self.assertTrue(
            idx_dep_hdr < idx_dep_row < idx_dep_sum < idx_adv_hdr < idx_adv_row < idx_adv_sum < idx_grand
        )
        self.assertContains(r_rep, '1,650.00')

        # ส่งออก Excel หน้าเดียว (?export=xlsx)
        r_xlsx = ct.get(reverse('core:homeroom_finance') + '?tab=report&export=xlsx')
        self.assertEqual(r_xlsx.status_code, 200)
        wb = load_workbook(io.BytesIO(r_xlsx.content))
        self.assertEqual(len(wb.sheetnames), 1)
        ws = wb.active
        self.assertTrue(ws.sheet_properties.pageSetUpPr.fitToPage)
        self.assertEqual(ws.page_setup.fitToWidth, 1)
        self.assertEqual(ws.page_setup.fitToHeight, 1)

        col_ab = [
            f'{ws.cell(row, 1).value or ""} {ws.cell(row, 2).value or ""}'.strip()
            for row in range(1, ws.max_row + 1)
        ]
        def _find_row(substr):
            for i, txt in enumerate(col_ab, start=1):
                if substr in txt:
                    return i
            self.fail(f'Missing row containing: {substr}')

        r_dep_hdr = _find_row('1. บัญชีเงินห้อง')
        r_dep_item = _find_row('เก็บค่าห้องงวดแรก')
        r_dep_sum = _find_row('สรุป บัญชีเงินห้อง')
        r_adv_hdr = _find_row('2. บัญชีเงินสำรองจ่าย')
        r_adv_item = _find_row('สำรองจ่ายค่ากระดาน')
        r_adv_sum = _find_row('สรุป บัญชีเงินสำรองจ่าย')
        r_total = _find_row('รวมทั้งหมด (2 บัญชี)')
        self.assertTrue(
            r_dep_hdr < r_dep_item < r_dep_sum < r_adv_hdr < r_adv_item < r_adv_sum < r_total
        )

    def test_homeroom_full_enhancements_suite(self):
        """ทดสอบ: ลงชื่อครูที่ปรึกษาคนแรกคนเดียว, แนบสลิป, โอนระหว่างบัญชี, เก็บเงินห้องรายคน, ครูอนุมัติรูป Override + นโยบายตรวจรูป, สลับเวร 2 วัน + สถิติ + LINE, ย้ายกลุ่มมือถือ, Backup ZIP & คัดลอกตั้งค่าข้ามปี"""
        import io
        import zipfile
        from datetime import date
        from decimal import Decimal
        from PIL import Image
        from openpyxl import load_workbook
        from django.core.files.uploadedfile import SimpleUploadedFile
        from core.models import (
            HomeroomAdvisor,
            HomeroomAuditLog,
            HomeroomBankAccount,
            HomeroomDutyAssignment,
            HomeroomFeeCollection,
            HomeroomFinanceEntry,
            HomeroomPhotoSubmission,
            HomeroomWaitlistEntry,
            HomeroomWorkGroupSet,
            SystemSetting,
        )

        ca = Client()
        ca.force_login(self.admin)
        ca.post(reverse('core:admin_oauth_settings'), {'action': 'save_all', 'homeroom_class_code': self.room.code})
        cur_yr = SystemSetting.get().current_academic_year if hasattr(SystemSetting.get(), 'current_academic_year') else '2569'
        from core.services import get_current_academic_year
        cur_yr = get_current_academic_year()

        st2 = User.objects.create_user(
            username='51502', password='pw', role='student', student_id='51502',
            first_name='คนที่สอง', last_name='ทดสอบ',
            classroom=self.room, room_code=self.room.code, class_number=2,
        )
        self.student.class_number = 1
        self.student.save()

        ct = Client()
        ct.force_login(self.teacher)
        cs = Client()
        cs.force_login(self.student)

        # ตั้งค่าครูที่ปรึกษา 2 ท่าน -> ท้ายรายงานบัญชีห้องต้องลงชื่อเฉพาะครูที่ปรึกษาคนแรกคนเดียว!
        HomeroomAdvisor.objects.create(academic_year=cur_yr, room_code=self.room.code, order_no=1, full_name='ครูสุรชัย คนแรก', phone='0811111111')
        HomeroomAdvisor.objects.create(academic_year=cur_yr, room_code=self.room.code, order_no=2, full_name='ครูสันติ คนที่สอง', phone='0822222222')

        # 1. แนบสลิป + โอน/เบิกชดเชยระหว่าง 2 บัญชี + ลงชื่อครูคนแรกคนเดียว + Audit Log
        slip_buf = io.BytesIO()
        Image.new('RGB', (120, 120), color='green').save(slip_buf, format='PNG')
        slip_file = SimpleUploadedFile('slip.png', slip_buf.getvalue(), content_type='image/png')

        ct.post(reverse('core:homeroom_finance'), {
            'action': 'add_entry',
            'account_type': HomeroomBankAccount.TYPE_DEPOSIT,
            'entry_date': '2026-06-05',
            'description': 'ยอดยกมาเงินห้อง',
            'income': '3000.00',
            'expense': '0',
            'receipt_image': slip_file,
        })
        ent_dep = HomeroomFinanceEntry.objects.get(description='ยอดยกมาเงินห้อง')
        self.assertTrue(bool(ent_dep.receipt_image))

        ct.post(reverse('core:homeroom_finance'), {
            'action': 'transfer_between_accounts',
            'direction': 'deposit_to_advance',
            'entry_date': '2026-06-06',
            'amount': '500.00',
            'description': 'เบิกชดเชยค่าอุปกรณ์',
        })
        self.assertTrue(HomeroomFinanceEntry.objects.filter(account__account_type=HomeroomBankAccount.TYPE_DEPOSIT, expense=Decimal('500.00')).exists())
        self.assertTrue(HomeroomFinanceEntry.objects.filter(account__account_type=HomeroomBankAccount.TYPE_ADVANCE, income=Decimal('500.00')).exists())

        r_rep = ct.get(reverse('core:homeroom_finance') + '?tab=report')
        html_rep = r_rep.content.decode('utf-8')
        sig_block = html_rep[html_rep.index('id="finReportSignatureBlock"'):]
        sig_block = sig_block[:sig_block.index('</div>\n</div>') + 20]
        self.assertIn('ครูสุรชัย คนแรก', sig_block)
        self.assertNotIn('ครูสันติ คนที่สอง', sig_block)

        r_xlsx = ct.get(reverse('core:homeroom_finance') + '?tab=report&export=xlsx')
        wb = load_workbook(io.BytesIO(r_xlsx.content))
        ws = wb.active
        sig_texts = ' '.join(str(ws.cell(r, c).value or '') for r in range(1, ws.max_row + 1) for c in range(1, 7))
        self.assertIn('ลงชื่อ ......................................................', sig_texts)
        self.assertIn('ครูสุรชัย คนแรก', sig_texts)
        self.assertNotIn('ครูสันติ คนที่สอง', sig_texts)

        # 2. เก็บเงินห้องรายคน: สร้างรอบ -> เช็กจ่าย AJAX -> ส่งคนค้างเข้าว่าที่ -> นำยอดเข้าบัญชีห้อง (กดซ้ำไม่เบิ้ล)
        ct.post(reverse('core:homeroom_finance'), {
            'action': 'create_fee_collection',
            'title': 'ค่าบำรุงห้องเทอม 1',
            'amount_per_student': '200.00',
        })
        col = HomeroomFeeCollection.objects.get(title='ค่าบำรุงห้องเทอม 1')
        r_tog = ct.post(reverse('core:homeroom_finance'), {
            'action': 'toggle_fee_payment',
            'ajax': '1',
            'collection_id': col.id,
            'student_id': self.student.id,
            'is_paid': '1',
        })
        self.assertEqual(r_tog.status_code, 200)
        j_tog = r_tog.json()
        self.assertTrue(j_tog['ok'])
        self.assertEqual(j_tog['paid_count'], 1)
        self.assertEqual(j_tog['unpaid_count'], 1)
        self.assertIn(st2.get_full_name(), j_tog['line_unpaid_text'])

        ct.post(reverse('core:homeroom_finance'), {'action': 'push_unpaid_fee_waitlist', 'collection_id': col.id})
        self.assertTrue(HomeroomWaitlistEntry.objects.filter(student=st2, source_ref=f'fee_{col.id}').exists())
        self.assertFalse(HomeroomWaitlistEntry.objects.filter(student=self.student, source_ref=f'fee_{col.id}').exists())

        ct.post(reverse('core:homeroom_finance'), {'action': 'deposit_fee_collection', 'collection_id': col.id})
        col.refresh_from_db()
        self.assertEqual(col.deposited_amount, Decimal('200.00'))
        # กดซ้ำตอนยังไม่มียอดเพิ่ม -> ยอดต้องไม่เบิ้ล
        ct.post(reverse('core:homeroom_finance'), {'action': 'deposit_fee_collection', 'collection_id': col.id})
        self.assertEqual(HomeroomFinanceEntry.objects.filter(description__icontains='ค่าบำรุงห้องเทอม 1').count(), 1)

        # 3. ตรวจรูปไม่ผ่าน -> คิวครูอนุมัติรูปเอง (Override) + ทดสอบปิด homeroom_photo_strict_waitlist
        ct.post(reverse('core:homeroom_settings'), {'action': 'save_photo_policy'})  # unchecked -> False
        setting = SystemSetting.get()
        self.assertFalse(setting.homeroom_photo_strict_waitlist)

        bad_buf = io.BytesIO()
        Image.new('RGB', (300, 300), color=(220, 220, 220)).save(bad_buf, format='JPEG')
        bad_file = SimpleUploadedFile('bad_face.jpg', bad_buf.getvalue(), content_type='image/jpeg')
        wl_before = HomeroomWaitlistEntry.objects.filter(student=self.student).count()
        cs.post(reverse('core:student_profile'), {'action': 'upload_cropped_avatar', 'avatar_file': bad_file})
        # เพราะปิดโหมด strict -> ไม่เพิ่มเข้าว่าที่ทันที แต่สร้างคิวรอครูตรวจ
        self.assertEqual(HomeroomWaitlistEntry.objects.filter(student=self.student).count(), wl_before)
        sub = HomeroomPhotoSubmission.objects.get(student=self.student, status=HomeroomPhotoSubmission.STATUS_REJECTED)
        r_mem = ct.get(reverse('core:homeroom_members'))
        self.assertContains(r_mem, 'approve_photo_override')

        ct.post(reverse('core:homeroom_members'), {'action': 'approve_photo_override', 'submission_id': sub.id})
        sub.refresh_from_db()
        self.student.refresh_from_db()
        self.assertEqual(sub.status, HomeroomPhotoSubmission.STATUS_APPROVED)
        self.assertTrue(bool(self.student.profile_photo))

        # 4. เวรประจำวัน: สลับเวร 2 วัน + แท็บสถิติ + ข้อความ LINE
        d1, d2 = date(2026, 6, 10), date(2026, 6, 11)
        HomeroomDutyAssignment.objects.create(academic_year=cur_yr, room_code=self.room.code, duty_date=d1, student=self.student, group_no=1, slot_no=1)
        HomeroomDutyAssignment.objects.create(academic_year=cur_yr, room_code=self.room.code, duty_date=d2, student=st2, group_no=2, slot_no=1)
        ct.post(reverse('core:homeroom_duty'), {
            'action': 'swap_duty_dates',
            'year': 2026, 'month': 6, 'tab': 'calendar',
            'date_a': '2026-06-10', 'date_b': '2026-06-11',
        })
        self.assertTrue(HomeroomDutyAssignment.objects.filter(duty_date=d1, student=st2).exists())
        self.assertTrue(HomeroomDutyAssignment.objects.filter(duty_date=d2, student=self.student).exists())
        r_stats = ct.get(reverse('core:homeroom_duty') + '?year=2026&month=6&tab=stats')
        self.assertContains(r_stats, 'สถิติเวรประจำวันรายกลุ่ม')
        r_cal = ct.get(reverse('core:homeroom_duty') + '?year=2026&month=6&tab=calendar')
        self.assertContains(r_cal, 'ตารางเวรประจำวัน ห้อง')

        # 5. กลุ่มงาน: ปุ่มย้ายบนมือถือ + ข้อความ LINE
        ct.post(reverse('core:homeroom_groups'), {'action': 'create_group_set', 'title': 'กลุ่มทดลองมือถือ', 'group_count': 2, 'selection_open': '1'})
        gset = HomeroomWorkGroupSet.objects.get(title='กลุ่มทดลองมือถือ')
        self.assertContains(ct.get(reverse('core:homeroom_groups') + f'?open_set={gset.id}'), 'wg-mobile-move')
        self.assertContains(cs.get(reverse('core:student_homeroom_groups')), 'stu-wg-mobile-move')

        # 6. Backup ZIP & คัดลอกตั้งค่าข้ามปีการศึกษา
        r_zip = ct.get(reverse('core:homeroom_settings') + '?export=backup_zip')
        self.assertEqual(r_zip.status_code, 200)
        with zipfile.ZipFile(io.BytesIO(r_zip.content), 'r') as zf:
            names = set(zf.namelist())
            self.assertEqual(names, {'members_roster.xlsx', 'contacts.xlsx', 'finance_report.xlsx', 'homeroom_backup.json'})

        HomeroomAdvisor.objects.create(academic_year='2568', room_code='409', order_no=1, full_name='ครูปีเก่า 2568', phone='0899999999')
        HomeroomAdvisor.objects.filter(academic_year=cur_yr, room_code=self.room.code).delete()
        ct.post(reverse('core:homeroom_settings'), {'action': 'copy_settings_from_year', 'source_year': '2568', 'source_room': '409'})
        self.assertTrue(HomeroomAdvisor.objects.filter(academic_year=cur_yr, room_code=self.room.code, full_name='ครูปีเก่า 2568').exists())
        self.assertTrue(HomeroomAuditLog.objects.filter(room_code=self.room.code).count() >= 5)

    def test_sidebar_semester_18px_and_homeroom_profile_summary_charts(self):
        """ทดสอบ: ลดขนาดข้อความ ภาคเรียนที่ ในแถบเมนูเหลือ 18px และหน้าสรุปผลการกรอกข้อมูลส่วนตัว (กราฟวงกลม, กราฟเส้น, Copy ข้อความ/ตาราง, Excel)"""
        import io
        from openpyxl import load_workbook
        from core.homeroom_views import seed_standard_homeroom_profile_fields
        from core.models import HomeroomStudentProfile

        ca = Client()
        ca.force_login(self.admin)
        ca.post(reverse('core:admin_oauth_settings'), {'action': 'save_all', 'homeroom_class_code': self.room.code})
        seed_standard_homeroom_profile_fields()

        st2 = User.objects.create_user(
            username='51602', password='pw', role='student', student_id='51602',
            first_name='คนที่สอง', last_name='วิเคราะห์',
            classroom=self.room, room_code=self.room.code, class_number=2,
        )
        self.student.class_number = 1
        self.student.save()

        HomeroomStudentProfile.objects.create(
            student=self.student,
            nickname='หนึ่ง',
            answers_json=json.dumps({
                'nickname': 'หนึ่ง',
                'study_plan': 'วิศวะ',
                'rd_military': 'เรียน',
                'religion': 'พุทธ',
                'm_ton_gpax': '3.80',
                'height_cm': '172',
                'weight_kg': '62',
                'birth_date': '2011-05-14',
                'chronic_disease': 'ภูมิแพ้อากาศ',
                'food_allergy': '-',
                'scholarship_request': '-',
                'target_faculty': 'วิศวกรรมคอมพิวเตอร์',
                'class_positions': ['หัวหน้าห้อง', 'เหรัญญิกห้อง'],
            }, ensure_ascii=False),
        )
        HomeroomStudentProfile.objects.create(
            student=st2,
            nickname='สอง',
            answers_json=json.dumps({
                'nickname': 'สอง',
                'study_plan': 'แพทย์',
                'rd_military': 'ไม่เรียน',
                'religion': 'พุทธ',
                'm_ton_gpax': '3.60',
                'height_cm': '168',
                'weight_kg': '54',
                'birth_date': '2011-05-20',
                'chronic_disease': '-',
                'food_allergy': 'กุ้ง',
                'scholarship_request': 'ต้องการทุนเรียนดี',
                'target_faculty': 'แพทยศาสตร์',
                'class_positions': ['หัวหน้าห้อง', 'ทีมรายงานไลน์กลุ่ม'],
            }, ensure_ascii=False),
        )

        ct = Client()
        ct.force_login(self.teacher)
        cs = Client()
        cs.force_login(self.student)

        # 1. แถบเมนูซ้ายขนาดภาคเรียนที่เหลือ 18px และมีเมนู สรุปข้อมูลส่วนตัว
        r_tdash = ct.get(reverse('core:homeroom_dashboard'))
        self.assertContains(r_tdash, 'sidebar-semester-banner')
        self.assertContains(r_tdash, 'font-size:18px;')
        self.assertNotContains(r_tdash, 'font-size:30px;')
        self.assertContains(r_tdash, 'id="globalDualSaveScript"')
        self.assertContains(r_tdash, 'refreshDualSaveButtons')
        self.assertContains(r_tdash, reverse('core:homeroom_profile_summary'))

        # 2. หน้าสรุปข้อมูลส่วนตัว (กราฟวงกลม, กราฟเส้น, สถิติ GPAX/ส่วนสูง/น้ำหนัก, ข้อความ Copy)
        r_sum = ct.get(reverse('core:homeroom_profile_summary'))
        self.assertEqual(r_sum.status_code, 200)
        self.assertContains(r_sum, 'chart.umd.min.js')
        self.assertContains(r_sum, '3.70')   # GPAX เฉลี่ย (3.80 + 3.60) / 2
        self.assertContains(r_sum, '170.00') # ส่วนสูงเฉลี่ย (172 + 168) / 2
        self.assertContains(r_sum, '58.00')  # น้ำหนักเฉลี่ย (62 + 54) / 2
        self.assertContains(r_sum, 'gpax_by_student_line')
        self.assertContains(r_sum, 'height_weight_line')
        self.assertContains(r_sum, 'completion_status')
        self.assertContains(r_sum, 'Copy รูป')
        self.assertContains(r_sum, 'Copy ข้อความ')

        # 3. ส่งออก Excel สรุปข้อมูลส่วนตัว
        r_xlsx = ct.get(reverse('core:homeroom_profile_summary') + '?export=xlsx')
        self.assertEqual(r_xlsx.status_code, 200)
        wb = load_workbook(io.BytesIO(r_xlsx.content))
        ws = wb.active
        all_cells = ' '.join(str(ws.cell(r, c).value or '') for r in range(1, ws.max_row + 1) for c in range(1, 5))
        self.assertIn('สรุปผลการกรอกข้อมูลส่วนตัว', all_cells)
        self.assertIn('GPAX เฉลี่ย 3.70', all_cells)

        # 4. นักเรียนเข้าหน้าสรุปฝั่งครูไม่ได้
        r_s = cs.get(reverse('core:homeroom_profile_summary'))
        self.assertEqual(r_s.status_code, 302)

    def test_homeroom_datalabels_admin_member_print_and_announcements(self):
        """ทดสอบ: Django Admin register ครบ, Offline Chart.js + Data Labels บนกราฟ, พิมพ์ใบระเบียนรายคน A4, กระดานประกาศปักหมุด, และแยก MEDIA_ROOT ทดสอบ"""
        from pathlib import Path
        from django.contrib import admin as django_admin
        from core.models import (
            HomeroomAnnouncement, HomeroomAuditLog, HomeroomBankAccount,
            HomeroomFeeCollection, HomeroomFinanceEntry, HomeroomPhotoSubmission,
            HomeroomStudentProfile, HomeroomWaitlistEntry,
        )

        # 1. แยก MEDIA_ROOT ใน test ออกจาก media/ จริง
        self.assertIn('comsc4_test_media_', str(settings.MEDIA_ROOT))

        # 2. ลงทะเบียนโมเดล Homeroom ใน Django Admin ครบถ้วน
        for mdl in (
            HomeroomBankAccount, HomeroomFinanceEntry, HomeroomAuditLog,
            HomeroomWaitlistEntry, HomeroomPhotoSubmission, HomeroomFeeCollection,
            HomeroomAnnouncement, HomeroomStudentProfile,
        ):
            self.assertIn(mdl, django_admin.site._registry)

        ca = Client()
        ca.force_login(self.admin)
        ca.post(reverse('core:admin_oauth_settings'), {'action': 'save_all', 'homeroom_class_code': self.room.code})
        self.student.class_number = 1
        self.student.save()
        HomeroomStudentProfile.objects.create(
            student=self.student,
            nickname='หนึ่ง',
            answers_json=json.dumps({'nickname': 'หนึ่ง', 'study_plan': 'วิศวะ'}, ensure_ascii=False),
        )

        ct = Client()
        ct.force_login(self.teacher)
        cs = Client()
        cs.force_login(self.student)

        # 3. Offline Chart.js + Data Labels บนกราฟ
        chart_js_path = Path(settings.BASE_DIR) / 'static' / 'js' / 'chart.umd.min.js'
        self.assertTrue(chart_js_path.exists() and chart_js_path.stat().st_size > 100000)
        r_sum = ct.get(reverse('core:homeroom_profile_summary'))
        self.assertEqual(r_sum.status_code, 200)
        self.assertContains(r_sum, 'psDataLabelsPlugin')
        self.assertContains(r_sum, 'psToggleDataLabels')

        # 4. พิมพ์ใบระเบียนประวัตินักเรียนรายบุคคล (1 คน / 1 หน้า A4)
        r_mem = ct.get(reverse('core:homeroom_members'))
        self.assertContains(r_mem, 'memberDetailPrintLink')
        r_print = ct.get(reverse('core:homeroom_member_print', args=[self.student.id]))
        self.assertEqual(r_print.status_code, 200)
        self.assertContains(r_print, 'ใบระเบียนข้อมูลส่วนตัวนักเรียน')
        self.assertContains(r_print, self.student.get_full_name())
        self.assertContains(r_print, 'หนึ่ง')
        self.assertEqual(cs.get(reverse('core:homeroom_member_print', args=[self.student.id])).status_code, 302)

        # 5. กระดานประกาศประจำห้อง (ฝั่งครู -> แดชบอร์ดนักเรียน)
        ct.post(reverse('core:homeroom_dashboard'), {
            'action': 'add_homeroom_announcement',
            'title': 'พรุ่งนี้แต่งชุดลูกเสือ',
            'body': 'กรุณาเตรียมหมวกและผ้าพันคอให้พร้อม',
            'badge_color': 'danger',
            'is_pinned': '1',
        })
        ann = HomeroomAnnouncement.objects.get(title='พรุ่งนี้แต่งชุดลูกเสือ')
        r_sdash = cs.get(reverse('core:student_dashboard'))
        self.assertContains(r_sdash, 'ประกาศประจำห้องจากครูที่ปรึกษา')
        self.assertContains(r_sdash, 'พรุ่งนี้แต่งชุดลูกเสือ')
        self.assertContains(r_sdash, 'กรุณาเตรียมหมวกและผ้าพันคอให้พร้อม')

        # ปิดแสดงผล -> ไม่แสดงบนแดชบอร์ดนักเรียน
        ct.post(reverse('core:homeroom_dashboard'), {
            'action': 'toggle_homeroom_announcement_active',
            'announcement_id': ann.id,
        })
        r_sdash2 = cs.get(reverse('core:student_dashboard'))
        self.assertNotContains(r_sdash2, 'พรุ่งนี้แต่งชุดลูกเสือ')

    def test_menu_reorg_merged_session_video_worksheets_and_batch_holidays(self):
        """ทดสอบ: รวมตั้งค่า 1-Session เข้ากับ จัดการผู้ดูแล, ย้ายสร้างสรุปการลงคะแนนเข้าท้าย ห้องของฉัน, สร้างใบงานจากวิดีโอทุกบทเรียน, และจดจำวันหยุด+ตั้งวันหยุดหลายวันพร้อมกัน"""
        from datetime import date
        from core.models import (
            HomeroomDutyAssignment, HomeroomDutyGroup, HomeroomDutyGroupMember,
            HomeroomHoliday, HomeroomHolidayType, LearningActivity, LessonContent,
            SystemSetting, UserSession,
        )
        from core.services import ensure_default_clang_lessons, ensure_video_worksheets_from_lessons

        ca = Client()
        ca.force_login(self.admin)
        ca.post(reverse('core:admin_oauth_settings'), {'action': 'save_all', 'homeroom_class_code': self.room.code})

        # 1. เมนูซ้ายฝั่ง Admin: จัดการผู้ดูแล (รวม 1-Session), ไม่มีเมนูตั้งค่า 1-Session แยก, ไม่มี การทำงาน, สร้างสรุปการลงคะแนนอยู่ท้าย ห้องของฉัน
        r_staff = ca.get(reverse('core:admin_manage_staff'))
        self.assertEqual(r_staff.status_code, 200)
        html_staff = r_staff.content.decode('utf-8')
        self.assertIn('จัดการผู้ดูแล', html_staff)
        self.assertNotIn('จัดการ Admin / ผู้ดูแล', html_staff)
        self.assertNotIn(reverse('core:admin_session_settings'), html_staff)
        self.assertIn('ตั้งค่า 1-Session ต่อบัญชี', html_staff)
        self.assertNotIn('id="teacherWorkNav"', html_staff)

        hr_start = html_staff.index('id="teacherHomeroomNav"')
        hr_block = html_staff[hr_start:html_staff.index('</div>', hr_start)]
        expected_urls = [
            reverse('core:homeroom_dashboard'),
            reverse('core:homeroom_members'),
            reverse('core:homeroom_contacts'),
            reverse('core:homeroom_duty'),
            reverse('core:homeroom_profile_summary'),
            reverse('core:homeroom_grades'),
            reverse('core:homeroom_finance'),
            reverse('core:teacher_vote_summary_list'),
            reverse('core:homeroom_settings'),
        ]
        positions = [hr_block.index(u) for u in expected_urls]
        self.assertEqual(positions, sorted(positions))
        self.assertNotIn(reverse('core:homeroom_waitlist'), hr_block)
        self.assertNotIn(reverse('core:homeroom_groups'), hr_block)
        self.assertNotIn(reverse('core:homeroom_polls'), hr_block)
        self.assertNotIn(reverse('core:homeroom_personality_summary'), hr_block)
        self.assertIn('สรุปผล', hr_block)
        self.assertIn('สรุปแบบประเมิน', hr_block)
        self.assertIn('ตั้งค่าห้องของฉัน', hr_block)

        # บันทึกนโยบาย 1-Session และเตะ Session จากหน้า manage_staff ได้จริง
        sess = UserSession.objects.create(user=self.student, session_token='tok_test_1', is_active=True, ip_address='127.0.0.1')
        ca.post(reverse('core:admin_manage_staff'), {
            'action': 'save_policy',
            'enforce_single_session_student': '1',
            'enforce_single_session_staff': '1',
        })
        s = SystemSetting.get()
        self.assertTrue(s.enforce_single_session_student)
        self.assertTrue(s.enforce_single_session_staff)
        ca.post(reverse('core:admin_manage_staff'), {'action': 'revoke_session', 'session_id': sess.id})
        sess.refresh_from_db()
        self.assertFalse(sess.is_active)

        # 2. สร้างกิจกรรมใบงานศึกษาจากวิดีโอครบทุกบทเรียน (CLANG 18 บท)
        s.current_semester = '1'
        s.save(update_fields=['current_semester'])
        ensure_default_clang_lessons(academic_year=s.current_academic_year, created_by=self.teacher)
        ct = Client()
        ct.force_login(self.teacher)
        ct.post(reverse('core:teacher_activities'), {'action': 'generate_video_worksheets'})
        ws_qs = LearningActivity.objects.filter(academic_year=s.current_academic_year, semester='1', title__icontains='ศึกษาจากวิดีโอ')
        self.assertEqual(ws_qs.count(), 18)
        first_ws = ws_qs.order_by('order_no').first()
        self.assertIn('https://www.youtube.com/embed/ZsUw-7bJFzI', first_ws.content_html)
        # รันซ้ำไม่สร้างเบิ้ล
        res_dup = ensure_video_worksheets_from_lessons(academic_year=s.current_academic_year, semester='1', created_by=self.teacher)
        self.assertEqual(len(res_dup['created']), 0)
        self.assertEqual(res_dup['skipped'], 18)

        # 3. ปฏิทินเวรประจำวัน: เลือกวันหยุดพร้อมกัน (add_holiday_dates_batch) + จดจำประเภทวันหยุดล่าสุด + เลื่อนเวรอัตโนมัติ
        ht1 = HomeroomHolidayType.objects.create(name='วันเรียน รด.', color_hex='#2563eb', bg_color_hex='#dbeafe', order_no=10)
        ht2 = HomeroomHolidayType.objects.create(name='วันสอบ', color_hex='#dc2626', bg_color_hex='#fee2e2', order_no=11)
        g1 = HomeroomDutyGroup.objects.create(academic_year=s.current_academic_year, room_code=self.room.code, group_no=1, name='กลุ่ม 1')
        HomeroomDutyGroupMember.objects.create(group=g1, student=self.student, order_no=1)
        # จัดเวรวันที่ 10-12 มิ.ย. 2569 (พุธ พฤหัส ศุกร์) แล้วตั้งวันหยุดพร้อมกัน 10-11 มิ.ย. 2569
        HomeroomDutyAssignment.objects.create(academic_year=s.current_academic_year, room_code=self.room.code, duty_date=date(2026, 6, 10), student=self.student, duty_group=g1, group_no=1, slot_no=1)

        ct.post(reverse('core:homeroom_duty'), {
            'action': 'add_holiday_dates_batch',
            'year': 2026, 'month': 6, 'tab': 'calendar',
            'holiday_dates': '2026-06-10,2026-06-11',
            'holiday_type_id': ht2.id,
            'title': 'สอบกลางภาค 2 วัน',
            'clear_duties': '1',
        })
        self.assertEqual(HomeroomHoliday.objects.filter(room_code=self.room.code, holiday_date__in=[date(2026, 6, 10), date(2026, 6, 11)], holiday_type=ht2).count(), 2)
        self.assertEqual(ct.session.get('hr_last_holiday_type_id'), ht2.id)
        # เวรวันที่ 10 มิ.ย. ต้องถูกเลื่อนข้ามวันหยุด 10-11 มิ.ย. ไปวันทำการถัดไป (12 มิ.ย.)
        self.assertFalse(HomeroomDutyAssignment.objects.filter(room_code=self.room.code, duty_date=date(2026, 6, 10)).exists())
        self.assertTrue(HomeroomDutyAssignment.objects.filter(room_code=self.room.code, duty_date=date(2026, 6, 12), student=self.student).exists())

        r_duty = ct.get(reverse('core:homeroom_duty') + '?year=2026&month=6&tab=calendar')
        self.assertContains(r_duty, 'id="bulkHolidayBar"')
        self.assertContains(r_duty, 'Shift+คลิก')
        self.assertContains(r_duty, f'option value="{ht2.id}" selected')

        # ยกเลิกวันหยุดที่เลือกพร้อมกัน
        ct.post(reverse('core:homeroom_duty'), {
            'action': 'remove_holiday_dates_batch',
            'year': 2026, 'month': 6, 'tab': 'calendar',
            'holiday_dates': '2026-06-10,2026-06-11',
        })
        self.assertEqual(HomeroomHoliday.objects.filter(room_code=self.room.code, holiday_date__in=[date(2026, 6, 10), date(2026, 6, 11)]).count(), 0)

    def test_duty_cancel_autorun_profile_insights_and_homeroom_grades(self):
        """ทดสอบ: ปุ่มบันทึกวันหยุด + รันเลขเวรอัตโนมัติเมื่อยกเลิกวันหยุด + วิเคราะห์ข้อมูลส่วนตัว + เมนูผลการเรียนครู/นักเรียนและการจัดกลุ่มทางสถิติ 5 ระดับ"""
        from datetime import date
        from core.models import (
            HomeroomDutyAssignment, HomeroomDutyGroup, HomeroomDutyGroupMember,
            HomeroomGradeConfig, HomeroomGradeSubject, HomeroomHoliday, HomeroomHolidayType,
            HomeroomStudentProfile, HomeroomStudentSubjectScore, HomeroomStudentTermGPA,
            SystemSetting,
        )

        # ตั้งค่าห้องของฉัน + สร้างนักเรียนร่วมห้องเพิ่มเพื่อคำนวณ Mean / SD 5 กลุ่ม
        ct = Client()
        ct.force_login(self.admin)
        ct.post(reverse('core:admin_oauth_settings'), {'action': 'save_all', 'homeroom_class_code': self.room.code})
        cur_yr = SystemSetting.get().current_academic_year

        extra_students = []
        gpa_t1_vals = [4.00, 3.60, 3.10, 2.70, 2.00]
        gpa_t2_vals = [3.90, 3.50, 3.00, 2.60, 2.20]
        # self.student ได้ GPA เทอม 1 = 3.60 (ดี/ดีมาก), เทอม 2 = 3.90
        self.student.student_id = '59001'
        self.student.class_number = 1
        self.student.save(update_fields=['student_id', 'class_number'])
        extra_students.append(self.student)

        for idx in range(2, 6):
            st_u = User.objects.create_user(
                username=f'stu_hr_{idx}',
                first_name=f'ทดสอบ{idx}',
                last_name=f'คนที่{idx}',
                role=User.ROLE_STUDENT,
                room_code=self.room.code,
                student_id=f'5900{idx}',
                class_number=idx,
                is_active=True,
            )
            extra_students.append(st_u)

        # 1. ปุ่ม "บันทึกวันหยุด" และรันเลขเวรอัตโนมัติเมื่อยกเลิกวันหยุด
        ht = HomeroomHolidayType.objects.create(name='วันหยุดนักขัตฤกษ์', color_hex='#dc2626', bg_color_hex='#fee2e2', order_no=1)
        g1 = HomeroomDutyGroup.objects.create(academic_year=cur_yr, room_code=self.room.code, group_no=1, name='กลุ่ม 1')
        HomeroomDutyGroupMember.objects.create(group=g1, student=self.student, order_no=1)
        g2 = HomeroomDutyGroup.objects.create(academic_year=cur_yr, room_code=self.room.code, group_no=2, name='กลุ่ม 2')
        HomeroomDutyGroupMember.objects.create(group=g2, student=extra_students[1], order_no=1)

        r_duty = ct.get(reverse('core:homeroom_duty') + '?year=2026&month=7&tab=calendar')
        self.assertContains(r_duty, 'บันทึกวันหยุด</button>')
        self.assertNotIn('บันทึกเป็นวันหยุด (', r_duty.content.decode('utf-8'))

        # จัดเวรวันที่ 1 ก.ค. (กลุ่ม 1) แล้วตั้งวันที่ 2 ก.ค. เป็นวันหยุด -> วันที่ 3 ก.ค. ควรเป็นกลุ่ม 2
        HomeroomDutyAssignment.objects.create(
            academic_year=cur_yr, room_code=self.room.code, duty_date=date(2026, 7, 1),
            student=self.student, duty_group=g1, group_no=1, slot_no=1,
        )
        ct.post(reverse('core:homeroom_duty'), {
            'action': 'add_holiday_date',
            'year': 2026, 'month': 7, 'tab': 'calendar',
            'holiday_date': '2026-07-02', 'holiday_type_id': ht.id, 'title': 'วันหยุดพิเศษ',
        })
        # ยกเลิกวันหยุด 2 ก.ค. -> ระบบรันเวรอัตโนมัติลงวันที่ 2 ก.ค. (วันทำการถัดไปจากวันที่ 1 ก.ค.)
        hol_jul2 = HomeroomHoliday.objects.get(room_code=self.room.code, holiday_date=date(2026, 7, 2))
        ct.post(reverse('core:homeroom_duty'), {
            'action': 'remove_holiday_date',
            'year': 2026, 'month': 7, 'tab': 'calendar',
            'holiday_id': hol_jul2.id,
        })
        self.assertFalse(HomeroomHoliday.objects.filter(room_code=self.room.code, holiday_date=date(2026, 7, 2)).exists())
        self.assertTrue(HomeroomDutyAssignment.objects.filter(room_code=self.room.code, duty_date=date(2026, 7, 2)).exists())

        # 2. บทวิเคราะห์ข้อมูลส่วนตัวครูเห็นได้ แต่นักเรียนไม่เห็นเมนูสรุปข้อมูลส่วนตัว (และนักเรียนเห็นเมนูผลการเรียน)
        prof, _ = HomeroomStudentProfile.objects.get_or_create(student=self.student)
        prof.answers_json = json.dumps({
            'height_cm': '172', 'weight_kg': '64', 'm_ton_gpax': '3.65',
            'rd_military': 'เรียน', 'chronic_disease': 'ภูมิแพ้', 'study_plan': 'วิทย์-คณิต',
        }, ensure_ascii=False)
        prof.save()
        r_ps = ct.get(reverse('core:homeroom_profile_summary'))
        self.assertContains(r_ps, 'บทวิเคราะห์และแปลผลข้อมูลสำหรับครูที่ปรึกษา')
        self.assertContains(r_ps, 'ข้อเสนอแนะเชิงปฏิบัติสำหรับครูที่ปรึกษา')

        cs = Client()
        cs.force_login(self.student)
        r_stu_prof = cs.get(reverse('core:student_homeroom_profile'))
        stu_html = r_stu_prof.content.decode('utf-8')
        stu_nav = stu_html[stu_html.index('id="studentHomeroomNav"'):]
        stu_nav = stu_nav[:stu_nav.index('</div>')]
        self.assertNotIn(reverse('core:homeroom_profile_summary'), stu_nav)
        self.assertNotIn('สรุปข้อมูลส่วนตัว', stu_nav)
        self.assertIn(reverse('core:student_homeroom_grades'), stu_nav)
        self.assertIn('ผลการเรียน', stu_nav)

        # 3. ครูสร้างรายวิชา (สัดส่วนเริ่มต้น 20/20/30/30) และเปิด-ปิดการกรอกคะแนนรายเทอม
        r_add_s1 = ct.post(reverse('core:homeroom_grades'), {
            'action': 'add_subject',
            'semester': '1',
            'subject_code': 'ว31101',
            'name': 'วิทยาการคำนวณ',
            'credits': '1.0',
            'pre_midterm_max': '20',
            'midterm_max': '20',
            'post_midterm_max': '30',
            'final_max': '30',
        })
        self.assertEqual(r_add_s1.status_code, 302)
        subj1 = HomeroomGradeSubject.objects.get(room_code=self.room.code, semester='1', name='วิทยาการคำนวณ')
        self.assertEqual((subj1.pre_midterm_max, subj1.midterm_max, subj1.post_midterm_max, subj1.final_max), (20.0, 20.0, 30.0, 30.0))

        # นักเรียนกรอกคะแนนกลางภาค (pre=18, mid=16 -> รวม 34/40; ถ้าต้องการ 4.0 (>=80) ต้องเก็บเพิ่ม 46 คะแนน)
        r_stu_save = cs.post(reverse('core:student_homeroom_grades'), {
            'action': 'save_scores',
            'semester': '1',
            f'pre_{subj1.id}': '18',
            f'mid_{subj1.id}': '16',
        }, follow=True)
        self.assertContains(r_stu_save, 'ต้องเก็บเพิ่ม 46.0')
        sc_obj = HomeroomStudentSubjectScore.objects.get(subject=subj1, student=self.student)
        self.assertEqual(sc_obj.pre_midterm_score, 18.0)
        self.assertEqual(sc_obj.midterm_score, 16.0)

        # ครูปิดการกรอกคะแนนเทอม 1 -> นักเรียนบันทึกทับไม่ได้
        ct.post(reverse('core:homeroom_grades'), {
            'action': 'toggle_input_open',
            'semester': '1', 'target_semester': '1', 'is_open': '0',
        })
        cfg = HomeroomGradeConfig.objects.get(academic_year=cur_yr, room_code=self.room.code)
        self.assertFalse(cfg.term1_input_open)
        cs.post(reverse('core:student_homeroom_grades'), {
            'action': 'save_scores', 'semester': '1',
            f'pre_{subj1.id}': '1', f'mid_{subj1.id}': '1',
        })
        sc_obj.refresh_from_db()
        self.assertEqual(sc_obj.pre_midterm_score, 18.0)  # ไม่ถูกแก้ทับ

        # 4. ครูนำเข้า GPA เทอม 1 และ เทอม 2 -> แบ่งกลุ่มสถิติ 5 ระดับ และเทอม 2 แสดงทั้งเฉพาะเทอม 2 และรวม 2 เทอม
        lines_t1 = '\n'.join(f'{extra_students[i].student_id} {gpa_t1_vals[i]:.2f}' for i in range(5))
        lines_t2 = '\n'.join(f'{extra_students[i].student_id} {gpa_t2_vals[i]:.2f}' for i in range(5))
        ct.post(reverse('core:homeroom_grades'), {'action': 'import_gpa_batch', 'semester': '1', 'import_text': lines_t1})
        ct.post(reverse('core:homeroom_grades'), {'action': 'import_gpa_batch', 'semester': '2', 'import_text': lines_t2})
        self.assertEqual(HomeroomStudentTermGPA.objects.filter(room_code=self.room.code, semester='1').count(), 5)
        self.assertEqual(HomeroomStudentTermGPA.objects.filter(room_code=self.room.code, semester='2').count(), 5)

        r_g2 = ct.get(reverse('core:homeroom_grades') + '?semester=2')
        html_g2 = r_g2.content.decode('utf-8')
        self.assertIn('สรุปผลทางสถิติเฉพาะ ภาคเรียนที่ 2', html_g2)
        self.assertIn('สรุปผลทางสถิติรวม 2 ภาคเรียน', html_g2)
        for tier_name in ('ดีมาก', 'ดี', 'ปานกลาง', 'พอใช้', 'ปรับปรุง'):
            self.assertIn(tier_name, html_g2)

        # ตรวจสอบความเป็นส่วนตัวฝั่งนักเรียน: เห็นเฉพาะกลุ่มและ GPA ของตนเอง ไม่เห็นชื่อ/รหัส/เกรดของเพื่อนร่วมห้อง
        # (self.student คือ index 0 -> เทอม 1 = 4.00 ดีมาก, เทอม 2 = 3.90 ดีมาก, รวม = 3.95 ดีมาก)
        r_stu_g2 = cs.get(reverse('core:student_homeroom_grades') + '?semester=2')
        stu_g_html = r_stu_g2.content.decode('utf-8')
        self.assertIn('ดีมาก', stu_g_html)
        self.assertIn('4.00', stu_g_html)
        self.assertIn('3.90', stu_g_html)
        self.assertIn('3.95', stu_g_html)
        for peer in extra_students[1:]:
            self.assertNotIn(peer.student_id, stu_g_html)
            self.assertNotIn(peer.first_name, stu_g_html)
        self.assertNotIn('2.00', stu_g_html)
        self.assertNotIn('2.20', stu_g_html)

    def test_youtube_error153_fix_menu_order_and_qa_itemized_prelim_grading(self):
        """ทดสอบ: แก้ปัญหา YouTube Error 153 + เรียง/เปลี่ยนชื่อเมนูซ้าย + ช่องพิมพ์ตอบรายข้อ Q&A พร้อมตรวจเบื้องต้นและครูยืนยันคะแนน"""
        from django.conf import settings as dj_settings
        from core.models import ActivitySubmission, LearningActivity, LessonContent, ScoreLog, SystemSetting
        from core.services import ensure_default_clang_lessons, ensure_video_worksheets_from_lessons

        self.assertEqual(getattr(dj_settings, 'SECURE_REFERRER_POLICY', None), 'strict-origin-when-cross-origin')

        s = SystemSetting.get()
        s.current_semester = '1'
        s.save(update_fields=['current_semester'])
        ensure_default_clang_lessons(academic_year=s.current_academic_year, created_by=self.teacher)
        ensure_video_worksheets_from_lessons(academic_year=s.current_academic_year, semester='1', created_by=self.teacher)

        # 1. นักเรียนเปิดดูบทเรียนและใบงานวิดีโอ -> ต้องมี meta referrer, header Referrer-Policy, referrerpolicy บน iframe และ textbox รายข้อ 1..3
        cs = Client()
        cs.force_login(self.student)
        first_lesson = LessonContent.objects.filter(academic_year=s.current_academic_year, semester='1').order_by('unit_number').first()
        r_less = cs.get(reverse('core:student_lessons') + f'?lesson_id={first_lesson.id}')
        self.assertEqual(r_less.status_code, 200)
        self.assertEqual(r_less.headers.get('Referrer-Policy'), 'strict-origin-when-cross-origin')
        less_html = r_less.content.decode('utf-8')
        self.assertIn('<meta name="referrer" content="strict-origin-when-cross-origin">', less_html)
        self.assertIn('referrerpolicy="strict-origin-when-cross-origin"', less_html)

        ws_act = LearningActivity.objects.filter(
            academic_year=s.current_academic_year, semester='1', title__icontains='ศึกษาจากวิดีโอ'
        ).order_by('order_no').first()
        self.assertEqual(len(ws_act.get_qa_questions_list()), 3)

        r_act = cs.get(reverse('core:student_activities') + f'?activity_id={ws_act.id}')
        act_html = r_act.content.decode('utf-8')
        self.assertIn('referrerpolicy="strict-origin-when-cross-origin"', act_html)
        self.assertIn('name="qa_answer_1"', act_html)
        self.assertIn('name="qa_answer_2"', act_html)
        self.assertIn('name="qa_answer_3"', act_html)
        self.assertIn('rows="3"', act_html)
        self.assertNotIn('สร้างช่อง Textbox', act_html)
        self.assertNotIn('ระบบตรวจเบื้องต้นให้อัตโนมัติและส่งให้ครูยืนยัน', act_html)

        # 2. ตรวจคำตอบเบื้องต้นผ่าน API และส่งคำตอบรายข้อ -> เก็บ qa_answers_json & prelim_score โดยยังไม่ให้ score_awarded จนกว่าครูยืนยัน
        r_ai = cs.post(reverse('core:api_activity_ai_check', args=[ws_act.id]), {
            'qa_answer_1': 'ภาษาเครื่องใช้เลขฐานสอง ส่วนภาษาระดับต่ำใช้สัญลักษณ์ย่อเช่น Assembly และภาษาระดับสูงใกล้เคียงภาษาอังกฤษเช่น Python C',
            'qa_answer_2': 'Compiler แปลโค้ดทั้งหมดเป็นโปรแกรมก่อนรัน ส่วน Interpreter แปลและทำงานทีละบรรทัด',
            'qa_answer_3': 'ภาษาซี (C) ทำงานเร็ว ควบคุมหน่วยความจำได้ละเอียด และเป็นรากฐานของระบบปฏิบัติการและภาษาอื่น',
        })
        ai_json = r_ai.json()
        self.assertTrue(ai_json['ok'])
        self.assertEqual(len(ai_json['items']), 3)
        self.assertGreater(ai_json['prelim_score'], 0)

        cs.post(reverse('core:student_activities'), {
            'action': 'submit_work',
            'activity_id': ws_act.id,
            'qa_answer_1': 'ภาษาเครื่องใช้เลขฐานสอง ส่วนภาษาระดับต่ำใช้สัญลักษณ์ย่อเช่น Assembly และภาษาระดับสูงใกล้เคียงภาษาอังกฤษเช่น Python C',
            'qa_answer_2': 'Compiler แปลโค้ดทั้งหมดเป็นโปรแกรมก่อนรัน ส่วน Interpreter แปลและทำงานทีละบรรทัด',
            'qa_answer_3': 'ภาษาซี (C) ทำงานเร็ว ควบคุมหน่วยความจำได้ละเอียด และเป็นรากฐานของระบบปฏิบัติการและภาษาอื่น',
        })
        sub = ActivitySubmission.objects.get(activity=ws_act, student=self.student)
        self.assertEqual(len(sub.get_qa_answers_map()), 3)
        self.assertEqual(sub.prelim_score, 5.0)
        self.assertIsNone(sub.score_awarded)

        # 3. ครูเห็นคะแนนประเมินเบื้องต้นในหน้า submissions และกดยืนยันให้คะแนนจริง
        ct = Client()
        ct.force_login(self.teacher)
        r_ed = ct.get(reverse('core:teacher_activity_edit', args=[ws_act.id]))
        ed_html = r_ed.content.decode('utf-8')
        self.assertIn('คะแนนเท่ากันทุกข้อ', ed_html)
        self.assertIn('step="0.01"', ed_html)
        self.assertIn('<textarea name="qa_q_model"', ed_html)
        self.assertNotIn('สร้างช่อง Textbox', ed_html)
        r_subs = ct.get(reverse('core:teacher_submissions') + f'?room={self.room.code}&activity_id={ws_act.id}')
        subs_html = r_subs.content.decode('utf-8')
        self.assertIn('ตรวจเบื้องต้น: 5.0/5', subs_html)
        self.assertIn('ดูคำตอบรายข้อ (3)', subs_html)
        self.assertIn('ยืนยันคะแนนเบื้องต้นทั้งหมด (1 รายการ)', subs_html)

        ct.post(reverse('core:teacher_submissions'), {
            'action': 'confirm_all_prelim_scores',
            'room': self.room.code,
            'activity_id': str(ws_act.id),
        })
        sub.refresh_from_db()
        self.assertEqual(sub.score_awarded, 5.0)
        self.assertTrue(ScoreLog.objects.filter(student=self.student, points=5.0, activity_submission=sub).exists())

    def test_homeroom_personality_44q_scoring_api_settings_and_summary(self):
        """ทดสอบ: แบบวิเคราะห์ลักษณะ 44 ข้อ (Big 5 + MBTI + Grit), กลับคะแนน isReversed, เมนูครู/นักเรียน, ตั้งค่า Tab 6, API JSON และสรุปวิเคราะห์ลักษณะ"""
        from core.homeroom import load_default_personality_questions, score_personality_answers
        from core.models import HomeroomPersonalityConfig, HomeroomPersonalityResponse

        # 1. ตรวจสอบ schema 44 ข้อตรงตามสเปก
        qs = load_default_personality_questions()
        self.assertEqual(len(qs), 44)
        self.assertEqual([q['id'] for q in qs], list(range(1, 45)))
        for q in qs:
            self.assertEqual(set(q.keys()), {'id', 'category', 'trait', 'isReversed', 'text'})

        # 2. ทดสอบคณิตศาสตร์ reverse scoring (6 - raw) -> ตอบ 5 ในปกติ และ 1 ในกลับคะแนน ต้องได้ 5.00 ทั้ง BIG5, MBTI (ENTJ), GRIT (5.00)
        max_answers = {q['id']: (1 if q['isReversed'] else 5) for q in qs}
        res_max = score_personality_answers(max_answers, questions=qs)
        self.assertEqual(res_max['big5']['O']['avg'], 5.0)
        self.assertEqual(res_max['big5']['C']['avg'], 5.0)
        self.assertEqual(res_max['mbti']['type'], 'ESTJ')
        self.assertEqual(res_max['grit']['ci'], 5.0)
        self.assertEqual(res_max['grit']['pe'], 5.0)
        self.assertEqual(res_max['grit']['overall'], 5.0)

        # ตั้งค่าห้องของฉัน
        ct = Client()
        ct.force_login(self.admin)
        ct.post(reverse('core:admin_oauth_settings'), {'action': 'save_all', 'homeroom_class_code': self.room.code})

        # 3. ตรวจสอบเมนูซ้ายฝั่งนักเรียน ("แบบวิเคราะห์ลักษณะ" ต่อจาก "รายละเอียดส่วนตัว") และฝั่งครู ("สรุปวิเคราะห์ลักษณะ" ต่อจาก "สรุปข้อมูลส่วนตัว")
        cs = Client()
        cs.force_login(self.student)
        r_stu_p = cs.get(reverse('core:student_homeroom_personality'))
        self.assertEqual(r_stu_p.status_code, 200)
        stu_html = r_stu_p.content.decode('utf-8')
        s_nav = stu_html[stu_html.index('id="studentHomeroomNav"'):]
        s_nav = s_nav[:s_nav.index('</div>')]
        self.assertLess(
            s_nav.index(reverse('core:student_homeroom_profile')),
            s_nav.index(reverse('core:student_homeroom_personality')),
        )
        self.assertLess(
            s_nav.index(reverse('core:student_homeroom_personality')),
            s_nav.index(reverse('core:student_homeroom_members')),
        )

        # 4. นักเรียนส่ง JSON API (/api/homeroom/personality/submit/)
        r_api = cs.post(
            reverse('core:api_student_homeroom_personality_submit'),
            data=json.dumps({'answers': {str(k): v for k, v in max_answers.items()}}),
            content_type='application/json',
        )
        self.assertEqual(r_api.status_code, 200)
        api_json = r_api.json()
        self.assertTrue(api_json['ok'])
        self.assertEqual(api_json['result']['mbti']['type'], 'ESTJ')
        resp_obj = HomeroomPersonalityResponse.objects.get(room_code=self.room.code, student=self.student)
        self.assertEqual(resp_obj.mbti_type, 'ESTJ')
        self.assertEqual(resp_obj.grit_score, 5.0)

        # 5. ครูตรวจสอบตั้งค่า Tab 6 (#hrSetPersonality), ปิดการรับคำตอบ (API ต้องคืน 403), และตรวจหน้าสรุปวิเคราะห์ลักษณะ + Excel
        r_set = ct.get(reverse('core:homeroom_settings'))
        set_html = r_set.content.decode('utf-8')
        self.assertIn('id="hrSetPersonality"', set_html)
        self.assertIn('6. วิเคราะห์ลักษณะ (44)', set_html)
        r_sum = ct.get(reverse('core:homeroom_personality_summary'))
        self.assertEqual(r_sum.status_code, 200)
        sum_html = r_sum.content.decode('utf-8')
        self.assertIn('id="hrSummarySectionTabs"', sum_html)
        self.assertIn(reverse('core:homeroom_profile_summary'), sum_html)
        self.assertIn(reverse('core:homeroom_personality_summary'), sum_html)
        self.assertIn('ESTJ', sum_html)
        self.assertIn('5.00', sum_html)

        r_xlsx = ct.get(reverse('core:homeroom_personality_summary') + '?export=xlsx')
        self.assertEqual(r_xlsx.status_code, 200)
        self.assertEqual(r_xlsx.content[:2], b'PK')

        # ปิดรับคำตอบ -> นักเรียนส่งผ่าน API ต้องถูกปฏิเสธ 403
        ct.post(reverse('core:homeroom_settings'), {
            'action': 'save_personality_config',
            'is_open': '0',
            'allow_retake': '1',
            'show_result_to_student': '1',
        })
        cfg = HomeroomPersonalityConfig.objects.get(room_code=self.room.code)
        self.assertFalse(cfg.is_open)
        r_api_closed = cs.post(
            reverse('core:api_student_homeroom_personality_submit'),
            data=json.dumps({'answers': {str(k): v for k, v in max_answers.items()}}),
            content_type='application/json',
        )
        self.assertEqual(r_api_closed.status_code, 403)

    def test_custom_a4_report_builder_homeroom_and_teacher_students(self):
        """ทดสอบ: สร้าง Report หน้าสมาชิกและหน้าจัดการนักเรียน (เลือกฟิลด์, เรียงลำดับคอลัมน์, กำหนดจำนวนคน/หน้า A4, Preview, Download Excel, กรองห้องและค้างส่งงาน)"""
        from core.models import (
            ActivitySubmission, Classroom, HomeroomStudentProfile,
            LearningActivity, SystemSetting,
        )

        ct = Client()
        ct.force_login(self.admin)
        ct.post(reverse('core:admin_oauth_settings'), {'action': 'save_all', 'homeroom_class_code': self.room.code})
        cur_yr = SystemSetting.get().current_academic_year
        cur_sem = SystemSetting.get().current_semester

        # ตั้งค่าห้องและนักเรียนเพิ่มเติม (รวม 3 คนในห้อง 01 + 1 คนในห้องอื่น)
        room2, _ = Classroom.objects.get_or_create(code='02', defaults={'name': 'ม.4/2', 'grade_level': '4'})
        self.student.student_id = '61001'
        self.student.class_number = 1
        self.student.first_name = 'สมชาย'
        self.student.last_name = 'ใจดี'
        self.student.academic_year = cur_yr
        self.student.save()

        st2 = User.objects.create_user(
            username='stu_rep_2', first_name='สมหญิง', last_name='รักเรียน',
            role=User.ROLE_STUDENT, room_code=self.room.code, academic_year=cur_yr,
            student_id='61002', class_number=2, is_active=True,
        )
        st3 = User.objects.create_user(
            username='stu_rep_3', first_name='กิตติ', last_name='มานะ',
            role=User.ROLE_STUDENT, room_code=self.room.code, academic_year=cur_yr,
            student_id='61003', class_number=3, is_active=True,
        )
        st_r2 = User.objects.create_user(
            username='stu_rep_r2', first_name='ต่างห้อง', last_name='สี่ทับสอง',
            role=User.ROLE_STUDENT, room_code=room2.code, academic_year=cur_yr,
            student_id='62001', class_number=1, is_active=True,
        )

        # รูปประจำตัวจำลอง + เลขบัตรประชาชนใน HomeroomStudentProfile
        img_buf = io.BytesIO()
        Image.new('RGB', (120, 140), color=(40, 120, 200)).save(img_buf, format='JPEG')
        self.student.profile_photo.save('rep_photo.jpg', SimpleUploadedFile('rep_photo.jpg', img_buf.getvalue(), content_type='image/jpeg'), save=True)
        HomeroomStudentProfile.objects.update_or_create(
            student=self.student,
            defaults={'nickname': 'ชาย', 'answers_json': json.dumps({'national_id': '1100700112233'})},
        )

        # 1. ปุ่มเข้าหน้าสร้างรายงานบนหน้าสมาชิก และหน้าจัดการนักเรียน
        self.assertContains(ct.get(reverse('core:homeroom_members')), reverse('core:homeroom_members_report'))
        self.assertContains(ct.get(reverse('core:teacher_students')), reverse('core:teacher_students_report'))

        # 2. Preview รายงานหน้าสมาชิก: เลือกฟิลด์ตามลำดับ national_id,photo,class_number,full_name และแบ่งหน้าละ 2 คน (มี 3 คน -> 2 หน้า A4)
        r_hr_prev = ct.get(reverse('core:homeroom_members_report'), {
            'fields': 'national_id,photo,class_number,full_name',
            'per_page': '2',
            'action': 'preview',
        })
        self.assertEqual(r_hr_prev.status_code, 200)
        hr_html = r_hr_prev.content.decode('utf-8')
        self.assertIn('แบ่งเป็น <b>2</b> หน้า A4 (หน้าละ <b>2</b> คน)', hr_html)
        self.assertIn('1100700112233', hr_html)
        self.assertLess(hr_html.index('เลขบัตรประจำตัวประชาชน</th>'), hr_html.index('ชื่อ - นามสกุล</th>'))
        self.assertIn('(หน้า 1 / 2)', hr_html)
        self.assertIn('(หน้า 2 / 2)', hr_html)

        # Download Excel หน้าสมาชิก (ต้องเป็น .xlsx และมี row_breaks แบ่งหน้า + รูปภาพแทรก)
        r_hr_dl = ct.get(reverse('core:homeroom_members_report'), {
            'fields': 'national_id,photo,class_number,full_name',
            'per_page': '2',
            'action': 'download',
        })
        self.assertEqual(r_hr_dl.status_code, 200)
        self.assertEqual(r_hr_dl.content[:2], b'PK')
        wb_hr = openpyxl.load_workbook(io.BytesIO(r_hr_dl.content))
        ws_hr = wb_hr.active
        self.assertGreaterEqual(len(ws_hr.row_breaks.brk), 1)
        self.assertEqual(ws_hr.cell(3, 1).value, 'เลขบัตรประจำตัวประชาชน')
        self.assertEqual(ws_hr.cell(3, 4).value, 'ชื่อ - นามสกุล')
        self.assertEqual(ws_hr.cell(4, 1).value, '1100700112233')
        self.assertGreaterEqual(len(ws_hr._images), 1)

        # 3. หน้าจัดการนักเรียน: สร้างใบงานแล้วให้ self.student ส่งแล้ว ส่วน st2 ค้างส่ง -> กรองเฉพาะผู้ค้างส่ง + เฉพาะห้อง self.room & room2
        act = LearningActivity.objects.create(
            title='ใบงานทดสอบ Report ค้างส่ง',
            academic_year=cur_yr,
            semester=cur_sem,
            max_score=5.0,
            is_active=True,
        )
        ActivitySubmission.objects.create(activity=act, student=self.student, work_title='ส่งแล้ว')

        r_stu_prev = ct.get(reverse('core:teacher_students_report'), {
            'year': cur_yr,
            'semester': cur_sem,
            'rooms': [self.room.code],
            'work_filter': 'missing_any',
            'fields': 'room_name,class_number,full_name,missing_count,missing_titles',
            'per_page': '20',
            'action': 'preview',
        })
        self.assertEqual(r_stu_prev.status_code, 200)
        stu_rep_html = r_stu_prev.content.decode('utf-8')
        # self.student ส่งแล้ว ต้องไม่อยู่ในรายการค้างส่ง; st_r2 อยู่คนละห้อง ต้องไม่โผล่; st2, st3 ต้องโผล่
        self.assertNotIn('61001', stu_rep_html)
        self.assertNotIn('ต่างห้อง', stu_rep_html)
        self.assertIn('สมหญิง รักเรียน', stu_rep_html)
        self.assertIn('กิตติ มานะ', stu_rep_html)
        self.assertIn('ใบงานทดสอบ Report ค้างส่ง', stu_rep_html)

        r_stu_dl = ct.get(reverse('core:teacher_students_report'), {
            'year': cur_yr,
            'semester': cur_sem,
            'rooms': [self.room.code],
            'work_filter': 'missing_any',
            'fields': 'room_name,class_number,full_name,missing_count,missing_titles',
            'per_page': '20',
            'action': 'download',
        })
        self.assertEqual(r_stu_dl.status_code, 200)
        self.assertEqual(r_stu_dl.content[:2], b'PK')

    def test_homeroom_menu_open_close_toggles_and_member_inline_all_edit(self):
        """ทดสอบ: สั่งเปิด/ปิดเมนู แบบกรอกรายละเอียดส่วนตัว & แบบวิเคราะห์ลักษณะ (ปิดแล้วซ่อนจากเมนูนักเรียน) + ปุ่มปากกาแก้ไขข้อมูลทั้งหมดในที่เดียวหน้าสมาชิก"""
        from core.models import HomeroomPersonalityConfig, HomeroomProfileField, HomeroomStudentProfile, SystemSetting

        ct = Client()
        ct.force_login(self.admin)
        ct.post(reverse('core:admin_oauth_settings'), {'action': 'save_all', 'homeroom_class_code': self.room.code})
        ct.post(reverse('core:homeroom_settings'), {'action': 'load_standard_profile_fields'})

        cs = Client()
        cs.force_login(self.student)

        # 1. ค่าเริ่มต้นเปิดอยู่ทั้งคู่ -> นักเรียนเห็นทั้ง รายละเอียดส่วนตัว และ แบบวิเคราะห์ลักษณะ
        r_m0 = cs.get(reverse('core:student_homeroom_members'))
        h0 = r_m0.content.decode('utf-8')
        nav0 = h0[h0.index('id="studentHomeroomNav"'):]
        nav0 = nav0[:nav0.index('</div>')]
        self.assertIn(reverse('core:student_homeroom_profile'), nav0)
        self.assertIn(reverse('core:student_homeroom_personality'), nav0)

        # 2. ครูปิดเมนู แบบกรอกรายละเอียดส่วนตัว -> เมนูถูกซ่อนจากนักเรียน และ POST autosave ถูกปฏิเสธ 403
        ct.post(reverse('core:homeroom_settings'), {'action': 'save_profile_open_toggle'})
        self.assertFalse(SystemSetting.get().homeroom_profile_open)
        r_m1 = cs.get(reverse('core:student_homeroom_members'))
        h1 = r_m1.content.decode('utf-8')
        nav1 = h1[h1.index('id="studentHomeroomNav"'):]
        nav1 = nav1[:nav1.index('</div>')]
        self.assertNotIn(reverse('core:student_homeroom_profile'), nav1)
        self.assertIn(reverse('core:student_homeroom_personality'), nav1)

        r_p_closed = cs.get(reverse('core:student_homeroom_profile'))
        self.assertContains(r_p_closed, 'ครูที่ปรึกษาปิดเมนูแบบกรอกรายละเอียดส่วนตัวชั่วคราว')
        r_p_auto = cs.post(reverse('core:student_homeroom_profile'), {'action': 'autosave_section', 'section_index': '0'})
        self.assertEqual(r_p_auto.status_code, 403)

        # 3. ครูปิดเมนู แบบวิเคราะห์ลักษณะ -> เมนูถูกซ่อนจากนักเรียนเช่นกัน
        ct.post(reverse('core:homeroom_settings'), {'action': 'save_personality_config', 'allow_retake': '1', 'show_result_to_student': '1'})
        r_m2 = cs.get(reverse('core:student_homeroom_members'))
        h2 = r_m2.content.decode('utf-8')
        nav2 = h2[h2.index('id="studentHomeroomNav"'):]
        nav2 = nav2[:nav2.index('</div>')]
        self.assertNotIn(reverse('core:student_homeroom_profile'), nav2)
        self.assertNotIn(reverse('core:student_homeroom_personality'), nav2)

        # เปิดกลับทั้งคู่ -> นักเรียนเห็นเมนูกลับมา
        ct.post(reverse('core:homeroom_settings'), {'action': 'save_profile_open_toggle', 'homeroom_profile_open': '1'})
        ct.post(reverse('core:homeroom_settings'), {'action': 'save_personality_config', 'is_open': '1', 'allow_retake': '1', 'show_result_to_student': '1'})
        r_m3 = cs.get(reverse('core:student_homeroom_members'))
        h3 = r_m3.content.decode('utf-8')
        nav3 = h3[h3.index('id="studentHomeroomNav"'):]
        nav3 = nav3[:nav3.index('</div>')]
        self.assertIn(reverse('core:student_homeroom_profile'), nav3)
        self.assertIn(reverse('core:student_homeroom_personality'), nav3)

        # 4. หน้าสมาชิกฝั่งครูมีปุ่มปากกา (btnToggleMemberEdit) และบันทึกข้อมูลส่วนตัวนักเรียนทั้งหมดได้ในครั้งเดียว
        r_mem = ct.get(reverse('core:homeroom_members'))
        self.assertContains(r_mem, 'id="btnToggleMemberEdit"')
        self.assertContains(r_mem, 'id="memberDetailEditForm"')

        ct.post(reverse('core:homeroom_members'), {
            'action': 'save_member_profile_all',
            'student_id': self.student.id,
            'class_number': '12',
            'first_name': 'สมปอง',
            'last_name': 'ยอดเยี่ยม',
            'nickname': 'ปอง',
            'email': 'sompong@debsirin.ac.th',
            'pf_nickname': 'ปอง',
            'pf_phone': '0891112233',
            'pf_national_id': '1100998877665',
            'pf_study_plan': 'วิทย์-คณิต',
        })
        self.student.refresh_from_db()
        prof = HomeroomStudentProfile.objects.get(student=self.student)
        ans = prof.get_answers_dict()
        self.assertEqual(self.student.class_number, 12)
        self.assertEqual(self.student.first_name, 'สมปอง')
        self.assertEqual(self.student.last_name, 'ยอดเยี่ยม')
        self.assertEqual(self.student.email, 'sompong@debsirin.ac.th')
        self.assertEqual(prof.nickname, 'ปอง')
        self.assertEqual(ans.get('phone'), '0891112233')
        self.assertEqual(ans.get('national_id'), '1100998877665')
        self.assertEqual(ans.get('study_plan'), 'วิทย์-คณิต')

    def test_ai_answer_keys_all_lessons_per_item_generate_and_post_grade_analysis(self):
        """ทดสอบ: สร้างเฉลย AI ครบทุกบทเรียน (18x3 = 54 ข้อ) + ปุ่มสร้างเฉลยรายข้อ + วิเคราะห์กระบวนการตอบรายข้อหลังครูตรวจ"""
        from core.models import ActivityAnswerKeyItem, ActivitySubmission, LearningActivity, SystemSetting
        from core.services import ensure_default_clang_lessons, ensure_video_worksheets_from_lessons

        s = SystemSetting.get()
        s.current_semester = '1'
        s.save(update_fields=['current_semester'])
        ensure_default_clang_lessons(academic_year=s.current_academic_year, created_by=self.teacher)
        ensure_video_worksheets_from_lessons(academic_year=s.current_academic_year, semester='1', created_by=self.teacher)

        # 1. ใบงานทุกบทเรียนที่สร้างใหม่ต้องมีเฉลย AI ครบ 3 ข้อ (18 * 3 = 54 ข้อ) และปิดเฉลยเริ่มต้น (is_revealed=False)
        ws_list = list(LearningActivity.objects.filter(academic_year=s.current_academic_year, semester='1', title__icontains='ศึกษาจากวิดีโอ').order_by('order_no'))
        self.assertEqual(len(ws_list), 18)
        total_ak = ActivityAnswerKeyItem.objects.filter(activity__in=ws_list).count()
        self.assertEqual(total_ak, 54)
        self.assertEqual(ActivityAnswerKeyItem.objects.filter(activity__in=ws_list, is_revealed=True).count(), 0)

        # ปุ่ม "สร้างเฉลย AI ทุกบทเรียน" ในหน้า teacher_activities ทำงานได้ซ้ำโดยไม่สร้างเบิ้ล
        ct = Client()
        ct.force_login(self.teacher)
        r_acts = ct.get(reverse('core:teacher_activities'))
        self.assertContains(r_acts, 'generate_ai_answer_keys_all')
        ct.post(reverse('core:teacher_activities'), {'action': 'generate_ai_answer_keys_all'})
        self.assertEqual(ActivityAnswerKeyItem.objects.filter(activity__in=ws_list).count(), 54)

        # 2. ครูเรียก API สร้างเฉลย AI รายข้อสำหรับใบงานแรก (และตรวจสอบปุ่มใน activity_editor)
        ws1 = ws_list[0]
        r_ed = ct.get(reverse('core:teacher_activity_edit', args=[ws1.id]) + '?tab=answer')
        self.assertContains(r_ed, 'สร้างเฉลย AI ทุกข้อ')
        self.assertContains(r_ed, 'เฉลย AI ข้อนี้')

        r_gen = ct.post(reverse('core:api_activity_ai_generate_answer', args=[ws1.id]), {'order_no': '1'})
        self.assertEqual(r_gen.status_code, 200)
        gen_json = r_gen.json()
        self.assertTrue(gen_json['ok'])
        self.assertIn('ภาษาเครื่อง', gen_json['content_html'])

        # 3. นักเรียนส่งคำตอบรายข้อ -> เก็บกระบวนการตอบรายข้อ (thinking_process, strengths, missing_points, model_hint)
        cs = Client()
        cs.force_login(self.student)
        cs.post(reverse('core:student_activities'), {
            'action': 'submit_work',
            'activity_id': ws1.id,
            'qa_answer_1': 'ภาษาเครื่องใช้ 0 และ 1 ภาษาระดับต่ำใช้ Assembly ส่วนภาษาระดับสูงเช่น C และ Python ใกล้เคียงภาษามนุษย์',
            'qa_answer_2': 'Compiler แปลทั้งหมดก่อนรัน ส่วน Interpreter แปลทีละบรรทัด',
            'qa_answer_3': 'ภาษาซีเร็วมาก',
        })
        sub = ActivitySubmission.objects.get(activity=ws1, student=self.student)
        details = sub.get_prelim_details_list()
        self.assertEqual(len(details), 3)
        self.assertTrue(details[0]['thinking_process'])
        self.assertTrue(details[0]['strengths'])
        self.assertTrue(details[0]['model_hint'])

        # ก่อนครูตรวจ (score_awarded is None): นักเรียนยังไม่เห็นผลวิเคราะห์หลังครูตรวจแล้ว & แนวคำตอบอ้างอิง
        r_stu_before = cs.get(reverse('core:student_activities') + f'?activity_id={ws1.id}')
        self.assertNotIn('ผลวิเคราะห์กระบวนการตอบรายข้อ (หลังครูตรวจแล้ว)', r_stu_before.content.decode('utf-8'))

        # หลังครูตรวจยืนยันคะแนน: นักเรียนเห็นผลวิเคราะห์กระบวนการตอบรายข้อชัดเจน
        ct.post(reverse('core:teacher_submissions'), {
            'action': 'confirm_all_prelim_scores',
            'room': self.room.code,
            'activity_id': str(ws1.id),
        })
        sub.refresh_from_db()
        self.assertIsNotNone(sub.score_awarded)

        r_stu_after = cs.get(reverse('core:student_activities') + f'?activity_id={ws1.id}')
        after_html = r_stu_after.content.decode('utf-8')
        self.assertIn('ผลวิเคราะห์กระบวนการตอบรายข้อ (หลังครูตรวจแล้ว)', after_html)
        self.assertIn('กระบวนการตอบ:', after_html)
        self.assertIn('จุดเด่น:', after_html)
        self.assertIn('จุดที่ควรพัฒนา:', after_html)
        self.assertIn('แนวคำตอบอ้างอิง:', after_html)

    def test_performance_sqlite_wal_offline_vendor_modular_views_and_security(self):
        from django.core.cache import cache
        from django.db import connection
        from django.test import RequestFactory
        from django.test.utils import CaptureQueriesContext
        from . import homeroom_views, views, views_games
        from .context_processors import site_context
        from .homeroom import duty_views, members_views
        from .models import HomeroomPoll

        # 1. SQLite timeout & LocMemCache settings
        self.assertGreaterEqual(settings.DATABASES['default'].get('OPTIONS', {}).get('timeout', 0), 20)
        self.assertEqual(settings.CACHES['default']['BACKEND'], 'django.core.cache.backends.locmem.LocMemCache')

        # 2. Local vendor assets exist and are non-empty, templates use /static/vendor/ without CDNs
        vendor_root = Path(settings.BASE_DIR) / 'static' / 'vendor'
        required_vendor = [
            'bootstrap/bootstrap.min.css',
            'bootstrap/bootstrap.bundle.min.js',
            'bootstrap-icons/bootstrap-icons.min.css',
            'bootstrap-icons/fonts/bootstrap-icons.woff2',
            'fonts/sarabun.css',
            'cropperjs/cropper.min.css',
            'cropperjs/cropper.min.js',
        ]
        for rel in required_vendor:
            fpath = vendor_root / rel
            self.assertTrue(fpath.exists(), f'Missing vendor file: {fpath}')
            self.assertGreater(fpath.stat().st_size, 1000)

        r_login = self.client.get(reverse('core:login'))
        login_html = r_login.content.decode('utf-8')
        self.assertIn('/static/vendor/bootstrap/bootstrap.min.css', login_html)
        self.assertIn('/static/vendor/bootstrap-icons/bootstrap-icons.min.css', login_html)
        self.assertIn('/static/vendor/fonts/sarabun.css', login_html)
        self.assertNotIn('cdn.jsdelivr.net', login_html)
        self.assertNotIn('fonts.googleapis.com', login_html)

        c_stu = Client()
        c_stu.force_login(self.student)
        r_dash = c_stu.get(reverse('core:student_dashboard'))
        dash_html = r_dash.content.decode('utf-8')
        self.assertIn('/static/vendor/bootstrap/bootstrap.min.css', dash_html)
        self.assertIn('/static/vendor/bootstrap/bootstrap.bundle.min.js', dash_html)
        self.assertNotIn('cdn.jsdelivr.net', dash_html)
        self.assertNotIn('fonts.googleapis.com', dash_html)

        r_prof = c_stu.get(reverse('core:student_profile'))
        prof_html = r_prof.content.decode('utf-8')
        self.assertIn('/static/vendor/cropperjs/cropper.min.css', prof_html)
        self.assertIn('/static/vendor/cropperjs/cropper.min.js', prof_html)
        self.assertNotIn('cdnjs.cloudflare.com', prof_html)

        # 3. Context processor caching reduces queries & invalidates on model save
        setting = SystemSetting.get()
        setting.homeroom_class_code = self.room.code
        setting.save()

        rf = RequestFactory()
        req_teacher = rf.get('/teacher/')
        req_teacher.user = self.teacher
        req_teacher.session = {}

        cache.clear()
        with CaptureQueriesContext(connection) as q_cold_t:
            ctx_t1 = site_context(req_teacher)
        req_teacher2 = rf.get('/teacher/')
        req_teacher2.user = self.teacher
        req_teacher2.session = {}
        with CaptureQueriesContext(connection) as q_warm_t:
            ctx_t2 = site_context(req_teacher2)
        self.assertEqual(len(q_warm_t), 0)
        self.assertEqual(ctx_t1['effective_site_title'], ctx_t2['effective_site_title'])

        req_stu1 = rf.get('/student/')
        req_stu1.user = self.student
        req_stu1.session = {}
        with CaptureQueriesContext(connection) as q_cold_s:
            ctx_s1 = site_context(req_stu1)
        req_stu2 = rf.get('/student/')
        req_stu2.user = self.student
        req_stu2.session = {}
        with CaptureQueriesContext(connection) as q_warm_s:
            ctx_s2 = site_context(req_stu2)
        self.assertLess(len(q_warm_s), len(q_cold_s))

        # Signal invalidation test: creating a LessonContent & HomeroomPoll immediately updates context
        LessonContent.objects.create(
            academic_year='2569',
            semester='2',
            unit_number=99,
            title='บททดสอบสัญญาณแคช',
            is_published=True,
        )
        HomeroomPoll.objects.create(
            academic_year='2569',
            room_code=self.room.code,
            title='โหวตทดสอบสัญญาณแคช',
            is_open=True,
            created_by=self.teacher,
        )
        req_stu3 = rf.get('/student/')
        req_stu3.user = self.student
        req_stu3.session = {}
        ctx_s3 = site_context(req_stu3)
        self.assertTrue(any(l.title == 'บททดสอบสัญญาณแคช' for l in ctx_s3['nav_lessons']))
        self.assertEqual(ctx_s3['homeroom_pending_polls_count'], 1)
        self.assertEqual(ctx_s2['homeroom_pending_polls_count'], 0)

        # 4. Modularized view modules match re-exports
        self.assertIs(views.student_sorting_view, views_games.student_sorting_view)
        self.assertIs(views.teacher_bingo_manage_view, views_games.teacher_bingo_manage_view)
        self.assertIs(views.teacher_lotto_manage_view, views_games.teacher_lotto_manage_view)
        self.assertIs(homeroom_views.homeroom_duty_view, duty_views.homeroom_duty_view)
        self.assertIs(homeroom_views.student_homeroom_duty_view, duty_views.student_homeroom_duty_view)
        self.assertIs(homeroom_views.homeroom_members_view, members_views.homeroom_members_view)
        self.assertIs(homeroom_views.homeroom_members_report_view, members_views.homeroom_members_report_view)

    def test_homeroom_menu_consolidation_editor_sticky_waitlist_and_site_title(self):
        from .models import HomeroomGradeSubject, HomeroomWaitlistEntry

        ca = Client()
        ca.force_login(self.admin)
        ct = Client()
        ct.force_login(self.teacher)
        cs = Client()
        cs.force_login(self.student)

        # ตั้งค่าห้องประจำชั้น และตั้งชื่อระบบหลักใหม่
        ca.post(reverse('core:admin_oauth_settings'), {
            'action': 'save_all',
            'site_title': 'ระบบวิทยาการคำนวณ เทพศิรินทร์',
            'site_subtitle': 'จัดการเรียนการสอน',
            'homeroom_class_code': self.room.code,
            'current_academic_year': '2569',
            'semester_config_present': '1',
            'current_semester': '1',
        })

        # 1. Admin/ครู: เมนูห้องของฉันรวมแล้ว (หน้าที่รับผิดชอบ, สรุปผล, สรุปแบบประเมิน) และแสดง Sub-tabs ครบ
        for url_name, tab_id in [
            ('core:homeroom_duty', 'id="hrDutySectionTabs"'),
            ('core:homeroom_waitlist', 'id="hrDutySectionTabs"'),
            ('core:homeroom_groups', 'id="hrDutySectionTabs"'),
            ('core:teacher_vote_summary_list', 'id="hrAssessmentSectionTabs"'),
            ('core:homeroom_polls', 'id="hrAssessmentSectionTabs"'),
            ('core:homeroom_profile_summary', 'id="hrSummarySectionTabs"'),
            ('core:homeroom_personality_summary', 'id="hrSummarySectionTabs"'),
        ]:
            resp = ct.get(reverse(url_name))
            self.assertEqual(resp.status_code, 200)
            html = resp.content.decode('utf-8')
            self.assertIn(tab_id, html)
            nav_s = html.index('id="teacherHomeroomNav"')
            nav_blk = html[nav_s:html.index('</div>', nav_s)]
            self.assertIn('หน้าที่รับผิดชอบ', nav_blk)
            self.assertIn('สรุปผล', nav_blk)
            self.assertIn('สรุปแบบประเมิน', nav_blk)
            self.assertNotIn('สรุปวิเคราะห์ลักษณะ', nav_blk)
            self.assertNotIn(reverse('core:homeroom_waitlist'), nav_blk)
            self.assertNotIn(reverse('core:homeroom_groups'), nav_blk)
            self.assertNotIn(reverse('core:homeroom_polls'), nav_blk)

        # 2. ใบงาน เฉลย: sticky header ตั้งแต่ tabs ขึ้นไป, dropdown จัดการเพิ่มเติม, ปุ่มชื่อ "บันทึก", label "ตอบ", ช่องนักเรียนไม่มี placeholder ข้อความระบบ
        sp = ScorePeriod.objects.create(
            academic_year='2569', semester='1', order_no=1, name='กลางภาค', max_score=20
        )
        act = LearningActivity.objects.create(
            academic_year='2569',
            semester='1',
            score_period=sp,
            order_no=1,
            title='ใบงานทดสอบ 1',
            activity_type=LearningActivity.TYPE_QA,
            max_score=10,
            qa_questions_json=json.dumps([
                {'no': 1, 'question': 'ภาษาซีคืออะไร', 'max_points': 10, 'model_answer': 'ภาษาคอมพิวเตอร์'}
            ], ensure_ascii=False),
            created_by=self.teacher,
        )
        r_ed = ct.get(reverse('core:teacher_activity_edit', args=[act.id]))
        ed_html = r_ed.content.decode('utf-8')
        self.assertIn('class="activity-editor-sticky-header"', ed_html)
        self.assertIn('จัดการเพิ่มเติม', ed_html)
        self.assertNotIn('บันทึกใบงาน เฉลย และเกณฑ์คะแนนทั้งหมด', ed_html)
        self.assertNotIn('แนวคำตอบ / คำสำคัญ (ไม่บังคับ)', ed_html)
        self.assertIn('<label class="form-label mb-1 small text-muted">ตอบ</label>', ed_html)

        r_sa = cs.get(reverse('core:student_activities') + f'?activity_id={act.id}')
        sa_html = r_sa.content.decode('utf-8')
        self.assertNotIn('พิมพ์คำตอบข้อที่ 1', sa_html)
        self.assertNotIn('พิมพ์คำตอบของคุณที่นี่...', sa_html)

        # 3. ปุ่มว่าที่ (✪) ในจุดต่างๆ: สรุปคุณลักษณะ, สรุปข้อมูลส่วนตัว, ข้อมูลการติดต่อ, ผลการเรียน
        HomeroomGradeSubject.objects.create(
            academic_year='2569', room_code=self.room.code, semester='1',
            subject_code='SC101', name='คอมพิวเตอร์ 1', is_active=True,
        )
        ct.post(reverse('core:homeroom_personality_summary'), {'action': 'push_personality_pending_waitlist'})
        ct.post(reverse('core:homeroom_profile_summary'), {'action': 'push_profile_incomplete_waitlist'})
        ct.post(reverse('core:homeroom_contacts'), {'action': 'push_contacts_incomplete_waitlist'})
        ct.post(reverse('core:homeroom_grades'), {'action': 'push_grades_missing_waitlist', 'semester': '1'})
        refs = set(
            HomeroomWaitlistEntry.objects.filter(
                academic_year='2569', room_code=self.room.code, student=self.student
            ).values_list('source_ref', flat=True)
        )
        self.assertIn('personality_pending_2569', refs)
        self.assertIn('profile_2569', refs)
        self.assertIn('contacts_incomplete_2569', refs)
        self.assertIn('grades_mid_t1_2569', refs)

        # 4. ข้อความ CLANG / COMSC4 ถูกเปลี่ยนเป็นชื่อระบบหลักทั้งหมด
        for r_chk in [
            Client().get(reverse('core:login')),
            ct.get(reverse('core:teacher_dashboard')),
            cs.get(reverse('core:student_dashboard')),
            ca.get(reverse('core:admin_oauth_settings')),
        ]:
            body = r_chk.content.decode('utf-8')
            self.assertIn('ระบบวิทยาการคำนวณ เทพศิรินทร์', body)
            self.assertNotIn('CLANG', body)
            self.assertNotIn('COMSC4', body)

    def test_presentations_semester_period_filter_sem1_period2_and_duty_today_highlight(self):
        from .services import ensure_default_clang_lessons, ensure_video_worksheets_from_lessons

        s = SystemSetting.get()
        s.current_semester = '1'
        s.homeroom_class_code = self.room.code
        s.save()

        ensure_default_clang_lessons(academic_year='2569', created_by=self.teacher)
        ensure_video_worksheets_from_lessons(academic_year='2569', semester='1', created_by=self.teacher)

        p1 = ScorePeriod.objects.get(academic_year='2569', semester='1', order_no=1)
        p2 = ScorePeriod.objects.get(academic_year='2569', semester='1', order_no=2)
        self.assertEqual(
            LearningActivity.objects.filter(academic_year='2569', semester='1', score_period=p1, order_no__lte=9).count(),
            9,
        )
        self.assertEqual(
            LearningActivity.objects.filter(academic_year='2569', semester='1', score_period=p2, order_no__gte=10).count(),
            9,
        )

        # สร้างกิจกรรมของภาค 2 เพื่อตรวจว่าหน้า นำเสนอใบงาน ในภาค 1 ต้องไม่ดึงของภาค 2 มาแสดง
        sp_sem2 = ScorePeriod.objects.create(
            academic_year='2569', semester='2', order_no=1, name='ช่วงที่ 1 ภาค 2', max_score=20
        )
        LearningActivity.objects.create(
            academic_year='2569', semester='2', score_period=sp_sem2, order_no=1,
            title='ใบงานเฉพาะภาค2_ห้ามโผล่', activity_type=LearningActivity.TYPE_QA, max_score=5, created_by=self.teacher
        )

        ct = Client()
        ct.force_login(self.teacher)
        r_all = ct.get(reverse('core:teacher_presentations') + f'?room={self.room.code}')
        h_all = r_all.content.decode('utf-8')
        self.assertNotIn('ใบงานเฉพาะภาค2_ห้ามโผล่', h_all)
        self.assertIn(f'ช่วงที่ 1: {p1.name}', h_all)
        self.assertIn(f'ช่วงที่ 2: {p2.name}', h_all)

        r_p1 = ct.get(reverse('core:teacher_presentations') + f'?room={self.room.code}&period_id={p1.id}')
        h_p1 = r_p1.content.decode('utf-8')
        self.assertIn('ใบงานที่ 1:', h_p1)
        self.assertNotIn('ใบงานที่ 10:', h_p1)

        r_p2 = ct.get(reverse('core:teacher_presentations') + f'?room={self.room.code}&period_id={p2.id}')
        h_p2 = r_p2.content.decode('utf-8')
        self.assertIn('ใบงานที่ 10:', h_p2)
        self.assertNotIn('ใบงานที่ 1:', h_p2)

        # หน้าเวรประจำวันทั้งครูและนักเรียน: วันที่ปัจจุบันมีสีพื้นและกรอบล้อมรอบชัดเจน
        r_td = ct.get(reverse('core:homeroom_duty') + '?tab=calendar')
        self.assertIn('#fef9c3', r_td.content.decode('utf-8'))
        self.assertIn('border: 3px solid #2563eb', r_td.content.decode('utf-8'))

        cs = Client()
        cs.force_login(self.student)
        r_sd = cs.get(reverse('core:student_homeroom_duty') + '?tab=calendar')
        self.assertIn('#fef9c3', r_sd.content.decode('utf-8'))
        self.assertIn('border: 3px solid #2563eb', r_sd.content.decode('utf-8'))

    def test_homeroom_duty_calendar_modal_marking_black_defer_and_larger_day_font(self):
        """ทดสอบปฏิทินเวร: ย้าย ทำ/ไม่ทำ/ครั้งหน้า ไปอยู่ใน popup เมื่อกดปุ่มกลุ่ม X, ครั้งหน้าเป็นสีดำ, วันที่ใหญ่ขึ้น +4px"""
        from datetime import date
        from core.models import (
            HomeroomDutyAssignment,
            HomeroomDutyGroup,
            HomeroomDutyGroupMember,
            SystemSetting,
        )

        ca = Client()
        ca.force_login(self.admin)
        ca.post(reverse('core:admin_oauth_settings'), {'action': 'save_all', 'homeroom_class_code': self.room.code})
        cur_yr = SystemSetting.get().current_academic_year

        st2 = User.objects.create_user(
            username='51499', password='pw', role=User.ROLE_STUDENT,
            student_id='51499', first_name='สอง', last_name='ทดสอบ',
            classroom=self.room, room_code=self.room.code, class_number=2,
        )
        self.student.class_number = 1
        self.student.save(update_fields=['class_number'])

        g1 = HomeroomDutyGroup.objects.create(academic_year=cur_yr, room_code=self.room.code, group_no=1, name='กลุ่มที่ 1')
        HomeroomDutyGroupMember.objects.create(group=g1, student=self.student, order_no=1)
        HomeroomDutyGroupMember.objects.create(group=g1, student=st2, order_no=2)

        duty_day = date(2026, 7, 1)
        da1 = HomeroomDutyAssignment.objects.create(
            academic_year=cur_yr, room_code=self.room.code, duty_date=duty_day,
            student=self.student, duty_group=g1, group_no=1, slot_no=1,
        )
        da2 = HomeroomDutyAssignment.objects.create(
            academic_year=cur_yr, room_code=self.room.code, duty_date=duty_day,
            student=st2, duty_group=g1, group_no=1, slot_no=2,
        )

        ct = Client()
        ct.force_login(self.teacher)
        r_cal = ct.get(reverse('core:homeroom_duty') + '?year=2026&month=7&tab=calendar')
        self.assertEqual(r_cal.status_code, 200)
        html = r_cal.content.decode('utf-8')

        # 1. วันที่ตัวใหญ่กว่าเดิม +4px และมีปุ่มกลุ่ม X เปิด modal
        self.assertIn('font-size: calc(0.78rem + 4px);', html)
        self.assertIn('class="fw-bold hr-cal-day-num"', html)
        self.assertIn('hr-group-mark-btn', html)
        self.assertIn("openMarkDutyModal('2026-07-01', 'กลุ่ม 1'", html)

        # 2. ในตารางปฏิทินต้องไม่มีปุ่ม/ฟอร์ม mark_duty_* ฝังอยู่ในช่องวันแล้ว
        table_start = html.index('id="hrDutyCalendarTable"')
        table_end = html.index('</table>', table_start)
        cal_table_html = html[table_start:table_end]
        self.assertNotIn('name="action" value="mark_duty_day_status"', cal_table_html)
        self.assertNotIn('name="action" value="mark_duty_student_status"', cal_table_html)

        # 3. Modal ทำเครื่องหมายต้องมีครบ 3 สถานะ และปุ่ม ครั้งหน้า เป็นสีดำ (#000000)
        self.assertIn('id="markDutyStatusModal"', html)
        self.assertIn('color: #ffffff !important;\n    background-color: #000000 !important;', html)
        self.assertIn('class="btn hr-btn-defer-solid w-100 fw-semibold"', html)

        # 4. ทำเครื่องหมายทั้งกลุ่มเป็น "ครั้งหน้า" (defer_next) -> ช่องวันและรายการค้างแสดงสีดำ
        ct.post(reverse('core:homeroom_duty'), {
            'action': 'mark_duty_day_status',
            'tab': 'calendar',
            'year': 2026,
            'month': 7,
            'duty_date': duty_day.isoformat(),
            'new_status': 'defer_next',
        })
        da1.refresh_from_db()
        da2.refresh_from_db()
        self.assertEqual(da1.status, HomeroomDutyAssignment.STATUS_DEFER_NEXT)
        self.assertEqual(da2.status, HomeroomDutyAssignment.STATUS_DEFER_NEXT)

        r_after_defer = ct.get(reverse('core:homeroom_duty') + '?year=2026&month=7&tab=calendar')
        html_defer = r_after_defer.content.decode('utf-8')
        self.assertIn('bg-dark-subtle border-dark text-dark', html_defer)
        self.assertIn('<span class="badge bg-dark">ครั้งหน้า</span>', html_defer)
        table_defer = html_defer[html_defer.index('id="hrDutyCalendarTable"'):]
        table_defer = table_defer[:table_defer.index('</table>')]
        self.assertNotIn('bg-warning-subtle', table_defer)
        self.assertIn('text-dark fw-bold flex-shrink-0 ms-1" title="ครั้งหน้า"', table_defer)

        # 5. ทำเครื่องหมายรายบุคคล (da1 -> done) ยังทำงานได้ปกติ
        ct.post(reverse('core:homeroom_duty'), {
            'action': 'mark_duty_student_status',
            'tab': 'calendar',
            'year': 2026,
            'month': 7,
            'duty_id': da1.id,
            'new_status': 'done',
        })
        da1.refresh_from_db()
        da2.refresh_from_db()
        self.assertEqual(da1.status, HomeroomDutyAssignment.STATUS_DONE)
        self.assertEqual(da2.status, HomeroomDutyAssignment.STATUS_DEFER_NEXT)

        # 6. ฝั่งนักเรียน: ตัวเลขวันที่ใหญ่ขึ้น +4px และสัญลักษณ์ ครั้งหน้า เป็นสีดำ (text-dark)
        ct.post(reverse('core:homeroom_duty'), {'action': 'toggle_month_publish', 'year': 2026, 'month': 7})
        cs = Client()
        cs.force_login(self.student)
        r_stu = cs.get(reverse('core:student_homeroom_duty') + '?year=2026&month=7&tab=calendar')
        self.assertEqual(r_stu.status_code, 200)
        stu_html = r_stu.content.decode('utf-8')
        self.assertIn('font-size: calc(0.78rem + 4px);', stu_html)
        self.assertIn('class="fw-bold hr-cal-day-num"', stu_html)
        self.assertIn('<span class="text-dark fw-bold">&#8635;</span>', stu_html)
        self.assertNotIn('<span class="text-warning fw-bold">&#8635;</span>', stu_html)

    def test_homeroom_duty_weekend_displays_as_holiday_default_off_and_can_cancel(self):
        """ทดสอบวันเสาร์-อาทิตย์แสดงผลเหมือนวันหยุด ค่าเริ่มต้นคือ 'หยุด' สามารถยกเลิกวันหยุดเป็นวันทำการและตั้งกลับเป็นวันหยุดได้"""
        from datetime import date
        from core.models import (
            HomeroomDutyAssignment,
            HomeroomDutyGroup,
            HomeroomDutyGroupMember,
            HomeroomHoliday,
            HomeroomHolidayType,
            HomeroomWorkingWeekend,
            SystemSetting,
        )

        ca = Client()
        ca.force_login(self.admin)
        ca.post(reverse('core:admin_oauth_settings'), {'action': 'save_all', 'homeroom_class_code': self.room.code})
        cur_yr = SystemSetting.get().current_academic_year

        st2 = User.objects.create_user(
            username='51498', password='pw', role=User.ROLE_STUDENT,
            student_id='51498', first_name='สอง', last_name='วันหยุด',
            classroom=self.room, room_code=self.room.code, class_number=2,
        )
        self.student.class_number = 1
        self.student.save(update_fields=['class_number'])

        g1 = HomeroomDutyGroup.objects.create(academic_year=cur_yr, room_code=self.room.code, group_no=1, name='กลุ่มที่ 1')
        HomeroomDutyGroupMember.objects.create(group=g1, student=self.student, order_no=1)
        g2 = HomeroomDutyGroup.objects.create(academic_year=cur_yr, room_code=self.room.code, group_no=2, name='กลุ่มที่ 2')
        HomeroomDutyGroupMember.objects.create(group=g2, student=st2, order_no=1)

        ct = Client()
        ct.force_login(self.teacher)

        # รันเวรเดือน ก.ค. 2026 (2026-07-04 เป็นเสาร์, 2026-07-05 เป็นอาทิตย์)
        ct.post(reverse('core:homeroom_duty'), {
            'action': 'auto_run_duty_month',
            'tab': 'calendar',
            'year': 2026,
            'month': 7,
            'start_group_no': 1,
            'clear_existing': '1',
        })
        sat = date(2026, 7, 4)
        sun = date(2026, 7, 5)
        self.assertFalse(HomeroomDutyAssignment.objects.filter(room_code=self.room.code, duty_date=sat).exists())
        self.assertFalse(HomeroomDutyAssignment.objects.filter(room_code=self.room.code, duty_date=sun).exists())

        # 1. ค่าเริ่มต้น เสาร์-อาทิตย์ต้องแสดงเหมือนวันหยุด ("หยุด", พื้น #e2e8f0, มีปุ่ม ยกเลิกหยุด)
        r_cal = ct.get(reverse('core:homeroom_duty') + '?year=2026&month=7&tab=calendar')
        self.assertEqual(r_cal.status_code, 200)
        html = r_cal.content.decode('utf-8')
        sat_idx = html.index('data-iso="2026-07-04"')
        sat_td = html[sat_idx:html.index('</td>', sat_idx)]
        self.assertIn('data-has-holiday="1"', sat_td)
        self.assertIn('background-color: #e2e8f0;', sat_td)
        self.assertIn('name="holiday_date" value="2026-07-04"', sat_td)
        self.assertIn('ยกเลิกหยุด</button>', sat_td)
        self.assertIn('หยุด\n', sat_td)
        self.assertNotIn('เสาร์-อาทิตย์', html)

        # 2. กดยกเลิกหยุดวันเสาร์ 2026-07-04 -> สร้าง HomeroomWorkingWeekend และจัดเวรลงวันเสาร์ได้ (ส่วนอาทิตย์ยังหยุด)
        ct.post(reverse('core:homeroom_duty'), {
            'action': 'remove_holiday_date',
            'tab': 'calendar',
            'year': 2026,
            'month': 7,
            'holiday_date': '2026-07-04',
        })
        self.assertTrue(HomeroomWorkingWeekend.objects.filter(academic_year=cur_yr, room_code=self.room.code, work_date=sat).exists())
        self.assertTrue(HomeroomDutyAssignment.objects.filter(room_code=self.room.code, duty_date=sat).exists())
        self.assertFalse(HomeroomDutyAssignment.objects.filter(room_code=self.room.code, duty_date=sun).exists())

        r_after_cancel = ct.get(reverse('core:homeroom_duty') + '?year=2026&month=7&tab=calendar')
        html_c = r_after_cancel.content.decode('utf-8')
        sat_idx_c = html_c.index('data-iso="2026-07-04"')
        sat_td_c = html_c[sat_idx_c:html_c.index('</td>', sat_idx_c)]
        self.assertIn('data-has-holiday="0"', sat_td_c)
        self.assertIn("openEditDayModal('2026-07-04')", sat_td_c)
        self.assertIn("openSetHolidayModal('2026-07-04')", sat_td_c)
        self.assertIn('btn-outline-dark', sat_td_c)
        self.assertNotIn('btn-outline-warning', sat_td_c)
        self.assertNotIn('ยกเลิกหยุด</button>', sat_td_c)

        # ฝั่งนักเรียนหลังแสดงผล: เสาร์ 2026-07-04 เห็นกลุ่มเวร, อาทิตย์ 2026-07-05 แสดงเป็นวันหยุด "หยุด" (#e2e8f0)
        ct.post(reverse('core:homeroom_duty'), {'action': 'toggle_month_publish', 'year': 2026, 'month': 7})
        cs = Client()
        cs.force_login(self.student)
        r_stu = cs.get(reverse('core:student_homeroom_duty') + '?year=2026&month=7&tab=calendar')
        self.assertEqual(r_stu.status_code, 200)
        stu_html = r_stu.content.decode('utf-8')
        self.assertIn('background-color: #e2e8f0;', stu_html)
        self.assertIn('หยุด\n', stu_html)

        # 3. ตั้งวันเสาร์ 2026-07-04 กลับเป็นวันหยุดค่าเริ่มต้น ('หยุด') -> ลบ HomeroomWorkingWeekend และไม่สร้าง HomeroomHoliday รก
        ht_off = HomeroomHolidayType.objects.get(name='หยุด')
        ct.post(reverse('core:homeroom_duty'), {
            'action': 'add_holiday_date',
            'tab': 'calendar',
            'year': 2026,
            'month': 7,
            'holiday_date': '2026-07-04',
            'holiday_type_id': ht_off.id,
            'title': '',
            'clear_duties': '1',
        })
        self.assertFalse(HomeroomWorkingWeekend.objects.filter(academic_year=cur_yr, room_code=self.room.code, work_date=sat).exists())
        self.assertFalse(HomeroomHoliday.objects.filter(academic_year=cur_yr, room_code=self.room.code, holiday_date=sat).exists())
        self.assertFalse(HomeroomDutyAssignment.objects.filter(room_code=self.room.code, duty_date=sat).exists())

        # 4. ทดสอบยกเลิกวันหยุดแบบเลือกหลายวัน (remove_holiday_dates_batch) กับวันอาทิตย์ 2026-07-05
        ct.post(reverse('core:homeroom_duty'), {
            'action': 'remove_holiday_dates_batch',
            'tab': 'calendar',
            'year': 2026,
            'month': 7,
            'holiday_dates': '2026-07-05',
        })
        self.assertTrue(HomeroomWorkingWeekend.objects.filter(academic_year=cur_yr, room_code=self.room.code, work_date=sun).exists())
        self.assertTrue(HomeroomDutyAssignment.objects.filter(room_code=self.room.code, duty_date=sun).exists())

    def test_homeroom_duty_modal_pending_reset_ajax_and_backup_working_weekends(self):
        """ทดสอบปุ่มรีเซ็ต 'รอตรวจ', การทำเครื่องหมายผ่าน AJAX ใน Modal และสำรองข้อมูล working_weekends ลง backup ZIP"""
        import io
        import zipfile
        from datetime import date
        from core.models import (
            HomeroomDutyAssignment,
            HomeroomDutyGroup,
            HomeroomDutyGroupMember,
            HomeroomWorkingWeekend,
            SystemSetting,
        )

        ca = Client()
        ca.force_login(self.admin)
        ca.post(reverse('core:admin_oauth_settings'), {'action': 'save_all', 'homeroom_class_code': self.room.code})
        cur_yr = SystemSetting.get().current_academic_year

        st2 = User.objects.create_user(
            username='51497', password='pw', role=User.ROLE_STUDENT,
            student_id='51497', first_name='สอง', last_name='เอแจ็กซ์',
            classroom=self.room, room_code=self.room.code, class_number=2,
        )
        self.student.class_number = 1
        self.student.save(update_fields=['class_number'])

        g1 = HomeroomDutyGroup.objects.create(academic_year=cur_yr, room_code=self.room.code, group_no=1, name='กลุ่มที่ 1')
        HomeroomDutyGroupMember.objects.create(group=g1, student=self.student, order_no=1)
        HomeroomDutyGroupMember.objects.create(group=g1, student=st2, order_no=2)

        duty_day = date(2026, 7, 1)
        da1 = HomeroomDutyAssignment.objects.create(
            academic_year=cur_yr, room_code=self.room.code, duty_date=duty_day,
            student=self.student, duty_group=g1, group_no=1, slot_no=1,
        )
        da2 = HomeroomDutyAssignment.objects.create(
            academic_year=cur_yr, room_code=self.room.code, duty_date=duty_day,
            student=st2, duty_group=g1, group_no=1, slot_no=2,
        )

        ct = Client()
        ct.force_login(self.teacher)

        # 1. Modal มีปุ่มรีเซ็ตกลับเป็น "รอตรวจ" (pending) และ id="markDutyAjaxFeedback"
        r_cal = ct.get(reverse('core:homeroom_duty') + '?year=2026&month=7&tab=calendar')
        self.assertEqual(r_cal.status_code, 200)
        html = r_cal.content.decode('utf-8')
        self.assertIn('id="markDutyAjaxFeedback"', html)
        self.assertIn('name="new_status" value="pending"', html)
        self.assertIn('รีเซ็ตทั้งกลุ่มกลับเป็น "รอตรวจ"', html)

        # 2. AJAX mark_duty_student_status -> done แล้วรีเซ็ตเป็น pending
        r_stu_done = ct.post(reverse('core:homeroom_duty'), {
            'action': 'mark_duty_student_status',
            'ajax': '1',
            'duty_id': da1.id,
            'new_status': 'done',
        })
        self.assertEqual(r_stu_done.status_code, 200)
        j_done = r_stu_done.json()
        self.assertTrue(j_done['ok'])
        self.assertEqual(j_done['duty_id'], da1.id)
        self.assertEqual(j_done['status'], HomeroomDutyAssignment.STATUS_DONE)
        da1.refresh_from_db()
        self.assertTrue(da1.is_completed)

        r_stu_pend = ct.post(reverse('core:homeroom_duty'), {
            'action': 'mark_duty_student_status',
            'ajax': '1',
            'duty_id': da1.id,
            'new_status': 'pending',
        })
        self.assertEqual(r_stu_pend.status_code, 200)
        j_pend = r_stu_pend.json()
        self.assertTrue(j_pend['ok'])
        self.assertEqual(j_pend['status'], HomeroomDutyAssignment.STATUS_PENDING)
        da1.refresh_from_db()
        self.assertEqual(da1.status, HomeroomDutyAssignment.STATUS_PENDING)
        self.assertFalse(da1.is_completed)
        self.assertFalse(da1.carryover_pending)

        # 3. AJAX mark_duty_day_status -> defer_next แล้วรีเซ็ตทั้งกลุ่มเป็น pending
        ct.post(reverse('core:homeroom_duty'), {
            'action': 'mark_duty_day_status',
            'ajax': '1',
            'duty_date': duty_day.isoformat(),
            'new_status': 'defer_next',
        })
        da1.refresh_from_db()
        da2.refresh_from_db()
        self.assertTrue(da1.carryover_pending)
        self.assertTrue(da2.carryover_pending)

        r_day_pend = ct.post(reverse('core:homeroom_duty'), {
            'action': 'mark_duty_day_status',
            'ajax': '1',
            'duty_date': duty_day.isoformat(),
            'new_status': 'pending',
        })
        self.assertEqual(r_day_pend.status_code, 200)
        j_day_pend = r_day_pend.json()
        self.assertTrue(j_day_pend['ok'])
        self.assertEqual(j_day_pend['status'], HomeroomDutyAssignment.STATUS_PENDING)
        self.assertEqual(j_day_pend['updated'], 2)
        da1.refresh_from_db()
        da2.refresh_from_db()
        self.assertEqual(da1.status, HomeroomDutyAssignment.STATUS_PENDING)
        self.assertEqual(da2.status, HomeroomDutyAssignment.STATUS_PENDING)
        self.assertFalse(da1.carryover_pending)
        self.assertFalse(da2.carryover_pending)

        # 4. สำรองข้อมูล ZIP ต้องมี working_weekends ใน homeroom_backup.json
        sat = date(2026, 7, 4)
        HomeroomWorkingWeekend.objects.create(
            academic_year=cur_yr, room_code=self.room.code, work_date=sat, created_by=self.teacher
        )
        r_zip = ct.get(reverse('core:homeroom_settings') + '?export=backup_zip')
        self.assertEqual(r_zip.status_code, 200)
        with zipfile.ZipFile(io.BytesIO(r_zip.content), 'r') as zf:
            backup_data = json.loads(zf.read('homeroom_backup.json').decode('utf-8'))
        self.assertIn('working_weekends', backup_data)
        self.assertEqual([w['date'] for w in backup_data['working_weekends']], [sat.isoformat()])

    def test_semester_and_score_period_isolation_across_submissions_scores_attendance_and_games(self):
        """ตรวจสอบการแยกข้อมูลตามภาคเรียนและช่วงคะแนน: ส่งงาน/Export, คำร้อง, คะแนน, ถ้วยรางวัล, บทเรียน, เช็คชื่อ, และเกม"""
        from core.models import (
            ActivityExtensionRequest,
            ActivitySubmission,
            AttendanceSession,
            BingoRoom,
            LearningActivity,
            LessonContent,
            LottoSession,
            ScorePeriod,
            SortingActivity,
            SystemSetting,
        )

        s = SystemSetting.get()
        cur_yr = s.current_academic_year
        s.current_semester = SystemSetting.SEMESTER_1
        s.semester1_rooms_json = json.dumps([self.room.code])
        s.save()

        # สร้างช่วงคะแนน 2 ช่วงในภาค 1 และ 1 ช่วงในภาค 2
        sp_sem1_p1 = ScorePeriod.objects.create(academic_year=cur_yr, semester='1', order_no=1, name='ภาค1-ช่วง1', max_score=20)
        sp_sem1_p2 = ScorePeriod.objects.create(academic_year=cur_yr, semester='1', order_no=2, name='ภาค1-ช่วง2', max_score=30)
        sp_sem2_p1 = ScorePeriod.objects.create(academic_year=cur_yr, semester='2', order_no=1, name='ภาค2-ช่วง1', max_score=25)

        act_s1_p1 = LearningActivity.objects.create(
            title='ใบงานภาค1ช่วง1_เฉพาะภาค1', academic_year=cur_yr, semester='1', score_period=sp_sem1_p1, max_score=10
        )
        act_s1_p2 = LearningActivity.objects.create(
            title='ใบงานภาค1ช่วง2_เฉพาะภาค1', academic_year=cur_yr, semester='1', score_period=sp_sem1_p2, max_score=10
        )
        act_s2_p1 = LearningActivity.objects.create(
            title='ใบงานภาค2ช่วง1_ห้ามโผล่ภาค1', academic_year=cur_yr, semester='2', score_period=sp_sem2_p1, max_score=10
        )

        ActivitySubmission.objects.create(activity=act_s1_p1, student=self.student, work_text='ส่งภาค1ช่วง1')
        ActivitySubmission.objects.create(activity=act_s2_p1, student=self.student, work_text='ส่งภาค2ช่วง1')
        ActivityExtensionRequest.objects.create(activity=act_s1_p1, student=self.student, reason='คำร้องภาค1')
        ActivityExtensionRequest.objects.create(activity=act_s2_p1, student=self.student, reason='คำร้องภาค2_ห้ามโผล่')

        ct = Client()
        ct.force_login(self.teacher)
        ca = Client()
        ca.force_login(self.admin)

        # 1. หน้าตรวจสอบการส่งงาน (ภาคเรียนที่ 1): ต้องไม่เห็นช่วงคะแนน/ใบงาน/คำร้องของภาค 2
        r_sub_all = ct.get(reverse('core:teacher_submissions') + f'?room={self.room.code}')
        self.assertEqual(r_sub_all.status_code, 200)
        h_all = r_sub_all.content.decode('utf-8')
        self.assertIn('ภาค1-ช่วง1', h_all)
        self.assertIn('ภาค1-ช่วง2', h_all)
        self.assertNotIn('ภาค2-ช่วง1', h_all)
        self.assertIn('ใบงานภาค1ช่วง1_เฉพาะภาค1', h_all)
        self.assertIn('ใบงานภาค1ช่วง2_เฉพาะภาค1', h_all)
        self.assertNotIn('ใบงานภาค2ช่วง1_ห้ามโผล่ภาค1', h_all)
        self.assertIn('คำร้องภาค1', h_all)
        self.assertNotIn('คำร้องภาค2_ห้ามโผล่', h_all)

        # กรองช่วงคะแนนภาค1-ช่วง2 -> dropdown ใบงานและตารางส่งงานต้องมีเฉพาะใบงานในภาค1-ช่วง2
        r_sub_p2 = ct.get(reverse('core:teacher_submissions') + f'?room={self.room.code}&period_id={sp_sem1_p2.id}')
        h_p2 = r_sub_p2.content.decode('utf-8')
        act_sel_start = h_p2.index('name="activity_id"')
        act_sel_html = h_p2[act_sel_start:h_p2.index('</select>', act_sel_start)]
        self.assertIn('ใบงานภาค1ช่วง2_เฉพาะภาค1', act_sel_html)
        self.assertNotIn('ใบงานภาค1ช่วง1_เฉพาะภาค1', act_sel_html)
        self.assertNotIn('ใบงานภาค2ช่วง1_ห้ามโผล่ภาค1', act_sel_html)
        sub_tbl_start = h_p2.index('ตารางรายการส่งงานทั้งหมดตาม Filter')
        sub_tbl_html = h_p2[sub_tbl_start:h_p2.index('</table>', sub_tbl_start)]
        self.assertIn('ใบงานภาค1ช่วง2_เฉพาะภาค1', sub_tbl_html)
        self.assertNotIn('ใบงานภาค1ช่วง1_เฉพาะภาค1', sub_tbl_html)
        self.assertNotIn('ใบงานภาค2ช่วง1_ห้ามโผล่ภาค1', sub_tbl_html)

        # ยิง period_id / activity_id ข้ามภาคเรียน (ของภาค 2) เข้ามา -> ห้ามหลุดข้อมูลภาค 2 ออกมาและใน Export ด้วย
        r_cross = ct.get(
            reverse('core:teacher_submissions') + f'?room={self.room.code}&period_id={sp_sem2_p1.id}&activity_id={act_s2_p1.id}'
        )
        self.assertNotIn('ใบงานภาค2ช่วง1_ห้ามโผล่ภาค1', r_cross.content.decode('utf-8'))
        r_exp = ct.get(
            reverse('core:teacher_submissions_export') + f'?room={self.room.code}&fmt=csv&period_id={sp_sem2_p1.id}'
        )
        self.assertEqual(r_exp.status_code, 200)
        csv_txt = r_exp.content.decode('utf-8')
        self.assertIn('ใบงานภาค1ช่วง1_เฉพาะภาค1', csv_txt)
        self.assertNotIn('ใบงานภาค2ช่วง1_ห้ามโผล่ภาค1', csv_txt)

        # 2. หน้าจัดการคะแนน + หน้าตั้งค่าถ้วยรางวัล: ต้องแสดงเฉพาะภาคเรียนปัจจุบัน
        r_scores = ct.get(reverse('core:teacher_scores') + f'?room={self.room.code}')
        h_scores = r_scores.content.decode('utf-8')
        self.assertIn('ใบงานภาค1ช่วง1_เฉพาะภาค1', h_scores)
        self.assertNotIn('ใบงานภาค2ช่วง1_ห้ามโผล่ภาค1', h_scores)

        r_ranks = ca.get(reverse('core:admin_rank_settings'))
        h_ranks = r_ranks.content.decode('utf-8')
        self.assertIn('ภาค1-ช่วง1', h_ranks)
        self.assertNotIn('ภาค2-ช่วง1', h_ranks)

        # 3. api_lesson_autosave สร้างบทเรียนในภาค 1 (ไม่ปนภาค 2)
        r_auto = ct.post(reverse('core:api_lesson_autosave'), {
            'title': 'บทเรียนบันทึกอัตโนมัติ_ภาค1',
            'summary': 'สรุปบทเรียนภาค 1',
        })
        self.assertEqual(r_auto.status_code, 200)
        self.assertTrue(LessonContent.objects.filter(title='บทเรียนบันทึกอัตโนมัติ_ภาค1', semester='1').exists())

        # 4. เช็คชื่อเข้าเรียนแยกตามภาคเรียน
        att_s2 = AttendanceSession.objects.create(
            classroom=self.room, title='คาบภาค2_ห้ามโผล่', academic_year=cur_yr, semester='2', is_open=True
        )
        ct.post(reverse('core:teacher_attendance'), {
            'action': 'create_session',
            'classroom_id': self.room.id,
            'title': 'คาบภาค1_เปิดเช็คชื่อ',
            'use_ip_restriction': '0',
        })
        att_s1 = AttendanceSession.objects.get(title='คาบภาค1_เปิดเช็คชื่อ')
        self.assertEqual(att_s1.semester, '1')
        att_s2.refresh_from_db()
        self.assertTrue(att_s2.is_open)  # เปิดคาบภาค 1 ต้องไม่ไปปิดคาบภาค 2

        r_t_att = ct.get(reverse('core:teacher_attendance') + f'?classroom_id={self.room.id}')
        h_t_att = r_t_att.content.decode('utf-8')
        self.assertIn('คาบภาค1_เปิดเช็คชื่อ', h_t_att)
        self.assertNotIn('คาบภาค2_ห้ามโผล่', h_t_att)

        # 5. เกม (Sorting / Bingo / Lotto) ในภาคเรียนที่ 2 แยกตามภาคเรียน (ไม่แสดงข้อมูลภาค 1)
        s.current_semester = SystemSetting.SEMESTER_2
        s.semester2_rooms_json = json.dumps([self.room.code])
        s.save()
        SortingActivity.objects.create(title='เรียงลำดับ_ภาค1_ห้ามโผล่', academic_year=cur_yr, semester='1', is_active=True)
        BingoRoom.objects.create(title='บิงโก_ภาค1_ห้ามโผล่', academic_year=cur_yr, semester='1', status=BingoRoom.STATUS_OPEN)
        LottoSession.objects.create(title='ล็อตโต้_ภาค1_ห้ามโผล่', academic_year=cur_yr, semester='1', is_open=True)

        ct.post(reverse('core:teacher_sorting_manage'), {'action': 'create_activity', 'title': 'เรียงลำดับ_ภาค2'})
        self.assertTrue(SortingActivity.objects.filter(title='เรียงลำดับ_ภาค2', semester='2').exists())
        h_sort = ct.get(reverse('core:teacher_sorting_manage')).content.decode('utf-8')
        self.assertIn('เรียงลำดับ_ภาค2', h_sort)
        self.assertNotIn('เรียงลำดับ_ภาค1_ห้ามโผล่', h_sort)

        ct.post(reverse('core:teacher_bingo_manage'), {'action': 'create_room', 'title': 'บิงโก_ภาค2', 'is_grade_wide': '1'})
        self.assertTrue(BingoRoom.objects.filter(title='บิงโก_ภาค2', semester='2').exists())
        h_bingo = ct.get(reverse('core:teacher_bingo_manage')).content.decode('utf-8')
        self.assertIn('บิงโก_ภาค2', h_bingo)
        self.assertNotIn('บิงโก_ภาค1_ห้ามโผล่', h_bingo)

        ct.post(reverse('core:teacher_lotto_manage'), {'action': 'create_session', 'title': 'ล็อตโต้_ภาค2'})
        self.assertTrue(LottoSession.objects.filter(title='ล็อตโต้_ภาค2', semester='2').exists())
        h_lotto = ct.get(reverse('core:teacher_lotto_manage')).content.decode('utf-8')
        self.assertIn('ล็อตโต้_ภาค2', h_lotto)
        self.assertIn('ใบงานภาค2ช่วง1_ห้ามโผล่ภาค1', h_lotto)
        self.assertNotIn('ล็อตโต้_ภาค1_ห้ามโผล่', h_lotto)
        self.assertNotIn('ใบงานภาค1ช่วง1_เฉพาะภาค1', h_lotto)


class FlexibleTemplateImportTests(TestCase):
    """ทดสอบการดาวน์โหลด Template (.xlsx/.csv) และการนำเข้าข้อมูลแบบตรวจสอบตามชื่อหัวข้อคอลัมน์ (ไม่บังคับลำดับคอลัมน์) ทุกจุดในระบบ"""

    def setUp(self):
        self.cur_yr = '2569'
        s = SystemSetting.get()
        s.current_academic_year = self.cur_yr
        s.homeroom_class_code = '01'
        s.save()
        AcademicYear.objects.get_or_create(year=self.cur_yr, defaults={'is_current': True})

        self.room = Classroom.objects.create(code='01', name='ม.4/1', grade_level='4')
        self.teacher = User.objects.create_user(
            username='teacher_tpl',
            password='pw',
            role=User.ROLE_TEACHER,
            first_name='ครู',
            last_name='ทดสอบ',
        )
        self.st1 = User.objects.create_user(
            username='s51401',
            password='pw',
            role=User.ROLE_STUDENT,
            academic_year=self.cur_yr,
            student_id='51401',
            first_name='สมชาย',
            last_name='ใจดี',
            classroom=self.room,
            room_code='01',
            class_number=1,
            email='s51401@debsirin.ac.th',
        )
        self.st2 = User.objects.create_user(
            username='s51402',
            password='pw',
            role=User.ROLE_STUDENT,
            academic_year=self.cur_yr,
            student_id='51402',
            first_name='สมหมาย',
            last_name='รักเรียน',
            classroom=self.room,
            room_code='01',
            class_number=2,
            email='s51402@debsirin.ac.th',
        )

    @staticmethod
    def _make_xlsx_upload(headers, rows, filename='upload.xlsx'):
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.append(list(headers))
        for r in rows:
            ws.append(list(r))
        buf = io.BytesIO()
        wb.save(buf)
        return SimpleUploadedFile(
            filename,
            buf.getvalue(),
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        )

    def test_students_template_download_and_reordered_import(self):
        ct = Client()
        ct.force_login(self.teacher)

        # 1. ดาวน์โหลด Template (.xlsx & .csv) ทั้ง TH และ EN
        r_xlsx = ct.get(reverse('core:teacher_students_template'))
        self.assertEqual(r_xlsx.status_code, 200)
        wb_tpl = openpyxl.load_workbook(io.BytesIO(r_xlsx.content))
        self.assertIn('รายชื่อนักเรียน', wb_tpl.sheetnames)
        self.assertIn('คำอธิบายการกรอกข้อมูล', wb_tpl.sheetnames)
        self.assertEqual(
            [c.value for c in wb_tpl['รายชื่อนักเรียน'][1]],
            ['ชั้น', 'ห้อง', 'เลขที่', 'เลขประจำตัว', 'ชื่อ-นามสกุล'],
        )
        guide_txt = ' '.join(str(c) for row in wb_tpl['คำอธิบายการกรอกข้อมูล'].iter_rows(values_only=True) for c in row if c)
        self.assertIn('ไม่จำเป็นต้องเรียงลำดับคอลัมน์', guide_txt)

        r_csv = ct.get(reverse('core:teacher_students_template') + '?fmt=csv')
        self.assertEqual(r_csv.status_code, 200)
        self.assertTrue(r_csv.content.startswith(b'\xef\xbb\xbf'))
        csv_txt = r_csv.content.decode('utf-8-sig')
        self.assertIn('ชั้น,ห้อง,เลขที่,เลขประจำตัว,ชื่อ-นามสกุล', csv_txt)

        # 2. นำเข้าไฟล์ที่สลับคอลัมน์ + มีคอลัมน์ส่วนเกิน + zero-width char (.xlsx)
        up_xlsx = self._make_xlsx_upload(
            ['ชื่อ-นามสกุล\u200b', 'หมายเหตุพิเศษ', 'อีเมล', 'เลขประจำตัว', 'ห้อง', 'เลขที่', 'ชั้น'],
            [['นายทดสอบ เรียงสลับ', 'ข้ามคอลัมน์นี้', 'custom51501@debsirin.ac.th', '51501', '1', '3', '4']],
            filename='students_reordered.xlsx',
        )
        pdata = preview_students(up_xlsx, academic_year=self.cur_yr)
        self.assertEqual(pdata['valid_count'], 1)
        self.assertEqual(pdata['ignored_columns'], ['หมายเหตุพิเศษ'])
        res = import_students_from_preview(pdata, academic_year=self.cur_yr)
        self.assertEqual(res['created'], 1)
        st_new = User.objects.get(role=User.ROLE_STUDENT, academic_year=self.cur_yr, student_id='51501')
        self.assertEqual(st_new.first_name, 'ทดสอบ')
        self.assertEqual(st_new.last_name, 'เรียงสลับ')
        self.assertEqual(st_new.email, 'custom51501@debsirin.ac.th')
        self.assertEqual(st_new.class_number, 3)

        # 3. นำเข้า CSV ที่สลับคอลัมน์ด้วย cp874
        csv_lines = '\n'.join([
            'เลขประจำตัว,ชื่อ-นามสกุล,ห้อง,เลขที่',
            '51502,นายซีเอสวี ทดสอบ,1,4',
        ])
        up_csv = SimpleUploadedFile('students_reordered.csv', csv_lines.encode('cp874'), content_type='text/csv')
        resp_imp = ct.post(reverse('core:teacher_import_students'), {'action': 'import', 'file': up_csv}, follow=True)
        self.assertEqual(resp_imp.status_code, 200)
        self.assertTrue(User.objects.filter(role=User.ROLE_STUDENT, student_id='51502').exists())

        # 4. กรณีมีหัวตารางแต่ขาดคอลัมน์บังคับ ต้องแจ้งชื่อคอลัมน์ที่ขาดชัดเจน
        bad_xlsx = self._make_xlsx_upload(['ชั้น', 'ห้อง', 'ชื่อ-นามสกุล'], [['4', '1', 'นายขาดรหัส']], filename='bad.xlsx')
        with self.assertRaises(ValueError) as ctx:
            preview_students(bad_xlsx, academic_year=self.cur_yr)
        self.assertIn('เลขประจำตัว', str(ctx.exception))

    def test_homeroom_profile_template_and_header_based_import(self):
        from core.homeroom_views import import_homeroom_profile_csv_text
        from core.models import HomeroomProfileField, HomeroomStudentProfile

        ct = Client()
        ct.force_login(self.teacher)

        # 1. ดาวน์โหลด Template (.xlsx & .csv)
        r_xlsx = ct.get(reverse('core:homeroom_profile_template'))
        self.assertEqual(r_xlsx.status_code, 200)
        wb_tpl = openpyxl.load_workbook(io.BytesIO(r_xlsx.content))
        self.assertIn('รายละเอียดส่วนตัว', wb_tpl.sheetnames)
        self.assertIn('คำอธิบายหัวข้อคอลัมน์', wb_tpl.sheetnames)
        tpl_rows = list(wb_tpl['รายละเอียดส่วนตัว'].iter_rows(values_only=True))
        self.assertEqual(tpl_rows[0][0], 'เลขประจำตัว')
        self.assertIn('51401', [str(r[0]) for r in tpl_rows[1:]])

        r_csv = ct.get(reverse('core:homeroom_profile_template') + '?fmt=csv')
        self.assertEqual(r_csv.status_code, 200)
        self.assertTrue(r_csv.content.startswith(b'\xef\xbb\xbf'))

        # 2. เพิ่มฟิลด์ custom และเตรียมข้อมูลเดิมบางส่วนของ st1
        HomeroomProfileField.objects.create(
            order_no=99,
            section_name='หมวดเพิ่มเติม',
            field_key='custom_blood_type',
            label='กรุ๊ปเลือดนักเรียน',
            field_type=HomeroomProfileField.TYPE_TEXT,
            is_active=True,
        )
        HomeroomStudentProfile.objects.create(
            student=self.st1,
            nickname='เดิมอยู่แล้ว',
            answers_json=json.dumps({'nickname': 'เดิมอยู่แล้ว', 'chronic_disease': 'หอบหืด'}, ensure_ascii=False),
        )

        # 3. นำเข้า .xlsx แบบสลับคอลัมน์ + เลือกใส่เฉพาะบางคอลัมน์ + มีแถวว่างจาก Template ที่ไม่ควรลบข้อมูลเดิม
        up_xlsx = self._make_xlsx_upload(
            ['กรุ๊ปเลือดนักเรียน', 'เบอร์โทร บิดา\u200b', 'เลขประจำตัว', 'ชื่อเล่น', 'คอลัมน์อ้างอิงที่ข้าม'],
            [
                ['O', '081-222-3333', '51401', 'ต้นกล้า', 'ignore'],
                ['', '', '51402', '', 'แถวนี้ไม่ได้กรอก ต้องไม่สร้างหรือทับข้อมูล'],
            ],
            filename='profile_reordered.xlsx',
        )
        r_imp = ct.post(reverse('core:homeroom_settings'), {'action': 'import_profile_csv', 'csv_file': up_xlsx}, follow=True)
        self.assertEqual(r_imp.status_code, 200)
        p1 = HomeroomStudentProfile.objects.get(student=self.st1)
        ans1 = p1.get_answers_dict()
        self.assertEqual(p1.nickname, 'ต้นกล้า')
        self.assertEqual(ans1['custom_blood_type'], 'O')
        self.assertEqual(ans1['father_phone'], '081-222-3333')
        self.assertEqual(ans1['chronic_disease'], 'หอบหืด')  # คอลัมน์เดิมที่ไม่อยู่ในไฟล์ต้องไม่หาย
        self.assertFalse(HomeroomStudentProfile.objects.filter(student=self.st2).exists())

        # 4. นำเข้าแบบ TSV paste (สลับคอลัมน์)
        tsv_text = 'เบอร์โทร\tเลขประจำตัว\tชื่อเล่น\n089-777-8888\t51402\tใบเตย'
        r_tsv = ct.post(reverse('core:homeroom_settings'), {'action': 'import_profile_csv', 'csv_text': tsv_text}, follow=True)
        self.assertEqual(r_tsv.status_code, 200)
        p2 = HomeroomStudentProfile.objects.get(student=self.st2)
        self.assertEqual(p2.nickname, 'ใบเตย')
        self.assertEqual(p2.get_answers_dict()['phone'], '089-777-8888')

        # 5. กรณีขาดคอลัมน์เลขประจำตัว ต้องแจ้ง error ชัดเจน (ไม่เดาคอลัมน์ 1)
        bad_res = import_homeroom_profile_csv_text('ชื่อเล่น,เบอร์โทร\nทดสอบ,081-000-0000')
        self.assertEqual(bad_res['updated'], 0)
        self.assertIn('เลขประจำตัว', bad_res['error'])

    def test_homeroom_gpa_template_and_reordered_import(self):
        from core.homeroom import parse_gpa_import_data_with_meta
        from core.models import HomeroomStudentTermGPA

        ct = Client()
        ct.force_login(self.teacher)

        # 1. ดาวน์โหลด Template (.xlsx & .csv)
        r_xlsx = ct.get(reverse('core:homeroom_grades_template') + '?semester=1')
        self.assertEqual(r_xlsx.status_code, 200)
        wb_tpl = openpyxl.load_workbook(io.BytesIO(r_xlsx.content))
        self.assertIn('เกรดเฉลี่ย เทอม 1', wb_tpl.sheetnames)
        self.assertIn('คำอธิบายการกรอกข้อมูล', wb_tpl.sheetnames)
        hdrs = [c.value for c in wb_tpl['เกรดเฉลี่ย เทอม 1'][1]]
        self.assertEqual(hdrs, ['เลขประจำตัว', 'ชื่อ-นามสกุล (อ้างอิง)', 'เกรดเฉลี่ย', 'หมายเหตุ'])

        r_csv = ct.get(reverse('core:homeroom_grades_template') + '?semester=1&fmt=csv')
        self.assertEqual(r_csv.status_code, 200)
        self.assertTrue(r_csv.content.startswith(b'\xef\xbb\xbf'))

        # 2. นำเข้า .xlsx ที่สลับคอลัมน์ทั้งหมด + มีคอลัมน์ เลขที่ อยู่คั่นกลาง (ต้องไม่สับสนเลขที่กับ GPA) + แถวเว้นว่างเกรดถูกข้าม
        up_xlsx = self._make_xlsx_upload(
            ['หมายเหตุ', 'เกรดเฉลี่ย\u200b', 'เลขประจำตัว', 'เลขที่', 'ชื่อ-นามสกุล'],
            [
                ['เกรดดีมาก', 3.85, '51401', 1, 'สมชาย ใจดี'],
                ['', '', '51402', 2, 'สมหมาย รักเรียน'],  # เว้นว่าง GPA -> ข้าม
            ],
            filename='gpa_reordered.xlsx',
        )
        r_imp = ct.post(
            reverse('core:homeroom_grades'),
            {'action': 'import_gpa_batch', 'semester': '1', 'import_file': up_xlsx},
            follow=True,
        )
        self.assertEqual(r_imp.status_code, 200)
        g1 = HomeroomStudentTermGPA.objects.get(student=self.st1, semester='1')
        self.assertEqual(float(g1.gpa), 3.85)
        self.assertEqual(g1.note, 'เกรดดีมาก')
        self.assertFalse(HomeroomStudentTermGPA.objects.filter(student=self.st2, semester='1').exists())

        # 3. นำเข้า .csv ที่สลับคอลัมน์ (รหัสอยู่ท้าย เกรดอยู่แรก) และมีรหัสไม่พบ -> ทดสอบส่งต่อ draft เพื่อยืนยันนำเข้าเฉพาะที่พบ
        csv_body = 'gpa,note,student_id\n3.40,ดีขึ้น,51402\n2.50,ไม่อยู่ในห้อง,99999\n'
        up_csv = SimpleUploadedFile('gpa_reordered.csv', csv_body.encode('utf-8-sig'), content_type='text/csv')
        r_warn = ct.post(
            reverse('core:homeroom_grades'),
            {'action': 'import_gpa_batch', 'semester': '2', 'import_file': up_csv},
        )
        self.assertEqual(r_warn.status_code, 200)
        self.assertContains(r_warn, '99999')
        self.assertContains(r_warn, '51402')

        # 4. กรณีมีหัวตารางแต่ขาดคอลัมน์บังคับ (เกรดเฉลี่ย) ต้องคืน header_error
        bad_xlsx = self._make_xlsx_upload(['เลขประจำตัว', 'หมายเหตุ'], [['51401', 'ทดสอบ']], filename='bad_gpa.xlsx')
        _, _, _, meta = parse_gpa_import_data_with_meta([self.st1, self.st2], uploaded_file=bad_xlsx)
        self.assertIn('เกรดเฉลี่ย', meta['header_error'])

    def test_vote_summary_template_and_reordered_import(self):
        from core.models import VoteSummaryQuestion, VoteSummaryReport
        from core.vote_summary_service import analyze_vote_summary_report

        ct = Client()
        ct.force_login(self.teacher)

        # 1. ดาวน์โหลด Template มาตรฐาน (.xlsx & .csv)
        r_tpl = ct.get(reverse('core:teacher_vote_summary_template'))
        self.assertEqual(r_tpl.status_code, 200)
        wb_tpl = openpyxl.load_workbook(io.BytesIO(r_tpl.content))
        self.assertIn('ข้อมูลตอบแบบสอบถาม', wb_tpl.sheetnames)
        self.assertIn('คำอธิบายการกรอกข้อมูล', wb_tpl.sheetnames)

        r_tpl_csv = ct.get(reverse('core:teacher_vote_summary_template') + '?fmt=csv')
        self.assertEqual(r_tpl_csv.status_code, 200)
        self.assertTrue(r_tpl_csv.content.startswith(b'\xef\xbb\xbf'))

        # 2. อัปโหลดไฟล์ CSV (encoding cp874) ที่สลับลำดับคอลัมน์ทั้งหมดตอนสร้างรายงาน
        csv_text = '\n'.join([
            'ความพึงพอใจ (1-5),ข้อเสนอแนะ,เลขที่,ห้อง,เลขประจำตัว,ประทับเวลา',
            '5,ดีมาก,1,1,51401,2026-08-01 09:00',
            '4,ควรเพิ่มเวลา,2,1,51402,2026-08-01 09:05',
        ])
        up_csv = SimpleUploadedFile('vote_cp874.csv', csv_text.encode('cp874'), content_type='text/csv')
        r_create = ct.post(reverse('core:teacher_vote_summary_list'), {
            'action': 'create_report',
            'title': 'ประเมินกิจกรรมสลับคอลัมน์',
            'academic_year': self.cur_yr,
            'uploaded_data_file': up_csv,
        }, follow=True)
        self.assertEqual(r_create.status_code, 200)
        rep = VoteSummaryReport.objects.get(title='ประเมินกิจกรรมสลับคอลัมน์')
        self.assertEqual(rep.id_column_name, 'เลขประจำตัว')
        self.assertEqual(rep.room_column_name, 'ห้อง')
        self.assertEqual(rep.number_column_name, 'เลขที่')

        analysis = analyze_vote_summary_report(rep, scope='all')
        self.assertEqual(analysis['voted_count'], 2)
        self.assertEqual(analysis['not_voted_count'], 0)
        rating_qs = [q for q in analysis['questions'] if q['type'] == 'rating']
        self.assertEqual(rating_qs[0]['mean'], 4.5)

        # 3. ดาวน์โหลด Template เฉพาะรายงาน และอัปโหลดซ้ำแบบ .xlsx ที่สลับคอลัมน์และมีช่องว่างเพิ่ม
        r_rep_tpl = ct.get(reverse('core:teacher_vote_summary_report_template', args=[rep.id]))
        self.assertEqual(r_rep_tpl.status_code, 200)
        wb_rep = openpyxl.load_workbook(io.BytesIO(r_rep_tpl.content))
        rep_headers = [c.value for c in wb_rep['ข้อมูลตอบแบบสอบถาม'][1]]
        self.assertIn('ความพึงพอใจ (1-5)', rep_headers)

        up_xlsx = self._make_xlsx_upload(
            ['เลขประจำตัว\u200b', 'ความพึงพอใจ  (1-5)', 'ข้อเสนอแนะ'],
            [['51401', 5, 'สุดยอด']],
            filename='vote_sync.xlsx',
        )
        r_sync = ct.post(reverse('core:teacher_vote_summary_detail', args=[rep.id]), {
            'action': 'sync_sheet',
            'uploaded_data_file': up_xlsx,
        }, follow=True)
        self.assertEqual(r_sync.status_code, 200)
        rep.refresh_from_db()
        analysis2 = analyze_vote_summary_report(rep, scope='all')
        self.assertEqual(analysis2['voted_count'], 1)
        rating_qs2 = [q for q in analysis2['questions'] if q['type'] == 'rating']
        self.assertEqual(rating_qs2[0]['mean'], 5.0)

    def test_homeroom_waitlist_template_and_reordered_file_import(self):
        from core.models import HomeroomWaitlistEntry

        ct = Client()
        ct.force_login(self.teacher)

        # 1. ดาวน์โหลด Template (.xlsx & .csv)
        r_xlsx = ct.get(reverse('core:homeroom_waitlist_template'))
        self.assertEqual(r_xlsx.status_code, 200)
        wb_tpl = openpyxl.load_workbook(io.BytesIO(r_xlsx.content))
        self.assertIn('รายชื่อเข้าว่าที่', wb_tpl.sheetnames)
        self.assertIn('คำอธิบายการกรอกข้อมูล', wb_tpl.sheetnames)
        self.assertEqual([c.value for c in wb_tpl['รายชื่อเข้าว่าที่'][1]], ['เลขประจำตัว', 'ชื่อ-นามสกุล (อ้างอิง)', 'เหตุผล'])

        r_csv = ct.get(reverse('core:homeroom_waitlist_template') + '?fmt=csv')
        self.assertEqual(r_csv.status_code, 200)
        self.assertTrue(r_csv.content.startswith(b'\xef\xbb\xbf'))

        # 2. นำเข้า .xlsx ที่สลับคอลัมน์ + ข้ามแถวที่เว้นว่างเหตุผล
        up_xlsx = self._make_xlsx_upload(
            ['เหตุผล\u200b', 'ชื่อ-นามสกุล (อ้างอิง)', 'เลขประจำตัว'],
            [
                ['ไม่ส่งงานค้าง 2 ชิ้น', 'สมชาย ใจดี', '51401'],
                ['', 'สมหมาย รักเรียน', '51402'],  # เว้นว่างเหตุผล -> ข้าม
                ['มาสาย', 'ไม่มีในห้อง', '99999'],
            ],
            filename='waitlist_reordered.xlsx',
        )
        r_imp = ct.post(reverse('core:homeroom_waitlist'), {
            'action': 'import_waitlist_file',
            'waitlist_file': up_xlsx,
        }, follow=True)
        self.assertEqual(r_imp.status_code, 200)
        self.assertEqual(HomeroomWaitlistEntry.objects.filter(student=self.st1, reason='ไม่ส่งงานค้าง 2 ชิ้น').count(), 1)
        self.assertFalse(HomeroomWaitlistEntry.objects.filter(student=self.st2).exists())
        self.assertContains(r_imp, '99999')

        # 3. นำเข้า .csv โดยใช้คอลัมน์ เลขที่ และ default_reason (ไม่มีคอลัมน์เหตุผลในไฟล์)
        csv_body = 'ชื่อ,เลขที่\nสมหมาย รักเรียน,2\n'
        up_csv = SimpleUploadedFile('waitlist_by_no.csv', csv_body.encode('utf-8-sig'), content_type='text/csv')
        r_imp2 = ct.post(reverse('core:homeroom_waitlist'), {
            'action': 'import_waitlist_file',
            'waitlist_file': up_csv,
            'default_reason': 'ไม่เข้าแถวตอนเช้า',
        }, follow=True)
        self.assertEqual(r_imp2.status_code, 200)
        self.assertTrue(HomeroomWaitlistEntry.objects.filter(student=self.st2, reason='ไม่เข้าแถวตอนเช้า').exists())


class Phase1ClangFoundationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        setting = SystemSetting.get()
        setting.current_semester = '1'
        setting.current_academic_year = '2569'
        setting.save()
        cls.yr = '2569'
        cls.teacher = User.objects.create_user(
            't_phase1', 'pass1234', first_name='ครูทดสอบ', last_name='เฟส1',
            role=User.ROLE_TEACHER, email='t_phase1@debsirin.ac.th',
        )
        cls.classroom = Classroom.objects.create(code='01', name='ม.4/1', grade_level='4')
        cls.students = [
            User.objects.create_user(
                f's_phase1_{i}', None,
                student_id=f'9000{i}',
                first_name=f'นักเรียน{i}',
                last_name='ทดสอบ',
                role=User.ROLE_STUDENT,
                classroom=cls.classroom,
                room_code='01',
                class_number=i,
                academic_year=cls.yr,
            )
            for i in (1, 2, 3)
        ]
        cls.period = ScorePeriod.objects.create(
            name='ช่วงคะแนนที่ 1',
            academic_year=cls.yr,
            semester='1',
            order_no=1,
            max_score=45.0,
        )
        cls.lesson1 = LessonContent.objects.create(
            title='บทที่ 1 ทดสอบ CLANG',
            academic_year=cls.yr,
            semester='1',
            unit_number=1,
            is_published=True,
        )
        cls.lesson2 = LessonContent.objects.create(
            title='บทที่ 2 ทดสอบ CLANG',
            academic_year=cls.yr,
            semester='1',
            unit_number=2,
            is_published=True,
        )
        cls.act1 = LearningActivity.objects.create(
            title='ใบงานที่ 1 ทดสอบ',
            order_no=1,
            lesson=cls.lesson1,
            require_prev_activity=True,
            academic_year=cls.yr,
            semester='1',
            score_period=cls.period,
            max_score=5.0,
            is_active=True,
        )
        cls.act2 = LearningActivity.objects.create(
            title='ใบงานที่ 2 ทดสอบ',
            order_no=2,
            lesson=cls.lesson2,
            require_prev_activity=True,
            interactive_worksheet=LearningActivity.WS_CLANG_02,
            academic_year=cls.yr,
            semester='1',
            score_period=cls.period,
            max_score=5.0,
            is_active=True,
        )

    def setUp(self):
        from django.core.cache import cache
        cache.clear()
        setting = SystemSetting.get()
        setting.current_semester = '1'
        setting.save()

    def test_teacher_sidebar_menu_order(self):
        ct = Client()
        ct.force_login(self.teacher)
        resp = ct.get(reverse('core:teacher_dashboard'))
        self.assertEqual(resp.status_code, 200)
        html = resp.content.decode('utf-8')
        idx_students = html.find('จัดการนักเรียน')
        idx_attendance = html.find('เช็คชื่อ &amp; แผนผังห้องเรียน')
        idx_access = html.find('การเข้าใช้บทเรียน')
        idx_lessons = html.find('<i class="bi bi-book-half"></i>บทเรียน')
        self.assertTrue(0 < idx_students < idx_attendance, 'จัดการนักเรียน ต้องอยู่เหนือ เช็คชื่อ')
        self.assertTrue(0 < idx_access < idx_lessons, 'การเข้าใช้บทเรียน ต้องอยู่เหนือ บทเรียน')

    def test_lessons_open_freely_and_show_linked_activity_buttons(self):
        st = self.students[0]
        cs = Client()
        cs.force_login(st)

        # นักเรียนเข้าเรียนบทที่ 1 ได้และเห็นปุ่มไปทำใบงานที่ 1
        r1 = cs.get(reverse('core:student_lessons') + f'?lesson_id={self.lesson1.id}')
        self.assertEqual(r1.status_code, 200)
        self.assertContains(r1, f'activity_id={self.act1.id}')
        self.assertContains(r1, 'ไปทำใบงาน / กิจกรรม')

        # นักเรียนเข้าเรียนบทที่ 2 ได้อิสระ (ไม่ล็อกบทเรียน) แต่ปุ่มใบงานจะแจ้งให้ทำกิจกรรมก่อนหน้าก่อน
        r2 = cs.get(reverse('core:student_lessons') + f'?lesson_id={self.lesson2.id}')
        self.assertEqual(r2.status_code, 200)
        self.assertContains(r2, self.lesson2.title)
        self.assertContains(r2, 'ต้องส่งกิจกรรมก่อนหน้าก่อน')
        self.assertContains(r2, f'activity_id={self.act1.id}')

    def test_sequential_activity_lock_enforced_and_unlocks_after_submit(self):
        st = self.students[0]
        cs = Client()
        cs.force_login(st)

        # ก่อนส่งใบงาน 1: กดส่งใบงาน 2 ผ่าน POST ปกติต้องถูกบล็อก
        r_block_post = cs.post(reverse('core:student_activities'), {
            'action': 'submit_work',
            'activity_id': self.act2.id,
            'work_title': 'พยายามข้าม',
            'work_text': 'ทดสอบ',
        })
        self.assertEqual(r_block_post.status_code, 302)
        self.assertFalse(ActivitySubmission.objects.filter(activity=self.act2, student=st).exists())

        # ก่อนส่งใบงาน 1: api_activity_ws_submit ของใบงาน 2 ต้องคืน 403
        r_block_ws = cs.post(
            reverse('core:api_activity_ws_submit', args=[self.act2.id]),
            data=json.dumps({'answers': {}}),
            content_type='application/json',
        )
        self.assertEqual(r_block_ws.status_code, 403)

        # เมื่อดูหน้าใบงาน 2 ต้องเห็นข้อความล็อกและปุ่มกลับไปทำใบงาน 1
        r_view2 = cs.get(reverse('core:student_activities') + f'?activity_id={self.act2.id}')
        self.assertEqual(r_view2.status_code, 200)
        self.assertContains(r_view2, 'ยังทำกิจกรรมนี้ไม่ได้')

        # ส่งใบงานที่ 1
        ActivitySubmission.objects.create(
            activity=self.act1, student=st, academic_year=self.yr, work_title='ส่งใบงาน 1 แล้ว'
        )

        # ตอนนี้ใบงานที่ 2 ต้องปลดล็อกแล้ว
        access2 = get_student_activity_access(self.act2, st)
        self.assertFalse(access2['is_locked'])
        self.assertFalse(access2['is_prereq_locked'])

        r_state2 = cs.get(reverse('core:api_activity_ws_state', args=[self.act2.id]))
        self.assertEqual(r_state2.status_code, 200)
        data2 = r_state2.json()
        self.assertTrue(data2['ok'])
        self.assertFalse(data2['is_prereq_locked'])

    def test_variant_rotation_for_consecutive_students(self):
        from .clang_worksheets import get_student_variant_index
        variants = [get_student_variant_index(st, self.act1) for st in self.students]
        self.assertEqual(set(variants), {0, 1, 2})

        variants_act2 = [get_student_variant_index(st, self.act2) for st in self.students]
        self.assertEqual(set(variants_act2), {0, 1, 2})
        self.assertNotEqual(variants[0], variants_act2[0])

    def test_sanitize_challenge_strips_underscore_keys(self):
        from .clang_worksheets import sanitize_challenge_for_client
        raw = {
            'type': 'clang_multi',
            'title': 'test',
            'parts': [{
                'id': 'p1',
                'type': 'fill_blank',
                'blanks': [{'id': 'b1', '_answer': 'printf', '_accept': ['printf']}],
                '_solution': 'secret',
            }],
            '_internal': 123,
        }
        cleaned = sanitize_challenge_for_client(raw)
        serialized = json.dumps(cleaned)
        self.assertNotIn('_answer', serialized)
        self.assertNotIn('_accept', serialized)
        self.assertNotIn('_solution', serialized)
        self.assertNotIn('_internal', serialized)
        # Ensure original dict was not mutated
        self.assertIn('_internal', raw)

    def test_validate_clang_challenge_all_9_part_types(self):
        from .clang_worksheets import validate_clang_challenge
        challenge = {
            'type': 'clang_multi',
            'ws_code': 'clang_test',
            'variant_index': 0,
            'variant_label': 'ชุด A',
            'parts': [
                {
                    'id': 'p1', 'type': 'video_quiz', 'title': 'Video Quiz',
                    'questions': [{'id': 'q1', 'question': 'Q?', 'choices': [{'id': 'a', 'text': 'A'}, {'id': 'b', 'text': 'B'}], '_answer': 'b'}],
                },
                {
                    'id': 'p2', 'type': 'typing_drill', 'title': 'Typing Drill',
                    'target_lines': ['#include <stdio.h>'], 'repeat_count': 2,
                },
                {
                    'id': 'p3', 'type': 'classify', 'title': 'Classify',
                    'categories': [{'id': 'ok', 'label': 'OK'}, {'id': 'no', 'label': 'NO'}],
                    'items': [{'id': 'i1', 'text': 'age', '_cat': 'ok'}, {'id': 'i2', 'text': '1age', '_cat': 'no'}],
                },
                {
                    'id': 'p4', 'type': 'order_steps', 'title': 'Order Steps',
                    'items': [{'id': 's2', 'text': 'B'}, {'id': 's1', 'text': 'A'}],
                    '_correct_order': ['s1', 's2'],
                },
                {
                    'id': 'p5', 'type': 'fill_blank', 'title': 'Fill Blank',
                    'code_lines': ['{{b1}}("%d", &n);'],
                    'blanks': [{'id': 'b1', '_answer': 'scanf'}],
                    'normalize': 'code',
                },
                {
                    'id': 'p6', 'type': 'fix_bug', 'title': 'Fix Bug',
                    'lines': [{'no': 1, 'code': 'int x = 5', 'editable': True, '_answer': 'int x = 5;'}],
                },
                {
                    'id': 'p7', 'type': 'var_trace', 'title': 'Var Trace',
                    'variables': ['x', 'y'],
                    'steps': [{'id': 'st1', 'line_label': 'Line 1', '_values': {'x': 10, 'y': 3.5}}],
                },
                {
                    'id': 'p8', 'type': 'trace_output', 'title': 'Trace Output',
                    'questions': [
                        {'id': 't1', 'label': 'out', 'input_type': 'number', '_answer': 42},
                        {'id': 't2', 'label': 'branch', 'input_type': 'select', '_answer': 'if'},
                    ],
                },
                {
                    'id': 'p9', 'type': 'grid_output', 'title': 'Grid Output',
                    'rows': 2, 'cols': 2, 'symbol': '*',
                    '_expected_grid': [[1, 0], [1, 1]],
                },
            ],
        }

        good_answers = {
            'p1': {'q1': 'b'},
            'p2': {'lines': ['#include <stdio.h>', '#include <stdio.h>']},
            'p3': {'i1': 'ok', 'i2': 'no'},
            'p4': ['s1', 's2'],
            'p5': {'b1': 'scanf'},
            'p6': {'1': 'int x=5;'},
            'p7': {'st1': {'x': '10', 'y': '3.50'}},
            'p8': {'t1': '42', 't2': 'if'},
            'p9': [[1, 0], [1, 1]],
        }
        res_ok = validate_clang_challenge(challenge, {'answers': good_answers})
        self.assertTrue(res_ok['complete'])
        self.assertTrue(res_ok['passed'])

        # Missing one part -> incomplete
        inc_answers = dict(good_answers)
        del inc_answers['p9']
        res_inc = validate_clang_challenge(challenge, {'answers': inc_answers})
        self.assertFalse(res_inc['complete'])
        self.assertFalse(res_inc['passed'])

        # One wrong value -> complete but failed
        bad_answers = json.loads(json.dumps(good_answers))
        bad_answers['p9'] = [[1, 1], [1, 1]]
        res_bad = validate_clang_challenge(challenge, {'answers': bad_answers})
        self.assertTrue(res_bad['complete'])
        self.assertFalse(res_bad['passed'])
        self.assertIn('Grid Output', res_bad['error_message'])


def _build_correct_answers_from_challenge(challenge):
    answers = {}
    for part in challenge.get('parts') or []:
        pid = part['id']
        ptype = part['type']
        if ptype == 'video_quiz':
            answers[pid] = {q['id']: q['_answer'] for q in part['questions']}
        elif ptype == 'typing_drill':
            tlines = part['target_lines']
            answers[pid] = {'lines': [tlines[i % len(tlines)] for i in range(part['repeat_count'])]}
        elif ptype == 'classify':
            answers[pid] = {it['id']: it['_cat'] for it in part['items']}
        elif ptype == 'order_steps':
            answers[pid] = list(part['_correct_order'])
        elif ptype == 'fill_blank':
            answers[pid] = {b['id']: b['_answer'] for b in part['blanks']}
        elif ptype == 'fix_bug':
            answers[pid] = {str(ln['no']): ln['_answer'] for ln in part['lines'] if ln.get('editable')}
        elif ptype == 'var_trace':
            answers[pid] = {st['id']: {v: str(st['_values'][v]) for v in part['variables']} for st in part['steps']}
        elif ptype == 'trace_output':
            answers[pid] = {q['id']: str(q['_answer']) for q in part['questions']}
        elif ptype == 'grid_output':
            answers[pid] = [list(r) for r in part['_expected_grid']]
    return answers


class Phase2ClangLessons1To9Tests(TestCase):
    @classmethod
    def setUpTestData(cls):
        setting = SystemSetting.get()
        setting.current_semester = '1'
        setting.current_academic_year = '2569'
        setting.save()
        cls.yr = '2569'
        cls.classroom = Classroom.objects.create(code='01', name='ม.4/1', grade_level='4')
        cls.student = User.objects.create_user(
            's_phase2_1', None,
            student_id='91001',
            first_name='นักเรียน',
            last_name='เฟส2',
            role=User.ROLE_STUDENT,
            classroom=cls.classroom,
            room_code='01',
            class_number=1,
            academic_year=cls.yr,
        )
        cls.period = ScorePeriod.objects.create(
            name='ช่วงคะแนนที่ 1', academic_year=cls.yr, semester='1', order_no=1, max_score=45.0
        )
        cls.lesson1 = LessonContent.objects.create(
            title='100 ภาษาคอมพิวเตอร์', academic_year=cls.yr, semester='1', unit_number=1, is_published=True
        )
        cls.lesson6 = LessonContent.objects.create(
            title='210 ตัวแปร', academic_year=cls.yr, semester='1', unit_number=6,
            interactive_module=LessonContent.INTERACTIVE_CLANG_VAR_CALC, is_published=True,
        )
        cls.lesson7 = LessonContent.objects.create(
            title='300 ตัวแปรกับการคำนวณ', academic_year=cls.yr, semester='1', unit_number=7,
            interactive_module=LessonContent.INTERACTIVE_CLANG_VAR_CALC, is_published=True,
        )
        cls.lesson8 = LessonContent.objects.create(
            title='301 ตัวแปรกับรูปแบบย่อ', academic_year=cls.yr, semester='1', unit_number=8,
            interactive_module=LessonContent.INTERACTIVE_CLANG_VAR_SHORTHAND, is_published=True,
        )
        cls.act1 = LearningActivity.objects.create(
            title='ใบงานที่ 1: 100 ภาษาคอมพิวเตอร์', order_no=1, lesson=cls.lesson1,
            require_prev_activity=True, interactive_worksheet=LearningActivity.WS_CLANG_01,
            academic_year=cls.yr, semester='1', score_period=cls.period, max_score=5.0, is_active=True,
        )
        cls.act2 = LearningActivity.objects.create(
            title='ใบงานที่ 2: 101 ขั้นตอนการพัฒนาโปรแกรม', order_no=2,
            require_prev_activity=True, interactive_worksheet=LearningActivity.WS_CLANG_02,
            academic_year=cls.yr, semester='1', score_period=cls.period, max_score=5.0, is_active=True,
        )

    def setUp(self):
        from django.core.cache import cache
        cache.clear()
        setting = SystemSetting.get()
        setting.current_semester = '1'
        setting.save()

    def test_all_9_lessons_3_variants_generate_sanitize_validate(self):
        from .clang_worksheets import (
            CLANG_WORKSHEET_BUILDERS,
            sanitize_challenge_for_client,
            validate_clang_challenge,
        )
        for lesson_no in range(1, 10):
            ws_code = f'clang_{lesson_no:02d}'
            self.assertIn(ws_code, CLANG_WORKSHEET_BUILDERS, f'{ws_code} ต้องลงทะเบียนไว้')
            builder = CLANG_WORKSHEET_BUILDERS[ws_code]
            for v_idx in (0, 1, 2):
                built = builder(v_idx)
                challenge = {
                    'type': 'clang_multi',
                    'ws_code': ws_code,
                    'variant_index': v_idx,
                    'variant_label': ('ชุด A', 'ชุด B', 'ชุด C')[v_idx],
                    'title': built['title'],
                    'parts': built['parts'],
                }
                self.assertTrue(len(challenge['parts']) >= 2, f'{ws_code} v{v_idx} ควรมีอย่างน้อย 2 ส่วน')
                self.assertTrue(
                    any(p['type'] == 'video_quiz' for p in challenge['parts']),
                    f'{ws_code} v{v_idx} ต้องมีคำถามจากวิดีโอ',
                )
                if lesson_no in (4, 5, 9) and v_idx == 0:
                    td = next(p for p in challenge['parts'] if p['type'] == 'typing_drill')
                    self.assertEqual(td['repeat_count'], 20)

                # Check sanitization leaves zero underscore keys
                cleaned_json = json.dumps(sanitize_challenge_for_client(challenge), ensure_ascii=False)
                for secret_key in ('"_answer"', '"_accept"', '"_cat"', '"_correct_order"', '"_values"', '"_expected_grid"'):
                    self.assertNotIn(secret_key, cleaned_json, f'{ws_code} v{v_idx} หลุด {secret_key}')

                # Round-trip correct answer must pass 100%
                good = _build_correct_answers_from_challenge(challenge)
                res_ok = validate_clang_challenge(challenge, {'answers': good})
                self.assertTrue(res_ok['complete'], f'{ws_code} v{v_idx} complete failed: {res_ok}')
                self.assertTrue(res_ok['passed'], f'{ws_code} v{v_idx} passed failed: {res_ok}')

                # Corrupt first video_quiz answer -> complete=True, passed=False
                bad = json.loads(json.dumps(good))
                vq = next(p for p in challenge['parts'] if p['type'] == 'video_quiz')
                q0 = vq['questions'][0]
                wrong_choice = next(c['id'] for c in q0['choices'] if c['id'] != q0['_answer'])
                bad[vq['id']][q0['id']] = wrong_choice
                res_bad = validate_clang_challenge(challenge, {'answers': bad})
                self.assertTrue(res_bad['complete'], f'{ws_code} v{v_idx} bad complete')
                self.assertFalse(res_bad['passed'], f'{ws_code} v{v_idx} bad should fail')

    def test_api_clang_worksheet_wrong_resets_and_right_unlocks_next(self):
        from .models import ActivityInteractiveState
        cs = Client()
        cs.force_login(self.student)

        # Fetch state for act1
        r_state = cs.get(reverse('core:api_activity_ws_state', args=[self.act1.id]))
        self.assertEqual(r_state.status_code, 200)
        st_data = r_state.json()
        self.assertTrue(st_data['ok'])
        self.assertNotIn('"_answer"', json.dumps(st_data['challenge']))
        orig_variant = st_data['challenge']['variant_index']

        # Read server challenge to craft 1 wrong answer
        state_obj = ActivityInteractiveState.objects.get(activity=self.act1, student=self.student)
        server_ch = json.loads(state_obj.challenge_json)
        bad_ans = _build_correct_answers_from_challenge(server_ch)
        vq = next(p for p in server_ch['parts'] if p['type'] == 'video_quiz')
        q0 = vq['questions'][0]
        bad_ans[vq['id']][q0['id']] = next(c['id'] for c in q0['choices'] if c['id'] != q0['_answer'])

        r_wrong = cs.post(
            reverse('core:api_activity_ws_submit', args=[self.act1.id]),
            data=json.dumps({'answers': bad_ans}),
            content_type='application/json',
        )
        self.assertEqual(r_wrong.status_code, 200)
        w_data = r_wrong.json()
        self.assertFalse(w_data['passed'])
        self.assertTrue(w_data['reset'])
        self.assertEqual(w_data['wrong_count'], 1)
        self.assertEqual(w_data['challenge']['variant_index'], orig_variant)
        self.assertNotIn('"_answer"', json.dumps(w_data['challenge']))

        # Now submit 100% correct answers for the freshly re-randomized challenge
        state_obj.refresh_from_db()
        new_server_ch = json.loads(state_obj.challenge_json)
        good_ans = _build_correct_answers_from_challenge(new_server_ch)
        r_ok = cs.post(
            reverse('core:api_activity_ws_submit', args=[self.act1.id]),
            data=json.dumps({'answers': good_ans}),
            content_type='application/json',
        )
        self.assertEqual(r_ok.status_code, 200)
        ok_data = r_ok.json()
        self.assertTrue(ok_data['passed'])
        self.assertTrue(ActivitySubmission.objects.filter(activity=self.act1, student=self.student).exists())

        # Activity 2 should now be unlocked!
        access2 = get_student_activity_access(self.act2, self.student)
        self.assertFalse(access2['is_locked'])
        self.assertFalse(access2['is_prereq_locked'])

    def test_lessons_6_7_8_render_clang_variable_animation_lab(self):
        cs = Client()
        cs.force_login(self.student)
        for lesson, expected_mod in [
            (self.lesson6, 'clang_var_calc'),
            (self.lesson7, 'clang_var_calc'),
            (self.lesson8, 'clang_var_shorthand'),
        ]:
            resp = cs.get(reverse('core:student_lessons') + f'?lesson_id={lesson.id}')
            self.assertEqual(resp.status_code, 200)
            self.assertContains(resp, f'data-algo-type="{expected_mod}"')
            self.assertContains(resp, 'clang_interactive_lab.js')


class Phase3And4ClangLessons10To18Tests(TestCase):
    @classmethod
    def setUpTestData(cls):
        setting = SystemSetting.get()
        setting.current_semester = '1'
        setting.current_academic_year = '2569'
        setting.save()
        cls.yr = '2569'
        cls.classroom = Classroom.objects.create(code='01', name='ม.4/1', grade_level='4')
        cls.student = User.objects.create_user(
            's_phase34_1', None,
            student_id='92001',
            first_name='นักเรียน',
            last_name='เฟส34',
            role=User.ROLE_STUDENT,
            classroom=cls.classroom,
            room_code='01',
            class_number=1,
            academic_year=cls.yr,
        )
        cls.mod_map = {
            10: LessonContent.INTERACTIVE_CLANG_IF,
            11: LessonContent.INTERACTIVE_CLANG_IF_ELSE,
            12: LessonContent.INTERACTIVE_CLANG_IF_ELSEIF,
            13: LessonContent.INTERACTIVE_CLANG_LOGIC,
            14: LessonContent.INTERACTIVE_CLANG_WHILE,
            15: LessonContent.INTERACTIVE_CLANG_DO_WHILE,
            16: LessonContent.INTERACTIVE_CLANG_BREAK_CONTINUE,
            17: LessonContent.INTERACTIVE_CLANG_FOR,
            18: LessonContent.INTERACTIVE_CLANG_NESTED,
        }
        cls.lessons = [
            LessonContent.objects.create(
                title=f'บทเรียน CLANG {u}',
                academic_year=cls.yr,
                semester='1',
                unit_number=u,
                interactive_module=mod,
                is_published=True,
            )
            for u, mod in cls.mod_map.items()
        ]

    def setUp(self):
        from django.core.cache import cache
        cache.clear()
        setting = SystemSetting.get()
        setting.current_semester = '1'
        setting.save()

    def test_all_18_lessons_54_variants_generate_sanitize_validate(self):
        from .clang_worksheets import (
            CLANG_WORKSHEET_BUILDERS,
            sanitize_challenge_for_client,
            validate_clang_challenge,
        )
        for lesson_no in range(1, 19):
            ws_code = f'clang_{lesson_no:02d}'
            self.assertIn(ws_code, CLANG_WORKSHEET_BUILDERS, f'{ws_code} ต้องลงทะเบียนไว้')
            builder = CLANG_WORKSHEET_BUILDERS[ws_code]
            for v_idx in (0, 1, 2):
                built = builder(v_idx)
                challenge = {
                    'type': 'clang_multi',
                    'ws_code': ws_code,
                    'variant_index': v_idx,
                    'variant_label': ('ชุด A', 'ชุด B', 'ชุด C')[v_idx],
                    'title': built['title'],
                    'parts': built['parts'],
                }
                self.assertTrue(len(challenge['parts']) >= 2, f'{ws_code} v{v_idx} ควรมีอย่างน้อย 2 ส่วน')
                self.assertTrue(
                    any(p['type'] == 'video_quiz' for p in challenge['parts']),
                    f'{ws_code} v{v_idx} ต้องมี video_quiz',
                )
                cleaned_json = json.dumps(sanitize_challenge_for_client(challenge), ensure_ascii=False)
                for secret_key in ('"_answer"', '"_accept"', '"_cat"', '"_correct_order"', '"_values"', '"_expected_grid"'):
                    self.assertNotIn(secret_key, cleaned_json, f'{ws_code} v{v_idx} หลุด {secret_key}')

                good = _build_correct_answers_from_challenge(challenge)
                res_ok = validate_clang_challenge(challenge, {'answers': good})
                self.assertTrue(res_ok['complete'], f'{ws_code} v{v_idx} complete failed: {res_ok}')
                self.assertTrue(res_ok['passed'], f'{ws_code} v{v_idx} passed failed: {res_ok}')

                bad = json.loads(json.dumps(good))
                vq = next(p for p in challenge['parts'] if p['type'] == 'video_quiz')
                q0 = vq['questions'][0]
                bad[vq['id']][q0['id']] = next(c['id'] for c in q0['choices'] if c['id'] != q0['_answer'])
                res_bad = validate_clang_challenge(challenge, {'answers': bad})
                self.assertTrue(res_bad['complete'], f'{ws_code} v{v_idx} bad complete')
                self.assertFalse(res_bad['passed'], f'{ws_code} v{v_idx} bad should fail')

    def test_nested_grid_output_validation(self):
        from .clang_worksheets import CLANG_WORKSHEET_BUILDERS, validate_clang_challenge
        built = CLANG_WORKSHEET_BUILDERS['clang_18'](0)
        challenge = {
            'type': 'clang_multi', 'ws_code': 'clang_18',
            'variant_index': 0, 'variant_label': 'ชุด A',
            'title': built['title'], 'parts': built['parts'],
        }
        good = _build_correct_answers_from_challenge(challenge)
        self.assertTrue(validate_clang_challenge(challenge, {'answers': good})['passed'])
        bad = json.loads(json.dumps(good))
        g_part = next(p for p in challenge['parts'] if p['type'] == 'grid_output')
        bad[g_part['id']][0][0] = 0 if bad[g_part['id']][0][0] else 1
        res_bad = validate_clang_challenge(challenge, {'answers': bad})
        self.assertTrue(res_bad['complete'])
        self.assertFalse(res_bad['passed'])

    def test_lessons_10_to_18_render_animation_labs(self):
        cs = Client()
        cs.force_login(self.student)
        for lesson in self.lessons:
            resp = cs.get(reverse('core:student_lessons') + f'?lesson_id={lesson.id}')
            self.assertEqual(resp.status_code, 200)
            self.assertContains(resp, f'data-algo-type="{lesson.interactive_module}"')
            self.assertContains(resp, 'clang_interactive_lab_flow.js')


class SetABModernLearningTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        setting = SystemSetting.get()
        setting.current_semester = '1'
        setting.current_academic_year = '2569'
        setting.save()
        cls.yr = '2569'
        cls.teacher = User.objects.create_user(
            't_setab', 'pass1234', first_name='ครู', last_name='ทดสอบ',
            role=User.ROLE_TEACHER, email='t_setab@debsirin.ac.th',
        )
        cls.classroom = Classroom.objects.create(code='01', name='ม.4/1', grade_level='4')
        cls.students = [
            User.objects.create_user(
                f's_setab_{i}', None,
                student_id=f'9300{i}',
                first_name=f'เด็ก{i}',
                last_name='ทดสอบ',
                role=User.ROLE_STUDENT,
                classroom=cls.classroom,
                room_code='01',
                class_number=i,
                academic_year=cls.yr,
            )
            for i in (1, 2, 3)
        ]
        cls.period = ScorePeriod.objects.create(
            name='ช่วงคะแนนที่ 1', academic_year=cls.yr, semester='1', order_no=1, max_score=45.0
        )
        cls.lesson4 = LessonContent.objects.create(
            title='111 ส่วนประกอบภาษาซี', academic_year=cls.yr, semester='1', unit_number=4, is_published=True
        )
        cls.lesson5 = LessonContent.objects.create(
            title='200 printf', academic_year=cls.yr, semester='1', unit_number=5, is_published=True
        )
        cls.act4 = LearningActivity.objects.create(
            title='ใบงานที่ 4: 111 ส่วนประกอบภาษาซี', order_no=4, lesson=cls.lesson4,
            require_prev_activity=False, interactive_worksheet=LearningActivity.WS_CLANG_04,
            academic_year=cls.yr, semester='1', score_period=cls.period, max_score=5.0, is_active=True,
        )
        cls.act5 = LearningActivity.objects.create(
            title='ใบงานที่ 5: 200 printf', order_no=5, lesson=cls.lesson5,
            require_prev_activity=True, interactive_worksheet=LearningActivity.WS_CLANG_05,
            academic_year=cls.yr, semester='1', score_period=cls.period, max_score=5.0, is_active=True,
        )

    def setUp(self):
        from django.core.cache import cache
        cache.clear()
        setting = SystemSetting.get()
        setting.current_semester = '1'
        setting.save()

    def test_fair_typing_drill_distribution_across_lessons_4_5_9(self):
        from .clang_worksheets import get_student_variant_index
        for st in self.students:
            drill_hits = 0
            for ord_no in (4, 5, 9):
                fake_act = type('A', (), {'order_no': ord_no})()
                if get_student_variant_index(st, fake_act) == 0:
                    drill_hits += 1
            self.assertEqual(drill_hits, 1, f'class_number={st.class_number} ควรได้ฝึกพิมพ์ 20 ครั้งพอดี 1 บท')

    def test_two_stage_video_gate_and_auto_prelim_score_and_next_links(self):
        from .models import ActivityInteractiveState
        # student #2 has class_number=2 -> (2 + 4) % 3 == 0 -> variant 0 on act4 (video_quiz + typing_drill 20x!)
        st = self.students[1]
        cs = Client()
        cs.force_login(st)

        r_st = cs.get(reverse('core:api_activity_ws_state', args=[self.act4.id]))
        self.assertEqual(r_st.status_code, 200)
        d_st = r_st.json()
        self.assertTrue(d_st['video_gate_required'])
        self.assertFalse(d_st['video_gate_passed'])

        state_obj = ActivityInteractiveState.objects.get(activity=self.act4, student=st)
        srv = json.loads(state_obj.challenge_json)
        vq = next(p for p in srv['parts'] if p['type'] == 'video_quiz')
        bad_vq = {q['id']: next(c['id'] for c in q['choices'] if c['id'] != q['_answer']) for q in vq['questions']}

        # Wrong Stage 1 -> resets & increments wrong_count
        r_gw = cs.post(
            reverse('core:api_activity_ws_submit', args=[self.act4.id]),
            data=json.dumps({'stage': 'video_gate', 'answers': {vq['id']: bad_vq}}),
            content_type='application/json',
        )
        self.assertEqual(r_gw.status_code, 200)
        self.assertFalse(r_gw.json()['stage_passed'])
        self.assertTrue(r_gw.json()['reset'])

        # Correct Stage 1 -> unlocks Stage 2 typing drill
        state_obj.refresh_from_db()
        srv = json.loads(state_obj.challenge_json)
        vq = next(p for p in srv['parts'] if p['type'] == 'video_quiz')
        good_vq = {q['id']: q['_answer'] for q in vq['questions']}
        r_gok = cs.post(
            reverse('core:api_activity_ws_submit', args=[self.act4.id]),
            data=json.dumps({'stage': 'video_gate', 'answers': {vq['id']: good_vq}}),
            content_type='application/json',
        )
        self.assertEqual(r_gok.status_code, 200)
        self.assertTrue(r_gok.json()['stage_passed'])
        self.assertTrue(r_gok.json()['video_gate_passed'])

        # Final submit with ONLY typing_drill (video_quiz already passed!) -> passes, sets prelim_score=5.0, returns next links
        td = next(p for p in srv['parts'] if p['type'] == 'typing_drill')
        tlines = td['target_lines']
        td_ans = {'lines': [tlines[i % len(tlines)] for i in range(td['repeat_count'])]}
        r_fin = cs.post(
            reverse('core:api_activity_ws_submit', args=[self.act4.id]),
            data=json.dumps({'answers': {td['id']: td_ans}}),
            content_type='application/json',
        )
        self.assertEqual(r_fin.status_code, 200)
        fin = r_fin.json()
        self.assertTrue(fin['passed'])
        self.assertIn(f'activity_id={self.act5.id}', fin['next_activity_url'])
        self.assertIn(f'lesson_id={self.lesson5.id}', fin['next_lesson_url'])

        sub = ActivitySubmission.objects.get(activity=self.act4, student=st)
        self.assertEqual(sub.prelim_score, 5.0)

        # Teacher sees variant/wrong badges and can confirm all prelim scores in 1 click
        ct = Client()
        ct.force_login(self.teacher)
        r_sub = ct.get(reverse('core:teacher_submissions') + f'?room=01&activity_id={self.act4.id}')
        self.assertEqual(r_sub.status_code, 200)
        self.assertContains(r_sub, 'ชุด A')
        self.assertContains(r_sub, 'ลองผิด 1 ครั้ง')

        ct.post(reverse('core:teacher_submissions'), {
            'action': 'confirm_all_prelim_scores',
            'room': '01',
            'activity_id': self.act4.id,
        })
        sub.refresh_from_db()
        self.assertEqual(sub.score_awarded, 5.0)

    def test_equivalent_c_accept_answers(self):
        from .clang_worksheets import CLANG_WORKSHEET_BUILDERS, validate_clang_challenge
        # Lesson 13 V2 fix_bug accepts 50 <= x && x <= 79
        b13 = CLANG_WORKSHEET_BUILDERS['clang_13'](2)
        ch13 = {'type': 'clang_multi', 'ws_code': 'clang_13', 'variant_index': 2, 'variant_label': 'ชุด C', 'parts': b13['parts']}
        ans13 = _build_correct_answers_from_challenge(ch13)
        ans13['p_bug']['1'] = 'if (50 <= x && x <= 79)'
        self.assertTrue(validate_clang_challenge(ch13, {'answers': ans13})['passed'])

        # Lesson 14 V2 fix_bug accepts i += 1;
        b14 = CLANG_WORKSHEET_BUILDERS['clang_14'](2)
        ch14 = {'type': 'clang_multi', 'ws_code': 'clang_14', 'variant_index': 2, 'variant_label': 'ชุด C', 'parts': b14['parts']}
        ans14 = _build_correct_answers_from_challenge(ch14)
        ans14['p_bug']['4'] = 'i += 1;'
        self.assertTrue(validate_clang_challenge(ch14, {'answers': ans14})['passed'])

        # Lesson 17 V2 fix_bug accepts ++i
        b17 = CLANG_WORKSHEET_BUILDERS['clang_17'](2)
        ch17 = {'type': 'clang_multi', 'ws_code': 'clang_17', 'variant_index': 2, 'variant_label': 'ชุด C', 'parts': b17['parts']}
        ans17 = _build_correct_answers_from_challenge(ch17)
        ans17['p_bug']['1'] = 'for (int i = 1; i <= 5; ++i) {'
        self.assertTrue(validate_clang_challenge(ch17, {'answers': ans17})['passed'])

    def test_dashboard_learning_path_and_teacher_analytics(self):
        from .models import ActivityInteractiveState
        st = self.students[0]
        ActivitySubmission.objects.create(
            activity=self.act4, student=st, academic_year=self.yr, work_title='ส่ง 4 แล้ว'
        )
        ActivityInteractiveState.objects.create(
            activity=self.act5, student=st,
            challenge_json=json.dumps({'variant_label': 'ชุด C'}),
            attempt_count=4, wrong_count=4, is_passed=False,
        )

        cs = Client()
        cs.force_login(st)
        r_dash = cs.get(reverse('core:student_dashboard'))
        self.assertEqual(r_dash.status_code, 200)
        self.assertContains(r_dash, 'แผนที่การเรียนรู้')
        self.assertContains(r_dash, 'ด่าน 1')
        self.assertContains(r_dash, 'ด่าน 2')

        ct = Client()
        ct.force_login(self.teacher)
        r_acc = ct.get(reverse('core:teacher_lesson_access') + '?room=01')
        self.assertEqual(r_acc.status_code, 200)
        self.assertContains(r_acc, 'วิเคราะห์จุดอ่อนประจำห้อง')
        self.assertContains(r_acc, 'ผิดรวม 4 ครั้ง')
        self.assertContains(r_acc, st.first_name)

    def test_video_progress_tracking_and_teacher_display(self):
        from .models import LessonAccessLog
        st = self.students[0]
        cs = Client()
        cs.force_login(st)
        r_trk = cs.post(reverse('core:api_lesson_track', args=[self.lesson4.id]), {
            'action': 'video_progress',
            'add_seconds': '45',
            'pct': '75',
        })
        self.assertEqual(r_trk.status_code, 200)
        self.assertTrue(r_trk.json()['ok'])
        log = LessonAccessLog.objects.get(student=st, lesson=self.lesson4)
        self.assertEqual(log.video_watch_seconds, 45)
        self.assertEqual(log.video_max_pct, 75)

        ct = Client()
        ct.force_login(self.teacher)
        r_acc = ct.get(reverse('core:teacher_lesson_access') + '?room=01')
        self.assertEqual(r_acc.status_code, 200)
        self.assertContains(r_acc, '75%')

    def test_mini_c_playground_renders_on_clang_lessons_5_to_18(self):
        cs = Client()
        cs.force_login(self.students[0])
        r4 = cs.get(reverse('core:student_lessons') + f'?lesson_id={self.lesson4.id}')
        self.assertEqual(r4.status_code, 200)
        self.assertNotContains(r4, 'data-clang-playground')

        r5 = cs.get(reverse('core:student_lessons') + f'?lesson_id={self.lesson5.id}')
        self.assertEqual(r5.status_code, 200)
        self.assertContains(r5, 'data-clang-playground')
        self.assertContains(r5, 'clang_mini_playground.js')


class Semester2UpgradedActivitiesTests(TestCase):
    """Test upgraded Semester 2 non-sorting multi-part activities (3 topics x 3 variants) and sorting preservation."""

    @classmethod
    def setUpTestData(cls):
        from core.models import Classroom, LearningActivity, LessonContent, ScorePeriod, SystemSetting, User

        cls.room = Classroom.objects.create(code='01', name='ม.4/1')
        s = SystemSetting.get()
        s.current_academic_year = '2569'
        s.current_semester = '2'
        s.set_semester_rooms('2', ['01'])
        s.save()

        cls.teacher = User.objects.create_user(
            username='sem2_teacher',
            password='pw',
            role=User.ROLE_TEACHER,
            first_name='ครู',
            last_name='ทดสอบ',
        )
        cls.students = [
            User.objects.create_user(
                username=f'sem2_s{i}',
                password='pw',
                role=User.ROLE_STUDENT,
                room_code='01',
                class_number=i,
                first_name=f'นักเรียน{i}',
                last_name='ทดสอบ',
            )
            for i in (1, 2, 3)
        ]

        cls.period2 = ScorePeriod.objects.create(
            academic_year='2569',
            semester='2',
            order_no=2,
            name='ช่วงคะแนนที่ 2 (หลังกลางภาค)',
            max_score=30.0,
        )

        cls.lessons = {
            'linear_search': LessonContent.objects.create(
                unit_number=1, title='การค้นหาข้อมูลแบบเรียงลำดับ',
                interactive_module='linear_search', academic_year='2569', semester='2', is_published=True,
            ),
            'binary_search': LessonContent.objects.create(
                unit_number=2, title='การค้นหาข้อมูลแบบเรียงทวิภาค',
                interactive_module='binary_search', academic_year='2569', semester='2', is_published=True,
            ),
            'leap_year': LessonContent.objects.create(
                unit_number=3, title='ปีอธิกสุรทิน',
                interactive_module='leap_year', academic_year='2569', semester='2', is_published=True,
            ),
            'bubble_sort': LessonContent.objects.create(
                unit_number=4, title='การเรียงลำดับแบบฟอง',
                interactive_module='bubble_sort', academic_year='2569', semester='2', is_published=True,
            ),
            'selection_sort': LessonContent.objects.create(
                unit_number=5, title='การเรียงลำดับแบบเลือก',
                interactive_module='selection_sort', academic_year='2569', semester='2', is_published=True,
            ),
            'insertion_sort': LessonContent.objects.create(
                unit_number=6, title='การเรียงลำดับแบบแทรก',
                interactive_module='insertion_sort', academic_year='2569', semester='2', is_published=True,
            ),
        }

        cls.acts_sorting = [
            LearningActivity.objects.create(
                title='ใบงานที่ 1: Bubble Sort', order_no=1, lesson=cls.lessons['bubble_sort'],
                activity_type=LearningActivity.TYPE_QA, interactive_worksheet=LearningActivity.WS_SORTING_BUBBLE,
                academic_year='2569', semester='2', score_period=cls.period2, max_score=5.0,
            ),
            LearningActivity.objects.create(
                title='ใบงานที่ 2: Selection Sort', order_no=2, lesson=cls.lessons['selection_sort'],
                activity_type=LearningActivity.TYPE_QA, interactive_worksheet=LearningActivity.WS_SORTING_SELECTION,
                academic_year='2569', semester='2', score_period=cls.period2, max_score=5.0,
            ),
            LearningActivity.objects.create(
                title='ใบงานที่ 3: Insertion Sort', order_no=3, lesson=cls.lessons['insertion_sort'],
                activity_type=LearningActivity.TYPE_QA, interactive_worksheet=LearningActivity.WS_SORTING_INSERTION,
                academic_year='2569', semester='2', score_period=cls.period2, max_score=5.0,
            ),
        ]

        cls.acts_upgraded = [
            LearningActivity.objects.create(
                title='ใบงานที่ 4: ปีอธิกสุรทิน (พ.ศ. และ ค.ศ.)', order_no=4, lesson=cls.lessons['leap_year'],
                activity_type=LearningActivity.TYPE_QA, interactive_worksheet=LearningActivity.WS_SEM2_LEAP_YEAR,
                academic_year='2569', semester='2', score_period=cls.period2, max_score=5.0,
            ),
            LearningActivity.objects.create(
                title='ใบงานที่ 5: Linear Search', order_no=5, lesson=cls.lessons['linear_search'],
                activity_type=LearningActivity.TYPE_QA, interactive_worksheet=LearningActivity.WS_SEM2_LINEAR_SEARCH,
                academic_year='2569', semester='2', score_period=cls.period2, max_score=5.0,
            ),
            LearningActivity.objects.create(
                title='ใบงานที่ 6: Binary Search', order_no=6, lesson=cls.lessons['binary_search'],
                activity_type=LearningActivity.TYPE_QA, interactive_worksheet=LearningActivity.WS_SEM2_BINARY_SEARCH,
                academic_year='2569', semester='2', score_period=cls.period2, max_score=5.0,
            ),
        ]

    def _assert_no_private_keys(self, obj):
        if isinstance(obj, dict):
            for k, v in obj.items():
                self.assertFalse(str(k).startswith('_'), f'Leaked private key: {k}')
                self._assert_no_private_keys(v)
        elif isinstance(obj, list):
            for item in obj:
                self._assert_no_private_keys(item)

    def test_all_nine_sem2_upgraded_variants_end_to_end(self):
        import copy
        from core.models import ActivityInteractiveState, ActivitySubmission

        for act in self.acts_upgraded:
            seen_variants = set()
            for st in self.students:
                cs = Client()
                cs.force_login(st)

                # Fetch state -> neighbor-safe variant & no leaked answer keys
                r_state = cs.get(reverse('core:api_activity_ws_state', args=[act.id]))
                self.assertEqual(r_state.status_code, 200)
                data = r_state.json()
                self.assertTrue(data['ok'])
                self.assertFalse(data['video_gate_required'])
                ch_client = data['challenge']
                self.assertEqual(ch_client['type'], 'clang_multi')
                self.assertEqual(ch_client['ws_code'], act.interactive_worksheet)
                self._assert_no_private_keys(ch_client)
                seen_variants.add(ch_client['variant_index'])

                # Wrong answer -> reset=True & no submission created
                state_obj = ActivityInteractiveState.objects.get(activity=act, student=st)
                srv_ch = json.loads(state_obj.challenge_json)
                good_ans = _build_correct_answers_from_challenge(srv_ch)
                bad_ans = copy.deepcopy(good_ans)
                # Flip first concept quiz answer
                p1_id = srv_ch['parts'][0]['id']
                first_q = srv_ch['parts'][0]['questions'][0]
                wrong_choice = next(c['id'] for c in first_q['choices'] if c['id'] != first_q['_answer'])
                bad_ans[p1_id][first_q['id']] = wrong_choice

                r_bad = cs.post(
                    reverse('core:api_activity_ws_submit', args=[act.id]),
                    data=json.dumps({'answers': bad_ans}),
                    content_type='application/json',
                )
                self.assertEqual(r_bad.status_code, 200)
                bad_json = r_bad.json()
                self.assertFalse(bad_json['passed'])
                self.assertTrue(bad_json['reset'])
                self._assert_no_private_keys(bad_json['challenge'])
                self.assertFalse(ActivitySubmission.objects.filter(activity=act, student=st).exists())

                # Correct answer on regenerated challenge -> passed=True & prelim_score=5.0
                state_obj.refresh_from_db()
                srv_ch2 = json.loads(state_obj.challenge_json)
                good_ans2 = _build_correct_answers_from_challenge(srv_ch2)
                r_ok = cs.post(
                    reverse('core:api_activity_ws_submit', args=[act.id]),
                    data=json.dumps({'answers': good_ans2}),
                    content_type='application/json',
                )
                self.assertEqual(r_ok.status_code, 200)
                ok_json = r_ok.json()
                self.assertTrue(ok_json['passed'], f'{act.interactive_worksheet} v{ch_client["variant_index"]}: {ok_json}')
                sub = ActivitySubmission.objects.get(activity=act, student=st)
                self.assertEqual(sub.prelim_score, 5.0)
                self.assertIn('ตอบคำถามความเข้าใจบทเรียน', sub.work_text)

            # Consecutive class numbers 1,2,3 MUST receive all 3 distinct variants {0,1,2}
            self.assertEqual(seen_variants, {0, 1, 2}, f'{act.interactive_worksheet} did not rotate all 3 variants')

    def test_sem2_lessons_link_and_quick_reference_separation(self):
        cs = Client()
        cs.force_login(self.students[0])

        # Sorting activities keep their original sorting_* worksheet codes and have lessons linked
        for a in self.acts_sorting:
            self.assertTrue(a.interactive_worksheet.startswith('sorting_'))
            self.assertIsNotNone(a.lesson_id)

        # Upgraded Semester 2 activity shows Algorithm Quick Reference (NOT C Quick Reference)
        r_act = cs.get(reverse('core:student_activities') + f'?activity_id={self.acts_upgraded[1].id}')
        self.assertEqual(r_act.status_code, 200)
        self.assertContains(r_act, 'ดูสรุปหลักการอัลกอริทึม')
        self.assertNotContains(r_act, 'ดูสรุปคำสั่งย่อภาษาซี')
        self.assertContains(r_act, 'clang_worksheets.js')

        # All Semester 2 lessons render HTTP 200 and link to their corresponding activity
        for mod_key, lesson in self.lessons.items():
            r_les = cs.get(reverse('core:student_lessons') + f'?lesson_id={lesson.id}')
            self.assertEqual(r_les.status_code, 200)
            linked_act = lesson.activities.first()
            self.assertIsNotNone(linked_act, f'Lesson {mod_key} missing linked activity')
            self.assertContains(r_les, f'activity_id={linked_act.id}')


class AuditFixesRegressionTests(TestCase):
    """Regression tests covering all 5 audit fixes."""

    @classmethod
    def setUpTestData(cls):
        from core.models import AcademicYear, Classroom, LearningActivity, LessonContent, ScorePeriod, SystemSetting, User

        cls.room = Classroom.objects.create(code='01', name='ม.4/1')
        AcademicYear.objects.get_or_create(year='2569', defaults={'is_current': True})
        s = SystemSetting.get()
        s.current_academic_year = '2569'
        s.current_semester = '2'
        s.set_semester_rooms('1', ['01'])
        s.set_semester_rooms('2', ['01'])
        s.save()

        cls.teacher = User.objects.create_user(username='aud_t', password='pw', role=User.ROLE_TEACHER)
        cls.student = User.objects.create_user(
            username='aud_s1', password='pw', role=User.ROLE_STUDENT,
            room_code='01', class_number=1, academic_year='2569',
            first_name='ทด', last_name='สอบ',
        )

        # Sem 1 periods & activities (require_prev_activity=True)
        cls.s1_p1 = ScorePeriod.objects.create(academic_year='2569', semester='1', order_no=1, name='S1P1', max_score=20.0)
        cls.s1_l1 = LessonContent.objects.create(unit_number=1, title='C1', academic_year='2569', semester='1', is_published=True)
        cls.s1_l2 = LessonContent.objects.create(unit_number=2, title='C2', academic_year='2569', semester='1', is_published=True)
        cls.s1_a1 = LearningActivity.objects.create(
            title='C Act 1', order_no=1, lesson=cls.s1_l1, require_prev_activity=True,
            activity_type=LearningActivity.TYPE_QA, interactive_worksheet=LearningActivity.WS_CLANG_01,
            academic_year='2569', semester='1', score_period=cls.s1_p1, max_score=5.0,
        )
        cls.s1_a2 = LearningActivity.objects.create(
            title='C Act 2', order_no=2, lesson=cls.s1_l2, require_prev_activity=True,
            activity_type=LearningActivity.TYPE_QA, interactive_worksheet=LearningActivity.WS_CLANG_02,
            academic_year='2569', semester='1', score_period=cls.s1_p1, max_score=5.0,
        )

        # Sem 2 periods & activities (require_prev_activity=False, duplicate order_no across periods)
        cls.s2_p1 = ScorePeriod.objects.create(academic_year='2569', semester='2', order_no=1, name='S2P1', max_score=20.0)
        cls.s2_p2 = ScorePeriod.objects.create(academic_year='2569', semester='2', order_no=2, name='S2P2', max_score=20.0)
        cls.s2_l1 = LessonContent.objects.create(unit_number=1, title='Search', interactive_module='linear_search', academic_year='2569', semester='2', is_published=True)
        cls.s2_a1 = LearningActivity.objects.create(
            title='P1 Act 1', order_no=1, require_prev_activity=False,
            activity_type=LearningActivity.TYPE_QA, academic_year='2569', semester='2', score_period=cls.s2_p1, max_score=5.0,
        )
        cls.s2_sort = [
            LearningActivity.objects.create(
                title='Sort Bubble', order_no=1, require_prev_activity=False,
                activity_type=LearningActivity.TYPE_QA, interactive_worksheet=LearningActivity.WS_SORTING_BUBBLE,
                academic_year='2569', semester='2', score_period=cls.s2_p2, max_score=5.0,
            ),
            LearningActivity.objects.create(
                title='Sort Selection', order_no=2, require_prev_activity=False,
                activity_type=LearningActivity.TYPE_QA, interactive_worksheet=LearningActivity.WS_SORTING_SELECTION,
                academic_year='2569', semester='2', score_period=cls.s2_p2, max_score=5.0,
            ),
            LearningActivity.objects.create(
                title='Sort Insertion', order_no=3, require_prev_activity=False,
                activity_type=LearningActivity.TYPE_QA, interactive_worksheet=LearningActivity.WS_SORTING_INSERTION,
                academic_year='2569', semester='2', score_period=cls.s2_p2, max_score=5.0,
            ),
        ]
        cls.s2_leap = LearningActivity.objects.create(
            title='Leap Upgraded', order_no=4, require_prev_activity=False,
            activity_type=LearningActivity.TYPE_QA, interactive_worksheet=LearningActivity.WS_SEM2_LEAP_YEAR,
            academic_year='2569', semester='2', score_period=cls.s2_p2, max_score=5.0,
        )
        cls.s2_ls = LearningActivity.objects.create(
            title='Linear Upgraded', order_no=5, lesson=cls.s2_l1, require_prev_activity=False,
            activity_type=LearningActivity.TYPE_QA, interactive_worksheet=LearningActivity.WS_SEM2_LINEAR_SEARCH,
            academic_year='2569', semester='2', score_period=cls.s2_p2, max_score=5.0,
        )
        cls.s2_bs = LearningActivity.objects.create(
            title='Binary Upgraded', order_no=6, require_prev_activity=False,
            activity_type=LearningActivity.TYPE_QA, interactive_worksheet=LearningActivity.WS_SEM2_BINARY_SEARCH,
            academic_year='2569', semester='2', score_period=cls.s2_p2, max_score=5.0,
        )

    def test_dashboard_learning_path_respects_prereq_and_unique_step_no(self):
        from core.models import SystemSetting

        cs = Client()
        cs.force_login(self.student)

        # Semester 2 (require_prev_activity=False): NO locked nodes, step_no = 1..7 unique
        s = SystemSetting.get()
        s.current_semester = '2'
        s.save()
        r2 = cs.get(reverse('core:student_dashboard'))
        self.assertEqual(r2.status_code, 200)
        lp2 = r2.context['learning_path']
        self.assertEqual([n['step_no'] for n in lp2], list(range(1, len(lp2) + 1)))
        self.assertEqual(lp2[0]['status'], 'current')
        self.assertTrue(all(n['status'] == 'open' for n in lp2[1:]))
        self.assertNotContains(r2, 'bi-lock-fill')

        # Semester 1 (require_prev_activity=True): second activity IS locked
        s.current_semester = '1'
        s.save()
        r1 = cs.get(reverse('core:student_dashboard'))
        self.assertEqual(r1.status_code, 200)
        lp1 = r1.context['learning_path']
        self.assertEqual([n['status'] for n in lp1], ['current', 'locked'])
        self.assertContains(r1, 'bi-lock-fill')

    def test_double_submit_after_pass_does_not_reset_state(self):
        from core.models import ActivityInteractiveState, ActivitySubmission

        cs = Client()
        cs.force_login(self.student)
        st_url = reverse('core:api_activity_ws_state', args=[self.s2_ls.id])
        sub_url = reverse('core:api_activity_ws_submit', args=[self.s2_ls.id])

        cs.get(st_url)
        st_obj = ActivityInteractiveState.objects.get(activity=self.s2_ls, student=self.student)
        srv = json.loads(st_obj.challenge_json)
        good_ans = _build_correct_answers_from_challenge(srv)

        r_ok = cs.post(sub_url, data=json.dumps({'answers': good_ans}), content_type='application/json')
        self.assertEqual(r_ok.status_code, 200)
        self.assertTrue(r_ok.json()['passed'])
        self.assertTrue(ActivitySubmission.objects.filter(activity=self.s2_ls, student=self.student).exists())

        # Second stale tab submits completely bogus payload -> MUST NOT reset is_passed!
        r_dup = cs.post(sub_url, data=json.dumps({'answers': {}}), content_type='application/json')
        self.assertEqual(r_dup.status_code, 200)
        dj = r_dup.json()
        self.assertTrue(dj['passed'])
        self.assertTrue(dj.get('already_passed'))
        self.assertFalse(dj['reset'])
        st_obj.refresh_from_db()
        self.assertTrue(st_obj.is_passed)

    def test_ensure_period2_skips_legacy_when_sem2_upgraded_exists(self):
        from core.models import LearningActivity
        from core.services import ensure_period2_interactive_worksheets

        before_cnt = LearningActivity.objects.filter(academic_year='2569', semester='2', score_period=self.s2_p2).count()
        created = ensure_period2_interactive_worksheets(academic_year='2569', created_by=self.teacher)
        after_cnt = LearningActivity.objects.filter(academic_year='2569', semester='2', score_period=self.s2_p2).count()
        self.assertEqual(created, [])
        self.assertEqual(before_cnt, after_cnt)

    def test_copy_lessons_and_activities_preserves_links_prereq_and_semester(self):
        from core.models import AcademicYear, LearningActivity, LessonContent, ScorePeriod
        from core.services import copy_lessons_and_activities_to_academic_year

        AcademicYear.objects.create(year='2570', is_current=False)
        p70_s1 = ScorePeriod.objects.create(academic_year='2570', semester='1', order_no=1, name='S1P1', max_score=20.0)
        p70_s2_p2 = ScorePeriod.objects.create(academic_year='2570', semester='2', order_no=2, name='S2P2', max_score=20.0)

        copy_lessons_and_activities_to_academic_year('2569', '2570', created_by=self.teacher)

        new_s1_a1 = LearningActivity.objects.get(academic_year='2570', copied_from=self.s1_a1)
        new_s1_l1 = LessonContent.objects.get(academic_year='2570', copied_from=self.s1_l1)
        self.assertEqual(new_s1_a1.semester, '1')
        self.assertEqual(new_s1_a1.score_period_id, p70_s1.id)
        self.assertTrue(new_s1_a1.require_prev_activity)
        self.assertEqual(new_s1_a1.lesson_id, new_s1_l1.id)

        new_s2_ls = LearningActivity.objects.get(academic_year='2570', copied_from=self.s2_ls)
        new_s2_l1 = LessonContent.objects.get(academic_year='2570', copied_from=self.s2_l1)
        self.assertEqual(new_s2_ls.semester, '2')
        self.assertEqual(new_s2_ls.score_period_id, p70_s2_p2.id)
        self.assertFalse(new_s2_ls.require_prev_activity)
        self.assertEqual(new_s2_ls.lesson_id, new_s2_l1.id)
        self.assertEqual(new_s2_ls.interactive_worksheet, LearningActivity.WS_SEM2_LINEAR_SEARCH)


class TeacherWorkflowAndPeriodCapTests(TestCase):
    """Tests for teacher-requested period capping, filtered system pre-grading, non-full feedback, and graded resubmit lock."""

    @classmethod
    def setUpTestData(cls):
        from core.models import AcademicYear, Classroom, LearningActivity, ScorePeriod, SystemSetting, User

        cls.r1 = Classroom.objects.create(code='01', name='ม.4/1')
        cls.r2 = Classroom.objects.create(code='02', name='ม.4/2')
        AcademicYear.objects.get_or_create(year='2569', defaults={'is_current': True})
        s = SystemSetting.get()
        s.current_academic_year = '2569'
        s.current_semester = '2'
        s.set_semester_rooms('2', ['01', '02'])
        s.save()

        cls.teacher = User.objects.create_user(username='wf_t', password='pw', role=User.ROLE_TEACHER)
        cls.st_a = User.objects.create_user(
            username='wf_sa', password='pw', role=User.ROLE_STUDENT,
            room_code='01', class_number=1, academic_year='2569',
            first_name='สมชาย', last_name='ก้าวหน้า',
        )
        cls.st_b = User.objects.create_user(
            username='wf_sb', password='pw', role=User.ROLE_STUDENT,
            room_code='01', class_number=2, academic_year='2569',
            first_name='สมหญิง', last_name='ตั้งใจ',
        )
        cls.st_r2 = User.objects.create_user(
            username='wf_sr2', password='pw', role=User.ROLE_STUDENT,
            room_code='02', class_number=1, academic_year='2569',
            first_name='มานี', last_name='ดีใจ',
        )

        cls.period = ScorePeriod.objects.create(
            academic_year='2569', semester='2', order_no=1,
            name='ช่วงที่ 1', max_score=20.0, score_calc_mode=ScorePeriod.CALC_DIRECT,
        )
        cls.acts = [
            LearningActivity.objects.create(
                title=f'ใบงาน {i}', order_no=i,
                description='อธิบายหลักการอัลกอริทึมการค้นหาข้อมูลแบบเรียงลำดับและขั้นตอนการทำงาน',
                activity_type=LearningActivity.TYPE_QA,
                academic_year='2569', semester='2', score_period=cls.period, max_score=5.0,
            )
            for i in range(1, 10)
        ]

    def test_direct_period_caps_at_max_score_43_to_20_while_under_max_stays_actual(self):
        from core.models import ScoreLog, ScorePeriod
        from core.services import compute_student_period_scores

        # Student A earns 43.0 out of 45 (9 x 5) -> capped to 20.0 in direct mode
        for idx, act in enumerate(self.acts):
            pts = 5.0 if idx < 7 else 4.0  # 35 + 8 = 43
            ScoreLog.objects.create(
                student=self.st_a, score_period=self.period, activity=act,
                points=pts, reason=f'คะแนน "{act.title}"', source_module='activity',
                academic_year='2569', semester='2',
            )
        # Student B earns 15.0 -> stays 15.0
        for act in self.acts[:3]:
            ScoreLog.objects.create(
                student=self.st_b, score_period=self.period, activity=act,
                points=5.0, reason=f'คะแนน "{act.title}"', source_module='activity',
                academic_year='2569', semester='2',
            )

        stats = compute_student_period_scores(
            self.period, ScoreLog.objects.filter(score_period=self.period),
            student_ids=[self.st_a.id, self.st_b.id],
        )
        self.assertEqual(stats[self.st_a.id]['raw_net'], 43.0)
        self.assertEqual(stats[self.st_a.id]['net'], 20.0)
        self.assertTrue(stats[self.st_a.id]['was_capped'])
        self.assertEqual(stats[self.st_b.id]['net'], 15.0)
        self.assertFalse(stats[self.st_b.id]['was_capped'])

        self.st_a.recalculate_total_score()
        self.st_b.recalculate_total_score()
        self.assertEqual(self.st_a.total_score, 20.0)
        self.assertEqual(self.st_b.total_score, 15.0)

        # Switch to proportional -> 43 * 20 / 45 = 19.11
        self.period.score_calc_mode = ScorePeriod.CALC_PROPORTIONAL
        self.period.save(update_fields=['score_calc_mode'])
        stats_p = compute_student_period_scores(
            self.period, ScoreLog.objects.filter(score_period=self.period),
            student_ids=[self.st_a.id],
        )
        self.assertEqual(stats_p[self.st_a.id]['net'], 19.11)
        self.assertFalse(stats_p[self.st_a.id]['was_capped'])
        self.st_a.recalculate_total_score()
        self.assertEqual(self.st_a.total_score, 19.11)

        # Switch back to direct
        self.period.score_calc_mode = ScorePeriod.CALC_DIRECT
        self.period.save(update_fields=['score_calc_mode'])

    def test_filtered_prelim_check_non_full_feedback_and_graded_resubmit_lock(self):
        from core.models import ActivityExtensionRequest, ActivitySubmission

        act = self.acts[0]
        sub_r1 = ActivitySubmission.objects.create(
            activity=act, student=self.st_a, academic_year='2569',
            work_title='สั้น', work_text='ok',
        )
        sub_r2 = ActivitySubmission.objects.create(
            activity=act, student=self.st_r2, academic_year='2569',
            work_title='ครบถ้วน',
            work_text='การค้นหาข้อมูลแบบเรียงลำดับเริ่มจากตำแหน่งแรก index 1 ไล่เปรียบเทียบทีละตัวไปทางขวาจนพบหรือครบทุกตัว',
        )

        ct = Client()
        ct.force_login(self.teacher)

        # Run system pre-check ONLY for room 01
        r_pre = ct.post(reverse('core:teacher_submissions'), {
            'action': 'run_prelim_check_filtered',
            'room': '01',
            'period_id': self.period.id,
            'activity_id': act.id,
            'status': 'all',
        })
        self.assertEqual(r_pre.status_code, 302)
        sub_r1.refresh_from_db()
        sub_r2.refresh_from_db()
        self.assertIsNotNone(sub_r1.prelim_score)
        self.assertLess(sub_r1.prelim_score, act.max_score)
        self.assertIsNone(sub_r2.prelim_score)  # room 02 untouched!

        # Confirm prelim scores ONLY for room 01 -> sets non-full feedback automatically
        ct.post(reverse('core:teacher_submissions'), {
            'action': 'confirm_all_prelim_scores',
            'room': '01',
            'period_id': self.period.id,
            'activity_id': act.id,
            'status': 'all',
        })
        sub_r1.refresh_from_db()
        self.assertIsNotNone(sub_r1.score_awarded)
        self.assertLess(sub_r1.score_awarded, act.max_score)
        self.assertTrue(bool((sub_r1.feedback or '').strip()))

        # Student in room 01 sees non-full score + reason feedback + locked notice, NO resubmit or extension form
        cs = Client()
        cs.force_login(self.st_a)
        r_st = cs.get(reverse('core:student_activities') + f'?activity_id={act.id}')
        self.assertEqual(r_st.status_code, 200)
        self.assertContains(r_st, 'ได้คะแนนไม่เต็ม')
        self.assertContains(r_st, 'เหตุผล / ข้อเสนอแนะ:')
        self.assertContains(r_st, 'ไม่สามารถส่งหรือแก้ไขงานซ้ำได้อีก')
        self.assertNotContains(r_st, 'value="request_extension"')
        self.assertNotContains(r_st, 'value="submit_work"')

        # Attempting POST submit_work or request_extension must be blocked
        cs.post(reverse('core:student_activities'), {
            'action': 'submit_work',
            'activity_id': act.id,
            'work_title': 'แอบส่งใหม่',
            'work_text': 'ข้อความใหม่ที่ห้ามทับของเดิม',
        })
        cs.post(reverse('core:student_activities'), {
            'action': 'request_extension',
            'activity_id': act.id,
            'reason': 'ขอส่งใหม่หลังได้คะแนน',
        })
        sub_r1.refresh_from_db()
        self.assertEqual(sub_r1.work_text, 'ok')
        self.assertFalse(ActivityExtensionRequest.objects.filter(activity=act, student=self.st_a).exists())


class SemesterIsolationTests(TestCase):
    """Strict semester isolation across ScoreRule, ScoreLog, ScorePeriod, Activities, Attendance, and Semester Switch."""

    @classmethod
    def setUpTestData(cls):
        from core.models import AcademicYear, Classroom, LearningActivity, ScorePeriod, SystemSetting, User

        cls.room = Classroom.objects.create(code='01', name='ม.4/1')
        AcademicYear.objects.get_or_create(year='2569', defaults={'is_current': True})
        s = SystemSetting.get()
        s.current_academic_year = '2569'
        s.current_semester = '1'
        s.set_semester_rooms('1', ['01'])
        s.set_semester_rooms('2', ['01'])
        s.save()

        cls.admin = User.objects.create_superuser(
            username='iso_admin', password='pw', role=User.ROLE_ADMIN, first_name='แอดมิน', last_name='ทดสอบ'
        )
        cls.student = User.objects.create_user(
            username='iso_s1', password='pw', role=User.ROLE_STUDENT,
            room_code='01', class_number=1, academic_year='2569',
            first_name='สมปอง', last_name='แยกเทอม',
        )
        cls.p_s1 = ScorePeriod.objects.create(
            academic_year='2569', semester='1', order_no=1, name='เทอม 1 ช่วง 1', max_score=20.0
        )
        cls.p_s2 = ScorePeriod.objects.create(
            academic_year='2569', semester='2', order_no=1, name='เทอม 2 ช่วง 1', max_score=20.0
        )
        cls.act_s1 = LearningActivity.objects.create(
            title='งานเทอม 1', order_no=1, activity_type=LearningActivity.TYPE_QA,
            academic_year='2569', semester='1', score_period=cls.p_s1, max_score=5.0,
        )
        cls.act_s2 = LearningActivity.objects.create(
            title='งานเทอม 2', order_no=1, activity_type=LearningActivity.TYPE_QA,
            academic_year='2569', semester='2', score_period=cls.p_s2, max_score=5.0,
        )

    def test_score_rules_strictly_isolated_per_semester(self):
        from core.models import ScoreRule, SystemSetting
        from core.services import ensure_default_score_rules

        ensure_default_score_rules(semester='1')
        ensure_default_score_rules(semester='2')

        # Same system code can exist independently in both semesters with different points
        r1 = ScoreRule.objects.get(code='attendance_on_time', semester='1')
        r2 = ScoreRule.objects.get(code='attendance_on_time', semester='2')
        self.assertNotEqual(r1.id, r2.id)

        ct = Client()
        ct.force_login(self.admin)

        # In semester 1, edit r1 to 3 points and create a custom rule ONLY in semester 1
        s = SystemSetting.get()
        s.current_semester = '1'
        s.save()

        ct.post(reverse('core:teacher_scores'), {
            'action': 'update_rule',
            'rule_id': r1.id,
            'name': 'ตรงเวลาเทอม 1',
            'rule_type': ScoreRule.TYPE_PLUS,
            'points': '3',
            'is_auto': '1',
            'is_active': '1',
        })
        ct.post(reverse('core:teacher_scores'), {
            'action': 'create_rule',
            'name': 'กฎเฉพาะเทอม 1',
            'rule_type': ScoreRule.TYPE_PLUS,
            'points': '4',
            'is_auto': '0',
        })

        # Semester 2 rule MUST be completely untouched
        r1.refresh_from_db()
        r2.refresh_from_db()
        self.assertEqual(r1.points, 3.0)
        self.assertEqual(r2.points, 1.0)
        self.assertNotEqual(r2.name, 'ตรงเวลาเทอม 1')
        self.assertTrue(ScoreRule.objects.filter(name='กฎเฉพาะเทอม 1', semester='1').exists())
        self.assertFalse(ScoreRule.objects.filter(name='กฎเฉพาะเทอม 1', semester='2').exists())

        # Cross-semester POST mutation against Semester 2 rule while in Semester 1 -> 404
        resp_cross = ct.post(reverse('core:teacher_scores'), {
            'action': 'delete_rule',
            'rule_id': r2.id,
        })
        self.assertEqual(resp_cross.status_code, 404)
        self.assertTrue(ScoreRule.objects.filter(pk=r2.id).exists())

        # Teacher scores page in Semester 2 (fresh client so Sem 1 flash messages are absent) must NOT show Sem 1 rules
        s.current_semester = '2'
        s.save()
        ct2 = Client()
        ct2.force_login(self.admin)
        h2 = ct2.get(reverse('core:teacher_scores')).content.decode('utf-8')
        self.assertNotIn('กฎเฉพาะเทอม 1', h2)
        self.assertNotIn('ตรงเวลาเทอม 1', h2)

    def test_score_logs_periods_and_semester_switch_stay_isolated(self):
        from core.models import AcademicYear, ScoreLog, ScorePeriod, SystemSetting
        from core.services import award_points_by_rule, create_new_academic_year

        s = SystemSetting.get()
        s.current_semester = '1'
        s.save()

        # Award in Semester 1 WITHOUT explicitly passing score_period or semester
        lg_s1 = ScoreLog.objects.create(
            student=self.student,
            academic_year='2569',
            points=5.0,
            reason='รางวัลเทอม 1',
            source_module='manual',
        )
        self.assertEqual(lg_s1.semester, '1')
        self.assertEqual(lg_s1.score_period_id, self.p_s1.id)

        lg_auto = award_points_by_rule(
            self.student, 'active_answer', 'ตอบคำถาม', 2.0, 'manual',
            score_period=self.p_s1,
        )
        self.assertEqual(lg_auto.semester, '1')
        self.assertEqual(lg_auto.rule.semester, '1')
        self.student.refresh_from_db()
        self.assertEqual(self.student.total_score, 7.0)

        # Switch to Semester 2 via admin settings -> total_score immediately recalculates to 0.0
        ca = Client()
        ca.force_login(self.admin)
        ca.post(reverse('core:admin_oauth_settings'), {
            'semester_config_present': '1',
            'current_semester': '2',
            'semester1_rooms': ['01'],
            'semester2_rooms': ['01'],
        })
        self.student.refresh_from_db()
        self.assertEqual(self.student.total_score, 0.0)

        # Semester 2 views must NOT leak Semester 1 logs/activities/periods
        h_ts2 = ca.get(reverse('core:teacher_scores') + '?room=01').content.decode('utf-8')
        self.assertNotIn('เทอม 1 ช่วง 1', h_ts2)
        self.assertNotIn('รางวัลเทอม 1', h_ts2)
        self.assertIn('เทอม 2 ช่วง 1', h_ts2)

        # Cross-semester award attempt against Semester 1 period while in Semester 2 -> 404
        r_cross_p = ca.post(reverse('core:teacher_scores'), {
            'action': 'award_student',
            'student_id': self.student.id,
            'target_period_id': self.p_s1.id,
            'custom_points': '5',
            'custom_type': 'plus',
        })
        self.assertEqual(r_cross_p.status_code, 404)

        # Award in Semester 2 -> does NOT affect Semester 1
        ScoreLog.objects.create(
            student=self.student,
            academic_year='2569',
            points=3.0,
            reason='รางวัลเทอม 2',
            source_module='manual',
        )
        self.student.refresh_from_db()
        self.assertEqual(self.student.total_score, 3.0)

        # Switch back to Semester 1 -> total_score restores to 7.0!
        ca.post(reverse('core:admin_oauth_settings'), {
            'semester_config_present': '1',
            'current_semester': '1',
            'semester1_rooms': ['01'],
            'semester2_rooms': ['01'],
        })
        self.student.refresh_from_db()
        self.assertEqual(self.student.total_score, 7.0)

        # create_new_academic_year preserves semester on copied ScorePeriods
        create_new_academic_year('2570', created_by=self.admin)
        self.assertTrue(ScorePeriod.objects.filter(academic_year='2570', semester='1', name='เทอม 1 ช่วง 1').exists())
        self.assertTrue(ScorePeriod.objects.filter(academic_year='2570', semester='2', name='เทอม 2 ช่วง 1').exists())
        self.assertEqual(AcademicYear.objects.filter(year='2570').count(), 1)

    def test_clear_semester_scores_preserves_lessons_activities_rules_and_other_semester(self):
        from core.models import (
            ActivityInteractiveState, ActivitySubmission, AttendanceSession,
            LearningActivity, LessonContent, ScoreLog, ScorePeriod, ScoreRule, SystemSetting,
        )
        from core.services import ensure_default_score_rules

        ensure_default_score_rules(semester='1')
        ensure_default_score_rules(semester='2')

        LessonContent.objects.create(
            unit_number=1, title='บทเทอม 1', academic_year='2569', semester='1', is_published=True
        )
        LessonContent.objects.create(
            unit_number=1, title='บทเทอม 2', academic_year='2569', semester='2', is_published=True
        )

        # Populate scores, submissions, interactive states, and attendance in BOTH semesters
        ScoreLog.objects.create(student=self.student, score_period=self.p_s1, academic_year='2569', semester='1', points=5.0, reason='S1', source_module='manual')
        ScoreLog.objects.create(student=self.student, score_period=self.p_s2, academic_year='2569', semester='2', points=4.0, reason='S2', source_module='manual')
        ActivitySubmission.objects.create(activity=self.act_s1, student=self.student, academic_year='2569', work_title='ส่ง S1', score_awarded=5.0)
        ActivitySubmission.objects.create(activity=self.act_s2, student=self.student, academic_year='2569', work_title='ส่ง S2', score_awarded=4.0)
        ActivityInteractiveState.objects.create(activity=self.act_s1, student=self.student, is_passed=True)
        ActivityInteractiveState.objects.create(activity=self.act_s2, student=self.student, is_passed=True)
        AttendanceSession.objects.create(classroom=self.room, academic_year='2569', semester='1', title='A1', check_in_code='S101')
        AttendanceSession.objects.create(classroom=self.room, academic_year='2569', semester='2', title='A2', check_in_code='S201')
        self.p_s2.is_finalized = True
        self.p_s2.save(update_fields=['is_finalized'])

        ca = Client()
        ca.force_login(self.admin)
        r = ca.post(reverse('core:admin_data_files'), {
            'action': 'clear_semester_scores',
            'target_year': '2569',
            'file_target': '2',
            'confirm_delete_year': '1',
            'admin_password': 'pw',
        })
        self.assertEqual(r.status_code, 302)

        # Semester 2 transactional data cleared & period unlocked
        self.assertEqual(ScoreLog.objects.filter(semester='2').count(), 0)
        self.assertEqual(ActivitySubmission.objects.filter(activity__semester='2').count(), 0)
        self.assertEqual(ActivityInteractiveState.objects.filter(activity__semester='2').count(), 0)
        self.assertEqual(AttendanceSession.objects.filter(semester='2').count(), 0)
        self.p_s2.refresh_from_db()
        self.assertFalse(self.p_s2.is_finalized)

        # Semester 2 structure (lessons, activities, periods, rules) preserved 100%
        self.assertTrue(LessonContent.objects.filter(academic_year='2569', semester='2').exists())
        self.assertTrue(LearningActivity.objects.filter(pk=self.act_s2.id).exists())
        self.assertTrue(ScorePeriod.objects.filter(pk=self.p_s2.id).exists())
        self.assertGreater(ScoreRule.objects.filter(semester='2').count(), 0)

        # Semester 1 data completely untouched
        self.assertEqual(ScoreLog.objects.filter(semester='1').count(), 1)
        self.assertEqual(ActivitySubmission.objects.filter(activity__semester='1').count(), 1)
        self.assertEqual(ActivityInteractiveState.objects.filter(activity__semester='1').count(), 1)
        self.assertEqual(AttendanceSession.objects.filter(semester='1').count(), 1)

        s = SystemSetting.get()
        s.current_semester = '1'
        s.save()
        # Semester 1 total = 5.0 (ScoreLog) + 5.0 (ActivitySubmission) = 10.0 intact!
        self.student.recalculate_total_score()
        self.assertEqual(self.student.total_score, 10.0)

    def test_teacher_views_filter_classrooms_by_semester_rooms(self):
        from core.models import Classroom, SystemSetting

        Classroom.objects.create(code='06', name='ม.4/6')
        s = SystemSetting.get()
        s.current_semester = '1'
        s.set_semester_rooms('1', ['06'])
        s.set_semester_rooms('2', ['01', '06'])
        s.save()

        ct = Client()
        ct.force_login(self.admin)

        r1 = ct.get(reverse('core:teacher_scores'))
        self.assertEqual(r1.status_code, 200)
        self.assertEqual(r1.context['selected_room'], '06')
        self.assertEqual([c.code for c in r1.context['classrooms']], ['06'])

        s.current_semester = '2'
        s.save()
        r2 = ct.get(reverse('core:teacher_scores'))
        self.assertEqual(r2.status_code, 200)
        self.assertEqual([c.code for c in r2.context['classrooms']], ['01', '06'])

    def test_semester1_hides_game_rules_and_sem2_options(self):
        from core.models import ScoreRule, SystemSetting
        from core.services import ensure_default_score_rules

        s = SystemSetting.get()
        s.current_semester = '1'
        s.save()
        ScoreRule.objects.all().delete()
        ensure_default_score_rules(semester='1')
        ensure_default_score_rules(semester='2')

        # Semester 1 MUST NOT have Sorting/Bingo/Lotto rules; Semester 2 MUST have them
        for gcode in ('sorting_top_exam', 'bingo_winner', 'lotto_picked'):
            self.assertFalse(ScoreRule.objects.filter(semester='1', code=gcode).exists())
            self.assertTrue(ScoreRule.objects.filter(semester='2', code=gcode).exists())

        ct = Client()
        ct.force_login(self.admin)

        r_sc1 = ct.get(reverse('core:teacher_scores'))
        self.assertEqual(r_sc1.status_code, 200)
        self.assertNotContains(r_sc1, 'Bingo')
        self.assertNotContains(r_sc1, 'Lotto')
        self.assertNotContains(r_sc1, 'เรียงลำดับสูงสุด')

        r_les1 = ct.get(reverse('core:teacher_lessons_quizzes'))
        mod_keys_1 = [k for k, _ in r_les1.context['interactive_choices']]
        self.assertIn('clang_if', mod_keys_1)
        self.assertNotIn('bubble_sort', mod_keys_1)
        self.assertNotIn('linear_search', mod_keys_1)

        r_ae1 = ct.get(reverse('core:teacher_activity_create'))
        ws_keys_1 = [k for k, _ in r_ae1.context['interactive_worksheet_choices']]
        self.assertIn('clang_01', ws_keys_1)
        self.assertNotIn('sorting_bubble', ws_keys_1)
        self.assertNotIn('sem2_linear_search', ws_keys_1)

        r_df1 = ct.get(reverse('core:admin_data_files'))
        self.assertEqual(r_df1.status_code, 200)
        self.assertNotContains(r_df1, 'รีเซ็ตเกมทั้งหมด')

        # Switch to Semester 2 -> game rules & Sem 2 options appear properly
        s.current_semester = '2'
        s.save()
        r_sc2 = ct.get(reverse('core:teacher_scores'))
        self.assertContains(r_sc2, 'Bingo')
        self.assertContains(r_sc2, 'Lotto')

        r_ae2 = ct.get(reverse('core:teacher_activity_create'))
        ws_keys_2 = [k for k, _ in r_ae2.context['interactive_worksheet_choices']]
        self.assertIn('sorting_bubble', ws_keys_2)
        self.assertIn('sem2_linear_search', ws_keys_2)
        self.assertNotIn('clang_01', ws_keys_2)






























