# Documentação Técnica — Concessionária BzS ERP

**Instituição:** Universidade Federal do Agreste de Pernambuco (UFAPE)  
**Disciplina:** Sistemas de Informação — 1ª Verificação de Aprendizagem (1ª VA)  
**Docente:** Prof. Dr. Assuero Ximenes  
**Discente / Autor:** Emanuel Bezerra Santos  
**Sistema:** Concessionária BzS ERP (Dealer Management System)  
**Acesso em Produção:** https://concessionaria-bzs-erp-mwgkd3apw6bqdlzljgvfww.streamlit.app/  
**Repositório:** https://github.com/manelbsz/concessionaria-bzs-erp  
**Stack Tecnológica:** Python · Streamlit · PostgreSQL (Supabase) · Google OAuth 2.0  

---

## 1. Descrição do Sistema

### 1.1 Contextualização do Problema
Em concessionárias e locadoras de veículos de pequeno e médio porte, é recorrente a fragmentação da operação em controles paralelos — planilhas eletrônicas isoladas para o pátio, controles manuais de contratos de locação, pastas físicas de notas fiscais de compra e planilhas financeiras separadas para contas a pagar e a receber. Esse modelo descentralizado gera problemas críticos de gestão:

- **Inconsistência de estoque:** veículos já vendidos ou alugados continuam listados como disponíveis, provocando vendas duplicadas ou conflitos de agenda.
- **Retrabalho operacional:** um mesmo evento (como uma venda ou aquisição) precisa ser redigitado no estoque, no controle comercial e no financeiro, aumentando a incidência de erros humanos.
- **Perda de rastreabilidade financeira:** multas por atraso na devolução, avarias em vistorias e margens reais de venda deixam de ser espelhadas no fluxo de caixa.
- **Impossibilidade de análise gerencial confiável:** sem carimbos temporais (`created_at`), chaves estrangeiras e histórico preservado, torna-se inviável extrair indicadores de Business Intelligence (BI).

### 1.2 Objetivo do Sistema
O **Concessionária BzS ERP** tem como objetivo centralizar e integrar, em uma única base de dados relacional hospedada na nuvem, todo o ciclo operacional de uma concessionária — da aquisição do veículo junto à montadora até sua venda ou locação, devolução e liquidação financeira.

Além de eliminar o retrabalho na rotina diária (1ª VA), o sistema foi arquitetado para **preservar integralmente o histórico transacional**: todas as tabelas possuem carimbo temporal `created_at` (e `updated_at`), não há exclusão física de registros (`ON DELETE RESTRICT` combinado a inativação lógica `ativo = false`) e todas as mudanças de status dos veículos são gravadas automaticamente via *trigger* na tabela `historico_status_veiculo`. Essa estrutura prepara o banco para alimentar diretamente o **dashboard de Business Intelligence (BI) da 2ª VA** (análise de faturamento temporal, giro de estoque, margem por marca/categoria e inadimplência).

### 1.3 Escopo das Funcionalidades Implementadas
O sistema foi estruturado em Python com **Streamlit** (interface multi-página modular em `app.py`, `core/` e `pages/`), banco de dados **PostgreSQL no Supabase** (consumido via SDK `supabase-py` com funções transacionais PL/pgSQL) e **Autenticação Google OAuth 2.0**:

- **Controle de Acesso:** bloqueio integral de todas as telas até autenticação via conta Google, associando cada operação registrada ao e-mail autenticado.
- **Cadastros Base (CRM):** gestão de clientes (CPF e CNH únicos) e montadoras/fornecedores (CNPJ único) com edição e inativação segura.
- **Pátio & Frota (Estoque):** controle de veículos com status em tempo real (`Disponível`, `Alugado`, `Vendido`, `Manutenção`), movimentação de manutenção e histórico automático de transições.
- **Aquisições (Compras):** compra de veículos junto a montadoras com entrada simultânea no pátio e geração automática de conta a pagar.
- **Comercial (Vendas e Locações):** venda de veículos com cálculo de margem bruta, contratação de locações por diárias e registro de devoluções com cálculo automático de multa por atraso (`R$ 150,00/dia`) e avarias.
- **Financeiro e Auditoria:** Livro-Razão integrado (Contas a Pagar e a Receber), baixa de títulos (`PAGO` / `RECEBIDO`), log transacional por módulo e view automática de verificação de consistência do banco.

