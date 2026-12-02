"""Enable PostGIS and add GiST indexes for geographic search (see core/spatial.py)."""
from django.db import migrations

TABLES = ["core_city", "companies_companyprofile", "companies_companybranch", "companies_companyplace"]
EXPR = "(ST_SetSRID(ST_MakePoint(longitude, latitude), 4326)::geography)"


class Migration(migrations.Migration):
    dependencies = [("core", "0003_seed_reference_data"), ("companies", "0008_gallery")]

    operations = [
        migrations.RunSQL("CREATE EXTENSION IF NOT EXISTS postgis;", migrations.RunSQL.noop),
        *[
            migrations.RunSQL(
                f"CREATE INDEX IF NOT EXISTS {t}_geog_gist ON {t} USING GIST ({EXPR});",
                f"DROP INDEX IF EXISTS {t}_geog_gist;",
            )
            for t in TABLES
        ],
    ]
