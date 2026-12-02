"""Build the pitch deck: docs/ilfa-pitch.pptx, then PDF and PNG previews through LibreOffice.

    python docs/deck/build_deck.py            # pptx + pdf + png
    python docs/deck/build_deck.py --no-render

Design system: dark pixel background in muted blue, margins 0.75 in, three text sizes
(34 pt titles and figures, 18 pt body, 13 pt labels), one idea per slide, no boxes for notes.
Everything that needs explaining goes to the speaker notes. Only Arial is used.
Charts come from docs/deck/make_charts.py, numbers from docs/deck/facts.json.
"""

import json
import random
import re
import subprocess
import sys
from pathlib import Path

import qrcode
from PIL import Image, ImageDraw
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Emu, Inches, Pt

DECK = Path(__file__).resolve().parent
REPO = DECK.parent.parent
ASSETS = DECK / "assets"
CHARTS = ASSETS / "charts"
BUILD = ASSETS / "build"
OUT = REPO / "docs" / "ilfa-pitch.pptx"
FACTS = json.loads((DECK / "facts.json").read_text())

REPO_URL = "https://github.com/Crd5/ilfa-smart-crm"
DEMO_URL = "https://ilfa-smart-crm.streamlit.app/"

TEXT, MUTED, ACCENT, AMBER, LINE, PANEL, COBALT = "F2F4FF", "AEB8DE", "8FA5FF", "F0A93B", "3A4775", "16204A", "2C46B8"
FONT = "Arial"
TITLE, BODY, LABEL = 34, 18, 13
W, H = 13.333, 7.5
X0 = 0.75  # left margin
XW = W - 2 * X0  # content width
TOP = 2.75  # content starts under a two-line title
TEAM = [("Артём", "бэкенд, лид", "artem"), ("Иван", "аналитика", "ivan"), ("Максим", "фронтенд, продукт", "maxim")]


def rgb(hex_):
    return RGBColor.from_string(hex_)


def num(value):
    return f"{value:,}".replace(",", "\u00a0")  # a number never breaks across lines


def glue(text):
    """Keep one- and two-letter words with the next word, as Russian typesetting expects."""
    return re.sub(r"(?<![\w-])([а-яёА-ЯЁA-Za-z]{1,2}) ", "\\1\u00a0", text)


def mln(value):
    return f"{value / 1e6:.1f}".replace(".", ",")


# ---------- assets ----------

def pixel_background(path, glows, seed):
    """A mosaic of 0.28 in squares: dark navy with soft muted-blue light from the given points."""
    random.seed(seed)
    cols, rows, cell = 48, 27, 40
    base, light = (13, 19, 46), (50, 78, 160)
    im = Image.new("RGB", (cols * cell, rows * cell))
    draw = ImageDraw.Draw(im)
    for cx in range(cols):
        for cy in range(rows):
            x, y = (cx + 0.5) / cols, (cy + 0.5) / rows
            k = 0.0
            for gx, gy, radius, strength in glows:
                d = ((x - gx) ** 2 + ((y - gy) * H / W) ** 2) ** 0.5
                k += strength * max(0.0, 1 - d / radius) ** 1.6
            k = round(min(1.0, k) * 7) / 7  # stepped like a pixel gradient
            k = max(0.0, min(1.0, k + random.uniform(-0.04, 0.04)))
            color = tuple(int(b + (l_ - b) * k) for b, l_ in zip(base, light))
            seam = tuple(int(c * 0.88) for c in color)
            draw.rectangle([cx * cell, cy * cell, cx * cell + cell - 1, cy * cell + cell - 1], fill=seam)
            draw.rectangle([cx * cell, cy * cell, cx * cell + cell - 3, cy * cell + cell - 3], fill=color)
    im.save(path, optimize=True)


