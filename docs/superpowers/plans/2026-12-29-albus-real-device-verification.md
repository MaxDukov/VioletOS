# albus (Moto Z2 Play): проверка на реальном аппарате и путь к загрузке VioletOS — план работ

**Цель:** довести AArch64-ветку VioletOS для Moto Z2 Play (`albus`, XT1710-09, MSM8953-Pro / Snapdragon 626) от QEMU bring-up до реальной загрузки на телефоне: подтвердить факты о железе на конкретном экземпляре, исправить расхождения в описании платформы, реализовать загрузочный контракт aboot и первый минимальный образ seL4.

**Текущее состояние:** ветка `albus/z2-kernel-qemu-bringup` содержит AArch64-ядро seL4 для платформы `albus`, QEMU-вариант с GICv2 (`make albus-bringup`) и handset-вариант, который только компилируется и никогда не загружался. Загрузчика, boot image, драйверов и консоли для реального телефона в ветке нет. `targets/board/board.py check` проходит, 16 board-тестов проходят.

**Подтверждено на аппарате:** `fastboot boot twrp_64bit.img` работает с 64-битными образами TWRP версии 3.2 — значит, aboot данного экземпляра принимает неподписанный 64-битный AArch64 boot-образ и поддерживает temporary boot без прошивки во флеш-память.

**Важно:** до отдельного решения о прошивке все эксперименты с custom-образами выполнять только через `fastboot boot`; stock boot/recovery предварительно забэкапить.

---

## 1. Оценка гипотезы: что подтверждено, а что нужно проверить

Факты гипотезы сверялись с кодом ветки, LineageOS 18.1/15.1 DTS, 64-битной веткой ядра `rahulsnair/android_kernel_motorola_msm8953` (`lineage-15.1-64`, `arch/arm64/configs/albus_defconfig`), 64-битным TWRP и XDA-тредами. Прямой доступ к XDA даёт HTTP 403; текст читался через `r.jina.ai`.

| Факт | В ветке | Внешние источники | Статус |
|---|---|---|---|
| SoC/CPU | MSM8953-Pro / Snapdragon 626, 8× Cortex-A53, AArch64 | LineageOS wiki, device/kernel trees, 64-bit TWRP/LineageOS 15.1 | Подтверждено |
| GICv2 | `0x0b000000` + `0x0b002000`, `MAX_IRQ 352`, `NUM_PPI 32` | `msm8953.dtsi`: `interrupt-controller@b000000`, `qcom,msm-qgic2`, regs `0x0b000000/0x1000`, `0x0b002000/0x1000` | Адреса подтверждены; `MAX_IRQ 352` проверить по `GICD_TYPER`; compatible в DTS отличается (`qcom,msm-qgic2` vs `arm,cortex-a15-gic`) |
| Таймер | `arm,armv8-timer`, 19.2 MHz, PPIs 1–4 | DTS: `clock-frequency = <19200000>`, interrupts `<1 2>, <1 3>, <1 4>, <1 1>` | Подтверждено |
| RAM | `0x80000000`, 2 GiB, «UNVERIFIED placeholder» | В DTS нет статического `memory`-узла, его заполняет aboot; для 4/64 вероятны 2 банка: `0x80000000` 2 GiB + выше 4 GiB (`0x100000000`) ещё 2 GiB | **Не подтверждено и, скорее всего, неполно** |
| `cont_splash` / `dfps` | `0x90001000`/`0x13ff000`; `0x90000000`/`0x1000` | Совпадает с `msm8953.dtsi` | Подтверждено |
| `other_ext_region` | `0x84300000`, `0x2500000` | Moto common DTS переопределяет именно так | Подтверждено |
| `ramoops` | `0xef000000`, `0x80000` | В 64-bit ветке albus `0x80000`; в LineageOS 18.1 — `0xC0000` | Адрес подтверждён; размер зависит от прошивки — проверить по реальному DTB |
| `secure_region` | `0x09800000` | В 64-bit `msm8953.dtsi` — `0x09800000`; в 32-bit LineageOS 18.1 — `0x0b400000` | Сверить с реальным DTB |
| eMMC | окно `0x07824000`, `0x1000` | `sdhci@7824900`: core `0x7824000/0x800`, hc `0x7824900/0x500`, cmdq `0x7824e00/0x200` | Окно покрывает нужные регистры |
| UART | `0x078af000`, `0x1000`, подпись `blsp1_uart2`, `kind: qcom-msm-hsl` | Реально `blsp1_uart0: serial@78af000`, `qcom,msm-lsuart-v14`, reg `0x200`, IRQ `<0 107 0>` (SPI 107 → INTID 139), консоль `ttyHSL0,115200,n8` | **Адрес верный, остальное неточно**: это `blsp1_uart0`/LSUART, size `0x200`, есть IRQ 139 |
| ASID | Handset: 16-bit OFF; QEMU: обход проверки патчем | Cortex-A53: читать `ID_AA64MMFR0_EL1.ASIDBits` | **Требует проверки на аппарате** |
| Загрузка | Handset-вариант без loader/boot image, «never booted» | 64-bit TWRP/LineageOS 15.1: `Image.gz`, base `0x80000000`, pagesize 2048, ramdisk offset `0x01000000`, tags offset `0x00000100`, QCDT v3 Motorola (`dtbTool_custom --force-v3 --motorola 1`), board-id `0x48 0x8000` (p0) / `0x48 0x81A0` (p1) | 64-битная загрузка возможна и подтверждена на аппарате через `fastboot boot` TWRP 3.2; контракт для VioletOS ещё не реализован |

