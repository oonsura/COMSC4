"""
Server-to-Server Client สำหรับเชื่อมต่อศูนย์กลางข้อมูล EDUPRINT Directory API (/api/v1)
- อ่านค่า EDUPRINT_API_BASE_URL และ EDUPRINT_API_KEY จาก Django settings (.env) เท่านั้น
- ห้ามเรียกจากฝั่ง Browser และห้ามเก็บ API Key ลงฐานข้อมูล แคช หรือส่งกลับไปฝั่ง Client
- รองรับ:
  1) GET /api/v1/directory/meta (เช็ก data_version ตาม TTL 5-10 นาที)
  2) GET /api/v1/students
  3) GET /api/v1/students/{student_id}
  4) GET /api/v1/rooms
- รองรับ ETag / If-None-Match (304 Not Modified)
- บันทึกแคชสำรองลงไฟล์ในเครื่อง (eduprint_cache.json) แบบ Atomic Write เพื่อใช้งาน Offline Fallback
"""
import json
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from django.conf import settings
from django.utils import timezone


class EduprintAPIError(Exception):
    """ข้อผิดพลาดจากการเชื่อมต่อ EDUPRINT Directory API (ไม่มี API Key ปะปนในข้อความ)"""

    def __init__(self, message, status_code=0):
        super().__init__(str(message))
        self.message = str(message)
        self.status_code = int(status_code or 0)


def _format_level(raw):
    s = str(raw or '').strip()
    if not s:
        return ''
    if s.isdigit():
        return f'ม.{s}'
    if s.startswith('ม.'):
        return s
    return s


def _natural_level_key(level):
    m = re.search(r'\d+', str(level or ''))
    return (int(m.group(0)), str(level or '')) if m else (999999, str(level or ''))


def _natural_room_key(room):
    s = str(room or '').strip()
    return (int(s), s) if s.isdigit() else (999999, s)


def _student_sort_key(item):
    no_str = str(item.get('no') or '').strip()
    no_num = int(no_str) if no_str.isdigit() else 999999
    return (
        _natural_level_key(item.get('level') or ''),
        _natural_room_key(item.get('room') or ''),
        no_num,
        str(item.get('student_id') or ''),
    )


def _normalize_api_root(base_url):
    raw = str(base_url or '').strip().rstrip('/')
    if not raw:
        return ''
    parsed = urllib.parse.urlparse(raw)
    if parsed.scheme not in ('http', 'https') or not parsed.netloc:
        return ''
    path = parsed.path.rstrip('/')
    if path.lower().endswith('/api/v1'):
        path = path[:-7].rstrip('/')
    return urllib.parse.urlunparse((parsed.scheme, parsed.netloc, path, '', '', '')).rstrip('/')


def _safe_base_url_host(base_url):
    raw = str(base_url or '').strip()
    if not raw:
        return ''
    parsed = urllib.parse.urlparse(raw)
    if parsed.scheme in ('http', 'https') and parsed.netloc:
        return f'{parsed.scheme}://{parsed.netloc}'
    return ''


def _sanitize_error_text(text, api_key=''):
    cleaned = str(text or '').strip()
    if api_key and api_key in cleaned:
        cleaned = cleaned.replace(api_key, '[REDACTED]')
    return cleaned


def _get_config():
    base_url = (getattr(settings, 'EDUPRINT_API_BASE_URL', '') or '').strip().rstrip('/')
    api_key = (getattr(settings, 'EDUPRINT_API_KEY', '') or '').strip()
    try:
        ttl_seconds = int(getattr(settings, 'EDUPRINT_META_TTL_SECONDS', 300) or 300)
    except (TypeError, ValueError):
        ttl_seconds = 300
    ttl_seconds = max(60, min(600, ttl_seconds))
    try:
        timeout_seconds = float(getattr(settings, 'EDUPRINT_API_TIMEOUT_SECONDS', 10.0) or 10.0)
    except (TypeError, ValueError):
        timeout_seconds = 10.0
    timeout_seconds = max(2.0, timeout_seconds)
    cache_file_cfg = getattr(settings, 'EDUPRINT_CACHE_FILE', None)
    if cache_file_cfg:
        cache_file = Path(cache_file_cfg)
    else:
        cache_file = Path(settings.BASE_DIR) / 'eduprint_cache.json'
    return {
        'base_url': base_url,
        'api_root': _normalize_api_root(base_url),
        'api_key': api_key,
        'ttl_seconds': ttl_seconds,
        'timeout_seconds': timeout_seconds,
        'cache_file': cache_file,
    }


