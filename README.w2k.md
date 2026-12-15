# EccEdc for Windows 2000 (w2k branch)

This branch builds [EccEdc](https://github.com/saramibreak/EccEdc) so that it
runs on **Windows 2000 SP4**, next to the
[DiscImageCreator build for Windows 2000](https://github.com/ElCresh/DiscImageCreator/tree/w2k).
DiscImageCreator runs `EccEdc.exe check TOC|Sub FILE` (and `fix ... START END`
with some protections) after reading a CD; the official `EccEdc.exe` of the
DiscImageCreator 20260101 package needs the Visual C++ 2015-2019 runtime
(`MSVCP140.dll`, `VCRUNTIME140.dll`, `api-ms-win-crt-*`) and on Windows 2000
fails with "not a valid Win32 application". This one is compiled with
MinGW-w64, 32-bit, fully static, OS and subsystem version 5.0.

It runs on Windows 2000 SP4 and on every later Windows, with no Visual C++
runtime: RetroArchiver installs it on all of them, next to the static
DiscImageCreator build of the same fork family.

## Which source

EccEdc has no version option, and its last release tag is `20240901`. The
`EccEdc.exe` of DiscImageCreator 20260101 was linked on 2025-03-13 and does
not crash on `check TOC` without a `.toc` file ("Failed to read
[F:handleCheckOrFix][L:763]"), which is commit `bcdf432` (2025-01-15, the
last one before that date; the one after, `427dd57`, only adds an
`#include`). The branch starts there. One difference remains: that executable
reports a mode 2 sector without EDC whose subheader copies differ as a
warning, the source as an error. No published commit has it, so this build
does it inside `#ifdef ECCEDC_W2K` (see `CHANGES.w2k.txt`).

## Building

In a Linux shell (WSL works) with `i686-w64-mingw32-g++`:

```
make -f Makefile.mingw          # build/EccEdc.exe
make -f Makefile.mingw check    # imports vs Windows 2000 SP4 and XP SP3, version 5.0
make -f Makefile.mingw dist     # dist/EccEdc_20250115-w2k1.zip, same bytes every time
make -f Makefile.mingw clean
```

The source list is the one of `EccEdc/EccEdc.vcxproj` (the Windows build),
with `stdafx.h` force-included as in its Release configuration. The build is
the ANSI one, like the official MultiByte build; `_WIN32_WINNT` is `0x0500`.
EccEdc's printf formats are all C89, which the `msvcrt.dll` of Windows 2000
writes as the UCRT does, so MinGW's own printf is not used.

`w2k/condvar.c`: libstdc++ (the locks of `std::locale`, used by
`std::ifstream` in `checkex`) pulls in libgcc's thread code, which imports
the condition variable functions and `GetThreadId` of Windows Vista. The file
defines their import pointers, so the linker takes its versions: a list of
waiters with an event each, and `GetThreadId` through
`NtQueryInformationThread`. EccEdc has one thread, so nothing ever waits.

`w2k_build.h` is force-included from the Makefile rather than with an
`#include`: the error messages print `__LINE__`, which must stay the official
one. For the same reason the two changes in `EccEdc.cpp` end with `#line`.

## Tests

The official `EccEdc.exe` and this one were run on the same inputs
(Windows 11, 2026-12-15), comparing exit code, stdout, stderr, the
`_EccEdc.txt` log and every file the run writes, byte for byte: `check TOC`
and `check Sub` on real reads (a TechNet data CD, 715 MB, the way
DiscImageCreator calls it through `cmd`, and a 12-track audio CD), `checkex`,
a copy of the data CD with damaged sectors (user data, ECC, EDC, sync, MSF,
invalid and mode 0/2 bytes, reserved bytes, a 0x55 sector, a zero sector)
under `check` and `fix` with and without an LBA range, `write` in every mode
and mode 2 files from it (good and damaged), missing files and bad arguments.
All identical except the build line after the usage text. The log of `check
Sub` on the TechNet CD is identical to the one DiscImageCreator wrote during
the real read. On the ThinkPad 380Z (Windows 2000 SP4) the build starts and
writes the same output and logs as the official one on Windows 11 for the
damaged copy (only the system's text for an error code is in the language
of the system).

`tools/compare_official.py OFFICIAL.exe build/EccEdc.exe WORKDIR READS`
repeats the comparison (Windows, Python 3); `READS` is a folder with the two
reads, as described at the top of the script.
