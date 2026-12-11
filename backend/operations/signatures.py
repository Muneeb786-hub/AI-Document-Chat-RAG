"""Offline OpenSSH detached signatures. Trust comes from an external allowed-signers file."""
import argparse
from pathlib import Path
import subprocess

NAMESPACES={'release':'rag-release-manifest-v1','snapshot':'rag-snapshot-manifest-v1'}


def sign(path, key, kind):
    path,key=Path(path),Path(key)
    signature=path.with_name(path.name+'.sig')
    if signature.exists():
        raise ValueError('Signature output already exists')
    result=subprocess.run(['ssh-keygen','-Y','sign','-f',str(key),'-n',NAMESPACES[kind]],
                          input=path.read_bytes(),capture_output=True,timeout=20)
    if result.returncode or not result.stdout.startswith(b'-----BEGIN SSH SIGNATURE-----'):
        raise ValueError('Manifest signing failed; use an available trusted signing key')
    with signature.open('xb') as output:
        output.write(result.stdout)
    signature.chmod(0o600)


def verify(path, allowed_signers, identity, kind, data=None):
    path=Path(path)
    signature=path.with_name(path.name+'.sig')
    if signature.is_symlink() or not signature.is_file() or signature.stat().st_size > 16384:
        raise ValueError('A bounded detached signature is required')
    result=subprocess.run(['ssh-keygen','-Y','verify','-f',str(allowed_signers),'-I',identity,
                           '-n',NAMESPACES[kind],'-s',str(signature)],
                          input=path.read_bytes() if data is None else data,capture_output=True,timeout=20)
    if result.returncode:
        raise ValueError('Manifest signature is not trusted or does not match')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('operation',choices=['sign','verify'])
    parser.add_argument('--manifest',type=Path,required=True)
    parser.add_argument('--kind',choices=NAMESPACES,required=True)
    parser.add_argument('--key',type=Path)
    parser.add_argument('--allowed-signers',type=Path)
    parser.add_argument('--identity')
    args=parser.parse_args()
    if args.operation == 'sign':
        if not args.key or args.allowed_signers or args.identity:
            parser.error('Signing requires --key only')
        sign(args.manifest,args.key,args.kind)
    else:
        if args.key or not args.allowed_signers or not args.identity:
            parser.error('Verification requires --allowed-signers and --identity')
        verify(args.manifest,args.allowed_signers,args.identity,args.kind)
    print('Manifest signature '+('created' if args.operation == 'sign' else 'verified'))


if __name__ == '__main__':
    main()
