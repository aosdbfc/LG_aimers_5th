-- Inspect the incoming snapshot before changing factory.published.
with candidate as (
    select * from factory.snapshot where version='{{ var("candidate", "") }}'
)
select 1 where not exists (
    select 1 from candidate c
    where c.rejected=0
      and c.total=(select sum(accepted) from factory.ingest_batch b where b.version=c.version)
      and c.total=(select count(*) from factory.product p
        join factory.process_dam using(version,row_no)
        join factory.process_fill1 using(version,row_no)
        join factory.process_fill2 using(version,row_no)
        join factory.process_autoclave using(version,row_no)
        where p.version=c.version)
      and (c.split='test' or 2=(select count(distinct target) from factory.quality_result q where q.version=c.version))
)
