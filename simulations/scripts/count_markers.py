"""Informative fragments per simulated barcode. The Snakefile uses this to pick the depth runs."""
import argparse
from snco import MarkerRecords

p = argparse.ArgumentParser()
p.add_argument('markers_json')
p.add_argument('-o', '--output', required=True)
args = p.parse_args()

m = MarkerRecords.read_json(args.markers_json)
with open(args.output, 'w') as fh:
    fh.write('cb\tn_markers\n')
    for cb in m.barcodes:
        fh.write(f'{cb}\t{m.total_marker_count(cb)}\n')
print(f'{len(m)} barcodes written to {args.output}')
