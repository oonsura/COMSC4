"""
ชุดทดสอบอัตโนมัติสำหรับ EDUPRINT Directory API Integration (Server-to-Server)
- URL normalization (รองรับทั้ง base URL ที่มีและไม่มี /api/v1)
- X-API-Key header & ไม่รั่วไหล API Key ไปยัง HTML/JSON/Cache/Error
- TTL 5-10 นาที และการเช็ก data_version ผ่าน /api/v1/directory/meta
- ETag / If-None-Match (304 Not Modified)
- Offline Fallback จาก eduprint_cache.json แม้หลังรีสตาร์ต (ล้างแคชในหน่วยความจำ) และ API ล่ม
- การเลือกหลายชั้น/หลายห้อง (ม.1, ม.4, ม.5) ไม่ชนรหัสห้องกัน
- Preview -> Confirm, Import Rooms, Import Single, Preserve group_name, Past Year is_active=False
- Access control สำหรับผู้ใช้ที่ยังไม่ล็อกอิน และนักเรียน
"""
import io
import json
import os
import shutil
import tempfile
import urllib.error
from pathlib import Path
from unittest.mock import patch

from django.conf import settings as django_settings
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from .eduprint_client import _normalize_api_root, get_eduprint_client, mask_api_key
from .models import AcademicYear, Classroom, SystemSetting, User

TEST_API_KEY = 'edp_testclient_SUPER_SECRET_VALUE_987654'


class _FakeHeaders(dict):
    def get(self, key, default=None):
        low = key.lower()
        for k, v in self.items():
            if k.lower() == low:
                return v
        return default


class _FakeHTTPResponse:
    def __init__(self, payload, status=200, etag=''):
        self.status = status
        self._body = json.dumps(payload, ensure_ascii=False).encode('utf-8')
        hdrs = {}
        if etag:
            hdrs['ETag'] = etag
        self.headers = _FakeHeaders(hdrs)

    def read(self):
        return self._body

    def getcode(self):
        return self.status

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


def _make_dataset(version='v1hash0001'):
    students = [
        {
            'student_id': '51001',
            'first_name': 'นายสมชาย',
            'last_name': 'ใจดี',
            'full_name': 'นายสมชาย ใจดี',
            'level': 'ม.4',
            'room': '1',
            'no': '1',
            'elective': 'คอมพิวเตอร์',
            'advisors': ['ครูเอ', 'ครูบี'],
        },
        {
            'student_id': '51002',
            'first_name': 'นายสมศักดิ์',
            'last_name': 'รักเรียน',
            'full_name': 'นายสมศักดิ์ รักเรียน',
            'level': 'ม.4',
            'room': '1',
            'no': '2',
            'elective': '',
            'advisors': ['ครูเอ', 'ครูบี'],
        },
        {
            'student_id': '61001',
            'first_name': 'เด็กชายก้อง',
            'last_name': 'เก่งกล้า',
            'full_name': 'เด็กชายก้อง เก่งกล้า',
            'level': 'ม.1',
            'room': '1',
            'no': '1',
            'elective': 'EP',
            'advisors': ['ครูซี'],
        },
        {
            'student_id': '41002',
            'first_name': 'นายธนา',
            'last_name': 'วัฒนา',
            'full_name': 'นายธนา วัฒนา',
            'level': 'ม.5',
            'room': '2',
            'no': '3',
            'elective': 'วิทย์-คณิต',
            'advisors': ['ครูดี'],
        },
    ]
    rooms = [
        {
            'level': 'ม.1',
            'room': '1',
            'short_label': 'EP',
            'program_name': 'English Program (EP)',
            'advisors': ['ครูซี'],
            'data_date': '26/12/2569',
        },
        {
            'level': 'ม.4',
            'room': '1',
            'short_label': 'SMTE',
            'program_name': 'วิทยาศาสตร์-คณิตศาสตร์ (SMTE)',
            'advisors': ['ครูเอ', 'ครูบี'],
            'data_date': '26/12/2569',
        },
        {
            'level': 'ม.5',
            'room': '2',
            'short_label': '',
            'program_name': 'วิทยาศาสตร์-คณิตศาสตร์',
            'advisors': ['ครูดี'],
            'data_date': '26/12/2569',
        },
    ]
    meta = {
        'status': 'ok',
        'api_version': 'v1',
        'academic_year': '2569',
        'data_version': version,
        'updated_at': '2026-12-26T02:00:00+00:00',
        'student_count': len(students),
        'teacher_count': 10,
        'advisor_rooms_count': len(rooms),
        'levels_rooms': {
            'ม.1': ['1'],
            'ม.4': ['1'],
            'ม.5': ['2'],
        },
    }
    return meta, students, rooms


