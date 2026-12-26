"""
บริการสร้างสรุปผลการลงคะแนน / แบบประเมิน จาก Google Form & Google Sheet (หรืออัปโหลด CSV/Excel)
- ดึงข้อมูลจาก Google Sheet CSV export หรืออ่าน .xlsx/.csv
- ตรวจจับคำถาม Rating Scale (1-5), Radio Button (Pie), Checkbox (Horizontal Bar), Text
- ตรวจสอบรายชื่อผู้ลงคะแนน / ผู้ยังไม่ลงคะแนน เทียบกับฐานข้อมูลนักเรียน (รายคน / รายห้อง / รายระดับชั้น)
- สร้างกราฟภาษาไทยความละเอียดสูง (Pillow) และส่งออกเป็น Word (.docx) และ PDF (.pdf) อัตโนมัติ
"""
import csv
import io
import json
import math
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from pathlib import Path

import openpyxl
from PIL import Image as PILImage, ImageDraw, ImageFont
from django.conf import settings
from django.utils import timezone
from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor
from reportlab.lib import colors as rl_colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    Image as RLImage,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from .excel_import import (
    _clean as _clean_excel_val,
    build_workbook,
    normalize_header_text,
)
from .models import SystemSetting, User, VoteSummaryQuestion

PIE_PALETTE = [
    '#3366cc', '#dc3912', '#ff9900', '#109618', '#990099',
    '#0099c6', '#dd4477', '#66aa00', '#b82e2e', '#316395',
    '#994499', '#22aa99', '#aaaa11', '#6633cc', '#e67300',
    '#8b0707', '#651067', '#329262', '#5574a6', '#3b3eac',
    '#b77322', '#16d620', '#b91383', '#f4359e',
]


def _resolve_cover_logo_path(report):
    """ใช้โลโก้ที่อัปโหลด หรือใช้ตราโรงเรียนเทพศิรินทร์เป็นค่าเริ่มต้น"""
    if getattr(report, 'logo_image', None):
        try:
            if os.path.exists(report.logo_image.path):
                return report.logo_image.path
        except Exception:
            pass
    for base in (Path(settings.MEDIA_ROOT), Path(settings.BASE_DIR) / 'media'):
        crest = base / 'system' / 'ตราโรงเรยนเทพศรนทร.svg.png'
        if crest.exists():
            return str(crest)
    return ''


def _scale_image_dims(path_or_buf, max_w, max_h):
    """คำนวณขนาด (width, height) ตามอัตราส่วนภาพให้อยู่ภายใน max_w x max_h"""
    try:
        im = PILImage.open(path_or_buf)
        iw, ih = im.size
        if hasattr(path_or_buf, 'seek'):
            path_or_buf.seek(0)
        if iw <= 0 or ih <= 0:
            return None, None
        w = float(max_w)
        h = w * (ih / iw)
        if h > float(max_h):
            h = float(max_h)
            w = h * (iw / ih)
        return w, h
    except Exception:
        if hasattr(path_or_buf, 'seek'):
            try:
                path_or_buf.seek(0)
            except Exception:
                pass
        return None, None


_STATUS_QUESTION_KEYWORDS = (
    'สถานะ', 'ผู้ประเมิน', 'ห้อง', 'ระดับชั้น', 'ชั้นเรียน',
    'เพศ', 'กลุ่มผู้ตอบ', 'status', 'room', 'class',
)


def _natural_sort_key(text):
    """เรียงลำดับตามธรรมชาติจากน้อยไปมาก (เช่น ม.4/1, ม.4/2, ..., ม.4/10)"""
    s = str(text or '').strip().lower()
    parts = re.split(r'(\d+)', s)
    key = []
    for p in parts:
        if not p:
            continue
        if p.isdigit():
            key.append((0, int(p)))
        else:
            key.append((1, p))
    return key


def _is_status_question_title(title):
    tl = str(title or '').lower()
    return any(kw in tl for kw in _STATUS_QUESTION_KEYWORDS)


def _split_status_and_eval_questions(questions):
    """แยกคำถามสถานะผู้ประเมิน/ห้องเรียน (หน้า 2) ออกจากข้อคำถามประเมิน (หน้า 3-N)"""
    status_questions = []
    eval_questions = []
    status_ids = set()

    for idx, q in enumerate(questions):
        if q.get('type') in ('radio', 'dropdown') and _is_status_question_title(q.get('title')):
            status_questions.append(q)
            status_ids.add(idx)

    if not status_questions:
        for idx, q in enumerate(questions):
            if q.get('type') in ('radio', 'dropdown'):
                status_questions.append(q)
                status_ids.add(idx)
            elif q.get('type') in ('rating', 'checkbox', 'mc_grid', 'cb_grid', 'date', 'time'):
                break

    chartable_types = ('radio', 'dropdown', 'rating', 'checkbox', 'mc_grid', 'cb_grid', 'date', 'time')
    for idx, q in enumerate(questions):
        if idx not in status_ids and q.get('type') in chartable_types:
            eval_questions.append(q)

    return status_questions, eval_questions


def find_thai_font_paths():
    """ค้นหาฟอนต์ TrueType ที่รองรับภาษาไทยบน Windows/Linux"""
    candidates_reg = [
        r'C:\Windows\Fonts\tahoma.ttf',
        r'C:\Windows\Fonts\leelawad.ttf',
        r'C:\Windows\Fonts\LeelawUI.ttf',
        '/usr/share/fonts/truetype/tlwg/Sarabun-Regular.ttf',
        '/usr/share/fonts/truetype/noto/NotoSansThai-Regular.ttf',
    ]
    candidates_bold = [
        r'C:\Windows\Fonts\tahomabd.ttf',
        r'C:\Windows\Fonts\leelawdb.ttf',
        '/usr/share/fonts/truetype/tlwg/Sarabun-Bold.ttf',
        '/usr/share/fonts/truetype/noto/NotoSansThai-Bold.ttf',
    ]
    reg = next((p for p in candidates_reg if os.path.exists(p)), '')
    bold = next((p for p in candidates_bold if os.path.exists(p)), reg)
    return reg, bold


def _load_pil_font(size, bold=False):
    reg, bld = find_thai_font_paths()
    path = bld if bold else reg
    if path:
        try:
            return ImageFont.truetype(path, size)
        except Exception:
            pass
    return ImageFont.load_default()


def _wrap_text(draw, text, font, max_width):
    """ตัดบรรทัดข้อความภาษาไทย/อังกฤษให้พอดีความกว้าง"""
    raw = str(text or '').strip()
    if not raw:
        return ['']
    lines = []
    for para in raw.splitlines():
        if not para:
            lines.append('')
            continue
        cur = ''
        for ch in para:
            cand = cur + ch
            bbox = draw.textbbox((0, 0), cand, font=font)
            if (bbox[2] - bbox[0]) <= max_width or not cur:
                cur = cand
            else:
                lines.append(cur)
                cur = ch
        if cur:
            lines.append(cur)
    return lines or ['']


def convert_google_sheet_url_to_csv(url):
    """แปลงลิงก์ Google Sheet ให้เป็นลิงก์ Export CSV"""
    raw = (url or '').strip()
    if not raw:
        return ''
    if 'output=csv' in raw or 'format=csv' in raw:
        return raw
    m = re.search(r'docs\.google\.com/spreadsheets/d/([A-Za-z0-9_-]+)', raw)
    if m and '/d/e/' not in raw:
        sheet_id = m.group(1)
        gid_m = re.search(r'[?#&]gid=(\d+)', raw)
        gid_part = f'&gid={gid_m.group(1)}' if gid_m else ''
        return f'https://docs.google.com/spreadsheets/d/{sheet_id}/export?format=csv{gid_part}'
    if 'docs.google.com/spreadsheets/d/e/' in raw:
        if 'output=' in raw:
            return re.sub(r'output=[^&]+', 'output=csv', raw)
        sep = '&' if '?' in raw else '?'
        return f'{raw}{sep}output=csv'
    return raw


def _rows_from_matrix(matrix):
    if not matrix:
        return [], []
    non_empty_rows = [
        r for r in matrix
        if r is not None and any(_clean_excel_val(c) != '' for c in r)
    ]
    if not non_empty_rows:
        return [], []
    raw_headers = non_empty_rows[0]
    headers = []
    seen = {}
    for idx, cell in enumerate(raw_headers):
        base = _clean_excel_val(cell) or f'คอลัมน์ {idx + 1}'
        cnt = seen.get(base, 0) + 1
        seen[base] = cnt
        h_name = base if cnt == 1 else f'{base} ({cnt})'
        headers.append(h_name)

    rows = []
    for r in non_empty_rows[1:]:
        vals = [_clean_excel_val(c) for c in r]
        if not any(vals):
            continue
        row_dict = {}
        for i, h in enumerate(headers):
            row_dict[h] = vals[i] if i < len(vals) else ''
        rows.append(row_dict)
    return headers, rows


