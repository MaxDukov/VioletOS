# Портирование VioletOS (seL4) на Motorola Moto Z2 Play (`albus`, `XT1710-09`)

Документ фиксирует все данные, снятые с реального устройства в ходе подготовки порта, локальную структуру файлов на macOS и пошаговый план дальнейшей доработки.

## 1. Идентификация устройства и статус загрузчика

| Параметр | Значение |
| :--- | :--- |
| Модель | Motorola Moto Z2 Play (`albus`) |
| SKU (`sku`) | `XT1710-09` (глобальная розничная, не операторская) |
| `carrier_sku` | пусто |
| `cid` | `0x0032` |
| Версия загрузчика (`version-bootloader`) | `moto-msm8953-C0.CD` |
| Статус безопасности (`securestate`) | `flashing_unlocked` (официально разблокирован ключом Motorola) |
| Строка `get_unlock_data` | `[REDACTED — хранится локально]` |
| SoC | Qualcomm Snapdragon 626 (`MSM8953-Pro`, `qcom,msm-id = <0x125 0x00>`) |
| Формат ядра (по образу TWRP) | 64-битный AArch64 `Image` (magic `ARMd`, `41524d6440000000`), сжат `gzip` (`1f8b08...`). EL входа и контракт `x0=DTB` этим не доказываются — проверяются probe’ом. |

### Сравнение с эталонной платформой VioletOS (`Moto G Play (2024)`)

| Параметр | Moto Z2 Play (`albus`) | Moto G Play (2024) (`fogona`) |
| :--- | :--- | :--- |
| Год | 2017 | 2024 |
| Чипсет | Snapdragon 626 (14 нм) | Snapdragon 680 4G (`SM6225`, 6 нм) |
| CPU | 8x2,2 ГГц Cortex-A53 | 4x2,4 + 4x1,9 ГГц Kryo 265 |
| GPU | Adreno 506 | Adreno 610 |
| Память и накопитель | 3/32 или 4/64 ГБ, eMMC 5.1 | 4/64 или 4/128 ГБ, UFS 2.2 |
| Экран | 5,5" Super AMOLED, 1080x1920, 401 ppi | 6,5" IPS LCD, 720x1600, 90 Гц, 270 ppi |
| Контроллер прерываний | GICv2 (`qcom,msm-qgic2`) | GICv3 (`arm,gic-v3`) |
| Таймер | ARMv8 Generic Timer, 19,2 МГц (`0x124f800`) | ARMv8 Generic Timer, 19,2 МГц |

## 2. Резервные копии и локальные артефакты (macOS)

Каталог дампов: `~/moto-z2-play-backup/` (сняты через терминал `twrp-3.2.2-r23-albus_treble`, затем перенесены по `adb pull`; ADB в TWRP 3.2.2 работает, но требует ретраев).

| Файл | Размер | Назначение |
| :--- | :--- | :--- |
| `aboot.img` | 1 МБ | Загрузчик приложений Qualcomm (не перезаписывать) |
| `boot.img` | 16 МБ | Стоковый загрузочный образ Android |
| `cid.img` | 8 МБ | Идентификатор региона/канала поставки |
| `fsg.img` | 8 МБ | Золотая копия калибровок радиомодуля |
| `modemst1.img` | 2 МБ | Рабочие калибровки модема / IMEI (слот 1) |
| `modemst2.img` | 2 МБ | Рабочие калибровки модема / IMEI (слот 2) |
| `dt.img` | 447 443 байт | Сжатый в `LZ4 Frame` (`04 22 4d 18`) контейнер `QCDT` |
| `qcdt_raw.bin` | 1 765 376 байт | Распакованный `QCDT` версии 3 (`QCDT\x03\x01...`, 7 записей) |
| `dts/albus_0..6.dtb` | по ~245 КБ | Извлечённые бинарные деревья устройств |
| `dts/albus_0..6.dts` | по ~333 КБ | Декомпилированные `.dts` (`dtc -I dtb -O dts`) |

Рабочие сборки TWRP на устройстве:
- `twrp-3.7.0_9-0-albus.img` зависает на заставке `Powered by Android` при `fastboot boot`.
- `twrp-3.2.2-r23-albus_treble.img` успешно запускается через `fastboot boot`; встроенный терминал и ADB работают, но ADB-подключение нестабильно и требует ретраев.

## 3. Параметры образов `boot.img` и карта железа `albus`

### Заголовок стокового `boot.img`

- `magic`: `ANDROID!`
- `page_size`: `2048`
- `base`: `0x80000000`
- `kernel_offset`: `0x8000` (`kernel_addr = 0x80008000`, `kernel_size = 9363144`)
- `ramdisk_offset`: `0x01000000` (`ramdisk_size = 1978960`)
- `tags_offset`: `0x00000100`
- `dt_size`: `447443` (`offset = 11345920`)
- `os_ver`: `0x10000136`
- `cmdline`: `console=ttyHSL0,115200,n8 androidboot.console=ttyHSL0 androidboot.hardware=qcom user_debug=30 msm_rtb.filter=0x237 ehci-hcd.park=3 androidboot.bootdevice=7824900.sdhci lpm_levels.sleep_disabled=1 vmalloc=350M buildvariant=user`