class _MockEduprintServer:
    def __init__(self, version='v1hash0001'):
        self.calls = []
        self.set_version(version)
        self.down = False
        self.error_status = None
        self.error_message = ''

    def set_version(self, version):
        self.version = version
        self.meta, self.students, self.rooms = _make_dataset(version)

    def _etag(self, tag):
        return f'W/"{tag}:{self.version}"'

    def urlopen(self, req, timeout=10):
        url = req.full_url
        hdrs = {k.lower(): v for k, v in req.header_items()}
        self.calls.append((url, hdrs))
        if self.down:
            raise urllib.error.URLError('Connection refused')
        if self.error_status:
            body = json.dumps({'status': 'error', 'message': self.error_message}).encode('utf-8')
            raise urllib.error.HTTPError(url, self.error_status, 'Error', _FakeHeaders(), io.BytesIO(body))

        if '/api/v1/directory/meta' in url:
            etag = self._etag('meta')
            if hdrs.get('if-none-match') == etag:
                raise urllib.error.HTTPError(url, 304, 'Not Modified', _FakeHeaders({'ETag': etag}), io.BytesIO(b''))
            return _FakeHTTPResponse(self.meta, 200, etag=etag)

        if '/api/v1/students/' in url:
            sid = url.rsplit('/api/v1/students/', 1)[1].split('?', 1)[0]
            item = next((s for s in self.students if s['student_id'] == sid), None)
            if not item:
                body = json.dumps({'status': 'error', 'message': 'Student not found'}).encode('utf-8')
                raise urllib.error.HTTPError(url, 404, 'Not Found', _FakeHeaders(), io.BytesIO(body))
            etag = self._etag(f'stu:{sid}')
            if hdrs.get('if-none-match') == etag:
                raise urllib.error.HTTPError(url, 304, 'Not Modified', _FakeHeaders({'ETag': etag}), io.BytesIO(b''))
            return _FakeHTTPResponse({
                'status': 'ok',
                'api_version': 'v1',
                'academic_year': '2569',
                'data_version': self.version,
                'item': item,
            }, 200, etag=etag)

        if '/api/v1/students' in url:
            etag = self._etag('students')
            if hdrs.get('if-none-match') == etag:
                raise urllib.error.HTTPError(url, 304, 'Not Modified', _FakeHeaders({'ETag': etag}), io.BytesIO(b''))
            return _FakeHTTPResponse({
                'status': 'ok',
                'api_version': 'v1',
                'academic_year': '2569',
                'data_version': self.version,
                'total': len(self.students),
                'count': len(self.students),
                'offset': 0,
                'items': self.students,
            }, 200, etag=etag)

        if '/api/v1/rooms' in url:
            etag = self._etag('rooms')
            if hdrs.get('if-none-match') == etag:
                raise urllib.error.HTTPError(url, 304, 'Not Modified', _FakeHeaders({'ETag': etag}), io.BytesIO(b''))
            return _FakeHTTPResponse({
                'status': 'ok',
                'api_version': 'v1',
                'academic_year': '2569',
                'data_version': self.version,
                'count': len(self.rooms),
                'items': self.rooms,
            }, 200, etag=etag)

        raise AssertionError(f'Unexpected URL: {url}')


