from __future__ import annotations

import hashlib
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from apps.credits.services import activate_credit_snapshot
from apps.credits.sources import SpreadsheetCreditSource


class Command(BaseCommand):
    help = "Carrega uma posição de créditos da planilha de referência, sem alterar boletos."

    def add_arguments(self, parser):
        parser.add_argument("file", type=Path, help="Caminho da planilha XLSX")

    def handle(self, *args, **options):
        path = options["file"]
        if not path.is_file():
            raise CommandError("Planilha de créditos não encontrada")
        if path.suffix.lower() != ".xlsx":
            raise CommandError("Informe um arquivo XLSX")
        checksum = hashlib.sha256(path.read_bytes()).hexdigest()
        try:
            snapshot = activate_credit_snapshot(
                SpreadsheetCreditSource(path),
                source_name=path.name,
                checksum=checksum,
            )
        except ValueError as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(self.style.SUCCESS(
            f"Posição de créditos carregada: {snapshot.row_count} linhas (snapshot {snapshot.pk})"
        ))
