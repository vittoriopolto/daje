from django.db import migrations

TIPI = [
    ("Palestra", "palestra", "rosa"),
    ("Corsa", "corsa", "giallo"),
    ("Bici", "bici", "menta"),
    ("Camminata", "camminata", "arancio"),
    ("Sci", "sci", "azzurro"),
]

MUSCOLI = [
    "Petto", "Dorsali", "Spalle", "Bicipiti", "Tricipiti", "Avambracci",
    "Addominali", "Lombari", "Glutei", "Quadricipiti", "Femorali", "Adduttori", "Polpacci",
]

CARDIO = [
    ("Tapis roulant", "Tapis roulant"),
    ("Cyclette", "Cyclette"),
    ("Spin bike", "Spin bike"),
    ("Ellittica", "Ellittica"),
    ("Vogatore", "Vogatore"),
    ("Stepper", "Stepper"),
    ("Scala infinita", "Stair climber"),
    ("Corda", "Corda per saltare"),
    ("Mobilità e stretching", ""),
]

PESI = [
    ("Panca piana", "Bilanciere", "Petto, Tricipiti, Spalle"),
    ("Panca inclinata con manubri", "Manubri", "Petto, Spalle"),
    ("Chest press", "Chest press", "Petto, Tricipiti"),
    ("Croci ai cavi", "Cavi", "Petto"),
    ("Pectoral machine", "Pectoral machine", "Petto"),
    ("Piegamenti", "", "Petto, Tricipiti, Spalle"),
    ("Dip alle parallele", "Parallele", "Tricipiti, Petto"),
    ("Lat machine", "Lat machine", "Dorsali, Bicipiti"),
    ("Pulley basso", "Pulley", "Dorsali, Bicipiti"),
    ("Rematore con bilanciere", "Bilanciere", "Dorsali, Bicipiti, Lombari"),
    ("Rematore con manubrio", "Manubri", "Dorsali, Bicipiti"),
    ("Trazioni alla sbarra", "Sbarra", "Dorsali, Bicipiti"),
    ("Stacco da terra", "Bilanciere", "Lombari, Glutei, Femorali, Dorsali"),
    ("Iperestensioni", "Panca romana", "Lombari, Glutei"),
    ("Lento avanti con manubri", "Manubri", "Spalle, Tricipiti"),
    ("Shoulder press", "Shoulder press", "Spalle, Tricipiti"),
    ("Alzate laterali", "Manubri", "Spalle"),
    ("Alzate posteriori", "Manubri", "Spalle"),
    ("Face pull", "Cavi", "Spalle, Dorsali"),
    ("Curl con bilanciere", "Bilanciere", "Bicipiti, Avambracci"),
    ("Curl con manubri", "Manubri", "Bicipiti"),
    ("Curl a martello", "Manubri", "Bicipiti, Avambracci"),
    ("Push down ai cavi", "Cavi", "Tricipiti"),
    ("French press", "Bilanciere EZ", "Tricipiti"),
    ("Squat", "Bilanciere", "Quadricipiti, Glutei, Femorali"),
    ("Pressa", "Leg press", "Quadricipiti, Glutei"),
    ("Affondi con manubri", "Manubri", "Quadricipiti, Glutei"),
    ("Leg extension", "Leg extension", "Quadricipiti"),
    ("Leg curl", "Leg curl", "Femorali"),
    ("Stacco rumeno", "Bilanciere", "Femorali, Glutei, Lombari"),
    ("Hip thrust", "Bilanciere", "Glutei, Femorali"),
    ("Adductor machine", "Adductor machine", "Adduttori"),
    ("Abductor machine", "Abductor machine", "Glutei"),
    ("Calf in piedi", "Calf machine", "Polpacci"),
    ("Crunch", "", "Addominali"),
    ("Crunch ai cavi", "Cavi", "Addominali"),
    ("Sollevamento gambe", "Sbarra", "Addominali"),
]


def carica(apps, schema_editor):
    TipoAttivita = apps.get_model("allenamenti", "TipoAttivita")
    Muscolo = apps.get_model("allenamenti", "Muscolo")
    Esercizio = apps.get_model("allenamenti", "Esercizio")

    for ordine, (nome, codice, colore) in enumerate(TIPI):
        TipoAttivita.objects.create(nome=nome, codice=codice, colore=colore, ordine=ordine)

    muscoli = {n: Muscolo.objects.create(nome=n, ordine=i) for i, n in enumerate(MUSCOLI)}
    for nome, macchina in CARDIO:
        Esercizio.objects.create(nome=nome, macchina=macchina, tipo="cardio")
    for nome, macchina, allenati in PESI:
        esercizio = Esercizio.objects.create(nome=nome, macchina=macchina, tipo="pesi")
        esercizio.muscoli.set(muscoli[m] for m in allenati.split(", "))


class Migration(migrations.Migration):
    dependencies = [("allenamenti", "0001_initial")]
    operations = [migrations.RunPython(carica, migrations.RunPython.noop)]
