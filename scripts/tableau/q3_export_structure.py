"""Таблица Tableau №3: структура экспорта по отраслям.
Часть А: Банка Италии, годовые секторы Эмилии-Романьи, 2022–2025 (2025 — первая оценка).
Часть Б: ISTAT, квартальный экспорт групп подотраслей обработки (CA…CM), Эмилия-Романья и Италия, 2021–2026-Q2.
Исходные значения + расчётные эталоны. Запуск: uv run python scripts/tableau/q3_export_structure.py
Сверка с main (outputs/q3_export_structure, outputs/q2_export) внутри скрипта.
"""

from pathlib import Path

import duckdb

root = Path(__file__).resolve().parents[2]
out = root / "tableau" / "ru"
out.mkdir(parents=True, exist_ok=True)
con = duckdb.connect(str(root / "data" / "imi.duckdb"), read_only=True)

con.execute("""
create temp table seg as select * from (values
 ('Prodotti alimentari, bevande e tabacco','Пищевая, напитки, табак','CA'),
 ('Prodotti tessili e dell’abbigliamento','Текстиль и одежда','CB'),
 ('Pelli, accessori e calzature','Кожа, аксессуары, обувь','CB'),
 ('Legno e prodotti in legno; carta e stampa','Дерево, бумага, печать','CC'),
 ('Coke e prodotti petroliferi raffinati','Кокс и нефтепродукты','CD'),
 ('Sostanze e prodotti chimici','Химия','CE'),
 ('Articoli farm., chimico-medicinali e botanici','Фармацевтика','CF'),
 ('Gomma, materie plast., minerali non metal.','Резина, пластик, неметаллические минералы','CG'),
 ('Metalli di base e prodotti in metallo','Металлы и металлоизделия','CH'),
 ('Computer, apparecchi elettronici e ottici','Компьютеры, электроника, оптика','CI'),
 ('Apparecchi elettrici','Электрооборудование','CJ'),
 ('Macchinari e apparecchi n.c.a.','Машины и оборудование','CK'),
 ('Mezzi di trasporto','Транспортные средства','CL'),
 ('Prodotti delle altre attività manifatturiere','Прочая обработка и ремонт','CM'),
 ('Prodotti dell’agricoltura, silvicoltura e pesca','Сельское хозяйство, лес, рыба',NULL),
 ('Prodotti dell’estrazione di minerali da cave e miniere','Добыча',NULL),
 ('Energia, trattamento dei rifiuti e risanamento','Энергия, отходы',NULL),
 ('Prodotti delle altre attività','Прочие виды деятельности',NULL),
 ('Totale','Все секторы (итого)',NULL),
 ('di cui: materiali da costruzione in terracotta','в т.ч. керамика (входит в резину, пластик, минералы)',NULL)
) t(segment, sector, grp)""")
con.execute("""
create temp table grp as select * from (values
 ('CA','Пищевая, напитки, табак'),('CB','Текстиль, одежда, кожа, обувь'),('CC','Дерево, бумага, печать'),
 ('CD','Кокс и нефтепродукты'),('CE','Химия'),('CF','Фармацевтика'),('CG','Резина, пластик, неметаллические минералы'),
 ('CH','Металлы и металлоизделия'),('CI','Компьютеры, электроника, оптика'),('CJ','Электрооборудование'),
 ('CK','Машины и оборудование'),('CL','Транспортные средства'),('CM','Прочая обработка и ремонт'),
 ('C','Обрабатывающая промышленность, всего')) t(code, sector)""")
con.execute(
    "create temp table terr as select * from (values ('ITD5','Эмилия-Романья','Регион'),('ITTOT','Италия','Страна')) t(geo,terr,lvl)"
)

