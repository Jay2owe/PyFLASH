"""Execute declared package checks using actual source-download and wheel code."""
from pathlib import Path, PurePosixPath
import argparse
import hashlib
import json
import os
import signal
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import xml.etree.ElementTree as ET
import zipfile

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from PyFLASH._persistence import write_json

CHECK_IDS=('public-distribution-curves','distribution-selection-and-evidence')

def safe_name(name):
    path=PurePosixPath(name)
    if path.is_absolute() or '..' in path.parts or any(':' in part or '\\' in part for part in path.parts):
        raise ValueError('Artifact member escapes its consumer directory: '+name)
    return path

def declared_checks(source):
    data=json.loads((Path(source)/'architecture.yaml').read_text(encoding='utf-8'))
    checks={row['id']:row for row in data['checks']}
    result=[]
    for identity in CHECK_IDS:
        row=checks[identity]
        paths=[arg for arg in row.get('argv',[]) if arg.startswith('tests/') and arg.endswith('.py')]
        if row.get('kind')!='pytest' or not paths or row.get('min_passed',0)<1:
            raise ValueError('An executable nonempty package contract is required: '+identity)
        for path in paths:
            safe_name(path)
            if not (Path(source)/path).is_file():
                raise FileNotFoundError('Declared package test is missing: '+path)
        result.append(dict(id=identity,tests=paths,min_passed=row['min_passed'],timeout=row['timeout_seconds']))
    return result

def digest(path):
    hashed=hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda:stream.read(1024**2),b''):hashed.update(block)
    return hashed.hexdigest()

