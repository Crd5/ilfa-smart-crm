import altair as alt
import pandas as pd
import streamlit as st

from src import ui
from src.economics import campaign_roi, in_control_group

day = ui.as_of()
ui.header("Кампания", "Аудитория, сообщения и прогноз окупаемости.")
ui.companion([
    {"anchor": "campaign-audience", "pose": "wave", "text": "Выберите повод и тон. Контрольная группа не получит сообщение."},
    {"anchor": "campaign-economy", "pose": "think", "text": "Измените чек или маржу и посмотрите, при каком возврате кампания окупится."},
    {"anchor": "campaign-messages", "pose": "clipboard", "text": "Перед выгрузкой проверьте тексты и согласия на рассылку."},
], faq=[
    ("Зачем контрольная группа?", "20% аудитории не получают сообщение. Разница в возвратах между группами и есть эффект кампании."),
    ("Как считается ROI?", "(вернувшиеся × средний чек × маржа − затраты) / затраты. Все параметры можно менять ползунками."),
    ("Почему конверсия 5%?", "Это осторожная оценка для возврата спящих. После первой рассылки заменим её фактом по контрольной группе."),
])

offers = ui.offers(day)
segments = ui.segments(day).set_index("patient_id")
offers = offers.join(segments[["recency_days", "frequency", "monetary"]], on="patient_id")

ui.anchor("campaign-audience")
with st.container(key="card_campaign_filters"):
    ui.panel_head("Аудитория", "повод, тон и давность визита")
    # Pills wrap on a phone, multiselect chips got clipped there.
    f1, f2, f3 = st.columns([1.6, 1, 1], gap="medium")
    rules = f1.pills("Повод", list(ui.RULES), default=["inactive", "hygiene_only"], format_func=ui.RULES.get,
                     selection_mode="multi")
    tones = f2.pills("Тон", list(ui.TONE_LABELS), default=list(ui.TONE_LABELS), format_func=ui.TONE_LABELS.get,
                     selection_mode="multi")
    min_days = f3.slider("Не приходили хотя бы, дней", 0, 360, 0, step=30)

audience = offers[offers["rule"].isin(rules) & offers["tone"].isin(tones) & (offers["recency_days"] >= min_days)].copy()
audience["group"] = audience["patient_id"].map(lambda pid: "контроль" if in_control_group(pid) else "сообщение")
test = audience[audience["group"] == "сообщение"]
average_check = float((audience["monetary"].astype(float) / audience["frequency"]).median()) if len(audience) else 0.0

ui.kpis([
    {"value": ui.number(len(audience)), "label": "подходят под условия"},
    {"value": ui.number(len(test)), "label": "получат сообщение",
     "hint": "80% аудитории. Состав группы постоянный: решает хеш номера пациента."},
    {"value": ui.number(len(audience) - len(test)), "label": "в контрольной группе",
     "hint": "20% не получат сообщение. Через 30 дней сравним доли вернувшихся: разница и есть эффект."},
    {"value": ui.money(average_check), "label": "медианный чек", "hint": "Медиана среднего чека визита у пациентов аудитории."},
])
if audience.empty:
    ui.mascot_status("think", "Подходящих пациентов нет.", "Добавьте повод или сократите период без визитов.")
    st.stop()

