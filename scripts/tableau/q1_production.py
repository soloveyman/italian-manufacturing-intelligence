"""Таблица Tableau №1: производство, Эмилия-Романья против Италии.
Длинный формат: одна строка = один показатель за один период. Сырые значения (исходные)
берутся из базы, рядом расчётные эталоны для сверки с пересчётом в Tableau.
Запуск: uv run python scripts/tableau/q1_production.py
Сверка с расчётами в main (outputs/q1_production) идёт внутри скрипта; расхождение останавливает запуск.
"""

from pathlib import Path

import duckdb

root = Path(__file__).resolve().parents[2]
out = root / "tableau" / "ru"
out.mkdir(parents=True, exist_ok=True)
con = duckdb.connect(str(root / "data" / "imi.duckdb"), read_only=True)

con.execute("""
create temp table terr_ru as select * from (values
 ('IT','Италия'),('ITH5','Эмилия-Романья'),('ITH55','Болонья'),('ITH56','Феррара'),('ITH58','Форли-Чезена'),
 ('ITH54','Модена'),('ITH52','Парма'),('ITH51','Пьяченца'),('ITH57','Равенна'),('ITH53','Реджо-нель-Эмилия'),
 ('ITH59','Римини')) t(geo, terr)""")
con.execute("""
create temp table seg_ru as select * from (values
 ('Emilia-Romagna','Вся промышленность (узко)','всего'),
 ('Industrie alimentari e delle bevande','Пищевая и напитки','отрасль'),
 ('Industrie del legno e del mobile','Дерево и мебель','отрасль'),
 ('Industrie meccaniche, elettriche e mezzi di trasporto','Машины, электротехника, транспорт','отрасль'),
 ('Industrie tessili, abbigliamento, cuoio, calzature','Текстиль, одежда, кожа, обувь','отрасль'),
 ('Industrie trattamento metalli e minerali metalliferi','Металлы и минералы','отрасль'),
 ('Altre industrie manifatturiere','Прочая обработка','отрасль'),
 ('Imprese minori (1-9 dipendenti)','Малые 1–9 занятых','размер'),
 ('Imprese piccole (10-49 dipendenti)','Средне-малые 10–49 занятых','размер'),
 ('Imprese medie (50-499 dipendenti)','Средние 50–499 занятых','размер')) t(seg_it, seg, cut)""")

con.execute("""
create temp table q1 as
with m as (
  select period, value from core.fact_monthly
  where dataset='sts_inpr_m' and geo='IT' and nace_code='C' and adjustment='SCA'),
base as (select avg(value) b from m where period < date '2023-01-01'),
qq as (select date_trunc('quarter', period) q, avg(value) idx, count(*) n from m group by 1 having count(*)=3),
qd as (select q, idx, round(idx/(select b from base)*100,2) i22,
              round((idx/lag(idx,4) over (order by q)-1)*100,2) yoy from qq),
er as (
  select make_date(left(o.period_label,4)::int, (right(o.period_label,1)::int-1)*3+1, 1) q,
         s.series_detail seg_it, o.value
  from core.fact_obs o join core.dim_series s using(series_key)
  where s.dataset='UCER_SUMMARY' and s.indicator='produzione_yoy'),
rows_ as (
 select period as "Период", 'месяц' as "Частота", 'Италия' as "Территория",
        'Обрабатывающая промышленность, всего' as "Отрасль / сегмент", 'всего' as "Тип разреза",
        'Индекс выпуска (2021=100)' as "Показатель", value as "Значение", 'индекс, 2021=100' as "Единица",
        'исходная' as "Происхождение значения", 'Eurostat' as "Источник",
        'индекс' as "Тип значения", 'сезонно скорректированный' as "Поправка",
        'Исходный месячный индекс' as "Примечание"
 from m
 union all
 select q, 'квартал','Италия','Обрабатывающая промышленность, всего','всего',
        'Индекс выпуска, 2022=100 (среднее за квартал)', i22, 'индекс, 2022=100','расчётная','Eurostat','индекс','сезонно скорректированный',
        'Среднее трёх месяцев / среднее за 2022 год × 100'
 from qd
 union all
 select q, 'квартал','Италия','Обрабатывающая промышленность, всего','всего',
        'Выпуск, изменение к тому же кварталу прошлого года', yoy, '%','расчётная','Eurostat','индекс','сезонно скорректированный',
        'Индекс квартала / индекс того же квартала год назад − 1'
 from qd where yoy is not null
 union all
 select e.q, 'квартал','Эмилия-Романья', r.seg, r.cut,
        'Производство, изменение к тому же кварталу прошлого года (опрос)', e.value, '%','исходная','Unioncamere Эмилия-Романья',
        'изменение г/г, %', 'нет',
        'Опрос предприятий: «узкая» промышленность, не чистая обработка (C); уровня нет, публикуется сразу г/г'
 from er e join seg_ru r using(seg_it)
 union all
 select e.q, 'квартал','Эмилия-Романья','Вся промышленность (узко)','всего',
        'Разрыв: Эмилия-Романья (опрос) минус Италия (выпуск)', round(e.value - d.yoy,2), 'п.п.','расчётная','Unioncamere + Eurostat',
        'разность','нет','Опрос против индекса: сопоставляй знак и динамику, не уровни'
 from er e join qd d using(q) where e.seg_it='Emilia-Romagna' and d.yoy is not null
 union all
 select make_date(extract(year from o.period)::int,1,1), 'год', t.terr, 'Обрабатывающая промышленность, всего','всего',
        case o.unit when 'CP_MEUR' then 'Добавленная стоимость, текущие цены'
                    when 'PYP_MEUR' then 'Добавленная стоимость, в ценах предыдущего года' end,
        o.value, 'млн евро','исходная','Eurostat',
        case o.unit when 'CP_MEUR' then 'номинал' else 'реальные цены' end,'нет',
        'Только 2022–2023'
 from core.v_latest_edition o join terr_ru t on t.geo=o.geo
 where o.dataset='nama_10r_3gva' and o.nace_code='C' and o.unit in ('CP_MEUR','PYP_MEUR')
)
select r.*, extract(year from "Период")::int as "Год",
       case when "Частота"='год' then null else extract(quarter from "Период")::int end as "Квартал",
       case when extract(year from "Период")>=2025 then 'предварительные' else 'окончательные' end as "Статус данных"
from rows_ r""")

