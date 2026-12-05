# FruitLens

Веб-приложение распознаёт яблоки, бананы, груши и апельсины на фото и выбранных кадрах видео. Анализ доступен гостям. В аккаунте фотографии сохраняются в историю, а записи о порциях можно добавить в дневник питания.

Демо развёрнуто на [it-miks.ru](https://it-miks.ru/).

## Участники

- [Марсель (mario12508)](https://github.com/mario12508) — разработка FruitLens, обучение модели и развёртывание приложения.
- [Наиля (nel-la)](https://github.com/nel-la) — автор всех фото и видео собственной съёмки для проекта. Подбирала источники изображений, вручную просматривала данные и тестировала приложение.

## Запуск

Включите Docker Desktop и запустите приложение из папки проекта.

```powershell
docker compose up --build -d
```

Откройте [http://localhost:8080](http://localhost:8080). При первой сборке Docker скачает зависимости. Для запуска уже собранных образов используйте `docker compose up -d`. Текущие веса `YOLO11m` с дообучением на собственных фото, параметры детекции и метрики лежат в [ml/models/current](ml/models/current). Для запуска обучение не требуется.

При необходимости скопируйте `.env.example` в `.env`. `WEB_PORT` меняет порт страницы. Для доступа с другого устройства можно задать адрес `WEB_BIND`. При развёртывании за HTTPS установите `COOKIE_SECURE=true` и используйте отдельный пароль Postgres. `POSTGRES_PASSWORD` и пароль в `DATABASE_URL` задаются согласованно, специальные символы в URL кодируются.

## Использование

- Откройте главную и выберите фото JPEG, PNG или WebP до 12 МБ. Результат показывает рамки, количество плодов и оценку КБЖУ. После входа новые фото автоматически сохраняются в истории в виде JPEG с длинной стороной до 1280 пикселей.
- Для видео браузер читает выбранный файл и отправляет выбранный кадр в детектор. Для сохранения кадра используйте кнопку в результатах. Поддержка кодека зависит от браузера.
- Кнопки **CSV** и **JSON** выгружают открытый результат, в том числе из истории. Файлы содержат координаты, уверенность и количество объектов. JSON также включает выбранные порции и итоговое КБЖУ.
- Массу каждого вида фруктов можно поправить в результатах. В дневник добавляется выбранная порция с её КБЖУ. Дневник суммирует записи за выбранный день.

YOLO предсказывает классы и число плодов. КБЖУ считаются по массе порции и значениям на 100 г сырого продукта. Приложение подставляет ориентиры 180 г за яблоко, 120 г за банан, 180 г за грушу и 130 г за апельсин. Для расчёта по фактической порции введите её съедобную массу. [USDA FoodData Central](https://fdc.nal.usda.gov/)

## Устройство

- `apps/web` содержит React, сборку Vite и Nginx для SPA и проксирования API.
- `services/api` содержит FastAPI, авторизацию, анализ изображений, историю и дневник. В Postgres хранятся сессии, сжатые JPEG и данные о порциях. Данные записываются в Docker volume `fruitlens_db`.
- `services/vision` содержит внутренний FastAPI с YOLO на CPU. Он загружает модель с диска и возвращает координаты рамок. Браузер обращается только к `web`.
- `ml` содержит [ноутбуки](ml/notebooks), текущие веса и инструменты подготовки данных и восстановления экспорта Kaggle.

Для быстрой проверки доступны `GET /api/health` и `GET /api/auth/me`. История и дневник доступны из меню после входа. Логи сервисов можно открыть командой `docker compose logs -f api vision web`.

## Данные и разметка

В архиве V7.1 лежат **4 107 изображений** с разбиением **3 182 train / 441 val / 484 test**. Числа относятся к содержимому архива до проверок пересечения выборок. Четыре целевых класса — яблоко, банан, груша и апельсин. Картофель, лимон, лук, помидор и мандарин добавлены как вспомогательные классы. Аугментации применяются во время обучения.

| Источник | Изображения в V7.1 | Происхождение разметки | Лицензия |
|---|---:|---|---|
| [Duhok-FruitVeg16](https://zenodo.org/records/22783222) | 1 173 | Готовые рамки. Перевели классы, в ранней подборке восстановили рамки лимона и помидора | CC BY 4.0 |
| [Multi-Class Fruit and Vegetable Detection Dataset](https://zenodo.org/records/18904638) | 1 086 | Готовые рамки, перенумерованные под классы FruitLens | CC BY 4.0 |
| [Open Images](https://storage.googleapis.com/openimages/web/download_v7.html) | 730 | 712 снимков с готовыми рамками, ещё 18 с рамками, рассчитанными из масок экземпляров | Фото CC BY 2.0 по манифесту |
| [Pear640](https://www.kaggle.com/datasets/projectlzp201910094/pear640) | 332 | Готовые рамки груш | CC BY 4.0 |
| [Fruit Images for Object Detection](https://www.kaggle.com/datasets/mbkinaci/fruit-images-for-object-detection) | 263 | Готовая разметка Pascal VOC, переведённая в YOLO | CC0 |
| [MetaFruit](https://www.kaggle.com/datasets/jiajiali/metafruit) | 128 | Исходные рамки мандаринов. Для части плотных сцен взят один кадрированный фрагмент на оригинал | CC BY-NC 4.0 |
| [PackEat](https://doi.org/10.5281/zenodo.16901178) | 121 | Для 101 фото рамки получены из исходных полигонов. Для 20 добавлена разметка проекта | CC BY 4.0 |
| [FruitSeg30](https://data.mendeley.com/datasets/vkht8pfsp3/3) | 95 | Рамки рассчитаны из исходных масок одиночных фруктов | CC BY 4.0 |
| [Wikimedia Commons](https://commons.wikimedia.org/) | 83 | Для 57 фото добавлена разметка проекта, в том числе для 28 фото мандаринов. Ещё 26 фото проверены как фоновые | Лицензия и автор у каждого файла |
| Собственная съёмка Наили | 56 | 20 фотографий и 36 отобранных кадров из видео. Рамки добавлены в проекте, фоновые кадры проверены визуально | Материалы команды |
| [Fruit Detection Dataset (Tyagi)](https://www.kaggle.com/datasets/lakshaytyagi01/fruit-detection) | 25 | У 11 фото проверены исходные рамки. Для 14 добавлены рамки проекта | CC0 по карточке Kaggle |
| [Grocery Store Dataset](https://github.com/marcusklasson/GroceryStoreDataset) | 10 | Девять фото проверены как фоновые. На одном добавлена рамка проекта | MIT по манифесту |
| [LVIS](https://www.lvisdataset.org/) / [COCO](https://cocodataset.org/) | 5 | Рамки получены из готовой разметки экземпляров | Для фото CC BY 2.0 или CC BY-SA 2.0, для аннотаций LVIS CC BY 4.0 |

Фото и видео собственной съёмки сделала **Наиля (nel-la)**. Это бытовые сцены с фруктами, посторонними предметами и перекрытиями. Для кадров видео сохранены таймкоды и группы по исходным роликам. Все 56 изображений собственной съёмки входят в train, в том числе 6 без целевых фруктов. В них размечены 55 яблок, 30 бананов и 57 груш, целых апельсинов в этой части нет.

В `sources.csv` внутри архива указаны исходное фото, автор, ссылка и лицензия, происхождение разметки, разбиение и группа сцены. Открытые фото с рамками проекта и собственная съёмка отмечены отдельно. Открытые лицензии применяются с указанными в манифесте условиями авторства и использования.

Архивы датасетов хранятся отдельно от Git. Поместите полученный от команды архив в `ml/datasets` или подключите его в Kaggle. Обучающие архивы и разметку можно просмотреть в [ноутбуке проверки данных](ml/notebooks/inspect_fruit_datasets_v4.ipynb) и [ноутбуке собственной съёмки](ml/notebooks/inspect_fruit_own.ipynb). Скрипты [сборки V7](ml/tools/build_fruit_hard_v7.py) и [расширения V7.1](ml/tools/extend_mandarin_dataset.py) принимают подготовленные источники, список аргументов доступен через `--help`.

## Пакетный прогон и метрики

[Скрипт оценки](ml/tools/evaluate_fruit.py) работает на CPU. Он загружает пару `best.pt` и `inference.json`, проверяет SHA-256 весов из экспорта и использует подготовку изображений и настройки детекции веб-приложения.

Для проверки на размеченном наборе передайте YOLO ZIP или распакованный каталог с `data.yaml`. По умолчанию используется `test`. Пустой файл меток означает проверенный фон. При наличии `sources.csv` скрипт исключает кадры, совпавшие с предыдущей частью по SHA-256, группе съёмки, ID или исходной странице фото. В V7.1 так выявлены три повторно закодированных фото Wikimedia из train, по одному в val и два в test.

Запускайте команды из корня проекта с Python 3.12. Зависимости устанавливаются из [requirements.txt](requirements.txt). Для каждого прогона укажите новый каталог в `ml-runs`.

### Windows (PowerShell)

```powershell
py -3.12 -m venv .venv
$python = ".\.venv\Scripts\python.exe"
& $python -m pip install -r requirements.txt

# Текущие веса из репозитория
& $python ml/tools/evaluate_fruit.py --dataset ml/datasets/fruit_hard_v7_1_yolo.zip --split test --output ml-runs/own-model-v7-1-test

# Веса V7.1 после распаковки архива Kaggle
Expand-Archive -LiteralPath "$env:USERPROFILE\Downloads\fruit_detector_v7_1.zip" -DestinationPath ml/models/v7_1
& $python ml/tools/evaluate_fruit.py --dataset ml/datasets/fruit_hard_v7_1_yolo.zip --split test --weights ml/models/v7_1/best.pt --config ml/models/v7_1/inference.json --output ml-runs/v7-1-model-test

# Снимки организаторов, если эталонная разметка остаётся у жюри
& $python ml/tools/evaluate_fruit.py --images ml/datasets/organizer-images --weights ml/models/v7_1/best.pt --config ml/models/v7_1/inference.json --output ml-runs/organizer-predictions
```

### Linux и macOS (Bash или Zsh)

Команды рассчитаны на Linux x86-64 и macOS 15 или новее на Apple Silicon. [Версии PyTorch для разных платформ](https://pytorch.org/get-started/previous-versions/)

```bash
python3.12 -m venv .venv
python=.venv/bin/python
"$python" -m pip install -r requirements.txt

# Текущие веса из репозитория
"$python" ml/tools/evaluate_fruit.py --dataset ml/datasets/fruit_hard_v7_1_yolo.zip --split test --output ml-runs/own-model-v7-1-test

# Веса V7.1 после распаковки архива Kaggle
"$python" -m zipfile -e "$HOME/Downloads/fruit_detector_v7_1.zip" ml/models/v7_1
"$python" ml/tools/evaluate_fruit.py --dataset ml/datasets/fruit_hard_v7_1_yolo.zip --split test --weights ml/models/v7_1/best.pt --config ml/models/v7_1/inference.json --output ml-runs/v7-1-model-test

# Снимки организаторов, если эталонная разметка остаётся у жюри
"$python" ml/tools/evaluate_fruit.py --images ml/datasets/organizer-images --weights ml/models/v7_1/best.pt --config ml/models/v7_1/inference.json --output ml-runs/organizer-predictions
```

Скрипт сохраняет `predictions.json` с именами файлов, рамками `xyxy` в пикселях и количеством объектов, а также `predictions.coco.json` с рамками `xywh`. В экспорте COCO ID 1–4 соответствуют apple, banana, pear, orange. Нумерацию изображений можно сверить по `predictions.json`, формат сдачи — по объявлению организаторов. Для размеченного набора `metrics.json` содержит mAP50, mAP50:95, Precision, Recall и F1 по классам, Macro F1 и MAE подсчёта по кадрам и по классам. Для mAP используется COCOeval и отдельный набор предсказаний с нижним порогом 0,001. Остальные метрики считаются на рабочем пороге при IoU сопоставления 0,50. В отчёте сохраняются параметры, хеши весов и конфигурации, размер выборки и список исключённых кадров. [COCO Detection Evaluation](https://cocodataset.org/#detection-eval)

Перед открытием закрытого набора выбирается одна пара весов и конфигурации. По умолчанию используются пороги из `inference.json`. Если организаторы требуют один общий порог, `--confidence` задаёт его для всех четырёх классов. Выберите значение на своей проверочной части и сохраните его для закрытого прогона. Для короткой проверки запуска используйте `--limit 14` и отдельный каталог результатов.

Таблицы финального отчёта заполняются после прогона финальных весов отдельно для собственной отложенной и закрытой выборок. Встроенный test V7.1 используется для внутреннего сравнения. Метрики текущих весов из прежнего прогона лежат в [metrics.json](ml/models/current/metrics.json).

## Тесты

Windows (PowerShell)

```powershell
& $python -m unittest discover -s ml/tools -v
& $python -m unittest discover -s services/vision -v
& $python -m unittest discover -s services/api -v
npm.cmd --prefix apps/web ci
npm.cmd --prefix apps/web test
```

Linux и macOS (Bash или Zsh)

```bash
"$python" -m unittest discover -s ml/tools -v
"$python" -m unittest discover -s services/vision -v
"$python" -m unittest discover -s services/api -v
npm --prefix apps/web ci
npm --prefix apps/web test
```

Для интеграционных тестов API задайте `DATABASE_URL` с адресом отдельной тестовой PostgreSQL перед вызовом `unittest discover -s services/api`. Без этой переменной запускается тест подготовки изображения, а проверки с базой пропускаются.

## Замена весов

Положите `best.pt`, `inference.json` и `metrics.json` из выбранного экспортного ZIP в `ml/models/current`, затем выполните `docker compose restart vision`. Сервис использует параметры экспорта, включая поклассовые пороги. В приложении отображаются и учитываются четыре фруктовых класса. Модель может различать вспомогательные классы, например картошку и мандарин.

## Обучение V7 в Kaggle

Загрузите `fruit_hard_v7_yolo.zip` как приватный набор `atomai-fruit-hard-v7` и подключите его к [ноутбуку V7](ml/notebooks/train_fruit_kaggle_v7.ipynb). Включите GPU и Internet, затем выберите **Save Version → Save & Run All**. После обучения скачайте `fruit_detector_v7.zip` из Output. В архиве датасета есть `sources.csv` с авторами, исходными ссылками, лицензиями и таймкодами собственных кадров. Архивы входных данных хранятся отдельно от исходного кода.

При первом подключении восьмиклассового экспорта пересоберите детектор командой `docker compose up -d --build vision`. Веса различают картошку, лимон, лук и помидор как внутренние классы.

## Обучение V7.1 с мандаринами

Загрузите `fruit_hard_v7_1_yolo.zip` одним приватным набором `atomai-fruit-hard-v7-1` и подключите его к [ноутбуку V7.1](ml/notebooks/train_fruit_kaggle_v7_1.ipynb). Включите GPU и Internet и выберите **Save Version → Save & Run All**. Итоговый архив весов называется `fruit_detector_v7_1.zip`.

Мандарин добавлен как внутренний класс. В отчёте отдельно измеряется, как часто рамка «апельсин» попадает на мандарин. Ссылки на фото и лицензии указаны в `sources.csv`. Садовые кадры MetaFruit с лицензией CC BY-NC 4.0 можно исключить настройкой `INCLUDE_METAFRUIT = False` в ноутбуке. При первом подключении экспорта V7.1 пересоберите детектор командой `docker compose up -d --build vision`.

Фото на стартовом экране `workspace-fruit.jpg` создано встроенным ImageGen по макету FruitLens. Запрос описывал красные яблоки, связку бананов, две груши и два апельсина на льняной скатерти при тёплом боковом свете, в горизонтальной композиции без надписей и рамок. Фото используется как пример для анализа. Рамки на нём вычисляет подключённая модель.

Файл `demo-fruit.jpg` взят из Open Images. Автор TheBusyBrain, [исходник](https://www.flickr.com/photos/thebusybrain/2492945625), [CC BY 2.0](https://creativecommons.org/licenses/by/2.0/). Размер изображения уменьшен.
