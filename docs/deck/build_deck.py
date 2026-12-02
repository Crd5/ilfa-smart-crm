"""Build the pitch deck: docs/ilfa-pitch.pptx, then PDF and PNG previews through LibreOffice.

    python docs/deck/build_deck.py            # pptx + pdf + png
    python docs/deck/build_deck.py --no-render

Design system: dark pixel background in muted blue, margins 0.75 in, three text sizes
(34 pt titles, 54 pt figures, 18 pt body, 15 pt labels), one idea per slide.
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
TITLE, FIGURE, BODY, LABEL = 34, 54, 18, 15
W, H = 13.333, 7.5
X0 = 0.75  # left margin
XW = W - 2 * X0  # content width
TOP = 2.75  # content starts under a two-line title
# name, role, file key, face crop: centre x and y as a share of the photo, side as a share of the short edge
TEAM = [("Артём Басянцан", "бэкенд, лид", "artem", (0.57, 0.37, 0.62)),
        ("Иван Мирошкин", "аналитика", "ivan", (0.44, 0.24, 0.5)),
        ("Максим Чибисов", "фронтенд, продукт", "maxim", (0.41, 0.42, 0.46))]


def rgb(hex_):
    return RGBColor.from_string(hex_)


def num(value):
    return f"{value:,}".replace(",", "\u00a0")  # a number never breaks across lines


def glue(text):
    """Keep one- and two-letter words with the next word, as Russian typesetting expects."""
    text = re.sub(r"(?<![\w-])([а-яёА-ЯЁA-Za-z]{1,2}) ", "\\1\u00a0", text)
    # A number stays with its unit: "129 млн руб.", "5 %", "316 тыс."
    return re.sub(r"(\d) (млн|тыс|руб|%|дн)", "\\1\u00a0\\2", text).replace("млн руб", "млн\u00a0руб")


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


def round_photo(src, dst, face, size=640):
    im = Image.open(src).convert("RGB")
    cx, cy, share = face
    side = int(min(im.size) * share)
    left = min(max(0, int(cx * im.width - side / 2)), im.width - side)
    top = min(max(0, int(cy * im.height - side / 2)), im.height - side)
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
    cat = Image.open(ASSETS / "fun" / "cat.png").convert("RGBA")
    cat.resize((cat.width * 4, cat.height * 4), Image.LANCZOS).save(BUILD / "cat.png")
    for _, _, key, face in TEAM:
        found = sorted((ASSETS / "team").glob(f"{key}.*"))
        if found:
            round_photo(found[0], BUILD / f"team-{key}.png", face)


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


def base(prs, title, notes, bg="bg.png", title_w=9.4, title_y=1.15):
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    slide.shapes.add_picture(str(BUILD / bg), 0, 0, prs.slide_width, prs.slide_height)
    picture(slide, ASSETS / "dsclub-logo.png", X0, 0.45, h=0.42)
    if title:
        textbox(slide, X0, title_y, title_w, 1.3, title, size=TITLE, bold=True, spacing=1.0)
    slide.notes_slide.notes_text_frame.text = notes.strip()
    return slide


def figure(slide, x, y, w, value, label, value_color=TEXT, value_size=FIGURE):
    """A large figure with a short label under it."""
    textbox(slide, x, y, w - 0.3, 0.9, value, size=value_size, bold=True, color=value_color, spacing=1.0)
    textbox(slide, x, y + value_size / 72 + 0.2, w - 0.3, 0.8, label, size=LABEL, color=MUTED)


def mascot_right(slide, name, top=2.6, width=2.3):
    picture(slide, mascot(name), W - X0 - width, top, fit=(width, H - 0.45 - top), align="right", valign="bottom")


# ---------- slides ----------

CUSTDEV = json.loads((DECK / "custdev.json").read_text(encoding="utf-8"))


def mascot_greeting(slide):
    x, y, w, h = 8.43, 1.22, 3.68, 0.65
    bubble = shape(slide, MSO_SHAPE.ROUNDED_RECTANGULAR_CALLOUT, x, y, w, h, fill=PANEL, line=LINE)
    bubble.adjustments[0] = -0.08  # tail points to the mascot
    bubble.adjustments[1] = 0.77
    textbox(slide, x + 0.16, y, w - 0.32, h,
            [[("Привет, я ", {"color": MUTED}), ("Моляр Молярович!", {"bold": True})]],
            size=17, align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE, spacing=1.0)


def s01_title(prs):
    s = base(prs, None, bg="bg-title.png", notes="""
