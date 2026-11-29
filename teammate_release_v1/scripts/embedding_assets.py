"""Verify local retriever weights; downloading requires explicit --download."""
import argparse
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--download', action='store_true')
    p.add_argument('--revision', default='main')
    args = p.parse_args()
    manifest = json.loads((ROOT / 'embedding_files.json').read_text(encoding='utf-8'))
    target = ROOT / manifest['local_directory']
    if args.download:
        from huggingface_hub import hf_hub_download
        for name in manifest['files']:
            hf_hub_download(repo_id=manifest['repository'], filename=name, revision=args.revision, local_dir=target)
    failures = []
    for name, expected in manifest['files'].items():
        path = target / name
        if not path.exists():
            failures.append(name + ': missing')
        elif hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            failures.append(name + ': differs from the experiment retriever')
    if failures:
        print('\n'.join(failures))
        print('Obtain the matching files from the owner, or explicitly download a matching revision. No automatic fallback.')
        return 1
    print('PASS: all six retriever files match the source experiment.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
