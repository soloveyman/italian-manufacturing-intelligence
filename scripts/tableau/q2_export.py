"""Таблица Tableau №2: экспорт, Эмилия-Романья против Италии, провинции.
Длинный формат: одна строка = один показатель за период. Исходные квартальные суммы из базы (ISTAT, номинал, EUR,
без сезонной поправки), рядом расчётные эталоны для сверки с пересчётом в Tableau.
Запуск: uv run python scripts/tableau/q2_export.py
Сверка с расчётами в main (outputs/q2_export) внутри скрипта; расхождение останавливает запуск.
"""

from pathlib import Path

import duckdb

root = Path(__file__).resolve().parents[2]
out = root / "tableau" / "ru"
out.mkdir(parents=True, exist_ok=True)
con = duckdb.connect(str(root / "data" / "imi.duckdb"), read_only=True)

con.execute("""
create temp table terr as select * from (values
 ('IT','ITTOT','Италия','Страна'),('ITH5','ITD5','Эмилия-Романья','Регион'),
 ('ITH55','ITD55','Болонья','Провинция'),('ITH56','ITD56','Феррара','Провинция'),('ITH58','ITD58','Форли-Чезена','Провинция'),
 ('ITH54','ITD54','Модена','Провинция'),('ITH52','ITD52','Парма','Провинция'),('ITH51','ITD51','Пьяченца','Провинция'),
 ('ITH57','ITD57','Равенна','Провинция'),('ITH53','ITD53','Реджо-нель-Эмилия','Провинция'),('ITH59','ITD59','Римини','Провинция')
) t(eu, geo, terr, lvl)""")
con.execute("""
create temp table sect as select * from (values
 ('ALL','Все товары'),('C','Обрабатывающая промышленность, всего'),('CF','Фармацевтика'),('CX','Обработка без фармацевтики')) t(code, sector)""")

# исходные квартальные значения
con.execute("""
create temp table raw as
select o.geo, o.nace_code code, o.period, o.value
from core.fact_obs o join core.dim_series s using(series_key)
where s.dataset='COE_PROV' and s.indicator='EV' and s.freq='Q'
  and o.geo in (select geo from terr) and o.nace_code in ('ALL','C','CF')
  and o.period >= date '2021-01-01'""")
# C без фармацевтики = C - CF (расчётная)
con.execute("""
insert into raw
select c.geo, 'CX', c.period, c.value - f.value from raw c join raw f on f.geo=c.geo and f.period=c.period
where c.code='C' and f.code='CF'""")

con.execute("""
create temp table yoy as
select a.geo, a.code, a.period, a.value, p.value prev,
       round((a.value/p.value-1)*100, 2) yoy
from raw a join raw p on p.geo=a.geo and p.code=a.code and p.period = a.period - interval 1 year""")

con.execute("""
create temp table ann as
select geo, code, extract(year from period)::int yr, sum(value) v, count(*) n from raw group by all having count(*)=4""")
con.execute("""
create temp table ann2 as
select a.*, p.v pv, round((a.v/p.v-1)*100,2) yoy from ann a left join ann p on p.geo=a.geo and p.code=a.code and p.yr=a.yr-1""")
con.execute("""
create temp table ppi as
select year yr, index_2021_100 idx from core.v_price_index_annual
where price_series='PPI_IT_NACE' and nace_code='C' and index_2021_100 is not null""")

