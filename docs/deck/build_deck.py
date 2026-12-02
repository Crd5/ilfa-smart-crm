"""Build the pitch deck: docs/ilfa-pitch.pptx, then PDF and PNG previews through LibreOffice.

    python docs/deck/build_deck.py            # pptx + pdf + png
    python docs/deck/build_deck.py --no-render

Charts come from docs/deck/make_charts.py (real data from the local database),
numbers from docs/deck/facts.json. Only Arial is used, so the PDF looks the same everywhere.
"""

import json
import subprocess
import sys
from pathlib import Path

import qrcode
from PIL import Image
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

BG, CARD, INK, MUTED, LINE = "F6F7FB", "FFFFFF", "141A33", "5B6178", "E1E4EE"
COBALT, PALE, AMBER = "3346D3", "E7EAFB", "D98A1C"
FONT = "Arial"
W, H = 13.333, 7.5
TOTAL = 11


def rgb(hex_):
    return RGBColor.from_string(hex_)


def num(value):
    return f"{value:,}".replace(",", " ")


def mln(value):
    return f"{value / 1e6:.1f}".replace(".", ",")


# ---------- assets ----------

def prepare_assets():
    BUILD.mkdir(parents=True, exist_ok=True)
    logo = Image.open(ASSETS / "dsclub-logo-src.png").convert("RGBA")
    px = logo.load()
    for x in range(logo.width):
        for y in range(logo.height):
            r, g, b, a = px[x, y]
            if a and min(r, g, b) > 200:  # white lettering -> ink, the orange mark stays
                px[x, y] = (0x14, 0x1A, 0x33, a)
    logo.save(BUILD / "dsclub-logo.png")
    for name in ["pointer", "laptop", "cube"]:
        raw = ASSETS / "gen" / f"{name}_raw.png"
        if raw.exists():
            im = Image.open(raw).convert("RGBA")
            im = im.crop(im.getchannel("A").point(lambda v: 255 if v > 16 else 0).getbbox())
            im.thumbnail((900, 900), Image.LANCZOS)
            im.save(BUILD / f"mascot-{name}.png", optimize=True)
    for name in ["hero", "think", "clipboard", "phone", "wave"]:
        im = Image.open(REPO / "static" / f"mascot-{name}.png").convert("RGBA")
        alpha = im.getchannel("A").point(lambda v: 0 if v < 24 else v)
        im.putalpha(alpha)
        im.crop(alpha.getbbox()).save(BUILD / f"mascot-{name}.png", optimize=True)
    for name, url in [("qr-repo", REPO_URL), ("qr-demo", DEMO_URL)]:
        qr = qrcode.QRCode(border=1, box_size=12, error_correction=qrcode.constants.ERROR_CORRECT_M)
        qr.add_data(url)
        qr.make_image(fill_color="#141A33", back_color="white").save(BUILD / f"{name}.png")


def mascot(name):
    built = BUILD / f"mascot-{name}.png"
    return built if built.exists() else REPO / "static" / f"mascot-{name}.png"


# ---------- drawing helpers ----------

def textbox(slide, x, y, w, h, runs, size=14, color=INK, bold=False, align=PP_ALIGN.LEFT,
            anchor=MSO_ANCHOR.TOP, spacing=1.08, after=0):
    """runs: str, or list of paragraphs; a paragraph is str or list of (text, {style}) pieces."""
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = box.text_frame
    tf.word_wrap = True
    tf.auto_size = None
    tf.vertical_anchor = anchor
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    paragraphs = [runs] if isinstance(runs, str) else runs
    for i, para in enumerate(paragraphs):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        p.line_spacing = spacing
        p.space_after = Pt(after)
        pieces = [(para, {})] if isinstance(para, str) else para
        for text, style in pieces:
            r = p.add_run()
            r.text = text
            f = r.font
            f.name = FONT
            f.size = Pt(style.get("size", size))
            f.bold = style.get("bold", bold)
            f.color.rgb = rgb(style.get("color", color))
    return box


def drop_style(shape):
    """Theme styles add a shadow that LibreOffice draws even with an empty effect list."""
    style = shape._element.find(qn("p:style"))
    if style is not None:
        shape._element.remove(style)


def rect(slide, x, y, w, h, fill=CARD, line=None, radius=0.08, shape=MSO_SHAPE.ROUNDED_RECTANGLE):
    s = slide.shapes.add_shape(shape, Inches(x), Inches(y), Inches(w), Inches(h))
    if shape == MSO_SHAPE.ROUNDED_RECTANGLE:
        s.adjustments[0] = min(0.5, radius / min(w, h))
    s.fill.solid()
    s.fill.fore_color.rgb = rgb(fill)
    drop_style(s)
    if line is None and fill == CARD:
        line = LINE
    if line:
        s.line.color.rgb = rgb(line)
        s.line.width = Pt(1)
    else:
        s.line.fill.background()
    s.shadow.inherit = False
    s.text_frame.text = ""
    return s