class EduprintIntegrationTests(TestCase):
    def setUp(self):
        self.tmpdir = tempfile.mkdtemp(prefix='eduprint_test_')
        self.cache_file = Path(self.tmpdir) / 'eduprint_cache.json'
        self.env_file = Path(self.tmpdir) / '.env'
        self._saved_environ = {
            k: os.environ.get(k)
            for k in (
                'EDUPRINT_API_BASE_URL',
                'EDUPRINT_API_KEY',
                'EDUPRINT_META_TTL_SECONDS',
                'EDUPRINT_API_TIMEOUT_SECONDS',
            )
        }
        self.settings_ctx = override_settings(
            EDUPRINT_API_BASE_URL='http://127.0.0.1:8000/api/v1',
            EDUPRINT_API_KEY=TEST_API_KEY,
            EDUPRINT_META_TTL_SECONDS=300,
            EDUPRINT_API_TIMEOUT_SECONDS=5.0,
            EDUPRINT_CACHE_FILE=self.cache_file,
            EDUPRINT_ENV_FILE=self.env_file,
        )
        self.settings_ctx.enable()
        self.client_api = get_eduprint_client()
        self.client_api.clear_memory_cache()

        setting = SystemSetting.get()
        setting.current_academic_year = '2569'
        setting.save()
        AcademicYear.objects.get_or_create(year='2569', defaults={'is_current': True})
        AcademicYear.objects.get_or_create(year='2568', defaults={'is_current': False})

        self.admin = User.objects.create_user(username='a_edu', password='pw', role=User.ROLE_ADMIN)
        self.teacher = User.objects.create_user(username='t_edu', password='pw', role=User.ROLE_TEACHER)
        self.student = User.objects.create_user(
            username='s99999',
            password='pw',
            role=User.ROLE_STUDENT,
            student_id='99999',
            academic_year='2569',
        )

    def tearDown(self):
        self.client_api.clear_memory_cache()
        self.settings_ctx.disable()
        for k, v in self._saved_environ.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(self.tmpdir, ignore_errors=True)
        super().tearDown()

    def test_url_normalization_with_and_without_api_v1(self):
        self.assertEqual(_normalize_api_root('http://127.0.0.1:8000'), 'http://127.0.0.1:8000')
        self.assertEqual(_normalize_api_root('http://127.0.0.1:8000/'), 'http://127.0.0.1:8000')
        self.assertEqual(_normalize_api_root('http://127.0.0.1:8000/api/v1'), 'http://127.0.0.1:8000')
        self.assertEqual(_normalize_api_root('http://127.0.0.1:8000/api/v1/'), 'http://127.0.0.1:8000')
        self.assertEqual(_normalize_api_root('https://eduprint.debsirin.ac.th/api/v1'), 'https://eduprint.debsirin.ac.th')

        srv = _MockEduprintServer()
        with override_settings(EDUPRINT_API_BASE_URL='http://127.0.0.1:8000'):
            with patch('core.eduprint_client.urllib.request.urlopen', side_effect=srv.urlopen):
                res = self.client_api.sync(force=True)
                self.assertTrue(res['ok'])
        self.assertTrue(any(u == 'http://127.0.0.1:8000/api/v1/directory/meta' for u, _ in srv.calls))
        self.assertTrue(any(u == 'http://127.0.0.1:8000/api/v1/students' for u, _ in srv.calls))
        self.assertTrue(any(u == 'http://127.0.0.1:8000/api/v1/rooms' for u, _ in srv.calls))

    def test_api_key_header_and_never_leaked(self):
        srv = _MockEduprintServer()
        with patch('core.eduprint_client.urllib.request.urlopen', side_effect=srv.urlopen):
            status = self.client_api.sync(force=True)
            self.assertTrue(status['ok'])
            for _, hdrs in srv.calls:
                self.assertEqual(hdrs.get('x-api-key'), TEST_API_KEY)

            self.assertNotIn(TEST_API_KEY, json.dumps(status, ensure_ascii=False))
            self.assertTrue(self.cache_file.exists())
            cache_text = self.cache_file.read_text(encoding='utf-8')
            self.assertNotIn(TEST_API_KEY, cache_text)

            c = Client()
            c.force_login(self.teacher)
            resp_page = c.get(reverse('core:teacher_eduprint_import'))
            self.assertEqual(resp_page.status_code, 200)
            self.assertNotIn(TEST_API_KEY, resp_page.content.decode('utf-8'))

            resp_status = c.get(reverse('core:api_eduprint_status'))
            self.assertEqual(resp_status.status_code, 200)
            self.assertNotIn(TEST_API_KEY, resp_status.content.decode('utf-8'))

            resp_rooms = c.get(reverse('core:api_eduprint_rooms'))
            self.assertEqual(resp_rooms.status_code, 200)
            self.assertNotIn(TEST_API_KEY, resp_rooms.content.decode('utf-8'))

            resp_students = c.get(reverse('core:api_eduprint_students'))
            self.assertEqual(resp_students.status_code, 200)
            self.assertNotIn(TEST_API_KEY, resp_students.content.decode('utf-8'))

            resp_detail = c.get(reverse('core:api_eduprint_student_detail', args=['51001']))
            self.assertEqual(resp_detail.status_code, 200)
            self.assertNotIn(TEST_API_KEY, resp_detail.content.decode('utf-8'))

        # Verify error messages also sanitize any echoed key
        srv.error_status = 401
        srv.error_message = f'Bad key {TEST_API_KEY}'
        self.client_api.clear_memory_cache()
        self.cache_file.unlink(missing_ok=True)
        with patch('core.eduprint_client.urllib.request.urlopen', side_effect=srv.urlopen):
            err_res = self.client_api.sync(force=True)
        self.assertFalse(err_res['ok'])
        self.assertNotIn(TEST_API_KEY, json.dumps(err_res, ensure_ascii=False))

    def test_ttl_etag_304_and_version_refresh(self):
        srv = _MockEduprintServer(version='ver0001')
        with patch('core.eduprint_client.urllib.request.urlopen', side_effect=srv.urlopen):
            # 1) Initial sync fetches meta + students + rooms
            r1 = self.client_api.ensure_fresh_snapshot(force=False)
            self.assertTrue(r1['ok'])
            self.assertEqual(len(srv.calls), 3)

            # 2) Repeated call within TTL -> zero HTTP requests
            r2 = self.client_api.ensure_fresh_snapshot(force=False)
            self.assertEqual(r2['source'], 'memory_cache')
            self.assertEqual(len(srv.calls), 3)

            # 3) Simulate TTL expired, same version -> only /directory/meta called with If-None-Match -> 304
            self.client_api._meta_checked_at = 0.0
            srv.calls.clear()
            r3 = self.client_api.ensure_fresh_snapshot(force=False)
            self.assertTrue(r3['ok'])
            self.assertTrue(r3['not_modified'])
            self.assertEqual(len(srv.calls), 1)
            self.assertIn('/api/v1/directory/meta', srv.calls[0][0])
            self.assertEqual(srv.calls[0][1].get('if-none-match'), 'W/"meta:ver0001"')

            # 4) Version changed -> fetches meta + students + rooms with previous ETags
            srv.set_version('ver0002')
            self.client_api._meta_checked_at = 0.0
            srv.calls.clear()
            r4 = self.client_api.ensure_fresh_snapshot(force=False)
            self.assertTrue(r4['ok'])
            self.assertEqual(r4['data_version'], 'ver0002')
            self.assertEqual(len(srv.calls), 3)
            self.assertEqual(srv.calls[1][1].get('if-none-match'), 'W/"students:ver0001"')
            self.assertEqual(srv.calls[2][1].get('if-none-match'), 'W/"rooms:ver0001"')

            # 5) Single student lookup twice uses ETag -> 304 Not Modified on second call
            srv.calls.clear()
            d1 = self.client_api.get_student_by_id('51001')
            self.assertTrue(d1['ok'])
            self.assertEqual(d1['source'], 'online')
            d2 = self.client_api.get_student_by_id('51001')
            self.assertTrue(d2['ok'])
            self.assertEqual(d2['source'], 'not_modified')
            self.assertEqual(srv.calls[1][1].get('if-none-match'), 'W/"stu:51001:ver0002"')

    def test_disk_offline_fallback_after_restart(self):
        srv = _MockEduprintServer(version='offlineV1')
        with patch('core.eduprint_client.urllib.request.urlopen', side_effect=srv.urlopen):
            res = self.client_api.sync(force=True)
            self.assertTrue(res['ok'])
        self.assertTrue(self.cache_file.exists())

        # Simulate server restart + EDUPRINT maintenance outage
        self.client_api.clear_memory_cache()
        srv.down = True

        with patch('core.eduprint_client.urllib.request.urlopen', side_effect=srv.urlopen):
            c = Client()
            c.force_login(self.teacher)

            rooms_resp = c.get(reverse('core:api_eduprint_rooms'))
            self.assertEqual(rooms_resp.status_code, 200)
            rooms_data = rooms_resp.json()
            self.assertTrue(rooms_data['ok'])
            self.assertTrue(rooms_data['status']['is_offline_fallback'])
            self.assertEqual(rooms_data['count'], 3)

            search_resp = c.get(reverse('core:api_eduprint_students'), {'q': 'สมชาย'})
            self.assertEqual(search_resp.status_code, 200)
            s_data = search_resp.json()
            self.assertTrue(s_data['ok'])
            self.assertTrue(s_data['status']['is_offline_fallback'])
            self.assertEqual(s_data['total'], 1)
            self.assertEqual(s_data['items'][0]['student_id'], '51001')

            detail_resp = c.get(reverse('core:api_eduprint_student_detail', args=['61001']))
            self.assertEqual(detail_resp.status_code, 200)
            d_data = detail_resp.json()
            self.assertTrue(d_data['ok'])
            self.assertTrue(d_data['is_offline_fallback'])
            self.assertEqual(d_data['item']['level'], 'ม.1')

            # Importing selected rooms still works while offline using cached snapshot
            imp_resp = c.post(reverse('core:teacher_eduprint_import'), {
                'year': '2569',
                'action': 'import_rooms',
                'selected_rooms': ['ม.1|1'],
            }, follow=True)
            self.assertEqual(imp_resp.status_code, 200)
            self.assertTrue(User.objects.filter(academic_year='2569', student_id='61001').exists())

    def test_multi_level_import_preview_preserve_group_and_past_year(self):
        srv = _MockEduprintServer()
        # Pre-existing student with custom group_name
        room01, _ = Classroom.objects.get_or_create(code='01', defaults={'name': 'ม.4/1', 'grade_level': '4'})
        User.objects.create_user(
            username='s51001',
            password='pw',
            role=User.ROLE_STUDENT,
            student_id='51001',
            academic_year='2569',
            first_name='สมชาย',
            last_name='เก่า',
            classroom=room01,
            room_code='01',
            class_number=1,
            group_name='กลุ่มพิเศษ-X',
        )

        with patch('core.eduprint_client.urllib.request.urlopen', side_effect=srv.urlopen):
            # Seed local cache first via explicit update_roster (since normal page/preview never contacts EDUPRINT)
            self.client_api.sync(force=True)
            c = Client()
            c.force_login(self.teacher)

            # Preview ม.4/1 + ม.1/1 + ม.5/2
            resp_prev = c.post(reverse('core:teacher_eduprint_import'), {
                'year': '2569',
                'action': 'preview_rooms',
                'selected_rooms': ['ม.4|1', 'ม.1|1', 'ม.5|2'],
            })
            self.assertEqual(resp_prev.status_code, 200)
            self.assertContains(resp_prev, 'ตรวจสอบรายชื่อก่อนนำเข้าจริง (4 คน')

            # Confirm import
            resp_conf = c.post(reverse('core:teacher_eduprint_import'), {
                'year': '2569',
                'action': 'confirm_import',
            }, follow=True)
            self.assertEqual(resp_conf.status_code, 200)

            # Verify non-colliding Classroom codes
            self.assertTrue(Classroom.objects.filter(code='01', name='ม.4/1').exists())
            self.assertTrue(Classroom.objects.filter(code='1-01', name='ม.1/1').exists())
            self.assertTrue(Classroom.objects.filter(code='5-02', name='ม.5/2').exists())

            st_41 = User.objects.get(academic_year='2569', student_id='51001')
            self.assertEqual(st_41.last_name, 'ใจดี')
            self.assertEqual(st_41.group_name, 'กลุ่มพิเศษ-X')

            st_11 = User.objects.get(academic_year='2569', student_id='61001')
            self.assertEqual(st_11.room_code, '1-01')
            self.assertEqual(st_11.room_display, 'ม.1/1')

            st_52 = User.objects.get(academic_year='2569', student_id='41002')
            self.assertEqual(st_52.room_code, '5-02')
            self.assertEqual(st_52.room_display, 'ม.5/2')

            # Single student import into past year -> is_active must be False
            resp_single = c.post(reverse('core:teacher_eduprint_import'), {
                'year': '2568',
                'action': 'import_single',
                'student_id': '51002',
            }, follow=True)
            self.assertEqual(resp_single.status_code, 200)
            st_past = User.objects.get(academic_year='2568', student_id='51002')
            self.assertFalse(st_past.is_active)

    def test_access_control(self):
        anon = Client()
        self.assertEqual(anon.get(reverse('core:teacher_eduprint_import')).status_code, 302)
        self.assertEqual(anon.get(reverse('core:api_eduprint_status')).status_code, 401)
        self.assertEqual(anon.post(reverse('core:api_eduprint_sync')).status_code, 401)
        self.assertEqual(anon.get(reverse('core:api_eduprint_rooms')).status_code, 401)
        self.assertEqual(anon.get(reverse('core:api_eduprint_students')).status_code, 401)
        self.assertEqual(anon.get(reverse('core:api_eduprint_student_detail', args=['51001'])).status_code, 401)

        stu_c = Client()
        stu_c.force_login(self.student)
        self.assertEqual(stu_c.get(reverse('core:teacher_eduprint_import')).status_code, 302)
        self.assertEqual(stu_c.get(reverse('core:api_eduprint_status')).status_code, 403)
        self.assertEqual(stu_c.post(reverse('core:api_eduprint_sync')).status_code, 403)
        self.assertEqual(stu_c.get(reverse('core:api_eduprint_rooms')).status_code, 403)
        self.assertEqual(stu_c.get(reverse('core:api_eduprint_students')).status_code, 403)
        self.assertEqual(stu_c.get(reverse('core:api_eduprint_student_detail', args=['51001'])).status_code, 403)

    def test_admin_settings_eduprint_env_management_and_masking(self):
        # Seed temp .env with unrelated comment and setting
        self.env_file.write_text(
            '# Custom Comment\n'
            'UNRELATED_VAR=keep_me\n'
            f'EDUPRINT_API_BASE_URL=http://127.0.0.1:8000/api/v1\n'
            f'EDUPRINT_API_KEY={TEST_API_KEY}\n',
            encoding='utf-8',
        )
        self.assertEqual(mask_api_key(TEST_API_KEY), 'edp_testclient_••••••••')
        self.assertEqual(mask_api_key(''), '')

        # Teacher and student cannot access admin settings page
        tc = Client()
        tc.force_login(self.teacher)
        self.assertEqual(tc.get(reverse('core:admin_oauth_settings')).status_code, 302)
        sc = Client()
        sc.force_login(self.student)
        self.assertEqual(sc.get(reverse('core:admin_oauth_settings')).status_code, 302)

        # Admin sees masked key and NEVER sees raw key
        ac = Client()
        ac.force_login(self.admin)
        resp = ac.get(reverse('core:admin_oauth_settings'))
        self.assertEqual(resp.status_code, 200)
        html_body = resp.content.decode('utf-8')
        self.assertIn('edp_testclient_••••••••', html_body)
        self.assertNotIn(TEST_API_KEY, html_body)

        # Admin shortcut visible on eduprint import page, hidden for teacher
        self.assertContains(ac.get(reverse('core:teacher_eduprint_import')), 'ตั้งค่า API Key')
        self.assertNotContains(tc.get(reverse('core:teacher_eduprint_import')), 'ตั้งค่า API Key')

        # Save with blank key -> preserves existing key & unrelated lines, updates URL + TTL live
        resp_keep = ac.post(reverse('core:admin_oauth_settings'), {
            'action': 'save_eduprint_api',
            'eduprint_api_base_url': 'https://eduprint.debsirin.ac.th/api/v1/',
            'eduprint_api_key_new': '',
            'eduprint_meta_ttl_seconds': '600',
            'eduprint_api_timeout_seconds': '15',
        })
        self.assertEqual(resp_keep.status_code, 302)
        env_txt = self.env_file.read_text(encoding='utf-8')
        self.assertIn('# Custom Comment', env_txt)
        self.assertIn('UNRELATED_VAR=keep_me', env_txt)
        self.assertIn('EDUPRINT_API_BASE_URL=https://eduprint.debsirin.ac.th/api/v1', env_txt)
        self.assertIn(f'EDUPRINT_API_KEY={TEST_API_KEY}', env_txt)
        self.assertIn('EDUPRINT_META_TTL_SECONDS=600', env_txt)
        self.assertIn('EDUPRINT_API_TIMEOUT_SECONDS=15', env_txt)
        self.assertEqual(django_settings.EDUPRINT_META_TTL_SECONDS, 600)

        # Reject invalid URL scheme and newline injection without altering .env
        before_bad = self.env_file.read_text(encoding='utf-8')
        resp_bad_url = ac.post(reverse('core:admin_oauth_settings'), {
            'action': 'save_eduprint_api',
            'eduprint_api_base_url': 'ftp://evil.example/api/v1',
            'eduprint_api_key_new': '',
            'eduprint_meta_ttl_seconds': '300',
            'eduprint_api_timeout_seconds': '10',
        }, follow=True)
        self.assertContains(resp_bad_url, 'ต้องขึ้นต้นด้วย http:// หรือ https://')
        self.assertEqual(self.env_file.read_text(encoding='utf-8'), before_bad)

        resp_bad_key = ac.post(reverse('core:admin_oauth_settings'), {
            'action': 'save_eduprint_api',
            'eduprint_api_base_url': 'http://127.0.0.1:8000/api/v1',
            'eduprint_api_key_new': 'edp_evil_abc\nINJECTED=1',
            'eduprint_meta_ttl_seconds': '300',
            'eduprint_api_timeout_seconds': '10',
        }, follow=True)
        self.assertContains(resp_bad_key, 'อักขระขึ้นบรรทัดใหม่')
        self.assertEqual(self.env_file.read_text(encoding='utf-8'), before_bad)

        # Rotate key + test live sync -> sends rotated key immediately without restart
        new_key = 'edp_comsc4_ROTATED_KEY_XYZ123'
        srv = _MockEduprintServer()
        with patch('core.eduprint_client.urllib.request.urlopen', side_effect=srv.urlopen):
            resp_test = ac.post(reverse('core:admin_oauth_settings'), {
                'action': 'test_eduprint_api',
                'eduprint_api_base_url': 'http://127.0.0.1:8000/api/v1',
                'eduprint_api_key_new': new_key,
                'eduprint_meta_ttl_seconds': '300',
                'eduprint_api_timeout_seconds': '10',
            }, follow=True)
        self.assertEqual(resp_test.status_code, 200)
        self.assertContains(resp_test, 'เชื่อมต่อและซิงก์ EDUPRINT สำเร็จ')
        self.assertNotIn(new_key, resp_test.content.decode('utf-8'))
        self.assertTrue(len(srv.calls) >= 1)
        self.assertEqual(srv.calls[0][1].get('x-api-key'), new_key)
        self.assertIn(f'EDUPRINT_API_KEY={new_key}', self.env_file.read_text(encoding='utf-8'))

        # Clear key action removes key from .env and settings
        resp_clear = ac.post(reverse('core:admin_oauth_settings'), {
            'action': 'clear_eduprint_key',
            'eduprint_api_base_url': 'http://127.0.0.1:8000/api/v1',
            'eduprint_meta_ttl_seconds': '300',
            'eduprint_api_timeout_seconds': '10',
        }, follow=True)
        self.assertContains(resp_clear, 'ล้างค่า EDUPRINT_API_KEY')
        self.assertIn('EDUPRINT_API_KEY=\n', self.env_file.read_text(encoding='utf-8'))
        self.assertEqual(django_settings.EDUPRINT_API_KEY, '')

    def test_no_network_until_update_button_and_full_roster_diff(self):
        srv = _MockEduprintServer(version='diffV1')
        with patch('core.eduprint_client.urllib.request.urlopen', side_effect=srv.urlopen):
            self.assertTrue(self.client_api.sync(force=True)['ok'])

        # Simulate server restart + clear call log
        self.client_api.clear_memory_cache()
        srv.calls.clear()

        c = Client()
        c.force_login(self.teacher)
        with patch('core.eduprint_client.urllib.request.urlopen', side_effect=srv.urlopen):
            # Normal GET, preview, import, cache_only search & detail MUST make ZERO HTTP requests
            r_get = c.get(reverse('core:teacher_eduprint_import'))
            self.assertEqual(r_get.status_code, 200)
            self.assertContains(r_get, 'Update รายชื่อจาก EDUPRINT')
            self.assertContains(r_get, 'ep-room-card')
            self.assertContains(r_get, 'epQuickLevel')

            r_prev = c.post(reverse('core:teacher_eduprint_import'), {
                'year': '2569',
                'action': 'preview_rooms',
                'selected_rooms': ['ม.4|1', 'ม.1|1', 'ม.5|2'],
            })
            self.assertEqual(r_prev.status_code, 200)

            r_imp = c.post(reverse('core:teacher_eduprint_import'), {
                'year': '2569',
                'action': 'confirm_import',
            }, follow=True)
            self.assertEqual(r_imp.status_code, 200)

            r_search = c.get(reverse('core:api_eduprint_students'), {'q': 'สมชาย', 'cache_only': '1'})
            self.assertEqual(r_search.status_code, 200)
            self.assertTrue(r_search.json()['ok'])

            r_detail = c.get(reverse('core:api_eduprint_student_detail', args=['51001']), {'cache_only': '1'})
            self.assertEqual(r_detail.status_code, 200)
            self.assertEqual(r_detail.json()['source'], 'local_cache')

            self.assertEqual(len(srv.calls), 0)

        # Customize 51001 score & group, and add an extra active student 51088 missing from EDUPRINT
        st_51001 = User.objects.get(academic_year='2569', student_id='51001')
        st_51001.group_name = 'กลุ่มพิเศษ-KEEP'
        st_51001.total_score = 42.5
        st_51001.save()
        room01 = Classroom.objects.get(code='01')
        User.objects.create_user(
            username='s51088',
            password='pw',
            role=User.ROLE_STUDENT,
            student_id='51088',
            academic_year='2569',
            first_name='สมหมาย',
            last_name='ย้ายออก',
            classroom=room01,
            room_code='01',
            class_number=5,
            is_active=True,
        )

        # Mutate EDUPRINT to produce all 5 change categories simultaneously
        srv.set_version('diffV2')
        for s in srv.students:
            if s['student_id'] == '51001':
                s['level'] = 'ม.5'
                s['room'] = '2'
                s['no'] = '9'
            elif s['student_id'] == '51002':
                s['no'] = '4'
            elif s['student_id'] == '61001':
                s['last_name'] = 'เก่งมาก'
                s['full_name'] = 'เด็กชายก้อง เก่งมาก'
        srv.students.append({
            'student_id': '51099',
            'first_name': 'นายมาใหม่',
            'last_name': 'เข้ากลางเทอม',
            'full_name': 'นายมาใหม่ เข้ากลางเทอม',
            'level': 'ม.4',
            'room': '1',
            'no': '10',
            'elective': 'คอมพิวเตอร์',
            'advisors': ['ครูเอ'],
        })

        # Click Update button -> contacts EDUPRINT and shows all 5 change sections
        with patch('core.eduprint_client.urllib.request.urlopen', side_effect=srv.urlopen):
            r_upd = c.post(reverse('core:teacher_eduprint_import'), {
                'year': '2569',
                'action': 'update_roster',
            })
        self.assertEqual(r_upd.status_code, 200)
        self.assertGreater(len(srv.calls), 0)
        self.assertContains(r_upd, 'ย้ายห้อง (1 คน)')
        self.assertContains(r_upd, 'เปลี่ยนเลขที่ (1 คน)')
        self.assertContains(r_upd, 'เปลี่ยนคำนำหน้า / ชื่อ-นามสกุล (1 คน)')
        self.assertContains(r_upd, 'นักเรียนเข้าใหม่ในห้องที่นำเข้าแล้ว (1 คน)')
        self.assertContains(r_upd, 'ไม่พบใน EDUPRINT แล้ว')
        self.assertContains(r_upd, '51001')
        self.assertContains(r_upd, '51002')
        self.assertContains(r_upd, '61001')
        self.assertContains(r_upd, '51099')
        self.assertContains(r_upd, '51088')

        # Apply all updates + deactivate missing student (does NOT delete history)
        r_apply = c.post(reverse('core:teacher_eduprint_import'), {
            'year': '2569',
            'action': 'apply_diff',
            'apply_update_sids': ['51001', '51002', '61001', '51099'],
            'deactivate_missing_sids': ['51088'],
        }, follow=True)
        self.assertEqual(r_apply.status_code, 200)

        st_51001.refresh_from_db()
        self.assertEqual(st_51001.room_code, '5-02')
        self.assertEqual(st_51001.class_number, 9)
        self.assertEqual(st_51001.group_name, 'กลุ่มพิเศษ-KEEP')
        self.assertEqual(st_51001.total_score, 42.5)

        st_51002 = User.objects.get(academic_year='2569', student_id='51002')
        self.assertEqual(st_51002.class_number, 4)

        st_61001 = User.objects.get(academic_year='2569', student_id='61001')
        self.assertEqual(st_61001.last_name, 'เก่งมาก')

        self.assertTrue(User.objects.filter(academic_year='2569', student_id='51099', room_code='01').exists())

        st_51088 = User.objects.get(academic_year='2569', student_id='51088')
        self.assertFalse(st_51088.is_active)

        # Update again after deactivating fixture student 99999 (which is not in mock EDUPRINT) -> reports zero changes
        self.student.is_active = False
        self.student.save(update_fields=['is_active'])
        srv.calls.clear()
        with patch('core.eduprint_client.urllib.request.urlopen', side_effect=srv.urlopen):
            r_clean = c.post(reverse('core:teacher_eduprint_import'), {
                'year': '2569',
                'action': 'update_roster',
            })
        self.assertContains(r_clean, 'ไม่พบการเปลี่ยนแปลงใดๆ')


