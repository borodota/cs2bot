# DropDesk для Windows 11 / 10 x64

## [Скачать приложение DropDesk.exe для Windows 11 x64](https://github.com/borodota/cs2bot/raw/refs/heads/test/dropdesk-windows/downloads/DropDesk.exe)

[Файл на GitHub](downloads/DropDesk.exe) · [SHA-256](downloads/SHA256SUMS) · [Инструкция для CS2](docs/PRACTICE.md) · [Разбор 11 этапов](docs/FEASIBILITY.md)

**Версия 0.1, ранняя сборка.** Файл находится в ветке `test/dropdesk-windows` в папке `downloads`. Если открыта `main`, перейдите в [тестовую ветку](https://github.com/borodota/cs2bot/tree/test/dropdesk-windows). Если на странице файла отображается «View raw», нажмите **Download raw file**.

1. Сохраните `DropDesk.exe` и откройте двойным щелчком. Устанавливать Go, Node.js и Python для запуска не нужно. Нужен системный [Microsoft Edge WebView2 Runtime](https://developer.microsoft.com/microsoft-edge/webview2/), обычно уже установленный в Windows 11.
2. На вкладке **«Полигон»** нажмите **«Старт»**. Зелёный Scout сам передвигается, находит цели, прицеливается, стреляет, перезаряжается и возрождается. Это отдельная симуляция внутри приложения. Пароль Steam не нужен.
3. Меняйте скорость, ставьте на паузу, смотрите счёт. Круговая стрелка повторяет сценарий с теми же начальными условиями. Остановите бой для смены карты, навыка, стиля, числа бойцов и времени.
4. Для локального матча **в самой CS2** откройте «Тренировка CS2». Закройте игру перед установкой профиля. Нажмите «Установить Scout», выберите папку «Counter-Strike Global Offensive» и следуйте подсказкам. [Подробная инструкция и удаление](docs/PRACTICE.md).

Приложение не подписано сертификатом. Перед запуском сравните вывод `Get-FileHash .\DropDesk.exe -Algorithm SHA256` в PowerShell с контрольной суммой. Не отключайте защиту Windows. Не присылайте логины, пароли, коды и maFile.

## Установка только профиля тренировки без приложения

**[Скачать Scout для локального DM](https://github.com/borodota/cs2bot/raw/refs/heads/test/dropdesk-windows/downloads/Scout-local-DM.zip)** · **[Пошаговая инструкция](docs/PRACTICE.md)** · [Возможности и ограничения](docs/FEASIBILITY.md)

1. Закройте игру и объедините папку `game` из архива с папкой `game` в каталоге CS2.
2. Запустите CS2. В консоли из главного меню выполните `game_type 1; game_mode 2; sv_lan 1; map de_dust2`.
3. После загрузки локальной карты выполните `exec dropdesk_dm`. Для сравнения со штатным ИИ используйте `exec dropdesk_stock`.

Экспериментальная конфигурация управляет серверными ботами. Она не играет за аккаунт в публичном подборе, не получает XP и не использует maFile. Загрузка дерева внутри живой CS2 пока не проверена.

## Сборка из кода

Установите Go 1.26 и Node.js 24 с npm. В каталоге исходников выполните `build.cmd`. Сборка запускает тесты и создаёт `downloads\DropDesk.exe`. Для воспроизводимого теста симуляции используйте `npm run bench`.
