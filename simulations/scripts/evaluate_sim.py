"""Score crossover predictions on simulated barcodes against the ground truth.

  <prefix>.co.tsv.gz  per crossover and sampled path: TP/FN/FP, positions, localisation error, distance to telomere
  <prefix>.cb.tsv.gz  per barcode: informative fragments, true and estimated crossover numbers, mean TP/FN/FP per
                      path, artefact probability, terminality

Sampled rHMM crossover paths are matched to the truth by minimum-cost assignment on distance (same switch direction,
at most --max-dist apart). The truth always comes from the untransformed simulation (--gt-markers), also for rebinned
or thinned runs. Positions are bin boundaries in bp.
"""
import argparse
import numpy as np
import pandas as pd
from scipy.optimize import linear_sum_assignment
from snco import MarkerRecords, PredictionRecords

p = argparse.ArgumentParser()
p.add_argument('pred_json')
p.add_argument('--gt-markers', required=True, help='simulated markers json holding the ground_truth metadata')
p.add_argument('--run-markers', required=True, help='markers json that was cleaned for this run (for depth)')
p.add_argument('--dataset', required=True)
p.add_argument('--run', required=True)
p.add_argument('-o', '--output-prefix', required=True)
p.add_argument('--n-samples', type=int, default=5, help='sampled crossover paths scored per barcode')
p.add_argument('--max-dist', type=float, default=5e6)
p.add_argument('--term-half-life', type=float, default=1e6)
p.add_argument('--term-window', type=float, default=2e6)
p.add_argument('--nor-ends', default='Chr2,Chr4', help='chromosomes whose left end is excluded from term2mb')
args = p.parse_args()

pred = PredictionRecords.read_json(args.pred_json)
gt_m = MarkerRecords.read_json(args.gt_markers)
run_m = MarkerRecords.read_json(args.run_markers)
GT = gt_m.metadata['ground_truth']
SAMPLES = pred.metadata.get('crossover_samples') if 'crossover_samples' in pred.metadata else None
DPROB = pred.metadata['doublet_probability'] if 'doublet_probability' in pred.metadata else {}
NOR = set(args.nor_ends.split(','))
SIZES = pred.chrom_sizes
cb_meta = {k: v for k, v in pred.metadata.items()
           if getattr(v, 'levels', None) == ('cb',) and k != 'doublet_probability'}


def boundaries(h, bin_size):
    """Crossover positions (bp, bin boundaries) and switch directions of a 0/1 haplotype array."""
    d = np.diff(np.asarray(h, dtype=float))
    idx = np.flatnonzero(d)
    return (idx + 1) * bin_size, np.sign(d[idx])


def assign(gt_pos, gt_sw, pr_pos, pr_sw, max_dist):
    gt_a = np.full(len(gt_pos), -1)
    pr_a = np.full(len(pr_pos), -1)
    if not len(gt_pos) or not len(pr_pos):
        return gt_a, pr_a
    cost = np.abs(gt_pos[:, None] - pr_pos[None, :]).astype(float)
    cost[(cost > max_dist) | (gt_sw[:, None] * pr_sw[None, :] < 0)] = np.inf
    rows_ok, cols_ok = np.isfinite(cost).any(axis=1), np.isfinite(cost).any(axis=0)
    if not rows_ok.any():
        return gt_a, pr_a
    sub = cost[np.ix_(rows_ok, cols_ok)]
    sub = np.where(np.isfinite(sub), sub, 1e15)
    r, c = linear_sum_assignment(sub)
    gi, pi = np.flatnonzero(rows_ok)[r], np.flatnonzero(cols_ok)[c]
    ok = cost[gi, pi] <= max_dist
    gt_a[gi[ok]] = pi[ok]
    pr_a[pi[ok]] = gi[ok]
    return gt_a, pr_a


def tel_dist(chrom, pos):
    return np.minimum(pos, SIZES[chrom] - pos)


def term_weights(chrom, pos):
    return 0.5 ** (tel_dist(chrom, pos) / args.term_half_life)


def near_term(chrom, pos):
    near = tel_dist(chrom, pos) <= args.term_window
    if chrom in NOR:
        near &= pos > SIZES[chrom] / 2       # left (NOR) end excluded
    return near