def _normalize_student_item(raw):
    if not isinstance(raw, dict):
        return None
    sid = str(raw.get('student_id') or '').strip()
    fn = str(raw.get('first_name') or '').strip()
    ln = str(raw.get('last_name') or '').strip()
    full_name = str(raw.get('full_name') or f'{fn} {ln}').strip()
    level = _format_level(raw.get('level') or '')
    room = str(raw.get('room') or '').strip()
    no = str(raw.get('no') or '').strip()
    elective = str(raw.get('elective') or '').strip()
    advisors_raw = raw.get('advisors') or []
    advisors = [str(a).strip() for a in advisors_raw if str(a).strip()] if isinstance(advisors_raw, list) else []
    return {
        'student_id': sid,
        'first_name': fn,
        'last_name': ln,
        'full_name': full_name,
        'level': level,
        'room': room,
        'no': no,
        'elective': elective,
        'advisors': advisors,
    }


def _normalize_room_item(raw):
    if not isinstance(raw, dict):
        return None
    level = _format_level(raw.get('level') or '')
    room = str(raw.get('room') or '').strip()
    advisors_raw = raw.get('advisors') or []
    advisors = [str(a).strip() for a in advisors_raw if str(a).strip()] if isinstance(advisors_raw, list) else []
    return {
        'level': level,
        'room': room,
        'short_label': str(raw.get('short_label') or '').strip(),
        'program_name': str(raw.get('program_name') or '').strip(),
        'advisors': advisors,
        'data_date': str(raw.get('data_date') or '').strip(),
    }