def picture(slide, path, x, y, w=None, h=None, fit=None, align="center"):
    """fit=(w, h): keep the aspect ratio inside the box."""
    if fit:
        iw, ih = Image.open(path).size
        k = min(fit[0] / iw, fit[1] / ih)
        w, h = iw * k, ih * k
        dx = {"left": 0, "center": (fit[0] - w) / 2, "right": fit[0] - w}[align]
        x, y = x + dx, y + (fit[1] - h) / 2
    return slide.shapes.add_picture(str(path), Inches(x), Inches(y),
                                    Inches(w) if w else None, Inches(h) if h else None)


def arrow(slide, x1, y1, x2, y2, color=COBALT, width=1.6):
    c = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(x1), Inches(y1), Inches(x2), Inches(y2))
    drop_style(c)
    c.line.color.rgb = rgb(color)
    c.line.width = Pt(width)
    tail = c.line._get_or_add_ln().makeelement(qn("a:tailEnd"), {"type": "triangle", "w": "med", "len": "med"})
    c.line._get_or_add_ln().append(tail)
    return c


def line(slide, x1, y1, x2, y2, color=LINE, width=1.2):
    c = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(x1), Inches(y1), Inches(x2), Inches(y2))
    drop_style(c)
    c.line.color.rgb = rgb(color)
    c.line.width = Pt(width)
    return c


def how(slide, x, y, w, text, h=0.5):
    """The "how it is made" caption under every visual."""
    rect(slide, x, y + 0.06, 0.07, 0.07, fill=COBALT, radius=0, shape=MSO_SHAPE.RECTANGLE)
    textbox(slide, x + 0.16, y, w - 0.16, h, [[("Как сделано: ", {"bold": True, "color": INK}), (text, {})]],
            size=9.5, color=MUTED, spacing=1.05)


def base(prs, n, kicker=None, title=None, notes=""):
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    bg = slide.background.fill
    bg.solid()
    bg.fore_color.rgb = rgb(BG)
    picture(slide, BUILD / "dsclub-logo.png", 0.55, 0.32, h=0.36)
    textbox(slide, W - 1.6, 0.36, 1.05, 0.3, f"{n:02d} / {TOTAL}", size=10, color=MUTED, align=PP_ALIGN.RIGHT)
    if kicker:
        textbox(slide, 0.6, 0.92, 9, 0.3, kicker.upper(), size=11, color=COBALT, bold=True)
    if title:
        textbox(slide, 0.6, 1.2, 10.5, 0.7, title, size=28, bold=True)
    slide.notes_slide.notes_text_frame.text = notes.strip()
    return slide


def stat(slide, x, y, w, value, label, value_size=26, color=INK):
    textbox(slide, x, y, w, 0.5, value, size=value_size, bold=True, color=color)
    textbox(slide, x, y + value_size / 72 + 0.08, w, 0.5, label, size=10.5, color=MUTED, spacing=1.0)


# ---------- slides ----------

def s01_title(prs):
    s = base(prs, 1, notes="""
Привет, мы команда Ilfa Smart CRM.
Взяли архив клиники: 8652 XLS-карточки визитов за год. Собрали из них базу и рабочий экран администратора: кому позвонить сегодня, почему и каким тоном.
Дальше 5 минут: данные, архитектура, алгоритм сигналов, визуализации и демо.

Вопросы жюри:
- Это реальные данные? Да, архив клиники за окт 2025 – сен 2026. Имена пациентов и врачей в интерфейсе заменены.
- Почему Streamlit? За время хакатона важнее была аналитика и данные. Тяжёлые запросы кешируются, 3D сделано своим компонентом на three.js.
""")
    s.shapes[0]._element.getparent().remove(s.shapes[0]._element)  # big logo instead of the corner one
    picture(s, BUILD / "dsclub-logo.png", 0.6, 0.5, h=0.62)
    textbox(s, 0.6, 1.95, 7.6, 0.4, "ХАКАТОН REU DS CLUB · 2026", size=12, bold=True, color=COBALT)
    textbox(s, 0.6, 2.35, 7.8, 1.2, "Ilfa Smart CRM", size=58, bold=True)
    textbox(s, 0.6, 3.55, 7.0, 1.2,
            "Превращаем архив стоматологии в список звонков: кому позвонить сегодня, почему и что сказать",
            size=19, color=MUTED, spacing=1.12)
    chips = [f"{num(FACTS['visits'])} XLS-карточек", "PostgreSQL + правила", "RFM в 3D на three.js"]
    x = 0.6
    for chip in chips:
        w = 0.32 + len(chip) * 0.105
        rect(s, x, 5.05, w, 0.44, fill=PALE, radius=0.22)
        textbox(s, x, 5.05, w, 0.44, chip, size=12, color=COBALT, bold=True, align=PP_ALIGN.CENTER,
                anchor=MSO_ANCHOR.MIDDLE)
        x += w + 0.16
    textbox(s, 0.6, 6.55, 8, 0.35, "Артём · Иван · Максим", size=12, color=MUTED)
    rect(s, 8.55, 0.0, W - 8.55, H, fill=PALE, radius=0, shape=MSO_SHAPE.RECTANGLE)
    picture(s, mascot("hero"), 8.75, 1.3, fit=(4.3, 5.2))
    textbox(s, 8.75, 6.55, 4.3, 0.35, "Моляр Молярович, наш гид по данным", size=11, color=MUTED,
            align=PP_ALIGN.CENTER)


