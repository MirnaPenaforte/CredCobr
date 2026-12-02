# Relatório de testes — 02/12/2026

## Resultado geral

- Suíte completa: **118 testes**, **112 aprovados**, **6 falharam** (`docker compose exec -T web pytest -q`).
- Django: `manage.py check` sem problemas; `migrate --check` sem migrações pendentes.
- JavaScript de créditos e associações: sintaxe válida (`node --check`). `git diff --check` sem erros.
- Serviços `web`, `db`, `redis`, `worker` e `beat` em execução.

## Fluxos conferidos na base local

- Responderam com HTTP 200: página inicial, boletos, relatórios de cobrança, créditos, usuários, recuperação de senha, dashboards CE/BA/PE, detalhe de boleto, boletos do cliente, detalhe de crédito, APIs de boletos e créditos, download de relatório de cobrança, PDF de crédito e exportação XLSX filtrada.
- Posição local consultada: **28.357 linhas de crédito**, **143.181 boletos** e **6 execuções de relatório**.
- No navegador: a rolagem acrescentou linhas de **25 para 50**; o filtro por código retornou **7 linhas**; “Ver associação” exibiu **15 campos** sem trocar de página; um nome longo foi cortado visualmente e manteve o nome completo no atributo de dica; a área da tabela passou a caber na janela de 720 px após ajuste de altura.

## Seis falhas da suíte

| Teste | Resultado observado | Avaliação |
| --- | --- | --- |
| `test_command_source_all_invokes_legacy_adapter` | O comando recusa a coleta vazia com `CommandError`. | O teste espera sucesso com zero títulos; a proteção atual impede gerar relatórios sem dados. |
| `test_command_handles_collection_failure_gracefully` | Falha de conexão simulada é convertida em `CommandError`. | O teste espera mensagem de conclusão após a falha; a proteção atual interrompe o pipeline. |
| `test_email_is_idempotent` | Relatório sintético sem arquivo não é enviado; caixa de e-mail fica vazia. | O teste precisa de anexo válido para exercitar idempotência no fluxo atual. |
| `test_full_pipeline_respects_lock` | Resposta simulada da coleta não contém a etapa `legacy` nem linhas importadas; a tarefa interrompe o pipeline. | A simulação não satisfaz o contrato atual, que também exige seis relatórios e entregas de e-mail. |
| `test_supplementary_collection_respects_lock` | `run_supplementary_collection` não existe em `core.tasks`. | Requer decidir se a função ainda é necessária ou se o teste é legado. |
| `test_context_manager_acquires_and_holds_lock` | O lock é liberado ao sair do contexto; nova aquisição funciona. | A expectativa do teste contradiz a implementação atual do gerenciador de contexto. |

## Limites da verificação

- A conexão com o SQL Server externo expirou; não foi possível testar a coleta em tempo real nem confirmar mudanças recentes nas views.
- E-mail e WhatsApp foram cobertos apenas pelos testes automatizados; nenhum envio externo foi disparado nesta verificação.
- A navegação manual cobriu os fluxos principais citados acima. Não equivale a testar todas as combinações de dados, filtros, permissões e tamanhos de tela.