# ---------- Часть А: Банка Италии ----------
con.execute(f"""
create temp table bdi as select segment, edition::int ed, year::int yr, metric, value
from read_csv_auto('{root}/data/interim/bdi_er_trade.csv')
where "table"='sector' and flow='export' and metric in ('level_meur','var_yoy_pct')""")
con.execute("""
create temp table l1 as select segment, yr, value lvl from bdi where metric='level_meur' and ed=yr+1 and yr between 2022 and 2025""")
con.execute("""
create temp table g1 as select segment, yr, value g from bdi where metric='var_yoy_pct' and ed=yr+1 and yr between 2022 and 2025""")
# итоговая оценка: уровень года Y из следующего доклада (уровень Y+1 / (1 + рост Y+1)); 2025 только первая оценка
con.execute("""
create temp table fin as
select l.segment, l.yr, round(coalesce(n.lvl/(1+h.g/100), l.lvl),1) v, n.lvl is null revised_missing
from l1 l left join l1 n on n.segment=l.segment and n.yr=l.yr+1
          left join g1 h on h.segment=n.segment and h.yr=n.yr""")
con.execute("""
create temp table shares as
select f.segment, f.yr, f.v, round(f.v*100.0/t.v,2) sh,
       round(f.v*100.0/t.v,2) - first(round(f.v*100.0/t.v,2)) over w d_sh,
       round((f.v/first(f.v) over w-1)*100,2) g22
from fin f join fin t on t.segment='Totale' and t.yr=f.yr
window w as (partition by f.segment order by f.yr)""")
con.execute("""
create temp table struct as
select s.yr, round(sum(abs(s.sh - s0.sh))/2, 2) idx
from shares s join shares s0 on s0.segment=s.segment and s0.yr=2022
join seg on seg.segment=s.segment where seg.sector not in ('Все секторы (итого)') and s.segment not like 'di cui%'
group by s.yr""")

con.execute("""
create temp table A as
select make_date(l.yr,1,1) "Период", 'год' "Частота", 'Эмилия-Романья' "Территория", 'Регион' "Уровень территории",
       s.sector "Отрасль / сегмент", s.grp "Группа ISTAT", 'Экспорт, млн евро (первая оценка доклада)' "Показатель", l.lvl "Значение", 'млн евро' "Единица",
       'исходная' "Происхождение значения", 'Банка Италии' "Источник",
       'Уровень года из доклада следующего года; 2025 — из доклада 2026' "Примечание"
from l1 l join seg s using(segment)
union all
select make_date(g.yr,1,1),'год','Эмилия-Романья','Регион', s.sector, s.grp,'Рост экспорта к прошлому году, % (тот же доклад)', g.g, '%',
       'исходная','Банка Италии','Рост за год из доклада следующего года'
from g1 g join seg s using(segment)
union all
select make_date(f.yr,1,1),'год','Эмилия-Романья','Регион', s.sector, s.grp,'Экспорт, млн евро (итоговая оценка)', f.v, 'млн евро',
       'расчётная','Банка Италии',
       case when f.yr=2025 then 'Первая оценка, пересмотра ещё нет'
            else 'Уровень Y+1 из доклада Y+2 / (1 + рост Y+1 / 100); пересмотр уровня' end
from fin f join seg s using(segment)
union all
select make_date(h.yr,1,1),'год','Эмилия-Романья','Регион', s.sector, s.grp,'Доля в экспорте региона, %', h.sh, '%',
       'расчётная','Банка Италии','Итоговая оценка сектора / итоговая оценка «Все секторы»'
from shares h join seg s using(segment) where s.sector <> 'Все секторы (итого)'
union all
select make_date(h.yr,1,1),'год','Эмилия-Романья','Регион', s.sector, s.grp,'Изменение доли к 2022 году, п.п.', round(h.d_sh,2), 'п.п.',
       'расчётная','Банка Италии','Доля года − доля 2022' from shares h join seg s using(segment) where s.sector <> 'Все секторы (итого)' and h.yr>2022
union all
select make_date(h.yr,1,1),'год','Эмилия-Романья','Регион', s.sector, s.grp,'Экспорт к 2022 году, %', h.g22, '%',
       'расчётная','Банка Италии','Итоговая оценка года / итоговая оценка 2022 − 1' from shares h join seg s using(segment) where h.yr>2022
union all
select make_date(yr,1,1),'год','Эмилия-Романья','Регион','Все секторы (итого)',NULL,'Индекс структурных сдвигов к 2022 году, п.п.', idx, 'п.п.',
       'расчётная','Банка Италии','Сумма |доля − доля 2022| по 18 секторам / 2' from struct where yr>2022""")

