-- Run via psql after the first publication, with AGENT_DB_PASSWORD in the environment.
\set ON_ERROR_STOP on
\getenv reader_password AGENT_DB_PASSWORD
begin;
select 'create role quality_reader login' where not exists
    (select from pg_roles where rolname='quality_reader') \gexec
alter role quality_reader nosuperuser nocreatedb nocreaterole noreplication nobypassrls
    password :'reader_password';
alter role quality_reader set default_transaction_read_only = on;
alter role quality_reader set statement_timeout = '30s';
grant usage on schema analytics to quality_reader;
grant select on analytics.fact_production, analytics.mart_ml_features,
    analytics.mart_line_quality, analytics.mart_equipment_quality, analytics.mart_model_quality,
    analytics.mart_manual_coverage, analytics.mart_data_quality to quality_reader;
alter default privileges in schema analytics grant select on tables to quality_reader;
commit;
