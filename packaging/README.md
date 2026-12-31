# Сборка пакетов

| Система | Что получается | Команда |
|---|---|---|
| Debian 13+, Ubuntu 24.04+ | `pingboard_ВЕРСИЯ-1_all.deb` | `packaging/linux/build.sh debian:trixie` |
| Fedora | `pingboard-ВЕРСИЯ-1.fcNN.noarch.rpm` | `packaging/linux/build.sh fedora:latest` |
| Arch Linux | пакет и файлы для AUR | `packaging/linux/build.sh archlinux:latest` |
| macOS | `pingboard-ВЕРСИЯ-АРХИТЕКТУРА.pkg` и `pingboard-ВЕРСИЯ-macos-АРХИТЕКТУРА.zip` | `python packaging/build.py pkg` |
| Homebrew | cask `dist/recipes/homebrew/pingboard.rb` | `python packaging/build.py cask`, когда в `dist` лежат zip для обеих архитектур |
| Windows | каталог `dist/pingboard` | `python packaging/build.py app` |

Сначала всегда `python packaging/build.py source`: команда делает архив исходников и подставляет в
рецепты версию, адрес и контрольную сумму. Готовые рецепты лежат в `dist/recipes`. Файлы в
`packaging` служат шаблонами.

Сборка для Linux идёт в контейнере и требует docker. Скрипт собирает пакет, устанавливает его там же
и прогоняет тесты на установленной программе. Результат лежит в `dist/ИМЯ-ОБРАЗА`.

Для `app` и `pkg` нужны `truststore` и `pyinstaller`.

## Выпуск версии

1. Один раз: вписать адрес репозитория в `[project.urls]` файла `pyproject.toml`.
2. Поднять версию в `src/pingboard/__init__.py`.
3. Отправить метку `vВЕРСИЯ`. GitHub Actions соберёт все пакеты и создаст выпуск.
4. **AUR**: взять `PKGBUILD` и `.SRCINFO` из артефакта `linux-archlinux-latest` и отправить в
   `ssh://aur@aur.archlinux.org/pingboard.git`.
5. **Homebrew**: положить `pingboard.rb` со страницы выпуска в `Casks/` репозитория
   `make-root/homebrew-pingboard`. Установка: `brew install --cask make-root/pingboard/pingboard`.

Рецепты AUR и Homebrew скачивают архив со страницы выпуска, поэтому до шага 3 не работают.

## Ограничения

- Пакет macOS работает на той версии macOS, для которой собран Python, и новее. С Python из Homebrew
  это версия текущей системы, с Python с python.org (как в GitHub Actions) подходят и более старые.
- Пакет macOS не подписан. При первом запуске его надо разрешить в «Системных настройках», в разделе
  «Конфиденциальность и безопасность».
- Debian 12 и Ubuntu 22.04 не подходят: там Python старше 3.12.
