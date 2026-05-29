"""Compare two evaluation runs side by side with charts."""

import csv
import os
import statistics

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np

RUN_A_DIR = 'eval_results'
RUN_B_DIR = 'eval_results_main_branch'
OUTPUT_DIR = 'comparison_results'
LABEL_A = 'Previous Deploy (feat branch)'
LABEL_B = 'Fresh Deploy (main-based)'

os.makedirs(OUTPUT_DIR, exist_ok=True)

def load_csv(path):
    with open(path) as f:
        return list(csv.DictReader(f))

a_data = load_csv(os.path.join(RUN_A_DIR, 'results.csv'))
b_data = load_csv(os.path.join(RUN_B_DIR, 'results.csv'))

# Build lookup by config key
def key(r):
    return (int(r['fan_out']), float(r['selectivity_pct']))

a_map = {key(r): r for r in a_data}
b_map = {key(r): r for r in b_data}

common_keys = sorted(set(a_map.keys()) & set(b_map.keys()))

print(f'Comparing {len(common_keys)} configurations\n')
print(f'{"Config":<20} {"A OFF":>8} {"B OFF":>8} {"A ON":>8} {"B ON":>8} {"A spd":>7} {"B spd":>7} {"Δ spd":>7}')
print('-' * 85)

rows = []
for k in common_keys:
    a = a_map[k]
    b = b_map[k]
    a_off = float(a['off_median_ms'])
    b_off = float(b['off_median_ms'])
    a_on = float(a['on_median_ms'])
    b_on = float(b['on_median_ms'])
    a_spd = float(a['speedup'])
    b_spd = float(b['speedup'])
    delta = b_spd - a_spd
    label = f'f={k[0]} s={k[1]}%'
    print(f'{label:<20} {a_off:>7.1f}ms {b_off:>7.1f}ms {a_on:>7.1f}ms {b_on:>7.1f}ms {a_spd:>6.1f}x {b_spd:>6.1f}x {delta:>+6.1f}x')
    rows.append({
        'label': label, 'fan_out': k[0], 'sel': k[1],
        'a_off': a_off, 'b_off': b_off,
        'a_on': a_on, 'b_on': b_on,
        'a_spd': a_spd, 'b_spd': b_spd,
        'a_l1_off': int(a['off_l1']), 'b_l1_off': int(b['off_l1']),
        'a_l1_on': int(a['on_l1']), 'b_l1_on': int(b['on_l1']),
    })

# ---- Chart 1: Speedup comparison ----
fig, ax = plt.subplots(figsize=(14, 6))
labels = [r['label'] for r in rows]
a_spds = [r['a_spd'] for r in rows]
b_spds = [r['b_spd'] for r in rows]

x = np.arange(len(rows))
w = 0.35
bars_a = ax.bar(x - w/2, a_spds, w, label=LABEL_A, color='#3b82f6', alpha=0.85)
bars_b = ax.bar(x + w/2, b_spds, w, label=LABEL_B, color='#f97316', alpha=0.85)

ax.set_xticks(x)
ax.set_xticklabels(labels, rotation=45, ha='right', fontsize=8)
ax.set_ylabel('Speedup (x)')
ax.set_title('Topology Index Speedup: Previous vs Fresh Deployment')
ax.legend()
ax.grid(True, alpha=0.3, axis='y')

for bar, v in zip(bars_a, a_spds):
    ax.text(bar.get_x() + bar.get_width()/2, bar.get_height() + 3,
            f'{v:.0f}x', ha='center', fontsize=7, color='#3b82f6')
for bar, v in zip(bars_b, b_spds):
    ax.text(bar.get_x() + bar.get_width()/2, bar.get_height() + 3,
            f'{v:.0f}x', ha='center', fontsize=7, color='#f97316')

plt.tight_layout()
path = os.path.join(OUTPUT_DIR, 'speedup_comparison.png')
plt.savefig(path, dpi=150)
plt.close()
print(f'\nChart saved: {path}')

# ---- Chart 2: Latency comparison (ON path only) ----
fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14, 5))

