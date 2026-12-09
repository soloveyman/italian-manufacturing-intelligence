"""Таблица Tableau №4: предприятия обрабатывающей промышленности, Эмилия-Романья против Италии.
Источник: реестр палат (Movimprese), кварталы 2022-Q1 … 2026-Q3. Исходные числа фирм по дивизионам + расчётные эталоны.
Запуск: uv run python scripts/tableau/q4_firms.py
Сверка с main (outputs/q4_firms) внутри скрипта; расхождение останавливает запуск.
"""

from pathlib import Path

import duckdb

root = Path(__file__).resolve().parents[2]
out = root / "tableau" / "ru"
out.mkdir(parents=True, exist_ok=True)
con = duckdb.connect(str(root / "data" / "imi.duckdb"), read_only=True)

DIV = {
    "C10": "Пищевая",
    "C11": "Напитки",
    "C12": "Табак",
    "C13": "Текстиль",
    "C14": "Одежда",
    "C15": "Кожа и обувь",
    "C16": "Дерево",
    "C17": "Бумага",
    "C18": "Печать",
    "C19": "Кокс и нефтепродукты",
    "C20": "Химия",
    "C21": "Фармацевтика",
    "C22": "Резина и пластик",
    "C23": "Неметаллические минералы (в т.ч. керамика)",
    "C24": "Основные металлы",
    "C25": "Металлоизделия",
    "C26": "Компьютеры, электроника, оптика",
    "C27": "Электрооборудование",
    "C28": "Машины и оборудование",
    "C29": "Автомобили и прицепы",
    "C30": "Прочий транспорт",
    "C31": "Мебель",
    "C32": "Прочая обработка",
    "C33": "Ремонт и монтаж машин",
}
con.execute("create temp table div(code varchar, sector varchar)")
con.executemany("insert into div values (?,?)", list(DIV.items()))

con.execute("""
create temp table base as
select case when region='EMILIA ROMAGNA' then 'ER' else 'X' end rg, nace_code code, classification cls,
       make_date(left(period_label,4)::int, (right(period_label,1)::int-1)*3+1, 1) period,
       indicator, search_type st, value
from core.fact_movimprese
where freq='Q' and indicator in ('active','registered')""")
# территории: ER и Италия целиком (включая ER), как в расчётах main
con.execute("""
create temp table t as
select 'Эмилия-Романья' terr, * from base where rg='ER'
union all select 'Италия', * from base""")
con.execute("""
create temp table cnt as
select terr, code, cls, period, indicator, st, sum(value) v from t
where code like 'C%' and code <> 'XImprese' group by all""")
# C = сумма дивизионов
con.execute("""
create temp table raw as
select terr, code, cls, period, indicator, st, v from cnt
union all select terr, 'C', cls, period, indicator, st, sum(v) from cnt group by all""")
con.execute("""
create temp table allact as
select terr, period, sum(value) filter (where code='XImprese') x, sum(value) tot
from t where indicator='active' and st='Totale imprese' group by all""")
con.execute("""
create temp table yb as
select a.*, p.v pv from raw a left join raw p on p.terr=a.terr and p.code=a.code and p.indicator=a.indicator and p.st=a.st
  and p.period = a.period - interval 1 year""")
con.execute("""
create temp table b22 as select terr, code, indicator, st, v v0 from raw where period=date '2022-01-01'""")

con.execute("""
create temp table lab as select code, sector from div union all select 'C','Обрабатывающая промышленность, всего'""")

