"""Scan built images without sharing the Docker socket or application data with the scanner."""
import argparse
import re
import os
from pathlib import Path
import subprocess
import sys
import tempfile

SCANNER='aquasec/trivy@sha256:6c905f47039ccead7e05e9c452b9a880e02d5a410d7eb6b70fa71fd9f7f54a36'
ROOT=Path(__file__).resolve().parents[1]


def image_reference(value):
    value = value.strip()
    if re.fullmatch(r'(?:sha256:)?[a-f0-9]{64}', value):
        return value if value.startswith('sha256:') else 'sha256:' + value
    raise RuntimeError('Expected one full image digest per service')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    output=args.output.resolve()
    output.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='rag-image-scan-') as folder:
        workspace=Path(folder)
        cache=workspace/'cache'
        cache.mkdir()
        failures=[]
        for service in ('backend','frontend'):
            image=image_reference(subprocess.check_output(['docker','compose','images','-q',service],cwd=ROOT,text=True))
            archive=workspace/(service+'.tar')
            subprocess.run(['docker','save','-o',str(archive),image],check=True)
            base=['docker','run','--rm','--user',str(os.getuid())+':'+str(os.getgid()),
                  '-e','HOME=/tmp','--security-opt','no-new-privileges:true','--cap-drop','ALL',
                  '-v',str(archive)+':/image.tar:ro','-v',str(output)+':/reports',
                  '-v',str(cache)+':/cache',SCANNER,'image','--input','/image.tar',
                  '--cache-dir','/cache','--scanners','vuln','--no-progress','--timeout','8m']
            subprocess.run(base+['--format','json','--list-all-pkgs','--output','/reports/'+service+'.json'],check=True)
            subprocess.run(base+['--format','cyclonedx','--output','/reports/'+service+'.cdx.json'],check=True)
            archive.unlink()
            result=subprocess.run([sys.executable,'-m','operations.vulnerability_gate','image',
                '--report',str(output/(service+'.json')),'--exceptions',str(ROOT/'security/advisory-exceptions.json'),
                '--output',str(output/(service+'-review.json'))],cwd=ROOT/'backend')
            failures.append(result.returncode)
        raise SystemExit(1 if any(failures) else 0)


if __name__ == '__main__':
    main()
