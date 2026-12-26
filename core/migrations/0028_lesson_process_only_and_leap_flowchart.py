from django.db import migrations


def forwards(apps, schema_editor):
    from core.services import upgrade_default_lessons_content
    LessonContent = apps.get_model('core', 'LessonContent')
    upgrade_default_lessons_content(lesson_model=LessonContent, force_defaults=True)


def backwards(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0027_upgrade_default_lessons_content'),
    ]

    operations = [
        migrations.RunPython(forwards, backwards),
    ]