# --- сверка с main ---
# опрос в сводке округлён до 0,1, в main взят из таблицы с 0,01: допуск 0,05 п.п. (D72)
pq = f"'{root}/outputs/q1_production/production_quarterly.csv'"
chk = con.execute(f"""
 with mine as (select "Период" q,
                      max(case when "Показатель" like 'Индекс выпуска, 2022=100%' then "Значение" end) i22,
                      max(case when "Показатель" like 'Выпуск, изменение%' then "Значение" end) yoy,
                      max(case when "Показатель" like 'Производство, изменение%' and "Тип разреза"='всего' then "Значение" end) er,
                      max(case when "Показатель" like 'Разрыв%' then "Значение" end) gap
               from q1 group by 1),
 ref as (select make_date(year,(quarter-1)*3+1,1) q, * from read_csv({pq}))
 select count(*) n,
   coalesce(sum((abs(m.i22-r.italy_index_2022_100)>0.005)::int),0) bad_idx,
   coalesce(sum((abs(m.yoy-r.italy_yoy_pct)>0.005)::int),0) bad_yoy,
   coalesce(sum((abs(m.er-r.er_survey_yoy_pct)>0.051)::int),0) bad_er,
   coalesce(sum((abs(m.gap-r.gap_er_minus_italy_pp)>0.061)::int),0) bad_gap
 from mine m join ref r using(q)""").fetchone()
print("сверка кварталов (n, индекс, г/г Италии, ER, разрыв — расхождений):", chk)
gva = con.execute(f"""
 select count(*), coalesce(sum((abs(a."Значение" - b.gva_2023_nominal_meur)>0.05)::int),0)
 from q1 a join terr_ru t on t.terr = a."Территория"
   join read_csv('{root}/outputs/q1_production/gva_manufacturing_2023.csv') b on b.area_code_eurostat = t.geo
   and a."Год"=2023 and a."Показатель"='Добавленная стоимость, текущие цены'""").fetchone()
print("сверка ДС 2023 (n, расхождений):", gva)
assert chk[0] == 12 and chk[1:] == (0, 0, 0, 0) and gva == (11, 0), (
    "расхождение с main — остановка"
)

cols = '"Период"::date as "Период","Год","Квартал","Частота","Территория","Отрасль / сегмент","Тип разреза","Показатель","Значение","Единица","Происхождение значения","Тип значения","Поправка","Источник","Статус данных","Примечание"'
con.execute(
    f'create temp table final as select {cols} from q1 order by "Происхождение значения" desc, "Показатель", "Территория", "Отрасль / сегмент", "Период"'
)
con.execute(f"copy final to '{out}/01_Производство.csv' (header)")
con.execute(f"copy final to '{out}/01_Производство.parquet' (format parquet)")
for r in con.execute(
    'select "Происхождение значения","Частота",count(*),min("Период"),max("Период") from final group by all order by all'
).fetchall():
    print(r)
