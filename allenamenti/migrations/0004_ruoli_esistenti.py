from django.db import migrations


def chi_c_era_tiene_tutto(apps, schema_editor):
    """Prima dei ruoli ognuno poteva creare e lanciare schede: resta così."""
    apps.get_model("allenamenti", "Utente").objects.update(ruolo_utente=True, ruolo_trainer=True)


class Migration(migrations.Migration):
    dependencies = [("allenamenti", "0003_ruoli")]
    operations = [migrations.RunPython(chi_c_era_tiene_tutto, migrations.RunPython.noop)]
