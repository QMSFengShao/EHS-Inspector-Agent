"""Build a clean, self-contained EHS v0.5.1 source release.

No .env, local law databases, audit fixtures, evidence, browser profile,
old archives, caches or private operator data are copied.
"""
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
from hashlib import sha256
import argparse
import json
import os
import tempfile

ROOT=Path(__file__).resolve().parent
ROOT_FILES=(".env.example","Caddyfile","compose.yaml","Dockerfile","README.md",
            "DELIVERY_v0.5.1.md","requirements.txt","requirements-demo.txt",
            "run_demo.py","install_demo_windows.bat","start_demo_windows.bat",
            "stop_demo_windows.bat","stop_demo_windows.ps1","package_release_v051.py")
DOCS=("equipment_watchlist_v051.json","LEGAL_OFFICIAL_SOURCES.json","WINDOWS_QUICK_START.md",
      "ENGINEERING_WORKBENCH_V051.md","LEGAL_CORPUS_V051.md","LAW_REFERENCE_RAG.md",
      "RAG_CITATION_REQUEST_V051.md","LOCAL_INSPECTION_HARD_RULES_V051.md",
      "OFFLINE_RESILIENCE_V051.md","SERVER_DEPLOY_API_FIRST.md","ARCHITECTURE.md")
STATIC=("app.css","app.js","index.html","workbench.css","workbench.js","workbench.html",
        "offline.css","offline-sw.js","offline_store.js","offline_zip.js","offline_integration.js",
        "i18n.css","i18n.js")
SCRIPTS=("build_law_rag.py","build_official_law_corpus.py")
def release_members(root=ROOT):
    names=set(ROOT_FILES)
    names.update("docs/"+n for n in DOCS)
    names.update("demo_server/static/"+n for n in STATIC)
    names.update("demo_server/samples/scene-0"+str(i)+".jpg" for i in range(1,4))
    names.update("scripts/"+n for n in SCRIPTS)
    names.add("ehs_harness/data/checks.json")
    for folder in ("demo_server","ehs_harness"):
        names.update(p.relative_to(root).as_posix() for p in (root/folder).glob("*.py"))
    for name in sorted(names):
        p=root/name
        if not p.is_file() or p.is_symlink() or not p.resolve().is_relative_to(root.resolve()):
            raise ValueError("Missing/unsafe release member: "+name)
        if p.suffix.lower() in (".py",".js",".css",".html",".md",".json",".txt",".yaml",".bat"):
            text=p.read_text(encoding="utf-8-sig")
            if name.startswith("demo_server/") and any(x in text.lower() for x in ("table62","table-6-2","表6-2")):
                raise ValueError("Project-specific template in generic release: "+name)
    return sorted(names)
def build(output):
    output=Path(output).resolve()
    if output.exists():raise FileExistsError("Will not overwrite existing release: "+str(output))
    output.parent.mkdir(parents=True,exist_ok=True)
    names=release_members()
    manifest={name:sha256((ROOT/name).read_bytes()).hexdigest() for name in names}
    fd,tmp=tempfile.mkstemp(prefix=".ehs-release-",suffix=".zip",dir=output.parent)
    os.close(fd)
    try:
        with ZipFile(tmp,"w",ZIP_DEFLATED,compresslevel=8) as z:
            for name in names:z.write(ROOT/name,name)
            z.writestr("RELEASE_SHA256SUMS.json",json.dumps(manifest,indent=2,sort_keys=True))
        with ZipFile(tmp) as z:
            if z.testzip() is not None or set(z.namelist())!=set(names)|{"RELEASE_SHA256SUMS.json"}:raise RuntimeError("Release archive verification failed")
            for name,digest in manifest.items():
                if sha256(z.read(name)).hexdigest()!=digest:raise RuntimeError("Hash mismatch: "+name)
            if b'<meta name="ehs-app-id" content="ehs-inspector-agent">' not in z.read("demo_server/static/index.html"):raise RuntimeError("Missing stable app identity")
        # Exclusive creation avoids clobbering an existing user release.
        with output.open("xb") as dst,open(tmp,"rb") as src:
            import shutil
            shutil.copyfileobj(src,dst)
        print("RELEASE_ZIP",output)
        print("RELEASE_FILES",len(names))
        print("RELEASE_BYTES",output.stat().st_size)
        print("RELEASE_SHA256",sha256(output.read_bytes()).hexdigest())
    finally:Path(tmp).unlink(missing_ok=True)
    return output

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output",type=Path,default=ROOT.parent/"EHS_Inspector_Agent_v0.5.1_r20.zip")
    build(parser.parse_args().output)