Привет, мы команда Ilfa Smart CRM: Артём Басянцан, Иван Мирошкин и Максим Чибисов.
Взяли архив стоматологии «Ильфа»: 8 652 XLS-карточки визитов за год. Сделали из него базу, аналитику и рабочий экран: кому из пациентов позвонить сегодня, почему, каким тоном и сколько это принесёт.
Дальше: данные, фишки, архитектура, 3D-карта, персонализация, экономика и демо.

Вопросы жюри:
- Это реальные данные? Да, архив клиники за октябрь 2025 – сентябрь 2026. Имена пациентов и врачей на экране заменены.
- Почему Streamlit? За хакатон важнее были данные и алгоритм. Тяжёлые запросы кешируются, 3D сделано своим компонентом на three.js.
""")
    textbox(s, X0, 2.35, 7.6, 1.2, "Ilfa Smart CRM", size=60, bold=True, spacing=1.0)
    textbox(s, X0, 3.5, 6.4, 1.0, "Кому из пациентов стоматологии позвонить сегодня и почему", size=24,
            color=MUTED, spacing=1.15)
    textbox(s, X0, 6.3, 7.0, 0.5, "Артём Басянцан, Иван Мирошкин, Максим Чибисов", size=BODY, color=TEXT)
    picture(s, mascot("hero"), 7.3, 1.1, fit=(5.3, 5.8), align="right", valign="bottom")
    mascot_greeting(s)


def s02_problem(prs):
    sig = FACTS["signals"]
    patients = sum(v["patients"] for v in sig.values())
    money = mln(sum(v["money"] for v in sig.values()))
    s = base(prs, f"Незавершённое лечение теряется в {num(FACTS['visits'])} разрозненных файлах", notes=f"""
У клиники нет API к медицинской системе, единственный способ достать данные: выгрузка XLS, по файлу на визит. История одного пациента рассыпана по десяткам файлов.
Больнее всего теряется незавершённое лечение: поставили имплант и не вернулись за коронкой, начали брекеты и пропали.
Мы нашли {patients} таких пациентов, это около {money} млн руб. ожидаемых оплат. Администратору нужен короткий список с причиной звонка, маркетологу рассылка не «одна на всех».

Вопросы жюри:
- Откуда {money} млн? Сумма ожидаемых оплат по сигналам: сумма из комментария («доплата 60000») или медианная цена следующего этапа.
- Почему не готовая CRM? Готовые CRM не читают свободные комментарии врача и не знают логику этапов лечения.
""")
    rows = [
        ("Визит хранится отдельным XLS", "историю пациента собирают вручную"),
        ("Имплант без коронки никто не видит", "пациент не вернулся, и о нём забыли"),
        ("Рассылки одинаковые для всех", "непонятно, кому звонить первым и что сказать"),
    ]
    for i, (head, body) in enumerate(rows):
        y = TOP + 0.15 + i * 1.3
        connector(s, X0, y, X0 + 7.4, y)
        textbox(s, X0, y + 0.22, 7.4, 0.4, head, bold=True)
        textbox(s, X0, y + 0.62, 7.4, 0.4, body, color=MUTED)
    mascot_right(s, "think", top=2.4, width=3.4)


def s03_data(prs):
    f = FACTS
    m = f["monthly"]
    s = base(prs, f"За год {num(f['patients'])} пациентов принесли клинике {f['revenue'] / 1e6:.0f} млн руб.",
             title_w=11.6, notes=f"""
