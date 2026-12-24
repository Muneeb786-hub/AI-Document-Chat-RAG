"""Offline release provenance. Fingerprints source/config only, never runtime data or secrets."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess

PATTERNS = ('security/*.json', 'scripts/*.py', 'backend/app/**/*.py', 'backend/operations/**/*.py', 'backend/requirements.txt',
            'backend/constraints.txt', 'backend/Dockerfile', 'frontend/src/**/*',
            'frontend/package.json', 'frontend/package-lock.json', 'frontend/next.config.ts',
            'frontend/tsconfig.json', 'frontend/postcss.config.mjs', 'frontend/eslint.config.mjs',
            'backend/.dockerignore', 'frontend/.dockerignore',
            'frontend/Dockerfile', 'docker-compose*.yml', '.github/workflows/*.yml')


def fingerprint(root):
    root = Path(root).resolve()
    files = {}
    for pattern in PATTERNS:
        for path in sorted(root.glob(pattern)):
            if path.is_symlink():
                raise ValueError('Release inputs must not be symbolic links')
            if not path.is_file():
                continue
            relative = path.relative_to(root)
            if any(part.startswith('.env') or part in {'data','uploads','node_modules','.next','__pycache__'} for part in relative.parts):
                continue
            if not path.resolve().is_relative_to(root):
                raise ValueError('Release input escapes repository')
            with path.open('rb') as stream:
                files[relative.as_posix()] = hashlib.file_digest(stream,'sha256').hexdigest()
    if not files:
        raise ValueError('No release inputs found')
    digest = hashlib.sha256(json.dumps(files,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    return dict(sorted(files.items())), digest


def build_report(root, revision):
    if not re.fullmatch(r'[0-9a-f]{40}',revision):
        raise ValueError('Expected a full commit hash')
    files, digest = fingerprint(root)
    return {'schema_version':1,'git_revision':revision,'source_fingerprint':digest,'files':files}


def verify_report(root, report, revision):
    expected = build_report(root, revision)
    if report != expected:
        raise ValueError('Release manifest does not match this commit and source tree')



def verified_checkout(root, report):
    root = Path(root).resolve()
    revision = subprocess.check_output(['git','-C',str(root),'rev-parse','HEAD'],text=True).strip()
    if subprocess.check_output(['git','-C',str(root),'status','--porcelain','--untracked-files=all'],text=True).strip():
        raise ValueError('Release verification requires a clean checkout')
    verify_report(root,report,revision)
    return {'git_revision':report['git_revision'],'source_fingerprint':report['source_fingerprint']}


def main():
    parser = argparse.ArgumentParser(description='Generate or verify source-only release provenance; makes no network/provider calls.')
    parser.add_argument('--root',required=True,type=Path)
    parser.add_argument('--output',type=Path)
    parser.add_argument('--verify',type=Path)
    args = parser.parse_args()
    if bool(args.output) == bool(args.verify):
        parser.error('Choose exactly one of --output and --verify')
    root = args.root.resolve()
    revision = subprocess.check_output(['git','-C',str(root),'rev-parse','HEAD'],text=True).strip()
    if subprocess.check_output(['git','-C',str(root),'status','--porcelain','--untracked-files=all'],text=True).strip():
        parser.error('Generate and verify manifests from a clean checkout')
    if args.verify:
        verify_report(root,json.loads(args.verify.read_text()),revision)
        print('Release manifest verified')
    else:
        if args.output.resolve().is_relative_to(root):
            parser.error('Write the manifest outside the source checkout')
        report = build_report(root,revision)
        args.output.parent.mkdir(parents=True,exist_ok=True)
        args.output.write_text(json.dumps(report,indent=2)+'\n')
        print('Release manifest generated')


if __name__ == '__main__':
    main()
