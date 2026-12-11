# Omni Research Engine — instruções para agentes

Protótipo de inteligência TradFi/cripto, relatórios e CRM. `app.py` é a UI Streamlit; `backend.py` serve API Flask (health em `/api/health`) e cotação/fallbacks; `OmniCRM.html` é o painel CRM. Pandas, NumPy, Plotly e ReportLab constam em `requirements.txt`. `main` usa feeds gratuitos no MVP; a rota Flask `/` depende de um HTML externo ao repositório.

Comandos: `python -m venv .venv`, `.venv/bin/python -m pip install -r requirements.txt`, `.venv/bin/streamlit run app.py` (UI), `OMNI_HOST=127.0.0.1 .venv/bin/python backend.py` (API), `.venv/bin/python -m unittest discover -s tests -v` (testes com mocks). Ver [README](README.md) para limites e sinais de dados desatualizados.

P0: piloto só B2B de apoio CNPI com revisão/assinatura humana (CVM 20), auditoria de cinco anos e fontes licenciadas; Yahoo/dados simulados não entram no comercial. Não dê recomendações autônomas ao varejo; valide tese comercial antes de código novo nessa etapa.

[DECISIONS.md](https://github.com/donbertoni/tangie-labs/blob/main/docs/governance/DECISIONS.md#omni-research-engine) · [Go/No-Go](https://app.devin.ai/attachments/caa4cb17-c657-449a-b9a8-e0c14e726e6e/omni_pesquisa_mercado_go_no_go.md) · [Relatório jurídico](https://app.devin.ai/attachments/a78e2d7d-a28c-4f3c-a039-8d23eab3cd2d/relatorio-juridico-regulatorio-tangie-labs.md).
