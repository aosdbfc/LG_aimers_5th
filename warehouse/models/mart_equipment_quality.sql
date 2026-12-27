select version, equipment_id, count(*) as inspected,
       count(*) filter (where target='AbNormal') as defects,
       avg((target='AbNormal')::int) as defect_rate
from {{ ref('fact_production') }}
where split='train' and target is not null
group by version, equipment_id
