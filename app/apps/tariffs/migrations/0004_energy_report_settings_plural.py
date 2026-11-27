from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ('tariffs', '0003_energy_report_settings'),
    ]

    operations = [
        migrations.AlterModelOptions(
            name='energyreportsettings',
            options={'verbose_name_plural': 'energy report settings'},
        ),
    ]
