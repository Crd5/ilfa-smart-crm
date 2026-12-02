# Презентация

Сборка из корня репозитория (нужны PostgreSQL с архивом, LibreOffice и poppler):

```bash
pip install matplotlib python-pptx "qrcode[pil]"   # плюс requirements.txt
python -m docs.deck.make_charts    # графики из БД -> assets/charts, цифры -> facts.json
python docs/deck/build_deck.py     # docs/ilfa-pitch.pptx, docs/ilfa-pitch.pdf, render/slide-NN.png
```

- `assets/gen/*_raw.png`: позы маскота (ChatGPT, прозрачный фон). `assets/dsclub-logo.png`: логотип клуба, отрисован из `ds-club-logo.svg`.
- Фото команды: `assets/team/artem.*`, `ivan.*`, `maxim.*`, сборщик сам обрежет в круг.
- Дизайн-система: тёмный пиксельный фон, поля 0,75 дюйма, текст 34, 18 и 13 pt, одна мысль на слайд. Пояснения только в заметках спикера.
- Шрифт только Arial (в PDF встраивается метрически совместимый Liberation Sans).
- На графиках нет имён: пациенты по ID, врачи не показываются.
- Раунд 3: `custdev.json` (сводка формы), `assets/screens/rfm3d-site.png` (скриншот 3D с сайта), `assets/fun/` (шаблон мема Drake и кот из выигрышной презентации, подписи мема рисует сборщик).
