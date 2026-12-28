from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [("allenamenti", "0005_atleti")]
    operations = [migrations.RenameField("utente", "ruolo_utente", "ruolo_atleta")]
