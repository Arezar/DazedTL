# DazedTL и локальные переводчики для игр

29 декабря 2026 г. · [План разработки](plan.md) · Тестовые сцены [JA → RU](../../tests/fixtures/local_mt/ja-ru.json) и [EN → RU](../../tests/fixtures/local_mt/en-ru.json)

## Решение

**Цель первой версии форка — перевод одной сцены через Hy-MT3 с сохранением игровых команд.** Пользователь указывает адрес API, выбирает модель или вводит её ID и видит пробный перевод на русский. На локальной машине я бы начал с Hy-MT3-1.8B Q8_0, затем на тех же репликах сравнил 7B Q8_0 и уже поддерживаемую PLaMo 3 Translate 8B. Победителя выбрать по объёму ручной правки отдельно для каждого языка и типа текста.

Форк оправдан, если нужны Hy-MT3, простой выбор формата для произвольного сервера и компактные переводчики без чата. Для первой пробы PLaMo достаточно исходного DazedTL. Сохраняем облачные LLM и возможность выбрать обычную локальную LLM. Переключение на платный сервис только по явному выбору пользователя с обычной оценкой стоимости.

**Уточнённый приоритет** — японский и английский напрямую на русский. Модели должны быть доступны на Hugging Face и иметь проверяемый способ запуска через API. LM Studio — один из совместимых серверов. Установка конкретного приложения, учётная запись Hugging Face или облачный ключ не должны быть обязательными для перевода с уже загруженными открытыми весами.

## Что удалось проверить в проекте

