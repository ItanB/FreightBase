from django.db import migrations


def create_roles(apps, schema_editor):
    groups = apps.get_model('auth', 'Group').objects.using(schema_editor.connection.alias)
    for name in ('logist', 'commerce'):
        groups.get_or_create(name=name)


class Migration(migrations.Migration):
    dependencies = [
        ('auth', '0012_alter_user_first_name_max_length'),
        ('rates', '0007_alter_dropoff_unique_together_and_more'),
    ]
    operations = [migrations.RunPython(create_roles, migrations.RunPython.noop)]
