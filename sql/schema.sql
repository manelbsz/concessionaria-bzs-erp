-- =====================================================================
-- Concessionária BzS ERP · schema.sql
-- Banco: PostgreSQL (Supabase)
-- Como executar: Supabase > SQL Editor > New query > colar tudo > Run
-- O script é idempotente: pode ser executado mais de uma vez.
-- =====================================================================
--
-- DECISÃO DE ARQUITETURA: transações dentro do banco
-- --------------------------------------------------
-- A API REST do Supabase (PostgREST) executa cada chamada como uma
-- transação separada. Se a aplicação fizesse a venda com 3 chamadas
-- (INSERT na operação, UPDATE no veículo, INSERT no financeiro) e a
-- terceira falhasse, o banco ficaria inconsistente.
--
-- Por isso, toda operação que envolve mais de um módulo é uma FUNÇÃO
-- PL/pgSQL (fn_registrar_venda, fn_registrar_locacao, ...). A aplicação
-- Python chama a função uma única vez via supabase.rpc(). O PostgreSQL
-- executa a função inteira em UMA transação: ou todos os passos são
-- gravados, ou nenhum é (rollback automático em qualquer RAISE/erro).
--
-- Os SELECT ... FOR UPDATE travam a linha do veículo/contrato/título
-- durante a transação, impedindo que dois usuários vendam ou aluguem o
-- mesmo carro ao mesmo tempo.
--
-- HISTÓRICO PARA BI (2ª VA)
-- -------------------------
-- * Todas as tabelas têm created_at (e updated_at quando há edição).
-- * Cadastros não são apagados fisicamente: "excluir" = ativo = false.
-- * Chaves estrangeiras usam ON DELETE RESTRICT (nenhum histórico some).
-- * historico_status_veiculo registra cada mudança de status (trigger).
-- * auditoria registra cada operação com usuário e módulos envolvidos.
-- =====================================================================


-- =====================================================================
-- 1. FUNÇÕES UTILITÁRIAS
-- =====================================================================

-- Data de hoje no fuso de Brasília (o servidor do Supabase roda em UTC).
create or replace function public.fn_hoje()
returns date
language sql
stable
as $$
  select (now() at time zone 'America/Sao_Paulo')::date;
$$;

-- Mantém updated_at atualizado em toda edição.
create or replace function public.tg_set_updated_at()
returns trigger
language plpgsql
as $$
begin
  new.updated_at := now();
  return new;
end;
$$;


-- =====================================================================
-- 2. TABELAS
-- =====================================================================

-- ---------------------------------------------------------------------
-- 2.1 Clientes
-- ---------------------------------------------------------------------
create table if not exists public.clientes (
  id          bigint generated always as identity primary key,
  nome        varchar(120) not null,
  cpf         char(11)     not null,
  cnh         varchar(11)  not null,
  telefone    varchar(20)  not null,
  email       varchar(160),
  ativo       boolean      not null default true,
  created_at  timestamptz  not null default now(),
  updated_at  timestamptz  not null default now(),
  constraint uq_clientes_cpf  unique (cpf),
  constraint uq_clientes_cnh  unique (cnh),
  constraint ck_clientes_nome check (length(trim(nome)) >= 3),
  constraint ck_clientes_cpf  check (cpf ~ '^[0-9]{11}$'),
  constraint ck_clientes_cnh  check (cnh ~ '^[0-9]{11}$')
);

-- ---------------------------------------------------------------------
-- 2.2 Fornecedores / Montadoras
-- ---------------------------------------------------------------------
create table if not exists public.fornecedores (
  id            bigint generated always as identity primary key,
  razao_social  varchar(160) not null,
  cnpj          char(14)     not null,
  contato       varchar(120) not null,
  telefone      varchar(20),
  email         varchar(160),
  ativo         boolean      not null default true,
  created_at    timestamptz  not null default now(),
  updated_at    timestamptz  not null default now(),
  constraint uq_fornecedores_cnpj   unique (cnpj),
  constraint ck_fornecedores_razao  check (length(trim(razao_social)) >= 3),
  constraint ck_fornecedores_cnpj   check (cnpj ~ '^[0-9]{14}$')
);

