r"""Run the official EccEdc.exe and the w2k build on the same inputs and compare
stdout, stderr, exit code, the _EccEdc.txt log and every file the run writes,
byte for byte (on Windows: it runs both .exe files).
Usage: python compare_official.py OFFICIAL.exe NEW.exe WORKDIR READS
READS holds technet-cd1\official (CD01.bin/.img/.toc/.sub/.cue of a data CD)
and audio1\official (CD01.img/.toc/.sub/.cue and the track .bin files of an
audio CD), as DiscImageCreator wrote them. WORKDIR must be on the same NTFS
volume (the real reads are hard-linked there, not copied)."""
import hashlib, os, shutil, subprocess, sys

OFF, NEW, WORK, READS = [os.path.abspath(a) for a in sys.argv[1:5]]
TN = os.path.join(READS, r"technet-cd1\official")
AU = os.path.join(READS, r"audio1\official")
PRISTINE = os.path.join(WORK, "pristine")
RUN = os.path.join(WORK, "run")
SECT = 2352

def h(data):
    return hashlib.sha256(data).hexdigest()

def link(src, dst):
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    if not os.path.exists(dst):
        os.link(src, dst)

# ---- inputs -------------------------------------------------------------
def make_inputs():
    os.makedirs(PRISTINE, exist_ok=True)
    # full real dumps, hard links (read-only cases)
    for n in ["CD01.bin", "CD01.img", "CD01.toc", "CD01.sub", "CD01.cue"]:
        link(os.path.join(TN, n), os.path.join(PRISTINE, "tn", n))
    for n in os.listdir(AU):
        if n.endswith((".bin", ".img", ".toc", ".sub", ".cue")):
            link(os.path.join(AU, n), os.path.join(PRISTINE, "au", n))
    small = os.path.join(PRISTINE, "small")
    os.makedirs(small, exist_ok=True)
    N = 3000
    with open(os.path.join(TN, "CD01.img"), "rb") as f:
        img = bytearray(f.read(N * SECT))
    with open(os.path.join(TN, "CD01.sub"), "rb") as f:
        sub = f.read(N * 96)
    toc = open(os.path.join(TN, "CD01.toc"), "rb").read()
    for base in ["good", "bad"]:
        open(os.path.join(small, base + ".sub"), "wb").write(sub)
        open(os.path.join(small, base + ".toc"), "wb").write(toc)
    open(os.path.join(small, "good.img"), "wb").write(img)
    open(os.path.join(small, "nosidecar.img"), "wb").write(img)
    bad = bytearray(img)
    def s(lba): return lba * SECT
    bad[s(100) + 500] ^= 0xFF                 # user data: ecc/edc mismatch
    bad[s(101) + 2100] ^= 0x01                # ecc byte
    bad[s(102) + 2064] ^= 0x10                # edc byte
    bad[s(200) + 5] ^= 0xFF                   # sync
    bad[s(300) + 13] ^= 0x07                  # MSF second: bad msf
    bad[s(400) + 15] = 0x05                   # invalid mode
    bad[s(500) + 15] = 0x00                   # mode 0 with non-zero data
    bad[s(600) + 16:s(601)] = b"\x55" * 2336  # already replaced at 0x55
    bad[s(700):s(701)] = bytes(SECT)          # zero sector (zero sync)
    bad[s(800) + 0x814] = 0x12                # reserved not zero
    bad[s(900) + 15] = 0x02                   # mode 2 in a mode 1 track
    bad[s(901) + 15] = 0x82                   # mode byte with block indicators
    for lba in range(1500, 1510):             # a run of damaged sectors
        bad[s(lba) + 1000] ^= 0xA5
    open(os.path.join(small, "bad.img"), "wb").write(bad)
    # only one mode 2 sector without EDC whose subheader copies differ
    one = bytearray(img)
    one[s(900) + 15] = 0x02
    for base in ["nodec"]:
        open(os.path.join(small, base + ".sub"), "wb").write(sub)
        open(os.path.join(small, base + ".toc"), "wb").write(toc)
    open(os.path.join(small, "nodec.img"), "wb").write(one)
    open(os.path.join(small, "nosidecar_bad.img"), "wb").write(bad)
    # a cue for checkex on the damaged image
    open(os.path.join(small, "bad.cue"), "w").write(
        'FILE "bad.img" BINARY\n  TRACK 01 MODE1/2352\n    INDEX 01 00:00:00\n')