co_rows, cb_rows = [], []
for cb in pred.barcodes:
    is_doublet = cb.startswith('doublet')
    rec = {'dataset': args.dataset, 'run': args.run, 'cb': cb, 'is_doublet': is_doublet,
           'n_markers': run_m.total_marker_count(cb) if cb in run_m else np.nan,
           'artefact_prob': DPROB[cb] if cb in DPROB else np.nan}
    for k, v in cb_meta.items():
        try:
            rec[k] = v[cb]
        except KeyError:
            pass
    est_co = est_co_5e3 = est_term = est_term2 = 0.0
    gt_co = gt_term = gt_term2 = 0.0
    tp = fn = fp = 0
    errs = []
    has_gt = (not is_doublet) and cb in GT
    for chrom in SIZES:
        hp = np.nan_to_num(np.asarray(pred[cb][chrom], dtype=float))
        dp = np.abs(np.diff(hp))
        bpos = (np.arange(1, len(hp))) * pred.bin_size
        est_co += dp.sum()
        est_co_5e3 += dp[dp >= 5e-3].sum()
        est_term += (dp * term_weights(chrom, bpos)).sum()
        est_term2 += dp[near_term(chrom, bpos)].sum()
        if not has_gt:
            continue
        g_pos, g_sw = boundaries(GT[cb, chrom], gt_m.bin_size)
        gt_co += len(g_pos)
        gt_term += term_weights(chrom, g_pos).sum()
        gt_term2 += near_term(chrom, g_pos).sum()
        if SAMPLES is None:
            continue
        samples = SAMPLES[cb, chrom]
        for s_name in list(samples.keys())[:args.n_samples]:
            arr = np.asarray(samples[s_name]).reshape(-1, 2)
            p_pos = (arr[:, 0].astype(int) + 1) * pred.bin_size
            p_sw = np.sign(arr[:, 1])
            ga, pa = assign(g_pos, g_sw, p_pos, p_sw, args.max_dist)
            for gp, a in zip(g_pos, ga):
                if a < 0:
                    fn += 1
                    co_rows.append((cb, chrom, s_name, gp, np.nan, np.nan, 'FN', tel_dist(chrom, gp),
                                    bool(near_term(chrom, gp))))
                else:
                    tp += 1
                    e = abs(gp - p_pos[a])
                    errs.append(e)
                    co_rows.append((cb, chrom, s_name, gp, p_pos[a], e, 'TP', tel_dist(chrom, gp),
                                    bool(near_term(chrom, gp))))
            for pp, a in zip(p_pos, pa):
                if a < 0:
                    fp += 1
                    co_rows.append((cb, chrom, s_name, np.nan, pp, np.nan, 'FP', tel_dist(chrom, pp),
                                    bool(near_term(chrom, pp))))
    n_s = min(args.n_samples, len(SAMPLES[cb, list(SIZES)[0]])) if (has_gt and SAMPLES is not None) else 0
    rec.update({'gt_n_co': gt_co if has_gt else np.nan, 'est_n_co': est_co, 'est_n_co_5e3': est_co_5e3,
                'gt_term_index': gt_term if has_gt else np.nan, 'est_term_index': est_term,
                'gt_term2mb': gt_term2 if has_gt else np.nan, 'est_term2mb': est_term2,
                'tp': tp / n_s if n_s else np.nan, 'fn': fn / n_s if n_s else np.nan,
                'fp': fp / n_s if n_s else np.nan,
                'median_pos_error': np.median(errs) if errs else np.nan})
    cb_rows.append(rec)

co = pd.DataFrame(co_rows, columns=['cb', 'chrom', 'sample', 'gt_pos', 'pred_pos', 'pos_error', 'classification',
                                    'dist_to_telomere', 'near_telomere'])
co.insert(0, 'run', args.run)
co.insert(0, 'dataset', args.dataset)
co.to_csv(f'{args.output_prefix}.co.tsv.gz', sep='\t', index=False)
cb_df = pd.DataFrame(cb_rows)
stats_fn = args.pred_json[:-len('.json')] + '.stats.tsv'
try:
    st = pd.read_csv(stats_fn, sep='\t', index_col=0)
    cb_df = cb_df.join(st[[c for c in ('geno_pred', 'co_n_marker_reads') if c in st]], on='cb')
except FileNotFoundError:
    pass
cb_df.to_csv(f'{args.output_prefix}.cb.tsv.gz', sep='\t', index=False)
print(f'{len(cb_rows)} barcodes, {len(co)} crossover rows')