Архив за 12 месяцев: {num(f['visits'])} визитов, {num(f['lines'])} строк услуг из прайса на {f['services']} позиций.
График: выручка по месяцам. Пик в феврале, {m['peak_revenue']:.1f} млн, провал в октябре, {m['low_revenue']:.1f} млн: сезонность видна, рассылки стоит запускать перед спадом.
Ортодонтия даёт {f['ortho_share']} % выручки услуг, это самое большое направление. Выручка сильно сконцентрирована: {f['pareto_share']} % пациентов приносят 80 % денег (Парето), их терять дороже всего. Импорт прошёл без единой ошибки, повторная загрузка тех же файлов добавляет ноль визитов.

Вопросы жюри:
- Были грязные данные? {num(f['no_lines'])} карточек с суммой, но без строк услуг (предоплата, оплата частями). В выручку визита идут, в выручку услуг нет. ФИО врачей внутри названий услуг убираем при показе.
- Как делили на направления? 10 правил по названию услуги, порядок важен. На «Прочее» приходится 0,6 % выручки.
- Что если файл битый? Шапку каждого файла проверяем, плохой файл попадает в отчёт импорта, а не в базу.
""".replace(".", ",", 0))
    textbox(s, X0, TOP, 8.0, 0.4, "Выручка по месяцам, млн руб.", size=LABEL, color=MUTED)
    picture(s, CHARTS / "monthly.png", X0 - 0.05, TOP + 0.45, fit=(8.1, 3.6), align="left", valign="top")
    figs = [(num(f["visits"]), "визитов за 12 месяцев"),
            (f"{f['ortho_share']} %", "выручки услуг даёт ортодонтия"),
            (f"{f['pareto_share']} %", "пациентов приносят 80 % выручки")]
    for i, (v, lab) in enumerate(figs):
        figure(s, 9.3, TOP + i * 1.45, 3.6, v, lab, value_size=TITLE + 6)


def s04_features(prs):
    s = base(prs, "Основные фишки", notes="""
Пять вещей, которые отличают наш прототип.
1. Экран «Сегодня»: готовый список звонков. У каждого пациента повод, причина из истории и ожидаемая сумма.
2. Повод и тон: сообщение подбирается под историю лечения, родителю, пациенту с имплантом и всем остальным по-разному.
3. 3D-карта пациентов: давность, частота и сумма в одной сцене, клик открывает карточку.
4. Рассылка с контрольной группой: 20 % пациентов сообщение не получают, разница в возвратах и есть эффект.
5. Импорт: вся папка из 8 652 XLS загружается за один прогон, повторная загрузка не создаёт дублей, ошибки видны в отчёте.

Вопросы жюри:
- Что из этого работает вживую? Всё пять, это экраны демо: «Сегодня», «Пациент», «Клиника», «Рассылка», «Импорт».
""")
    items = [("Список звонков на сегодня", "кому позвонить, почему и на какую сумму"),
             ("Повод и тон под историю лечения", "родителю, после импланта, всем остальным"),
             ("3D-карта пациентов", "RFM-сегменты, клик открывает карточку"),
             ("Рассылка с контрольной группой", "20 % без сообщения, эффект виден в цифрах"),
             ("Импорт 8 652 XLS без дублей", "одной кнопкой, с отчётом об ошибках")]
    for i, (head, body) in enumerate(items):
        col, row = (0, i) if i < 3 else (1, i - 3)
        x, y = X0 + col * 5.9, TOP + row * 1.3
        textbox(s, x, y - 0.05, 0.7, 0.8, str(i + 1), size=TITLE + 6, bold=True, color=ACCENT, spacing=1.0)
        textbox(s, x + 0.75, y, 4.8, 0.4, head, bold=True)
        textbox(s, x + 0.75, y + 0.42, 4.8, 0.4, body, size=LABEL, color=MUTED)
    mascot_right(s, "pointer", top=5.15, width=2.2)


def s05_architecture(prs):
    s = base(prs, "Архитектура: от выгрузки XLS до звонка", title_w=11.6, title_y=0.95, notes="""