### Заголовок рабочего `twrp-3.2.2-r23-albus_treble.img`

- `k_sz = 9394943`, `k_addr = 0x80008000`
- `r_sz = 4802952`, `r_addr = 0x81000000`
- `tags = 0x80000100`, `page = 2048`, `dt_sz = 1751040`
- Начало сжатого ядра (`gzip`): `1f8b0800000000000203ec5b7f701475`
- Первые 16 байт распакованного ядра: `4d5a0091ff0300140000080000000000`
- Сигнатура по смещению `56..64`: `b'ARMd@\x00\x00\x00'` (`41524d6440000000`)

### Извлечённые `.dtb` в `qcdt_raw.bin`

| Индекс | Смещение | Размер (байт) | `qcom,msm-id` | `qcom,board-id` | `qcom,model` |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `albus_0` | `2048` | `250922` | `<0x125 0x00>` | `<0x48 0x8000>` | `msm8952-marley-cardp1a` |
| `albus_1` | `253952` | `250906` | `<0x125 0x00>` | `<0x48 0x81a0>` | `msm8952-marley-cardp1a` |
| `albus_2` | `505856` | `250906` | `<0x125 0x00>` | `<0x48 0x81a1>` | `msm8952-marley-cardp1a` |
| `albus_3` | `757760` | `250810` | `<0x125 0x00>` | `<0x49 0x81b0>` | `msm8952-marley-card` |
| `albus_4` | `1009664` | `250846` | `<0x125 0x00>` | `<0x49 0x8200>` | `msm8952-marley-card` |
| `albus_5` | `1261568` | `250846` | `<0x125 0x00>` | `<0x4a 0x8300>` | `msm8952-marley-card` |
| `albus_6` | `1513472` | `250846` | `<0x125 0x00>` | `<0x4a 0x8400>` | `msm8952-marley-card` |

> Примечание: колонка `qcom,model` — это sound-card из узла `sound`, а не модель устройства. Корневое свойство — `model = "albus"`, `compatible = "qcom,msm8953-albus", "qcom,msm8953-moto", "qcom,msm8953"`.

### Адреса периферии из `albus_6.dts`

- **GICv2 (`interrupt-controller@b000000`, `qcom,msm-qgic2`)**: `GICD = 0x0b000000` (размер `0x1000`), `GICC = 0x0b002000` (размер `0x1000`), `#interrupt-cells = 3`.
- **ARMv8 Generic Timer (`arm,armv8-timer`)**: `clock-frequency = 0x124f800` (`19 200 000` Гц), PPI `<0x01 0x02 0xff08>`, `<0x01 0x03 0xff08>`, `<0x01 0x04 0xff08>`, `<0x01 0x01 0xff08>`.
- **Фреймбуфер `cont_splash_mem` (`splash_region@0x90001000`)**: `0x90001000`, размер `0x13ff000` (~20 МБ). Перед ним `dfps_data_mem@90000000` (размер `0x1000`).
- **eMMC (`qcom,sdhci-msm`, `bus-width = 8`)**: `hc_mem = 0x07824900` (`0x500`), `core_mem = 0x07824000` (`0x800`), `cmdq_mem = 0x07824e00` (`0x200`), IRQ `0x7b` (`hc_irq`) и `0x8a` (`pwr_irq`).
- **microSD (`qcom,sdhci-msm`, `bus-width = 4`)**: `hc_mem = 0x07864900` (`0x500`), `core_mem = 0x07864000` (`0x800`).
- **Узел `memory`**: в базовом `.dts` содержит `<0x00 0x00 0x00 0x00>`, реальные банки ОЗУ (от `0x80000000`) подставляет `aboot`.

## 4. Текущее состояние репозитория VioletOS и smoke-теста

> Раздел описывает ранний черновик. Актуальное состояние ветки `albus/z2-kernel-qemu-bringup`: `targets/board/albus.json` добавлен, `config.cmake`/`board.dts`/`albus-memory.dts` подключаются через `build.py`, `board.py check` проходит; handset-вариант компилируется, но не загружается (нет loader). Каталог `loader/` пока не создан.

В локальном клоне `VioletOS` создан каркас `targets/moto-z2-play/`:
- `targets/moto-z2-play/config.cmake` — объявляет платформу `albus` (`declare_platform(albus KernelPlatformAlbus PLAT_ALBUS KernelArchARM)`), `aarch64`, `KernelArmCortexA53`, `KernelArchArmV8a`, `KernelArmGicV2`, частоту таймера `19200000` Гц.
- `targets/moto-z2-play/board.dts` — минимальное дерево устройств с `memory@c0000000` (64 МБ выше `cont_splash_mem`), `interrupt-controller@b000000` (`compatible = "arm,cortex-a15-gic"` для совместимости с генератором заголовков seL4), `timer` (`19200000` Гц) и `splash-console@90001000`.
- `targets/moto-z2-play/loader/` — пустой каталог под ранний загрузчик.

