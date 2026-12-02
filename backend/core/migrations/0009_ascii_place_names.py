"""Plain ASCII spellings for imported places ('Kalyān' -> 'Kalyan') so typing without accents finds them."""
from django.db import migrations

SRC = "āáàâäãīíìîïūúùûüēéèêëōóòôöõṇñṅṭḍṛṣśḥṃçĀÁÀÂÄĪÍÌÎŪÚÙÛÜĒÉÈÊŌÓÒÔÖṆÑṄṬḌṚṢŚḤṂÇ"
DST = "aaaaaaiiiiiuuuuueeeeeoooooonnntdrsshmcAAAAAIIIIUUUUUEEEEOOOOONNNTDRSSHMC"


class Migration(migrations.Migration):
    dependencies = [("core", "0008_clean_district_names")]

    operations = [
        migrations.RunSQL(
            [(f"UPDATE core_city SET name = translate(name, %s, %s), district = translate(district, %s, %s) "
              f"WHERE geonames_id IS NOT NULL AND (name ~ '[^\\x01-\\x7f]' OR district ~ '[^\\x01-\\x7f]')",
              [SRC, DST, SRC, DST])],
            migrations.RunSQL.noop,
        ),
    ]
