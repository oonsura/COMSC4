"""Finance extras: first-advisor signature, inter-account transfer, per-student fee collections & LINE summaries."""
from datetime import date
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from core.models import (
    HomeroomAdvisor,
    HomeroomAuditLog,
    HomeroomBankAccount,
    HomeroomFeeCollection,
    HomeroomFeePayment,
    HomeroomFinanceEntry,
)
from .audit import log_homeroom_audit


def get_first_advisor_signature(cur_yr, hr_code):
    """ดึงข้อมูลครูที่ปรึกษาคนแรกคนเดียวสำหรับลงชื่อท้ายรายงานบัญชีห้อง"""
    if not hr_code:
        return None
    advisors = list(
        HomeroomAdvisor.objects.filter(
            academic_year=str(cur_yr),
            room_code=str(hr_code),
        ).order_by('order_no', 'id')
    )
    for adv in advisors:
        if (adv.full_name or '').strip():
            return adv
    return advisors[0] if advisors else None


@transaction.atomic
def transfer_between_homeroom_accounts(
    cur_yr,
    hr_code,
    direction,
    entry_date,
    amount,
    description='',
    note='',
    receipt_file=None,
    actor=None,
):
    """โอน/เบิกชดเชยระหว่างบัญชีเงินห้อง (deposit) และบัญชีเงินสำรองจ่าย (advance) พร้อมลงคู่รายการอัตโนมัติ"""
    amt = Decimal(amount or 0).quantize(Decimal('0.01'))
    if amt <= 0:
        raise ValueError('จำนวนเงินต้องมากกว่า 0 บาท')

    if direction == 'advance_to_deposit':
        src_type = HomeroomBankAccount.TYPE_ADVANCE
        dst_type = HomeroomBankAccount.TYPE_DEPOSIT
        default_desc = 'นำส่ง/โอนเงินเข้าบัญชีเงินห้อง (จากบัญชีเงินสำรองจ่าย)'
    else:
        src_type = HomeroomBankAccount.TYPE_DEPOSIT
        dst_type = HomeroomBankAccount.TYPE_ADVANCE
        default_desc = 'เบิกชดเชยจากบัญชีเงินห้องเข้าบัญชีเงินสำรองจ่าย'

    src_acct, _ = HomeroomBankAccount.objects.get_or_create(
        academic_year=cur_yr, room_code=hr_code, account_type=src_type,
    )
    dst_acct, _ = HomeroomBankAccount.objects.get_or_create(
        academic_year=cur_yr, room_code=hr_code, account_type=dst_type,
    )

    desc_clean = (description or '').strip()[:260] or default_desc
    note_clean = (note or '').strip()[:240]
    src_note = f'โอนไปยัง{dst_acct.get_account_type_display()}' + (f' · {note_clean}' if note_clean else '')
    dst_note = f'รับโอนจาก{src_acct.get_account_type_display()}' + (f' · {note_clean}' if note_clean else '')

    out_entry = HomeroomFinanceEntry.objects.create(
        account=src_acct,
        entry_date=entry_date,
        description=f'[โอนออก] {desc_clean}'[:300],
        income=Decimal('0.00'),
        expense=amt,
        note=src_note[:300],
        receipt_image=receipt_file,
        created_by=actor if (actor and actor.is_authenticated) else None,
    )
    in_entry = HomeroomFinanceEntry.objects.create(
        account=dst_acct,
        entry_date=entry_date,
        description=f'[รับโอน] {desc_clean}'[:300],
        income=amt,
        expense=Decimal('0.00'),
        note=dst_note[:300],
        created_by=actor if (actor and actor.is_authenticated) else None,
    )
    # แชร์ path รูปสลิปเดียวกันให้รายการฝั่งรับ (ถ้ามี)
    if out_entry.receipt_image:
        in_entry.receipt_image = out_entry.receipt_image.name
        in_entry.save(update_fields=['receipt_image'])

    log_homeroom_audit(
        cur_yr,
        hr_code,
        HomeroomAuditLog.MODULE_FINANCE,
        'transfer_between_accounts',
        f'โอน/เบิกชดเชย {amt:,.2f} บาท ({src_acct.get_account_type_display()} -> {dst_acct.get_account_type_display()})',
        detail=f'รายการ: {desc_clean} | วันที่: {entry_date.isoformat()}',
        actor=actor,
    )
    return out_entry, in_entry


