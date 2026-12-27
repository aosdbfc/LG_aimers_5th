with rates as (
    select p.split, l.*, b.accepted,
           l.missing::numeric/nullif(b.accepted,0) as missing_rate
    from factory.published p
    join factory.data_quality_log l using(version)
    join factory.ingest_batch b using(version,part)
)
select *, missing_rate - lag(missing_rate) over
    (partition by version, field order by part) as missing_rate_change
from rates
