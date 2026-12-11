"""Thin or rebin simulated markers before cleaning.

  --depth N   binomial thinning to N informative fragments; barcodes with fewer are dropped
  --rebin K   merge K adjacent bins. Barcode metadata is lost; evaluate_sim.py takes the truth from the original file.
"""
import argparse
import numpy as np
from snco import MarkerRecords

p = argparse.ArgumentParser()
p.add_argument('markers_json')
p.add_argument('-o', '--output', required=True)
p.add_argument('--depth', type=int, default=None)
p.add_argument('--rebin', type=int, default=None)
p.add_argument('--seed', type=int, default=101)
args = p.parse_args()
rng = np.random.default_rng(args.seed)

m = MarkerRecords.read_json(args.markers_json)

if args.depth:
    keep = []
    for cb in m.barcodes:
        tot = m.total_marker_count(cb)
        if tot < args.depth:
            continue
        frac = args.depth / tot
        for chrom in m.chrom_sizes:
            if chrom in m[cb]:
                arr = np.asarray(m[cb, chrom])
                m[cb, chrom] = rng.binomial(np.rint(arr).astype(np.int64), frac).astype(np.float32)
        keep.append(cb)
    print(f'{len(keep)} of {len(m)} barcodes have >= {args.depth} informative fragments')
    m.filter(keep, inplace=True)

if args.rebin and args.rebin > 1:
    k = args.rebin
    new = MarkerRecords(m.chrom_sizes, m.bin_size * k, seq_type=m.seq_type, ploidy_type=m.ploidy_type)
    for cb in m.barcodes:
        for chrom, n_new in new.nbins.items():
            if chrom not in m[cb]:
                continue
            arr = np.asarray(m[cb, chrom], dtype=np.float32)
            pad = n_new * k - arr.shape[0]
            if pad:
                arr = np.concatenate([arr, np.zeros((pad, arr.shape[1]), dtype=arr.dtype)])
            new[cb, chrom] = arr.reshape(n_new, k, arr.shape[1]).sum(axis=1)
    m = new
    print(f'rebinned to {m.bin_size} bp')

m.write_json(args.output)
