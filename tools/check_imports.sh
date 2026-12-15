#!/bin/sh
# Check that the .exe files import only functions present in Windows 2000
# SP4 and in Windows XP SP3. A function missing there would make startup
# fail with "entry point not found": better to find out here.
# Adapted from RetroArchiver's tests/check_imports.sh. The lists come from
# RetroArchiver's tests/w2k/ and tests/xp/ (exports by name of the DLLs of a
# plain Windows 2000 Professional SP4 install and of Windows XP SP3).
export LC_ALL=C
OBJDUMP=${OBJDUMP:-i686-w64-mingw32-objdump}
DIR=$(dirname "$0")
LIST2K=${LIST2K:-$DIR/w2k-sp4-exports.txt}
LISTXP=${LISTXP:-$DIR/xp-sp3-exports.txt}
[ -f "$LIST2K" ] || { echo "  $LIST2K is missing"; exit 2; }
[ -f "$LISTXP" ] || { echo "  $LISTXP is missing"; exit 2; }
[ $# -gt 0 ] || { echo "  usage: check_imports.sh EXE..."; exit 2; }
fail=0
tmp=$(mktemp)
trap 'rm -f "$tmp"' EXIT
for exe in "$@"; do
    [ -f "$exe" ] || { echo "  $exe is missing"; fail=1; continue; }
    # binutils up to 2.41 prints "vma hint name", 2.45 "vma ordinal hint name"
    # (with <none> for the ordinal): take the first field that is a name
    "$OBJDUMP" -p "$exe" | awk '
        /DLL Name:/ { dll = tolower($3); next }
        /^[[:space:]]*$/ { dll = "" }           # the imports of a DLL end here
        dll && $1 ~ /^[0-9a-f]+$/ {
            for (i = 2; i <= NF; i++)
                if ($i ~ /^[A-Za-z_?@][A-Za-z0-9_?@$.]*$/) { print dll " " $i; break }
        }
    ' | sort -u > "$tmp"
    if [ ! -s "$tmp" ]; then
        echo "  $exe: no imported functions read (objdump missing or format changed?)"
        exit 2
    fi
    ok=1
    missing=$(comm -23 "$tmp" "$LIST2K")
    if [ -n "$missing" ]; then
        echo "  $exe uses functions that Windows 2000 SP4 lacks:"
        echo "$missing" | sed 's/^/    /'
        ok=0
    fi
    # The XP list has only the DLLs RetroArchiver imports (no shlwapi.dll):
    # a DLL it does not know is checked against Windows 2000 only
    xpdlls=$(awk '{print $1}' "$LISTXP" | sort -u)
    unknown=""
    for dll in $(awk '{print $1}' "$tmp" | sort -u); do
        echo "$xpdlls" | grep -qx "$dll" || unknown="$unknown $dll"
    done
    missing=$(awk -v skip="$unknown" 'BEGIN { n = split(skip, a, " "); for (i = 1; i <= n; i++) s[a[i]] = 1 }
        !($1 in s)' "$tmp" | comm -23 - "$LISTXP")
    if [ -n "$missing" ]; then
        echo "  $exe uses functions that Windows XP SP3 lacks:"
        echo "$missing" | sed 's/^/    /'
        ok=0
    fi
    [ -z "$unknown" ] || echo "  not in the XP SP3 list, checked against Windows 2000 SP4 only:$unknown"
    if [ $ok = 1 ]; then
        echo "  $exe: $(wc -l < "$tmp") imported functions, all present in Windows 2000 SP4 (and in XP SP3 for the DLLs of its list)"
    else
        fail=1
    fi
    # Subsystem and OS version 5.0, so the loader of Windows 2000 accepts it
    ver=$("$OBJDUMP" -p "$exe" | awk '
        /^MajorOSystemVersion/ { a = $2 } /^MinorOSystemVersion/ { b = $2 }
        /^MajorSubsystemVersion/ { c = $2 } /^MinorSubsystemVersion/ { d = $2 }
        END { print a "." b " " c "." d }')
    if [ "$ver" != "5.0 5.0" ]; then
        echo "  $exe: OS/subsystem version $ver, expected 5.0 5.0"
        fail=1
    else
        echo "  $exe: OS and subsystem version 5.0"
    fi
done
exit $fail