---

## 2. Descrição dos Módulos

A aplicação segue separação em camadas: as telas em `pages/` cuidam exclusivamente da interface Streamlit, enquanto `core/repositories.py`, `core/db.py`, `core/validators.py` e `core/auth.py` concentram as regras, validações, acesso ao banco e autenticação.

### 2.1 Autenticação (Controle de Acesso) — `core/auth.py` e `app.py`
- **Papel:** protege todas as rotas e páginas do ERP por meio do fluxo **Google OAuth 2.0 / OpenID Connect** (Authorization Code Flow com proteção anti-CSRF por `state` assinado com HMAC-SHA256). Nenhum módulo é renderizado ou exibido na barra lateral enquanto o usuário não estiver autenticado (`require_auth()`).
- **Relação com o sistema:** fornece o objeto `AuthUser` (`name`, `email`, `picture`), exibido na barra lateral e propagado como parâmetro `p_usuario_email` em todas as transações de Aquisição, Venda, Locação, Devolução, Manutenção e Baixa Financeira, garantindo responsabilidade e rastreabilidade na Auditoria.

### 2.2 Cadastros / CRM (Clientes e Fornecedores/Montadoras) — `pages/cadastros.py`
- **Papel:** realiza o CRUD completo (criação, listagem com busca, edição e inativação lógica) de **Clientes** e **Fornecedores/Montadoras**, validando matematicamente dígitos verificadores de CPF e CNPJ e impedindo duplicidades.
- **Relação com o sistema:** atua como base mestre (*Master Data*). Clientes ativos alimentam o módulo **Comercial** (Vendas e Locações); Montadoras ativas alimentam o módulo **Aquisições** e o vínculo de procedência em **Pátio & Frota**.

### 2.3 Pátio & Frota (Estoque de Veículos) — `pages/patio.py`
- **Papel:** centraliza o inventário físico da concessionária, exibindo placa, chassi (VIN), marca, modelo, ano, categoria, custo, preço de venda, valor de diária e status atual. Permite cadastro manual, edição de atributos comerciais (exceto veículos vendidos), envio/retorno de **Manutenção** (`Disponível ↔ Manutenção`) e consulta ao histórico de status.
- **Relação com o sistema:** recebe novas entradas do módulo **Aquisições** e tem seus status governados pelas operações do módulo **Comercial** (`Vendido`, `Alugado`, retorno a `Disponível`). Toda mudança dispara o *trigger* `trg_veiculos_historico_status`, gravando a transição para análises de giro de estoque.

### 2.4 Comercial (Vendas e Locações) — `pages/comercial.py`
- **Papel:** executa as operações geradoras de receita em três subfluxos:
  1. **Vendas:** vincula cliente e veículo disponível, exibe margem bruta estimada (`valor_venda - custo`) e formaliza a venda.
  2. **Locações:** vincula cliente e veículo disponível por uma quantidade de diárias, calculando o valor total (`qtd_diarias × valor_diaria`) e a data prevista de devolução.
  3. **Devoluções:** encerra contratos ativos, calcula dias de atraso e multa (`R$ 150,00/dia`), permite lançar taxa de avaria na vistoria e libera o veículo no pátio.
- **Relação com o sistema:** consome **Cadastros (Clientes)** e **Pátio (Veículos Disponíveis)**, altera atomicamente o estado do veículo e gera os títulos de receita correspondentes no **Financeiro** e registros na **Auditoria**.

