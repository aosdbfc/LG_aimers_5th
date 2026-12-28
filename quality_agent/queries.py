"""Compile a typed semantic plan into bounded, parameterized PostgreSQL queries."""

import os
from typing import Literal

import psycopg
from psycopg.rows import dict_row
from pydantic import BaseModel, ConfigDict, Field

from quality_agent.retrieval import catalog


class Plan(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    task: Literal["docs", "defect", "compare", "missing", "manual", "unsupported"]
    group: Literal["equipment", "line", "model"]
    stage: Literal["Dam", "Fill1", "Fill2", "AutoClave", "all"]
    minimum: int = Field(ge=1, le=10000000)
    limit: int = Field(ge=1, le=20)
    member: str = Field(max_length=80)
    order: Literal["highest", "lowest"]


def compile_query(p: Plan):
    if p.task not in ("defect", "compare", "missing", "manual"):
        raise ValueError("Not a data request")
    if p.task in ("defect", "manual") and p.stage not in ("all", "Dam"):
        raise ValueError("라인·설비·사양별 집계는 Dam 기준입니다.")
    direction = "desc" if p.order == "highest" else "asc"
    key = p.group + "_id"
    args = {"n": p.limit, "minimum": p.minimum, "member": p.member}
    if p.task == "missing":
        if p.member:
            raise ValueError("결측률은 설비별로 분리되지 않습니다.")
        args["fields"] = [
            r["column"]
            for r in catalog()
            if r["process"] != "공통" and p.stage in ("all", r["process"])
        ]
        return (
            f"""select version,field,sum(accepted)::bigint as inspected,
          sum(missing)::bigint as missing,round(100.0*sum(missing)/nullif(sum(accepted),0),4) as missing_pct
          from analytics.mart_data_quality where split='train' and field=any(%(fields)s::text[])
          group by version,field having sum(accepted)>=%(minimum)s
          order by sum(missing)::numeric/sum(accepted) {direction},field limit %(n)s""",
            args,
        )
    if p.task == "manual":
        if p.member and p.group != "line":
            raise ValueError("수기 결합률은 Dam 라인별로만 조회합니다.")
        return (
            f"""select version,line_id,sum(products)::bigint as inspected,
          coalesce(sum(products) filter(where manual_status='matched'),0)::bigint as matched,
          round(100*coalesce(sum(share) filter(where manual_status='matched'),0),4) as coverage_pct
          from analytics.mart_manual_coverage where split='train' and manual_status<>'disabled'
          and (%(member)s='' or line_id=%(member)s)
          group by version,line_id having sum(products)>=%(minimum)s
          order by coverage_pct {direction},line_id limit %(n)s""",
            args,
        )
    groups = f"""select version,{key} as group_id,inspected,defects,
        round(100*defect_rate,4) as defect_pct
        from analytics.mart_{p.group}_quality
        where inspected>=%(minimum)s and nullif(trim({key}),'') is not null
          and (%(member)s='' or {key}=%(member)s)
        order by defect_rate {direction},inspected desc,{key}"""
    if p.task == "defect":
        return groups + " limit %(n)s", args
    args["fields"] = [
        r["column"]
        for r in catalog()
        if r["record_type"] == "collected" and p.stage in ("all", r["process"])
    ]
    # Keep the selected group and its sensor measurements in a single snapshot.
    return (
        f"""with chosen as ({groups} limit 1), measurements as (
        select f.target,x.key as field,
        case when length(x.value)<=50 and trim(x.value) ~ '^[+-]?([0-9]+([.][0-9]*)?|[.][0-9]+)([eE][+-]?[0-9]{{1,2}})?$'
             then trim(x.value)::numeric end as v
        from chosen c join analytics.fact_production f on f.version=c.version and f.{key}=c.group_id
        join analytics.mart_ml_features m on m.version=f.version and m.row_no=f.row_no
        cross join lateral jsonb_each_text(m.features) x
        where f.split='train' and x.key=any(%(fields)s::text[])
    ), stats as (
        select field,count(v) filter(where target='Normal') as normal_n,
          count(v) filter(where target='AbNormal') as abnormal_n,
          avg(v) filter(where target='Normal') as normal_mean,
          avg(v) filter(where target='AbNormal') as abnormal_mean,stddev_samp(v) as sd
        from measurements group by field
    )
    select c.*,field,normal_n,abnormal_n,round(normal_mean,6) as normal_mean,
        round(abnormal_mean,6) as abnormal_mean,round((abnormal_mean-normal_mean)/sd,5) as standardized_gap
    from chosen c left join stats on normal_n>=2 and abnormal_n>=2 and sd>0
    order by abs((abnormal_mean-normal_mean)/nullif(sd,0)) desc nulls last,field limit %(n)s""",
        args,
    )


def execute(plan):
    sql, params = compile_query(plan)
    with psycopg.connect(
        host=os.getenv("AGENT_PGHOST", "postgres"),
        dbname=os.getenv("AGENT_DB", "manufacturing"),
        port=int(os.getenv("AGENT_PGPORT", "5432")),
        user="quality_reader",
        password=os.environ["AGENT_DB_PASSWORD"],
        connect_timeout=5,
        row_factory=dict_row,
    ) as db:
        db.execute("set transaction read only")
        db.execute("set local search_path to pg_catalog")
        db.execute("set local statement_timeout='30s'")
        rows = db.execute(sql, params).fetchall()
    return {"sql": sql, "params": params, "rows": rows}
