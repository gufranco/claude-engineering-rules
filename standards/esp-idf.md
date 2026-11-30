# ESP-IDF

## Scope

Loaded on demand for ESP-IDF firmware: tasks, interrupts, storage, Wi-Fi, partitions, OTA and signing. General C rules live in [`embedded-c.md`](embedded-c.md); power-loss design lives in [`firmware-update-safety.md`](firmware-update-safety.md).

## Core Rule

The ESP-IDF version a project pins decides every rule here. Read the documentation of that version, and never carry a rule across a version change without reading it again.

## Sources

Read at tag `v5.3.1` of <https://github.com/espressif/esp-idf>, under `docs/en/` and `components/`. Each row names the file and its section. The repository is Apache-2.0; the rules restate facts in their own words. `Mechanism` marks an engineering rule with no vendor sentence behind it.

## Errors

| Rule | Source |
|---|---|
| Check every `esp_err_t`. Propagate with `ESP_RETURN_ON_ERROR` or `ESP_GOTO_ON_ERROR`, releasing what was acquired | `api-guides/error-handling.rst`, Error Handling Patterns |
| `ESP_ERROR_CHECK` calls `abort()`. It belongs in startup code that cannot continue, never in a component, and never around input, network or storage. The examples use it to stay short | same, ESP_ERROR_CHECK Macro and Error Handling Patterns item 3 |
| In an interrupt handler use the `_ISR` variants of the check macros; the plain ones cannot be called there | same, CHECK MACROS Examples |
| A retry loop has a count. The documented pattern that repeats while the call times out is adapted with a bound | same, Error Handling Patterns item 1; the bound is a mechanism rule |

## Tasks And Cores

| Rule | Source |
|---|---|
| Stack depth is in bytes, not words | `api-reference/system/freertos_idf.rst`, Tasks, Creation |
| A task function never returns. It ends with `vTaskDelete(NULL)` after releasing what it holds | same, Execution and Deletion |
| Never delete a task that may be running on the other core or holding a mutex. Ask it to stop and let it delete itself | same, Deletion |
| `vTaskSuspendAll` suspends one core and is not mutual exclusion | same, Scheduler Suspension, warning |
| Disabling interrupts affects one core and is not mutual exclusion. Use a critical section with a `portMUX_TYPE` spinlock | same, Disabling Interrupts |
| Inside a critical section call no FreeRTOS API and nothing that blocks or yields, and keep it to a few accesses | same, Restrictions and Considerations |
| Two ready tasks of the same priority are not guaranteed to alternate, and priority alone does not order tasks on two cores | same, Time Slicing and Fixed Priority |
| A task that uses `float` is pinned to its current core, and an interrupt handler uses no `float` by default | same, Floating Point Usage |
| Measure each stack with `uxTaskGetStackHighWaterMark` after its peak, keep a margin, and record both numbers | `api-guides/performance/ram-usage.rst`, Reducing Stack Sizes |
| Enable an end-of-stack check. Neither canaries nor the watchpoint catches every overflow | same; `api-guides/fatal-errors.rst`, FreeRTOS End of Stack Watchpoint |
| Keep large arrays off task stacks, and treat formatting functions as heavy stack users | `api-guides/performance/ram-usage.rst`, Reducing Stack Sizes |
| Watch the largest free block as well as the free total | same, Measuring Dynamic Memory Usage |

## Watchdogs

| Rule | Source |
|---|---|
| Keep the task watchdog initialized and subscribed. A call to `esp_task_wdt_deinit` unsubscribes the idle tasks and turns the check off for the whole system | `api-reference/system/wdts.rst`, Task Watchdog Timer, Usage |
| Subscribe every task whose stall must be noticed; the idle tasks alone do not show which one stopped | same, Usage |
| A timeout only prints by default. Set the panic option where a stall must reset the device | same, Configuration, note |
| A long flash erase can trip the watchdog. Raise the timeout for that operation and restore it, instead of removing the watchdog | same, Configuration, note |
| Neither a critical section nor an interrupt handler waits for another event | same, Interrupt Watchdog Timer, Tuning |
| Keep the bootloader watchdog: it resets a boot that does not reach the main function | `api-guides/bootloader.rst`, Watchdog |
| A run under OpenOCD proves nothing about watchdogs, which stay disabled after a breakpoint | `api-reference/system/wdts.rst`, JTAG & Watchdogs |

