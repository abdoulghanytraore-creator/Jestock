from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [('App', '0012_reprise_recettes_ventes')]

    operations = [
        migrations.DeleteModel(name='Consommation'),
        migrations.RemoveField(model_name='ingredient', name='produit'),
        migrations.RemoveField(model_name='lignecommande', name='fabrique'),
        migrations.RemoveField(model_name='produit', name='fabrique'),
        migrations.RemoveField(model_name='produit', name='rendement_recette'),
    ]
