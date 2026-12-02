from html import escape

import streamlit as st

from src import ui
from src.economics import in_control_group

day = ui.as_of()
ui.header("Рассылка", "Кому написать, что отправить и сколько это может вернуть.")
ui.companion([
    {"anchor": "campaign-audience", "pose": "wave", "text": "Выберите поводы. 20% подходящих пациентов попадут в контрольную группу и сообщение не получат."},
    {"anchor": "campaign-economy", "pose": "think", "text": "Двигайте ползунок: сравнение групп и выручка пересчитываются сразу."},
    {"anchor": "campaign-messages", "pose": "clipboard", "text": "Перед выгрузкой проверьте тексты и согласия на рассылку."},
], faq=[
    ("Зачем контрольная группа?", "20% аудитории не получают сообщение. Разница в возвратах между группами и есть эффект рассылки."),
    ("Почему прирост 5%?", "Это осторожная оценка для одной рассылки. После первой отправки заменим её фактом по контрольной группе."),
    ("Тон можно выбрать?", "Тон подбираю сам по истории пациента, он виден в тексте и в карточке пациента."),
])

ui.anchor("campaign-audience")
filters_slot = ui.skeleton(230)  # placeholder while a cold cache computes the offers
offers = ui.offers(day)
segments = ui.segments(day).set_index("patient_id")
offers = offers.join(segments[["recency_days", "frequency", "monetary"]], on="patient_id")
counts = offers["rule"].value_counts()

with filters_slot.container(key="card_campaign_filters"):
    ui.panel_head("Аудитория", "повод и давность последнего визита")
    # Pills wrap on a phone, multiselect chips got clipped there.
    reasons, recency = st.columns([2.4, 1], gap="large")
    rules = reasons.pills("Повод", [rule for rule in ui.RULES if counts.get(rule, 0)],
                          default=[rule for rule in ("inactive", "one_visit") if counts.get(rule, 0)],
                          format_func=lambda rule: f"{ui.RULES[rule]} · {counts.get(rule, 0)}", selection_mode="multi")
    min_days = recency.slider("Не приходили хотя бы, дней", 0, 360, 0, step=30)

audience = offers[offers["rule"].isin(rules) & (offers["recency_days"] >= min_days)].copy()
audience["group"] = audience["patient_id"].map(lambda pid: "контроль" if in_control_group(pid) else "сообщение")
test = audience[audience["group"] == "сообщение"]
control = len(audience) - len(test)
average_check = float((audience["monetary"].astype(float) / audience["frequency"]).median()) if len(audience) else 0.0

ui.kpis([
    {"value": ui.number(len(audience)), "label": "подходят под условия"},
    {"value": ui.number(len(test)), "label": "получат сообщение",
     "hint": "80% аудитории. Состав группы постоянный: решает хеш номера пациента."},
    {"value": ui.number(control), "label": "в контрольной группе",
     "hint": "20% не получат сообщение. Через 30 дней сравним доли вернувшихся: разница и есть эффект."},
    {"value": ui.money(average_check), "label": "медианный чек", "hint": "Медиана среднего чека визита у пациентов аудитории."},
])
if audience.empty:
    ui.mascot_status("think", "Подходящих пациентов нет.", "Добавьте повод или сократите период без визитов.")
    st.stop()

ui.anchor("campaign-economy")
@st.fragment
def forecast(test_size: int, control: int, average_check: float) -> None:
    """The uplift slider reruns only the forecast card."""
    with st.container(key="card_campaign_roi"):
        ui.panel_head("Что вернёт рассылка", "прогноз до отправки, факт покажет контрольная группа")
        uplift = st.slider("Ожидаемый прирост возврата, %", 1, 20, 5, key="uplift_pct",
                           help="На сколько процентов больше пациентов вернётся после сообщения, чем без него. "
                                "Осторожная оценка для одной рассылки: 3–8%.") / 100
        extra = test_size * uplift
        revenue = extra * average_check
        biggest = max(test_size, control, 1)
        # Two plain bars, no tooltips: the test group shows the extra returns as a filled part.
        st.html(f"""<div class="groups">
          <div class="lead-sum"><b class="num">+{ui.money(revenue, short=True)}</b>
            <span>дополнительной выручки: вернутся ещё около {extra:.0f}
            {ui.plural(round(extra), "пациента", "пациентов", "пациентов")} из {ui.number(test_size)}</span></div>
          <div class="group">
            <span class="g-name">Получат сообщение</span>
            <div class="g-track" style="--w:{test_size / biggest:.3f}"><i style="--f:{uplift:.3f}"></i></div>
            <span class="g-value num">{ui.number(test_size)} · <b>+{extra:.0f}</b> вернутся</span>
          </div>
          <div class="group control">
            <span class="g-name">Контроль 20%</span>
            <div class="g-track" style="--w:{control / biggest:.3f}"></div>
            <span class="g-value num">{ui.number(control)} · без сообщения</span>
          </div>
          <p class="note">Закрашенная часть: пациенты, которые вернутся благодаря сообщению. Через 30 дней сравните долю
            вернувшихся в двух группах: разница и есть настоящий эффект рассылки.</p>
        </div>""")


forecast(len(test), control, average_check)

ui.anchor("campaign-messages")
with st.container(key="card_campaign_messages"):
    ui.panel_head("Сообщения", "по одному примеру на повод")
    # One example per reason, so the preview shows how the text changes.
    preview = test.sort_values(["priority", "expected_payment"], ascending=False).drop_duplicates(["rule"]).head(6)
    for row in preview.itertuples(index=False):
        st.html(f"""<div class="message-row">
            <div><b>{escape(row.full_name)}</b><br><span class="note">{ui.RULES[row.rule]} · тон: {ui.TONE_LABELS[row.tone].lower()}</span></div>
            <div>{escape(row.message)}</div></div>""")
export = audience[["patient_id", "group", "rule", "tone", "reason", "message"]].assign(
    rule=lambda f: f["rule"].map(ui.RULES), tone=lambda f: f["tone"].map(ui.TONE_LABELS))
st.download_button("Скачать список пациентов (CSV)", export.to_csv(index=False).encode("utf-8-sig"),
                   file_name=f"mailing_{day:%Y%m%d}.csv", mime="text/csv", type="primary", icon=":material/download:")
st.html('<p class="note">Без ФИО и телефонов. Отправляйте только с согласия пациента.</p>')