### 2.5 Aquisições (Compras) — `pages/aquisicoes.py`
- **Papel:** registra a entrada de novos veículos comprados de montadoras parceiras, capturando fornecedor, nota fiscal (NF-e), vencimento da despesa, dados técnicos do veículo e valor de compra.
- **Relação com o sistema:** consome **Cadastros (Fornecedores)** e, em uma única transação no banco, insere o veículo fisicamente em **Pátio & Frota** como `Disponível` e lança a obrigação em **Financeiro (Contas a Pagar)**.

### 2.6 Financeiro (Livro-Razão de Receitas e Despesas) — `pages/financeiro.py`
- **Papel:** apresenta o Livro-Razão consolidado (`vw_livro_razao`) com todas as Contas a Receber (`RECEBER`) e Contas a Pagar (`PAGAR`), filtros por tipo, situação (`ABERTO`, `VENCIDO`, `RECEBIDO`, `PAGO`) e categoria (`VENDA`, `LOCACAO`, `MULTA_AVARIA`, `AQUISICAO`), KPIs de competência e caixa realizado, além da operação de **Dar Baixa** (`fn_baixar_conta`).
- **Relação com o sistema:** não permite lançamentos manuais soltos — todo título financeiro é criado automaticamente como espelho exato das operações em **Aquisições** e **Comercial** (garantido pela constraint `ck_contas_origem` no PostgreSQL).

### 2.7 Auditoria (Log Transacional) — `pages/financeiro.py` e `pages/dashboard.py`
- **Papel:** registra a trilha cronológica de todas as operações relevantes na tabela `auditoria`, informando ação executada, array de módulos integrados (ex.: `Comercial → Pátio → Financeiro`), entidade afetada, payload JSONB de detalhes, usuário Google responsável e timestamp. Em conjunto com o **Dashboard**, exibe também o painel `vw_verificacao_consistencia`, que audita em tempo real a integridade referencial entre os módulos.
- **Relação com o sistema:** é acionada internamente por todas as funções PL/pgSQL (`fn_auditar`), garantindo que nenhum commit transacional ocorra sem registro de auditoria.

---

## 3. Modelo de Dados

O modelo relacional implementado no PostgreSQL (`sql/schema.sql`) utiliza integridade referencial estrita (`ON DELETE RESTRICT`), restrições `UNIQUE` e `CHECK`, e consolida **Vendas** e **Locações** na tabela `operacoes_comerciais` (diferenciadas pelo discriminador `tipo ∈ {'VENDA', 'LOCACAO'}` e regras condicionais específicas), evitando tabelas desconexas e simplificando consultas analíticas para o BI da 2ª VA. A identidade dos **Usuários** é federada via Google OAuth 2.0 e referenciada pelo atributo `usuario_email` nas entidades transacionais.

### 3.1 Diagrama Entidade-Relacionamento (MER — Mermaid.js)

