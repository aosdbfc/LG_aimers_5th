select p.split, d.version, d.row_no, d.set_id, d.workorder, d.part,
       s.line_id, s.equipment_id, s.model_id, q.target,
       case when not (m.manifest->'inputs' ? 'auto_events.csv') then 'disabled'
            else coalesce(a.status, 'missing_auto_record') end as manual_status
from factory.published p
join factory.snapshot m using (version, split)
join factory.product d using (version)
join factory.process_dam s using (version,row_no)
left join factory.quality_result q using (version,row_no)
left join factory.manual_alignment a using (version,row_no)
