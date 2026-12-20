# Semihosting on Arm Cortex-M

Semihosting lets a program on a microcontroller use the host computer for
input and output: `printf` output, the exit code, command line arguments and
files. picolibc implements it, and the toolchain links it when
`use_semihosting` is on (see the README).

Each semihosting call is a `bkpt 0xAB` instruction, with the operation in `r0`
and its argument in `r1`. A debugger or an emulator stops the program there,
does the operation, puts the result in `r0` and resumes it. With nothing
attached to answer, the `bkpt` escalates to a hard fault, and a program that
prints or exits stops there.

This page lists the ways around that. libhal has used each of them.

## 1. Link semihosting only into programs that run under a debugger

Leave `use_semihosting` off, and add the flags to the programs that need them,
such as tests that run under QEMU:

```cmake
target_link_options(my_test PRIVATE -nostartfiles -lcrt0-semihost -lsemihost)
```

`-lcrt0-semihost` is picolibc's startup code with semihosting, which passes
`main()`'s return value to the host. If the program brings its own startup
code, keep `-nostartfiles` and link only `-lsemihost`.

libexcept's and freertos's QEMU tests do this, as do this repo's demos on
baremetal targets. This is the simplest option, and the one we recommend.

## 2. Make the debugger or emulator answer the calls

A debugger only answers semihosting calls when told to:

- **pyOCD:** `pyocd gdbserver --semihost --target=<target>`
- **GDB with OpenOCD or another server:** `monitor arm semihosting enable`
- **QEMU:** `qemu-system-arm -M <machine> -semihosting-config enable=on,target=native -kernel <program>`

Without this, a debugger stops at the `bkpt` and reports `SIGTRAP` in
`sys_semihost`. Enable it, then `continue`.

## 3. Call semihosting directly

A program that needs only output and an exit code can skip picolibc's library
and issue the calls itself. libexcept's tests do this, in
`tests/cortex_m/startup.cpp`:

```cpp
std::uint32_t semihost(std::uint32_t p_operation, void const* p_argument)
{
  register std::uint32_t operation asm("r0") = p_operation;
  register void const* argument asm("r1") = p_argument;
  asm volatile("bkpt 0xAB" : "+r"(operation) : "r"(argument) : "memory");
  return operation;
}
```

Useful operations:

| Operation | Number | Argument |
| --- | --- | --- |
| `SYS_WRITE0` | `0x04` | pointer to a null-terminated string |
| `SYS_EXIT_EXTENDED` | `0x20` | pointer to `{0x20026, exit code}` (`ADP_Stopped_ApplicationExit`) |
| `SYS_GET_CMDLINE` | `0x15` | pointer to `{buffer pointer, buffer length}` |

The program still needs a debugger or emulator to answer. This only makes
the calls easy to see and to leave out.

## 4. Skip the call when no debugger is attached

libhal-arm-mcu did this until semihosting was turned off by default. It wraps
picolibc's `sys_semihost` with the linker (`-Wl,--wrap=sys_semihost`) and
only issues the `bkpt` when a debugger is attached. Otherwise it returns `-1`,
which picolibc treats as a failed call:

```cpp
extern "C" int __wrap_sys_semihost(int p_reason, void* p_argument)
{
  // DHCSR bit 0, C_DEBUGEN: a debugger has enabled halting debug
  auto const dhcsr = *reinterpret_cast<std::uint32_t volatile*>(0xE000EDF0);
  if ((dhcsr & 1U) == 0) {
    return -1;
  }
  register int reason asm("r0") = p_reason;
  register void* argument asm("r1") = p_argument;
  asm volatile("bkpt 0xAB" : "+r"(reason) : "r"(argument) : "memory");
  return reason;
}
```

Traps we found:

- **C_DEBUGEN stays set after the debugger leaves.** It survives a reset, so
  after a pyOCD session the program still thinks a debugger is attached and
  stops at its first `bkpt`. Clear it with
  `pyocd commander -t <target> -c "write32 0xE000EDF0 0xA05F0000"` or
  power-cycle the board.
- **QEMU doesn't set C_DEBUGEN.** With this wrapper, a program under QEMU
  never makes a semihosting call, so its output and exit code are lost.
- **Armv6-M (Cortex-M0, M0+).** We only used this check on Cortex-M3 and M4
  (`__thumb2__`). Check the chip's manual before relying on software reading
  DHCSR on other cores.
- **picolibc's `sys_semihost_get_cmdline`** also issues a call, so it needs
  the same wrapper (`-Wl,--wrap=sys_semihost_get_cmdline`). `SYS_GET_CMDLINE`
  takes a pointer to a `{buffer pointer, buffer length}` block, not the
  buffer itself.

## 5. Step over the `bkpt` in the hard fault handler

libhal-arm-mcu also replaced picolibc's hard fault handler
(`-Wl,--wrap=arm_hardfault_isr`) with one that steps over semihosting calls.
It doesn't read DHCSR, so it also works after a debugger has left. When the
fault came from a `bkpt`, HFSR (`0xE000ED2C`) has DEBUGEVT (bit 31) set. The
handler then:

1. finds the stacked registers, on the main or process stack depending on
   bit 2 of the `EXC_RETURN` value in `lr`;
2. clears DEBUGEVT by writing the bit back to HFSR;
3. adds 2 to the stacked `pc`, past the 16-bit `bkpt`;
4. sets the stacked `r0` to `-1`, so the call fails;
5. returns, and the program continues after the `bkpt`.

Any other hard fault stays in the handler. The costs: every semihosting call
becomes a fault, every other `bkpt` in the program is skipped too, and it
only covers the time this handler is in the vector table. libhal-arm-mcu
installs its own fault handlers once interrupts are set up. HFSR is
Armv7-M and later.
