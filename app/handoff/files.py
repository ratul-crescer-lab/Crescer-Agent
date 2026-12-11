"""Reading files: plain text out of common document types, and which names are never read at all.
Standard library only. PDF text needs pypdf or the pdftotext program; without either, the file is still filed, just not readable."""
import re, shutil, struct, subprocess, zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

TEXT = {"txt", "md", "csv", "tsv", "json", "log", "yaml", "yml", "ini", "cfg", "toml", "xml", "html", "htm", "py", "ipynb", "js", "ts", "cpp", "h", "sh", "sql", "r", "m", "geojson", "prj", "wkt"}
OFFICE = {"docx", "pptx", "xlsx"}
DATA = {"las", "laz", "xtf", "s7k", "tif", "tiff", "npy", "parquet", "zip", "gpkg", "shp", "jsf", "hsx", "raw", "bag", "pt", "pth", "onnx", "safetensors"}
READABLE = TEXT | OFFICE | {"pdf"}
DOCS = {"txt", "md", "pdf"} | OFFICE               # what counts as a document, as opposed to code or data
MAX_READ = 40_000_000
_PRIVATE = re.compile(r"(^\.|^id_(rsa|dsa|ecdsa|ed25519)|\.(pem|key|p12|pfx|kdbx|ppk|keystore|jks)$|^(credentials?|secrets?|passwords?|tokens?|service[-_]?account.*)(\.[a-z0-9]+)?$|bootstrap-keys|^authorized_keys$|^known_hosts$|\.env(\.|$)|^ntuser|^auth\.json$)", re.I)


def is_private_name(name: str) -> bool:
    """Hidden files and anything that looks like a key or password file. Never listed, opened or accepted."""
    return bool(_PRIVATE.search(name))


def ext(name: str) -> str:
    return name.rsplit(".", 1)[-1].lower() if "." in name.strip(".") else ""


def clean_name(name: str) -> str:
    name = re.sub(r'[\x00-\x1f<>:"|?*]', "", str(name).replace("\\", "/").split("/")[-1]).strip(" .") or "file"
    stem, dot, e = name.rpartition(".")
    return (stem[:110] + dot + e[:10]) if dot else name[:120]


def _xml(z, name):
    if z.getinfo(name).file_size > MAX_READ:
        raise ValueError("too large to read")
    return ET.fromstring(z.read(name))


def _t(node, tag="t"):
    return "".join(x.text or "" for x in node.iter() if x.tag.endswith("}" + tag))


def _docx(p):
    with zipfile.ZipFile(p) as z:
        out = []
        for para in _xml(z, "word/document.xml").iter():
            if not para.tag.endswith("}p"):
                continue
            line = _t(para).strip()
            if not line:
                continue
            style = next((v for x in para.iter() if x.tag.endswith("}pStyle") for v in x.attrib.values()), "")
            h = re.match(r"(?:Heading|Title)\s*(\d?)", style, re.I)
            bullet = any(x.tag.endswith("}numPr") for x in para.iter())
            out.append(("#" * int(h.group(1) or 1) + " " if h else "- " if bullet else "") + line)
        return "\n".join(out)


def _pptx(p):
    with zipfile.ZipFile(p) as z:
        names = sorted((n for n in z.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)), key=lambda n: int(re.search(r"\d+", n).group()))
        out = []
        for i, n in enumerate(names, 1):
            paras = [_t(x).strip() for x in _xml(z, n).iter() if x.tag.endswith("}p")]
            out.append(f"# Slide {i}\n" + "\n".join(t for t in paras if t))
        return "\n\n".join(out)


def _xlsx(p, rows=200):
    with zipfile.ZipFile(p) as z:
        shared = [_t(x) for x in _xml(z, "xl/sharedStrings.xml")] if "xl/sharedStrings.xml" in z.namelist() else []
        out = []
        for n in sorted(x for x in z.namelist() if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", x)):
            out.append("# " + n.split("/")[-1][:-4])
            for k, row in enumerate(x for x in _xml(z, n).iter() if x.tag.endswith("}row")):
                if k >= rows:
                    out.append("(more rows not shown)")
                    break
                cells = []
                for c in row:
                    v = next((x.text or "" for x in c if x.tag.endswith("}v")), "")
                    cells.append(shared[int(v)] if c.attrib.get("t") == "s" and v.isdigit() and int(v) < len(shared) else v or _t(c))
                out.append(", ".join(cells))
        return "\n".join(out)


def _pdf(p):
    try:
        from pypdf import PdfReader
        return "\n\n".join((pg.extract_text() or "") for pg in PdfReader(str(p)).pages[:80])
    except ImportError:
        pass
    if shutil.which("pdftotext"):
        r = subprocess.run(["pdftotext", "-l", "80", "-layout", str(p), "-"], capture_output=True, timeout=60)
        return r.stdout.decode("utf-8", "replace")
    raise ValueError("this machine cannot read PDF text yet (it needs pdftotext or pypdf)")


def _las(p):
    with open(p, "rb") as f:
        b = f.read(375)
    if b[:4] != b"LASF":
        raise ValueError("not a LAS file")
    major, minor, fmt = b[24], b[25], b[104] & 0x3F
    n = struct.unpack_from("<Q", b, 247)[0] if (major, minor) >= (1, 4) and len(b) >= 255 else struct.unpack_from("<I", b, 107)[0]
    xmax, xmin, ymax, ymin, zmax, zmin = struct.unpack_from("<6d", b, 179)
    return f"LAS {major}.{minor}, point format {fmt}, {n:,} points. X {xmin:.2f} to {xmax:.2f}, Y {ymin:.2f} to {ymax:.2f}, Z {zmin:.2f} to {zmax:.2f}."


def read_text(path, limit=200_000):
    """Returns (text, problem). Text is empty when the file is data, too large, or cannot be read; problem says why."""
    p, e = Path(path), ext(Path(path).name)
    try:
        if is_private_name(p.name):
            return "", "this looks like a key or password file, so it is never opened"
        if e in ("las", "laz"):
            return _las(p), ""
        if e not in READABLE:
            return "", "this type of file is recorded, not read"
        if p.stat().st_size > MAX_READ:
            return "", "too large to read in full"
        if e in OFFICE:
            return {"docx": _docx, "pptx": _pptx, "xlsx": _xlsx}[e](p)[:limit], ""
        if e == "pdf":
            t = _pdf(p)[:limit]
            return (t, "") if t.strip() else ("", "no text inside (probably a scan)")
        with open(p, "rb") as f:
            raw = f.read(limit * 2)
        if b"\0" in raw[:2000]:
            return "", "not a text file"
        return raw.decode("utf-8", "replace")[:limit], ""
    except Exception as ex:  # noqa: BLE001 - one unreadable file must not stop a folder
        return "", ("could not be read: " + str(ex))[:160]


def size(n) -> str:
    for u in ("B", "KB", "MB", "GB", "TB"):
        if n < 1000 or u == "TB":
            return f"{n:.0f} {u}" if u in ("B", "KB") else f"{n:.1f} {u}"
        n /= 1000
