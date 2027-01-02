"""All texts shown to the user, in English, Russian and Ukrainian."""

import os
import subprocess
import sys
import unicodedata

LANGS = ("en", "ru", "uk")

# key: (English, Russian, Ukrainian)
TEXTS = {
    # table
    "col_name": ("Name", "Название", "Назва"),
    "col_host": ("Host", "Узел", "Вузол"),
    "col_type": ("Check", "Проверка", "Перевірка"),
    "col_status": ("Status", "Статус", "Статус"),
    "col_since": ("Since", "Статус с", "Статус з"),
    "col_details": ("Details", "Подробности", "Подробиці"),
    "st_ok": ("OK", "OK", "OK"),
    "st_fail": ("FAIL", "СБОЙ", "ЗБІЙ"),
    "st_wait": ("waiting", "ожидание", "очікування"),
    "st_off": ("off", "отключён", "вимкнено"),
    "st_invalid": ("file error", "ошибка в файле", "помилка у файлі"),
    "ms": ("{ms} ms", "{ms} мс", "{ms} мс"),
    "list_empty": ("The list is empty: {path}", "Список пуст: {path}", "Список порожній: {path}"),
    # results of checks
    "reply": ("reply", "есть ответ", "є відповідь"),
    "no_reply": ("no reply", "нет ответа", "немає відповіді"),
    "no_ping": (
        "the ping program is not installed",
        "программа ping не установлена",
        "програму ping не встановлено",
    ),
    "port_open": ("port is open", "порт открыт", "порт відкрито"),
    "http": ("{code} {reason}", "{code} {reason}", "{code} {reason}"),
    "dns": ("{text}", "{text}", "{text}"),
    "no_name": ("name not found", "имя не найдено", "ім'я не знайдено"),
    "no_ptr": ("no name for this address", "у адреса нет имени", "адреса не має імені"),
    "dns_down": ("DNS server does not answer", "DNS-сервер не отвечает", "DNS-сервер не відповідає"),
    "timeout": ("timed out", "время ожидания истекло", "час очікування вичерпано"),
    "refused": ("connection refused", "соединение отклонено", "з'єднання відхилено"),
    "reset": ("connection closed", "соединение разорвано", "з'єднання розірвано"),
    "unreachable": ("host unreachable", "узел недоступен", "вузол недосяжний"),
    "bad_cert": ("certificate: {text}", "сертификат: {text}", "сертифікат: {text}"),
    "tls_error": ("TLS error: {text}", "ошибка TLS: {text}", "помилка TLS: {text}"),
    "bad_reply": (
        "not an HTTP reply: {text}",
        "ответ не по HTTP: {text}",
        "відповідь не за HTTP: {text}",
    ),
    "error": ("error: {text}", "ошибка: {text}", "помилка: {text}"),
    # mistakes in the config
    "err_quote": ("closing quote is missing", "нет закрывающей кавычки", "немає закривальних лапок"),
    "err_need_kind": (
        "write a host and a check: ping, http, https, port:N or dns",
        "нужны узел и проверка: ping, http, https, port:N или dns",
        "потрібні вузол і перевірка: ping, http, https, port:N або dns",
    ),
    "err_url": (
        "write a host name, not a URL: {value}",
        "нужно имя узла, а не URL: {value}",
        "потрібне ім'я вузла, а не URL: {value}",
    ),
    "err_host": ("bad host name: {value}", "неверное имя узла: {value}", "хибне ім'я вузла: {value}"),
    "err_host_port": (
        "the port goes with the check, as in https:8443: {value}",
        "порт указывают в проверке, например https:8443: {value}",
        "порт вказують у перевірці, наприклад https:8443: {value}",
    ),
    "err_kind": (
        "unknown check: {value}",
        "неизвестная проверка: {value}",
        "невідома перевірка: {value}",
    ),
    "err_port": (
        "port must be 1 to 65535: {value}",
        "порт должен быть от 1 до 65535: {value}",
        "порт має бути від 1 до 65535: {value}",
    ),
    "err_no_port": (
        "{kind} has no port",
        "у проверки {kind} нет порта",
        "перевірка {kind} не має порту",
    ),
    "err_need_port": (
        "a port number is needed, as in port:22",
        "нужен номер порта, например port:22",
        "потрібен номер порту, наприклад port:22",
    ),
    "err_option": (
        "this option does not fit here: {value}",
        "параметр здесь не подходит: {value}",
        "параметр тут не підходить: {value}",
    ),
    "err_interval": (
        "interval must be {low} to {high} s: {value}",
        "интервал должен быть от {low} до {high} с: {value}",
        "інтервал має бути від {low} до {high} с: {value}",
    ),
    "err_timeout": (
        "timeout must be {low} to {high} s: {value}",
        "таймаут должен быть от {low} до {high} с: {value}",
        "тайм-аут має бути від {low} до {high} с: {value}",
    ),
    "err_yes_no": (
        "{option} must be yes or no: {value}",
        "параметр {option} может быть только yes или no: {value}",
        "параметр {option} може бути лише yes або no: {value}",
    ),
    "err_expect": (
        "expected code looks like 200, 200,204 or 2xx: {value}",
        "ожидаемый код пишут как 200, 200,204 или 2xx: {value}",
        "очікуваний код пишуть як 200, 200,204 або 2xx: {value}",
    ),
    "err_path": (
        "path must start with / and have no spaces: {value}",
        "путь начинается с / и не содержит пробелов: {value}",
        "шлях починається з / і не містить пробілів: {value}",
    ),
    "err_setting": (
        "unknown setting: @{value}",
        "неизвестная настройка: @{value}",
        "невідоме налаштування: @{value}",
    ),
    "err_choice": (
        "bad value “{value}”, possible: {choices}",
        "неверное значение «{value}», возможные: {choices}",
        "хибне значення «{value}», можливі: {choices}",
    ),
    "err_autostart": (
        "cannot set up the start with the system: {text}",
        "не удалось настроить автозагрузку: {text}",
        "не вдалося налаштувати автозапуск: {text}",
    ),
    "err_autostart_gui": (
        "there is no graphical interface here, only the console version can start",
        "здесь нет графики, можно запускать только консольную версию",
        "тут немає графіки, можна запускати лише консольну версію",
    ),
    "err_autostart_tmux": (
        "without a desktop the console version runs in tmux: install tmux first",
        "без графики консольная версия работает в tmux: сначала установите tmux",
        "без графіки консольна версія працює в tmux: спершу встановіть tmux",
    ),
    "err_autostart_linger": (
        "the system wants an administrator: run “{command}” and try again",
        "нужны права администратора: выполните «{command}» и повторите",
        "потрібні права адміністратора: виконайте «{command}» і повторіть",
    ),
    "err_autostart_systemd": (
        "without a desktop this needs systemd, which is not running here",
        "без графики для этого нужен systemd, здесь он не работает",
        "без графіки для цього потрібен systemd, тут він не працює",
    ),
    "err_awake": (
        "this system does not let Pingboard keep it awake",
        "система не позволяет Pingboard запретить засыпание",
        "система не дозволяє Pingboard заборонити засинання",
    ),
    "err_font": (
        "font size must be auto, fit or {low} to {high}: {value}",
        "размер шрифта может быть auto, fit или от {low} до {high}: {value}",
        "розмір шрифту може бути auto, fit або від {low} до {high}: {value}",
    ),
    "err_sound": (
        "a sound name or a file is needed, without “ #”: {value}",
        "нужно имя звука или файл, без « #»: {value}",
        "потрібна назва звуку або файл, без « #»: {value}",
    ),
    "err_empty_header": ("the header is empty", "заголовок пуст", "заголовок порожній"),
    # files
    "file_error": (
        "Cannot read {path}: {text}",
        "Не удалось прочитать {path}: {text}",
        "Не вдалося прочитати {path}: {text}",
    ),
    "write_error": (
        "Cannot write {path}: {text}",
        "Не удалось записать {path}: {text}",
        "Не вдалося записати {path}: {text}",
    ),
    "not_utf8": ("the file is not in UTF-8", "файл не в кодировке UTF-8", "файл не в кодуванні UTF-8"),
    "not_found": ("file not found", "файл не найден", "файл не знайдено"),
    # notifications
    "note_down": ("Down: {names}", "Недоступны: {names}", "Недоступні: {names}"),
    "note_up": ("Up again: {names}", "Снова доступны: {names}", "Знову доступні: {names}"),
    "note_more": ("{names} and {count} more", "{names} и ещё {count}", "{names} та ще {count}"),
    "popup_down": ("Down", "Недоступны", "Недоступні"),
    "popup_up": ("Up again", "Снова доступны", "Знову доступні"),
    "popup_more": ("and {count} more", "и ещё {count}", "та ще {count}"),
    "sound_missing": (
        "Sound file not found: {path}",
        "Звуковой файл не найден: {path}",
        "Звуковий файл не знайдено: {path}",
    ),
    "sound_failed": (
        "This sound cannot be played: {path}",
        "Не удалось воспроизвести звук: {path}",
        "Не вдалося відтворити звук: {path}",
    ),
    "sound_no_player": (
        "No program to play sounds: install pipewire, pulseaudio-utils or alsa-utils",
        "Нет программы для звука: установите pipewire, pulseaudio-utils или alsa-utils",
        "Немає програми для звуку: встановіть pipewire, pulseaudio-utils або alsa-utils",
    ),
    # editing
    "file_changed": (
        "The file was changed by another program and has been read again. Repeat the edit.",
        "Файл изменён другой программой и прочитан заново. Повторите правку.",
        "Файл змінено іншою програмою і прочитано знову. Повторіть редагування.",
    ),
    "reloaded": ("The file was read again", "Файл прочитан заново", "Файл прочитано знову"),
    "t_add": ("New check", "Новая проверка", "Нова перевірка"),
    "t_edit": ("Edit check", "Изменить проверку", "Змінити перевірку"),
    "t_header": ("Group header", "Заголовок группы", "Заголовок групи"),
    "t_raw": ("Fix the line", "Исправить строку", "Виправити рядок"),
    "t_settings": ("Settings", "Настройки", "Налаштування"),
    "t_delete": ("Delete the row?", "Удалить строку?", "Видалити рядок?"),
    "t_autostart": (
        "Start with the system?",
        "Включить автозагрузку?",
        "Увімкнути автозапуск?",
    ),
    "t_help": ("Keys", "Клавиши", "Клавіші"),
    "blank_row": ("blank line", "пустая строка", "порожній рядок"),
    "f_host": ("Host", "Узел", "Вузол"),
    "f_kind": ("Check", "Проверка", "Перевірка"),
    "f_port": ("Port", "Порт", "Порт"),
    "f_name": ("Name", "Название", "Назва"),
    "f_path": ("Path", "Путь", "Шлях"),
    "f_expect": ("Expected code", "Ожидаемый код", "Очікуваний код"),
    "f_verify": ("Verify certificate", "Проверять сертификат", "Перевіряти сертифікат"),
    "f_enabled": ("Check this host", "Проверять узел", "Перевіряти вузол"),
    "f_interval": ("Interval, s", "Интервал, с", "Інтервал, с"),
    "f_timeout": ("Timeout, s", "Таймаут, с", "Тайм-аут, с"),
    "f_title": ("Text", "Текст", "Текст"),
    "f_raw": ("Line", "Строка", "Рядок"),
    "f_lang": ("Language", "Язык", "Мова"),
    "f_theme": ("Theme", "Тема", "Тема"),
    "f_font_size": ("Font size", "Размер шрифта", "Розмір шрифту"),
    "f_notify": ("Notifications", "Уведомления", "Сповіщення"),
    "f_sound_down": ("Sound: down", "Звук сбоя", "Звук збою"),
    "f_sound_up": ("Sound: up again", "Звук восстановления", "Звук відновлення"),
    "f_autostart": ("Start with the system", "Автозагрузка", "Автозапуск"),
    "f_awake": ("Keep awake", "Не давать засыпать", "Не давати засинати"),
    "f_log": ("Log", "Журнал", "Журнал"),
    "h_host": ("name or IP address", "имя или IP-адрес", "ім'я або IP-адреса"),
    "h_port": (
        "1 to 65535; empty for HTTP: 80, for HTTPS: 443",
        "от 1 до 65535; пусто для HTTP: 80, для HTTPS: 443",
        "від 1 до 65535; порожньо для HTTP: 80, для HTTPS: 443",
    ),
    "h_name": ("optional, shown before the host", "необязательно, видно перед узлом", "необов'язково, видно перед вузлом"),
    "h_expect": ("200, 200,204 or 2xx; empty: 2xx,3xx", "200, 200,204 или 2xx; пусто: 2xx,3xx", "200, 200,204 або 2xx; порожньо: 2xx,3xx"),
    "h_own": ("empty: as in the settings", "пусто: как в настройках", "порожньо: як у налаштуваннях"),
    "h_sound": (
        "choose a sound or give a file, best of all .wav",
        "выберите звук или укажите файл, лучше всего .wav",
        "виберіть звук або вкажіть файл, найкраще .wav",
    ),
    "h_autostart": (
        "what opens by itself when you log in",
        "что открывать само при входе в систему",
        "що відкривати автоматично під час входу в систему",
    ),
    "h_awake": (
        "while Pingboard is running, also when hidden",
        "пока Pingboard работает, даже скрытым",
        "поки Pingboard працює, навіть прихованим",
    ),
    "ask_console": (
        "The console version will run in the background, in tmux. To see it: {command}",
        "Консольная версия будет работать в фоне, в tmux. Посмотреть её: {command}",
        "Консольна версія працюватиме у фоні, в tmux. Переглянути її: {command}",
    ),
    "h_font": (
        "for the list in the window, not in the console",
        "для списка в окне, на консоль не влияет",
        "для списку у вікні, на консоль не впливає",
    ),
    "h_log": (
        "on, off or a file name",
        "on (включён), off (выключен) или имя файла",
        "on (увімкнено), off (вимкнено) або ім'я файлу",
    ),
    "ch_verify_yes": ("yes", "да", "так"),
    "ch_verify_no": ("no", "нет", "ні"),
    "h_enabled": (
        "no: stays in the list, but is not checked",
        "нет: остаётся в списке, но не проверяется",
        "ні: лишається у списку, але не перевіряється",
    ),
    "ch_enabled_yes": ("yes", "да", "так"),
    "ch_enabled_no": ("no", "нет", "ні"),
    "ch_lang_auto": ("as in the system", "как в системе", "як у системі"),
    "ch_lang_en": ("English", "English", "English"),
    "ch_lang_ru": ("Русский", "Русский", "Русский"),
    "ch_lang_uk": ("Українська", "Українська", "Українська"),
    "ch_theme_auto": ("automatic", "автоматически", "автоматично"),
    "ch_theme_light": ("light", "светлая", "світла"),
    "ch_theme_dark": ("dark", "тёмная", "темна"),
    "ch_awake_off": ("off", "выключено", "вимкнено"),
    "ch_awake_system": ("the computer", "компьютеру", "комп'ютеру"),
    "ch_awake_screen": ("the computer and the screen", "компьютеру и экрану", "комп'ютеру й екрану"),
    "ch_autostart_off": ("off", "выключена", "вимкнено"),
    "ch_autostart_window": ("graphical version", "графическая версия", "графічна версія"),
    "ch_autostart_console": ("console version", "консольная версия", "консольна версія"),
    "no_gui": ("no graphics here", "нет графики", "немає графіки"),
    "ch_font_size_auto": ("normal", "обычный", "звичайний"),
    "ch_font_size_fit": ("fit the window", "по размеру окна", "за розміром вікна"),
    "ch_notify_off": ("off", "выключены", "вимкнено"),
    "ch_notify_sound": ("sound", "звук", "звук"),
    "ch_notify_popup": ("pop-up", "окошко", "віконце"),
    "ch_notify_system": ("system message", "системное сообщение", "системне повідомлення"),
    "ch_notify_sound,popup": ("sound and pop-up", "звук и окошко", "звук і віконце"),
    "ch_notify_sound,system": (
        "sound and system message", "звук и системное сообщение", "звук і системне повідомлення"),
    "ch_notify_all": ("all", "всё вместе", "усе разом"),
    "ch_sound_own": ("as in the settings", "как в настройках", "як у налаштуваннях"),
    "ch_sound_off": ("no sound", "без звука", "без звуку"),
    "ch_sound_beep": ("system sound", "системный сигнал", "системний сигнал"),
    "ch_sound_alarm": ("alarm", "тревога", "тривога"),
    "ch_sound_drop": ("drop", "падение", "падіння"),
    "ch_sound_buzz": ("buzz", "гудок", "гудок"),
    "ch_sound_chime": ("chime", "перезвон", "передзвін"),
    "ch_sound_rise": ("rise", "подъём", "підйом"),
    "ch_sound_ping": ("ping", "звонок", "дзвінок"),
    # console interface
    "form_keys": (
        "Enter save  Esc cancel  ↑↓ field  ←→ choice",
        "Enter сохранить  Esc отмена  ↑↓ поле  ←→ выбор",
        "Enter зберегти  Esc скасувати  ↑↓ поле  ←→ вибір",
    ),
    "h_listen": (
        "←→ choose, or type a .wav file name; F2 listen",
        "←→ выбор или введите имя файла .wav; F2 послушать",
        "←→ вибір або введіть ім'я файлу .wav; F2 послухати",
    ),
    "confirm_keys": ("Enter yes  Esc no", "Enter да  Esc нет", "Enter так  Esc ні"),
    "footer": (
        "? help  q quit  a add  Enter edit  d delete  K/J move  r check all  s settings",
        "? справка  q выход  a новая  Enter правка  d удалить  K/J сдвиг  r проверить",
        "? довідка  q вихід  a нова  Enter правка  d видалити  K/J зсув  r перевірити",
    ),
    "empty_hint": (
        "The list is empty. Press a to add a check.",
        "Список пуст. Нажмите a, чтобы добавить проверку.",
        "Список порожній. Натисніть a, щоб додати перевірку.",
    ),
    "k_add": ("add a check below", "добавить проверку ниже", "додати перевірку нижче"),
    "k_blank": ("add a blank line below", "добавить пустую строку ниже", "додати порожній рядок нижче"),
    "k_header": ("add a group header below", "добавить заголовок группы ниже", "додати заголовок групи нижче"),
    "k_edit": ("edit the row", "изменить строку", "змінити рядок"),
    "k_delete": ("delete the row", "удалить строку", "видалити рядок"),
    "k_move": ("move the row up or down", "сдвинуть строку вверх или вниз", "зсунути рядок угору або вниз"),
    "k_all": ("check everything now", "проверить всё сейчас", "перевірити все зараз"),
    "k_one": ("check this row now", "проверить эту строку сейчас", "перевірити цей рядок зараз"),
    "k_toggle": ("switch the row off or on", "отключить или включить строку", "вимкнути або увімкнути рядок"),
    "k_settings": ("settings", "настройки", "налаштування"),
    "k_quit": ("quit", "выход", "вихід"),
    "k_space": ("Space", "Пробел", "Пробіл"),
    # graphical interface
    "g_add": ("Add", "Добавить", "Додати"),
    "g_blank": ("Blank line", "Пустая строка", "Порожній рядок"),
    "g_header": ("Header", "Заголовок", "Заголовок"),
    "g_edit": ("Edit", "Изменить", "Змінити"),
    "g_delete": ("Delete", "Удалить", "Видалити"),
    "g_up": ("Move up", "Выше", "Вище"),
    "g_down": ("Move down", "Ниже", "Нижче"),
    "g_all": ("Check all", "Обновить", "Оновити"),
    "g_one": ("Check this row", "Проверить строку", "Перевірити рядок"),
    "g_off": ("Switch off", "Отключить", "Вимкнути"),
    "g_on": ("Switch on", "Включить", "Увімкнути"),
    "g_larger": ("Larger font", "Крупнее шрифт", "Більший шрифт"),
    "g_smaller": ("Smaller font", "Мельче шрифт", "Менший шрифт"),
    "g_settings": ("Settings", "Настройки", "Налаштування"),
    "g_sounds": ("Sounds", "Звуки", "Звуки"),
    "g_save": ("Save", "Сохранить", "Зберегти"),
    "g_cancel": ("Cancel", "Отмена", "Скасувати"),
    "no_tray": (
        "For an icon in the tray install python-pystray (python3-pystray)",
        "Чтобы появился значок в трее, установите python-pystray (python3-pystray)",
        "Щоб з'явився значок у треї, установіть python-pystray (python3-pystray)",
    ),
    "tray_open": ("Open Pingboard", "Открыть Pingboard", "Відкрити Pingboard"),
    "tray_quit": ("Quit", "Выход", "Вихід"),
    "g_empty": (
        "The list is empty. Press “Add”.",
        "Список пуст. Нажмите «Добавить».",
        "Список порожній. Натисніть «Додати».",
    ),
    # command line
    "cli_about": (
        "Watches hosts: ping, HTTP/HTTPS, TCP port, DNS.",
        "Следит за узлами: ping, HTTP/HTTPS, TCP-порт, DNS.",
        "Стежить за вузлами: ping, HTTP/HTTPS, TCP-порт, DNS.",
    ),
    "cli_config": (
        "config file (default: {path})",
        "файл конфигурации (по умолчанию: {path})",
        "файл конфігурації (типово: {path})",
    ),
    "cli_once": (
        "check once, print a table and exit: 0 all OK, 1 failures, 2 config error",
        "проверить один раз, вывести таблицу и выйти: 0 всё в порядке, 1 есть сбои, 2 ошибка конфигурации",
        "перевірити один раз, вивести таблицю й вийти: 0 усе гаразд, 1 є збої, 2 помилка конфігурації",
    ),
    "cli_tray": (
        "open the graphical interface hidden in the tray",
        "открыть графический интерфейс свёрнутым в трей",
        "відкрити графічний інтерфейс згорнутим у трей",
    ),
    "cli_gui": ("open the graphical interface", "открыть графический интерфейс", "відкрити графічний інтерфейс"),
    "cli_lang": ("interface language", "язык интерфейса", "мова інтерфейсу"),
    "cli_version": ("show the version", "показать версию", "показати версію"),
    "cli_no_curses": (
        "The console interface needs the windows-curses package. Without it, use --once.",
        "Консольному интерфейсу нужен пакет windows-curses. Без него доступен режим --once.",
        "Консольному інтерфейсу потрібен пакет windows-curses. Без нього доступний режим --once.",
    ),
    "cli_no_terminal": (
        "The console interface needs a terminal. For scripts use --once.",
        "Консольному интерфейсу нужен терминал. Для скриптов есть режим --once.",
        "Консольному інтерфейсу потрібен термінал. Для скриптів є режим --once.",
    ),
    "cli_no_tk": (
        "The graphical interface needs tkinter. Install the python3-tk package (Linux) or python-tk (Homebrew).",
        "Графическому интерфейсу нужен tkinter. Установите пакет python3-tk (Linux) или python-tk (Homebrew).",
        "Графічному інтерфейсу потрібен tkinter. Встановіть пакет python3-tk (Linux) або python-tk (Homebrew).",
    ),
    "cli_no_display": (
        "Cannot open a window: {text}",
        "Не удалось открыть окно: {text}",
        "Не вдалося відкрити вікно: {text}",
    ),
}


