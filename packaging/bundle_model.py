"""Create a credential-free, checksummed Community-1 release asset."""
import argparse
import hashlib
import json
from pathlib import Path
import zipfile

FILES = ('config.yaml', 'segmentation/pytorch_model.bin', 'embedding/pytorch_model.bin',
         'plda/plda.npz', 'plda/xvec_transform.npz', 'README.md',
         'embedding/README.md', 'plda/README.md')


def bundle(source, output):
    info = json.loads((source / 'model-info.json').read_text())
    output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output, 'w', zipfile.ZIP_DEFLATED) as archive:
        hashes = {}
        for name in FILES:
            data = (source / name).read_bytes()
            hashes[name] = hashlib.sha256(data).hexdigest()
            archive.writestr('community-1/' + name, data)
        notice = Path(__file__).with_name('COMMUNITY-1-LICENSE.txt').read_bytes()
        hashes['COMMUNITY-1-LICENSE.txt'] = hashlib.sha256(notice).hexdigest()
        archive.writestr('community-1/COMMUNITY-1-LICENSE.txt', notice)
        info.update(files=list(hashes), sha256=hashes)
        archive.writestr('community-1/model-info.json', json.dumps(info, indent=2))
    print(hashlib.sha256(output.read_bytes()).hexdigest(), output)

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    bundle(args.source, args.output)
