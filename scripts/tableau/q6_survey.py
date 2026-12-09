"""Таблицы Tableau №6: опрос бизнеса (Unioncamere, Эмилия-Романья) против жёстких данных.
Три файла:
  06_Опрос_и_данные            все ряды по периодам, длинный формат (исходные + расчётные)
  06_Опрос_и_данные_пары       пары «опрос в квартале t — данные в квартале t+сдвиг»: для диаграммы рассеяния; корреляцию Tableau считает сам
  06_Опрос_и_данные_корреляции наши корреляции как эталон для сверки с Tableau
Запуск: uv run python scripts/tableau/q6_survey.py
Сверка с main (outputs/q6_survey) внутри скрипта; расхождение останавливает запуск.
"""

from pathlib import Path

import duckdb

root = Path(__file__).resolve().parents[2]
out = root / "tableau" / "ru"
out.mkdir(parents=True, exist_ok=True)
con = duckdb.connect(str(root / "data" / "imi.duckdb"), read_only=True)
PQ = f"{root}/data/processed/ucer_prov_survey.parquet"

# --- опрос, сводка по региону (до 2026-Q1)
con.execute("""
create temp table sv as
select make_date(left(o.period_label,4)::int, (right(o.period_label,1)::int-1)*3+1, 1) q, s.indicator ind, o.value v
from core.fact_obs o join core.dim_series s using(series_key)
where s.dataset='UCER_SUMMARY' and s.series_detail='Emilia-Romagna' and s.indicator in ('produzione_yoy','fatturato_estero_yoy')""")
# --- опрос по провинциям, таблица 1: доли ответов, ER, вся «узкая» промышленность (до 2025-Q4)
con.execute(f"""
create temp table sh as
select make_date(left(period,4)::int, (right(period,1)::int-1)*3+1, 1) q,
       max(value) filter (where "column"='Totale imprese / aumento') inc,
       max(value) filter (where "column"='Totale imprese / diminuzione') dec
from read_parquet('{PQ}')
where "table"='1' and row_label='TOTALE INDUSTRIA IN SENSO STRETTO' and geo_istat='ITD5' group by all""")
# --- Италия, индекс выпуска C (месячный)
con.execute("""
create temp table im as
select period, adjustment adj, value v from core.fact_monthly
where dataset='sts_inpr_m' and geo='IT' and nace_code='C' and adjustment in ('SCA','NSA')""")
con.execute("""
create temp table iq as
with a as (select date_trunc('quarter', period) q,
                   avg(v) filter (where adj='SCA') sca, avg(v) filter (where adj='NSA') nsa, count(distinct period) n from im group by 1 having count(distinct period)=3)
select q, sca, nsa,
       round((sca/lag(sca,4) over w-1)*100,2) yoy,
       round((nsa/lag(nsa,1) over w-1)*100,2) qoq_nsa,
       round((sca/lag(sca,1) over w-1)*100,2) qoq_sca
from a window w as (order by q)""")
# --- экспорт обработки ER (номинал, EUR)
con.execute("""
create temp table ex as
select o.period q, o.value v from core.fact_obs o join core.dim_series s using(series_key)
where s.dataset='COE_PROV' and s.indicator='EV' and s.freq='Q' and o.geo='ITD5' and o.nace_code='C' and o.period >= date '2021-01-01'""")
con.execute("""
create temp table exy as
select q, v, round((v/lag(v,4) over (order by q)-1)*100,2) yoy from ex""")

