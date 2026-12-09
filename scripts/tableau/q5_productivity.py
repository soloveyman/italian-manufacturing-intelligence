"""Таблица Tableau №5: занятость и производительность обработки (C), Эмилия-Романья против Италии.
Региональные счета ISTAT (2022–2023), статистика предприятий Eurostat/ISTAT (2022–2024) и, как свежий дополнительный сигнал,
занятость в промышленности (B–E) по опросу рабочей силы Eurostat (2022–2025).
Запуск: uv run python scripts/tableau/q5_productivity.py
Сверка с main (outputs/q5_productivity) внутри скрипта; расхождение останавливает запуск.
"""

from pathlib import Path

import duckdb

root = Path(__file__).resolve().parents[2]
out = root / "tableau" / "ru"
out.mkdir(parents=True, exist_ok=True)
con = duckdb.connect(str(root / "data" / "imi.duckdb"), read_only=True)

con.execute("""
create temp table terr as select * from (values
 ('IT','ITTOT_','Италия','Страна','IT'),('ITD5','ITH5','Эмилия-Романья','Регион','ITD5'),
 ('ITD55','ITH55','Болонья','Провинция','ITD55'),('ITD56','ITH56','Феррара','Провинция','ITD56'),('ITD58','ITH58','Форли-Чезена','Провинция','ITD58'),
 ('ITD54','ITH54','Модена','Провинция','ITD54'),('ITD52','ITH52','Парма','Провинция','ITD52'),('ITD51','ITH51','Пьяченца','Провинция','ITD51'),
 ('ITD57','ITH57','Равенна','Провинция','ITD57'),('ITD53','ITH53','Реджо-нель-Эмилия','Провинция','ITD53'),('ITD59','ITH59','Римини','Провинция','ITD59')
) t(geo, eu, terr, lvl, x)""")

con.execute("""
create temp table gva as
select geo, extract(year from period)::int yr,
       max(value) filter (where valuation='V') nom, max(value) filter (where valuation='L_2020') real
from core.v_latest_edition where dataset='TNA1_1' and nace_code='C' and geo in (select geo from terr) group by all""")
con.execute("""
create temp table emp as
select geo, extract(year from period)::int yr,
       max(value) filter (where indicator='PS') ps, max(value) filter (where indicator='JB') jb,
       max(value) filter (where indicator='HW') hw, max(value) filter (where indicator='FT') ft
from core.v_latest_edition
where dataset in ('OCCTSEC2010_1','OCCTSEC2010_2') and nace_code='C' and emp_status='EMP' and employment_type='TOT'
  and geo in (select geo from terr) group by all""")
con.execute(
    "create temp table j as select g.geo, g.yr, g.nom, g.real, e.ps, e.jb, e.hw, e.ft from gva g join emp e using(geo, yr)"
)
con.execute("""
create temp table jj as
select j.*, first(real/ps) over w rp0, first(ps) over w ps0, first(hw) over w hw0, first(real) over w re0,
       first(nom/ps) over w np0, lag(nom/ps) over w np_prev, lag(ps) over w ps_prev
from j window w as (partition by geo order by yr)""")

con.execute("""
create temp table sbs as
select geo, extract(year from period)::int yr, value v, 'Eurostat: занятые в местных единицах (не предприятия)' src
from core.v_latest_edition where dataset='sbs_r_nuts2021' and nace_code='C' and indicator='EMP_LOC_NR' and geo in ('IT','ITH5')
union all
select 'ITD5', extract(year from period)::int, value, 'ISTAT ASIA: занятые в предприятиях'
from core.v_latest_edition where dataset='ASIAUE1P_4' and nace_code='C' and geo='ITD5' and indicator='AENTEMPDAA'
  and size_class='TOTAL' and legal_form='TOT' and with_employees='9'""")
con.execute("""
create temp table sbs2 as
select s.*, round((v/lag(v) over w-1)*100,2) g, round(v/first(v) over w*100,2) i22
from sbs s window w as (partition by src, geo order by yr)""")
con.execute("""
create temp table lfs as
select geo, extract(year from period)::int yr, nace_code code, value v
from core.v_latest_edition where dataset='lfst_r_lfe2en2' and indicator='EMP_LFS' and sex='T' and age='Y_GE15'
  and nace_code in ('B-E','TOTAL') and geo in ('IT','ITH5')""")
con.execute("""
create temp table lfs2 as
select a.geo, a.yr, a.v, t.v tot, round(a.v/t.v*100,2) sh, round((a.v/lag(a.v) over w-1)*100,2) g, round(a.v/first(a.v) over w*100,2) i22
from lfs a join lfs t on t.geo=a.geo and t.yr=a.yr and t.code='TOTAL' where a.code='B-E'
window w as (partition by a.geo order by a.yr)""")