Дополнительные расхождения и ограничения:

- `board.dts` содержит только `cpu@0`, хотя ядро собирается под 8 ядер; SMP/PSCI надо проверить и, вероятно, дополнить CPU-узлы.
- `albus-memory.dts` в seL4 **игнорируется**: `/reserved-memory` не вычитается из memory-узла, поэтому текущий memory-узел покрывает все carveout’ы.
- `config.cmake` для QEMU включает `aarch64-8bit-asid.patch`, для handset — оставляет `KernelArm8BitASID OFF` в расчёте на 16-битные ASID; это надо подтвердить чтением регистра.
- В design-доке упомянут только `linux-svc.patch`, фактически `build.py` применяет ещё `aarch64-8bit-asid.patch` — мелкое расхождение документации.
- `targets/moto-z2-play/README.md` прямо говорит, что handset-вариант не загружаем: нет loader, memory node — placeholder, seL4 игнорирует carveout’ы.
- Локально отсутствуют factory-дампы `~/moto-z2-play-backup/dts/albus_6.dts` и port-заметки, поэтому факты «из factory dump» не сверены напрямую.
- Локальная сборка ядра в текущем shell заблокирована: `targets/moto-z2-play/build.py` требует hermetic toolchain или `ANDROID_NDK_HOME` (`tools/violet_toolchain.py` показывает `toolchain_root: null`, `clang: null`). Нужно подготовить окружение и прогнать `make albus-bringup` и `--target albus`.

---

## 2. План проверки на реальном аппарате

### Task 0: Идентификация, разблокировка и бэкап

- [ ] Зафиксировать модель (`XT1710-09` или иная), прошивку/канал (retail/Verizon), серийник, состояние загрузчика:
  ```sh
  fastboot getvar all
  ```
  Смотреть `unlocked`, `secure`, `ro.carrier`, `hwrev`, `serialno`; убедиться в отсутствии `current-slot` (albus не A/B).
- [ ] Проверить разблокировку: `fastboot oem get_unlock_data`, получить код на сайте Motorola, `fastboot oem unlock <code>` (сотрёт данные). Учесть, что для Verizon/некоторых регионов официальная разблокировка может быть недоступна — это блокирующий фактор для custom boot.
- [ ] До экспериментов сделать бэкап stock boot/recovery через TWRP (или выгрузить разделы `mmcblk0p37` boot, `mmcblk0p38` recovery и др.); зафиксировать таблицу разделов:
  ```sh
  adb shell ls -l /dev/block/by-name/
  ```
  Ожидаемо: `boot` ~16 MiB, `recovery` ~32 MiB, без `_a/_b`.

### Task 1: Зафиксировать рабочий формат загрузки по TWRP 3.2 (64-bit)

- [ ] Загрузить рабочий TWRP 3.2 (64-bit) только временно:
  ```sh
  fastboot boot twrp_64bit.img
  ```
  Зафиксировать, что temporary boot работает; **не прошивать** recovery без необходимости.
- [ ] На хосте распаковать рабочий `twrp_64bit.img` (`unpackbootimg` или `android_boot_image_editor`) и записать точные параметры:
  - header version, `kernel_addr` (`0x80000000`), `ramdisk_addr` (`0x81000000`), `tags_addr` (`0x80000100`), pagesize (`2048`), cmdline;
  - как лежит DT: QCDT v3 Motorola, board-id, размер `dt.img`;
  - формат ядра: `Image.gz` или `Image`.
