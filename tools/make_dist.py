#!/usr/bin/env python3
"""Build the release zip: same inputs, same bytes (fixed timestamps, sorted
entries, fixed attributes, text files with LF). Usage:
make_dist.py OUT.zip EXE   (the other files are read from the repo root)"""
import hashlib, sys, zipfile

FOLDER = "Release_w2k"
TOP = ["LICENSE", "NOTICE.w2k.txt", "CHANGES.w2k.txt", "README.w2k.md"]
STAMP = (2025, 1, 15, 0, 0, 0)

def add(z, name, data):
    info = zipfile.ZipInfo(name, STAMP)
    info.compress_type = zipfile.ZIP_DEFLATED
    info.create_system = 3
    info.external_attr = 0o100644 << 16
    z.writestr(info, data, compresslevel=9)

def main(out, exe):
    items = {FOLDER + "/EccEdc.exe": open(exe, "rb").read()}
    for n in TOP:
        items[n] = open(n, "rb").read().replace(b"\r\n", b"\n")
    with zipfile.ZipFile(out, "w") as z:
        for name in sorted(items):
            add(z, name, items[name])
    print(hashlib.sha256(open(out, "rb").read()).hexdigest() + "  " + out)

main(sys.argv[1], sys.argv[2])
