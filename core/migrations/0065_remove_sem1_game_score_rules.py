from django.db import migrations


def remove_sem1_game_score_rules(apps, schema_editor):
    ScoreRule = apps.get_model('core', 'ScoreRule')
    ScoreRule.objects.filter(
        semester='1',
        code__in=('sorting_top_exam', 'bingo_winner', 'lotto_picked'),
    ).delete()


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0064_semester_isolation_scorerule_and_scorelog'),
    ]

    operations = [
        migrations.RunPython(remove_sem1_game_score_rules, migrations.RunPython.noop),
    ]