- [ ] Для сравнения распаковать stock `boot.img` (из factory-прошивки/бэкапа) и, если доступен, 64-битный LineageOS 15.1 `boot.img`; зафиксировать отличия.
- [ ] Критерий готовности: есть точный шаблон boot-образа, который aboot данного экземпляра гарантированно загружает.

### Task 2: Снять реальный DTB, карту памяти и факты о железе

- [ ] В загруженном TWRP собрать вывод:
  ```sh
  adb shell 'cat /proc/cmdline'
  adb shell 'cat /proc/iomem'
  adb shell 'cat /proc/cpuinfo'
  adb shell 'cat /proc/partitions'
  adb shell 'ls -l /dev/block/by-name/'
  adb shell 'cat /sys/devices/soc0/soc_id /sys/devices/soc0/machine 2>/dev/null'
  adb shell 'ls -l /sys/fs/pstore; head -50 /sys/fs/pstore/console-ramoops 2>/dev/null'
  adb shell 'dmesg | grep -i -E "asid|arch_timer|gic|CPU|Linux version|memory"'
  ```
- [ ] Вытащить фактический DTB:
  ```sh
  adb exec-out cat /sys/firmware/fdt > albus-fdt.dtb
  # если /sys/firmware/fdt нет:
  adb exec-out sh -c 'tar -cf - -C /proc device-tree' > albus-devicetree.tar
  ```
  На хосте:
  ```sh
  dtc -I dtb -O dts albus-fdt.dtb > albus-fdt.dts
  # или:
  dtc -I fs -O dts albus-devicetree/device-tree > albus-fdt.dts
  ```
- [ ] В `albus-fdt.dts` проверить и записать:
  - `memory@*/reg` — сколько банков RAM и где второй (для 4 ГБ ожидается `0x100000000` + 2 GiB; для 3 ГБ — проверить фактический размер/банк);
  - `reserved-memory` — реальные адреса/размеры всех carveout’ов: `ramoops` (`0x80000` или `0xC0000`), `secure_region` (`0x09800000` или `0x0b400000`), `other_ext`, `modem`, `adsp_fw`, `wcnss_fw`, `cont_splash`, `dfps`, `tzlog_bck_mem`, `wdog_cpuctx_mem`, shared-dma-pool (`venus`, `qseecom`, `adsp`, `gpu`);
  - `compatible`, `model`, `qcom,board-id` / `qcom,msm-id` — вариант p0 (`0x48 0x8000`) или p1 (`0x48 0x81A0`);
  - `timer` (`clock-frequency = <19200000>`) и `serial@78af000` (статус, pinctrl, IRQ 107);
  - `psci` (`method = "smc"`/`"hvc"`) и список CPU;
  - `chosen`/`memory` и всё, что загрузчик выставляет для Android.
- [ ] Проверить, что реально резервирует Linux: `dmesg` и `/proc/iomem`; отдельно понять, какие shared-dma-pool диапазоны защищены TZ/XPU и не должны попадать в аллокатор seL4.
- [ ] Критерий готовности: точные значения RAM, carveout’ов, board-id, UART и PSCI записаны; расхождения с `albus.json`, `board.dts`, `albus-memory.dts` перечислены.

### Task 3: Минимальный AArch64-тестовый payload через `fastboot boot`

- [ ] Собрать крошечный AArch64-payload в формате из Task 1 (pagesize 2048, base `0x80000000`, ramdisk offset `0x01000000`, tags offset `0x100`, QCDT v3 Motorola с нужным board-id, cmdline с `console=ttyHSL0,115200,n8`).
- [ ] В payload прочитать и вывести через UART `0x078af000` (минимальный polled-драйвер MSM LSUART, 115200 8N1):
  - `CurrentEL` — на каком EL загружает aboot (EL1 или EL2);
  - `MIDR_EL1`;
  - `ID_AA64MMFR0_EL1` — прежде всего `ASIDBits` (биты [7:4]);
  - `CNTFRQ_EL0`;
  - `GICD_TYPER` по `0x0b000000` — число линий прерываний, проверить `MAX_IRQ 352`;
  - `x0` на входе — должен быть физическим адресом DTB (AArch64 Linux boot protocol);
  - `PSCI_VERSION` через SMC или HVC в зависимости от EL/DTB.
- [ ] Проверить, стартует ли raw `Image` и/или `Image.gz`; проверить, что aboot выбирает DTB по board-id.
- [ ] Загрузить только через `fastboot boot`. Критерий готовности: есть UART-вывод с подтверждёнными EL, ASID bits, таймером, GIC и указателем на DTB, либо зафиксирована причина, почему UART/образ не стартует.