class SystemAuditRemediationTests(TestCase):
    """ทดสอบผลการปรับปรุงความปลอดภัย ประสิทธิภาพ และ multi-grade จากการตรวจสอบระบบ"""

    def setUp(self):
        from django.core.cache import cache
        cache.clear()
        self.tmpdir = tempfile.mkdtemp(prefix='audit_test_')

    def tearDown(self):
        from django.core.cache import cache
        cache.clear()
        shutil.rmtree(self.tmpdir, ignore_errors=True)
        super().tearDown()

    def test_seed_keeps_initial_1234_but_does_not_overwrite_user_changes(self):
        from .services import seed_initial_comsc4_data
        seed_initial_comsc4_data()

        adm = User.objects.get(username='admin')
        tch = User.objects.get(username='teacher')
        demo = User.objects.get(student_id='99999')
        self.assertTrue(adm.check_password('1234'))
        self.assertTrue(tch.check_password('1234'))
        self.assertTrue(demo.check_password('1234'))

        # Simulate user changing passwords and disabling login / demo account
        adm.set_password('NewAdm#2026')
        adm.allow_password_login = False
        adm.save()
        tch.allow_password_login = False
        tch.save()
        demo.set_password('NewDemo#2026')
        demo.allow_password_login = False
        demo.is_active = False
        demo.save()

        # Re-run seeder (like container restart) -> MUST NOT revert any changes
        seed_initial_comsc4_data()
        adm.refresh_from_db()
        tch.refresh_from_db()
        demo.refresh_from_db()
        self.assertTrue(adm.check_password('NewAdm#2026'))
        self.assertFalse(adm.allow_password_login)
        self.assertFalse(tch.allow_password_login)
        self.assertTrue(demo.check_password('NewDemo#2026'))
        self.assertFalse(demo.allow_password_login)
        self.assertFalse(demo.is_active)

    def test_login_rate_limiting_returns_429(self):
        User.objects.create_user(username='rl_admin', password='correct', role=User.ROLE_ADMIN)
        c = Client()
        for _ in range(8):
            r = c.post(reverse('core:login'), {'login_mode': 'staff', 'username': 'rl_admin', 'password': 'wrong'})
            self.assertEqual(r.status_code, 200)
        r_blocked = c.post(reverse('core:login'), {'login_mode': 'staff', 'username': 'rl_admin', 'password': 'correct'})
        self.assertEqual(r_blocked.status_code, 429)

    def test_dangerous_upload_blocked_and_safe_media_serve_headers(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        from django.test import RequestFactory
        from .models import LearningActivity, ScorePeriod
        from .view_helpers import is_dangerous_upload_filename, safe_media_serve

        for bad in ('evil.html', 'xss.svg', 'run.js', 'shell.sh', 'bad.HTM '):
            self.assertTrue(is_dangerous_upload_filename(bad)[0], bad)
        for ok in ('report.pdf', 'photo.png', 'main.py', 'data.xlsx'):
            self.assertFalse(is_dangerous_upload_filename(ok)[0], ok)

        AcademicYear.objects.get_or_create(year='2569', defaults={'is_current': True})
        period = ScorePeriod.objects.create(name='ช่วง 1', academic_year='2569', semester='2', order_no=1, max_score=10)
        act = LearningActivity.objects.create(
            title='งานทั่วไปไม่จำกัดนามสกุล',
            academic_year='2569',
            semester='2',
            score_period=period,
            max_score=5,
            allowed_file_extensions='',
            is_active=True,
        )
        stu = User.objects.create_user(
            username='s88881', password='pw', role=User.ROLE_STUDENT,
            student_id='88881', academic_year='2569', room_code='01',
        )
        cs = Client()
        cs.force_login(stu)
        r_bad = cs.post(reverse('core:student_activities'), {
            'action': 'submit_work',
            'activity_id': act.id,
            'work_title': 'XSS',
            'work_file': SimpleUploadedFile('xss.svg', b'<svg onload=alert(1)>', content_type='image/svg+xml'),
        }, follow=True)
        self.assertContains(r_bad, 'ไม่อนุญาตให้อัปโหลดไฟล์ประเภท .svg')

        # Test safe_media_serve response headers
        media_dir = Path(self.tmpdir) / 'media'
        media_dir.mkdir()
        (media_dir / 'note.html').write_text('<script>alert(1)</script>', encoding='utf-8')
        (media_dir / 'doc.pdf').write_bytes(b'%PDF-1.4\n')
        rf = RequestFactory()
        resp_html = safe_media_serve(rf.get('/media/note.html'), 'note.html', document_root=media_dir)
        self.assertEqual(resp_html['X-Content-Type-Options'], 'nosniff')
        self.assertIn('sandbox', resp_html['Content-Security-Policy'])
        self.assertIn('attachment', resp_html['Content-Disposition'])
        resp_html.close()

        resp_pdf = safe_media_serve(rf.get('/media/doc.pdf'), 'doc.pdf', document_root=media_dir)
        self.assertEqual(resp_pdf['X-Content-Type-Options'], 'nosniff')
        self.assertNotIn('attachment', resp_pdf.get('Content-Disposition', ''))
        resp_pdf.close()

    def test_admin_oauth_settings_masks_secrets_and_preserves_on_blank(self):
        adm = User.objects.create_user(username='sec_admin', password='pw', role=User.ROLE_ADMIN)
        s = SystemSetting.get()
        s.google_client_secret = 'GOCSPX_HIDDEN_SECRET'
        s.gemini_api_key = 'AIza_HIDDEN_GEMINI'
        s.claude_api_key = 'sk-ant-HIDDEN_CLAUDE'
        s.gdrive_service_account_json = '{"private_key":"HIDDEN_SA_KEY"}'
        s.save()

        c = Client()
        c.force_login(adm)
        r_get = c.get(reverse('core:admin_oauth_settings'))
        self.assertEqual(r_get.status_code, 200)
        body = r_get.content.decode('utf-8')
        for secret in ('GOCSPX_HIDDEN_SECRET', 'AIza_HIDDEN_GEMINI', 'sk-ant-HIDDEN_CLAUDE', 'HIDDEN_SA_KEY'):
            self.assertNotIn(secret, body)

        # Save with blank secret inputs -> preserves all existing secrets
        c.post(reverse('core:admin_oauth_settings'), {
            'action': 'save_all',
            'allowed_oauth_domain': 'debsirin.ac.th',
            'google_client_secret': '',
            'gemini_api_key': '',
            'claude_api_key': '',
            'gdrive_service_account_json': '',
        })
        s = SystemSetting.get()
        self.assertEqual(s.google_client_secret, 'GOCSPX_HIDDEN_SECRET')
        self.assertEqual(s.gemini_api_key, 'AIza_HIDDEN_GEMINI')
        self.assertEqual(s.claude_api_key, 'sk-ant-HIDDEN_CLAUDE')
        self.assertEqual(s.gdrive_service_account_json, '{"private_key":"HIDDEN_SA_KEY"}')

        # Explicit clear checkbox removes secret
        c.post(reverse('core:admin_oauth_settings'), {
            'action': 'save_all',
            'clear_gemini_api_key': '1',
        })
        self.assertEqual(SystemSetting.get().gemini_api_key, '')

    def test_system_setting_cache_and_multigrade_room_defaults(self):
        from .services import get_bingo_room_label

        _ = SystemSetting.get()
        with self.assertNumQueries(0):
            cached = SystemSetting.get()
            self.assertIsNotNone(cached)

        cached.site_title = 'UPDATED TITLE'
        cached.save()
        with self.assertNumQueries(0):
            self.assertEqual(SystemSetting.get().site_title, 'UPDATED TITLE')

        self.assertEqual(get_bingo_room_label('5-02'), 'ม.5/2')

        # Multi-grade room default when room '01' has no students
        AcademicYear.objects.get_or_create(year='2569', defaults={'is_current': True})
        r101 = Classroom.objects.create(code='1-01', name='ม.1/1', grade_level='1')
        User.objects.create_user(
            username='s77771', password='pw', role=User.ROLE_STUDENT,
            student_id='77771', academic_year='2569', classroom=r101, room_code='1-01',
            first_name='ก้อง', last_name='ม.1',
        )
        t = User.objects.create_user(username='mg_teacher', password='pw', role=User.ROLE_TEACHER)
        ct = Client()
        ct.force_login(t)
        r_stu = ct.get(reverse('core:teacher_students'))
        self.assertEqual(r_stu.status_code, 200)
        self.assertContains(r_stu, '77771')