# OFF path
a_offs = [r['a_off'] for r in rows]
b_offs = [r['b_off'] for r in rows]
ax1.bar(x - w/2, a_offs, w, label=LABEL_A, color='#3b82f6', alpha=0.85)
ax1.bar(x + w/2, b_offs, w, label=LABEL_B, color='#f97316', alpha=0.85)
ax1.set_xticks(x)
ax1.set_xticklabels(labels, rotation=45, ha='right', fontsize=7)
ax1.set_ylabel('Latency (ms)')
ax1.set_title('INDEX OFF Cold Start Latency')
ax1.legend(fontsize=8)
ax1.grid(True, alpha=0.3, axis='y')

# ON path
a_ons = [r['a_on'] for r in rows]
b_ons = [r['b_on'] for r in rows]
ax2.bar(x - w/2, a_ons, w, label=LABEL_A, color='#3b82f6', alpha=0.85)
ax2.bar(x + w/2, b_ons, w, label=LABEL_B, color='#f97316', alpha=0.85)
ax2.set_xticks(x)
ax2.set_xticklabels(labels, rotation=45, ha='right', fontsize=7)
ax2.set_ylabel('Latency (ms)')
ax2.set_title('INDEX ON Cold Start Latency')
ax2.legend(fontsize=8)
ax2.grid(True, alpha=0.3, axis='y')

plt.tight_layout()
path = os.path.join(OUTPUT_DIR, 'latency_comparison.png')
plt.savefig(path, dpi=150)
plt.close()
print(f'Chart saved: {path}')

# ---- Chart 3: L1 nodes loaded comparison ----
fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14, 5))

a_l1_off = [r['a_l1_off'] for r in rows]
b_l1_off = [r['b_l1_off'] for r in rows]
a_l1_on = [r['a_l1_on'] for r in rows]
b_l1_on = [r['b_l1_on'] for r in rows]

ax1.bar(x - w/2, a_l1_off, w, label=LABEL_A, color='#ef4444', alpha=0.7)
ax1.bar(x + w/2, b_l1_off, w, label=LABEL_B, color='#f97316', alpha=0.7)
ax1.set_xticks(x)
ax1.set_xticklabels(labels, rotation=45, ha='right', fontsize=7)
ax1.set_ylabel('L1 Nodes Loaded')
ax1.set_title('INDEX OFF: Nodes Loaded')
ax1.legend(fontsize=8)

ax2.bar(x - w/2, a_l1_on, w, label=LABEL_A, color='#22c55e', alpha=0.7)
ax2.bar(x + w/2, b_l1_on, w, label=LABEL_B, color='#f97316', alpha=0.7)
ax2.set_xticks(x)
ax2.set_xticklabels(labels, rotation=45, ha='right', fontsize=7)
ax2.set_ylabel('L1 Nodes Loaded')
ax2.set_title('INDEX ON: Nodes Loaded')
ax2.legend(fontsize=8)

plt.tight_layout()
path = os.path.join(OUTPUT_DIR, 'l1_comparison.png')
plt.savefig(path, dpi=150)
plt.close()
print(f'Chart saved: {path}')

# ---- Chart 4: Consistency scatter ----
fig, ax = plt.subplots(figsize=(8, 8))
ax.scatter(a_spds, b_spds, s=100, c='#3b82f6', zorder=5)
for r, xa, xb in zip(rows, a_spds, b_spds):
    ax.annotate(r['label'], (xa, xb), textcoords="offset points",
                xytext=(5, 5), fontsize=7)

max_val = max(max(a_spds), max(b_spds)) * 1.1
ax.plot([0, max_val], [0, max_val], 'k--', alpha=0.3, label='Perfect agreement')
ax.set_xlabel(f'{LABEL_A} Speedup (x)')
ax.set_ylabel(f'{LABEL_B} Speedup (x)')
ax.set_title('Reproducibility: Speedup Across Deployments')
ax.legend()
ax.grid(True, alpha=0.3)
ax.set_aspect('equal')

plt.tight_layout()
path = os.path.join(OUTPUT_DIR, 'reproducibility_scatter.png')
plt.savefig(path, dpi=150)
plt.close()
print(f'Chart saved: {path}')

print(f'\nAll comparison charts saved to {OUTPUT_DIR}/')