В `~/albus-smoke/` подготовлен позиционно-независимый AArch64-зонд `pic64.S` -> `pic64.bin` -> `pic64.bin.gz` (109 байт), который заливает `0x90001000` (8 МБ) цветом `0x0000ff00` и вызывает `PSCI_SYSTEM_RESET` (`0x84000009`), и упакован в `~/albus-smoke/twrp-gz64-probe.img` на базе заголовка, `ramdisk` и `dt` рабочего `twrp-3.2.2-r23-albus_treble.img` (`page = 2048`). Настроен `llvm-objcopy` в `PATH` через Homebrew `llvm`.

Остановились на переподключении телефона в режим `AP Fastboot Flash Mode` (`Transfer Mode: USB Connected`) перед запуском `fastboot boot ~/albus-smoke/twrp-gz64-probe.img`.

## 5. План доработки

1. **Подтвердить исполнение собственного AArch64-кода (`pic64.bin.gz`).**
   - Убедиться, что телефон находится в `AP Fastboot Flash Mode` (`Transfer Mode: USB Connected`) и виден в `fastboot devices`.
   - Выполнить `fastboot boot ~/albus-smoke/twrp-gz64-probe.img` и зафиксировать реакцию: зелёная заливка экрана и/или автоматическая перезагрузка по `PSCI_SYSTEM_RESET`.
   - Если `aboot` не прыгнет на вход при пустом хвосте, проверить требования к минимальному размеру `Image.gz` и полю `image_size` (offset `0x10`) в 64-байтном заголовке `ARMd`.
   - После подтверждения базового исполнения использовать каркас probe v2 в `targets/moto-z2-play/probe/`: он пишет лог в ramoops (`0xef000000`, сигнатура `0x43474244`) и красит framebuffer в статусный цвет, затем делает reset. Лог читается через ADB в TWRP/stock (`cat /sys/fs/pstore/console-ramoops`).

2. **Подключить платформу `albus` к сборочной системе VioletOS и seL4.** (частично выполнено в ветке `albus/z2-kernel-qemu-bringup`)
   - Найти все упоминания `fogona` в `platform/`, `targets/board/` и скриптах сборки (`grep -rn "fogona" platform/ targets/board/ targets/moto-g-play-2024/build.py`).
   - Добавить JSON-описание платы `targets/board/albus.json` по образцу `targets/board/xt2163dl.json` и `targets/board/qemu64.json`.
   - Зарегистрировать `targets/moto-z2-play/config.cmake` и `targets/moto-z2-play/board.dts` в конфигурации ядра seL4 (`src/plat/albus/`).
   - Сверить резервируемые диапазоны ОЗУ (`0x80000000..0x91400000`, включая `cont_splash_mem` и области модема/TrustZone из `albus_6.dts`), чтобы `memory@c0000000` и пул `rootserver` не пересекались с защищёнными регионами.

3. **Адаптировать загрузчик `loader/` и вывод ранних логов.**
   - Портировать минимальный загрузчик по образцу `targets/moto-g-play-2024/loader/head.S` и `loader.c`, упаковывая итоговый образ в `Image.gz` с `ramdisk` и `dt` (`dt_sz = 1751040` от `twrp-3.2.2-r23-albus_treble.img` либо валидный `LZ4`-сжатый `QCDT`).
   - Настроить раннюю диагностическую консоль в линейный фреймбуфер `0x90001000` (`1080x1920`, размер `0x13ff000`) и/или в кольцевой буфер `pstore` (`ramoops` из `albus_6.dts`), чтобы читать логи ядра после перезагрузки в TWRP без пайки UART 1,8 В.
   - Тестировать все промежуточные сборки строго через `fastboot boot`, не записывая разделы `aboot`, `sbl1`, `rpm`, `tz`, `modemst1`, `modemst2` и `fsg`.

4. **Поднять базовые сервисы пользовательского пространства на Rust.**
   - Дисплей: вывод поверх `cont_splash_mem` (`0x90001000`), затем уточнение формата пикселей и режима обновления AMOLED-панели Moto Z2 Play.
   - Ввод: определить точную модель и I2C-адрес тачскрина из `albus_6.dts` и написать драйвер по образцу `targets/moto-g-play-2024/touch.rs`.
   - Хранилище: адаптировать драйвер eMMC (`qcom,sdhci-msm` по адресу `0x07824900` / `0x07824000`, 8-битная шина) с опорой на `targets/moto-g-pure/emmc.rs`.
   - Питание и сброс: подключить управление PMIC (`PM8953` + `PMI8950`) и штатную перезагрузку/выключение (`PSCI`).
   - Беспроводные интерфейсы и звук (последний этап): извлечь прошивки Wi-Fi/модема из стоковых разделов и перенести транспорт по аналогии с `targets/moto-g-play-2024/wlan/`.

