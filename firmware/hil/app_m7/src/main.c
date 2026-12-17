// SPDX-License-Identifier: Apache-2.0
//
// HIL CM7 boot application: startup markers and session-bound UART observations.

#include <string.h>
#include <zephyr/device.h>
#include <zephyr/dfu/mcuboot.h>
#include <zephyr/drivers/hwinfo.h>
#include <zephyr/drivers/uart.h>
#include <zephyr/kernel.h>
#include <zephyr/sys/printk.h>

#define HIL_APP_NAME "bootlab-hil-m7"
#define SESSION_PREFIX "HIL_SESSION "
#define SESSION_LENGTH 32
#define TRIAL_COMMAND "HIL_TRIAL "

K_MSGQ_DEFINE(session_rx, sizeof(unsigned char), 128, 1);

static void session_rx_irq(const struct device *uart, void *user_data)
{
    unsigned char byte;

    ARG_UNUSED(user_data);
    uart_irq_update(uart);
    if (uart_irq_rx_ready(uart)) {
        while (uart_fifo_read(uart, &byte, 1) == 1) {
            (void)k_msgq_put(&session_rx, &byte, K_NO_WAIT);
        }
    }
}

static int run_startup_self_test(void)
{
    if (sizeof(void *) != 4) {
        return -1;
    }
    if (CONFIG_MAIN_STACK_SIZE < 2048) {
        return -2;
    }
    return 0;
}

int main(void)
{
    uint32_t reset_flags = 0;
    int reset_status = hwinfo_get_reset_cause(&reset_flags);
    const struct device *uart = DEVICE_DT_GET(DT_CHOSEN(zephyr_console));
    char line[sizeof(SESSION_PREFIX) + SESSION_LENGTH];
    size_t len = 0;
    bool overflow = false;
    bool observed_session = false;
    char last_session[SESSION_LENGTH + 1];
    unsigned char byte;

    if (reset_status == 0) {
        reset_status = hwinfo_clear_reset_cause();
    }
    int self_test = run_startup_self_test();

    if (!device_is_ready(uart) ||
        uart_irq_callback_user_data_set(uart, session_rx_irq, NULL) != 0) {
        return 0;
    }
    uart_irq_rx_enable(uart);
    printk("HIL_BANNER name=%s version=%s build=%s\n",
           HIL_APP_NAME, HIL_APP_VERSION, HIL_BUILD_ID);
    printk("HIL_SELF_TEST status=%s\n", self_test == 0 ? "pass" : "fail");
    while (true) {
        if (k_msgq_get(&session_rx, &byte, K_FOREVER) != 0) {
            continue;
        }
        if (byte != '\n') {
            if (len < sizeof(line) - 1) {
                line[len++] = byte;
            } else {
                overflow = true;
            }
            continue;
        }
        line[len] = '\0';
        const char *session = line + sizeof(SESSION_PREFIX) - 1;

        if (!overflow && len == sizeof(line) - 1 &&
            strncmp(line, SESSION_PREFIX, sizeof(SESSION_PREFIX) - 1) == 0 &&
            strspn(session, "0123456789abcdef") == SESSION_LENGTH) {
            memcpy(last_session, session, sizeof(last_session));
            observed_session = true;
            printk("HIL_OBSERVATION session=%s name=%s version=%s build=%s "
                   "self_test=%s reset_status=%d reset_flags=0x%08x\n",
                   session, HIL_APP_NAME, HIL_APP_VERSION, HIL_BUILD_ID,
                   self_test == 0 ? "pass" : "fail", reset_status,
                   (unsigned int)reset_flags);
        } else if (!overflow && observed_session &&
                   len == sizeof(TRIAL_COMMAND) - 1 + SESSION_LENGTH &&
                   strncmp(line, TRIAL_COMMAND, sizeof(TRIAL_COMMAND) - 1) == 0 &&
                   strcmp(line + sizeof(TRIAL_COMMAND) - 1, last_session) == 0) {
            int status = -1;

            observed_session = false;
            if (strcmp(HIL_APP_VERSION, "1.0.0") == 0 && self_test == 0 &&
                mcuboot_swap_type() == BOOT_SWAP_TYPE_NONE) {
                status = boot_request_upgrade(BOOT_UPGRADE_TEST);
            }
            printk("HIL_TRIAL_ACK session=%s status=%d swap=%d\n",
                   last_session, status, mcuboot_swap_type());
        }
        len = 0;
        overflow = false;
    }
}
