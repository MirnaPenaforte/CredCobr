from __future__ import annotations

import logging
import os
import re
from typing import Any

from celery import shared_task
from django.utils import timezone

from .adapters.sql import LegacySqlAdapter
from .models import ImportBatch
from .services import persist_records

logger = logging.getLogger(__name__)

LEGACY_DATABASE_VIEW = os.getenv("LEGACY_DATABASE_VIEW", "VW_DASH_FIN_BOL_A_")
if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", LEGACY_DATABASE_VIEW):
    raise ValueError("LEGACY_DATABASE_VIEW deve conter somente um identificador SQL")

LEGACY_COLLECTION_YEAR = os.getenv("LEGACY_COLLECTION_YEAR", "2026")
if not re.fullmatch(r"\d{4}", LEGACY_COLLECTION_YEAR):
    raise ValueError("LEGACY_COLLECTION_YEAR deve conter um ano de quatro dígitos")

NEXT_COLLECTION_YEAR = int(LEGACY_COLLECTION_YEAR) + 1


def _column(columns: set[str], *candidates: str, required: bool = True) -> str | None:
    available = {name.lower(): name for name in columns}
    for candidate in candidates:
        if candidate.lower() in available:
            return f"[{available[candidate.lower()]}]"
    if required:
        raise ValueError(f"Coluna obrigatória ausente: {' ou '.join(candidates)}")
    return None


def build_legacy_query(columns: set[str]) -> str:
    """Build a normalized SELECT for both the old and the new BI view layouts."""
    title = _column(columns, "Cod_Documento", "Num_Documento")
    combined_installment = _column(columns, "boleto_pacela", "boleto_parcela", required=False)
    document_number = _column(columns, "Num_Documento", required=False)
    parcel = _column(columns, "Par_Documento", required=False)
    if combined_installment:
        installment = f"CAST({combined_installment} AS varchar(30))"
    elif document_number and parcel:
        installment = f"CONCAT(LTRIM(RTRIM(CAST({document_number} AS varchar(15)))), LTRIM(RTRIM(CAST({parcel} AS varchar(1)))))"
    else:
        installment = f"CAST({_column(columns, 'Par_Documento')} AS varchar(30))"
    document = _column(columns, "CNPJ", "Cgc_Cpf")
    group_name = _column(columns, "Gp_Cliente", "Des_GrpCli")
    establishment = _column(columns, "Estabecimento", "Estabelecimento", required=False)
    if establishment:
        company = f"CAST({establishment} AS varchar(160))"
    else:
        establishment_code = _column(columns, "Cod_Estabe")
        company = (
            f"CASE {establishment_code} WHEN 0 THEN 'NOVA PE' WHEN 1 THEN 'NOVA CE' "
            "WHEN 3 THEN 'NOVA MULT' WHEN 4 THEN 'NOVA BA' END"
        )
    source_reference = _column(columns, "Cod_Documento", "Num_Documento")
    customer_name = _column(columns, "Razao_Social")
    due_date = _column(columns, "Dat_Vencimento")
    issued_at = _column(columns, "Dat_Emissao")

    def optional(*candidates: str, default: str = "''") -> str:
        return _column(columns, *candidates, required=False) or default

    supervisor = _column(columns, "Supervisor", required=False)
    observation = _column(columns, "Observacao", required=False)
    supervisor_select = f"COALESCE(CAST({supervisor} AS varchar(160)), '')" if supervisor else "NULL"
    observation_select = f"COALESCE(CAST({observation} AS varchar(max)), '')" if observation else "NULL"

    return f"""SELECT
    CAST({title} AS varchar(100)) AS title_number,
    {installment} AS installment,
    CAST({document} AS varchar(80)) AS customer_identifier,
    CAST({_column(columns, 'Razao_Social')} AS varchar(180)) AS customer_name,
    {company} AS company,
    CAST({_column(columns, 'UF')} AS varchar(2)) AS state,
    {_column(columns, 'Vlr_Documento')} AS original_amount,
    {_column(columns, 'Vlr_Atual')} AS outstanding_amount,
    CONVERT(date, {due_date}, 101) AS due_date,
    CONVERT(date, {issued_at}, 101) AS issued_at,
    {_column(columns, 'Vlr_Jrs+Mult')} AS interest_amount,
    0 AS penalty_amount,
    CAST({group_name} AS varchar(160)) AS economic_group,
    {_column(columns, 'Dias_Atraso')} AS source_overdue_days,
    CAST({source_reference} AS varchar(120)) AS source_reference,
    {_column(columns, 'Per_Juros')} AS interest_rate,
    {_column(columns, 'Vlr_Atual')} AS balance_with_interest,
    {optional('Ao_Dia', default='0')} AS daily_interest_amount,
    CAST({optional('Status_Documento')} AS varchar(20)) AS source_status,
    CAST({document} AS varchar(18)) AS customer_document,
    CAST({optional('Cidade')} AS varchar(120)) AS customer_city,
    CAST({optional('Vendedor')} AS varchar(160)) AS seller,
    CAST({optional('Cod_GrpCli')} AS varchar(40)) AS economic_group_code,
    CAST({optional('Cod_Agente')} AS varchar(40)) AS agent_code,
    CAST({optional('Cod_EstOri')} AS varchar(40)) AS origin_establishment_code,
    CAST({optional('Cod_Estabe')} AS varchar(40)) AS establishment_code,
    {supervisor_select} AS supervisor,
    {observation_select} AS source_observation
FROM [dbo].[{LEGACY_DATABASE_VIEW}]
WHERE CONVERT(date, {issued_at}, 101) >= DATEFROMPARTS({LEGACY_COLLECTION_YEAR}, 1, 1)
  AND CONVERT(date, {issued_at}, 101) < DATEFROMPARTS({NEXT_COLLECTION_YEAR}, 1, 1)
  AND UPPER(LTRIM(RTRIM({customer_name}))) NOT IN (N'REDE S.O.S EDUARDO', N'REDE KEKA')"""


