"""Freeze independent distances from original Fiji measurements; no candidate."""
from pathlib import Path
import argparse,hashlib,json,shutil,sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from reproducibility import marker_calibration_reference as reference
from reproducibility.reference_runtime import execute_queries,values


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();output=args.output.resolve();output.mkdir(parents=True,exist_ok=False)
    if shutil.disk_usage(output).free<100*1024**2:raise RuntimeError('Native freeze needs 100 MB free.')
    paths=[Path(reference.__file__).resolve(),reference.INPUT,Path(__file__).resolve()]
    pins={p.relative_to(ROOT).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    cases=reference.cases()
    native=execute_queries([reference.query(case) for case in cases],output,name='calibrated-native-distances',timeout=180)
    rows=[{'case':case,'expected':reference.unpack(case,list(values(row)))} for case,row in zip(cases,native['rows'],strict=True)]
    after={p.relative_to(ROOT).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    if after!=pins:raise RuntimeError('Original native inputs or producer changed during freeze.')
    payload={'sources':pins,'runtime':{k:native[k] for k in ('R','webR','wasm_sha256')},
             'rows':rows,'scope':'Full native R nearest distance and attribution from original Fiji physical points.'}
    (output/'frozen.json').write_text(json.dumps(payload,indent=2,allow_nan=False)+'\n',encoding='utf-8')
    print(json.dumps({'cases':len(rows),'output':str(output)}),flush=True)


if __name__=='__main__':main()