con.execute("""
create temp table q2 as
with R as (
 -- 1. исходные квартальные суммы
 select period "Период", 'квартал' "Частота", geo, code, 'Экспорт' "Показатель", value "Значение", 'евро' "Единица",
        'исходная' "Происхождение значения", 'номинал' "Тип значения", 'ISTAT' "Источник",
        case when code='CX' then 'Расчётная: обработка (C) минус фармацевтика (CF)' else 'Квартальная сумма, без сезонной поправки' end "Примечание"
 from raw where code <> 'CX'
 union all
 select period, 'квартал', geo, code, 'Экспорт', value, 'евро', 'расчётная', 'номинал', 'ISTAT',
        'Обработка (C) минус фармацевтика (CF)' from raw where code='CX'
 union all
 -- 2. рост к тому же кварталу прошлого года
 select period, 'квартал', geo, code, 'Экспорт, рост к тому же кварталу прошлого года', yoy, '%', 'расчётная', 'номинал', 'ISTAT',
        'Квартал / тот же квартал годом ранее − 1'
 from yoy where period >= date '2022-01-01'
 union all
 -- 3. вклад провинций в рост экспорта региона (п.п.)
 select y.period, 'квартал', y.geo, y.code, 'Вклад в рост экспорта Эмилии-Романьи к тому же кварталу прошлого года',
        round((y.value - y.prev)/e.prev*100, 2), 'п.п.', 'расчётная', 'номинал', 'ISTAT',
        '(экспорт провинции − год назад) / экспорт региона год назад; сумма по провинциям = рост региона'
 from yoy y join yoy e on e.geo='ITD5' and e.code=y.code and e.period=y.period
 where y.geo between 'ITD51' and 'ITD59' and y.code in ('ALL','C') and y.period >= date '2022-01-01'
 union all
 -- 4. доля провинции в экспорте региона
 select p.period, 'квартал', p.geo, p.code, 'Доля в экспорте Эмилии-Романьи',
        round(p.value/e.value*100, 2), '%', 'расчётная', 'номинал', 'ISTAT', 'Экспорт провинции / экспорт региона'
 from raw p join raw e on e.geo='ITD5' and e.code=p.code and e.period=p.period
 where p.geo between 'ITD51' and 'ITD59' and p.code in ('ALL','C') and p.period >= date '2022-01-01'
 union all
 -- 5. год: сумма четырёх кварталов и рост
 select make_date(yr,1,1), 'год', geo, code, 'Экспорт за год (сумма 4 кварталов)', v, 'евро', 'расчётная', 'номинал', 'ISTAT',
        'Только полные годы' from ann2
 union all
 select make_date(yr,1,1), 'год', geo, code, 'Экспорт за год, рост к прошлому году', yoy, '%', 'расчётная', 'номинал', 'ISTAT',
        'Год / прошлый год − 1' from ann2 where yoy is not null and yr >= 2022
 union all
 select make_date(y.yr,1,1), 'год', y.geo, y.code, 'Вклад в годовой рост экспорта Эмилии-Романьи',
        round((y.v - y.pv)/e.pv*100, 2), 'п.п.', 'расчётная', 'номинал', 'ISTAT',
        '(экспорт провинции − прошлый год) / экспорт региона в прошлом году'
 from ann2 y join ann2 e on e.geo='ITD5' and e.code=y.code and e.yr=y.yr
 where y.geo between 'ITD51' and 'ITD59' and y.code in ('ALL','C') and y.pv is not null and y.yr >= 2022
 union all
 -- 6. реальные цены, только обработка (C): деление на индекс цен производителей Италии (прокси)
 select make_date(a.yr,1,1), 'год', a.geo, 'C', 'Экспорт за год в ценах 2021 года', round(a.v/p.idx*100), 'евро', 'расчётная', 'реальные цены', 'ISTAT + Eurostat',
        'Экспорт / индекс цен производителей Италии (C, 2021=100) × 100; национальный индекс как прокси'
 from ann a join ppi p using(yr) where a.code='C' and a.geo in ('ITD5','ITTOT')
 union all
 select make_date(a.yr,1,1), 'год', a.geo, 'C', 'Экспорт за год в ценах 2021 года, рост к прошлому году',
        round((a.v/p.idx/(b.v/q.idx)-1)*100,2), '%', 'расчётная', 'реальные цены', 'ISTAT + Eurostat',
        'Реальный экспорт / реальный экспорт прошлого года − 1'
 from ann a join ppi p using(yr) join ann b on b.geo=a.geo and b.code='C' and b.yr=a.yr-1 join ppi q on q.yr=b.yr
 where a.code='C' and a.geo in ('ITD5','ITTOT') and a.yr>=2022
 union all
 select make_date(yr,1,1), 'год', 'ITTOT', 'C', 'Индекс цен производителей, обработка (2021=100)', idx, 'индекс, 2021=100', 'исходная', 'индекс', 'Eurostat',
        'Национальный индекс (проверка: годовое среднее по месяцам)' from ppi where yr >= 2021
)
select R."Период"::date "Период", extract(year from R."Период")::int "Год",
       case when "Частота"='квартал' then extract(quarter from R."Период")::int end "Квартал",
       "Частота", t.terr "Территория", t.lvl "Уровень территории", s.sector "Отрасль / сегмент",
       "Показатель", "Значение", "Единица", "Происхождение значения", "Тип значения",
       'нет' "Поправка", "Источник",
       case when extract(year from R."Период")>=2025 then 'предварительные' else 'окончательные' end "Статус данных",
       "Примечание"
from R join terr t using(geo) join sect s on s.code=R.code""")

# ---------------- сверка с main ----------------
O = f"{root}/outputs/q2_export"
ru = {
    "все товары": "ALL",
    "обработка (C)": "C",
    "обработка без фармацевтики (C без CF)": "CX",
}
con.execute(
    "create temp table m_q as select * from read_csv('" + O + "/export_quarterly.csv')"
)
con.execute(
    "create temp table m_a as select * from read_csv('" + O + "/export_annual.csv')"
)
con.execute(
    "create temp table m_p as select * from read_csv('" + O + "/export_provinces.csv')"
)
con.execute(
    "create temp table m_map as select * from (values ('все товары','Все товары'),('обработка (C)','Обрабатывающая промышленность, всего'),"
    "('обработка без фармацевтики (C без CF)','Обработка без фармацевтики')) t(ms, sector)"
)


def one(sql):
    return con.execute(sql).fetchone()


