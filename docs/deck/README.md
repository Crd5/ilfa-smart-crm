# Презентация

Сборка из корня репозитория (нужны PostgreSQL с архивом, LibreOffice и poppler):

```bash
pip install matplotlib python-pptx "qrcode[pil]"   # плюс requirements.txt
python -m docs.deck.make_charts    # графики из БД -> assets/charts, цифры -> facts.json
python docs/deck/build_deck.py     # docs/ilfa-pitch.pptx, docs/ilfa-pitch.pdf, render/slide-NN.png
```

- `assets/gen/*_raw.png`: позы маскота (ChatGPT, прозрачный фон), `assets/dsclub-logo-src.png`: логотип клуба.
- Фото команды: положить `assets/team/artem.png`, `ivan.png`, `maxim.png` (квадрат), сборщик подхватит сам.
- Шрифт только Arial (в PDF встраивается метрически совместимый Liberation Sans).
- На графиках нет имён: пациенты по ID, врачи не показываются.