def printable(text):
    """Servers choose some of these texts: keep escape codes off the terminal."""
    return "".join(c if c.isprintable() else " " for c in str(text))


class Translator:
    def __init__(self, lang="auto"):
        self.lang = lang if lang in LANGS else system_language()
        self._column = LANGS.index(self.lang)

    def __call__(self, key, **params):
        clean = {name: printable(value) for name, value in params.items()}
        return TEXTS[key][self._column].format(**clean).strip()

    def result(self, result):
        """Details of a finished check, with the time it took."""
        text = self(result.key, **result.params)
        if result.ms is None:
            return text
        ms = f"{result.ms:.0f}" if result.ms >= 10 else f"{result.ms:.1f}"
        return f"{text}, {self('ms', ms=ms)}"

    def error(self, error):
        """A ConfigError."""
        return self(error.key, **error.params)

    def file_error(self, path, error, key="file_error"):
        if isinstance(error, UnicodeError):
            text = self("not_utf8")
        elif isinstance(error, FileNotFoundError):
            text = self("not_found")
        else:
            text = getattr(error, "strerror", None) or error
        return self(key, path=path, text=text)


def width(text):
    """Columns the text takes in a terminal."""
    return sum(
        0 if unicodedata.combining(c) else 2 if unicodedata.east_asian_width(c) in "WF" else 1
        for c in text
    )


def clip(text, columns):
    """Shorten to the given number of columns, marking the cut."""
    if width(text) <= columns:
        return text
    while text and width(text) > columns - 1:
        text = text[:-1]
    return text + "…" if columns > 0 else ""


def pad(text, columns):
    return text + " " * (columns - width(text))


def _known(code):
    code = code.strip().strip('"').lower()[:2]
    return code if code in LANGS else None


def system_language():
    if sys.platform == "win32":
        import ctypes

        primary = ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF
        return {0x19: "ru", 0x22: "uk"}.get(primary, "en")
    for name in ("LC_ALL", "LC_MESSAGES", "LANG"):
        value = os.environ.get(name, "")
        if value and value.split(".")[0] not in ("C", "POSIX"):
            return _known(value) or "en"
    if sys.platform == "darwin":  # started from Finder: no LANG there
        try:
            output = subprocess.run(
                ["defaults", "read", "-g", "AppleLanguages"],
                capture_output=True, text=True, timeout=5,
            ).stdout
        except (OSError, subprocess.SubprocessError):
            return "en"
        for line in output.splitlines():
            if _known(line):
                return _known(line)
    return "en"