Самый важный слайд. Слева направо.
Клиника выгружает карточки XLS из своей медицинской информационной системы (МИС), API у неё нет.
Импорт разбирает каждую карточку, чистит данные и защищает от повторной загрузки: у каждого файла есть цифровой отпечаток (SHA-256), второй раз тот же файл не попадёт. Визит и его услуги пишутся одной транзакцией.
База PostgreSQL, работаем через SQLAlchemy: пациенты, визиты, услуги, врачи и результаты звонков. Деньги храним с точностью до копейки (тип NUMERIC), без ошибок округления.
Дальше три ветки: аналитика (KPI, LTV, RFM, когорты, сезонность), персонализация (повод, тон, ожидаемая сумма) и экономика (контрольная группа 20 %, прогноз возврата).
Всё это видно в интерфейсе на Streamlit: 5 экранов, роли, 3D-сцены на three.js. Хостинг Streamlit Cloud, база в Supabase.
Внизу: 80+ автотестов и отдельный скрипт, который пересчитывает цифры из исходных XLS своим кодом и сверяет с нашими.

Вопросы жюри:
- Почему врач на строке услуги, а не на визите? В одном визите бывает несколько врачей, так выработка считается честно.
- Как масштабировать? Импорт по файлу на транзакцию, аналитика кешируется и общая для всех пользователей. Для МИС нужен только новый адаптер на входе.
- Что если файл изменится? Тот же номер карточки с другим содержимым уходит в отчёт как конфликт, база не портится.
""")
    top, bottom = 2.1, 6.35
    mid = (top + bottom) / 2

    def block(x, y, w, h, head, body, accent=False, head_lines=1):
        shape(s, MSO_SHAPE.ROUNDED_RECTANGLE, x, y, w, h, fill=COBALT if accent else PANEL,
              line=None if accent else LINE)
        textbox(s, x + 0.15, y + 0.15, w - 0.3, 0.35 * head_lines, head, size=BODY, bold=True, spacing=1.0)
        textbox(s, x + 0.15, y + 0.25 + 0.33 * head_lines, w - 0.3, h - 0.3 - 0.33 * head_lines, body, size=LABEL - 1,
                color="D3DAFF" if accent else MUTED, spacing=1.05)

    cols = [1.85, 2.1, 2.25, 2.45, 2.0]
    gap = (XW - sum(cols)) / 4
    xs = [X0 + sum(cols[:i]) + gap * i for i in range(5)]
    h_main = 2.4
    block(xs[0], mid - h_main / 2, cols[0], h_main, "Выгрузки XLS", "из МИС клиники, по файлу на визит",
          head_lines=2)
    block(xs[1], mid - h_main / 2, cols[1], h_main, "Импорт и очистка",
          "разбор карточек, защита от повторной загрузки", accent=True, head_lines=2)
    block(xs[2], mid - h_main / 2, cols[2], h_main, "База PostgreSQL",
          "через SQLAlchemy: пациенты, визиты, услуги, врачи, звонки", head_lines=2)
    branches = [("Аналитика", "KPI, LTV, RFM, когорты, сезонность"),
                ("Персонализация", "повод, тон, ожидаемая сумма"),
                ("Экономика", "контрольная группа 20 %, прогноз")]
    bh = 1.25
    bgap = (bottom - top - 3 * bh) / 2
    for i, (head, body) in enumerate(branches):
        y = top + i * (bh + bgap)
        block(xs[3], y, cols[3], bh, head, body, accent=(i == 1))
        connector(s, xs[2] + cols[2] + 0.06, mid, xs[3] - 0.06, y + bh / 2, color=ACCENT, width=1.4, head=True)
        connector(s, xs[3] + cols[3] + 0.06, y + bh / 2, xs[4] - 0.06, top + 1.0, color=ACCENT, width=1.4,
                  head=True)
    block(xs[4], top, cols[4], 2.0, "Интерфейс", "Streamlit: 5 экранов, роли, 3D на three.js")
    block(xs[4], bottom - 1.45, cols[4], 1.45, "Хостинг", "Streamlit Cloud, база в Supabase")
    connector(s, xs[4] + cols[4] / 2, top + 2.0 + 0.06, xs[4] + cols[4] / 2, bottom - 1.45 - 0.06, color=MUTED,
              head=True)
    for i in range(2):
        connector(s, xs[i] + cols[i] + 0.06, mid, xs[i + 1] - 0.06, mid, color=ACCENT, width=1.4, head=True)
    textbox(s, X0, 6.65, XW, 0.4, [[("Проверка: ", {"bold": True, "color": TEXT}),
                                    ("80+ автотестов и сверка всех цифр с независимым пересчётом из исходных XLS", {})]],
            size=LABEL, color=MUTED)


def s06_rfm(prs):
    seg = FACTS["segments"]
    s = base(prs, f"{seg['Давно не были']} пациента без визита 180 дней и дольше", title_w=11.8,
             notes=f"""