# --- длинная таблица
con.execute("""
create temp table L as
select q p, 'квартал' f, 'Эмилия-Романья' terr, 'Вся промышленность (узко)' sec, 'Опрос: производство, изменение к тому же кварталу прошлого года' ind,
       v val, '%' u, 'исходная' o, 'опрос' tv, 'нет' adj, 'Unioncamere Эмилия-Романья' src, 'Среднее по ответам предприятий; в сводке округлено до 0,1' n from sv where ind='produzione_yoy'
union all select q,'квартал','Эмилия-Романья','Вся промышленность (узко)','Опрос: иностранный оборот, изменение к тому же кварталу прошлого года',
       v,'%','исходная','опрос','нет','Unioncamere Эмилия-Романья','В текущих ценах; округлено до 0,1' from sv where ind='fatturato_estero_yoy'
union all select q,'квартал','Эмилия-Романья','Вся промышленность (узко)','Опрос: доля предприятий, отметивших рост производства (к прошлому кварталу)',
       inc,'%','исходная','доля ответов, %','нет','Unioncamere Эмилия-Романья','Таблица по провинциям; до 2025-Q4' from sh
union all select q,'квартал','Эмилия-Романья','Вся промышленность (узко)','Опрос: доля предприятий, отметивших спад производства (к прошлому кварталу)',
       dec,'%','исходная','доля ответов, %','нет','Unioncamere Эмилия-Романья','Таблица по провинциям; до 2025-Q4' from sh
union all select q,'квартал','Эмилия-Романья','Вся промышленность (узко)','Опрос: баланс производства (рост минус спад)',
       round(inc-dec,1),'п.п.','расчётная','доля ответов, %','нет','Unioncamere Эмилия-Романья','Доля «рост» минус доля «спад»' from sh
union all select period,'месяц','Италия','Обрабатывающая промышленность, всего','Индекс выпуска (2021=100)', v,'индекс, 2021=100','исходная','индекс',
       case adj when 'SCA' then 'сезонно скорректированный' else 'без поправки' end,'Eurostat','Исходный месячный индекс' from im
union all select q,'квартал','Италия','Обрабатывающая промышленность, всего','Выпуск, изменение к тому же кварталу прошлого года', yoy,'%','расчётная','индекс',
       'сезонно скорректированный','Eurostat','Среднее трёх месяцев квартала / то же год назад − 1' from iq where yoy is not null
union all select q,'квартал','Италия','Обрабатывающая промышленность, всего','Выпуск, изменение к прошлому кварталу, без поправки', qoq_nsa,'%','расчётная','индекс',
       'без поправки','Eurostat','Опрос тоже без поправки, поэтому кв/кв сравнивается с рядом без поправки' from iq where qoq_nsa is not null
union all select q,'квартал','Италия','Обрабатывающая промышленность, всего','Выпуск, изменение к прошлому кварталу, с поправкой', qoq_sca,'%','расчётная','индекс',
       'сезонно скорректированный','Eurostat','Справочно' from iq where qoq_sca is not null
union all select q,'квартал','Эмилия-Романья','Обрабатывающая промышленность, всего','Экспорт, евро', v,'евро','исходная','номинал','нет','ISTAT','Квартальная сумма' from ex
union all select q,'квартал','Эмилия-Романья','Обрабатывающая промышленность, всего','Экспорт, изменение к тому же кварталу прошлого года', yoy,'%','расчётная','номинал','нет','ISTAT',
       'Квартал / тот же квартал годом ранее − 1' from exy where yoy is not null and q>=date '2022-01-01'""")
con.execute("""
create temp table q6 as
select p::date "Период", extract(year from p)::int "Год", case when f='квартал' then extract(quarter from p)::int end "Квартал", f "Частота",
       terr "Территория", sec "Отрасль / сегмент", ind "Показатель", val "Значение", u "Единица", o "Происхождение значения", tv "Тип значения", adj "Поправка",
       src "Источник", case when extract(year from p)>=2025 then 'предварительные' else 'окончательные' end "Статус данных", n "Примечание"
from L""")

# --- пары: опрос в t, данные в t+k
con.execute("""
create temp table ser as
select 'surv_prod' s, q, v from sv where ind='produzione_yoy'
union all select 'surv_foreign', q, v from sv where ind='fatturato_estero_yoy'
union all select 'surv_balance', q, round(inc-dec,1) from sh
union all select 'it_yoy', q, yoy from iq where yoy is not null
union all select 'it_qoq_nsa', q, qoq_nsa from iq where qoq_nsa is not null
union all select 'it_qoq_sca', q, qoq_sca from iq where qoq_sca is not null
union all select 'er_exp_yoy', q, yoy from exy where yoy is not null and q>=date '2022-01-01'""")
con.execute("""
create temp table pairs_def as select * from (values
 ('Производство: опрос (г/г) против выпуска Италии (г/г)','surv_prod','it_yoy',false),
 ('Производство: баланс опроса (кв/кв) против выпуска Италии без поправки (кв/кв)','surv_balance','it_qoq_nsa',false),
 ('Справочно: баланс опроса (кв/кв) против выпуска Италии с поправкой (кв/кв)','surv_balance','it_qoq_sca',false),
 ('Иностранный оборот: опрос (г/г) против экспорта обработки ER (г/г)','surv_foreign','er_exp_yoy',true)) t(pair, s, h, withdiff)""")
con.execute("""
create temp table P as
select d.pair, k.k lag, a.q qs, a.q + to_months(3*k.k) qh, a.v sv_, b.v hv, round(a.v-b.v,2) diff,
       case when sign(a.v)=sign(b.v) then 'да' else 'нет' end agree, d.withdiff
from pairs_def d cross join (values (0),(1),(2)) k(k)
join ser a on a.s=d.s join ser b on b.s=d.h and b.q = a.q + to_months(3*k.k)
where a.v is not null and b.v is not null""")
con.execute("""
create temp table PF as
select pair "Пара", lag "Сдвиг, кварталов", qs::date "Период опроса", qh::date "Период данных", extract(year from qs)::int "Год опроса",
       sv_ "Значение опроса", hv "Значение жёстких данных",
       case when withdiff then diff end "Разность опрос минус данные (расчётная)", agree "Знаки совпали (расчётная)"
from P""")
con.execute("""
create temp table C as
with w(win, ymax) as (values ('2022–2024 (как в расчётах)', 2024), ('все доступные кварталы', 2100))
select pair "Пара", lag "Сдвиг, кварталов", win "Окно", count(*) "Число кварталов", round(corr(sv_, hv),2) "Корреляция",
       count(*) filter (where agree='да') "Совпало знаков (кварталов)",
       round(avg(diff) filter (where withdiff),2) "Средняя разность опрос минус данные"
from P join w on extract(year from qs) <= w.ymax and extract(year from qh) <= w.ymax group by all""")