ui.anchor("campaign-economy")
with st.container(key="card_campaign_roi"):
    ui.panel_head("Экономика", "меняйте допущения, прогноз пересчитывается сразу")
    # A click on the profit chart moves the forecast: apply the clicked point once, before the slider is drawn.
    clicked = (st.session_state.get("roi_curve") or {}).get("selection", {}).get("set") or []
    if clicked and clicked[0].get("uplift") != st.session_state.get("roi_applied"):
        st.session_state["roi_applied"] = clicked[0]["uplift"]
        st.session_state["uplift_pct"] = min(20.0, max(1.0, float(clicked[0]["uplift"])))
    pair_one, pair_two = st.columns(2, gap="medium")
    a1, a2 = pair_one.columns(2, gap="medium")
    a3, a4 = pair_two.columns(2, gap="medium")
    uplift = a1.slider("Прирост возврата, %", 1.0, 20.0, 5.0, 0.5, format="%.1f", key="uplift_pct",
                       help="На сколько больше пациентов вернётся, чем без сообщения. Осторожная оценка для одной рассылки: от 3 до 8%.") / 100
    check = a2.number_input("Чек вернувшегося, ₽", 1000, 200000, min(200000, max(1000, int(round(average_check, -2)))), 500,
                            help="По умолчанию медианный чек аудитории.")
    margin = a3.slider("Маржа, %", 10, 80, 40, help="Себестоимости в выгрузке нет, поэтому маржа задаётся вручную.") / 100
    cost = a4.number_input("Цена контакта, ₽", 0, 1000, 30, 5,
                           help="Сообщение в мессенджере или СМС плюс время администратора.")

    economy = campaign_roi(len(test), uplift, check, margin, cost)
    roi = f"{economy['roi']:,.0%}".replace(",", " ") if economy["roi"] is not None else "нет затрат"
    percent = f"{uplift:.1%}".replace(".", ",")
    summary, chart = st.columns([1, 1.15], gap="large", vertical_alignment="center")
    summary.html(f"""<div class="roi">
        <div class="lead">+{ui.money(economy["revenue"], short=True)}</div>
        <p class="lead-text">дополнительной выручки: вернутся около <b>{economy["returned"]:.0f}</b>
        {ui.plural(round(economy["returned"]), "пациент", "пациента", "пациентов")} из {ui.number(len(test))}.</p>
        <div class="pairs"><div><b>{ui.money(economy["profit"])}</b><span>прибыль после затрат</span></div>
        <div><b>{roi}</b><span>ROI</span></div></div>
        <p class="formula">{ui.number(len(test))} × {percent} × {ui.money(check)} = {ui.money(economy["revenue"])}<br>
        ROI = ({ui.money(economy["revenue"])} × {margin:.0%} − {ui.money(economy["costs"])}) / {ui.money(economy["costs"])}</p>
    </div>""")

    curve = pd.DataFrame([
        {"uplift": u / 2, "profit": campaign_roi(len(test), u / 200, check, margin, cost)["profit"] / 1000}
        for u in range(0, 41)
    ])
    pick = alt.selection_point(name="set", on="click", nearest=True, fields=["uplift"], empty=False)
    near = alt.selection_point(name="near", on="pointermove", nearest=True, fields=["uplift"], empty=False, clear="pointerout")
    base = alt.Chart(curve).encode(
        x=alt.X("uplift:Q", title="прирост возврата, %"),
        y=alt.Y("profit:Q", title="прибыль, тыс. ₽", axis=alt.Axis(tickCount=4)),
    )
    line = (base.mark_line(color="#3346D3", strokeWidth=2.5)
            + base.mark_point(size=90, filled=True, color="#3346D3", cursor="pointer").encode(
                opacity=alt.condition(near, alt.value(1), alt.value(0)),
                tooltip=[alt.Tooltip("uplift:Q", title="Прирост, %"), alt.Tooltip("profit:Q", title="Прибыль, тыс. ₽", format=",.0f")],
            ).add_params(pick, near))
    zero = alt.Chart(pd.DataFrame({"y": [0]})).mark_rule(color="#9AA3B5", strokeDash=[4, 4]).encode(y="y:Q")
    now = alt.Chart(pd.DataFrame({"x": [uplift * 100]})).mark_rule(color="#EF6461", strokeWidth=2).encode(x="x:Q")
    with chart:
        st.altair_chart((line + zero + now).properties(height=240), width="stretch", on_select="rerun", key="roi_curve")
        breakeven = next((row.uplift for row in curve.itertuples() if row.profit > 0), None)
        if breakeven is not None:
            threshold = f"{breakeven:.1f}".replace(".", ",")
            st.html(f'<p class="note">Красная линия: ваш прогноз. Нажмите на график, чтобы передвинуть её. Окупается от {threshold}%.</p>')

ui.anchor("campaign-messages")
with st.container(key="card_campaign_messages"):
    ui.panel_head("Сообщения", "по одному примеру на повод и тон")
    # One example per reason and tone, so the preview shows how the text changes.
    preview = test.sort_values(["priority", "expected_payment"], ascending=False).drop_duplicates(["rule", "tone"]).head(6)
    for row in preview.itertuples(index=False):
        st.html(f"""<div class="message-row">
            <div><b>{row.full_name}</b><br><span class="note">{ui.RULES[row.rule]} · {ui.TONE_LABELS[row.tone].lower()}</span></div>
            <div>{row.message}</div></div>""")
export = audience[["patient_id", "group", "rule", "tone", "reason", "message"]].assign(
    rule=lambda f: f["rule"].map(ui.RULES), tone=lambda f: f["tone"].map(ui.TONE_LABELS))
st.download_button("Скачать кампанию (CSV, без ФИО и телефонов)", export.to_csv(index=False).encode("utf-8-sig"),
                   file_name=f"campaign_{day:%Y%m%d}.csv", mime="text/csv", type="primary")
st.html('<p class="note">Получите согласие пациента и подтвердите медицинский повод у врача. Отправка в сервисе клиники.</p>')
