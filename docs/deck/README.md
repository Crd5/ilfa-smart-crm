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
- На слайдах используется Arial. При подготовке PPTX к показу проверяйте, что обычное и полужирное начертания встроены в пакет презентации.
- На графиках нет имён: пациенты по ID, врачи не показываются.
- `custdev.json` хранит итоговые показатели тестирования. `assets/screens/rfm3d-site.png` содержит скриншот 3D с сайта. Мем с котёнком и иллюстрация рыжего кота для финального слайда лежат в `assets/fun/`.
- Слайд 9 берёт ролик из `docs/ilfa-demo.mp4`, а кадр для PDF из `assets/screens/demo-poster.png`.