def round_photo(src, dst, size=640):
    im = Image.open(src).convert("RGB")
    side = min(im.size)
    left, top = (im.width - side) // 2, (im.height - side) // 2
    im = im.crop((left, top, left + side, top + side)).resize((size, size), Image.LANCZOS)
    mask = Image.new("L", (size * 4, size * 4), 0)
    ImageDraw.Draw(mask).ellipse([0, 0, size * 4 - 1, size * 4 - 1], fill=255)
    im.putalpha(mask.resize((size, size), Image.LANCZOS))
    im.save(dst)


def prepare_assets():
    BUILD.mkdir(parents=True, exist_ok=True)
    pixel_background(BUILD / "bg-title.png", [(1.0, 1.0, 0.8, 1.0), (0.8, 0.0, 0.45, 0.4)], 1)
    pixel_background(BUILD / "bg.png", [(1.0, 1.0, 0.6, 0.75), (1.0, 0.0, 0.32, 0.3)], 2)
    for name in ["pointer", "laptop", "cube"]:
        im = Image.open(ASSETS / "gen" / f"{name}_raw.png").convert("RGBA")
        im = im.crop(im.getchannel("A").point(lambda v: 255 if v > 16 else 0).getbbox())
        im.thumbnail((900, 900), Image.LANCZOS)
        im.save(BUILD / f"mascot-{name}.png", optimize=True)
    for name in ["hero", "think", "clipboard", "phone", "wave"]:
        im = Image.open(REPO / "static" / f"mascot-{name}.png").convert("RGBA")
        alpha = im.getchannel("A").point(lambda v: 0 if v < 24 else v)
        im.putalpha(alpha)
        im.crop(alpha.getbbox()).save(BUILD / f"mascot-{name}.png", optimize=True)
    for name, url in [("qr-repo", REPO_URL), ("qr-demo", DEMO_URL)]:
        qr = qrcode.QRCode(border=2, box_size=12, error_correction=qrcode.constants.ERROR_CORRECT_M)
        qr.add_data(url)
        qr.make_image(fill_color="#0D132E", back_color="white").save(BUILD / f"{name}.png")
    for _, _, key in TEAM:
        found = sorted((ASSETS / "team").glob(f"{key}.*"))
        if found:
            round_photo(found[0], BUILD / f"team-{key}.png")


def mascot(name):
    return BUILD / f"mascot-{name}.png"


# ---------- drawing helpers ----------

def textbox(slide, x, y, w, h, paragraphs, size=BODY, color=TEXT, bold=False, align=PP_ALIGN.LEFT,
            anchor=MSO_ANCHOR.TOP, spacing=1.1):
    """paragraphs: str, or list of paragraphs; a paragraph is str or list of (text, {style}) pieces."""
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = box.text_frame
    tf.word_wrap = True
    tf.auto_size = None
    tf.vertical_anchor = anchor
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    for i, para in enumerate([paragraphs] if isinstance(paragraphs, str) else paragraphs):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        p.line_spacing = spacing
        for text, style in [(para, {})] if isinstance(para, str) else para:
            r = p.add_run()
            r.text = glue(text)
            r.font.name = FONT
            r.font.size = Pt(style.get("size", size))
            r.font.bold = style.get("bold", bold)
            r.font.color.rgb = rgb(style.get("color", color))
    return box


def drop_style(shape_):
    """Theme styles add a shadow that LibreOffice draws even with an empty effect list."""
    style = shape_._element.find(qn("p:style"))
    if style is not None:
        shape_._element.remove(style)


def shape(slide, kind, x, y, w, h, fill=None, line=None, radius=0.12):
    s = slide.shapes.add_shape(kind, Inches(x), Inches(y), Inches(w), Inches(h))
    if kind == MSO_SHAPE.ROUNDED_RECTANGLE:
        s.adjustments[0] = min(0.5, radius / min(w, h))
    drop_style(s)
    if fill:
        s.fill.solid()
        s.fill.fore_color.rgb = rgb(fill)
    else:
        s.fill.background()
    if line:
        s.line.color.rgb = rgb(line)
        s.line.width = Pt(1.25)
    else:
        s.line.fill.background()
    return s