Каждая точка соответствует пациенту. Оси показывают дни с последнего визита, число визитов и сумму расходов. Для числа визитов и суммы используются логарифмические шкалы.
Красное облако справа: самая большая группа, с неё начинается кампания возврата. Это скриншот живого экрана «Клиника»: сцена на three.js вращается, фильтр по сумме, клик по точке открывает карточку пациента.
Ссылка на слайде открывает интерактивный график в разделе «Клиника».

Вопросы жюри:
- Почему логарифм? Суммы от тысячи до миллиона рублей, в линейной шкале все точки в углу.
- Почему порог 180 дней? Для стоматологии это два плановых осмотра. Порог в одной константе.
- Зачем 3D, если есть 2D? Три измерения RFM видно сразу, без трёх отдельных графиков; кластеры читаются глазами.
""")
    top, height, graph_width, gap = 1.96, 5.29, 7.12, 0.24
    picture(s, ASSETS / "screens" / "rfm3d-site.png", X0, top, fit=(graph_width, height), align="left")

    legend_x = X0 + graph_width + gap
    legend_width = XW - graph_width - gap
    ink, secondary = "142040", "435476"
    shape(s, MSO_SHAPE.ROUNDED_RECTANGLE, legend_x, top, legend_width, height, fill="F2F5FF")
    textbox(s, legend_x + 0.26, top + 0.23, legend_width - 0.52, 0.4, "Сегменты пациентов",
            size=23, bold=True, color=ink)
    textbox(s, legend_x + 0.26, top + 0.71, legend_width - 0.52, 0.34, "Каждая точка соответствует пациенту",
            size=14, color=secondary)

    rows = [
        ("Дорогое лечение", "Верхняя четверть по расходам", seg["Ценные"], "7C8CFF"),
        ("Регулярные", "От двух визитов, были недавно", seg["Постоянные"], "34E0BC"),
        ("Пришли один раз", "Один визит за период", seg["Разовые"], "FFB84D"),
        ("Давно не были", "180 дней и дольше без визита", seg["Давно не были"], "FF6F6A"),
    ]
    label_x = legend_x + 0.62
    for i, (name, description, count, color) in enumerate(rows):
        y = top + 1.22 + i * 0.77
        shape(s, MSO_SHAPE.OVAL, legend_x + 0.27, y + 0.08, 0.21, 0.21, fill=color, line=ink)
        textbox(s, label_x, y, legend_width - 1.41, 0.35, name, size=BODY, bold=True, color=ink)
        textbox(s, legend_x + legend_width - 0.99, y, 0.71, 0.35, str(count),
                size=BODY, bold=True, color=ink, align=PP_ALIGN.RIGHT)
        textbox(s, label_x, y + 0.35, legend_width - 0.9, 0.32, description, size=14, color=secondary)

    connector(s, legend_x + 0.26, top + 4.38, legend_x + legend_width - 0.26, top + 4.38, color="D0DAEE")
    link = textbox(s, legend_x + 0.26, top + 4.61, legend_width - 0.52, 0.45,
                   "Открыть 3D-график на сайте", size=17, bold=True, color=COBALT)
    link.text_frame.paragraphs[0].runs[0].hyperlink.address = f"{DEMO_URL.rstrip('/')}/clinic"


def s07_tone(prs):
    r = FACTS["reasons"]
    s = base(prs, "Повод из истории лечения определяет тон и текст", title_w=11.6, notes=f"""
Как в кейсе: сообщение должно звучать как забота, а не реклама. Сервис сам находит повод в истории, выбирает тон и собирает текст.
Четыре примера: после импланта приглашаем на гигиену и говорим про гарантию; тем, кто делал только гигиену, мягко предлагаем осмотр; родителю обещаем лечение без боли; после ортопедии напоминаем, что контрольный визит сохраняет гарантию.
Справа: шесть самых частых поводов на 30.09.2026, всего поводы есть у {num(FACTS['offers'])} пациентов. Самый массовый повод: «Пришли один раз», {r.get('Пришли один раз', 0)} человек.