```mermaid
erDiagram
    USUARIOS_OAUTH {
        varchar email PK "Identidade federada Google OAuth"
        varchar name
        varchar picture
    }

    CLIENTES {
        bigint id PK
        varchar nome
        char cpf UK "11 digitos"
        varchar cnh UK "11 digitos"
        varchar telefone
        varchar email
        boolean ativo
        timestamptz created_at
        timestamptz updated_at
    }

    FORNECEDORES {
        bigint id PK
        varchar razao_social
        char cnpj UK "14 digitos"
        varchar contato
        varchar telefone
        varchar email
        boolean ativo
        timestamptz created_at
        timestamptz updated_at
    }

    VEICULOS {
        bigint id PK
        varchar placa UK "Antiga ou Mercosul"
        varchar chassi UK "VIN 17 chars"
        varchar marca
        varchar modelo
        smallint ano_modelo
        varchar categoria
        varchar cor
        numeric custo
        numeric preco_venda
        numeric valor_diaria
        varchar status "Disponivel|Alugado|Vendido|Manutencao"
        bigint fornecedor_id FK
        boolean ativo
        timestamptz created_at
        timestamptz updated_at
    }

    AQUISICOES {
        bigint id PK
        bigint fornecedor_id FK
        bigint veiculo_id FK, UK
        numeric valor_compra
        varchar nota_fiscal
        varchar usuario_email FK
        timestamptz created_at
    }

    OPERACOES_COMERCIAIS {
        bigint id PK
        varchar tipo "VENDA | LOCACAO"
        bigint cliente_id FK
        bigint veiculo_id FK
        numeric valor_total
        varchar status "CONCLUIDA|ATIVA|ENCERRADA"
        varchar forma_pagamento
        integer qtd_diarias
        numeric valor_diaria
        date data_inicio
        date data_prevista_devolucao
        date data_devolucao
        integer dias_atraso
        numeric valor_multa_atraso
        numeric valor_avarias
        text observacoes
        varchar usuario_email FK
        timestamptz created_at
        timestamptz updated_at
    }

    CONTAS_FINANCEIRAS {
        bigint id PK
        varchar tipo "RECEBER | PAGAR"
        varchar categoria "VENDA|LOCACAO|MULTA_AVARIA|AQUISICAO"
        varchar descricao
        numeric valor
        date data_vencimento
        varchar status "ABERTO|RECEBIDO|PAGO"
        date data_baixa
        bigint operacao_id FK
        bigint aquisicao_id FK
        varchar usuario_email FK
        varchar baixado_por FK
        timestamptz created_at
        timestamptz updated_at
    }

    HISTORICO_STATUS_VEICULO {
        bigint id PK
        bigint veiculo_id FK
        varchar status_anterior
        varchar status_novo
        timestamptz created_at
    }

    AUDITORIA {
        bigint id PK
        varchar acao
        text_array modulos
        varchar entidade
        bigint entidade_id
        jsonb detalhes
        varchar usuario_email FK
        timestamptz created_at
    }

    FORNECEDORES ||--o{ VEICULOS : "fornece (1:N)"
    FORNECEDORES ||--o{ AQUISICOES : "realiza_compra (1:N)"
    VEICULOS ||--o| AQUISICOES : "origina_entrada (1:0..1)"
    CLIENTES ||--o{ OPERACOES_COMERCIAIS : "contrata_venda_ou_locacao (1:N)"
    VEICULOS ||--o{ OPERACOES_COMERCIAIS : "objeto_de_operacao (1:N)"
    OPERACOES_COMERCIAIS ||--o{ CONTAS_FINANCEIRAS : "gera_receita_e_multas (1:N)"
    AQUISICOES ||--|| CONTAS_FINANCEIRAS : "gera_despesa (1:1)"
    VEICULOS ||--o{ HISTORICO_STATUS_VEICULO : "registra_transicoes (1:N)"
    USUARIOS_OAUTH ||--o{ AQUISICOES : "registra (1:N)"
    USUARIOS_OAUTH ||--o{ OPERACOES_COMERCIAIS : "opera (1:N)"
    USUARIOS_OAUTH ||--o{ CONTAS_FINANCEIRAS : "lanca_e_baixa (1:N)"
    USUARIOS_OAUTH ||--o{ AUDITORIA : "audita (1:N)"
```

### 3.2 Descrição das Entidades e Cardinalidades

