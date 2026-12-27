select version, split, line_id, manual_status, count(*) as products,
       count(*)::numeric / sum(count(*)) over(partition by version,line_id) as share
from {{ ref('fact_production') }}
group by version,split,line_id,manual_status