Вопросы жюри:
- Почему не LLM? Текст должен быть проверяемым и одинаковым для одинаковых случаев. Шаблоны пишет клиника, правило выбора тона одно и видно в коде.
- Возраст и семья в данных есть? Нет. Тон выбираем по истории: была детская стоматология, значит пишем родителю.
""")
    rows = [("Имплант больше года назад", "Надёжность",
             "«Приглашаем на гигиену после установки импланта. На работы действует гарантия»"),
            ("Делал только гигиену", "Забота", "«Если вам удобно, подберём время для профилактического осмотра»"),
            ("Ребёнок лечился у нас", "Родителю", "«Пора на детский осмотр. Врач работает без спешки, лечим без боли»"),
            ("Ортопедия, этап не закрыт", "Надёжность", "«Подберём время для следующего этапа, визит сохраняет гарантию»")]
    textbox(s, X0, TOP - 0.05, 2.4, 0.3, "Повод", size=LABEL, color=MUTED)
    textbox(s, X0 + 2.35, TOP - 0.05, 1.5, 0.3, "Тон", size=LABEL, color=MUTED)
    textbox(s, X0 + 3.85, TOP - 0.05, 3.3, 0.3, "Текст", size=LABEL, color=MUTED)
    for i, (reason, tone_, text) in enumerate(rows):
        y = TOP + 0.4 + i * 0.95
        connector(s, X0, y - 0.1, X0 + 7.15, y - 0.1)
        textbox(s, X0, y, 2.2, 0.8, reason, size=LABEL + 1, bold=True)
        textbox(s, X0 + 2.35, y, 1.5, 0.8, tone_, size=LABEL + 1, color=ACCENT, bold=True)
        textbox(s, X0 + 3.85, y, 3.3, 0.85, text, size=LABEL - 1, color=MUTED, spacing=1.05)
    textbox(s, 8.3, TOP - 0.05, 4.3, 0.3, "Самые частые поводы, пациентов", size=LABEL, color=MUTED)
    chart = Image.open(CHARTS / "reasons.png")
    # Native size (saved at 250 dpi), so the 13 pt labels stay 13 pt on the slide.
    cw, ch = chart.width / 250, chart.height / 250
    picture(s, CHARTS / "reasons.png", W - X0 - cw, TOP + 0.4, w=cw, h=ch)


def s08_economics(prs):
    e = FACTS["economics"]
    thousand = lambda v: f"{v / 1000:.0f} тыс. руб."  # noqa: E731
    s = base(prs, f"Одна рассылка вернёт около {e['extra']:.0f} пациентов и {thousand(e['revenue'])}",
             title_w=11.6, notes=f"""
Расчёт на реальных данных, как на экране «Рассылка». Аудитория: {num(e['audience'])} пациентов с поводом. 80 % ({num(e['test'])}) получают сообщение, 20 % ({num(e['control'])}) в контрольной группе.
Если сообщение поднимет возврат на 5 %, вернутся ещё около {e['extra']:.0f} человек. Медианный чек их визита {num(int(e['check']))} руб., итого около {thousand(e['revenue'])} за одну рассылку. Осторожный диапазон 3–8 %: от {thousand(e['revenue_low'])} до {thousand(e['revenue_high'])}.
Это прогноз. Факт покажет контрольная группа: через 30 дней сравниваем долю вернувшихся в двух группах, разница и есть эффект.
Дорожная карта: пилот на одной клинике, затем прямое подключение к МИС вместо ручной выгрузки, затем мессенджеры и запись онлайн из сообщения.

