// SPDX-License-Identifier: Apache-2.0
//
// Minimal HIL CM7 boot application (PR 02 Day 04).
// Emits a stable banner for the observation contract: version, build ID,
// and self-test status. Carries no secrets and holds CM4 at reset.

#include <zephyr/kernel.h>
#include <zephyr/sys/printk.h>

#define HIL_APP_NAME "bootlab-hil-m7"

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
    int self_test = run_startup_self_test();

    printk("HIL_BANNER name=%s version=%s build=%s\n",
           HIL_APP_NAME, HIL_APP_VERSION, HIL_BUILD_ID);
    printk("HIL_SELF_TEST status=%s\n", self_test == 0 ? "pass" : "fail");
    return 0;
}