def s02_problem(prs):
    sig = FACTS["signals"]
    patients = sum(v["patients"] for v in sig.values())
    money = sum(v["money"] for v in sig.values())
    s = base(prs, 2, "Проблема", "Архив есть, а ответа «кому звонить» нет", notes=f"""
Клиника хранит каждый визит отдельным XLS-файлом. История пациента рассыпана по десяткам файлов.
Главное, что теряется: незавершённое лечение. Поставили имплант и не вернулись за коронкой. Начали брекеты и пропали.
Мы нашли {patients} таких пациентов, это около {mln(money)} млн руб. ожидаемых оплат. Администратору нужен короткий список с причиной.

Вопросы жюри:
- Откуда {mln(money)} млн? Сумма ожидаемых оплат по сигналам: сумма из комментария («доплата 60000») или медианная цена следующего этапа.
- Почему не CRM из коробки? Готовые CRM не читают свободные комментарии и не знают логику этапов лечения.
""")
    items = [
        ("01", "Визит = отдельный XLS", f"{num(FACTS['visits'])} файлов за год. Историю пациента собирают вручную."),
        ("02", "Лечение теряется", "Имплант без коронки, пропущенная коррекция брекетов, работа ждёт доплаты."),
        ("03", "Звонят наугад", "Нет приоритета и причины звонка, тон общения один на всех."),
    ]
    for i, (n, head, body) in enumerate(items):
        y = 2.25 + i * 1.45
        rect(s, 0.6, y, 7.3, 1.25)
        textbox(s, 0.85, y + 0.2, 0.9, 0.8, n, size=30, bold=True, color=COBALT)
        textbox(s, 1.85, y + 0.2, 5.8, 0.4, head, size=17, bold=True)
        textbox(s, 1.85, y + 0.62, 5.8, 0.6, body, size=12.5, color=MUTED)
    rect(s, 8.4, 2.25, 4.35, 2.15, fill=COBALT)
    textbox(s, 8.7, 2.45, 3.9, 0.8, f"{patients}", size=44, bold=True, color="FFFFFF")
    textbox(s, 8.7, 3.25, 3.9, 1.0,
            f"пациентов с незавершённым лечением, около {mln(money)} млн руб. ожидаемых оплат",
            size=13, color="FFFFFF", spacing=1.1)
    picture(s, mascot("think"), 9.35, 4.55, fit=(2.5, 2.6))


def s03_data(prs):
    f = FACTS
    s = base(prs, 3, "Данные", f"{num(f['visits'])} карточек визитов за 12 месяцев", notes=f"""
Архив: окт 2025 – сен 2026. {num(f['visits'])} визитов, {num(f['patients'])} пациентов, {num(f['lines'])} строк услуг, {f['services']} услуг прайса.
Слева визиты по месяцам, пик в мае. Справа выручка по направлениям: ортодонтия даёт почти треть.
Внизу качество данных: что мы нашли и как с этим живём.

Вопросы жюри:
- Что за визиты без услуг? {num(f['no_lines'])} карточек с суммой, но без строк прайса (оплата частями, предоплата). В выручку визита идут, в выручку услуг нет.
- Как делили на направления? 10 regex-правил по названию услуги, порядок важен. «Прочее» 0,6 % выручки.
- Были ли битые файлы? 0 ошибок. Шапку каждого файла проверяем, кривой файл попадает в отчёт импорта, а не в базу.
""")
    stats = [(num(f["visits"]), "визитов"), (num(f["patients"]), "пациентов"), (num(f["lines"]), "строк услуг"),
             (str(f["services"]), "услуг в прайсе"), (f"{mln(f['revenue'])} млн", "руб. выручки")]
    for i, (v, lab) in enumerate(stats):
        stat(s, 0.6, 2.15 + i * 0.7, 2.0, v, lab, value_size=21)
    rect(s, 2.75, 2.15, 5.55, 3.55)
    textbox(s, 2.95, 2.3, 5.2, 0.3, "Визиты по месяцам", size=12.5, bold=True)
    picture(s, CHARTS / "monthly.png", 2.95, 2.7, fit=(5.15, 2.55))
    how(s, 2.95, 5.25, 5.2, "SQL по visits, matplotlib")
    rect(s, 8.5, 2.15, 4.25, 3.55)
    textbox(s, 8.7, 2.3, 3.9, 0.3, "Выручка услуг, млн руб.", size=12.5, bold=True)
    picture(s, CHARTS / "categories.png", 8.7, 2.68, fit=(3.9, 2.55))
    how(s, 8.7, 5.25, 3.9, "10 regex-категорий по названию услуги")
    rect(s, 0.6, 5.95, 12.15, 1.05, fill=PALE)
    textbox(s, 0.85, 6.05, 2.2, 0.3, "Качество данных", size=12, bold=True, color=COBALT)
    quality = [
        ("0 ошибок", f"импорта на {num(f['visits'])} файлах"),
        (f"{num(f['visits'])} дублей", "отсечены при повторном импорте (SHA-256)"),
        (num(f["no_lines"]), "визитов с суммой, но без строк услуг"),
        (num(f["comments"]), "свободных комментариев: доплаты, «ждём работу»"),
    ]
    for i, (v, lab) in enumerate(quality):
        x = 0.85 + i * 3.0
        textbox(s, x, 6.35, 2.85, 0.6, [[(v + " ", {"bold": True, "color": INK}), (lab, {})]],
                size=11, color=MUTED, spacing=1.0)


