from django.db import migrations


def backfill_missing_grading_tiers(apps, schema_editor):
    LearningActivity = apps.get_model('core', 'LearningActivity')
    ActivityGradingTier = apps.get_model('core', 'ActivityGradingTier')

    existing_act_ids = set(
        ActivityGradingTier.objects.values_list('activity_id', flat=True).distinct()
    )
    to_create = []
    for act in LearningActivity.objects.exclude(id__in=existing_act_ids).order_by('id'):
        full = max(1.0, round(float(act.max_score or 5.0), 2))
        tiers = [
            (1, full, 'ตรวจครั้งที่ 1 (คะแนนเต็ม)'),
            (2, max(1.0, round(full - 1.0, 2)), 'ตรวจครั้งที่ 2'),
            (3, max(1.0, round(full - 2.0, 2)), 'ตรวจครั้งที่ 3 เป็นต้นไป'),
        ]
        for round_no, score, label in tiers:
            to_create.append(
                ActivityGradingTier(
                    activity_id=act.id,
                    round_no=round_no,
                    score=score,
                    label=label,
                )
            )
    if to_create:
        ActivityGradingTier.objects.bulk_create(to_create)


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0061_sem2_upgraded_non_sorting_activities'),
    ]

    operations = [
        migrations.RunPython(backfill_missing_grading_tiers, migrations.RunPython.noop),
    ]
