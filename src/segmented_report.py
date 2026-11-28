"""Create a local, filterable dashboard from aggregate segment results."""

import json
from pathlib import Path

import pandas as pd


def write_dashboard(path: Path, summary: dict, policy: pd.DataFrame) -> None:
    rows = policy[[
        "segment_id", "name", "clients", "rate_pct", "nominal_cost",
        "incremental_turnover", "incremental_margin", "expected_payout",
    ]]
    data = json.dumps({**summary, "policy": json.loads(rows.to_json(orient="records"))}, ensure_ascii=False)
    path.write_text(PAGE.replace("/*DATA*/{}", data.replace("<", "\\u003c")), encoding="utf-8")


PAGE = """<!doctype html>
<html lang="ru">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Кэшбэк по сегментам</title>
<style>
:root { --yellow:#ffdd2d; --ink:#1a1a1a; --muted:#505761; --border:#e1e4e8; --canvas:#f6f7f8; --surface:#fff }
* { box-sizing:border-box }
body { margin:0; background:var(--canvas); color:var(--ink); font:16px/1.5 system-ui,sans-serif }
main { max-width:1200px; margin:auto; padding:44px 24px 64px }
h1 { margin:8px 0; font-size:clamp(2.6rem,7vw,5rem); line-height:1.05; letter-spacing:-.06em }
h2 { margin:0 0 16px; font-size:1.4rem }
p { margin:.45rem 0; max-width:76ch }
header { margin-bottom:23px }
.status { display:inline-block; background:var(--yellow); border-radius:100px; padding:4px 12px; font-size:.875rem; font-weight:600 }
.metrics { display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:12px; margin:16px 0 }
.context-metrics { grid-template-columns:repeat(2,minmax(0,1fr)); background:var(--canvas); border-radius:12px; padding:0 10px; }
.metric,section { background:var(--surface); border:1px solid var(--border); border-radius:16px; padding:20px }
.metric span { color:var(--muted); display:block }
.metric strong { font-size:clamp(1.3rem,2.6vw,2.2rem); line-height:1.25; white-space:nowrap }
.metric--profit { background:var(--yellow); border-color:var(--yellow) }
.metric--profit span { color:var(--ink); font-weight:600 }
.context-metrics .metric { background:transparent; border:0; padding:12px }
.context-metrics .metric strong { font-size:1.25rem }
section { margin-top:14px }
.filters { display:flex; align-items:end; flex-wrap:wrap; gap:12px; margin:0 0 16px }
label { display:grid; gap:4px; font-size:.9rem; min-width:180px }
select { font:inherit; color:inherit; min-height:42px; padding:5px 8px; border:1px solid #8c939c; background:var(--surface); border-radius:8px }
select:focus-visible { outline:2px solid var(--ink); outline-offset:2px }
.scroll { overflow-x:auto }
table { width:100%; border-collapse:collapse; font-variant-numeric:tabular-nums }
th,td { padding:12px 10px; text-align:left; border-bottom:1px solid var(--border); white-space:nowrap }
th { background:var(--canvas); color:var(--ink); font-weight:600; font-size:.88rem }
.hint { color:var(--muted); font-size:.95rem }
@media (max-width:770px) { main{ padding:28px 15px } .metric,section{ padding:14px } }
@media (max-width:680px) { #metrics{ grid-template-columns:1fr } }
@media (max-width:380px) { .context-metrics{ grid-template-columns:1fr } }
</style>
</head>
<body><main>
<header>
<span class="status">Официальный валидатор пройден</span>
<h1>Кэшбэк по сегментам</h1>
<p>Октябрь–декабрь 2025 года. Цель — максимальная прибыль после выплаты кэшбэка. В каждом сегменте можно выбрать до трёх категорий.</p>
</header>
<section aria-labelledby="portfolio">
<h2 id="portfolio">Предложения</h2>
<div class="filters">
<label>Сегмент<select id="segment"><option value="">Все сегменты</option></select></label>
<label>Категория<select id="category"><option value="">Все категории</option></select></label>
<p id="filter-status" class="hint" role="status"></p>
</div>
<p class="hint">Прибыль = дополнительный доход банка − ожидаемая выплата кэшбэка.</p>
<div class="metrics" id="metrics"></div>
<div class="metrics context-metrics" id="context-metrics"></div>
<p class="hint">Номинальную стоимость считаем по покупкам 2024 года. Она расходует лимит <strong id="budget"></strong> по правилам валидатора. Ожидаемая выплата учитывает прогнозный объём покупок. Поправка к номиналу составляет <strong id="extra-cashback"></strong>.</p>
<div class="scroll"><table><thead><tr>
<th>Сегмент</th><th>Категория</th><th>Клиенты</th><th>Ставка</th><th>Номинальная стоимость</th>
<th>Прирост оборота</th><th>Доход банка</th><th>Ожидаемая выплата</th>
</tr></thead><tbody id="policy"></tbody></table></div>
<p class="hint">Общие суммы дохода и выплаты считаем до округления отдельных строк.</p>
</section>
<section aria-labelledby="profiles">
<h2 id="profiles">Профили сегментов</h2>
<div class="scroll"><table><thead><tr>
<th>Сегмент</th><th>Клиенты</th><th>Средние траты за год</th><th>Активных месяцев</th><th>Ведущая категория</th>
</tr></thead><tbody id="profiles-body"></tbody></table></div>
</section>
<section>
<h2>Сравнение сценариев</h2>
<p class="hint">Оценка кейса в последней колонке использует вес <span id="case-weight"></span> для всех вариантов. Контрольная группа не подтверждена.</p>
<div class="scroll"><table><thead><tr>
<th>Цель подбора</th><th>Предложения</th><th>Номинальная стоимость</th><th>Прирост оборота</th>
<th>Доход банка</th><th>Выплата</th><th>После выплат</th>
<th>Оценка по формуле кейса</th></tr></thead><tbody id="scenarios"></tbody></table></div>
</section>
</main>
<script>
const data = /*DATA*/{};
const el = (id) => document.getElementById(id);
const integer = new Intl.NumberFormat("ru-RU", {maximumFractionDigits: 0});
const decimal = new Intl.NumberFormat("ru-RU", {maximumFractionDigits: 1});
const currency = new Intl.NumberFormat("ru-RU", {style:"currency", currency:"RUB"});
const count = (value) => integer.format(value);
const money = (value) => currency.format(value);
const sum = (rows, field) => rows.reduce((total, row) => total + row[field], 0);
// Match the displayed arithmetic when each amount is rounded to kopecks.
const displayedKopecks = (amount) => {
  const parts = currency.formatToParts(amount);
  const digits = parts.filter(({type}) => type === "integer" || type === "fraction")
    .map(({value}) => value).join("");
  return (parts.some(({type}) => type === "minusSign") ? -1 : 1) * Number(digits);
};
const displayedDifference = (left, right) => (displayedKopecks(left) - displayedKopecks(right)) / 100;
const addOptions = (id, values) => {
  for (const value of values) el(id).add(new Option(value, value));
};
const setRows = (id, rows, columns) => {
  const body = el(id);
  body.replaceChildren();
  if (rows.length === 0) {
    const cell = body.insertRow().insertCell();
    cell.colSpan = columns;
    cell.textContent = "Нет предложений для выбранных фильтров";
  }
  for (const values of rows) {
    const row = body.insertRow();
    for (const value of values) row.insertCell().textContent = value;
  }
};
const setMetrics = (id, values) => {
  el(id).replaceChildren(...values.map(([label, value, highlighted]) => {
    const card = document.createElement("div");
    card.className = highlighted ? "metric metric--profit" : "metric";
    const text = document.createElement("span");
    const number = document.createElement("strong");
    text.textContent = label;
    number.textContent = value;
    card.append(text, number);
    return card;
  }));
};
const render = () => {
  const segment = el("segment").value;
  const category = el("category").value;
  const rows = data.policy.filter((row) =>
    (!segment || row.segment_id === segment) && (!category || row.name === category)
  );
  const reached = new Map(rows.map((row) => [row.segment_id, row.clients]));
  const nominal = sum(rows, "nominal_cost");
  const income = sum(rows, "incremental_margin");
  const payout = sum(rows, "expected_payout");
  setMetrics("metrics", [
    ["Дополнительный доход банка", money(income)],
    ["Ожидаемая выплата кэшбэка", money(payout)],
    ["Прибыль по сценарию", money(displayedDifference(income, payout)), true],
  ]);
  setMetrics("context-metrics", [
    ["Номинальная стоимость для лимита", money(nominal)],
    ["Клиенты с предложением", count([...reached.values()].reduce((a, b) => a + b, 0))],
  ]);
  el("extra-cashback").textContent = money(displayedDifference(payout, nominal));
  el("filter-status").textContent = "Предложения клиентам: " + count(sum(rows, "clients"));
  setRows("policy", rows.map((row) =>
    [row.segment_id, row.name, count(row.clients), row.rate_pct + "%", money(row.nominal_cost),
     money(row.incremental_turnover), money(row.incremental_margin), money(row.expected_payout)]
  ), 8);
  setRows("profiles-body", data.segments.filter((row) => !segment || row.segment_id === segment)
    .map((row) => [row.segment_id, count(row.clients), count(row.mean_annual_spend) + " ₽",
                   decimal.format(row.mean_active_months), row.top_category || "—"]), 5);
};
addOptions("segment", data.segments.map((row) => row.segment_id));
addOptions("category", [...new Set(data.policy.map((row) => row.name))].sort((a, b) => a.localeCompare(b, "ru")));
el("budget").textContent = money(data.budget);
el("case-weight").textContent = decimal.format(data.case_score_weight);
for (const id of ["segment", "category"]) el(id).addEventListener("change", render);
setRows("scenarios", data.scenarios.map((row) =>
  [row.name, count(row.offers), money(row.nominal_cost), money(row.incremental_turnover),
   money(row.incremental_margin), money(row.expected_payout),
   money(displayedDifference(row.incremental_margin, row.expected_payout)), money(row.case_score)]
), 8);
render();
</script>
</body></html>
"""