class EduprintDirectoryClient:
    """Thread-safe Server-to-Server Client พร้อม In-Memory Cache + ETag + Disk Offline Fallback"""

    def __init__(self):
        self._lock = threading.RLock()
        self._reset_state_locked()

    def _reset_state_locked(self):
        self._loaded_from_disk = False
        self._meta = {}
        self._meta_etag = ''
        self._meta_checked_at = 0.0
        self._students = []
        self._students_by_id = {}
        self._students_etag = ''
        self._students_data_version = ''
        self._student_item_etags = {}
        self._rooms = []
        self._rooms_etag = ''
        self._rooms_data_version = ''
        self._last_sync_at = ''
        self._last_source = 'unconfigured'
        self._last_error = ''

    def clear_memory_cache(self):
        """ล้างแคชในหน่วยความจำ (ใช้ในการทดสอบจำลองการรีสตาร์ตเซิร์ฟเวอร์)"""
        with self._lock:
            self._reset_state_locked()

    def is_configured(self):
        cfg = _get_config()
        return bool(cfg['api_root'] and cfg['api_key'])

    def _has_cached_data_locked(self):
        return bool(self._students or self._rooms or self._meta)

    def _rebuild_student_index_locked(self):
        idx = {}
        for item in self._students:
            sid = item.get('student_id') or ''
            if sid and sid not in idx:
                idx[sid] = item
        self._students_by_id = idx

    def _build_room_meta_map_locked(self):
        rm_map = {}
        for r in self._rooms:
            key = (_format_level(r.get('level') or ''), str(r.get('room') or '').strip())
            if key[0] and key[1]:
                rm_map[key] = r
        return rm_map

    def _load_disk_cache_locked(self):
        if self._loaded_from_disk:
            return
        self._loaded_from_disk = True
        cfg = _get_config()
        cache_file = cfg['cache_file']
        if not cache_file.exists():
            return
        try:
            raw_text = cache_file.read_text(encoding='utf-8')
            data = json.loads(raw_text)
        except Exception:
            return
        if not isinstance(data, dict):
            return
        if isinstance(data.get('meta'), dict):
            self._meta = data['meta']
        self._meta_etag = str(data.get('meta_etag') or '')
        students = []
        for s in data.get('students') or []:
            norm = _normalize_student_item(s)
            if norm:
                students.append(norm)
        self._students = students
        self._rebuild_student_index_locked()
        self._students_etag = str(data.get('students_etag') or '')
        self._students_data_version = str(data.get('students_data_version') or '')
        rooms = []
        for r in data.get('rooms') or []:
            norm = _normalize_room_item(r)
            if norm:
                rooms.append(norm)
        self._rooms = rooms
        self._rooms_etag = str(data.get('rooms_etag') or '')
        self._rooms_data_version = str(data.get('rooms_data_version') or '')
        self._last_sync_at = str(data.get('last_sync_at') or '')
        if self._has_cached_data_locked() and self._last_source == 'unconfigured':
            self._last_source = 'offline_cache'

    def _save_disk_cache_locked(self):
        cfg = _get_config()
        cache_file = cfg['cache_file']
        payload = {
            'schema_version': 1,
            'saved_at': timezone.now().isoformat(timespec='seconds'),
            'last_sync_at': self._last_sync_at,
            'meta': self._meta,
            'meta_etag': self._meta_etag,
            'students_etag': self._students_etag,
            'students_data_version': self._students_data_version,
            'students': self._students,
            'rooms_etag': self._rooms_etag,
            'rooms_data_version': self._rooms_data_version,
            'rooms': self._rooms,
        }
        try:
            cache_file.parent.mkdir(parents=True, exist_ok=True)
            tmp_path = cache_file.with_suffix(cache_file.suffix + '.tmp')
            tmp_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding='utf-8')
            os.replace(tmp_path, cache_file)
        except Exception:
            pass

    def _build_url(self, api_root, path, params=None):
        clean_path = '/' + str(path or '').lstrip('/')
        url = f'{api_root}{clean_path}'
        if params:
            filtered = {k: str(v) for k, v in params.items() if v is not None and str(v) != ''}
            if filtered:
                url = f'{url}?{urllib.parse.urlencode(filtered)}'
        return url

    def _http_get_json(self, path, params=None, etag=None):
        cfg = _get_config()
        if not cfg['api_root'] or not cfg['api_key']:
            raise EduprintAPIError(
                'ยังไม่ได้ตั้งค่า EDUPRINT_API_BASE_URL และ EDUPRINT_API_KEY ในไฟล์ .env',
                status_code=0,
            )
        url = self._build_url(cfg['api_root'], path, params=params)
        headers = {
            'X-API-Key': cfg['api_key'],
            'Accept': 'application/json',
            'User-Agent': 'COMSC4-Debsirin/1.0',
        }
        if etag:
            headers['If-None-Match'] = str(etag)

        req = urllib.request.Request(url, headers=headers, method='GET')
        try:
            with urllib.request.urlopen(req, timeout=cfg['timeout_seconds']) as resp:
                status = int(getattr(resp, 'status', None) or resp.getcode() or 200)
                resp_etag = (resp.headers.get('ETag') if resp.headers else None) or ''
                if status == 304:
                    return 304, None, (resp_etag or etag or '')
                raw = resp.read().decode('utf-8', errors='replace')
                try:
                    data = json.loads(raw)
                except ValueError:
                    raise EduprintAPIError('ข้อมูลตอบกลับจาก EDUPRINT API ไม่ใช่ JSON ที่ถูกต้อง', status_code=status)
                return status, data, resp_etag
        except urllib.error.HTTPError as exc:
            if exc.code == 304:
                resp_etag = (exc.headers.get('ETag') if exc.headers else None) or ''
                return 304, None, (resp_etag or etag or '')
            if exc.code == 404:
                return 404, None, ''
            detail = ''
            try:
                body = exc.read().decode('utf-8', errors='replace')
                parsed = json.loads(body)
                if isinstance(parsed, dict):
                    detail = str(parsed.get('message') or parsed.get('detail') or '').strip()
            except Exception:
                detail = ''
            detail = _sanitize_error_text(detail, cfg['api_key'])
            if exc.code == 401:
                msg = detail or 'API Key ไม่ถูกต้องหรือถูกปิดใช้งาน (HTTP 401)'
            elif exc.code == 403:
                msg = detail or 'API Key ไม่มีสิทธิ์เข้าถึงข้อมูลนี้ หรือ IP ไม่ได้รับอนุญาต (HTTP 403)'
            elif exc.code == 429:
                msg = detail or 'เรียกใช้งาน EDUPRINT API เกินอัตราที่กำหนด (HTTP 429)'
            else:
                msg = detail or f'EDUPRINT API ตอบกลับผิดพลาด (HTTP {exc.code})'
            raise EduprintAPIError(_sanitize_error_text(msg, cfg['api_key']), status_code=exc.code)
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            reason = getattr(exc, 'reason', exc)
            safe_reason = _sanitize_error_text(reason, cfg['api_key'])
            raise EduprintAPIError(f'ไม่สามารถเชื่อมต่อ EDUPRINT API ได้: {safe_reason}', status_code=0)

    def _build_status_locked(self, cfg=None, extra=None):
        if cfg is None:
            cfg = _get_config()
        meta = self._meta if isinstance(self._meta, dict) else {}
        data_version = (
            str(meta.get('data_version') or '')
            or self._students_data_version
            or self._rooms_data_version
        )
        academic_year = str(meta.get('academic_year') or '')
        updated_at = str(meta.get('updated_at') or '')
        student_count = int(meta.get('student_count') or len(self._students))
        if self._students:
            student_count = len(self._students)
        levels_rooms = meta.get('levels_rooms') if isinstance(meta.get('levels_rooms'), dict) else {}
        meta_room_total = sum(len(v) for v in levels_rooms.values() if isinstance(v, list))
        room_count = max(len(self._rooms), meta_room_total)
        teacher_count = int(meta.get('teacher_count') or 0)
        status = {
            'configured': bool(cfg['api_root'] and cfg['api_key']),
            'base_url_host': _safe_base_url_host(cfg['base_url']),
            'ttl_seconds': cfg['ttl_seconds'],
            'ttl_minutes': round(cfg['ttl_seconds'] / 60, 1),
            'academic_year': academic_year,
            'data_version': data_version,
            'updated_at': updated_at,
            'student_count': student_count,
            'teacher_count': teacher_count,
            'room_count': room_count,
            'last_sync_at': self._last_sync_at,
            'source': self._last_source,
            'is_offline_fallback': self._last_source == 'offline_cache',
            'last_error': _sanitize_error_text(self._last_error, cfg['api_key']),
            'cache_file_exists': cfg['cache_file'].exists(),
            'cache_file_name': cfg['cache_file'].name,
        }
        if extra:
            status.update(extra)
        return status

    def ensure_fresh_snapshot(self, force=False, cache_only=False):
        """
        เช็ก /api/v1/directory/meta ตาม TTL (ค่าเริ่มต้น 5 นาที)
        หาก cache_only=True จะอ่านเฉพาะแคชในหน่วยความจำ/ไฟล์ eduprint_cache.json โดยไม่ติดต่อ EDUPRINT เด็ดขาด
        หาก data_version เปลี่ยน หรือยังไม่มีแคช จะดึง /api/v1/students และ /api/v1/rooms พร้อม ETag
        หาก EDUPRINT ล่มหรือเชื่อมต่อไม่ได้ จะ Fallback กลับไปใช้แคชสำรองในไฟล์ eduprint_cache.json
        """
        with self._lock:
            self._load_disk_cache_locked()
            cfg = _get_config()
            configured = bool(cfg['api_root'] and cfg['api_key'])
            if cache_only:
                if self._has_cached_data_locked():
                    self._last_source = 'local_cache'
                    self._last_error = ''
                    return self._build_status_locked(cfg, {
                        'ok': True,
                        'from_local_cache': True,
                        'not_modified': True,
                    })
                self._last_source = 'empty_cache' if configured else 'unconfigured'
                self._last_error = '' if configured else 'ยังไม่ได้ตั้งค่า EDUPRINT_API_BASE_URL และ EDUPRINT_API_KEY ในไฟล์ .env'
                return self._build_status_locked(cfg, {
                    'ok': False,
                    'from_local_cache': True,
                    'empty_cache': True,
                    'error': self._last_error or 'ยังไม่มีข้อมูลแคชในเครื่อง กรุณากดปุ่ม "Update รายชื่อจาก EDUPRINT"',
                })
            if not configured:
                if self._has_cached_data_locked():
                    self._last_source = 'offline_cache'
                    self._last_error = (
                        'ยังไม่ได้ตั้งค่า EDUPRINT_API_BASE_URL หรือ EDUPRINT_API_KEY ใน .env '
                        '(ใช้ข้อมูลจากแคชสำรองในเครื่อง)'
                    )
                    st = self._build_status_locked(cfg, {
                        'ok': True,
                        'warning': self._last_error,
                    })
                    return st
                self._last_source = 'unconfigured'
                self._last_error = 'ยังไม่ได้ตั้งค่า EDUPRINT_API_BASE_URL และ EDUPRINT_API_KEY ในไฟล์ .env'
                return self._build_status_locked(cfg, {
                    'ok': False,
                    'error': self._last_error,
                })

            now = time.time()
            if (
                not force
                and self._meta_checked_at > 0
                and (now - self._meta_checked_at) < cfg['ttl_seconds']
                and self._students
                and self._meta
            ):
                self._last_source = 'memory_cache'
                self._last_error = ''
                return self._build_status_locked(cfg, {'ok': True, 'not_modified': True})

            try:
                meta_status, meta_data, meta_etag = self._http_get_json(
                    '/api/v1/directory/meta',
                    etag=self._meta_etag or None,
                )
                not_modified_all = False
                if meta_status == 304:
                    self._meta_checked_at = now
                    if meta_etag:
                        self._meta_etag = meta_etag
                    meta_changed = False
                    target_version = str(self._meta.get('data_version') or '')
                    not_modified_all = True
                elif isinstance(meta_data, dict):
                    self._meta = meta_data
                    self._meta_etag = meta_etag or ''
                    self._meta_checked_at = now
                    target_version = str(meta_data.get('data_version') or '')
                    meta_changed = (
                        target_version != self._students_data_version
                        or target_version != self._rooms_data_version
                    )
                else:
                    raise EduprintAPIError('ข้อมูล /directory/meta ไม่ถูกต้อง')

                fetched_students = False
                fetched_rooms = False
                if meta_changed or not self._students or force:
                    st_code, st_data, st_etag = self._http_get_json(
                        '/api/v1/students',
                        etag=(self._students_etag if self._students else None),
                    )
                    if st_code == 200 and isinstance(st_data, dict):
                        raw_items = st_data.get('items') or []
                        parsed_students = []
                        for raw_s in raw_items:
                            norm = _normalize_student_item(raw_s)
                            if norm:
                                parsed_students.append(norm)
                        self._students = parsed_students
                        self._rebuild_student_index_locked()
                        self._students_etag = st_etag or ''
                        self._students_data_version = target_version or str(st_data.get('data_version') or '')
                        fetched_students = True
                        not_modified_all = False
                    elif st_code == 304:
                        if st_etag:
                            self._students_etag = st_etag
                        if target_version:
                            self._students_data_version = target_version
                    elif st_code != 304:
                        raise EduprintAPIError('ไม่สามารถอ่านข้อมูลนักเรียนจาก /api/v1/students ได้')

                if meta_changed or not self._rooms or force:
                    rm_code, rm_data, rm_etag = self._http_get_json(
                        '/api/v1/rooms',
                        etag=(self._rooms_etag if self._rooms else None),
                    )
                    if rm_code == 200 and isinstance(rm_data, dict):
                        raw_rooms = rm_data.get('items') or []
                        parsed_rooms = []
                        for raw_r in raw_rooms:
                            norm = _normalize_room_item(raw_r)
                            if norm:
                                parsed_rooms.append(norm)
                        self._rooms = parsed_rooms
                        self._rooms_etag = rm_etag or ''
                        self._rooms_data_version = target_version or str(rm_data.get('data_version') or '')
                        fetched_rooms = True
                        not_modified_all = False
                    elif rm_code == 304:
                        if rm_etag:
                            self._rooms_etag = rm_etag
                        if target_version:
                            self._rooms_data_version = target_version
                    elif rm_code != 304:
                        raise EduprintAPIError('ไม่สามารถอ่านข้อมูลห้องเรียนจาก /api/v1/rooms ได้')

                self._last_sync_at = timezone.now().isoformat(timespec='seconds')
                self._last_source = 'online'
                self._last_error = ''
                if fetched_students or fetched_rooms or meta_status == 200 or not cfg['cache_file'].exists():
                    self._save_disk_cache_locked()

                return self._build_status_locked(cfg, {
                    'ok': True,
                    'not_modified': not_modified_all,
                    'fetched_students': fetched_students,
                    'fetched_rooms': fetched_rooms,
                })
            except EduprintAPIError as exc:
                self._last_error = _sanitize_error_text(exc.message, cfg['api_key'])
                if self._has_cached_data_locked():
                    self._last_source = 'offline_cache'
                    return self._build_status_locked(cfg, {
                        'ok': True,
                        'warning': self._last_error,
                    })
                self._last_source = 'error'
                return self._build_status_locked(cfg, {
                    'ok': False,
                    'error': self._last_error,
                })

    def sync(self, force=True):
        return self.ensure_fresh_snapshot(force=force)

    def get_status(self):
        with self._lock:
            self._load_disk_cache_locked()
            return self._build_status_locked()

    def get_meta(self, force=False):
        status = self.ensure_fresh_snapshot(force=force)
        with self._lock:
            return {
                'ok': bool(status.get('ok')),
                'status': status,
                'meta': dict(self._meta) if isinstance(self._meta, dict) else {},
            }

    def get_all_cached_students(self):
        """คืนรายชื่อนักเรียนทั้งหมดจากแคชในเครื่อง (ไม่ติดต่อเครือข่าย)"""
        with self._lock:
            self._load_disk_cache_locked()
            return [dict(s) for s in self._students]

    def get_rooms(self, level='', room='', force=False, cache_only=False):
        status = self.ensure_fresh_snapshot(force=force, cache_only=cache_only)
        lv_filter = _format_level(level) if level else ''
        rm_filter = str(room or '').strip()

        with self._lock:
            rm_meta_map = self._build_room_meta_map_locked()
            levels_rooms_meta = self._meta.get('levels_rooms') if isinstance(self._meta.get('levels_rooms'), dict) else {}

            counts_by_lr = {}
            all_keys = set()
            for r in self._rooms:
                key = (_format_level(r.get('level') or ''), str(r.get('room') or '').strip())
                if key[0] and key[1]:
                    all_keys.add(key)
            for lv_raw, rm_list in levels_rooms_meta.items():
                lv = _format_level(lv_raw)
                if isinstance(rm_list, list):
                    for rm_raw in rm_list:
                        rm = str(rm_raw or '').strip()
                        if lv and rm:
                            all_keys.add((lv, rm))
            for s in self._students:
                key = (_format_level(s.get('level') or ''), str(s.get('room') or '').strip())
                if key[0] and key[1]:
                    all_keys.add(key)
                    counts_by_lr[key] = counts_by_lr.get(key, 0) + 1

            sorted_keys = sorted(
                all_keys,
                key=lambda k: (_natural_level_key(k[0]), _natural_room_key(k[1])),
            )
            items = []
            levels_dict = {}
            for lv, rm in sorted_keys:
                if lv_filter and lv != lv_filter:
                    continue
                if rm_filter and rm != rm_filter:
                    continue
                meta_obj = rm_meta_map.get((lv, rm)) or {}
                entry = {
                    'key': f'{lv}|{rm}',
                    'level': lv,
                    'room': rm,
                    'label': f'{lv}/{rm}',
                    'short_label': str(meta_obj.get('short_label') or ''),
                    'program_name': str(meta_obj.get('program_name') or ''),
                    'advisors': list(meta_obj.get('advisors') or []),
                    'data_date': str(meta_obj.get('data_date') or ''),
                    'student_count': counts_by_lr.get((lv, rm), 0),
                }
                items.append(entry)
                lvl_bucket = levels_dict.setdefault(lv, {
                    'level': lv,
                    'room_count': 0,
                    'student_count': 0,
                    'rooms': [],
                })
                lvl_bucket['rooms'].append(entry)
                lvl_bucket['room_count'] += 1
                lvl_bucket['student_count'] += entry['student_count']

            levels = [levels_dict[k] for k in sorted(levels_dict.keys(), key=_natural_level_key)]
            return {
                'ok': bool(status.get('ok')),
                'status': status,
                'items': items,
                'levels': levels,
                'count': len(items),
            }

    def search_students(self, level='', room='', q='', limit=0, offset=0, force=False, cache_only=False):
        status = self.ensure_fresh_snapshot(force=force, cache_only=cache_only)
        lv_filter = _format_level(level) if level else ''
        rm_filter = str(room or '').strip()
        q_low = str(q or '').strip().lower()
        safe_offset = max(0, int(offset or 0))
        safe_limit = max(0, int(limit or 0))

        with self._lock:
            matched = []
            for s in self._students:
                if lv_filter and s.get('level') != lv_filter:
                    continue
                if rm_filter and s.get('room') != rm_filter:
                    continue
                if q_low:
                    advisors_txt = ' '.join(s.get('advisors') or [])
                    hay = (
                        f"{s.get('student_id', '')} {s.get('full_name', '')} "
                        f"{s.get('first_name', '')} {s.get('last_name', '')} "
                        f"{s.get('level', '')}/{s.get('room', '')} "
                        f"{s.get('elective', '')} {advisors_txt}"
                    ).lower()
                    if q_low not in hay:
                        continue
                matched.append(dict(s))

        matched.sort(key=_student_sort_key)
        total = len(matched)
        sliced = matched[safe_offset:]
        if safe_limit > 0:
            sliced = sliced[:safe_limit]

        return {
            'ok': bool(status.get('ok')),
            'status': status,
            'total': total,
            'count': len(sliced),
            'offset': safe_offset,
            'items': sliced,
        }

    def get_students_for_selected_rooms(self, selected_room_keys, force=False, cache_only=False):
        status = self.ensure_fresh_snapshot(force=force, cache_only=cache_only)
        target_pairs = set()
        for raw_key in (selected_room_keys or []):
            s = str(raw_key or '').strip()
            if not s:
                continue
            if '|' in s:
                lv_part, rm_part = s.split('|', 1)
            elif '/' in s:
                lv_part, rm_part = s.split('/', 1)
            else:
                continue
            lv = _format_level(lv_part)
            rm = rm_part.strip()
            if lv and rm:
                target_pairs.add((lv, rm))

        if not target_pairs:
            return {
                'ok': bool(status.get('ok')),
                'status': status,
                'items': [],
                'selected_rooms_count': 0,
            }

        with self._lock:
            matched = [
                dict(s)
                for s in self._students
                if (_format_level(s.get('level') or ''), str(s.get('room') or '').strip()) in target_pairs
            ]
        matched.sort(key=_student_sort_key)
        return {
            'ok': bool(status.get('ok')),
            'status': status,
            'items': matched,
            'selected_rooms_count': len(target_pairs),
        }

    def get_student_by_id(self, student_id, force=False, cache_only=False):
        sid = str(student_id or '').strip()
        if not sid:
            return {'ok': False, 'not_found': True, 'error': 'กรุณาระบุเลขประจำตัวนักเรียน'}

        with self._lock:
            self._load_disk_cache_locked()
            cfg = _get_config()
            configured = bool(cfg['api_root'] and cfg['api_key'])
            cached_item = self._students_by_id.get(sid)
            rm_map = self._build_room_meta_map_locked()

            def _room_meta_for(item):
                if not item:
                    return {}
                key = (_format_level(item.get('level') or ''), str(item.get('room') or '').strip())
                return dict(rm_map.get(key) or {})

            if cache_only:
                if cached_item:
                    return {
                        'ok': True,
                        'item': dict(cached_item),
                        'room_meta': _room_meta_for(cached_item),
                        'source': 'local_cache',
                        'is_offline_fallback': False,
                        'academic_year': str(self._meta.get('academic_year') or ''),
                        'data_version': str(self._meta.get('data_version') or self._students_data_version),
                    }
                return {
                    'ok': False,
                    'not_found': True,
                    'source': 'local_cache',
                    'is_offline_fallback': False,
                    'error': f'ไม่พบนักเรียนรหัส {sid} ในแคชในเครื่อง (กดปุ่ม "Update รายชื่อจาก EDUPRINT" เพื่ออัปเดต)',
                }

            if not configured:
                if cached_item:
                    return {
                        'ok': True,
                        'item': dict(cached_item),
                        'room_meta': _room_meta_for(cached_item),
                        'source': 'offline_cache',
                        'is_offline_fallback': True,
                        'academic_year': str(self._meta.get('academic_year') or ''),
                        'data_version': str(self._meta.get('data_version') or self._students_data_version),
                        'warning': 'ยังไม่ได้ตั้งค่า EDUPRINT API ใน .env (แสดงข้อมูลจากแคชสำรอง)',
                    }
                return {
                    'ok': False,
                    'is_offline_fallback': False,
                    'error': 'ยังไม่ได้ตั้งค่า EDUPRINT_API_BASE_URL และ EDUPRINT_API_KEY ในไฟล์ .env',
                }

            try:
                etag_to_send = None if force else self._student_item_etags.get(sid)
                status_code, data, resp_etag = self._http_get_json(
                    f'/api/v1/students/{urllib.parse.quote(sid, safe="")}',
                    etag=etag_to_send,
                )
                if status_code == 404:
                    return {
                        'ok': False,
                        'not_found': True,
                        'source': 'online',
                        'is_offline_fallback': False,
                        'error': f'ไม่พบนักเรียนรหัส {sid} ในระบบ EDUPRINT',
                    }
                if status_code == 304:
                    if cached_item:
                        if resp_etag:
                            self._student_item_etags[sid] = resp_etag
                        return {
                            'ok': True,
                            'item': dict(cached_item),
                            'room_meta': _room_meta_for(cached_item),
                            'source': 'not_modified',
                            'is_offline_fallback': False,
                            'academic_year': str(self._meta.get('academic_year') or ''),
                            'data_version': str(self._meta.get('data_version') or self._students_data_version),
                        }
                    # กรณี 304 แต่ไม่มีในหน่วยความจำ ให้ดึงซ้ำโดยไม่ส่ง ETag
                    status_code, data, resp_etag = self._http_get_json(
                        f'/api/v1/students/{urllib.parse.quote(sid, safe="")}',
                        etag=None,
                    )
                    if status_code == 404:
                        return {
                            'ok': False,
                            'not_found': True,
                            'source': 'online',
                            'is_offline_fallback': False,
                            'error': f'ไม่พบนักเรียนรหัส {sid} ในระบบ EDUPRINT',
                        }

                if status_code == 200 and isinstance(data, dict) and isinstance(data.get('item'), dict):
                    norm = _normalize_student_item(data['item'])
                    if not norm:
                        return {'ok': False, 'error': 'ข้อมูลนักเรียนจาก EDUPRINT ไม่ถูกต้อง'}
                    if norm.get('student_id'):
                        self._students_by_id[norm['student_id']] = norm
                        if resp_etag:
                            self._student_item_etags[norm['student_id']] = resp_etag
                    return {
                        'ok': True,
                        'item': dict(norm),
                        'room_meta': _room_meta_for(norm),
                        'source': 'online',
                        'is_offline_fallback': False,
                        'academic_year': str(data.get('academic_year') or self._meta.get('academic_year') or ''),
                        'data_version': str(data.get('data_version') or self._meta.get('data_version') or ''),
                    }
                raise EduprintAPIError('รูปแบบข้อมูลนักเรียนจาก EDUPRINT API ไม่ถูกต้อง')
            except EduprintAPIError as exc:
                safe_err = _sanitize_error_text(exc.message, cfg['api_key'])
                if cached_item:
                    return {
                        'ok': True,
                        'item': dict(cached_item),
                        'room_meta': _room_meta_for(cached_item),
                        'source': 'offline_cache',
                        'is_offline_fallback': True,
                        'academic_year': str(self._meta.get('academic_year') or ''),
                        'data_version': str(self._meta.get('data_version') or self._students_data_version),
                        'warning': safe_err,
                    }
                return {
                    'ok': False,
                    'is_offline_fallback': self._has_cached_data_locked(),
                    'error': safe_err,
                }


    def invalidate_network_state(self):
        """รีเซ็ต ETag และเวลาตรวจสอบเพื่อบังคับตรวจสอบใหม่โดยไม่ลบแคชออฟไลน์สำรอง"""
        with self._lock:
            self._meta_checked_at = 0.0
            self._meta_etag = ''
            self._students_etag = ''
            self._rooms_etag = ''
            self._student_item_etags = {}


