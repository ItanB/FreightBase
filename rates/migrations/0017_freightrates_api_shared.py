from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('rates', '0016_railstations_storage_daily_cost_export_and_more'),
    ]

    operations = [
        migrations.AddField(
            model_name='freightrates',
            name='api_shared',
            field=models.BooleanField(
                default=False,
                help_text='Если включено, ставка отдаётся внешнему API (калькулятор партнёра) по секретному токену. По умолчанию скрыта.',
                verbose_name='Доступен во внешнем API',
            ),
        ),
    ]
