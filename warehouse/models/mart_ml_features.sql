select p.split, p.version, p.row_no, p.workorder,
       x.features || coalesce(m.signals,'{}'::jsonb) as features
from {{ ref('fact_production') }} p
join factory.process_dam d using(version,row_no)
join factory.process_fill1 f using(version,row_no)
join factory.process_fill2 g using(version,row_no)
join factory.process_autoclave a using(version,row_no)
left join factory.manual_alignment m using(version,row_no)
cross join lateral (
    select jsonb_object_agg(key,value) as features
    from jsonb_each(d.readings || f.readings || g.readings || a.readings)
    where key = any(array[
    {% for k in var('features', []) %}
        '{{ k | replace("'", "''") }}'{{ "," if not loop.last }}
    {% endfor %}
    ]::text[])
) x