# ---------- Часть Б: ISTAT по подотраслям ----------
con.execute("""
create temp table rawb as
select o.geo, o.nace_code code, o.period, o.value
from core.fact_obs o join core.dim_series s using(series_key)
where s.dataset='COE_PROV' and s.indicator='EV' and s.freq='Q' and o.geo in ('ITD5','ITTOT')
  and (o.nace_code='C' or o.nace_code in ('CA','CB','CC','CD','CE','CF','CG','CH','CI','CJ','CK','CL','CM'))
  and o.period >= date '2021-01-01'""")
con.execute("""
create temp table yb as
select a.geo, a.code, a.period, a.value, p.value prev from rawb a left join rawb p
 on p.geo=a.geo and p.code=a.code and p.period = a.period - interval 1 year""")
con.execute("""
create temp table annb as select geo, code, extract(year from period)::int yr, sum(value) v from rawb group by all having count(*)=4""")
con.execute("""
create temp table B as
select period "Период", 'квартал' "Частота", geo, code, 'Экспорт, евро' "Показатель", value "Значение", 'евро' "Единица",
       'исходная' "Происхождение значения", 'ISTAT' "Источник",
       'Квартальная сумма, номинал. Нет значения = данные скрыты ISTAT (конфиденциальность)' "Примечание"
from rawb
union all
select y.period,'квартал',y.geo,y.code,'Экспорт, рост к тому же кварталу прошлого года', round((y.value/y.prev-1)*100,2),'%','расчётная','ISTAT',
       'Квартал / тот же квартал годом ранее − 1' from yb y where y.prev is not null and y.period >= date '2022-01-01'
union all
select y.period,'квартал',y.geo,y.code,'Доля в экспорте обработки, %', round(y.value/c.value*100,2),'%','расчётная','ISTAT',
       'Экспорт группы / экспорт обработки (C); без скрытых групп сумма долей меньше 100%'
from rawb y join rawb c on c.geo=y.geo and c.code='C' and c.period=y.period where y.code<>'C' and y.period >= date '2022-01-01'
union all
select y.period,'квартал',y.geo,y.code,'Вклад в рост экспорта обработки к тому же кварталу прошлого года', round((y.value-y.prev)/c.prev*100,2),'п.п.','расчётная','ISTAT',
       '(экспорт группы − год назад) / экспорт обработки год назад; скрытые группы (CD, CJ) в сумму не входят'
from yb y join yb c on c.geo=y.geo and c.code='C' and c.period=y.period
where y.code<>'C' and y.prev is not null and y.period >= date '2022-01-01'
union all
select make_date(yr,1,1),'год',geo,code,'Экспорт за год (сумма 4 кварталов)', v,'евро','расчётная','ISTAT','Только полные годы с данными за все 4 квартала' from annb""")

con.execute(
    """
create temp table q3 as
select "Период"::date "Период", extract(year from "Период")::int "Год",
       case when "Частота"='квартал' then extract(quarter from "Период")::int end "Квартал",
       "Частота","Территория","Уровень территории","Отрасль / сегмент","Группа ISTAT","Показатель","Значение","Единица","Происхождение значения",
       'номинал' "Тип значения",'нет' "Поправка","Источник",
       case when extract(year from "Период")>=2025 then 'предварительные' else 'окончательные' end "Статус данных","Примечание"
from (select * from A
      union all
      select B."Период",B."Частота",t.terr,t.lvl,g.sector,B.code,B."Показатель",B."Значение",B."Единица",B."Происхождение значения",B."Источник",B."Примечание"
      from B join terr t using(geo) join grp g on g.code=B.code
      ) x(\"Период\",\"Частота\",\"Территория\",\"Уровень территории\",\"Отрасль / сегмент\",\"Группа ISTAT\",\"Показатель\",\"Значение\",\"Единица\",\"Происхождение значения\",\"Источник\",\"Примечание\")""".replace(
        '\\"', '"'
    )
)

# ---------- сверка с main ----------
O = f"{root}/outputs/q3_export_structure"
O2 = f"{root}/outputs/q2_export"
con.execute(
    f"create temp table m_sh as select * from read_csv('{O}/export_sector_shares.csv')"
)
con.execute(
    f"create temp table m_tot as select * from read_csv('{O}/export_sector_totals.csv')"
)
con.execute(
    f"create temp table m_cc as select * from read_csv('{O}/export_sector_crosscheck.csv')"
)
con.execute(
    f"create temp table m_sub as select * from read_csv('{O2}/export_subsectors.csv')"
)


