from django.db import migrations


def forwards(apps, schema_editor):
    from core.services import upgrade_default_lessons_content
    LessonContent = apps.get_model('core', 'LessonContent')
    upgrade_default_lessons_content(lesson_model=LessonContent)


def backwards(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0026_lessonaccesslog'),
    ]

    operations = [
        migrations.RunPython(forwards, backwards),
    ]
