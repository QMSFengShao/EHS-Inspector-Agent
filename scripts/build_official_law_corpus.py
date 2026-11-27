"""Build the private official-origin article corpus; never bundle it in public ZIP.

Example (Windows):
  .venv\Scripts\python.exe scripts\build_official_law_corpus.py --proxy http://127.0.0.1:7890
By default, imports the 20 curated government sites into LOCALAPPDATA only.
A failed or incomplete source is skipped with a visible error; no fabricated text.
"""
from __future__ import annotations
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from demo_server.legal_corpus import import_source,corpus_status,db_path

def main() -> int:
    p=argparse.ArgumentParser(description="Import published legal articles from approved government sites")
    p.add_argument("--manifest",type=Path,default=ROOT/"docs"/"LEGAL_OFFICIAL_SOURCES.json")
    p.add_argument("--proxy",default=None,help="Optional local HTTP proxy")
    p.add_argument("--only",action="append",default=[],help="Only import given document IDs")
    p.add_argument("--output-log",type=Path,default=None)
    args=p.parse_args()
    catalog=json.loads(args.manifest.read_text(encoding="utf-8-sig"))
    docs=catalog["documents"]
    if args.only:
        docs=[x for x in docs if x["id"] in args.only]
    results=[];successes=0
    for idx,record in enumerate(docs,1):
        print(f"[{idx}/{len(docs)}] {record['title']}",flush=True)
        try:
            result=import_source(record,proxy=args.proxy)
            result["ok"]=True;successes+=1
            print("  OK: "+str(result["articles"])+" articles",flush=True)
        except Exception as exc:
            result={"ok":False,"document":record["title"],"source":record["official_url"],
                    "error":str(exc)[:240]}
            print("  FAILED: "+result["error"],flush=True)
        results.append(result)
    stats=corpus_status()
    report={"attempted":len(docs),"imported_this_run":successes,
            "failed_this_run":len(docs)-successes,
            "stored":stats,"database":str(db_path()),"results":results,
            "note":"Official government URL imported, but legal validity/applicability are not human verified."}
    output=args.output_log or (db_path().parent/"law_import_report.json")
    output.parent.mkdir(parents=True,exist_ok=True)
    output.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    print("SUMMARY "+json.dumps(stats,ensure_ascii=False),flush=True)
    print("REPORT "+str(output),flush=True)
    return 0 if successes==len(docs) else 2

if __name__=="__main__":
    raise SystemExit(main())