def one(sql):
    return con.execute(sql).fetchone()


res = {}


def cmp(name, ind, col, tol):
    res[name] = (
        one(f"""select count(*), coalesce(sum((abs(q3."Значение" - m.{col}) > {tol})::int),0)
      from m_sh m join seg s on s.segment = m.sector_it join q3 on q3."Отрасль / сегмент"=s.sector and q3."Год"=m.year and q3."Показатель"='{ind}' and q3."Территория"='Эмилия-Романья'
      where m.{col} is not null""")
    )


cmp(
    "БдИ: итоговая оценка (n, расх.)",
    "Экспорт, млн евро (итоговая оценка)",
    "export_meur",
    0.051,
)
cmp("БдИ: доля (n, расх.)", "Доля в экспорте региона, %", "share_pct", 0.011)
cmp(
    "БдИ: рост к 2022 (n, расх.)", "Экспорт к 2022 году, %", "growth_pct_vs_2022", 0.011
)
res["БдИ: изменение доли к 2022 (n, расх.)"] = (
    one("""select count(*), coalesce(sum((abs(q3."Значение" - m.share_change_vs_2022_pp) > 0.011)::int),0)
      from m_sh m join seg s on s.segment = m.sector_it join q3 on q3."Отрасль / сегмент"=s.sector and q3."Год"=m.year and q3."Показатель"='Изменение доли к 2022 году, п.п.'
      where m.year>2022""")
)
res["БдИ: индекс сдвигов (n, расх.)"] = (
    one("""select count(*), coalesce(sum((abs(q3."Значение" - m.structural_change_index_vs_2022_pp) > 0.011)::int),0)
      from m_tot m join q3 on q3."Год"=m.year and q3."Показатель"='Индекс структурных сдвигов к 2022 году, п.п.' where m.year>2022""")
)
# ISTAT: группы года из сверки main (без CD+CJ), ER
res["ISTAT год, ER: группы (n, расх.)"] = (
    one("""select count(*), coalesce(sum((abs(q3."Значение"/1e6 - m.istat_meur) > 1)::int),0)
      from m_cc m join q3 on q3."Группа ISTAT"=m.istat_group and q3."Год"=m.year and q3."Территория"='Эмилия-Романья'
       and q3."Показатель"='Экспорт за год (сумма 4 кварталов)' where m.istat_group not like '%+%'""")
)
res["ISTAT 2022 и 2024, ER и Италия (n, расх.)"] = (
    one("""select count(*), coalesce(sum((abs(q3."Значение" - v.val) > 1)::int),0) from (
      select territory, nace_code, 2022 yr, export_2022_eur val from m_sub where export_2022_eur is not null
      union all select territory, nace_code, 2024, export_2024_eur from m_sub where export_2024_eur is not null) v
      join grp g on g.code=v.nace_code join q3 on q3."Территория"=v.territory and q3."Группа ISTAT"=v.nace_code and q3."Год"=v.yr
       and q3."Показатель"='Экспорт за год (сумма 4 кварталов)'""")
)
res["сумма секторов БдИ против итога, 2025 (млн евро)"] = one("""
  select round(sum(v) filter (where segment not in ('Totale') and segment not like 'di cui%') - sum(v) filter (where segment='Totale'),1) from fin where yr=2025""")
for k, v in res.items():
    print(k, v)
for k in res:
    if "n, расх." in k:
        assert res[k][1] == 0 and res[k][0] > 0, f"расхождение: {k}"
con.execute(
    'create temp table final as select * from q3 order by "Происхождение значения" desc, "Источник", "Показатель", "Территория", "Отрасль / сегмент", "Период"'
)
con.execute(f"copy final to '{out}/03_Структура_экспорта.csv' (header)")
con.execute(f"copy final to '{out}/03_Структура_экспорта.parquet' (format parquet)")
print(
    con.execute('select count(*), min("Период"), max("Период") from final').fetchone()
)
