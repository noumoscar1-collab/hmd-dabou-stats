# Migration 0019 : colonnes et lignes personnalisées ordonnées + clé stable des valeurs.
#
# Le champ `cle_cellule` dissocie l'identité logique d'une case de ses
# coordonnées affichées (`Lr`, `Cc`) : une insertion au milieu d'une grille ne
# déplace plus aucune saisie existante. Les lignes déjà en base sont migrées
# vers leur clé stable (`<cle_ligne>__<cle_colonne>`) avant pose des contraintes.

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


def backfill_cle_cellule(apps, schema_editor):
    """Attribue à chaque valeur existante sa clé stable issue du pivot officiel."""
    from gestion.grilles_sig import compiler_grille

    ValeurCelluleSIG = apps.get_model("gestion", "ValeurCelluleSIG")
    cle_par_coord_par_code = {}
    queryset = ValeurCelluleSIG.objects.select_related("tableau").only(
        "id", "ligne", "colonne", "cle_cellule", "tableau__code"
    )
    for row in queryset.iterator(chunk_size=1000):
        code = str(row.tableau.code)
        if code not in cle_par_coord_par_code:
            grille = compiler_grille(code)
            cle_par_coord_par_code[code] = (
                {coord: cle for coord, cle in grille["saisissables"].items()} if grille else {}
            )
        cle = cle_par_coord_par_code[code].get((row.ligne, row.colonne))
        if cle is None:
            # Valeur historique hors pivot : on conserve une identité unique sans
            # risquer de la confondre avec une case du tableau courant.
            cle = f"heritage:{code}:{row.ligne}.{row.colonne}"[:160]
        if row.cle_cellule != cle:
            row.cle_cellule = cle
            row.save(update_fields=["cle_cellule"])


class Migration(migrations.Migration):

    dependencies = [
        ("gestion", "0018_surcharge_libelles_sig"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="valeurcellulesig",
            name="cle_cellule",
            field=models.CharField(
                default="",
                db_index=True,
                help_text="Identité logique `<cle_ligne>__<cle_colonne>`, indépendante de la position affichée.",
                max_length=160,
                verbose_name="Clé stable de la case",
            ),
            preserve_default=False,
        ),
        migrations.RunPython(backfill_cle_cellule, migrations.RunPython.noop),
        # L'identité logique remplace l'unicité positionnelle : les coordonnées
        # restent modifiables librement lors d'une insertion au milieu.
        migrations.RemoveConstraint(
            model_name="valeurcellulesig",
            name="unique_valeur_cellule_sig_periode",
        ),
        migrations.RemoveConstraint(
            model_name="valeurcellulesig",
            name="unique_valeur_cellule_sig_annee",
        ),
        migrations.AddConstraint(
            model_name="valeurcellulesig",
            constraint=models.UniqueConstraint(
                fields=("tableau", "service", "cle_cellule", "annee", "mois"),
                name="unique_valeur_cellule_sig_cle_periode",
            ),
        ),
        migrations.AddConstraint(
            model_name="valeurcellulesig",
            constraint=models.UniqueConstraint(
                condition=models.Q(("mois__isnull", True)),
                fields=("tableau", "service", "cle_cellule", "annee"),
                name="unique_valeur_cellule_sig_cle_annee",
            ),
        ),
        migrations.AddConstraint(
            model_name="valeurcellulesig",
            constraint=models.CheckConstraint(
                check=~models.Q(("cle_cellule", "")),
                name="cle_cellule_sig_non_vide",
            ),
        ),
        migrations.CreateModel(
            name="AjoutColonneSIG",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("code_tableau", models.CharField(db_index=True, help_text="Code officiel d'un tableau pilote ouvert (ex. 1, 3, 13a).", max_length=10, verbose_name="Code tableau SIG")),
                ("cle", models.CharField(help_text="Identifiant stable en minuscules/underscores, sans double underscore.", max_length=80, verbose_name="Clé stable")),
                ("libelle", models.CharField(max_length=160, verbose_name="Libellé affiché")),
                ("type", models.CharField(choices=[("saisie", "Case saisissable"), ("calcul", "Colonne calculée (somme verticale)"), ("bloque", "Colonne bloquée (grisée)")], default="saisie", max_length=10, verbose_name="Type de contenu")),
                ("ordre", models.PositiveIntegerField(default=1, verbose_name="Position dans la grille")),
                ("inclure_dans_totaux", models.BooleanField(default=True, verbose_name="Inclure dans les totaux")),
                ("actif", models.BooleanField(default=True, verbose_name="Colonne active")),
                ("cree_le", models.DateTimeField(auto_now_add=True, verbose_name="Créée le")),
                ("mis_a_jour_le", models.DateTimeField(auto_now=True, verbose_name="Mis à jour le")),
                ("cree_par", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="colonnes_sig_creees", to=settings.AUTH_USER_MODEL, verbose_name="Créée par")),
                ("modifie_par", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="colonnes_sig_modifiees", to=settings.AUTH_USER_MODEL, verbose_name="Modifiée par")),
            ],
            options={
                "verbose_name": "Colonne personnalisée SIG-DIIS",
                "verbose_name_plural": "Colonnes personnalisées SIG-DIIS",
                "ordering": ["code_tableau", "ordre", "id"],
                "constraints": [models.UniqueConstraint(fields=("code_tableau", "cle"), name="uniq_ajout_colonne_sig_cle")],
            },
        ),
        migrations.CreateModel(
            name="AjoutLigneSIG",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("code_tableau", models.CharField(db_index=True, help_text="Code officiel d'un tableau pilote ouvert (ex. 1, 3, 13a).", max_length=10, verbose_name="Code tableau SIG")),
                ("cle", models.CharField(help_text="Identifiant stable en minuscules/underscores, sans double underscore.", max_length=80, verbose_name="Clé stable")),
                ("libelle", models.CharField(max_length=200, verbose_name="Libellé affiché")),
                ("type", models.CharField(choices=[("saisie", "Ligne saisissable"), ("calcul", "Ligne calculée"), ("total", "Ligne de total"), ("section", "Bandeau de section"), ("bloque", "Ligne bloquée (grisée)")], default="saisie", max_length=10, verbose_name="Type de contenu")),
                ("ordre", models.PositiveIntegerField(default=1, verbose_name="Position dans la grille")),
                ("inclure_dans_totaux", models.BooleanField(default=True, verbose_name="Inclure dans les totaux")),
                ("actif", models.BooleanField(default=True, verbose_name="Ligne active")),
                ("cree_le", models.DateTimeField(auto_now_add=True, verbose_name="Créée le")),
                ("mis_a_jour_le", models.DateTimeField(auto_now=True, verbose_name="Mis à jour le")),
                ("cree_par", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="lignes_sig_creees", to=settings.AUTH_USER_MODEL, verbose_name="Créée par")),
                ("modifie_par", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="lignes_sig_modifiees", to=settings.AUTH_USER_MODEL, verbose_name="Modifiée par")),
            ],
            options={
                "verbose_name": "Ligne personnalisée SIG-DIIS",
                "verbose_name_plural": "Lignes personnalisées SIG-DIIS",
                "ordering": ["code_tableau", "ordre", "id"],
                "constraints": [models.UniqueConstraint(fields=("code_tableau", "cle"), name="uniq_ajout_ligne_sig_cle")],
            },
        ),
    ]