con.execute("""
create temp table F as
with R as (
 select terr, code, cls, period, 'Число фирм: ' || case when indicator='active' and st='Totale imprese' then 'действующие'
                                                        when indicator='registered' and st='Totale imprese' then 'зарегистрированные'
                                                        else 'действующие ремесленные' end "Показатель",
        v "Значение", 'фирм' "Единица",
        case when code='C' then 'расчётная' else 'исходная' end "Происхождение значения",
        case when code='C' then 'Сумма дивизионов C10–C33; итоговой строки в источнике нет' else 'Состояние на конец квартала' end "Примечание"
 from raw where (st='Totale imprese') or (st='Artigiane' and indicator='active')
 union all
 select terr, code, cls, period, 'Действующие фирмы, рост к тому же кварталу прошлого года', round((v/pv-1)*100,2), '%', 'расчётная',
        'Квартал / тот же квартал годом ранее − 1'
 from yb where st='Totale imprese' and indicator='active' and pv is not null and period >= date '2023-01-01'
 union all
 select r.terr, r.code, r.cls, r.period, 'Индекс: действующие фирмы (2022-Q1 = 100)', round(r.v/b.v0*100,2), 'индекс, 2022-Q1=100', 'расчётная',
        'Фирмы квартала / фирмы 2022-Q1 × 100'
 from raw r join b22 b on b.terr=r.terr and b.code=r.code and b.indicator=r.indicator and b.st=r.st
 where r.st='Totale imprese' and r.indicator='active'
 union all
 select r.terr, r.code, r.cls, r.period, 'Индекс: зарегистрированные фирмы (2022-Q1 = 100)', round(r.v/b.v0*100,2), 'индекс, 2022-Q1=100', 'расчётная',
        'Фирмы квартала / фирмы 2022-Q1 × 100'
 from raw r join b22 b on b.terr=r.terr and b.code=r.code and b.indicator=r.indicator and b.st=r.st
 where r.st='Totale imprese' and r.indicator='registered' and r.code='C'
 union all
 select a.terr, a.code, a.cls, a.period, 'Доля ремесленных в действующих, %', round(a.v*100.0/b.v,2), '%', 'расчётная',
        'Действующие ремесленные / действующие'
 from raw a join raw b on b.terr=a.terr and b.code=a.code and b.period=a.period and b.indicator='active' and b.st='Totale imprese'
 where a.st='Artigiane' and a.indicator='active'
 union all
 select d.terr, d.code, d.cls, d.period, 'Доля дивизиона в действующих фирмах обработки, %', round(d.v*100.0/c.v,2), '%', 'расчётная',
        'Действующие дивизиона / действующие обработки (C)'
 from raw d join raw c on c.terr=d.terr and c.code='C' and c.period=d.period and c.indicator='active' and c.st='Totale imprese'
 where d.code<>'C' and d.indicator='active' and d.st='Totale imprese'
)
select R.period "Период", R.terr "Территория", l.sector "Отрасль", R.code "Код дивизиона", R.cls "Классификация",
       "Показатель","Значение","Единица","Происхождение значения","Примечание"
from R join lab l using(code)""")

# неклассифицированные фирмы: исходные и доля (все отрасли)
con.execute("""
create temp table U as
select period "Период", terr "Территория", 'Все отрасли, не классифицировано' "Отрасль", 'XImprese' "Код дивизиона",
       case when period >= date '2026-01-01' then 'ATECO_2025' else 'ATECO_2007' end "Классификация",
       'Число фирм: действующие, отрасль не указана' "Показатель", x "Значение", 'фирм' "Единица", 'исходная' "Происхождение значения",
       'Не входят в обработку; рост этой группы занижает отраслевые счётчики' "Примечание" from allact
union all
select period, terr, 'Все отрасли', 'ALL', case when period >= date '2026-01-01' then 'ATECO_2025' else 'ATECO_2007' end,
       'Число фирм: действующие, все отрасли', tot, 'фирм', 'исходная', 'Сумма по всем отраслям' from allact
union all
select period, terr, 'Все отрасли, не классифицировано', 'XImprese', case when period >= date '2026-01-01' then 'ATECO_2025' else 'ATECO_2007' end,
       'Доля неклассифицированных в действующих, %', round(x*100.0/tot,3), '%', 'расчётная', 'Неклассифицированные / действующие всех отраслей' from allact""")

con.execute("""
create temp table q4 as
select "Период"::date "Период", extract(year from "Период")::int "Год", extract(quarter from "Период")::int "Квартал",
       "Территория", "Отрасль", "Код дивизиона", "Классификация",
       "Показатель", "Значение", "Единица", "Происхождение значения",
       'реестр: состояние на конец квартала' "Тип значения", 'Movimprese (палаты, InfoCamere)' "Источник",
       case when extract(year from "Период")>=2025 then 'предварительные' else 'окончательные' end "Статус данных",
       case when "Классификация"='ATECO_2025' then 'С 2026-Q1 новая классификация, сопоставимость с 2025 не проверена. ' else '' end || "Примечание" "Примечание"
from (select * from F union all select * from U)""")