| Relacionamento | Cardinalidade | Descrição Técnica |
|---|---|---|
| `FORNECEDORES` → `VEICULOS` | **1 : N** | Uma montadora pode fornecer vários veículos; um veículo adquirido refere-se a uma montadora (`fornecedor_id`, opcional para entradas manuais). |
| `FORNECEDORES` → `AQUISICOES` | **1 : N** | Um fornecedor pode participar de múltiplas compras de frota ao longo do tempo. |
| `VEICULOS` → `AQUISICOES` | **1 : 0..1** | Cada veículo comprado tem no máximo um registro de aquisição (`uq_aquisicoes_veiculo`). |
| `CLIENTES` → `OPERACOES_COMERCIAIS` | **1 : N** | Um cliente pode realizar múltiplas compras (`VENDA`) e múltiplos contratos de aluguel (`LOCACAO`). |
| `VEICULOS` → `OPERACOES_COMERCIAIS` | **1 : N** | Um veículo pode passar por várias locações ao longo de sua vida útil e por no máximo uma venda (garantido pelo índice parcial `uq_operacoes_venda_por_veiculo`) e uma locação ativa por vez (`uq_operacoes_locacao_ativa_por_veiculo`). |
| `OPERACOES_COMERCIAIS` → `CONTAS_FINANCEIRAS` | **1 : N** | Uma venda gera 1 título `RECEBER` (`VENDA`); uma locação gera 1 título inicial (`LOCACAO`) e, caso haja atraso ou avaria na devolução, um 2º título extra (`MULTA_AVARIA`). |
| `AQUISICOES` → `CONTAS_FINANCEIRAS` | **1 : 1** | Cada aquisição de frota gera exatamente 1 título `PAGAR` (`AQUISICAO`). |
| `VEICULOS` → `HISTORICO_STATUS_VEICULO` | **1 : N** | Cada veículo acumula toda a linha do tempo de mudanças de status via trigger `trg_veiculos_historico_status`. |
| `USUARIOS_OAUTH` → Operações / Contas / Auditoria | **1 : N** | Cada conta Google autenticada assina todas as operações, baixas financeiras e eventos de log por meio do e-mail institucional/pessoal. |

---

## 4. Integração entre Módulos

A comunicação entre a interface Streamlit e o PostgreSQL no Supabase ocorre via API REST (PostgREST). Como chamadas REST individuais executam em transações separadas, **todas as operações multi-módulo foram encapsuladas em funções PL/pgSQL executadas via `supabase.rpc(...)`**. Dessa forma, o PostgreSQL garante **atomicidade (ACID)**: se qualquer validação ou inserção falhar no meio do caminho, todos os passos anteriores sofrem *rollback* automático, impossibilitando estados parciais no banco. Além disso, o uso de `SELECT ... FOR UPDATE` evita condições de corrida caso dois usuários tentem operar o mesmo veículo simultaneamente.

### 4.1 Fluxo de Venda de Veículo (`Comercial → Estoque → Financeiro → Auditoria`)
Executado pela função `public.fn_registrar_venda`:
1. **Validação e Bloqueio (Comercial + Pátio):** verifica se o cliente existe e está ativo; trava a linha do veículo com `SELECT ... FOR UPDATE` e confirma que `status = 'Disponível'`.
2. **Baixa no Estoque (Pátio):** executa `UPDATE public.veiculos SET status = 'Vendido'`. Automaticamente, o trigger `trg_veiculos_historico_status` grava a transição `Disponível → Vendido` em `historico_status_veiculo`.
3. **Registro Comercial:** executa `INSERT` em `public.operacoes_comerciais` com `tipo = 'VENDA'`, `status = 'CONCLUIDA'`, valor acordado, forma de pagamento e e-mail do operador.
4. **Espelho Financeiro:** executa `INSERT` em `public.contas_financeiras` com `tipo = 'RECEBER'`, `categoria = 'VENDA'`, `status = 'ABERTO'`, vencimento e vínculo `operacao_id`.
5. **Auditoria:** chama `fn_auditar`, gravando a trilha `['Comercial', 'Pátio', 'Financeiro']`, placa, cliente, valor e margem bruta calculada (`valor - custo`).

### 4.2 Fluxo de Locação e Devolução com Multas (`Comercial → Estoque → Financeiro → Auditoria`)

