"""Render an aggregate portfolio report without client identifiers."""

from html import escape
from pathlib import Path


def write_report(path: Path, summary: dict, category_counts: list, *, demo: bool) -> None:
    def number(value, decimals=0):
        return f"{value:,.{decimals}f}".replace(",", "\u202f").replace(".", ",")

    coverage = 100 * summary["clients"] / max(summary["total_clients"], 1)
    usage = 100 * summary["cost"] / summary["budget"] if summary["budget"] else 0
    status = "Синтетические данные" if demo else "Официальный валидатор пройден"
    biggest = max((count for _, count in category_counts), default=1)
    bars = "\n".join(
        f'<div class="bar"><span>{escape(name)}</span><b>{number(count)}</b>'
        f'<progress value="{count}" max="{biggest}" aria-label="{escape(name)}"></progress></div>'
        for name, count in category_counts[:6]
    ) or "<p>В портфеле пока нет предложений.</p>"
    path.write_text(f"""<!doctype html>
<html lang="ru">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Портфель кэшбэка</title>
  <style>
    * {{ box-sizing: border-box; }}
    body {{ margin: 0; font: 16px/1.5 system-ui, sans-serif; color: #192b27; background: #f5f4ed; }}
    main {{ max-width: 1100px; margin: auto; padding: 48px 24px; }}
    header {{ margin-bottom: 28px; }}
    h1 {{ font-size: clamp(2.4rem, 7vw, 4.8rem); line-height: 1.02; letter-spacing: -.055em; margin: 12px 0; }}
    h2 {{ margin: 0 0 18px; font-size: 1.35rem; }}
    p {{ margin: 0 0 10px; }}
    .status {{ display: inline-block; border: 1px solid #527368; border-radius: 20px; padding: 4px 12px; }}
    .metrics, .details {{ display: grid; gap: 14px; }}
    .metrics {{ grid-template-columns: repeat(3, minmax(0, 1fr)); margin-bottom: 14px; }}
    .details {{ grid-template-columns: 1.15fr 1fr; }}
    section, .metric {{ background: #fffefa; border: 1px solid #d5ddd1; padding: 22px; border-radius: 16px; }}
    .metric strong {{ display: block; font-size: clamp(1.65rem, 4vw, 2.7rem); line-height: 1.35; letter-spacing: -.04em; }}
    .metric span, .muted {{ color: #46645a; }}
    .bar {{ display: grid; grid-template-columns: 1fr auto; gap: 3px 12px; margin-bottom: 11px; }}
    progress {{ width: 100%; height: 10px; grid-column: 1/-1; accent-color: #27785f; }}
    ol {{ margin: 0 0 16px; padding-left: 21px; }}
    li {{ margin-bottom: 9px; }}
    footer {{ margin-top: 18px; }}
    @media (max-width: 780px) {{ main {{ padding: 30px 16px; }} .metrics, .details {{ grid-template-columns: 1fr; }} }}
  </style>
</head>
<body>
<main>
  <header>
    <span class="status">{status}</span>
    <h1>Портфель кэшбэка</h1>
    <p>Октябрь — декабрь 2025 · фиксированная ставка 1%</p>
  </header>
  <div class="metrics">
    <div class="metric"><span>Предложения</span><strong>{number(summary['offers'])}</strong><span>{number(summary['categories'])} категорий</span></div>
    <div class="metric"><span>Клиенты с предложением</span><strong>{number(summary['clients'])}</strong><span>{number(coverage, 1)}% из {number(summary['total_clients'])} клиентов</span></div>
    <div class="metric"><span>Номинальная стоимость</span><strong>{number(summary['cost'], 2)} ₽</strong><span>{number(usage, 2)}% от бюджета {number(summary['budget'], 2)} ₽</span></div>
  </div>
  <div class="details">
    <section><h2>Категории с наибольшим числом предложений</h2>{bars}</section>
    <section>
      <h2>Как выбирается категория</h2>
      <ol>
        <li>Суммируем покупки 2024 года по клиенту и разрешённой категории.</li>
        <li>Ранжируем пары по покупкам и доходности категории для банка.</li>
        <li>Сначала рассматриваем лучшее предложение для каждого клиента. Соблюдаем бюджет и лимит категорий.</li>
      </ol>
      <p><strong>Условный пример.</strong> При покупках на 120 000 ₽ за год кэшбэк 1% стоит 300 ₽ за три месяца.</p>
    </section>
  </div>
  <footer class="muted">Отчёт показывает охват и номинальную стоимость. Эффект кэшбэка на оборот здесь не оценивался.</footer>
</main>
</body>
</html>
""", encoding="utf-8")
