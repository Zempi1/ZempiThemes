# Zempi Themes

Официальный публичный каталог тем и полных профилей оформления для **Zempi Optimization**.

Что входит в каждую тему (пресет):
- **Палитра и цвета** (`themeId`, `autoMatchTheme`, `syncThemeWithWindows`)
- **Фон и стекло** (`backgroundPreset`, `backgroundFitMode`, `glassOpacity`, `backgroundDim`, `pureTransparentMode`, а в `.zempi-theme` — ещё и своё фоновое изображение до 6 МБ)
- **Шрифт интерфейса** (`fontFamilyName`)
- **Звуковая схема отклика** (`soundMode`, `soundVolume`)
- **Настройки живого движка** (`enablePhotoLiveEffect`, `pauseAnimationInTray`, `autoPauseLiveInGame`, `animationQuality`, `animationFps`)

---

## Где взять темы (для пользователей)

### Вариант 1 — Прямо в приложении (в 1 клик)
1. Откройте в **Zempi Optimization** вкладку **Темы**.
2. Раскройте блок **«Обмен темами и каталог сообщества»**.
3. Нажмите **Обновить каталог** — приложение загрузит актуальный список из этого репозитория.
4. Нажмите **Применить** на понравившейся карточке.

### Вариант 2 — От друга или из сообщества
- Скопируйте код вида `ZEMPI1:...`, вставьте в поле **Применить код** и нажмите **Применить код**.
- Или скачайте готовый файл `*.zempi-theme` из папки [`presets/`](./presets) и откройте через **Импорт файла**.

---

## Куда выгрузить свою тему, чтобы её увидели все

1. Настройте в **Zempi Optimization** цвета, стекло, шрифт, звуки и фон так, как вам нравится.
2. В разделе **«Обмен темами и каталог сообщества»** нажмите **Выложить свою тему**:
   - программа сама сформирует полный код `ZEMPI1:...` (включая шрифт, цвета, стекло и звуки), скопирует его в буфер обмена и откроет [форму публикации на GitHub](https://github.com/Zempi1/ZempiThemes/issues/new?template=submit-theme.yml).
3. Вставьте код в поле формы и отправьте заявку (или отправьте Pull Request с добавлением записи в [`themes-catalog.json`](./themes-catalog.json) и файла в `presets/`).

---

## Прямая ссылка каталога для приложения
```text
https://raw.githubusercontent.com/Zempi1/ZempiThemes/main/themes-catalog.json
```