# ---- run ----------------------------------------------------------------
def snapshot(d):
    out = {}
    for root, _, files in os.walk(d):
        for n in files:
            p = os.path.join(root, n)
            rel = os.path.relpath(p, d)
            st = os.stat(p)
            out[rel] = (st.st_size, p)
    return out

def prepare(case):
    if os.path.exists(RUN):
        shutil.rmtree(RUN)
    os.makedirs(RUN)
    for rel in case["files"]:
        src = os.path.join(PRISTINE, rel)
        dst = os.path.join(RUN, os.path.basename(rel))
        if case.get("copy"):
            shutil.copyfile(src, dst)
        else:
            os.link(src, dst)

def run_one(exe, case):
    prepare(case)
    before = {k: v[0] for k, v in snapshot(RUN).items()}
    args = [a.replace("{RUN}", RUN) for a in case["args"]]
    if case.get("via_cmd"):
        # as DiscImageCreator runs it: _tsystem("\"\"exe\" check TOC \"path\"\"")
        cmd = '""%s" %s"' % (exe, " ".join(args))
        p = subprocess.run("cmd /d /c " + cmd, cwd=RUN, capture_output=True,
                           stdin=subprocess.DEVNULL)
    else:
        p = subprocess.run([exe] + args, cwd=RUN, capture_output=True,
                           stdin=subprocess.DEVNULL)
    res = {"exit": p.returncode, "stdout": p.stdout, "stderr": p.stderr, "files": {}}
    for rel, (size, path) in snapshot(RUN).items():
        if case.get("copy") or rel not in before:
            res["files"][rel] = open(path, "rb").read()
    return res

def first_diff(a, b):
    for i, (x, y) in enumerate(zip(a, b)):
        if x != y:
            return i
    return min(len(a), len(b))

def compare(name, case, expect_diff=()):
    a = run_one(OFF, case)
    b = run_one(NEW, case)
    ok = True
    lines = []
    for k in ["exit", "stdout", "stderr"]:
        if a[k] != b[k] and k not in expect_diff:
            ok = False
            if k == "exit":
                lines.append("  exit %s vs %s" % (a[k], b[k]))
            else:
                i = first_diff(a[k], b[k])
                lines.append("  %s differs at %d: %r / %r" % (k, i, a[k][i-40:i+60], b[k][i-40:i+60]))
    names = sorted(set(a["files"]) | set(b["files"]))
    for n in names:
        x, y = a["files"].get(n), b["files"].get(n)
        if x != y:
            ok = False
            lines.append("  file %s differs (%s vs %s bytes)" % (n, None if x is None else len(x), None if y is None else len(y)))
    log = [n for n in names if n.endswith("_EccEdc.txt")]
    loginfo = ", ".join("%s %d bytes %s" % (n, len(a["files"][n]), h(a["files"][n])[:12]) for n in log if n in a["files"])
    mod = [n for n in names if not n.endswith("_EccEdc.txt")]
    modinfo = ", ".join("%s %s" % (n, h(a["files"][n])[:12]) for n in mod if n in a["files"])
    status = "SAME" if ok else "DIFF"
    print("%s %-34s exit=%s stdout=%dB stderr=%dB%s%s%s" % (
        status, name, a["exit"], len(a["stdout"]), len(a["stderr"]),
        " [expected diff: %s]" % ",".join(expect_diff) if expect_diff else "",
        "; log: " + loginfo if loginfo else "", "; files: " + modinfo if modinfo else ""))
    for l in lines:
        print(l)
    if expect_diff:
        for k in expect_diff:
            print("  official %s: %r" % (k, a[k][-200:]))
            print("  w2k      %s: %r" % (k, b[k][-200:]))
    sys.stdout.flush()
    return ok