def s04_architecture(prs):
    s = base(prs, 4, "Архитектура", "От XLS до звонка: один конвейер, одна база", notes="""
Слева направо. Импорт читает XLS через xlrd, проверяет шапку, считает SHA-256 файла. Хеш и номер карточки уникальны в базе, поэтому повторный импорт ничего не задваивает.
Визит и его строки услуг пишутся в одной транзакции. Деньги в NUMERIC(14,2), читаем как Decimal, без float.
Аналитика: KPI, RFM и сигналы на pandas и SQLAlchemy. Интерфейс Streamlit, 3D-облако на three.js своим компонентом.
Внизу схема БД: врач закреплён за строкой услуги, а не за визитом, потому что в одном визите бывает несколько врачей.

Вопросы жюри:
- Почему врач на строке услуги? В карточке у каждой услуги свой врач. Так считаем выработку врача без перекосов.
- Что если файл придёт дважды или поменяется? Тот же файл: дубль по хешу. Изменённый файл с тем же номером карточки: конфликт в отчёте импорта, база не портится.
- Как масштабировать? Импорт потоковый, по файлу на транзакцию. Аналитика кешируется в st.cache_data и общая для всех сессий.
""")
    steps = [
        ("XLS-карточки", f"{num(FACTS['visits'])} файлов", "xlrd"),
        ("Импорт", "шапка, SHA-256, одна транзакция", "src/importer.py"),
        ("PostgreSQL 17", "NUMERIC(14,2), уникальные ключи", "SQLAlchemy 2"),
        ("Аналитика", "KPI, RFM, сигналы, тон", "pandas, regex"),
        ("Интерфейс", "5 экранов, 3D-облако", "Streamlit + three.js"),
    ]
    bw, gap, y = 2.18, 0.31, 2.15
    for i, (head, body, tech) in enumerate(steps):
        x = 0.6 + i * (bw + gap)
        accent = i in (1, 3)
        rect(s, x, y, bw, 1.42, fill=COBALT if accent else CARD, line=None if accent else LINE)
        c, m = ("FFFFFF", "DDE2FF") if accent else (INK, MUTED)
        textbox(s, x + 0.18, y + 0.16, bw - 0.36, 0.35, head, size=14, bold=True, color=c)
        textbox(s, x + 0.18, y + 0.52, bw - 0.36, 0.5, body, size=10.5, color=m, spacing=1.0)
        textbox(s, x + 0.18, y + 1.06, bw - 0.36, 0.28, tech, size=9.5, color=m, bold=True)
        if i < len(steps) - 1:
            arrow(s, x + bw + 0.04, y + 0.71, x + bw + gap - 0.04, y + 0.71)
    textbox(s, 0.6, 3.8, 6, 0.3, "Схема базы данных", size=12.5, bold=True)
    tables = {
        "patients": (0.6, 1.95, ["id PK", "full_name", "sex"]),
        "visits": (3.0, 2.5, ["id PK", "patient_id FK", "card_number UQ", "visit_date", "source_file_hash UQ",
                              "total_amount NUMERIC"]),
        "visit_services": (6.0, 2.5, ["id PK", "visit_id FK", "service_id FK", "doctor_id FK", "quantity > 0",
                                      "line_amount NUMERIC"]),
        "services": (9.05, 1.75, ["id PK", "name UQ"]),
        "doctors": (9.05, 1.75, ["id PK", "full_name"]),
        "import_runs": (11.0, 1.75, ["files_total", "imported", "duplicates", "errors"]),
    }
    ty = 4.2
    boxes = {}
    for name, (x, w, cols) in tables.items():
        yy = ty + (1.4 if name == "doctors" else 0)
        h = 0.36 + 0.215 * len(cols) + 0.08
        dark = INK if name != "import_runs" else MUTED
        rect(s, x, yy, w, h, line=LINE)
        rect(s, x, yy, w, 0.34, fill=dark, radius=0.06)
        rect(s, x, yy + 0.2, w, 0.14, fill=dark, radius=0, shape=MSO_SHAPE.RECTANGLE)
        textbox(s, x + 0.14, yy + 0.04, w - 0.2, 0.28, name, size=11, bold=True, color="FFFFFF",
                anchor=MSO_ANCHOR.MIDDLE)
        textbox(s, x + 0.14, yy + 0.42, w - 0.2, h - 0.45, list(cols), size=9.5, color=MUTED, spacing=1.02)
        boxes[name] = (x, yy, w, h)

    def row(name, k):
        return boxes[name][1] + 0.42 + 0.215 * k + 0.1

    def link(parent, child, k):
        """Arrow from the parent's id to the child's foreign key row k."""
        xa = boxes[parent][0] + boxes[parent][2]
        xb = boxes[child][0] + boxes[child][2] if xa > boxes[child][0] else boxes[child][0]
        if xa > boxes[child][0]:  # parent on the right: start at its left edge
            xa = boxes[parent][0]
        arrow(s, xa + (0.04 if xa < xb else -0.04), row(parent, 0), xb + (-0.04 if xa < xb else 0.04), row(child, k),
              color=MUTED, width=1.1)
    picture(s, mascot("pointer"), 0.7, 5.42, fit=(1.6, 1.42))
    link("patients", "visits", 1)
    link("visits", "visit_services", 1)
    link("services", "visit_services", 2)
    link("doctors", "visit_services", 3)
    textbox(s, 11.0, ty + 1.45, 1.75, 1.1, "журнал каждого запуска импорта, отчёт на экране «Импорт»",
            size=9.5, color=MUTED, spacing=1.0)
    how(s, 0.6, 6.95, 12, "стрелки = внешние ключи; врач хранится на строке услуги, потому что в одном визите их бывает несколько")