def build_single_fee_collection_summary(col, room_label, students):
    """คำนวณสรุปงวดเก็บเงินห้อง 1 รอบ พร้อมสถานะรายคนและข้อความสำหรับส่ง LINE"""
    pay_map = {p.student_id: p for p in col.payments.select_related('student').all()}
    student_rows = []
    paid_list = []
    unpaid_list = []
    total_collected = Decimal('0.00')
    default_amt = Decimal(col.amount_per_student or 0).quantize(Decimal('0.01'))

    for st in students:
        p = pay_map.get(st.id)
        is_paid = bool(p and p.is_paid)
        amt = Decimal(p.paid_amount if (p and p.paid_amount) else default_amt).quantize(Decimal('0.01')) if is_paid else Decimal('0.00')
        if is_paid:
            paid_list.append(st)
            total_collected += amt
        else:
            unpaid_list.append(st)
        student_rows.append({
            'student': st,
            'payment': p,
            'is_paid': is_paid,
            'paid_amount': amt,
            'paid_amount_fmt': f'{amt:,.2f}',
            'note': p.note if p else '',
        })

    already_deposited = Decimal(col.deposited_amount or 0).quantize(Decimal('0.01'))
    pending_deposit = max(Decimal('0.00'), total_collected - already_deposited)

    due_str = f' (กำหนด {col.due_date.strftime("%d/%m/%Y")})' if col.due_date else ''
    lines = [f'แจ้งติดตามเก็บเงินห้อง {room_label}: {col.title}{due_str}']
    lines.append(f'ยอดคนละ {default_amt:,.2f} บาท · ชำระแล้ว {len(paid_list)}/{len(students)} คน (ค้าง {len(unpaid_list)} คน)')
    if unpaid_list:
        lines.append('รายชื่อผู้ที่ยังค้างชำระ:')
        for idx, st in enumerate(unpaid_list, start=1):
            lines.append(f'{idx}. เลขที่ {st.class_number or "-"} {st.get_full_name()}')
    else:
        lines.append('สมาชิกทุกคนชำระครบถ้วนแล้ว')

    return {
        'collection': col,
        'rows': student_rows,
        'paid_count': len(paid_list),
        'unpaid_count': len(unpaid_list),
        'total_students': len(students),
        'total_collected': total_collected,
        'total_collected_fmt': f'{total_collected:,.2f}',
        'already_deposited': already_deposited,
        'already_deposited_fmt': f'{already_deposited:,.2f}',
        'pending_deposit': pending_deposit,
        'pending_deposit_fmt': f'{pending_deposit:,.2f}',
        'amount_per_student_fmt': f'{default_amt:,.2f}',
        'line_unpaid_text': '\n'.join(lines),
        'unpaid_students': unpaid_list,
    }


def build_fee_collections_context(cur_yr, hr_code, hr_cls, students):
    """สร้างรายการสรุปการเก็บเงินห้องทั้งหมดของห้อง"""
    if not hr_code:
        return []
    room_label = hr_cls.name if hr_cls else hr_code
    cols = list(
        HomeroomFeeCollection.objects.filter(
            academic_year=str(cur_yr),
            room_code=str(hr_code),
        ).prefetch_related('payments__student').order_by('-created_at', '-id')
    )
    return [build_single_fee_collection_summary(col, room_label, students) for col in cols]


@transaction.atomic
def deposit_fee_collection_to_room_account(col, cur_yr, hr_code, actor=None):
    """นำยอดเงินที่เก็บได้จริง (เฉพาะส่วนที่ยังไม่นำเข้า) สร้างเป็นรายการ 'รับ' ในบัญชีเงินห้อง (deposit)"""
    paid_sum = Decimal('0.00')
    paid_cnt = 0
    for p in col.payments.filter(is_paid=True):
        amt = Decimal(p.paid_amount or col.amount_per_student or 0).quantize(Decimal('0.01'))
        paid_sum += amt
        paid_cnt += 1

    already = Decimal(col.deposited_amount or 0).quantize(Decimal('0.01'))
    delta = (paid_sum - already).quantize(Decimal('0.01'))
    if delta <= 0:
        raise ValueError('ไม่มียอดเงินใหม่ที่ยังไม่ได้นำเข้าบัญชีเงินห้อง')

    dep_acct, _ = HomeroomBankAccount.objects.get_or_create(
        academic_year=cur_yr,
        room_code=hr_code,
        account_type=HomeroomBankAccount.TYPE_DEPOSIT,
    )
    desc = f'นำเข้าจากเก็บเงินห้อง: {col.title} ({paid_cnt} คน)'[:300]
    note_txt = f'ยอดสะสมที่นำเข้า {paid_sum:,.2f} บาท' if already > 0 else ''
    ent = HomeroomFinanceEntry.objects.create(
        account=dep_acct,
        entry_date=timezone.localdate(),
        description=desc,
        income=delta,
        expense=Decimal('0.00'),
        note=note_txt[:300],
        created_by=actor if (actor and actor.is_authenticated) else None,
    )
    col.deposited_entry = ent
    col.deposited_amount = paid_sum
    col.save(update_fields=['deposited_entry', 'deposited_amount'])

    log_homeroom_audit(
        cur_yr,
        hr_code,
        HomeroomAuditLog.MODULE_FINANCE,
        'deposit_fee_collection',
        f'นำยอดเก็บเงิน "{col.title}" จำนวน {delta:,.2f} บาท เข้าบัญชีเงินห้อง',
        detail=f'ชำระแล้ว {paid_cnt} คน | ยอดนำเข้าสะสม {paid_sum:,.2f} บาท',
        actor=actor,
    )
    return ent, delta