N = "'номинал'"
con.execute("""
create temp table R as
-- исходные: региональные счета
select make_date(yr,1,1) p, geo, 'Добавленная стоимость, текущие цены' ind, nom v, 'млн евро' u, 'исходная' o, 'ISTAT, региональные счета' s, 'номинал' tv, 'Обработка (C)' sec, '' n from j
union all select make_date(yr,1,1), geo, 'Добавленная стоимость, цены 2020 года', real, 'млн евро','исходная','ISTAT, региональные счета','реальные цены','Обработка (C)','Только регион и Италия' from j where real is not null
union all select make_date(yr,1,1), geo, 'Занятые, тыс. человек', ps, 'тыс. человек','исходная','ISTAT, региональные счета','человек','Обработка (C)','Человек, не рабочие места' from j
union all select make_date(yr,1,1), geo, 'Рабочие места, тыс.', jb, 'тыс.','исходная','ISTAT, региональные счета','человек','Обработка (C)','' from j where jb is not null
union all select make_date(yr,1,1), geo, 'Отработанные часы, тыс.', hw, 'тыс. часов','исходная','ISTAT, региональные счета','часы','Обработка (C)','Только регион и Италия' from j where hw is not null
union all select make_date(yr,1,1), geo, 'Эквивалент полной занятости, тыс.', ft, 'тыс.','исходная','ISTAT, региональные счета','человек','Обработка (C)','' from j where ft is not null
-- расчётные
union all select make_date(yr,1,1), geo, 'Выработка на занятого, цены 2020, тыс. евро', round(real/ps,2), 'тыс. евро','расчётная','ISTAT, региональные счета','реальные цены','Обработка (C)','ДС в ценах 2020 / занятые' from j where real is not null
union all select make_date(yr,1,1), geo, 'Выработка за час, цены 2020, евро', round(real*1000/hw,2), 'евро','расчётная','ISTAT, региональные счета','реальные цены','Обработка (C)','ДС в ценах 2020 / отработанные часы' from j where real is not null and hw is not null
union all select make_date(yr,1,1), geo, 'Выработка на занятого, текущие цены, тыс. евро', round(nom/ps,2), 'тыс. евро','расчётная','ISTAT, региональные счета','номинал','Обработка (C)','ДС в текущих ценах / занятые' from j
union all select make_date(yr,1,1), geo, 'Индекс: реальная выработка на занятого (2022 = 100)', round(real/ps/rp0*100,2), 'индекс, 2022=100','расчётная','ISTAT, региональные счета','реальные цены','Обработка (C)','Выработка года / выработка 2022 × 100' from jj where real is not null
union all select make_date(yr,1,1), geo, 'Индекс: занятые (2022 = 100)', round(ps/ps0*100,2), 'индекс, 2022=100','расчётная','ISTAT, региональные счета','человек','Обработка (C)','Занятые года / занятые 2022 × 100' from jj where geo in ('IT','ITD5')
union all select make_date(yr,1,1), geo, 'Индекс: отработанные часы (2022 = 100)', round(hw/hw0*100,2), 'индекс, 2022=100','расчётная','ISTAT, региональные счета','часы','Обработка (C)','Часы года / часы 2022 × 100' from jj where hw is not null
union all select make_date(yr,1,1), geo, 'Индекс: реальная добавленная стоимость (2022 = 100)', round(real/re0*100,2), 'индекс, 2022=100','расчётная','ISTAT, региональные счета','реальные цены','Обработка (C)','ДС года / ДС 2022 × 100' from jj where real is not null
union all select make_date(yr,1,1), geo, 'Выработка (текущие цены) на занятого, рост к прошлому году, %', round((nom/ps/np_prev - 1)*100,2) , '%','расчётная','ISTAT, региональные счета','номинал','Обработка (C)','Номинальная выработка / выработка прошлого года − 1' from (select jj.*, lag(nom/ps) over (partition by geo order by yr) np_prev2 from jj) where np_prev is not null
union all select make_date(yr,1,1), geo, 'Занятые, рост к прошлому году, %', round((ps/ps_prev - 1)*100,2), '%','расчётная','ISTAT, региональные счета','человек','Обработка (C)','Занятые / занятые прошлого года − 1' from jj where ps_prev is not null
-- статистика предприятий
union all select make_date(yr,1,1), geo, 'Занятые, человек', v, 'человек','исходная', src, 'человек','Обработка (C)','Другое определение занятости: сравнивать изменения, не уровни' from sbs2
union all select make_date(yr,1,1), geo, 'Занятые, рост к прошлому году, %', g, '%','расчётная', src, 'человек','Обработка (C)','Занятые / занятые прошлого года − 1' from sbs2 where g is not null
union all select make_date(yr,1,1), geo, 'Индекс: занятые (2022 = 100)', i22, 'индекс, 2022=100','расчётная', src, 'человек','Обработка (C)','Занятые года / занятые 2022 × 100' from sbs2 where yr>2022
-- опрос рабочей силы: промышленность B–E (свежий сигнал)
union all select make_date(yr,1,1), geo, 'Занятые в промышленности (B–E), тыс. человек', v, 'тыс. человек','исходная','Eurostat, опрос рабочей силы','человек','Промышленность B–E (включает обработку)','Оценка по опросу, для региона с погрешностью; не чистая обработка' from lfs2
union all select make_date(yr,1,1), geo, 'Занятые во всех отраслях, тыс. человек', tot, 'тыс. человек','исходная','Eurostat, опрос рабочей силы','человек','Все отрасли','Оценка по опросу' from lfs2
union all select make_date(yr,1,1), geo, 'Доля промышленности (B–E) в занятости, %', sh, '%','расчётная','Eurostat, опрос рабочей силы','человек','Промышленность B–E (включает обработку)','Занятые B–E / занятые всего' from lfs2
union all select make_date(yr,1,1), geo, 'Занятые в промышленности (B–E), рост к прошлому году, %', g, '%','расчётная','Eurostat, опрос рабочей силы','человек','Промышленность B–E (включает обработку)','Год / прошлый год − 1' from lfs2 where g is not null
union all select make_date(yr,1,1), geo, 'Индекс: занятые в промышленности B–E (2022 = 100)', i22, 'индекс, 2022=100','расчётная','Eurostat, опрос рабочей силы','человек','Промышленность B–E (включает обработку)','Год / 2022 × 100' from lfs2 where yr>2022
""")

