from django.db import migrations
from django.db.models import Max


def forwards(apps, schema_editor):
    from core.services import PERIOD2_INTERACTIVE_WORKSHEETS_META, build_default_grading_tiers
    ScorePeriod = apps.get_model('core', 'ScorePeriod')
    LearningActivity = apps.get_model('core', 'LearningActivity')
    ActivityGradingTier = apps.get_model('core', 'ActivityGradingTier')

    for p2 in ScorePeriod.objects.filter(order_no=2).order_by('id'):
        yr = p2.academic_year or '2569'
        existing_ws = set(
            LearningActivity.objects.filter(academic_year=yr, score_period=p2)
            .exclude(interactive_worksheet='')
            .values_list('interactive_worksheet', flat=True)
        )
        max_ord = (
            LearningActivity.objects.filter(academic_year=yr, score_period=p2).aggregate(m=Max('order_no'))['m'] or 0
        )
        for meta in PERIOD2_INTERACTIVE_WORKSHEETS_META:
            if meta['ws_type'] in existing_ws:
                continue
            max_ord += 1
            act = LearningActivity.objects.create(
                title=meta['title'],
                order_no=max_ord,
                description=meta['description'],
                content_html=meta['content_html'],
                activity_type='qa',
                interactive_worksheet=meta['ws_type'],
                academic_year=yr,
                score_period=p2,
                max_score=5.0,
                is_active=True,
            )
            for item in build_default_grading_tiers(act.max_score):
                ActivityGradingTier.objects.create(
                    activity=act,
                    round_no=item['round_no'],
                    score=item['score'],
                    label=item['label'],
                )


def backwards(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0029_learningactivity_interactive_worksheet_and_more'),
    ]

    operations = [
        migrations.RunPython(forwards, backwards),
    ]