-- ---------------------------------------------------------------------
-- 2.3 Veículos / Estoque (Pátio)
-- ---------------------------------------------------------------------
create table if not exists public.veiculos (
  id             bigint generated always as identity primary key,
  placa          varchar(7)    not null,
  chassi         varchar(17)   not null,
  marca          varchar(60)   not null,
  modelo         varchar(80)   not null,
  ano_modelo     smallint      not null,
  categoria      varchar(20)   not null,
  cor            varchar(30),
  custo          numeric(12,2) not null,
  preco_venda    numeric(12,2) not null,
  valor_diaria   numeric(10,2) not null,
  status         varchar(12)   not null default 'Disponível',
  fornecedor_id  bigint references public.fornecedores(id) on delete restrict,
  ativo          boolean       not null default true,
  created_at     timestamptz   not null default now(),
  updated_at     timestamptz   not null default now(),
  constraint uq_veiculos_placa      unique (placa),
  constraint uq_veiculos_chassi     unique (chassi),
  constraint ck_veiculos_placa      check (placa ~ '^[A-Z]{3}[0-9][A-Z0-9][0-9]{2}$'),
  constraint ck_veiculos_chassi     check (chassi ~ '^[A-HJ-NPR-Z0-9]{17}$'),
  constraint ck_veiculos_ano        check (ano_modelo between 1950 and 2100),
  constraint ck_veiculos_categoria  check (categoria in ('Hatch','Sedan','SUV','Picape','Utilitário','Esportivo','Elétrico')),
  constraint ck_veiculos_valores    check (custo > 0 and preco_venda > 0 and valor_diaria > 0),
  constraint ck_veiculos_status     check (status in ('Disponível','Alugado','Vendido','Manutenção'))
);

create index if not exists ix_veiculos_status     on public.veiculos (status);
create index if not exists ix_veiculos_fornecedor on public.veiculos (fornecedor_id);

-- ---------------------------------------------------------------------
-- 2.4 Aquisições (compras de frota junto às montadoras)
-- ---------------------------------------------------------------------
create table if not exists public.aquisicoes (
  id             bigint generated always as identity primary key,
  fornecedor_id  bigint        not null references public.fornecedores(id) on delete restrict,
  veiculo_id     bigint        not null references public.veiculos(id)     on delete restrict,
  valor_compra   numeric(12,2) not null,
  nota_fiscal    varchar(44)   not null,
  usuario_email  varchar(160)  not null,
  created_at     timestamptz   not null default now(),
  constraint uq_aquisicoes_veiculo unique (veiculo_id),
  constraint ck_aquisicoes_valor   check (valor_compra > 0)
);

create index if not exists ix_aquisicoes_fornecedor on public.aquisicoes (fornecedor_id);
create index if not exists ix_aquisicoes_created    on public.aquisicoes (created_at);

-- ---------------------------------------------------------------------
-- 2.5 Operações Comerciais (vendas e locações)
-- ---------------------------------------------------------------------
create table if not exists public.operacoes_comerciais (
  id                       bigint generated always as identity primary key,
  tipo                     varchar(8)    not null,
  cliente_id               bigint        not null references public.clientes(id) on delete restrict,
  veiculo_id               bigint        not null references public.veiculos(id) on delete restrict,
  valor_total              numeric(12,2) not null,
  status                   varchar(10)   not null,
  forma_pagamento          varchar(30),
  -- Campos de locação
  qtd_diarias              integer,
  valor_diaria             numeric(10,2),
  data_inicio              date,
  data_prevista_devolucao  date,
  data_devolucao           date,
  dias_atraso              integer       not null default 0,
  valor_multa_atraso       numeric(12,2) not null default 0,
  valor_avarias            numeric(12,2) not null default 0,
  observacoes              text,
  usuario_email            varchar(160)  not null,
  created_at               timestamptz   not null default now(),
  updated_at               timestamptz   not null default now(),
  constraint ck_operacoes_tipo    check (tipo in ('VENDA','LOCACAO')),
  constraint ck_operacoes_status  check (status in ('CONCLUIDA','ATIVA','ENCERRADA')),
  constraint ck_operacoes_valor   check (valor_total > 0),
  constraint ck_operacoes_extras  check (dias_atraso >= 0 and valor_multa_atraso >= 0 and valor_avarias >= 0),
  constraint ck_operacoes_venda   check (
    tipo <> 'VENDA' or (status = 'CONCLUIDA' and forma_pagamento is not null)
  ),
  constraint ck_operacoes_locacao check (
    tipo <> 'LOCACAO' or (
      status in ('ATIVA','ENCERRADA')
      and qtd_diarias > 0
      and valor_diaria > 0
      and data_inicio is not null
      and data_prevista_devolucao = data_inicio + qtd_diarias
    )
  ),
  constraint ck_operacoes_devolucao check (
    (status <> 'ENCERRADA' or data_devolucao is not null)
    and (data_devolucao is null or data_devolucao >= data_inicio)
  )
);

-- Um veículo só pode ser vendido uma vez e só pode ter uma locação ativa.
create unique index if not exists uq_operacoes_venda_por_veiculo
  on public.operacoes_comerciais (veiculo_id) where tipo = 'VENDA';
create unique index if not exists uq_operacoes_locacao_ativa_por_veiculo
  on public.operacoes_comerciais (veiculo_id) where tipo = 'LOCACAO' and status = 'ATIVA';

create index if not exists ix_operacoes_cliente on public.operacoes_comerciais (cliente_id);
create index if not exists ix_operacoes_tipo    on public.operacoes_comerciais (tipo, status);
create index if not exists ix_operacoes_created on public.operacoes_comerciais (created_at);