LEGACY_COLUMNS = {
    "Dias_Atraso", "Dat_Vencimento", "Dat_Emissao", "Vlr_Documento", "Per_Juros",
    "Ao_Dia", "Vlr_Jrs+Mult", "Vlr_Atual", "Status_Documento", "Num_Documento",
    "Cod_Documento", "Par_Documento", "Cgc_Cpf", "Codigo", "Razao_Social", "UF",
    "Vendedor", "Supervisor", "Cod_GrpCli", "Des_GrpCli", "Cod_Agente",
    "Cod_EstOri", "Cod_Estabe", "Observacao",
}
DEFAULT_LEGACY_QUERY = build_legacy_query(LEGACY_COLUMNS)


def _run_adapter(source: str, adapter: Any) -> dict[str, object]:
    batch = ImportBatch.objects.create(
        source=source,
        status=ImportBatch.Status.PROCESSING,
        started_at=timezone.now(),
    )
    try:
        records = adapter.fetch()
        imported = persist_records(
            records, snapshot_batch=batch if source == ImportBatch.Source.LEGACY else None,
        )
        batch.total_rows = len(records)
        batch.imported_rows = imported
        batch.status = ImportBatch.Status.COMPLETED
    except Exception as exc:
        batch.status = ImportBatch.Status.FAILED
        batch.error_message = str(exc)
        raise
    finally:
        batch.finished_at = timezone.now()
        batch.save()
    return {"batch_id": batch.pk, "status": batch.status, "imported_rows": batch.imported_rows}


@shared_task(name="apps.imports.tasks.collect_from_legacy_database")
def collect_from_legacy_database() -> dict[str, object]:
    custom_query = os.getenv("LEGACY_DATABASE_QUERY", "").strip()
    adapter = LegacySqlAdapter(
        driver=os.getenv("DB_DRIVER", ""),
        host=os.getenv("DB_HOST", ""),
        port=int(os.getenv("DB_PORT", "1433")),
        database=os.getenv("DB_NAME", ""),
        user=os.getenv("DB_USER", ""),
        password=os.getenv("DB_PASS", ""),
        query=custom_query,
        schema_view=LEGACY_DATABASE_VIEW,
        query_builder=None if custom_query else build_legacy_query,
    )
    return _run_adapter(ImportBatch.Source.LEGACY, adapter)


@shared_task(name="apps.imports.tasks.collect_all_sources")
def collect_all_sources() -> dict[str, object]:
    results: dict[str, object] = {}
    for name, task in (("legacy", collect_from_legacy_database),):
        try:
            results[name] = task()
        except Exception as exc:
            logger.exception("source_collection_failed source=%s", name)
            results[name] = {"status": "failed", "error": str(exc)}
    return results
