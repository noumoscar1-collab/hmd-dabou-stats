"""Exporte/prévisualise les surcharges de libellés SIG-DIIS validées.

Usage :
    python manage.py export_libelles_sig --dry-run
    python manage.py export_libelles_sig --output libelles_sig.json
    python manage.py export_libelles_sig --code 31 --dry-run

La commande ne modifie jamais le référentiel JSON officiel ; elle lit uniquement
les surcharges actives en base (source de vérité de la campagne).
"""

from __future__ import annotations

import json

from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Prévisualise/exporte les surcharges de libellés SIG-DIIS (actives)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Affiche le JSON qui serait exporté, sans écrire de fichier.",
        )
        parser.add_argument(
            "--output",
            default="",
            help="Chemin du fichier JSON de sortie (ignoré avec --dry-run).",
        )
        parser.add_argument(
            "--code",
            default="",
            help="Limiter l'export à un code tableau (ex: 22, 31).",
        )

    def handle(self, *args, **options):
        from gestion.services.sig_libelles import exporter_surcharges_actives

        code = (options.get("code") or "").strip()
        qs = exporter_surcharges_actives(code_tableau=code or None)

        lignes = []
        for s in qs:
            lignes.append({
                "code_tableau": s.code_tableau,
                "cible": s.cible,
                "cle_element": s.cle_element,
                "libelle_personnalise": s.libelle_personnalise,
                "actif": s.actif,
                "modifie_par": getattr(s.modifie_par, "username", None),
                "mis_a_jour_le": s.mis_a_jour_le.isoformat() if s.mis_a_jour_le else None,
            })

        payload = {
            "type": "surcharges_libelles_sig",
            "filtre_code_tableau": code or None,
            "nombre": len(lignes),
            "surcharges": lignes,
        }
        texte = json.dumps(payload, ensure_ascii=False, indent=2)

        if options.get("dry_run") or not options.get("output"):
            # dry-run (ou absence d'output) : aperçu sans écriture.
            self.stdout.write(texte)
            if not options.get("dry_run") and not options.get("output"):
                self.stdout.write(self.style.WARNING(
                    "Aucun fichier écrit (utiliser --output <fichier> ou --dry-run)."
                ))
            else:
                self.stdout.write(self.style.SUCCESS(f"[dry-run] {len(lignes)} surcharge(s) active(s)."))
            return

        chemin = options["output"]
        with open(chemin, "w", encoding="utf-8") as f:
            f.write(texte + "\n")
        self.stdout.write(self.style.SUCCESS(f"Exporté {len(lignes)} surcharge(s) active(s) vers {chemin}"))