-- ---------------------------------------------------------------------
-- 2.6 Contas Financeiras (livro-razão: a receber e a pagar)
-- ---------------------------------------------------------------------
create table if not exists public.contas_financeiras (
  id               bigint generated always as identity primary key,
  tipo             varchar(7)    not null,
  categoria        varchar(15)   not null,
  descricao        varchar(255)  not null,
  valor            numeric(12,2) not null,
  data_vencimento  date          not null,
  status           varchar(8)    not null default 'ABERTO',
  data_baixa       date,
  operacao_id      bigint references public.operacoes_comerciais(id) on delete restrict,
  aquisicao_id     bigint references public.aquisicoes(id)           on delete restrict,
  usuario_email    varchar(160)  not null,
  baixado_por      varchar(160),
  created_at       timestamptz   not null default now(),
  updated_at       timestamptz   not null default now(),
  constraint ck_contas_tipo       check (tipo in ('RECEBER','PAGAR')),
  constraint ck_contas_categoria  check (categoria in ('VENDA','LOCACAO','MULTA_AVARIA','AQUISICAO')),
  constraint ck_contas_valor      check (valor > 0),
  constraint ck_contas_status     check (
    (tipo = 'RECEBER' and status in ('ABERTO','RECEBIDO'))
    or (tipo = 'PAGAR' and status in ('ABERTO','PAGO'))
  ),
  constraint ck_contas_baixa      check (
    (status = 'ABERTO' and data_baixa is null)
    or (status <> 'ABERTO' and data_baixa is not null)
  ),
  -- Todo título nasce de uma operação de negócio: receitas vêm do
  -- Comercial e despesas vêm de Aquisições.
  constraint ck_contas_origem     check (
    (tipo = 'RECEBER' and operacao_id is not null and aquisicao_id is null)
    or (tipo = 'PAGAR' and aquisicao_id is not null and operacao_id is null)
  )
);

create index if not exists ix_contas_tipo_status on public.contas_financeiras (tipo, status);
create index if not exists ix_contas_vencimento  on public.contas_financeiras (data_vencimento);
create index if not exists ix_contas_operacao    on public.contas_financeiras (operacao_id);
create index if not exists ix_contas_aquisicao   on public.contas_financeiras (aquisicao_id);
create index if not exists ix_contas_created     on public.contas_financeiras (created_at);

-- ---------------------------------------------------------------------
-- 2.7 Histórico de status dos veículos (alimentado por trigger)
-- ---------------------------------------------------------------------
create table if not exists public.historico_status_veiculo (
  id               bigint generated always as identity primary key,
  veiculo_id       bigint      not null references public.veiculos(id) on delete restrict,
  status_anterior  varchar(12),
  status_novo      varchar(12) not null,
  created_at       timestamptz not null default now()
);

create index if not exists ix_historico_veiculo on public.historico_status_veiculo (veiculo_id, created_at);

-- ---------------------------------------------------------------------
-- 2.8 Auditoria (trilha de integração entre módulos)
-- ---------------------------------------------------------------------
create table if not exists public.auditoria (
  id             bigint generated always as identity primary key,
  acao           varchar(40)  not null,
  modulos        text[]       not null,
  entidade       varchar(40),
  entidade_id    bigint,
  detalhes       jsonb        not null default '{}'::jsonb,
  usuario_email  varchar(160) not null,
  created_at     timestamptz  not null default now()
);

create index if not exists ix_auditoria_created on public.auditoria (created_at);


-- =====================================================================
-- 3. TRIGGERS
-- =====================================================================

drop trigger if exists trg_clientes_updated_at on public.clientes;
create trigger trg_clientes_updated_at
  before update on public.clientes
  for each row execute function public.tg_set_updated_at();

drop trigger if exists trg_fornecedores_updated_at on public.fornecedores;
create trigger trg_fornecedores_updated_at
  before update on public.fornecedores
  for each row execute function public.tg_set_updated_at();

drop trigger if exists trg_veiculos_updated_at on public.veiculos;
create trigger trg_veiculos_updated_at
  before update on public.veiculos
  for each row execute function public.tg_set_updated_at();

drop trigger if exists trg_operacoes_updated_at on public.operacoes_comerciais;
create trigger trg_operacoes_updated_at
  before update on public.operacoes_comerciais
  for each row execute function public.tg_set_updated_at();

drop trigger if exists trg_contas_updated_at on public.contas_financeiras;
create trigger trg_contas_updated_at
  before update on public.contas_financeiras
  for each row execute function public.tg_set_updated_at();

-- Registra toda entrada e mudança de status de veículo.
create or replace function public.tg_veiculos_historico_status()
returns trigger
language plpgsql
as $$
begin
  if tg_op = 'INSERT' then
    insert into public.historico_status_veiculo (veiculo_id, status_anterior, status_novo)
    values (new.id, null, new.status);
  elsif new.status is distinct from old.status then
    insert into public.historico_status_veiculo (veiculo_id, status_anterior, status_novo)
    values (new.id, old.status, new.status);
  end if;
  return new;
end;
$$;

drop trigger if exists trg_veiculos_historico_status on public.veiculos;
create trigger trg_veiculos_historico_status
  after insert or update of status on public.veiculos
  for each row execute function public.tg_veiculos_historico_status();