def execute_check(command, *, directory, environment, owner, identity, required, timeout):
    """Finish an owned process tree and retain each consumer's failure separately."""
    began=time.perf_counter()
    stage=dict(name=identity,status='running',passed=False,command=command,
               timeout_seconds=timeout,min_passed=required)
    receipt=owner/(identity+'-stage.json')
    write_json(receipt,stage)
    try:
        with (owner/(identity+'.log')).open('w',encoding='utf-8') as log:
            process=subprocess.Popen(command,cwd=directory,env=environment,stdout=log,
                stderr=subprocess.STDOUT,start_new_session=os.name!='nt',
                creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if os.name=='nt' else 0)
            stage['pid']=process.pid
            stage['working_directory']=str(directory)
            stage['framework_temporary']=environment.get('TEMP')
            write_json(receipt,stage)
            try:
                process.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                if os.name=='nt':
                    try:
                        subprocess.run(['taskkill','/PID',str(process.pid),'/T','/F'],
                                       capture_output=True,timeout=10)
                    except (OSError,subprocess.TimeoutExpired):
                        pass
                else:
                    try:os.killpg(process.pid,signal.SIGKILL)
                    except ProcessLookupError:pass
                if process.poll() is None:process.kill()
                process.wait(timeout=5)
                raise
            stage['exit_code']=process.returncode
        suites=list(ET.parse(owner/(identity+'-tests.xml')).getroot().iter('testsuite'))
        counts={key:sum(int(s.get(key,0)) for s in suites) for key in ('tests','failures','errors','skipped')}
        stage['counts']=counts
        stage['passed']=stage['exit_code']==0 and counts['tests']>=required and not any(counts[k] for k in ('failures','errors','skipped'))
    except (OSError,ValueError,ET.ParseError,subprocess.TimeoutExpired) as error:
        stage['error']=type(error).__name__+': '+str(error)
    finally:
        stage.update(status='finished',elapsed_seconds=time.perf_counter()-began)
        write_json(receipt,stage)
    return stage

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dist-dir',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    archives=list(args.dist_dir.glob('*.tar.gz'));wheels=list(args.dist_dir.glob('*.whl'))
    if len(archives)!=1 or len(wheels)!=1:
        raise ValueError('One actual source archive and one wheel are required.')
    owner=args.output.resolve()
    existing=next(parent for parent in (owner,*owner.parents) if parent.exists())
    if shutil.disk_usage(existing).free<5*1024**3:
        raise RuntimeError('Built consumers need 5 GiB for source resources, test scratch and reserve.')
    owner.mkdir(parents=True,exist_ok=False)
    # Workflow receipts can be deeply nested. Keep actual imported source,
    # native reference files and Python temporary paths in an owned short root.
    # Preserve the root in the receipt, including failures; never discard it.
    jobs=Path(os.environ.get('LOCALAPPDATA', tempfile.gettempdir()))/'PyFLASH/consumer-jobs'
    jobs.mkdir(parents=True,exist_ok=True)
    work=Path(tempfile.mkdtemp(prefix='run-',dir=jobs))
    source=work/'source-download';source.mkdir()
    archive,wheel=archives[0],wheels[0]
    record=dict(status='running',passed=False,archive_sha256=digest(archive),wheel_sha256=digest(wheel),
                stages=[],work_directory=str(work),
                scope='Actual declared source-download and wheel distribution contracts. Owned short source/scratch roots are retained beside this receipt by absolute reference. All original reproduction fixtures and reference sources are retained within the admitted 3 GiB source bound; every-resource source verification also runs separately.')
    write_json(owner/'run.json',record)
    began=time.perf_counter()
    try:
        originals={};expanded=0
        with tarfile.open(archive,'r|gz') as packed:
            for member in packed:
                path=safe_name(member.name)
                relative=PurePosixPath(*path.parts[1:])
                if not member.isfile() or not relative.parts:continue
                if relative.parts[0] not in ('PyFLASH','reproducibility','scripts','tests','demo') and str(relative) not in ('pyproject.toml','architecture.yaml','architecture.lock.json','architecture.schema.json'):
                    continue
                if str(relative) in originals:raise ValueError('Duplicate source member: '+str(relative))
                expanded+=member.size
                if expanded>3*1024**3:raise RuntimeError('Focused source expansion exceeds the admitted 3 GiB bound.')
                target=source/str(relative);target.parent.mkdir(parents=True,exist_ok=True)
                with packed.extractfile(member) as incoming,target.open('wb') as outgoing:
                    shutil.copyfileobj(incoming,outgoing,length=1024**2)
                originals[str(relative)]=digest(target)
        checks=declared_checks(source)
        record.update(extracted_files=originals,expanded_source_bytes=expanded,declared_checks=checks)
        write_json(owner/'run.json',record)
        wheel_root=work/'wheel-download';wheel_root.mkdir()
        with zipfile.ZipFile(wheel) as packed:
            for member in packed.infolist():safe_name(member.filename)
            if sum(member.file_size for member in packed.infolist())>100*1024**2:
                raise RuntimeError('Public wheel exceeds its admitted 100 MiB consumer bound.')
            packed.extractall(wheel_root)
        wheel_files={path.relative_to(wheel_root).as_posix():digest(path) for path in wheel_root.rglob('*') if path.is_file()}
        record['wheel_files']=wheel_files
        for mode in ('source','wheel'):
            for check in checks:
                identity=mode+'-'+check['id']
                temporary=work/(identity+'-framework-temporary');temporary.mkdir()
                environment=dict(os.environ,MPLBACKEND='Agg',PYTHONIOENCODING='utf-8',TEMP=str(temporary),TMP=str(temporary),TMPDIR=str(temporary),
                    PYTEST_DISABLE_PLUGIN_AUTOLOAD='1',PYTHONDONTWRITEBYTECODE='1')
                imported_from=source if mode=='source' else wheel_root
                launcher="import sys,pathlib; sys.path.insert(0,sys.argv[1]); from reproducibility.check_bootstrap import native_windows_information; native_windows_information(); import PyFLASH; assert pathlib.Path(PyFLASH.__file__).is_relative_to(pathlib.Path(sys.argv[1])); import pytest; raise SystemExit(pytest.main(sys.argv[2:]))"
                actual = Path(sys.prefix)/'python.exe'
                executable = str(actual) if os.name == 'nt' and actual.is_file() else sys.executable
                command=[executable,'-c',launcher,str(imported_from)]+check['tests']+['-q','--basetemp='+str(work/(identity+'-pytest-data')),'--junitxml='+str(work/(identity+'-tests.xml')),
                    '-o','cache_dir='+str(work/(identity+'-cache'))]
                stage=execute_check(command,directory=source,environment=environment,owner=work,
                                    identity=identity,required=check['min_passed'],timeout=check['timeout'])
                stage['work_directory']=str(work)
                for suffix in ('.log','-stage.json','-tests.xml'):
                    original=work/(identity+suffix)
                    if original.is_file():shutil.copyfile(original,owner/original.name)
                record['stages'].append(stage)
                write_json(owner/'run.json',record)
                print(json.dumps(stage),flush=True)
        record['source_changes']=[name for name,expected in originals.items() if digest(source/name)!=expected]
        record['wheel_changes']=[name for name,expected in wheel_files.items() if digest(wheel_root/name)!=expected]
        record['failed_stages']=[stage['name'] for stage in record['stages'] if not stage['passed']]
        record['passed']=not record['failed_stages'] and not record['source_changes'] and not record['wheel_changes'] and digest(archive)==record['archive_sha256'] and digest(wheel)==record['wheel_sha256']
    except Exception as error:
        record['error']=type(error).__name__+': '+str(error)
    finally:
        record.update(status='finished',elapsed_seconds=time.perf_counter()-began)
        write_json(owner/'run.json',record)
    print(json.dumps({key:record.get(key) for key in ('passed','error','source_changes')}),flush=True)
    raise SystemExit(0 if record['passed'] else 1)

if __name__=='__main__':main()