def main():
    make_inputs()
    R = "{RUN}"
    au_files = ["au/" + n for n in os.listdir(os.path.join(PRISTINE, "au"))]
    cases = [
        # what DiscImageCreator runs, on the real dumps
        ("tn check TOC CD01.bin", {"files": ["tn/CD01.bin", "tn/CD01.toc"], "args": ["check", "TOC", '"%s\\CD01.bin"' % R], "via_cmd": True}),
        ("tn check Sub CD01.img", {"files": ["tn/CD01.img", "tn/CD01.sub"], "args": ["check", "Sub", '"%s\\CD01.img"' % R], "via_cmd": True}),
        ("au check TOC CD01.img", {"files": ["au/CD01.img", "au/CD01.toc"], "args": ["check", "TOC", R + "\\CD01.img"]}),
        ("au check Sub CD01.img", {"files": ["au/CD01.img", "au/CD01.sub"], "args": ["check", "Sub", R + "\\CD01.img"]}),
        ("au check Sub Track all", {"files": ["au/CD01 (Track all).img", "au/CD01.sub"], "args": ["check", "Sub", R + "\\CD01 (Track all).img"]}),
        ("au check TOC Track 01", {"files": ["au/CD01 (Track 01).bin"], "args": ["check", "TOC", R + "\\CD01 (Track 01).bin"]}),
        ("tn checkex CD01.cue (cue 2nd)", {"files": ["tn/CD01.bin", "tn/CD01.cue"], "args": ["checkex", R + "\\CD01.cue", "TOC"]}),
        ("au checkex CD01.cue (cue 2nd)", {"files": au_files, "args": ["checkex", R + "\\CD01.cue", "TOC"]}),
        ("small checkex bad.cue (cue 2nd)", {"files": ["small/bad.img", "small/bad.cue"], "args": ["checkex", R + "\\bad.cue", "TOC"]}),
        ("tn checkex CD01.cue", {"files": ["tn/CD01.bin", "tn/CD01.cue"], "args": ["checkex", "TOC", R + "\\CD01.cue"]}),
        ("au checkex CD01.cue", {"files": au_files, "args": ["checkex", "TOC", R + "\\CD01.cue"]}),
        # damaged copy
        ("small check TOC good", {"files": ["small/good.img", "small/good.toc"], "args": ["check", "TOC", R + "\\good.img"]}),
        ("small check TOC bad", {"files": ["small/bad.img", "small/bad.toc"], "args": ["check", "TOC", R + "\\bad.img"]}),
        ("small check Sub bad", {"files": ["small/bad.img", "small/bad.sub"], "args": ["check", "Sub", R + "\\bad.img"]}),
        ("small check TOC nodec only", {"files": ["small/nodec.img", "small/nodec.toc"], "args": ["check", "TOC", R + "\\nodec.img"]}),
        ("small check Sub nodec only", {"files": ["small/nodec.img", "small/nodec.sub"], "args": ["check", "Sub", R + "\\nodec.img"]}),
        ("small fix TOC nodec only", {"files": ["small/nodec.img", "small/nodec.toc"], "args": ["fix", "TOC", R + "\\nodec.img"], "copy": True}),
        ("small check no sidecar bad", {"files": ["small/nosidecar_bad.img"], "args": ["check", "TOC", R + "\\nosidecar_bad.img"]}),
        ("small check Sub no sidecar", {"files": ["small/nosidecar.img"], "args": ["check", "Sub", R + "\\nosidecar.img"]}),
        ("small checkex bad.cue", {"files": ["small/bad.img", "small/bad.cue"], "args": ["checkex", "TOC", R + "\\bad.cue"]}),
        ("small fix TOC bad", {"files": ["small/bad.img", "small/bad.toc"], "args": ["fix", "TOC", R + "\\bad.img"], "copy": True}),
        ("small fix Sub bad", {"files": ["small/bad.img", "small/bad.sub"], "args": ["fix", "Sub", R + "\\bad.img"], "copy": True}),
        ("small fix TOC bad 150 650", {"files": ["small/bad.img", "small/bad.toc"], "args": ["fix", "TOC", '"%s\\bad.img"' % R, "150", "650"], "copy": True, "via_cmd": True}),
        ("small fix Sub bad 1500 1505", {"files": ["small/bad.img", "small/bad.sub"], "args": ["fix", "Sub", R + "\\bad.img", "1500", "1505"], "copy": True}),
        ("small fix no sidecar", {"files": ["small/nosidecar_bad.img"], "args": ["fix", "TOC", R + "\\nosidecar_bad.img"], "copy": True}),
        # write, then check what it wrote (mode 1, mode 2 form 1, mode 2 form 2)
        ("write mode 0", {"files": [], "args": ["write", R + "\\w0.bin", "0", "2", "0", "1", "300"]}),
        ("write mode 1", {"files": [], "args": ["write", R + "\\w1.bin", "0", "2", "0", "2", "300"]}),
        ("write mode 2 form 1", {"files": [], "args": ["write", R + "\\w2.bin", "0", "2", "0", "3", "300"]}),
        ("write mode 2 form 2", {"files": [], "args": ["write", R + "\\w3.bin", "1", "0", "0", "4", "300"]}),
        ("write mode 2", {"files": [], "args": ["write", R + "\\w5.bin", "0", "2", "0", "5", "300"]}),
        ("write invalid mode", {"files": [], "args": ["write", R + "\\w9.bin", "0", "2", "0", "9", "3"]}),
        # errors
        ("write into a missing folder", {"files": [], "args": ["write", R + "\\nodir\\w.bin", "0", "2", "0", "2", "3"]}),
        ("check missing file", {"files": [], "args": ["check", "TOC", R + "\\missing.img"]}),
        ("fix bad LBA argument", {"files": [], "args": ["fix", "TOC", "x.img", "1a", "2"], "expect_diff": ("stdout",)}),
    ]
    allok = True
    for name, case in cases:
        allok &= compare(name, case, expect_diff=case.get("expect_diff", ()))
    # the generated mode 2 files, checked and damaged
    for mode in ["1", "3", "4", "5"]:
        case = {"files": [], "args": ["write", R + "\\m.bin", "0", "2", "0", mode, "200"]}
        a = run_one(OFF, case)
        data = bytearray(a["files"]["m.bin"])
        os.makedirs(os.path.join(PRISTINE, "m" + mode), exist_ok=True)
        open(os.path.join(PRISTINE, "m" + mode, "m.bin"), "wb").write(data)
        data[10 * SECT + 100] ^= 0xFF        # user data
        data[20 * SECT + 16] ^= 0x01         # subheader
        data[30 * SECT + 2340] ^= 0x01       # edc
        data[40 * SECT + 18] = 0x20          # submode: form 2 bit on a form 1 sector
        open(os.path.join(PRISTINE, "m" + mode, "mbad.bin"), "wb").write(data)
        allok &= compare("check mode2 %s good" % mode, {"files": ["m%s/m.bin" % mode], "args": ["check", "Sub", R + "\\m.bin"]})
        allok &= compare("check mode2 %s bad" % mode, {"files": ["m%s/mbad.bin" % mode], "args": ["check", "Sub", R + "\\mbad.bin"]})
        allok &= compare("fix mode2 %s bad" % mode, {"files": ["m%s/mbad.bin" % mode], "args": ["fix", "Sub", R + "\\mbad.bin"], "copy": True})
    # usage: the w2k build prints one more line (the build line)
    compare("usage (no arguments)", {"files": [], "args": []}, expect_diff=("stdout",))
    shutil.rmtree(RUN)
    print("ALL SAME (apart from the expected build line)" if allok else "SOME DIFFER")

main()