def s05_algorithm(prs):
    ex = FACTS["example"]
    sig = FACTS["signals"]
    patients = sum(v["patients"] for v in sig.values())
    s = base(prs, 5, "Алгоритм", "Сигналы незавершённого лечения", notes=f"""
Это сердце продукта. Четыре правила, проверяются по порядку, срабатывает первое.
Пример внизу: реальный пациент, ID {ex['patient_id']}. Имплант поставлен, потом ещё визиты, а коронки на импланте нет уже {ex['days_without_crown']} дней. Пациент попадает в список «Сегодня» с причиной и ожидаемой суммой.
Правила на regex, их может прочитать и поправить сам врач. Всего {patients} пациентов с сигналом.

Вопросы жюри:
- Почему не ML? Нет разметки «лечение не завершено». Правила проверяемы, их можно объяснить пациенту и врачу. ML уместен для приоритета звонков, когда накопятся результаты.
- Как избежать ложных срабатываний? Фиксация реставрации закрывает этап: так закрылись 24 из 75 открытых случаев на архиве. Коррекция брекетов: сигнал только после 2+ визитов и паузы больше 75 дней.
- Откуда ожидаемая сумма? Из комментария («доплата 39К», regex) или медианная цена следующего этапа по архиву.
""")
    rules = [
        ("1", "Комментарий «ждём работу», «доплата»", "сумма из текста"),
        ("2", "Имплант без коронки после него", "медиана коронки на имплант"),
        ("3", "2+ коррекции брекетов, пауза > 75 дн.", "медиана визита пациента"),
        ("4", "Временная пломба или коронка без постоянной", "медиана постоянной"),
    ]
    rect(s, 0.6, 2.05, 6.4, 2.65)
    textbox(s, 0.85, 2.17, 6, 0.3, "Правила по приоритету: срабатывает первое", size=12.5, bold=True)
    for i, (n, cond, money) in enumerate(rules):
        y = 2.55 + i * 0.53
        rect(s, 0.85, y, 0.36, 0.36, fill=AMBER if n == "2" else COBALT, radius=0.18, shape=MSO_SHAPE.OVAL)
        textbox(s, 0.85, y, 0.36, 0.36, n, size=11, bold=True, color="FFFFFF", align=PP_ALIGN.CENTER,
                anchor=MSO_ANCHOR.MIDDLE)
        textbox(s, 1.35, y - 0.02, 5.5, 0.3, cond, size=12, bold=True)
        textbox(s, 1.35, y + 0.24, 5.5, 0.25, f"→ {money}", size=10, color=MUTED)
    rect(s, 7.2, 2.05, 5.55, 2.65)
    textbox(s, 7.45, 2.17, 5.1, 0.3, f"Найдено: {patients} пациентов", size=12.5, bold=True)
    picture(s, CHARTS / "signals.png", 7.4, 2.5, fit=(5.2, 1.8))
    how(s, 7.45, 4.33, 5.1, "src/personalization.py, правила на pandas + regex")
    rect(s, 0.6, 4.85, 12.15, 2.3)
    textbox(s, 0.85, 4.95, 8, 0.3, f"Пример: пациент ID {ex['patient_id']}, правило 2", size=12.5, bold=True,
            color=AMBER)
    picture(s, CHARTS / "patient_timeline.png", 0.8, 5.25, fit=(11.75, 1.85))