## Interrupts And DMA

| Rule | Source |
|---|---|
| Allocate an interrupt from a pinned task, and free it on the core that allocated it | `api-reference/system/intr_alloc.rst`, Multicore Issues |
| A handler registered with `ESP_INTR_FLAG_IRAM` keeps its code in IRAM and all its data in DRAM; constants and strings are marked `DRAM_ATTR` or `DRAM_STR` | same, IRAM-Safe Interrupt Handlers; `api-guides/memory-types.rst`, How to Place Code in IRAM |
| A shared interrupt is level-triggered, and each handler checks its own peripheral's status | `api-reference/system/intr_alloc.rst`, Overview |
| Mask a source's status bits before its handler is disabled. An unhandled, unmasked status triggers forever | same, Multiple Handlers Sharing A Source |
| DMA buffers are in DRAM, word-aligned, static or allocated with `MALLOC_CAP_DMA`; never on a stack that may be in PSRAM | `api-guides/memory-types.rst`, DMA-Capable Requirement |

## NVS

| Rule | Source |
|---|---|
| A change is stored only after `nvs_commit` returns `ESP_OK`. The message a user sees follows that result | `components/nvs_flash/include/nvs.h`, `nvs_commit` |
| `nvs_flash_init` can return `ESP_ERR_NVS_NO_FREE_PAGES`. Recovery that erases NVS destroys every setting, so it is a deliberate migration step with a message, never a silent default | `components/nvs_flash/include/nvs_flash.h`, `nvs_flash_init` |
| Power loss can lose only the pair being written. Data that must change together is one blob, or carries a generation number written last | `api-reference/storage/nvs_flash.rst`, Security, Tampering, and Robustness |
| A key and a namespace are at most 15 characters, and reading with another type fails. Renaming or retyping a key is a migration | same, Keys and Values and Namespaces |
| Plain NVS can be read and changed by anyone holding the flash chip. Never store a credential there that the threat model must protect without NVS encryption | same, Security, Tampering, and Robustness |
| Every persisted format carries a version, a migration from each shipped version, and a test per migration | Mechanism: devices skip releases |

## Wi-Fi

| Rule | Source |
|---|---|
| Set the threshold `authmode` explicitly. The zero value `WIFI_AUTH_OPEN` is also what an unset field holds: with a password of 8 characters or more the driver raises it to WPA2, and without one an open network is accepted | `components/esp_wifi/include/esp_wifi_types_generic.h`, `wifi_scan_threshold_t` |
| On a disconnect event, reconnect only when the disconnect was not requested by the application | `api-guides/wifi.rst`, WIFI_EVENT_STA_DISCONNECTED |
| Reconnect with a delay that grows and a stated cap | Mechanism: an immediate reconnect in the handler loops against an absent access point |
| Treat a connection as usable only after `IP_EVENT_STA_GOT_IP`, and rebuild sockets when the address changed | `api-guides/wifi.rst`, IP_EVENT_STA_GOT_IP |
| Candidate credentials are persisted only after an address is obtained, rechecked against cancellation in the same lock | Mechanism: an abandoned attempt must not replace working credentials |
| A failed erase of stored credentials is reported as failed | Mechanism: the network is still remembered |

## Partitions And Size

