from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [('App', '0010_retrait_paye_en_caisse')]

    operations = [
        migrations.AlterModelOptions(
            name='ingredient',
            options={'ordering': [models.functions.text.Lower('nom')], 'verbose_name': 'Matière première',
                     'verbose_name_plural': 'Matières premières'},
        ),
        migrations.AlterModelOptions(
            name='mouvementingredient',
            options={'ordering': ['-date', '-cree_le'], 'verbose_name': 'Mouvement de matière première',
                     'verbose_name_plural': 'Mouvements de matières premières'},
        ),
        migrations.AddField(
            model_name='ingredient', name='code',
            field=models.CharField(blank=True, max_length=20),
        ),
        migrations.AddField(
            model_name='ingredient', name='categorie',
            field=models.CharField(
                choices=[('Ingrédients', 'Ingrédients'), ('Emballages', 'Emballages'),
                         ('Alimentation', 'Alimentation'), ('Autres', 'Autres')],
                default='Ingrédients', max_length=100, verbose_name='catégorie'),
        ),
        migrations.AddField(
            model_name='ingredient', name='contenu_paquet',
            field=models.DecimalField(blank=True, decimal_places=3, max_digits=12, null=True,
                                      verbose_name="contenu d'un paquet"),
        ),
        migrations.AddField(
            model_name='ingredient', name='unite_contenu',
            field=models.CharField(blank=True, max_length=30, verbose_name='unité du contenu'),
        ),
        migrations.AddField(
            model_name='ingredient', name='fournisseur',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                                    related_name='matieres', to='App.fournisseur'),
        ),
        migrations.AddField(
            model_name='lignerecette', name='unite',
            field=models.CharField(blank=True, max_length=30, verbose_name='unité'),
        ),
        migrations.AlterField(
            model_name='lignerecette', name='quantite',
            field=models.DecimalField(decimal_places=4, max_digits=14, verbose_name='quantité'),
        ),
        migrations.AlterField(
            model_name='produit', name='code',
            field=models.CharField(blank=True, max_length=20, null=True),
        ),
        migrations.AddField(
            model_name='mouvementingredient', name='stock_apres',
            field=models.DecimalField(blank=True, decimal_places=3, max_digits=12, null=True),
        ),
        migrations.AddField(
            model_name='mouvementingredient', name='fournisseur',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                                    related_name='achats_matieres', to='App.fournisseur'),
        ),
        migrations.AddField(
            model_name='mouvementstock', name='stock_apres',
            field=models.IntegerField(blank=True, null=True),
        ),
    ]
