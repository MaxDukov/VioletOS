# albus probe v2 — диагностический AArch64-payload

Минимальный загрузочный образ для проверки фактов на Moto Z2 Play (`albus`) через `fastboot boot`.
Цель: получить ответы, которые нельзя снять статически из DTS:

- `CurrentEL` (EL1 или EL2) и значение `x0` (адрес DTB);
- `ID_AA64MMFR0_EL1.ASIDBits` (8 или 16 бит) — критично для конфигурации seL4;
- `CNTFRQ_EL0`, `GICD_TYPER` (проверка `MAX_IRQ`);
- активный `qcom,board-id`, реальные банки RAM, `reserved-memory`, `psci` method, число CPU;
- работает ли запись в ramoops и framebuffer.

Лог пишется в ramoops по адресу `0xef000000` с сигнатурой `0x43474244` — той же, что использует Linux pstore и fogona `violet-pstore.c`. После перезагрузки его можно прочитать через ADB в TWRP/stock:

```sh
adb shell cat /sys/fs/pstore/console-ramoops
# или, если pstore не смонтирован:
adb shell 'dd if=/dev/mem bs=1 skip=$((0xef000000)) count=$((0x1000)) 2>/dev/null | xxd | head'
```

Framebuffer `0x90001000` заливается статусным цветом:
- зелёный — DTB распознан, обход завершён;
- красный — DTB неверен или произошла исключительная ситуация.

## Состав

- `probe.S` — точка входа, заголовок `ARMd`, векторы, fault-handler, PSCI reset, чтение регистров.
- `probe.c` — основная логика: лог в ramoops, обход DTB, чтение GIC/timer, framebuffer.
- `link.ld` — линковка по адресу `0x80008000` (base `0x80000000` + kernel_offset `0x8000`).
- `build.py` — сборка `Image` → `Image.gz` → упаковка в Android boot v0 + QCDT.

## Сборка

Нужны `clang`, `ld.lld`, `llvm-objcopy` в PATH (или `--cc/--objcopy` с полными путями).
Также нужен рабочий DT-образ: stock `dt.img` (LZ4 QCDT) или `dt` из TWRP 3.2.2.

```sh
python3 targets/moto-z2-play/probe/build.py \
  --dt ~/moto-z2-play-backup/dt.img \
  --ramdisk ~/moto-z2-play-backup/twrp-ramdisk.img \
  --out build/albus-probe
```

`--ramdisk` необязателен, но для надёжности лучше переиспользовать ramdisk рабочего TWRP.
Результат: `build/albus-probe/probe_v2.img`.

## Запуск

```sh
fastboot boot build/albus-probe/probe_v2.img
```

После перезагрузки — прочитать лог через ADB (ADB в TWRP 3.2.2 работает, но требует ретраев).

## Ограничения каркаса

- Формат пикселей framebuffer предполагается RGBA8888, stride 1080; при ином формате цвет может отличаться.
- Парсер DTB предполагает `#address-cells=2`, `#size-cells=2` для memory/reserved-memory; значения `reg` логируются как сырые 32-битные ячейки.
- `Image.gz` сжимается детерминированно (mtime=0), чтобы повторные сборки давали одинаковый байт.
- Probe завершается `PSCI_SYSTEM_RESET`; лог остаётся в ramoops.
