# Omni Research Engine — contexto de produto

Protótipo TradFi/cripto para inteligência de mercado, relatórios e CRM. `app.py` é a UI Streamlit, `backend.py` a API Flask, e `OmniCRM.html` o painel CRM. A raiz Flask `/` aponta para `/home/ubuntu/Omnidashboard.html`, não versionado; não confunda esse dashboard com o CRM. A API expõe `/api/health`. Veja [AGENTS.md](AGENTS.md) e o [README](README.md) para execução e testes.

## Configuração e handoff

- `BRAPI_TOKEN` amplia cobertura B3. A API também lê `OMNI_CRM_WEBHOOK`, `OMNI_CORS_ORIGINS`, `OMNI_CACHE_TTL`, `OMNI_HOST`, `PORT` e `FLASK_DEBUG`. Guarde segredos fora do Git, vincule a API local a `127.0.0.1` e não use debug no deploy.
- Recupere o dashboard ausente ou documente um substituto antes de oferecer a raiz Flask em outro ambiente. Revise o [PR #1](https://github.com/donbertoni/OmniResearchEngine/pull/1) de CORS, autenticação do CRM e armazenamento da chave antes de expor a API.

## Gate P0

Piloto B2B apenas como apoio a analista CNPI, com revisão e assinatura humanas, auditoria de cinco anos e fontes licenciadas (CVM 20). Feeds gratuitos são para o MVP, não uma licença comercial. Sem recomendações autônomas ao varejo.
