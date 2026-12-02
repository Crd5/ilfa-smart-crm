from html import escape

import streamlit as st

from src import ui

ui.header("О проекте", "Что умеет сервис, откуда данные и как он устроен.")

period = ui.archive_range()
if period:
    first, last = period
    kpis = ui.dashboard(first, last)["kpis"]
    months = (last.year - first.year) * 12 + last.month - first.month + 1
    ui.kpis([
        {"value": ui.number(kpis["visit_count"]), "label": "XLS-карточек визитов в базе",
         "hint": "Каждая карточка из медицинской системы клиники стала визитом со строками услуг."},
        {"value": ui.number(kpis["patient_count"]), "label": "пациентов",
         "hint": "Пациенты объединены по фамилии и имени, имена в интерфейсе изменены."},
        {"value": ui.money(kpis["revenue"], short=True), "label": "выручка в архиве"},
        {"value": f"{months} мес.", "label": f"архив {first:%m.%Y}–{last:%m.%Y}"},
    ])

FEATURES = [
    ("views/clinic.py", "Сегменты и экономика клиники",
     "RFM-сегменты (дорогое лечение, регулярные, пришли один раз, давно не были), LTV по первому направлению, "
     "сезонность, самые прибыльные направления и удержание по когортам."),
    ("views/today.py", "Незавершённое лечение",
     "Сигналы из комментариев врачей: временная коронка, открытый этап, доплата. Список звонков сортируется по сумме."),
    ("views/patient.py", "Пациент в лицо",
     "История визитов, услуги и врачи, повод для контакта и готовый текст звонка с ответами по правилам."),
    ("views/campaign.py", "Предложения как забота",
     "Повод и тон подбираются по истории: после импланта напоминание о гигиене, родителю акцент на безболезненности, "
     "после ортопедии на гарантиях. 20% аудитории остаются контрольной группой, чтобы измерить эффект."),
    ("views/import_report.py", "Импорт без дублей",
     "Новая выгрузка загружается повторно без задвоения, битые файлы попадают в отчёт и не мешают остальным."),
]
screens = ui.ROLES[ui.role()][2]
with st.container(key="card_about_features"):
    ui.panel_head("Что умеет", "по задачам кейса")
    for path, title, text in FEATURES:
        with st.container(key=f"about_{path.split('/')[-1][:-3]}"):
            st.html(f'<div class="feature"><b>{escape(title)}</b><p>{escape(text)}</p></div>')
            if path in screens:
                st.page_link(path, label=f"Открыть «{ui.PAGES[path][0]}»", icon=ui.PAGES[path][1])

STEPS = [
    ("Выгрузки XLS из МИС", "8 652 карточки визитов"),
    ("Импорт и очистка", "дубли, битые файлы, справочник услуг"),
    ("База PostgreSQL", "визиты, услуги, врачи, звонки"),
    ("Аналитика", "KPI, RFM, когорты, LTV"),
    ("Правила персонализации", "повод, тон, ожидаемая сумма"),
    ("Экономика", "контрольная группа 20%"),
    ("Интерфейс", "Streamlit, 3D на three.js"),
]
with st.container(key="card_about_flow"):
    ui.panel_head("Как устроено", "путь данных от карточки до звонка")
    st.html('<ol class="flow">' + "".join(f"<li><b>{escape(name)}</b><span>{escape(detail)}</span></li>"
                                          for name, detail in STEPS) + "</ol>")
    st.html('<p class="note"><b>Стек:</b> Python 3.13, Streamlit 1.68, PostgreSQL 17, SQLAlchemy, pandas, Altair, '
            'three.js. Автотесты на синтетических данных проверяют импорт, аналитику, правила и все экраны. '
            'Сообщения собираются по правилам, без нейросети: каждое можно объяснить.</p>')

with st.container(key="card_about_team"):
    ui.panel_head("Команда", "хакатон REU DS Club, кейс «Ильфа»")
    st.html('<p class="team">Артём Басянцан · Иван Мирошкин · Максим Чибисов</p>'
            '<p class="note">Имена пациентов и врачей в демо изменены, комментарии врачей скрыты.</p>')