# ---------- сверка с main ----------
O = f"{root}/outputs/q4_firms"
con.execute(
    f"create temp table m_q as select * from read_csv('{O}/firms_quarterly.csv')"
)
con.execute(
    f"create temp table m_d as select * from read_csv('{O}/firms_divisions.csv')"
)


def one(sql):
    return con.execute(sql).fetchone()


def pq(name, col, ind, tol, where=""):
    res[name] = (
        one(f"""select count(*), coalesce(sum((abs(q4."Значение" - m.{col}) > {tol})::int),0)
       from m_q m join q4 on q4."Территория"=m.territory and q4."Год"=m.year and q4."Квартал"=m.quarter and q4."Код дивизиона"='C'
        and q4."Показатель"='{ind}' where m.{col} is not null {where}""")
    )


res = {}
pq("кварталы: действующие", "active_firms", "Число фирм: действующие", 0.5)
pq(
    "кварталы: зарегистрированные",
    "registered_firms",
    "Число фирм: зарегистрированные",
    0.5,
)
pq(
    "кварталы: ремесленные",
    "artisan_active_firms",
    "Число фирм: действующие ремесленные",
    0.5,
)
pq(
    "кварталы: индекс действующих",
    "active_index_2022q1_100",
    "Индекс: действующие фирмы (2022-Q1 = 100)",
    0.006,
)
pq(
    "кварталы: индекс зарегистрированных",
    "registered_index_2022q1_100",
    "Индекс: зарегистрированные фирмы (2022-Q1 = 100)",
    0.006,
)
pq(
    "кварталы: рост г/г",
    "active_yoy_pct",
    "Действующие фирмы, рост к тому же кварталу прошлого года",
    0.006,
)
pq(
    "кварталы: доля ремесленных",
    "artisan_share_of_active_pct",
    "Доля ремесленных в действующих, %",
    0.006,
)
res["кварталы: неклассифицированные, доля"] = (
    one("""select count(*), coalesce(sum((abs(u."Значение" - m.unclassified_share_of_all_sectors_pct) > 0.0006)::int),0)
   from m_q m join q4 u on u."Территория"=m.territory and u."Год"=m.year and u."Квартал"=m.quarter and u."Показатель"='Доля неклассифицированных в действующих, %'""")
)
res["дивизионы: 2022-Q1 и 2024-Q4 (n, расх.)"] = (
    one("""select count(*), coalesce(sum((abs(q4."Значение" - v.val) > 0.5)::int),0) from (
   select territory, division_code, 2022 yr, 1 qt, active_2022q1 val from m_d union all
   select territory, division_code, 2024, 4, active_2024q4 from m_d) v
   join q4 on q4."Территория"=v.territory and q4."Код дивизиона"=v.division_code and q4."Год"=v.yr and q4."Квартал"=v.qt
    and q4."Показатель"='Число фирм: действующие'""")
)
res["дивизионы: индекс 2024-Q4 = 100 + изменение (n, расх.)"] = (
    one("""select count(*), coalesce(sum((abs(q4."Значение" - (100 + m.change_pct)) > 0.011)::int),0)
   from m_d m join q4 on q4."Территория"=m.territory and q4."Код дивизиона"=m.division_code and q4."Год"=2024 and q4."Квартал"=4
    and q4."Показатель"='Индекс: действующие фирмы (2022-Q1 = 100)'""")
)
res["дивизионы: доля в C 2022-Q1 (n, расх.)"] = (
    one("""select count(*), coalesce(sum((abs(q4."Значение" - m.share_of_c_2022q1_pct) > 0.011)::int),0)
   from m_d m join q4 on q4."Территория"=m.territory and q4."Код дивизиона"=m.division_code and q4."Год"=2022 and q4."Квартал"=1
    and q4."Показатель"='Доля дивизиона в действующих фирмах обработки, %'""")
)
for k, v in res.items():
    print(k, v)
    assert v[1] == 0 and v[0] > 0, f"расхождение: {k}"
con.execute(
    'create temp table final as select * from q4 order by "Происхождение значения" desc, "Показатель", "Территория", "Код дивизиона", "Период"'
)
con.execute(f"copy final to '{out}/04_Предприятия.csv' (header)")
con.execute(f"copy final to '{out}/04_Предприятия.parquet' (format parquet)")
print(
    con.execute('select count(*), min("Период"), max("Период") from final').fetchone()
)