def s06_rfm(prs):
    seg = FACTS["segments"]
    s = base(prs, 6, "Сегменты", "RFM-сегменты и 3D-облако пациентов", notes=f"""
Каждый пациент: давность, частота, сумма. Это классический RFM, но мы показываем его в 3D, так видно кластеры.
Сегменты: «Давно не были» больше 180 дней, «Ценные» сумма от 75-го перцентиля, «Постоянные» от двух визитов, остальные «Разовые».
В интерфейсе облако на three.js, вращается, по клику открывается карточка пациента. Здесь тот же расчёт, отрисованный matplotlib.
Эффект кампании меряем честно: 20 % пациентов в контрольной группе, им не звоним.

Вопросы жюри:
- Почему логарифм по осям? Суммы от тысячи до миллиона рублей, в линейной шкале все точки в углу.
- Как устроена контрольная группа? SHA-256 от ID пациента, остаток от деления на 100 меньше 20. Пациент всегда в одной группе, разбиение воспроизводимо.
- Почему порог 180 дней? Для стоматологии это два плановых осмотра. Порог в одной константе.
""")
    rect(s, 0.6, 2.1, 7.0, 5.0)
    picture(s, CHARTS / "rfm3d.png", 0.75, 2.2, fit=(6.7, 4.35))
    how(s, 0.85, 6.6, 6.6, "get_segments() из src/analytics.py, 1918 точек; на сайте three.js, тут mplot3d")
    rect(s, 7.85, 2.1, 4.9, 2.55)
    textbox(s, 8.1, 2.25, 4.4, 0.3, "Пациентов в сегменте", size=12.5, bold=True)
    picture(s, CHARTS / "segments.png", 8.1, 2.6, fit=(4.45, 1.95))
    rules = [
        [("Давно не были: ", {"bold": True, "color": INK}), ("последний визит ≥ 180 дней", {})],
        [("Ценные: ", {"bold": True, "color": INK}), ("сумма ≥ 75-го перцентиля", {})],
        [("Постоянные: ", {"bold": True, "color": INK}), ("от 2 визитов", {})],
        [("Разовые: ", {"bold": True, "color": INK}), ("остальные", {})],
    ]
    textbox(s, 7.95, 4.85, 4.8, 1.3, rules, size=11.5, color=MUTED, after=3)
    rect(s, 7.85, 6.15, 4.9, 0.95, fill=PALE)
    textbox(s, 8.1, 6.25, 4.45, 0.8,
            [[("A/B: ", {"bold": True, "color": COBALT}),
              ("20 % пациентов в контрольной группе (SHA-256 от ID), им не звоним. Так меряем эффект кампании.", {})]],
            size=11, color=INK, spacing=1.05, anchor=MSO_ANCHOR.MIDDLE)
    if (BUILD / "mascot-cube.png").exists():
        picture(s, mascot("cube"), 11.35, 0.72, fit=(1.4, 1.36), align="right")


def s07_gallery(prs):
    s = base(prs, 7, "Визуализации", "Что ещё видно в данных", notes="""
Четыре вида, которые есть на экране «Клиника».
Когорты: какая доля пациентов месяца возвращается через N месяцев. Октябрьская когорта держится лучше всех.
Sankey: куда идут после первого визита. Видно, что после диагностики больше половины не возвращаются: это и есть точка роста.
Календарь визитов по дням и 3D-столбцы месяц на направление: сезонность и вклад ортодонтии.

Вопросы жюри:
- Почему в Sankey так много «не вернулся»? Это пациенты с одним визитом с услугами за год, плюс те, кто пришёл в конце периода. Для честности показываем как есть.
- Чем рисуете на сайте? Altair для когорт и календаря, Plotly для Sankey, three.js для 3D. На слайдах те же данные через matplotlib.
""")
    tiles = [
        ("Когорты удержания, %", "cohorts.png", "когорта по месяцу 1-го визита, pandas",
         (0.6, 2.0, 3.85, 2.95)),
        ("Пути лечения: 1-й → 3-й визит", "sankey.png", "главная категория визита, Sankey на кривых Безье",
         (4.6, 2.0, 4.6, 2.95)),
        ("Выручка: месяц × направление", "bars3d.png", "6 направлений, mplot3d bar3d",
         (9.35, 2.0, 3.4, 2.95)),
        ("Календарь визитов: неделя × день недели", "calendar.png", "число визитов по дням, matplotlib imshow",
         (0.6, 5.1, 12.15, 2.05)),
    ]
    for head, img, cap, (x, y, tw, th) in tiles:
        rect(s, x, y, tw, th)
        textbox(s, x + 0.2, y + 0.12, tw - 0.4, 0.3, head, size=12, bold=True)
        picture(s, CHARTS / img, x + 0.15, y + 0.45, fit=(tw - 0.3, th - 0.9))
        how(s, x + 0.2, y + th - 0.38, tw - 0.4, cap, h=0.3)