Изучены [релиз 2.99.1](https://github.com/dazedanon/DazedTL/blob/70f12d0126f860a6b6b9764971dd767b3e861f74/CHANGELOG.md) на [main](https://github.com/dazedanon/DazedTL/commit/70f12d0126f860a6b6b9764971dd767b3e861f74) и девять ключевых файлов на [dev](https://github.com/dazedanon/DazedTL/commit/e74bf98890c6170dab310e21a4c3b6794047e380). На момент проверки совпали файлы plamo, execution, providers, worker_policy, compatibility/translation, engine/util/languages, requests, organize и translation_file. Для разработки проект рекомендует ветвиться от dev. Сохранить уведомления [MIT](https://github.com/dazedanon/DazedTL/blob/70f12d0126f860a6b6b9764971dd767b3e861f74/LICENSE.md) и сторонних компонентов. Веса распространяются по своим лицензиям, в ZIP форка их не включать. [Порядок разработки](https://github.com/dazedanon/DazedTL/blob/70f12d0126f860a6b6b9764971dd767b3e861f74/docs/development.md)

| Участок | Что есть сейчас | Следствие для форка |
|---|---|---|
| Языки | [languages.py](https://github.com/dazedanon/DazedTL/blob/70f12d0126f860a6b6b9764971dd767b3e861f74/backend/dazedtl/engine/util/languages.py#L31-L33) разрешает источники Japanese и English, [Russian](https://github.com/dazedanon/DazedTL/blob/70f12d0126f860a6b6b9764971dd767b3e861f74/backend/dazedtl/engine/util/languages.py#L101) имеет кириллицу и код ru. [Проверка](https://github.com/dazedanon/DazedTL/blob/70f12d0126f860a6b6b9764971dd767b3e861f74/backend/dazedtl/engine/util/languages.py#L348-L364) исключает совпадающие письменности. | Оба направления допустимы. Языки берём из проекта. В старом сохранении отсутствие исходного языка может обозначать японский. [Правило](https://github.com/dazedanon/DazedTL/blob/70f12d0126f860a6b6b9764971dd767b3e861f74/backend/dazedtl/settings/language_pair.py) |
| Интерфейс и соединение | Electron и React работают через контракт Python. Есть [LM Studio и Custom / local](https://github.com/dazedanon/DazedTL/blob/70f12d0126f860a6b6b9764971dd767b3e861f74/backend/dazedtl/settings/providers.py#L119-L133). [Проверка](https://github.com/dazedanon/DazedTL/blob/70f12d0126f860a6b6b9764971dd767b3e861f74/backend/dazedtl/settings/providers.py#L851-L892) запрашивает список, без генерации. | Переиспользовать настройки и выбор ID. У LM Studio есть нулевая цена и Live без ключа. Для Custom доступны свои тарифы. Не обнулять цену произвольного адреса. [Настройки](https://github.com/dazedanon/DazedTL/blob/70f12d0126f860a6b6b9764971dd767b3e861f74/backend/dazedtl/settings/store.py#L685-L700) |
| Особый формат | [plamo.py](https://github.com/dazedanon/DazedTL/blob/70f12d0126f860a6b6b9764971dd767b3e861f74/backend/dazedtl/compatibility/plamo.py#L36-L64) распознаёт имя PLaMo при протоколе openai. [Отправка](https://github.com/dazedanon/DazedTL/blob/70f12d0126f860a6b6b9764971dd767b3e861f74/backend/dazedtl/compatibility/plamo.py#L196-L255) даёт по одному переводу, учитывает термины и до 10 предыдущих пар. Словарь ответов по ID собирает приложение. | Для Hy-MT3 сейчас выбирается общая ветка с инструкциями. Нужен отдельный шаблон. Переименование модели на сервере делает выбор по имени ненадёжным. |
| Два пути исполнения | [execution.py](https://github.com/dazedanon/DazedTL/blob/70f12d0126f860a6b6b9764971dd767b3e861f74/backend/dazedtl/settings/execution.py#L199-L276) фиксирует конфигурацию Assistant-led/Manual и политику Guided. У Guided свои [сборка](https://github.com/dazedanon/DazedTL/blob/70f12d0126f860a6b6b9764971dd767b3e861f74/backend/dazedtl/compatibility/request_parameters.py#L199-L215) и [воркер](https://github.com/dazedanon/DazedTL/blob/70f12d0126f860a6b6b9764971dd767b3e861f74/backend/dazedtl/compatibility/worker_policy.py#L275-L287). У второго пути свои [сборка](https://github.com/dazedanon/DazedTL/blob/70f12d0126f860a6b6b9764971dd767b3e861f74/backend/dazedtl/compatibility/translation.py#L1692-L1715) и [отправка](https://github.com/dazedanon/DazedTL/blob/70f12d0126f860a6b6b9764971dd767b3e861f74/backend/dazedtl/compatibility/translation.py#L1853-L1856). | Одной правки списка моделей недостаточно. Общая реализация адаптера нужна в обоих путях, в оценке, Compare, диагностике и возобновлении. |
| Форматы игр | [Guided](https://github.com/dazedanon/DazedTL/blob/70f12d0126f860a6b6b9764971dd767b3e861f74/README.md) ведёт RPG Maker MV, MZ и VX Ace. [Manual](https://github.com/dazedanon/DazedTL/blob/70f12d0126f860a6b6b9764971dd767b3e861f74/backend/dazedtl/translation/manual.py) принимает извлечённые данные. Assistant-led использует помощника. | Оставить извлечение и запись движку. Сначала Manual и JSON, затем Guided на копии игры. Специализированная модель переводит текст. Анализ плагинов, редактирование картинок и задачи агента остаются отдельными. |
| Защита строк | [Проверка ID, масок, токенов и размеров](https://github.com/dazedanon/DazedTL/blob/70f12d0126f860a6b6b9764971dd767b3e861f74/backend/dazedtl/translation/requests.py#L649-L681) и [проверки движка](https://github.com/dazedanon/DazedTL/blob/70f12d0126f860a6b6b9764971dd767b3e861f74/backend/dazedtl/engine/util/translation.py#L549-L623) уже есть. | Сохранить их. Добавить тест порядка парных кодов цвета, обрезания и повторных переменных. Проверка числа вхождений сама по себе пропустит перестановку открывающего и закрывающего кода. |
| Повторное использование | [Guided](https://github.com/dazedanon/DazedTL/blob/70f12d0126f860a6b6b9764971dd767b3e861f74/docs/architecture.md#result-reuse) может использовать ранее принятый текст независимо от модели. [Compare](https://github.com/dazedanon/DazedTL/blob/70f12d0126f860a6b6b9764971dd767b3e861f74/backend/dazedtl/translation/compare.py) сравнивает до четырёх вариантов и тоже умеет переиспользовать готовое сравнение. | Простая смена модели и повторный запуск искажают замер. Использовать Compare, для скорости — чистые тестовые проекты и проверять число фактических запросов. Не сбрасывать пользовательские правки. |

**Конкретный риск для EN → RU.** В [открытом сообщении №3](https://github.com/dazedanon/DazedTL/issues/3) описан сбой Text QA на повторно использованной двухстрочной реплике. Это сообщение пользователя, воспроизведения у меня нет. Включить сценарий в исходный прогон и повторить после изменений, чтобы отделить проблему оригинала от регрессии форка.

## Кандидаты с Hugging Face

Размеры относятся к файлам весов. Для контекста и буферов нужен дополнительный запас памяти.

| Модель | Файл | Чем полезна | Решение |
|---|---|---|---|
| [Tencent Hy-MT3 1.8B](https://huggingface.co/tencent/Hy-MT3-1.8B-GGUF/tree/main) | Q8_0 1,91 ГБ или Q4_K_M 1,35 ГБ | Компактный переводчик с инструкциями для терминологии и формата. Apache-2.0. | Первый запуск Q8_0. Проверить скорость, имена, пропуски и буквальность. |
| [Hy-MT3 7B](https://huggingface.co/tencent/Hy-MT3-7B-GGUF/tree/main) | Q8_0 8,73 ГБ или Q4_K_M 5,15 ГБ | То же семейство и рекомендуемые параметры. | Основной кандидат для диалогов, если сократит правку. |
| [Hy-MT3 30B-A3B](https://huggingface.co/tencent/Hy-MT3-30B-A3B-GGUF/tree/main) | Q4_K_M 19,5 ГБ, Q8_0 32,8 ГБ | Большая MoE, отдельная настройка генерации. | Поздний эксперимент Q4, одна модель за раз. Возможна частичная выгрузка на CPU. 3B активных параметров не определяют объём загружаемых весов. |
| [PLaMo 3 Translate 8B](https://huggingface.co/pfnet/plamo-3-translate-8b-GGUF/tree/main) и [2B](https://huggingface.co/pfnet/plamo-3-translate-2b-GGUF) | Q4_K_M 5,28 и 1,81 ГБ | Уже интегрированы по семейству имени. Явные языки, глоссарий и история. [Условия PFN](https://huggingface.co/pfnet/plamo-3-translate-8b-GGUF) | Контрольное сравнение с исходной версией. Нужен корректный [шаблон GGUF](https://huggingface.co/pfnet/plamo-3-translate-8b-GGUF/blob/main/chat_template.jinja) с target_lang=ru. |
| Helsinki-NLP OPUS-MT [ja-ru](https://huggingface.co/Helsinki-NLP/opus-mt-ja-ru/tree/main) и [en-ru](https://huggingface.co/Helsinki-NLP/opus-mt-en-ru/tree/main) | PyTorch 312 и 307 МБ | Две отдельные Marian-модели без чат-инструкций. Обе карточки указывают Apache-2.0. | Второй этап, малый локальный сервер, базовый замер на CPU. Проверить короткие строки UI. Нет встроенной передачи истории как у PLaMo. |

**Что действительно показывает исследование Tencent.** В [таблице 6, раздел 3.7](https://arxiv.org/pdf/2611.27673#page=11) у 30B-A3B указаны 0,08% ошибок переменных и 0,08% ошибок разметки. Это результаты авторов для большой модели на их наборе. Таблица не устанавливает качество 1.8B, 7B или их GGUF на JA → RU и EN → RU. В [карточке 1.8B](https://huggingface.co/tencent/Hy-MT3-1.8B-GGUF) есть все три языка, отдельные шаблоны, контекст 8192 и параметры семейств. Это достаточное основание включить её первой в испытания.

В резерве [Hy-MT2](https://huggingface.co/tencent/Hy-MT2-1.8B-GGUF) для сравнения поколений, [TranslateGemma](https://huggingface.co/google/translategemma-4b-it) с особым шаблоном кодов языков и [MADLAD-400](https://huggingface.co/google/madlad400-3b-mt) с префиксом целевого языка. [NLLB-600M](https://huggingface.co/facebook/nllb-200-distilled-600M) ограничен CC-BY-NC и позиционируется авторами как исследовательский. Для первого выпуска достаточно Hy-MT3, PLaMo и одного проверенного пути для Marian.

## Как подключать модели независимо от приложения

Разделить четыре настройки. Пример для одной модели приведён в каждой строке.

| Настройка | Пример | За что отвечает |
|---|---|---|
| Источник весов | `tencent/Hy-MT3-1.8B-GGUF`, ревизия, файл Q8_0 | Воспроизводимость. Ссылку можно скопировать в свой загрузчик. |
| Сервер | `http://127.0.0.1:8080/v1` | Соединение, ключ при необходимости, ограничения API. |
| ID на сервере | `my-translator` | Точное значение поля `model`. Оно может отличаться от имени на HF. |
| Профиль перевода | `hy-mt3-dense-v1` | Выбор шаблона, языков, параметров и проверки ответа. |

Hugging Face Hub хранит веса. Наличие репозитория не гарантирует работающий облачный endpoint. При желании использовать внешний [Hugging Face Inference Providers](https://huggingface.co/docs/inference-providers/en/index) отдельно проверить доступность модели и стоимость. Их [Translation API](https://huggingface.co/docs/inference-providers/tasks/translation) с полями `inputs` и `translation_text` отличается от Chat Completions. Не подставлять URL карточки модели в адрес API.

1. **Общий путь MVP.** Проверять `GET /v1/models` и разрешать ручной ID, затем по кнопке отправлять синтетический пример в `POST /v1/chat/completions`. Основная проверка на [llama.cpp server](https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md), повторная на [LM Studio](https://lmstudio.ai/docs/developer/openai-compat/chat-completions). Список [может включать ещё не загруженные модели](https://lmstudio.ai/docs/developer/openai-compat/models). Видимость, успешный ответ и качество показывать отдельно.
2. **Hy-MT3.** Одно пользовательское сообщение с полным названием Russian, без системного промпта DazedTL, схемы JSON и инструментов. Для каждой исходной единицы один ответ. ID остаются в приложении. Использовать релевантные термины, затем проверить добавление краткого контекста сцены отдельным сравнением. Не повторять за моделью её собственные пояснения в истории. Повторные запросы и ошибки остаются под управлением DazedTL.
3. **Модели без чата.** Отдельный локальный процесс с [MarianMTModel и MarianTokenizer](https://huggingface.co/docs/transformers/model_doc/marian) принимает минимальное совместимое API. Для OPUS передаёт в токенизатор только исходный текст. Это сохраняет один клиент в DazedTL и выносит Torch из его окружения. Если потребуется скорость, сравнить с [CTranslate2](https://opennmt.net/CTranslate2/guides/opus_mt.html) после проверки конвертации. Прямой клиент к произвольному Translation API имеет смысл при появлении конкретного второго сервера.

### Минимальная проба API до изменения DazedTL

С установленным llama-server и локальным файлом ниже пример запуска из PowerShell. Указать путь к скачанному GGUF. Это проект проверки, в рамках исследования команды с моделью не выполнялись.

```powershell
llama-server -m .\Hy-MT3-1.8B-Q8_0.gguf --alias hy-mt3-1.8b --host 127.0.0.1 --port 8080 -c 8192 --jinja
```

В другом окне после загрузки модели выполнить следующий запрос. Для другого сервера меняются адрес и ID.

```powershell
$base = 'http://127.0.0.1:8080/v1'
(Invoke-RestMethod "$base/models").data.id
$body = @{
  model = 'hy-mt3-1.8b'
  messages = @(@{ role = 'user'; content = "Translate into Russian. Return only the translation.`n`n鍵を忘れた！" })
  temperature = 0.7
  top_p = 0.6
  max_tokens = 128
  stream = $false
} | ConvertTo-Json -Depth 5
$response = Invoke-RestMethod "$base/chat/completions" -Method Post -ContentType 'application/json; charset=utf-8' -Body ([Text.Encoding]::UTF8.GetBytes($body))
$response.choices[0].message.content
```

Ожидается русская фраза о забытом ключе. На этом шаге нельзя определить род героя без контекста. Отдельно повторить с `I forgot the key!`. Это проверка API, полный профиль с терминологией проверяется в приложении. Флаг DazedTL `--offline` отключает обращения к провайдерам, в том числе локальным. [Руководство](https://github.com/dazedanon/DazedTL/blob/70f12d0126f860a6b6b9764971dd767b3e861f74/docs/development.md#setup)

## Как сравнить и принять результат

**Сейчас можно проверить исходный DazedTL с PLaMo.** Для LM Studio запустить [локальный сервер](https://lmstudio.ai/docs/developer/core/server), использовать Settings → LM Studio, выбрать ID с началом `plamo-3-translate-` либо `pfnet/plamo-3-translate-`. Для другого совместимого сервера выбрать Custom / local, указать базовый URL и фактический ID, при необходимости задать нулевые тарифы для своего сервера. Выбрать Live. Для Hy-MT3 сначала провести пробу API выше. Специализированная отправка из DazedTL появится после изменений.

1. Создать два отдельных тестовых проекта Manual. Языки проекта должны совпадать с JSON точно, включая `Russian`. Загрузить через Text по одному [японскому](../../tests/fixtures/local_mt/ja-ru.json) и [английскому](../../tests/fixtures/local_mt/en-ru.json) файлу. Не использовать рабочую папку игры. В каждом 16 сообщений и 3 термина. [Manual](https://github.com/dazedanon/DazedTL/blob/70f12d0126f860a6b6b9764971dd767b3e861f74/docs/user-guide.md#manual)
2. Проверить в Compare реплики `pier/03` с контекстом Мики, `pier/05` и `vault/09` с разными падежами «Синей башни», `vault/12` с двумя одинаковыми переменными. В `pier/06` важны два смысловых фрагмента и предел в две строки. В `vault/13` отрицание должно сохраниться. Проверить длину кнопок и отсутствие пояснений. Для полного прогона выполнить Estimate → Live → Export.
3. Для выбора модели расширить выборку до 200 сообщений на каждое направление. Предлагаю 80 реплик, 40 UI и выборов, 30 предметов и навыков, 30 сообщений с командами и 20 многострочных. Закрепить один глоссарий, версии и параметры. Дать редактору обезличенные варианты с контекстом сцены. По каждой паре отдельно считать долю принятых без правки, существенные искажения смысла, ошибки рода, терминов и минуты правки на 100 сообщений.
4. Для замера скорости загрузку весов записать отдельно. После прогрева сделать три прогона без повторного использования результатов. Записать число реальных вызовов, принятых строк в минуту, p95 задержки, повторы, отказы и пик VRAM. Контрольная обычная LLM — локальная либо явно разрешённая пользователем. Сравнить 1.8B и 7B с PLaMo отдельно по каждой паре.
5. **Предлагаемые условия выпуска.** Ноль принятых повреждений команд и перепутанных ID. Для каждого ID есть перевод либо явная причина отказа. Как минимум 98% сообщений приняты технически без ручного восстановления. Нулевые обращения к посторонним провайдерам при локальном переводе. Проверить применение и отмену на копии MV/MZ, отрисовку кириллицы и ширину окна. Прохождение этих проверок не доказывает литературного качества. Среди прошедших моделей выбирать по времени редактора, при близком результате — по скорости.

### Результаты проверки формата

Проверил функцию [result_value](https://github.com/dazedanon/DazedTL/blob/70f12d0126f860a6b6b9764971dd767b3e861f74/backend/dazedtl/translation/requests.py#L659-L681) на искусственных русских ответах без подстановок имён. На обеих языковых парах получился одинаковый результат.

| Строка | Что изменено в ответе | Результат |
|---|---|---|
| `vault/12` | Из двух вхождений `\V[3]` оставлено одно | Отклонён |
| `pier/06` | Вместо двух строк сделано три | Отклонён |
| `pier/05` | Вместо `\C[2]Синей башни\C[0]` подано `\C[0]Синей башни\C[2]` | **Принят этой функцией** |

Все шесть корректных контрольных ответов прошли. Проверял только этот валидатор. Результат не доказывает, что движок запишет ошибку в игру. В плане предусмотрен сквозной тест до Apply.

### Границы выполненной проверки

Оба файла проверены изолированно функциями из [translation_file.py](https://github.com/dazedanon/DazedTL/blob/70f12d0126f860a6b6b9764971dd767b3e861f74/backend/dazedtl/translation/translation_file.py) и [organize.py](https://github.com/dazedanon/DazedTL/blob/70f12d0126f860a6b6b9764971dd767b3e861f74/backend/dazedtl/translation/organize.py) с обычным JSON-декодером. Оба прошли, при добавлении дублирующего ID валидатор ожидаемо отказал. Изолированные функции `policies`, `call` и `send` из plamo.py с имитацией сервера и счётчика токенов подтвердили выбор общего пути для Hy-MT3 и специального для PLaMo. На 32 сообщениях проверены ключи, языки, наличие термина и ограничение истории. Установка DazedTL, загрузка весов, живой API, игра и лингвистическая оценка в эту проверку не входили.