_client_singleton = EduprintDirectoryClient()


def get_eduprint_client():
    return _client_singleton


def _get_env_file():
    env_cfg = getattr(settings, 'EDUPRINT_ENV_FILE', None)
    if env_cfg:
        return Path(env_cfg)
    return Path(settings.BASE_DIR) / '.env'


def mask_api_key(raw_key):
    """ปกปิดค่า secret ของ API Key ก่อนส่งไปแสดงฝั่ง UI (เช่น edp_comsc4_••••••••)"""
    key = str(raw_key or '').strip()
    if not key:
        return ''
    if key.startswith('edp_'):
        second_idx = key.find('_', 4)
        if 4 < second_idx <= 24:
            return f'{key[:second_idx + 1]}••••••••'
    if len(key) > 4:
        return f'{key[:4]}••••••••'
    return '••••••••'


def get_eduprint_config_summary():
    """คืนค่าสรุปการตั้งค่า EDUPRINT ที่ปลอดภัย (ไม่มี raw API Key)"""
    cfg = _get_config()
    env_file = _get_env_file()
    return {
        'base_url': cfg['base_url'],
        'has_api_key': bool(cfg['api_key']),
        'masked_api_key': mask_api_key(cfg['api_key']),
        'ttl_seconds': cfg['ttl_seconds'],
        'timeout_seconds': cfg['timeout_seconds'],
        'env_file_name': env_file.name,
        'env_file_exists': env_file.exists(),
    }