def fetch_google_sheet_rows(url):
    """ดึงข้อมูลจาก Google Sheet สาธารณะในรูป CSV"""
    csv_url = convert_google_sheet_url_to_csv(url)
    if not csv_url:
        raise ValueError('กรุณาระบุลิงก์ Google Sheet')
    req = urllib.request.Request(
        csv_url,
        headers={'User-Agent': 'Mozilla/5.0 (COMSC4-VoteSummary)'},
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            raw_bytes = resp.read()
    except urllib.error.HTTPError as ex:
        raise ValueError(
            f'ไม่สามารถดึงข้อมูล Google Sheet ได้ (HTTP {ex.code}) — '
            f'กรุณาตั้งค่าแชร์ Google Sheet เป็น "ทุกคนที่มีลิงก์ (อ่านได้)" หรืออัปโหลดไฟล์ Excel/CSV แทน'
        )
    except Exception as ex:
        raise ValueError(f'เชื่อมต่อ Google Sheet ไม่สำเร็จ: {ex}')

    text = raw_bytes.decode('utf-8-sig', errors='replace')
    if '<html' in text[:300].lower() and 'accounts.google.com' in text[:1500].lower():
        raise ValueError('Google Sheet นี้ตั้งค่าเป็นส่วนตัว กรุณาตั้งค่าแชร์ "ทุกคนที่มีลิงก์" หรืออัปโหลดไฟล์ Excel/CSV แทน')

    matrix = list(csv.reader(io.StringIO(text)))
    headers, rows = _rows_from_matrix(matrix)
    if not headers:
        raise ValueError('ไม่พบหัวตารางใน Google Sheet')
    return headers, rows


def parse_uploaded_vote_file(file_obj):
    """อ่านไฟล์ผลลัพธ์ Google Form (.csv, .xlsx หรือ .xlsm)"""
    if not file_obj:
        raise ValueError('ไม่พบไฟล์ที่อัปโหลด')
    name = (getattr(file_obj, 'name', '') or '').lower()
    if hasattr(file_obj, 'seek'):
        file_obj.seek(0)
    raw_bytes = file_obj.read()
    if name.endswith('.csv'):
        text = None
        for enc in ('utf-8-sig', 'utf-8', 'cp874', 'tis-620'):
            try:
                text = raw_bytes.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        if text is None:
            text = raw_bytes.decode('utf-8', errors='replace')
        lines = text.splitlines()
        first_non_empty = next((ln for ln in lines if ln.strip()), '')
        if '\t' in first_non_empty and ',' not in first_non_empty:
            matrix = list(csv.reader(lines, delimiter='\t'))
        else:
            matrix = list(csv.reader(lines))
        return _rows_from_matrix(matrix)
    wb = openpyxl.load_workbook(io.BytesIO(raw_bytes), read_only=True, data_only=True)
    try:
        ws = wb.worksheets[0]
        matrix = [[cell for cell in row] for row in ws.iter_rows(values_only=True)]
    finally:
        wb.close()
    return _rows_from_matrix(matrix)


def build_vote_summary_template_data(report=None):
    """สร้างหัวตารางและแถวตัวอย่างสำหรับ Template สรุปการลงคะแนน (ทั่วไปหรือเฉพาะรายงาน)"""
    if report is not None and (
        report.questions.exists()
        or (report.id_column_name or '').strip()
        or (report.room_column_name or '').strip()
        or (report.number_column_name or '').strip()
        or (report.email_column_name or '').strip()
    ):
        headers = ['ประทับเวลา']
        seen_norm = {normalize_header_text('ประทับเวลา')}
        id_col = (report.id_column_name or '').strip() or 'เลขประจำตัว'
        room_col = (report.room_column_name or '').strip() or 'ห้อง'
        num_col = (report.number_column_name or '').strip() or 'เลขที่'
        email_col = (report.email_column_name or '').strip()

        for h in (id_col, room_col, num_col, email_col):
            hn = normalize_header_text(h)
            if h and hn not in seen_norm:
                headers.append(h)
                seen_norm.add(hn)

        q_list = list(report.questions.order_by('order_no', 'id'))
        q_cols = []
        for q in q_list:
            col = (q.sheet_column_name or q.title or '').strip()
            cn = normalize_header_text(col)
            if col and cn not in seen_norm:
                headers.append(col)
                seen_norm.add(cn)
                q_cols.append(q)

        sample_meta_1 = {
            normalize_header_text('ประทับเวลา'): '2026-08-01 09:00:00',
            normalize_header_text(id_col): '51443',
            normalize_header_text(room_col): '1',
            normalize_header_text(num_col): '1',
        }
        sample_meta_2 = {
            normalize_header_text('ประทับเวลา'): '2026-08-01 09:05:00',
            normalize_header_text(id_col): '51456',
            normalize_header_text(room_col): '1',
            normalize_header_text(num_col): '2',
        }
        if email_col:
            sample_meta_1[normalize_header_text(email_col)] = 's51443@debsirin.ac.th'
            sample_meta_2[normalize_header_text(email_col)] = 's51456@debsirin.ac.th'

        q_by_norm = {normalize_header_text((q.sheet_column_name or q.title or '').strip()): q for q in q_cols}
        row1, row2 = [], []
        for h in headers:
            hn = normalize_header_text(h)
            if hn in sample_meta_1:
                row1.append(sample_meta_1[hn])
                row2.append(sample_meta_2[hn])
                continue
            q = q_by_norm.get(hn)
            if not q:
                row1.append('')
                row2.append('')
                continue
            opts = q.get_options_list()
            if q.question_type == VoteSummaryQuestion.TYPE_RATING:
                row1.append(opts[-1] if opts else '5')
                row2.append(opts[-2] if len(opts) >= 2 else '4')
            elif q.question_type in (VoteSummaryQuestion.TYPE_RADIO, VoteSummaryQuestion.TYPE_DROPDOWN, VoteSummaryQuestion.TYPE_MC_GRID):
                row1.append(opts[0] if opts else 'เห็นด้วยมากที่สุด')
                row2.append(opts[1] if len(opts) >= 2 else (opts[0] if opts else 'เห็นด้วยมาก'))
            elif q.question_type in (VoteSummaryQuestion.TYPE_CHECKBOX, VoteSummaryQuestion.TYPE_CB_GRID):
                row1.append(', '.join(opts[:2]) if len(opts) >= 2 else (opts[0] if opts else 'ตัวเลือก 1, ตัวเลือก 2'))
                row2.append(opts[0] if opts else 'ตัวเลือก 1')
            elif q.question_type == VoteSummaryQuestion.TYPE_DATE:
                row1.append(opts[0] if opts else '2026-08-01')
                row2.append(opts[1] if len(opts) >= 2 else '2026-08-02')
            elif q.question_type == VoteSummaryQuestion.TYPE_TIME:
                row1.append(opts[0] if opts else '09:00')
                row2.append(opts[1] if len(opts) >= 2 else '10:30')
            else:
                row1.append('ตัวอย่างคำตอบ/ข้อเสนอแนะ 1')
                row2.append('ตัวอย่างคำตอบ/ข้อเสนอแนะ 2')
        return headers, [row1, row2]

    headers = [
        'ประทับเวลา',
        'เลขประจำตัว',
        'ห้อง',
        'เลขที่',
        'ชื่อ-นามสกุล',
        'ระดับความพึงพอใจโดยรวม (1-5)',
        'ความสะดวกในการใช้งาน (1-5)',
        'รูปแบบกิจกรรมที่ชื่นชอบ',
        'ข้อเสนอแนะเพิ่มเติม',
    ]
    rows = [
        ['2026-08-01 09:00:00', '51443', '1', '1', 'นายสรวิชญ์ ชนะชาญชัย', '5', '4', 'ปฏิบัติจริง, ทำงานกลุ่ม', 'กิจกรรมดีมาก'],
        ['2026-08-01 09:05:00', '51456', '1', '2', 'นายรามิล เฉลิมวณิชย์', '4', '5', 'เกมแข่งขัน', 'สนุกและเข้าใจง่าย'],
    ]
    return headers, rows


def build_vote_summary_template_workbook(report=None):
    """สร้างไฟล์ Excel Template สำหรับนำเข้าข้อมูลสรุปการลงคะแนน"""
    headers, rows = build_vote_summary_template_data(report=report)
    guide_headers = ['หัวข้อคอลัมน์', 'บทบาท', 'คำอธิบาย']
    guide_rows = [
        ['เลขประจำตัว / student_id', 'ระบุตัวตน (แนะนำ)', 'เลขประจำตัวนักเรียน 5 หลัก เพื่อจับคู่ตรวจสอบรายชื่อผู้ลงคะแนนกับฐานข้อมูล'],
        ['ห้อง / room', 'ระบุตัวตน (ไม่บังคับ)', 'หมายเลขห้อง เช่น 1, 2 หรือ ม.4/1'],
        ['เลขที่ / class_number', 'ระบุตัวตน (ไม่บังคับ)', 'เลขที่ในห้องเรียน'],
        ['อีเมล / email', 'ระบุตัวตน (ไม่บังคับ)', 'อีเมลโรงเรียน เช่น s51443@debsirin.ac.th (ใช้จับคู่เมื่อไม่มีเลขประจำตัว)'],
        ['คอลัมน์คำถามต่าง ๆ', 'คำถามแบบสอบถาม', 'ระบบตรวจจับชนิดคำถาม (สเกล 1-5, ตัวเลือก, หลายตัวเลือก, วันที่, เวลา, ข้อความ) อัตโนมัติ'],
        ['การเรียงลำดับคอลัมน์', 'สำคัญ', 'ไม่จำเป็นต้องเรียงลำดับคอลัมน์ตามไฟล์ตัวอย่าง ระบบตรวจสอบและสรุปผลตามชื่อหัวข้อคอลัมน์อัตโนมัติ'],
    ]
    return build_workbook([
        ('ข้อมูลตอบแบบสอบถาม', headers, rows),
        ('คำอธิบายการกรอกข้อมูล', guide_headers, guide_rows),
    ])


def normalize_room_code(raw):
    s = str(raw or '').strip()
    if not s:
        return ''
    m = re.search(r'(?:ม\.?\s*\d+/)?(\d{1,2})\b', s)
    if m:
        return m.group(1).zfill(2)
    digits = re.sub(r'\D', '', s)
    return digits.zfill(2) if digits else ''


def extract_student_id(raw):
    s = str(raw or '').strip()
    if not s:
        return ''
    m_email = re.search(r's(\d{4,6})@', s, re.IGNORECASE)
    if m_email:
        return m_email.group(1)
    m_digits = re.search(r'\b(\d{4,6})\b', s)
    if m_digits:
        return m_digits.group(1)
    return ''


def extract_class_number(raw):
    s = str(raw or '').strip()
    if not s:
        return 0
    m = re.search(r'\b(\d{1,2})\b', s)
    return int(m.group(1)) if m else 0


_LIKERT_TEXT_TO_SCORE = {
    'มากที่สุด': 5,
    'ดีมาก': 5,
    'เห็นด้วยอย่างยิ่ง': 5,
    'พึงพอใจมากที่สุด': 5,
    'มาก': 4,
    'ดี': 4,
    'เห็นด้วย': 4,
    'พึงพอใจมาก': 4,
    'ปานกลาง': 3,
    'พอใช้': 3,
    'เฉยๆ': 3,
    'พึงพอใจปานกลาง': 3,
    'น้อย': 2,
    'ไม่เห็นด้วย': 2,
    'พึงพอใจน้อย': 2,
    'น้อยที่สุด': 1,
    'ควรปรับปรุง': 1,
    'ไม่เห็นด้วยอย่างยิ่ง': 1,
    'พึงพอใจน้อยที่สุด': 1,
}


def _parse_rating_value(raw):
    """แปลงค่าสเกลเชิงเส้น (0-10) หรือ Likert ภาษาไทยเป็นตัวเลขคะแนน"""
    s = str(raw or '').strip()
    if not s:
        return None
    m_num = re.fullmatch(r'(10|[0-9])(?:\.0+)?', s)
    if m_num:
        return int(m_num.group(1))
    m_pref = re.match(r'^(10|[0-9])\s*[-:(]', s)
    if m_pref:
        return int(m_pref.group(1))
    return _LIKERT_TEXT_TO_SCORE.get(s.lower())


def _parse_date_sort_key(raw):
    """ตรวจจับและคืน key สำหรับเรียงวันที่จากน้อยไปมาก (YYYY-MM-DD, DD/MM/YYYY, MM/DD/YYYY)"""
    s = str(raw or '').strip()
    if not s:
        return None
    m_iso = re.fullmatch(r'(\d{4})[-/](\d{1,2})[-/](\d{1,2})', s)
    if m_iso:
        y, mo, d = int(m_iso.group(1)), int(m_iso.group(2)), int(m_iso.group(3))
        if y > 2400:
            y -= 543
        if 1 <= mo <= 12 and 1 <= d <= 31:
            return (y, mo, d, s)
    m_dmy = re.fullmatch(r'(\d{1,2})[-/](\d{1,2})[-/](\d{4})', s)
    if m_dmy:
        p1, p2, y = int(m_dmy.group(1)), int(m_dmy.group(2)), int(m_dmy.group(3))
        if y > 2400:
            y -= 543
        if 1 <= p2 <= 12 and 1 <= p1 <= 31:
            return (y, p2, p1, s)
        if 1 <= p1 <= 12 and 1 <= p2 <= 31:
            return (y, p1, p2, s)
    return None


def _is_date_value(raw):
    return _parse_date_sort_key(raw) is not None


def _parse_time_sort_key(raw):
    """ตรวจจับและคืน key สำหรับเรียงเวลาจากน้อยไปมาก (HH:MM, HH:MM:SS, H:MM AM/PM)"""
    s = str(raw or '').strip()
    if not s:
        return None
    m = re.fullmatch(r'(\d{1,2}):(\d{2})(?::(\d{2}))?\s*(am|pm)?', s, re.IGNORECASE)
    if not m:
        return None
    hr = int(m.group(1))
    mn = int(m.group(2))
    sc = int(m.group(3) or 0)
    ampm = (m.group(4) or '').lower()
    if ampm == 'pm' and hr < 12:
        hr += 12
    elif ampm == 'am' and hr == 12:
        hr = 0
    if 0 <= hr <= 23 and 0 <= mn <= 59 and 0 <= sc <= 59:
        return (hr, mn, sc, s)
    return None


def _is_time_value(raw):
    return _parse_time_sort_key(raw) is not None


def auto_detect_vote_schema(headers, rows):
    """วิเคราะห์คอลัมน์จาก Sheet เพื่อจับคู่คอลัมน์ระบุตัวตนนักเรียนและจำแนกเครื่องมือ Google Form อัตโนมัติ"""
    id_col = ''
    room_col = ''
    num_col = ''
    email_col = ''
    meta_cols = set()

    for h in headers:
        hl = normalize_header_text(h)
        hl_compact = re.sub(r'[\s_\-]+', '', hl)
        if hl in ('timestamp', 'ประทับเวลา', 'เวลาที่ประทับ', 'วันที่'):
            meta_cols.add(h)
            continue
        if not email_col and ('email' in hl or 'อีเมล' in hl or 'e-mail' in hl or 'ที่อยู่อีเมล' in hl):
            email_col = h
            meta_cols.add(h)
            continue
        if not id_col and (
            any(k in hl for k in ('เลขประจำตัว', 'รหัสนักเรียน', 'รหัสประจำตัว', 'student_id', 'student id'))
            or hl_compact in ('studentid', 'รหัส')
        ):
            id_col = h
            meta_cols.add(h)
            continue
        if not room_col and (
            any(k in hl for k in ('ห้องเรียน', 'ห้องที่', 'ชั้น/ห้อง', 'room', 'ชั้นเรียน', 'ม.4/'))
            or hl == 'ห้อง'
        ):
            room_col = h
            meta_cols.add(h)
            continue
        if not num_col and (
            any(k in hl for k in ('เลขที่', 'ลำดับที่', 'class_number', 'no.'))
            or hl in ('no', 'ลำดับ')
        ):
            num_col = h
            meta_cols.add(h)
            continue
        if (
            any(k in hl for k in ('ชื่อ-สกุล', 'ชื่อ - สกุล', 'ชื่อ-นามสกุล', 'ชื่อ นามสกุล', 'ชื่อผู้ตอบ'))
            or hl_compact in ('fullname', 'ชื่อนามสกุล', 'ชื่อสกุล')
        ):
            meta_cols.add(h)

    questions = []
    for h in headers:
        if h in meta_cols:
            continue
        vals = [str(r.get(h, '') or '').strip() for r in rows]
        non_empty = [v for v in vals if v]
        if not non_empty:
            questions.append({
                'title': h, 'sheet_column_name': h,
                'question_type': VoteSummaryQuestion.TYPE_TEXT, 'options': [],
            })
            continue

        is_status = _is_status_question_title(h)

        # 1. ตรวจสอบวันที่ (Date)
        date_hits = sum(1 for v in non_empty if _is_date_value(v))
        if date_hits >= max(1, int(len(non_empty) * 0.8)):
            distinct_dates = sorted(dict.fromkeys(non_empty), key=lambda d: _parse_date_sort_key(d) or (9999, 99, 99, d))
            questions.append({
                'title': h, 'sheet_column_name': h,
                'question_type': VoteSummaryQuestion.TYPE_DATE, 'options': distinct_dates,
            })
            continue

        # 2. ตรวจสอบเวลา (Time)
        time_hits = sum(1 for v in non_empty if _is_time_value(v))
        if time_hits >= max(1, int(len(non_empty) * 0.8)):
            distinct_times = sorted(dict.fromkeys(non_empty), key=lambda t: _parse_time_sort_key(t) or (99, 99, 99, t))
            questions.append({
                'title': h, 'sheet_column_name': h,
                'question_type': VoteSummaryQuestion.TYPE_TIME, 'options': distinct_times,
            })
            continue

        # 3. ตรวจสอบสเกลเชิงเส้น / Rating Scale (0-10 หรือ Likert ภาษาไทย)
        parsed_ratings = [_parse_rating_value(v) for v in non_empty]
        valid_ratings = [r for r in parsed_ratings if r is not None]
        if not is_status and len(valid_ratings) >= max(1, int(len(non_empty) * 0.8)):
            min_r = min(valid_ratings)
            max_r = max(valid_ratings)
            if 1 <= min_r and max_r <= 5:
                s_opts = ['1', '2', '3', '4', '5']
            else:
                s_min = 0 if min_r == 0 else 1
                s_max = max(5, max_r)
                s_opts = [str(k) for k in range(s_min, s_max + 1)]
            questions.append({
                'title': h, 'sheet_column_name': h,
                'question_type': VoteSummaryQuestion.TYPE_RATING, 'options': s_opts,
            })
            continue

        # 4. ตรวจสอบคำถามปลายเปิด (ข้อความ) vs ตัวเลือก / ตาราง Grid
        avg_len = sum(len(v) for v in non_empty) / len(non_empty)
        hl = h.lower()
        is_explicit_text = any(k in hl for k in ('ชื่นชม', 'เสนอแนะ', 'อุปสรรค', 'ปัญหา', 'หมายเหตุ', 'ความคิดเห็น', 'comment', 'suggest'))
        is_explicit_cb = any(k in hl for k in ('มากกว่า 1', 'เลือกได้หลาย', 'checkbox'))
        is_explicit_dropdown = any(k in hl for k in ('เลื่อนลง', 'dropdown'))
        is_grid_header = bool(re.search(r'\[.+\]\s*$', h))

        comma_count = sum(1 for v in non_empty if ',' in v)
        distinct_vals = list(dict.fromkeys(non_empty))

        if is_explicit_text or (avg_len > 55 and comma_count == 0 and len(distinct_vals) > max(6, int(len(non_empty) * 0.5))):
            questions.append({
                'title': h, 'sheet_column_name': h,
                'question_type': VoteSummaryQuestion.TYPE_TEXT, 'options': [],
            })
            continue

        # 5. ตาราง Grid ของ Google Form ([แถวคำถาม])
        if is_grid_header:
            if is_explicit_cb or comma_count > 0:
                tokens = []
                for v in non_empty:
                    for part in v.split(','):
                        p = part.strip()
                        if p and p not in tokens:
                            tokens.append(p)
                if 1 <= len(tokens) <= 40:
                    questions.append({
                        'title': h, 'sheet_column_name': h,
                        'question_type': VoteSummaryQuestion.TYPE_CB_GRID, 'options': tokens,
                    })
                    continue
            elif len(distinct_vals) <= 40:
                questions.append({
                    'title': h, 'sheet_column_name': h,
                    'question_type': VoteSummaryQuestion.TYPE_MC_GRID, 'options': distinct_vals,
                })
                continue

        # 6. ช่องทำเครื่องหมาย (Checkboxes)
        if is_explicit_cb or (comma_count > 0 and len(non_empty) >= 2):
            tokens = []
            for v in non_empty:
                for part in v.split(','):
                    p = part.strip()
                    if p and p not in tokens:
                        tokens.append(p)
            if 1 <= len(tokens) <= 40:
                questions.append({
                    'title': h, 'sheet_column_name': h,
                    'question_type': VoteSummaryQuestion.TYPE_CHECKBOX, 'options': tokens,
                })
                continue

        # 7. เลื่อนลง (Dropdown)
        if is_explicit_dropdown and len(distinct_vals) <= 40 and avg_len <= 80:
            opts = sorted(distinct_vals, key=_natural_sort_key) if is_status else distinct_vals
            questions.append({
                'title': h, 'sheet_column_name': h,
                'question_type': VoteSummaryQuestion.TYPE_DROPDOWN, 'options': opts,
            })
            continue

        # 8. หลายตัวเลือก (Multiple Choice / Radio) — ถ้าเป็นสถานะผู้ประเมินให้เรียงจากน้อยไปมาก
        if len(distinct_vals) <= 40 and avg_len <= 80:
            opts = sorted(distinct_vals, key=_natural_sort_key) if is_status else distinct_vals
            questions.append({
                'title': h, 'sheet_column_name': h,
                'question_type': VoteSummaryQuestion.TYPE_RADIO, 'options': opts,
            })
        else:
            questions.append({
                'title': h, 'sheet_column_name': h,
                'question_type': VoteSummaryQuestion.TYPE_TEXT, 'options': [],
            })

    return {
        'id_column_name': id_col,
        'room_column_name': room_col,
        'number_column_name': num_col,
        'email_column_name': email_col,
        'questions': questions,
    }


def interpret_rating_mean(mean_val, scale_min=1, scale_max=5):
    if scale_max > scale_min and not (scale_min == 1 and scale_max == 5):
        norm = 1.0 + 4.0 * ((mean_val - scale_min) / float(scale_max - scale_min))
    else:
        norm = mean_val
    if norm >= 4.21:
        return 'มากที่สุด'
    if norm >= 3.41:
        return 'มาก'
    if norm >= 2.61:
        return 'ปานกลาง'
    if norm >= 1.81:
        return 'น้อย'
    return 'น้อยที่สุด'


def interpret_rating_sd(sd_val):
    if sd_val < 1.00:
        return 'แตกต่างกันน้อย'
    if sd_val < 1.50:
        return 'แตกต่างกันปานกลาง'
    return 'แตกต่างกันมาก'


def _split_checkbox_answer(raw, configured_options):
    val = str(raw or '').strip()
    if not val:
        return []
    if configured_options:
        found = []
        remaining = val
        for opt in sorted(configured_options, key=len, reverse=True):
            if opt in remaining:
                found.append(opt)
                remaining = remaining.replace(opt, '')
        if found:
            return found
    return [p.strip() for p in val.split(',') if p.strip()]


def _extract_meaningful_comments(items):
    noise = {'-', '--', 'ไม่มี', 'ไม่มีค่ะ', 'ไม่มีครับ', 'ไม่มีคะ', '.', 'none', 'no', 'n/a'}
    out = []
    for raw in items:
        s = str(raw or '').strip()
        if not s or s.lower() in noise:
            continue
        out.append(s)
    return out


def _group_qualitative_comments_local(text_blocks):
    """สรุปคำชื่นชม ข้อเสนอแนะ อุปสรรค และปัญหา อัตโนมัติจากข้อความคำตอบทั้งหมด"""
    praise = []
    suggest = []
    issues = []
    for col_title, items in text_blocks:
        hl = col_title.lower()
        is_issue_col = any(k in hl for k in ('อุปสรรค', 'ปัญหา', 'ข้อบกพร่อง'))
        for txt in items:
            low = txt.lower()
            if is_issue_col or any(k in low for k in ('ร้อน', 'นาน', 'คับแคบ', 'วุ่นวาย', 'สับสน', 'ไม่สะอาด', 'ไม่สบาย', 'ไม่คม', 'ไม่เพียงพอ', 'ปรับปรุง', 'แอร์')):
                if any(k in low for k in ('ควร', 'อยากให้', 'เสนอ', 'แนะนำ', 'น่าจะ')):
                    suggest.append(txt)
                else:
                    issues.append(txt)
            elif any(k in low for k in ('ควร', 'อยากให้', 'เสนอ', 'แนะนำ', 'น่าจะ')):
                suggest.append(txt)
            else:
                praise.append(txt)

    lines = []
    lines.append('1. คำชื่นชม:')
    if praise:
        for item in praise[:12]:
            lines.append(f'   - {item}')
    else:
        lines.append('   - ผู้ตอบแบบประเมินส่วนใหญ่ชื่นชมภาพรวมการจัดกิจกรรม การดูแลเอาใจใส่ และความร่วมมือของทุกฝ่าย')

    lines.append('')
    lines.append('2. ข้อเสนอแนะ:')
    if suggest:
        for item in suggest[:12]:
            lines.append(f'   - {item}')
    else:
        lines.append('   - ควรแจ้งกำหนดการและรายละเอียดการเตรียมความพร้อมล่วงหน้าให้ชัดเจนยิ่งขึ้น')

    lines.append('')
    lines.append('3. อุปสรรคและปัญหา:')
    if issues:
        for item in issues[:12]:
            lines.append(f'   - {item}')
    else:
        lines.append('   - ไม่พบปัญหาสำคัญที่ส่งผลต่อการดำเนินงาน')
    return '\n'.join(lines)


def generate_qualitative_summary_text(report, analysis):
    """สร้างสรุปคำชื่นชม/ข้อเสนอแนะ/อุปสรรค (ใช้ AI ถ้ามี Key หรือสรุปอัตโนมัติ)"""
    text_blocks = [(q['title'], q['responses']) for q in analysis['questions'] if q['type'] == 'text' and q['responses']]
    if not text_blocks:
        return ''
    setting = SystemSetting.get()
    # ใช้สรุปอัตโนมัติในเครื่องเป็นฐาน (และต่อยอดด้วย Gemini/Claude เมื่อตั้งค่าไว้)
    local_summary = _group_qualitative_comments_local(text_blocks)
    if setting.ai_provider == 'gemini' and setting.gemini_api_key:
        try:
            joined = '\n'.join(f'[{t}]\n' + '\n'.join(f'- {x}' for x in resps[:60]) for t, resps in text_blocks)
            prompt = (
                f'สรุปผลการประเมินหัวข้อ "{report.title}" เป็นภาษาไทยทางการ แบ่ง 3 หัวข้อคือ\n'
                f'1. คำชื่นชม\n2. ข้อเสนอแนะ\n3. อุปสรรคและปัญหา\n'
                f'โดยสังเคราะห์เป็นข้อๆ กระชับ จากข้อความต่อไปนี้:\n{joined[:6000]}'
            )
            url = f'https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent?key={urllib.parse.quote(setting.gemini_api_key)}'
            payload = json.dumps({'contents': [{'parts': [{'text': prompt}]}]}).encode('utf-8')
            req = urllib.request.Request(url, data=payload, headers={'Content-Type': 'application/json'}, method='POST')
            with urllib.request.urlopen(req, timeout=15) as resp:
                data = json.loads(resp.read().decode('utf-8'))
            ai_txt = data['candidates'][0]['content']['parts'][0]['text'].strip()
            if ai_txt:
                return ai_txt
        except Exception:
            pass
    return local_summary


def analyze_vote_summary_report(report, scope='all', grade_level='', room_code=''):
    """คำนวณสถิติคำถามทุกประเภท + เทียบรายชื่อนักเรียนใน DB เพื่อเช็คผู้ลงคะแนน/ยังไม่ลงคะแนน"""
    scope = (scope or 'all').strip().lower()
    if scope not in ('all', 'grade', 'room'):
        scope = 'all'
    grade_clean = str(grade_level or '').strip()
    room_clean = normalize_room_code(room_code) if room_code else ''

    all_rows = report.get_cached_rows()
    yr = (report.academic_year or '2569').strip() or '2569'
    students_qs = User.objects.filter(role=User.ROLE_STUDENT, academic_year=yr).select_related('classroom').order_by('room_code', 'class_number', 'student_id')
    all_students = list(students_qs)

    by_sid = {}
    by_email = {}
    by_room_num = {}
    by_num_only = {}
    for st in all_students:
        if st.student_id:
            by_sid[str(st.student_id).strip()] = st
        if st.email:
            by_email[st.email.strip().lower()] = st
        rc = normalize_room_code(st.room_code)
        if rc and st.class_number:
            by_room_num[(rc, int(st.class_number))] = st
        if st.class_number:
            by_num_only.setdefault(int(st.class_number), []).append(st)

    if scope == 'room' and room_clean:
        target_students = [s for s in all_students if normalize_room_code(s.room_code) == room_clean]
        scope_label = f'เฉพาะห้อง {target_students[0].room_display if target_students else room_clean}'
    elif scope == 'grade' and grade_clean:
        target_students = [s for s in all_students if s.classroom and str(s.classroom.grade_level) == grade_clean]
        scope_label = f'ระดับชั้น ม.{grade_clean}'
    else:
        target_students = list(all_students)
        scope_label = 'ทั้งหมดทุกห้อง/ทุกระดับ'

    has_identity_cols = bool(
        (report.id_column_name or '').strip()
        or (report.email_column_name or '').strip()
        or (report.number_column_name or '').strip()
    )

    matched_rows = []
    filtered_rows = []
    voted_student_ids = set()
    duplicate_voters = []
    unmatched_rows = []

    def _lookup_row_val(row_dict, col_name):
        if not col_name:
            return ''
        if col_name in row_dict:
            return row_dict[col_name]
        target_norm = normalize_header_text(col_name)
        if target_norm:
            for k, v in row_dict.items():
                if normalize_header_text(k) == target_norm:
                    return v
        return ''

    for idx, row in enumerate(all_rows, start=1):
        st_match = None
        sid_val = extract_student_id(_lookup_row_val(row, report.id_column_name)) if report.id_column_name else ''
        eml_val = str(_lookup_row_val(row, report.email_column_name) or '').strip().lower() if report.email_column_name else ''
        rm_val = normalize_room_code(_lookup_row_val(row, report.room_column_name)) if report.room_column_name else ''
        num_val = extract_class_number(_lookup_row_val(row, report.number_column_name)) if report.number_column_name else 0

        if sid_val and sid_val in by_sid:
            st_match = by_sid[sid_val]
        elif eml_val:
            st_match = by_email.get(eml_val)
            if not st_match:
                esid = extract_student_id(eml_val)
                if esid in by_sid:
                    st_match = by_sid[esid]
        if not st_match and rm_val and num_val:
            st_match = by_room_num.get((rm_val, num_val))
        if not st_match and scope == 'room' and room_clean and num_val:
            st_match = by_room_num.get((room_clean, num_val))
        if not st_match and num_val and not rm_val and not report.room_column_name:
            cands = by_num_only.get(num_val, [])
            if len(cands) == 1:
                st_match = cands[0]

        row_in_scope = True
        if scope == 'room' and room_clean:
            eff_room = normalize_room_code(st_match.room_code) if st_match else rm_val
            row_in_scope = (eff_room == room_clean)
        elif scope == 'grade' and grade_clean:
            eff_grade = str(st_match.classroom.grade_level) if (st_match and st_match.classroom) else ''
            row_in_scope = (eff_grade == grade_clean)

        if not row_in_scope:
            continue

        filtered_rows.append(row)
        if st_match:
            if st_match.id in voted_student_ids:
                duplicate_voters.append({'row_no': idx, 'student': st_match})
            else:
                voted_student_ids.add(st_match.id)
                matched_rows.append({'row_no': idx, 'student': st_match, 'row': row})
        elif has_identity_cols:
            raw_hint = ' | '.join(
                x for x in (
                    str(_lookup_row_val(row, report.id_column_name) or '').strip() if report.id_column_name else '',
                    str(_lookup_row_val(row, report.email_column_name) or '').strip() if report.email_column_name else '',
                    str(_lookup_row_val(row, report.room_column_name) or '').strip() if report.room_column_name else '',
                    str(_lookup_row_val(row, report.number_column_name) or '').strip() if report.number_column_name else '',
                ) if x
            )
            if raw_hint:
                unmatched_rows.append({'row_no': idx, 'hint': raw_hint})

    matched_voters = [m['student'] for m in matched_rows]
    non_voters = [s for s in target_students if s.id not in voted_student_ids]

    q_models = list(report.questions.filter(include_in_report=True).order_by('order_no', 'id'))
    question_results = []
    rating_results = []
    checkbox_results = []
    type_labels_map = dict(VoteSummaryQuestion.TYPE_CHOICES)

    for qm in q_models:
        col = qm.sheet_column_name or qm.title
        raw_vals = [str(_lookup_row_val(r, col) or '').strip() for r in filtered_rows]
        non_empty = [v for v in raw_vals if v]
        n_resp = len(non_empty)
        q_type_label = type_labels_map.get(qm.question_type, qm.question_type)

        if qm.question_type == VoteSummaryQuestion.TYPE_RATING:
            nums = []
            for v in non_empty:
                parsed_v = _parse_rating_value(v)
                if parsed_v is not None:
                    nums.append(parsed_v)

            opt_ints = []
            for o in qm.get_options_list():
                pv = _parse_rating_value(o)
                if pv is not None:
                    opt_ints.append(pv)

            all_scale_vals = nums + opt_ints
            if all_scale_vals:
                min_seen = min(all_scale_vals)
                max_seen = max(all_scale_vals)
                if 1 <= min_seen and max_seen <= 5:
                    scale_min, scale_max = 1, 5
                else:
                    scale_min = max(0, min(1, min_seen))
                    scale_max = min(10, max(5, max_seen))
            else:
                scale_min, scale_max = 1, 5

            counts = {k: 0 for k in range(scale_min, scale_max + 1)}
            for k in nums:
                if scale_min <= k <= scale_max:
                    counts[k] += 1

            n_num = len(nums)
            if n_num > 0:
                mean_val = sum(nums) / n_num
                var_val = sum((x - mean_val) ** 2 for x in nums) / n_num
                sd_val = math.sqrt(var_val)
            else:
                mean_val = 0.0
                sd_val = 0.0
            norm_mean = (
                1.0 + 4.0 * ((mean_val - scale_min) / float(scale_max - scale_min))
                if (scale_max > scale_min and not (scale_min == 1 and scale_max == 5))
                else mean_val
            )
            q_data = {
                'id': qm.id,
                'order_no': qm.order_no,
                'title': qm.title,
                'type': 'rating',
                'type_label': q_type_label,
                'n': n_num,
                'scale_min': scale_min,
                'scale_max': scale_max,
                'counts': counts,
                'percentages': {k: round((counts[k] / n_num) * 100.0, 1) if n_num else 0.0 for k in range(scale_min, scale_max + 1)},
                'mean': round(mean_val, 2),
                'norm_mean': round(norm_mean, 2),
                'sd': round(sd_val, 2),
                'level_label': interpret_rating_mean(mean_val, scale_min, scale_max) if n_num else '-',
                'sd_interpretation': interpret_rating_sd(sd_val) if n_num else '-',
            }
            question_results.append(q_data)
            if n_num > 0:
                rating_results.append(q_data)

        elif qm.question_type in (
            VoteSummaryQuestion.TYPE_RADIO,
            VoteSummaryQuestion.TYPE_DROPDOWN,
            VoteSummaryQuestion.TYPE_MC_GRID,
        ):
            counter = Counter(non_empty)
            opts = qm.get_options_list()
            is_status = _is_status_question_title(qm.title)
            if is_status:
                all_labels = list(dict.fromkeys(list(counter.keys()) + opts))
                ordered_labels = sorted(all_labels, key=_natural_sort_key)
            elif qm.question_type == VoteSummaryQuestion.TYPE_MC_GRID and opts:
                ordered_labels = list(dict.fromkeys(opts + [k for k, _ in counter.most_common()]))
            else:
                ordered_labels = list(dict.fromkeys([k for k, _ in counter.most_common()] + opts))

            items = []
            for lbl in ordered_labels:
                cnt = counter.get(lbl, 0)
                if cnt == 0 and lbl not in opts:
                    continue
                items.append({
                    'label': lbl,
                    'count': cnt,
                    'percent': round((cnt / n_resp) * 100.0, 1) if n_resp else 0.0,
                })
            question_results.append({
                'id': qm.id,
                'order_no': qm.order_no,
                'title': qm.title,
                'type': qm.question_type,
                'type_label': q_type_label,
                'n': n_resp,
                'items': items,
            })

        elif qm.question_type in (VoteSummaryQuestion.TYPE_CHECKBOX, VoteSummaryQuestion.TYPE_CB_GRID):
            opts = qm.get_options_list()
            counter = Counter()
            for v in non_empty:
                for tok in set(_split_checkbox_answer(v, opts)):
                    counter[tok] += 1
            ordered_labels = list(dict.fromkeys(opts + [k for k, _ in counter.most_common()]))
            items = []
            for lbl in ordered_labels:
                cnt = counter.get(lbl, 0)
                items.append({
                    'label': lbl,
                    'count': cnt,
                    'percent': round((cnt / n_resp) * 100.0, 1) if n_resp else 0.0,
                })
            items.sort(key=lambda it: (-it['count'], _natural_sort_key(it['label'])))
            q_data = {
                'id': qm.id,
                'order_no': qm.order_no,
                'title': qm.title,
                'type': qm.question_type,
                'type_label': q_type_label,
                'n': n_resp,
                'items': items,
            }
            question_results.append(q_data)
            checkbox_results.extend(items)

        elif qm.question_type in (VoteSummaryQuestion.TYPE_DATE, VoteSummaryQuestion.TYPE_TIME):
            counter = Counter(non_empty)
            opts = qm.get_options_list()
            all_labels = list(dict.fromkeys(list(counter.keys()) + opts))
            if qm.question_type == VoteSummaryQuestion.TYPE_DATE:
                ordered_labels = sorted(all_labels, key=lambda d: _parse_date_sort_key(d) or (9999, 99, 99, str(d)))
            else:
                ordered_labels = sorted(all_labels, key=lambda t: _parse_time_sort_key(t) or (99, 99, 99, str(t)))
            items = []
            for lbl in ordered_labels:
                cnt = counter.get(lbl, 0)
                if cnt == 0 and lbl not in opts:
                    continue
                items.append({
                    'label': lbl,
                    'count': cnt,
                    'percent': round((cnt / n_resp) * 100.0, 1) if n_resp else 0.0,
                })
            question_results.append({
                'id': qm.id,
                'order_no': qm.order_no,
                'title': qm.title,
                'type': qm.question_type,
                'type_label': q_type_label,
                'n': n_resp,
                'items': items,
            })

        else:
            meaningful = _extract_meaningful_comments(non_empty)
            question_results.append({
                'id': qm.id,
                'order_no': qm.order_no,
                'title': qm.title,
                'type': 'text',
                'type_label': q_type_label,
                'n': len(meaningful),
                'responses': meaningful,
            })

    # จัดอันดับความพึงพอใจ Rating Scale (Top 3 + ต่ำสุด)
    rating_top3 = []
    rating_lowest = []
    if rating_results:
        distinct_norms_desc = sorted({r.get('norm_mean', r['mean']) for r in rating_results}, reverse=True)
        for rank_idx, n_val in enumerate(distinct_norms_desc[:3], start=1):
            tied = [r['title'] for r in rating_results if r.get('norm_mean', r['mean']) == n_val]
            mean_disp = next(r['mean'] for r in rating_results if r.get('norm_mean', r['mean']) == n_val)
            clean_titles = [re.sub(r'^\d+\.\s*', '', t).strip() for t in tied]
            rating_top3.append({'rank': rank_idx, 'mean': mean_disp, 'titles': clean_titles})
        min_norm = min(r.get('norm_mean', r['mean']) for r in rating_results)
        if min_norm < 3.41:
            rating_lowest = [
                re.sub(r'^\d+\.\s*', '', r['title']).strip()
                for r in rating_results if r.get('norm_mean', r['mean']) == min_norm
            ]

    # จัดอันดับ Checkbox ยอดนิยม
    checkbox_top3 = []
    if checkbox_results:
        cb_map = {}
        for it in checkbox_results:
            cb_map[it['label']] = max(cb_map.get(it['label'], 0), it['count'])
        distinct_cb_counts = sorted(set(cb_map.values()), reverse=True)
        for rank_idx, c_val in enumerate(distinct_cb_counts[:3], start=1):
            if c_val <= 0:
                continue
            tied = [lbl for lbl, cnt in cb_map.items() if cnt == c_val]
            checkbox_top3.append({'rank': rank_idx, 'count': c_val, 'labels': tied})

    text_blocks = [(q['title'], q['responses']) for q in question_results if q['type'] == 'text' and q['responses']]
    auto_qual = _group_qualitative_comments_local(text_blocks) if text_blocks else ''

    target_count = len(target_students)
    voted_count = len(matched_voters)
    not_voted_count = len(non_voters)

    return {
        'scope': scope,
        'scope_label': scope_label,
        'total_raw_rows': len(all_rows),
        'total_filtered_rows': len(filtered_rows),
        'has_identity_cols': has_identity_cols,
        'target_students_count': target_count,
        'voted_count': voted_count,
        'not_voted_count': not_voted_count,
        'participation_percent': round((voted_count / target_count) * 100.0, 1) if target_count else 0.0,
        'matched_voters': matched_voters,
        'non_voters': non_voters,
        'duplicate_voters': duplicate_voters,
        'unmatched_rows': unmatched_rows,
        'questions': question_results,
        'has_rating': bool(rating_results),
        'rating_top3': rating_top3,
        'rating_lowest': rating_lowest,
        'checkbox_top3': checkbox_top3,
        'text_blocks': text_blocks,
        'effective_qualitative_summary': (report.qualitative_summary_text or '').strip() or auto_qual,
    }


def render_pie_chart_png(title, total_n, items):
    """วาดแผนภูมิวงกลมสไตล์ Google Forms พร้อมคำบรรยายครบทุกตัวเลือก/ทุกห้อง"""
    W = 1400
    f_title = _load_pil_font(28, bold=True)
    f_sub = _load_pil_font(20, bold=False)
    f_pct = _load_pil_font(20, bold=True)

    legend_items = list(items)
    two_cols = len(legend_items) > 10
    f_lbl = _load_pil_font(17 if two_cols else 20, bold=False)
    line_step = 22 if two_cols else 26
    item_gap = 6 if two_cols else 8

    # วัดความสูงส่วนหัวและคำอธิบาย Legend ล่วงหน้าเพื่อไม่ให้ข้อมูลถูกตัดทิ้ง
    probe_img = PILImage.new('RGB', (W, 64), '#ffffff')
    probe_draw = ImageDraw.Draw(probe_img)
    title_lines = _wrap_text(probe_draw, title, f_title, W - 80)
    y_after_title = 22 + len(title_lines) * 36 + 40

    non_zero = [it for it in legend_items if it['count'] > 0]
    if not non_zero or total_n <= 0:
        H = max(420, y_after_title + 120)
        img = PILImage.new('RGB', (W, H), '#ffffff')
        draw = ImageDraw.Draw(img)
        y_cur = 22
        for ln in title_lines:
            draw.text((40, y_cur), ln, fill='#202124', font=f_title)
            y_cur += 36
        draw.text((40, y_cur), f'คำตอบ {total_n} ข้อ', fill='#5f6368', font=f_sub)
        draw.text((40, y_after_title + 20), 'ยังไม่มีข้อมูลคำตอบ', fill='#64748b', font=f_lbl)
        buf = io.BytesIO()
        img.save(buf, format='PNG')
        return buf.getvalue()

    if two_cols:
        lx_cols = (590, 995)
        col_w = 370
        split_idx = math.ceil(len(legend_items) / 2.0)
        col_lists = [legend_items[:split_idx], legend_items[split_idx:]]
    else:
        lx_cols = (710,)
        col_w = W - 710 - 50
        col_lists = [legend_items]

    col_wrapped = []
    max_col_h = 0
    for c_items in col_lists:
        c_h = 0
        c_entries = []
        for it in c_items:
            lbl_txt = f"{it['label']} ({it['count']}, {it['percent']:g}%)"
            w_lines = _wrap_text(probe_draw, lbl_txt, f_lbl, col_w - 32)
            c_entries.append((it, w_lines))
            c_h += len(w_lines) * line_step + item_gap
        col_wrapped.append(c_entries)
        if c_h > max_col_h:
            max_col_h = c_h

    r = 185 if two_cols else 175
    H = max(560, y_after_title + max(r * 2 + 56, max_col_h + 44))
    img = PILImage.new('RGB', (W, H), '#ffffff')
    draw = ImageDraw.Draw(img)

    y_cur = 22
    for ln in title_lines:
        draw.text((40, y_cur), ln, fill='#202124', font=f_title)
        y_cur += 36
    draw.text((40, y_cur), f'คำตอบ {total_n} ข้อ', fill='#5f6368', font=f_sub)
    y_cur += 40

    color_by_label = {}
    for idx, it in enumerate(legend_items):
        color_by_label[it['label']] = PIE_PALETTE[idx % len(PIE_PALETTE)]

    cx = 295 if two_cols else 360
    cy = max(y_cur + r + 16, y_cur + (H - y_cur) // 2 - 6)
    bbox = [cx - r, cy - r, cx + r, cy + r]

    start_deg = -90.0
    for idx, it in enumerate(non_zero):
        color = color_by_label.get(it['label'], PIE_PALETTE[idx % len(PIE_PALETTE)])
        span = (it['count'] / total_n) * 360.0
        end_deg = start_deg + span
        draw.pieslice(bbox, start=start_deg, end=end_deg, fill=color, outline='#ffffff', width=3)
        if span >= 16:
            mid_rad = math.radians(start_deg + span / 2.0)
            tx = cx + math.cos(mid_rad) * (r * 0.62)
            ty = cy + math.sin(mid_rad) * (r * 0.62)
            pct_txt = f"{it['percent']:g}%"
            tb = draw.textbbox((0, 0), pct_txt, font=f_pct)
            draw.text((tx - (tb[2] - tb[0]) / 2, ty - (tb[3] - tb[1]) / 2), pct_txt, fill='#ffffff', font=f_pct)
        start_deg = end_deg

    # วาด Legend ครบทุกตัวเลือก / ทุกห้อง
    dot_sz = 16 if two_cols else 20
    for col_idx, c_entries in enumerate(col_wrapped):
        lx = lx_cols[col_idx]
        ly = y_cur + 18
        for it, w_lines in c_entries:
            color = color_by_label.get(it['label'], PIE_PALETTE[0])
            draw.ellipse([lx, ly + 3, lx + dot_sz, ly + 3 + dot_sz], fill=color)
            for wln in w_lines:
                draw.text((lx + dot_sz + 10, ly), wln, fill='#202124', font=f_lbl)
                ly += line_step
            ly += item_gap

    buf = io.BytesIO()
    img.save(buf, format='PNG')
    return buf.getvalue()


def render_rating_bar_chart_png(title, total_n, counts_map, bar_color='#b45349'):
    """วาดแผนภูมิแท่งตั้งสเกลเชิงเส้น (1-5, 1-7, 0-10) สไตล์ Google Forms"""
    scale_keys = sorted(int(k) for k in counts_map.keys()) if counts_map else [1, 2, 3, 4, 5]
    n_keys = max(1, len(scale_keys))
    W, H = 1400, 560
    img = PILImage.new('RGB', (W, H), '#ffffff')
    draw = ImageDraw.Draw(img)
    f_title = _load_pil_font(28, bold=True)
    f_sub = _load_pil_font(20, bold=False)
    f_axis = _load_pil_font(18 if n_keys > 6 else 20, bold=False)
    f_val = _load_pil_font(16 if n_keys > 6 else 20, bold=True)

    y_cur = 22
    for ln in _wrap_text(draw, title, f_title, W - 80):
        draw.text((40, y_cur), ln, fill='#202124', font=f_title)
        y_cur += 36
    draw.text((40, y_cur), f'คำตอบ {total_n} ข้อ', fill='#5f6368', font=f_sub)
    y_cur += 46

    left_m, right_m, bottom_m = 110, 45, 55
    top_y = y_cur + 10
    bot_y = H - bottom_m
    plot_h = max(120, bot_y - top_y)
    max_cnt = max(counts_map.values()) if counts_map else 0
    y_max = max(4, math.ceil((max_cnt + 1) / 4.0) * 4) if max_cnt > 0 else 4
    if max_cnt >= 20:
        step = 25
        y_max = max(25, math.ceil(max_cnt / 25.0) * 25)
    elif max_cnt >= 8:
        step = 5
        y_max = math.ceil((max_cnt + 2) / 5.0) * 5
    else:
        step = max(1, y_max // 4)

    for gv in range(0, y_max + 1, step):
        gy = bot_y - (gv / y_max) * plot_h
        draw.line([(left_m, gy), (W - right_m, gy)], fill='#e5e7eb', width=1)
        gt = str(gv)
        gb = draw.textbbox((0, 0), gt, font=f_axis)
        draw.text((left_m - (gb[2] - gb[0]) - 14, gy - 11), gt, fill='#374151', font=f_axis)
    draw.line([(left_m, bot_y), (W - right_m, bot_y)], fill='#1f2937', width=2)

    slot_w = (W - left_m - right_m) / float(n_keys)
    bar_w = min(145, slot_w * 0.58)
    for idx_k, k in enumerate(scale_keys):
        cnt = int(counts_map.get(k, 0) or 0)
        pct = round((cnt / total_n) * 100.0, 1) if total_n else 0.0
        pct_str = f'{pct:g}%'
        cx = left_m + (idx_k + 0.5) * slot_w
        bh = (cnt / y_max) * plot_h if y_max else 0
        if cnt > 0:
            draw.rectangle([cx - bar_w / 2, bot_y - bh, cx + bar_w / 2, bot_y - 1], fill=bar_color)
        lbl = f'{cnt} ({pct_str})' if n_keys <= 7 else f'{cnt}'
        lb = draw.textbbox((0, 0), lbl, font=f_val)
        lw = lb[2] - lb[0]
        if bh >= 42 and lw <= bar_w - 6:
            draw.text((cx - lw / 2, bot_y - bh + 10), lbl, fill='#ffffff', font=f_val)
        else:
            draw.text((cx - lw / 2, bot_y - bh - 30), lbl, fill='#202124', font=f_val)
            draw.line([(cx, bot_y - bh - 6), (cx, bot_y - bh)], fill='#6b7280', width=1)

        kb = draw.textbbox((0, 0), str(k), font=f_axis)
        draw.text((cx - (kb[2] - kb[0]) / 2, bot_y + 12), str(k), fill='#111827', font=f_axis)

    buf = io.BytesIO()
    img.save(buf, format='PNG')
    return buf.getvalue()


def render_checkbox_hbar_chart_png(title, total_n, items, bar_color='#9c340b'):
    """วาดแผนภูมิแท่งแนวนอนสำหรับ Checkbox / Dropdown / Grid / Date / Time (แสดงครบทุกตัวเลือก)"""
    disp_items = list(items)
    n_items = max(1, len(disp_items))
    many = n_items > 12
    row_step = 56 if many else 72
    W = 1400
    H = max(440, 175 + n_items * row_step)
    img = PILImage.new('RGB', (W, H), '#ffffff')
    draw = ImageDraw.Draw(img)
    f_title = _load_pil_font(28, bold=True)
    f_sub = _load_pil_font(20, bold=False)
    f_lbl = _load_pil_font(17 if many else 19, bold=False)
    f_val = _load_pil_font(17 if many else 19, bold=True)

    y_cur = 22
    for ln in _wrap_text(draw, title, f_title, W - 80):
        draw.text((40, y_cur), ln, fill='#202124', font=f_title)
        y_cur += 36
    draw.text((40, y_cur), f'คำตอบ {total_n} ข้อ', fill='#5f6368', font=f_sub)
    y_cur += 44

    left_m, right_m, bottom_m = 360, 145, 50
    top_y = y_cur
    bot_y = H - bottom_m
    plot_w = max(200, W - left_m - right_m)
    max_cnt = max((it['count'] for it in disp_items), default=0)
    x_max = max(5, math.ceil((max_cnt + 2) / 5.0) * 5)
    if max_cnt >= 40:
        step = 50
        x_max = max(50, math.ceil(max_cnt / 50.0) * 50)
    elif max_cnt >= 15:
        step = 10
        x_max = math.ceil((max_cnt + 3) / 10.0) * 10
    else:
        step = max(1, x_max // 4)

    for gv in range(0, x_max + 1, step):
        gx = left_m + (gv / x_max) * plot_w
        draw.line([(gx, top_y), (gx, bot_y)], fill='#e5e7eb', width=1)
        gt = str(gv)
        gb = draw.textbbox((0, 0), gt, font=f_lbl)
        draw.text((gx - (gb[2] - gb[0]) / 2, bot_y + 10), gt, fill='#374151', font=f_lbl)
    draw.line([(left_m, top_y), (left_m, bot_y)], fill='#1f2937', width=2)

    row_h = (bot_y - top_y) / max(1, len(disp_items))
    bar_h = min(40 if many else 44, row_h * 0.62)
    lbl_line_h = 20 if many else 24
    for idx, it in enumerate(disp_items):
        cy = top_y + (idx + 0.5) * row_h
        wrapped = _wrap_text(draw, it['label'], f_lbl, left_m - 55)[:2]
        ty = cy - (len(wrapped) * lbl_line_h) / 2
        for wln in wrapped:
            wb = draw.textbbox((0, 0), wln, font=f_lbl)
            draw.text((left_m - (wb[2] - wb[0]) - 14, ty), wln, fill='#111827', font=f_lbl)
            ty += lbl_line_h
        cnt = int(it['count'] or 0)
        bw = (cnt / x_max) * plot_w if x_max else 0
        if cnt > 0:
            draw.rectangle([left_m + 1, cy - bar_h / 2, left_m + bw, cy + bar_h / 2], fill=bar_color)
        pct_str = f"{it['percent']:g}%"
        val_txt = f"{cnt} ({pct_str})"
        draw.text((left_m + bw + 12, cy - 11), val_txt, fill='#202124', font=f_val)

    buf = io.BytesIO()
    img.save(buf, format='PNG')
    return buf.getvalue()


def _set_docx_font_thai(run, size_pt=14, bold=False, color_rgb=None):
    run.font.name = 'TH Sarabun New'
    rpr = run._element.get_or_add_rPr()
    rfonts = rpr.find(qn('w:rFonts'))
    if rfonts is None:
        rfonts = OxmlElement('w:rFonts')
        rpr.append(rfonts)
    for attr in ('w:ascii', 'w:hAnsi', 'w:cs'):
        rfonts.set(qn(attr), 'TH Sarabun New')
    run.font.size = Pt(size_pt)
    run.bold = bold
    if color_rgb:
        run.font.color.rgb = RGBColor(*color_rgb)


def _docx_add_para(doc, text, size_pt=14, bold=False, align=WD_ALIGN_PARAGRAPH.LEFT, color_rgb=None, space_after=4):
    p = doc.add_paragraph()
    p.alignment = align
    p.paragraph_format.space_after = Pt(space_after)
    p.paragraph_format.space_before = Pt(0)
    run = p.add_run(text)
    _set_docx_font_thai(run, size_pt=size_pt, bold=bold, color_rgb=color_rgb)
    return p


def _docx_clear_table_borders(tbl):
    tbl_pr = tbl._tbl.tblPr
    borders = tbl_pr.find(qn('w:tblBorders'))
    if borders is not None:
        tbl_pr.remove(borders)
    borders = OxmlElement('w:tblBorders')
    for edge in ('top', 'left', 'bottom', 'right', 'insideH', 'insideV'):
        el = OxmlElement(f'w:{edge}')
        el.set(qn('w:val'), 'none')
        borders.append(el)
    tbl_pr.append(borders)


def _docx_cover_images(doc, cover_images):
    """จัดเรียงรูปภาพหน้าปกตรงกลางกระดาษ โดยความสูงรวมไม่เกิน 40% ของหน้า A4"""
    valid_paths = []
    for ci in cover_images:
        try:
            if ci.image and os.path.exists(ci.image.path):
                valid_paths.append(ci.image.path)
        except Exception:
            pass
    if not valid_paths:
        return

    def _add_row(paths_row, col_max_w_in, row_max_h_in):
        tbl = doc.add_table(rows=1, cols=len(paths_row))
        tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
        _docx_clear_table_borders(tbl)
        for idx, pth in enumerate(paths_row):
            cell = tbl.cell(0, idx)
            p = cell.paragraphs[0]
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p.paragraph_format.space_before = Pt(0)
            p.paragraph_format.space_after = Pt(2)
            w_in, h_in = _scale_image_dims(pth, col_max_w_in, row_max_h_in)
            if w_in and h_in:
                try:
                    p.add_run().add_picture(pth, width=Inches(w_in), height=Inches(h_in))
                except Exception:
                    pass

    n = len(valid_paths)
    # A4 height = 11.69 in; 40% = 4.67 in -> จำกัดรวม <= 4.1 in และจัดกึ่งกลาง
    if n == 1:
        _add_row([valid_paths[0]], 5.4, 4.1)
    elif n == 2:
        _add_row(valid_paths, 2.6, 4.0)
    elif n == 3:
        _add_row([valid_paths[0]], 5.2, 1.95)
        _add_row(valid_paths[1:], 2.55, 1.95)
    else:
        num_rows = math.ceil(n / 2.0)
        row_max_h = min(1.95, 4.0 / max(1, num_rows))
        for i in range(0, n, 2):
            chunk = valid_paths[i:i + 2]
            w_col = 5.2 if len(chunk) == 1 else 2.55
            _add_row(chunk, w_col, row_max_h)


def build_vote_summary_docx(report, analysis):
    """สร้างไฟล์ Word (.docx) รายงานสรุปผลการลงคะแนนตามลำดับหน้ามาตรฐานโรงเรียนเทพศิรินทร์"""
    doc = Document()
    for sec in doc.sections:
        sec.page_width = Inches(8.27)
        sec.page_height = Inches(11.69)
        sec.top_margin = Inches(0.55)
        sec.bottom_margin = Inches(0.55)
        sec.left_margin = Inches(0.7)
        sec.right_margin = Inches(0.7)

    # หน้า 1: หน้าปก (ตราโรงเรียนเทพศิรินทร์ + รูปภาพตรงกลางไม่เกิน 40% ของกระดาษ)
    logo_path = _resolve_cover_logo_path(report)
    if logo_path:
        try:
            w_in, h_in = _scale_image_dims(logo_path, 1.35, 1.35)
            if w_in and h_in:
                p_logo = doc.add_paragraph()
                p_logo.alignment = WD_ALIGN_PARAGRAPH.CENTER
                p_logo.paragraph_format.space_after = Pt(4)
                p_logo.add_run().add_picture(logo_path, width=Inches(w_in), height=Inches(h_in))
        except Exception:
            pass

    _docx_add_para(doc, 'รายงานผลการประเมิน', size_pt=22, bold=True, align=WD_ALIGN_PARAGRAPH.CENTER, color_rgb=(20, 83, 45), space_after=2)
    _docx_add_para(doc, report.title, size_pt=19, bold=True, align=WD_ALIGN_PARAGRAPH.CENTER, space_after=2)
    if report.subtitle:
        _docx_add_para(doc, report.subtitle, size_pt=17, bold=True, align=WD_ALIGN_PARAGRAPH.CENTER, color_rgb=(30, 58, 138), space_after=6)
    if analysis.get('scope') != 'all':
        _docx_add_para(doc, f"ขอบเขตการสรุปผล: {analysis['scope_label']}", size_pt=14, bold=True, align=WD_ALIGN_PARAGRAPH.CENTER, color_rgb=(180, 83, 9), space_after=6)

    cover_imgs = list(report.cover_images.order_by('order_no', 'id'))
    if cover_imgs:
        _docx_cover_images(doc, cover_imgs)
        doc.add_paragraph().paragraph_format.space_after = Pt(4)

    if report.event_date_text:
        _docx_add_para(doc, report.event_date_text, size_pt=15, bold=True, align=WD_ALIGN_PARAGRAPH.CENTER, space_after=2)
    if report.organization_name:
        _docx_add_para(doc, report.organization_name, size_pt=16, bold=True, align=WD_ALIGN_PARAGRAPH.CENTER, space_after=4)
    if report.prepared_by:
        _docx_add_para(doc, 'จัดทำโดย', size_pt=14, bold=True, align=WD_ALIGN_PARAGRAPH.CENTER, space_after=1)
        _docx_add_para(doc, report.prepared_by, size_pt=15, bold=True, align=WD_ALIGN_PARAGRAPH.CENTER, space_after=6)

    status_questions, eval_questions = _split_status_and_eval_questions(analysis['questions'])
    has_summary_page = bool(analysis.get('rating_top3') or analysis.get('checkbox_top3') or (analysis.get('effective_qualitative_summary') or '').strip())
    has_ref_page = bool(analysis.get('text_blocks'))

    # หน้า 2: เกณฑ์ และ สถานะผู้ประเมิน
    if analysis.get('has_rating') or status_questions:
        doc.add_page_break()

    if analysis.get('has_rating'):
        tbl = doc.add_table(rows=6, cols=3)
        tbl.style = 'Table Grid'
        tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
        criteria_rows = [
            ('เกณฑ์การให้คะแนน', 'ระดับคะแนน', 'ระดับการประเมิน'),
            ('มากที่สุด', '5', '4.21 - 5.00'),
            ('มาก', '4', '3.41 - 4.20'),
            ('ปานกลาง', '3', '2.61 - 3.40'),
            ('น้อย', '2', '1.81 - 2.60'),
            ('น้อยที่สุด', '1', '1.00 - 1.80'),
        ]
        for r_idx, row_vals in enumerate(criteria_rows):
            for c_idx, txt in enumerate(row_vals):
                cell = tbl.cell(r_idx, c_idx)
                p = cell.paragraphs[0]
                p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                run = p.add_run(txt)
                _set_docx_font_thai(run, size_pt=14, bold=(r_idx == 0))
        doc.add_paragraph().paragraph_format.space_after = Pt(4)

    for q in status_questions:
        png_bytes = render_pie_chart_png(q['title'], q['n'], q['items'])
        w_in, h_in = _scale_image_dims(io.BytesIO(png_bytes), 6.5, 5.2)
        p_img = doc.add_paragraph()
        p_img.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p_img.paragraph_format.space_after = Pt(4)
        if w_in and h_in:
            p_img.add_run().add_picture(io.BytesIO(png_bytes), width=Inches(w_in), height=Inches(h_in))
        else:
            p_img.add_run().add_picture(io.BytesIO(png_bytes), width=Inches(6.4))

    # หน้า 3 - N: ข้อคำถามประเมิน หน้าละ 2 ข้อ (2 กราฟต่อหน้า)
    bar_hex = (report.chart_color_hex or '#b45349').strip()
    if eval_questions:
        doc.add_page_break()
        for idx, q in enumerate(eval_questions):
            if q['type'] == 'radio':
                png_bytes = render_pie_chart_png(q['title'], q['n'], q['items'])
            elif q['type'] == 'rating':
                png_bytes = render_rating_bar_chart_png(q['title'], q['n'], q['counts'], bar_color=bar_hex)
            else:
                png_bytes = render_checkbox_hbar_chart_png(q['title'], q['n'], q['items'], bar_color=bar_hex)

            w_in, h_in = _scale_image_dims(io.BytesIO(png_bytes), 6.3, 3.75)
            p_img = doc.add_paragraph()
            p_img.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p_img.paragraph_format.space_after = Pt(2)
            if w_in and h_in:
                p_img.add_run().add_picture(io.BytesIO(png_bytes), width=Inches(w_in), height=Inches(h_in))
            else:
                p_img.add_run().add_picture(io.BytesIO(png_bytes), width=Inches(6.2))

            if q['type'] == 'rating':
                scale_max = q.get('scale_max', 5)
                scale_note = f' (เต็ม {scale_max})' if scale_max != 5 else ''
                _docx_add_para(
                    doc,
                    f"ค่าเฉลี่ย {q['mean']}{scale_note} ระดับ {q['level_label']} ส่วนเบี่ยงเบนมาตรฐาน {q['sd']} มีการเลือกที่ {q['sd_interpretation']}",
                    size_pt=14,
                    bold=True,
                    align=WD_ALIGN_PARAGRAPH.CENTER,
                    space_after=6,
                )

            is_pair_end = (idx % 2 == 1)
            has_more_eval = (idx < len(eval_questions) - 1)
            if is_pair_end and has_more_eval:
                doc.add_page_break()

    # หน้า N+1: สรุปความพึงพอใจ (ลำดับละ 1 บรรทัด) และ สรุปคำชื่นชม ข้อเสนอแนะ อุปสรรค และปัญหา
    if has_summary_page:
        doc.add_page_break()
        if analysis.get('rating_top3'):
            _docx_add_para(doc, 'สรุปความพึงพอใจดังนี้', size_pt=16, bold=True, space_after=3)
            _docx_add_para(doc, 'ความพึงพอใจที่ผู้ตอบพอใจมากที่สุด', size_pt=14, bold=True, space_after=2)
            for item in analysis['rating_top3']:
                _docx_add_para(doc, f"ลำดับที่ {item['rank']} {', '.join(item['titles'])}", size_pt=14, space_after=2)
            low_txt = ', '.join(analysis['rating_lowest']) if analysis['rating_lowest'] else '-'
            _docx_add_para(doc, f'ความพึงพอใจที่ผู้ตอบพอใจน้อยที่สุด {low_txt}', size_pt=14, space_after=6)

        if analysis.get('checkbox_top3'):
            _docx_add_para(doc, 'สรุปรายการที่ได้รับความนิยมสูงสุด (Checkbox)', size_pt=16, bold=True, space_after=3)
            for item in analysis['checkbox_top3']:
                _docx_add_para(doc, f"ลำดับที่ {item['rank']} {', '.join(item['labels'])} ({item['count']} คน)", size_pt=14, space_after=2)

        qual_txt = (analysis.get('effective_qualitative_summary') or '').strip()
        if qual_txt:
            _docx_add_para(doc, 'สรุป คำชื่นชม ข้อเสนอแนะ อุปสรรค และปัญหา', size_pt=16, bold=True, space_after=4)
            for line in qual_txt.splitlines():
                _docx_add_para(doc, line, size_pt=14, space_after=2)

    # หน้า N+2: ข้อมูลอ้างอิง
    if has_ref_page:
        doc.add_page_break()
        _docx_add_para(doc, 'ข้อมูลอ้างอิง', size_pt=16, bold=True, space_after=4)
        for col_title, resps in analysis['text_blocks']:
            _docx_add_para(doc, col_title, size_pt=14, bold=True, space_after=2)
            for txt in resps:
                _docx_add_para(doc, f'• {txt}', size_pt=13, space_after=1)

    out = io.BytesIO()
    doc.save(out)
    out.seek(0)
    return out


def _register_reportlab_thai_fonts():
    reg, bold = find_thai_font_paths()
    reg_name = 'Helvetica'
    bold_name = 'Helvetica-Bold'
    if reg:
        try:
            pdfmetrics.registerFont(TTFont('Comsc4Thai', reg))
            reg_name = 'Comsc4Thai'
            if bold and bold != reg:
                pdfmetrics.registerFont(TTFont('Comsc4ThaiBold', bold))
                bold_name = 'Comsc4ThaiBold'
            else:
                bold_name = 'Comsc4Thai'
        except Exception:
            pass
    return reg_name, bold_name


def build_vote_summary_pdf(report, analysis):
    """สร้างไฟล์ PDF รายงานสรุปผลการลงคะแนนพร้อมฟอนต์ไทยและกราฟ"""
    reg_font, bold_font = _register_reportlab_thai_fonts()
    out = io.BytesIO()
    doc = SimpleDocTemplate(
        out,
        pagesize=A4,
        leftMargin=1.8 * cm,
        rightMargin=1.8 * cm,
        topMargin=1.5 * cm,
        bottomMargin=1.5 * cm,
        title=report.title,
    )

    st_center_lg = ParagraphStyle('CenterLg', fontName=bold_font, fontSize=18, leading=24, alignment=TA_CENTER, textColor=rl_colors.HexColor('#14532d'))
    st_title = ParagraphStyle('TitleMain', fontName=bold_font, fontSize=16, leading=22, alignment=TA_CENTER)
    st_sub = ParagraphStyle('SubMain', fontName=bold_font, fontSize=14, leading=20, alignment=TA_CENTER, textColor=rl_colors.HexColor('#1e3a8a'))
    st_center = ParagraphStyle('CenterSm', fontName=bold_font, fontSize=12, leading=18, alignment=TA_CENTER)
    st_h2 = ParagraphStyle('H2Thai', fontName=bold_font, fontSize=13, leading=19, alignment=TA_LEFT, textColor=rl_colors.HexColor('#0f172a'))
    st_body = ParagraphStyle('BodyThai', fontName=reg_font, fontSize=11, leading=16, alignment=TA_LEFT)
    st_stat = ParagraphStyle('StatThai', fontName=bold_font, fontSize=11, leading=16, alignment=TA_CENTER, textColor=rl_colors.HexColor('#1e293b'))
    st_tbl = ParagraphStyle('TblThai', fontName=reg_font, fontSize=10.5, leading=14, alignment=TA_LEFT)
    st_tbl_c = ParagraphStyle('TblThaiC', fontName=reg_font, fontSize=10.5, leading=14, alignment=TA_CENTER)
    st_tbl_h = ParagraphStyle('TblThaiH', fontName=bold_font, fontSize=11, leading=15, alignment=TA_CENTER)

    story = []

    def _safe_p(txt):
        return (str(txt or '').replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;'))

    def _rl_img_scaled(path_or_buf, max_w_cm=15.5, max_h_cm=8.5):
        im = PILImage.open(path_or_buf)
        iw, ih = im.size
        if iw <= 0 or ih <= 0:
            return None
        w_pt = max_w_cm * cm
        h_pt = w_pt * (ih / iw)
        if h_pt > max_h_cm * cm:
            h_pt = max_h_cm * cm
            w_pt = h_pt * (iw / ih)
        if hasattr(path_or_buf, 'seek'):
            path_or_buf.seek(0)
        return RLImage(path_or_buf, width=w_pt, height=h_pt)

    # หน้า 1: หน้าปก (ตราโรงเรียนเทพศิรินทร์ + รูปภาพตรงกลางไม่เกิน 40% ของกระดาษ)
    logo_path = _resolve_cover_logo_path(report)
    if logo_path:
        try:
            logo_rl = _rl_img_scaled(logo_path, max_w_cm=3.2, max_h_cm=3.2)
            if logo_rl:
                logo_rl.hAlign = 'CENTER'
                story.append(logo_rl)
                story.append(Spacer(1, 6))
        except Exception:
            pass

    story.append(Paragraph('รายงานผลการประเมิน', st_center_lg))
    story.append(Paragraph(_safe_p(report.title), st_title))
    if report.subtitle:
        story.append(Paragraph(_safe_p(report.subtitle), st_sub))
    if analysis.get('scope') != 'all':
        story.append(Paragraph(_safe_p(f"ขอบเขตการสรุปผล: {analysis['scope_label']}"), st_center))
    story.append(Spacer(1, 8))

    cover_imgs = list(report.cover_images.order_by('order_no', 'id'))
    valid_cover_paths = []
    for ci in cover_imgs:
        try:
            if ci.image and os.path.exists(ci.image.path):
                valid_cover_paths.append(ci.image.path)
        except Exception:
            pass

    # A4 height = 29.7 cm; 40% = 11.88 cm -> จำกัดรวม <= 10.4 cm และจัดกึ่งกลาง
    if len(valid_cover_paths) == 1:
        im_rl = _rl_img_scaled(valid_cover_paths[0], max_w_cm=13.7, max_h_cm=10.4)
        if im_rl:
            im_rl.hAlign = 'CENTER'
            story.append(im_rl)
    elif len(valid_cover_paths) == 2:
        row_imgs = [im for im in (_rl_img_scaled(p, max_w_cm=6.6, max_h_cm=10.0) for p in valid_cover_paths) if im]
        if row_imgs:
            t = Table([row_imgs], colWidths=[7.2 * cm] * len(row_imgs))
            t.hAlign = 'CENTER'
            story.append(t)
    elif len(valid_cover_paths) == 3:
        im_top = _rl_img_scaled(valid_cover_paths[0], max_w_cm=13.2, max_h_cm=5.0)
        if im_top:
            im_top.hAlign = 'CENTER'
            story.append(im_top)
            story.append(Spacer(1, 4))
        row_imgs = [im for im in (_rl_img_scaled(p, max_w_cm=6.5, max_h_cm=5.0) for p in valid_cover_paths[1:]) if im]
        if row_imgs:
            t = Table([row_imgs], colWidths=[7.2 * cm] * len(row_imgs))
            t.hAlign = 'CENTER'
            story.append(t)
    elif valid_cover_paths:
        num_rows = math.ceil(len(valid_cover_paths) / 2.0)
        per_row_h = min(5.0, 10.2 / max(1, num_rows))
        for i in range(0, len(valid_cover_paths), 2):
            chunk = valid_cover_paths[i:i + 2]
            max_w = 13.2 if len(chunk) == 1 else 6.5
            row_imgs = [im for im in (_rl_img_scaled(p, max_w_cm=max_w, max_h_cm=per_row_h) for p in chunk) if im]
            if row_imgs:
                t = Table([row_imgs], colWidths=[14.4 * cm / len(row_imgs)] * len(row_imgs))
                t.hAlign = 'CENTER'
                story.append(t)
                story.append(Spacer(1, 4))

    story.append(Spacer(1, 10))
    if report.event_date_text:
        story.append(Paragraph(_safe_p(report.event_date_text), st_center))
    if report.organization_name:
        story.append(Paragraph(_safe_p(report.organization_name), st_center))
    if report.prepared_by:
        story.append(Paragraph('จัดทำโดย', st_center))
        story.append(Paragraph(_safe_p(report.prepared_by), st_center))

    status_questions, eval_questions = _split_status_and_eval_questions(analysis['questions'])
    has_summary_page = bool(analysis.get('rating_top3') or analysis.get('checkbox_top3') or (analysis.get('effective_qualitative_summary') or '').strip())
    has_ref_page = bool(analysis.get('text_blocks'))

    # หน้า 2: เกณฑ์ และ สถานะผู้ประเมิน
    if analysis.get('has_rating') or status_questions:
        story.append(PageBreak())

    if analysis.get('has_rating'):
        crit_data = [
            [Paragraph('เกณฑ์การให้คะแนน', st_tbl_h), Paragraph('ระดับคะแนน', st_tbl_h), Paragraph('ระดับการประเมิน', st_tbl_h)],
            [Paragraph('มากที่สุด', st_tbl_c), Paragraph('5', st_tbl_c), Paragraph('4.21 - 5.00', st_tbl_c)],
            [Paragraph('มาก', st_tbl_c), Paragraph('4', st_tbl_c), Paragraph('3.41 - 4.20', st_tbl_c)],
            [Paragraph('ปานกลาง', st_tbl_c), Paragraph('3', st_tbl_c), Paragraph('2.61 - 3.40', st_tbl_c)],
            [Paragraph('น้อย', st_tbl_c), Paragraph('2', st_tbl_c), Paragraph('1.81 - 2.60', st_tbl_c)],
            [Paragraph('น้อยที่สุด', st_tbl_c), Paragraph('1', st_tbl_c), Paragraph('1.00 - 1.80', st_tbl_c)],
        ]
        crit_tbl = Table(crit_data, colWidths=[5.5 * cm, 4.0 * cm, 5.5 * cm])
        crit_tbl.setStyle(TableStyle([
            ('GRID', (0, 0), (-1, -1), 0.6, rl_colors.grey),
            ('BACKGROUND', (0, 0), (-1, 0), rl_colors.HexColor('#f1f5f9')),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ]))
        story.append(crit_tbl)
        story.append(Spacer(1, 10))

    for q in status_questions:
        png_bytes = render_pie_chart_png(q['title'], q['n'], q['items'])
        im_rl = _rl_img_scaled(io.BytesIO(png_bytes), max_w_cm=16.5, max_h_cm=14.0)
        if im_rl:
            im_rl.hAlign = 'CENTER'
            story.append(im_rl)
            story.append(Spacer(1, 6))

    # หน้า 3 - N: ข้อคำถามประเมิน หน้าละ 2 ข้อ
    bar_hex = (report.chart_color_hex or '#b45349').strip()
    if eval_questions:
        story.append(PageBreak())
        for idx, q in enumerate(eval_questions):
            if q['type'] == 'radio':
                png_bytes = render_pie_chart_png(q['title'], q['n'], q['items'])
            elif q['type'] == 'rating':
                png_bytes = render_rating_bar_chart_png(q['title'], q['n'], q['counts'], bar_color=bar_hex)
            else:
                png_bytes = render_checkbox_hbar_chart_png(q['title'], q['n'], q['items'], bar_color=bar_hex)

            im_rl = _rl_img_scaled(io.BytesIO(png_bytes), max_w_cm=16.5, max_h_cm=9.5)
            if im_rl:
                im_rl.hAlign = 'CENTER'
                story.append(im_rl)

            if q['type'] == 'rating':
                scale_max = q.get('scale_max', 5)
                scale_note = f' (เต็ม {scale_max})' if scale_max != 5 else ''
                story.append(Paragraph(
                    _safe_p(f"ค่าเฉลี่ย {q['mean']}{scale_note} ระดับ {q['level_label']} ส่วนเบี่ยงเบนมาตรฐาน {q['sd']} มีการเลือกที่ {q['sd_interpretation']}"),
                    st_stat,
                ))
            story.append(Spacer(1, 8))

            is_pair_end = (idx % 2 == 1)
            has_more_eval = (idx < len(eval_questions) - 1)
            if is_pair_end and has_more_eval:
                story.append(PageBreak())

    # หน้า N+1: สรุปความพึงพอใจ (ลำดับละ 1 บรรทัด) และ สรุปคำชื่นชม ข้อเสนอแนะ อุปสรรค และปัญหา
    if has_summary_page:
        story.append(PageBreak())
        if analysis.get('rating_top3'):
            story.append(Paragraph('สรุปความพึงพอใจดังนี้', st_h2))
            story.append(Paragraph('ความพึงพอใจที่ผู้ตอบพอใจมากที่สุด', st_h2))
            for item in analysis['rating_top3']:
                story.append(Paragraph(_safe_p(f"ลำดับที่ {item['rank']} {', '.join(item['titles'])}"), st_body))
            low_txt = ', '.join(analysis['rating_lowest']) if analysis['rating_lowest'] else '-'
            story.append(Paragraph(_safe_p(f'ความพึงพอใจที่ผู้ตอบพอใจน้อยที่สุด {low_txt}'), st_body))
            story.append(Spacer(1, 8))

        if analysis.get('checkbox_top3'):
            story.append(Paragraph('สรุปรายการที่ได้รับความนิยมสูงสุด (Checkbox)', st_h2))
            for item in analysis['checkbox_top3']:
                story.append(Paragraph(_safe_p(f"ลำดับที่ {item['rank']} {', '.join(item['labels'])} ({item['count']} คน)"), st_body))
            story.append(Spacer(1, 8))

        qual_txt = (analysis.get('effective_qualitative_summary') or '').strip()
        if qual_txt:
            story.append(Paragraph('สรุป คำชื่นชม ข้อเสนอแนะ อุปสรรค และปัญหา', st_h2))
            for line in qual_txt.splitlines():
                story.append(Paragraph(_safe_p(line) or '&nbsp;', st_body))
            story.append(Spacer(1, 8))

    # หน้า N+2: ข้อมูลอ้างอิง
    if has_ref_page:
        story.append(PageBreak())
        story.append(Paragraph('ข้อมูลอ้างอิง', st_h2))
        for col_title, resps in analysis['text_blocks']:
            story.append(Paragraph(_safe_p(col_title), st_h2))
            for txt in resps:
                story.append(Paragraph(_safe_p(f'• {txt}'), st_body))
            story.append(Spacer(1, 6))

    doc.build(story)
    out.seek(0)
    return out