def s08_demo(prs):
    s = base(prs, 8, "Демо", "Один день администратора", notes=f"""
(Здесь видео, около 60 секунд.)
Открываем «Сегодня»: список звонков с причиной и суммой. Открываем карточку пациента: история, сигнал, готовый текст сообщения в нужном тоне. Ставим результат звонка, он сохраняется в базе.
Дальше «Клиника» с 3D-облаком и «Импорт» с отчётом.
Если видео не запустится: демо живое по адресу {DEMO_URL}.

Вопросы жюри:
- Сколько выдерживает облако? Прогоняли 10 параллельных браузерных сессий по всем экранам. Есть зеркало и локальный запуск.
- Где хранится результат звонка? В отдельной таблице PostgreSQL, история видна в карточке пациента.
""")
    rect(s, 0.6, 2.05, 8.6, 4.84, fill=INK, radius=0.12)
    rect(s, 4.4, 4.0, 1.0, 1.0, fill=COBALT, shape=MSO_SHAPE.OVAL)
    tri = s.shapes.add_shape(MSO_SHAPE.ISOSCELES_TRIANGLE, Inches(4.78), Inches(4.25), Inches(0.42), Inches(0.5))
    tri.rotation = 90
    drop_style(tri)
    tri.fill.solid()
    tri.fill.fore_color.rgb = rgb("FFFFFF")
    tri.line.fill.background()
    textbox(s, 0.6, 5.2, 8.6, 0.4, "Видео демо, 60 секунд", size=14, color="C9CEE6", align=PP_ALIGN.CENTER)
    steps = ["«Сегодня»: кому звонить и почему", "Карточка пациента и текст сообщения",
             "Результат звонка сохраняется в базе", "«Клиника»: 3D-облако, когорты, Sankey", "«Импорт»: отчёт по файлам"]
    textbox(s, 9.55, 2.1, 3.2, 0.3, "В видео", size=12.5, bold=True)
    for i, st_ in enumerate(steps):
        y = 2.5 + i * 0.6
        textbox(s, 9.55, y, 0.35, 0.3, f"{i + 1}", size=12, bold=True, color=COBALT)
        textbox(s, 9.9, y, 2.85, 0.55, st_, size=11, color=INK, spacing=1.0)
    picture(s, mascot("laptop"), 10.05, 5.55, fit=(1.6, 1.5))
    textbox(s, 0.6, 6.98, 8.6, 0.3, f"Живое демо: {DEMO_URL.removeprefix('https://').rstrip('/')}", size=11,
            color=MUTED)


def s09_quality(prs):
    s = base(prs, 9, "Качество", "Цифрам можно верить", notes="""
Три вещи. Тесты: 57+ тестов на unittest, интеграционные идут на настоящем PostgreSQL во временных схемах.
Сверка: отдельный скрипт читает XLS заново, своим кодом считает KPI, RFM и рекомендации в SQLite и сравнивает с нашими функциями. Расхождений нет.
Приватность: врачи в интерфейсе «Врач 07», имена пациентов заменены синтетическими, исходные файлы вне Git.

Вопросы жюри:
- Что именно сверяете? KPI периода, помесячную выручку, сезонность, топ услуг, RFM по каждому пациенту и список рекомендаций.
- Почему SQLite в сверке? Независимый путь: другой загрузчик, другая СУБД. Ошибка в импорте не повторится в проверке.
- Как маскируете имена? Детерминированно от ID с учётом пола, только при показе. В базе ничего не меняется.
""")
    cols = [
        ("57+", "тестов", ["unittest, импорт, БД, аналитика, правила, интерфейс",
                           "интеграционные: PostgreSQL во временных схемах",
                           "импорт идемпотентен: повтор = 0 новых"]),
        ("1:1", "сверка с ручным расчётом", ["scripts/verify_analytics_archive.py",
                                             "читает XLS заново, считает в SQLite",
                                             "KPI, месяцы, топ услуг, RFM, рекомендации"]),
        ("0", "реальных имён на экране", ["врачи показаны как «Врач 07»",
                                          "ФИО пациентов синтетические, от ID",
                                          "XLS и персональные данные вне Git"]),
    ]
    for i, (big, head, lines_) in enumerate(cols):
        x = 0.6 + i * 3.35
        rect(s, x, 2.15, 3.15, 3.55)
        textbox(s, x + 0.25, 2.35, 2.7, 0.8, big, size=40, bold=True, color=COBALT)
        textbox(s, x + 0.25, 3.2, 2.7, 0.6, head, size=14, bold=True, spacing=1.0)
        textbox(s, x + 0.25, 3.95, 2.7, 2.3, [f"• {t}" for t in lines_], size=11, color=MUTED, after=6, spacing=1.05)
    picture(s, mascot("clipboard"), 10.75, 2.9, fit=(2.0, 3.6))
    rect(s, 0.6, 5.95, 9.85, 0.95, fill=PALE)
    textbox(s, 0.85, 6.05, 9.4, 0.8,
            [[("8 модулей тестов: ", {"bold": True, "color": COBALT}),
              ("importer, db, analytics, personalization, recommendations, economics, app, verify", {})],
             [("Запуск: ", {"bold": True, "color": INK}), ("python -m unittest discover -s tests (синтетические данные)", {})]],
            size=11, color=INK, after=3, anchor=MSO_ANCHOR.MIDDLE)


