"""Run a registered independent reference family and retain its complete report."""
from pathlib import Path
import argparse
from datetime import datetime,timezone
import hashlib,json,shutil,subprocess,sys,traceback

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))

def source_identity():
    from reproducibility.run import verification_sources
    paths=set(verification_sources(ROOT))|{Path(__file__).resolve()}
    return {p.relative_to(ROOT).as_posix():hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(paths) if p.is_file()}

def run_family(family,output):
    from reproducibility.validation_registry import validate_family
    from reproducibility.run import versions,write_csv
    commit=subprocess.run(['git','rev-parse','HEAD'],cwd=ROOT,capture_output=True,text=True).stdout.strip()
    identity=source_identity()
    required=100*1024**2+sum((ROOT/name).stat().st_size for name in identity)
    if shutil.disk_usage(output).free<required:
        raise RuntimeError(f'Independent reference replay and source snapshots need {required} bytes free')
    for name in identity:
        target=output/'sources'/name
        target.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(ROOT/name,target)
    rows,error=[],None
    try:rows=validate_family(family,output)
    except Exception:error=traceback.format_exc()
    after=source_identity()
    changed=sorted(name for name in identity.keys()|after.keys()
                   if identity.get(name)!=after.get(name))
    failures=[r['contract'] for r in rows if r['status']!='agree']
    (output/'comparisons.json').write_text(json.dumps(rows,indent=2,allow_nan=False),encoding='utf-8')
    if rows:
        write_csv(output/'comparisons.csv',rows)
        write_csv(output/'outcome-grid.csv',[{'contract':r['contract'],'reference':r['reference'],
                    'status':r['status']} for r in rows])
    details=['# Registered reference family: '+family,
             'Scope: this family only; full-library coverage is assessed separately.',
             f'Comparisons: {len(rows)}; disagreements: {len(failures)}.']
    if error:details.extend(['Execution failed; preserve the native logs and partial journals.','```',error,'```'])
    if changed:details.extend(['Source changed during execution:',*changed])
    if failures:details.extend(['Disagreeing contracts:',*failures])
    (output/'DIFFERENCES.md').write_text('\n\n'.join(details)+'\n',encoding='utf-8')
    receipt={'family':family,'created_at':datetime.now(timezone.utc).isoformat(),
             'commit':commit,'parameters':{'family':family,'output':str(output)},
             'versions':versions(),'sources':identity,'source_changes_during_run':changed,
             'comparisons':len(rows),'failures':failures,'error':error,
             'passed':bool(rows) and not failures and not error and not changed,
             'scope':'Registered reference family only; no parent/full-library coverage claim'}
    (output/'run.json').write_text(json.dumps(receipt,indent=2),encoding='utf-8')
    return receipt

def main():
    from reproducibility.validation_registry import FAMILIES
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('family',choices=FAMILIES)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    output=args.output.resolve()
    output.mkdir(parents=True,exist_ok=False)
    if shutil.disk_usage(output).free<100*1024**2:
        raise RuntimeError('Independent reference replay needs 100 MB free space')
    receipt=run_family(args.family,output)
    print(json.dumps({'family':args.family,'comparisons':receipt['comparisons'],'failures':len(receipt['failures']),
                      'passed':receipt['passed'],'receipt':str(output/'run.json')}),flush=True)
    if not receipt['passed']:raise SystemExit(1)

if __name__=='__main__':main()
