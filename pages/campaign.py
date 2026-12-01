import altair as alt
import pandas as pd
import streamlit as st

from src import ui
from src.economics import campaign_roi, in_control_group

day = ui.as_of()
ui.header("Кампания", "Кого позвать, что написать и сколько это принесёт. Эффект проверяется контрольной группой.")

offers = ui.offers(day)
segments = ui.segments(day).set_index("patient_id")
offers = offers.join(segments[["recency_days", "frequency", "monetary"]], on="patient_id")

st.subheader("Аудитория")
f1, f2, f3 = st.columns([1.4, 1, 1])
rules = f1.multiselect("Повод", list(ui.RULES), default=["inactive", "hygiene_only"], format_func=ui.RULES.get)
tones = f2.multiselect("Тон", list(ui.TONE_LABELS), default=list(ui.TONE_LABELS), format_func=ui.TONE_LABELS.get)
min_days = f3.slider("Не приходили хотя бы, дней", 0, 360, 0, step=30)

audience = offers[offers["rule"].isin(rules) & offers["tone"].isin(tones) & (offers["recency_days"] >= min_days)].copy()
audience["group"] = audience["patient_id"].map(lambda pid: "контроль" if in_control_group(pid) else "сообщение")
test = audience[audience["group"] == "сообщение"]
average_check = float((audience["monetary"].astype(float) / audience["frequency"]).median()) if len(audience) else 0.0

st.html(f"""<div class="facts">
    <div><b>{ui.number(len(audience))}</b><span>пациентов подходят под условия</span></div>
    <div><b>{ui.number(len(test))}</b><span>получат сообщение</span></div>
    <div><b>{ui.number(len(audience) - len(test))}</b><span>контрольная группа, без сообщения</span></div>
    <div><b>{ui.money(average_check)}</b><span>медианный чек визита этих пациентов</span></div>
</div>""")
if audience.empty:
    st.info("Под такие условия никто не подходит. Добавьте повод или уменьшите число дней.")
    st.stop()
st.html('<p class="note">Каждый пятый пациент случайно попадает в контрольную группу и сообщение не получает. '
        'Через месяц сравниваем, какая доля вернулась в каждой группе: разница и есть эффект кампании, '
        'а не сезон или случайность. Разбиение постоянное: пациент всегда попадает в одну и ту же группу.</p>')

st.subheader("Экономика")
inputs, result = st.columns([1, 1.3], gap="large")
with inputs:
    uplift = st.slider("На сколько больше пациентов вернётся, чем без сообщения, %", 1.0, 20.0, 5.0, 0.5,
                       help="Консервативная оценка для одной рассылки по «спящим» пациентам: 3–8%.") / 100
    check = st.number_input("Средний чек вернувшегося, ₽", 1000, 200000, int(round(average_check, -2)) or 10000, 500)
    margin = st.slider("Маржа, %", 10, 80, 40, help="Себестоимости в выгрузке нет, поэтому маржа задаётся вручную.") / 100
    cost = st.number_input("Стоимость контакта, ₽", 0, 1000, 30, 5,
                           help="Сообщение в мессенджере или СМС плюс время администратора.")

economy = campaign_roi(len(test), uplift, check, margin, cost)
with result:
    roi = f"{economy['roi']:,.0%}".replace(",", " ") if economy["roi"] is not None else "нет затрат"
    percent = f"{uplift:.1%}".replace(".", ",")
    st.html(f"""
        <div class="lead-number" style="font-size:3.4rem">+{ui.money(economy["revenue"], short=True)}</div>
        <p class="lead-text">дополнительной выручки: вернутся около <b>{economy["returned"]:.0f}</b>
        {ui.plural(round(economy["returned"]), "пациент", "пациента", "пациентов")} из {ui.number(len(test))}.
        Прибыль после затрат <b>{ui.money(economy["profit"])}</b>, ROI <b>{roi}</b>.</p>
        <p class="formula">{ui.number(len(test))} × {percent} × {ui.money(check)} = {ui.money(economy["revenue"])}<br>
        ROI = ({ui.money(economy["revenue"])} × {margin:.0%} − {ui.money(economy["costs"])}) / {ui.money(economy["costs"])}</p>
    """)

    curve = pd.DataFrame([
        {"uplift": u / 2, "profit": campaign_roi(len(test), u / 200, check, margin, cost)["profit"] / 1000}
        for u in range(0, 41)
    ])
    line = alt.Chart(curve).mark_line(color="#3346D3", strokeWidth=2.5).encode(
        x=alt.X("uplift:Q", title="прирост возврата, %"),
        y=alt.Y("profit:Q", title="прибыль, тыс. ₽", axis=alt.Axis(tickCount=4)),
        tooltip=[alt.Tooltip("uplift:Q", title="Прирост, %"), alt.Tooltip("profit:Q", title="Прибыль, тыс. ₽", format=",.0f")],
    )
    zero = alt.Chart(pd.DataFrame({"y": [0]})).mark_rule(color="#3346D3", strokeDash=[4, 4]).encode(y="y:Q")
    now = alt.Chart(pd.DataFrame({"x": [uplift * 100]})).mark_rule(color="#141A2E").encode(x="x:Q")
    st.altair_chart((line + zero + now).properties(height=170), width="stretch")
    breakeven = next((row.uplift for row in curve.itertuples() if row.profit > 0), None)
    if breakeven is not None:
        threshold = f"{breakeven:.1f}".replace(".", ",")
        ui.mascot("wave", f"Кампания окупается, если сообщение вернёт хотя бы {threshold}% пациентов сверх обычного. "
                          f"Проверим по контрольной группе через месяц.", size=96)

st.subheader("Сообщения")
# One example per reason and tone, so the preview shows how the text changes.
preview = test.sort_values(["priority", "expected_payment"], ascending=False).drop_duplicates(["rule", "tone"]).head(6)
for row in preview.itertuples(index=False):
    st.html(f"""<div style="display:grid;grid-template-columns:15rem 1fr;gap:1.2rem;padding:.8rem 0;border-bottom:1px solid #E3E8F2">
        <div><b>{row.full_name}</b><br><span class="note">{ui.RULES[row.rule]} · {ui.TONE_LABELS[row.tone].lower()}</span></div>
        <div>{row.message}</div></div>""")
export = audience[["patient_id", "group", "rule", "tone", "reason", "message"]].assign(
    rule=lambda f: f["rule"].map(ui.RULES), tone=lambda f: f["tone"].map(ui.TONE_LABELS))
st.download_button("Скачать кампанию (CSV, без ФИО и телефонов)", export.to_csv(index=False).encode("utf-8-sig"),
                   file_name=f"campaign_{day:%Y%m%d}.csv", mime="text/csv", type="primary")
st.html('<p class="note">Рассылка уходит только пациентам с согласием на сообщения. Медицинские поводы перед '
        'отправкой проверяет врач. Сервис сообщения не отправляет: файл загружается в мессенджер или СМС-сервис клиники.</p>')
