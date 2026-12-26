from django.db import migrations


def forwards(apps, schema_editor):
    from core.services import upgrade_default_lessons_content, PERIOD2_INTERACTIVE_WORKSHEETS_META
    LessonContent = apps.get_model('core', 'LessonContent')
    LearningActivity = apps.get_model('core', 'LearningActivity')

    upgrade_default_lessons_content(lesson_model=LessonContent, force_defaults=True)

    bs_meta = next((m for m in PERIOD2_INTERACTIVE_WORKSHEETS_META if m['ws_type'] == 'binary_search'), None)
    if bs_meta:
        LearningActivity.objects.filter(interactive_worksheet='binary_search').update(
            description=bs_meta['description'],
            content_html=bs_meta['content_html'],
        )


def backwards(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0030_seed_period2_interactive_worksheets'),
    ]

    operations = [
        migrations.RunPython(forwards, backwards),
    ]
