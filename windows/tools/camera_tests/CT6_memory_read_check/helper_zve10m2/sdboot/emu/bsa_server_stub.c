/* Minimal stand-in for ZV-E10 II /usr/bin/bsa_server spawned by /usr/bin/startBTCore.sh in the §5.2 storm test. */
#include "../zv2boot_sys.h"

void _start(void)
{
    struct { i64 sec, nsec; } ts = { 2, 0 };
    sc(NR_nanosleep, (i64)&ts, 0, 0, 0, 0, 0);
    sc(NR_exit_group, 0, 0, 0, 0, 0, 0);
    for (;;) { }
}
