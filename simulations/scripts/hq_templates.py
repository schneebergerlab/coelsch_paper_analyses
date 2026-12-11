"""Markers of the high-quality nuclei of a library, as templates for snco sim.

High quality: doublet probability <= --max-artefact-prob. --cb-regex picks barcodes by name (Takara libraries).
Done here because `snco sim -c` fails in some snco versions (read_cb_whitelist is not imported in utils.load_json).
"""
import re
import argparse
from snco import MarkerRecords, PredictionRecords

p = argparse.ArgumentParser()
p.add_argument('markers_json')
p.add_argument('pred_json')
p.add_argument('-o', '--output', required=True)
p.add_argument('--max-artefact-prob', type=float, default=0.5)
p.add_argument('--cb-regex', default=None)
args = p.parse_args()

pred = PredictionRecords.read_json(args.pred_json)
dprob = pred.metadata['doublet_probability']
cbs = [cb for cb in pred.barcodes if dprob[cb] <= args.max_artefact_prob]
if args.cb_regex:
    rx = re.compile(args.cb_regex)
    cbs = [cb for cb in cbs if rx.search(cb)]
m = MarkerRecords.read_json(args.markers_json)
cbs = [cb for cb in cbs if cb in m]
if not cbs:
    raise ValueError('no barcodes left after filtering')
m.filter(cbs, inplace=True)
m.write_json(args.output)
print(f'{len(cbs)} of {len(pred)} barcodes written to {args.output}')