Вопросы жюри:
- Почему 5 %? Это осторожная оценка для одной рассылки, на экране её можно менять.
- Как делится контрольная группа? По хешу номера пациента: пациент всегда в одной группе, разбиение воспроизводимо.
- Сколько стоит внедрение? Сервер Streamlit и база в облаке, дальше нужен адаптер к МИС.
""")
    picture(s, CHARTS / "economics.png", X0 - 0.05, TOP + 0.05, fit=(7.6, 1.85), align="left", valign="top")
    textbox(s, X0, TOP + 2.0, 7.4, 0.5,
            f"Расчёт: {num(e['test'])} × 5 % прироста возврата × медианный чек {num(int(e['check']))} руб.",
            size=LABEL, color=MUTED)
    figure(s, 9.0, TOP, 3.7, f"+{e['extra']:.0f}", "пациентов вернутся", value_size=TITLE + 6)
    figure(s, 9.0, TOP + 1.25, 3.7, thousand(e["revenue"]).replace(" руб.", ""), "руб. за одну рассылку",
           value_size=TITLE + 6)
    steps = [("Пилот", "рассылка с контрольной группой, через 30 дней сравнить возвраты"),
             ("Подключение к МИС", "медицинская информационная система клиники вместо ручной выгрузки XLS"),
             ("Мессенджеры", "отправка из сервиса и запись онлайн прямо из сообщения")]
    y = TOP + 2.75
    textbox(s, X0, y - 0.05, 4, 0.3, "Дорожная карта", size=LABEL, color=MUTED)
    for i, (head, body) in enumerate(steps):
        x = X0 + i * (XW / 3)
        connector(s, x, y + 0.4, x + XW / 3 - 0.3, y + 0.4, color=ACCENT if i == 0 else LINE)
        textbox(s, x, y + 0.55, XW / 3 - 0.3, 0.4, f"{i + 1}. {head}", bold=True)
        textbox(s, x, y + 0.95, XW / 3 - 0.3, 0.8, body, size=LABEL, color=MUTED)


def s09_demo(prs):
    s = base(prs, "Демо: от списка звонков до карточки пациента", title_w=11.6, notes=f"""
(Видео, около 60 секунд.)
Открываем «Сегодня»: список звонков с причиной и суммой. Открываем карточку пациента: история, сигнал, готовый текст в нужном тоне. Ставим результат звонка, он сохраняется в базе.
Дальше «Клиника» с 3D-картой и «Рассылка» с контрольной группой.
QR слева ведёт на живое демо, можно открыть с телефона прямо сейчас. Если видео не запустится, показываем сайт: {DEMO_URL}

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
    qr = 3.3  # large enough to scan from the back rows
    picture(s, BUILD / "qr-demo.png", X0, vy, w=qr, h=qr)
    textbox(s, X0, vy + qr + 0.3, qr + 0.3, 0.4, "Попробуйте сами", bold=True)
    textbox(s, X0, vy + qr + 0.75, qr + 0.3, 0.4, DEMO_URL.removeprefix("https://").rstrip("/"), size=LABEL,
            color=MUTED)


def s10_custdev(prs):
    c = CUSTDEV["summary"]
    professional_rating = f"{c['professional_rating']:.1f}".replace(".", ",")
    sus_benchmark = 68
    sus_difference = c["sus_score"] - sus_benchmark
    quotes = CUSTDEV["quotes"]
    s = base(prs, None, notes=f"""
Живое демо оценили {c['responses']} участников. В форме было 5 заданий, опросник SUS и оценка профессиональности.
В среднем {c['tasks_avg_clean_pct']} % заданий выполнили без затруднений. SUS {c['sus_score']} из 100. Профессиональность {professional_rating} из 10.
Средний балл SUS {sus_benchmark} получен в выборке из примерно 500 исследований удобства. Источник: Джефф Сауро, MeasuringU, https://measuringu.com/sus/
В первых 8 анкетах троим было непонятно, сохраняется ли статус звонка. Ещё отмечали перегруженность мобильного экрана.

Вопросы жюри:
- Кто отвечал? Среди первых 8 участников 7 студентов, 5 проходили задания с телефона.
- Что поменяли? Явное «Сохранено» у результата звонка и упрощённая мобильная раскладка.
""")
    textbox(s, X0, 1.05, 9.0, 1.1, "CUSTDEV", size=FIGURE + 18, bold=True, spacing=1.0)
    textbox(s, X0, 2.25, 9.0, 0.5, f"{c['responses']} человек прошли 5 заданий в живом демо", size=24, color=MUTED)
    figs = [(str(c["responses"]), "ответов в форме"),
            (f"{c['tasks_avg_clean_pct']} %", "заданий без затруднений"),
            (str(c["sus_score"]), ["SUS из 100", f"{sus_difference:+d} к среднему ({sus_benchmark})"]),
            (professional_rating, "профессиональность из 10")]
    for i, (v, lab) in enumerate(figs):
        figure(s, X0 + i * 2.45, 3.25, 2.45, v, lab)
    textbox(s, X0, 5.35, 9.4, 0.5, f"«{quotes[1].capitalize()}», «{quotes[0].lower()}»", size=BODY,
            color=TEXT, spacing=1.15)
    textbox(s, X0, 5.85, 9.4, 0.8, "В первых 8 анкетах троим было непонятно, сохраняется ли статус звонка",
            size=LABEL, color=MUTED)
    mascot_right(s, "wave", top=3.0, width=2.3)


