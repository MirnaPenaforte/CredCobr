from __future__ import annotations

from django.core.management.base import BaseCommand, CommandError

from apps.credits.database_source import DatabaseCreditSource, VIEW_COLUMNS
from apps.credits.models import CreditSnapshot
from apps.credits.services import activate_credit_snapshot


class Command(BaseCommand):
    help = "Valida e carrega créditos da view SQL dedicada, sem alterar a coleta de cobrança."

    def add_arguments(self, parser):
        parser.add_argument("--check-only", action="store_true", help="Confere esquema e dados sem ativar uma posição")

    def handle(self, *args, **options):
        source = DatabaseCreditSource()
        try:
            if options["check_only"]:
                rows = source.read_rows()
                self.stdout.write(self.style.SUCCESS(
                    f"View {source.view} válida: {len(rows)} linhas; {len(VIEW_COLUMNS)} colunas com tipos compatíveis"
                ))
                return
            snapshot = activate_credit_snapshot(
                source, source_name=source.view, source_kind=CreditSnapshot.Source.DATABASE_VIEW,
            )
        except Exception as exc:
            if exc.args and exc.args[0] == 229:
                raise CommandError(
                    f"Sem permissão SELECT na view dbo.{source.view}; solicite acesso ao usuário DB_USER configurado."
                ) from exc
            raise CommandError(f"Falha na view de créditos {source.view}: {exc}") from exc
        self.stdout.write(self.style.SUCCESS(
            f"Posição de créditos carregada da view {source.view}: {snapshot.row_count} linhas (snapshot {snapshot.pk})"
        ))
