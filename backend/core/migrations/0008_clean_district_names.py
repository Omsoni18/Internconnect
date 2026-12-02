"""Tidy district names already imported from GeoNames ('District Etawah' -> 'Etawah')."""
from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [("core", "0007_data_import")]

    operations = [
        migrations.RunSQL(
            r"""UPDATE core_city SET district = btrim(regexp_replace(regexp_replace(district, '^[Dd]istrict\s+', ''),
                                                              '\s+[Dd]istrict$', ''))
                WHERE district ~ '^[Dd]istrict\s' OR district ~ '\s[Dd]istrict$';""",
            migrations.RunSQL.noop,
        ),
    ]