### Task 4: Привести описание платформы в репозитории к реальным фактам

- [ ] Исправить `targets/board/albus.json`:
  - UART: `blsp1_uart0`, `qcom-msm-lsuart-v14` (уточнить `kind`), size `0x200`, IRQ 139 (`SPI 107`);
  - RAM: реальные банки и подтверждённые размеры вместо placeholder;
  - при необходимости уточнить `ramoops`, GIC, `MAX_IRQ`.
- [ ] Исправить `targets/moto-z2-play/board.dts` и `albus-memory.dts` под реальный DTB:
  - memory-узел: все фактические банки и исключение carveout’ов из доступной seL4 памяти (по шаблону `moto-radio-memory.dts`), а не только запись `/reserved-memory`;
  - полный список CPU/MPIDR и PSCI conduit;
  - проверить необходимость расширения схемы `targets/board/board.py` для нескольких банков RAM (сейчас `memory.ram` — один `pa/size`).
- [ ] Проверить `config.cmake`: `MAX_IRQ` по `GICD_TYPER`; `KernelArm8BitASID` — по фактическому `ID_AA64MMFR0_EL1.ASIDBits` (если 8-bit, включить 8-битный патч и для handset).
- [ ] Обновить design-доку и README ветки: отразить реальные факты и то, что `fastboot boot` 64-битного TWRP 3.2 на аппарате работает.
- [ ] Прогнать `python3 targets/board/board.py check` и `python3 targets/board/test_board.py`; добавить тесты на новые факты/исключения.

### Task 5: Загрузчик и первая загрузка seL4

- [ ] Подготовить toolchain-окружение (hermetic toolchain или `ANDROID_NDK_HOME`), собрать `--target albus` и прогнать `make albus-bringup` (QEMU-ветка должна остаться зелёной).
- [ ] Реализовать загрузочный стаб/loader под aboot:
  - Android boot image v0 с параметрами из Task 1;
  - QCDT v3 Motorola с board-id p0/p1;
  - обработка `x0 = DTB`, инициализация стека/BSS, при необходимости переход EL2→EL1;
  - упаковка seL4-ядра и bootstrap-задачи.
- [ ] Реализовать драйвер консоли MSM LSUART для `0x078af000` (текущий `targets/qemu64/root.rs` — PL011-only и для телефона не подходит); при необходимости использовать ramoops как резервный отладочный канал.
- [ ] Проверить SMP/PSCI на реальном GIC и таймере (8 ядер, PSCI conduit, IRQ 20/таймерный PPI).
- [ ] Загрузить первый образ seL4 через `fastboot boot` (без прошивки). Критерий готовности: seL4 стартует на телефоне, выводит диагностику в UART и запускает bootstrap-задачу.
- [ ] Только после стабильного temporary boot решать вопрос о прошивке в `boot`/`recovery`; предусмотреть восстановление stock-образов.

### Task 6: Что остаётся за рамками немедленной загрузки

- [ ] Драйверы и сервисы VioletOS для albus (дисплей, тач, хранилище, radio, audio, camera, power) — в `albus.json` они в `absent`; текущая ветка их не содержит.
- [ ] При необходимости — альтернативная цепочка через lk2nd (в lk2nd есть поддержка albus с board-id p0/p1), если штатный формат aboot окажется неудобным.
- [ ] Зафиксировать в README/доках фактическую процедуру проверки и ограничения (Verizon/регион, подпись образов, `Image not signed or corrupt`/`BAD KEY` на разблокированном загрузчике — норма).

---

## 3. Локальные ограничения и артефакты

- `python3 targets/board/board.py check` — OK, 5 описаний плат валидны.
- `python3 targets/board/test_board.py` — 16 тестов OK.
- Сборка albus-ядра локально не выполнялась: нет hermetic toolchain / `ANDROID_NDK_HOME`.
- Factory-дампы `~/moto-z2-play-backup/dts/albus_6.dts` и port-заметки в этом worktree отсутствуют; факты о carveout’ах нужно подтвердить на аппарате (Task 2).
- XDA напрямую отдаёт 403; используемые треды читались через `r.jina.ai`:
  - 64-bit TWRP 3.2 для albus (`t3729531`);
  - 64-bit LineageOS 15.1 для albus (`t3731228`).
- Внешние источники для сверки: LineageOS `android_device_motorola_albus`, `android_kernel_motorola_msm8953` (`lineage-18.1` и `lineage-15.1-64`), `rahulsnair/twrp_device_motorola_albus`, lk2nd PR 595.