res = {}
res["квартал: сумма (n, расх.)"] = one("""
 select count(*), coalesce(sum((abs(q2."Значение"-m.export_eur)>1)::int),0)
 from m_q m join m_map k on k.ms=m.series
 join q2 on q2."Период"=m.period and q2."Территория"=m.territory and q2."Отрасль / сегмент"=k.sector
   and q2."Показатель"='Экспорт' and q2."Частота"='квартал'""")
res["квартал: рост г/г (n, расх.)"] = one("""
 select count(*), coalesce(sum((abs(q2."Значение"-m.yoy_pct)>0.006)::int),0)
 from m_q m join m_map k on k.ms=m.series join q2 on q2."Период"=m.period and q2."Территория"=m.territory
  and q2."Отрасль / сегмент"=k.sector and q2."Показатель"='Экспорт, рост к тому же кварталу прошлого года' where m.yoy_pct is not null""")
res["год: сумма (n, расх.)"] = one("""
 select count(*), coalesce(sum((abs(q2."Значение"-m.export_eur)>1)::int),0)
 from m_a m join m_map k on k.ms=m.series join q2 on q2."Год"=m.year and q2."Территория"=m.territory
  and q2."Отрасль / сегмент"=k.sector and q2."Показатель"='Экспорт за год (сумма 4 кварталов)' and q2."Частота"='год'
 where m.territory in ('Италия','Эмилия-Романья')""")
res["год: рост (n, расх.)"] = one("""
 select count(*), coalesce(sum((abs(q2."Значение"-m.growth_pct_vs_prev_year)>0.006)::int),0)
 from m_a m join m_map k on k.ms=m.series join q2 on q2."Год"=m.year and q2."Территория"=m.territory
  and q2."Отрасль / сегмент"=k.sector and q2."Показатель"='Экспорт за год, рост к прошлому году'
 where m.territory in ('Италия','Эмилия-Романья') and m.growth_pct_vs_prev_year is not null""")
res["год: реальный рост C (n, расх.)"] = one("""
 select count(*), coalesce(sum((abs(q2."Значение"-m.real_growth_pct_vs_prev_year)>0.011)::int),0)
 from m_a m join q2 on q2."Год"=m.year and q2."Территория"=m.territory
  and q2."Показатель"='Экспорт за год в ценах 2021 года, рост к прошлому году'
 where m.territory in ('Италия','Эмилия-Романья') and m.series='обработка (C)' and m.real_growth_pct_vs_prev_year is not null""")
res["провинции: вклад в год (n, расх.)"] = one("""
 select count(*), coalesce(sum((abs(q2."Значение"-m.contribution_pp)>0.011)::int),0)
 from m_p m join m_map k on k.ms=m.series join terr t on t.geo=m.province_code
 join q2 on q2."Территория"=t.terr and q2."Отрасль / сегмент"=k.sector and q2."Показатель"='Вклад в годовой рост экспорта Эмилии-Романьи'
  and q2."Год" = split_part(m.comparison,' к ',1)::int
 where m.comparison in ('2023 к 2022','2024 к 2023')""")
# внутренние проверки: провинции в сумме = регион; вклады в сумме = рост региона
res["сумма провинций = регион (кварталов, макс. разница, евро)"] = one("""
 select count(*), coalesce(max(abs(e.value - s.v)),0) from raw e join
 (select code, period, sum(value) v from raw where geo between 'ITD51' and 'ITD59' group by all) s on s.code=e.code and s.period=e.period
 where e.geo='ITD5' and e.code in ('ALL','C')""")
res["сумма вкладов = рост региона (n, макс. разница п.п.)"] = one("""
 select count(*), coalesce(max(abs(c.s - r."Значение")),0) from
 (select "Период" p, "Отрасль / сегмент" sct, sum("Значение") s from q2 where "Показатель" like 'Вклад в рост экспорта%' group by all) c
 join q2 r on r."Период"=c.p and r."Отрасль / сегмент"=c.sct and r."Территория"='Эмилия-Романья'
  and r."Показатель"='Экспорт, рост к тому же кварталу прошлого года'""")
for k, v in res.items():
    print(k, v)
assert (
    res["квартал: сумма (n, расх.)"][1] == 0
    and res["квартал: рост г/г (n, расх.)"][1] == 0
)
assert res["год: сумма (n, расх.)"][1] == 0 and res["год: рост (n, расх.)"][1] == 0
assert (
    res["год: реальный рост C (n, расх.)"][1] == 0
    and res["провинции: вклад в год (n, расх.)"][1] == 0
)
assert res["сумма провинций = регион (кварталов, макс. разница, евро)"][1] < 1
assert res["сумма вкладов = рост региона (n, макс. разница п.п.)"][1] < 0.06, (
    "вклады не сходятся с ростом региона"
)

con.execute(
    'create temp table final as select * from q2 order by "Происхождение значения" desc, "Показатель", "Территория", "Отрасль / сегмент", "Период"'
)
con.execute(f"copy final to '{out}/02_Экспорт.csv' (header)")
con.execute(f"copy final to '{out}/02_Экспорт.parquet' (format parquet)")
print(
    con.execute('select count(*), min("Период"), max("Период") from final').fetchone()
)
