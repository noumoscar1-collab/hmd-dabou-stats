"""Charge (ou prévisualise) les surcharges de libellés SIG recommandées.

Le seed est un fichier JSON documenté, totalement indépendant du pivot officiel
`gestion/data/grilles_sig_pilotes.json` :

    python manage.py seed_libelles_sig                 # aperçu (dry-run)
    python manage.py seed_libelles_sig --appliquer     # écriture en base uniquement
    python manage.py seed_libelles_sig --fichier <chemin> --appliquer

Règles de sécurité :
- par défaut, aucune écriture en base ;
- chaque surcharge est contrôlée contre la spec pivot active (code tableau,
  cible, clé de colonne ou de ligne) avant insertion ;
- seuls les champs de libellé sont enregistrés dans `SurchargeLibelleSIG` :
  aucune clé technique ni aucun JSON source n'est modifié.
"""

from __future__ import annotations

import json
import pathlib

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

CHEMIN_SEED = (
    pathlib.Path(__file__).resolve().parents[2]
    / "data"
    / "surcharges_libelles_sig_recommandees.json"
)


class Command(BaseCommand):
    help = "Prévisualise/chargement sécurisé des surcharges de libellés SIG recommandées."

    def add_arguments(self, parser):
        parser.add_argument(
            "--fichier",
            default=str(CHEMIN_SEED),
            help="Chemin du fichier JSON de seed (défaut : seed(documenté) T33-T35).",
        )
        parser.add_argument(
            "--appliquer",
            action="store_true",
            help="Écrit réellement les surcharges en base (sinon simple aperçu).",
        )
        parser.add_argument(
            "--utilisateur",
            default="",
            help="Username à enregistrer comme modifie_par (optionnel).",
        )

    def handle(self, *args, **options):
        from gestion.grilles_sig import GRILLES_SIG
        from gestion.models import SurchargeLibelleSIG

        chemin = pathlib.Path(options["fichier"])
        try:
            donnees = json.loads(chemin.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise CommandError(f"Seed illisible ({chemin}) : {exc}") from exc

        surcharges = donnees.get("surcharges")
        if not isinstance(surcharges, list):
            raise CommandError("Le seed doit contenir une liste 'surcharges'.")

        cibles_valides = {c[0] for c in SurchargeLibelleSIG.Cible.choices}
        # Contrôle complet avant toute écriture (tout ou rien).
        for entree in surcharges:
            code = str(entree.get("code_tableau") or "")
            cible = str(entree.get("cible") or "")
            cle = str(entree.get("cle_element") or "")
            texte = str(entree.get("libelle_personnalise") or "").strip()
            spec = GRILLES_SIG.get(code)
            if spec is None:
                raise CommandError(f"Code tableau non ouvert dans le pivot : {code!r}.")
            if cible not in cibles_valides:
                raise CommandError(f"Cible invalide {cible!r} pour T{code}.")
            if not texte:
                raise CommandError(f"Libellé personnalisé vide pour T{code} / {cible} / {cle}.")
            if cible in ("colonne", "ligne"):
                elements = spec["colonnes"] if cible == "colonne" else spec["lignes"]
                if cle not in {str(el["cle"]) for el in elements}:
                    raise CommandError(f"Clé {cible} inconnue {cle!r} pour T{code}.")
            elif cle:
                raise CommandError(f"La cible {cible!r} ne prend pas de cle_element.")

        if not options["appliquer"]:
            self.stdout.write(f"[dry-run] {len(surcharges)} surcharge(s) valide(s) :")
            for entree in surcharges:
                self.stdout.write(
                    f"  T{entree['code_tableau']} / {entree['cible']} / "
                    f"{entree.get('cle_element') or '-'} -> {entree['libelle_personnalise']}"
                )
            self.stdout.write(self.style.WARNING(
                "Aucune écriture en base (ajouter --appliquer pour enregistrer)."
            ))
            return

        username = (options.get("utilisateur") or "").strip()
        auteur = get_user_model().objects.filter(username=username).first() if username else None
        nb = 0
        for entree in surcharges:
            SurchargeLibelleSIG.objects.update_or_create(
                code_tableau=str(entree["code_tableau"]),
                cible=entree["cible"],
                cle_element=str(entree.get("cle_element") or ""),
                defaults={
                    "libelle_personnalise": str(entree["libelle_personnalise"]).strip(),
                    "actif": True,
                    "modifie_par": auteur,
                },
            )
            nb += 1
        self.stdout.write(self.style.SUCCESS(f"{nb} surcharge(s) de libellés activée(s) en base."))