-- =====================================================================
-- 4. FUNÇÕES TRANSACIONAIS (chamadas pelo Python via supabase.rpc)
-- =====================================================================
-- Cada função = uma transação. Qualquer "raise exception" desfaz todos
-- os passos anteriores da mesma função (rollback automático).

-- ---------------------------------------------------------------------
-- 4.1 Registro de auditoria
-- ---------------------------------------------------------------------
create or replace function public.fn_auditar(
  p_acao          text,
  p_modulos       text[],
  p_entidade      text,
  p_entidade_id   bigint,
  p_detalhes      jsonb,
  p_usuario_email text
)
returns bigint
language plpgsql
set search_path = public
as $$
declare
  v_id bigint;
begin
  insert into public.auditoria (acao, modulos, entidade, entidade_id, detalhes, usuario_email)
  values (p_acao, p_modulos, p_entidade, p_entidade_id, coalesce(p_detalhes, '{}'::jsonb),
          coalesce(nullif(trim(p_usuario_email), ''), 'desconhecido'))
  returning id into v_id;
  return v_id;
end;
$$;

-- ---------------------------------------------------------------------
-- 4.2 Aquisição: Compras -> Pátio -> Financeiro (DESPESA)
-- ---------------------------------------------------------------------
create or replace function public.fn_registrar_aquisicao(
  p_fornecedor_id   bigint,
  p_placa           text,
  p_chassi          text,
  p_marca           text,
  p_modelo          text,
  p_ano_modelo      integer,
  p_categoria       text,
  p_cor             text,
  p_valor_compra    numeric,
  p_preco_venda     numeric,
  p_valor_diaria    numeric,
  p_nota_fiscal     text,
  p_data_vencimento date,
  p_usuario_email   text
)
returns jsonb
language plpgsql
set search_path = public
as $$
declare
  v_fornecedor   public.fornecedores%rowtype;
  v_placa        text := upper(regexp_replace(coalesce(p_placa, ''),  '[^A-Za-z0-9]', '', 'g'));
  v_chassi       text := upper(regexp_replace(coalesce(p_chassi, ''), '[^A-Za-z0-9]', '', 'g'));
  v_veiculo_id   bigint;
  v_aquisicao_id bigint;
  v_conta_id     bigint;
begin
  -- Validações
  select * into v_fornecedor from public.fornecedores where id = p_fornecedor_id;
  if not found or not v_fornecedor.ativo then
    raise exception 'Montadora/fornecedor inválido ou inativo.';
  end if;
  if exists (select 1 from public.veiculos where placa = v_placa) then
    raise exception 'Placa % já cadastrada no pátio.', v_placa;
  end if;
  if exists (select 1 from public.veiculos where chassi = v_chassi) then
    raise exception 'Chassi % já cadastrado no pátio.', v_chassi;
  end if;
  if coalesce(trim(p_nota_fiscal), '') = '' then
    raise exception 'Informe o número da nota fiscal.';
  end if;
  if p_data_vencimento is null then
    raise exception 'Informe o vencimento da conta a pagar.';
  end if;

  -- 1) Pátio: veículo entra como Disponível
  insert into public.veiculos (placa, chassi, marca, modelo, ano_modelo, categoria, cor,
                               custo, preco_venda, valor_diaria, status, fornecedor_id)
  values (v_placa, v_chassi, trim(p_marca), trim(p_modelo), p_ano_modelo, p_categoria,
          nullif(trim(coalesce(p_cor, '')), ''), p_valor_compra, p_preco_venda, p_valor_diaria,
          'Disponível', p_fornecedor_id)
  returning id into v_veiculo_id;

  -- 2) Compras: registro da aquisição
  insert into public.aquisicoes (fornecedor_id, veiculo_id, valor_compra, nota_fiscal, usuario_email)
  values (p_fornecedor_id, v_veiculo_id, p_valor_compra, trim(p_nota_fiscal), p_usuario_email)
  returning id into v_aquisicao_id;

  -- 3) Financeiro: conta a pagar (DESPESA)
  insert into public.contas_financeiras (tipo, categoria, descricao, valor, data_vencimento,
                                         aquisicao_id, usuario_email)
  values ('PAGAR', 'AQUISICAO',
          format('Compra #%s · %s %s (%s) · %s · NF %s', v_aquisicao_id, trim(p_marca), trim(p_modelo),
                 v_placa, v_fornecedor.razao_social, trim(p_nota_fiscal)),
          p_valor_compra, p_data_vencimento, v_aquisicao_id, p_usuario_email)
  returning id into v_conta_id;

  -- 4) Auditoria
  perform public.fn_auditar('AQUISICAO', array['Compras','Pátio','Financeiro'], 'aquisicoes', v_aquisicao_id,
    jsonb_build_object('veiculo_id', v_veiculo_id, 'placa', v_placa, 'fornecedor', v_fornecedor.razao_social,
                       'valor', p_valor_compra, 'conta_id', v_conta_id),
    p_usuario_email);

  return jsonb_build_object('aquisicao_id', v_aquisicao_id, 'veiculo_id', v_veiculo_id, 'conta_id', v_conta_id);