con.execute("""
create temp table q5 as
select R.p::date "Период", extract(year from R.p)::int "Год", 'год' "Частота",
       coalesce(t.terr, t2.terr) "Территория", coalesce(t.lvl, t2.lvl) "Уровень территории", R.sec "Отрасль / сегмент",
       R.ind "Показатель", R.v "Значение", R.u "Единица", R.o "Происхождение значения", R.tv "Тип значения",
       R.s "Источник", case when extract(year from R.p)>=2025 then 'предварительные' else 'окончательные' end "Статус данных", R.n "Примечание"
from R left join terr t on t.geo=R.geo left join terr t2 on t2.eu=R.geo""")

# ---------- сверка с main ----------
O = f"{root}/outputs/q5_productivity"
con.execute(
    f"create temp table m_e as select * from read_csv('{O}/productivity_er_vs_italy.csv')"
)
con.execute(
    f"create temp table m_p as select * from read_csv('{O}/productivity_provinces.csv')"
)
con.execute(
    f"create temp table m_s as select * from read_csv('{O}/employment_enterprise_stats.csv')"
)
res = {}


def chk(name, ind, col, tol, src_table="m_e", scale=1):
    res[name] = (
        con.execute(f"""select count(*), coalesce(sum((abs(q5."Значение" - m.{col}*{scale}) > {tol})::int),0)
       from {src_table} m join q5 on q5."Территория"=m.territory and q5."Год"=m.year and q5."Показатель"='{ind}' and q5."Источник" like 'ISTAT, региональные%'
       where m.{col} is not null""").fetchone()
    )


