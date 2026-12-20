#!/bin/sh
# Run only on the fixed, numbered files staged by qualify_ofx.py.
set -eu
export LC_ALL=C TZ=UTC SGML_CATALOG_FILES='' SGML_SEARCH_PATH=''
unset SP_ENCODING SP_BCTF SP_CHARSET_FIXED SP_SYSTEM_CHARSET
base=$(realpath "$1/usr")
export LD_LIBRARY_PATH="$base/lib:$base/lib/x86_64-linux-gnu"
export OFX_DTD_PATH="$base/share/libofx7/libofx/dtd"
sp="$base/bin/onsgmls"
dump="$base/bin/ofxdump"
"$dump" -V > version 2>&1
grep -q 'libofx 0\.10\.9$' version
"$sp" -v -R -D . -s ofxmain.dtd 0.raw 2> sp_version
grep -q '"OpenSP" version "1\.5\.2"' sp_version

for input in *.ofx; do
    id=${input%.ofx}
    for mode in raw entities unicode adapted; do
        file="$id.$mode"
        test -f "$file" || continue
        case "$mode" in
            raw|entities) coding=identity ;;
            *) coding=utf-8 ;;
        esac
        status=0
        SP_BCTF="$coding" timeout 10 "$sp" -R -D . ofxmain.dtd "$file" > "$file.out" 2> "$file.err" || status=$?
        case "$status" in
            0) grep -qx C "$file.out" ;;
            1) grep -Eq ":(\\./)?$file:.*:E:" "$file.err" || { head "$file.err" >&2; exit 1; } ;;
            *) exit "$status" ;;
        esac
        echo "$status" > "$file.status"
    done
    status=0
    timeout 10 "$dump" "$input" > "$id.dump" 2> "$id.log" || status=$?
    if [ "$status" -ne 0 ]; then
        [ "$status" -lt 124 ] && grep -q 'LibOFX ERROR' "$id.log" || { head "$id.log" >&2; exit 1; }
    fi
    echo "$status" > "$id.exit"
    grep -q 'DTD found: .*ofx160.dtd' "$id.log" || { head "$id.log" >&2; exit 1; }
done