end;
$$;

-- ---------------------------------------------------------------------
-- 4.3 Venda: Comercial -> Pátio (Vendido) -> Financeiro (RECEITA)
-- ---------------------------------------------------------------------
create or replace function public.fn_registrar_venda(
  p_cliente_id      bigint,
  p_veiculo_id      bigint,
  p_valor           numeric,
  p_forma_pagamento text,
  p_data_vencimento date,
  p_usuario_email   text
)
returns jsonb
language plpgsql
set search_path = public
as $$
declare
  v_cliente     public.clientes%rowtype;
  v_veiculo     public.veiculos%rowtype;
  v_operacao_id bigint;
  v_conta_id    bigint;
begin
  select * into v_cliente from public.clientes where id = p_cliente_id;
  if not found or not v_cliente.ativo then
    raise exception 'Cliente inválido ou inativo.';
  end if;

  -- Trava a linha do veículo até o fim da transação (concorrência).
  select * into v_veiculo from public.veiculos where id = p_veiculo_id for update;
  if not found or not v_veiculo.ativo then
    raise exception 'Veículo inválido ou inativo.';
  end if;
  if v_veiculo.status <> 'Disponível' then
    raise exception 'Operação bloqueada: o veículo % está "%".', v_veiculo.placa, v_veiculo.status;
  end if;
  if p_valor is null or p_valor <= 0 then
    raise exception 'Valor de venda inválido.';
  end if;
  if coalesce(trim(p_forma_pagamento), '') = '' then
    raise exception 'Informe a forma de pagamento.';
  end if;

  -- 1) Pátio: bloqueia o veículo
  update public.veiculos set status = 'Vendido' where id = p_veiculo_id;

  -- 2) Comercial: registra a venda
  insert into public.operacoes_comerciais (tipo, cliente_id, veiculo_id, valor_total, status,
                                           forma_pagamento, usuario_email)
  values ('VENDA', p_cliente_id, p_veiculo_id, p_valor, 'CONCLUIDA', trim(p_forma_pagamento), p_usuario_email)
  returning id into v_operacao_id;

  -- 3) Financeiro: conta a receber (RECEITA)
  insert into public.contas_financeiras (tipo, categoria, descricao, valor, data_vencimento,
                                         operacao_id, usuario_email)
  values ('RECEBER', 'VENDA',
          format('Venda #%s · %s %s (%s) · %s', v_operacao_id, v_veiculo.marca, v_veiculo.modelo,
                 v_veiculo.placa, v_cliente.nome),
          p_valor, coalesce(p_data_vencimento, public.fn_hoje()), v_operacao_id, p_usuario_email)
  returning id into v_conta_id;

  -- 4) Auditoria
  perform public.fn_auditar('VENDA', array['Comercial','Pátio','Financeiro'], 'operacoes_comerciais', v_operacao_id,
    jsonb_build_object('placa', v_veiculo.placa, 'cliente', v_cliente.nome, 'valor', p_valor,
                       'margem', p_valor - v_veiculo.custo, 'conta_id', v_conta_id),
    p_usuario_email);

  return jsonb_build_object('operacao_id', v_operacao_id, 'conta_id', v_conta_id);
end;
$$;

-- ---------------------------------------------------------------------
-- 4.4 Locação: Comercial -> Pátio (Alugado) -> Financeiro (RECEITA)
-- ---------------------------------------------------------------------
create or replace function public.fn_registrar_locacao(
  p_cliente_id      bigint,
  p_veiculo_id      bigint,
  p_qtd_diarias     integer,
  p_data_inicio     date,
  p_data_vencimento date,
  p_usuario_email   text
)
returns jsonb
language plpgsql
set search_path = public
as $$
declare
  v_cliente     public.clientes%rowtype;
  v_veiculo     public.veiculos%rowtype;
  v_valor       numeric(12,2);
  v_operacao_id bigint;
  v_conta_id    bigint;