def connector(slide, x1, y1, x2, y2, color=LINE, width=1.25, head=False):
    c = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(x1), Inches(y1), Inches(x2), Inches(y2))
    drop_style(c)
    c.line.color.rgb = rgb(color)
    c.line.width = Pt(width)
    if head:
        ln = c.line._get_or_add_ln()
        ln.append(ln.makeelement(qn("a:tailEnd"), {"type": "triangle", "w": "med", "len": "med"}))
    return c


def picture(slide, path, x, y, w=None, h=None, fit=None, align="center", valign="center"):
    """fit=(w, h): keep the aspect ratio inside the box."""
    if fit:
        iw, ih = Image.open(path).size
        k = min(fit[0] / iw, fit[1] / ih)
        w, h = iw * k, ih * k
        x += {"left": 0, "center": (fit[0] - w) / 2, "right": fit[0] - w}[align]
        y += {"top": 0, "center": (fit[1] - h) / 2, "bottom": fit[1] - h}[valign]
    return slide.shapes.add_picture(str(path), Inches(x), Inches(y),
                                    Inches(w) if w else None, Inches(h) if h else None)


def base(prs, title, notes, bg="bg.png", title_w=9.4):
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    slide.shapes.add_picture(str(BUILD / bg), 0, 0, prs.slide_width, prs.slide_height)
    picture(slide, ASSETS / "dsclub-logo.png", X0, 0.45, h=0.42)
    if title:
        textbox(slide, X0, 1.15, title_w, 1.3, title, size=TITLE, bold=True, spacing=1.0)
    slide.notes_slide.notes_text_frame.text = notes.strip()
    return slide


def figure(slide, x, y, w, value, label, value_color=TEXT):
    """A figure with its label under a thin rule."""
    connector(slide, x, y, x + w - 0.3, y)
    textbox(slide, x, y + 0.2, w - 0.3, 0.6, value, size=TITLE, bold=True, color=value_color, spacing=1.0)
    textbox(slide, x, y + 0.85, w - 0.3, 0.8, label, size=LABEL, color=MUTED)


def mascot_right(slide, name, top=2.6, width=2.3):
    picture(slide, mascot(name), W - X0 - width, top, fit=(width, H - 0.45 - top), align="right", valign="bottom")


# ---------- slides ----------

def s01_title(prs):
    s = base(prs, None, bg="bg-title.png", notes="""
Привет, мы команда Ilfa Smart CRM.
Взяли архив стоматологии: 8 652 XLS-карточки визитов за год. Сделали из него базу и рабочий экран администратора: кому позвонить сегодня, почему и каким тоном.
Дальше: данные, архитектура, алгоритм сигналов, 3D-облако и демо.

Вопросы жюри:
- Это реальные данные? Да, архив клиники за октябрь 2025 – сентябрь 2026. Имена пациентов и врачей на экране заменены.
- Почему Streamlit? За хакатон важнее были данные и алгоритм. Тяжёлые запросы кешируются, 3D сделано своим компонентом на three.js.
""")
    textbox(s, X0, 2.5, 7.6, 1.2, "Ilfa Smart CRM", size=60, bold=True, spacing=1.0)
    textbox(s, X0, 3.65, 6.4, 1.0, "Кому из пациентов стоматологии позвонить сегодня и почему", size=24,
            color=MUTED, spacing=1.15)
    textbox(s, X0, 6.55, 6, 0.4, "Артём, Иван, Максим", size=LABEL, color=MUTED)
    picture(s, mascot("hero"), 7.3, 1.1, fit=(5.3, 5.8), align="right", valign="bottom")


