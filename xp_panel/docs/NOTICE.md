# Компоненты и лицензии

DropDesk XP — независимое локальное приложение. Оно не поставляется Valve и не включает клиент CS2, игровые ресурсы, сторонних игровых ботов или готовые веса нейросетей. Названия CS2 и Steam относятся к продуктам их правообладателей.

## Ресурсы

- Данные [Tesseract tessdata_fast](https://github.com/tesseract-ocr/tessdata_fast) для английского и русского языков получены из пакетов Debian. См. `licenses/tessdata.txt` и `licenses/Apache-2.0.txt`.
- [Manrope](https://github.com/google/fonts/tree/main/ofl/manrope) и [JetBrains Mono](https://github.com/google/fonts/tree/main/ofl/jetbrainsmono) распространяются по SIL Open Font License 1.1. В комплекте статические варианты исходных шрифтов, созданные FontTools для стабильного отображения толщины. Уведомления находятся в `licenses/Manrope.txt` и `licenses/JetBrainsMono.txt`.
- Иконки [Lucide](https://lucide.dev/license) взяты из набора, использованного в DropDesk. Включены выбранные SVG-контуры. Значок приложения основан на контуре crosshair. См. `licenses/Lucide.txt`.
- Демоизображения генерируются программой. Это не снимки чужих игровых сеансов.

## Исполняемый комплект

Точные версии Python-пакетов закреплены в `requirements.txt` и `requirements-build.txt` в исходном коде. Основные компоненты — [CPython](https://www.python.org/downloads/), [PySide6 и Qt 6.8.3](https://doc.qt.io/qtforpython-6/licenses.html), [OpenCV](https://opencv.org/license/), [NumPy](https://numpy.org/), [MSS](https://github.com/BoboTiG/python-mss), [Pillow](https://python-pillow.org/), [tesserocr](https://github.com/sirfz/tesserocr), [Tesseract](https://github.com/tesseract-ocr/tesseract), [ONNX](https://onnx.ai/) и [ONNX Runtime](https://onnxruntime.ai/).

Qt и PySide6 используются динамически с доступным вариантом лицензии LGPLv3. В поставке DLL остаются отдельными и заменяемыми совместимыми сборками. [Исходники Qt 6.8.3](https://download.qt.io/archive/qt/6.8/6.8.3/single/) и [исходники Qt for Python 6.8.3](https://code.qt.io/cgit/pyside/pyside-setup.git/tree/?h=6.8.3) доступны у проекта Qt. Библиотеки не модифицировались. Тексты LGPL и GPL приложены. Приложение не ограничивает замену библиотек или исследование для отладки их изменений в пределах соответствующих лицензий.

Видеоввод OpenCV использует поставляемую с ним библиотеку FFmpeg. Уведомления о компонентах OpenCV приложены к бинарной сборке. См. также [исходники FFmpeg](https://ffmpeg.org/download.html), [OpenCV Python](https://github.com/opencv/opencv-python) и [условия распространения PyInstaller](https://pyinstaller.org/en/stable/license.html). Библиотеки среды выполнения Microsoft Visual C++ предоставляются с Windows-пакетами зависимостей.

Сценарий PyInstaller собирает доступные файлы лицензий и уведомлений пакетов в `_internal/licenses`. Копии лицензий на ресурсы в исходном дереве находятся в `xp_panel/licenses`. Описание компонентов не заменяет полные тексты лицензий.
