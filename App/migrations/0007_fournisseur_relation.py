import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('App', '0006_reprise_des_donnees'),
    ]

    operations = [
        migrations.RemoveField(model_name='produit', name='fournisseur'),
        migrations.RenameField(model_name='produit', old_name='fournisseur_lien', new_name='fournisseur'),
        migrations.AlterField(
            model_name='produit',
            name='fournisseur',
            field=models.ForeignKey(
                blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                related_name='produits', to='App.fournisseur',
            ),
        ),
        migrations.AddConstraint(
            model_name='produit',
            constraint=models.UniqueConstraint(fields=('commerce', 'code'), name='produit_code_unique_par_commerce'),
        ),
    ]