# ---------- сверка с main ----------
O = f"{root}/outputs/q6_survey"
con.execute(
    f"create temp table m_q as select * from read_csv('{O}/survey_vs_hard_quarterly.csv')"
)
con.execute(
    f"create temp table m_l as select * from read_csv('{O}/survey_vs_hard_lags.csv')"
)
res = {}


def chk(name, ind, col, tol):
    res[name] = (
        con.execute(f"""select count(*), coalesce(sum((abs(q6."Значение" - m.{col}) > {tol})::int),0)
       from m_q m join q6 on q6."Год"=m.year and q6."Квартал"=m.quarter and q6."Показатель"='{ind}' where m.{col} is not null""").fetchone()
    )


chk(
    "опрос: производство г/г",
    "Опрос: производство, изменение к тому же кварталу прошлого года",
    "survey_prod_yoy_pct",
    0.051,
)
chk(
    "опрос: иностранный оборот г/г",
    "Опрос: иностранный оборот, изменение к тому же кварталу прошлого года",
    "survey_foreign_sales_yoy_pct",
    0.051,
)
chk(
    "опрос: баланс",
    "Опрос: баланс производства (рост минус спад)",
    "survey_prod_balance_pp",
    0.051,
)
chk(
    "Италия: выпуск г/г",
    "Выпуск, изменение к тому же кварталу прошлого года",
    "italy_prod_yoy_pct",
    0.006,
)
chk(
    "Италия: кв/кв без поправки",
    "Выпуск, изменение к прошлому кварталу, без поправки",
    "italy_prod_qoq_nsa_pct",
    0.006,
)
chk(
    "Италия: кв/кв с поправкой",
    "Выпуск, изменение к прошлому кварталу, с поправкой",
    "italy_prod_qoq_pct",
    0.006,
)
chk(
    "экспорт ER г/г",
    "Экспорт, изменение к тому же кварталу прошлого года",
    "er_export_yoy_pct",
    0.006,
)
# корреляции: пары main используют опрос с двумя знаками; здесь опрос из сводки с одним знаком -> допуск 0,03
res["корреляции 2022–2024 (n, расх.)"] = con.execute("""
  select count(*), coalesce(sum((m.n_quarters <> c."Число кварталов" or abs(m.correlation - c."Корреляция") > 0.03
         or m.sign_agree_quarters <> c."Совпало знаков (кварталов)")::int),0)
  from m_l m join C c on c."Пара" = replace(replace(m.pair, ', 2022-2024)', ')'), 'экспорта обработки ER (г/г), 2022-2024', 'экспорта обработки ER (г/г)')
   and c."Сдвиг, кварталов"=m.lag_quarters and c."Окно" like '2022–2024%'""").fetchone()
res["средняя разность (n, расх.)"] = con.execute("""
  select count(*), coalesce(sum((abs(m.avg_survey_minus_hard_pp - c."Средняя разность опрос минус данные") > 0.06)::int),0)
  from m_l m join C c on c."Пара" = replace(m.pair, 'экспорта обработки ER (г/г), 2022-2024', 'экспорта обработки ER (г/г)') and c."Сдвиг, кварталов"=m.lag_quarters and c."Окно" like '2022–2024%'
  where m.avg_survey_minus_hard_pp is not null""").fetchone()
print(
    con.execute("""select m.pair, m.lag_quarters, m.n_quarters, c."Число кварталов", m.correlation, c."Корреляция", m.sign_agree_quarters, c."Совпало знаков (кварталов)"
  from m_l m join C c on c."Пара" = replace(replace(m.pair, ', 2022-2024)', ')'), 'экспорта обработки ER (г/г), 2022-2024', 'экспорта обработки ER (г/г)')
   and c."Сдвиг, кварталов"=m.lag_quarters and c."Окно" like '2022–2024%' order by 1,2""").fetchall()
)
for k, v in res.items():
    print(k, v)
    assert v[1] == 0 and v[0] > 0, f"расхождение: {k}"
print(con.execute("select * from C order by 1,2,3").fetchall())
for name, tbl in (
    ("06_Опрос_и_данные", "q6"),
    ("06_Опрос_и_данные_пары", "PF"),
    ("06_Опрос_и_данные_корреляции", "C"),
):
    con.execute(
        f"copy (select * from {tbl} order by all) to '{out}/{name}.csv' (header)"
    )
    con.execute(
        f"copy (select * from {tbl} order by all) to '{out}/{name}.parquet' (format parquet)"
    )
    print(name, con.execute(f"select count(*) from {tbl}").fetchone()[0])