begin
  select * into v_cliente from public.clientes where id = p_cliente_id;
  if not found or not v_cliente.ativo then
    raise exception 'Cliente inválido ou inativo.';
  end if;

  select * into v_veiculo from public.veiculos where id = p_veiculo_id for update;
  if not found or not v_veiculo.ativo then
    raise exception 'Veículo inválido ou inativo.';
  end if;
  if v_veiculo.status <> 'Disponível' then
    raise exception 'Operação bloqueada: o veículo % está "%".', v_veiculo.placa, v_veiculo.status;
  end if;
  if p_qtd_diarias is null or p_qtd_diarias < 1 or p_qtd_diarias > 365 then
    raise exception 'A quantidade de diárias deve estar entre 1 e 365.';
  end if;
  if p_data_inicio is null then
    raise exception 'Informe a data de retirada.';
  end if;

  v_valor := p_qtd_diarias * v_veiculo.valor_diaria;

  -- 1) Pátio
  update public.veiculos set status = 'Alugado' where id = p_veiculo_id;

  -- 2) Comercial: contrato de locação
  insert into public.operacoes_comerciais (tipo, cliente_id, veiculo_id, valor_total, status,
                                           qtd_diarias, valor_diaria, data_inicio,
                                           data_prevista_devolucao, usuario_email)
  values ('LOCACAO', p_cliente_id, p_veiculo_id, v_valor, 'ATIVA',
          p_qtd_diarias, v_veiculo.valor_diaria, p_data_inicio,
          p_data_inicio + p_qtd_diarias, p_usuario_email)
  returning id into v_operacao_id;

  -- 3) Financeiro: receita das diárias
  insert into public.contas_financeiras (tipo, categoria, descricao, valor, data_vencimento,
                                         operacao_id, usuario_email)
  values ('RECEBER', 'LOCACAO',
          format('Locação #%s · %s diária(s) · %s %s (%s) · %s', v_operacao_id, p_qtd_diarias,
                 v_veiculo.marca, v_veiculo.modelo, v_veiculo.placa, v_cliente.nome),
          v_valor, coalesce(p_data_vencimento, p_data_inicio), v_operacao_id, p_usuario_email)
  returning id into v_conta_id;

  -- 4) Auditoria
  perform public.fn_auditar('LOCACAO', array['Comercial','Pátio','Financeiro'], 'operacoes_comerciais', v_operacao_id,
    jsonb_build_object('placa', v_veiculo.placa, 'cliente', v_cliente.nome, 'diarias', p_qtd_diarias,
                       'valor', v_valor, 'conta_id', v_conta_id),
    p_usuario_email);

  return jsonb_build_object('operacao_id', v_operacao_id, 'conta_id', v_conta_id, 'valor_total', v_valor,
                            'data_prevista_devolucao', p_data_inicio + p_qtd_diarias);
end;
$$;

-- ---------------------------------------------------------------------
-- 4.5 Devolução: encerra contrato -> Pátio (Disponível)
--     -> Financeiro (RECEITA extra de multa/avaria, se houver)
-- ---------------------------------------------------------------------
-- Regra: multa de R$ 150,00 por dia de atraso + valor de avarias
-- informado na vistoria.
create or replace function public.fn_registrar_devolucao(
  p_operacao_id     bigint,
  p_data_devolucao  date,
  p_valor_avarias   numeric,
  p_observacoes     text,
  p_data_vencimento date,
  p_usuario_email   text
)
returns jsonb
language plpgsql
set search_path = public
as $$
declare
  c_multa_por_dia constant numeric(12,2) := 150.00;
  v_operacao      public.operacoes_comerciais%rowtype;
  v_veiculo       public.veiculos%rowtype;
  v_cliente       public.clientes%rowtype;
  v_dias_atraso   integer;
  v_multa         numeric(12,2);
  v_avarias       numeric(12,2);
  v_extra         numeric(12,2);
  v_conta_id      bigint;
begin
  select * into v_operacao from public.operacoes_comerciais where id = p_operacao_id for update;
  if not found or v_operacao.tipo <> 'LOCACAO' then
    raise exception 'Contrato de locação não encontrado.';
  end if;
  if v_operacao.status <> 'ATIVA' then
    raise exception 'O contrato #% já foi encerrado.', p_operacao_id;
  end if;
  if p_data_devolucao is null then
    raise exception 'Informe a data de devolução.';
  end if;
  if p_data_devolucao < v_operacao.data_inicio then
    raise exception 'A data de devolução não pode ser anterior à retirada (%).', to_char(v_operacao.data_inicio, 'DD/MM/YYYY');
  end if;
  if coalesce(p_valor_avarias, 0) < 0 then
    raise exception 'O valor de avarias não pode ser negativo.';
  end if;

  select * into v_veiculo from public.veiculos where id = v_operacao.veiculo_id for update;
  if v_veiculo.status <> 'Alugado' then
    raise exception 'Inconsistência: o veículo % não está com status "Alugado".', v_veiculo.placa;
  end if;
  select * into v_cliente from public.clientes where id = v_operacao.cliente_id;

  v_dias_atraso := greatest(0, p_data_devolucao - v_operacao.data_prevista_devolucao);
  v_multa       := v_dias_atraso * c_multa_por_dia;
  v_avarias     := round(coalesce(p_valor_avarias, 0), 2);
  v_extra       := v_multa + v_avarias;

  -- 1) Comercial: encerra o contrato
  update public.operacoes_comerciais
     set status             = 'ENCERRADA',
         data_devolucao     = p_data_devolucao,
         dias_atraso        = v_dias_atraso,
         valor_multa_atraso = v_multa,
         valor_avarias      = v_avarias,
         observacoes        = nullif(trim(coalesce(p_observacoes, '')), '')
   where id = p_operacao_id;

  -- 2) Pátio: veículo volta a ficar disponível
  update public.veiculos set status = 'Disponível' where id = v_veiculo.id;

  -- 3) Financeiro: receita extra, somente se houver cobrança
  if v_extra > 0 then
    insert into public.contas_financeiras (tipo, categoria, descricao, valor, data_vencimento,
                                           operacao_id, usuario_email)
    values ('RECEBER', 'MULTA_AVARIA',
            format('Devolução da locação #%s · atraso %s dia(s) (R$ %s) + avarias (R$ %s) · %s',
                   p_operacao_id, v_dias_atraso, v_multa, v_avarias, v_cliente.nome),
            v_extra, coalesce(p_data_vencimento, p_data_devolucao), p_operacao_id, p_usuario_email)
    returning id into v_conta_id;
  end if;

  -- 4) Auditoria
  perform public.fn_auditar('DEVOLUCAO',
    case when v_extra > 0 then array['Comercial','Pátio','Financeiro'] else array['Comercial','Pátio'] end,
    'operacoes_comerciais', p_operacao_id,
    jsonb_build_object('placa', v_veiculo.placa, 'dias_atraso', v_dias_atraso, 'multa', v_multa,
                       'avarias', v_avarias, 'conta_id', v_conta_id),
    p_usuario_email);

  return jsonb_build_object('operacao_id', p_operacao_id, 'dias_atraso', v_dias_atraso,
                            'valor_multa_atraso', v_multa, 'valor_avarias', v_avarias,
                            'valor_extra', v_extra, 'conta_id', v_conta_id);