def s11_team(prs):
    s = base(prs, "Команда, код и демо", notes="""
Роли как в кейсе: руководитель, аналитик, разработчики.
Артём Басянцан: бэкенд и лид, импорт, база, правила. Иван Мирошкин: аналитика, KPI, RFM, ручная сверка цифр. Максим Чибисов: фронтенд и продукт, интерфейс, 3D, презентация.
Слева QR на репозиторий и на живое демо.
Стек: Python 3.13, PostgreSQL 17, SQLAlchemy, pandas, Streamlit, three.js, Streamlit Cloud и Supabase.

Вопросы жюри:
- Что было сложнее всего? Свободные комментарии и названия услуг: правила проверяли на всём архиве.
""")
    for i, (img, cap) in enumerate([("qr-repo.png", "Репозиторий"), ("qr-demo.png", "Демо")]):
        x = X0 + i * 2.25
        picture(s, BUILD / img, x, TOP + 0.05, w=1.9, h=1.9)
        textbox(s, x, TOP + 2.3, 1.9, 0.4, cap, bold=True)
    roles = {"artem": "бэкенд, лид: импорт, база, правила", "ivan": "аналитика: KPI, RFM, сверка цифр",
             "maxim": "фронтенд, продукт: интерфейс, 3D"}
    for i, (name, _role, key, _) in enumerate(TEAM):
        x, y = 5.55 + i * 2.4, TOP + 0.2
        photo = BUILD / f"team-{key}.png"
        if photo.exists():
            picture(s, photo, x, y, w=1.75, h=1.75)
        else:
            shape(s, MSO_SHAPE.OVAL, x, y, 1.75, 1.75, fill=PANEL, line=LINE)
        textbox(s, x, TOP + 2.3, 2.35, 0.4, name, bold=True)
        textbox(s, x, TOP + 2.75, 2.25, 0.8, roles[key], size=LABEL, color=MUTED)


def s12_thanks(prs):
    s = base(prs, None, bg="bg-title.png", notes="""
Спасибо! Готовы к вопросам. Слайд висит, пока отвечаем.
Короткие ответы на частые вопросы есть в заметках к каждому слайду.
""")
    picture(s, ASSETS / "fun" / "approval-kitten.png", X0, 1.25, fit=(5.6, 5.6), align="left")
    textbox(s, 7.0, 2.3, 5.6, 2.0, ["Спасибо", "за внимание!"], size=FIGURE, bold=True, spacing=1.0)
    textbox(s, 7.0, 4.15, 5.0, 0.5, "Ждём ваши вопросы", size=24, color=MUTED)
    picture(s, BUILD / "cat.png", 10.3, 4.6, fit=(2.4, 2.5), align="right", valign="bottom")


def build():
    prepare_assets()
    prs = Presentation()
    prs.slide_width, prs.slide_height = Emu(int(W * 914400)), Emu(int(H * 914400))
    for make in [s01_title, s02_problem, s03_data, s04_features, s05_architecture, s06_rfm, s07_tone, s08_economics,
                 s09_demo, s10_custdev, s11_team, s12_thanks]:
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