def s02_problem(prs):
    sig = FACTS["signals"]
    patients = sum(v["patients"] for v in sig.values())
    money = mln(sum(v["money"] for v in sig.values()))
    s = base(prs, f"Незавершённое лечение теряется в {num(FACTS['visits'])} разрозненных файлах", notes=f"""
Клиника хранит каждый визит отдельным XLS. История одного пациента рассыпана по десяткам файлов.
Больнее всего теряется незавершённое лечение: поставили имплант и не вернулись за коронкой, начали брекеты и пропали.
Мы нашли {patients} таких пациентов, это около {money} млн руб. ожидаемых оплат. Администратору нужен короткий список с причиной звонка.

Вопросы жюри:
- Откуда {money} млн? Сумма ожидаемых оплат по сигналам: сумма из комментария («доплата 60000») или медианная цена следующего этапа.
- Почему не готовая CRM? Готовые CRM не читают свободные комментарии врача и не знают логику этапов лечения.
""")
    rows = [
        ("Визит хранится отдельным XLS", "историю пациента собирают вручную"),
        ("Имплант без коронки никто не видит", "пациент не вернулся, и о нём забыли"),
        ("Звонят без приоритета", "непонятно, кому звонить первым и что сказать"),
    ]
    for i, (head, body) in enumerate(rows):
        y = TOP + 0.15 + i * 1.3
        connector(s, X0, y, X0 + 7.4, y)
        textbox(s, X0, y + 0.22, 7.4, 0.4, head, bold=True)
        textbox(s, X0, y + 0.62, 7.4, 0.4, body, color=MUTED)
    mascot_right(s, "think", top=2.4, width=3.4)


