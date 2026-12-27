-- Run in psql against a populated database. Compare returned rows and buffers.
begin;
select version as v, workorder as w from analytics.fact_production
where split='train' and workorder is not null limit 1 \gset
set local enable_indexscan=off;
set local enable_indexonlyscan=off;
set local enable_bitmapscan=off;
explain (analyze,buffers) select row_no from factory.product
where version=:'v' and workorder=:'w';
set local enable_indexscan=on;
set local enable_indexonlyscan=on;
set local enable_bitmapscan=on;
explain (analyze,buffers) select row_no from factory.product
where version=:'v' and workorder=:'w';
rollback;
