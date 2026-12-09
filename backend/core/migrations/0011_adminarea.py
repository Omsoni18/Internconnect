from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0010_amenity"),
    ]

    operations = [
        migrations.CreateModel(
            name="AdminArea",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("key", models.CharField(help_text="Source id, e.g. relation:1949080", max_length=40, unique=True)),
                ("level", models.CharField(choices=[("state", "State / Union Territory"), ("district", "District"),
                                                    ("subdistrict", "Taluka / Tehsil"), ("municipality", "City / municipal limit"),
                                                    ("ward", "Ward")], db_index=True, max_length=14)),
                ("name", models.CharField(max_length=150)),
                ("name_local", models.CharField(blank=True, max_length=150)),
                ("lgd_code", models.CharField(blank=True, max_length=20, verbose_name="Local Government Directory code")),
                ("wikidata", models.CharField(blank=True, max_length=20)),
                ("west", models.FloatField()),
                ("south", models.FloatField()),
                ("east", models.FloatField()),
                ("north", models.FloatField()),
                ("area_km2", models.FloatField(blank=True, null=True)),
                ("geojson", models.TextField(help_text="Simplified outline (GeoJSON geometry) for drawing")),
                ("source", models.CharField(max_length=160)),
                ("license", models.CharField(max_length=40)),
                ("verification", models.CharField(help_text="community (OpenStreetMap) or municipal (official ward maps)", max_length=20)),
                ("dataset_version", models.CharField(max_length=20)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("district", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to="core.adminarea")),
                ("parent", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="children", to="core.adminarea")),
                ("state", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to="core.adminarea")),
            ],
            options={"ordering": ["level", "name"]},
        ),
        migrations.AddIndex(
            model_name="adminarea",
            index=models.Index(fields=["level", "west", "south", "east", "north"], name="adminarea_level_bbox"),
        ),
        # The border as PostGIS geometry (filled from geojson by import_admin_areas) + spatial index,
        # for "is this office inside the district?" and "which areas are in view?".
        migrations.RunSQL(
            "ALTER TABLE core_adminarea ADD COLUMN geom geometry(MultiPolygon, 4326);"
            "CREATE INDEX core_adminarea_geom_gist ON core_adminarea USING GIST (geom);",
            "DROP INDEX IF EXISTS core_adminarea_geom_gist; ALTER TABLE core_adminarea DROP COLUMN IF EXISTS geom;",
        ),
    ]