**Etapa A — Contratação da Locação (`public.fn_registrar_locacao`):**
1. Valida cliente ativo, trava o veículo (`FOR UPDATE`) com `status = 'Disponível'` e valida `qtd_diarias` entre 1 e 365.
2. Calcula no servidor `valor_total = qtd_diarias × veiculo.valor_diaria` e `data_prevista_devolucao = data_inicio + qtd_diarias`.
3. Atualiza `veiculos.status = 'Alugado'` (disparando o trigger de histórico).
4. Insere o contrato em `operacoes_comerciais` (`tipo = 'LOCACAO'`, `status = 'ATIVA'`).
5. Lança automaticamente o título `RECEBER` (`categoria = 'LOCACAO'`) em `contas_financeiras` e grava a trilha na `auditoria`.

**Etapa B — Registro de Devolução e Vistoria (`public.fn_registrar_devolucao`):**
1. Trava o contrato (`status = 'ATIVA'`) e o veículo associado (`status = 'Alugado'`), validando que `data_devolucao >= data_inicio` e `valor_avarias >= 0`.
2. Calcula automaticamente os encargos:
   - `dias_atraso = GREATEST(0, data_devolucao - data_prevista_devolucao)`
   - `valor_multa_atraso = dias_atraso × R$ 150,00`
   - `valor_extra = valor_multa_atraso + valor_avarias`
3. Encerra o contrato em `operacoes_comerciais` (`status = 'ENCERRADA'`, gravando data real, dias de atraso, multa, avarias e observações da vistoria).
4. Libera o veículo em `veiculos` alterando `status = 'Disponível'` (trigger registra `Alugado → Disponível`).
5. **Se `valor_extra > 0`:** insere automaticamente um novo título `RECEBER` em `contas_financeiras` com `categoria = 'MULTA_AVARIA'` vinculado ao mesmo `operacao_id`.
6. Registra a trilha na `auditoria` (`Comercial → Pátio → Financeiro` quando há cobrança extra, ou `Comercial → Pátio` quando devolvido no prazo e sem avarias).

### 4.3 Fluxo de Aquisição de Frota (`Compras → Estoque → Financeiro → Auditoria`)
Executado pela função `public.fn_registrar_aquisicao`:
1. Valida montadora ativa, unicidade de placa e chassi, nota fiscal e data de vencimento.
2. **Entrada Física (Pátio):** insere o novo veículo em `public.veiculos` com `status = 'Disponível'` e `fornecedor_id` preenchido (trigger grava entrada inicial no histórico).
3. **Registro da Compra (Compras):** insere o registro em `public.aquisicoes` com `fornecedor_id`, `veiculo_id`, `valor_compra`, `nota_fiscal` e `usuario_email`.
4. **Espelho Financeiro:** insere automaticamente um título `PAGAR` (`categoria = 'AQUISICAO'`, `status = 'ABERTO'`) em `public.contas_financeiras` vinculado via `aquisicao_id`.
5. **Auditoria:** grava a trilha `['Compras', 'Pátio', 'Financeiro']` com os IDs gerados.

---

## 5. Regras de Negócio

As regras de negócio são aplicadas em **dupla camada** — validação preventiva em Python (`core/validators.py` e `core/repositories.py`) e imposição definitiva no banco de dados PostgreSQL (`UNIQUE`, `CHECK`, índices parciais e funções PL/pgSQL) — assegurando integridade mesmo fora da interface gráfica.

### 5.1 Unicidade de Documentos e Identificadores Veiculares
- **Regra:** `CPF` (`uq_clientes_cpf`) e `CNH` (`uq_clientes_cnh`) são únicos em `clientes`; `CNPJ` (`uq_fornecedores_cnpj`) é único em `fornecedores`; `placa` (`uq_veiculos_placa`) e `chassi` (`uq_veiculos_chassi`) são únicos em `veiculos`. Além da unicidade, CPF e CNPJ têm seus dígitos verificadores validados matematicamente; a placa segue padrão antigo (`ABC1234`) ou Mercosul (`ABC1D23`); e o chassi segue o padrão internacional VIN (17 caracteres alfanuméricos, excluindo `I`, `O` e `Q`).
- **Justificativa no domínio:** em uma concessionária real, cadastros duplicados fragmentam o histórico de crédito/fidelidade do cliente, distorcem o volume comprado de montadoras e criam "carros fantasmas" no estoque, invalidando inventários fiscais e relatórios de BI.

