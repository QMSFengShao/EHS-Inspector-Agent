"""Build the local source-reference index. No network, no source modification."""
from __future__ import annotations
import argparse
import json
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from demo_server.law_rag import build_catalog, index_path

def main():
    parser=argparse.ArgumentParser(description="Index section 1.2 references as unverified sources")
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=None)
    parser.add_argument("--source-name", type=str, default=None)
    args=parser.parse_args()
    catalog=build_catalog(args.source,args.output,source_name=args.source_name)
    counts={}
    for ref in catalog["records"]:
        counts[ref["category"]]=counts.get(ref["category"],0)+1
    print("SOURCE_NAME",catalog["source_name"])
    print("SOURCE_SHA256",catalog["source_sha256"])
    print("REFERENCE_COUNT",len(catalog["records"]))
    print("CATEGORIES_JSON",json.dumps(counts,ensure_ascii=True))
    print("LOCAL_INDEX",args.output or index_path())
    print("VERIFICATION",catalog["verification"])
    print("CAUTION: Report references are not independently verified laws")

if __name__=="__main__":
    main()