def s10_custdev(prs):
    s = base(prs, 10, "Кастдев", "Проверили на людях", notes="""
(Заполнить после формы.) Сколько ответов, кто они по роли.
Главное: какая доля справилась с заданиями без трудностей, средний SUS, оценка профессиональности.
Одна-две цитаты и что мы поменяли после них.

Вопросы жюри:
- Кто отвечал? Разбивка по ролям из формы.
- Что поменяли по итогам? Конкретные правки из ответов.
""")
    tiles = [("—", "ответов"), ("—", "заданий без трудностей"), ("—", "SUS, из 100"), ("—", "профессиональность, из 10")]
    for i, (v, lab) in enumerate(tiles):
        x = 0.6 + i * 2.5
        rect(s, x, 2.15, 2.3, 1.55)
        textbox(s, x + 0.22, 2.3, 1.9, 0.7, v, size=34, bold=True, color=COBALT)
        textbox(s, x + 0.22, 3.05, 1.9, 0.6, lab, size=11, color=MUTED, spacing=1.0)
    textbox(s, 0.6, 4.0, 9.6, 0.3, "Пять заданий в живом демо", size=12.5, bold=True)
    tasks = ["Найти сумму на главном экране", "Первый звонок и его причина", "Отметить «Перезвонить», понятно ли сохранение",
             "Найти 3D-облако и открыть пациента", "Собрать аудиторию «Давно не были»"]
    textbox(s, 0.6, 4.4, 4.8, 2.4, [f"{i + 1}. {t}" for i, t in enumerate(tasks)], size=11.5, color=MUTED, after=5)
    rect(s, 5.6, 4.0, 4.6, 2.75, fill=PALE)
    textbox(s, 5.85, 4.15, 4.1, 2.5, [[("Цитаты", {"bold": True, "color": COBALT})], "«…»", "«…»"],
            size=12, color=INK, after=8)
    picture(s, mascot("phone"), 10.6, 2.6, fit=(2.1, 3.6))


def s11_next(prs):
    s = base(prs, 11, "Дальше", "Развитие, код и команда", notes=f"""
Что дальше: подключить МИС клиники напрямую вместо XLS, рассылки в мессенджеры с тем же тоном, модель приоритета звонков по накопленным результатам и A/B-группе, расписание врачей, чтобы предлагать конкретный слот.
QR слева: репозиторий, справа: живое демо. Команда: Артём, бэкенд и лид; Иван, аналитика; Максим, фронтенд и продукт.
Спасибо, готовы к вопросам.

Вопросы жюри:
- Что сложнее всего? Свободные комментарии и названия услуг: regex-правила проверяли на всём архиве.
- Сколько времени займёт подключение к клинике? Импорт уже принимает папку файлов; для МИС нужен адаптер, схема БД не меняется.
""")
    textbox(s, 0.6, 2.1, 5, 0.3, "Развитие", size=12.5, bold=True)
    nxt = ["Прямое подключение к МИС вместо XLS", "Рассылки в мессенджеры с выбранным тоном",
           "Модель приоритета звонков на результатах и A/B", "Свободные слоты врача прямо в звонке"]
    for i, t in enumerate(nxt):
        y = 2.5 + i * 0.55
        rect(s, 0.6, y + 0.09, 0.14, 0.14, fill=COBALT, radius=0.07, shape=MSO_SHAPE.OVAL)
        textbox(s, 0.9, y, 4.6, 0.45, t, size=12.5, color=INK, spacing=1.0)
    for i, (img, cap, url) in enumerate([("qr-repo.png", "Репозиторий", REPO_URL), ("qr-demo.png", "Демо", DEMO_URL)]):
        x = 6.0 + i * 2.45
        rect(s, x, 2.05, 2.25, 2.85)
        picture(s, BUILD / img, x + 0.25, 2.25, w=1.75, h=1.75)
        textbox(s, x, 4.08, 2.25, 0.3, cap, size=12, bold=True, align=PP_ALIGN.CENTER)
        textbox(s, x + 0.1, 4.38, 2.05, 0.45, url.removeprefix("https://").rstrip("/"), size=8.5, color=MUTED,
                align=PP_ALIGN.CENTER, spacing=1.0)
    picture(s, mascot("wave"), 11.1, 2.1, fit=(1.65, 2.8))
    textbox(s, 0.6, 5.15, 5, 0.3, "Команда", size=12.5, bold=True)
    team = [("Артём", "бэкенд, лид"), ("Иван", "аналитика"), ("Максим", "фронтенд, продукт")]
    for i, (name, role) in enumerate(team):
        x = 0.6 + i * 3.0
        photo = ASSETS / "team" / f"{['artem', 'ivan', 'maxim'][i]}.png"
        if photo.exists():
            picture(s, photo, x, 5.55, w=1.2, h=1.2)
        else:
            rect(s, x, 5.55, 1.2, 1.2, fill=PALE, shape=MSO_SHAPE.OVAL)
            textbox(s, x, 5.55, 1.2, 1.2, name[0], size=30, bold=True, color=COBALT, align=PP_ALIGN.CENTER,
                    anchor=MSO_ANCHOR.MIDDLE)
        textbox(s, x + 1.35, 5.8, 1.6, 0.35, name, size=14, bold=True)
        textbox(s, x + 1.35, 6.15, 1.6, 0.5, role, size=11, color=MUTED, spacing=1.0)


def build():
    prepare_assets()
    prs = Presentation()
    prs.slide_width, prs.slide_height = Emu(int(W * 914400)), Emu(int(H * 914400))
    for make in [s01_title, s02_problem, s03_data, s04_architecture, s05_algorithm, s06_rfm, s07_gallery, s08_demo,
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