end;
$$;

-- ---------------------------------------------------------------------
-- 4.6 Baixa de título (PAGO / RECEBIDO)
-- ---------------------------------------------------------------------
create or replace function public.fn_baixar_conta(
  p_conta_id      bigint,
  p_data_baixa    date,
  p_usuario_email text
)
returns jsonb
language plpgsql
set search_path = public
as $$
declare
  v_conta  public.contas_financeiras%rowtype;
  v_status text;
  v_data   date := coalesce(p_data_baixa, public.fn_hoje());
begin
  select * into v_conta from public.contas_financeiras where id = p_conta_id for update;
  if not found then
    raise exception 'Título financeiro não encontrado.';
  end if;
  if v_conta.status <> 'ABERTO' then
    raise exception 'O título #% já foi baixado (%).', p_conta_id, v_conta.status;
  end if;

  v_status := case when v_conta.tipo = 'PAGAR' then 'PAGO' else 'RECEBIDO' end;

  update public.contas_financeiras
     set status = v_status, data_baixa = v_data, baixado_por = p_usuario_email
   where id = p_conta_id;

  perform public.fn_auditar('BAIXA_TITULO', array['Financeiro'], 'contas_financeiras', p_conta_id,
    jsonb_build_object('tipo', v_conta.tipo, 'valor', v_conta.valor, 'status', v_status, 'data_baixa', v_data),
    p_usuario_email);

  return jsonb_build_object('conta_id', p_conta_id, 'status', v_status, 'data_baixa', v_data);
end;
$$;

-- ---------------------------------------------------------------------
-- 4.7 Manutenção: Disponível <-> Manutenção
-- ---------------------------------------------------------------------
create or replace function public.fn_alterar_manutencao(
  p_veiculo_id    bigint,
  p_enviar        boolean,
  p_usuario_email text
)
returns jsonb
language plpgsql
set search_path = public
as $$
declare
  v_veiculo public.veiculos%rowtype;
  v_novo    text;
begin
  select * into v_veiculo from public.veiculos where id = p_veiculo_id for update;
  if not found or not v_veiculo.ativo then
    raise exception 'Veículo inválido ou inativo.';
  end if;

  if p_enviar then
    if v_veiculo.status <> 'Disponível' then
      raise exception 'Somente veículos disponíveis podem ir para manutenção (atual: %).', v_veiculo.status;
    end if;
    v_novo := 'Manutenção';
  else
    if v_veiculo.status <> 'Manutenção' then
      raise exception 'O veículo % não está em manutenção.', v_veiculo.placa;
    end if;
    v_novo := 'Disponível';
  end if;

  update public.veiculos set status = v_novo where id = p_veiculo_id;

  perform public.fn_auditar(case when p_enviar then 'MANUTENCAO_ENTRADA' else 'MANUTENCAO_SAIDA' end,
    array['Pátio'], 'veiculos', p_veiculo_id,
    jsonb_build_object('placa', v_veiculo.placa, 'de', v_veiculo.status, 'para', v_novo),
    p_usuario_email);

  return jsonb_build_object('veiculo_id', p_veiculo_id, 'status', v_novo);
end;
$$;


-- =====================================================================
-- 5. VIEWS DE CONSULTA (telas e futuro BI da 2ª VA)
-- =====================================================================

