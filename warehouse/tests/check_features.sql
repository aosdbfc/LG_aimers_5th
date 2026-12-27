select version, row_no from {{ ref('mart_ml_features') }}
where features is null or features ?| array['target','Set ID','Workorder_Dam']