| Rule | Source |
|---|---|
| An app partition starts on a 64 KB boundary, and its size is a multiple of 4 KB | `api-guides/partition-tables.rst`, Offset & Size |
| Two OTA slots and an OTA data partition of `0x2000` bytes | `api-reference/system/ota.rst`, OTA Process Overview and OTA Data Partition |
| A signed V2 image is padded to the flash MMU page, 64 KB by default, then gains a 4 KB signature. The size budget is that padded, signed file, never the raw one | `security/secure-boot-v2.rst`, Secure Padding |
| Record the slot size, the padded size and the bytes left before the next 64 KB step with each release | Mechanism: one added string can cost a whole step |
| A failed size check still leaves binaries on disk. Never flash one after a failed build | `api-guides/partition-tables.rst`, Partition Size Checks, note |
| Changing the table does not erase data stored under the old one. A table change on a shipped product is a migration, and OTA does not flash a new bootloader | same, Flashing the Partition Table; `api-guides/bootloader.rst`, Bootloader Compatibility |
| Custom data uses a partition type from `0x40` up | `api-guides/partition-tables.rst`, Type Field |

## OTA And Rollback

| Rule | Source |
|---|---|
| Enable `CONFIG_BOOTLOADER_APP_ROLLBACK_ENABLE`. Without it the new and pending states are not used, so an image that never confirms itself stays bootable | `api-reference/system/ota.rst`, App OTA State |
| Confirm the image only after a self-test that can fail, and that covers what the product needs to update itself again: storage, network or the local update path, and the peripherals that gate them. A self-test that always returns true removes the rollback | same, App Rollback and Rollback Process |
| Nothing that can stop or repeat forever runs after the confirmation and before an update path works | Mechanism: after `ESP_OTA_IMG_VALID` there is no return |
| Keep the time from boot to confirmation short, since a power loss before it rolls back a good image | same, Unexpected Reset |
| A running image that is not confirmed cannot start another update | `components/app_update/include/esp_ota_ops.h`, `esp_ota_begin` |
| `esp_ota_end` validates the image. Call `esp_ota_set_boot_partition` only after it returns `ESP_OK` | same, `esp_ota_end` and `esp_ota_set_boot_partition` |
| Test an update with the bootloader binary the product shipped | `api-guides/bootloader.rst`, Bootloader Compatibility |
| Verifying signed updates without hardware Secure Boot needs both `CONFIG_SECURE_SIGNED_APPS_NO_SECURE_BOOT` and `CONFIG_SECURE_SIGNED_ON_UPDATE_NO_SECURE_BOOT`. A signed file on a device that does not check it is unsigned for every practical purpose | `api-reference/system/ota.rst`, Secure OTA Updates Without Secure Boot |
| Turning on enforcement, Secure Boot, anti-rollback or flash encryption is a one-way door that the owner opens by hand | same, Anti-rollback: a programmed eFuse bit never reverts |

## Build

- The image tag is pinned and the build runs in the container: `docker run --rm -v "$PWD":/project -w /project espressif/idf:v5.3.1 idf.py build`.
- The signing key is present only in the step that signs. A build that runs third-party code never shares a step, a directory or an environment with it.
- `sdkconfig.defaults` is the reviewed source. A generated `sdkconfig` that differs from it is explained in the change.

## Forbidden Patterns

| Pattern | Reason |
|---|---|
| `esp_task_wdt_deinit()` to silence a timeout | Removes the check for every task |
| `xQueueReceive(q, &x, portMAX_DELAY)` in a boot step | A wait with no bound and no result |
| `esp_ota_mark_app_valid_cancel_rollback()` as the first line of `app_main` | Confirms before anything was tested |
| Erasing NVS on any init error | Loses every setting to fix one |
| Comparing the unsigned `.bin` with the slot size | The signed image is up to 68 KB larger |

## Verification

A firmware change is done when the container build has no warning, the host suite passes under the sanitizers, the padded signed size is reported against the slot, and any run-time claim carries a record from [`bench-evidence.md`](bench-evidence.md).

## Cross-References

- [`embedded-c.md`](embedded-c.md), [`firmware-update-safety.md`](firmware-update-safety.md), [`embedded-testing.md`](embedded-testing.md), [`security.md`](security.md).
