# Concessionária BzS ERP · UFAPE (Sistemas de Informação · 1ª VA)

- **Sistema em Produção (Streamlit Cloud):** https://concessionaria-bzs-erp-mwgkd3apw6bqdlzljgvfww.streamlit.app/
- **Repositório GitHub:** https://github.com/manelbsz/concessionaria-bzs-erp
- **Autor:** Emanuel Bezerra Santos
- **Docente:** Prof. Dr. Assuero Ximenes

ERP modular desenvolvido em **Python + Streamlit + PostgreSQL (Supabase)** com autenticação **Google OAuth 2.0** e transações atômicas executadas diretamente no banco de dados (PL/pgSQL via `supabase.rpc`).

Todos os registros possuem `created_at` (e histórico de mudanças de status de veículos por trigger), sem exclusão física (`ON DELETE RESTRICT` + `ativo = false`), mantendo a base íntegra e pronta para o dashboard de Business Intelligence (BI) da 2ª VA.

---

## 1. Estrutura do Projeto

```text
├── app.py                              # Entrypoint: gate de autenticação Google e st.navigation
├── requirements.txt                    # Dependências para execução local e Streamlit Community Cloud
├── sql/
│   └── schema.sql                      # Tabelas, FKs, triggers, funções transacionais RPC, views e RLS
├── .streamlit/
│   ├── config.toml                     # Tema visual (Verde Musgo #344D0E)
│   └── secrets.toml.example            # Modelo de credenciais (Supabase + Google OAuth)
├── core/                               # Camada de infraestrutura, domínio e dados (sem UI Streamlit)
│   ├── db.py                           # Cliente supabase-py e tradução de erros do PostgreSQL
│   ├── auth.py                         # Google OAuth nativo (Streamlit + Authlib) + gate de acesso
│   ├── validators.py                   # Validações puras de CPF, CNPJ, CNH, Placa, Chassi e BRL
│   └── repositories.py                 # CRUD e chamadas RPC transacionais (isoladas das páginas)
└── pages/                              # Telas modulares do Streamlit
    ├── dashboard.py                    # KPIs, frota, devoluções pendentes, auditoria e consistência
    ├── cadastros.py                    # CRUD de Clientes e Montadoras/Fornecedores
    ├── patio.py                        # Estoque, manutenção (Disponível <-> Manutenção) e histórico
    ├── aquisicoes.py                   # Compras de frota (Compras -> Pátio -> Financeiro)
    ├── comercial.py                    # Vendas, Locações e Devoluções com multa/avaria
    └── financeiro.py                   # Livro-Razão (Contas a Pagar/Receber), Baixas e Auditoria
```

---

## 2. Arquitetura Transacional (Integração entre Módulos)

Como a API REST do Supabase executa cada chamada como uma transação independente, todas as operações multi-módulo foram implementadas como **funções PL/pgSQL** em `sql/schema.sql`, chamadas pela camada `core/repositories.py` via `supabase.rpc(...)` com bloqueio pessimista (`SELECT ... FOR UPDATE`):

| Operação | Função SQL (RPC) | Efeito Atômico (Tudo ou Nada) |
|---|---|---|
| **Aquisição (Compra)** | `fn_registrar_aquisicao` | Insere veículo em `veiculos` (`Disponível`) + registra em `aquisicoes` + lança `PAGAR` (`AQUISICAO`) em `contas_financeiras` + audita. |
| **Venda** | `fn_registrar_venda` | Trava veículo `Disponível` → altera para `Vendido` + registra `VENDA` em `operacoes_comerciais` + lança `RECEBER` (`VENDA`) + audita. |
| **Locação** | `fn_registrar_locacao` | Trava veículo `Disponível` → altera para `Alugado` + registra `LOCACAO` (`ATIVA`) + lança `RECEBER` (`LOCACAO`) das diárias + audita. |
| **Devolução** | `fn_registrar_devolucao` | Encerra contrato (`ENCERRADA`) + retorna veículo para `Disponível` + calcula atraso (`R$ 150/dia`) + avarias e lança `RECEBER` (`MULTA_AVARIA`) se houver extra + audita. |
| **Baixa Financeira** | `fn_baixar_conta` | Trava título `ABERTO` → altera para `PAGO` (despesa) ou `RECEBIDO` (receita) com `data_baixa` e `baixado_por` + audita. |
| **Manutenção** | `fn_alterar_manutencao` | Move veículo entre `Disponível` e `Manutenção` (bloqueia se `Alugado` ou `Vendido`) + trigger grava `historico_status_veiculo` + audita. |

---

## 3. Configuração do Banco de Dados (Supabase)

1. Crie um projeto no [Supabase](https://supabase.com).
2. Abra **SQL Editor > New query**, cole todo o conteúdo de `sql/schema.sql` e clique em **Run**.
3. Em **Project Settings > API**, copie a **Project URL** e a chave **`service_role`** (ela roda somente no servidor Streamlit e nunca vai para o navegador; o RLS bloqueia acessos via chave pública `anon`).

---

## 4. Configuração do Login com Google (OAuth 2.0)

1. Acesse [Google Cloud Console > APIs & Services > Credentials](https://console.cloud.google.com/apis/credentials).
2. Crie um **OAuth 2.0 Client ID** do tipo **Web application**.
3. Em **Authorized redirect URIs**, adicione:
   - Local: `http://localhost:8501`
   - Streamlit Community Cloud: `https://SEU-APP.streamlit.app`
4. Copie o **Client ID** e o **Client Secret**.

---

## 5. Como Rodar Localmente

```bash
# 1. Criar e ativar ambiente virtual (recomendado)
python -m venv .venv
# Windows: .venv\Scripts\activate
# Linux/macOS: source .venv/bin/activate

# 2. Instalar dependências
pip install -r requirements.txt

# 3. Configurar credenciais
cp .streamlit/secrets.toml.example .streamlit/secrets.toml
# Edite .streamlit/secrets.toml preenchendo [supabase] e [auth.google]

# 4. Executar o ERP
streamlit run app.py
```

---

## 6. Deploy no Streamlit Community Cloud

1. Suba este repositório para o GitHub (o `.gitignore` já impede o envio de `.streamlit/secrets.toml`).
2. Acesse [share.streamlit.io](https://share.streamlit.io) e clique em **New app**, selecionando seu repositório e `app.py`.
3. Em **Advanced settings > Secrets**, cole o conteúdo preenchido do `.streamlit/secrets.toml.example` (lembrando de ajustar `redirect_uri` para a URL final `https://SEU-APP.streamlit.app/oauth2callback`).
4. Clique em **Deploy**.