def s03_data(prs):
    f = FACTS
    s = base(prs, f"За год {num(f['patients'])} пациентов принесли клинике {f['revenue'] / 1e6:.0f} млн руб.", notes=f"""
Архив за 12 месяцев, октябрь 2025 – сентябрь 2026: {num(f['visits'])} визитов, {num(f['lines'])} строк услуг из прайса на {f['services']} позиций.
Ортодонтия даёт {f['ortho_share']} % выручки услуг, это самое большое направление.
Импорт прошёл без единой ошибки. Повторный импорт тех же файлов добавляет ноль визитов: дубли отсекаются по SHA-256.

Вопросы жюри:
- Были грязные данные? {num(f['no_lines'])} карточек с суммой, но без строк услуг (предоплата, оплата частями). В выручку визита идут, в выручку услуг нет. ФИО врачей внутри названий услуг убираем при показе.
- Как делили на направления? 10 regex-правил по названию услуги, порядок важен. На «Прочее» приходится 0,6 % выручки.
- Что если файл битый? Шапку каждого файла проверяем, плохой файл попадает в отчёт импорта, а не в базу.
""")
    figs = [
        (num(f["visits"]), "визитов в архиве"),
        (num(f["lines"]), "строк услуг"),
        (f"{f['ortho_share']} %", "выручки даёт ортодонтия"),
        ("0", "ошибок импорта"),
    ]
    for i, (v, lab) in enumerate(figs):
        figure(s, X0 + (i % 2) * 3.6, TOP + 0.15 + (i // 2) * 1.85, 3.6, v, lab)
    mascot_right(s, "laptop", top=2.4, width=4.0)


def s04_architecture(prs):
    s = base(prs, f"{num(FACTS['visits'])} XLS попадают в PostgreSQL без дублей, а оттуда в список звонков",
             title_w=11.6, notes="""
Слева направо. Импорт читает XLS через xlrd, проверяет шапку и считает SHA-256 файла. Хеш и номер карточки уникальны в базе, поэтому повторный импорт ничего не задваивает.
Визит и его строки услуг пишутся одной транзакцией. Деньги в NUMERIC(14,2), читаем как Decimal, без float.
Аналитика и правила на pandas и SQLAlchemy, интерфейс Streamlit, 3D-облако на three.js.
Внизу схема БД. Врач закреплён за строкой услуги, а не за визитом: в одном визите бывает несколько врачей.

Вопросы жюри:
- Что если файл придёт дважды или изменится? Тот же файл отсекается по хешу. Изменённый файл с тем же номером карточки уходит в отчёт как конфликт, база не портится.
- Как масштабировать? Импорт потоковый, по транзакции на файл. Аналитика кешируется в st.cache_data и общая для всех сессий.
- Почему без миграций? Base.metadata.create_all создаёт недостающие таблицы, схема маленькая. Для продакшена добавим Alembic.
""")
    steps = [("XLS", "xlrd"), ("Импорт", "SHA-256"), ("PostgreSQL", "NUMERIC(14,2)"), ("Правила", "pandas, regex"),
             ("Интерфейс", "Streamlit, three.js")]
    bw = 2.0
    gap = (XW - 5 * bw) / 4
    y = TOP + 0.1
    for i, (head, tech) in enumerate(steps):
        x = X0 + i * (bw + gap)
        accent = i in (1, 3)
        shape(s, MSO_SHAPE.ROUNDED_RECTANGLE, x, y, bw, 1.15, fill=COBALT if accent else PANEL,
              line=None if accent else LINE)
        textbox(s, x, y + 0.2, bw, 0.4, head, bold=True, align=PP_ALIGN.CENTER)
        textbox(s, x, y + 0.65, bw, 0.35, tech, size=LABEL, color="D3DAFF" if accent else MUTED, align=PP_ALIGN.CENTER)
        if i < len(steps) - 1:
            connector(s, x + bw + 0.07, y + 0.575, x + bw + gap - 0.07, y + 0.575, color=ACCENT, width=1.6, head=True)
    # Schema in one row; arrows go from a parent table to the table holding its key.
    y2 = TOP + 2.2
    th = 0.62
    tables = {"patients": (X0, 2.0, 0), "visits": (X0 + 2.95, 2.0, 0), "visit_services": (X0 + 5.9, 2.4, 0),
              "services": (X0 + 9.55, 2.28, 0), "doctors": (X0 + 9.55, 2.28, 0.95)}
    for name, (x, w, dy) in tables.items():
        shape(s, MSO_SHAPE.ROUNDED_RECTANGLE, x, y2 + dy, w, th, line=LINE, radius=0.1)
        textbox(s, x, y2 + dy, w, th, name, size=LABEL, bold=True, align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
    mid = y2 + th / 2
    vs_left, vs_right = X0 + 5.9, X0 + 5.9 + 2.4
    connector(s, X0 + 2.0 + 0.07, mid, X0 + 2.95 - 0.07, mid, color=MUTED, head=True)
    connector(s, X0 + 2.95 + 2.0 + 0.07, mid, vs_left - 0.07, mid, color=MUTED, head=True)
    connector(s, X0 + 9.55 - 0.07, mid, vs_right + 0.07, mid, color=MUTED, head=True)
    connector(s, X0 + 9.55 - 0.07, mid + 0.95, vs_right + 0.07, mid + 0.15, color=MUTED, head=True)


def s05_algorithm(prs):
    ex = FACTS["example"]
    sig = FACTS["signals"]
    patients = sum(v["patients"] for v in sig.values())
    s = base(prs, f"Четыре правила нашли {patients} пациентов с незавершённым лечением", title_w=11.6, notes=f"""
Это сердце продукта. Четыре правила проверяются по порядку, срабатывает первое: комментарий «ждём работу» или «доплата», имплант без коронки после него, две и больше коррекции брекетов с паузой больше 75 дней, временная пломба или коронка без постоянной.
Внизу реальный пациент, ID {ex['patient_id']}. Имплант поставлен, потом ещё визиты, а коронки на импланте нет уже {ex['days_without_crown']} дней. Пациент попадает в список «Сегодня» с причиной и ожидаемой суммой.
Правила на regex: врач может прочитать их и поправить сам.

Вопросы жюри:
- Почему не ML? Нет разметки «лечение не завершено». Правила проверяемы и объяснимы врачу и пациенту. ML уместен для приоритета звонков, когда накопятся результаты.
- Как избежать ложных срабатываний? Фиксация реставрации закрывает этап: так закрылись 24 из 75 открытых случаев на архиве. По брекетам сигнал только после двух визитов и паузы больше 75 дней.
- Откуда ожидаемая сумма? Из комментария («доплата 39К», regex) или медианная цена следующего этапа по архиву.
""")
    order = [("Пропущена коррекция брекетов", "пропущена коррекция брекетов"),
             ("Временная пломба или коронка", "временная пломба без постоянной"),
             ("Работа ждёт пациента или доплаты", "работа ждёт доплаты"),
             ("Нет коронки на импланте", "имплант без коронки")]
    for i, (key, label) in enumerate(order):
        figure(s, X0 + i * (XW / 4), TOP, XW / 4 + 0.3 if i == 3 else XW / 4, str(sig[key]["patients"]), label,
               value_color=AMBER if key == "Нет коронки на импланте" else TEXT)
    textbox(s, X0, TOP + 1.75, XW, 0.35, f"Пациент {ex['patient_id']}, правило «имплант без коронки»", size=LABEL,
            color=MUTED)
    picture(s, CHARTS / "patient_timeline.png", X0 - 0.1, TOP + 2.1, fit=(XW + 0.2, 2.15))


def s06_rfm(prs):
    seg = FACTS["segments"]
    s = base(prs, f"{seg['Давно не были']} пациентов не были в клинике полгода и дольше", notes=f"""
Каждый пациент здесь точка: давность, частота визитов, сумма. Классический RFM, но в 3D сразу видно кластеры.
Сегменты: «Давно не были» от 180 дней, «Ценные» сумма от 75-го перцентиля, «Постоянные» от двух визитов, остальные «Разовые». Самый большой сегмент «Давно не были», {seg['Давно не были']} человек: с них начинается кампания возврата.
На сайте облако на three.js: вращается, по клику открывается карточка пациента. На слайде тот же расчёт, отрисованный matplotlib.
Эффект кампании меряем как A/B: 20 % пациентов в контрольной группе, им не звоним.

Вопросы жюри:
- Почему логарифм по осям? Суммы от тысячи до миллиона рублей, в линейной шкале все точки в углу.
- Как устроена контрольная группа? SHA-256 от ID пациента, остаток от деления на 100 меньше 20. Пациент всегда в одной группе, разбиение воспроизводимо.
- Почему порог 180 дней? Для стоматологии это два плановых осмотра. Порог в одной константе.
""")
    picture(s, CHARTS / "rfm3d.png", X0 - 0.25, TOP - 0.4, fit=(7.7, 4.85), align="left")
    figure(s, 8.55, TOP + 0.15, 4.33, "20 %", "пациентов в контрольной группе без звонков: эффект меряем как A/B")
    mascot_right(s, "cube", top=4.55, width=2.4)


def s07_tone(prs):
    t = FACTS["tones"]
    s = base(prs, "Тон сообщения выбирается по истории лечения пациента", notes=f"""
Мы не знаем возраст и семью пациента, зато знаем, что он лечил. Отсюда тон.
Была детская стоматология: пишем родителю, что врач работает с детьми без спешки. Импланты или ортопедия: говорим про гарантию и контрольный визит. Всем остальным спокойное «мы помним о вас».
Из {num(FACTS['offers'])} готовых предложений: {t.get('parent', 0)} в тоне «Родителю», {t.get('reliability', 0)} «Надёжность», {t.get('care', 0)} «Забота».

Вопросы жюри:
- Почему не LLM? Текст должен быть проверяемым и одинаковым для одинаковых случаев. Шаблоны пишет клиника, правило выбора тона одно и видно в коде.
- Можно ли поменять текст? Да, шаблоны в одном словаре, клиника правит их без программиста.
""")
    tones = [("Родителю", t.get("parent", 0), "была детская стоматология",
              "«Врач работает с детьми без спешки и объясняет каждый шаг»"),
             ("Надёжность", t.get("reliability", 0), "импланты или ортопедия",
              "«На выполненные работы действует гарантия клиники»"),
             ("Забота", t.get("care", 0), "все остальные",
              "«Мы помним, что лечение ещё не завершено»")]
    cw, gap = 2.9, 0.3
    for i, (name, count, when, quote) in enumerate(tones):
        x = X0 + i * (cw + gap)
        connector(s, x, TOP + 0.15, x + cw, TOP + 0.15)
        textbox(s, x, TOP + 0.35, cw, 0.6, num(count), size=TITLE, bold=True, spacing=1.0)
        textbox(s, x, TOP + 1.0, cw, 0.4, name, bold=True)
        textbox(s, x, TOP + 1.4, cw, 0.4, when, size=LABEL, color=MUTED)
        textbox(s, x, TOP + 2.0, cw, 1.4, quote, color=MUTED, spacing=1.15)
    mascot_right(s, "phone", top=2.5, width=2.15)


def s08_demo(prs):
    s = base(prs, "Демо: от списка звонков до карточки пациента", title_w=11.6, notes=f"""
(Видео, около 60 секунд.)
Открываем «Сегодня»: список звонков с причиной и суммой. Открываем карточку пациента: история, сигнал, готовый текст в нужном тоне. Ставим результат звонка, он сохраняется в базе.
Дальше «Клиника» с 3D-облаком и «Импорт» с отчётом.
Если видео не запустится, демо живое: {DEMO_URL}

Вопросы жюри:
- Сколько выдерживает облако? Прогоняли 10 параллельных браузерных сессий по всем экранам. Есть зеркало и локальный запуск.
- Где хранится результат звонка? В отдельной таблице PostgreSQL, история видна в карточке пациента.
""")
    vw = 7.9
    vh = vw * 9 / 16
    vx, vy = W - X0 - vw, TOP - 0.25
    shape(s, MSO_SHAPE.ROUNDED_RECTANGLE, vx, vy, vw, vh, fill="0A0F26", line=LINE, radius=0.14)
    shape(s, MSO_SHAPE.OVAL, vx + vw / 2 - 0.5, vy + vh / 2 - 0.5, 1.0, 1.0, fill=COBALT)
    tri = shape(s, MSO_SHAPE.ISOSCELES_TRIANGLE, vx + vw / 2 - 0.17, vy + vh / 2 - 0.25, 0.42, 0.5, fill=TEXT)
    tri.rotation = 90
    picture(s, mascot("pointer"), X0, TOP - 0.1, fit=(3.4, 3.4), align="left", valign="top")
    textbox(s, X0, TOP + 3.65, 3.6, 0.4, DEMO_URL.removeprefix("https://").rstrip("/"), size=LABEL, color=MUTED)


def s09_quality(prs):
    s = base(prs, "KPI, сегменты и рекомендации совпадают с независимым пересчётом из XLS", title_w=10.2, notes="""
Цифрам в продукте можно доверять, и вот почему.
Тесты: 57+ тестов на unittest, интеграционные идут на настоящем PostgreSQL во временных схемах, на синтетических данных.
Сверка: скрипт scripts/verify_analytics_archive.py читает XLS заново, своим кодом считает в SQLite и сравнивает с нашими функциями шесть блоков: KPI, помесячную выручку, сезонность, топ услуг, RFM и рекомендации. Цифры сверили и с ручным расчётом Ивана.
Приватность: врачи на экране «Врач 07», имена пациентов синтетические, исходные файлы вне Git.

Вопросы жюри:
- Почему SQLite в сверке? Независимый путь: другой загрузчик, другая СУБД. Ошибка импорта не повторится в проверке.
- Как маскируете имена? Детерминированно от ID с учётом пола и только при показе. В базе ничего не меняется.
""")
    figs = [("57+", "автотестов, интеграционные на PostgreSQL"),
            ("6", "блоков сверки: KPI, месяцы, сезонность, топ услуг, RFM, рекомендации"),
            ("0", "настоящих имён врачей и пациентов на экране")]
    for i, (v, lab) in enumerate(figs):
        figure(s, X0 + i * 3.1, TOP + 0.15, 3.1, v, lab)
    mascot_right(s, "clipboard", top=2.6, width=2.3)


def s10_custdev(prs):
    s = base(prs, "Живое демо проверили на пользователях", notes="""
(Заполнить после формы.) Сколько ответов и кто они по роли.
Главное: какая доля прошла задания без трудностей, средний SUS, оценка профессиональности.
Одна цитата и что мы поменяли после неё.
Задания: найти сумму на главном экране, первый звонок и причину, отметить «Перезвонить», найти 3D-облако и открыть пациента, собрать аудиторию «Давно не были».

Вопросы жюри:
- Кто отвечал? Разбивка по ролям из формы.
- Что поменяли по итогам? Конкретные правки из ответов.
""")
    figs = [("—", "ответов"), ("—", "заданий без трудностей"), ("—", "SUS из 100"), ("—", "оценка профессиональности")]
    for i, (v, lab) in enumerate(figs):
        figure(s, X0 + i * 2.35, TOP + 0.15, 2.35, v, lab)
    textbox(s, X0, TOP + 2.15, 9.0, 1.4, "«Цитата пользователя»", color=MUTED, spacing=1.15)
    mascot_right(s, "wave", top=2.6, width=2.3)


def s11_next(prs):
    s = base(prs, "Следующий шаг: подключение к МИС клиники вместо выгрузки XLS", title_w=11.6, notes="""
Что дальше: подключить МИС клиники напрямую вместо XLS, отправлять сообщения в мессенджеры с тем же тоном, обучить модель приоритета звонков на накопленных результатах и A/B-группе.
Слева QR на репозиторий и живое демо. Команда: Артём, бэкенд и лид; Иван, аналитика; Максим, фронтенд и продукт.
Спасибо, готовы к вопросам.

Вопросы жюри:
- Что было сложнее всего? Свободные комментарии и названия услуг: regex-правила проверяли на всём архиве.
- Сколько займёт подключение к клинике? Импорт уже принимает папку файлов. Для МИС нужен адаптер, схема БД не меняется.
""")
    for i, (img, cap) in enumerate([("qr-repo.png", "Репозиторий"), ("qr-demo.png", "Демо")]):
        x = X0 + i * 2.55
        picture(s, BUILD / img, x, TOP + 0.05, w=2.1, h=2.1)
        textbox(s, x, TOP + 2.3, 2.1, 0.4, cap, bold=True)
    for i, (name, role, key) in enumerate(TEAM):
        x, y = 6.3 + i * 2.15, TOP + 0.35
        photo = BUILD / f"team-{key}.png"
        if photo.exists():
            picture(s, photo, x, y, w=1.75, h=1.75)
        else:
            shape(s, MSO_SHAPE.OVAL, x, y, 1.75, 1.75, fill=PANEL, line=LINE)
        textbox(s, x, TOP + 2.3, 2.0, 0.4, name, bold=True)
        textbox(s, x, TOP + 2.7, 2.0, 0.4, role, size=LABEL, color=MUTED)


def build():
    prepare_assets()
    prs = Presentation()
    prs.slide_width, prs.slide_height = Emu(int(W * 914400)), Emu(int(H * 914400))
    for make in [s01_title, s02_problem, s03_data, s04_architecture, s05_algorithm, s06_rfm, s07_tone, s08_demo,
                 s09_quality, s10_custdev, s11_next]:
        make(prs)
    prs.save(OUT)
    print("saved", OUT)


def render():
    out_dir = REPO / "docs"
    subprocess.run(["soffice", "--headless", "--convert-to", "pdf", "--outdir", str(out_dir), str(OUT)], check=True,
                   capture_output=True)
    png_dir = DECK / "render"
    png_dir.mkdir(exist_ok=True)
    for old in png_dir.glob("slide-*.png"):
        old.unlink()
    subprocess.run(["pdftoppm", "-png", "-r", "110", str(out_dir / "ilfa-pitch.pdf"), str(png_dir / "slide")], check=True)
    print("rendered", sorted(p.name for p in png_dir.glob("slide-*.png")))


if __name__ == "__main__":
    build()
    if "--no-render" not in sys.argv:
        render()
