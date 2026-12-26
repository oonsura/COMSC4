from django.db import migrations


def set_admin_oonsura_email(apps, schema_editor):
    User = apps.get_model('core', 'User')
    admin_user = User.objects.filter(username='admin').first()
    if admin_user:
        if not admin_user.email or admin_user.email.strip().lower() == 'admin@debsirin.ac.th':
            admin_user.email = 'oonsura@debsirin.ac.th'
        admin_user.allow_google_oauth = True
        admin_user.allow_password_login = True
        admin_user.save(update_fields=['email', 'allow_google_oauth', 'allow_password_login'])


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0031_update_binary_search_lesson_and_worksheet'),
    ]

    operations = [
        migrations.RunPython(set_admin_oonsura_email, migrations.RunPython.noop),
    ]