def _assert_no_newlines(val, label):
    if '\r' in val or '\n' in val:
        raise ValueError(f'{label} มีอักขระขึ้นบรรทัดใหม่ไม่ได้รับอนุญาต')


def update_eduprint_env_config(
    base_url=None,
    new_api_key=None,
    clear_api_key=False,
    ttl_seconds=None,
    timeout_seconds=None,
):
    """
    บันทึกค่าตั้งค่า EDUPRINT ลงไฟล์ .env แบบ Atomic (ไม่เก็บ API Key ในฐานข้อมูล)
    และโหลดค่าใหม่เข้าสู่ process ปัจจุบันทันทีโดยไม่ต้องรีสตาร์ตเซิร์ฟเวอร์
    """
    cfg = _get_config()
    if base_url is not None:
        final_base_url = str(base_url).strip().rstrip('/')
        _assert_no_newlines(final_base_url, 'EDUPRINT API Base URL')
        if final_base_url and not _normalize_api_root(final_base_url):
            raise ValueError('URL ของ EDUPRINT API ต้องขึ้นต้นด้วย http:// หรือ https://')
    else:
        final_base_url = cfg['base_url']

    if clear_api_key:
        final_api_key = ''
    elif new_api_key is not None and str(new_api_key).strip() != '':
        final_api_key = str(new_api_key).strip()
        _assert_no_newlines(final_api_key, 'EDUPRINT API Key')
    else:
        final_api_key = cfg['api_key']

    if ttl_seconds is not None and str(ttl_seconds).strip() != '':
        try:
            final_ttl = int(float(str(ttl_seconds).strip()))
        except ValueError:
            final_ttl = cfg['ttl_seconds']
    else:
        final_ttl = cfg['ttl_seconds']
    final_ttl = max(60, min(600, final_ttl))

    if timeout_seconds is not None and str(timeout_seconds).strip() != '':
        try:
            final_timeout = float(str(timeout_seconds).strip())
        except ValueError:
            final_timeout = cfg['timeout_seconds']
    else:
        final_timeout = cfg['timeout_seconds']
    final_timeout = max(2.0, min(60.0, final_timeout))

    updates = {
        'EDUPRINT_API_BASE_URL': final_base_url,
        'EDUPRINT_API_KEY': final_api_key,
        'EDUPRINT_META_TTL_SECONDS': str(final_ttl),
        'EDUPRINT_API_TIMEOUT_SECONDS': str(int(final_timeout) if final_timeout.is_integer() else final_timeout),
    }

    env_file = _get_env_file()
    existing_lines = []
    if env_file.exists():
        existing_lines = env_file.read_text(encoding='utf-8').splitlines()

    seen_keys = set()
    new_lines = []
    for line in existing_lines:
        stripped = line.strip()
        matched_key = None
        if stripped and not stripped.startswith('#') and '=' in stripped:
            cand = stripped.split('=', 1)[0].strip()
            if cand in updates:
                matched_key = cand
        if matched_key is not None:
            if matched_key not in seen_keys:
                new_lines.append(f'{matched_key}={updates[matched_key]}')
                seen_keys.add(matched_key)
        else:
            new_lines.append(line)

    missing_keys = [k for k in updates if k not in seen_keys]
    if missing_keys:
        if new_lines and new_lines[-1].strip() != '':
            new_lines.append('')
        if not seen_keys:
            new_lines.append('# EDUPRINT Directory Data Center API (Server-to-Server only)')
        for k in missing_keys:
            new_lines.append(f'{k}={updates[k]}')

    env_file.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = env_file.with_suffix(env_file.suffix + '.tmp')
    content = '\n'.join(new_lines) + '\n'
    tmp_path.write_text(content, encoding='utf-8')
    os.replace(tmp_path, env_file)

    for k, v in updates.items():
        os.environ[k] = v
    settings.EDUPRINT_API_BASE_URL = final_base_url
    settings.EDUPRINT_API_KEY = final_api_key
    settings.EDUPRINT_META_TTL_SECONDS = final_ttl
    settings.EDUPRINT_API_TIMEOUT_SECONDS = final_timeout

    get_eduprint_client().invalidate_network_state()
    return get_eduprint_config_summary()