### 5.2 Bloqueio de Operações para Veículos Não Disponíveis
- **Regra:** `fn_registrar_venda`, `fn_registrar_locacao` e `fn_alterar_manutencao(enviar=true)` bloqueiam qualquer tentativa sobre veículos cujo status seja diferente de `Disponível`, retornando erro claro (`st.error`) e realizando *rollback*. Complementarmente, os índices únicos parciais `uq_operacoes_venda_por_veiculo` e `uq_operacoes_locacao_ativa_por_veiculo` impedem no nível físico do banco duas vendas ou duas locações ativas para o mesmo bem.
- **Justificativa no domínio:** evita dupla venda (grave passivo jurídico), locação de veículo já em posse de outro cliente ou entrega de veículo que esteja em oficina (`Manutenção`).

### 5.3 Máquina de Estados e Transição Obrigatória de Status dos Veículos
- **Regra:** o campo `veiculos.status` aceita apenas `{Disponível, Alugado, Vendido, Manutenção}` (`ck_veiculos_status`), e a tela de edição do pátio não permite alterar o status manualmente. As transições só ocorrem pelas operações autorizadas:
  - Entrada manual / Aquisição → **`Disponível`**
  - Venda → `Disponível` → **`Vendido`** *(estado terminal — bloqueia novas operações e edições)*
  - Locação → `Disponível` → **`Alugado`** → Devolução → **`Disponível`**
  - Manutenção → `Disponível` ↔ **`Manutenção`**
- **Justificativa no domínio:** garante que o estado exibido no pátio seja sempre consequência fiel de um evento real auditado, permitindo medir com precisão na 2ª VA o tempo médio de permanência em pátio, taxa de ocupação da frota de locação e tempo em oficina.

### 5.4 Espelho Financeiro Automático e Integridade das Baixas
- **Regra:** a constraint `ck_contas_origem` obriga que todo título `RECEBER` esteja vinculado a uma `operacao_id` (Venda, Locação ou Multa/Avaria) e todo título `PAGAR` esteja vinculado a uma `aquisicao_id` (Compra de frota). Na baixa (`fn_baixar_conta`), títulos `PAGAR` só transitam para `PAGO` e títulos `RECEBER` só transitam para `RECEBIDO` (`ck_contas_status`), exigindo `data_baixa` preenchida (`ck_contas_baixa`) e bloqueando liquidação em duplicidade.
- **Justificativa no domínio:** elimina divergências entre o comercial e a controladoria — toda movimentação operacional nasce conciliada no Livro-Razão, distinguindo regime de competência (total faturado/comprado) de regime de caixa (efetivamente pago/recebido).

### 5.5 Preservação de Histórico para Business Intelligence (2ª VA) e Segurança
- **Regra:** todas as chaves estrangeiras utilizam `ON DELETE RESTRICT`, impedindo exclusões em cascata; clientes e montadoras são desativados logicamente (`ativo = false`), mantendo intactos todos os vínculos históricos e carimbos `created_at`. No Supabase, o *Row Level Security (RLS)* permanece ativado sem políticas públicas, restringindo o acesso à chave `service_role` executada exclusivamente no servidor Streamlit (armazenada em *Secrets* fora do repositório).
- **Justificativa no domínio:** assegura governança de dados, proteção contra acesso não autorizado à API do banco e integridade histórica completa para construção dos painéis analíticos da 2ª VA.