chk("ДС номинал", "Добавленная стоимость, текущие цены", "gva_nominal_meur", 0.051)
chk(
    "ДС цены 2020", "Добавленная стоимость, цены 2020 года", "gva_real_2020_meur", 0.051
)
chk("занятые", "Занятые, тыс. человек", "persons_ths", 0.051)
chk("рабочие места", "Рабочие места, тыс.", "jobs_ths", 0.051)
chk(
    "эквивалент полной занятости", "Эквивалент полной занятости, тыс.", "fte_ths", 0.051
)
res["часы (млн, округление 0,1)"] = (
    con.execute("""select count(*), coalesce(sum((abs(q5."Значение"/1000 - m.hours_million) > 0.051)::int),0)
   from m_e m join q5 on q5."Территория"=m.territory and q5."Год"=m.year and q5."Показатель"='Отработанные часы, тыс.'""").fetchone()
)
chk(
    "реальная выработка на занятого",
    "Выработка на занятого, цены 2020, тыс. евро",
    "real_gva_per_person_keur",
    0.011,
)
chk(
    "выработка за час",
    "Выработка за час, цены 2020, евро",
    "real_gva_per_hour_eur",
    0.011,
)
chk(
    "номинальная выработка",
    "Выработка на занятого, текущие цены, тыс. евро",
    "nominal_gva_per_person_keur",
    0.011,
)
chk(
    "индекс реальной выработки",
    "Индекс: реальная выработка на занятого (2022 = 100)",
    "real_productivity_index_2022_100",
    0.011,
)
chk("индекс занятых", "Индекс: занятые (2022 = 100)", "persons_index_2022_100", 0.011)
chk(
    "индекс часов",
    "Индекс: отработанные часы (2022 = 100)",
    "hours_index_2022_100",
    0.011,
)
chk(
    "индекс реальной ДС",
    "Индекс: реальная добавленная стоимость (2022 = 100)",
    "real_gva_index_2022_100",
    0.011,
)
# провинции: имена в main английские; сопоставляем по коду
res["провинции: ДС и занятые 2022/2023"] = (
    con.execute("""select count(*), coalesce(sum((abs(q5."Значение" - v.val) > 0.051)::int),0) from (
   select province_code_istat c, 2022 y, 'Добавленная стоимость, текущие цены' i, gva_nominal_2022_meur val from m_p
   union all select province_code_istat, 2023, 'Добавленная стоимость, текущие цены', gva_nominal_2023_meur from m_p
   union all select province_code_istat, 2022, 'Занятые, тыс. человек', persons_2022_ths from m_p
   union all select province_code_istat, 2023, 'Занятые, тыс. человек', persons_2023_ths from m_p) v
   join terr t on t.geo=v.c join q5 on q5."Территория"=t.terr and q5."Год"=v.y and q5."Показатель"=v.i""").fetchone()
)
res["провинции: выработка и рост"] = (
    con.execute("""select count(*), coalesce(sum((abs(q5."Значение" - v.val) > 0.011)::int),0) from (
   select province_code_istat c, 2022 y, 'Выработка на занятого, текущие цены, тыс. евро' i, nominal_gva_per_person_2022_keur val from m_p
   union all select province_code_istat, 2023, 'Выработка на занятого, текущие цены, тыс. евро', nominal_gva_per_person_2023_keur from m_p
   union all select province_code_istat, 2023, 'Занятые, рост к прошлому году, %', persons_growth_pct from m_p) v
   join terr t on t.geo=v.c join q5 on q5."Территория"=t.terr and q5."Год"=v.y and q5."Показатель"=v.i and q5."Источник" like 'ISTAT, региональные%'""").fetchone()
)
res["провинции: рост выработки (номинал) 2023"] = (
    con.execute("""select count(*), coalesce(sum((abs(q5."Значение" - m.nominal_productivity_growth_pct) > 0.011)::int),0)
   from m_p m join terr t on t.geo=m.province_code_istat join q5 on q5."Территория"=t.terr and q5."Год"=2023
    and q5."Показатель"='Выработка (текущие цены) на занятого, рост к прошлому году, %'""").fetchone()
)
res["предприятия: занятые, рост, индекс"] = (
    con.execute("""select count(*), coalesce(sum((abs(q5."Значение" - m.persons) > 0.5)::int),0)
   from m_s m join q5 on q5."Территория"=m.territory and q5."Год"=m.year and q5."Показатель"='Занятые, человек'
    and replace(replace(replace(q5."Источник",'Eurostat: занятые в местных единицах (не предприятия)','Eurostat SBS, занятые в местных единицах'),'ISTAT ASIA: занятые в предприятиях','ISTAT ASIA, занятые в предприятиях'),'','') = m.source""").fetchone()
)
res["предприятия: рост и индекс"] = (
    con.execute("""select count(*), coalesce(sum((abs(q5."Значение" - v.val) > 0.011)::int),0) from (
   select source, territory, year, 'Занятые, рост к прошлому году, %' i, growth_pct_vs_prev_year val from m_s where growth_pct_vs_prev_year is not null
   union all select source, territory, year, 'Индекс: занятые (2022 = 100)', index_2022_100 from m_s where year>2022) v
   join q5 on q5."Территория"=v.territory and q5."Год"=v.year and q5."Показатель"=v.i
    and replace(replace(q5."Источник",'Eurostat: занятые в местных единицах (не предприятия)','Eurostat SBS, занятые в местных единицах'),'ISTAT ASIA: занятые в предприятиях','ISTAT ASIA, занятые в предприятиях') = v.source""").fetchone()
)
for k, v in res.items():
    print(k, v)
    assert v[1] == 0 and v[0] > 0, f"расхождение: {k}"
con.execute(
    'create temp table final as select * from q5 order by "Происхождение значения" desc, "Источник", "Показатель", "Территория", "Период"'
)
con.execute(f"copy final to '{out}/05_Занятость_и_производительность.csv' (header)")
con.execute(
    f"copy final to '{out}/05_Занятость_и_производительность.parquet' (format parquet)"
)
print(
    con.execute('select count(*), min("Период"), max("Период") from final').fetchone()
)
