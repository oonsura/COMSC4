# Generated manually for updating M.1-M.3 room profile fields to 14-room + เด็กใหม่ select options

import json
from django.db import migrations


def update_m_room_select_options(apps, schema_editor):
    HomeroomProfileField = apps.get_model('core', 'HomeroomProfileField')
    options_json = json.dumps([str(i) for i in range(1, 15)] + ['เด็กใหม่'], ensure_ascii=False)
    HomeroomProfileField.objects.filter(field_key__in=['m1_room', 'm2_room', 'm3_room']).update(
        field_type='select',
        options_json=options_json,
        placeholder='',
    )


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0043_homeroom_waitlist_entry_position_holder'),
    ]

    operations = [
        migrations.RunPython(update_m_room_select_options, migrations.RunPython.noop),
    ]