create or replace view public.vw_operacoes_detalhadas
with (security_invoker = true) as
select
  o.id,
  o.tipo,
  o.status,
  o.created_at,
  c.id            as cliente_id,
  c.nome          as cliente_nome,
  c.cpf           as cliente_cpf,
  v.id            as veiculo_id,
  v.placa,
  v.marca,
  v.modelo,
  v.categoria,
  v.custo         as custo_veiculo,
  o.valor_total,
  case when o.tipo = 'VENDA' then o.valor_total - v.custo end as margem_venda,
  o.forma_pagamento,
  o.qtd_diarias,
  o.valor_diaria,
  o.data_inicio,
  o.data_prevista_devolucao,
  o.data_devolucao,
  o.dias_atraso,
  o.valor_multa_atraso,
  o.valor_avarias,
  o.valor_multa_atraso + o.valor_avarias as valor_extra,
  o.observacoes,
  o.usuario_email
from public.operacoes_comerciais o
join public.clientes c on c.id = o.cliente_id
join public.veiculos v on v.id = o.veiculo_id;

create or replace view public.vw_aquisicoes_detalhadas
with (security_invoker = true) as
select
  a.id,
  a.created_at,
  f.id            as fornecedor_id,
  f.razao_social,
  v.id            as veiculo_id,
  v.placa,
  v.marca,
  v.modelo,
  v.categoria,
  a.valor_compra,
  a.nota_fiscal,
  a.usuario_email
from public.aquisicoes a
join public.fornecedores f on f.id = a.fornecedor_id
join public.veiculos v     on v.id = a.veiculo_id;

create or replace view public.vw_livro_razao
with (security_invoker = true) as
select
  cf.id,
  cf.tipo,
  cf.categoria,
  cf.descricao,
  cf.valor,
  case when cf.tipo = 'RECEBER' then cf.valor else -cf.valor end as valor_assinado,
  cf.data_vencimento,
  case when cf.status = 'ABERTO' and cf.data_vencimento < public.fn_hoje() then 'VENCIDO' else cf.status end as situacao,
  cf.status,
  cf.data_baixa,
  cf.operacao_id,
  cf.aquisicao_id,
  cf.usuario_email,
  cf.baixado_por,
  cf.created_at
from public.contas_financeiras cf;

-- Verificação de consistência entre módulos: todas as linhas devem retornar 0.
create or replace view public.vw_verificacao_consistencia
with (security_invoker = true) as
select 'Veículos vendidos sem venda registrada' as verificacao, count(*) as ocorrencias
  from public.veiculos v
 where v.status = 'Vendido'
   and not exists (select 1 from public.operacoes_comerciais o where o.veiculo_id = v.id and o.tipo = 'VENDA')
union all
select 'Veículos alugados sem locação ativa', count(*)
  from public.veiculos v
 where v.status = 'Alugado'
   and not exists (select 1 from public.operacoes_comerciais o
                    where o.veiculo_id = v.id and o.tipo = 'LOCACAO' and o.status = 'ATIVA')
union all
select 'Locações ativas com veículo fora de "Alugado"', count(*)
  from public.operacoes_comerciais o
  join public.veiculos v on v.id = o.veiculo_id
 where o.tipo = 'LOCACAO' and o.status = 'ATIVA' and v.status <> 'Alugado'
union all
select 'Operações comerciais sem conta a receber', count(*)
  from public.operacoes_comerciais o
 where not exists (select 1 from public.contas_financeiras cf
                    where cf.operacao_id = o.id and cf.categoria in ('VENDA','LOCACAO'))
union all
select 'Aquisições sem conta a pagar', count(*)
  from public.aquisicoes a
 where not exists (select 1 from public.contas_financeiras cf where cf.aquisicao_id = a.id)
union all
select 'Devoluções com multa/avaria sem receita extra', count(*)
  from public.operacoes_comerciais o
 where o.status = 'ENCERRADA' and (o.valor_multa_atraso + o.valor_avarias) > 0
   and not exists (select 1 from public.contas_financeiras cf
                    where cf.operacao_id = o.id and cf.categoria = 'MULTA_AVARIA');


-- =====================================================================
-- 6. SEGURANÇA
-- =====================================================================
-- A aplicação Streamlit roda no servidor e acessa o banco com a chave
-- service_role (guardada em st.secrets, nunca enviada ao navegador).
-- O RLS fica ATIVO e sem políticas: as chaves públicas (anon e
-- authenticated) não conseguem ler nem gravar nada pela API.

alter table public.clientes                 enable row level security;
alter table public.fornecedores             enable row level security;
alter table public.veiculos                 enable row level security;
alter table public.aquisicoes               enable row level security;
alter table public.operacoes_comerciais     enable row level security;
alter table public.contas_financeiras       enable row level security;
alter table public.historico_status_veiculo enable row level security;
alter table public.auditoria                enable row level security;

revoke all on all tables    in schema public from anon, authenticated;
revoke all on all sequences in schema public from anon, authenticated;
revoke execute on all functions in schema public from public, anon, authenticated;

grant all on all tables    in schema public to service_role;
grant all on all sequences in schema public to service_role;
grant execute on all functions in schema public to service_role;

-- Pede ao PostgREST (API do Supabase) para recarregar tabelas e funções.
notify pgrst, 'reload schema';
