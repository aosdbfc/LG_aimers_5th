create schema if not exists factory;
set search_path to factory,public;
create table if not exists pipeline_run(
 run_id bigserial primary key, split text not null, version text,
 started_at timestamptz default now(), finished_at timestamptz, status text, error text);
create table if not exists snapshot(
 version text primary key, split text not null, total int not null, rejected int not null,
 manifest jsonb not null, created_at timestamptz default now(), unique(split,version));
create table if not exists published(
 split text primary key, version text not null, published_at timestamptz default now(),
 foreign key(split,version) references snapshot(split,version));
create table if not exists ingest_batch(
 version text references snapshot, part text, accepted int not null, input_rows int not null,
 primary key(version,part));
create table if not exists product(
 version text, row_no int, part text not null, set_id text, workorder text,
 primary key(version,row_no),unique(version,set_id),
 foreign key(version,part) references ingest_batch);
create index if not exists product_workorder on product(version,workorder);
create table if not exists data_quality_log(
 version text, part text, field text, missing int, invalid int, zeros int,
 primary key(version,part,field), foreign key(version,part) references ingest_batch);
create table if not exists quarantine(
 version text references snapshot, row_no int, reason text, primary key(version,row_no));
create table if not exists quality_result(
 version text, row_no int, target text not null check(target in ('Normal','AbNormal')),
 primary key(version,row_no), foreign key(version,row_no) references product);
create table if not exists manual_alignment(
 version text, row_no int, status text, signals jsonb, decision_at timestamptz,
 observed_at timestamptz, logged_at timestamptz,
 primary key(version,row_no), foreign key(version,row_no) references product,
 check(status <> 'matched' or (observed_at is not null and logged_at is not null and decision_at is not null
 and observed_at <= logged_at and logged_at <= decision_at and decision_at-observed_at <= interval '60 minutes')));
create table if not exists process_dam(
 version text, row_no int, line_id text, equipment_id text, model_id text, readings jsonb not null,
 primary key(version,row_no), foreign key(version,row_no) references product);
create table if not exists process_fill1(
 version text, row_no int, line_id text, equipment_id text, model_id text, readings jsonb not null,
 primary key(version,row_no), foreign key(version,row_no) references product);
create table if not exists process_fill2(
 version text, row_no int, line_id text, equipment_id text, model_id text, readings jsonb not null,
 primary key(version,row_no), foreign key(version,row_no) references product);
create table if not exists process_autoclave(
 version text, row_no int, line_id text, equipment_id text, model_id text, readings jsonb not null,
 primary key(version,row_no), foreign key(version,row_no) references product);
